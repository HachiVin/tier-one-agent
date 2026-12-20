# Progress Tier One

Catatan untuk sesi berikutnya. Diperbarui 2026-12-20, setelah run agent selesai (commit terakhir `9ee55fb` "readme").

## Status per hari (rencana PRD)

| Hari | Target | Status |
| --- | --- | --- |
| 1 | Tools, PRD, kerangka repo, dokumen SOP, skema database | Selesai |
| 2 | Ingest SOP ke pgvector, `search_sop` jalan dan teruji | Selesai. 30 pasal, 4 bertanda `internal_only`, model `intfloat/multilingual-e5-small` |
| 3 | Loop agent, tiga tool, keluaran terstruktur | Selesai. Diuji manual, belum dengan set uji |
| 4 | Jejak audit, n8n webhook, pengiriman ke Telegram | Selesai. `agent_steps` mencatat tiap tool dan panggilan LLM beserta token dan latensi. Guard PRD 7.3 mengisi `actions.guard_flags`. `POST /handle` teruji dari container dan Windows. Workflow n8n "Tier One - Keluhan Masuk" (form → `/handle` → Switch → Telegram) teruji untuk jalur Draf, Eskalasi, dan Layanan tidak tersedia. **Jalur Gagal belum diuji dengan kegagalan sungguhan** (lihat masalah terbuka #6) |
| 5 | Eval harness, jalankan, catat angkanya | Selesai. Eval offline pada ambang 0,80, dikalibrasi di set dev 248 ulasan. Run agent 65/65 selesai 2026-12-20: sesi pertama 41 butir (2026-11-30, berhenti karena kuota harian Groq), sesi kedua 24 butir, 0 gagal, kuota tidak habis. Hasil di `docs/eval/report.md` (lihat Hasil eval di bawah) |
| 6 | README, rekaman demo, rapikan | Sebagian. README dalam bahasa Inggris memuat hasil eval final (offline + agent) dan tabel target PRD vs hasil. Rekaman demo belum |
| 7 | Cadangan | — |

Langkah berikutnya:

1. Rekaman demo satu menit (PRD 10).
2. Sisa masalah terbuka: #6 jalur Gagal n8n belum diuji dengan kegagalan sungguhan.

## Hasil eval (2026-12-20)

Sumber: `docs/eval/report.md` dan `docs/eval/report.json`.

- **Kode sama untuk seluruh 65 butir.** Sesi pertama berjalan pada `32cfdb9`,
  sesi kedua pada `9ee55fb` (`docs/eval/agent_sessions.jsonl`). Commit di antara
  keduanya (`085a777`, `2c39b6a`, `1563bb1`, `9ee55fb`) hanya mengubah
  `README.md` dan `docs/progress.md`, jadi 24 butir terakhir dijalankan dengan
  kode yang sama dengan 41 butir sebelumnya.
- Eskalasi 150, offline + agent (angka resmi): akurasi 124/150 (82,7%), di bawah
  target 85%; dalam cakupan 85/102 (83,3%); tertangani otomatis 76/150 (50,7%);
  over-eskalasi 17/150 (11,3%); kritis lolos 0/27.
- Agent: kategori ulasan 12/13, negasi 15/15; Tim Fraud 3/4 (yang meleset
  `ush_brimo-86ecef9d29de1df3`, luar cakupan menurut Triage, diteruskan ke
  petugas oleh kode tanpa LLM); pelanggaran 7.3 draf pertama 0/28, draf akhir
  0/24; biaya median USD 0,0004 per keluhan, total USD 0,048; token median 2605;
  latensi p95 14,18 detik, **tidak termasuk** tunggu rate limit (median 50,7
  detik per keluhan); `find_similar_cases` 8/63; offline vs agent 59/60.
- **Keandalan: 70 percobaan untuk 65 butir** (65 final + 5 gagal, 17.695 token
  pada percobaan gagal). Kelima percobaan gagal semuanya dari sesi 2026-11-30;
  sesi 2026-12-20 menjalankan 24 butir tanpa gagal. Semua butir yang gagal
  diulang dan selesai. Rincian dari query `agent_steps` untuk percobaan eval
  tanpa baris `actions` (tidak dirinci di `report.md`):
  - 2/70 `BadRequestError` 400 "Tool call validation failed: attempted to call
    tool 'submit_answer<|channel|>commentary'" (`neg-16`,
    `ush_brimo-dfd52c8cc15d459c`). Lihat masalah terbuka #10.
  - 2/70 `APITimeoutError` Groq (`ush_brimo-95d84a02f02cc079`,
    `ush_brimo-121ddf89cd97d147`).
  - 1/70 `DailyQuotaExhausted` 429 (`ush_brimo-9a9e5e24c1fdef19`), penyebab sesi
    2026-11-30 berhenti di 41 butir.
