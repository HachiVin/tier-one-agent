"""Tes penyusunan SQL search_sop tanpa database dan tanpa model."""

from __future__ import annotations

from tierone.tools import build_search_sop_sql


def test_search_sql_excludes_internal_by_default() -> None:
    assert "WHERE NOT internal_only" in build_search_sop_sql(include_internal=False)


def test_search_sql_includes_internal_when_asked() -> None:
    assert "internal_only" not in build_search_sop_sql(include_internal=True)
