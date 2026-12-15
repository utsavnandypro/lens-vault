import os
from pathlib import Path
from flask import Flask, render_template, jsonify
from PIL import Image, ExifTags, ImageOps
from prometheus_flask_exporter import PrometheusMetrics

app = Flask(__name__)
metrics = PrometheusMetrics(app)

PHOTOS_DIR = Path(os.environ.get("PHOTOS_DIR", "/data/photos"))
THUMBS_DIR = Path(os.environ.get("THUMBS_DIR", "/data/thumbnails"))
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
THUMBS_DIR.mkdir(parents=True, exist_ok=True)


def format_exposure(val):
    if not val:
        return None
    try:
        fval = float(val)
        if 0 < fval < 1:
            return f"1/{round(1 / fval)}s"
        return f"{round(fval, 2)}s"
    except Exception:
        return str(val)


def extract_exif(img_path: Path) -> dict:
    meta = {
        "camera": "Unknown Camera",
        "lens": "—",
        "focal_length": "—",
        "aperture": "—",
        "shutter": "—",
        "iso": "—",
        "date_taken": "—",
        "resolution": "—",
    }
    try:
        with Image.open(img_path) as img:
            meta["resolution"] = f"{img.width} × {img.height}"
            raw_exif = img.getexif()
            if not raw_exif:
                return meta

            decoded = {ExifTags.TAGS.get(k, k): v for k, v in raw_exif.items()}
            ifd = raw_exif.get_ifd(0x8769) or {}
            decoded.update({ExifTags.TAGS.get(k, k): v for k, v in ifd.items()})

            make = str(decoded.get("Make", "")).strip()
            model = str(decoded.get("Model", "")).strip()
            if model:
                meta["camera"] = model if make.lower() in model.lower() else f"{make} {model}".strip()

            if decoded.get("LensModel"):
                meta["lens"] = str(decoded["LensModel"]).strip()
            if decoded.get("FocalLength"):
                meta["focal_length"] = f"{round(float(decoded['FocalLength']), 1)}mm"
            if decoded.get("FNumber"):
                meta["aperture"] = f"f/{round(float(decoded['FNumber']), 1)}"
            if decoded.get("ExposureTime"):
                meta["shutter"] = format_exposure(decoded["ExposureTime"]) or "—"
            if decoded.get("ISOSpeedRatings"):
                meta["iso"] = f"ISO {decoded['ISOSpeedRatings']}"
            if decoded.get("DateTimeOriginal"):
                meta["date_taken"] = str(decoded["DateTimeOriginal"]).split(" ")[0].replace(":", "-")
    except Exception:
        pass
    return meta


def ensure_thumbnail(img_path: Path) -> str:
    thumb_name = f"{img_path.stem}.webp"
    thumb_path = THUMBS_DIR / thumb_name
    if not thumb_path.exists() or thumb_path.stat().st_mtime < img_path.stat().st_mtime:
        with Image.open(img_path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((720, 720))
            img.save(thumb_path, "WEBP", quality=82)
    return thumb_name


def scan_gallery():
    items = []
    for file in sorted(PHOTOS_DIR.iterdir()):
        if file.is_file() and file.suffix.lower() in SUPPORTED_EXTS:
            thumb = ensure_thumbnail(file)
            exif = extract_exif(file)
            items.append({
                "filename": file.name,
                "thumb_url": f"/thumbnails/{thumb}",
                "size_kb": round(file.stat().st_size / 1024, 1),
                "exif": exif,
            })
    return items


@app.route("/")
def index():
    photos = scan_gallery()
    return render_template("index.html", photos=photos)


@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "lens-vault"})


@app.route("/api/photos")
def api_photos():
    return jsonify({"count": len(scan_gallery()), "photos": scan_gallery()})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
