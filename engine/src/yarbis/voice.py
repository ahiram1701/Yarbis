"""Voz: transcribir lo que dices y leer en voz alta las respuestas.

- Local (sin red tras la primera descarga): faster-whisper para entender y Piper para
  hablar. Los modelos se descargan la primera vez a `<home>/models`.
- Nube: los endpoints OpenAI-compatibles `/audio/transcriptions` y `/audio/speech`
  de un proveedor `openai_compat` (OpenAI, Groq, un servidor local...).
- "system": la voz del sistema la pone la app (speechSynthesis); el motor no hace nada.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import threading
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from yarbis.config import ProviderSettings, Settings, VoiceSettings
from yarbis.secrets import SecretStore
from yarbis.speaker import SPEAKER_THRESHOLD, SpeakerId, speaker_installed

log = logging.getLogger(__name__)

PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
PIPER_VOICES: dict[str, str] = {
    "es_MX-claude-high": "es/es_MX/claude/high",
    "es_MX-ald-medium": "es/es_MX/ald/medium",
    "es_ES-davefx-medium": "es/es_ES/davefx/medium",
    "es_ES-sharvard-medium": "es/es_ES/sharvard/medium",
    "es_AR-daniela-high": "es/es_AR/daniela/high",
    "en_US-lessac-medium": "en/en_US/lessac/medium",
}
MAX_SPEAK_CHARS = 4000

# Frases que Whisper "oye" en el silencio o el ruido (vienen de los subtitulos con los
# que se entreno). Si es lo unico que se transcribe, no has dicho nada.
HALLUCINATIONS = (
    "subtitulos realizados por la comunidad de amara.org",
    "subtitulos por la comunidad de amara.org",
    "gracias por ver el video",
    "gracias por ver",
    "suscribete",
    "suscribete al canal",
    "thanks for watching",
    "thank you for watching",
    "gracias",
    "musica",
    "...",
)


def _plain(text: str) -> str:
    import unicodedata

    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip(" .,!¡?¿-_*[]()♪")


def drop_hallucination(text: str) -> str:
    """'' si lo transcrito es solo una de las frases fantasma de Whisper."""
    plain = _plain(text)
    return "" if not plain or plain in HALLUCINATIONS else text


class VoiceError(Exception):
    pass


class WakeUnavailableError(VoiceError):
    pass


class WakeResult(BaseModel):
    heard: bool
    # Lo que dijiste tras el nombre ("Yarbis, ¿que hora es?" -> "¿Que hora es?").
    rest: str = ""
    # Lo que se transcribio (Ajustes → Voz: «Lo ultimo que oi»), para ver por que no
    # despierta. Viaja solo entre tus dispositivos y tu computadora.
    text: str = ""
    # Dijo el nombre, pero no con tu voz (Ajustes → Voz → «Solo hacerme caso a mi»).
    other_voice: bool = False


WAKE_HEAD_SECONDS = 2.5
WAKE_GREETINGS = frozenset({"oye", "oiga", "hey", "ey", "ei", "ok", "okay", "hola", "eh"})
# Como suele "oir" Whisper el nombre por defecto.
WAKE_VARIANTS: dict[str, frozenset[str]] = {
    "yarbis": frozenset(
        {"jarvis", "yarvis", "llarbis", "llarvis", "jarbis", "garbis", "harvis"}
        | {"yarbi", "yarbiz", "yarvi", "yaris"}
        | {"yarbes", "yarvez", "arbis", "yarbiss", "jarbes"}
    ),
}


def _wake_word(word: str) -> str:
    return re.sub(r"[^a-zñ]", "", _plain(word))


def _is_name(word: str, name: str) -> bool:
    if not word:
        return False
    if word == name or word in WAKE_VARIANTS.get(name, ()):
        return True
    close = abs(len(word) - len(name)) <= 1
    return len(name) >= 4 and close and SequenceMatcher(None, word, name).ratio() >= 0.75


def wake_split(text: str, name: str) -> str | None:
    """Si `text` empieza por el nombre (tras "oye", "hey"...), lo que va despues; si no, None.

    Tiene que ir al principio: hablar *de* Yarbis ("le dije a Yarbis...") no lo despierta.
    """
    target = _wake_word(name)
    words = text.split()
    i = 0
    while i < len(words) and i < 2 and _wake_word(words[i]) in WAKE_GREETINGS:
        i += 1
    if i >= len(words):
        return None
    if _is_name(_wake_word(words[i]), target):
        used = 1
    elif i + 1 < len(words) and _is_name(_wake_word(words[i] + words[i + 1]), target):
        used = 2  # "Yar bis"
    else:
        return None
    rest = " ".join(words[i + used :]).lstrip(" ,.;:!-—")
    # Mayuscula en la primera letra ("¿que hora es?" -> "¿Que hora es?").
    return re.sub(r"[^\W\d_]", lambda m: m.group().upper(), rest, count=1)


class VoiceDownload(BaseModel):
    state: Literal["idle", "downloading", "ready", "error"] = "idle"
    what: str = ""
    progress: float = 0.0
    error: str = ""


class VoiceStatus(BaseModel):
    stt: str
    tts: str
    stt_ready: bool
    tts_ready: bool
    local_installed: bool
    download: VoiceDownload
    piper_voices: list[str]
    # Reconocer tu voz: si esta instalacion puede, y cuantas frases tuyas hay grabadas.
    speaker_available: bool = False
    speaker_samples: int = 0


def local_installed() -> bool:
    try:
        import faster_whisper  # noqa: F401  # pyright: ignore[reportUnusedImport, reportMissingImports]
        import piper_tts  # noqa: F401  # pyright: ignore[reportUnusedImport, reportMissingImports]
    except ImportError:
        return False
    return True


@dataclass
class VoiceService:
    home: Path
    settings: Callable[[], Settings]
    secrets: SecretStore
    download: VoiceDownload = field(default_factory=VoiceDownload)
    _whisper: dict[str, Any] = field(default_factory=dict[str, Any])
    _piper: dict[str, Any] = field(default_factory=dict[str, Any])
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _task: asyncio.Task[None] | None = None
    _speaker: SpeakerId | None = None

    @property
    def speaker(self) -> SpeakerId:
        if self._speaker is None:
            self._speaker = SpeakerId(self.models, self.home)
        return self._speaker

    @property
    def models(self) -> Path:
        return self.home / "models"

    @property
    def voice(self) -> VoiceSettings:
        return self.settings().voice

    # ------------------------------------------------------------------ estado

    def _piper_files(self, name: str) -> tuple[Path, Path]:
        base = self.models / "piper" / name
        return base.with_suffix(".onnx"), base.with_suffix(".onnx.json")

    def _whisper_dir(self) -> Path:
        return self.models / "whisper"

    def _whisper_downloaded(self, model: str) -> bool:
        return any(self._whisper_dir().glob(f"models--*faster-whisper-{model}*/snapshots/*/model.bin"))

    def status(self) -> VoiceStatus:
        voice = self.voice
        installed = local_installed()
        if voice.stt == "local":
            stt_ready = installed and self._whisper_downloaded(voice.whisper_model)
        else:
            stt_ready = self._cloud(voice) is not None
        if voice.tts == "local":
            tts_ready = installed and all(p.exists() for p in self._piper_files(voice.piper_voice))
        elif voice.tts == "cloud":
            tts_ready = self._cloud(voice) is not None
        else:
            tts_ready = True
        return VoiceStatus(
            stt=voice.stt,
            tts=voice.tts,
            stt_ready=stt_ready,
            tts_ready=tts_ready,
            local_installed=installed,
            download=self.download,
            piper_voices=list(PIPER_VOICES),
            speaker_available=speaker_installed(),
            speaker_samples=self.speaker.enrolled(),
        )

    # -------------------------------------------------------------- descargas

    def prepare(self) -> VoiceStatus:
        """Descarga en segundo plano lo que falte para la voz local."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._prepare())
        return self.status()

    async def _prepare(self) -> None:
        voice = self.voice
        try:
            if (voice.stt == "local" or voice.tts == "local") and not local_installed():
                raise VoiceError("Esta instalación no incluye la voz local (faster-whisper y Piper).")
            if voice.tts == "local":
                await self._download_piper(voice.piper_voice)
            if voice.stt == "local":
                if not self._whisper_downloaded(voice.whisper_model):
                    self.download = VoiceDownload(state="downloading", what=f"Whisper {voice.whisper_model}")
                # Cargarlo ya (tarda unos segundos) para que la primera frase no espere.
                await asyncio.to_thread(self._load_whisper, voice.whisper_model)
            if voice.tts == "local":
                await asyncio.to_thread(self._load_piper, voice.piper_voice)
            self.download = VoiceDownload(state="ready")
        except Exception as exc:
            log.warning("Preparando la voz: %s", exc)
            self.download = VoiceDownload(state="error", error=str(exc))

    async def _download_piper(self, name: str) -> None:
        if name not in PIPER_VOICES:
            raise VoiceError(f"Voz desconocida: {name}")
        model, config = self._piper_files(name)
        if model.exists() and config.exists():
            return
        model.parent.mkdir(parents=True, exist_ok=True)
        path = PIPER_VOICES[name]
        async with httpx.AsyncClient(follow_redirects=True, timeout=60) as http:
            for target, suffix, weight in ((config, ".onnx.json", 0.02), (model, ".onnx", 0.98)):
                if target.exists():
                    continue
                self.download = VoiceDownload(state="downloading", what=f"voz {name}")
                tmp = target.with_suffix(target.suffix + ".part")
                async with http.stream("GET", f"{PIPER_BASE}/{path}/{name}{suffix}") as response:
                    response.raise_for_status()
                    total = int(response.headers.get("content-length") or 0)
                    done = 0
                    with tmp.open("wb") as handle:
                        async for chunk in response.aiter_bytes(1 << 16):
                            handle.write(chunk)
                            done += len(chunk)
                            if total:
                                base = 0.0 if suffix == ".onnx.json" else 0.02
                                self.download.progress = round(base + weight * done / total, 3)
                tmp.replace(target)

    # ------------------------------------------------------------ transcribir

    def _load_whisper(self, model: str) -> Any:
        with self._lock:
            if model not in self._whisper:
                from faster_whisper import WhisperModel  # pyright: ignore[reportMissingImports]

                self._whisper.clear()  # un solo modelo en memoria
                self._whisper[model] = WhisperModel(
                    model, device="cpu", compute_type="int8", download_root=str(self._whisper_dir())
                )
            return self._whisper[model]

    def _transcribe_local(self, audio: bytes, language: str, context: str = "") -> str:
        source: Any = wav_to_float32(audio)
        if source is None:  # otro formato: lo decodifica PyAV
            source = io.BytesIO(audio)
        # El nombre del asistente y lo ultimo que dijo como contexto: Whisper acierta mas
        # nombres y terminos ("Yarbis", no "Jarvis"; lo que te acaba de preguntar).
        name = self.settings().appearance.assistant_name
        prompt = f"{name}. {context.strip()[-200:]}".strip()
        return self._whisper_text(source, language, prompt, beam_size=5)

    def _whisper_text(
        self, source: Any, language: str, prompt: str, beam_size: int, model_name: str | None = None
    ) -> str:
        model = self._load_whisper(model_name or self.voice.whisper_model)
        segments, _ = model.transcribe(
            source,
            language=language or None,
            beam_size=beam_size,
            vad_filter=True,
            initial_prompt=prompt,
            condition_on_previous_text=False,
        )
        # Trozos que Whisper cree que no son voz (ruido, respiracion): fuera.
        kept = [s.text.strip() for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)]
        return drop_hallucination(" ".join(kept).strip())

    # --------------------------------------------------------- «Oye Yarbis»

    def _wake_local(self, audio: bytes) -> WakeResult:
        samples = wav_to_float32(audio)
        if samples is None:
            raise VoiceError("Para escuchar tu nombre hace falta audio WAV.")
        name = self.settings().appearance.assistant_name
        language = self.voice.language
        # Basta el principio de la frase para saber si empieza por el nombre: rapido.
        # beam 3: el nombre es lo que mas importa acertar, y 2,5 s se transcriben rapido.
        head = self._whisper_text(samples[: int(WAKE_HEAD_SECONDS * 16_000)], language, f"Oye {name}.", 3)
        if wake_split(head, name) is None:
            return WakeResult(heard=False, text=head)
        if self._is_owner(samples) is False:  # otra persona dijo el nombre: ni caso
            return WakeResult(heard=False, text=f"(otra voz) {head}", other_voice=True)
        # "tiny" basta para reconocer el nombre, pero la frase entera la destroza
        # ("Peticar en el sac"): si "base" ya esta descargado, se usa para ella.
        better = "base" if self.voice.whisper_model == "tiny" and self._whisper_downloaded("base") else None
        if len(samples) <= WAKE_HEAD_SECONDS * 16_000 and better is None:
            full = head
        else:
            full = self._whisper_text(samples, language, f"{name}.", 5, better)
        rest = wake_split(full, name)
        return WakeResult(heard=True, rest=rest or "", text=full)

    async def wake(self, audio: bytes) -> WakeResult:
        """¿La frase empieza por el nombre del asistente? Y lo que dijiste despues.

        Solo con la voz local: mientras espera su nombre, nada de lo que se habla en la
        habitacion sale del equipo.
        """
        if self.voice.stt != "local":
            raise WakeUnavailableError("Escuchar tu nombre necesita la voz local (Ajustes → Voz → Entender).")
        if not local_installed():
            raise WakeUnavailableError("Esta instalación no incluye la voz local.")
        if not audio:
            return WakeResult(heard=False)
        return await asyncio.to_thread(self._wake_local, audio)

    # ------------------------------------------------------------ tu voz

    def _is_owner(self, samples: Any) -> bool | None:
        """¿Eres tu? None = no se comprueba (apagado, sin tu voz grabada o frase corta)."""
        if not self.voice.only_my_voice:
            return None
        try:
            score = self.speaker.score(samples)
        except Exception as exc:  # el filtro nunca deja sordo a Yarbis
            log.warning("Reconociendo la voz: %s", exc)
            return None
        return None if score is None else score >= SPEAKER_THRESHOLD

    async def other_voice(self, audio: bytes) -> bool:
        """Modo voz: ¿la frase es de otra persona? (y entonces ni se transcribe)."""
        if not self.voice.only_my_voice:
            return False
        samples = wav_to_float32(audio)
        return samples is not None and await asyncio.to_thread(self._is_owner, samples) is False

    async def enroll(self, audio: bytes) -> VoiceStatus:
        """Graba una frase tuya en tu huella de voz (Ajustes → Voz → «Grabar mi voz»)."""
        if not speaker_installed():
            raise VoiceError("Esta instalación no puede reconocer voces (falta sherpa-onnx).")
        samples = wav_to_float32(audio)
        if samples is None:
            raise VoiceError("Para grabar tu voz hace falta audio WAV.")
        try:
            await self.speaker.ensure_model()
        except httpx.HTTPError as exc:
            raise VoiceError(f"No se pudo descargar el modelo de voces: {exc}") from exc
        vector = await asyncio.to_thread(self.speaker.embed, samples)
        if vector is None:
            raise VoiceError("La frase fue muy corta: di la frase completa.")
        self.speaker.add(vector)
        return self.status()

    def forget_voice(self) -> VoiceStatus:
        self.speaker.clear()
        return self.status()

    async def transcribe(self, audio: bytes, filename: str = "voz.wav", context: str = "") -> str:
        """`context`: lo ultimo que dijo el asistente (ayuda a entender la respuesta)."""
        voice = self.voice
        if not audio:
            return ""
        if voice.stt == "local":
            if not local_installed():
                raise VoiceError("Esta instalación no incluye la voz local: elige la nube en Ajustes → Voz.")
            return await asyncio.to_thread(self._transcribe_local, audio, voice.language, context)
        cloud = self._require_cloud(voice)
        async with httpx.AsyncClient(timeout=120) as http:
            response = await http.post(
                f"{cloud[0].base_url.rstrip('/')}/audio/transcriptions",
                headers=cloud[1],
                data={
                    "model": voice.cloud_stt_model,
                    **({"language": voice.language} if voice.language else {}),
                    **({"prompt": context.strip()[-200:]} if context.strip() else {}),
                },
                files={"file": (filename, audio)},
            )
        _check(response)
        return drop_hallucination(str(response.json().get("text", "")).strip())

    # ------------------------------------------------------------------ hablar

    def _load_piper(self, name: str) -> Any:
        with self._lock:
            if name not in self._piper:
                from piper_tts import PiperVoice  # pyright: ignore[reportMissingImports]

                model, config = self._piper_files(name)
                if not model.exists():
                    raise VoiceError("La voz aún no está descargada: pulsa «Preparar voz» en Ajustes → Voz.")
                self._piper.clear()
                self._piper[name] = PiperVoice.load(model, config_path=config)
            return self._piper[name]

    def _speak_local(self, text: str) -> bytes:
        from piper_tts import SynthesisConfig  # pyright: ignore[reportMissingImports]

        piper = self._load_piper(self.voice.piper_voice)
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            piper.synthesize_wav(text, wav, syn_config=SynthesisConfig(length_scale=1 / self.voice.speed))
        return out.getvalue()

    async def speak(self, text: str) -> tuple[str, bytes]:
        """Audio (tipo MIME, bytes) del texto con el motor elegido."""
        voice = self.voice
        text = text.strip()[:MAX_SPEAK_CHARS]
        if not text:
            raise VoiceError("No hay nada que leer")
        if voice.tts == "system":
            raise VoiceError("La voz del sistema la pone la app, no el motor")
        if voice.tts == "local":
            if not local_installed():
                raise VoiceError("Esta instalación no incluye la voz local.")
            return "audio/wav", await asyncio.to_thread(self._speak_local, text)
        cloud = self._require_cloud(voice)
        async with httpx.AsyncClient(timeout=120) as http:
            response = await http.post(
                f"{cloud[0].base_url.rstrip('/')}/audio/speech",
                headers=cloud[1],
                json={
                    "model": voice.cloud_tts_model,
                    "voice": voice.cloud_voice,
                    "input": text,
                    "speed": voice.speed,
                    "response_format": "mp3",
                },
            )
        _check(response)
        return response.headers.get("content-type", "audio/mpeg"), response.content

    # -------------------------------------------------------------------- nube

    def _cloud(self, voice: VoiceSettings) -> tuple[ProviderSettings, dict[str, str]] | None:
        settings = self.settings()
        try:
            provider = settings.provider(voice.cloud_provider or None)
        except KeyError:
            return None
        if provider.kind != "openai_compat" or not provider.base_url:
            return None
        key = self.secrets.get(provider.secret_name) if provider.secret_name else None
        return provider, ({"Authorization": f"Bearer {key}"} if key else {})

    def _require_cloud(self, voice: VoiceSettings) -> tuple[ProviderSettings, dict[str, str]]:
        found = self._cloud(voice)
        if found is None:
            raise VoiceError(
                "La voz en la nube necesita un proveedor compatible con OpenAI (Ajustes → Voz → Proveedor)."
            )
        return found


