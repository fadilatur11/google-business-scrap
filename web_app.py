"""Web app: scraper nomor gym per kota dari Google Maps, langsung ke Excel.

Jalankan: python3 web_app.py  lalu buka http://127.0.0.1:5000
Tanpa API key.
"""

import os
import sys

from flask import Flask, jsonify, render_template, request

from gymfinder import maps, maps_jobs

app = Flask(__name__, template_folder="web/templates")


@app.get("/")
@app.get("/maps")
def maps_page():
    return render_template("maps.html")


@app.post("/api/maps/scrape")
def maps_start():
    payload = request.get_json(silent=True) or {}
    city = (payload.get("city") or "").strip()
    if not city:
        return jsonify({"error": "kota wajib diisi"}), 400

    options = {
        "keyword": (payload.get("keyword") or "gym").strip(),
        "city": city,
        "limit": int(payload.get("limit") or 0) or None,  # 0/kosong = unlimited
        "pause": payload.get("pause") or 1.2,
        "social": payload.get("social", True),
        "keep_all": bool(payload.get("keep_all")),
        "ig_verify": payload.get("ig_verify", True),
        "ig_discover": bool(payload.get("ig_discover")),
    }
    return jsonify({"job_id": maps_jobs.create(options)})


@app.get("/api/maps/job/<job_id>")
def maps_status(job_id: str):
    job = maps_jobs.get(job_id)
    if not job:
        return jsonify({"error": "job tidak ditemukan"}), 404
    return jsonify(
        {
            "status": job["status"],
            "stage": job["stage"],
            "error": job["error"],
            "done": job["done"],
            "total": job["total"],
            "log": job["log"][-40:],
            "excel_path": job.get("excel_path", ""),
            "found": job.get("found", 0),
            "unique": job.get("unique", 0),
            "filtered": job.get("filtered", 0),
            "dropped_filter": job.get("dropped_filter", 0),
            "failed_count": job.get("failed_count", 0),
            "exported": len(job["rows"]),
            "rows": job["rows"] if job["status"] == "done" else [],
        }
    )


@app.get("/api/maps/export")
def maps_export():
    """Unduh hasil sebagai .xlsx (sudah urut A-Z)."""
    job_id = request.args.get("job_id", "")
    job = maps_jobs.get(job_id)
    if not job or job["status"] != "done":
        return jsonify({"error": "job belum selesai"}), 404

    city = job["options"].get("city", "hasil")
    slug = "".join(c if c.isalnum() else "-" for c in city.lower()).strip("-") or "hasil"
    path = job.get("excel_path") or f"/tmp/gym-{slug}-{job_id}.xlsx"
    if not os.path.exists(path):
        maps.to_xlsx(job["rows"], path)
    with open(path, "rb") as handle:
        body = handle.read()
    return body, 200, {
        "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "Content-Disposition": f'attachment; filename="gym-{slug}.xlsx"',
    }


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    print(f"gymfinder web: http://127.0.0.1:{port}")
    sys.exit(app.run(host="127.0.0.1", port=port, debug=False))
