
# Website Monitoring System

Aplikasi pemantauan ketersediaan dan performa website berbasis Python dan Streamlit. Aplikasi ini menggunakan HTTP monitoring dan browser automation untuk memeriksa kondisi website serta mensimulasikan aktivitas pengguna.

## Fitur Utama

- **Dashboard Monitoring:** Menampilkan status website dan hasil pemeriksaan.
- **HTTP Monitoring:** Memeriksa ketersediaan website, HTTP status code, dan response time.
- **Browser Workflow:** Menjalankan simulasi aktivitas pengguna menggunakan Playwright.
- **Monitoring History:** Menyimpan hasil pemeriksaan ke database SQLite.
- **Website Management:** Mengelola daftar website yang akan dipantau.
- **Performance Visualization:** Menampilkan riwayat hasil monitoring dalam bentuk grafik.
- **Telegram Notification:** Mengirim notifikasi ketika ditemukan masalah pada website.
- **Scheduled Monitoring:** Menjalankan monitoring secara berkala menggunakan worker.

## Teknologi

- Python 3.12
- Streamlit
- Playwright
- SQLite
- Requests
- Pandas
- Plotly
- APScheduler
- Python-dotenv

## 1. Menjalankan dengan Docker (Direkomendasikan)

Docker menjalankan tiga service: `seed` untuk menyiapkan database dan data awal,
`dashboard` untuk Streamlit, serta `worker` untuk monitoring berkala. Python,
Chromium, dan dependency Playwright sudah dipasang di image.

### Langkah 1 — Siapkan Docker dan repository

Install Docker Desktop (Windows/macOS) atau Docker Engine beserta plugin Compose
(Linux), lalu pastikan Docker sudah berjalan:

```bash
docker --version
docker compose version
```

Clone repository, lalu masuk ke folder project. Jika repository sudah tersedia,
cukup buka terminal pada folder yang berisi `compose.yaml`.

```bash
git clone https://github.com/nsywanoor19-web/website-monitoring.git
cd website-monitoring
```

### Langkah 2 — Siapkan konfigurasi

Salin `.env.example` menjadi `.env`:

```bash
# macOS / Linux
cp .env.example .env
```

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

Nilai default sudah dapat digunakan tanpa Telegram. `DASHBOARD_PORT=8501`
menentukan port lokal. `SEED_DEMO=false` adalah default: seed hanya menyiapkan
database dan daftar website, tanpa riwayat simulasi. Dashboard menggunakan hasil
pemeriksaan nyata.

Periksa daftar target di `config/websites.json` sebelum startup pertama. Daftar
bawaan berisi 20 website Pemkot Bogor sesuai daftar seed pada repository. Sesuaikan
target dengan website yang ingin dipantau. Atur interval, timeout, dan Telegram
pada `config.json`; jika tidak menggunakan Telegram, set `telegram_enabled`
menjadi `false`.

### Langkah 3 — Build dan jalankan dengan seeding

```bash
docker compose up -d --build
```

Build pertama mengunduh dependency Python, Chromium, dan library sistem sehingga
membutuhkan koneksi internet dan waktu lebih lama. Compose menunggu service
`seed` selesai dengan sukses sebelum menjalankan dashboard dan worker.

Seed akan:

1. Menyalin daftar website bawaan ke `/app/data/websites.json` jika file belum ada.
2. Membuat tabel SQLite pada `/app/data/monitoring.db`.
3. Membiarkan riwayat kosong agar angka monitoring berasal dari pemeriksaan nyata.
   Data simulasi hanya tersedia jika sengaja mengaktifkan `SEED_DEMO=true`
   untuk pengembangan, dan selalu dikecualikan dari ringkasan dashboard.

Seed tidak mengakses website atau mengirim Telegram. Worker melakukan pengecekan
nyata segera setelah startup, lalu setiap `monitoring_interval` detik (default
300). Hasil nyata pertama akan langsung muncul pada dashboard.

### Langkah 4 — Periksa service dan buka dashboard

```bash
docker compose ps -a
docker compose logs seed
docker compose logs --tail=100 worker
```

`seed` seharusnya berstatus `Exited (0)`, `dashboard` berstatus `Up (healthy)`
setelah beberapa saat, dan `worker` berstatus `Up`.

