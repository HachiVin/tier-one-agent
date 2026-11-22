"""Klien LLM tool-calling lewat endpoint yang kompatibel dengan OpenAI."""

from __future__ import annotations

import time
from dataclasses import dataclass

from tierone.config import Settings

# Pesan error 400 Groq bila model membalas teks padahal tool_choice="required".
NO_TOOL_CALL_MARKER = "did not call a tool"


class NoToolCallError(RuntimeError):
    """Model tidak memanggil tool walau diwajibkan; loop agent mengirim NUDGE_SUBMIT."""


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
    """Panggil chat completions dengan tool wajib dipakai di setiap giliran."""

    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI

        self.client = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
        self.model = settings.llm_model

    def __call__(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        """Kirim percakapan dan daftar tool, kembalikan LLMReply."""
        from openai import BadRequestError

        started = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                tool_choice="required",
                temperature=0,
            )
        except BadRequestError as exc:
            if NO_TOOL_CALL_MARKER in str(exc):
                raise NoToolCallError(str(exc)) from exc
            raise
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
