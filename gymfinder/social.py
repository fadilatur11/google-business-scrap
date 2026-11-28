"""Cari link Instagram / TikTok resmi sebuah gym, tanpa mesin pencari.

Kenapa bukan Google/Bing/DDG: semuanya sudah diuji dan menolak query otomatis
(CAPTCHA / 403 / hasil sampah). Maka jalur yang dipakai hanya sumber yang
memang menyebut dirinya sendiri:

  1. website resmi gym (link authority dari Google Maps) -> cari tautan sosial
  2. halaman hasil Maps sendiri (kadang profil menaut IG)

Prinsip "relevan" dijaga ketat:
  - username IG/TikTok harus mengandung kata kunci nama gym, ATAU
  - teks di sekitar tautan (di halaman yang sama) menyebut nama gym
Kalau tidak lolos salah satu, kolomnya dibiarkan kosong — bukan dikarang.
"""

from __future__ import annotations

import re
import time
from urllib.parse import urlparse

import requests

from .model import Store

USER_AGENT = "gymfinder/0.1 (personal research tool)"

_IG = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{3,30})", re.IGNORECASE)
_TT = re.compile(r"https?://(?:www\.)?tiktok\.com/@([A-Za-z0-9_.]{3,30})", re.IGNORECASE)

# path Instagram yang bukan akun
_IG_NOT_ACCOUNT = {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "share"}

_STOPWORDS = {
    "gym", "fitness", "fitnes", "center", "centre", "club", "studio", "sport",
    "sports", "sanggar", "senam", "the", "dan", "and", "of", "di", "kota",
    "kebugaran", "pusat", "tempat", "pt", "cv", "ud",
}


def _tokens(name: str) -> list[str]:
    """Kata pembeda dari nama gym, tanpa kata umum seperti 'gym'/'fitness'."""
    raw = re.findall(r"[a-z0-9]+", (name or "").lower())
    words = [w for w in raw if len(w) >= 3 and w not in _STOPWORDS]
    return words or raw


def _looks_relevant(handle: str, name: str, context: str = "") -> bool:
    """Benarkah akun ini milik gym tersebut?

    Aturan ketat, karena halaman hotel/portal sering menyebut banyak nama:
      1. username harus memuat kata pembeda nama gym, atau
      2. username memuat kata pertama nama gym DAN halaman hanya membahas gym itu
         (konteks menyebut kata pertama, bukan sekadar satu kata umum)
    """
    handle_l = handle.lower().replace("_", "").replace(".", "")
    words = _tokens(name)
    if not words:
        return False

    if any(word in handle_l for word in words):
        return True

    # aturan 2: kata pembeda pertama harus muncul di username
    first = words[0].lower()
    context_l = (context or "").lower()
    return first in handle_l and first in context_l


def _host(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except ValueError:
        return ""


def from_page(url: str, gym_name: str, store: Store | None = None, timeout: int = 20) -> dict:
    """Ambil link IG/TikTok dari satu halaman. Menghormati robots.txt lewat enrich."""
    from . import enrich

    result = {"instagram": "", "tiktok": "", "social_source": ""}
    if not url:
        return result

    host = _host(url)
    if not host:
        return result

    # jangan menembak domain sosial langsung (nanti malah jadi tautan diri sendiri)
    if any(domain in host for domain in ("instagram.com", "tiktok.com", "facebook.com")):
        return result

    if store is not None and not enrich._check_robots(url, store):
        return result

    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "id,en"},
            timeout=timeout,
            allow_redirects=True,
        )
        response.raise_for_status()
    except requests.RequestException:
        return result

    if "text/html" not in response.headers.get("Content-Type", ""):
        return result

    html = response.text[:500_000]
    text = re.sub(r"<[^>]+>", " ", html)

    for handle in _IG.findall(html):
        if handle.lower() in _IG_NOT_ACCOUNT:
            continue
        if _looks_relevant(handle, gym_name, text):
            result["instagram"] = f"https://www.instagram.com/{handle}"
            result["social_source"] = "website"
            break

    for handle in _TT.findall(html):
        if _looks_relevant(handle, gym_name, text):
            result["tiktok"] = f"https://www.tiktok.com/@{handle}"
            result["social_source"] = result["social_source"] or "website"
            break

    return result


def enrich_rows(rows: list[dict], store: Store | None = None, pause: float = 0.8, verbose: bool = True) -> list[dict]:
    """Isi kolom instagram/tiktok untuk setiap baris yang punya website."""
    total = sum(1 for row in rows if row.get("website"))
    if verbose:
        print(f"  cek sosial di {total} website gym…")
    done = 0
    for row in rows:
        row.setdefault("instagram", "")
        row.setdefault("tiktok", "")
        row.setdefault("social_source", "")
        website = row.get("website") or ""
        if not website:
            continue
        done += 1
        found = from_page(website, row.get("name", ""), store=store)
        row.update({k: v for k, v in found.items() if v})
        if verbose and (found["instagram"] or found["tiktok"]):
            label = found["instagram"] or found["tiktok"]
            print(f"    [{done}/{total}] {row.get('name','')[:30]:32} {label}")
        time.sleep(pause)
    return rows