Buka **http://localhost:8501**. Jika port di `.env` diubah, gunakan port tersebut.
Dashboard dapat menjalankan pengecekan manual; worker berjalan di container
terpisah sehingga tidak membutuhkan terminal kedua.

Untuk mengikuti log secara langsung:

```bash
docker compose logs -f dashboard worker
```

Tekan `Ctrl+C` untuk keluar dari tampilan log; container tetap berjalan.

### Langkah 5 — Stop dan jalankan kembali

```bash
# Stop tanpa menghapus database atau daftar website
docker compose down

# Jalankan kembali
docker compose up -d
```

Database, daftar website yang diedit melalui dashboard, dan log disimpan dalam
named volume `monitoring-data` dan `monitoring-logs`. Data tetap ada setelah
restart, rebuild, atau `docker compose down`.

Pada Docker, perubahan website melalui dashboard ditulis ke volume, bukan ke
`config/websites.json` pada host. File tersebut hanya menjadi template saat
inisialisasi pertama. `config.json` di-mount dari host; setelah mengubah interval,
restart worker dengan `docker compose restart worker`. Setelah mengubah `.env`,
jalankan `docker compose up -d --force-recreate`.

Untuk rebuild setelah mengubah kode/dependency:

```bash
docker compose up -d --build
```

### Memperbarui daftar seed website

Seed bawaan memuat 20 alamat yang diberikan: Portal Utama Pemkot Bogor, PPID,
Open Data, JDIH, Aspirasi Warga, Setda, Setwan, Inspektorat, Disdik, Dinkes,
Disdukcapil, Perizinan, Diskominfo, Dishub, Dinsos, Disnaker, DPUPR, Disparbud,
DLH, dan BKPSDM. Setiap target aktif, memiliki ambang respons 5 detik, dan
workflow membuka URL yang bersangkutan. Status akses berasal dari monitoring nyata.

Untuk menambahkan daftar seed terbaru pada volume yang sudah terisi:

```bash
docker compose build
docker compose run --rm seed python seed.py --no-demo --sync-websites
docker compose up -d
```

Untuk instalasi lokal dengan lokasi website runtime terpisah dari template:

```bash
python seed.py --no-demo --sync-websites
```

Sinkronisasi hanya menambahkan website yang belum ada berdasarkan ID atau URL;
website lama, pengaturan manual, riwayat, dan SLO tetap tersimpan. Perintah dapat
dijalankan berulang tanpa membuat duplikat. Instalasi baru langsung menggunakan
20 target bawaan; instalasi lama tetap memiliki target tambahan yang sudah ada.

### Menjalankan ulang seed

```bash
docker compose run --rm seed
```

Seed aman dijalankan berulang: riwayat yang sudah terisi dan konfigurasi website
yang sudah ada tidak ditimpa. Mengubah `SEED_DEMO=false` tidak menghapus data demo
yang sudah tersimpan.

Untuk membuat database bersih tanpa demo, **perintah berikut menghapus seluruh
riwayat, daftar website dalam volume, dan log Docker project ini**. Lakukan hanya
jika data tersebut memang boleh dihapus:

1. Ubah `SEED_DEMO=false` pada `.env` (atau `true` untuk mengisi demo kembali).
2. Jalankan:

```bash
docker compose down --volumes
docker compose up -d --build
```

### Troubleshooting Docker

- **Docker daemon tidak tersedia:** jalankan Docker Desktop atau service Docker.
- **Port 8501 sudah digunakan:** ubah `DASHBOARD_PORT` di `.env`, lalu jalankan
  `docker compose up -d` dan buka port baru.
- **Seed gagal:** baca `docker compose logs seed`. Dashboard dan worker menunggu
  seed berhasil; perbaiki konfigurasi lalu jalankan `docker compose up -d`.
- **Browser gagal saat build:** periksa koneksi internet dan ulangi
  `docker compose build`. Chromium beserta dependency sistem dipasang saat build.
- **Website gagal diperiksa:** baca log worker dan detail workflow di dashboard;
  periksa URL, koneksi internet, serta selector workflow.
