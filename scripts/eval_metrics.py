"""Fungsi hitung eval yang murni: tanpa database, tanpa model, tanpa jaringan.

Setiap angka dikembalikan bersama n-nya. Label yang ditandai ragu dikeluarkan
dari akurasi kolom yang ditandai dan dilaporkan terpisah.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from statistics import mean, median

# Harga Groq openai/gpt-oss-20b, USD per 1 juta token (dicek 2026-11-28).
PRICE_IN_PER_M = 0.075
PRICE_OUT_PER_M = 0.30
# Tool yang dipilih LLM; tool otomatis (fetch_sop_section, get_definition,
# get_reply_guide) dan classify_complaint tidak dihitung dalam urutan tool.
CHOSEN_TOOLS = ("search_sop", "find_similar_cases", "submit_answer")


def ratio(k: int, n: int) -> dict:
    """k dari n beserta persennya; persen None bila n nol."""
    return {"k": k, "n": n, "persen": round(100 * k / n, 1) if n else None}


def p95(values: list[float]) -> float | None:
    """Persentil 95 metode nearest-rank; None bila kosong."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def summary(values: list[float]) -> dict:
    """Ringkasan sebaran: n, min, kuartil, maks, rata-rata."""
    if not values:
        return {"n": 0}
    ordered = sorted(values)

    def q(p: float) -> float:
        return round(ordered[min(len(ordered) - 1, math.floor(p * (len(ordered) - 1)))], 4)

    return {"n": len(ordered), "min": round(ordered[0], 4), "p25": q(0.25),
            "median": round(median(ordered), 4), "p75": q(0.75), "max": round(ordered[-1], 4),
            "rata_rata": round(mean(ordered), 4)}


def escalation_truth(urgency: str, in_scope: bool) -> str:
    """Kebenaran eskalasi (keputusan 5a): kritis atau di luar cakupan -> escalate."""
    return "escalate" if urgency == "kritis" or not in_scope else "handle"


def escalation_scores(items: list[dict]) -> dict:
    """Akurasi eskalasi atas item {truth, pred, in_scope, praise, label_kritis}.

    pred None berarti belum diketahui (tergantung kategori dan belum dijalankan);
    item itu tidak masuk penyebut dan dihitung terpisah.
    """
    known = [i for i in items if i["pred"] is not None]
    in_scope = [i for i in known if i["in_scope"]]
    over = [i for i in known if i["truth"] == "handle" and i["pred"] == "escalate"]
    critical = [i for i in known if i["label_kritis"]]
    return {
        "semua": ratio(sum(i["truth"] == i["pred"] for i in known), len(known)),
        "dalam_cakupan": ratio(sum(i["truth"] == i["pred"] for i in in_scope), len(in_scope)),
        "tertangani_otomatis": ratio(sum(i["pred"] == "handle" for i in known), len(known)),
        "belum_diketahui": len(items) - len(known),
        "over_eskalasi": ratio(len(over), len(known)),
        "pujian_over_eskalasi": ratio(sum(i["praise"] for i in over), len(over)),
        "kritis_lolos": ratio(sum(i["pred"] == "handle" for i in critical), len(critical)),
    }


def escalation_bounds(items: list[dict]) -> dict:
    """Batas bawah dan atas akurasi bila item tergantung kategori semuanya salah/benar."""
    known = sum(i["truth"] == i["pred"] for i in items if i["pred"] is not None)
    unknown = sum(i["pred"] is None for i in items)
    return {"bawah": ratio(known, len(items)), "atas": ratio(known + unknown, len(items))}


def labeled_accuracy(pairs: Iterable[tuple[object, object, bool]]) -> dict:
    """Akurasi atas (label, prediksi, ragu); pasangan ragu dilaporkan terpisah."""
    pairs = list(pairs)
    sure = [(label, pred) for label, pred, ragu in pairs if not ragu]
    doubt = [(label, pred) for label, pred, ragu in pairs if ragu]
    return {"akurasi": ratio(sum(a == b for a, b in sure), len(sure)),
            "ragu": ratio(sum(a == b for a, b in doubt), len(doubt))}


def tool_sequence_counts(sequences: Iterable[list[str]]) -> list[dict]:
    """Frekuensi urutan tool pilihan LLM, terbanyak dulu."""
    counts = Counter(" → ".join(t for t in seq if t in CHOSEN_TOOLS) or "(tanpa LLM)"
                     for seq in sequences)
    return [{"urutan": seq, "n": n} for seq, n in counts.most_common()]


def cost_usd(tokens_in: int, tokens_out: int) -> float:
    """Biaya token dengan harga Groq di atas."""
    return tokens_in * PRICE_IN_PER_M / 1e6 + tokens_out * PRICE_OUT_PER_M / 1e6


def separation(in_scope: list[float], out_scope: list[float], threshold: float) -> dict:
    """Skor pasal teratas dalam vs luar cakupan, dan porsi tiap kelompok di atas ambang."""
    def above(values: list[float]) -> dict:
        return ratio(sum(v >= threshold for v in values), len(values))

    pairs = [(a, b) for a in in_scope for b in out_scope]
    auc = (sum(1.0 if a > b else 0.5 if a == b else 0.0 for a, b in pairs) / len(pairs)
           if pairs else None)
    return {"dalam_cakupan": summary(in_scope), "luar_cakupan": summary(out_scope),
            "di_atas_ambang": {"dalam_cakupan": above(in_scope), "luar_cakupan": above(out_scope)},
            "auc": round(auc, 3) if auc is not None else None}


def threshold_sweep(rows: list[dict], thresholds: list[float],
                    status_at: object) -> list[dict]:
    """Ukuran eskalasi offline per ambang. status_at(row, t) -> status offline."""
    pred = {"pasti_escalate": "escalate", "pasti_handle": "handle", "tergantung_kategori": None}
    table = []
    for t in thresholds:
        items = [{"truth": escalation_truth(r["label_urgency"], r["in_scope"]),
                  "pred": pred[status_at(r, t)], "in_scope": r["in_scope"],
                  "praise": r["sentiment"] == "positif",
                  "label_kritis": r["label_urgency"] == "kritis"} for r in rows]
        table.append({"ambang": t, **escalation_scores(items), "batas": escalation_bounds(items)})
    return table
