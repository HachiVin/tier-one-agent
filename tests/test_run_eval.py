"""Tes harness eval dengan LLM tiruan bernaskah: resume, 429, jeda TPM, dan hitungan laporan."""

from __future__ import annotations

from typing import Any

from scripts import eval_harness
from scripts.eval_harness import PacedLLM, run_all
from scripts.eval_metrics import escalation_scores, labeled_accuracy, p95
from scripts.eval_report import draft_section, fraud_section
from scripts.run_eval import summarize_attempt
from tests.test_agent import (
    FakeStore,
    ScriptedLLM,
    answer,
    call,
    classification,
    make_deps,
    reply,
    search_call,
)
from tierone.agent import MAX_STEPS, STEP_LIMIT_ERROR
from tierone.llm import RateLimitedError

TPM_429 = RateLimitedError("Error code: 429 - Rate limit reached on tokens per minute (TPM)", "7")
TPD_429 = RateLimitedError("Error code: 429 - Rate limit reached on tokens per day (TPD)", None)
ITEMS = [{"id": f"b{i}", "text": f"keluhan {i}"} for i in range(4)]


class Clock:
    """Jam tiruan: sleep memajukan waktu tanpa menunggu sungguhan."""

    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


class MemoryEvalStore(FakeStore):
    """FakeStore ditambah external_id per keluhan, seperti PostgresEvalStore."""

    def __init__(self) -> None:
        super().__init__()
        self.external_id: str | None = None
        self.ext: dict[int, str] = {}
        self.final: set[int] = set()

    def create_complaint(self, text: str, embedding: list[float]) -> int:
        cid = super().create_complaint(text, embedding)
        self.ext[cid] = self.external_id
        return cid

    def log_step(self, complaint_id, step_no, tool, *args: Any) -> None:
        super().log_step(complaint_id, step_no, tool, *args)
        if args[-1] == STEP_LIMIT_ERROR:
            self.final.add(complaint_id)

    def save_action(self, complaint_id: int, output: Any, guard_flags: list[str]) -> None:
        super().save_action(complaint_id, output, guard_flags)
        self.final.add(complaint_id)

    def completed_items(self) -> set[str]:
        return {self.ext[c].split(":")[1] for c in self.final}

    def attempt_count(self, item_id: str) -> int:
        return sum(e.split(":")[1] == item_id for e in self.ext.values())


ESCALATE = reply(call("submit_answer", **answer("dana_tidak_masuk", "escalate", [],
                                                urgency="kritis")))


def harness(script: list, repeat=ESCALATE, urgency: str = "kritis"):
    clock = Clock()
    inner = ScriptedLLM(script, repeat=repeat)
    llm = PacedLLM(inner, sleep=clock.sleep, clock=clock.now)
    deps = make_deps(classification(["dana_tidak_masuk", "transaksi_gagal"], urgency=urgency), llm)
    store = MemoryEvalStore()
    deps.store = store
    log: list[dict] = []
    return clock, inner, llm, deps, store, log


def go(items, deps, store, llm, log, clock, limit=None) -> dict:
    return run_all(items, deps, store, llm, log.append, limit, clock=clock.now, sleep=clock.sleep)


def test_resume_skips_finished_items_in_seeded_order() -> None:
    clock, _, llm, deps, store, log = harness([])

    first = go(ITEMS, deps, store, llm, log, clock, limit=2)
    second = go(ITEMS, deps, store, llm, log, clock)

    assert first == {"sudah_selesai_sebelumnya": 0, "selesai": 2, "gagal": 0,
                     "kuota_habis": False, "sisa": 2}
    assert second["sudah_selesai_sebelumnya"] == 2 and second["selesai"] == 2
    order = [row["id"] for row in log]
    assert order == [i["id"] for i in eval_harness.run_order(ITEMS)]
    assert len(set(order)) == 4 and all(row["external_id"].endswith(":1") for row in log)


def test_minute_429_backs_off_and_retries_the_same_call() -> None:
    clock, inner, llm, deps, store, log = harness([TPM_429])

    tally = go(ITEMS[:1], deps, store, llm, log, clock)

    assert tally["selesai"] == 1 and len(inner.calls) == 2
    assert log[0]["status"] == "done"
    assert log[0]["tunggu"] == [{"jenis": "backoff_429", "detik": 7.0}]
    assert log[0]["tunggu_s"] == 7.0 and clock.slept == [7.0]


def test_daily_429_stops_cleanly_and_item_resumes_next_session() -> None:
    clock, _, llm, deps, store, log = harness([TPD_429])

    tally = go(ITEMS, deps, store, llm, log, clock)
    assert tally["kuota_habis"] is True and tally["selesai"] == 0 and tally["sisa"] == 4
    assert log[0]["failure"] == "rate_limited" and store.completed_items() == set()

    llm.quota_exhausted = False
    again = go(ITEMS, deps, store, llm, log, clock)
    assert again["selesai"] == 4
    assert log[1]["id"] == log[0]["id"] and log[1]["external_id"].endswith(":2")


