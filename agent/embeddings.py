"""Embedding helper shared by the knowledge-base tool and the seed script.

Configurable via environment variables so OpenAI-compatible providers work:

- ``EMBEDDING_MODEL``       (default ``text-embedding-3-small``)
- ``EMBEDDING_DIMENSIONS``  (optional; passed as ``dimensions`` to the API)

The ``knowledge_base.embedding`` column is ``VECTOR(1536)``. Vectors shorter
than that are zero-padded, which leaves cosine similarity unchanged.
"""

from __future__ import annotations

import os

from openai import AsyncOpenAI

DB_VECTOR_DIM = 1536
_DEFAULT_MODEL = "text-embedding-3-small"


async def create_embeddings(client: AsyncOpenAI, texts: str | list[str]) -> list[list[float]]:
    """Return one ``DB_VECTOR_DIM``-length embedding per input text."""
    kwargs: dict = {
        "input": texts,
        "model": os.environ.get("EMBEDDING_MODEL", _DEFAULT_MODEL),
    }
    dims = os.environ.get("EMBEDDING_DIMENSIONS")
    if dims:
        kwargs["dimensions"] = int(dims)

    resp = await client.embeddings.create(**kwargs)
    vectors: list[list[float]] = []
    for item in resp.data:
        vec = list(item.embedding)
        if len(vec) > DB_VECTOR_DIM:
            raise ValueError(
                f"Embedding has {len(vec)} dims; column holds {DB_VECTOR_DIM}. "
                "Set EMBEDDING_DIMENSIONS to a smaller value."
            )
        vec.extend([0.0] * (DB_VECTOR_DIM - len(vec)))
        vectors.append(vec)
    return vectors
