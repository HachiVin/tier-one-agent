"""Bangun 200 riwayat kasus untuk find_similar_cases (rencana eval #4), tanpa LLM.

Sumbernya ulasan snapshot reviews_398.jsonl di luar sample_150, supaya butir eval
tidak menemukan dirinya sendiri. Keputusan diturunkan dari label manual dengan
aturan kebenaran eval (keputusan 5a): kritis atau di luar cakupan -> escalate,
selain itu handle. Unit diturunkan dari aspek dataset lewat matriks SOP-00.3.
Hanya embedding yang dihitung; disimpan sebagai complaints.source='riwayat'.
v_past_cases hanya membaca baris itu.

Pemakaian (di dalam container, karena butuh model embedding):
    docker compose exec app python scripts/build_history.py
Aman diulang: baris dengan external_id yang sama dilewati.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tierone.agent import OUT_OF_SCOPE_ROUTE_TO  # noqa: E402
from tierone.tools import ASPECT_TO_TYPES  # noqa: E402

EVAL_DIR = ROOT / "data" / "eval"
HISTORY_SEED = 20261128
HISTORY_SIZE = 200
SOURCE = "riwayat"
# Aspek dataset dalam cakupan -> unit SOP-00.3. Aspek transaksi ke Rekonsiliasi
# (selisih dana, transfer tidak sampai), sistem ke Teknis Aplikasi, keamanan ke
# Keamanan Akun (mengikuti kandidat akun_terkunci di ASPECT_TO_TYPES).
ASPECT_ROUTE: dict[str, str] = {
    "kualitas_transaksi": "Tim Rekonsiliasi",
    "kualitas_sistem": "Tim Teknis Aplikasi",
    "keamanan_privasi": "Tim Keamanan Akun",
}
REASON = "Riwayat kasus dari label manual: {why}. Bukan keputusan agent."


def read_jsonl(path: Path) -> list[dict]:
    """Baca JSON Lines."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def select_history(reviews: list[dict], sample_ids: set[str],
                   size: int = HISTORY_SIZE, seed: int = HISTORY_SEED) -> list[dict]:
    """Ambil size ulasan di luar sampel eval, acak dengan seed tetap, urut id."""
    pool = sorted((r for r in reviews if r["id"] not in sample_ids), key=lambda r: r["id"])
    return sorted(random.Random(seed).sample(pool, size), key=lambda r: r["id"])


def history_action(review: dict) -> dict:
    """Keputusan dan unit satu riwayat kasus dari label urgensi dan aspek dataset."""
    in_scope = bool(ASPECT_TO_TYPES.get(review["aspect"]))
    route_to = ASPECT_ROUTE[review["aspect"]] if in_scope else OUT_OF_SCOPE_ROUTE_TO
    if not in_scope:
        decision, why = "escalate", f"aspek {review['aspect']} di luar cakupan"
    elif review["urgency"] == "kritis":
        decision, why = "escalate", "urgensi kritis"
    else:
        decision, why = "handle", f"urgensi {review['urgency']}, dalam cakupan"
    return {"decision": decision, "route_to": route_to, "reason": REASON.format(why=why)}


def insert_history(rows: list[dict]) -> int:
    """Simpan riwayat ke complaints + actions; kembalikan jumlah baris baru."""
    import numpy as np

    from tierone.db import get_conn
    from tierone.embed import embed

    vectors = embed([r["text"] for r in rows], role="query")
    added = 0
    with get_conn() as conn:
        for row, vector in zip(rows, vectors, strict=True):
            cid = conn.execute(
                "INSERT INTO complaints (external_id, text, source, aspect, urgency, embedding)"
                " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (external_id) DO NOTHING"
                " RETURNING id",
                (f"{SOURCE}:{row['id']}", row["text"], SOURCE, row["aspect"], row["urgency"],
                 np.asarray(vector)),
            ).fetchone()
            if cid is None:
                continue
            action = history_action(row)
            conn.execute(
                "INSERT INTO actions (complaint_id, decision, route_to, reason)"
                " VALUES (%s, %s, %s, %s)",
                (cid[0], action["decision"], action["route_to"], action["reason"]),
            )
            added += 1
    return added


def main() -> None:
    reviews = read_jsonl(EVAL_DIR / "reviews_398.jsonl")
    sample_ids = {r["id"] for r in read_jsonl(EVAL_DIR / "sample_150.jsonl")}
    rows = select_history(reviews, sample_ids)
    added = insert_history(rows)
    source = {"dibuat_oleh": "scripts/build_history.py", "seed": HISTORY_SEED,
              "jumlah": len(rows), "dari": "reviews_398.jsonl di luar sample_150.jsonl",
              "ids": [r["id"] for r in rows]}
    (EVAL_DIR / "riwayat_200.source.json").write_text(
        json.dumps(source, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{added} riwayat baru, {len(rows) - added} sudah ada")


if __name__ == "__main__":
    main()
