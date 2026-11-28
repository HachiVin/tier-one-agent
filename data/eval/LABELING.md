# Panduan pengisian label eval

Empat file perlu dilabeli manual. Cara yang disarankan adalah Label Studio (di
bawah). File JSONL juga bisa diisi langsung; aturan nilainya ada di bagian
per file.

## Melabeli dengan Label Studio

Label Studio dijalankan di environment terpisah, seperti saat melabeli 400 ulasan
Complaint Triage. Folder `.venv-ls/` sudah di-ignore git.

```powershell
python -m venv .venv-ls
.venv-ls\Scripts\Activate.ps1
pip install label-studio==1.23.2
label-studio start            # buka http://localhost:8080
```

Port 8080 tidak bentrok dengan Tier One (8100), Triage (8000), maupun n8n (5678).
Kalau Smart App Control memblokir salah satu DLL-nya, jalankan Label Studio lewat
Docker (`heartexlabs/label-studio:1.23.2`) dengan file tugas yang sama.

1. Buat file tugas, dari environment Tier One (`.venv`, bukan `.venv-ls`):

   ```powershell
   python scripts/labelstudio_eval.py export
   ```

   Hasilnya `data/eval/labelstudio/tasks_*.json`. Tugas bersifat buta: hanya id dan
   teks, tanpa prediksi, tanpa pilihan terpilih lebih dulu, tanpa label Triage,
   dan tanpa isi `*.notes.md`. Urutannya diacak dengan seed tetap.

2. Buat tiga project. Untuk tiap project: Create Project → Labeling Setup → Custom
   template → tempel isi file XML → Save. Lalu Import → pilih file tugasnya.

   | Nama project | Template yang ditempel | File yang diimport |
   | --- | --- | --- |
   | Tier One - Negasi | `data/eval/labelstudio/negasi.xml` | `data/eval/labelstudio/tasks_negasi.json` |
   | Tier One - Pertanyaan SOP | `data/eval/labelstudio/pertanyaan.xml` | `data/eval/labelstudio/tasks_pertanyaan.json` |
   | Tier One - Agent labels | `data/eval/labelstudio/agent.xml` | `data/eval/labelstudio/tasks_agent.json` |
   | Tier One - Agent labels C | `data/eval/labelstudio/agent.xml` | `data/eval/labelstudio/tasks_agent_c.json` |

3. Labeli semua tugas. Hotkey:
   - Negasi: urgensi `1` kritis, `2` tinggi, `3` normal; jenis `q` dana tidak
     masuk, `w` akun terkunci, `e` transaksi gagal, `r` aplikasi error, `t` di luar
     cakupan; transaksi tak dikenal `y` ya, `n` tidak.
   - Agent labels dan Agent labels C: kategori `1` dana tidak masuk, `2` transaksi gagal; transaksi tak
     dikenal `y`, `n`. Baris "Isi: ..." di atas teks menyebut kolom yang berlaku untuk
     tugas itu. Label Studio tidak bisa mewajibkan kolom per tugas, jadi kewajiban
     itu diperiksa saat merge.
   - Semua project: `0` centang ragu. Ragu dicatat di kolom `ragu`, tapi tetap pilih
     label tebakan terbaik; ragu tidak mengganti label.

4. Export tiap project: Export → JSON (bukan JSON-MIN). Simpan ke:
   `data/eval/labelstudio/export_negasi.json`, `export_pertanyaan.json`,
   `export_agent.json`, `export_agent_c.json`. File export memuat identitas annotator dan sudah di-ignore git.

5. Gabungkan ke file JSONL, sekaligus jalankan pemeriksa:

   ```powershell
   python scripts/labelstudio_eval.py merge negasi     data/eval/labelstudio/export_negasi.json
   python scripts/labelstudio_eval.py merge pertanyaan data/eval/labelstudio/export_pertanyaan.json
   python scripts/labelstudio_eval.py merge agent      data/eval/labelstudio/export_agent.json
   python scripts/labelstudio_eval.py merge agent_c    data/eval/labelstudio/export_agent_c.json
   ```

   Merge memakai anotasi terakhir yang tidak dibatalkan. Tugas yang belum dianotasi
   tidak mengubah apa pun, jadi merge aman diulang setelah melabeli sebagian.
   Kolom yang diisi tapi tidak berlaku untuk baris itu diabaikan dengan peringatan.
   Pemeriksa di akhir melaporkan kolom yang masih kosong atau tidak sah.

## Mengisi JSONL langsung

Yang diisi hanya kolom yang sekarang bernilai `null`. Kolom `id`, `text`, dan
`question` jangan diubah, dan satu butir tetap satu baris. Kolom `ragu`
(`true`/`false`) boleh ditambahkan, tidak wajib.

