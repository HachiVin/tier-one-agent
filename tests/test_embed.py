"""Tes prefix embedding per peran, tanpa memuat model."""

from __future__ import annotations

import pytest

from tierone.embed import embed, prefix_for


@pytest.mark.parametrize(
    ("model_name", "role", "expected"),
    [
        ("intfloat/multilingual-e5-small", "query", "query: "),
        ("intfloat/multilingual-e5-small", "passage", "passage: "),
        ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "query", ""),
        ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "passage", ""),
    ],
)
def test_prefix_for(model_name: str, role: str, expected: str) -> None:
    assert prefix_for(model_name, role) == expected


def test_prefix_for_rejects_unknown_role() -> None:
    with pytest.raises(ValueError):
        prefix_for("intfloat/multilingual-e5-small", "document")


def test_embed_rejects_unknown_role_before_loading_model() -> None:
    with pytest.raises(ValueError):
        embed([], role="dokumen")
