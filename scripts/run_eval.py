"""Eval Tier One: ukuran PRD bagian 4.

Pemakaian (di dalam container, karena butuh model embedding dan database):
    docker compose exec app python scripts/run_eval.py offline
    docker compose exec app python scripts/run_eval.py calibrate
    docker compose exec app python scripts/run_eval.py agent --confirm [--limit N]
    docker compose exec app python scripts/run_eval.py report

calibrate Sapuan ambang PRD 7.2 di set dev (248 ulasan di luar sampel 150). Tanpa LLM.
offline  Triage + cakupan + search_sop vs ambang untuk 150 keluhan uji dan irisan
         negasi, serta search_sop top-1 untuk 30 pertanyaan. Tanpa LLM.
agent    Agent penuh atas agent_40.jsonl ditambah fdef19. Memanggil Groq, jadi wajib
         --confirm. Aman dihentikan dan diulang: butir yang selesai dilewati.
report   Tulis docs/eval/report.json dan report.md dari hasil offline, database, dan label.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import eval_harness, eval_markdown, eval_offline, eval_report  # noqa: E402
from tierone.agent import MAX_STEPS, STEP_LIMIT_ERROR  # noqa: E402
from tierone.db import PostgresAuditStore, get_conn  # noqa: E402

EVAL_DIR = ROOT / "data" / "eval"
OUT_DIR = ROOT / "docs" / "eval"
OFFLINE_JSON = OUT_DIR / "offline.json"
ATTEMPTS_LOG = OUT_DIR / "agent_attempts.jsonl"
SESSIONS_LOG = OUT_DIR / "agent_sessions.jsonl"
# Kandidat Fraud berjalur kritis yang ikut dijalankan (keputusan 2026-11-28).
EXTRA_AGENT_IDS = ("ush_brimo-9a9e5e24c1fdef19",)
EVAL_SOURCE = "eval"


def git_revision() -> dict:
    """Commit kode; di container tanpa binary git, dibaca dari .git dan dirty tidak diketahui."""
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                                    capture_output=True, text=True, check=True).stdout.strip())
        return {"commit": head, "dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        pass
    ref = (ROOT / ".git" / "HEAD").read_text().strip()
    if ref.startswith("ref: "):
        name = ref[5:]
        path = ROOT / ".git" / name
        if path.exists():
            return {"commit": path.read_text().strip(), "dirty": None}
        packed = (ROOT / ".git" / "packed-refs").read_text().splitlines()
        ref = next(line.split()[0] for line in packed if line.endswith(" " + name))
    return {"commit": ref, "dirty": None}


def run_meta() -> dict:
    """Revisi kode, Triage, model, dan ambang; dicatat di awal setiap run."""
    import httpx

    from tierone.config import load_settings

    settings = load_settings()
    health = httpx.get(settings.triage_api_url.rstrip("/") + "/health", timeout=10).json()
    pinned = json.loads((EVAL_DIR / "triage_150.source.json").read_text(encoding="utf-8"))
    return {"waktu": datetime.now(UTC).isoformat(timespec="seconds"),
            **{f"kode_{k}": v for k, v in git_revision().items()},
            "triage_model_version": health["model_version"],
            "triage_revisi": pinned["triage"].split(", ", 1)[1],
            "llm_model": settings.llm_model, "embed_model": settings.embed_model,
            "ambang": settings.sop_similarity_threshold, "max_steps": MAX_STEPS}


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def cmd_offline() -> None:
    from tierone.config import load_settings
    from tierone.tools import classify_complaint, search_sop

    threshold = load_settings().sop_similarity_threshold
    meta = run_meta()
    sample = eval_offline.run_items(eval_offline.sample_items(), classify_complaint, search_sop,
                                    threshold)
    negasi = eval_offline.run_items(eval_offline.negation_items(), classify_complaint,
                                    search_sop, threshold)
    cached = {r["id"]: r["path"] for r in eval_offline.read_jsonl(EVAL_DIR / "triage_150.jsonl")}
    meta["jalur_beda_dari_triage_150"] = sum(cached[r["id"]] != r["path"] for r in sample)
    write_json(OFFLINE_JSON, {"meta": meta, "sampel": sample, "negasi": negasi,
                              "pertanyaan": eval_offline.question_rows(search_sop)})
    print(f"offline -> {OFFLINE_JSON}")


CALIBRATION_JSON = OUT_DIR / "calibration_dev.json"
# Skor per ulasan dev, ditulis baris demi baris supaya calibrate bisa dilanjutkan.
CALIBRATION_ROWS = OUT_DIR / "calibration_dev_rows.jsonl"
SWEEP = [round(0.78 + 0.01 * i, 2) for i in range(11)]


def cmd_calibrate() -> None:
    """Sapuan ambang 0,78-0,88 di set dev (248 ulasan di luar sampel 150). Tanpa LLM."""
    from scripts.eval_metrics import threshold_sweep
    from tierone.tools import classify_complaint, search_sop

    meta = run_meta()
    done = {}
    if CALIBRATION_ROWS.exists():
        done = {r["id"]: r for r in eval_offline.read_jsonl(CALIBRATION_ROWS)}
    print(f"skor dev tersimpan sebelumnya: {len(done)}")
    rows = eval_offline.calibrate_items(eval_offline.dev_items(), classify_complaint, search_sop,
                                        done, lambda row: append_jsonl(CALIBRATION_ROWS, row))
    table = threshold_sweep(rows, SWEEP, eval_offline.status_at)
    write_json(CALIBRATION_JSON, {"meta": meta, "set": "dev, reviews_398 di luar sample_150",
                                  "tabel": table, "baris": rows})
    for x in table:
        print(x["ambang"], x["semua"], x["dalam_cakupan"], x["tertangani_otomatis"],
              x["kritis_lolos"], x["belum_diketahui"])


class PostgresEvalStore(PostgresAuditStore):
    """AuditStore yang menandai keluhan eval dengan source='eval' dan external_id."""

    external_id: str | None = None

    def create_complaint(self, text: str, embedding: list[float]) -> int:
        import numpy as np

        with get_conn() as conn:
            return conn.execute(
                "INSERT INTO complaints (external_id, text, source, embedding)"
                " VALUES (%s, %s, %s, %s) RETURNING id",
                (self.external_id, text, EVAL_SOURCE, np.asarray(embedding)),
            ).fetchone()[0]

    def completed_items(self) -> set[str]:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT split_part(c.external_id, ':', 2) FROM complaints c"
                " WHERE c.source = %s AND (EXISTS (SELECT 1 FROM actions a"
                " WHERE a.complaint_id = c.id) OR EXISTS (SELECT 1 FROM agent_steps s"
                " WHERE s.complaint_id = c.id AND s.error = %s))",
                (EVAL_SOURCE, STEP_LIMIT_ERROR),
            ).fetchall()
        return {r[0] for r in rows}

    def attempt_count(self, item_id: str) -> int:
        with get_conn() as conn:
            return conn.execute(
                "SELECT count(*) FROM complaints WHERE source = %s"
                " AND split_part(external_id, ':', 2) = %s", (EVAL_SOURCE, item_id),
            ).fetchone()[0]


def agent_items() -> list[dict]:
    """Butir agent_40 ditambah EXTRA_AGENT_IDS, beserta teksnya."""
    texts = {r["id"]: r["text"] for r in eval_offline.read_jsonl(EVAL_DIR / "reviews_398.jsonl")}
    texts |= {r["id"]: r["text"]
              for r in eval_offline.read_jsonl(EVAL_DIR / "negation_draft.jsonl")}
    ids = [r["id"] for r in eval_offline.read_jsonl(EVAL_DIR / "agent_40.jsonl")]
    ids += [i for i in EXTRA_AGENT_IDS if i not in ids]
    return [{"id": i, "text": texts[i]} for i in ids]


def cmd_agent(limit: int | None) -> None:
    from tierone.agent import default_deps
    from tierone.config import load_settings
    from tierone.llm import OpenAICompatibleLLM

    llm = eval_harness.PacedLLM(OpenAICompatibleLLM(load_settings(), max_retries=0))
    store = PostgresEvalStore()
    deps = dataclasses.replace(default_deps(), llm=llm, store=store)
    items = agent_items()
    append_jsonl(SESSIONS_LOG, {**run_meta(), "butir": len(items), "limit": limit})
    tally = eval_harness.run_all(items, deps, store, llm,
                                 lambda row: append_jsonl(ATTEMPTS_LOG, row), limit)
    append_jsonl(SESSIONS_LOG, {"selesai": datetime.now(UTC).isoformat(), **tally})
    print(json.dumps(tally, ensure_ascii=False))


RUNS_SQL = """
SELECT c.id, c.external_id, a.decision, a.route_to, a.draft_reply, a.guard_flags
FROM complaints c LEFT JOIN actions a ON a.complaint_id = c.id
WHERE c.source = %s ORDER BY c.id
"""
STEPS_SQL = """
SELECT complaint_id, tool, tool_input, tokens_in, tokens_out, latency_ms, error
FROM agent_steps WHERE complaint_id = ANY(%s) ORDER BY complaint_id, step_no
"""


def draft_of(tool_input: object) -> str | None:
    """Draf pada satu percobaan submit_answer, diterima (dict) atau ditolak (teks mentah)."""
    if isinstance(tool_input, dict) and "arguments" in tool_input:
        try:
            tool_input = json.loads(tool_input["arguments"])
        except (TypeError, ValueError):
            return None
    return tool_input.get("draft_reply") if isinstance(tool_input, dict) else None


def summarize_attempt(row: tuple, steps: list[tuple]) -> dict:
    """Satu percobaan eval dari baris complaints/actions dan agent_steps-nya."""
    cid, ext_id, decision, route_to, draft, flags = row
    accepted = [s[2] for s in steps if s[1] == "submit_answer" and s[6] is None]
    step_limit = any(s[6] == STEP_LIMIT_ERROR for s in steps)
    return {"id": ext_id.split(":")[1], "external_id": ext_id, "complaint_id": cid,
            "status": "done" if decision else "failed",
            "failure": None if decision else ("step_limit" if step_limit else "error"),
            "decision": decision, "route_to": route_to, "draft_reply": draft,
            "guard_flags": list(flags or []),
            "category": accepted[-1].get("category") if accepted else None,
            "tools": [s[1] for s in steps if s[1]],
            "drafts": sum(bool(draft_of(s[2])) for s in steps if s[1] == "submit_answer"),
            "llm_steps": sum(s[1] is None and s[6] != STEP_LIMIT_ERROR for s in steps),
            "tokens_in": sum(s[3] for s in steps), "tokens_out": sum(s[4] for s in steps),
            "latency_ms": sum(s[5] for s in steps)}


def load_runs() -> tuple[list[dict], list[dict]]:
    """Percobaan final per butir (selesai atau batas langkah) dan percobaan gagal lainnya."""
    with get_conn() as conn:
        rows = conn.execute(RUNS_SQL, (EVAL_SOURCE,)).fetchall()
        steps = conn.execute(STEPS_SQL, ([r[0] for r in rows],)).fetchall()
    by_cid: dict[int, list[tuple]] = {}
    for s in steps:
        by_cid.setdefault(s[0], []).append(s)
    attempts = [summarize_attempt(r, by_cid.get(r[0], [])) for r in rows]
    final: dict[str, dict] = {}
    for a in attempts:
        if a["status"] == "done" or a["failure"] == "step_limit":
            final[a["id"]] = a
    failed = [a for a in attempts if final.get(a["id"]) is not a]
    return list(final.values()), failed


def cmd_report() -> None:
    from tierone.config import load_settings

    offline = json.loads(OFFLINE_JSON.read_text(encoding="utf-8"))
    runs, failed = load_runs()
    attempts = {}
    if ATTEMPTS_LOG.exists():
        attempts = {r["external_id"]: r for r in eval_offline.read_jsonl(ATTEMPTS_LOG)}
    report = eval_report.build_report(offline, agent_items(), runs, failed, attempts,
                                      eval_report.load_labels(),
                                      load_settings().sop_similarity_threshold)
    write_json(OUT_DIR / "report.json", report)
    (OUT_DIR / "report.md").write_text(eval_markdown.render(report), encoding="utf-8",
                                       newline="\n")
    print(f"laporan -> {OUT_DIR / 'report.md'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["offline", "calibrate", "agent", "report"])
    parser.add_argument("--confirm", action="store_true",
                        help="wajib untuk agent (memanggil LLM)")
    parser.add_argument("--limit", type=int, default=None, help="jumlah butir maksimum")
    args = parser.parse_args()
    if args.command == "offline":
        cmd_offline()
    elif args.command == "calibrate":
        cmd_calibrate()
    elif args.command == "agent":
        if not args.confirm:
            sys.exit("agent memanggil LLM; tambahkan --confirm bila sudah disetujui")
        cmd_agent(args.limit)
    else:
        cmd_report()
