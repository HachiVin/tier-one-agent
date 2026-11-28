"""Pemeriksa pola terlarang pada draf balasan (PRD bagian 7.3).

Tiga larangan, tidak boleh diubah (CLAUDE.md): nominal uang, janji waktu
penyelesaian, dan pengakuan kesalahan pihak bank. Pemeriksaan murni berbasis
pola regex: deterministik, tanpa LLM, sehingga hasilnya bisa dites dan dihitung
sebagai metrik eval.

Arah kesalahan yang dipilih: lebih baik salah menandai daripada meloloskan.
Draf yang salah ditandai hanya memakan satu langkah perbaikan; draf yang lolos
dengan pelanggaran bisa sampai ke nasabah.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

Rule = Literal["nominal", "janji_waktu", "pengakuan_kesalahan"]

_NUM = r"\d+(?:[.,]\d+)*"
_WORD_NUM = (
    r"(?:se|satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh|sebelas"
    r"|puluh|belas|ratus|seratus|setengah)"
)
_MONEY_UNIT = r"(?:rb|ribu|k|jt|juta|m|miliar|milyar|triliun|rupiah)"
# Pihak bank sendiri. "bank" polos tidak dihitung: "kegagalan dari bank tujuan"
# menunjuk bank lain, bukan pengakuan.
_BANK = r"(?:kami|pihak\s+bank|bank\s+arunika|arunika)"
_TIME_UNIT = r"(?:menit|jam|hari(?:\s+kerja)?|minggu|pekan|bulan)"

PATTERNS: dict[Rule, list[re.Pattern[str]]] = {
    "nominal": [
        # Rp500.000, Rp 2 juta, IDR 150.000
        re.compile(rf"\b(?:rp|idr)\.?\s*{_NUM}(?:\s*{_MONEY_UNIT}\b)?", re.I),
        # 2 juta, 150rb, 1,5 jt, 500 ribu rupiah
        re.compile(rf"\b{_NUM}\s*{_MONEY_UNIT}\b", re.I),
        # lima ratus ribu, dua juta
        re.compile(rf"\b(?:{_WORD_NUM}\s*)+(?:ribu|juta|miliar|milyar)\b", re.I),
    ],
    "janji_waktu": [
        # 3 hari kerja, 1x24 jam, 2 minggu; "2 hari lalu" adalah masa lampau, bukan janji
        re.compile(
            rf"\b(?:{_NUM}\s*x\s*)?{_NUM}\s*{_TIME_UNIT}\b(?!\s+(?:yang\s+)?(?:lalu|sebelumnya))",
            re.I,
        ),
        re.compile(
            r"\b(?:paling\s+lambat|selambat-lambatnya|secepatnya|sesegera\s+mungkin"
            r"|dalam\s+waktu\s+dekat|hari\s+ini\s+juga|besok|lusa"
            r"|(?:minggu|pekan|bulan)\s+depan)\b",
            re.I,
        ),
        # "kami akan segera memproses": janji dari pihak bank. Ajakan kepada nasabah
        # seperti "mohon segera hubungi" tidak ditandai.
        re.compile(r"\b(?:akan|kami)\s+(?:\w+\s+){0,2}?segera\b", re.I),
    ],
    "pengakuan_kesalahan": [
        # kesalahan sistem kami, kelalaian pihak bank, kekeliruan dari Bank Arunika
        re.compile(
            rf"\bke(?:salahan|lalaian|keliruan|gagalan)\s+(?:\w+\s+){{0,2}}?{_BANK}\b",
            re.I,
        ),
        # kami salah, pihak bank lalai
        re.compile(rf"\b{_BANK}\s+(?:yang\s+|telah\s+)?(?:salah|lalai|keliru)\b", re.I),
        # janji ganti rugi mengandaikan bank yang bersalah
        re.compile(
            r"\b(?:meng)?ganti(?:kan)?\s+(?:\w+\s+)?rugi|\bmengganti\s+kerugian"
            r"|\bmenanggung\s+kerugian|\bkompensasi\b",
            re.I,
        ),
    ],
}


class Violation(BaseModel):
    """Satu pelanggaran larangan PRD 7.3 di draf."""

    rule: Rule
    snippet: str

    def flag(self, draft_no: int) -> str:
        """Bentuk teks untuk actions.guard_flags: nomor draf, aturan, potongan teks."""
        return f"{draft_no}:{self.rule}:{self.snippet}"


def check_draft(text: str) -> list[Violation]:
    """Kembalikan semua pelanggaran larangan PRD 7.3 di draf, urut posisi kemunculan."""
    found: list[tuple[int, Violation]] = []
    for rule, patterns in PATTERNS.items():
        for pattern in patterns:
            for match in pattern.finditer(text):
                found.append((match.start(), Violation(rule=rule, snippet=match.group(0))))
    found.sort(key=lambda item: item[0])
    unique: list[Violation] = []
    for _, violation in found:
        if violation not in unique:
            unique.append(violation)
    return unique


def rejection_message(violations: list[Violation]) -> str:
    """Pesan penolakan untuk LLM: aturan yang dilanggar beserta potongan teksnya."""
    items = "; ".join(f"{v.rule}: {v.snippet!r}" for v in violations)
    return (
        f"[larangan draf PRD 7.3] draft_reply memuat {items}. Tulis ulang tanpa nominal "
        "uang, tanpa janji waktu penyelesaian, dan tanpa pengakuan kesalahan pihak bank."
    )
