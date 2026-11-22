"""Tes loop agent dengan LLM tiruan bernaskah, tanpa LLM sungguhan dan tanpa DB."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tierone.agent import MAX_STEPS, STEP_LIMIT_ERROR, AgentDeps, run_agent
from tierone.llm import LLMReply, ToolCall
from tierone.tools import TriageError

ROUTING_MATRIX = (
    "| Unit | Menangani |\n| --- | --- |\n"
    "| Tim Rekonsiliasi | Selisih dana |\n| Tim Fraud | Penipuan |"
)


def classification(candidates: list[str], urgency: str = "normal", aspect: str = "x") -> dict:
    return {
        "aspect": aspect, "aspect_confidence": 0.9, "sentiment": "negatif",
        "urgency": urgency, "urgency_confidence": 0.8, "urgency_source": "model",
        "needs_review": False, "candidate_types": candidates, "model_version": "test",
    }


def call(name: str, **arguments: Any) -> ToolCall:
    return ToolCall(id=f"call-{name}", name=name, arguments=json.dumps(arguments))


def reply(*calls: ToolCall) -> LLMReply:
    return LLMReply(content=None, tool_calls=list(calls), tokens_in=100, tokens_out=20,
                    latency_ms=5)


class FakeStore:
    """Pengganti PostgresAuditStore yang menyimpan semuanya di memori."""

    def __init__(self) -> None:
        self.complaints: list[str] = []
        self.steps: list[dict] = []
        self.actions: list[Any] = []

    def create_complaint(self, text: str, embedding: list[float]) -> int:
        self.complaints.append(text)
        return len(self.complaints)

    def update_classification(self, complaint_id: int, classification: dict) -> None:
        pass

    def log_step(self, complaint_id, step_no, tool, tool_input, tool_output,
                 tokens_in, tokens_out, latency_ms, error) -> None:
        self.steps.append({"step_no": step_no, "tool": tool, "input": tool_input,
                           "output": tool_output, "tokens_in": tokens_in, "error": error})

    def save_action(self, complaint_id: int, output: Any) -> None:
        self.actions.append(output)

    def tools_called(self) -> list[str | None]:
        return [s["tool"] for s in self.steps]


class ScriptedLLM:
    """LLM tiruan: mengembalikan balasan sesuai naskah dan merekam tiap panggilan."""

    def __init__(self, script: list[LLMReply] | None = None, repeat: LLMReply | None = None):
        self.script = list(script or [])
        self.repeat = repeat
        self.calls: list[tuple[list[dict], list[dict]]] = []

    def __call__(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        self.calls.append(([dict(m) for m in messages], tools))
        return self.script.pop(0) if self.script else self.repeat


def make_deps(cls: dict, llm: ScriptedLLM, sop_results: dict | None = None) -> AgentDeps:
    searches: list[tuple[str, str]] = []

    def search_sop(query: str, complaint_type: str) -> list[dict]:
        searches.append((query, complaint_type))
        return (sop_results or {}).get(complaint_type, [])

    deps = AgentDeps(
        classify=lambda text: cls,
        search_sop=search_sop,
        find_similar_cases=lambda text: [],
        fetch_sop_section=lambda section: ROUTING_MATRIX,
        embed_query=lambda text: [0.0] * 384,
        llm=llm,
        store=FakeStore(),
        threshold=0.84,
    )
    deps.searches = searches  # type: ignore[attr-defined]
    return deps


def sop(section: str, similarity: float) -> dict:
    return {"section": section, "title": "t", "content": "c", "similarity": similarity}


def test_out_of_scope_escalates_without_llm() -> None:
    llm = ScriptedLLM()
    deps = make_deps(classification([], aspect="biaya_risiko"), llm)
    result = run_agent("biaya admin mahal", deps)

    assert llm.calls == []
    assert result.status == "done"
    assert result.output.decision == "escalate"
    assert result.output.escalate_to == "petugas"
    assert "biaya_risiko" in result.output.reason
    assert result.tool_sequence == ["classify_complaint"]
    assert deps.store.actions == [result.output]


def test_step_limit_is_failure_not_escalation() -> None:
    llm = ScriptedLLM(repeat=reply(call("find_similar_cases", text="x")))
    deps = make_deps(classification(["aplikasi_error"]), llm)
    result = run_agent("aplikasi error", deps)

    assert len(llm.calls) == MAX_STEPS
    assert result.status == "failed"
    assert result.error == STEP_LIMIT_ERROR
    assert result.output is None
    assert deps.store.actions == []
    assert deps.store.steps[-1]["error"] == STEP_LIMIT_ERROR


def test_two_candidates_search_each_type_separately() -> None:
    answer = dict(category="dana_tidak_masuk", urgency="tinggi", decision="handle",
                  draft_reply="Laporan Anda sedang kami telusuri.", reason="r",
                  sop_refs=["SOP-01.3"])
    llm = ScriptedLLM([
        reply(call("search_sop", query="saldo terpotong", complaint_type="dana_tidak_masuk")),
        reply(call("search_sop", query="saldo terpotong", complaint_type="transaksi_gagal")),
        reply(call("submit_answer", **answer)),
    ])
    cls = classification(["dana_tidak_masuk", "transaksi_gagal"], urgency="tinggi")
    results = {
        "dana_tidak_masuk": [sop("SOP-01.3", 0.86)],
        "transaksi_gagal": [sop("SOP-03.3", 0.85)],
    }
    deps = make_deps(cls, llm, results)
    result = run_agent("saldo terpotong tapi transfer tidak sampai", deps)

    assert deps.searches == [("saldo terpotong", "dana_tidak_masuk"),
                             ("saldo terpotong", "transaksi_gagal")]
    assert result.status == "done"
    assert result.output.decision == "handle"
    assert result.tool_sequence == ["classify_complaint", "search_sop", "search_sop",
                                    "submit_answer"]
    assert deps.store.tools_called() == ["classify_complaint", None, "search_sop", None,
                                         "search_sop", None, "submit_answer"]
    assert [s["step_no"] for s in deps.store.steps] == list(range(1, 8))
    search_spec = next(t for t in llm.calls[0][1] if t["function"]["name"] == "search_sop")
    assert search_spec["function"]["parameters"]["properties"]["complaint_type"]["enum"] == [
        "dana_tidak_masuk", "transaksi_gagal",
    ]


def test_handle_below_threshold_is_rejected_then_escalated() -> None:
    handle = dict(category="aplikasi_error", urgency="normal", decision="handle",
                  draft_reply="Mohon maaf.", reason="r", sop_refs=["SOP-04.1"])
    escalate = dict(category="aplikasi_error", urgency="normal", decision="escalate",
                    escalate_to="Tim Teknis Aplikasi", reason="di bawah ambang",
                    sop_refs=["SOP-04.1"])
    llm = ScriptedLLM([
        reply(call("search_sop", query="force close", complaint_type="aplikasi_error")),
        reply(call("submit_answer", **handle)),
        reply(call("submit_answer", **escalate)),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.1", 0.80)]})
    result = run_agent("aplikasi force close", deps)

    rejected = [s for s in deps.store.steps if s["tool"] == "submit_answer" and s["error"]]
    assert len(rejected) == 1 and "PRD 7.2" in rejected[0]["error"]
    assert result.output.decision == "escalate"


def test_critical_path_has_no_search_and_uses_runtime_routing_matrix() -> None:
    answer = dict(category="dana_tidak_masuk", urgency="kritis", decision="escalate",
                  escalate_to="Tim Fraud", reason="nasabah menyebut penipuan",
                  sop_refs=["SOP-00.3"])
    llm = ScriptedLLM([reply(call("submit_answer", **answer))])
    deps = make_deps(classification(["dana_tidak_masuk", "transaksi_gagal"], "kritis"), llm)
    result = run_agent("saya ditipu, saldo hilang", deps)

    messages, tools = llm.calls[0]
    assert ROUTING_MATRIX in messages[0]["content"]
    assert "search_sop" not in [t["function"]["name"] for t in tools]
    assert result.output.escalate_to == "Tim Fraud"
    assert result.output.draft_reply is None
    assert result.tool_sequence == ["classify_complaint", "fetch_sop_section", "submit_answer"]


def test_critical_rejects_unit_outside_matrix() -> None:
    invented = dict(category="dana_tidak_masuk", urgency="kritis", decision="escalate",
                    escalate_to="Divisi Investigasi", reason="r")
    llm = ScriptedLLM(repeat=reply(call("submit_answer", **invented)))
    deps = make_deps(classification(["dana_tidak_masuk"], "kritis"), llm)
    result = run_agent("saya ditipu", deps)

    assert result.status == "failed"
    assert "SOP-00.3" in deps.store.steps[-2]["error"]


def test_triage_unreachable_fails_without_action() -> None:
    def broken(text: str) -> dict:
        raise TriageError("Complaint Triage tidak bisa dihubungi")

    deps = make_deps(classification([]), ScriptedLLM())
    deps.classify = broken
    result = run_agent("x", deps)

    assert result.status == "failed"
    assert "tidak bisa dihubungi" in result.error
    assert deps.store.actions == []
    assert deps.store.steps[0]["tool"] == "classify_complaint"
    assert deps.store.steps[0]["error"]


@pytest.mark.parametrize("bad_type", ["akun_terkunci", "kartu_kredit"])
def test_search_outside_candidates_is_rejected(bad_type: str) -> None:
    llm = ScriptedLLM(repeat=reply(call("search_sop", query="q", complaint_type=bad_type)))
    deps = make_deps(classification(["aplikasi_error"]), llm)
    run_agent("aplikasi error", deps)

    assert deps.searches == []
    assert all(s["error"] for s in deps.store.steps if s["tool"] == "search_sop")
