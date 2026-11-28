"""Tes tiga tool tanpa service hidup, tanpa database, dan tanpa model."""

from __future__ import annotations

from contextlib import contextmanager

import httpx
import pytest

from tierone import tools
from tierone.tools import (
    ASPECT_TO_TYPES,
    TriageError,
    TriageUnavailableError,
    build_search_sop_sql,
    classify_complaint,
    find_similar_cases,
    get_reply_guide,
    normalize_types,
)

# Salinan label aspek dari complaint_triage/labels.py milik Complaint Triage.
TRIAGE_ASPECTS = {
    "kualitas_transaksi", "kualitas_sistem", "keamanan_privasi", "kemudahan_penggunaan",
    "fitur_inovasi", "biaya_risiko", "layanan_pelanggan", "kualitas_informasi", "umum",
}


def triage_body(aspect: str = "kualitas_transaksi", urgency: str = "kritis") -> dict:
    """Respons /api/classify tiruan dengan bentuk yang sama seperti aslinya."""
    def task(label: str, source: str = "model") -> dict:
        return {"label": label, "name": label, "confidence": 0.9, "source": source}

    return {
        "aspect": task(aspect), "sentiment": task("negatif"), "urgency": task(urgency, "rules"),
        "needs_review": False, "matched_phrases": [], "model_version": "test", "latency_ms": 1.0,
    }


def client_returning(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_mapping_covers_every_triage_aspect() -> None:
    assert set(ASPECT_TO_TYPES) == TRIAGE_ASPECTS


def test_classify_maps_aspect_to_candidate_types() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=triage_body())

    result = classify_complaint("saldo terpotong", client=client_returning(handler))
    assert seen[0].url.path == "/api/classify"
    assert result["candidate_types"] == ["dana_tidak_masuk", "transaksi_gagal"]
    assert result["urgency"] == "kritis"
    assert result["urgency_source"] == "rules"


def test_classify_out_of_scope_aspect_gives_no_candidates() -> None:
    client = client_returning(lambda r: httpx.Response(200, json=triage_body("biaya_risiko")))
    assert classify_complaint("biaya admin mahal", client=client)["candidate_types"] == []


def test_classify_raises_when_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(TriageUnavailableError, match="tidak bisa dihubungi"):
        classify_complaint("x", client=client_returning(handler))


def test_classify_raises_on_http_error() -> None:
    with pytest.raises(TriageError, match="HTTP 503") as info:
        classify_complaint("x", client=client_returning(lambda r: httpx.Response(503)))
    # Triage menjawab, jadi bukan "tidak bisa dihubungi"; /handle membalas 502.
    assert not isinstance(info.value, TriageUnavailableError)


def test_classify_raises_on_unexpected_body() -> None:
    client = client_returning(lambda r: httpx.Response(200, json={"label": "kritis"}))
    with pytest.raises(TriageError, match="skema"):
        classify_complaint("x", client=client)


def test_classify_raises_on_unknown_aspect() -> None:
    client = client_returning(lambda r: httpx.Response(200, json=triage_body("aspek_baru")))
    with pytest.raises(TriageError, match="tidak dikenal"):
        classify_complaint("x", client=client)


def test_search_sql_excludes_internal_by_default() -> None:
    assert "WHERE NOT internal_only" in build_search_sop_sql(False, filter_types=False)


def test_search_sql_includes_internal_when_asked() -> None:
    assert "WHERE" not in build_search_sop_sql(True, filter_types=False)


def test_search_sql_type_filter_keeps_general_sop() -> None:
    sql = build_search_sop_sql(False, filter_types=True)
    expected = "NOT internal_only AND (complaint_type = ANY(%(types)s) OR complaint_type IS NULL)"
    assert expected in sql


def test_normalize_types() -> None:
    assert normalize_types(None) == []
    assert normalize_types("akun_terkunci") == ["akun_terkunci"]
    assert normalize_types(["dana_tidak_masuk", "transaksi_gagal"]) == [
        "dana_tidak_masuk", "transaksi_gagal",
    ]
    with pytest.raises(ValueError):
        normalize_types("kartu_kredit")


class EmptyCursor:
    def execute(self, sql: str, params: dict) -> None:
        self.sql = sql

    def fetchall(self) -> list:
        return []

    def __enter__(self) -> EmptyCursor:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class EmptyConn:
    def cursor(self) -> EmptyCursor:
        return EmptyCursor()

    def __enter__(self) -> EmptyConn:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def test_find_similar_cases_returns_empty_without_past_cases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @contextmanager
    def fake_conn():
        yield EmptyConn()

    monkeypatch.setattr(tools, "embed", lambda texts, role: [[0.0] * 384])
    monkeypatch.setattr(tools, "get_conn", fake_conn)
    assert find_similar_cases("akun saya diblokir") == []


def test_kualitas_sistem_covers_app_error_and_locked_account() -> None:
    assert ASPECT_TO_TYPES["kualitas_sistem"] == ["aplikasi_error", "akun_terkunci"]
    assert ASPECT_TO_TYPES["keamanan_privasi"] == ["akun_terkunci"]


class RowsCursor(EmptyCursor):
    def __init__(self, rows: list) -> None:
        self.rows = rows

    def execute(self, sql: str, params: dict) -> None:
        self.params = params

    def fetchall(self) -> list:
        return self.rows


def fake_conn_with(rows: list):
    class Conn(EmptyConn):
        def cursor(self) -> RowsCursor:
            return RowsCursor(rows)

    @contextmanager
    def conn():
        yield Conn()

    return conn


def test_get_reply_guide_returns_sections_5_and_6(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [("SOP-04.5", "Isi balasan", "a"), ("SOP-04.6", "Hal yang tidak boleh dilakukan", "b")]
    monkeypatch.setattr(tools, "get_conn", fake_conn_with(rows))
    guide = get_reply_guide("aplikasi_error")
    assert [g["section"] for g in guide] == ["SOP-04.5", "SOP-04.6"]


def test_get_reply_guide_incomplete_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "get_conn", fake_conn_with([("SOP-04.5", "Isi balasan", "a")]))
    with pytest.raises(LookupError):
        get_reply_guide("aplikasi_error")


def test_get_reply_guide_rejects_unknown_type() -> None:
    with pytest.raises(ValueError):
        get_reply_guide("kartu_kredit")
