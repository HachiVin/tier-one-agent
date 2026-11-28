# Progress Tier One

Catatan untuk sesi berikutnya. Diperbarui 2026-11-28, pada commit "n8n fixes".

## Status per hari (rencana PRD)

| Hari | Target | Status |
| --- | --- | --- |
| 1 | Tools, PRD, kerangka repo, dokumen SOP, skema database | Selesai |
| 2 | Ingest SOP ke pgvector, `search_sop` jalan dan teruji | Selesai. 30 pasal, 4 bertanda `internal_only`, model `intfloat/multilingual-e5-small` |
| 3 | Loop agent, tiga tool, keluaran terstruktur | Selesai. Diuji manual, belum dengan set uji |
| 4 | Jejak audit, n8n webhook, pengiriman ke Telegram | Selesai. `agent_steps` mencatat tiap tool dan panggilan LLM beserta token dan latensi. Guard PRD 7.3 mengisi `actions.guard_flags`. `POST /handle` teruji dari container dan Windows. Workflow n8n "Tier One - Keluhan Masuk" (form → `/handle` → Switch → Telegram) teruji untuk jalur Draf, Eskalasi, dan Layanan tidak tersedia. **Jalur Gagal belum diuji dengan kegagalan sungguhan** (lihat masalah terbuka #6) |
| 5 | Eval harness, jalankan, catat angkanya | Belum. `scripts/run_eval.py` dan `data/eval/` masih kosong. Ambang 0,84 belum dikalibrasi |
| 6 | README, rekaman demo, rapikan | Belum. README berisi keputusan desain (embedding, tool_choice) |
| 7 | Cadangan | — |

Langkah berikutnya: hari ke-5, eval harness (`scripts/run_eval.py`, `data/eval/`).
Lihat dulu "Prasyarat eval" di bawah.

## Prasyarat eval

- **Complaint Triage di Windows masih memakai `baseline:v1` (TF-IDF)**, terlihat
  di `/health` Triage (`model_version: baseline:v1`). Selama uji coba, baseline ini
  sudah tiga kali memberi urgensi **kritis** untuk keluhan yang saldonya tidak
  terpotong, salah satunya keluhan "transfer ditolak padahal saldo tidak
  terpotong". Urgensi kritis langsung memicu eskalasi (PRD 7.2), jadi angka
  akurasi eskalasi dan persentase tertangani otomatis akan ikut mencerminkan
  model Triage. **Model IndoBERT Triage perlu dijalankan sebelum eval**, dan
  `model_version` dicatat bersama hasil eval.
- Database kosong (complaints, actions, agent_steps); `sop_chunks` 30 pasal.
- Rate limit Groq 8.000 TPM: `run_eval.py` butuh jeda atau retry dengan backoff
  (masalah terbuka #4).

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
| n8n fixes | Ekspor ulang workflow (form tanpa "segera", escape HTML Telegram, node "Telegram Layanan Error"), pin `n8nio/n8n:2.48.7` |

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

1. **Groq error 400 "Tool choice is required, but model did not call a tool".**
   Diatasi sementara dengan `tool_choice="auto"`; menunggu verifikasi eval.
   - Temuan: `failed_generation` di badan error selalu **string kosong** (3 dari
     3 error yang tertangkap). Model tidak menulis teks maupun JSON rusak; panggilan
     itu memakan 13–37 detik lalu berakhir tanpa keluaran. Dugaan (belum
     terbukti): gpt-oss menghabiskan giliran di kanal reasoning yang tidak
     dikirim Groq.
   - Selalu muncul di langkah yang menuntut jawaban panjang: setelah draf ditolak
     guard, atau tepat setelah `search_sop` kedua.
   - Perbandingan (gpt-oss-20b, keluhan a dan b, masing-masing 3 kali):
     `required` 6 run, 3 error 400 di 2 run, rata-rata 4,2 langkah, 70,4 detik.
     `auto` 6 run, nol error 400, 3,8 langkah, 38,6 detik. Pada `auto`, satu run
     menulis JSON `submit_answer` lengkap sebagai teks biasa (dua kali); kini
     teks seperti itu divalidasi dan diterima bila lolos skema.
   - Sampel kecil; eval yang memverifikasi. Token panggilan yang error 400
     tercatat 0 karena Groq tidak mengirim data pemakaian.
2. **Draf akun terkunci masih mengulang penyebab yang disebut nasabah** ("terkunci
   setelah salah PIN"), padahal SOP-02.6 melarang memastikan penyebab sebelum
   verifikasi. Terlihat lagi di run 2026-11-28. Ini penyimpangan makna, bukan
   wilayah guard (PRD 8); diukur lewat eval "balasan tanpa klaim mengarang".
3. **Latensi di atas target p95 (15 detik).** Rata-rata run 38–70 detik, hampir
   semuanya waktu tunggu Groq; satu panggilan LLM bisa 15–38 detik.
4. **Rate limit Groq free tier: 8.000 tokens per minute**, baik untuk
   gpt-oss-20b maupun gpt-oss-120b. Satu langkah LLM meminta sekitar 3.000–4.000
   token, jadi dua run berturut-turut sudah bisa kena 429. Eval 150 keluhan
   butuh jeda atau retry dengan backoff di `run_eval.py`.
5. **`find_similar_cases` belum pernah terpanggil** di run sungguhan. Instruksi
   memintanya saat `needs_review` bernilai true, tapi semua keluhan uji yang
   `needs_review: true` jatuh ke jalur kritis atau di luar cakupan.
6. **Jalur Gagal di n8n belum diuji dengan kegagalan sungguhan.** Jalur ini hanya
   terpicu oleh HTTP 200 dengan `status: "failed"`, yaitu batas langkah tercapai.
   Sejak `tool_choice="auto"` belum ada run yang mencapai batas langkah. Kegagalan
   layanan (401, 429, 502, 503, 500) masuk jalur Layanan tidak tersedia, bukan Gagal.

### Ditutup

- ~~7. `parse_mode: HTML` dengan teks keluhan apa adanya~~. Terbukti: `<` dan `&`
  membuat Telegram membalas Bad Request. Diperbaiki di n8n dengan escape `&`,
  `<`, `>` pada teks bebas di keempat node Telegram; uji ulang berhasil.
- ~~8. Deskripsi form memakai "segera"~~. Sekarang "Sampaikan keluhan Anda. Tim
  kami akan menindaklanjutinya."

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

Setiap run menulis ke `complaints`, `agent_steps`, dan `actions`. Hapus run uji
sebelum eval: `DELETE FROM complaints;` (cascade ke `actions` dan `agent_steps`).

## Catatan

- `tests/test_db_sop_chunks.py` memerlukan database; tes ini dilewati bila database tidak tersedia.
