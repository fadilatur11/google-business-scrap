"""Job runner untuk scraper Google Maps (dipakai GUI web).

Berbeda dengan jobs.py (OSM/Places), job ini menggerakkan Chromium sehingga
butuh waktu puluhan detik. Karena itu progresnya dilaporkan per tempat.
"""

import os
import threading
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from . import ig, maps, social

OUT_DIR = Path(os.environ.get("GYMFINDER_OUT", Path(__file__).resolve().parent.parent / "out"))

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def _patch(job_id: str, **fields) -> None:
    with _lock:
        job = _jobs.get(job_id)
        if job:
            job.update(fields)


def _log(job_id: str, message: str) -> None:
    with _lock:
        job = _jobs.get(job_id)
        if job:
            job["log"].append(message)


def create(options: dict) -> str:
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _jobs[job_id] = {
            "id": job_id,
            "options": options,
            "status": "queued",
            "stage": "menunggu",
            "done": 0,
            "total": 0,
            "log": [],
            "rows": [],
            "excel_path": "",
            "found": 0,
            "failed_count": 0,
            "error": "",
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "finished_at": "",
        }
    threading.Thread(target=_run, args=(job_id,), daemon=True).start()
    return job_id


def get(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def _run(job_id: str) -> None:
    options = (_jobs.get(job_id) or {}).get("options", {})
    # kata kunci bisa lebih dari satu: "gym, fitness" -> OR, dijalankan bergantian
    keywords = [k.strip() for k in (options.get("keyword") or "gym").split(",") if k.strip()]
    if not keywords:
        keywords = ["gym"]
    city = options.get("city", "")
    _patch(job_id, status="running", stage="membuka Google Maps")

    def progress(info: dict) -> None:
        stage = info.get("stage", "")
        if stage == "mulai":
            _patch(job_id, stage="membuka Google Maps")
        elif stage == "daftar":
            _patch(job_id, stage="membaca daftar hasil", total=info.get("total", 0))
            _log(job_id, f"[{info.get('keyword', '')}] {info.get('total', 0)} tempat ditemukan")
        elif stage == "gagal_baca":
            _patch(job_id, failed_count=_jobs[job_id].get("failed_count", 0) + info.get("count", 0))
            _log(job_id, f"[{info.get('keyword','')}] {info.get('count', 0)} tempat gagal dibaca")
        elif stage == "tempat":
            done, total = info.get("done", 0), info.get("total", 0)
            _patch(job_id, stage=f"[{info.get('keyword', '')}] membuka tempat {done}/{total}",
                   done=done, total=total)
            name, phone = info.get("name"), info.get("phone")
            if name:
                _log(job_id, f"{name} — {phone or 'tanpa nomor'}")

    def make_progress(kw: str):
        def wrapped(info: dict) -> None:
            info["keyword"] = kw
            progress(info)
        return wrapped

    try:
        batches: list[dict] = []
        for keyword in keywords:
            rows = maps.scrape(
                keyword,
                city,
                limit=options.get("limit") or None,  # 0/kosong = unlimited, per kata kunci
                headless=True,
                pause=float(options.get("pause") or 1.2),
                verbose=False,
                progress=make_progress(keyword),
            )
            batches.extend(rows)
    except Exception as error:
        _patch(job_id, status="error", stage="gagal", error=str(error))
        _log(job_id, f"{type(error).__name__}: {error}")
        if not isinstance(error, RuntimeError):
            _log(job_id, traceback.format_exc(limit=2))
        return

    rows = maps.merge_rows(batches)
    _patch(job_id, found=len(batches), unique=len(rows))
    if keywords:
        _log(job_id, f"total {len(batches)} ditemukan via {len(keywords)} kata kunci -> {len(rows)} unik")
    if not rows:
        _patch(job_id, status="error", stage="gagal",
               error="Tidak ada tempat ditemukan. Coba kata kunci atau kota lain.")
        return

    if not options.get("keep_all"):
        before = len(rows)
        rows = maps.filter_relevant(rows)
        _patch(job_id, filtered=len(rows), dropped_filter=before - len(rows))
        _log(job_id, f"Filter relevansi: {before} -> {len(rows)} tempat "
                     f"({before - len(rows)} bukan gym/duplikat dibuang)")

    if options.get("social", True):
        _patch(job_id, stage="cek Instagram/TikTok dari website gym")
        try:
            rows = social.enrich_rows(rows, verbose=False)
        except Exception as error:  # sosial opsional, jangan gagalkan seluruh job
            _log(job_id, f"pencarian sosial dilewati: {type(error).__name__}")

    # verifikasi IG: pastikan public, bukan private, dan benar akun gymnya
    if options.get("ig_verify", True):
        discover = bool(options.get("ig_discover"))

        def ig_progress(info: dict) -> None:
            if info.get("stage") == "ig":
                done, total = info.get("done", 0), info.get("total", 0)
                _patch(job_id, stage=f"cek profil IG {done}/{total}", done=done, total=total)

        _patch(job_id, stage="verifikasi akun Instagram")
        try:
            rows = ig.verify_rows(rows, discover=discover, progress=ig_progress)
            public = sum(1 for row in rows if (row.get("ig_status") or "").startswith("public"))
            dropped = sum(1 for row in rows if "dibuang" in (row.get("ig_status") or ""))
            _log(job_id, f"IG public: {public}, dibuang (private/tidak cocok): {dropped}")
        except Exception as error:
            _log(job_id, f"verifikasi IG dilewati: {type(error).__name__}")

    # urut abjad supaya tabel dan Excel sama
    rows.sort(key=lambda row: (row.get("name") or "").casefold())

    # tulis Excel langsung saat selesai, supaya path-nya bisa ditampilkan
    city = options.get("city", "hasil")
    slug = "".join(c if c.isalnum() else "-" for c in city.lower()).strip("-") or "hasil"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    excel_path = OUT_DIR / f"gym-{slug}-{job_id}.xlsx"
    try:
        maps.to_xlsx(rows, str(excel_path))
        excel_path = str(excel_path)
        _log(job_id, f"Excel tersimpan: {excel_path}")
    except Exception as error:
        excel_path = ""
        _log(job_id, f"Gagal menulis Excel: {type(error).__name__}: {error}")

    _patch(
        job_id,
        status="done",
        stage="selesai",
        rows=rows,
        total=len(rows),
        done=len(rows),
        exported=len(rows),
        excel_path=str(excel_path),
        finished_at=datetime.now().isoformat(timespec="seconds"),
    )
    with_phone = sum(1 for row in rows if row.get("phone"))
    _log(job_id, f"selesai: {len(rows)} tempat, {with_phone} punya nomor")
