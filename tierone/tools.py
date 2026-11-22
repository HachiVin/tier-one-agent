"""Tiga tool agent: classify_complaint, search_sop, dan find_similar_cases."""

from __future__ import annotations

import numpy as np

from tierone.db import get_conn
from tierone.embed import embed

SEARCH_SOP_SQL = """
SELECT section, title, content, 1 - (embedding <=> %s) AS similarity
FROM sop_chunks
ORDER BY embedding <=> %s
LIMIT %s
"""


def search_sop(query: str, k: int = 4) -> list[dict]:
    """Cari k pasal SOP paling mirip dengan query memakai cosine distance.

    Hasil diurutkan dari similarity tertinggi; similarity = 1 - distance.
    Pencatatan ke agent_steps dilakukan oleh loop agent yang memanggil tool ini.
    """
    vector = np.asarray(embed([query])[0])
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(SEARCH_SOP_SQL, (vector, vector, k))
        rows = cur.fetchall()
    return [
        {"section": section, "title": title, "content": content, "similarity": float(sim)}
        for section, title, content, sim in rows
    ]
