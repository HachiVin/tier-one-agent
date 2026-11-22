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
    decision: Decision = Field(description="handle bila ditangani, escalate bila diteruskan.")
    escalate_to: str | None = Field(
        default=None, description="Unit tujuan; wajib diisi bila escalate, null bila handle."
    )
    draft_reply: str | None = Field(
        default=None, description="Draf balasan; wajib diisi bila handle, null bila escalate."
    )
    reason: str = Field(min_length=1, description="Alasan keputusan dalam bahasa manusia.")
    sop_refs: list[str] = Field(
        default_factory=list, description="Kode pasal yang dirujuk, misalnya SOP-01.3."
    )

    @model_validator(mode="after")
    def check_decision_fields(self) -> AgentOutput:
        """Pastikan isian escalate_to dan draft_reply konsisten dengan keputusan."""
        if self.decision == "handle":
            if not (self.draft_reply and self.draft_reply.strip()):
                raise ValueError("decision handle wajib memuat draft_reply")
            if self.escalate_to is not None:
                raise ValueError("decision handle tidak boleh memuat escalate_to")
        else:
            if not (self.escalate_to and self.escalate_to.strip()):
                raise ValueError("decision escalate wajib memuat escalate_to")
            if self.draft_reply is not None:
                raise ValueError("decision escalate tidak boleh memuat draft_reply")
        return self


class AgentResult(BaseModel):
    """Hasil satu eksekusi agent. status failed berarti tidak ada keputusan (PRD 7.2)."""

    status: Literal["done", "failed"]
    complaint_id: int | None
    output: AgentOutput | None
    error: str | None
    tool_sequence: list[str]
    llm_steps: int
