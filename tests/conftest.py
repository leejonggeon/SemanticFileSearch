import hashlib

import numpy as np
import pytest

from semantic_file_search.model import ModelSpec


class FakeEmbedder:
    """결정적 해시 기반 임베더: 같은 텍스트 -> 같은 벡터, 공통 토큰이 많을수록 유사."""

    def __init__(self, dim: int = 384):
        self.dim = dim
        self.spec = ModelSpec(name="fake", repo="", dim=dim, query_prefix="", passage_prefix="")
        self.calls: list[list[str]] = []

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for tok in text.lower().replace("/", " ").split():
            h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
            v[h % self.dim] += 1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def encode(self, texts, batch_size=64, progress=None, cancel=None, prefix=""):
        self.calls.append(list(texts))
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.stack([self._vec(prefix + t) for t in texts])

    def encode_passages(self, texts, **kw):
        return self.encode(texts, **kw)

    def encode_contents(self, texts, **kw):
        return self.encode(texts, **kw)

    def encode_query(self, text):
        return self.encode([text])[0]


@pytest.fixture
def fake_embedder():
    return FakeEmbedder()
