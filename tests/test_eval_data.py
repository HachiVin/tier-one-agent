"""Tes fungsi murni data eval: penggabungan label dan sampel berstrata."""

from __future__ import annotations

import pytest

from scripts.eval_data import SAMPLE_SIZES, join_labels, stratified_sample


def rows(n_per_label: int) -> list[dict]:
    return [{"id": f"{label}-{i:03d}", "urgency": label, "text": "t", "aspect": "umum"}
            for label in ("kritis", "tinggi", "normal") for i in range(n_per_label)]


def test_join_labels_drops_ragu_and_keeps_dataset_aspect() -> None:
    labels = [{"id": "a", "urgency": "kritis", "ragu": False},
              {"id": "b", "urgency": "normal", "ragu": True}]
    texts = {"a": {"text": "saldo terpotong", "aspect": "kualitas_transaksi", "rating": 1},
             "b": {"text": "x", "aspect": "umum"}}

    assert join_labels(labels, texts) == [
        {"id": "a", "text": "saldo terpotong", "urgency": "kritis", "aspect": "kualitas_transaksi"}
    ]


def test_stratified_sample_sizes_and_determinism() -> None:
    data = rows(120)
    first = stratified_sample(data, SAMPLE_SIZES, seed=7)
    again = stratified_sample(list(reversed(data)), SAMPLE_SIZES, seed=7)

    assert first == again
    assert len(first) == sum(SAMPLE_SIZES.values()) == 150
    for label, size in SAMPLE_SIZES.items():
        assert sum(r["urgency"] == label for r in first) == size
    assert [r["id"] for r in first] == sorted(r["id"] for r in first)


def test_stratified_sample_fails_when_stratum_too_small() -> None:
    with pytest.raises(ValueError):
        stratified_sample(rows(10), SAMPLE_SIZES, seed=7)