def wav_to_float32(audio: bytes, rate: int = 16_000) -> Any:
    """WAV PCM de 16 bits -> array float32 mono a `rate` Hz (lo que pide Whisper), o None."""
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return None
    import numpy as np

    try:
        with wave.open(io.BytesIO(audio)) as wav:
            if wav.getsampwidth() != 2:
                return None
            channels, source_rate = wav.getnchannels(), wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError):
        return None
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if source_rate != rate and len(samples):
        positions = np.linspace(0, len(samples) - 1, int(len(samples) * rate / source_rate))
        samples = np.interp(positions, np.arange(len(samples)), samples).astype(np.float32)
    return samples


def _check(response: httpx.Response) -> None:
    if response.is_success:
        return
    try:
        detail = response.json().get("error", {})
        message = detail.get("message") if isinstance(detail, dict) else str(detail)
    except ValueError:
        message = response.text[:200]
    raise VoiceError(f"El proveedor de voz respondió {response.status_code}: {message}")


VOICE_PROMPT = """
# Modo voz
El usuario te habla por voz y escucha tu respuesta leída en voz alta. Responde como
en una conversación por teléfono: normalmente de una a tres frases, naturales y sin
Markdown, tablas, listas ni bloques de código (si hace falta código o un documento,
crea un artefacto y di en una frase qué has hecho). Empieza con una frase corta que
responda directamente, para que se te oiga enseguida. Ve al grano; si el tema es
largo, da lo esencial y ofrece seguir. Pregunta al final solo si de verdad lo
necesitas. Te pueden interrumpir en cualquier momento: si pasa, atiende a lo nuevo.
"""
