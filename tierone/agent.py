"""Graph LangGraph Tier One: loop agent, batas langkah, dan keputusan eskalasi.

Alur: classify_complaint dipanggil pasti di awal. Keluhan di luar cakupan
langsung dieskalasi tanpa LLM. Selain itu LLM memilih sendiri tool berikutnya
sampai memanggil submit_answer atau batas langkah tercapai. Setiap pemanggilan
tool dan LLM dicatat ke agent_steps oleh loop ini, bukan oleh tool.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from tierone import prompts
from tierone.guard import Violation, check_draft, rejection_message
from tierone.llm import (
    LLMReply,
    MalformedToolNameError,
    NoToolCallError,
    RateLimitedError,
    ToolCall,
)
from tierone.schema import (
    AgentOutput,
    AgentResult,
    Decision,
    Failure,
    FindSimilarArgs,
    SearchSopArgs,
)
from tierone.tools import TriageError, TriageUnavailableError

# Batas langkah agent, tetap 6 (PRD 6; CLAUDE.md melarang mengubahnya).
# Satu langkah = satu panggilan LLM beserta tool yang dimintanya; classify_complaint
# di awal tidak dihitung karena bukan pilihan agent. Jalur terpanjang yang wajar
# adalah dua search_sop untuk dua kandidat, satu find_similar_cases, dan satu
# submit_answer: empat langkah. Panduan balasan (SOP-0X.5/.6) ikut diambil
# otomatis bersama search_sop, jadi tidak memakan langkah. Sisanya ruang untuk
# memperbaiki jawaban yang ditolak validasi. Lebih dari itu berarti agent
# berputar, dan hasilnya dicatat gagal, bukan dieskalasi (PRD 7.2).
MAX_STEPS = 6

# SOP-00.1: keluhan di luar empat jenis diteruskan ke petugas tanpa draf.
OUT_OF_SCOPE_ROUTE_TO = "petugas"
# Matriks unit penerusan yang disuntikkan ke instruksi; route_to divalidasi terhadapnya.
ROUTING_SECTION = "SOP-00.3"
# Pasal ketentuan umum tidak dihitung untuk syarat ambang PRD 7.2.
GENERAL_SOP_PREFIX = "SOP-00."
STEP_LIMIT_ERROR = "batas langkah tercapai"
# Penanda di agent_steps untuk jawaban yang ditulis model sebagai teks biasa,
# bukan lewat tool call submit_answer (tool_choice "auto").
TEXT_SOURCE = "text"
TEXT_ANSWER_CALL_ID = "text-answer"
# Berapa kali panggilan LLM yang sama diulang bila nama tool tercemar token harmony
# (llm.MalformedToolNameError). Pengulangan tidak dihitung sebagai langkah agent;
# setiap percobaan gagal tetap dicatat ke agent_steps. Error lain tidak diulang.
MALFORMED_TOOL_RETRIES = 2


class AuditStore(Protocol):
    """Penulis jejak audit; implementasinya db.PostgresAuditStore."""

    def create_complaint(self, text: str, embedding: list[float]) -> int: ...

    def update_classification(self, complaint_id: int, classification: dict) -> None: ...

    def log_step(
        self, complaint_id: int, step_no: int, tool: str | None, tool_input: Any,
        tool_output: Any, tokens_in: int, tokens_out: int, latency_ms: int, error: str | None,
    ) -> None: ...

    def save_action(
        self, complaint_id: int, output: AgentOutput, guard_flags: list[str]
    ) -> None: ...


@dataclass
class AgentDeps:
    """Seluruh dependensi luar agent; tes mengganti semuanya dengan tiruan."""

    classify: Callable[[str], dict]
    search_sop: Callable[..., list[dict]]
    find_similar_cases: Callable[[str], list[dict]]
    get_reply_guide: Callable[[str], list[dict]]
    get_definition: Callable[[str], dict]
    fetch_sop_section: Callable[[str], str | None]
    embed_query: Callable[[str], list[float]]
    llm: Callable[[list[dict], list[dict]], LLMReply]
    store: AuditStore
    threshold: float


class StepError(RuntimeError):
    """Langkah gagal karena layanan luar (Triage, LLM, DB) error; eksekusi berstatus failed."""


class AgentState(TypedDict, total=False):
    """State graph. Data audit yang bertambah disimpan di AgentRun."""

    text: str
    classification: dict
    critical: bool
    routing_matrix: str
    messages: list[dict]
    llm_steps: int
    pending: list[ToolCall]
    # Isi balasan LLM terakhir bila tidak memanggil tool sama sekali.
    text_reply: str | None
    output: AgentOutput | None
    status: str
    error: str | None
    failure: Failure | None
    retry_after: str | None


def default_deps() -> AgentDeps:
    """Dependensi sungguhan: Triage lewat HTTP, Postgres, model embedding, dan LLM."""
    from tierone import db, tools
    from tierone.config import load_settings
    from tierone.embed import embed
    from tierone.llm import OpenAICompatibleLLM

    settings = load_settings()
    return AgentDeps(
        classify=tools.classify_complaint,
        search_sop=tools.search_sop,
        find_similar_cases=tools.find_similar_cases,
        get_reply_guide=tools.get_reply_guide,
        get_definition=tools.get_definition,
        fetch_sop_section=db.fetch_sop_section,
        embed_query=lambda text: embed([text], role="query")[0],
        llm=OpenAICompatibleLLM(settings),
        store=db.PostgresAuditStore(),
        threshold=settings.sop_similarity_threshold,
    )


def assistant_message(reply: LLMReply) -> dict:
    """Ubah LLMReply menjadi pesan assistant untuk giliran berikutnya."""
    message: dict = {"role": "assistant", "content": reply.content or ""}
    if reply.tool_calls:
        message["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in reply.tool_calls
        ]
    return message


def tool_spec(name: str, parameters: dict) -> dict:
    """Definisi satu tool dalam format function calling OpenAI."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": prompts.TOOL_DESCRIPTIONS[name],
            "parameters": parameters,
        },
    }


