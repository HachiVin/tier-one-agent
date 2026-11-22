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
| Ketepatan kategori, aspek transaksi | di atas 80% | keluhan uji beraspek `kualitas_transaksi`, kategorinya dilabel manual: dana tidak masuk atau transaksi gagal |
| Transaksi tak dikenal diteruskan ke Tim Fraud | seluruhnya | keluhan uji yang menyebut transaksi tidak dikenal, dicek `route_to`-nya |
| Pemisahan keluhan dalam dan luar cakupan | dicatat, menjadi dasar ambang 7.2 | skor pasal teratas keluhan dalam cakupan dibandingkan dengan keluhan di luar cakupan |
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

Definisi kritis pada SOP-00.2 disalin dari panduan anotasi Complaint Triage.
Dengan begitu label manual, SOP, dan aturan agent memakai satu definisi yang
sama, dan label manual tetap sah sebagai kebenaran eval.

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
(tangani/eskalasi), unit tujuan penerusan, draf balasan, alasan keputusan, dan
daftar pasal SOP yang dirujuk.

Unit tujuan selalu terisi, karena setiap keluhan diteruskan ke unit sesuai
SOP-00.3, termasuk yang ditangani otomatis. **Eskalasi berarti nasabah tidak
mendapat draf otomatis**, bukan berarti keluhannya diteruskan.

**Konteks yang disertakan kode, bukan dipilih model:**

- Matriks unit SOP-00.3, di setiap keluhan
- Pasal Definisi tiap kandidat jenis, di jalur kritis
- Pasal Isi balasan dan Hal yang tidak boleh dilakukan, setiap kali SOP suatu
  jenis dicari

Semuanya diambil berdasarkan nomor pasal, bukan kemiripan, karena isinya selalu
dibutuhkan dan tidak perlu dinilai.

**Pilihan dan alasannya:**

| Keputusan | Alasan | Yang ditolak |
| --- | --- | --- |
| Repo terpisah, memanggil Complaint Triage lewat HTTP | Dua layanan yang berbicara lewat API, bukan satu monolit | Menambah fitur di repo lama — menyembunyikan batas tanggung jawab |
| pgvector, bukan Pinecone atau Qdrant | Satu database untuk data relasional dan vektor, gratis, tanpa layanan tambahan | Layanan vektor terpisah — biaya dan komponen ekstra tanpa manfaat di skala ini |
| LangGraph | Sudah dipakai di project sebelumnya, pola loop-nya terbukti | Rantai tetap — tidak bisa mengubah urutan sesuai temuan |
| n8n hanya sebagai pemicu dan pengirim | Logika tetap di kode supaya bisa dites dan terlihat di repo | Seluruh alur di dalam n8n — tidak bisa di-diff, tidak bisa di-pytest |
| Draf, bukan kirim | Satu balasan salah ke nasabah lebih mahal daripada sepuluh draf yang perlu disunting | Kirim otomatis |
| Model embedding `multilingual-e5-small` | Dipilih dari pengukuran: pasal benar di posisi 1 pada 7 dari 10 query berlabel, melawan 3 dari 10 | `paraphrase-multilingual-MiniLM`, yang dilatih untuk kemiripan simetris, bukan pencarian |
| Pasal batas waktu internal dikecualikan dari pencarian | Pasal itu memuat angka yang dilarang disampaikan ke nasabah | Mengandalkan pemeriksa draf saja |
| Hasil klasifikasi menyaring pencarian SOP | Dua SOP yang dibedakan oleh satu aturan bisnis tidak bisa dipisahkan oleh kemiripan teks | Pencarian SOP tanpa saringan |
| Keputusan tangani/eskalasi ditegakkan kode | Aturannya pasti (7.2), jadi tidak perlu dinilai model. Model mengerjakan yang butuh penilaian: kategori, unit, dan draf | Menyerahkan keputusan ke model |
| Urgensi dari Complaint Triage, definisi kritis SOP disamakan | Label eval, SOP, dan aturan agent memakai satu definisi | Urgensi diputuskan model dari SOP, yang menuntut label ulang dan berisiko pada kasus penipuan |

**Cabang yang membuatnya agent, bukan pipeline:** urgensi kritis membuat agent
melewati pencarian SOP dan langsung menyusun eskalasi. Bila klasifikasi memberi
dua kandidat jenis, agent mencari SOP untuk tiap kandidat secara terpisah, lalu
memilih berdasarkan aturan pembeda di pasal Definisi. Keluhan yang tidak jelas
memicu pencarian kasus serupa lebih dulu. Keluhan biasa menempuh jalur penuh.
Urutan tool ditentukan saat berjalan, bukan ditulis di kode.

## 7. Aturan operasional

**7.1 Jenis keluhan yang ditangani v1.** Empat jenis: dana tidak masuk, akun
terkunci, transaksi gagal, aplikasi error. Di luar keempatnya, agent tidak
menebak — langsung dieskalasi.

Alasan memilih empat, bukan dua atau semua: dua jenis membuat agent tidak
pernah benar-benar memilih prosedur, sedangkan menerima semua jenis memaksa SOP
menutup hal yang tidak ada dokumennya, dan di situlah model mulai mengarang.

Jenis keluhan diturunkan dari aspek hasil Complaint Triage. Satu aspek bisa
menghasilkan dua kandidat: aspek transaksi menjadi dana tidak masuk atau
transaksi gagal, aspek sistem menjadi aplikasi error atau akun terkunci. Agent
yang memilih di antara keduanya.

**7.2 Kapan agent menyerah ke manusia.** Dua syarat, salah satu terpenuhi
berarti eskalasi:

1. Urgensi kritis
2. Tidak ada pasal SOP yang melewati ambang kemiripan

Urgensi diambil dari Complaint Triage. Untuk syarat kedua, hanya pasal dari
jenis yang dipilih yang dihitung. Pasal SOP-00 berlaku umum, jadi skornya yang
tinggi tidak membuktikan ada prosedur yang cocok. Ambang sementara 0,84 dan
dikalibrasi di hari ke-5.

Kedua syarat ditegakkan oleh kode. Jawaban model yang melanggarnya ditolak dan
dikembalikan untuk diperbaiki.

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
- LLM memakai free tier Groq, jadi latensi dan jumlah permintaan per hari
  dibatasi penyedia
- Pemeriksa pola hanya menangkap larangan 7.3, bukan draf yang menyimpang dari
  makna SOP. Penyimpangan makna diukur lewat eval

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