"""Conversaciones largas: lo antiguo se resume para el modelo y el historial queda intacto."""

from __future__ import annotations

import httpx
import httpx2
import openai
import pytest
import respx

from yarbis.config import ProviderSettings
from yarbis.core.compaction import SUMMARY_SYSTEM, cut_index, message_tokens, total_tokens
from yarbis.core.messages import ImageBlock, Message, ToolResultBlock, ToolUseBlock
from yarbis.providers.base import (
    ContextOverflowError,
    ModelRequest,
    PTextDelta,
    PToolCall,
    PUsage,
    is_context_overflow,
)
from yarbis.providers.factory import DEFAULT_WINDOW, LOCAL_WINDOW, context_window
from yarbis.providers.fake import FakeProvider
from yarbis.providers.openai_compat import OpenAICompatProvider
from yarbis.secrets import MemorySecretStore


def tool_step(i: int, size: int) -> list[Message]:
    return [
        Message(role="assistant", content=[ToolUseBlock(id=f"c{i}", name="read_file")]),
        Message(role="user", content=[ToolResultBlock(tool_use_id=f"c{i}", content="x" * size)]),
    ]


def is_summary(req: ModelRequest) -> bool:
    return req.system == SUMMARY_SYSTEM


async def seed(runtime, turns=30, size=3000):
    conv = await runtime.store.create_conversation()
    for i in range(turns):
        await runtime.store.append_message(conv.id, Message.user(f"pregunta {i} " + "a" * size))
        await runtime.store.append_message(conv.id, Message.assistant(f"respuesta {i}"))
    return conv


async def ask(runtime, conv, text):
    run_id, _ = await runtime.runs.submit(conv.id, Message.user(text))
    return [e async for _, e in runtime.runs.subscribe(run_id)]


def test_cut_never_splits_a_tool_call():
    history = [Message.user("hola")]
    for i in range(6):
        history += tool_step(i, 700)
    for keep in range(0, total_tokens(history) + 50, 40):
        cut = cut_index(history, 0, keep)
        assert cut < len(history) and not history[cut].tool_results


def test_images_cost_a_fixed_amount():
    photo = Message(role="user", content=[ImageBlock(media_type="image/png", data="A" * 4_000_000)])
    assert message_tokens(photo) < 2000


async def test_long_conversation_is_summarized_once_and_kept(make_runtime):
    provider = FakeProvider(
        lambda r: [PTextDelta(text="RESUMEN: le gusta el azul" if is_summary(r) else "vale")]
    )
    runtime = await make_runtime(provider)
    runtime.overrides.context_window = 24_000
    conv = await seed(runtime)
    events = await ask(runtime, conv, "sigue")
    assert [e.status for e in events if e.type == "context.compacted"] == ["started", "done"]
    sent = provider.requests[-1].messages
    assert "RESUMEN: le gusta el azul" in sent[0].text and sent[-1].text == "sigue"
    assert total_tokens(sent) < 24_000
    assert len(await runtime.store.load_messages(conv.id)) == 62  # el historial no cambia

    # La siguiente vez se reutiliza el resumen guardado.
    before = len(provider.requests)
    events = await ask(runtime, conv, "otra")
    assert len(provider.requests) == before + 1
    assert "RESUMEN" in provider.requests[-1].messages[0].text


async def test_short_conversation_is_sent_whole(make_runtime):
    provider = FakeProvider()
    runtime = await make_runtime(provider)
    conv = await seed(runtime, turns=3, size=10)
    events = await ask(runtime, conv, "hola")
    assert not [e for e in events if e.type == "context.compacted"]
    assert len(provider.requests[-1].messages) == 7


async def test_editing_inside_the_summary_forgets_it(make_runtime):
    runtime = await make_runtime()
    conv = await seed(runtime, turns=3, size=5)
    await runtime.store.save_summary(conv.id, 4, "s")
    assert await runtime.store.get_summary(conv.id) == (4, "s")
    await runtime.store.pop_last_turn(conv.id)  # quita el 5 y el 6
    assert await runtime.store.get_summary(conv.id) == (4, "s")
    await runtime.store.pop_last_turn(conv.id)  # quita el 3 y el 4
    assert await runtime.store.get_summary(conv.id) is None
    await runtime.store.save_summary(conv.id, 2, "s")
    assert await runtime.store.delete_conversation(conv.id)


async def test_failed_summary_still_answers(make_runtime):
    def script(req):
        if is_summary(req):
            raise RuntimeError("sin red")
        return [PTextDelta(text="sigo")]

    provider = FakeProvider(script)
    runtime = await make_runtime(provider)
    runtime.overrides.context_window = 24_000
    conv = await seed(runtime)
    events = await ask(runtime, conv, "ultima")
    assert [e.status for e in events if e.type == "context.compacted"] == ["started", "failed"]
    assert events[-1].type == "run.finished"
    assert provider.requests[-1].messages[-1].text == "ultima"
    assert await runtime.store.get_summary(conv.id) is None  # se reintentara otro dia


