"""Tes tabel pemeriksa larangan draf PRD 7.3."""

from __future__ import annotations

import pytest

from tierone.guard import Violation, check_draft, rejection_message

FLAGGED = [
    ("Dana Rp500.000 Anda akan kami telusuri", "nominal"),
    ("transfer sebesar 2 juta sedang diperiksa", "nominal"),
    ("saldo 150rb akan dicek", "nominal"),
    ("Dana akan kembali dalam 3 hari kerja", "janji_waktu"),
    ("Kami proses maksimal 1x24 jam", "janji_waktu"),
    ("Paling lambat besok sudah selesai", "janji_waktu"),
    ("Kami akan segera memproses verifikasi Anda", "janji_waktu"),
    ("Ini kesalahan sistem kami", "pengakuan_kesalahan"),
    ("Mohon maaf atas kelalaian pihak bank", "pengakuan_kesalahan"),
    ("Kami akan mengganti kerugian Anda", "pengakuan_kesalahan"),
]

PASSES = [
    "Mohon maaf atas ketidaknyamanan yang Anda alami",
    "Mohon informasikan tanggal dan waktu kejadian",
    "Silakan coba tutup dan buka kembali aplikasi",
    "Laporan Anda sudah kami terima dan sedang ditelusuri",
    "Apakah Anda salah memasukkan PIN sebanyak 3 kali?",
]


@pytest.mark.parametrize(("text", "rule"), FLAGGED)
def test_flagged(text: str, rule: str) -> None:
    violations = check_draft(text)
    assert {v.rule for v in violations} == {rule}
    assert all(v.snippet in text for v in violations)


@pytest.mark.parametrize("text", PASSES)
def test_passes(text: str) -> None:
    assert check_draft(text) == []


def test_multiple_rules_in_order_of_appearance() -> None:
    text = "Ini kesalahan sistem kami. Dana Rp500.000 kembali dalam 3 hari kerja."
    assert [v.rule for v in check_draft(text)] == ["pengakuan_kesalahan", "nominal", "janji_waktu"]


def test_rejection_message_names_rule_and_snippet() -> None:
    message = rejection_message([Violation(rule="nominal", snippet="2 juta")])
    assert message.startswith("[larangan draf PRD 7.3]")
    assert "nominal: '2 juta'" in message


def test_flag_format() -> None:
    assert Violation(rule="janji_waktu", snippet="1x24 jam").flag(2) == "2:janji_waktu:1x24 jam"
