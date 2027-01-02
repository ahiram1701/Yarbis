from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from yarbis.core.messages import Message
from yarbis.forge import Capabilities, ForgeError, ForgeStore, static_check
from yarbis.forge.sandbox import SandboxPolicy, run_sandboxed
from yarbis.permissions import Mode
from yarbis.providers.base import ModelRequest, PTextDelta, PToolCall
from yarbis.providers.fake import FakeProvider
from yarbis.tools.base import ToolError

GOOD_CODE = "def run(text: str) -> str:\n    return text.upper()\n"
GOOD_TESTS = "from tool import run\n\ndef test_upper():\n    assert run(text='ab') == 'AB'\n"
PARAMS = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


async def propose(store: ForgeStore, code: str = GOOD_CODE, tests: str = GOOD_TESTS, **caps):
    capabilities = Capabilities(**caps)
    return await store.propose(
        name="shout",
        description="Pasa texto a mayusculas",
        parameters=PARAMS,
        code=code,
        test_code=tests,
        capabilities=capabilities,
        policy=SandboxPolicy(network=capabilities.network, subprocess=capabilities.subprocess),
    )


def test_static_check_blocks_dangerous_code():
    caps = Capabilities()
    assert static_check(GOOD_CODE, caps) == []
    assert any("subprocess" in p for p in static_check("import subprocess\ndef run(): pass", caps))
    assert any("socket" in p for p in static_check("import socket\ndef run(): pass", caps))
    assert static_check("import socket\ndef run(): pass", Capabilities(network=["x.com"])) == []
    assert any("eval" in p for p in static_check("def run():\n    return eval('1')", caps))
    assert any(
        "__subclasses__" in p for p in static_check("def run():\n    ().__class__.__subclasses__()", caps)
    )
    assert any("run(" in p for p in static_check("x = 1", caps))
    assert any("sintaxis" in p for p in static_check("def run(:", caps))


async def test_lifecycle_quarantine_approve_revoke(tmp_path: Path):
    store = ForgeStore(tmp_path)
    entry = await propose(store)
    assert entry.status == "quarantined", entry.checks
    assert entry.tests == [{"name": "test_upper", "ok": True}]
    assert store.approved() == []
    with pytest.raises(ForgeError):
        store.set_status("shout", 1, "quarantined")  # transicion no permitida
    store.set_status("shout", 1, "revoked")
    with pytest.raises(ForgeError):
        store.set_status("shout", 1, "approved")  # revocada no vuelve
    store2 = ForgeStore(tmp_path)
    second = await propose(store2)
    assert second.version == 2
    assert store2.set_status("shout", 2, "approved").approved_at is not None
    assert [e.version for e in store2.approved()] == [2]
    assert store2.get("shout").code == GOOD_CODE
    store2.set_status("shout", 2, "revoked")
    assert store2.approved() == []


async def test_failing_tests_stay_draft(tmp_path: Path):
    entry = await propose(
        ForgeStore(tmp_path), tests="from tool import run\n\ndef test_x():\n    assert run(text='a') == 'z'\n"
    )
    assert entry.status == "draft"
    assert entry.tests[0]["ok"] is False and "AssertionError" in entry.tests[0]["error"]


async def test_invalid_name(tmp_path: Path):
    with pytest.raises(ForgeError):
        await ForgeStore(tmp_path).propose(
            name="../evil", description="xxxxxxxxxx", parameters=PARAMS, code=GOOD_CODE,
            test_code=GOOD_TESTS, capabilities=Capabilities(), policy=SandboxPolicy(),
        )  # fmt: skip


def write_tool(folder: Path, code: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "tool.py").write_text(code, encoding="utf-8")
    return folder


async def test_runtime_guard_blocks_files_network_and_processes(tmp_path: Path):
    secret = tmp_path / "secret.txt"
    secret.write_text("no")
    allowed = tmp_path / "out"
    allowed.mkdir()
    folder = write_tool(
        tmp_path / "t",
        "import importlib\n"
        "def run(what: str):\n"
        "    if what == 'read':\n"
        f"        return open({str(secret)!r}).read()\n"
        "    if what == 'write':\n"
        f"        open({str(allowed / 'ok.txt')!r}, 'w').write('si')\n"
        "        return 'escrito'\n"
        "    if what == 'net':\n"
        "        return str(importlib.import_module('socket'))\n"
        "    if what == 'proc':\n"
        "        return str(importlib.import_module('os').system('echo hi'))\n",
    )
    policy = SandboxPolicy(write=[str(allowed)], timeout=30)

    async def call(what: str):
        return await run_sandboxed(folder, {"mode": "call", "args": {"what": what}}, policy)

    read = await call("read")
    assert not read["ok"] and "Lectura no permitida" in read["error"]
    assert (await call("write"))["result"] == "escrito"
    assert (allowed / "ok.txt").read_text() == "si"
    net = await call("net")
    assert not net["ok"] and "socket" in net["error"]
    proc = await call("proc")
    assert not proc["ok"] and "procesos" in proc["error"]


