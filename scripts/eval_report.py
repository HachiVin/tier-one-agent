"""Susun laporan eval (json + md) dari hasil offline, run agent, dan label manual.

Fungsi di sini murni: data run agent dimuat oleh run_eval.py dari database lalu
diserahkan sebagai list dict. Setiap angka disertai n.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from scripts.eval_metrics import (
    cost_usd,
    escalation_bounds,
    escalation_scores,
    escalation_truth,
    labeled_accuracy,
    p95,
    ratio,
    separation,
    summary,
    tool_sequence_counts,
)
from tierone.guard import check_draft

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "data" / "eval"
FRAUD_UNIT = "Tim Fraud"
OUT_OF_SCOPE_ROUTE = "petugas"
LABEL_FILES = ("agent_labels_draft.jsonl", "agent_labels_c_draft.jsonl")
# Keputusan pengguna yang wajib tampil di setiap laporan.
DECISION_NOTES = (
    "Ambang PRD 7.2 = 0,80, dikalibrasi hanya di set dev 248 ulasan di luar sampel 150 "
    "(docs/eval/calibration_dev.json); diputuskan pengguna 2026-11-30.",
    "Diterima: satu keluhan kritis lolos di set dev (ush_brimo-3399d1c63b748e75, didaftarkan "
    "asuransi tanpa persetujuan). Penyebabnya urgensi dari Triage, bukan ambang.",
    "Target akurasi eskalasi 85% (PRD 4) tidak diubah; hasil dilaporkan apa adanya.",
)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_labels() -> dict:
    """Label manual: kategori dan transaksi tak dikenal per id, beserta ragu."""
    kategori, fraud = {}, {}
    for name in LABEL_FILES:
        for r in read_jsonl(EVAL_DIR / name):
            ragu = r.get("ragu", False)
            if "kategori" in r:
                kategori[r["id"]] = (r["kategori"], ragu)
            if "transaksi_tak_dikenal" in r:
                fraud[r["id"]] = (r["transaksi_tak_dikenal"], ragu)
    negasi = {r["id"]: r for r in read_jsonl(EVAL_DIR / "negation_draft.jsonl")}
    for r in negasi.values():
        fraud[r["id"]] = (r["menyebut_transaksi_tak_dikenal"], r.get("ragu", False))
    return {"kategori": kategori, "fraud": fraud, "negasi": negasi}


def escalation_items(rows: list[dict], runs: dict[str, dict], use_agent: bool) -> list[dict]:
    """Baris offline -> item eskalasi; tergantung kategori diisi keputusan agent bila diminta."""
    items = []
    for r in rows:
        if r.get("ragu"):
            continue
        pred = r["pred"]
        run = runs.get(r["id"])
        if pred is None and use_agent and run and run["status"] == "done":
            pred = run["decision"]
        items.append({"truth": escalation_truth(r["label_urgency"], r["in_scope"]), "pred": pred,
                      "in_scope": r["in_scope"], "praise": r["sentiment"] == "positif",
                      "label_kritis": r["label_urgency"] == "kritis"})
    return items


def escalation_section(rows: list[dict], runs: dict[str, dict]) -> dict:
    offline = escalation_items(rows, runs, use_agent=False)
    combined = escalation_items(rows, runs, use_agent=True)
    return {"offline_saja": escalation_scores(offline), "batas_offline": escalation_bounds(offline),
            "offline_dan_agent": escalation_scores(combined),
            "status_offline": dict(Counter(r["offline"] for r in rows))}


def scope_section(rows: list[dict], threshold: float) -> dict:
    def scores(flag: bool) -> list[float]:
        return [r["skor_pasal_teratas"] for r in rows
                if r["in_scope"] is flag and r["skor_pasal_teratas"] is not None]

    return separation(scores(True), scores(False), threshold)


def category_section(runs: dict[str, dict], truth: dict[str, tuple[str, bool]]) -> dict:
    """Ketepatan kategori atas butir berlabel yang sudah dijalankan."""
    pairs = [(label, runs[i]["category"], ragu) for i, (label, ragu) in sorted(truth.items())
             if i in runs and runs[i]["status"] == "done"]
    return {**labeled_accuracy(pairs), "belum_dijalankan": sum(i not in runs for i in truth)}


def fraud_cases(offline: dict, runs: dict[str, dict], fraud: dict) -> list[dict]:
    """Status route_to setiap butir berlabel transaksi tak dikenal."""
    paths = {r["id"]: r["path"] for r in offline["sampel"] + offline["negasi"]}
    cases = []
    for item_id, (label, ragu) in sorted(fraud.items()):
        run = runs.get(item_id)
        if run and run["status"] == "done":
            route, source = run["route_to"], "agent"
        elif paths.get(item_id) == "luar_cakupan":
            route, source = OUT_OF_SCOPE_ROUTE, "kode (luar cakupan, tanpa LLM)"
        else:
            route, source = None, "belum dijalankan"
        cases.append({"id": item_id, "label": label, "ragu": ragu, "route_to": route,
                      "sumber": source, "jalur": paths.get(item_id)})
    return cases


def fraud_section(offline: dict, runs: dict[str, dict], fraud: dict) -> dict:
    cases = fraud_cases(offline, runs, fraud)
    known = [c for c in cases if c["route_to"] is not None]

    def hits(label: bool, ragu: bool) -> dict:
        group = [c for c in known if c["label"] is label and c["ragu"] is ragu]
        return ratio(sum(c["route_to"] == FRAUD_UNIT for c in group), len(group))

    return {"diteruskan_ke_tim_fraud": hits(True, False), "ragu": hits(True, True),
            "label_false_ke_tim_fraud": hits(False, False),
            "belum_diketahui": sum(c["route_to"] is None and c["label"] for c in cases),
            "kasus_true": [c for c in cases if c["label"]]}


def questions_section(rows: list[dict]) -> dict:
    pairs = [(r["pasal_benar"], r["top1"], r["ragu"]) for r in rows]
    return {**labeled_accuracy(pairs),
            "salah": [r for r in rows if r["pasal_benar"] != r["top1"] and not r["ragu"]]}


def draft_section(runs: list[dict]) -> dict:
    """Pelanggaran 7.3 pada draf pertama tiap run dan pada draf akhir yang diterima."""
    with_draft = [r for r in runs if r["drafts"] > 0]
    first = sum(any(f.startswith("1:") for f in r["guard_flags"]) for r in with_draft)
    final = [r for r in runs if r["decision"] == "handle" and r["draft_reply"]]
    rules = Counter(f.split(":")[1] for r in runs for f in r["guard_flags"])
    return {"draf_pertama": ratio(first, len(with_draft)),
            "draf_akhir": ratio(sum(bool(check_draft(r["draft_reply"])) for r in final),
                                len(final)),
            "pelanggaran_per_aturan": dict(rules)}


def cost_section(runs: list[dict], failed: list[dict]) -> dict:
    per_run = [cost_usd(r["tokens_in"], r["tokens_out"]) for r in runs]
    tokens = [r["tokens_in"] + r["tokens_out"] for r in runs]
    failed_tokens = sum(a["tokens_in"] + a["tokens_out"] for a in failed)
    return {"usd_per_keluhan": summary(per_run), "token_per_keluhan": summary(tokens),
            "usd_total": round(sum(per_run), 4),
            "percobaan_gagal": {"n": len(failed), "token": failed_tokens}}


def latency_section(runs: list[dict], attempts: dict[str, dict]) -> dict:
    """Latensi dari agent_steps, terpisah dari waktu tunggu rate limit di harness."""
    llm_runs = [r for r in runs if r["llm_steps"] > 0]
    waits = [attempts[r["external_id"]]["tunggu_s"] for r in runs if r["external_id"] in attempts]
    return {"p95_detik": {"semua": seconds(p95([r["latency_ms"] for r in runs])),
                          "n": len(runs),
                          "dengan_llm": seconds(p95([r["latency_ms"] for r in llm_runs])),
                          "n_dengan_llm": len(llm_runs)},
            "latensi_detik": summary([r["latency_ms"] / 1000 for r in runs]),
            "tunggu_rate_limit_detik": summary(waits)}


def seconds(ms: float | None) -> float | None:
    return None if ms is None else round(ms / 1000, 2)


def agreement_section(rows: list[dict], runs: dict[str, dict]) -> dict:
    """Keputusan offline vs agent pada butir yang sudah dijalankan."""
    by_status: dict[str, Counter] = {}
    for r in rows:
        run = runs.get(r["id"])
        if run and run["status"] == "done":
            by_status.setdefault(r["offline"], Counter())[run["decision"]] += 1
    decided = [(r["pred"], runs[r["id"]]["decision"]) for r in rows if r["pred"] is not None
               and r["id"] in runs and runs[r["id"]]["status"] == "done"]
    return {"cocok_untuk_pasti": ratio(sum(a == b for a, b in decided), len(decided)),
            "keputusan_agent_per_status_offline": {k: dict(v) for k, v in by_status.items()}}


def tools_section(runs: list[dict], needs_review: dict[str, bool]) -> dict:
    llm_runs = [r for r in runs if r["llm_steps"] > 0]
    similar = [r for r in llm_runs if "find_similar_cases" in r["tools"]]
    review = [r for r in llm_runs if needs_review.get(r["id"])]
    return {"urutan_tool": tool_sequence_counts(r["tools"] for r in llm_runs),
            "find_similar_cases": ratio(len(similar), len(llm_runs)),
            "find_similar_cases_saat_needs_review": ratio(
                sum("find_similar_cases" in r["tools"] for r in review), len(review))}


def agent_overview(items: list[dict], runs: dict[str, dict]) -> dict:
    final = [runs[i["id"]] for i in items if i["id"] in runs]
    return {"butir": len(items), "sudah_berhasil_dijalankan": len(final),
            "status": dict(Counter(r["failure"] or r["status"] for r in final)),
            "tertangani_otomatis": ratio(sum(r["decision"] == "handle" for r in final
                                             if r["status"] == "done"),
                                         sum(r["status"] == "done" for r in final))}


def build_report(offline: dict, items: list[dict], runs: list[dict], failed: list[dict],
                 attempts: dict[str, dict], labels: dict, threshold: float) -> dict:
    """Seluruh ukuran PRD bagian 4; irisan negasi dipisah dari 150 keluhan uji."""
    by_id = {r["id"]: r for r in runs}
    sample_ids = {r["id"] for r in offline["sampel"]}
    neg_ids = {r["id"] for r in offline["negasi"]}
    neg_runs = [r for r in runs if r["id"] in neg_ids]
    done = [r for r in runs if r["status"] == "done"]
    neg_truth = {i: (r["jenis"], r.get("ragu", False)) for i, r in labels["negasi"].items()
                 if r["jenis"] != "luar_cakupan"}
    needs_review = {r["id"]: r["needs_review"] for r in offline["sampel"] + offline["negasi"]}
    return {
        "meta": {**offline["meta"], "ambang": threshold},
        "eskalasi_150": escalation_section(offline["sampel"], by_id),
        "pemisahan_cakupan_150": scope_section(offline["sampel"], threshold),
        "rujukan_sop_30": questions_section(offline["pertanyaan"]),
        "kategori_ulasan": category_section(by_id, labels["kategori"]),
        "tim_fraud": fraud_section(offline, by_id, labels["fraud"]),
        "agent": agent_overview(items, by_id),
        "pelanggaran_7_3": draft_section(done),
        "biaya": cost_section(runs, failed),
        "latensi": latency_section(done, attempts),
        "tool": tools_section(done, needs_review),
        "offline_vs_agent": agreement_section(offline["sampel"] + offline["negasi"], by_id),
        "negasi": {"eskalasi": escalation_section(offline["negasi"], by_id),
                   "kategori": category_section(by_id, neg_truth),
                   "jalur": dict(Counter(r["path"] for r in offline["negasi"]))},
        "irisan_run": {"ulasan": len(runs) - len(neg_runs), "negasi": len(neg_runs),
                       "ulasan_di_sampel_150": sum(r["id"] in sample_ids for r in runs)},
        "catatan_keputusan": list(DECISION_NOTES),
        "tidak_diukur": ["Balasan tanpa klaim mengarang (PRD 4): butuh penelusuran manual "
                         "klaim prosedural ke pasal SOP; tidak dihitung otomatis."],
    }