- **Target di komputer host:** `localhost` di container menunjuk ke container itu
  sendiri. Untuk monitoring website pada host Docker Desktop, gunakan
  `http://host.docker.internal:PORT`. Pengujian performa menggunakan URL website
  yang dipilih dari daftar monitoring; website publik dapat langsung diakses dari container.

## 2. Alternatif: Menjalankan Tanpa Docker

### Langkah 1 — Buat virtual environment

Gunakan Python 3.11 atau 3.12. Pada macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Pada Windows CMD:

```cmd
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
```

### Langkah 2 — Install dependency dan Chromium

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
```

Pada Linux, gunakan `python -m playwright install --with-deps chromium` untuk
memasang library sistem yang diperlukan (mungkin memerlukan akses administrator).
Salin `.env.example` ke `.env` seperti langkah Docker di atas dan sesuaikan
`config.json` serta `config/websites.json`.

### Langkah 3 — Inisialisasi database dan jalankan seed

```bash
python seed.py
```

Perintah ini menyiapkan tabel tanpa riwayat demo secara default. Untuk memastikan
seeding tanpa demo meskipun `.env` telah diubah, gunakan:

```bash
python seed.py --no-demo
```

Database lokal disimpan di `data/monitoring.db`; daftar website tetap disimpan di
`config/websites.json`. Instalasi lokal dan Docker menggunakan penyimpanan terpisah.

### Langkah 4 — Jalankan dashboard

```bash
streamlit run main.py
```

Buka **http://localhost:8501**.

## 3. Menjalankan Worker Tanpa Docker

Buka terminal kedua pada folder project, aktifkan virtual environment yang sama,
lalu jalankan:

```bash
python worker.py
```

Worker melakukan pemeriksaan pertama segera setelah aktif, kemudian melanjutkan
sesuai interval `config.json`. Tekan `Ctrl+C` pada masing-masing terminal untuk
menghentikan dashboard atau worker. Pada Docker, worker sudah berjalan otomatis.

## Membaca Dashboard untuk Manajemen

- **Ringkasan layanan:** jumlah layanan normal, website yang memerlukan tindakan,
  data terlambat, dan website yang belum diperiksa. Status terkini mengikuti hasil
  nyata terbaru untuk website aktif, terlepas dari periode analisis.
- **Prioritas tindak lanjut:** temuan utama, pemeriksaan bermasalah berturut-turut,
  waktu pemeriksaan terakhir, dan langkah pemeriksaan yang disarankan.
- **Kinerja periode:** keberhasilan akses, rata-rata waktu respons, persentase
  pemeriksaan lambat, dan keberhasilan alur pengguna. Jika tersedia, selisih
  dibandingkan dengan periode sebelumnya yang sama panjang.
- **Grafik:** sebaran waktu respons dan waktu masalah terdeteksi per website.
  Titik adalah pemeriksaan yang benar-benar dilakukan; jarak antartitik tidak
  dianggap sebagai pengamatan berkelanjutan.
- **Perbandingan website:** kondisi terkini dan performa masing-masing website,
  berikut jumlah pemeriksaan agar cakupan datanya jelas.

Pilih periode dan fokus website untuk mempersempit analisis. Dashboard membaca
ulang hasil worker setiap 30 detik selama halaman aktif; tombol **Perbarui**
memperbarui tampilan tanpa mengirim request monitoring baru.

Keberhasilan akses dihitung dari jumlah pemeriksaan `ONLINE` + `SLOW` dibagi
seluruh pemeriksaan HTTP. Angka ini **bukan persentase durasi uptime**. Data demo,
website nonaktif, dan website yang telah dihapus tidak masuk ringkasan. Data yang
lebih lama dari dua kali interval monitoring (minimal 60 detik) ditandai terlambat,
sehingga hasil lama tidak diperlakukan sebagai kondisi layanan terkini.

## 4. Konfigurasi Monitoring

Pengaturan aplikasi terdapat pada file `config.json`.

Parameter utama:

- `monitoring_interval`: Interval monitoring dalam detik.
- `default_timeout`: Batas waktu pemeriksaan.
- `slow_threshold`: Batas response time untuk kategori lambat.
- `database`: Lokasi database monitoring (Docker menggunakan override `DATABASE_PATH=/app/data/monitoring.db`).
- `telegram_enabled`: Mengaktifkan atau menonaktifkan notifikasi Telegram.

Daftar website yang dipantau disimpan dalam:

```text
config/websites.json
```

Website dapat dikelola melalui tab Kelola Website. Pada Docker, daftar aktif berada di `/app/data/websites.json` dalam volume; `config/websites.json` hanya dipakai sebagai template awal. Override `WEBSITES_FILE` dapat digunakan untuk lokasi lain pada instalasi lokal.

## Pengaturan SLO pada Dashboard

Di **Ringkasan layanan → Sasaran layanan (SLO) → Pengaturan SLO**, atur:

- Aktif/nonaktif evaluasi SLO.
- Target keberhasilan akses: 1–100% (nilai awal 99,9%).
- Periode bergulir: 1, 7, atau 30 hari (nilai awal 30 hari).
- Minimal pemeriksaan per website: 1–10.000 (nilai awal 20).

Klik **Simpan pengaturan SLO**. Pengaturan berlaku untuk seluruh website aktif
serta semua pengguna dashboard. Di Docker, pengaturan tersimpan di
`/app/data/slo.json` dalam volume `monitoring-data`, sehingga bertahan setelah
restart/rebuild. Instalasi lokal menyimpannya di `data/slo.json`.

Penilaian SLO mengikuti **Fokus website** tetapi menggunakan periode SLO sendiri,
terpisah dari **Periode analisis**. Status menunjukkan **Tercapai**,
**Di bawah target**, atau **Data belum cukup**. Riwayat yang belum mencakup
seluruh periode diberi keterangan bahwa penilaian masih sementara.

Keberhasilan SLO = (`ONLINE` + `SLOW`) / seluruh pemeriksaan HTTP nyata.
Sisa toleransi kegagalan (*error budget*) = sisa kegagalan yang diperbolehkan
oleh target, dalam persen dari anggaran tersebut. Nilai 100% berarti belum ada
anggaran terpakai; 0% berarti toleransi habis/terlampaui. Pada target 100%,
satu kegagalan langsung menghabiskan toleransi. SLO ini berbasis sampel
pemeriksaan, bukan durasi uptime atau seluruh trafik pengguna website.

Referensi: [SLO dan error budget — Google SRE](https://sre.google/workbook/implementing-slos/).

## Filter Riwayat Pengujian

Pada tab **Riwayat Pengujian**, pilih **Tanggal mulai**, **Tanggal akhir**,
website, dan kata pencarian. Tanggal akhir mencakup seluruh hari tersebut dalam
WIB. Default rentang adalah 7 hari terakhir dengan maksimal 100 catatan terbaru.
Batas data dapat dipilih: 25, 50, 100, 250, atau 500 catatan.

Jumlah catatan yang cocok ditampilkan bersama jumlah yang dimuat. CSV dan Excel
mengikuti filter serta batas yang sama dengan tabel. Pembatasan ini tidak
menghapus riwayat dari database.

## Pengujian Performa Website Asli

1. Tambahkan website dan URL aslinya melalui **Kelola Website**, lalu aktifkan.
2. Buka tab **Uji Performa** dan pilih **Website yang diuji**.
3. Periksa URL target yang tampil; request dikirim langsung ke alamat tersebut.
4. Atur jumlah pengguna dan request, lalu jalankan **Load Testing** atau
   **Stress Testing** bertahap. Default load test adalah 1 pengguna × 1 request.
5. Lihat waktu respons, keberhasilan, error rate, dan throughput. Nama website
   serta URL target disertakan dalam hasil dan file unduhan.

Hasil pengujian tetap menampilkan identitas target sebelumnya jika pilihan website
kemudian diubah. Waktu respons mencakup jaringan dari mesin penguji ke server.
CPU/RAM server target memerlukan telemetry server, sehingga tidak ditampilkan
sebagai hasil pengujian HTTP. Gunakan website yang Anda kelola atau diizinkan diuji.

## 5. Browser Workflow

Browser workflow menggunakan Playwright untuk mensimulasikan aktivitas pengguna pada website.

Action yang didukung:

| Action | Fungsi |
|---|---|
| `open` | Membuka halaman website |
| `fill` | Mengisi elemen input |
| `click` | Menekan elemen |
| `check_text` | Memeriksa keberadaan teks |
| `check_visible` | Memeriksa visibilitas elemen |
| `check_enabled` | Memeriksa apakah elemen aktif |
| `check_url` | Memeriksa URL halaman |
| `check_title` | Memeriksa judul halaman |
| `wait` | Menunggu selama waktu tertentu |
| `wait_for_url` | Menunggu sampai URL sesuai |

Contoh konfigurasi workflow:

```json
[
  {
    "action": "open",
    "url": "https://skm.go.id/",
    "wait_until": "load"
  },
  {
    "action": "check_url",
    "url": "skm.go.id"
  }
]
```

Untuk action `fill`, `click`, `check_visible`, dan `check_enabled`, gunakan selector CSS yang sesuai dengan elemen pada website target.

## 6. Konfigurasi Telegram

Untuk mengaktifkan notifikasi Telegram:

1. Buat bot melalui BotFather.
2. Salin token bot.
3. Kirim `/start` ke bot.
4. Dapatkan Chat ID.
5. Salin `.env.example` menjadi `.env`.
6. Isi token dan Chat ID pada file `.env`.
7. Aktifkan `telegram_enabled` pada `config.json`.
8. Pada Docker, jalankan `docker compose up -d --force-recreate`; pada instalasi lokal, restart dashboard dan worker.

Contoh isi `.env`:

```env
TELEGRAM_BOT_TOKEN=token_bot
TELEGRAM_CHAT_ID=chat_id
```

Jangan membagikan token bot dan jangan mengunggah file `.env` ke repository.

## 7. Struktur Project

```text
website-monitoring/
│
├── config/
│   ├── settings.py
│   └── websites.json
│
├── analytics/
│   ├── metrics.py
│   └── insights.py
│
├── views/
│   └── dashboard.py
│
├── database/
│   ├── db.py
│   └── repository.py
│
├── monitoring/
│   ├── http_checker.py
│   ├── monitor.py
│   └── workflow_runner.py
│
├── notifications/
│   └── telegram_bot.py
│
├── utils/
│   ├── helpers.py
│   └── logger.py
│
├── Dockerfile
├── compose.yaml
├── .dockerignore
├── seed.py
├── tests/
├── main.py
├── app.py
├── worker.py
├── config.json
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Verifikasi Seeding

