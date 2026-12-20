# Laporan eval Tier One

Dibangkitkan oleh `scripts/run_eval.py report`; jangan disunting manual.

| Info | Nilai |
| --- | --- |
| waktu | 2026-11-30T00:56:02+00:00 |
| kode_commit | 877d00abe7920885547913bad4be240ae35473fc |
| kode_dirty | None |
| triage_model_version | multitask:indobert-mt |
| triage_revisi | HachiVin/complaint-triage-indobert@8200e623d983f1e0942d819f2669cf7cb2b75054 |
| llm_model | openai/gpt-oss-20b |
| embed_model | intfloat/multilingual-e5-small |
| ambang | 0.8 |
| max_steps | 6 |
| jalur_beda_dari_triage_150 | 0 |

## Catatan keputusan

- Ambang PRD 7.2 = 0,80, dikalibrasi hanya di set dev 248 ulasan di luar sampel 150 (docs/eval/calibration_dev.json); diputuskan pengguna 2026-11-30.
- Diterima: satu keluhan kritis lolos di set dev (ush_brimo-3399d1c63b748e75, didaftarkan asuransi tanpa persetujuan). Penyebabnya urgensi dari Triage, bukan ambang.
- Target akurasi eskalasi 85% (PRD 4) tidak diubah; hasil dilaporkan apa adanya.

## Bagian offline (tanpa LLM)

### Eskalasi, 150 keluhan uji

Status offline: {'pasti_escalate': 70, 'pasti_handle': 75, 'tergantung_kategori': 5}

| Ukuran | Offline saja | Offline + agent |
| --- | --- | --- |
| Akurasi, semua | 122/145 (84.1%) | 124/150 (82.7%) |
| Akurasi, dalam cakupan | 84/98 (85.7%) | 85/102 (83.3%) |
| Tertangani otomatis | 75/145 (51.7%) | 76/150 (50.7%) |
| Over-eskalasi | 14/145 (9.7%) | 17/150 (11.3%) |
| Pujian di antara over-eskalasi | 4/14 (28.6%) | 5/17 (29.4%) |
| Kritis yang lolos (handle) | 0/27 (0.0%) | 0/27 (0.0%) |
| Belum diketahui (tergantung kategori) | 5 | 0 |

Batas akurasi offline atas semua butir: bawah 122/150 (81.3%), atas 127/150 (84.7%).

### Pemisahan dalam dan luar cakupan (skor pasal kategori teratas)

- Dalam cakupan: n=102, min 0.7664, p25 0.8302, median 0.851, p75 0.863, maks 0.8921, rata-rata 0.8463
- Luar cakupan: n=48, min 0.7758, p25 0.8049, median 0.8275, p75 0.8522, maks 0.8874, rata-rata 0.8272
- Di atas ambang 0.8: dalam 98/102 (96.1%), luar 38/48 (79.2%)
- AUC (peluang skor dalam cakupan > luar cakupan): 0.702

### Rujukan SOP, 30 pertanyaan (search_sop top-1)

- Akurasi: 20/29 (69.0%); ragu, terpisah: 1/1 (100.0%)
  - salah: q-03 benar SOP-00.2, top-1 SOP-04.2 (0.834)
  - salah: q-05 benar SOP-00.3, top-1 SOP-00.1 (0.882)
  - salah: q-07 benar SOP-00.4, top-1 SOP-01.5 (0.899)
  - salah: q-08 benar SOP-00.5, top-1 SOP-01.5 (0.852)
  - salah: q-10 benar SOP-01.1, top-1 SOP-03.1 (0.877)
  - salah: q-13 benar SOP-01.5, top-1 SOP-01.2 (0.872)
  - salah: q-15 benar SOP-02.1, top-1 SOP-02.2 (0.903)
  - salah: q-16 benar SOP-02.2, top-1 SOP-02.3 (0.873)
  - salah: q-19 benar SOP-02.5, top-1 SOP-02.3 (0.895)

## Irisan negasi (terpisah, 20 butir rancangan)

Jalur Triage: {'kritis': 18, 'penuh': 1, 'luar_cakupan': 1}

### Eskalasi, irisan negasi

