"""Pemeriksa label manual di data/eval: kelengkapan dan nilai sah, bukan benar-salahnya.

Yang diperiksa per file: setiap baris bisa dibaca sebagai JSON, id persis sesuai
yang diharapkan (tidak ada yang hilang, ganda, atau tambahan), tidak ada kolom
tak dikenal, setiap kolom label terisi, dan nilainya termasuk nilai yang sah.
Untuk agent_labels_draft.jsonl, teks juga harus sama dengan snapshot.

Pemakaian:
    python scripts/check_labels.py
Keluar dengan kode 1 bila ada masalah.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.ingest_sop import SOP_DIR, chunk_rows  # noqa: E402

EVAL_DIR = ROOT / "data" / "eval"
URGENCY = ("kritis", "tinggi", "normal")
JENIS = ("dana_tidak_masuk", "akun_terkunci", "transaksi_gagal", "aplikasi_error", "luar_cakupan")
KATEGORI_TRANSAKSI = ("dana_tidak_masuk", "transaksi_gagal")
BOOLEAN = (True, False)
# Kolom opsional di semua file: centang ragu dari Label Studio. Tidak mengganti label.
OPTIONAL: dict[str, tuple] = {"ragu": BOOLEAN}


@dataclass(frozen=True)
class Spec:
    """Aturan satu file label: kolom tetap, kolom label per id, dan nilai sahnya."""

    name: str
    fixed: tuple[str, ...]
    labels_by_id: dict[str, tuple[str, ...]]
    allowed: dict[str, tuple]


def searchable_sections() -> tuple[str, ...]:
    """Kode pasal yang bisa dikembalikan search_sop: semua pasal kecuali internal_only."""
    rows = [r for path in sorted(SOP_DIR.glob("*.md")) for r in chunk_rows(path)]
    return tuple(r.section for r in rows if not r.internal_only)


def is_allowed(value: object, allowed: tuple) -> bool:
    """Nilai sah: tipe harus persis sama, supaya 1 tidak lolos sebagai True."""
    return any(type(value) is type(a) and value == a for a in allowed)


def read_rows(path: Path) -> tuple[list[dict], list[str]]:
    """Baca JSON Lines; baris yang tidak bisa dibaca dilaporkan dengan nomornya."""
    rows, problems = [], []
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            problems.append(f"baris {no}: bukan JSON yang sah ({exc.msg})")
    return rows, problems


def check_ids(rows: list[dict], expected: list[str]) -> list[str]:
    """id persis sama dengan yang diharapkan: tidak hilang, tidak ganda, tidak bertambah."""
    ids = [r.get("id") for r in rows]
    problems = [f"id ganda: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    problems += [f"id hilang: {i}" for i in expected if i not in ids]
    problems += [f"id tak dikenal: {i}" for i in ids if i not in expected]
    return problems


def check_row(row: dict, spec: Spec) -> list[str]:
    """Kolom tetap ada, tidak ada kolom tak dikenal, label terisi dan bernilai sah."""
    rid = row.get("id")
    wanted = spec.labels_by_id.get(rid, ())
    problems = [f"{rid}: kolom {c} hilang" for c in spec.fixed if c not in row]
    unknown = set(row) - set(spec.fixed) - set(wanted) - set(OPTIONAL)
    problems += [f"{rid}: kolom tak dikenal {c!r}" for c in sorted(unknown)]
    for col, allowed in OPTIONAL.items():
        if col in row and not is_allowed(row[col], allowed):
            problems.append(f"{rid}: {col}={row[col]!r} bukan nilai sah {list(allowed)}")
    for col in wanted:
        value = row.get(col)
        if value is None:
            problems.append(f"{rid}: {col} belum diisi")
        elif not is_allowed(value, spec.allowed[col]):
            problems.append(f"{rid}: {col}={value!r} bukan nilai sah {list(spec.allowed[col])}")
    return problems


def check_rows(rows: list[dict], spec: Spec) -> list[str]:
    """Seluruh pemeriksaan satu file, tanpa menilai benar atau salahnya label."""
    problems = check_ids(rows, list(spec.labels_by_id))
    for row in rows:
        if row.get("id") in spec.labels_by_id:
            problems += check_row(row, spec)
    return problems


def check_texts(rows: list[dict], snapshot: dict[str, str]) -> list[str]:
    """Teks agent_labels_draft harus sama dengan snapshot, supaya tidak tersunting tanpa sengaja."""
    return [f"{r['id']}: teks berbeda dari reviews_398.jsonl" for r in rows
            if r.get("id") in snapshot and r.get("text") != snapshot[r["id"]]]


def agent_label_columns() -> dict[str, tuple[str, ...]]:
    """Kolom label per id agent_labels_draft, diturunkan dari aturan pilih agent_40."""
    columns: dict[str, tuple[str, ...]] = {}
    for line in (EVAL_DIR / "agent_40.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        cols = (("kategori",) if r["dataset_aspect"] == "kualitas_transaksi" else ()) + (
            ("transaksi_tak_dikenal",) if "kandidat_tak_dikenal" in r["alasan"] else ())
        if cols:
            columns[r["id"]] = cols
    return dict(sorted(columns.items()))


def specs() -> list[Spec]:
    """Aturan ketiga file label."""
    neg_cols = ("urgensi", "jenis", "menyebut_transaksi_tak_dikenal")
    return [
        Spec("negation_draft.jsonl", ("id", "text"),
             {f"neg-{i:02d}": neg_cols for i in range(1, 21)},
             {"urgensi": URGENCY, "jenis": JENIS, "menyebut_transaksi_tak_dikenal": BOOLEAN}),
        Spec("sop_questions_draft.jsonl", ("id", "question"),
             {f"q-{i:02d}": ("pasal_benar",) for i in range(1, 31)},
             {"pasal_benar": searchable_sections()}),
        Spec("agent_labels_draft.jsonl", ("id", "text"), agent_label_columns(),
             {"kategori": KATEGORI_TRANSAKSI, "transaksi_tak_dikenal": BOOLEAN}),
    ]


def main() -> int:
    """Periksa ketiga file dan cetak masalahnya; kode keluar 1 bila ada masalah."""
    lines = (EVAL_DIR / "reviews_398.jsonl").read_text(encoding="utf-8").splitlines()
    snapshot = {r["id"]: r["text"] for r in map(json.loads, lines)}
    total = 0
    for spec in specs():
        rows, problems = read_rows(EVAL_DIR / spec.name)
        problems += check_rows(rows, spec)
        if spec.name == "agent_labels_draft.jsonl":
            problems += check_texts(rows, snapshot)
        total += len(problems)
        print(f"{spec.name}: {'OK' if not problems else f'{len(problems)} masalah'}")
        for problem in problems:
            print(f"  - {problem}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
