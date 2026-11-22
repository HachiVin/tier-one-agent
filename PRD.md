# PRD — Tier One

AI agent untuk penanganan lini pertama keluhan nasabah.

Dokumen ini ditulis sebelum kode. Bagian bertanda **[PUTUSKAN]** harus kamu
tetapkan sendiri dan kamu pertahankan saat ditanya — angka usulan di bawahnya
boleh diubah.

---

## 1. Masalah

Sistem klasifikasi keluhan menghasilkan label, bukan penanganan. Setelah sebuah
ulasan ditandai "urgensi kritis", seseorang tetap harus membuka SOP, menentukan
tim tujuan, menyusun balasan, dan mencatat tindakannya. Pekerjaan itu berulang,
memakan waktu, dan paling sering tertunda justru saat volume keluhan sedang
tinggi — yaitu ketika keterlambatan paling merugikan.

Tier One mengambil langkah sesudah klasifikasi: dari label menjadi tindakan.

## 2. Pengguna

Satu orang staf penanganan keluhan yang setiap pagi memproses keluhan masuk
semalam. Dia tidak menulis balasan dari nol, melainkan memeriksa dan menyetujui
draf yang sudah disiapkan agent.

## 3. Ruang lingkup

**Masuk:**

- Menerima satu keluhan lewat webhook
- Memanggil model klasifikasi yang sudah ada sebagai tool
- Mencari prosedur yang relevan di dokumen SOP
- Menyusun draf balasan yang merujuk SOP
- Memutuskan: tangani otomatis atau eskalasi ke manusia
- Mencatat seluruh langkah ke jejak audit
- Pemicu dan pengiriman hasil lewat n8n

**Tidak masuk, beserta alasannya:**

- Mengirim balasan langsung ke nasabah — risiko terlalu tinggi untuk versi
  pertama; manusia tetap menekan tombol kirim
- Percakapan bolak-balik dengan nasabah — satu keluhan, satu penanganan
- Melatih model baru — klasifikasi sudah selesai di project sebelumnya
- Autentikasi dan multi-pengguna — bukan inti yang sedang dibuktikan

## 4. Kriteria sukses

Angka ditetapkan sebelum membangun.

| Ukuran | Target | Cara mengukur |
| --- | --- | --- |
| Akurasi keputusan eskalasi | di atas 85% | 150 keluhan uji, kebenaran diturunkan dari 400 label manual |
| Keluhan tertangani otomatis | dicatat berdampingan dengan angka di atas | persentase yang tidak dieskalasi |
| Akurasi rujukan SOP | di atas 80% | 30 pertanyaan, dicek apakah pasal yang dirujuk benar |
| Balasan tanpa klaim mengarang | di atas 95% | setiap klaim prosedural harus bisa ditelusuri ke SOP yang diambil |
| Pelanggaran larangan 7.3 | nol | pemeriksa pola otomatis atas seluruh draf |
| Biaya per keluhan | dicatat, bukan ditargetkan | token dikali harga, dari jejak audit |
| Latensi p95 | di bawah 15 detik | dari jejak audit |

## 5. Data

| Sumber | Isi | Asal |
| --- | --- | --- |
| Keluhan uji | 150 ulasan | diambil dari `data/annotation/human_test.jsonl` milik Complaint Triage |
| Kebenaran eskalasi | kritis → eskalasi, selain itu → tangani | diturunkan dari label manual yang sama |
| Dokumen SOP | 6–8 halaman | ditulis sendiri, bank fiktif |
| Riwayat kasus | 200 kasus lampau | dibangkitkan dari keluhan uji |

Label manual itu dibuat sendiri oleh satu annotator pada project sebelumnya,
dan itu tetap jadi batasannya.

## 6. Arsitektur dan alasannya

```
n8n (webhook)
  └─> POST /handle  (Tier One, FastAPI)
        └─> Agent (LangGraph loop, maks 6 langkah)
              ├─ tool: classify_complaint   -> HTTP ke Complaint Triage /api/classify
              ├─ tool: search_sop           -> pgvector
              └─ tool: find_similar_cases   -> PostgreSQL
        └─> tulis ke tabel complaints + actions (audit)
  └─> n8n mengirim hasil ke Telegram
```

**Keluaran agent** berupa struktur tetap: kategori, urgensi, tindakan
(tangani/eskalasi), tujuan eskalasi, draf balasan, alasan keputusan, dan daftar
pasal SOP yang dirujuk.

**Pilihan dan alasannya:**