- Meleset dari PRD 4: akurasi eskalasi, Tim Fraud, rujukan SOP (20/29). Klaim
  mengarang tidak diukur.

### Metadata run agent

Dari `docs/eval/agent_sessions.jsonl`, sesi kedua (yang menyelesaikan run):

| Info | Nilai |
| --- | --- |
| waktu | 2026-12-20T15:50:40+00:00 |
| kode_commit | `9ee55fb88a9183d64948627dae672eac1c3e1486` |
| kode_dirty | `null` (tercatat apa adanya) |
| llm_model | `openai/gpt-oss-20b` |
| triage_model_version | `multitask:indobert-mt` |
| triage_revisi | `HachiVin/complaint-triage-indobert@8200e623d983f1e0942d819f2669cf7cb2b75054` |
| ambang | 0.8 |
| max_steps | 6 |

Sesi pertama: 2026-11-30T01:21:25+00:00, commit `32cfdb9`, nilai lain sama.

**Header `report.md` berasal dari eval offline, bukan dari run agent.** Header
itu menunjukkan waktu 2026-11-30T00:56:02+00:00 dan commit `877d00a`, yaitu
eval offline resmi pada ambang 0,80. Metadata run agent hanya ada di
`agent_sessions.jsonl`.

## Prasyarat eval

- **Complaint Triage sekarang berjalan dengan IndoBERT di Docker** (sejak
  2026-11-28). Triage baseline di Windows dihentikan. `/health` menunjukkan
  `model_version: multitask:indobert-mt`. Catat `model_version` dan revisi di
  bawah bersama setiap hasil eval.
