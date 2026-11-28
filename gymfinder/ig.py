"""Verifikasi akun Instagram gym: pastikan public, bukan private, dan relevan.

Dibuktikan lewat uji nyata: halaman profil IG terbaca tanpa login dan memuat
- jumlah pengikut ("34,9 rb pengikut", "8.575 pengikut")
- bio ("Gym Private Orang Tua & Pemula Kota Bandung")
- penanda private ("This account is private" / "Akun ini bersifat pribadi")

Aturan yang dipegang:
  - akun private  -> link IG dibuang dari hasil
  - akun yang bio/namanya tidak menyebut gym -> dibuang (bukan akun gymnya)
  - tidak ada pencarian massal; hanya profil yang sudah ditemukan dari website
"""

from __future__ import annotations

import re
import time

# penanda akun private (EN + ID)
_PRIVATE = (
    "this account is private",
    "akun ini bersifat pribadi",
    "akun ini pribadi",
)

_FOLLOWERS = re.compile(
    r"([\d.,]+)\s*(rb|jt|k|m)?\s*(?:pengikut|followers)", re.IGNORECASE
)

# kata yang menandakan akun memang tentang gym/fitness
_GYM_WORDS = re.compile(r"(gym|fitnes|fitness|workout|pilates|yoga|senam|kebugaran|bugar|zumba|boxing)", re.I)


def parse_followers(text: str) -> str:
    """'34,9 rb pengikut' -> '34900'; '8.575 pengikut' -> '8575'."""
    match = _FOLLOWERS.search(text or "")
    if not match:
        return ""
    number_raw, unit = match.group(1), (match.group(2) or "").lower()

    if unit in ("rb", "jt"):
        # format Indonesia: titik = ribuan, koma = desimal ("1.234,5 rb")
        value = float(number_raw.replace(".", "").replace(",", "."))
        multiplier = 1_000 if unit == "rb" else 1_000_000
    elif unit in ("k", "m"):
        # format Inggris: koma = ribuan, titik = desimal ("34.9K")
        value = float(number_raw.replace(",", ""))
        multiplier = 1_000 if unit == "k" else 1_000_000
    else:
        # tanpa unit: pemisah ribuan. ID: 8.575 -> 8575 ; EN: 8,575 -> 8575
        digits = re.sub(r"[.,]", "", number_raw)
        try:
            return str(int(digits))
        except ValueError:
            return ""

    return str(int(value * multiplier))


def is_private(text: str) -> bool:
    low = (text or "").lower()
    return any(marker in low for marker in _PRIVATE)


def bio_relevant(handle: str, display_name: str, bio: str, name_tokens: list[str]) -> bool:
    """Akun IG-nya benar milik gym tersebut?

    Syarat (dua-duanya harus lolos):
      1. kata pembeda nama gym muncul di username / nama tampil / bio
      2. bio atau nama tampil menyebut gym/fitness (bukan akun pribadi orang)
    """
    haystack = f"{handle} {display_name} {bio}".lower().replace("_", "").replace(".", "")
    if not any(token in haystack for token in name_tokens):
        return False
    return bool(_GYM_WORDS.search(f"{display_name} {bio}"))


def _launch(pw):
    from .maps import _launch as launch_chromium

    return launch_chromium(pw)


