#!/usr/bin/env python3
"""Scrape nomor HP + link Google Maps gym per kota, langsung ke Excel.

Tanpa API key. Butuh Chromium (Playwright).

Contoh:
    python3 scrape_maps.py "gym" "Probolinggo" -o probolinggo.xlsx
    python3 scrape_maps.py "fitness center" "Kota Bandung" -o bandung.xlsx --limit 40
"""

import argparse
import sys

from gymfinder import ig, maps, social


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scrape_maps",
        description="Scrape nomor telepon + link Google Maps dari halaman pencarian Maps.",
    )
    parser.add_argument("keyword", nargs="?", default="gym",
                        help="kata kunci, boleh banyak dipisah koma: 'gym, fitness'")
    parser.add_argument("city", nargs="?", help="nama kota, mis. 'Probolinggo'")
    parser.add_argument("-o", "--output", help="file .xlsx (default gym-<kota>.xlsx)")
    parser.add_argument("--limit", type=int, default=None, help="maksimal tempat yang dibuka (default: semua / unlimited)")
    parser.add_argument("--pause", type=float, default=1.5, help="jeda antar tempat, detik (default 1.5)")
    parser.add_argument("--show", action="store_true", help="tampilkan jendela browser (bukan headless)")
    parser.add_argument("--csv", help="juga tulis CSV ke path ini")
    parser.add_argument("--all", dest="keep_all", action="store_true",
                        help="jangan buang hasil yang bukan gym (Herbalife, warung, toko)")
    parser.add_argument("--no-social", action="store_true",
                        help="lewati pencarian Instagram/TikTok dari website gym")
    parser.add_argument("--ig-guess", action="store_true",
                        help="coba tebak akun IG dari nama gym (buka profil IG-nya)")
    args = parser.parse_args(argv)

    if not args.city:
        parser.print_help()
        return 2

    slug = "".join(c if c.isalnum() else "-" for c in args.city.lower()).strip("-") or "hasil"
    output = args.output or f"gym-{slug}.xlsx"

    print(f"Mencari [{args.keyword}] di {args.city} …")
    try:
        rows = maps.scrape(
            args.keyword,
            args.city,
            limit=args.limit,
            headless=not args.show,
            pause=args.pause,
        )
    except RuntimeError as error:
        print(f"Gagal: {error}", file=sys.stderr)
        return 1

    if not rows:
        print("Tidak ada hasil.", file=sys.stderr)
        return 1

    total = len(rows)
    if not args.keep_all:
        rows = maps.filter_relevant(rows)
        print(f"\nFilter relevansi: {total} -> {len(rows)} tempat (pakai --all untuk melihat semua)")

    if not args.no_social:
        rows = social.enrich_rows(rows)
        rows = ig.verify_rows(rows, discover=args.ig_guess)

    maps.to_xlsx(rows, output)
    with_phone = sum(1 for r in rows if r["phone"])
    with_ig = sum(1 for r in rows if r.get("instagram"))
    with_tt = sum(1 for r in rows if r.get("tiktok"))
    public = sum(1 for r in rows if (r.get("ig_status") or "").startswith("public"))
    private = sum(1 for r in rows if "PRIVATE" in (r.get("ig_status") or ""))
    print(f"\n{len(rows)} tempat, {with_phone} nomor, {with_ig} IG (public: {public}, private dibuang: {private}), {with_tt} TikTok")
    print(f"Excel: {output}  (terurut A-Z)")

    if args.csv:
        import csv

        with open(args.csv, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"CSV  : {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
