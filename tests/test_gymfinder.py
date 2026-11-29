"""Tes tanpa jaringan: normalisasi nomor, robots.txt, ekstraksi nomor, filter, IG."""

from gymfinder import enrich, phones


def test_normalisasi_nomor_indonesia():
    assert phones.normalize("+62 812-3456-7890") == "+6281234567890"
    assert phones.normalize("0812 3456 7890") == "+6281234567890"
    assert phones.normalize("62 812 3456 7890") == "+6281234567890"
    assert phones.normalize("8123456789") == "+628123456789"
    assert phones.normalize("(0274) 512345") == "+62274512345"
    assert phones.normalize("021-5551234") == "+62215551234"
    assert phones.normalize("tel:081234567890") == "+6281234567890"


def test_normalisasi_menolak_sampah():
    assert phones.normalize("12345") is None
    assert phones.normalize("") is None
    assert phones.normalize("abc") is None
    assert phones.normalize("2024") is None


def test_wa_link_hanya_seluler():
    assert phones.wa_link("+6281234567890") == "https://wa.me/6281234567890"
    assert phones.wa_link("+62215551234") is None


def test_phone_from_tags_sumber_dicatat():
    phone, source = phones.phone_from_tags({"contact:phone": "0812 1111 2222"})
    assert (phone, source) == ("+6281211112222", "contact:phone")


def test_phone_from_tags_beberapa_nomor_dipisah_titik_koma():
    tags = {"phone": "021 5551234; 0813 4444 5555"}
    assert phones.phone_from_tags(tags)[0] == "+62215551234"


def test_robots_dilarang():
    assert enrich._allowed("User-agent: *\nDisallow: /", "/") is False
    assert enrich._allowed("User-agent: *\nDisallow: /private", "/") is True
    assert enrich._allowed("", "/") is True


def test_ekstraksi_nomor_dari_html():
    html = '<a href="tel:+6281234567890">Hubungi</a>'
    phone, source = enrich._extract("Hubungi", html)
    assert phone == "+6281234567890" and source == "website:tel"


def test_ekstraksi_nomor_dari_tautan_whatsapp():
    html = '<a href="https://wa.me/6281234567890">WA</a>'
    assert enrich._extract("WA", html)[0] == "+6281234567890"


def test_ekstraksi_nomor_dari_teks():
    html = "<p>Telp/WA: 0812-3456-7890</p>"
    assert enrich._extract("Telp/WA: 0812-3456-7890", html)[0] == "+6281234567890"


def test_ekstraksi_tidak_tertipu_tahun():
    text = "Berdiri tahun 2015 0812"  # nomor tidak lengkap
    assert enrich._extract(text, text)[0] is None


def test_filter_relevansi_buang_herbalife_dan_warung():
    """Scraping Maps sering menyertakan MLM/warung; itu harus dibuang."""
    from gymfinder.maps import is_relevant

    assert is_relevant({"name": "BB Body Builder Gym"}) is True
    assert is_relevant({"name": "DHS Fitness Center"}) is True
    assert is_relevant({"name": "FUNFIT STUDIO, Sanggar Senam"}) is True
    assert is_relevant({"name": "HERBALIFE PROBOLINGGO"}) is False
    assert is_relevant({"name": "RM Adi Utomo"}) is False
    assert is_relevant({"name": "Toko Alat-alat Olahraga"}) is False


def test_nomor_dari_teks_maps():
    """Nomor format Maps (0822-2881-1833) harus dinormalisasi benar."""
    from gymfinder.maps import _PHONE_TEXT

    found = _PHONE_TEXT.search("Telepon 0822-2881-1833 jam 08.00")
    assert found is not None
    assert phones.normalize(found.group(1)) == "+6282228811833"


def test_social_hanya_terima_akun_yang_relevan():
    """IG dengan username yang tidak terkait nama gym harus ditolak."""
    from gymfinder import social

    assert social._looks_relevant("fitxgym.id", "FITX GYM Bandung") is True
    assert social._looks_relevant("ftlgym.id", "FTL Gym Dago Bandung") is True
    # kata umum saja ("gym") tidak cukup -> butuh kata pembeda
    assert social._looks_relevant("randomfitness", "Gold Gym") is False
    assert social._looks_relevant("mhorfitness.official", "Mhorfitness") is True


def test_social_tolak_path_bukan_akun():
    """instagram.com/p/... bukan akun, jangan dianggap link profil."""
    from gymfinder import social

    assert "p" in social._IG_NOT_ACCOUNT
    assert "reel" in social._IG_NOT_ACCOUNT


