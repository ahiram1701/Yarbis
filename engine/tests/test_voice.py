"""Voz: transcribir, hablar (nube simulada), estado y el prompt del modo voz."""

from __future__ import annotations

import io
import wave

import httpx
import numpy as np
import pytest
import respx

from yarbis.api.app import create_app
from yarbis.config import ProviderSettings
from yarbis.core.messages import Message
from yarbis.providers.base import ModelRequest, PTextDelta
from yarbis.providers.fake import FakeProvider
from yarbis.voice import VoiceError, wav_to_float32

H = {"Authorization": "Bearer t"}


def make_wav(rate: int = 8000, seconds: float = 0.5, channels: int = 1) -> bytes:
    t = np.linspace(0, seconds, int(rate * seconds), endpoint=False)
    tone = (np.sin(2 * np.pi * 440 * t) * 12000).astype("<i2")
    if channels == 2:
        tone = np.repeat(tone, 2)
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(tone.tobytes())
    return out.getvalue()


def test_wav_is_resampled_to_16k_mono():
    samples = wav_to_float32(make_wav(rate=8000, seconds=0.5, channels=2))
    assert samples is not None and samples.dtype == np.float32
    assert abs(len(samples) - 8000) <= 1  # 0,5 s a 16 kHz
    assert 0.3 < float(np.abs(samples).max()) <= 1.0
    assert wav_to_float32(b"no es un wav") is None


def cloud(runtime) -> None:  # type: ignore[no-untyped-def]
    runtime.settings.providers.append(
        ProviderSettings(
            id="oa", kind="openai_compat", base_url="https://api.example.com/v1", secret_name="oa-key"
        )
    )
    runtime.secrets.set("oa-key", "sk-test")
    runtime.settings.voice.stt = "cloud"
    runtime.settings.voice.tts = "cloud"
    runtime.settings.voice.cloud_provider = "oa"


@respx.mock
async def test_cloud_transcribe_and_speak(make_runtime):
    runtime = await make_runtime()
    cloud(runtime)
    stt = respx.post("https://api.example.com/v1/audio/transcriptions").mock(
        return_value=httpx.Response(200, json={"text": " hola Yarbis "})
    )
    tts = respx.post("https://api.example.com/v1/audio/speech").mock(
        return_value=httpx.Response(200, content=b"ID3mp3", headers={"content-type": "audio/mpeg"})
    )
    app = create_app(runtime, token="t")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        status = (await http.get("/api/voice/status", headers=H)).json()
        assert status["stt_ready"] and status["tts_ready"] and status["stt"] == "cloud"
        text = await http.post(
            "/api/voice/transcribe",
            files={"file": ("voz.wav", make_wav(), "audio/wav")},
            data={"prompt": "¿Quieres que lo apunte?"},
            headers=H,
        )
        assert text.json() == {"text": "hola Yarbis", "other_voice": False}
        audio = await http.post("/api/voice/speak", json={"text": "Hola"}, headers=H)
        assert audio.content == b"ID3mp3" and audio.headers["content-type"] == "audio/mpeg"
    assert stt.calls[0].request.headers["authorization"] == "Bearer sk-test"
    assert b'name="language"' in stt.calls[0].request.content
    # Lo ultimo que dijo el asistente va de contexto para entender mejor la respuesta.
    assert "¿Quieres que lo apunte?".encode() in stt.calls[0].request.content
    sent = tts.calls[0].request.content
    assert b'"voice":"alloy"' in sent and b'"input":"Hola"' in sent


@respx.mock
async def test_cloud_errors_are_readable(make_runtime):
    runtime = await make_runtime()
    cloud(runtime)
    respx.post("https://api.example.com/v1/audio/speech").mock(
        return_value=httpx.Response(401, json={"error": {"message": "clave mala"}})
    )
    with pytest.raises(VoiceError, match=r"401.*clave mala"):
        await runtime.voice.speak("hola")


async def test_system_voice_and_missing_cloud(make_runtime):
    runtime = await make_runtime()
    app = create_app(runtime, token="t")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        # Voz del sistema: la pone la app.
        assert (await http.get("/api/voice/status", headers=H)).json()["tts_ready"] is True
        assert (await http.post("/api/voice/speak", json={"text": "hola"}, headers=H)).status_code == 422
        runtime.settings.voice.stt = "cloud"  # el proveedor por defecto (Ollama local) no vale
        runtime.settings.voice.cloud_provider = "no-existe"
        bad = await http.post("/api/voice/transcribe", files={"file": ("v.wav", make_wav())}, headers=H)
        assert bad.status_code == 422 and "proveedor" in bad.json()["detail"]


