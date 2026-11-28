"""Aplikasi FastAPI Tier One: endpoint /handle dan /health.

POST /handle menjalankan agent atas satu keluhan. Pemetaan hasil ke HTTP:
- status done, atau failed karena batas langkah: 200. Batas langkah adalah hasil
  agent (PRD 7.2), bukan error HTTP; klien membaca field status.
- Complaint Triage tidak bisa dihubungi: 503
- Complaint Triage membalas tidak valid: 502
- Penyedia LLM kena rate limit: 429, dengan Retry-After bila penyedia mengirimnya
- Kegagalan lain (database, LLM error lain): 500
"""

from __future__ import annotations

import hmac
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tierone.agent import AgentDeps, default_deps, run_agent
from tierone.config import load_settings
from tierone.schema import AgentOutput, AgentResult

# Sama dengan batas panjang teks di Complaint Triage.
MAX_TEXT_LENGTH = 3000

ERROR_STATUS: dict[str, int] = {
    "triage_unavailable": 503,
    "triage_error": 502,
    "rate_limited": 429,
    "error": 500,
}

app = FastAPI(title="Tier One")


class HandleRequest(BaseModel):
    """Badan POST /handle: satu keluhan."""

    text: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)


class HandleOutput(AgentOutput):
    """Keputusan agent ditambah seluruh pelanggaran PRD 7.3 selama run."""

    guard_flags: list[str] = Field(default_factory=list)


class HandleResponse(BaseModel):
    """Respons 200 POST /handle. output null bila status failed."""

    complaint_id: int | None
    status: Literal["done", "failed"]
    error: str | None
    output: HandleOutput | None
    llm_steps: int
    tool_sequence: list[str]


def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    """Cocokkan header X-API-Key dengan HANDLE_API_KEY; kunci kosong di server menolak semua."""
    expected = load_settings().handle_api_key
    if not expected or not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="X-API-Key tidak ada atau salah")


def get_deps() -> AgentDeps:
    """Dependensi agent sungguhan; tes menggantinya lewat dependency_overrides."""
    return default_deps()


def to_response(result: AgentResult) -> HandleResponse:
    """Ubah AgentResult menjadi badan respons 200."""
    output = None
    if result.output is not None:
        output = HandleOutput(**result.output.model_dump(), guard_flags=result.guard_flags)
    return HandleResponse(
        complaint_id=result.complaint_id,
        status=result.status,
        error=result.error,
        output=output,
        llm_steps=result.llm_steps,
        tool_sequence=result.tool_sequence,
    )


def error_response(result: AgentResult) -> JSONResponse:
    """Respons error untuk kegagalan layanan luar, beserta complaint_id untuk audit."""
    headers = {}
    if result.failure == "rate_limited" and result.retry_after:
        headers["Retry-After"] = result.retry_after
    body = {"detail": result.error, "failure": result.failure, "complaint_id": result.complaint_id}
    return JSONResponse(status_code=ERROR_STATUS[result.failure], content=body, headers=headers)


@app.post(
    "/handle",
    response_model=HandleResponse,
    dependencies=[Depends(require_api_key)],
)
def handle(
    request: HandleRequest, deps: Annotated[AgentDeps, Depends(get_deps)]
) -> HandleResponse | JSONResponse:
    """Tangani satu keluhan dari awal sampai keputusan atau kegagalan."""
    result = run_agent(request.text, deps)
    if result.status == "failed" and result.failure in ERROR_STATUS:
        return error_response(result)
    return to_response(result)


@app.get("/health")
def health() -> dict[str, str]:
    """Pemeriksaan hidup layanan."""
    return {"status": "ok"}