def fetch_profiles(handles: list[str], pause: float = 1.2, max_profiles: int | None = None) -> dict[str, dict]:
    """Baca banyak profil IG sekaligus dengan satu browser.

    max_profiles None = semua handle yang diminta (unlimited).
    Return: {handle: {exists, private, followers, display_name, bio}}
    """
    from playwright.sync_api import sync_playwright

    profiles: dict[str, dict] = {}
    wanted = [h.strip().strip("@/") for h in handles if h and h.strip()]
    wanted = list(dict.fromkeys(wanted))
    if max_profiles:
        wanted = wanted[:max_profiles]

    with sync_playwright() as pw:
        browser = _launch(pw)
        context = browser.new_context(
            locale="id-ID",
            viewport={"width": 1300, "height": 900},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        try:
            for index, handle in enumerate(wanted, 1):
                info = {"exists": False, "private": False, "followers": "",
                        "display_name": "", "bio": ""}
                try:
                    page.goto(
                        f"https://www.instagram.com/{handle}/",
                        timeout=45_000,
                        wait_until="domcontentloaded",
                    )
                    page.wait_for_timeout(3_000)
                    text = page.inner_text("body") or ""
                    info["exists"] = "Maaf, halaman ini tidak tersedia" not in text \
                        and "Sorry, this page isn" not in text
                    info["private"] = is_private(text)
                    info["followers"] = parse_followers(text)
                    lines = [line.strip() for line in text.splitlines() if line.strip()]
                    # baris setelah "Masuk/Daftar" biasanya username & nama tampil
                    info["display_name"] = lines[2] if len(lines) > 2 else handle
                    info["bio"] = " ".join(lines[2:14])
                except Exception:
                    pass  # jaringan berisik -> dibiarkan exists=False
                profiles[handle] = info
                if index < len(wanted):
                    time.sleep(pause)
        finally:
            browser.close()
    return profiles


def candidates(name: str) -> list[str]:
    """Tebakan handle dari nama gym, untuk gym yang tidak punya website."""
    base = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    if not base:
        return []
    compact = base[:24]
    guesses = [compact]
    # sisipkan titik pada batas kata umum: noxgym -> nox.gym
    for word in ("gym", "fit", "fitness", "fitnes"):
        index = compact.find(word)
        if 0 < index <= 14:
            guesses.append(compact[:index] + "." + compact[index:])
            guesses.append(compact[:index] + "_" + compact[index:])
    return guesses[:3]


def verify_rows(rows: list[dict], discover: bool = False, pause: float = 1.2,
                progress=None) -> list[dict]:
    """Periksa tiap baris: IG-nya ada? public? benar akun gymnya?

    - private / tidak cocok -> kolom instagram dikosongkan, alasannya dicatat
    - discover=True -> gym tanpa IG dicoba tebak handlenya (maks 3 tebakan),
      hanya diterima kalau profilnya sendiri membuktikan (nama/bio menyebut gym)
    """
    from .social import _tokens

    def report(**kw):
        if progress:
            try:
                progress(kw)
            except Exception:
                pass

    for row in rows:
        row.setdefault("ig_followers", "")
        row.setdefault("ig_status", "")

    # 1. kumpulkan handle yang perlu diperiksa
    handles: list[str] = []
    for row in rows:
        link = row.get("instagram") or ""
        if link:
            handles.append(link.rstrip("/").split("/")[-1])
    if discover:
        for row in rows:
            if not row.get("instagram"):
                handles.extend(candidates(row.get("name", "")))

    if not handles:
        return rows

    report(stage="ig", done=0, total=len(handles))
    profiles = fetch_profiles(handles, pause=pause)

    def checked(handle: str) -> dict:
        return profiles.get(handle, {"exists": False, "private": False})

    # 2. verifikasi yang sudah ada
    for row in rows:
        link = row.get("instagram") or ""
        if not link:
            continue
        handle = link.rstrip("/").split("/")[-1]
        info = checked(handle)
        tokens = _tokens(row.get("name", ""))
        if not info["exists"]:
            row["instagram"], row["ig_status"] = "", "profil tidak ditemukan"
        elif info["private"]:
            row["instagram"], row["ig_status"] = "", "PRIVATE - dibuang"
        elif not bio_relevant(handle, info["display_name"], info["bio"], tokens):
            row["instagram"], row["ig_status"] = "", "bukan akun gym - dibuang"
        else:
            row["ig_status"] = "public"
            row["ig_followers"] = info["followers"]

    # 3. discovery untuk yang belum punya IG
    if discover:
        for row in rows:
            if row.get("instagram"):
                continue
            tokens = _tokens(row.get("name", ""))
            for handle in candidates(row.get("name", "")):
                info = checked(handle)
                if not info["exists"] or info["private"]:
                    continue
                if bio_relevant(handle, info["display_name"], info["bio"], tokens):
                    row["instagram"] = f"https://www.instagram.com/{handle}"
                    row["ig_status"] = "public (dari IG)"
                    row["ig_followers"] = info["followers"]
                    row["social_source"] = "instagram"
                    break

    kept = sum(1 for row in rows if row.get("instagram"))
    report(stage="ig", done=len(handles), total=len(handles), kept=kept)
    return rows
