"""Pengaturan bersama pytest: tes tidak pernah memuat model embedding."""

from __future__ import annotations

import os

# Diset sebelum app.main diimpor, supaya lifespan TestClient tidak memuat model
# walau .env berisi EMBED_WARMUP=1 (load_dotenv tidak menimpa env yang sudah ada).
os.environ["EMBED_WARMUP"] = "0"