def test_tokens_buang_kata_umum():
    from gymfinder import social

    assert "gym" not in social._tokens("FTL Gym Dago Bandung")
    assert "ftl" in social._tokens("FTL Gym Dago Bandung")


def test_excel_urut_abjad(tmp_path):
    """to_xlsx harus mengurutkan A-Z dan punya kolom Instagram/TikTok."""
    from openpyxl import load_workbook

    from gymfinder import maps

    rows = [
        {"name": "zeta gym", "phone": "1", "instagram": "https://ig/z"},
        {"name": "Anytime Fitness", "phone": "2", "tiktok": "https://tt/a"},
        {"name": "BB Body Builder", "phone": ""},
    ]
    path = tmp_path / "urut.xlsx"
    maps.to_xlsx(rows, str(path))

    sheet = load_workbook(path).active
    names = [r[0] for r in sheet.iter_rows(min_row=2, values_only=True)]
    assert names == ["Anytime Fitness", "BB Body Builder", "zeta gym"]

    headers = [c.value for c in sheet[1]]
    assert "Instagram" in headers and "TikTok" in headers
    assert headers.index("Instagram") < headers.index("Alamat")


def test_social_tolak_false_positive_hotel():
    """Halaman hotel menyebut banyak nama; IG hotel bukan IG gym."""
    from gymfinder import social

    # dulu lolos karena 'ninety'/'six' muncul di teks halaman
    assert social._looks_relevant(
        "holidayinnbandungpasteur", "Ninety Six Fitness Center",
        "ninety six fitness center di hotel",
    ) is False
    # dulu lolos karena 'galby' muncul di teks halaman
    assert social._looks_relevant("reps_id", "Galby Gym", "galby gym") is False


def test_ig_parser_pengikut():
    """Format Indonesia & Inggris harus sama hasilnya."""
    from gymfinder.ig import parse_followers

    assert parse_followers("34,9 rb pengikut") == "34900"
    assert parse_followers("8.575 pengikut") == "8575"
    assert parse_followers("1,2 jt pengikut") == "1200000"
    assert parse_followers("34.9K followers") == "34900"
    assert parse_followers("tidak ada angka") == ""


def test_ig_deteksi_private():
    from gymfinder.ig import is_private

    assert is_private("This account is private") is True
    assert is_private("Akun ini bersifat pribadi") is True
    assert is_private("34,9 rb pengikut\nFITX GYM") is False


def test_ig_relevansi_bio():
    """Akun gym lolos; akun pribadi orang ditolak walau kata 'olahraga' muncul."""
    from gymfinder.ig import bio_relevant

    assert bio_relevant("fitxgym.id", "fitxgym.id", "FITX GYM Indonesia 24-hour gym", ["fitx"]) is True
    assert bio_relevant("budi_santoso", "Budi Santoso", "suka olahraga", ["fitx"]) is False


def test_ig_kandidat_handle():
    from gymfinder.ig import candidates

    guesses = candidates("Nox Gym")
    assert "noxgym" in guesses and "nox.gym" in guesses
    assert candidates("") == []


def test_merge_rows_gabung_duplikat_antar_kata_kunci():
    """'gym' dan 'fitness' menemukan tempat yang sama -> satu baris, kolom lengkap."""
    from gymfinder.maps import merge_rows

    a = {"name": "DHS Fitness Center", "phone": "+62812", "address": "Jl. Mastrip",
         "whatsapp": "", "website": ""}
    b = {"name": "DHS Fitness Center", "phone": "", "address": "Jl. Mastrip",
         "whatsapp": "https://wa.me/62812", "website": "https://dhs.id"}
    c = {"name": "Nox Gym", "phone": "+62821", "address": "Kartini 88"}

    merged = merge_rows([a, b, c])
    assert len(merged) == 2
    dhs = next(r for r in merged if r["name"] == "DHS Fitness Center")
    assert dhs["phone"] == "+62812" and dhs["whatsapp"] and dhs["website"]
    assert any(r["name"] == "Nox Gym" for r in merged)


def test_filter_pakai_kategori_google_bukan_cuma_nama():
    """Gym bernama 'MP Fit Pro'/'Nox' dulu hilang karena namanya tanpa 'gym'."""
    from gymfinder.maps import is_relevant

    assert is_relevant({"name": "MP Fit Pro", "category": "Tempat Fitness"}) is True
    assert is_relevant({"name": "Nox", "category": "Pusat kebugaran"}) is True
    assert is_relevant({"name": "MP Fit Pro", "category": ""}) is False
    # kategori jelas bukan gym tetap dibuang walau namanya menggoda
    assert is_relevant({"name": "Toko Alat Fitness", "category": "Toko"}) is False
    assert is_relevant({"name": "RM Padang", "category": "Restoran"}) is False
