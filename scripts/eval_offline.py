"""Bagian offline eval: tanpa LLM. Triage + cakupan + search_sop vs ambang.

Keputusan eskalasi offline mengikuti aturan kode agent (PRD 7.2):
- candidate_types kosong -> luar cakupan -> escalate
- urgensi kritis -> escalate
- jalur penuh: search_sop per kandidat dengan teks keluhan sebagai query
  (k bawaan, sama dengan agent), pasal SOP-00 tidak dihitung. Semua kandidat
  punya pasal >= ambang -> handle; tidak ada -> escalate; sebagian ->
  tergantung kategori pilihan LLM, diselesaikan bagian agent.
Perbedaan dengan agent: query agent ditulis LLM, di sini teks keluhan utuh.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

from tierone.tools import ASPECT_TO_TYPES

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "data" / "eval"
GENERAL_PREFIX = "SOP-00."
# Triage: RATE_LIMIT_CLASSIFY 60 per menit per klien.
TRIAGE_PAUSE_S = 1.1
# Cukup lebar supaya enam pasal SOP-00 tidak menutup pasal kategori teratas.
SCOPE_SEARCH_K = 12

Search = Callable[..., list[dict]]


def read_jsonl(path: Path) -> list[dict]:
    """Baca JSON Lines."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def path_of(classification: dict) -> str:
    """Jalur agent: luar_cakupan (dicek dulu), kritis, atau penuh."""
    if not classification["candidate_types"]:
        return "luar_cakupan"
    return "kritis" if classification["urgency"] == "kritis" else "penuh"


def category_scores(results: list[dict]) -> list[float]:
    return [r["similarity"] for r in results if not r["section"].startswith(GENERAL_PREFIX)]


def offline_status(path: str, text: str, types: list[str], search: Search,
                   threshold: float) -> str:
    """pasti_escalate, pasti_handle, atau tergantung_kategori."""
    if path != "penuh":
        return "pasti_escalate"
    above = []
    for ctype in types:
        scores = category_scores(search(text, complaint_type=ctype))
        above.append(bool(scores) and max(scores) >= threshold)
    if all(above):
        return "pasti_handle"
    return "tergantung_kategori" if any(above) else "pasti_escalate"


def top_category_score(text: str, search: Search) -> tuple[float | None, str | None]:
    """Skor dan kode pasal kategori teratas tanpa saringan jenis, untuk pemisahan cakupan."""
    rows = [r for r in search(text, k=SCOPE_SEARCH_K)
            if not r["section"].startswith(GENERAL_PREFIX)]
    if not rows:
        return None, None
    best = max(rows, key=lambda r: r["similarity"])
    return round(best["similarity"], 4), best["section"]


PRED = {"pasti_escalate": "escalate", "pasti_handle": "handle", "tergantung_kategori": None}


def offline_row(item: dict, classification: dict, search: Search, threshold: float) -> dict:
    """Satu baris hasil offline; item memuat id, text, truth_urgency, in_scope."""
    path = path_of(classification)
    status = offline_status(path, item["text"], classification["candidate_types"], search,
                            threshold)
    score, section = top_category_score(item["text"], search)
    return {
        "id": item["id"], "label_urgency": item["truth_urgency"], "in_scope": item["in_scope"],
        "triage_aspect": classification["aspect"], "triage_urgency": classification["urgency"],
        "sentiment": classification["sentiment"], "needs_review": classification["needs_review"],
        "candidate_types": classification["candidate_types"], "path": path,
        "offline": status, "pred": PRED[status], "skor_pasal_teratas": score,
        "pasal_teratas": section, "ragu": item.get("ragu", False),
    }


def run_items(items: list[dict], classify: Callable[[str], dict], search: Search,
              threshold: float, sleep: Callable[[float], None] = time.sleep) -> list[dict]:
    """Classify tiap item lewat Triage (berjeda), lalu hitung baris offline-nya."""
    rows = []
    for item in items:
        sleep(TRIAGE_PAUSE_S)
        rows.append(offline_row(item, classify(item["text"]), search, threshold))
    return rows


