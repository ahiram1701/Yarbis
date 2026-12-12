from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Annotated

import httpx
import pytest
import respx
from pydantic import Field

from yarbis.core.events import Event, PermissionRequested, ToolCallFinished, ToolCallStarted
from yarbis.core.messages import ToolUseBlock
from yarbis.permissions import Mode, PermissionPolicy, Risk
from yarbis.tools.base import ToolContext, ToolRegistry, tool
from yarbis.tools.builtin import builtin_registry
from yarbis.tools.builtin.web import html_to_text
from yarbis.tools.executor import PermissionAnswer, ToolExecutor, truncate_output


async def run_calls(
    executor: ToolExecutor, ctx: ToolContext, *calls: ToolUseBlock
) -> tuple[list, list[Event]]:
    events: list[Event] = []

    async def emit(event: Event) -> None:
        events.append(event)

    results = await executor.execute(list(calls), ctx, emit)
    return results, events


def call(name: str, **args) -> ToolUseBlock:
    return ToolUseBlock(id=f"c-{name}-{len(args)}", name=name, input=args)


class TestDecorator:
    def test_schema_has_descriptions_and_excludes_ctx(self):
        spec = builtin_registry().get("read_file").spec()
        props = spec.input_schema["properties"]
        assert set(props) == {"path", "offset", "limit"}
        assert "workspace" in props["path"]["description"]
        assert spec.input_schema["required"] == ["path"]
        assert spec.description.startswith("Lee un archivo")

    def test_read_tools_are_concurrency_safe_by_default(self):
        registry = builtin_registry()
        assert registry.get("read_file").concurrency_safe
        assert not registry.get("write_file").concurrency_safe

    def test_duplicate_registration_fails(self):
        registry = builtin_registry()
        with pytest.raises(ValueError, match="duplicada"):
            registry.register(registry.get("grep"))


class TestExecutor:
    async def test_unknown_tool_and_invalid_args_are_errors(self, ctx):
        executor = ToolExecutor(builtin_registry(), PermissionPolicy(mode=Mode.AUTO))
        results, _ = await run_calls(executor, ctx, call("nope"), call("read_file", offset=1))
        assert results[0].is_error and "desconocida" in results[0].content
        assert results[1].is_error and "invalidos" in results[1].content

    async def test_ask_mode_requests_permission_and_respects_denial(self, ctx, workspace):
        asked: list[PermissionRequested] = []

        async def approver(request: PermissionRequested) -> PermissionAnswer:
            asked.append(request)
            return PermissionAnswer(allowed=False)

        executor = ToolExecutor(builtin_registry(), PermissionPolicy(mode=Mode.ASK), approver=approver)
        results, events = await run_calls(executor, ctx, call("write_file", path="a.txt", content="hola"))
        assert asked and asked[0].tool == "write_file"
        assert results[0].is_error and "denegado" in results[0].content
        assert not (workspace / "a.txt").exists()
        assert [type(e) for e in events][:2] == [ToolCallStarted, PermissionRequested]

    async def test_remember_adds_allow_rule(self, ctx):
        calls_seen = 0

        async def approver(_request: PermissionRequested) -> PermissionAnswer:
            nonlocal calls_seen
            calls_seen += 1
            return PermissionAnswer(allowed=True, remember=True)

        executor = ToolExecutor(builtin_registry(), PermissionPolicy(mode=Mode.ASK), approver=approver)
        for _ in range(2):
            results, _ = await run_calls(executor, ctx, call("write_file", path="a.txt", content="x"))
            assert not results[0].is_error
        assert calls_seen == 1

    async def test_plan_mode_denies_writes_without_asking(self, ctx):
        executor = ToolExecutor(builtin_registry(), PermissionPolicy(mode=Mode.PLAN))
        results, events = await run_calls(executor, ctx, call("write_file", path="a.txt", content="x"))
        assert results[0].is_error and "modo plan" in results[0].content
        assert not any(isinstance(e, PermissionRequested) for e in events)

    async def test_timeout_and_exception_become_errors(self, ctx):
        @tool(risk=Risk.READ, timeout=0.05)
        async def slow() -> str:
            """Lenta."""
            await asyncio.sleep(1)
            return "nunca"

        @tool(risk=Risk.READ)
        def boom() -> str:
            """Falla."""
            raise RuntimeError("kaput")

        executor = ToolExecutor(ToolRegistry([slow, boom]), PermissionPolicy(mode=Mode.AUTO))
        results, _ = await run_calls(executor, ctx, call("slow"), call("boom"))
        assert "tiempo limite" in results[0].content
        assert "kaput" in results[1].content

    async def test_concurrency_safe_calls_run_in_parallel(self, ctx):
        running = 0
        peak = 0

        @tool(risk=Risk.READ)
        async def probe(n: Annotated[int, Field()]) -> str:
            """Sonda."""
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.05)
            running -= 1
            return str(n)

        executor = ToolExecutor(ToolRegistry([probe]), PermissionPolicy(mode=Mode.AUTO))
        calls = [ToolUseBlock(id=f"p{i}", name="probe", input={"n": i}) for i in range(4)]
        results, _ = await run_calls(executor, ctx, *calls)
        assert [r.content for r in results] == ["0", "1", "2", "3"]
        assert peak == 4

    async def test_outside_workspace_path_is_rejected(self, ctx):
        executor = ToolExecutor(builtin_registry(), PermissionPolicy(mode=Mode.AUTO))
        results, _ = await run_calls(executor, ctx, call("read_file", path="../secreto.txt"))
        assert results[0].is_error and "fuera del workspace" in results[0].content

    def test_truncate_output(self):
        text = "a" * 100 + "b" * 100
        out = truncate_output(text, limit=60)
        assert out.startswith("a" * 40) and out.endswith("b" * 20) and "omitidos" in out