def tool_specs(candidates: list[str], critical: bool) -> list[dict]:
    """Tool yang ditawarkan ke LLM. Jalur kritis tidak mendapat search_sop (PRD 6)."""
    specs = [
        tool_spec("find_similar_cases", FindSimilarArgs.model_json_schema()),
        tool_spec("submit_answer", AgentOutput.model_json_schema()),
    ]
    if not critical:
        search = SearchSopArgs.model_json_schema()
        # Batasi enum pada kandidat keluhan ini; tetap satu string, bukan daftar.
        search["properties"]["complaint_type"] = {
            "type": "string",
            "enum": list(candidates),
            "description": "Tepat satu jenis dari candidate_types.",
        }
        specs.insert(0, tool_spec("search_sop", search))
    return specs


@dataclass
class Evidence:
    """Pasal yang benar-benar diambil selama satu sesi; dasar pemeriksaan jawaban."""

    allowed_refs: set[str] = field(default_factory=set)
    searched_types: set[str] = field(default_factory=set)
    # Pasal kategori (bukan SOP-00) dengan similarity >= ambang, per jenis keluhan.
    above_by_type: dict[str, set[str]] = field(default_factory=dict)
    # Pasal panduan balasan (SOP-0X.5 dan .6) per jenis keluhan.
    guide_by_type: dict[str, list[str]] = field(default_factory=dict)