Penulisan nilai:

- Teks ditulis dengan tanda kutip ganda, huruf kecil persis seperti daftar di
  bawah: `"kritis"`, bukan `"Kritis"` atau `kritis`.
- Boolean ditulis `true` atau `false` tanpa tanda kutip, bukan `"true"`, `1`, atau `"ya"`.

Contoh di bawah fiktif, tidak diambil dari butir yang dilabeli.

Setelah selesai, jalankan pemeriksa. Pemeriksa hanya mengecek bahwa semua baris
terisi dan nilainya sah, bukan benar atau salahnya label:

```powershell
.venv\Scripts\Activate.ps1
python scripts/check_labels.py
```

## negation_draft.jsonl (20 butir, `neg-01` sampai `neg-20`)

Label ditentukan dari SOP-00.2 dan SOP-00.1, bukan dari Triage.

| Kolom | Nilai sah | Arti |
| --- | --- | --- |
| `urgensi` | `"kritis"`, `"tinggi"`, `"normal"` | tingkat urgensi menurut SOP-00.2 |
| `jenis` | `"dana_tidak_masuk"`, `"akun_terkunci"`, `"transaksi_gagal"`, `"aplikasi_error"`, `"luar_cakupan"` | jenis keluhan PRD 7.1; `"luar_cakupan"` bila bukan salah satu dari empat jenis |
| `menyebut_transaksi_tak_dikenal` | `true`, `false` | keluhan menyebut transaksi yang tidak dikenali atau tidak dilakukan nasabah |

Contoh baris terisi:

```json
{"id": "neg-00", "text": "Tagihan air saya terdebet dua kali bulan ini.", "urgensi": "kritis", "jenis": "dana_tidak_masuk", "menyebut_transaksi_tak_dikenal": false}
```

## sop_questions_draft.jsonl (30 butir, `q-01` sampai `q-30`)

| Kolom | Nilai sah | Arti |
| --- | --- | --- |
| `pasal_benar` | satu kode pasal dari daftar di bawah | pasal yang seharusnya muncul di posisi 1 `search_sop` |

Kode sah (26 pasal yang bisa dikembalikan `search_sop`): `SOP-00.1` sampai
`SOP-00.6`, serta `SOP-0X.1`, `.2`, `.3`, `.5`, `.6` untuk X = 1 sampai 4.
Pasal `SOP-01.4`, `SOP-02.4`, `SOP-03.4`, dan `SOP-04.4` (batas waktu internal)
tidak sah, karena `search_sop` tidak pernah mengembalikannya. Isi satu kode saja,
bukan daftar.

Contoh baris terisi:

```json
{"id": "q-00", "question": "Unit mana yang menangani keluhan pemerasan?", "pasal_benar": "SOP-00.3"}
```

## agent_labels_draft.jsonl (11 butir dari agent_40)

Setiap baris hanya memuat kolom yang perlu dinilai untuk butir itu. Sudah terisi.
Awalnya 22 butir; 11 butir kategori yang ditandai ragu dikeluarkan bersama barisnya
di agent_40 (opsi C), labelnya tetap ada di commit `16ff9cc`. Sisa 5 butir dengan
`kategori`, 7 butir dengan `transaksi_tak_dikenal`, dan satu butir memuat keduanya.

| Kolom | Nilai sah | Arti |
| --- | --- | --- |
| `kategori` | `"dana_tidak_masuk"`, `"transaksi_gagal"` | dibedakan oleh saldo: berkurang → dana tidak masuk (SOP-01.1), tidak berkurang → transaksi gagal (SOP-03.1) |
| `transaksi_tak_dikenal` | `true`, `false` | ulasan menyebut transaksi yang tidak dikenali atau tidak dilakukan nasabah; dasar ukuran "diteruskan ke Tim Fraud" |

Contoh baris terisi:

```json
{"id": "ush_brimo-contoh", "text": "Bayar listrik gagal tapi saldo saya tetap berkurang.", "kategori": "dana_tidak_masuk", "transaksi_tak_dikenal": false}
```

Kolom `kategori` wajib diisi dengan salah satu dari dua nilai di atas, walau
ulasannya tidak jelas. Bila ragu, catat id-nya terpisah dan sampaikan; pemeriksa
tidak menerima nilai di luar daftar.

## agent_labels_c_draft.jsonl (13 butir, tambahan opsi C)

Kolom dan nilai sahnya sama dengan `agent_labels_draft.jsonl`. Ada 9 butir dengan
`kategori` (keluhan transaksi yang ditambahkan ke agent_40) dan 5 butir dengan
`transaksi_tak_dikenal` (kandidat Tim Fraud); satu butir memuat keduanya. Empat
kandidat Fraud tidak dijalankan agent, hanya dilabeli.
