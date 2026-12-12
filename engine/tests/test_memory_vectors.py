"""F3: memoria hibrida (FTS5 + embeddings con RRF)."""

from __future__ import annotations

from collections.abc import Sequence

from yarbis.memory import pack, rrf, unpack

# Embedder de juguete: cada dimension es un "concepto" con sus sinonimos.
CONCEPTS = [
    {"perro", "can", "mascota", "cachorro"},
    {"cafe", "espresso", "bebida"},
    {"python", "codigo", "programar"},
]


class ConceptEmbedder:
    model = "conceptos"

    def __init__(self) -> None:
        self.calls = 0
        self.fail = False

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if self.fail:
            raise RuntimeError("ollama caido")
        self.calls += 1
        out = []
        for text in texts:
            words = set(text.lower().replace(".", " ").split())
            out.append([float(len(words & concept)) for concept in CONCEPTS] + [0.01])
        return out


def test_pack_normalizes_and_rrf_merges():
    vector = unpack(pack([3.0, 4.0]))
    assert abs(vector[0] - 0.6) < 1e-6 and abs(vector[1] - 0.8) < 1e-6
    assert rrf([[1, 2, 3], [3, 1]]) == [1, 3, 2]


async def test_semantic_search_finds_synonyms(make_runtime):
    runtime = await make_runtime()
    embedder = ConceptEmbedder()
    old = await runtime.store.add_memory("Mi mascota se llama Toby")  # antes de activar embeddings
    runtime.overrides.embedder = embedder
    await runtime.memory.save("Prefiero el espresso sin azucar", ["preferencia"])
    await runtime.memory.save("Trabajo en un proyecto de python")

    # Sin palabras en comun: "can" no aparece en el texto, pero es el mismo concepto.
    hits = await runtime.memory.search("que sabes de mi can", 3)
    assert hits[0].id == old.id  # indexado por el backfill
    assert (await runtime.memory.search("bebida favorita", 1))[0].content.startswith("Prefiero el espresso")
    # Las palabras exactas siguen funcionando.
    assert (await runtime.memory.search("Toby", 1))[0].id == old.id
    assert await runtime.store.memories_without_vector("conceptos", 10) == []


async def test_search_falls_back_to_keywords(make_runtime):
    runtime = await make_runtime()
    embedder = ConceptEmbedder()
    runtime.overrides.embedder = embedder
    embedder.fail = True
    saved = await runtime.memory.save("La reunion es los lunes")  # no se indexa, pero se guarda
    assert [m.id for m in await runtime.memory.search("lunes", 5)] == [saved.id]
    embedder.fail = False
    assert [m.id for m in await runtime.memory.search("reunion", 5)] == [saved.id]
    assert await runtime.store.memories_without_vector("conceptos", 10) == []


async def test_deleting_a_memory_drops_its_vector(make_runtime):
    runtime = await make_runtime()
    runtime.overrides.embedder = ConceptEmbedder()
    entry = await runtime.memory.save("Me gusta programar")
    assert len(await runtime.store.memory_vectors("conceptos")) == 1
    await runtime.store.delete_memory(entry.id)
    assert await runtime.store.memory_vectors("conceptos") == []