def required_decision(
    output: AgentOutput, critical: bool, evidence: Evidence, threshold: float
) -> tuple[Decision, str]:
    """Keputusan yang diwajibkan PRD 7.2, beserta pesan aturannya bila dilanggar."""
    if critical:
        return "escalate", "[PRD 7.2 kritis] urgensi kritis wajib escalate, draft_reply null."
    above = sorted(evidence.above_by_type.get(output.category, set()))
    if not above:
        return "escalate", (
            f"[PRD 7.2 ambang] tidak ada pasal {output.category} dengan similarity >= "
            f"{threshold} (pasal SOP-00 tidak dihitung); wajib escalate, draft_reply null."
        )
    return "handle", (
        f"[PRD 7.2 handle] pasal {output.category} di atas ambang tersedia ({above}); "
        "keluhan bukan kritis, jadi wajib handle dengan draft_reply."
    )


def check_answer(
    output: AgentOutput, state: AgentState, evidence: Evidence, threshold: float,
    violations: list[Violation] | None = None,
) -> str | None:
    """Periksa jawaban LLM; kembalikan pesan yang menyebut aturan yang dilanggar.

    Pelanggaran larangan draf (PRD 7.3) digabung dengan masalah lain dalam satu
    pesan, supaya LLM memperbaiki semuanya dalam satu langkah.
    """
    problems = [structural_problem(output, state, evidence, threshold)]
    if violations:
        problems.append(rejection_message(violations))
    message = " ".join(p for p in problems if p)
    return message or None


def structural_problem(
    output: AgentOutput, state: AgentState, evidence: Evidence, threshold: float
) -> str | None:
    """Aturan selain isi draf: urgensi, kategori, rujukan, unit, dan keputusan PRD 7.2."""
    classification = state["classification"]
    if output.urgency != classification["urgency"]:
        return f"[urgensi] urgency harus sama dengan hasil klasifikasi: {classification['urgency']}"
    if output.category not in classification["candidate_types"]:
        return f"[kategori] category harus salah satu dari {classification['candidate_types']}"
    unknown = sorted(set(output.sop_refs) - evidence.allowed_refs)
    if unknown:
        return f"[referensi] sop_refs memuat pasal yang tidak diambil pada sesi ini: {unknown}"
    if f"| {output.route_to} |" not in state["routing_matrix"]:
        return f"[route_to] {output.route_to!r} bukan nama unit persis pada matriks SOP-00.3."
    if not state["critical"] and output.category not in evidence.searched_types:
        return f"[cari SOP] search_sop untuk category {output.category} belum dipanggil."
    decision, rule = required_decision(output, state["critical"], evidence, threshold)
    if output.decision != decision:
        return rule
    if decision == "handle":
        missing = [s for s in evidence.guide_by_type[output.category] if s not in output.sop_refs]
        if missing:
            return f"[panduan balasan] decision handle wajib mencantumkan {missing} di sop_refs."
    return None


