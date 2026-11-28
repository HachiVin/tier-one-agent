"""Jalankan agent atas satu atau beberapa keluhan dan cetak jejak penanganannya.

Untuk tiap keluhan dicetak: status, langkah terpakai, urutan tool, setiap
percobaan submit_answer beserta drafnya dan alasan penolakannya, keputusan
akhir, guard_flags, dan total latensi. Dipakai untuk uji manual dan demo.

Pemakaian (di dalam container, karena butuh model embedding):
    docker compose exec app python scripts/run_cases.py "keluhan satu" "keluhan dua"
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tierone.agent import MAX_STEPS, TEXT_SOURCE  # noqa: E402
from tierone.schema import AgentResult  # noqa: E402

StepRow = tuple[int, str | None, Any, str | None, int, Any]


class SubmittedAnswer(BaseModel):
    """Bagian jawaban submit_answer yang dilaporkan. Sengaja longgar: jawaban yang
    ditolak bisa saja tidak lolos skema AgentOutput."""

    decision: str | None = None
    category: str | None = None
    draft_reply: str | None = None


def fetch_trace(complaint_id: int) -> tuple[list[StepRow], tuple | None]:
    """Ambil agent_steps dan baris actions satu keluhan dari database."""
    from tierone.db import get_conn

    with get_conn() as conn:
        steps = conn.execute(
            "SELECT step_no, tool, tool_input, error, latency_ms, tool_output FROM agent_steps"
            " WHERE complaint_id = %s ORDER BY step_no",
            (complaint_id,),
        ).fetchall()
        action = conn.execute(
            "SELECT decision, route_to, sop_refs, guard_flags FROM actions WHERE complaint_id = %s",
            (complaint_id,),
        ).fetchone()
    return steps, action


def submitted_answer(tool_input: Any) -> SubmittedAnswer:
    """Isi jawaban dari tool_input submit_answer; yang ditolak tersimpan sebagai teks mentah."""
    if isinstance(tool_input, dict) and "arguments" in tool_input:
        try:
            return SubmittedAnswer.model_validate_json(tool_input["arguments"])
        except ValidationError:
            return SubmittedAnswer(draft_reply=f"<argumen tidak terbaca> {tool_input['arguments']}")
    return SubmittedAnswer.model_validate(tool_input or {})


def marker(value: Any) -> str | None:
    """Nilai source pada tool_input atau tool_output, bila ada."""
    return value.get("source") if isinstance(value, dict) else None


def format_attempts(steps: list[StepRow]) -> list[str]:
    """Baris laporan untuk setiap percobaan submit_answer dan error langkah lain."""
    lines: list[str] = []
    attempt = 0
    for step_no, tool, tool_input, error, _, tool_output in steps:
        if tool == "submit_answer":
            attempt += 1
            data = submitted_answer(tool_input)
            verdict = "DITOLAK" if error else "DITERIMA"
            if TEXT_SOURCE in (marker(tool_input), marker(tool_output)):
                verdict += " (jawaban dari teks)"
            lines.append(
                f"  percobaan {attempt} (langkah audit {step_no}) {verdict}: "
                f"decision={data.decision} category={data.category}"
            )
            lines.append(f"    draf: {data.draft_reply}")
            if error:
                lines.append(f"    penolakan: {error}")
        elif error:
            lines.append(f"  langkah audit {step_no} {tool or 'llm'} error: {error}")
    return lines


def format_report(
    text: str, result: AgentResult, steps: list[StepRow], action: tuple | None
) -> str:
    """Laporan satu keluhan sebagai teks."""
    lines = [
        f"KELUHAN: {text}",
        f"  complaint_id={result.complaint_id} status={result.status}"
        f" langkah={result.llm_steps}/{MAX_STEPS} error={result.error}",
        f"  tool: {' -> '.join(result.tool_sequence)}",
        *format_attempts(steps),
    ]
    if action:
        decision, route_to, sop_refs, guard_flags = action
        lines.append(f"  akhir: decision={decision} route_to={route_to} sop_refs={sop_refs}")
        lines.append(f"  guard_flags: {guard_flags}")
    lines.append(f"  total latensi: {sum(s[4] for s in steps) / 1000:.1f} detik")
    return "\n".join(lines)


def main(texts: list[str]) -> int:
    """Jalankan tiap keluhan berurutan; kembalikan 1 bila ada yang failed."""
    from tierone.agent import run_agent

    if not texts:
        print(__doc__)
        return 2
    failed = 0
    for text in texts:
        result = run_agent(text)
        steps, action = fetch_trace(result.complaint_id) if result.complaint_id else ([], None)
        print(format_report(text, result, steps, action), end="\n\n", flush=True)
        failed += result.status == "failed"
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
