"""Normalisasi nomor telepon Indonesia.

Menerima format apa pun yang muncul di OSM / website:
  +62 812-3456-7890, 0812 3456 7890, (0274) 512345, 0274-512345,
  62 21 555 1234, 021 5551234, p. 0812..., Telp: 0812...
"""

import re

_DIGITS = re.compile(r"\d+")


def _digits(text: str) -> str:
    return "".join(_DIGITS.findall(text or ""))


def normalize(raw: str) -> str | None:
    """Kembalikan nomor dalam format +62... atau None kalau tidak masuk akal.

    Aturan sederhana khas Indonesia:
      - buang semua non-digit
      - 0xxx  -> +62xxx       (0812 -> +62812, 021 -> +6221)
      - 8xxx  -> +628xxx      (812  -> +62812)
      - 62xxx -> +62xxx
    Lalu validasi panjang: seluler harus 9-15 digit, telepon tetap boleh
    lebih pendek (minimal 8 digit setelah +62).
    """
    if not raw:
        return None
    d = _digits(raw)
    if not d:
        return None

    if d.startswith("62"):
        d = d[2:]
    elif d.startswith("0"):
        d = d[1:]
    elif d.startswith("8"):
        pass
    else:
        # bukan nomor Indonesia yang bisa ditebak -> tolak
        return None

    if not d:
        return None
    # seluler: 8xx… ; telepon tetap: kode area (21, 274, …) diikuti nomor
    if d[0] == "8":
        if not 8 <= len(d) <= 13:
            return None
    else:
        if len(d) < 7:
            return None
    return "+62" + d


def is_mobile(normalized: str | None) -> bool:
    """True kalau nomor itu seluler (bisa dihubungi via WhatsApp)."""
    if not normalized:
        return False
    return normalized.startswith("+628")


def wa_link(normalized: str | None) -> str | None:
    """Tautan wa.me untuk nomor seluler."""
    if not is_mobile(normalized):
        return None
    return "https://wa.me/" + normalized[1:]  # +62812 -> 62812


def phone_from_tags(tags: dict) -> tuple[str | None, str]:
    """Ambil nomor pertama yang valid dari tag OSM.

    Mengembalikan (nomor, sumber) di mana sumber adalah key tag asalnya.
    """
    keys = (
        "phone",
        "contact:phone",
        "contact:mobile",
        "mobile",
        "telephone",
    )
    for key in keys:
        value = tags.get(key)
        if not value:
            continue
        # tag OSM kadang berisi beberapa nomor dipisah ';'
        for part in re.split(r"[;/]", value):
            normalized = normalize(part)
            if normalized:
                return normalized, key
    return None, ""
