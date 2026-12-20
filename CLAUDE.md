# Tier One — aturan project

Baca `docs/progress.md` setelah `PRD.md`, untuk status terakhir dan masalah terbuka.

Baca `PRD.md` sebelum mengerjakan apa pun. Dokumen itu yang menentukan apa yang
dibangun dan apa yang sengaja tidak. Kalau sebuah permintaan bertentangan
dengannya, bilang, jangan diam-diam mengikuti permintaannya.

## Apa ini

Agent penanganan lini pertama keluhan nasabah. Agent menerima satu keluhan,
mengklasifikasikannya lewat layanan lain, mencari prosedur yang berlaku,
menyusun draf balasan, lalu memutuskan ditangani sendiri atau dieskalasi ke
manusia.

Ini **layanan terpisah**. Complaint Triage adalah sistem lain yang dipanggil
lewat HTTP. Jangan pernah mengakses database atau file miliknya secara langsung.

## Struktur

```
tierone/
  agent.py        graph LangGraph, loop, keputusan eskalasi
  tools.py        tiga tool agent
  schema.py       model Pydantic untuk keluaran terstruktur
  guard.py        pemeriksa pola terlarang pada draf balasan
  db.py           koneksi Postgres, pencatatan audit
  embed.py        embedding dan pencarian pgvector
  config.py       baca .env
  prompts.py      instruksi sistem dan deskripsi tool untuk LLM
  llm.py          klien LLM tool-calling, endpoint kompatibel OpenAI
app/main.py       FastAPI, endpoint /handle dan /health
sql/schema.sql    skema database
docs/sop/         dokumen SOP, sumber knowledge base
docs/progress.md  status terakhir dan masalah terbuka
scripts/          ingest SOP, jalankan eval
  compare_embed.py  pengukuran dua model embedding atas 10 query berlabel
  run_cases.py      jalankan agent atas keluhan, cetak draf, penolakan, guard_flags
Dockerfile        image service app; kode di-mount, tidak di-COPY
tests/            pytest
data/eval/        set uji
```

## Perintah

Tier One berjalan di container `app`, karena Smart App Control di Windows
memblokir DLL torch (model embedding). Complaint Triage tetap berjalan di
Windows di port 8000; container memanggilnya lewat `host.docker.internal`.

```powershell
docker compose build app                # build ulang hanya bila requirements.txt berubah
docker compose up -d                    # n8n + postgres + app (uvicorn --reload di 8100)
docker compose logs -f app              # log uvicorn

# Semua yang memuat model embedding dijalankan di dalam container
docker compose exec app python scripts/ingest_sop.py   # isi tabel sop_chunks
docker compose exec app python scripts/run_cases.py "keluhan satu" "keluhan dua"
docker compose exec app python scripts/build_history.py # 200 riwayat untuk find_similar_cases
docker compose exec app python scripts/run_eval.py offline           # tanpa LLM
docker compose exec app python scripts/run_eval.py agent --confirm   # memanggil Groq
docker compose exec app python scripts/run_eval.py report            # docs/eval/report.md
```

Kode di-mount ke `/app`, jadi perubahan langsung terbaca tanpa build ulang.
Di dalam container `DATABASE_URL` menunjuk host `pg` dan `TRIAGE_API_URL`
menunjuk `http://host.docker.internal:8000`; keduanya ditimpa di
`docker-compose.yml`, nilai di `.env` tetap untuk Windows. Model Hugging Face
di-cache di volume `hf_cache`.

Service `app` berjalan dengan `HF_HUB_OFFLINE=1` (di `docker-compose.yml`), jadi
model embedding hanya dibaca dari `hf_cache` tanpa menghubungi HF Hub. Bila model
perlu diunduh ulang (volume dihapus, atau `EMBED_MODEL` diganti), timpa untuk
satu perintah saja:

```powershell
docker compose exec -e HF_HUB_OFFLINE=0 app python -c "from tierone.embed import get_model; get_model()"
docker compose restart app              # supaya pemanasan memuat model dari cache
```

Atau ubah nilainya menjadi `"0"` di `docker-compose.yml`, `docker compose up -d app`,
lalu kembalikan ke `"1"` setelah model tersimpan.

Model embedding dimuat sekali saat app start (lifespan FastAPI); lamanya tercatat
di `docker compose logs app`. `EMBED_WARMUP=0` mematikannya, sehingga model
baru dimuat saat pertama dibutuhkan. `tests/conftest.py` selalu mematikannya,
jadi pytest dan TestClient tidak pernah memuat model. `/health` menampilkan
`embed_model_loaded`.

Tes dan lint tetap dari Windows, karena tesnya tidak memuat model:

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
ruff check .
```

Port 8100 dipakai supaya tidak bentrok dengan Complaint Triage di 8000.

## Aturan kode

- Python 3.12, type hint di setiap fungsi publik
- Nama fungsi dan variabel bahasa Inggris, komentar dan docstring bahasa Indonesia
- Fungsi maksimal sekitar 40 baris; kalau lebih, pecah
- Pydantic untuk setiap keluaran LLM, jangan pernah mem-parsing JSON manual
- Setiap pemanggilan tool dicatat ke tabel `agent_steps`, tanpa kecuali
- Satu perubahan, satu test

## Yang tidak boleh diubah

- `PRD.md` — hanya pengguna yang mengubahnya
- Nama tabel dan kolom di `sql/schema.sql` tanpa diminta
- Batas langkah agent, tetap 6
- Tiga larangan isi draf di `guard.py` (lihat PRD bagian 7.3)

## Keamanan

- Semua kunci dari `.env`, tidak pernah ditulis di kode atau di test
- `.env` masuk `.gitignore`, hanya `.env.example` yang di-commit
- Tidak ada data pribadi nasabah di repo; keluhan uji berasal dari ulasan publik
- Dokumen SOP bersifat fiktif dan boleh dipublikasikan

## Aturan operasional yang sudah diputuskan

Ketiganya berasal dari PRD bagian 7 dan tidak boleh diubah tanpa izin:

1. **Cakupan** — hanya empat jenis keluhan: dana tidak masuk, akun terkunci,
   transaksi gagal, aplikasi error. Di luar itu selalu dieskalasi.
2. **Eskalasi** — eskalasi bila urgensi kritis, atau tidak ada pasal SOP yang
   melewati ambang kemiripan.
3. **Larangan draf** — draf tidak boleh memuat nominal uang, janji waktu
   penyelesaian, atau pengakuan kesalahan pihak bank.

## Cara kerja dengan dua Claude

Spesifikasi, keputusan, dan isi dokumen SOP ditulis di percakapan terpisah,
lalu masuk ke repo ini sebagai file. Repo inilah sumber kebenarannya.

Kalau menemukan sesuatu yang bertentangan antara `PRD.md` dan permintaan di
sesi ini, sebutkan dan minta kejelasan. Jangan menebak.
