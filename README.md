# Tier One

Agent penanganan lini pertama keluhan nasabah. Spesifikasi lengkap ada di `PRD.md`.

## Keputusan desain

- Model embedding `intfloat/multilingual-e5-small` dipilih dari pengukuran 10 query berlabel: e5-small menempatkan pasal yang benar di posisi 1 pada 7/10 query, melawan 3/10 untuk `paraphrase-multilingual-MiniLM-L12-v2`. Skripnya di `scripts/compare_embed.py`.
- `tool_choice` ke LLM adalah `"auto"`, bukan `"required"`. Dengan `"required"`, Groq sesekali menolak giliran dengan error 400 "Tool choice is required, but model did not call a tool", dan `failed_generation` di badan errornya kosong. Error ini muncul di langkah yang menuntut jawaban panjang: setelah pencarian SOP kedua atau setelah draf ditolak guard. Pada perbandingan dengan `openai/gpt-oss-20b` (keluhan akun terkunci dan aplikasi error, masing-masing 3 kali), 6 run `"required"` menghasilkan 3 error 400 di 2 run, sedangkan 6 run `"auto"` tanpa error. Dengan `"auto"`, model sesekali menulis jawabannya sebagai teks biasa. Teks itu divalidasi dengan skema `submit_answer`; bila lolos, ia diperlakukan persis seperti tool call (tetap melewati `check_answer` dan guard) dan dicatat di `agent_steps` dengan `source: "text"`. Bila tidak lolos, model dikirimi nudge. Sampel ini kecil (12 run), jadi keputusannya akan diverifikasi oleh eval.

## Alur n8n

n8n hanya menjadi pemicu dan pengirim (PRD 6); seluruh logika ada di Tier One.
Workflow "Tier One - Keluhan Masuk" ada di `n8n/workflows/tier-one-keluhan.json`.

Urutan node:

1. **On form submission**: form dengan satu isian `Keluhan`
2. **HTTP Request**: `POST http://app:8100/handle` dengan badan `{"text": ...}`,
   header `X-API-Key` dari credential Header Auth, timeout 300 detik
3. **Switch**: memilih jalur dari respons 200
4. **Telegram**: satu node per jalur

Empat jalur hasil:

| Jalur | Kondisi | Pesan Telegram |
| --- | --- | --- |
| Draf | HTTP 200, `output.decision` = `handle` | draf balasan, kategori, urgensi, unit tujuan, rujukan SOP |
| Eskalasi | HTTP 200, `output.decision` = `escalate` | kategori, urgensi, unit tujuan, alasan; tanpa draf |
| Gagal | HTTP 200, `status` = `failed` (batas langkah tercapai) | keluhan perlu ditangani manual, beserta errornya |
| Layanan tidak tersedia | HTTP selain 2xx (401, 429, 503, 502, 500), lewat output error HTTP Request | keluhan belum diproses agent, beserta detail error |

### Mengimpor workflow

1. Jalankan `docker compose up -d`, lalu buka n8n di `http://localhost:5678`.
2. Buat dua credential:
   - **Telegram API**: token bot dari BotFather
   - **Header Auth**: Name `X-API-Key`, Value sama dengan `HANDLE_API_KEY` di `.env`
3. Impor workflow: menu Workflows → Import from File, pilih
   `n8n/workflows/tier-one-keluhan.json`. Bisa juga lewat CLI:

   ```powershell
   docker cp n8n/workflows/tier-one-keluhan.json n8n:/tmp/tier-one-keluhan.json
   docker exec n8n n8n import:workflow --input=/tmp/tier-one-keluhan.json
   ```

4. Di node HTTP Request, pilih credential Header Auth. Di keempat node
   Telegram, pilih credential Telegram API.
5. Ganti `ISI_CHAT_ID_TELEGRAM` di keempat node Telegram dengan Chat ID
   tujuan.

File ekspor tidak memuat token, kunci, Chat ID, atau data pemilik project n8n.
Credential hanya dirujuk lewat nama dan id instans asal, jadi di instans lain
credential-nya perlu dipilih ulang. Kalau file ini diimpor ke instans tempat
workflow aslinya berada, workflow dengan `id` yang sama akan tertimpa.