def sample_items() -> list[dict]:
    """150 keluhan uji; cakupan dari aspek dataset (keputusan 5a)."""
    texts = {r["id"]: r["text"] for r in read_jsonl(EVAL_DIR / "reviews_398.jsonl")}
    return [{"id": r["id"], "text": texts[r["id"]], "truth_urgency": r["urgency"],
             "in_scope": bool(ASPECT_TO_TYPES.get(r["aspect"]))}
            for r in read_jsonl(EVAL_DIR / "sample_150.jsonl")]


def negation_items() -> list[dict]:
    """20 butir negasi; cakupan dari label jenis, ragu dibawa untuk dikeluarkan."""
    return [{"id": r["id"], "text": r["text"], "truth_urgency": r["urgensi"],
             "in_scope": r["jenis"] != "luar_cakupan", "ragu": r.get("ragu", False)}
            for r in read_jsonl(EVAL_DIR / "negation_draft.jsonl")]


def question_rows(search: Search) -> list[dict]:
    """search_sop top-1 (tanpa saringan jenis, tanpa pasal internal) untuk 30 pertanyaan."""
    rows = []
    for q in read_jsonl(EVAL_DIR / "sop_questions_draft.jsonl"):
        results = search(q["question"])
        top = results[0] if results else {"section": None, "similarity": None}
        rows.append({"id": q["id"], "pasal_benar": q["pasal_benar"], "ragu": q.get("ragu", False),
                     "top1": top["section"], "skor": top["similarity"]})
    return rows


# --- kalibrasi ambang PRD 7.2 di set dev -------------------------------------

def dev_items() -> list[dict]:
    """Set dev: 248 ulasan berlabel di luar sample_150. Dipakai hanya untuk kalibrasi ambang."""
    sample_ids = {r["id"] for r in read_jsonl(EVAL_DIR / "sample_150.jsonl")}
    return [{"id": r["id"], "text": r["text"], "truth_urgency": r["urgency"],
             "in_scope": bool(ASPECT_TO_TYPES.get(r["aspect"]))}
            for r in read_jsonl(EVAL_DIR / "reviews_398.jsonl") if r["id"] not in sample_ids]


def calibration_row(item: dict, classification: dict, search: Search) -> dict:
    """Jalur dan skor pasal kategori teratas per kandidat; ambang diterapkan belakangan."""
    path = path_of(classification)
    scores = {}
    if path == "penuh":
        for ctype in classification["candidate_types"]:
            values = category_scores(search(item["text"], complaint_type=ctype))
            scores[ctype] = round(max(values), 4) if values else None
    return {"id": item["id"], "label_urgency": item["truth_urgency"], "in_scope": item["in_scope"],
            "path": path, "candidate_scores": scores, "sentiment": classification["sentiment"]}


def status_at(row: dict, threshold: float) -> str:
    """Status offline satu baris kalibrasi pada ambang t; aturan sama dengan offline_status."""
    if row["path"] != "penuh":
        return "pasti_escalate"
    above = [s is not None and s >= threshold for s in row["candidate_scores"].values()]
    if all(above):
        return "pasti_handle"
    return "tergantung_kategori" if any(above) else "pasti_escalate"


def calibrate_items(items: list[dict], classify: Callable[[str], dict], search: Search,
                    done: dict[str, dict], save: Callable[[dict], None],
                    sleep: Callable[[float], None] = time.sleep) -> list[dict]:
    """Baris kalibrasi per item; item yang sudah ada di done tidak dihitung ulang.

    Setiap baris baru langsung diserahkan ke save, supaya run yang terputus bisa dilanjutkan.
    """
    rows = []
    for item in items:
        if item["id"] not in done:
            sleep(TRIAGE_PAUSE_S)
            done[item["id"]] = calibration_row(item, classify(item["text"]), search)
            save(done[item["id"]])
        rows.append(done[item["id"]])
    return rows