Test mencakup seeding, hasil monitoring, serta perhitungan metrik dashboard.
Test menggunakan database dan file website sementara, sehingga tidak mengubah
volume aplikasi yang sedang berjalan:

```bash
# Lokal (virtual environment aktif)
python -m unittest discover -s tests -v

# Docker, dari folder project (macOS/Linux/PowerShell)
docker compose run --rm --no-deps -v "${PWD}/tests:/app/tests:ro" seed python -m unittest discover -s tests -v
```

## Referensi Docker

- [Urutan startup service di Docker Compose](https://docs.docker.com/compose/how-tos/startup-order/)
- [Instalasi Playwright dan browser dalam Docker](https://playwright.dev/python/docs/docker)

## Catatan Penggunaan

- Gunakan hanya website yang telah memberikan izin untuk diuji.
- Hindari pengiriman formulir resmi atau data masyarakat.
- Gunakan akun uji dan data dummy jika diperlukan.
- Website yang menggunakan CAPTCHA, OTP, atau proteksi anti-bot mungkin tidak dapat diuji otomatis.
- Sesuaikan interval monitoring dengan kebutuhan dan izin pemilik website.


## Tampilan Aplikasi

### 1. Dashboard Monitoring

![Dashboard](screenshots/01-dashboard.png)

![Dashboard Detail](screenshots/02-dashboard-detail.png)

![Dashboard Grafik](screenshots/03-dashboard-grafik.png)

### 2. Pengelolaan Website

![Kelola Website](screenshots/04-kelola-website.png)

![Daftar Website](screenshots/05-daftar-website.png)

### 3. Riwayat Pengujian

![Riwayat Pengujian](screenshots/06-riwayat-pengujian.png)

![Detail Riwayat](screenshots/07-riwayat-detail.png)

### 4. Pengujian Performa

![Uji Performa](screenshots/08-uji-performa.png)

![Load Testing](screenshots/09-load-testing.png)

![Stress Testing](screenshots/10-stress-testing.png)
