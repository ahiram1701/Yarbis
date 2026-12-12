"""Memoria hibrida: FTS5 (palabras) + embeddings (significado), fusionados con RRF.

Los vectores se guardan como BLOB float32 y se comparan por fuerza bruta: para una
memoria personal (cientos o pocos miles de recuerdos) basta y evita depender de una
extension nativa de SQLite. Sin modelo de embeddings configurado, solo FTS5.
"""

from __future__ import annotations

import logging
import math
from array import array
from collections.abc import Callable, Sequence
from typing import Protocol

import openai

from yarbis.storage import MemoryEntry, Store

log = logging.getLogger(__name__)

RRF_K = 60
BACKFILL_BATCH = 32


class Embedder(Protocol):
    model: str

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class OpenAICompatEmbedder:
    """`/v1/embeddings` compatible con OpenAI (Ollama lo expone, p. ej. nomic-embed-text)."""

    def __init__(self, base_url: str, model: str, api_key: str | None = None) -> None:
        self.model = model
        self._client = openai.AsyncOpenAI(base_url=base_url, api_key=api_key or "ollama", timeout=30)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        response = await self._client.embeddings.create(model=self.model, input=list(texts))
        return [item.embedding for item in sorted(response.data, key=lambda d: d.index)]


def pack(vector: Sequence[float]) -> bytes:
    """Normaliza (norma 1) y empaqueta: asi el coseno es un producto escalar."""
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return array("f", (x / norm for x in vector)).tobytes()


def unpack(blob: bytes) -> array[float]:
    values = array("f")
    values.frombytes(blob)
    return values


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return math.fsum(x * y for x, y in zip(a, b, strict=False))


def rrf(rankings: Sequence[Sequence[int]], k: int = RRF_K) -> list[int]:
    """Reciprocal Rank Fusion: combina listas ordenadas sin calibrar sus puntuaciones."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for position, item in enumerate(ranking):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + position + 1)
    return sorted(scores, key=lambda item: -scores[item])


class MemoryIndex:
    def __init__(self, store: Store, embedder: Callable[[], Embedder | None]) -> None:
        self.store = store
        self._embedder = embedder

    async def save(self, content: str, tags: list[str] | None = None, source: str = "agent") -> MemoryEntry:
        entry = await self.store.add_memory(content, tags, source=source)
        embedder = self._embedder()
        if embedder is not None:
            try:
                [vector] = await embedder.embed([entry.content])
                await self.store.set_memory_vector(entry.id, embedder.model, pack(vector))
            except Exception as exc:
                log.warning("No se pudo indexar el recuerdo %s: %s", entry.id, exc)
        return entry

    async def backfill(self, embedder: Embedder, limit: int = BACKFILL_BATCH) -> int:
        """Indexa recuerdos sin vector de este modelo (anteriores o con fallos)."""
        pending = await self.store.memories_without_vector(embedder.model, limit)
        if not pending:
            return 0
        vectors = await embedder.embed([m.content for m in pending])
        for memory, vector in zip(pending, vectors, strict=True):
            await self.store.set_memory_vector(memory.id, embedder.model, pack(vector))
        return len(pending)

    async def search(self, query: str, limit: int = 10) -> list[MemoryEntry]:
        keyword = await self.store.search_memories(query, limit * 2)
        embedder = self._embedder()
        if embedder is None or not query.strip():
            return keyword[:limit]
        try:
            await self.backfill(embedder)
            [raw] = await embedder.embed([query])
        except Exception as exc:
            log.warning("Busqueda semantica no disponible: %s", exc)
            return keyword[:limit]
        target = unpack(pack(raw))
        scored = sorted(
            (
                (dot(target, unpack(blob)), memory_id)
                for memory_id, blob in await self.store.memory_vectors(embedder.model)
            ),
            reverse=True,
        )
        semantic = [memory_id for score, memory_id in scored[: limit * 2] if score > 0.2]
        order = rrf([[m.id for m in keyword], semantic])[:limit]
        known = {m.id: m for m in keyword}
        missing = [i for i in order if i not in known]
        known.update({m.id: m for m in await self.store.get_memories(missing)})
        return [known[i] for i in order if i in known]
