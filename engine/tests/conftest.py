from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from yarbis.permissions import Mode, WorkspaceGuard
from yarbis.providers.fake import FakeProvider
from yarbis.runtime import Overrides, Runtime
from yarbis.secrets import MemorySecretStore
from yarbis.tools.base import ToolContext


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    return root


@pytest.fixture
def ctx(workspace: Path) -> ToolContext:
    return ToolContext(workspace=WorkspaceGuard(workspace), run_id="run-test")


@pytest.fixture
async def make_runtime(tmp_path: Path, workspace: Path) -> AsyncIterator:
    runtimes: list[Runtime] = []

    async def factory(provider: FakeProvider | None = None, mode: Mode = Mode.ASK) -> Runtime:
        runtime = await Runtime.create(
            tmp_path / "home",
            secrets=MemorySecretStore(),
            overrides=Overrides(
                provider=provider or FakeProvider(), model="fake", mode=mode, workspace=workspace
            ),
        )
        runtimes.append(runtime)
        return runtime

    yield factory
    for runtime in runtimes:
        await runtime.close()