async def test_voice_messages_get_the_voice_prompt(make_runtime):
    systems: list[str] = []

    def script(request: ModelRequest):
        systems.append(request.system)
        return [PTextDelta(text="vale")]

    runtime = await make_runtime(FakeProvider(script))
    conv = await runtime.store.create_conversation()
    await runtime.runs.wait(await runtime.runs.start(conv.id, Message.user("hola")))
    await runtime.runs.wait(await runtime.runs.start(conv.id, Message.user("hola"), voice=True))
    assert "# Modo voz" not in systems[0] and "# Modo voz" in systems[1]

    app = create_app(runtime, token="t")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        sent = await http.post(
            f"/api/conversations/{conv.id}/messages", json={"text": "hey", "voice": True}, headers=H
        )
        await runtime.runs.wait(sent.json()["run_id"])
    assert "# Modo voz" in systems[-1]


def test_whisper_phantom_phrases_are_dropped():
    from yarbis.voice import drop_hallucination

    assert drop_hallucination("Subtítulos realizados por la comunidad de Amara.org") == ""
    assert drop_hallucination(" ¡Gracias por ver el video! ") == ""
    assert drop_hallucination("Gracias.") == ""
    assert drop_hallucination("...") == ""
    assert drop_hallucination("Gracias, ¿qué tiempo hace hoy?") == "Gracias, ¿qué tiempo hace hoy?"


def test_wake_split_needs_the_name_first():
    from yarbis.voice import wake_split

    assert wake_split("Yarbis, ¿qué hora es?", "Yarbis") == "¿Qué hora es?"
    assert wake_split("Oye Jarvis apaga la luz", "Yarbis") == "Apaga la luz"
    assert wake_split("Hey, Yarvis.", "Yarbis") == ""
    assert wake_split("Yar bis pon música", "Yarbis") == "Pon música"
    assert wake_split("Ok Llarbis", "Yarbis") == ""
    assert wake_split("Le dije a Yarbis que no", "Yarbis") is None
    assert wake_split("Gracias", "Yarbis") is None
    assert wake_split("", "Yarbis") is None
    # Otro nombre (Ajustes → Apariencia): casa aunque Whisper lo escriba algo distinto.
    assert wake_split("Oye Nóvaa, hola", "Nova") == "Hola"
    assert wake_split("Novela nueva", "Nova") is None
    # Como suele oirlo Whisper desde el celular.
    assert wake_split("Arbis, ¿qué hora es?", "Yarbis") == "¿Qué hora es?"
    assert wake_split("Oye Yarbes", "Yarbis") == ""


async def test_wake_endpoint(make_runtime, monkeypatch):
    import yarbis.voice as voice_module

    runtime = await make_runtime()
    heard: list[str] = ["Oye Yarbis", "Oye Yarbis, ¿qué tiempo hace?"]
    calls: list[int] = []
    models: list[str | None] = []

    def fake_whisper(self, source, language, prompt, beam_size, model_name=None):  # type: ignore[no-untyped-def]
        calls.append(len(source))
        models.append(model_name)
        return heard[len(calls) - 1] if len(calls) <= len(heard) else ""

    monkeypatch.setattr(voice_module, "local_installed", lambda: True)
    monkeypatch.setattr(voice_module.VoiceService, "_whisper_text", fake_whisper)
    app = create_app(runtime, token="t")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        wav = make_wav(rate=16000, seconds=4)
        ok = await http.post("/api/voice/wake", files={"file": ("v.wav", wav)}, headers=H)
        assert ok.status_code == 200
        assert ok.json() == {
            "heard": True,
            "rest": "¿Qué tiempo hace?",
            "text": "Oye Yarbis, ¿qué tiempo hace?",
            "other_voice": False,
        }
        assert calls[0] == 40000 and calls[1] == 64000  # solo 2,5 s para buscar el nombre

        calls.clear()
        heard[:] = ["Y entonces"]
        no = await http.post("/api/voice/wake", files={"file": ("v.wav", wav)}, headers=H)
        # Sin nombre: se cuenta lo que oyo (Ajustes → Voz), para ver por que no desperto.
        assert no.json() == {"heard": False, "rest": "", "text": "Y entonces", "other_voice": False}
        assert len(calls) == 1

        # Con "tiny" el nombre se busca con tiny, pero la frase entera con "base" si esta.
        calls.clear()
        models.clear()
        heard[:] = ["Oye Yarbis", "Oye Yarbis, abre la calculadora"]
        runtime.settings.voice.whisper_model = "tiny"
        monkeypatch.setattr(voice_module.VoiceService, "_whisper_downloaded", lambda self, m: m == "base")
        tiny = await http.post("/api/voice/wake", files={"file": ("v.wav", wav)}, headers=H)
        assert tiny.json()["rest"] == "Abre la calculadora" and models == [None, "base"]

        runtime.settings.voice.stt = "cloud"  # nada sale del equipo mientras espera su nombre
        cloud_stt = await http.post("/api/voice/wake", files={"file": ("v.wav", wav)}, headers=H)
        assert cloud_stt.status_code == 409 and "voz local" in cloud_stt.json()["detail"]


# ------------------------------------------------------------- reconocer tu voz