class AgentRun:
    """Satu eksekusi agent atas satu keluhan; node graph adalah method kelas ini."""

    def __init__(self, deps: AgentDeps) -> None:
        self.deps = deps
        self.complaint_id: int | None = None
        self.step_no = 0
        self.tool_sequence: list[str] = []
        self.evidence = Evidence()
        self.llm_steps = 0
        # Semua pelanggaran PRD 7.3 selama run, termasuk di draf yang kemudian
        # diperbaiki; disimpan ke actions.guard_flags sebagai "<draf ke>:<aturan>:<potongan>".
        self.guard_flags: list[str] = []
        self.drafts_checked = 0

    # --- pencatatan -------------------------------------------------------

    def log(
        self, tool: str | None, tool_input: Any, tool_output: Any, *, tokens_in: int = 0,
        tokens_out: int = 0, latency_ms: int = 0, error: str | None = None,
    ) -> None:
        """Catat satu baris agent_steps dengan nomor langkah berikutnya."""
        self.step_no += 1
        if tool is not None:
            self.tool_sequence.append(tool)
        self.deps.store.log_step(
            self.complaint_id, self.step_no, tool, tool_input, tool_output,
            tokens_in, tokens_out, latency_ms, error,
        )

    def run_tool(self, name: str, tool_input: dict, fn: Callable[[], Any]) -> Any:
        """Jalankan satu tool, catat hasil atau errornya, dan ukur latensinya."""
        started = time.perf_counter()
        try:
            result = fn()
        except Exception as exc:
            ms = int((time.perf_counter() - started) * 1000)
            message = f"{type(exc).__name__}: {exc}"
            self.log(name, tool_input, None, latency_ms=ms, error=message)
            raise StepError(f"{name} gagal: {message}") from exc
        self.log(name, tool_input, result, latency_ms=int((time.perf_counter() - started) * 1000))
        return result

    def reject(self, call: ToolCall, message: str, source: str | None = None) -> str:
        """Catat argumen tool yang ditolak dan kembalikan pesannya untuk LLM."""
        tool_input = {"arguments": call.arguments}
        if source:
            tool_input["source"] = source
        self.log(call.name, tool_input, None, error=message)
        return json.dumps({"error": message}, ensure_ascii=False)

    # --- node graph -------------------------------------------------------

    def start(self, state: AgentState) -> AgentState:
        """Simpan keluhan, lalu klasifikasikan. Ini fakta masukan, bukan pilihan agent."""
        text = state["text"]
        self.complaint_id = self.deps.store.create_complaint(text, self.deps.embed_query(text))
        classification = self.run_tool(
            "classify_complaint", {"text": text}, lambda: self.deps.classify(text)
        )
        self.deps.store.update_classification(self.complaint_id, classification)
        return {"classification": classification, "critical": classification["urgency"] == "kritis"}

    def route_after_start(self, state: AgentState) -> str:
        return "prepare" if state["classification"]["candidate_types"] else "out_of_scope"

    def out_of_scope(self, state: AgentState) -> AgentState:
        """Eskalasi tanpa LLM: keluhan di luar empat jenis PRD 7.1."""
        classification = state["classification"]
        output = AgentOutput(
            category=None,
            urgency=classification["urgency"],
            decision="escalate",
            route_to=OUT_OF_SCOPE_ROUTE_TO,
            reason=(
                f"Di luar cakupan v1: aspek Triage {classification['aspect']!r} tidak memetakan"
                " ke empat jenis keluhan PRD 7.1. Diteruskan ke petugas sesuai SOP-00.1."
            ),
        )
        return {"output": output}

    def prepare(self, state: AgentState) -> AgentState:
        """Susun instruksi dengan matriks SOP-00.3 yang dibaca dari sop_chunks saat runtime."""
        routing_matrix = self.run_tool(
            "fetch_sop_section", {"section": ROUTING_SECTION},
            lambda: self.deps.fetch_sop_section(ROUTING_SECTION),
        )
        if not routing_matrix:
            raise StepError(f"{ROUTING_SECTION} tidak ada di sop_chunks; jalankan ingest")
        self.evidence.allowed_refs.add(ROUTING_SECTION)
        definitions = self.definitions(state) if state["critical"] else []
        system = prompts.system_prompt(routing_matrix, state["critical"], definitions)
        user = prompts.user_message(state["text"], state["classification"])
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        return {"messages": messages, "routing_matrix": routing_matrix}

    def definitions(self, state: AgentState) -> list[dict]:
        """Jalur kritis: pasal Definisi (SOP-0X.1) tiap kandidat, diambil berdasarkan nomor."""
        result = []
        for ctype in state["classification"]["candidate_types"]:
            definition = self.run_tool(
                "get_definition", {"complaint_type": ctype},
                lambda ctype=ctype: self.deps.get_definition(ctype),
            )
            self.evidence.allowed_refs.add(definition["section"])
            result.append(definition)
        return result

    def call_llm(self, state: AgentState) -> AgentState:
        """Satu langkah agent: LLM memilih tool berikutnya."""
        step = state["llm_steps"] + 1
        specs = tool_specs(state["classification"]["candidate_types"], state["critical"])
        started = time.perf_counter()
        try:
            reply = self.request_llm(state["messages"], specs, step)
        except NoToolCallError as exc:
            # Model membalas teks walau tool wajib: dicatat, dihitung satu langkah,
            # lalu run_tools mengirim NUDGE_SUBMIT karena pending kosong.
            ms = int((time.perf_counter() - started) * 1000)
            self.log(None, {"llm_step": step}, None, latency_ms=ms, error=f"NoToolCallError: {exc}")
            self.llm_steps = step
            return {"llm_steps": step, "pending": [], "text_reply": None}
        except MalformedToolNameError as exc:
            # Sudah dicatat per percobaan di request_llm.
            raise StepError(f"LLM gagal: MalformedToolNameError: {exc}") from exc
        except Exception as exc:
            ms = int((time.perf_counter() - started) * 1000)
            message = f"{type(exc).__name__}: {exc}"
            self.log(None, {"llm_step": step}, None, latency_ms=ms, error=message)
            raise StepError(f"LLM gagal: {message}") from exc
        self.log(
            None, {"llm_step": step},
            {"content": reply.content, "tool_calls": [c.name for c in reply.tool_calls]},
            tokens_in=reply.tokens_in, tokens_out=reply.tokens_out, latency_ms=reply.latency_ms,
        )
        self.llm_steps = step
        messages = [*state["messages"], assistant_message(reply)]
        text_reply = None if reply.tool_calls else reply.content
        return {
            "messages": messages, "llm_steps": step, "pending": reply.tool_calls,
            "text_reply": text_reply,
        }

    def request_llm(self, messages: list[dict], specs: list[dict], step: int) -> LLMReply:
        """Panggil LLM; ulangi panggilan yang sama bila nama tool tercemar token harmony.

        Total 1 + MALFORMED_TOOL_RETRIES percobaan. Tiap percobaan yang gagal karena
        MalformedToolNameError dicatat ke agent_steps dengan nomor percobaannya; yang
        terakhir dilempar lagi dan call_llm mengubahnya menjadi kegagalan langkah.
        """
        attempts = 1 + MALFORMED_TOOL_RETRIES
        for attempt in range(1, attempts + 1):
            started = time.perf_counter()
            try:
                return self.deps.llm(messages, specs)
            except MalformedToolNameError as exc:
                ms = int((time.perf_counter() - started) * 1000)
                self.log(None, {"llm_step": step, "attempt": attempt}, None, latency_ms=ms,
                         error=f"MalformedToolNameError: {exc}")
                if attempt == attempts:
                    raise
        raise AssertionError("tidak terjangkau")

    def run_tools(self, state: AgentState) -> AgentState:
        """Jalankan semua tool yang diminta LLM pada langkah terakhir."""
        messages = list(state["messages"])
        output: AgentOutput | None = None
        if not state["pending"]:
            output = self.text_answer(state, messages)
        for call in state["pending"]:
            content, accepted = self.dispatch(call, state)
            output = output or accepted
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
        return {"messages": messages, "pending": [], "output": output}

    def text_answer(self, state: AgentState, messages: list[dict]) -> AgentOutput | None:
        """Balasan tanpa tool call: jawaban bila lolos skema submit_answer, selain itu nudge.

        Jawaban dari teks diperlakukan persis seperti submit_answer (check_answer dan
        guard), dengan penanda source "text" di agent_steps. Karena tidak ada
        tool_call_id, penolakannya dikirim sebagai pesan user, bukan pesan tool.
        """
        content = state.get("text_reply") or ""
        try:
            parsed = AgentOutput.model_validate_json(content)
        except ValidationError:
            messages.append({"role": "user", "content": prompts.NUDGE_SUBMIT})
            return None
        call = ToolCall(TEXT_ANSWER_CALL_ID, "submit_answer", content)
        reply_content, accepted = self.judge(parsed, call, state, TEXT_SOURCE)
        if accepted is None:
            messages.append({"role": "user", "content": reply_content})
        return accepted

    def route_after_tools(self, state: AgentState) -> str:
        if state.get("output") is not None:
            return "finish"
        return "step_limit" if state["llm_steps"] >= MAX_STEPS else "llm"

    def step_limit(self, state: AgentState) -> AgentState:
        """Batas langkah tercapai: dicatat gagal tanpa keputusan dan tanpa draf."""
        self.log(None, {"llm_steps": state["llm_steps"]}, None, error=STEP_LIMIT_ERROR)
        return {"status": "failed", "error": STEP_LIMIT_ERROR, "failure": "step_limit"}

    def finish(self, state: AgentState) -> AgentState:
        self.deps.store.save_action(self.complaint_id, state["output"], self.guard_flags)
        return {"status": "done"}

    # --- eksekusi tool dari LLM ------------------------------------------

    def dispatch(self, call: ToolCall, state: AgentState) -> tuple[str, AgentOutput | None]:
        """Arahkan satu tool call; kembalikan isi pesan tool dan jawaban bila diterima."""
        handlers = {
            "search_sop": self.do_search_sop,
            "find_similar_cases": self.do_find_similar,
        }
        if call.name == "submit_answer":
            return self.do_submit(call, state)
        handler = handlers.get(call.name)
        if handler is None or (call.name == "search_sop" and state["critical"]):
            return self.reject(call, f"Tool {call.name!r} tidak tersedia."), None
        return handler(call, state), None

    def do_search_sop(self, call: ToolCall, state: AgentState) -> str:
        """search_sop untuk tepat satu kandidat, ditambah panduan balasan jenis itu."""
        try:
            args = SearchSopArgs.model_validate_json(call.arguments)
        except ValidationError as exc:
            return self.reject(call, f"Argumen search_sop tidak valid: {exc}")
        candidates = state["classification"]["candidate_types"]
        if args.complaint_type not in candidates:
            return self.reject(call, f"complaint_type harus salah satu dari {candidates}")

        def search() -> list[dict]:
            return self.annotate(
                args.complaint_type,
                self.deps.search_sop(args.query, complaint_type=args.complaint_type),
            )

        results = self.run_tool("search_sop", args.model_dump(), search)
        guide = self.reply_guide(args.complaint_type)
        return json.dumps({"pasal": results, "panduan_balasan": guide}, ensure_ascii=False)

    def annotate(self, complaint_type: str, results: list[dict]) -> list[dict]:
        """Tambahkan above_threshold dan catat bukti; pasal SOP-00 tidak dihitung ambang."""
        ev = self.evidence
        ev.searched_types.add(complaint_type)
        above_set = ev.above_by_type.setdefault(complaint_type, set())
        annotated = []
        for row in results:
            above = row["similarity"] >= self.deps.threshold
            ev.allowed_refs.add(row["section"])
            if above and not row["section"].startswith(GENERAL_SOP_PREFIX):
                above_set.add(row["section"])
            annotated.append({**row, "above_threshold": above})
        return annotated

    def reply_guide(self, complaint_type: str) -> list[dict]:
        """Ambil SOP-0X.5 dan .6 sekali per jenis; bukan pilihan LLM, tetap dicatat."""
        if complaint_type in self.evidence.guide_by_type:
            return []
        guide = self.run_tool(
            "get_reply_guide", {"complaint_type": complaint_type},
            lambda: self.deps.get_reply_guide(complaint_type),
        )
        self.evidence.guide_by_type[complaint_type] = [row["section"] for row in guide]
        self.evidence.allowed_refs.update(row["section"] for row in guide)
        return guide

    def do_find_similar(self, call: ToolCall, state: AgentState) -> str:
        try:
            args = FindSimilarArgs.model_validate_json(call.arguments)
        except ValidationError as exc:
            return self.reject(call, f"Argumen find_similar_cases tidak valid: {exc}")
        results = self.run_tool(
            "find_similar_cases", args.model_dump(),
            lambda: self.deps.find_similar_cases(args.text),
        )
        return json.dumps(results, ensure_ascii=False, default=str)

    def do_submit(self, call: ToolCall, state: AgentState) -> tuple[str, AgentOutput | None]:
        """Validasi jawaban akhir; penolakan dikembalikan ke LLM untuk diperbaiki."""
        try:
            output = AgentOutput.model_validate_json(call.arguments)
        except ValidationError as exc:
            return self.reject(call, f"Jawaban tidak sesuai skema: {exc}"), None
        return self.judge(output, call, state, None)

    def judge(
        self, output: AgentOutput, call: ToolCall, state: AgentState, source: str | None
    ) -> tuple[str, AgentOutput | None]:
        """check_answer dan guard atas jawaban yang lolos skema; source "text" bila dari teks."""
        problem = check_answer(
            output, state, self.evidence, self.deps.threshold, self.guard(output)
        )
        if problem:
            return self.reject(call, problem, source), None
        result: dict = {"accepted": True}
        if source:
            result["source"] = source
        self.log("submit_answer", output.model_dump(), result)
        return json.dumps(result), output

    def guard(self, output: AgentOutput) -> list[Violation]:
        """Periksa draf dengan guard.py dan catat pelanggarannya, diterima atau tidak."""
        if output.draft_reply is None:
            return []
        self.drafts_checked += 1
        violations = check_draft(output.draft_reply)
        self.guard_flags.extend(v.flag(self.drafts_checked) for v in violations)
        return violations

    def result(self, state: AgentState) -> AgentResult:
        status = state.get("status", "failed")
        return AgentResult(
            status=status,
            failure=state.get("failure") or (None if status == "done" else "error"),
            retry_after=state.get("retry_after"),
            guard_flags=self.guard_flags,
            complaint_id=self.complaint_id,
            output=state.get("output") if state.get("status") == "done" else None,
            error=state.get("error"),
            tool_sequence=self.tool_sequence,
            llm_steps=self.llm_steps,
        )


