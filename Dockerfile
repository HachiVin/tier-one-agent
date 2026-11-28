# Tier One di dalam container. Alasan: Smart App Control di Windows memblokir
# DLL torch, jadi model embedding dijalankan di Linux. Kode tidak di-COPY;
# docker-compose.yml me-mount repo ke /app supaya perubahan langsung terbaca.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/hf-cache

WORKDIR /app

# torch versi CPU dipasang lebih dulu, supaya sentence-transformers tidak
# menarik torch berukuran penuh dengan pustaka CUDA.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install -r requirements.txt

EXPOSE 8100
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100", "--reload"]
