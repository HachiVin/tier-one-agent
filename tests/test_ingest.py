"""Tes fungsi murni ingest SOP: parsing pasal dan pemetaan jenis keluhan."""

from __future__ import annotations

import pytest

from scripts.ingest_sop import (
    INTERNAL_SECTIONS,
    SOP_DIR,
    chunk_rows,
    complaint_type_for,
    is_internal,
    parse_sections,
)

SAMPLE = """# SOP-09 — Contoh

**Pembuka dokumen, bukan pasal.**

## SOP-09.1 Definisi

Isi pasal pertama.

Paragraf kedua.

## SOP-09.2 Penerusan ke tim

Isi pasal kedua.

## Catatan tanpa kode

Bukan pasal, tidak boleh ikut ke isi SOP-09.2.

## SOP-09.10 Pasal dua digit

Isi terakhir.
"""


def test_parse_sections_codes_and_titles() -> None:
    sections = parse_sections(SAMPLE)
    assert [s.section for s in sections] == ["SOP-09.1", "SOP-09.2", "SOP-09.10"]
    assert [s.title for s in sections] == ["Definisi", "Penerusan ke tim", "Pasal dua digit"]


def test_parse_sections_content_stops_at_next_heading() -> None:
    first, second, last = parse_sections(SAMPLE)
    assert first.content == "Isi pasal pertama.\n\nParagraf kedua."
    assert second.content == "Isi pasal kedua."
    assert last.content == "Isi terakhir."


def test_parse_sections_without_articles() -> None:
    assert parse_sections("# Judul saja\n\nTanpa pasal.") == []


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("00-umum.md", None),
        ("01-dana-tidak-masuk.md", "dana_tidak_masuk"),
        ("02-akun-terkunci.md", "akun_terkunci"),
        ("03-transaksi-gagal.md", "transaksi_gagal"),
        ("docs/sop/04-aplikasi-error.md", "aplikasi_error"),
    ],
)
def test_complaint_type_for(filename: str, expected: str | None) -> None:
    assert complaint_type_for(filename) == expected


def test_complaint_type_for_unknown_prefix() -> None:
    with pytest.raises(ValueError):
        complaint_type_for("99-lain.md")


def test_is_internal_marks_only_time_target_articles() -> None:
    assert sorted(INTERNAL_SECTIONS) == ["SOP-01.4", "SOP-02.4", "SOP-03.4", "SOP-04.4"]
    assert is_internal("SOP-01.4")
    assert not is_internal("SOP-01.3")
    assert not is_internal("SOP-00.4")


def all_chunk_rows() -> list:
    return [row for path in sorted(SOP_DIR.glob("*.md")) for row in chunk_rows(path)]


def test_only_general_sop_has_null_complaint_type() -> None:
    # NULL berarti "berlaku umum" dan ikut di semua filter search_sop; pasal yang
    # lupa diberi jenis akan bocor ke semua jenis tanpa ketahuan.
    general = [r for r in all_chunk_rows() if r.complaint_type is None]
    assert len(general) == 6
    assert {r.doc for r in general} == {"00-umum.md"}
    assert all(r.section.startswith("SOP-00.") for r in general)


def test_urgency_section_carries_annotation_guide_rules() -> None:
    # SOP-00.2 dilengkapi dari panduan anotasi Complaint Triage (keputusan masalah #9),
    # dan harus tetap satu pasal utuh setelah di-parse.
    rows = {r.section: r for r in chunk_rows(SOP_DIR / "00-umum.md")}
    content = rows["SOP-00.2"].content

    assert "tidak bisa transfer sama sekali" in content
    assert "pilih yang lebih tinggi" in content
    assert "sudah kembali, terima" in content and "normal" in content
    assert "dana belum kembali" in content
    assert "bukan kekhawatiran" in content
    assert "SOP-00.3" in rows


def test_routing_matrix_sends_unknown_transactions_to_fraud() -> None:
    # Keputusan 5e: jalur kritis hanya membawa SOP-00.3 dan Definisi, jadi aturan
    # "transaksi tidak dikenal -> Tim Fraud" harus ada di matriks, bukan hanya di SOP-0X.3.
    rows = {r.section: r for r in chunk_rows(SOP_DIR / "00-umum.md")}
    fraud_row = next(line for line in rows["SOP-00.3"].content.splitlines()
                     if line.startswith("| Tim Fraud |"))

    assert "transaksi yang tidak dikenali nasabah" in fraud_row
    assert "penipuan" in fraud_row
