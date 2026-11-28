"""Data eval: snapshot satu kali dari Complaint Triage dan pemilihan sampel berstrata.

Snapshot dibuat SATU KALI atas izin pengguna (keputusan 5c, 2026-11-28): 398
ulasan test manual (tanpa yang ragu) beserta teks, label urgensi, dan aspek
dataset, disalin read-only dari repo complaint-triage-system ke data/eval/.
Setelah itu Tier One tidak membaca file Triage lagi; eval hanya memakai snapshot.

Pemakaian:
    python scripts/eval_data.py snapshot C:\\Users\\ACER\\Documents\\complaint-triage-system
    python scripts/eval_data.py sample
"""

from __future__ import annotations

import hashlib
import json
import random
import subprocess
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent.parent / "data" / "eval"
SNAPSHOT = EVAL_DIR / "reviews_398.jsonl"
SNAPSHOT_SOURCE = EVAL_DIR / "reviews_398.source.json"
SAMPLE = EVAL_DIR / "sample_150.jsonl"

HUMAN_LABELS = "data/annotation/human_test.jsonl"
REVIEW_TEXTS = "data/interim/brimo.jsonl"

SAMPLE_SEED = 20261128
# Proporsional terhadap 398 label manual: kritis 72, tinggi 211, normal 115.
SAMPLE_SIZES: dict[str, int] = {"kritis": 27, "tinggi": 80, "normal": 43}


def read_jsonl(path: Path) -> list[dict]:
    """Baca file JSON Lines menjadi daftar dict."""
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    """Tulis daftar dict sebagai JSON Lines UTF-8 dengan akhir baris LF."""
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def sha256(path: Path) -> str:
    """Checksum isi file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def join_labels(labels: list[dict], texts: dict[str, dict]) -> list[dict]:
    """Gabungkan label manual (tanpa yang ragu) dengan teks dan aspek dataset."""
    rows = []
    for label in labels:
        if label["ragu"]:
            continue
        review = texts[label["id"]]
        rows.append({"id": label["id"], "text": review["text"],
                     "urgency": label["urgency"], "aspect": review["aspect"]})
    return rows


def stratified_sample(rows: list[dict], sizes: dict[str, int], seed: int) -> list[dict]:
    """Ambil sizes[label] baris per label urgensi secara acak dengan seed tetap.

    Hasil diurutkan menurut id supaya urutan file tidak bergantung pada urutan
    acak; urutan eksekusi eval diacak terpisah.
    """
    by_label: dict[str, list[dict]] = defaultdict(list)
    for row in sorted(rows, key=lambda r: r["id"]):
        by_label[row["urgency"]].append(row)
    rng = random.Random(seed)
    picked = []
    for label in sorted(sizes):
        picked.extend(rng.sample(by_label[label], sizes[label]))
    return sorted(picked, key=lambda r: r["id"])


def git_head(repo: Path) -> str:
    """Commit HEAD repo sumber, untuk catatan asal."""
    out = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def make_snapshot(triage_root: Path) -> None:
    """Salin 398 ulasan dari repo Triage (read-only) beserta catatan asal dan checksum."""
    labels_path, texts_path = triage_root / HUMAN_LABELS, triage_root / REVIEW_TEXTS
    texts = {r["id"]: r for r in read_jsonl(texts_path)}
    rows = join_labels(read_jsonl(labels_path), texts)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    write_jsonl(SNAPSHOT, rows)
    source = {
        "dibuat": date.today().isoformat(),
        "izin": "keputusan 5c pengguna, salin satu kali, read-only",
        "repo_sumber": "complaint-triage-system",
        "commit_sumber": git_head(triage_root),
        "file_sumber": {
            HUMAN_LABELS: {"sha256": sha256(labels_path), "ter_commit": True},
            REVIEW_TEXTS: {"sha256": sha256(texts_path), "ter_commit": False},
        },
        "baris": len(rows),
        "dikecualikan": "label dengan ragu=true",
        "field": ["id", "text", "urgency", "aspect"],
        "aspect": "label aspek dataset USH BRImo, bukan prediksi Triage",
        "sha256": sha256(SNAPSHOT),
    }
    SNAPSHOT_SOURCE.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8", newline="\n")
    print(f"{len(rows)} ulasan -> {SNAPSHOT}")


def make_sample() -> None:
    """Pilih 150 keluhan berstrata urgensi dari snapshot dan tulis ke sample_150.jsonl."""
    rows = read_jsonl(SNAPSHOT)
    picked = stratified_sample(rows, SAMPLE_SIZES, SAMPLE_SEED)
    write_jsonl(SAMPLE, picked)
    print(f"{len(picked)} keluhan -> {SAMPLE}")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "snapshot":
        make_snapshot(Path(sys.argv[2]))
    elif len(sys.argv) == 2 and sys.argv[1] == "sample":
        make_sample()
    else:
        print(__doc__)
        sys.exit(2)