def test_voiceprint_math():
    from yarbis.speaker import average, similarity

    assert similarity([1, 0], [2, 0]) == pytest.approx(1.0)
    assert similarity([1, 0], [0, 3]) == pytest.approx(0.0)
    assert similarity([], []) == 0.0 and similarity([1.0], [1.0, 0.0]) == 0.0
    mean = average([[1, 0], [0, 1]])
    assert mean == pytest.approx([2**-0.5, 2**-0.5])


@pytest.fixture
def fake_speaker(monkeypatch):
    """Huellas de mentira: la "voz" que suena la elige el test."""
    import yarbis.speaker as speaker_module
    import yarbis.voice as voice_module

    voice = {"now": [1.0, 0.0, 0.0]}

    async def no_download(self):  # type: ignore[no-untyped-def]
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        self.model_path.write_bytes(b"x")

    def fake_embed(self, samples, rate=16_000):  # type: ignore[no-untyped-def]
        return None if len(samples) < rate else list(voice["now"])

    monkeypatch.setattr(voice_module, "speaker_installed", lambda: True)
    monkeypatch.setattr(speaker_module, "speaker_installed", lambda: True)
    monkeypatch.setattr(speaker_module.SpeakerId, "ensure_model", no_download)
    monkeypatch.setattr(speaker_module.SpeakerId, "embed", fake_embed)
    return voice


async def test_enroll_and_only_my_voice(make_runtime, monkeypatch, fake_speaker):
    import yarbis.voice as voice_module

    runtime = await make_runtime()
    transcribed: list[str] = []

    async def fake_transcribe(self, audio, filename="voz.wav", context=""):  # type: ignore[no-untyped-def]
        transcribed.append(filename)
        return "Hola"

    monkeypatch.setattr(voice_module.VoiceService, "transcribe", fake_transcribe)
    app = create_app(runtime, token="t")
    wav = make_wav(rate=16000, seconds=2)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as http:
        short = await http.post(
            "/api/voice/enroll", files={"file": ("v.wav", make_wav(16000, 0.5))}, headers=H
        )
        assert short.status_code == 422 and "corta" in short.json()["detail"]
        for n in (1, 2, 3):
            r = await http.post("/api/voice/enroll", files={"file": ("v.wav", wav)}, headers=H)
            assert r.status_code == 200 and r.json()["speaker_samples"] == n
        assert r.json()["speaker_available"] is True

        # Apagado: nadie se filtra aunque hable otra persona.
        fake_speaker["now"] = [0.0, 1.0, 0.0]
        off = await http.post(
            "/api/voice/transcribe", files={"file": ("v.wav", wav)}, data={"check_speaker": "true"}, headers=H
        )
        assert off.json() == {"text": "Hola", "other_voice": False}

        runtime.settings.voice.only_my_voice = True
        other = await http.post(
            "/api/voice/transcribe", files={"file": ("v.wav", wav)}, data={"check_speaker": "true"}, headers=H
        )
        assert other.json() == {"text": "", "other_voice": True} and len(transcribed) == 1
        # El micro del chat no pide comprobarlo: ahi escribe cualquiera.
        chat = await http.post("/api/voice/transcribe", files={"file": ("v.wav", wav)}, headers=H)
        assert chat.json()["text"] == "Hola"

        fake_speaker["now"] = [0.9, 0.1, 0.0]  # tu voz, con algo de ruido
        mine = await http.post(
            "/api/voice/transcribe", files={"file": ("v.wav", wav)}, data={"check_speaker": "true"}, headers=H
        )
        assert mine.json() == {"text": "Hola", "other_voice": False}

        gone = await http.delete("/api/voice/enroll", headers=H)
        assert gone.json()["speaker_samples"] == 0
        # Sin tu voz grabada no hay con que comparar: no se filtra a nadie.
        fake_speaker["now"] = [0.0, 1.0, 0.0]
        nobody = await http.post(
            "/api/voice/transcribe", files={"file": ("v.wav", wav)}, data={"check_speaker": "true"}, headers=H
        )
        assert nobody.json()["other_voice"] is False


async def test_wake_ignores_other_voices(make_runtime, monkeypatch, fake_speaker):
    import yarbis.voice as voice_module

    runtime = await make_runtime()
    monkeypatch.setattr(voice_module, "local_installed", lambda: True)
    monkeypatch.setattr(
        voice_module.VoiceService,
        "_whisper_text",
        lambda self, source, language, prompt, beam_size, model_name=None: "Oye Yarbis",
    )
    runtime.settings.voice.only_my_voice = True
    await runtime.voice.enroll(make_wav(16000, 2))

    fake_speaker["now"] = [0.0, 0.0, 1.0]
    other = await runtime.voice.wake(make_wav(16000, 2))
    assert other.heard is False and other.other_voice and other.text == "(otra voz) Oye Yarbis"

    fake_speaker["now"] = [1.0, 0.0, 0.0]
    assert (await runtime.voice.wake(make_wav(16000, 2))).heard is True
    # Una frase de menos de 1 s no da huella fiable: se le da el beneficio de la duda.
    fake_speaker["now"] = [0.0, 0.0, 1.0]
    assert (await runtime.voice.wake(make_wav(16000, 0.8))).heard is True
