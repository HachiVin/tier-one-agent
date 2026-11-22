"""Tiga tool agent: classify_complaint, search_sop, dan find_similar_cases."""

from __future__ import annotations

import numpy as np

from tierone.db import get_conn
from tierone.embed import embed


def build_search_sop_sql(include_internal: bool) -> str:
    """Susun SQL pencarian pasal; pasal internal_only dikecualikan kecuali diminta."""
    where = "" if include_internal else "WHERE NOT internal_only\n"
    return (
        "SELECT section, title, content, 1 - (embedding <=> %s) AS similarity\n"
        "FROM sop_chunks\n"
        f"{where}"
        "ORDER BY embedding <=> %s\n"
        "LIMIT %s"
    )


def search_sop(query: str, k: int = 4, include_internal: bool = False) -> list[dict]:
    """Cari k pasal SOP paling mirip dengan query memakai cosine distance.

    Hasil diurutkan dari similarity tertinggi; similarity = 1 - distance.
    Pasal internal (PRD 7.3) tidak ikut kecuali include_internal=True.
    Pencatatan ke agent_steps dilakukan oleh loop agent yang memanggil tool ini.
    """
    vector = np.asarray(embed([query], role="query")[0])
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(build_search_sop_sql(include_internal), (vector, vector, k))
        rows = cur.fetchall()
    return [
        {"section": section, "title": title, "content": content, "similarity": float(sim)}
        for section, title, content, sim in rows
    ]
