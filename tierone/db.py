"""Koneksi PostgreSQL dan pencatatan jejak audit."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from pgvector.psycopg import register_vector

from tierone.config import load_settings


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    """Buka koneksi ke DATABASE_URL dengan tipe vector terdaftar.

    Transaksi di-commit bila blok selesai tanpa error, di-rollback bila ada
    exception, lalu koneksi ditutup.
    """
    database_url = load_settings().database_url
    if not database_url:
        raise RuntimeError("DATABASE_URL belum diisi di .env")
    with psycopg.connect(database_url) as conn:
        register_vector(conn)
        yield conn
