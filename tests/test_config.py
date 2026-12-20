"""Tes nilai bawaan konfigurasi."""

from __future__ import annotations

import pytest

from tierone import config


def test_default_threshold_is_calibrated_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.delenv("SOP_SIMILARITY_THRESHOLD", raising=False)

    assert config.DEFAULT_SOP_SIMILARITY_THRESHOLD == 0.80
    assert config.load_settings().sop_similarity_threshold == 0.80


@pytest.mark.parametrize(("value", "expected"),
                         [(None, True), ("1", True), ("0", False), ("false", False)])
def test_embed_warmup_defaults_on_and_can_be_disabled(
    monkeypatch: pytest.MonkeyPatch, value: str | None, expected: bool
) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    if value is None:
        monkeypatch.delenv("EMBED_WARMUP", raising=False)
    else:
        monkeypatch.setenv("EMBED_WARMUP", value)

    assert config.load_settings().embed_warmup is expected
