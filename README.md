# gymfinder

Ambil **nomor HP, WhatsApp, Instagram, TikTok, alamat, dan link Google Maps**
gym di satu kota — hasilnya **Excel (.xlsx) urut A-Z**.

**Tanpa API key.** Data diambil dari halaman Google Maps via Chromium headless
(Playwright); nomor, alamat, dan website dibaca dari profil bisnisnya.
Instagram/TikTok dicari dari website gym dan diverifikasi langsung di Instagram
(hanya akun **public** yang dilaporkan — akun private dibuang).

> Catatan: mengambil data dari Google Maps/Instagram otomatis melanggar ToS
> keduanya. Pakai volume kecil untuk keperluan pribadi; risiko blokir ada.

## Jalankan GUI web

```bash
cd ~/gymfinder
python3 web_app.py            # buka http://127.0.0.1:5000
```

Isi kota → kata kunci → **Scrape**. Kolom "Maks. tempat" kosong/0 = **unlimited** (semua hasil).

**Kata kunci ganda:** pisahkan dengan koma, mis. `gym, fitness` — dijalankan
bergantian lalu digabung; tempat yang sama ditemukan lewat dua kata kunci
otomatis jadi satu baris (kolom yang kosong diisi dari hasil kata kunci lain).
Ini penting karena gym bernama "X Fitness" tidak selalu muncul di pencarian
"gym" dan sebaliknya. Progres live per tempat; selesai tinggal
**Unduh Excel**. Kolom di Excel:

`Nama | Nomor HP | WhatsApp | Instagram | IG Pengikut | IG Status | TikTok |
Alamat | Rating | Link Google Maps | Website | Sumber sosial | Kata kunci`

- **IG Status**: `public`, `public (dari IG)`, atau alasan penolakan
  (`PRIVATE - dibuang`, `bukan akun gym - dibuang`, `profil tidak ditemukan`).
- **Nomor HP** dinormalisasi ke `+62…`; **WhatsApp** hanya untuk nomor seluler
  (`https://wa.me/628…`).
- Excel selalu **urut A-Z** menurut nama.

Opsi di halaman: **Cari Instagram & TikTok** (default aktif), **Cari akun IG
langsung di Instagram** (tebak handle dari nama gym, lebih lambat), **Tampilkan
semua** (tanpa filter gym).

## Jalankan via CLI (tanpa browser)

```bash
python3 scrape_maps.py "gym" "Probolinggo" -o probolinggo.xlsx          # semua hasil (unlimited)
python3 scrape_maps.py "gym" "Kota Bandung" --limit 40 --ig-guess --csv hasil.csv   # atau batasi
```

Kata kunci CLI juga bisa ganda: `python3 scrape_maps.py "gym, fitness" "Kota Bandung"`.

Opsi: `--limit N` (default: **tanpa batas** — semua hasil yang Google berikan), `--show` (lihat Chromium-nya), `--csv`,
`--all` (tanpa filter), `--no-social`, `--ig-guess` (cari IG dari nama).

## Cara kerja

1. Buka `google.com/maps/search/<kata kunci>+<kota>`, gulir daftar hasil.
2. Buka tiap tempat, baca `data-item-id="address"`, `phone:tel:…`, tautan website.
3. Nomor dinormalisasi (`gymfinder/phones.py`): `0822-2881-1833` → `+6282228811833`.
4. IG/TikTok dicari di website gym (`gymfinder/social.py`); username wajib
   memuat kata pembeda nama gym.
5. Tiap IG diverifikasi ke profil aslinya (`gymfinder/ig.py`): public/private,
   pengikut, bio — private atau bukan gym dibuang.
6. Hasil urut A-Z → Excel (`maps.to_xlsx`) dan tabel web.

## Hasil uji nyata

| Kota | Dibuka | Setelah filter | Nomor | Instagram | TikTok |
|---|---|---|---|---|---|
| Probolinggo | 25 | 21 | **13** | **3 (dari IG)** | 0 |
| Kota Bandung | 14 | 11 | **11** | **4 (semua public)** | 3 |

Silang-cek: di browser, `BB Body Builder Gym` = `0822-2881-1833`; scraper
menghasilkan `+6282228811833`. IG Bandung: `fitxgym.id` (34.900 pengikut),
`ftlgym.id` (387.000), `Mhorfitness.official` (8.575) — semua public.
IG Probolinggo ditemukan langsung dari Instagram: `dhsfitnesscenter` (358),
`master.gym` (382), `noxgym` (51).

## Batasnya

- **ToS**: scraping Maps & Instagram melanggar ketentuan Google/Meta. Volume
  kecil, ada jeda antar halaman, tanpa login/CAPTCHA.
- **Tidak 100% lengkap**: profil tanpa nomor dilaporkan tanpa nomor; akun IG
  yang handlenya jauh dari nama gym bisa terlewat dari tebakan.
- **Selector rapuh**: kalau markup Maps/IG berubah, tool berhenti dan melapor,
  tidak mengarang data.
- Website yang melarang crawler (robots.txt) dilewati.

## Pasang

```bash
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium   # bila belum ada Chromium Playwright
```

## Tes

```bash
python3 -m pytest tests -q
```

21 tes tanpa jaringan: normalisasi nomor Indonesia, parser robots.txt,
ekstraksi `tel:`/`wa.me`, filter relevansi Maps, validasi sosial, parser
pengikut IG (ID & EN), deteksi private, urutan Excel.
