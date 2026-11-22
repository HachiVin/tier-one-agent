"""Aplikasi FastAPI Tier One: endpoint /handle dan /health."""

from __future__ import annotations

from fastapi import FastAPI

app = FastAPI(title="Tier One")


@app.get("/health")
def health() -> dict[str, str]:
    """Pemeriksaan hidup layanan."""
    return {"status": "ok"}
