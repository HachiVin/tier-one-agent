"""Tes nilai bawaan konfigurasi."""

from __future__ import annotations

import pytest

from tierone import config


def test_default_threshold_is_calibrated_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.delenv("SOP_SIMILARITY_THRESHOLD", raising=False)

    assert config.DEFAULT_SOP_SIMILARITY_THRESHOLD == 0.80
    assert config.load_settings().sop_similarity_threshold == 0.80
