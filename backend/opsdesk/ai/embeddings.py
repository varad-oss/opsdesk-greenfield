"""Text embeddings, 384 dims (contract §14): fastembed bge-small-en-v1.5, or a hash embedder for tests."""

import asyncio
import hashlib
import itertools
import math
import re
from functools import lru_cache
from typing import Any, Protocol

from opsdesk.core.config import get_settings

DIMS = 384


class Embedder(Protocol):
    name: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


def _unit(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class HashEmbedder:
    """Feature hashing of word unigrams and bigrams. Deterministic, no download; lexical similarity only."""

    name = "hash"

    def _one(self, text: str) -> list[float]:
        words = tokens(text)
        vec = [0.0] * DIMS
        for feat in [*words, *(f"{a} {b}" for a, b in itertools.pairwise(words))]:
            digest = hashlib.blake2b(feat.encode(), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "big") % DIMS
            vec[idx] += 1.0 if digest[4] & 1 else -1.0
        return _unit(vec)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]


class FastEmbedder:
    name = "fastembed"

    def __init__(self, model: str = "BAAI/bge-small-en-v1.5") -> None:
        self.model_name = model
        self._model: Any = None

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(self.model_name)
        return [[float(x) for x in v] for v in self._model.embed(texts)]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await asyncio.to_thread(self._embed_sync, texts)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


@lru_cache
def get_embedder() -> Embedder:
    return FastEmbedder() if get_settings().embeddings == "fastembed" else HashEmbedder()
