"""Reconocer tu voz: que «Oye Yarbis» y el modo voz solo te hagan caso a ti.

Cada frase se resume en una "huella" (un vector de 192 numeros) con el modelo CAM++ de
3D-Speaker via sherpa-onnx. Tu huella es la media de las frases que grabaste en
Ajustes → Voz; una frase nueva es tuya si se parece lo bastante (coseno). Todo pasa en
tu computadora: el modelo se descarga una vez y el audio no sale de ella.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger(__name__)

MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
    "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
)
MODEL_FILE = "campplus_zh_en_16k.onnx"
# Medido con las voces de Piper: la misma voz da 0,78-0,89 y voces distintas 0,06-0,31.
# Un micro real mete ruido y cambia de un equipo a otro: 0,45 deja margen a los dos lados.
SPEAKER_THRESHOLD = 0.45
# Menos de ~1 s de voz no da una huella fiable: no se juzga (ni se graba).
MIN_SECONDS = 1.0
MAX_SAMPLES = 12


class SpeakerError(Exception):
    pass


def speaker_installed() -> bool:
    try:
        import sherpa_onnx  # noqa: F401  # pyright: ignore[reportUnusedImport, reportMissingImports]
    except ImportError:
        return False
    return True


def normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def similarity(a: list[float], b: list[float]) -> float:
    """Coseno entre dos huellas (1 = la misma voz)."""
    if not a or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(normalize(a), normalize(b), strict=True))


def average(samples: list[list[float]]) -> list[float]:
    """Tu huella: la media de las frases (normalizadas) que grabaste."""
    if not samples:
        return []
    rows = [normalize(s) for s in samples]
    return normalize([sum(col) / len(rows) for col in zip(*rows, strict=True)])


@dataclass
class SpeakerId:
    models: Path
    home: Path
    _extractor: Any = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def model_path(self) -> Path:
        return self.models / "speaker" / MODEL_FILE

    @property
    def print_path(self) -> Path:
        return self.home / "voiceprint.json"

    # ------------------------------------------------------------- tu huella

    def samples(self) -> list[list[float]]:
        try:
            data = json.loads(self.print_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        rows = data.get("samples") if isinstance(data, dict) else None
        return [r for r in rows if isinstance(r, list)] if isinstance(rows, list) else []

    def enrolled(self) -> int:
        return len(self.samples())

    def clear(self) -> None:
        self.print_path.unlink(missing_ok=True)

    def add(self, vector: list[float]) -> int:
        rows = [*self.samples(), normalize(vector)][-MAX_SAMPLES:]
        self.print_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.print_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"model": MODEL_FILE, "samples": rows}), encoding="utf-8")
        tmp.replace(self.print_path)
        return len(rows)

    # ---------------------------------------------------------------- modelo

    async def ensure_model(self) -> None:
        if self.model_path.exists():
            return
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.model_path.with_suffix(".part")
        async with (
            httpx.AsyncClient(follow_redirects=True, timeout=120) as http,
            http.stream("GET", MODEL_URL) as response,
        ):
            response.raise_for_status()
            with tmp.open("wb") as handle:
                async for chunk in response.aiter_bytes(1 << 16):
                    handle.write(chunk)
        tmp.replace(self.model_path)

    def _load(self) -> Any:
        with self._lock:
            if self._extractor is None:
                import sherpa_onnx  # pyright: ignore[reportMissingImports]

                config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                    model=str(self.model_path), num_threads=2
                )
                self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
            return self._extractor

    def embed(self, samples: Any, rate: int = 16_000) -> list[float] | None:
        """Huella de una frase (float32 mono a 16 kHz), o None si es muy corta."""
        if samples is None or len(samples) < MIN_SECONDS * rate:
            return None
        extractor = self._load()
        stream = extractor.create_stream()
        stream.accept_waveform(rate, samples)
        stream.input_finished()
        return normalize([float(v) for v in extractor.compute(stream)])

    def score(self, samples: Any) -> float | None:
        """Cuanto se parece la frase a tu voz; None si no hay con que comparar."""
        stored = self.samples()
        if not stored or not self.model_path.exists() or not speaker_installed():
            return None
        vector = self.embed(samples)
        return None if vector is None else similarity(vector, average(stored))
