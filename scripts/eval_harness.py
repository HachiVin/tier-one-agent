"""Harness run agent untuk eval: jeda TPM, backoff 429, resume, dan catatan percobaan.

- PacedLLM membungkus klien LLM (max_retries=0). Sebelum tiap panggilan ia menunggu
  sampai token 60 detik terakhir cukup longgar untuk TPM. 429 per menit dibalas
  backoff dari harness lalu panggilan diulang; 429 harian (TPD/RPD) menghentikan run.
  Waktu tunggu dicatat terpisah dan tidak masuk latency_ms di agent_steps.
- Resume lewat complaints.external_id "eval:<id butir>:<percobaan>". Butir selesai
  bila salah satu percobaannya punya baris actions atau berakhir di batas langkah.
"""

from __future__ import annotations

import random
import re
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from tierone.agent import AgentDeps, run_agent
from tierone.llm import LLMReply, RateLimitedError

TPM_LIMIT = 8000
WINDOW_S = 60.0
DEFAULT_CALL_TOKENS = 3000
MAX_BACKOFFS = 4
MAX_ITEM_ATTEMPTS = 3
TRIAGE_BACKOFF_S = 10.0
ORDER_SEED = 20261128
EXTERNAL_PREFIX = "eval"
# Hasil akhir agent: tidak diulang. Kegagalan layanan luar diulang.
FINAL_FAILURES = {None, "step_limit"}
DAILY_PATTERN = re.compile(r"per day|\(TPD\)|\(RPD\)", re.I)


class DailyQuotaExhausted(RateLimitedError):
    """429 karena kuota harian (TPD/RPD) habis; run berhenti rapi, sisanya untuk besok."""


def is_daily_limit(exc: RateLimitedError) -> bool:
    return bool(DAILY_PATTERN.search(str(exc)))


def retry_seconds(retry_after: str | None, attempt: int) -> float:
    """Tunggu dari header Retry-After bila ada, selain itu eksponensial sampai 60 detik."""
    try:
        return max(1.0, float(retry_after)) if retry_after else min(60.0, 5.0 * 2 ** attempt)
    except ValueError:
        return min(60.0, 5.0 * 2 ** attempt)


@dataclass
class PacedLLM:
    """Pembungkus LLM: jeda TPM sebelum panggilan dan backoff 429 dari harness."""

    llm: Callable[[list[dict], list[dict]], LLMReply]
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    tpm: int = TPM_LIMIT
    window: deque = field(default_factory=deque)
    last_call_tokens: int = DEFAULT_CALL_TOKENS
    quota_exhausted: bool = False
    wait_s: float = 0.0
    events: list[dict] = field(default_factory=list)

    def start_item(self) -> None:
        """Nolkan catatan tunggu per butir."""
        self.wait_s, self.events = 0.0, []

    def pause(self, seconds: float, kind: str) -> None:
        self.sleep(seconds)
        self.wait_s += seconds
        self.events.append({"jenis": kind, "detik": round(seconds, 1)})

    def used_tokens(self) -> int:
        now = self.clock()
        while self.window and now - self.window[0][0] >= WINDOW_S:
            self.window.popleft()
        return sum(tokens for _, tokens in self.window)

    def wait_for_budget(self) -> None:
        """Tunggu sampai token 60 detik terakhir + perkiraan panggilan ini <= TPM."""
        while self.window and self.used_tokens() + self.last_call_tokens > self.tpm:
            self.pause(max(0.5, self.window[0][0] + WINDOW_S - self.clock()), "jeda_tpm")

    def __call__(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        self.wait_for_budget()
        for attempt in range(MAX_BACKOFFS + 1):
            try:
                reply = self.llm(messages, tools)
            except RateLimitedError as exc:
                if is_daily_limit(exc):
                    self.quota_exhausted = True
                    raise DailyQuotaExhausted(str(exc), exc.retry_after) from exc
                if attempt == MAX_BACKOFFS:
                    raise
                self.pause(retry_seconds(exc.retry_after, attempt), "backoff_429")
                continue
            self.last_call_tokens = max(reply.tokens_in + reply.tokens_out, 1)
            self.window.append((self.clock(), self.last_call_tokens))
            return reply
        raise AssertionError("tidak tercapai")


class EvalStore(Protocol):
    """AuditStore ditambah penanda butir eval; implementasinya PostgresEvalStore."""

    external_id: str | None

    def completed_items(self) -> set[str]: ...

    def attempt_count(self, item_id: str) -> int: ...


def run_order(items: list[dict], seed: int = ORDER_SEED) -> list[dict]:
    """Urutan acak ber-seed, supaya butir sejenis tidak berkumpul di satu hari kuota."""
    ordered = sorted(items, key=lambda i: i["id"])
    random.Random(seed).shuffle(ordered)
    return ordered


def attempt_record(item: dict, ext_id: str, result: Any, llm: PacedLLM, wall_s: float) -> dict:
    return {"id": item["id"], "external_id": ext_id, "complaint_id": result.complaint_id,
            "status": result.status, "failure": result.failure, "llm_steps": result.llm_steps,
            "wall_s": round(wall_s, 2), "tunggu_s": round(llm.wait_s, 1), "tunggu": llm.events}


def run_item(item: dict, deps: AgentDeps, store: EvalStore, llm: PacedLLM,
             log: Callable[[dict], None], clock: Callable[[], float],
             sleep: Callable[[float], None]) -> str:
    """Jalankan satu butir sampai hasil akhir, kuota habis, atau batas percobaan."""
    for _ in range(MAX_ITEM_ATTEMPTS):
        ext_id = f"{EXTERNAL_PREFIX}:{item['id']}:{store.attempt_count(item['id']) + 1}"
        store.external_id = ext_id
        llm.start_item()
        started = clock()
        result = run_agent(item["text"], deps)
        log(attempt_record(item, ext_id, result, llm, clock() - started))
        if llm.quota_exhausted:
            return "kuota_habis"
        if result.failure in FINAL_FAILURES:
            return "selesai"
        if result.failure in ("triage_unavailable", "triage_error"):
            sleep(TRIAGE_BACKOFF_S)
    return "gagal"


def run_all(items: list[dict], deps: AgentDeps, store: EvalStore, llm: PacedLLM,
            log: Callable[[dict], None], limit: int | None = None,
            clock: Callable[[], float] = time.monotonic,
            sleep: Callable[[float], None] = time.sleep) -> dict:
    """Jalankan butir yang belum selesai sesuai urutan ber-seed; berhenti rapi saat kuota habis."""
    done = store.completed_items()
    pending = [i for i in run_order(items) if i["id"] not in done]
    tally = {"sudah_selesai_sebelumnya": len(done & {i["id"] for i in items}),
             "selesai": 0, "gagal": 0, "kuota_habis": False}
    for item in pending[:limit]:
        outcome = run_item(item, deps, store, llm, log, clock, sleep)
        if outcome == "kuota_habis":
            tally["kuota_habis"] = True
            break
        tally[outcome] += 1
    tally["sisa"] = len(pending) - tally["selesai"]
    return tally
