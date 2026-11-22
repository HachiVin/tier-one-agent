"""Pembuatan embedding dan pencarian potongan SOP lewat pgvector."""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from tierone.config import load_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """Muat model embedding sekali per proses, lalu pakai ulang.

    Import ditunda ke sini supaya modul lain (dan pytest) tidak ikut memuat torch.
    """
    from sentence_transformers import SentenceTransformer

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
