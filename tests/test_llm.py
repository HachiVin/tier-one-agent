"""Tes klien LLM tanpa memanggil penyedia sungguhan."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from openai import BadRequestError

from tierone.config import load_settings
from tierone.llm import MalformedToolNameError, NoToolCallError, OpenAICompatibleLLM

GROQ_BODY = {
    "error": {
        "message": "Tool choice is required, but model did not call a tool",
        "type": "invalid_request_error",
        "code": "tool_use_failed",
        "failed_generation": "Terima kasih, laporan Anda kami terima.",
    }
}


def raising_client(exc: Exception) -> SimpleNamespace:
    def create(**kwargs):
        raise exc

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def test_no_tool_call_error_keeps_full_body_with_failed_generation() -> None:
    response = httpx.Response(400, request=httpx.Request("POST", "http://llm.test"))
    # Format pesan bawaan SDK: hanya error.message, failed_generation terbuang.
    exc = BadRequestError(f"Error code: 400 - {GROQ_BODY['error']['message']}",
                          response=response, body=GROQ_BODY)
    llm = OpenAICompatibleLLM(load_settings())
    llm.client = raising_client(exc)

    with pytest.raises(NoToolCallError) as info:
        llm([], [])

    message = str(info.value)
    assert message.startswith("Error code: 400 - ")
    assert '"failed_generation": "Terima kasih, laporan Anda kami terima."' in message
    assert '"code": "tool_use_failed"' in message


def test_default_tool_choice_is_auto() -> None:
    seen: dict = {}

    def create(**kwargs):
        seen.update(kwargs)
        raise RuntimeError("berhenti setelah kwargs terekam")

    llm = OpenAICompatibleLLM(load_settings())
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with pytest.raises(RuntimeError):
        llm([], [])

    assert seen["tool_choice"] == "auto"


def test_rate_limit_becomes_rate_limited_error_with_retry_after() -> None:
    from openai import RateLimitError

    from tierone.llm import RateLimitedError

    response = httpx.Response(429, headers={"retry-after": "12"},
                              request=httpx.Request("POST", "http://llm.test"))
    exc = RateLimitError("Error code: 429 - Rate limit reached", response=response,
                         body={"message": "Rate limit reached", "code": "rate_limit_exceeded"})
    llm = OpenAICompatibleLLM(load_settings())
    llm.client = raising_client(exc)

    with pytest.raises(RateLimitedError) as info:
        llm([], [])

    assert info.value.retry_after == "12"
    assert "rate_limit_exceeded" in str(info.value)


def test_max_retries_is_passed_to_sdk_client() -> None:
    assert OpenAICompatibleLLM(load_settings()).client.max_retries == 2
    assert OpenAICompatibleLLM(load_settings(), max_retries=0).client.max_retries == 0


HARMONY_BODY = {
    "error": {
        "message": "Tool call validation failed: attempted to call tool "
                   "'submit_answer<|channel|>commentary'",
        "type": "invalid_request_error",
        "code": "tool_use_failed",
    }
}


def bad_request(body: dict) -> BadRequestError:
    response = httpx.Response(400, request=httpx.Request("POST", "http://llm.test"))
    return BadRequestError(f"Error code: 400 - {body['error']['message']}",
                           response=response, body=body)


def test_harmony_tool_name_becomes_malformed_tool_name_error() -> None:
    llm = OpenAICompatibleLLM(load_settings())
    llm.client = raising_client(bad_request(HARMONY_BODY))

    with pytest.raises(MalformedToolNameError) as info:
        llm([], [])

    assert "submit_answer<|channel|>commentary" in str(info.value)


def test_other_bad_request_is_not_converted() -> None:
    body = {"error": {"message": "context length exceeded", "type": "invalid_request_error"}}
    llm = OpenAICompatibleLLM(load_settings())
    llm.client = raising_client(bad_request(body))

    with pytest.raises(BadRequestError):
        llm([], [])
