from __future__ import annotations

import hashlib
import math
import re

_TOKEN = re.compile(r"\w+", re.UNICODE)


class HashEmbeddingProvider:
    """Embedding determinista para tests y desarrollo sin descargar modelos.

    No sustituye a un modelo semántico: usa feature hashing léxico. Se usa solo
    cuando EMBEDDING_BACKEND=hashing.
    """

    dimension = 384
    model_name = "hashing-dev"

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in _TOKEN.findall(text.lower()):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)