async def test_timeout(tmp_path: Path):
    from yarbis.forge.sandbox import SandboxError

    folder = write_tool(tmp_path / "t", "def run():\n    while True:\n        pass\n")
    with pytest.raises(SandboxError, match="tardo"):
        await run_sandboxed(folder, {"mode": "call", "args": {}}, SandboxPolicy(timeout=2))


async def test_agent_forges_tool_and_uses_it_after_approval(make_runtime):
    def script(request: ModelRequest):
        last = request.messages[-1]
        names = {t.name for t in request.tools}
        if last.tool_results:
            return [PTextDelta(text=last.tool_results[0].content)]
        if "forged_shout" in names:
            return [PToolCall(id="u", name="forged_shout", input={"text": "hola"})]
        args = {"name": "shout", "description": "Pasa texto a mayusculas", "parameters": PARAMS,
                "code": GOOD_CODE, "tests": GOOD_TESTS}  # fmt: skip
        return [PToolCall(id="f", name="forge_propose_tool", input=args)]

    runtime = await make_runtime(FakeProvider(script))
    conv = await runtime.store.create_conversation()
    run_id = await runtime.runs.start(conv.id, Message.user("crea una herramienta"))
    await runtime.runs.wait(run_id)
    messages = await runtime.store.load_messages(conv.id)
    assert "CUARENTENA" in messages[-1].text
    assert "forged_shout" not in runtime.tool_registry().names()

    runtime.forge.set_status("shout", 1, "approved")
    assert "forged_shout" in runtime.tool_registry().names()
    run_id = await runtime.runs.start(conv.id, Message.user("usala"))
    await runtime.runs.wait(run_id)
    messages = await runtime.store.load_messages(conv.id)
    assert messages[-1].text.startswith("HOLA")


def test_native_policy_grants_only_what_is_needed(tmp_path: Path):
    from yarbis.forge.sandbox import RUNNER, _native_policy

    policy = SandboxPolicy(network=["api.example.com"], read=["/datos"], write=["/salida"], memory_mb=256)
    native = _native_policy(policy, tmp_path / "tool", tmp_path / "scratch", sys.executable)
    assert native["network"] is True
    assert native["max_processes"] == 1
    assert native["memory_mb"] == 256
    assert str(tmp_path / "tool") in native["read"] and str(RUNNER.parent) in native["read"]
    assert native["write"] == ["/salida", str(tmp_path / "scratch")]
    assert sys.prefix in native["exec"]
    assert (
        _native_policy(SandboxPolicy(subprocess=True), tmp_path, tmp_path, sys.executable)["max_processes"]
        == 0
    )


def test_runner_gets_the_resolved_interpreter(monkeypatch: pytest.MonkeyPatch):
    """El prefijo de los Python de uv es un junction que el AppContainer no puede resolver."""
    from yarbis.forge import sandbox

    monkeypatch.setattr(sandbox.sys, "base_prefix", "/python-3.15")
    monkeypatch.setattr(sandbox.os.path, "realpath", lambda p: "/python-3.15.3" if p == "/python-3.15" else p)
    assert "/python-3.15.3" in SandboxPolicy().for_runner()["runtime"]


def test_missing_native_sandbox_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from yarbis.forge import sandbox

    monkeypatch.setenv("YARBIS_SANDBOX", str(tmp_path / "no-existe"))
    sandbox.native_sandbox.cache_clear()
    try:
        assert sandbox.native_sandbox() is None
        assert "native" not in sandbox.describe_backend()
    finally:
        monkeypatch.undo()
        sandbox.native_sandbox.cache_clear()


@pytest.mark.skipif(not os.environ.get("YARBIS_SANDBOX"), reason="sin yarbis-sandbox compilado")
def test_native_sandbox_is_used_when_available():
    from yarbis.forge.sandbox import describe_backend

    backend = describe_backend()
    assert backend["native"] is True and backend["os_isolation"] is True
    assert backend["backend"] in {"appcontainer", "landlock", "seatbelt"}


async def run_code(tmp_path: Path, code: str, **policy):
    folder = write_tool(tmp_path / "t", code)
    return await run_sandboxed(folder, {"mode": "call", "args": {}}, SandboxPolicy(timeout=30, **policy))