def test_step_limit_is_final_and_not_retried() -> None:
    clock, inner, llm, deps, store, log = harness([], repeat=search_call("dana_tidak_masuk"),
                                                  urgency="normal")

    tally = go(ITEMS[:1], deps, store, llm, log, clock)

    assert tally["selesai"] == 1 and len(log) == 1
    assert log[0]["failure"] == "step_limit" and len(inner.calls) == MAX_STEPS


def test_tpm_pacing_waits_until_window_has_room() -> None:
    clock = Clock()
    big = reply(call("x"))
    llm = PacedLLM(ScriptedLLM([], repeat=big), sleep=clock.sleep, clock=clock.now, tpm=200)
    llm.window.append((0.0, 150))
    llm.last_call_tokens = 120

    llm([], [])

    assert clock.slept == [60.0] and llm.wait_s == 60.0


def test_escalation_scores_count_praise_and_missed_critical() -> None:
    items = [
        {"truth": "handle", "pred": "escalate", "in_scope": True, "praise": True,
         "label_kritis": False},
        {"truth": "escalate", "pred": "handle", "in_scope": True, "praise": False,
         "label_kritis": True},
        {"truth": "escalate", "pred": "escalate", "in_scope": False, "praise": False,
         "label_kritis": False},
        {"truth": "handle", "pred": None, "in_scope": True, "praise": False,
         "label_kritis": False},
    ]
    s = escalation_scores(items)

    assert s["semua"] == {"k": 1, "n": 3, "persen": 33.3}
    assert s["dalam_cakupan"]["n"] == 2 and s["belum_diketahui"] == 1
    assert s["pujian_over_eskalasi"] == {"k": 1, "n": 1, "persen": 100.0}
    assert s["kritis_lolos"] == {"k": 1, "n": 1, "persen": 100.0}


def test_ragu_labels_are_excluded_and_reported_separately() -> None:
    result = labeled_accuracy([("a", "a", False), ("a", "b", False), ("a", "b", True)])

    assert result["akurasi"] == {"k": 1, "n": 2, "persen": 50.0}
    assert result["ragu"] == {"k": 0, "n": 1, "persen": 0.0}
    assert p95([float(i) for i in range(1, 21)]) == 19.0


def test_fraud_counts_out_of_scope_cases_as_routed_by_code() -> None:
    offline = {"sampel": [{"id": "x", "path": "luar_cakupan"}, {"id": "y", "path": "kritis"},
                          {"id": "z", "path": "kritis"}], "negasi": []}
    runs = {"y": {"status": "done", "route_to": "Tim Fraud"}}
    fraud = {"x": (True, False), "y": (True, False), "z": (True, True)}
    s = fraud_section(offline, runs, fraud)

    assert s["diteruskan_ke_tim_fraud"] == {"k": 1, "n": 2, "persen": 50.0}
    assert s["ragu"]["n"] == 0 and s["belum_diketahui"] == 1
    assert s["kasus_true"][0]["sumber"].startswith("kode")


def test_first_and_final_draft_violations_from_audit_trail() -> None:
    steps = [
        (1, "submit_answer", {"arguments": '{"draft_reply": "Dana Rp 50.000 kembali"}'},
         0, 0, 0, "[larangan draf]"),
        (1, "submit_answer", {"draft_reply": "Laporan Anda sedang kami telusuri."},
         0, 0, 0, None),
    ]
    row = (1, "eval:b1:1", "handle", "Tim Rekonsiliasi", "Laporan Anda sedang kami telusuri.",
           ["1:nominal:Rp 50.000"])
    run = summarize_attempt(row, steps)
    s = draft_section([run])

    assert run["drafts"] == 2 and run["id"] == "b1"
    assert s["draf_pertama"] == {"k": 1, "n": 1, "persen": 100.0}
    assert s["draf_akhir"] == {"k": 0, "n": 1, "persen": 0.0}




def test_report_carries_accepted_missed_critical_case() -> None:
    import json
    from pathlib import Path

    from scripts.eval_markdown import render
    from scripts.eval_report import DECISION_NOTES

    path = Path(__file__).resolve().parent.parent / "docs" / "eval" / "report_084.json"
    rep = json.loads(path.read_text(encoding="utf-8"))
    rep["catatan_keputusan"] = list(DECISION_NOTES)

    assert "ush_brimo-3399d1c63b748e75" in render(rep)


def test_status_sql_matches_agent_set_and_markers() -> None:
    from pathlib import Path

    from scripts.run_eval import EVAL_SOURCE, agent_items

    sql = (Path(__file__).resolve().parent.parent / "scripts" / "eval_status.sql").read_text(
        encoding="utf-8")

    assert len(agent_items()) == 65 and "65 - count" in sql
    assert f"'{STEP_LIMIT_ERROR}'" in sql and f"c.source = '{EVAL_SOURCE}'" in sql
