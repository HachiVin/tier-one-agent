"""Model Pydantic untuk keluaran terstruktur agent."""

from __future__ import annotations

from pydantic import BaseModel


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
