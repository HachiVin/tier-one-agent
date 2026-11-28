"""Koneksi PostgreSQL dan pencatatan jejak audit."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from tierone.config import load_settings

if TYPE_CHECKING:
    from tierone.schema import AgentOutput


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    """Buka koneksi ke DATABASE_URL dengan tipe vector terdaftar.

    Transaksi di-commit bila blok selesai tanpa error, di-rollback bila ada
    exception, lalu koneksi ditutup.
    """
    database_url = load_settings().database_url
    if not database_url:
        raise RuntimeError("DATABASE_URL belum diisi di .env")
    with psycopg.connect(database_url) as conn:
        register_vector(conn)
        yield conn


def fetch_sop_section(section: str) -> str | None:
    """Ambil isi satu pasal SOP dari sop_chunks; None bila belum di-ingest."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT content FROM sop_chunks WHERE section = %s", (section,))
        row = cur.fetchone()
    return row[0] if row else None


def _json(value: Any) -> Jsonb | None:
    return None if value is None else Jsonb(value)


class PostgresAuditStore:
    """Penulis jejak audit ke complaints, agent_steps, dan actions.

    Tiap pemanggilan membuka transaksi sendiri supaya langkah yang sudah
    tercatat tetap tersimpan walau eksekusi berikutnya gagal.
    """

    def create_complaint(self, text: str, embedding: list[float]) -> int:
        """Simpan keluhan baru beserta embedding role query; kembalikan id-nya."""
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO complaints (text, embedding) VALUES (%s, %s) RETURNING id",
                (text, np.asarray(embedding)),
            )
            return cur.fetchone()[0]

    def update_classification(self, complaint_id: int, classification: dict) -> None:
        """Isi kolom klasifikasi; confidence = keyakinan terendah aspek dan urgensi."""
        confidence = min(classification["aspect_confidence"], classification["urgency_confidence"])
        with get_conn() as conn:
            conn.execute(
                "UPDATE complaints SET aspect = %s, sentiment = %s, urgency = %s,"
                " confidence = %s WHERE id = %s",
                (classification["aspect"], classification["sentiment"],
                 classification["urgency"], confidence, complaint_id),
            )

    def log_step(
        self, complaint_id: int, step_no: int, tool: str | None, tool_input: Any,
        tool_output: Any, tokens_in: int, tokens_out: int, latency_ms: int, error: str | None,
    ) -> None:
        """Catat satu baris agent_steps."""
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO agent_steps (complaint_id, step_no, tool, tool_input, tool_output,"
                " tokens_in, tokens_out, latency_ms, error)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (complaint_id, step_no, tool, _json(tool_input), _json(tool_output),
                 tokens_in, tokens_out, latency_ms, error),
            )

    def save_action(
        self, complaint_id: int, output: AgentOutput, guard_flags: list[str]
    ) -> None:
        """Simpan keputusan akhir beserta seluruh pelanggaran PRD 7.3 selama run."""
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO actions (complaint_id, decision, route_to, reason,"
                " draft_reply, sop_refs, guard_flags) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (complaint_id, output.decision, output.route_to, output.reason,
                 output.draft_reply, output.sop_refs, guard_flags),
            )
