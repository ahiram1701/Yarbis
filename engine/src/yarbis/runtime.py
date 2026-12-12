"""Raiz de composicion: une ajustes, almacenamiento, proveedores, herramientas y ejecuciones."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from yarbis.agents import MAX_DEPTH, SPAWN_TOOLS, AgentType, SubagentHub, load_agent_types
from yarbis.checkpoints import CheckpointStore
from yarbis.config import Settings, yarbis_home
from yarbis.core.loop import AgentConfig, AgentRunner
from yarbis.core.prompts import system_prompt
from yarbis.core.run_manager import RunManager
from yarbis.forge import ForgeStore
from yarbis.permissions import Mode, PermissionPolicy, WorkspaceGuard
from yarbis.providers.base import ModelProvider
from yarbis.providers.factory import build_provider
from yarbis.secrets import KeyringSecretStore, SecretStore
from yarbis.storage import Store, create_engine_for, migrate
from yarbis.tools.base import ToolContext, ToolRegistry
from yarbis.tools.builtin import builtin_registry
from yarbis.tools.executor import Approver, ToolExecutor

SETTINGS_KEY = "settings"


@dataclass
class Overrides:
    """Ajustes de esta sesion que no se guardan (flags de la CLI, tests)."""

    provider: ModelProvider | None = None
    model: str | None = None
    mode: Mode | None = None
    workspace: Path | None = None


@dataclass
class Runtime:
    home: Path
    store: Store
    secrets: SecretStore
    registry: ToolRegistry
    settings: Settings
    overrides: Overrides = field(default_factory=Overrides)
    runs: RunManager = field(init=False)
    checkpoints: CheckpointStore = field(init=False)
    forge: ForgeStore = field(init=False)

    def __post_init__(self) -> None:
        self.runs = RunManager(self.store, self._runner_factory)
        self.checkpoints = CheckpointStore(self.home / "checkpoints")
        self.forge = ForgeStore(self.home / "forge")

    def tool_registry(self) -> ToolRegistry:
        """Herramientas integradas + las forjadas aprobadas (se recalcula por ejecucion)."""
        from yarbis.forge.tools import forged_definition

        registry = self.registry.subset(self.registry.names())
        for entry in self.forge.approved():
            folder = self.forge.root / entry.name / f"v{entry.version}"
            registry.register(forged_definition(entry, folder))
        return registry

    @classmethod
    async def create(
        cls,
        home: Path | None = None,
        *,
        secrets: SecretStore | None = None,
        registry: ToolRegistry | None = None,
        overrides: Overrides | None = None,
    ) -> Runtime:
        home = home or yarbis_home()
        home.mkdir(parents=True, exist_ok=True)
        db_path = home / "yarbis.db"
        migrate(db_path, backups_dir=home / "backups")
        store = Store(create_engine_for(db_path))
        raw = await store.get_setting(SETTINGS_KEY)
        settings = Settings.model_validate(raw) if raw else Settings()
        return cls(
            home=home,
            store=store,
            secrets=secrets or KeyringSecretStore(),
            registry=registry or builtin_registry(),
            settings=settings,
            overrides=overrides or Overrides(),
        )

    async def save_settings(self, settings: Settings | None = None) -> None:
        if settings is not None:
            self.settings = settings
        await self.store.set_setting(SETTINGS_KEY, self.settings.model_dump(mode="json"))

    async def close(self) -> None:
        await self.store.close()

    # ------------------------------------------------------------------ fabrica

    def workspace_path(self, conversation_settings: dict[str, Any] | None = None) -> Path:
        conv = conversation_settings or {}
        if self.overrides.workspace is not None:
            return self.overrides.workspace
        if conv.get("workspace"):
            return Path(conv["workspace"])
        if self.settings.workspace:
            return Path(self.settings.workspace)
        default = self.home / "workspace"
        default.mkdir(parents=True, exist_ok=True)
        return default

    async def _runner_factory(
        self, conversation_id: str, approver: Approver
    ) -> tuple[AgentRunner, ToolContext]:
        info = await self.store.get_conversation(conversation_id)
        conv = info.settings if info else {}
        provider_id = conv.get("provider")
        provider = self.overrides.provider or build_provider(
            self.settings.provider(provider_id), self.secrets
        )
        model = self.overrides.model or conv.get("model") or self.settings.model_for(provider_id)
        mode = self.overrides.mode or Mode(conv.get("mode", self.settings.permissions.mode))
        workspace = WorkspaceGuard(self.workspace_path(conv))
        policy = PermissionPolicy(mode=mode, rules=self.settings.permissions.rules())

        async def audit(entry: dict[str, object]) -> None:
            await self.store.audit(
                str(entry.get("kind", "event")), {**entry, "conversation_id": conversation_id}
            )

        registry = self.tool_registry()
        executor = ToolExecutor(registry, policy, approver=approver, audit=audit)
        base_prompt = system_prompt(
            workspace=str(workspace.primary), custom_instructions=self.settings.custom_instructions
        )
        config = AgentConfig(model=model, system_prompt=base_prompt, max_turns=self.settings.max_turns)

        def build_subagent(agent: AgentType, depth: int) -> AgentRunner:
            # Interseccion con las herramientas del padre; sin crear mas al limite.
            names = [n for n in registry.names() if agent.tools is None or n in agent.tools]
            if depth >= MAX_DEPTH:
                names = [n for n in names if n not in SPAWN_TOOLS]
            child = ToolExecutor(registry.subset(names), policy, approver=approver, audit=audit)
            prompt = f"{agent.prompt}\n\n{base_prompt}"
            return AgentRunner(provider, child, AgentConfig(model=model, system_prompt=prompt))

        def subagent_context(parent: ToolContext, hub: SubagentHub) -> ToolContext:
            return ToolContext(
                workspace=parent.workspace,
                run_id=parent.run_id,
                conversation_id=parent.conversation_id,
                store=self.store,
                checkpoints=self.checkpoints,
                extras={"subagents": hub, "forge": self.forge},
            )

        hub = SubagentHub(
            build_runner=build_subagent,
            make_context=subagent_context,
            types=load_agent_types(self.home / "agents"),
        )
        ctx = ToolContext(
            workspace=workspace,
            store=self.store,
            checkpoints=self.checkpoints,
            extras={"subagents": hub, "forge": self.forge},
        )
        ctx.on_close.append(hub.close)
        return AgentRunner(provider, executor, config), ctx