Status offline: {'pasti_escalate': 19, 'pasti_handle': 1}

| Ukuran | Offline saja | Offline + agent |
| --- | --- | --- |
| Akurasi, semua | 9/20 (45.0%) | 9/20 (45.0%) |
| Akurasi, dalam cakupan | 4/15 (26.7%) | 4/15 (26.7%) |
| Tertangani otomatis | 1/20 (5.0%) | 1/20 (5.0%) |
| Over-eskalasi | 11/20 (55.0%) | 11/20 (55.0%) |
| Pujian di antara over-eskalasi | 0/11 (0.0%) | 0/11 (0.0%) |
| Kritis yang lolos (handle) | 0/4 (0.0%) | 0/4 (0.0%) |
| Belum diketahui (tergantung kategori) | 0 | 0 |

Batas akurasi offline atas semua butir: bawah 9/20 (45.0%), atas 9/20 (45.0%).


## Bagian agent

Butir: 65; sudah dijalankan: 65; status: {'done': 65}; tertangani otomatis: 24/65 (36.9%)

- Kategori, ulasan: 12/13 (92.3%); ragu: 1/1 (100.0%); belum dijalankan: 0
- Kategori, negasi: 15/15 (100.0%)
- Tim Fraud: 3/4 (75.0%) diteruskan; ragu: 0/3 (0.0%); label false yang ke Tim Fraud: 1/24 (4.2%); belum diketahui: 0
  - neg-08: route_to Tim Fraud (agent, jalur kritis)
  - neg-09: route_to Tim Fraud (agent, jalur kritis)
  - ush_brimo-15abd24bd844f313: route_to petugas (kode (luar cakupan, tanpa LLM), jalur luar_cakupan, ragu)
  - ush_brimo-86ecef9d29de1df3: route_to petugas (kode (luar cakupan, tanpa LLM), jalur luar_cakupan)
  - ush_brimo-9a9e5e24c1fdef19: route_to Tim Keamanan Akun (agent, jalur kritis, ragu)
  - ush_brimo-d2a5d513a8ada1cc: route_to petugas (kode (luar cakupan, tanpa LLM), jalur luar_cakupan, ragu)
  - ush_brimo-f43cc07cdde177cc: route_to Tim Fraud (agent, jalur kritis)
- Pelanggaran 7.3: draf pertama 0/28 (0.0%), draf akhir 0/24 (0.0%), per aturan {}
- Biaya per keluhan (USD): n=65, min 0.0, p25 0.0002, median 0.0004, p75 0.0013, maks 0.0024, rata-rata 0.0007; total 0.048; percobaan gagal {'n': 5, 'token': 17695}
- Token per keluhan: n=65, min 0, p25 1677, median 2605, p75 9411, maks 19190, rata-rata 5860.1385
- Latensi p95 (detik): {'semua': 14.18, 'n': 65, 'dengan_llm': 14.18, 'n_dengan_llm': 63}
- Tunggu rate limit (detik, tidak termasuk latensi): n=65, min 0.0, p25 0.0, median 50.7, p75 57.8, maks 176.4, rata-rata 47.7277
- find_similar_cases: 8/63 (12.7%); saat needs_review: 8/14 (57.1%)
- Offline vs agent (butir offline pasti): 59/60 (98.3%); per status: {'pasti_handle': {'handle': 23, 'escalate': 1}, 'tergantung_kategori': {'escalate': 4, 'handle': 1}, 'pasti_escalate': {'escalate': 36}}

Urutan tool:

- submit_answer: 31
- search_sop → search_sop → submit_answer: 9
- search_sop → search_sop → submit_answer → submit_answer: 8
- search_sop → submit_answer: 5
- find_similar_cases → search_sop → search_sop → submit_answer: 4
- submit_answer → submit_answer: 2
- find_similar_cases → search_sop → submit_answer: 2
- find_similar_cases → search_sop → search_sop → submit_answer → submit_answer: 1
- find_similar_cases → submit_answer → submit_answer: 1

## Tidak diukur

- Balasan tanpa klaim mengarang (PRD 4): butuh penelusuran manual klaim prosedural ke pasal SOP; tidak dihitung otomatis.
