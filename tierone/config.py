"""Membaca konfigurasi dari .env dan variabel lingkungan."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Dimensi 384, harus sama dengan vector(384) di sql/schema.sql.
DEFAULT_EMBED_MODEL = "intfloat/multilingual-e5-small"

# Ambang similarity pasal SOP untuk aturan eskalasi PRD 7.2. Dikalibrasi di set dev
# 248 ulasan di luar sampel uji (docs/eval/calibration_dev.json), diputuskan pengguna
# 2026-11-30. Ubah lewat SOP_SIMILARITY_THRESHOLD di .env.
DEFAULT_SOP_SIMILARITY_THRESHOLD = 0.80

# Nilai EMBED_WARMUP yang mematikan pemanasan model embedding saat app start.
FALSE_VALUES = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Settings:
    """Seluruh konfigurasi layanan. Kunci rahasia hanya datang dari .env."""

    database_url: str
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    triage_api_url: str
    embed_model: str
    sop_similarity_threshold: float
    # Kunci header X-API-Key untuk POST /handle. Kosong berarti semua permintaan ditolak.
    handle_api_key: str
    # Muat model embedding saat app start (lifespan FastAPI). Tes mematikannya.
    embed_warmup: bool


def load_settings() -> Settings:
    """Baca .env (bila ada) lalu kembalikan Settings; env yang sudah ada tidak ditimpa."""
    load_dotenv()
    return Settings(
        database_url=os.getenv("DATABASE_URL", ""),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1"),
        llm_model=os.getenv("LLM_MODEL", "openai/gpt-oss-20b"),
        triage_api_url=os.getenv("TRIAGE_API_URL", "http://localhost:8000"),
        embed_model=os.getenv("EMBED_MODEL", DEFAULT_EMBED_MODEL),
        sop_similarity_threshold=float(
            os.getenv("SOP_SIMILARITY_THRESHOLD", str(DEFAULT_SOP_SIMILARITY_THRESHOLD))
        ),
        handle_api_key=os.getenv("HANDLE_API_KEY", ""),
        embed_warmup=os.getenv("EMBED_WARMUP", "1").strip().lower() not in FALSE_VALUES,
    )
