"""Mengisi tabel sop_chunks dari dokumen SOP di docs/sop/."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import psycopg

SOP_DIR = Path(__file__).resolve().parent.parent / "docs" / "sop"

# Prefix nama file -> jenis keluhan (PRD 7.1). 00 adalah ketentuan umum.
COMPLAINT_TYPES: dict[str, str | None] = {
    "00": None,
    "01": "dana_tidak_masuk",
    "02": "akun_terkunci",
    "03": "transaksi_gagal",
    "04": "aplikasi_error",
}

# Pasal yang isinya tidak boleh dikutip ke nasabah (PRD 7.3): target waktu
# penyelesaian internal. Tetap disimpan, tapi ditandai internal_only.
INTERNAL_SECTIONS: frozenset[str] = frozenset({"SOP-01.4", "SOP-02.4", "SOP-03.4", "SOP-04.4"})

ARTICLE_HEADING = re.compile(r"^## (SOP-\d{2}\.\d+)\s+(.+?)\s*$")
ANY_HEADING = re.compile(r"^#{1,6} ")

UPSERT_SQL = """
INSERT INTO sop_chunks (doc, section, title, content, complaint_type, internal_only, embedding)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (doc, section) DO UPDATE SET
    title = EXCLUDED.title,
    content = EXCLUDED.content,
    complaint_type = EXCLUDED.complaint_type,
    internal_only = EXCLUDED.internal_only,
    embedding = EXCLUDED.embedding
"""


@dataclass(frozen=True)
class Section:
    """Satu pasal SOP: kode, judul, dan isi tanpa heading."""

    section: str
    title: str
    content: str


def parse_sections(markdown: str) -> list[Section]:
    """Pecah dokumen per heading "## SOP-XX.Y Judul"; satu pasal satu Section.

    Isi pasal berhenti di heading berikutnya, termasuk heading tanpa kode
    pasal. Teks sebelum pasal pertama diabaikan.
    """
    sections: list[Section] = []
    current: tuple[str, str] | None = None
    lines: list[str] = []

    def flush() -> None:
        if current is not None:
            sections.append(Section(current[0], current[1], "\n".join(lines).strip()))

    for line in markdown.splitlines():
        match = ARTICLE_HEADING.match(line)
        if match or ANY_HEADING.match(line):
            flush()
            current = (match.group(1), match.group(2)) if match else None
            lines = []
        elif current is not None:
            lines.append(line)
    flush()
    return sections


def complaint_type_for(filename: str) -> str | None:
    """Petakan prefix dua digit nama file ke jenis keluhan."""
    prefix = Path(filename).name[:2]
    if prefix not in COMPLAINT_TYPES:
        raise ValueError(f"Prefix file SOP tidak dikenal: {filename}")
    return COMPLAINT_TYPES[prefix]


def is_internal(section: str) -> bool:
    """True bila pasal hanya untuk petugas dan tidak boleh masuk draf balasan."""
    return section in INTERNAL_SECTIONS


@dataclass(frozen=True)
class ChunkRow:
    """Satu baris sop_chunks sebelum embedding: persis yang akan ditulis ingest."""

    doc: str
    section: str
    title: str
    content: str
    complaint_type: str | None  # NULL berarti berlaku umum, ikut di semua filter
    internal_only: bool


def chunk_rows(path: Path) -> list[ChunkRow]:
    """Baris sop_chunks untuk satu file SOP, tanpa embedding dan tanpa database."""
    ctype = complaint_type_for(path.name)
    return [
        ChunkRow(path.name, s.section, s.title, s.content, ctype, is_internal(s.section))
        for s in parse_sections(path.read_text(encoding="utf-8"))
    ]


def ingest_file(conn: psycopg.Connection, path: Path) -> int:
    """Embed seluruh pasal satu file lalu upsert ke sop_chunks; kembalikan jumlahnya."""
    import numpy as np

    from tierone.embed import embed

    chunks = chunk_rows(path)
    if not chunks:
        return 0
    vectors = embed([c.content for c in chunks], role="passage")
    rows = [
        (c.doc, c.section, c.title, c.content, c.complaint_type, c.internal_only,
         np.asarray(vec))
        for c, vec in zip(chunks, vectors, strict=True)
    ]
    with conn.cursor() as cur:
        cur.executemany(UPSERT_SQL, rows)
    return len(rows)


def main() -> None:
    """Ingest semua *.md di docs/sop/ dan cetak jumlah pasal per file."""
    from tierone.db import get_conn

    paths = sorted(SOP_DIR.glob("*.md"))
    counts: dict[str, int] = {}
    with get_conn() as conn:
        for path in paths:
            counts[path.name] = ingest_file(conn, path)
    for name, count in counts.items():
        print(f"{name}: {count} chunk")
    print(f"Total: {sum(counts.values())} chunk dari {len(counts)} file")


if __name__ == "__main__":
    sys.path.insert(0, str(SOP_DIR.parent.parent))
    main()
