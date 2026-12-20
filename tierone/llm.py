"""Klien LLM tool-calling lewat endpoint yang kompatibel dengan OpenAI."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

from tierone.config import Settings

# tool_choice "auto", bukan "required". Pada perbandingan 6 run per setelan
# (gpt-oss-20b, Groq), "required" menghasilkan 3 error 400 di 2 run, "auto" nol.
# Balasan teks tanpa tool call ditangani loop agent: dibaca sebagai jawaban
# bila lolos skema, selain itu dibalas NUDGE_SUBMIT. Lihat README.
TOOL_CHOICE = "auto"

# Pesan error 400 Groq bila model membalas teks padahal tool_choice="required".
NO_TOOL_CALL_MARKER = "did not call a tool"

# Token format harmony gpt-oss yang bocor ke nama tool, misalnya Groq 400 "Tool call
# validation failed: attempted to call tool 'submit_answer<|channel|>commentary'".
# Terlihat di 2/70 percobaan eval, selalu tepat setelah submit_answer ditolak.
MALFORMED_TOOL_NAME_MARKER = "<|channel|>"


class NoToolCallError(RuntimeError):
    """Model tidak memanggil tool walau diwajibkan; loop agent mengirim NUDGE_SUBMIT."""


class MalformedToolNameError(RuntimeError):
    """Penyedia menolak tool call karena nama tool tercemar token harmony (HTTP 400).

    Loop agent mengulang panggilan LLM yang sama, lihat agent.MALFORMED_TOOL_RETRIES.
    """


class RateLimitedError(RuntimeError):
    """Penyedia LLM menolak karena rate limit (HTTP 429).

    retry_after berisi header Retry-After dari penyedia, bila dikirim.
    """

    def __init__(self, message: str, retry_after: str | None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def error_detail(exc: Any) -> str:
    """Pesan error API selengkapnya untuk kolom error agent_steps.

    Badan respons dari penyedia ditulis utuh, termasuk failed_generation milik
    Groq (teks yang dihasilkan model sebelum ditolak), supaya penyebabnya bisa
    diaudit. str(exc) bawaan SDK hanya memuat pesan singkat.
    """
    body = getattr(exc, "body", None)
    if body is None:
        return str(exc)
    status = getattr(exc, "status_code", "?")
    return f"Error code: {status} - {json.dumps(body, ensure_ascii=False)}"


@dataclass(frozen=True)
class ToolCall:
    """Satu permintaan tool dari LLM; arguments berupa string JSON mentah."""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class LLMReply:
    """Balasan satu panggilan LLM beserta pemakaian token dan latensinya."""

    content: str | None
    tool_calls: list[ToolCall]
    tokens_in: int
    tokens_out: int
    latency_ms: int


class OpenAICompatibleLLM:
    """Panggil chat completions dengan daftar tool; model boleh membalas teks."""

    def __init__(self, settings: Settings, max_retries: int = 2) -> None:
        """max_retries diteruskan ke SDK OpenAI (bawaannya 2). Eval memakai 0, supaya
        latensi tidak memuat tunggu ulang tersembunyi dan backoff dipegang harness."""
        from openai import OpenAI

        self.client = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url,
                             max_retries=max_retries)
        self.model = settings.llm_model

    def __call__(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        """Kirim percakapan dan daftar tool, kembalikan LLMReply."""
        from openai import BadRequestError, RateLimitError

        started = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                tool_choice=TOOL_CHOICE,
                temperature=0,
            )
        except BadRequestError as exc:
            detail = error_detail(exc)
            if NO_TOOL_CALL_MARKER in detail:
                raise NoToolCallError(detail) from exc
            if MALFORMED_TOOL_NAME_MARKER in detail:
                raise MalformedToolNameError(detail) from exc
            raise
        except RateLimitError as exc:
            retry_after = exc.response.headers.get("retry-after")
            raise RateLimitedError(error_detail(exc), retry_after) from exc
        message = response.choices[0].message
        calls = [
            ToolCall(c.id, c.function.name, c.function.arguments)
            for c in message.tool_calls or []
        ]
        usage = response.usage
        return LLMReply(
            content=message.content,
            tool_calls=calls,
            tokens_in=usage.prompt_tokens if usage else 0,
            tokens_out=usage.completion_tokens if usage else 0,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
