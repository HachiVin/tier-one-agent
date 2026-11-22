# Tier One

Agent penanganan lini pertama keluhan nasabah. Spesifikasi lengkap ada di `PRD.md`.

## Keputusan desain

- Model embedding `intfloat/multilingual-e5-small` dipilih dari pengukuran 10 query berlabel: e5-small menempatkan pasal yang benar di posisi 1 pada 7/10 query, melawan 3/10 untuk `paraphrase-multilingual-MiniLM-L12-v2`. Skripnya di `scripts/compare_embed.py`.
