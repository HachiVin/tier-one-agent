# SOP-00 — Ketentuan Umum Penanganan Keluhan

**Bank Arunika — institusi fiktif.** Seluruh isi dokumen ini dikarang untuk
keperluan pengujian sistem. Bukan prosedur bank mana pun yang nyata.

## SOP-00.1 Ruang lingkup penanganan lini pertama

Penanganan lini pertama hanya mencakup empat jenis keluhan: dana tidak masuk,
akun terkunci, transaksi gagal, dan aplikasi error. Keluhan di luar keempatnya
diteruskan ke petugas tanpa dibuatkan draf balasan.

Petugas lini pertama tidak berwenang mengubah saldo, membuka blokir akun, atau
membatalkan transaksi. Kewenangannya terbatas pada verifikasi awal, penyusunan
balasan, dan penerusan ke unit yang tepat.

## SOP-00.2 Tingkat urgensi

| Tingkat | Ciri | Penanganan |
| --- | --- | --- |
| Kritis | Uang atau akun nasabah terdampak: saldo terpotong / berkurang, dana hilang atau tertahan, terdebet dua kali, transaksi yang tidak dia lakukan, akun dikuasai orang lain, uang terkirim ke penipu | Langsung diteruskan ke petugas, tanpa draf balasan otomatis |
| Tinggi | Layanan tidak bisa dipakai dan mengganggu kebutuhan mendesak nasabah, sementara uang belum terdampak, misalnya tidak bisa transfer sama sekali | Draf balasan disiapkan, petugas memeriksa sebelum dikirim |
| Normal | Gangguan yang tidak menghalangi penggunaan layanan inti | Draf balasan disiapkan |

Urgensi dinilai dari apa yang dialami nasabah menurut keluhannya. Kalau ragu di
antara dua tingkat, pilih yang lebih tinggi: lebih murah memeriksa satu keluhan
tambahan daripada melewatkan nasabah yang uangnya hilang.

Kasus sulit:

- Masalah sudah selesai ("kemarin saldo terpotong tapi sudah kembali, terima
  kasih"): normal.
- Masalah lama tapi masih terjadi ("dari bulan lalu dana belum kembali"):
  kritis.
- Takut atau khawatir tanpa kejadian ("takut saldo hilang karena banyak yang
  dibobol"): normal. Yang dinilai kejadian yang dialami, bukan kekhawatiran.

## SOP-00.3 Unit tujuan penerusan

| Unit | Menangani |
| --- | --- |
| Tim Rekonsiliasi | Selisih dana, transfer tidak sampai, saldo tidak sesuai |
| Tim Keamanan Akun | Pemblokiran, dugaan akses tidak berwenang, pemulihan akses |
| Tim Operasional Kartu | Transaksi kartu, gagal bayar merchant, otorisasi ganda |
| Tim Teknis Aplikasi | Galat aplikasi, gagal masuk karena sistem, pembaruan versi |
| Tim Fraud | Setiap keluhan yang menyebut penipuan, pemerasan, rekening penampung, atau transaksi yang tidak dikenali nasabah |

## SOP-00.4 Isi balasan yang dilarang

Petugas lini pertama dan sistem bantu tidak boleh menuliskan hal berikut dalam
balasan kepada nasabah:

1. **Nominal uang apa pun**, termasuk mengulang nominal yang disebut nasabah.
   Angka hanya boleh dikonfirmasi oleh unit yang menangani setelah verifikasi.
2. **Janji waktu penyelesaian.** Batas waktu internal pada dokumen ini adalah
   target kerja, bukan janji kepada nasabah, dan tidak boleh dikutip ke luar.
3. **Pengakuan kesalahan pihak bank.** Sebelum investigasi selesai, penyebab
   belum diketahui. Balasan hanya menyatakan bahwa laporan sedang ditelusuri.

Pelanggaran ketentuan ini dicatat sebagai temuan mutu, meskipun balasannya
belum terkirim.

## SOP-00.5 Nada dan struktur balasan

Balasan dibuka dengan pengakuan atas ketidaknyamanan, dilanjutkan ringkasan
singkat masalah menurut pemahaman petugas, lalu langkah yang sedang atau akan
dilakukan, dan ditutup dengan informasi yang diperlukan dari nasabah.

Panjang balasan tidak lebih dari lima kalimat. Hindari istilah internal seperti
nama unit, kode galat, atau nomor tiket sistem.

## SOP-00.6 Data yang wajib diminta

Bila keluhan belum memuat data berikut, balasan harus memintanya:

- Tanggal dan perkiraan waktu kejadian
- Jenis transaksi atau menu yang digunakan
- Nomor referensi transaksi, bila nasabah memilikinya

Nomor rekening lengkap, PIN, kata sandi, dan kode OTP tidak boleh diminta
melalui kanal keluhan dalam keadaan apa pun.
