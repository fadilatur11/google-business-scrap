"""Enrichment opsional: ambil nomor HP dari website gym.

Aturan yang dipegang:
  - hormati robots.txt (kalau dilarang, situs dilewati dan dicatat)
  - hanya 1 halaman per situs (homepage), tidak merayapi seluruh situs
  - hanya nomor yang muncul di halaman itu yang diambil, tidak menebak
"""

import re
import time
from urllib.parse import urljoin, urlparse

import requests

from . import phones

USER_AGENT = "gymfinder/0.1 (OpenStreetMap data; personal research tool)"
TIMEOUT = 15

# kandidat nomor Indonesia di teks bebas
_PHONE_RE = re.compile(
    r"""(?:
        (?:\+62|62|0)\s?8[\d\s\-().]{7,14}       # seluler
      | \(?0\d{2,3}\)?[\s\-.]?\d{3,4}[\s\-.]?\d{3,4}  # telepon tetap
    )""",
    re.VERBOSE,
)
_TEL_HREF = re.compile(r"""href=["']tel:([^"']+)["']""", re.IGNORECASE)
_WA_HREF = re.compile(r"""(?:wa\.me/|whatsapp\.com/send\?phone=)(\d{8,15})""", re.IGNORECASE)
_IGNORE = re.compile(
    r"(tahun|year|tgl|tanggal|jam|pukul|harga|price|rp|total|no\.?|nomor|"
    r"\d{4}\s*[-/]\s*\d{4})",
    re.IGNORECASE,
)


def _allowed(robots_text: str, path: str, agent: str = "*") -> bool:
    """Parser robots.txt sederhana: cukup untuk situs kecil."""
    if not robots_text:
        return True
    applies = False
    disallow: list[str] = []
    allow: list[str] = []
    for raw in robots_text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            applies = value == agent or value == USER_AGENT.split("/")[0]
            continue
        if not applies:
            continue
        if key == "disallow" and value:
            disallow.append(value)
        elif key == "allow" and value:
            allow.append(value)
    if not disallow:
        return True
    # izin yang lebih spesifik menang
    for rule in allow:
        if path.startswith(rule):
            return True
    return not any(path.startswith(rule) for rule in disallow)


def _check_robots(url: str, store) -> bool:
    """True kalau boleh diambil. Hasil disimpan 24 jam di SQLite."""
    parsed = urlparse(url)
    host = parsed.netloc
    cached = store.get_robots(host) if store else None

    if cached and (time.time() - cached[0]) < 86400:
        rules = cached[1]
    else:
        robots_url = f"{parsed.scheme}://{host}/robots.txt"
        text = ""
        try:
            response = requests.get(
                robots_url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT
            )
            if response.status_code == 200:
                text = response.text[:200_000]
        except requests.RequestException:
            text = ""
        rules = {"text": text}
        if store:
            store.set_robots(host, rules)
    return _allowed(rules.get("text", ""), parsed.path or "/")


def _extract(text: str, html: str) -> tuple[str | None, str]:
    """Cari nomor di tel: link, tautan WhatsApp, lalu teks bebas."""
    for raw in _TEL_HREF.findall(html):
        normalized = phones.normalize(raw)
        if normalized and phones.is_mobile(normalized):
            return normalized, "website:tel"
    for raw in _WA_HREF.findall(html):
        normalized = phones.normalize(raw)
        if normalized and phones.is_mobile(normalized):
            return normalized, "website:whatsapp"
    for match in _PHONE_RE.findall(text):
        if _IGNORE.search(text[max(0, text.find(match) - 40) : text.find(match)]):
            continue
        normalized = phones.normalize(match)
        if normalized and phones.is_mobile(normalized):
            return normalized, "website:text"
    return None, ""


def enrich(gym, store, verbose: bool = False) -> bool:
    """Isi gym.phone dari website gym kalau belum ada. Return True kalau berhasil."""
    if gym.phone or not gym.website:
        return False
    if not _check_robots(gym.website, store):
        if verbose:
            print(f"    robots.txt menolak: {gym.website}")
        return False
    try:
        response = requests.get(
            gym.website,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "id,en"},
            timeout=TIMEOUT,
            allow_redirects=True,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        if verbose:
            print(f"    gagal ambil {gym.website}: {type(error).__name__}")
        return False

    if "text/html" not in response.headers.get("Content-Type", ""):
        return False

    html = response.text[:400_000]
    text = re.sub(r"<[^>]+>", " ", html)
    phone, source = _extract(text, html)
    if not phone:
        return False
    gym.phone = phone
    gym.phone_source = source
    return True


def fix_relative(base: str, link: str) -> str:
    return urljoin(base, link)
