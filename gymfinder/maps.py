"""Scrape nomor telepon + link Google Maps lewat browser headless.

Tanpa API key. Halaman Maps butuh JavaScript, jadi HTML mentah tidak cukup
(dibuktikan: curl 214 KB, nol angka nomor). Chromium sungguhan bisa.

Alurnya:
  1. buka  maps/search/<kata kunci>+<kota>
  2. gulir panel hasil sampai daftar nama stabil
  3. buka tiap tempat (satu per satu) dan baca nama, alamat, nomor, link
  4. tutup browser, kembalikan list of dict

Yang TIDAK dilakukan: menyelesaikan CAPTCHA, login dengan akun, atau menembus
pemblokiran. Kalau Google menampilkan tantangan, proses berhenti dan melapor.
"""

from __future__ import annotations

import re
import time

from . import phones

# selector ini mengandalkan struktur Maps; kalau Google mengubah markup,
# daftar hasil akan kosong dan kita melaporkannya, bukan mengarang data.
FEED = 'div[role="feed"]'
PLACE_LINK = 'div[role="feed"] a[href*="/maps/place/"]'

# nomor Indonesia seperti yang tampil di Maps: 0822-2881-1833 / (0335) 123456
_PHONE_TEXT = re.compile(
    r"(\+62[\s\-]?\d[\d\s\-]{7,15}|\b0\d{2,3}[\s\-]?\d{3,4}[\s\-]?\d{3,4}\b)"
)


def _launch(pw, headless: bool = True):
    """Coba beberapa cara meluncurkan Chromium yang ada di mesin."""
    errors = []
    for kwargs in (
        {"channel": "chromium"},
        {"executable_path": "/usr/bin/google-chrome"},
        {"executable_path": "/usr/bin/chromium-browser"},
        {"executable_path": "/snap/bin/chromium"},
        {},
    ):
        try:
            return pw.chromium.launch(headless=headless, args=["--no-sandbox"], **kwargs)
        except Exception as error:  # coba kandidat berikutnya
            errors.append(f"{kwargs}: {type(error).__name__}")
    raise RuntimeError("tidak bisa meluncurkan Chromium. Dicoba: " + "; ".join(errors))


def _collect_links(page, limit: int | None) -> list[str]:
    """Gulir feed sampai tautan berhenti bertambah (atau cap `limit` tercapai).

    limit None/0 = tanpa batas: gulir sampai Google benar-benar kehabisan hasil.
    """
    page.wait_for_selector(FEED, timeout=25_000)
    seen: list[str] = []
    stale = 0
    for _ in range(400):  # 400 iterasi gulir = ratusan tempat, cukup untuk "unlimited"
        links = page.eval_on_selector_all(
            PLACE_LINK, "els => els.map(e => e.getAttribute('href'))"
        )
        fresh = [l for l in links if l and l not in seen]
        if fresh:
            seen.extend(fresh)
            stale = 0
        else:
            stale += 1
            if stale >= 4:
                break
        if limit and len(seen) >= limit:
            break
        page.eval_on_selector(FEED, "el => el.scrollBy(0, el.scrollHeight)")
        page.wait_for_timeout(1200)
    # buang duplikat sambil menjaga urutan
    unique: list[str] = []
    for link in seen:
        if link not in unique:
            unique.append(link)
    return unique[:limit] if limit else unique


