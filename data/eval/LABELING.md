# Panduan pengisian label eval

Tiga file perlu dilabeli manual. Setiap file berisi satu baris JSON per butir.
Yang diisi hanya kolom yang sekarang bernilai `null`. Kolom `id`, `text`, dan
`question` jangan diubah, dan satu butir tetap satu baris.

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

## agent_labels_draft.jsonl (22 butir dari agent_40)

Setiap baris hanya memuat kolom yang perlu dinilai untuk butir itu. Ada 16 butir
dengan `kategori`, 7 butir dengan `transaksi_tak_dikenal`, dan satu butir memuat
keduanya.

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