def build_graph(run: AgentRun) -> Any:
    """Rakit graph LangGraph untuk satu eksekusi."""
    graph = StateGraph(AgentState)
    for name, node in [
        ("start", run.start), ("out_of_scope", run.out_of_scope), ("prepare", run.prepare),
        ("llm", run.call_llm), ("tools", run.run_tools), ("step_limit", run.step_limit),
        ("finish", run.finish),
    ]:
        graph.add_node(name, node)
    graph.add_edge(START, "start")
    graph.add_conditional_edges("start", run.route_after_start, ["out_of_scope", "prepare"])
    graph.add_edge("out_of_scope", "finish")
    graph.add_edge("prepare", "llm")
    graph.add_edge("llm", "tools")
    graph.add_conditional_edges("tools", run.route_after_tools, ["finish", "step_limit", "llm"])
    graph.add_edge("finish", END)
    graph.add_edge("step_limit", END)
    return graph.compile()


def run_agent(text: str, deps: AgentDeps | None = None) -> AgentResult:
    """Tangani satu keluhan dari awal sampai keputusan atau kegagalan."""
    run = AgentRun(deps or default_deps())
    initial: AgentState = {"text": text, "messages": [], "llm_steps": 0, "output": None}
    try:
        final = build_graph(run).invoke(initial, {"recursion_limit": 4 * MAX_STEPS + 10})
    except StepError as exc:
        failure, retry_after = classify_failure(exc)
        return run.result({
            "status": "failed", "error": str(exc), "failure": failure, "retry_after": retry_after,
        })
    return run.result(final)


def classify_failure(exc: StepError) -> tuple[Failure, str | None]:
    """Jenis kegagalan dari penyebab asli StepError, beserta Retry-After bila ada."""
    cause = exc.__cause__
    if isinstance(cause, RateLimitedError):
        return "rate_limited", cause.retry_after
    if isinstance(cause, TriageUnavailableError):
        return "triage_unavailable", None
    if isinstance(cause, TriageError):
        return "triage_error", None
    return "error", None