def _read_place(page, timeout: int = 15_000) -> dict:
    """Baca satu halaman detail tempat."""
    page.wait_for_selector("h1", timeout=timeout)
    name = (page.text_content("h1") or "").strip()

    # alamat: tombol dengan data-item-id="address"
    address = ""
    for selector in ('button[data-item-id="address"]', '[data-item-id="address"]'):
        element = page.query_selector(selector)
        if element:
            address = (element.get_attribute("aria-label") or element.text_content() or "").strip()
            address = re.sub(r"^Alamat:\s*", "", address)
            break

    # nomor: tombol dengan data-item-id berawalan "phone"
    phone_raw = ""
    for selector in ('button[data-item-id^="phone"]', '[data-item-id^="phone"]'):
        element = page.query_selector(selector)
        if element:
            phone_raw = (element.get_attribute("aria-label") or element.text_content() or "").strip()
            break
    if not phone_raw:
        match = _PHONE_TEXT.search(page.inner_text("body") or "")
        phone_raw = match.group(1) if match else ""

    phone_raw = re.sub(r"^(Telepon|Phone):\s*", "", phone_raw)
    normalized = phones.normalize(phone_raw)

    rating = ""
    element = page.query_selector('div[role="main"] span[aria-label*="bintang"]')
    if element:
        rating = (element.get_attribute("aria-label") or "").strip()

    website = ""
    element = page.query_selector('a[data-item-id="authority"]')
    if element:
        website = element.get_attribute("href") or ""

    # kategori Google, mis. "Tempat Fitness", "Pusat kebugaran", "Gym"
    category = ""
    for selector in ('button[jsaction*="category"]', 'button.DkEaL', '[jsaction*="pane.rating.category"]'):
        element = page.query_selector(selector)
        if element:
            category = (element.text_content() or "").strip()
            break

    return {
        "name": name,
        "category": category,
        "address": address,
        "phone": normalized or "",
        "phone_raw": phone_raw,
        "whatsapp": phones.wa_link(normalized) if normalized else "",
        "rating": rating,
        "website": website,
        "maps_url": page.url.split("&entry=")[0] if "/maps/place/" in page.url else page.url,
    }


