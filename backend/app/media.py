"""Bounded, local decoding. Raw files never enter the shared catalog."""

import hashlib
import io
import os
import subprocess
import threading

import cv2
import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from .config import MAX_BYTES

register_heif_opener()
Image.MAX_IMAGE_PIXELS = 24000000
PDF_LOCK = threading.Lock()
cv2.setNumThreads(1)


def signature(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Arquivo vazio ou grande demais.")
    if data[:5] == b"%PDF-" and b"%%EOF" in data[-4096:]:
        return "pdf"
    if (
        12 <= int.from_bytes(data[:4], "big") <= len(data)
        and b"moov" in data
        and b"mdat" in data
        and data[4:8] == b"ftyp"
        and data[8:12]
        in (
            b"isom",
            b"mp41",
            b"mp42",
            b"qt  ",
            b"M4V ",
            b"avc1",
            b"iso2",
            b"iso5",
            b"iso6",
            b"dash",
        )
    ):
        return "video"
    try:
        with Image.open(io.BytesIO(data)) as im:
            if (
                im.format not in ["JPEG", "PNG", "WEBP", "HEIF"]
                or im.width * im.height > 24000000
            ):
                raise ValueError()
            im.verify()
        return "image"
    except Exception as e:
        raise ValueError(
            "Formato inválido. Use JPEG, PNG, WebP, HEIC, PDF, MP4 ou MOV."
        ) from e


def jpeg(im):
    im = ImageOps.exif_transpose(im)
    im.thumbnail((1440, 1440))
    out = io.BytesIO()
    im.convert("RGB").save(out, "JPEG", quality=87)
    return out.getvalue()


def descriptor(data):
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    tile = cv2.resize(gray, (32, 32)).astype(np.float32)
    coeff = cv2.dct(tile)[:8, :8]
    phash = np.packbits(coeff > np.median(coeff)).tobytes().hex()
    # Compact appearance embedding: HOG gradients and HSV distribution.
    hog = (
        cv2.HOGDescriptor((64, 64), (32, 32), (16, 16), (16, 16), 9)
        .compute(cv2.resize(gray, (64, 64)))
        .flatten()
    )
    hist = cv2.calcHist(
        [cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)],
        [0, 1],
        None,
        [12, 8],
        [0, 180, 0, 256],
    ).flatten()
    vector = np.concatenate(
        [hog / max(np.linalg.norm(hog), 1e-6), hist / max(np.linalg.norm(hist), 1e-6)]
    )
    return dict(hash=phash, embedding=vector.round(5).tolist())


def difference(a, b):
    return (int(a["hash"], 16) ^ int(b["hash"], 16)).bit_count()


def comparison_input(blob):
    return descriptor(blob), orb_features(blob)


def compare(a, b, *, prepared=None):
    da = prepared[0] if prepared else descriptor(a)
    db = descriptor(b)
    if (
        difference(da, db) <= 3
        and np.linalg.norm(np.array(da["embedding"]) - db["embedding"]) < 0.55
    ):
        # Uniform walls and sky collapse to the same perceptual hash.
        if np.std(cv2.imdecode(np.frombuffer(a, np.uint8), 0)) > 10:
            return 0.98
        return 0
    return orb_score(
        prepared[1] if prepared else orb_features(a), orb_features(b), da, db
    )


def orb_features(blob):
    """Extract once per image for repeated pairwise comparisons."""
    gray = cv2.imdecode(np.frombuffer(blob, np.uint8), 0)
    return cv2.ORB_create(nfeatures=900).detectAndCompute(gray, None)


def orb_score(left, right, da, db):
    ka, xa = left
    kb, xb = right
    if xa is None or xb is None or len(xb) < 2:
        return 0
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(xa, xb, k=2)
    good = [m for m, n in matches if m.distance < 0.72 * n.distance]
    if len(good) < 10:
        return 0
    _, mask = cv2.findHomography(
        np.float32([ka[m.queryIdx].pt for m in good]),
        np.float32([kb[m.trainIdx].pt for m in good]),
        cv2.RANSAC,
        4,
    )
    if mask is None or mask.sum() < 9:
        return 0
    return min(
        0.96,
        round(
            0.35 + 0.45 * mask.mean() + 0.1 * np.dot(da["embedding"], db["embedding"]),
            3,
        ),
    )


def ocr(data):
    try:
        return (
            subprocess.run(
                [
                    "tesseract",
                    "stdin",
                    "stdout",
                    "-l",
                    os.getenv("OCR_LANG", "eng"),
                    "--psm",
                    "11",
                ],
                input=data,
                capture_output=True,
                timeout=7,
                check=True,
            )
            .stdout.decode(errors="ignore")[:5000]
            .strip()
        )
    except (OSError, subprocess.SubprocessError):
        return None


def ffmpeg(path, args):
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-threads",
        "2",
        "-max_alloc",
        "100000000",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov",
        "-i",
        str(path),
        *args,
    ]
    subprocess.run(cmd, capture_output=True, timeout=35, check=True)


def decode(path, kind, frames, transcribe=False):
    images = []
    text = ""
    audio = None
    if kind == "image":
        with Image.open(path) as im:
            images = [jpeg(im)]
    elif kind == "pdf":
        with PDF_LOCK, pdfium.PdfDocument(path) as doc:
            for i in range(min(len(doc), min(frames + 3, 20))):
                page = doc[i]
                text += page.get_textpage().get_text_range()[:5000] + "\n"
                images.append(
                    jpeg(page.render(scale=1400 / max(page.get_size())).to_pil())
                )
                page.close()
    else:
        # Detect cuts as well as sampling at intervals, even on a static tour.
        out = path.parent / (path.stem + "-%03d.jpg")
        ffmpeg(
            path,
            [
                "-t",
                "300",
                "-vf",
                r"scale=960:960:force_original_aspect_ratio=decrease,select=eq(n\,0)+gt(scene\,0.32)+gte(t-prev_selected_t\,6)",
                "-fps_mode",
                "vfr",
                "-frames:v",
                str(frames),
                "-q:v",
                "3",
                "-y",
                str(out),
            ],
        )
        for f in sorted(path.parent.glob(path.stem + "-*.jpg")):
            images.append(f.read_bytes())
            f.unlink()
        if transcribe:
            dest = path.with_suffix(".mp3")
            try:
                ffmpeg(
                    path,
                    ["-t", "120", "-vn", "-ac", "1", "-ar", "16000", "-y", str(dest)],
                )
                audio = dest.read_bytes()
            except subprocess.CalledProcessError:
                pass
            finally:
                dest.unlink(missing_ok=True)
    if not images:
        raise ValueError("Nenhuma imagem legível.")
    return images, text[:24000], audio


def save(folder, blob, extension):
    folder.mkdir(exist_ok=True, parents=True)
    key = hashlib.sha256(blob).hexdigest() + "." + extension
    path = folder / key
    if not path.exists():
        path.write_bytes(blob)
    return key
