"""Pembuatan embedding dan pencarian potongan SOP lewat pgvector."""

from __future__ import annotations

from functools import lru_cache

from sentence_transformers import SentenceTransformer

from tierone.config import load_settings


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """Muat model embedding sekali per proses, lalu pakai ulang."""
    return SentenceTransformer(load_settings().embed_model)


def embed(texts: list[str]) -> list[list[float]]:
    """Ubah daftar teks menjadi vektor ternormalisasi.

    Model paraphrase-multilingual tidak memakai prefix query/passage, jadi
    teks dikirim apa adanya.
    """
    if not texts:
        return []
    vectors = get_model().encode(texts, normalize_embeddings=True, convert_to_numpy=True)
    return vectors.tolist()