async def test_tempfile_works_without_capabilities(tmp_path: Path):
    reply = await run_code(
        tmp_path,
        "import os, tempfile\n"
        "def run():\n"
        "    with tempfile.TemporaryFile() as f:\n"
        "        f.write(b'x')\n"
        "    with tempfile.TemporaryDirectory() as d:\n"
        "        path = os.path.join(d, 'a.txt')\n"
        "        with open(path, 'w') as f:\n"
        "            f.write('hola')\n"
        "        with open(path) as f:\n"
        "            return f.read()\n",
    )
    assert reply.get("result") == "hola", reply


@pytest.mark.parametrize(
    "action", ["os.replace(src, dst)", "os.link(dst, src + '2')", "os.symlink(dst, src + '2')"]
)
async def test_temp_folder_is_not_a_way_out(tmp_path: Path, action: str):
    outside = tmp_path / "fuera.txt"
    outside.write_text("original")
    reply = await run_code(
        tmp_path,
        "import os, tempfile\n"
        "def run():\n"
        "    src = os.path.join(tempfile.gettempdir(), 'a.txt')\n"
        f"    dst = {str(outside)!r}\n"
        "    with open(src, 'w') as f:\n"
        "        f.write('cambiado')\n"
        f"    {action}\n",
    )
    assert not reply["ok"] and "Modificacion no permitida" in reply["error"], reply
    assert outside.read_text() == "original"


def icacls(path: Path, *args: str) -> bytes:
    import subprocess

    return subprocess.run(["icacls", str(path), *args], capture_output=True, check=True).stdout  # noqa: S603, S607


@pytest.mark.skipif(sys.platform != "win32", reason="ACL de Windows")
async def test_private_folders_outside_temp_stay_private(tmp_path: Path):
    shared = tmp_path / "compartida"
    shared.mkdir()
    # Un permiso heredable propio: el de la carpeta temporal del sistema varia (en CI no hay).
    icacls(shared, "/grant", "*S-1-1-0:(OI)(CI)R")
    for name, mode in (("privada", 0o700), ("normal", 0o777)):
        code = f"import os\ndef run():\n    os.mkdir({str(shared / name)!r}, {mode})\n    return 'ok'\n"
        reply = await run_code(tmp_path / name, code, write=[str(shared)])
        assert reply.get("result") == "ok", reply

    assert b"(I)" in icacls(shared / "normal")
    assert b"(I)" not in icacls(shared / "privada")


async def test_subprocess_only_with_capability(tmp_path: Path):
    command = ["cmd", "/c", "echo hola"] if sys.platform == "win32" else ["/bin/echo", "hola"]
    code = (
        "def run():\n"
        "    import subprocess\n"
        f"    return subprocess.run({command!r}, capture_output=True, text=True).stdout\n"
    )
    allowed = await run_code(tmp_path, code, subprocess=True)
    assert allowed.get("result", "").strip() == "hola", allowed
    denied = await run_code(tmp_path, code)
    assert not denied["ok"], denied


@pytest.mark.skipif(sys.platform != "win32", reason="named pipes de Windows")
async def test_named_pipes_are_blocked(tmp_path: Path):
    from multiprocessing.connection import Listener

    address = rf"\\.\pipe\yarbis-test-{os.getpid()}"
    with Listener(address, family="AF_PIPE"):
        reply = await run_code(tmp_path, f"def run():\n    open({address!r}, 'r+b', buffering=0)\n")
    assert not reply["ok"] and "no permitida" in reply["error"], reply


@pytest.mark.parametrize("tests_pass", [True, False])
async def test_full_mode_approves_only_what_passes_its_tests(make_runtime, tests_pass):
    runtime = await make_runtime(mode=Mode.FULL)
    conv = await runtime.store.create_conversation()
    _, ctx = await runtime._runner_factory(conv.id, None)  # type: ignore[arg-type]
    definition = runtime.tool_registry().get("forge_propose_tool")
    assert definition
    tests = GOOD_TESTS if tests_pass else "def test_mal():\n    assert False\n"
    args = definition.args_model.model_validate(
        {
            "name": "shout",
            "description": "Pasa texto a mayusculas",
            "parameters": PARAMS,
            "code": GOOD_CODE,
            "tests": tests,
        }
    )
    if tests_pass:
        assert "APROBADA" in str(await definition.call(args, ctx))
    else:
        with pytest.raises(ToolError):
            await definition.call(args, ctx)
    assert ("forged_shout" in runtime.tool_registry().names()) is tests_pass