async def test_overflow_error_compacts_and_retries_once(make_runtime):
    def script(req):
        if is_summary(req):
            return [PTextDelta(text="corto")]
        if total_tokens(req.messages) > 15_000:
            raise ContextOverflowError("no cabe")
        return [PTextDelta(text="ahora si")]

    provider = FakeProvider(script)
    runtime = await make_runtime(provider)  # cree que caben 100 000
    conv = await seed(runtime, turns=20)
    events = await ask(runtime, conv, "x")
    assert events[-1].type == "run.finished"
    assert (await runtime.store.load_messages(conv.id))[-1].text == "ahora si"

    always = FakeProvider(lambda _r: (_ for _ in ()).throw(ContextOverflowError("no cabe")))
    runtime.overrides.provider = always
    events = await ask(runtime, conv, "y")
    assert events[-1].type == "run.failed"


async def test_long_agentic_run_keeps_the_request(make_runtime, workspace):
    (workspace / "g.txt").write_text("dato " * 2500, encoding="utf-8")
    steps = 0

    def script(req):
        nonlocal steps
        if is_summary(req):
            return [PTextDelta(text="leyo el fichero")]
        assert total_tokens(req.messages) < 16_000
        steps += 1
        if steps > 14:
            return [PTextDelta(text="fin"), PUsage(input_tokens=9000)]
        return [
            PToolCall(id=f"r{steps}", name="read_file", input={"path": "g.txt"}),
            PUsage(input_tokens=total_tokens(req.messages)),
        ]

    provider = FakeProvider(script)
    runtime = await make_runtime(provider)
    runtime.overrides.context_window = 20_000
    conv = await runtime.store.create_conversation()
    events = await ask(runtime, conv, "revisa g.txt y NO borres nada")
    assert events[-1].type == "run.finished", events[-1]
    assert any(e.type == "context.compacted" for e in events)
    assert "NO borres nada" in "".join(m.text for m in provider.requests[-1].messages)


OLLAMA = ProviderSettings(id="o", kind="openai_compat", base_url="http://localhost:11434/v1")


async def test_window_detection():
    secrets = MemorySecretStore()
    other = ProviderSettings(id="x", kind="openai_compat", base_url="https://openrouter.ai/api/v1")
    assert await context_window(other, secrets, "m") == DEFAULT_WINDOW
    assert await context_window(other.model_copy(update={"context_tokens": 5000}), secrets, "m") == 5000
    with respx.mock(assert_all_called=False) as router:
        ps = router.get("http://localhost:11434/api/ps").respond(json={"models": []})
        router.post("http://localhost:11434/api/show").respond(
            json={"model_info": {"qwen3.context_length": 262_144}}
        )
        assert await context_window(OLLAMA, secrets, "m") == LOCAL_WINDOW
        ps.respond(json={"models": [{"name": "m", "context_length": 8192}]})
        assert await context_window(OLLAMA, secrets, "m") == 8192
    with respx.mock() as router:
        router.route().mock(side_effect=httpx.ConnectError("no"))
        assert await context_window(OLLAMA, secrets, "m") == LOCAL_WINDOW


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        ("This model's maximum context length is 8192 tokens", True),
        ("prompt is too long: 210000 tokens > 200000 maximum", True),
        ("input exceeds the context window", True),
        ("invalid tool schema", False),
        ("max_tokens must be positive", False),
    ],
)
def test_overflow_messages(detail, expected):
    assert is_context_overflow(detail) is expected


async def test_provider_reports_overflow():
    def handler(_request):
        error = {"message": "maximum context length is 8192", "code": "context_length_exceeded"}
        return httpx2.Response(400, json={"error": error})

    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    client = openai.AsyncOpenAI(
        base_url="http://x.test/v1", api_key="k", http_client=http_client, max_retries=0
    )
    provider = OpenAICompatProvider(name="x", client=client)
    with pytest.raises(ContextOverflowError):
        async for _ in provider.stream(ModelRequest(model="m", messages=[Message.user("a")])):
            pass


async def test_small_windows_keep_shrinking_after_an_overflow():
    from yarbis.core.compaction import Compactor

    async def window():
        return 100_000

    compactor = Compactor(FakeProvider(lambda _r: [PTextDelta(text="corto")]), "m", window)
    history = [m for _ in range(12) for m in (Message.user("u" * 500), Message.assistant("a" * 500))]
    assert await compactor.plan(history, "", []) == 0  # cree que cabe: unos 3 500 tokens
    compactor.overflowed()
    count = await compactor.plan(history, "", [])
    assert count > 0
    assert await compactor.compact(history, count, "", [])
    assert total_tokens(await compactor.fit(history, "", [])) < 2_000