| Keputusan | Alasan | Yang ditolak |
| --- | --- | --- |
| Repo terpisah, memanggil Complaint Triage lewat HTTP | Dua layanan yang berbicara lewat API, bukan satu monolit | Menambah fitur di repo lama — menyembunyikan batas tanggung jawab |
| pgvector, bukan Pinecone atau Qdrant | Satu database untuk data relasional dan vektor, gratis, tanpa layanan tambahan | Layanan vektor terpisah — biaya dan komponen ekstra tanpa manfaat di skala ini |
| LangGraph | Sudah dipakai di project sebelumnya, pola loop-nya terbukti | Rantai tetap — tidak bisa mengubah urutan sesuai temuan |
| n8n hanya sebagai pemicu dan pengirim | Logika tetap di kode supaya bisa dites dan terlihat di repo | Seluruh alur di dalam n8n — tidak bisa di-diff, tidak bisa di-pytest |
| Draf, bukan kirim | Satu balasan salah ke nasabah lebih mahal daripada sepuluh draf yang perlu disunting | Kirim otomatis |

**Cabang yang membuatnya agent, bukan pipeline:** urgensi kritis membuat agent
melewati pencarian SOP dan langsung menyusun eskalasi. Keluhan yang tidak jelas
memicu pencarian kasus serupa lebih dulu. Keluhan biasa menempuh jalur penuh.
Urutan tool ditentukan saat berjalan, bukan ditulis di kode.

## 7. Aturan operasional

**7.1 Jenis keluhan yang ditangani v1.** Empat jenis: dana tidak masuk, akun
terkunci, transaksi gagal, aplikasi error. Di luar keempatnya, agent tidak
menebak — langsung dieskalasi.

Alasan memilih empat, bukan dua atau semua: dua jenis membuat agent tidak
pernah benar-benar memilih prosedur, sedangkan menerima semua jenis memaksa SOP
menutup hal yang tidak ada dokumennya, dan di situlah model mulai mengarang.

**7.2 Kapan agent menyerah ke manusia.** Dua syarat, salah satu terpenuhi
berarti eskalasi:

1. Urgensi kritis
2. Tidak ada pasal SOP yang melewati ambang kemiripan

Keyakinan model dan batas langkah sengaja **tidak** dipakai sebagai syarat
eskalasi pada v1, karena keduanya menaikkan jumlah eskalasi tanpa menaikkan
ketepatan — batas langkah tetap menghentikan agent, tapi hasilnya dicatat
sebagai gagal, bukan dieskalasi.

Karena aturan ini mengatur pertukaran antara keamanan dan otomasi, **laporan
selalu memuat dua angka berdampingan**: ketepatan eskalasi dan persentase yang
tertangani otomatis. Satu angka saja menyesatkan.

**7.3 Yang dilarang ditulis agent dalam draf.** Tiga hal:

1. Nominal uang
2. Janji waktu penyelesaian
3. Pengakuan kesalahan pihak bank

Ketiganya keputusan manusia, bukan keputusan model. Larangan ini bukan sekadar
tertulis di dokumen — ada pemeriksa otomatis yang memindai tiap draf untuk pola
terlarang, dan pelanggarannya dihitung sebagai metrik di eval.

## 8. Batasan

- SOP-nya fiktif, ditulis sendiri, bukan milik bank sungguhan
- Kebenaran eskalasi berasal dari satu annotator
- Keluhan uji berupa ulasan Play Store, bukan tiket layanan pelanggan asli
- Draf balasan tidak pernah dikirim ke siapa pun
- Riwayat kasus dibangkitkan, bukan data nyata

## 9. Keamanan dan privasi

- Ulasan Play Store bersifat publik; tidak ada data pribadi yang disimpan
- Semua kunci di `.env`, tidak pernah masuk repo
- SOP fiktif, jadi aman dipublikasikan
- Tier One hanya memanggil Complaint Triage lewat HTTP, tidak pernah menyentuh
  databasenya langsung

## 10. Definisi selesai

- [ ] Agent memproses satu keluhan dari webhook sampai hasil terstruktur
- [ ] Tiga tool jalan, dan urutan pemanggilannya terbukti berubah sesuai isi keluhan
- [ ] Setiap langkah tercatat di tabel audit beserta token dan latensinya
- [ ] Pemeriksa pola terlarang jalan atas setiap draf
- [ ] Eval jalan otomatis dan menghasilkan seluruh angka di bagian 4
- [ ] n8n memicu agent dan mengirim hasilnya ke Telegram
- [ ] README memuat arsitektur, cara menjalankan, angka hasil, dan batasan
- [ ] Ada rekaman demo satu menit

---

## Rencana tujuh hari

| Hari | Target | Berhenti di sini tetap utuh? |
| --- | --- | --- |
| 1 | Tools, PRD, kerangka repo, dokumen SOP, skema database | belum |
| 2 | Ingest SOP ke pgvector, tool `search_sop` jalan dan teruji | belum |
| 3 | Loop agent, tiga tool, keluaran terstruktur | **ya** — sudah bisa dipamerkan |
| 4 | Jejak audit, n8n webhook, pengiriman ke Telegram | **ya** |
| 5 | Eval harness, jalankan, catat angkanya | **ya** — sudah punya bukti |
| 6 | README, rekaman demo, rapikan | **ya** |
| 7 | Cadangan | — |