- **Revisi model terkunci:** `HachiVin/complaint-triage-indobert@8200e623d983f1e0942d819f2669cf7cb2b75054`.
- **Kritis tetap muncul untuk keluhan tanpa dana terdampak.** Dengan IndoBERT:

  | Keluhan | Urgensi | Keyakinan | Menurut SOP-00.2 |
  | --- | --- | --- | --- |
  | transfer ditolak padahal saldo tidak terpotong, nominal 2 juta | kritis | 0,9999 | bukan kritis: tidak ada dana terdampak |
  | saldo < 100 ribu & tidak bisa transfer ke bank lain | kritis | 0,9821 | bukan kritis: tidak ada dana terdampak |
  | transfer belum masuk, kemarin CS bilang 3 hari | kritis | 0,9017 | bisa dibaca kritis: "dana tertahan" |

  Mengganti model tidak menghilangkan pola ini. Sudah diputuskan: kesalahan
  model, diterima sebagai keterbatasan (lihat #9 di bagian Ditutup).
- **Irisan eval terpisah: keluhan di luar gaya ulasan.** Sudah dibuat: 20 butir
  rancangan di `data/eval/negation_draft.jsonl` (irisan negasi); hasil offline 9/20
  di `docs/eval/report.md`. Berisi keluhan yang ditulis seperti tiket layanan, bukan ulasan Play
  Store, termasuk keluhan a dan b di atas. Labelnya ditentukan dari SOP-00.2,
  bukan dari Triage. Hasilnya dilaporkan terpisah dari 150 keluhan uji utama,
  supaya over-eskalasi pada gaya bahasa yang tidak ada di data latih Triage
  terlihat dan tidak tercampur dengan angka utama.
- Database: `sop_chunks` 30 pasal; `complaints` berisi 200 riwayat (`source='riwayat'`,
  dibaca `v_past_cases`) dan run eval (`source='eval'`, `external_id` `eval:<butir>:<n>`).
- Rate limit Groq 8.000 TPM: sudah ditangani harness eval (masalah terbuka #4).

## Complaint Triage di Docker

Smart App Control juga memblokir torch untuk Triage di Windows, jadi Triage
dijalankan sebagai container terpisah, di luar `docker-compose.yml` Tier One.
Tidak ada file yang diubah di repo complaint-triage-system: image dibangun dari
Dockerfile-nya apa adanya, dengan build arg yang sudah tersedia.

```powershell
docker build -t complaint-triage:indobert --build-arg WITH_TORCH=1 C:\Users\ACER\Documents\complaint-triage-system

# Sekali saja: volume cache HF harus milik appuser (uid 10001), karena path-nya
# tidak ada di image dan Docker membuatnya sebagai root.
docker run --rm --user 0 --entrypoint sh -v triage_hf_cache:/cache complaint-triage:indobert -c "chown -R 10001 /cache"

docker run -d --name complaint-triage -p 8000:8000 --memory 2g `
  -e MODEL_DIR=hf://HachiVin/complaint-triage-indobert@8200e623d983f1e0942d819f2669cf7cb2b75054 `
  -e HF_HUB_OFFLINE=1 `
  -v triage_hf_cache:/home/appuser/.cache/huggingface `
  --restart unless-stopped complaint-triage:indobert
```

- Image `complaint-triage:indobert` berukuran 4,18 GB (torch `2.14.1+cpu`,
  transformers `5.20.2`). `models/indobert-mt` lokal ikut tersalin karena
  Dockerfile menyalin seluruh `models/`, tapi tidak dipakai; model diambil dari
  Hub sesuai README dan `modal_app.py`.
- Model 476 MB ada di volume `triage_hf_cache`. `HF_HUB_OFFLINE=1`, seperti di
  `modal_app.py`, membuat container memakai salinan cache tanpa menghubungi Hub.
- Tier One tidak berubah: `TRIAGE_API_URL` tetap `http://host.docker.internal:8000`.
- Saat image dibangun, repo Triage punya perubahan yang belum di-commit (README,
  `docs/results.*`, `models/baseline/*`). Perubahan itu ikut masuk image tapi
  tidak memengaruhi model multitask.
- Latensi classify dari container app Tier One, 10 keluhan setelah satu panggilan
  pemanasan: rata-rata 196 ms, median 110 ms, minimum 73 ms, maksimum 815 ms.
  README Triage menyebut sekitar 111 ms per ulasan di CPU. Jauh di bawah timeout
  Tier One (10 detik).
- Keluhan "akun terkunci setelah salah PIN" sekarang mendapat aspek
  `keamanan_privasi` (baseline: `kualitas_sistem`), jadi kandidatnya hanya
  `akun_terkunci`. Masih dalam cakupan.

## n8n

Workflow "Tier One - Keluhan Masuk" diekspor lewat n8n CLI ke
`n8n/workflows/tier-one-keluhan.json`. Urutan node, empat jalur, dan cara impor
ada di README bagian Alur n8n. Di file repo, Chat ID Telegram diganti
`ISI_CHAT_ID_TELEGRAM`, dan field `shared` (berisi nama dan email pemilik
project n8n) dihapus. Workflow di n8n sendiri tidak diubah. Ekspor tidak memuat
token; credential hanya dirujuk lewat nama dan id.

Data n8n (SQLite, file `config` berisi kunci enkripsi credential) ada di volume
`tier-one-agent_n8n_data`. Service n8n sekarang memakai `GENERIC_TIMEZONE` dan
`TZ` `Asia/Jakarta`. Container sudah dibuat ulang, dan setelahnya workflow serta
kedua credential (Telegram account, Header Auth account) masih ada dan masih bisa
didekripsi. Image dipin ke `n8nio/n8n:2.48.7`, versi yang dipakai saat workflow
diekspor; image yang berjalan sama persis dengan tag itu (id image identik).

Setelah ekspor pertama, di n8n dilakukan tiga perubahan, lalu diekspor ulang:
deskripsi form tanpa "segera", escape HTML (`&`, `<`, `>`) pada teks bebas di
keempat node Telegram, dan node error HTTP diganti nama menjadi "Telegram Layanan
Error". Catatan kecil: node itu memakai `$json.error.message.replaceAll(...)`
tanpa `String(...)`, berbeda dengan node Telegram Gagal; bila `error.message`
kosong, ekspresinya ikut error.

## POST /handle

Badan `{"text": "..."}`, 1–3000 karakter (sama dengan Complaint Triage); di luar
itu 422. Header `X-API-Key` wajib sama dengan `HANDLE_API_KEY` di `.env`; tanpa
kunci, kunci salah, atau `HANDLE_API_KEY` kosong di server: 401. Kunci sudah
dibangkitkan acak di `.env` lokal; `.env.example` berisi nilai kosong.

| Hasil | HTTP | Badan |
| --- | --- | --- |
| `done` | 200 | `complaint_id`, `status`, `output` (AgentOutput + `guard_flags`), `llm_steps`, `tool_sequence` |
| `failed` karena batas langkah | 200 | sama, `status: "failed"`, `output: null`, `error: "batas langkah tercapai"` |
| Complaint Triage tidak bisa dihubungi (koneksi, timeout) | 503 | `detail`, `failure: "triage_unavailable"`, `complaint_id` |
| Complaint Triage membalas HTTP error atau respons tak sesuai skema | 502 | `failure: "triage_error"` |
| Groq rate limit | 429 | `failure: "rate_limited"`, header `Retry-After` bila Groq mengirimnya |
| Kegagalan lain (database, LLM error lain) | 500 | `failure: "error"` |

Jenis kegagalan ditentukan `classify_failure` di `agent.py` dari penyebab asli
`StepError` (`TriageUnavailableError`, `TriageError`, `RateLimitedError` dari
`llm.py`), lalu dipetakan ke HTTP di `app/main.py`. Catatan: OpenAI SDK sudah
mencoba ulang 429 dua kali sendiri sebelum `RateLimitedError` muncul.

Uji sungguhan 2026-11-28: keluhan akun terkunci 200 dalam 27 detik (3 langkah,
`guard_flags` kosong), keluhan aplikasi error dari Windows lewat
`Invoke-RestMethod` 200 (3 langkah), kunci salah 401. Kedua run sudah dihapus.
503 dan 429 hanya diuji lewat TestClient.

Panggilan dari Windows (PowerShell 5.1):

```powershell
$key = (Select-String -Path .env -Pattern '^HANDLE_API_KEY=(.+)$').Matches[0].Groups[1].Value
$body = @{ text = "aplikasi error terus setiap buka menu transfer" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8100/handle -Method Post -TimeoutSec 300 `
  -Headers @{ "X-API-Key" = $key } -ContentType "application/json; charset=utf-8" `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) | ConvertTo-Json -Depth 5
```

## Lingkungan: Tier One berjalan di Docker

Smart App Control di Windows (mode enforce) memblokir `torch_python.dll` sejak
2026-11-28, jadi model embedding tidak bisa dimuat dari `.venv` Windows. Smart
App Control sengaja tidak dimatikan. Jalan keluarnya service `app` di
`docker-compose.yml`:

- Image `python:3.12-slim` dengan torch CPU (`2.15.0+cpu`), ukuran 2,17 GB
- Repo di-mount ke `/app`; build ulang hanya bila `requirements.txt` berubah
- `DATABASE_URL` ditimpa ke host `pg`, `TRIAGE_API_URL` ke
  `http://host.docker.internal:8000`; Complaint Triage tetap berjalan di Windows
  (mendengarkan di 127.0.0.1, tetap terjangkau lewat Docker Desktop)
- Cache model Hugging Face di volume `hf_cache`, port 8100 terbuka
- Sudah terverifikasi: torch termuat, Postgres, Triage, dan `/health` terjangkau
  dari container

Semua yang memuat model (ingest, `run_cases.py`, eval) dijalankan dengan
`docker compose exec app ...`. pytest dan ruff tetap dari Windows. Perintah
lengkapnya di CLAUDE.md bagian Perintah.

## Commit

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
| `c728269` guard | `check_draft` berbasis regex untuk tiga larangan PRD 7.3, digabung ke `check_answer`, semua pelanggaran selama run ke `actions.guard_flags` |
| `fac19a1` docker app | Dockerfile, service `app`, `scripts/run_cases.py`, CLAUDE.md bagian Perintah |
| `ee55ee3` log failed generation | Kolom `error` memuat badan error penyedia utuh, termasuk `failed_generation` Groq |
| `79874ba` tool choice auto | `tool_choice="auto"`, jawaban dari teks divalidasi Pydantic dan ditandai `source: "text"`, larangan janji waktu di prompt dipertegas |
| `486aaf9` handle endpoint | `POST /handle` dengan `X-API-Key`, `failure` di `AgentResult`, `TriageUnavailableError`, `RateLimitedError` |
| `6b3aa32` n8n workflow | Ekspor workflow n8n, zona waktu n8n Asia/Jakarta, README bagian Alur n8n |
| `f3f10ce` n8n fixes | Ekspor ulang workflow (form tanpa "segera", escape HTML Telegram, node "Telegram Layanan Error"), pin `n8nio/n8n:2.48.7` |
| `aea41b1` triage docker | Catatan Triage IndoBERT di Docker (revisi terkunci), SOP-00.2 dilengkapi dari panduan anotasi, ingest ulang, keputusan masalah #9 |
| `9376dc2` eval snapshot | `reviews_398.jsonl`, `sample_150.jsonl`, `scripts/eval_data.py` |
| `767f21c` eval lf | `.gitattributes` |
| `bf6a220` eval triage paths | `triage_150.jsonl`, `agent_40.jsonl` |
| `dba4725` fraud routing sop | SOP-00 penerusan ke Tim Fraud |
| `1a237da` eval drafts | Rancangan irisan negasi dan 30 pertanyaan SOP |
| `9804a1c` label files | `LABELING.md`, `agent_labels_draft.jsonl`, `scripts/check_labels.py` |
| `96d4d85` label studio | Konfigurasi Label Studio, `scripts/labelstudio_eval.py`; export tidak di-commit |
| `16ff9cc` fill labels | Label agent, negasi, dan pertanyaan SOP terisi |
| `52f8270` eval set c | Set agent opsi C, `agent_labels_c_draft.jsonl`, `triage_negasi.jsonl` |
| `1335235` fill labels c | Label set C terisi |
| `52df865` history | `scripts/build_history.py` (200 riwayat), `v_past_cases` hanya `source = 'riwayat'` |
| `6025836` run eval | `scripts/run_eval.py` dan modul eval (offline, harness, metrik, laporan), `max_retries` di `llm.py` |
| `dc168b4` offline eval | Eval offline pertama (ambang 0,84) |
| `877d00a` calibrate threshold | `run_eval.py calibrate` di set dev, `calibration_dev.json`, `.env.example` 0,80 |
| `3ea1368` offline eval 080 | Eval offline resmi pada 0,80; hasil 0,84 disimpan sebagai `*_084` |
| `32cfdb9` agent set 080 | Tiga butir tergantung pada 0,80 ke set agent (65 butir), bawaan `config.py` 0,80, `scripts/eval_status.sql` |
| `085a777` readme | README untuk recruiter, bahasa Inggris |
| `2c39b6a` fix progress | Nilai bawaan `config.py` di catatan keputusan 2026-11-30 |
| `1563bb1` fix progress | `docs/progress.md` |
| `9ee55fb` readme | `README.md` |

## Format guard_flags

`actions.guard_flags` (TEXT[]) berisi satu entri per pelanggaran dalam bentuk
`"<draf ke>:<aturan>:<potongan>"`, misalnya `1:janji_waktu:Kami akan segera`.
Semua draf selama run ikut dicatat, termasuk yang kemudian diperbaiki. "Draf
pertama melanggar" = ada entri berawalan `1:`. Run yang berakhir `failed` tidak
punya baris `actions`; pelanggarannya hanya ada di kolom `error` baris
`submit_answer` yang ditolak di `agent_steps`.

Pola guard sengaja condong menandai (disetujui): "besok" dan "lusa" selalu
ditandai, "OTP berlaku 5 menit" juga ditandai sebagai `janji_waktu`.

## Masalah terbuka

2. **Draf akun terkunci masih mengulang penyebab yang disebut nasabah** ("terkunci
   setelah salah PIN"), padahal SOP-02.6 melarang memastikan penyebab sebelum
   verifikasi. Terlihat lagi di run 2026-11-28. Ini penyimpangan makna, bukan
   wilayah guard (PRD 8); diukur lewat eval "balasan tanpa klaim mengarang".
3. **Latensi nyata di free tier jauh di atas target p95 (15 detik).** Diperbarui
   2026-12-20 dari eval: p95 tanpa waktu tunggu 14,18 detik (n=65), memenuhi
   target < 15 detik. Tapi waktu tunggu rate limit free tier (median 50,7 detik,
   maks 176,4 detik per keluhan) tidak termasuk dalam angka itu, jadi waktu
   nyata per keluhan di free tier jauh di atas target. Tetap terbuka sebagai
   keterbatasan free tier Groq (PRD 8).
4. **Rate limit Groq free tier: 8.000 tokens per minute**, baik untuk
   gpt-oss-20b maupun gpt-oss-120b. Satu langkah LLM meminta sekitar 3.000–4.000
   token, jadi dua run berturut-turut sudah bisa kena 429. Untuk eval sudah
   ditangani `scripts/eval_harness.py`: `PacedLLM` menjeda ke 8.000 TPM dan
   menunggu `Retry-After` pada 429 per menit; 429 kuota harian (200K token per
   hari) menghentikan run dengan bersih, dan run berikutnya melanjutkan butir
   yang belum selesai. `POST /handle` tetap tanpa jeda.
6. **Jalur Gagal di n8n belum diuji dengan kegagalan sungguhan.** Jalur ini hanya
   terpicu oleh HTTP 200 dengan `status: "failed"`, yaitu batas langkah tercapai.
   Sejak `tool_choice="auto"` belum ada run yang mencapai batas langkah. Kegagalan
   layanan (401, 429, 502, 503, 500) masuk jalur Layanan tidak tersedia, bukan Gagal.
10. **Groq error 400: nama tool tercemar token harmony gpt-oss.** Pesan:
    "Tool call validation failed: attempted to call tool
    'submit_answer<|channel|>commentary'". Terjadi di 2/70 percobaan eval
    (`neg-16`, `ush_brimo-dfd52c8cc15d459c`, keduanya sesi 2026-11-30), selalu
    tepat setelah `submit_answer` ditolak `check_answer` (alasan `[referensi]`
    dan `[panduan balasan]`). Polanya sama dengan #1 lama: muncul di langkah
    setelah penolakan. Kedua butir selesai saat diulang.
    **Mitigasi diterapkan 2026-12-20, belum diverifikasi dengan run sungguhan.**
    Tetap terbuka sampai retry terbukti menangani error 400 sungguhan.
    `llm.py` mengubah BadRequestError 400 yang pesannya memuat `<|channel|>`
    menjadi `MalformedToolNameError`; `AgentRun.request_llm` di `agent.py`
    mengulang panggilan LLM yang sama (percakapan dan tool identik) maksimal
    `MALFORMED_TOOL_RETRIES = 2` kali, tanpa menambah langkah agent. Setiap
    percobaan gagal dicatat ke `agent_steps` (tool NULL, `tool_input`
    `{"llm_step": n, "attempt": k}`, error `MalformedToolNameError: ...`). Bila
    ketiga percobaan gagal, run berstatus `failed` dengan `failure: "error"`,
    sama seperti sebelumnya. Error 400 lain dan error lain tidak diulang.
    Catatan untuk eval: `scripts/run_eval.py` menghitung `llm_steps` dari baris
    `agent_steps` ber-tool NULL, jadi baris percobaan ulang ikut terhitung di
    sana, padahal `AgentResult.llm_steps` tidak menghitungnya. Belum diubah.
    Alternatif yang tidak diambil: nudge, atau model lain di Groq.
### Keterbatasan yang dicatat, belum diperbaiki (2026-11-28)

7. **Rujukan SOP 20/29 (69%), di bawah target 80%** (`docs/eval/report.md`,
   search_sop top-1). Polanya: pasal bertetangga tertukar (.1/.2, .2/.3), dan
   pertanyaan tentang ketentuan umum SOP-00 kalah dari pasal kategori.
8. **7 keluhan di sampel 150 menurut Triage di luar cakupan, padahal menurut
   aspek dataset dalam cakupan.** Agent mengeskalasinya ke petugas tanpa LLM.
9. **Riwayat kasus tidak pernah memakai Tim Fraud.** Unit riwayat diturunkan
   dari aspek dataset, bukan dari isi ulasan (`scripts/build_history.py`).

### Ditutup

- ~~11. Cold start `POST /handle` pertama~~. Ditutup 2026-12-20. Sebelumnya
  permintaan pertama setelah container `app` menyala butuh sekitar 210 detik
  (3,5 menit), karena model embedding baru dimuat saat dibutuhkan (`lru_cache`
  di `tierone/embed.py`) dan muncul peringatan "unauthenticated requests to the
  HF Hub"; permintaan berikutnya sekitar 1 menit.
  - Perbaikan: model dimuat sekali saat app start lewat lifespan FastAPI
    (`app/main.py`), lamanya ditulis ke log uvicorn; kegagalan pemanasan dicatat
    dan app tetap jalan. `EMBED_WARMUP` (bawaan `1`) mematikannya bila
    `0`/`false`/`no`/`off`; `tests/conftest.py` menyetelnya `0`, jadi pytest dan
    TestClient tidak memuat model. `HF_HUB_OFFLINE=1` di environment service
    `app` (`docker-compose.yml`); cara mematikannya untuk unduh ulang ada di
    CLAUDE.md. `/health` menambah `embed_model_loaded`.
  - Bukti, diukur di container setelah `docker compose up -d app` (2026-12-20):
    log "Model embedding termuat dalam 21.4 detik" saat app start, mode offline
    aktif (memakai cached commit hash, tidak menghubungi HF Hub); `/health`
    `embed_model_loaded: true`; `POST /handle` pertama setelah container menyala
    9,8 detik, status `done`, 3 langkah LLM.
  - Catatan: uvicorn berjalan dengan `--reload`, jadi setiap perubahan kode
    memicu pemuatan ulang model dari cache.
- ~~1. Groq error 400 "Tool choice is required, but model did not call a tool"~~.
  Ditutup 2026-12-20 setelah eval. Yang tertutup hanya error 400 jenis ini: tidak
  muncul lagi sejak `tool_choice="auto"` (commit `79874ba`), tidak ada di antara
  5 percobaan eval yang gagal, dan run agent 65/65 berakhir `done` tanpa batas
  langkah (`docs/eval/report.md`, status `{'done': 65}`). Error 400 lain, nama
  tool tercemar token harmony, dicatat terpisah sebagai masalah terbuka #10.
  Temuan lama (`failed_generation` kosong, muncul di langkah yang menuntut
  jawaban panjang) tetap tercatat di riwayat git file ini.
- ~~5. `find_similar_cases` belum pernah terpanggil~~. Ditutup 2026-12-20:
  terpanggil di 8/63 run yang memanggil LLM, dan di 8/14 run saat
  `needs_review` bernilai true (`docs/eval/report.md`).
- ~~7. `parse_mode: HTML` dengan teks keluhan apa adanya~~. Terbukti: `<` dan `&`
  membuat Telegram membalas Bad Request. Diperbaiki di n8n dengan escape `&`,
  `<`, `>` pada teks bebas di keempat node Telegram; uji ulang berhasil.
- ~~8. Deskripsi form memakai "segera"~~. Sekarang "Sampaikan keluhan Anda. Tim
  kami akan menindaklanjutinya."
- ~~9. Urgensi kritis dari Triage untuk keluhan tanpa dana terdampak~~. Diputuskan
  2026-11-28.
  - **Temuan.** Definisi kritis di panduan anotasi Triage dan di SOP-00.2
    identik. Di test set manual (398 ulasan, 400 dikurangi 2 ragu), saringan kata
    kunci menemukan 19 ulasan transaksi gagal tanpa dana terdampak. Ketiga yang
    berlabel kritis ternyata menyebut dana terdampak atau penipuan. Setelah
    koreksi: 16 ulasan, semuanya tinggi. Di data latih (413 dari 36.470 ulasan
    berlabel urgensi): 18 hasil saringan, kelima yang kritis menyebut dana
    terdampak, jadi 13, semuanya tinggi. Tidak ada ulasan berlabel yang memuat
    negasi "tidak terpotong"; yang ada hanya "saldo tetap terpotong" (kritis).
    Saringan berbasis kata kunci, jadi recall-nya tidak diukur.
  - **Acuan urgensi tetap label manual dan SOP-00.2**, karena keduanya sepakat.
    Kesalahannya ada di model: negasi "tidak terpotong" tidak pernah muncul di
    data berlabel.
  - **SOP-00.2 dilengkapi** dengan bagian panduan anotasi yang belum ada: aturan
    "kalau ragu, pilih yang lebih tinggi", tiga kasus sulit (masalah sudah
    selesai → normal, masalah lama masih terjadi → kritis, takut tanpa kejadian
    → normal), dan contoh "tidak bisa transfer sama sekali" untuk tinggi. Ingest
    diulang: tetap 30 pasal.
  - **Model Triage tidak dilatih ulang** di project ini. Dicatat sebagai
    keterbatasan yang diketahui: over-eskalasi, arah aman, karena keluhan yang
    salah diberi kritis tetap ditangani petugas.
  - **Tidak ada aturan kata kunci** di Tier One yang menimpa urgensi dari Triage.
    Urgensi tetap fakta masukan (PRD 6).
  - Eval hari ke-5 memakai irisan terpisah untuk keluhan di luar gaya ulasan
    (lihat Prasyarat eval).

## Keputusan 2026-11-30: ambang PRD 7.2 = 0,80

- **Dikalibrasi hanya di set dev**: 248 ulasan berlabel di luar sampel 150
  (`run_eval.py calibrate`, `docs/eval/calibration_dev.json`). Sampel 150 tidak
  dilihat saat memilih. Pada 0,80 di dev: akurasi eskalasi 187/233 (80,3%),
  dalam cakupan 134/159 (84,3%), tertangani otomatis 124/233 (53,2%), kritis
  lolos 1/44, tergantung kategori 15.
- **Satu kasus kritis lolos diterima: `ush_brimo-3399d1c63b748e75`** (didaftarkan asuransi
  tanpa persetujuan). Penyebabnya urgensi dari Triage (bukan kritis), bukan
  ambang; pada ambang ≤0,83 keluhan ini ditangani otomatis. Wajib tercatat di
  laporan eval.
- **Target 85% tidak diubah.** Hasil dilaporkan apa adanya.
- Ambang diubah lewat `.env` oleh pengguna; `.env.example` ikut 0,80. Nilai bawaan
  `DEFAULT_SOP_SIMILARITY_THRESHOLD` di `tierone/config.py` juga 0,80 (sejak commit
  `32cfdb9`, dengan `tests/test_config.py`).

## Keputusan 2026-11-28

- **Draf pertama melanggar larangan PRD 7.3: 7 dari 13** pada run perbandingan
  dengan prompt lama, hampir semuanya `janji_waktu: "Kami akan segera"`. Setelah
  larangan janji waktu di `prompts.py` dipertegas (tanpa "segera", "secepatnya",
  atau penanda waktu apa pun, dengan contoh kalimat penutup): **0 dari 4**.
  Sampel kecil; eval yang menghitung angka sebenarnya.
- **gpt-oss-120b tidak dipakai untuk eval.** Batas 8.000 TPM di free tier sudah
  tercapai pada run kedua, sehingga eval 150 keluhan tidak realistis. Model tetap
  `openai/gpt-oss-20b`.
- **Database dikosongkan** (complaints, actions, agent_steps) sebelum eval. Isi
  `sop_chunks` tetap 30 pasal. Semua run uji sesi ini sudah dihapus, terakhir
  complaint 47 (uji Triage mati), 51, dan 52 (uji Telegram).

## Runner uji manual

`scripts/run_cases.py` menerima satu atau beberapa keluhan dan mencetak tiap
percobaan `submit_answer` (draf, diterima atau ditolak, alasan penolakan,
penanda jawaban dari teks), keputusan akhir, `guard_flags`, langkah, dan total
latensi. Dipakai juga untuk demo.

```powershell
docker compose exec app python scripts/run_cases.py "keluhan satu" "keluhan dua"
```

Setiap run menulis ke `complaints`, `agent_steps`, dan `actions` dengan `source`
bawaan `'webhook'`. Hapus run uji saja: `DELETE FROM complaints WHERE source = 'webhook';`
(cascade ke `actions` dan `agent_steps`). Jangan `DELETE FROM complaints;` tanpa
saringan: itu ikut menghapus 200 riwayat (`'riwayat'`) dan run eval (`'eval'`).

## Catatan

- `tests/test_db_sop_chunks.py` memerlukan database; tes ini dilewati bila database tidak tersedia.
