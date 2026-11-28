"""Tes laporan scripts/run_cases.py tanpa database dan tanpa LLM."""

from __future__ import annotations

import json

from scripts.run_cases import format_report
from tierone.schema import AgentResult


def test_report_shows_each_attempt_rejection_and_guard_flags() -> None:
    rejected = {"decision": "handle", "category": "akun_terkunci",
                "draft_reply": "Kami akan segera memproses verifikasi Anda."}
    accepted = {"decision": "handle", "category": "akun_terkunci",
                "draft_reply": "Laporan Anda sedang kami telusuri."}
    steps = [
        (1, "classify_complaint", {"text": "t"}, None, 900, {}),
        (2, None, {"llm_step": 1}, None, 2000, {}),
        (3, "submit_answer", {"arguments": json.dumps(rejected)}, "[larangan draf PRD 7.3] x", 0,
         None),
        (4, None, {"llm_step": 2}, None, 1100, {}),
        (5, "submit_answer", accepted, None, 0, {"accepted": True, "source": "text"}),
    ]
    action = ("handle", "Tim Keamanan Akun", ["SOP-02.5"], ["1:janji_waktu:Kami akan segera"])
    result = AgentResult(status="done", complaint_id=7, output=None, error=None,
                         tool_sequence=["classify_complaint", "submit_answer"], llm_steps=2)

    report = format_report("akun terkunci", result, steps, action)

    assert "langkah=2/6" in report
    assert "percobaan 1 (langkah audit 3) DITOLAK" in report
    assert "draf: Kami akan segera memproses verifikasi Anda." in report
    assert "penolakan: [larangan draf PRD 7.3] x" in report
    assert "percobaan 1 (langkah audit 3) DITOLAK:" in report
    assert "percobaan 2 (langkah audit 5) DITERIMA (jawaban dari teks)" in report
    assert "guard_flags: ['1:janji_waktu:Kami akan segera']" in report
    assert "total latensi: 4.0 detik" in report
