"""Model Pydantic untuk keluaran terstruktur agent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

ComplaintType = Literal["dana_tidak_masuk", "akun_terkunci", "transaksi_gagal", "aplikasi_error"]
Urgency = Literal["kritis", "tinggi", "normal"]
Decision = Literal["handle", "escalate"]


class TriageTaskResult(BaseModel):
    """Satu hasil tugas klasifikasi dari Complaint Triage (aspek, sentimen, atau urgensi)."""

    label: str
    confidence: float
    source: str  # "model" atau "rules"


class TriageAnalysis(BaseModel):
    """Respons POST /api/classify milik Complaint Triage; field lain diabaikan."""

    aspect: TriageTaskResult
    sentiment: TriageTaskResult
    urgency: TriageTaskResult
    needs_review: bool
    model_version: str


class SearchSopArgs(BaseModel):
    """Argumen tool search_sop dari LLM: satu query, tepat satu jenis keluhan."""

    query: str = Field(min_length=1, description="Kalimat pencarian, biasanya inti keluhan.")
    complaint_type: ComplaintType = Field(description="Satu jenis keluhan, tidak boleh lebih.")


class FindSimilarArgs(BaseModel):
    """Argumen tool find_similar_cases dari LLM."""

    text: str = Field(min_length=1, description="Teks keluhan yang dicari padanannya.")


class AgentOutput(BaseModel):
    """Keputusan akhir agent atas satu keluhan; dipetakan langsung ke tabel actions."""

    category: ComplaintType | None = Field(
        description="Jenis keluhan PRD 7.1 yang dipilih dari candidate_types."
    )
    urgency: Urgency = Field(description="Urgensi dari Complaint Triage, tidak diubah.")
    decision: Decision = Field(
        description="handle bila nasabah mendapat draf otomatis, escalate bila tidak."
    )
    route_to: str = Field(
        min_length=1,
        description="Unit penerusan, persis nama unit di SOP-00.3. Wajib untuk setiap keluhan.",
    )
    draft_reply: str | None = Field(
        default=None, description="Draf balasan; wajib diisi bila handle, null bila escalate."
    )
    reason: str = Field(min_length=1, description="Alasan keputusan dalam bahasa manusia.")
    sop_refs: list[str] = Field(
        default_factory=list, description="Kode pasal yang dirujuk, misalnya SOP-01.3."
    )

    @model_validator(mode="after")
    def check_draft_matches_decision(self) -> AgentOutput:
        """Eskalasi berarti tanpa draf otomatis; handle berarti wajib ada draf."""
        if self.decision == "handle" and not (self.draft_reply and self.draft_reply.strip()):
            raise ValueError("decision handle wajib memuat draft_reply")
        if self.decision == "escalate" and self.draft_reply is not None:
            raise ValueError("decision escalate tidak boleh memuat draft_reply")
        return self


# Penyebab status failed. step_limit adalah hasil agent (PRD 7.2), sisanya
# kegagalan layanan luar; app/main.py memetakan tiap jenis ke kode HTTP.
Failure = Literal["step_limit", "triage_unavailable", "triage_error", "rate_limited", "error"]


class AgentResult(BaseModel):
    """Hasil satu eksekusi agent. status failed berarti tidak ada keputusan (PRD 7.2)."""

    status: Literal["done", "failed"]
    failure: Failure | None = None
    # Header Retry-After dari penyedia LLM, hanya bila failure rate_limited.
    retry_after: str | None = None
    # Semua pelanggaran PRD 7.3 selama run, sama dengan actions.guard_flags.
    guard_flags: list[str] = Field(default_factory=list)
    complaint_id: int | None
    output: AgentOutput | None
    error: str | None
    tool_sequence: list[str]
    llm_steps: int
