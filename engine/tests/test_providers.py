from __future__ import annotations

import json

import httpx
import httpx2
import openai
import pytest
import respx

from yarbis.core.messages import ImageBlock, Message, TextBlock, ToolResultBlock, ToolUseBlock
from yarbis.providers.base import (
    ModelRequest,
    ProviderError,
    PStop,
    PTextDelta,
    PThinkingDelta,
    PToolCall,
    PUsage,
)
from yarbis.providers.openai_compat import OpenAICompatProvider
from yarbis.providers.openai_format import message_from_openai, parse_tool_arguments, to_openai_messages
from yarbis.providers.puter import PuterProvider


def _sse(chunks: list[dict]) -> str:
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    return "".join(lines) + "data: [DONE]\n\n"


def _chunk(delta: dict, finish: str | None = None, usage: dict | None = None) -> dict:
    return {
        "id": "c1",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}] if delta is not None else [],
        **({"usage": usage} if usage else {}),
    }


def mock_openai(handler) -> OpenAICompatProvider:
    """openai 3.x usa httpx2 (respx no lo intercepta): se inyecta un transporte simulado."""
    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    client = openai.AsyncOpenAI(
        base_url="http://ollama.test/v1", api_key="x", http_client=http_client, max_retries=0
    )
    return OpenAICompatProvider(client=client)


async def collect(provider, request: ModelRequest) -> list:
    return [event async for event in provider.stream(request)]


class TestOpenAIFormat:
    def test_roundtrip_of_tool_exchange(self):
        messages = [
            Message.user("lista"),
            Message(
                role="assistant",
                content=[TextBlock(text="voy"), ToolUseBlock(id="t1", name="list_dir", input={"path": "."})],
            ),
            Message(role="user", content=[ToolResultBlock(tool_use_id="t1", content="a.txt", is_error=True)]),
        ]
        out = to_openai_messages("sistema", messages)
        assert out[0] == {"role": "system", "content": "sistema"}
        assert out[1] == {"role": "user", "content": "lista"}
        assert out[2]["tool_calls"][0]["function"] == {"name": "list_dir", "arguments": '{"path": "."}'}
        assert out[3] == {"role": "tool", "tool_call_id": "t1", "content": "ERROR: a.txt"}

    def test_images_become_content_parts(self):
        msg = Message(
            role="user", content=[TextBlock(text="mira"), ImageBlock(media_type="image/png", data="AAA")]
        )
        out = to_openai_messages("", [msg])
        assert out[0]["content"][1]["image_url"]["url"] == "data:image/png;base64,AAA"

    def test_parse_arguments(self):
        assert parse_tool_arguments('{"a": 1}') == {"a": 1}
        assert parse_tool_arguments("") == {}
        assert "__invalid_json__" in parse_tool_arguments("{roto")

    def test_message_from_openai(self):
        msg = message_from_openai(
            {
                "content": "hola",
                "reasoning": "pienso",
                "tool_calls": [{"id": "x", "function": {"name": "grep", "arguments": '{"pattern": "a"}'}}],
            }
        )
        assert msg.text == "hola"
        assert msg.tool_uses[0].input == {"pattern": "a"}
        assert msg.content[0].type == "thinking"


class TestOpenAICompat:
    async def test_streams_text_tool_calls_and_usage(self):
        chunks = [
            _chunk({"role": "assistant", "reasoning": "mmm"}),
            _chunk({"content": "Hola "}),
            _chunk({"content": "mundo"}),
            _chunk(
                {
                    "tool_calls": [
                        {"index": 0, "id": "call_1", "function": {"name": "grep", "arguments": '{"pat'}}
                    ]
                }
            ),
            _chunk({"tool_calls": [{"index": 0, "function": {"arguments": 'tern": "x"}'}}]}),
            _chunk({}, finish="tool_calls"),
            _chunk(None, usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}),
        ]
        sent: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            sent.append(request)
            return httpx2.Response(200, text=_sse(chunks), headers={"content-type": "text/event-stream"})

        provider = mock_openai(handler)
        events = await collect(provider, ModelRequest(model="qwen", messages=[Message.user("hola")]))

        assert [e.text for e in events if isinstance(e, PTextDelta)] == ["Hola ", "mundo"]
        assert any(isinstance(e, PThinkingDelta) and e.text == "mmm" for e in events)
        assert next(e for e in events if isinstance(e, PToolCall)).input == {"pattern": "x"}
        assert any(isinstance(e, PUsage) and e.input_tokens == 10 for e in events)
        assert events[-1] == PStop(reason="tool_use")
        assert sent[0].url.path == "/v1/chat/completions"
        body = json.loads(sent[0].content)
        assert body["stream"] is True and body["model"] == "qwen"

    async def test_http_error_becomes_provider_error(self):
        provider = mock_openai(
            lambda _req: httpx2.Response(404, json={"error": {"message": "model not found"}})
        )
        with pytest.raises(ProviderError, match="«nada» no esta disponible"):
            await collect(provider, ModelRequest(model="nada", messages=[Message.user("x")]))


class TestPuter:
    @respx.mock
    async def test_sends_secret_and_parses_tool_calls(self):
        route = respx.post("https://worker.test/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "message": {
                        "content": "ok",
                        "tool_calls": [{"id": "t", "function": {"name": "list_dir", "arguments": "{}"}}],
                    }
                },
            )
        )
        provider = PuterProvider(worker_url="https://worker.test/", secret="s3cr3t")
        events = await collect(provider, ModelRequest(model="gpt", messages=[Message.user("x")]))
        assert route.calls[0].request.headers["X-Puter-Secret"] == "s3cr3t"
        assert isinstance(events[0], PTextDelta)
        assert isinstance(events[1], PToolCall)
        assert events[-1] == PStop(reason="tool_use")

    @respx.mock
    async def test_unauthorized(self):
        respx.post("https://worker.test/chat").mock(
            return_value=httpx.Response(401, json={"error": "unauthorized"})
        )
        provider = PuterProvider(worker_url="https://worker.test", secret="mal")
        with pytest.raises(ProviderError, match="secreto"):
            await collect(provider, ModelRequest(model="gpt", messages=[Message.user("x")]))

    async def test_connection_error_becomes_provider_error(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ConnectError("rechazada", request=request)

        with pytest.raises(ProviderError, match="conectar"):
            await collect(mock_openai(handler), ModelRequest(model="m", messages=[Message.user("x")]))