def scrape(
    keyword: str,
    city: str,
    limit: int | None = None,
    headless: bool = True,
    pause: float = 1.5,
    verbose: bool = True,
    progress=None,
) -> list[dict]:
    """Cari `keyword` di `city`, buka tiap hasil, kembalikan data kontaknya.

    `limit` None/0 = semua hasil yang Google berikan (unlimited).
    `progress` opsional: dipanggil dengan dict {stage, done, total, name, phone}
    agar UI web bisa menampilkan kemajuan.
    """
    from playwright.sync_api import sync_playwright

    def report(**kw):
        if progress:
            try:
                progress(kw)
            except Exception:
                pass

    query = f"{keyword} {city}".replace(" ", "+")
    start_url = f"https://www.google.com/maps/search/{query}?hl=id"
    report(stage="mulai", done=0, total=0)

    results: list[dict] = []
    with sync_playwright() as pw:
        browser = _launch(pw, headless=headless)
        context = browser.new_context(
            locale="id-ID",
            timezone_id="Asia/Jakarta",
            viewport={"width": 1400, "height": 1000},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        page.goto(start_url, timeout=60_000, wait_until="domcontentloaded")

        # kalau langsung dibawa ke satu tempat, tidak ada daftar untuk digulir
        if "/maps/place/" in page.url:
            results.append(_read_place(page))
            browser.close()
            return results

        try:
            links = _collect_links(page, limit)
        except Exception as error:
            browser.close()
            raise RuntimeError(
                "daftar hasil tidak muncul. Kemungkinan Google menampilkan "
                f"tantangan/CAPTCHA atau markup berubah ({type(error).__name__})."
            ) from error

        if verbose:
            print(f"  {len(links)} tempat ditemukan, membuka satu per satu…")
        report(stage="daftar", done=0, total=len(links))

        failed: list[str] = []
        for index, href in enumerate(links, 1):
            try:
                page.goto(href, timeout=45_000, wait_until="domcontentloaded")
                info = _read_place(page)
                info["query"] = f"{keyword} {city}"
                results.append(info)
                if verbose:
                    mark = info["phone"] or "—"
                    print(f"  [{index}/{len(links)}] {info['name'][:36]:38} {mark}")
                report(stage="tempat", done=index, total=len(links),
                       name=info["name"], phone=info["phone"])
            except Exception as error:
                if verbose:
                    print(f"  [{index}/{len(links)}] gagal: {type(error).__name__}")
                failed.append(href)
                report(stage="tempat", done=index, total=len(links),
                       name="", phone="", error=type(error).__name__)
            time.sleep(pause)

        if failed:
            report(stage="gagal_baca", count=len(failed), urls=failed[:20])
        browser.close()
    return results


def to_xlsx(rows: list[dict], path: str) -> str:
    """Tulis hasil ke Excel (.xlsx), urut abjad nama (A-Z, tanpa peduli huruf besar)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Gym"

    headers = [
        "Nama", "Nomor HP", "WhatsApp", "Instagram", "IG Pengikut", "IG Status", "TikTok",
        "Alamat", "Rating", "Link Google Maps", "Website", "Sumber sosial", "Kata kunci",
    ]
    keys = [
        "name", "phone", "whatsapp", "instagram", "ig_followers", "ig_status", "tiktok",
        "address", "rating", "maps_url", "website", "social_source", "query",
    ]
    sheet.append(headers)

    head_fill = PatternFill("solid", fgColor="0F766E")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(vertical="center")
        cell.fill = head_fill

    # urut abjad: "Anytime" dan "anytime" dianggap sama
    ordered = sorted(rows, key=lambda row: (row.get("name") or "").casefold())
    for row in ordered:
        sheet.append([row.get(key, "") or "" for key in keys])

    widths = [34, 18, 30, 30, 12, 22, 26, 52, 10, 44, 30, 14, 22]
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{sheet.max_row}"

    workbook.save(path)
    return path


# Kata yang menandakan tempatnya memang gym/fitness, bukan warung atau MLM.
_RELEVANT = re.compile(
    r"(gym|gymnasi|fitnes|fitness|fit\s*n\s*go|workout|sport|senam|sanggar|"
    r"pilates|yoga|body\s*builder|bodybuild|bugar|kebugaran|gor\b|club|studio|"
    r"health\s*club|aerobik|zumba|boxing|muaythai|bela\s*diri|karate|angkatan)",
    re.IGNORECASE,
)

# Nama yang biasanya bukan tempat latihan: MLM suplemen, warung, toko.
_NOISE = re.compile(
    r"(herbalife|nutrisi|diet\s*sehat|melangsing|toko\s*alat|rm\s|rumah\s*makan|"
    r"warung|playland|apotek|klinik\s*kecantikan)",
    re.IGNORECASE,
)


_CATEGORY_OK = re.compile(
    r"(fitnes|kebugaran|gym|senam|pilates|yoga|bela\s*diri|tinju|boxing|"
    r"angkat\s*beban|aerobik|zumba|sport|olahraga|sports?\s*centre|recreation)",
    re.IGNORECASE,
)

# kategori Google yang jelas BUKAN gym
_CATEGORY_NOISE = re.compile(
    r"(toko|shop|store|restoran|rumah\s*makan|cafe|kafe|apotek|hotel|"
    r"minimarket|supermarket|tempat\s*ibadah|sekolah|kantor)",
    re.IGNORECASE,
)


def is_relevant(row: dict) -> bool:
    """True kalau tempat ini masuk akal sebagai gym/tempat latihan.

    Kategori Google dipakai lebih dulu (lebih akurat daripada nama), lalu nama
    sebagai cadangan — supaya gym bernama "MP Fit Pro" atau "Nox" tidak hilang
    hanya karena namanya tidak memuat kata "gym".
    """
    name = row.get("name", "")
    category = row.get("category", "") or ""

    if _NOISE.search(name) or _CATEGORY_NOISE.search(category):
        return False

    if _CATEGORY_OK.search(category):
        return True

    return bool(_RELEVANT.search(name))


def filter_relevant(rows: list[dict]) -> list[dict]:
    """Buang hasil yang jelas bukan gym."""
    return [row for row in rows if is_relevant(row)]


def _place_key(row: dict) -> str:
    """Kunci dedupe: nama + awal alamat, tanpa tanda baca."""
    name = re.sub(r"[^a-z0-9]", "", (row.get("name") or "").lower())
    addr = re.sub(r"[^a-z0-9]", "", (row.get("address") or "").lower())[:60]
    return f"{name}|{addr}"


def merge_rows(batches: list[dict]) -> list[dict]:
    """Gabungkan hasil dari beberapa kata kunci, buang duplikat tempat.

    Tempat yang sama ditemukan lewat "gym" dan "fitness" jadi satu baris;
    kolom yang kosong diisi dari baris keduanya (mis. satu tidak punya nomor).
    """
    merged: dict[str, dict] = {}
    for row in batches:
        key = _place_key(row)
        if not key.strip("|"):
            continue
        existing = merged.get(key)
        if existing is None:
            merged[key] = dict(row)
            continue
        for field in ("phone", "whatsapp", "website", "instagram", "tiktok",
                      "rating", "address", "maps_url", "ig_followers", "ig_status"):
            if not existing.get(field) and row.get(field):
                existing[field] = row[field]
    return list(merged.values())
