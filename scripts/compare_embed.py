"""Bandingkan dua model embedding atas 10 query SOP berlabel.

Hanya pengukuran: tidak menulis ke database dan tidak mengubah konfigurasi.
Korpus diambil langsung dari docs/sop/ dengan parser yang sama dengan ingest.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.ingest_sop import SOP_DIR, Section, is_internal, parse_sections  # noqa: E402

# Pasangan query dan pasal yang seharusnya teratas.
LABELED_QUERIES: list[tuple[str, str]] = [
    ("saldo terpotong tapi transfer tidak sampai", "SOP-01.1"),
    ("transfer ke bank lain belum masuk sejak kemarin", "SOP-01.2"),
    ("uang hilang tidak sampai tujuan harus lapor ke mana", "SOP-01.3"),
    ("akun saya diblokir setelah salah PIN", "SOP-02.2"),
    ("tidak bisa login padahal baru ganti hp", "SOP-02.2"),
    ("akun terkunci apakah perlu kirim foto KTP", "SOP-02.6"),
    ("bayar di merchant ditolak tapi saldo tidak berkurang", "SOP-03.1"),
    ("transaksi gagal terus padahal saldo cukup", "SOP-03.2"),
    ("aplikasi keluar sendiri waktu dibuka", "SOP-04.1"),
    ("apa yang tidak boleh ditulis dalam balasan ke nasabah", "SOP-00.4"),
]


@dataclass(frozen=True)
class ModelSpec:
    """Nama model beserta prefix query dan passage yang dibutuhkannya."""

    name: str
    query_prefix: str = ""
    passage_prefix: str = ""


MODELS: list[ModelSpec] = [
    ModelSpec("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
    ModelSpec("intfloat/multilingual-e5-small", "query: ", "passage: "),
]


@dataclass(frozen=True)
class Result:
    """Ringkasan metrik satu model atas satu korpus."""

    top1: int
    top3: int
    mean_gap_1_5: float
    misses: list[str]


def load_corpus(include_internal: bool) -> list[Section]:
    """Baca seluruh pasal SOP; pasal internal ikut hanya bila diminta."""
    sections: list[Section] = []
    for path in sorted(SOP_DIR.glob("*.md")):
        sections.extend(parse_sections(path.read_text(encoding="utf-8")))
    return [s for s in sections if include_internal or not is_internal(s.section)]


def score(spec: ModelSpec, corpus: list[Section]) -> Result:
    """Hitung top-1, top-3, dan rata-rata selisih skor peringkat 1 dan 5."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(spec.name)
    passages = [spec.passage_prefix + s.content for s in corpus]
    queries = [spec.query_prefix + q for q, _ in LABELED_QUERIES]
    p_vec = model.encode(passages, normalize_embeddings=True)
    q_vec = model.encode(queries, normalize_embeddings=True)
    sims = q_vec @ p_vec.T
    top1 = top3 = 0
    gaps: list[float] = []
    misses: list[str] = []
    for i, (query, expected) in enumerate(LABELED_QUERIES):
        order = np.argsort(-sims[i])
        ranked = [corpus[j].section for j in order]
        top1 += ranked[0] == expected
        top3 += expected in ranked[:3]
        gaps.append(float(sims[i][order[0]] - sims[i][order[4]]))
        if ranked[0] != expected:
            misses.append(f"{query!r}: dapat {ranked[0]}, harusnya {expected} "
                          f"(peringkat {ranked.index(expected) + 1})")
    return Result(top1, top3, float(np.mean(gaps)), misses)


def main() -> None:
    """Cetak metrik tiap model untuk korpus tanpa dan dengan pasal internal."""
    n = len(LABELED_QUERIES)
    for include_internal in (False, True):
        corpus = load_corpus(include_internal)
        label = "dengan" if include_internal else "tanpa"
        print(f"\n=== Korpus {len(corpus)} pasal ({label} pasal internal) ===")
        for spec in MODELS:
            r = score(spec, corpus)
            print(f"{spec.name}\n  top-1 {r.top1}/{n}  top-3 {r.top3}/{n}  "
                  f"selisih skor #1-#5 rata-rata {r.mean_gap_1_5:.3f}")
            for miss in r.misses:
                print(f"    meleset {miss}")


if __name__ == "__main__":
    main()
