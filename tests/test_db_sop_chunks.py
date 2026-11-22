"""Tes isi sop_chunks di database sungguhan; dilewati bila database tidak tersedia."""

from __future__ import annotations

import pytest


@pytest.fixture
def conn():
    import psycopg

    from tierone.db import get_conn

    try:
        with get_conn() as connection:
            yield connection
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"database tidak tersedia: {exc}")


def test_db_has_exactly_six_general_rows_all_from_umum(conn) -> None:
    # NULL di complaint_type berarti "berlaku umum"; baris lain yang NULL akan
    # bocor ke semua filter search_sop.
    rows = conn.execute(
        "SELECT doc, section FROM sop_chunks WHERE complaint_type IS NULL ORDER BY section"
    ).fetchall()
    assert len(rows) == 6
    assert {doc for doc, _ in rows} == {"00-umum.md"}
