"""`yarbis import-legacy`: trae lo util del `state.json` de Yarbis 0.x.

Importa como recuerdos el perfil, las notas y las tareas pendientes. El
historial de chat pasa a una conversacion, y los modelos y hosts de los
proveedores a los ajustes. Las claves en texto plano se mueven al keyring;
las referencias `cred-...` del almacen antiguo no se pueden leer desde aqui
y se avisa de ellas. Es idempotente: marca lo importado en los ajustes.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from yarbis.core.messages import Message
from yarbis.runtime import Runtime

IMPORT_MARK = "legacy_import"


class ImportReport(BaseModel):
    memories: int = 0
    messages: int = 0
    conversation_id: str | None = None
    providers: list[str] = []
    secrets: list[str] = []
    warnings: list[str] = []
    skipped: bool = False


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _profile_facts(profile: Any) -> list[str]:
    if not isinstance(profile, dict):
        return []
    facts: list[str] = []
    labels = {
        "name": "El usuario se llama",
        "role": "Rol del usuario:",
        "timezone": "Zona horaria del usuario:",
    }
    for key, label in labels.items():
        if value := _text(profile.get(key)):
            facts.append(f"{label} {value}")
    for key, label in (("preferences", "Preferencia:"), ("constraints", "Restriccion:")):
        raw = profile.get(key)
        items = raw if isinstance(raw, list) else [raw]
        facts.extend(f"{label} {_text(i)}" for i in items if _text(i))
    return facts


async def import_legacy(runtime: Runtime, state_path: Path, *, force: bool = False) -> ImportReport:
    raw = await asyncio.to_thread(state_path.read_bytes)
    digest = hashlib.sha256(raw).hexdigest()
    done = await runtime.store.get_setting(IMPORT_MARK, {})
    if not force and isinstance(done, dict) and digest in done.get("imported", []):
        return ImportReport(skipped=True)
    state = json.loads(raw.decode("utf-8"))
    if not isinstance(state, dict):
        raise ValueError("state.json no contiene un objeto")
    report = ImportReport()

    for fact in _profile_facts(state.get("profile")):
        await runtime.store.add_memory(fact, ["perfil", "legacy"], source="legacy")
        report.memories += 1

    for note in state.get("notes", []) or []:
        if not isinstance(note, dict):
            continue
        content = _text(note.get("content"))
        title = _text(note.get("title"))
        if not content and not title:
            continue
        tags = (
            [t for t in note.get("tags", []) if isinstance(t, str)]
            if isinstance(note.get("tags"), list)
            else []
        )
        if category := _text(note.get("category")):
            tags.append(category)
        body = f"{title}: {content}" if title and content and title not in content else content or title
        await runtime.store.add_memory(body, [*tags, "legacy"], source="legacy")
        report.memories += 1

    for task in state.get("tasks", []) or []:
        if not isinstance(task, dict) or _text(task.get("status")) in {"done", "completed", "cancelled"}:
            continue
        if title := _text(task.get("title")):
            details = _text(task.get("details"))
            await runtime.store.add_memory(
                f"Tarea pendiente: {title}" + (f" ({details})" if details else ""),
                ["tarea", "legacy"],
                "legacy",
            )
            report.memories += 1

    history = [m for m in state.get("messages", []) or [] if isinstance(m, dict)]
    chat = [(m.get("role"), _text(m.get("content"))) for m in history]
    chat = [(role, text) for role, text in chat if role in {"user", "assistant"} and text]
    if chat:
        conv = await runtime.store.create_conversation("Historial importado de Yarbis 0.x")
        report.conversation_id = conv.id
        for role, text in chat:
            message = Message.user(text) if role == "user" else Message.assistant(text)
            await runtime.store.append_message(conv.id, message)
            report.messages += 1

    _import_providers(runtime, state.get("model_provider"), report)
    await runtime.save_settings()

    marks = done.get("imported", []) if isinstance(done, dict) else []
    await runtime.store.set_setting(IMPORT_MARK, {"imported": [*marks, digest]})
    return report


_LEGACY_TO_NEW = {"ollama": "ollama", "puter": "puter"}


def _import_providers(runtime: Runtime, block: Any, report: ImportReport) -> None:
    if not isinstance(block, dict):
        return
    settings = runtime.settings
    for legacy_id, new_id in _LEGACY_TO_NEW.items():
        cfg = block.get(legacy_id)
        if not isinstance(cfg, dict):
            continue
        try:
            provider = settings.provider(new_id)
        except KeyError:
            continue
        if model := _text(cfg.get("model")):
            provider.default_model = model
        host = _text(cfg.get("host"))
        if host and new_id == "puter":
            provider.base_url = host.rstrip("/")
        elif host and new_id == "ollama":
            provider.base_url = host.rstrip("/") + ("" if host.rstrip("/").endswith("/v1") else "/v1")
        report.providers.append(new_id)
        key = _text(cfg.get("api_key"))
        if key and provider.secret_name:
            if key.startswith("cred-"):
                report.warnings.append(
                    f"La clave de {new_id} estaba en el almacen antiguo: configurala en Ajustes."
                )
            else:
                runtime.secrets.set(provider.secret_name, key)
                report.secrets.append(provider.secret_name)
    default = _text(block.get("default"))
    if default in _LEGACY_TO_NEW:
        settings.default_provider = _LEGACY_TO_NEW[default]
