# Progress Tier One

Catatan untuk sesi berikutnya. Ditulis 2026-11-22, setelah commit `51f921c`.

## Status per hari (rencana PRD)

| Hari | Target | Status |
| --- | --- | --- |
| 1 | Tools, PRD, kerangka repo, dokumen SOP, skema database | Selesai |
| 2 | Ingest SOP ke pgvector, `search_sop` jalan dan teruji | Selesai. 30 pasal, 4 bertanda `internal_only`, model `intfloat/multilingual-e5-small` |
| 3 | Loop agent, tiga tool, keluaran terstruktur | Selesai, dengan masalah terbuka di bawah. Diuji manual dengan 6 keluhan, belum dengan set uji |
| 4 | Jejak audit, n8n webhook, pengiriman ke Telegram | Sebagian. `agent_steps` sudah mencatat tiap tool dan panggilan LLM beserta token dan latensi. `/handle` di `app/main.py` belum ada (baru `/health`), n8n dan Telegram belum |
| 5 | Eval harness, jalankan, catat angkanya | Belum. `scripts/run_eval.py` dan `data/eval/` masih kosong. Ambang 0,84 belum dikalibrasi |
| 6 | README, rekaman demo, rapikan | Belum. README baru berisi satu baris keputusan desain |
| 7 | Cadangan | — |

Di luar rencana harian, `tierone/guard.py` (pemeriksa larangan PRD 7.3) masih
kosong. `actions.guard_flags` selalu `{}`.

## Commit hari ini

| Commit | Isi |
| --- | --- |
| `b9c8ccf` init | Kerangka repo |
| `08a7a78` schema | Skema database awal |
| `4735190` ingest sop | `db.py`, `embed.py`, `scripts/ingest_sop.py`, `search_sop`, dan `ruff.toml` repo |
| `371f38a` mark internal sop | Kolom `internal_only`, empat pasal batas waktu dikecualikan dari pencarian, `scripts/compare_embed.py` |
| `4fa5f21` switch to e5 | Pindah ke e5-small dengan prefix `query:`/`passage:`, README keputusan desain |
| `04a33ac` three tools | `classify_complaint` (HTTP ke Triage), filter `complaint_type` di `search_sop`, `find_similar_cases` |
| `f4fe8a3` agent loop | Loop LangGraph, `MAX_STEPS = 6`, `prompts.py`, `llm.py`, `check_answer`, pencatatan ke `agent_steps` |
| `c392dfe` fix routing | `escalate_to` menjadi `route_to`, SOP-00.2 Kritis disamakan dengan panduan anotasi, aturan PRD 7.2 di kode, panduan balasan SOP-0X.5/.6 |
| `51f921c` nudge and definitions | Error 400 Groq dibalas nudge, Definisi SOP-0X.1 di jalur kritis, tes NULL `complaint_type` |

## Masalah terbuka

1. **Groq error 400 "Tool choice is required, but model did not call a tool".**
   Muncul di tiga run terakhir jalur dua kandidat, selalu tepat setelah
   pencarian kedua. Nudge memulihkannya, tapi keluhan "akun terkunci setelah
   salah PIN" memakai 5 dari 6 langkah. Satu error lagi akan berujung `failed`.
2. **Draf keluhan "akun terkunci setelah salah PIN" (complaint id 21)
   menyimpang dari SOP-02.5 dan 02.6.**
   - Tidak memuat penjelasan "pemblokiran dapat terjadi sebagai langkah perlindungan".
   - Mengulang penyebab yang disebut nasabah, padahal SOP-02.6 melarang
     memastikan penyebab sebelum verifikasi.
   - Ditutup dengan "Kami akan segera memproses verifikasi", yang bisa dianggap
     janji waktu (PRD 7.3) dan mengisyaratkan pembukaan blokir (SOP-00.1).

   `check_answer` tidak memeriksa isi draf.
3. **Latensi di atas target p95 (15 detik).** Keluhan force close 34,8 detik,
   keluhan akun terkunci 54,3 detik. Hampir semuanya waktu tunggu Groq, dengan
   satu panggilan sampai 27 detik.
4. **Run uji complaint id 14 sampai 21 masih ada di database**, beserta
   `actions` dan `agent_steps`-nya. Yang ber-`actions` masuk `v_past_cases`.
   Hapus sebelum eval:
   `DELETE FROM complaints WHERE id BETWEEN 14 AND 21;` (cascade ke `actions` dan `agent_steps`).
5. **`find_similar_cases` belum pernah terpanggil** di run sungguhan. Instruksi
   memintanya saat `needs_review` bernilai true, tapi semua keluhan uji yang
   `needs_review: true` jatuh ke jalur kritis atau di luar cakupan.

## Runner uji manual

Lokasi: `C:\Users\ACER\AppData\Local\Temp\claude\715b0f37d18ed012\6dc75b94-0c45-45d0-a718-ee79f1b95a6a\scratchpad\run_one.py`

Scratchpad bisa terhapus saat restart atau pembersihan. Kalau hilang, buat ulang
di scratchpad sesi baru, bukan di repo. Isinya:

```python
"""Jalankan run_agent atas satu keluhan dan cetak AgentResult sebagai JSON."""
import sys
sys.path.insert(0, r"C:\Users\ACER\Documents\tier-one-agent")
from tierone.agent import run_agent

result = run_agent(sys.argv[1])
print("RESULT_JSON " + result.model_dump_json())
```

Cara menjalankan, dari root repo, satu keluhan per perintah:

```bash
.venv/Scripts/python "<path run_one.py>" "teks keluhan"
```

Prasyarat:
- `docker compose up -d` (Postgres di 5432)
- Complaint Triage hidup di `http://localhost:8000`
- `.env` berisi `LLM_API_KEY` dan `EMBED_MODEL=intfloat/multilingual-e5-small`

Setiap run menulis ke `complaints`, `agent_steps`, dan `actions`. Rincian per
langkah dibaca dari `agent_steps WHERE complaint_id = <id>`.

## Catatan

- File baru yang belum tercantum di bagian Struktur CLAUDE.md: `tierone/prompts.py`,
  `tierone/llm.py`, `scripts/compare_embed.py`, `docs/progress.md`.
- `tests/test_db_sop_chunks.py` memerlukan database; tes ini dilewati bila database tidak tersedia.
