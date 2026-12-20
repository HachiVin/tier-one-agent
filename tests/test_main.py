"""Tes POST /handle dengan TestClient; LLM, Triage, dan database semuanya tiruan."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_deps
from tests.test_agent import (
    ScriptedLLM,
    call,
    classification,
    guide_refs,
    make_deps,
    reply,
    search_call,
    sop,
)
from tierone.agent import STEP_LIMIT_ERROR, AgentDeps
from tierone.llm import RateLimitedError
from tierone.tools import TriageUnavailableError

KEY = "kunci-uji"
HEADERS = {"X-API-Key": KEY}
BODY = {"text": "aplikasi force close setiap buka menu transfer"}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("HANDLE_API_KEY", KEY)
    yield TestClient(app)
    app.dependency_overrides.clear()


def use(deps: AgentDeps) -> AgentDeps:
    app.dependency_overrides[get_deps] = lambda: deps
    return deps


def handle_deps(script: list) -> AgentDeps:
    return make_deps(classification(["aplikasi_error"]), ScriptedLLM(script),
                     {"aplikasi_error": [sop("SOP-04.3", 0.85)]})


def answer_call(draft: str) -> object:
    refs = ["SOP-04.3", *guide_refs("aplikasi_error")]
    return reply(call("submit_answer", category="aplikasi_error", urgency="normal",
                      decision="handle", route_to="Tim Teknis Aplikasi", reason="r",
                      sop_refs=refs, draft_reply=draft))


def test_success_returns_full_output_with_guard_flags(client: TestClient) -> None:
    use(handle_deps([
        search_call("aplikasi_error"),
        answer_call("Kami akan segera memeriksanya."),
        answer_call("Laporan Anda sedang kami telusuri."),
    ]))
    response = client.post("/handle", json=BODY, headers=HEADERS)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "done" and data["complaint_id"] == 1
    output = data["output"]
    assert output["decision"] == "handle"
    assert output["route_to"] == "Tim Teknis Aplikasi"
    assert output["draft_reply"] == "Laporan Anda sedang kami telusuri."
    assert output["guard_flags"] == ["1:janji_waktu:Kami akan segera"]
    assert set(output) >= {"category", "urgency", "reason", "sop_refs"}


def test_missing_key_is_401(client: TestClient) -> None:
    deps = use(handle_deps([]))
    response = client.post("/handle", json=BODY)

    assert response.status_code == 401
    assert deps.store.complaints == []


def test_wrong_key_is_401(client: TestClient) -> None:
    deps = use(handle_deps([]))
    response = client.post("/handle", json=BODY, headers={"X-API-Key": "salah"})

    assert response.status_code == 401
    assert deps.store.complaints == []


def test_empty_server_key_rejects_everything(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HANDLE_API_KEY", "")
    use(handle_deps([]))
    response = client.post("/handle", json=BODY, headers={"X-API-Key": ""})

    assert response.status_code == 401


@pytest.mark.parametrize("text", ["", "x" * 3001])
def test_text_length_is_validated(client: TestClient, text: str) -> None:
    use(handle_deps([]))
    response = client.post("/handle", json={"text": text}, headers=HEADERS)

    assert response.status_code == 422


def test_triage_unreachable_is_503(client: TestClient) -> None:
    deps = handle_deps([])

    def down(text: str) -> dict:
        raise TriageUnavailableError("Complaint Triage tidak bisa dihubungi")

    deps.classify = down
    use(deps)
    response = client.post("/handle", json=BODY, headers=HEADERS)

    assert response.status_code == 503
    assert response.json()["failure"] == "triage_unavailable"
    assert response.json()["complaint_id"] == 1


def test_rate_limit_is_429_with_retry_after(client: TestClient) -> None:
    use(handle_deps([RateLimitedError("Error code: 429 - Rate limit reached", "7")]))
    response = client.post("/handle", json=BODY, headers=HEADERS)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "7"
    assert response.json()["failure"] == "rate_limited"


def test_rate_limit_without_retry_after_has_no_header(client: TestClient) -> None:
    use(handle_deps([RateLimitedError("Error code: 429", None)]))
    response = client.post("/handle", json=BODY, headers=HEADERS)

    assert response.status_code == 429
    assert "Retry-After" not in response.headers


def test_step_limit_is_200_with_status_failed(client: TestClient) -> None:
    deps = make_deps(classification(["aplikasi_error"]),
                     ScriptedLLM(repeat=reply(call("find_similar_cases", text="x"))))
    use(deps)
    response = client.post("/handle", json=BODY, headers=HEADERS)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "failed"
    assert data["error"] == STEP_LIMIT_ERROR
    assert data["output"] is None


def test_lifespan_skips_warmup_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import main

    monkeypatch.setenv("EMBED_WARMUP", "0")
    called: list[bool] = []
    monkeypatch.setattr(main.embed, "warm_up", lambda: called.append(True) or 0.0)

    with TestClient(app) as client:  # `with` menjalankan lifespan
        body = client.get("/health").json()

    assert called == []
    assert body == {"status": "ok", "embed_model_loaded": False}


def test_lifespan_warms_up_once_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import main

    monkeypatch.setenv("EMBED_WARMUP", "1")
    called: list[bool] = []
    monkeypatch.setattr(main.embed, "warm_up", lambda: called.append(True) or 0.0)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    assert called == [True]


def test_warmup_failure_does_not_stop_app(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import main

    def broken() -> float:
        raise OSError("model tidak ada di cache")

    monkeypatch.setenv("EMBED_WARMUP", "1")
    monkeypatch.setattr(main.embed, "warm_up", broken)

    with TestClient(app) as client:
        assert client.get("/health").json()["embed_model_loaded"] is False
