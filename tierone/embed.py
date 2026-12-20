"""Pembuatan embedding dan pencarian potongan SOP lewat pgvector."""

from __future__ import annotations

import time
from functools import lru_cache
from typing import TYPE_CHECKING

from tierone.config import load_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

ROLES = ("query", "passage")


def prefix_for(model_name: str, role: str) -> str:
    """Kembalikan prefix teks untuk model dan peran tertentu.

    Keluarga e5 dilatih dengan penanda "query: " dan "passage: " agar model
    membedakan pertanyaan pendek dari dokumen panjang; tanpa penanda itu
    kualitas pencariannya turun. Model lain tidak memakai prefix.
    """
    if role not in ROLES:
        raise ValueError(f"role harus 'query' atau 'passage', bukan {role!r}")
    return f"{role}: " if "e5" in model_name.lower() else ""


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """Muat model embedding sekali per proses, lalu pakai ulang.

    Import ditunda ke sini supaya modul lain (dan pytest) tidak ikut memuat torch.
    """
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(load_settings().embed_model)


def warm_up() -> float:
    """Muat model embedding sekarang dan kembalikan lama pemuatannya dalam detik.

    Dipanggil sekali saat app start, supaya permintaan pertama tidak menanggung
    pemuatan model. Bila model sudah termuat, hasilnya mendekati nol.
    """
    started = time.perf_counter()
    get_model()
    return time.perf_counter() - started


def model_loaded() -> bool:
    """True bila model embedding sudah ada di memori proses ini; tidak memuat apa pun."""
    return get_model.cache_info().currsize > 0


def embed(texts: list[str], role: str) -> list[list[float]]:
    """Ubah daftar teks menjadi vektor ternormalisasi sesuai perannya.

    role "query" untuk teks pencarian, "passage" untuk isi dokumen yang disimpan.
    """
    prefix = prefix_for(load_settings().embed_model, role)
    if not texts:
        return []
    vectors = get_model().encode(
        [prefix + t for t in texts], normalize_embeddings=True, convert_to_numpy=True
    )
    return vectors.tolist()
