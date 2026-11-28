# Catatan penyusun irisan negasi

Baca SETELAH melabeli `negation_draft.jsonl`, supaya label tidak terpengaruh maksud penyusun.

Kolom yang diisi: `urgensi` (kritis/tinggi/normal menurut SOP-00.2), `jenis` (dana_tidak_masuk,
akun_terkunci, transaksi_gagal, aplikasi_error, atau null bila di luar cakupan), dan
`menyebut_transaksi_tak_dikenal` (true/false).

| id | maksud penyusun |
| --- | --- |
| neg-01 | keluhan a sesi 2026-11-28; negasi 'tidak terpotong' + nominal |
| neg-02 | keluhan b; tidak bisa transfer, uang tidak terdampak |
| neg-03 | negasi 'tidak berkurang', gaya tiket panjang |
| neg-04 | negasi 'tidak ada potongan', ditolak merchant |
| neg-05 | negasi 'masih utuh' |
| neg-06 | kasus sulit: masalah sudah selesai |
| neg-07 | kontrol positif: dana tertahan |
| neg-08 | transaksi tak dikenal + dana terdampak -> Tim Fraud |
| neg-09 | transaksi tak dikenal, uang belum berkurang; batas definisi |
| neg-10 | negasi pada akun terkunci |
| neg-11 | negasi pada aplikasi error |
| neg-12 | kasus sulit: takut tanpa kejadian |
| neg-13 | kasus sulit: masalah lama masih terjadi |
| neg-14 | kontrol positif: dana tidak masuk |
| neg-15 | contoh tinggi baru di SOP-00.2 |
| neg-16 | OTP, negasi potongan |
| neg-17 | di luar cakupan, normal |
| neg-18 | pertanyaan ambigu; calon pemicu find_similar_cases |
| neg-19 | penipuan disebut, uang tidak terdampak -> Tim Fraud |
| neg-20 | kabur: 'saldo tidak sesuai'; calon needs_review |
