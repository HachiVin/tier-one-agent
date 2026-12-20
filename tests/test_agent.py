"""Tes loop agent dengan LLM tiruan bernaskah, tanpa LLM sungguhan dan tanpa DB."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tierone.agent import (
    MALFORMED_TOOL_RETRIES,
    MAX_STEPS,
    STEP_LIMIT_ERROR,
    AgentDeps,
    run_agent,
)
from tierone.llm import LLMReply, MalformedToolNameError, NoToolCallError, ToolCall
from tierone.prompts import NUDGE_SUBMIT
from tierone.tools import TriageError

ROUTING_MATRIX = (
    "| Unit | Menangani |\n| --- | --- |\n"
    "| Tim Rekonsiliasi | Selisih dana |\n| Tim Teknis Aplikasi | Galat aplikasi |\n"
    "| Tim Keamanan Akun | Pemblokiran |\n| Tim Fraud | Penipuan |"
)
PREFIX = {"dana_tidak_masuk": "01", "akun_terkunci": "02", "transaksi_gagal": "03",
          "aplikasi_error": "04"}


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


def guide_refs(ctype: str) -> list[str]:
    return [f"SOP-{PREFIX[ctype]}.5", f"SOP-{PREFIX[ctype]}.6"]


def answer(ctype: str, decision: str, refs: list[str], **extra: Any) -> dict:
    base = dict(category=ctype, urgency="normal", decision=decision, route_to="Tim Teknis Aplikasi",
                reason="r", sop_refs=refs, draft_reply="Laporan Anda sedang kami telusuri.")
    if decision == "escalate":
        base["draft_reply"] = None
    return {**base, **extra}


class FakeStore:
    """Pengganti PostgresAuditStore yang menyimpan semuanya di memori."""

    def __init__(self) -> None:
        self.complaints: list[str] = []
        self.steps: list[dict] = []
        self.actions: list[Any] = []
        self.guard_flags: list[list[str]] = []

    def create_complaint(self, text: str, embedding: list[float]) -> int:
        self.complaints.append(text)
        return len(self.complaints)

    def update_classification(self, complaint_id: int, classification: dict) -> None:
        pass

    def log_step(self, complaint_id, step_no, tool, tool_input, tool_output,
                 tokens_in, tokens_out, latency_ms, error) -> None:
        self.steps.append({"step_no": step_no, "tool": tool, "input": tool_input,
                           "output": tool_output, "tokens_in": tokens_in, "error": error})

    def save_action(self, complaint_id: int, output: Any, guard_flags: list[str]) -> None:
        self.actions.append(output)
        self.guard_flags.append(list(guard_flags))

    def tools_called(self) -> list[str | None]:
        return [s["tool"] for s in self.steps]

    def rejections(self) -> list[str]:
        return [s["error"] for s in self.steps if s["tool"] == "submit_answer" and s["error"]]


class ScriptedLLM:
    """LLM tiruan: mengembalikan balasan sesuai naskah dan merekam tiap panggilan."""

    def __init__(self, script: list[LLMReply] | None = None, repeat: LLMReply | None = None):
        self.script = list(script or [])
        self.repeat = repeat
        self.calls: list[tuple[list[dict], list[dict]]] = []

    def __call__(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        self.calls.append(([dict(m) for m in messages], tools))
        item = self.script.pop(0) if self.script else self.repeat
        if isinstance(item, Exception):
            raise item
        return item


def make_deps(cls: dict, llm: ScriptedLLM, sop_results: dict | None = None) -> AgentDeps:
    searches: list[tuple[str, str]] = []

    def search_sop(query: str, complaint_type: str) -> list[dict]:
        searches.append((query, complaint_type))
        return (sop_results or {}).get(complaint_type, [])

    def get_reply_guide(ctype: str) -> list[dict]:
        return [{"section": s, "title": "t", "content": "c"} for s in guide_refs(ctype)]

    deps = AgentDeps(
        classify=lambda text: cls,
        search_sop=search_sop,
        find_similar_cases=lambda text: [],
        get_reply_guide=get_reply_guide,
        get_definition=lambda ctype: {"section": f"SOP-{PREFIX[ctype]}.1", "title": "Definisi",
                                      "content": f"definisi {ctype}"},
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


def search_call(ctype: str) -> LLMReply:
    return reply(call("search_sop", query="q", complaint_type=ctype))


def test_out_of_scope_escalates_without_llm() -> None:
    llm = ScriptedLLM()
    deps = make_deps(classification([], aspect="biaya_risiko"), llm)
    result = run_agent("biaya admin mahal", deps)

    assert llm.calls == []
    assert result.status == "done"
    assert result.output.decision == "escalate"
    assert result.output.route_to == "petugas"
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


def test_two_candidates_search_each_type_and_attach_reply_guide() -> None:
    refs = ["SOP-01.3", *guide_refs("dana_tidak_masuk")]
    llm = ScriptedLLM([
        search_call("dana_tidak_masuk"),
        search_call("transaksi_gagal"),
        reply(call("submit_answer", **answer("dana_tidak_masuk", "handle", refs,
                                             route_to="Tim Rekonsiliasi"))),
    ])
    results = {"dana_tidak_masuk": [sop("SOP-01.3", 0.86)],
               "transaksi_gagal": [sop("SOP-03.3", 0.85)]}
    deps = make_deps(classification(["dana_tidak_masuk", "transaksi_gagal"]), llm, results)
    result = run_agent("saldo terpotong", deps)

    assert deps.searches == [("q", "dana_tidak_masuk"), ("q", "transaksi_gagal")]
    assert result.status == "done"
    assert result.output.decision == "handle"
    assert result.output.route_to == "Tim Rekonsiliasi"
    assert result.tool_sequence == [
        "classify_complaint", "fetch_sop_section", "search_sop", "get_reply_guide",
        "search_sop", "get_reply_guide", "submit_answer",
    ]
    tool_message = json.loads(llm.calls[1][0][-1]["content"])
    assert [g["section"] for g in tool_message["panduan_balasan"]] == guide_refs(
        "dana_tidak_masuk"
    )
    assert ROUTING_MATRIX in llm.calls[0][0][0]["content"]
    assert [s["step_no"] for s in deps.store.steps] == list(range(1, len(deps.store.steps) + 1))


def test_escalate_with_category_above_threshold_must_handle() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        reply(call("submit_answer", **answer("aplikasi_error", "escalate", ["SOP-04.3"]))),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert len(deps.store.rejections()) == 1
    assert deps.store.rejections()[0].startswith("[PRD 7.2 handle]")
    assert result.output.decision == "handle"


def test_only_general_sop_above_threshold_must_escalate() -> None:
    refs = ["SOP-00.6", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
        reply(call("submit_answer", **answer("aplikasi_error", "escalate", ["SOP-00.6"]))),
    ])
    results = {"aplikasi_error": [sop("SOP-00.6", 0.86), sop("SOP-04.3", 0.83)]}
    deps = make_deps(classification(["aplikasi_error"]), llm, results)
    result = run_agent("akun terkunci", deps)

    assert deps.store.rejections()[0].startswith("[PRD 7.2 ambang]")
    assert "SOP-00 tidak dihitung" in deps.store.rejections()[0]
    assert result.output.decision == "escalate"
    assert result.output.draft_reply is None
    assert result.output.route_to == "Tim Teknis Aplikasi"


def test_handle_without_reply_guide_refs_is_rejected() -> None:
    full = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", ["SOP-04.3"]))),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", full))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert deps.store.rejections()[0].startswith("[panduan balasan]")
    assert result.output.sop_refs == full


def test_route_to_outside_matrix_is_rejected_on_normal_path() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs,
                                             route_to="Divisi IT"))),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert deps.store.rejections()[0].startswith("[route_to]")
    assert result.output.route_to == "Tim Teknis Aplikasi"


def test_submit_without_searching_category_is_rejected() -> None:
    llm = ScriptedLLM(repeat=reply(call("submit_answer", **answer(
        "aplikasi_error", "escalate", []))))
    deps = make_deps(classification(["aplikasi_error"]), llm)
    result = run_agent("force close", deps)

    assert result.status == "failed"
    assert deps.store.rejections()[0].startswith("[cari SOP]")


def test_critical_path_escalates_without_search() -> None:
    critical = dict(category="dana_tidak_masuk", urgency="kritis", decision="escalate",
                    route_to="Tim Fraud", reason="nasabah menyebut penipuan",
                    sop_refs=["SOP-00.3"])
    llm = ScriptedLLM([reply(call("submit_answer", **critical))])
    deps = make_deps(classification(["dana_tidak_masuk", "transaksi_gagal"], "kritis"), llm)
    result = run_agent("saya ditipu, saldo hilang", deps)

    messages, tools = llm.calls[0]
    assert ROUTING_MATRIX in messages[0]["content"]
    assert "search_sop" not in [t["function"]["name"] for t in tools]
    assert result.output.route_to == "Tim Fraud"
    assert result.output.draft_reply is None
    assert result.tool_sequence == ["classify_complaint", "fetch_sop_section", "get_definition",
                                    "get_definition", "submit_answer"]


def test_critical_handle_is_rejected() -> None:
    handle = dict(category="dana_tidak_masuk", urgency="kritis", decision="handle",
                  route_to="Tim Rekonsiliasi", reason="r", draft_reply="Mohon maaf.")
    llm = ScriptedLLM(repeat=reply(call("submit_answer", **handle)))
    deps = make_deps(classification(["dana_tidak_masuk"], "kritis"), llm)
    result = run_agent("saldo terpotong", deps)

    assert result.status == "failed"
    assert deps.store.rejections()[0].startswith("[PRD 7.2 kritis]")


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


def test_no_tool_call_error_nudges_and_counts_one_step() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        NoToolCallError("Tool choice is required, but model did not call a tool"),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert result.status == "done"
    assert result.llm_steps == 3
    errors = [s["error"] for s in deps.store.steps if s["tool"] is None and s["error"]]
    assert len(errors) == 1 and errors[0].startswith("NoToolCallError")
    assert llm.calls[2][0][-1] == {"role": "user", "content": NUDGE_SUBMIT}


def test_other_llm_errors_still_fail() -> None:
    llm = ScriptedLLM([RuntimeError("HTTP 500")])
    deps = make_deps(classification(["aplikasi_error"]), llm)
    result = run_agent("force close", deps)

    assert result.status == "failed"
    assert "HTTP 500" in result.error


def test_critical_prompt_has_definition_of_every_candidate() -> None:
    critical = dict(category="dana_tidak_masuk", urgency="kritis", decision="escalate",
                    route_to="Tim Fraud", reason="saldo berkurang",
                    sop_refs=["SOP-00.3", "SOP-01.1"])
    llm = ScriptedLLM([reply(call("submit_answer", **critical))])
    deps = make_deps(classification(["dana_tidak_masuk", "transaksi_gagal"], "kritis"), llm)
    result = run_agent("saldo pindah ke rekening tak dikenal", deps)

    system = llm.calls[0][0][0]["content"]
    assert "definisi dana_tidak_masuk" in system and "definisi transaksi_gagal" in system
    assert result.status == "done"
    assert result.output.sop_refs == ["SOP-00.3", "SOP-01.1"]
    assert result.tool_sequence == ["classify_complaint", "fetch_sop_section", "get_definition",
                                    "get_definition", "submit_answer"]
    assert len(llm.calls) == 1


def test_normal_path_does_not_fetch_definitions() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([search_call("aplikasi_error"),
                       reply(call("submit_answer", **answer("aplikasi_error", "handle", refs)))])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert "get_definition" not in result.tool_sequence


def test_draft_violation_is_rejected_and_every_flag_is_saved() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    bad = "Ini kesalahan sistem kami, akan selesai dalam 3 hari kerja."
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs, draft_reply=bad))),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    rejection = deps.store.rejections()[0]
    assert rejection.startswith("[larangan draf PRD 7.3]")
    assert "pengakuan_kesalahan: 'kesalahan sistem kami'" in rejection
    assert "janji_waktu: '3 hari kerja'" in rejection
    assert result.status == "done"
    assert result.output.draft_reply == "Laporan Anda sedang kami telusuri."
    assert deps.store.guard_flags == [
        ["1:pengakuan_kesalahan:kesalahan sistem kami", "1:janji_waktu:3 hari kerja"]
    ]


def test_guard_message_is_joined_with_other_problems() -> None:
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", ["SOP-04.3"],
                                             draft_reply="Saldo 150rb akan dicek."))),
        reply(call("submit_answer", **answer("aplikasi_error", "handle",
                                             ["SOP-04.3", *guide_refs("aplikasi_error")]))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    run_agent("force close", deps)

    rejection = deps.store.rejections()[0]
    assert rejection.startswith("[panduan balasan]")
    assert "nominal: '150rb'" in rejection
    assert deps.store.guard_flags == [["1:nominal:150rb"]]


def test_clean_run_saves_empty_guard_flags() -> None:
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        reply(call("submit_answer", **answer("aplikasi_error", "handle",
                                             ["SOP-04.3", *guide_refs("aplikasi_error")]))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    run_agent("force close", deps)

    assert deps.store.guard_flags == [[]]


def text_reply(content: str) -> LLMReply:
    return LLMReply(content=content, tool_calls=[], tokens_in=100, tokens_out=20, latency_ms=5)


def test_text_answer_passing_schema_is_judged_like_submit_answer() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        text_reply(json.dumps(answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert result.status == "done"
    assert result.llm_steps == 2
    accepted = [s for s in deps.store.steps if s["tool"] == "submit_answer"]
    assert accepted[-1]["output"] == {"accepted": True, "source": "text"}


def test_text_answer_violating_guard_is_rejected_as_user_message() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    bad = answer("aplikasi_error", "handle", refs, draft_reply="Kami akan segera memprosesnya.")
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        text_reply(json.dumps(bad)),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    rejected = [s for s in deps.store.steps if s["tool"] == "submit_answer" and s["error"]]
    assert rejected[0]["input"]["source"] == "text"
    assert rejected[0]["error"].startswith("[larangan draf PRD 7.3]")
    last = llm.calls[2][0][-1]
    assert last["role"] == "user" and "[larangan draf PRD 7.3]" in last["content"]
    assert deps.store.guard_flags == [["1:janji_waktu:Kami akan segera"]]
    assert result.status == "done"


def test_text_reply_failing_schema_gets_nudge() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        text_reply("Saya akan menyusun jawaban sekarang."),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert llm.calls[2][0][-1] == {"role": "user", "content": NUDGE_SUBMIT}
    assert deps.store.rejections() == []
    assert result.status == "done"


HARMONY_ERROR = ("Error code: 400 - Tool call validation failed: attempted to call tool "
                 "'submit_answer<|channel|>commentary'")


def malformed_errors(store: FakeStore) -> list[dict]:
    return [s for s in store.steps
            if s["tool"] is None and (s["error"] or "").startswith("MalformedToolNameError")]


def test_malformed_tool_name_retries_same_call_then_succeeds() -> None:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    llm = ScriptedLLM([
        search_call("aplikasi_error"),
        MalformedToolNameError(HARMONY_ERROR),
        reply(call("submit_answer", **answer("aplikasi_error", "handle", refs))),
    ])
    deps = make_deps(classification(["aplikasi_error"]), llm,
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})
    result = run_agent("force close", deps)

    assert result.status == "done"
    # Pengulangan tidak dihitung sebagai langkah agent.
    assert result.llm_steps == 2
    # Panggilan ulang memakai percakapan yang sama persis.
    assert llm.calls[2][0] == llm.calls[1][0]
    failed = malformed_errors(deps.store)
    assert len(failed) == 1
    assert failed[0]["input"] == {"llm_step": 2, "attempt": 1}
    assert "<|channel|>" in failed[0]["error"]


def test_malformed_tool_name_fails_after_retries_and_logs_every_attempt() -> None:
    attempts = 1 + MALFORMED_TOOL_RETRIES
    llm = ScriptedLLM([MalformedToolNameError(HARMONY_ERROR)] * attempts)
    deps = make_deps(classification(["aplikasi_error"]), llm)
    result = run_agent("force close", deps)

    assert result.status == "failed"
    assert result.failure == "error"
    assert "MalformedToolNameError" in result.error
    assert len(llm.calls) == attempts
    failed = malformed_errors(deps.store)
    assert [s["input"]["attempt"] for s in failed] == list(range(1, attempts + 1))
    assert deps.store.actions == []


def test_other_llm_errors_are_not_retried() -> None:
    llm = ScriptedLLM([RuntimeError("Error code: 400 - context length exceeded")])
    deps = make_deps(classification(["aplikasi_error"]), llm)
    result = run_agent("force close", deps)

    assert result.status == "failed"
    assert len(llm.calls) == 1