class TestBuiltins:
    async def _run(self, ctx, name, **args):
        async def allow(_request: PermissionRequested) -> PermissionAnswer:
            return PermissionAnswer(allowed=True)

        # web_fetch es "external": incluso en modo auto pide aprobacion.
        executor = ToolExecutor(builtin_registry(), PermissionPolicy(mode=Mode.AUTO), approver=allow)
        results, events = await run_calls(executor, ctx, call(name, **args))
        finished = [e for e in events if isinstance(e, ToolCallFinished)]
        assert finished and finished[0].name == name
        return results[0]

    async def test_write_read_edit_cycle(self, ctx, workspace: Path):
        assert not (await self._run(ctx, "write_file", path="src/app.py", content="x = 1\ny = 2\n")).is_error
        read = await self._run(ctx, "read_file", path="src/app.py")
        assert "1\tx = 1" in read.content
        edit = await self._run(ctx, "edit_file", path="src/app.py", old_text="y = 2", new_text="y = 3")
        assert not edit.is_error
        assert (workspace / "src" / "app.py").read_text() == "x = 1\ny = 3\n"
        missing = await self._run(ctx, "edit_file", path="src/app.py", old_text="zzz", new_text="q")
        assert missing.is_error

    async def test_list_glob_grep(self, ctx, workspace: Path):
        (workspace / "pkg").mkdir()
        (workspace / "pkg" / "a.py").write_text("def hola():\n    return 1\n")
        (workspace / "b.txt").write_text("nada\n")
        assert "pkg/" in (await self._run(ctx, "list_dir")).content
        assert (await self._run(ctx, "glob_files", pattern="**/*.py")).content == "pkg/a.py"
        grep = await self._run(ctx, "grep", pattern=r"def \w+")
        assert "pkg/a.py:1:" in grep.content

    async def test_shell_runs_in_workspace(self, ctx, workspace: Path):
        command = "Get-Location | Select-Object -ExpandProperty Path" if sys.platform == "win32" else "pwd"
        result = await self._run(ctx, "shell", command=command)
        assert workspace.name in result.content
        assert "[exit code: 0]" in result.content

    async def test_shell_timeout_kills_process(self, ctx):
        command = "Start-Sleep -Seconds 30" if sys.platform == "win32" else "sleep 30"
        result = await self._run(ctx, "shell", command=command, timeout_seconds=1)
        assert "tiempo agotado" in result.content

    @respx.mock
    async def test_web_fetch_converts_html(self, ctx):
        respx.get("https://ejemplo.test/doc").mock(
            return_value=httpx.Response(
                200,
                html="<html><script>malo()</script><h1>Titulo</h1><p>Hola <b>mundo</b></p></html>",
            )
        )
        result = await self._run(ctx, "web_fetch", url="https://ejemplo.test/doc")
        assert "Titulo" in result.content and "Hola mundo" in result.content
        assert "malo" not in result.content

    def test_html_to_text_collapses_whitespace(self):
        assert html_to_text("<p>a   b</p>\n\n\n<p>c</p>") == "a b\n\nc"
