# Tier One

Agent penanganan lini pertama keluhan nasabah. Spesifikasi lengkap ada di `PRD.md`.

## Keputusan desain

- Model embedding `intfloat/multilingual-e5-small` dipilih dari pengukuran 10 query berlabel: e5-small menempatkan pasal yang benar di posisi 1 pada 7/10 query, melawan 3/10 untuk `paraphrase-multilingual-MiniLM-L12-v2`. Skripnya di `scripts/compare_embed.py`.
- `tool_choice` ke LLM adalah `"auto"`, bukan `"required"`. Dengan `"required"`, Groq sesekali menolak giliran dengan error 400 "Tool choice is required, but model did not call a tool", dan `failed_generation` di badan errornya kosong. Error ini muncul di langkah yang menuntut jawaban panjang: setelah pencarian SOP kedua atau setelah draf ditolak guard. Pada perbandingan dengan `openai/gpt-oss-20b` (keluhan akun terkunci dan aplikasi error, masing-masing 3 kali), 6 run `"required"` menghasilkan 3 error 400 di 2 run, sedangkan 6 run `"auto"` tanpa error. Dengan `"auto"`, model sesekali menulis jawabannya sebagai teks biasa. Teks itu divalidasi dengan skema `submit_answer`; bila lolos, ia diperlakukan persis seperti tool call (tetap melewati `check_answer` dan guard) dan dicatat di `agent_steps` dengan `source: "text"`. Bila tidak lolos, model dikirimi nudge. Sampel ini kecil (12 run), jadi keputusannya akan diverifikasi oleh eval.
