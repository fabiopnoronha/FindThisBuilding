"""Offline ablations on identical gallery IDs. No provider calls or OCR."""

import io
import math
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw

from app import media
from app.clues import distance
from app.reference.images import Mask

from .benchmark import (
    calibrate,
    checked_vectors,
    observations,
    rank,
    require,
    summarize,
)
from .catalog import read_derivative


def sensitivity(blob, boxes):
    """Mask only the reviewed sign/branding rectangles, never recover private pixels."""
    if not boxes:
        return blob
    out = io.BytesIO()
    with Image.open(io.BytesIO(blob)) as source:
        image = source.convert("RGB")
    painter = ImageDraw.Draw(image)
    for box in boxes:
        b = Mask.model_validate(box)
        painter.rectangle(
            (
                int(b.left * image.width),
                int(b.top * image.height),
                math.ceil(b.right * image.width) - 1,
                math.ceil(b.bottom * image.height) - 1,
            ),
            fill=(128, 128, 128),
        )
    # Lossless so unmasked architecture remains unchanged.
    image.save(out, format="PNG")
    return out.getvalue()


def features(items, wave, model):
    rows = sorted(
        (r for r in items if r["partition"] == wave), key=lambda r: r["image"]
    )
    vectors, masked, classic, keypoints, times = [], [], [], [], []
    for row in rows:
        blob = read_derivative(row)
        start = perf_counter()
        vector = model.encode([blob])[0]
        times.append((perf_counter() - start) * 1000)
        vectors.append(vector)
        if row["sign_masks"]:
            vector = model.encode([sensitivity(blob, row["sign_masks"])])[0]
        masked.append(vector)
        classic.append(media.descriptor(blob))
        keypoints.append(media.orb_features(blob))
    ids = [r["image"] for r in rows]
    assets = {
        "images": np.array(ids),
        "derivative_sha256": np.array([r["derivative_sha256"] for r in rows]),
        "model_signature": np.array(model.id),
        "vectors": np.stack(vectors),
    }
    masked_vectors, _ = checked_vectors(rows, {**assets, "vectors": np.stack(masked)})
    return assets, {
        "ids": ids,
        "masked": masked_vectors,
        "classic": classic,
        "orb": keypoints,
        "encoding_ms": {
            "median": float(np.median(times)),
            "p95": float(np.quantile(times, 0.95)),
        },
    }


def alternate_scores(rows, ranked, variants):
    require(
        variants["ids"] == [r["image"] for r in rows], "comparison allowlist mismatch"
    )
    probes, labels, scores = ranked

    def same_gallery(*args, **kwargs):
        ix, sites, result = rank(rows, *args, **kwargs)
        require(ix == probes and sites == labels, "changed comparison gallery")
        return result

    yield "masked_resnet", same_gallery(variants["masked"])
    desc = variants["classic"]
    appearance = np.asarray([d["embedding"] for d in desc], dtype=np.float32)
    yield "hog_hsv", same_gallery(appearance, dimensions=appearance.shape[1])

    def orb(indices, refs, _):
        i = int(indices.item())
        return np.array(
            [
                [
                    media.orb_score(
                        variants["orb"][i], variants["orb"][j], desc[i], desc[j]
                    )
                    for j in refs[:, 0]
                ]
            ]
        )

    yield (
        "orb_ransac",
        same_gallery(np.arange(len(rows)).reshape(-1, 1), scorer=orb, dimensions=1),
    )
    subjects = {r["site"]: r["subject"] for r in rows if r["kind"] == "G"}
    geo = np.zeros_like(scores)
    fusion = scores.copy()
    for i, p in enumerate(probes):
        cam = rows[p].get("camera")
        if cam is None:
            # No camera evidence. The geographic arm must tie and abstain.
            continue
        for j, label in enumerate(labels):
            meters = distance(cam["latitude"], cam["longitude"], *subjects[label])
            geo[i, j] = math.exp(-meters / max(50, cam["accuracy_m"]))
        fusion[i] = 0.8 * scores[i] + 0.2 * geo[i]
    yield "geography", np.round(geo, 6)
    yield "late_fusion", np.round(fusion, 6)


def comparisons(rows, ranked, variants, clusters, lock, partial):
    probes, labels, _ = ranked
    result = {}
    for arm, scores in alternate_scores(rows, ranked, variants):
        obs = [
            r for r in observations(rows, probes, labels, scores) if r["kind"] == "Q"
        ]
        rule = None
        if lock is not None:
            rule = lock["comparisons"][arm]["thresholds"]
        elif not partial:
            try:
                rule = calibrate(obs)
            except ValueError as exc:
                if not str(exc).startswith("no safe"):
                    raise
        report = summarize(
            obs, rule or {"minimum_cosine": 2, "minimum_margin": 2}, clusters
        )
        if partial:
            report = {
                k: report[k]
                for k in ("known", "absent", "top1", "top3", "mrr", "address_top1")
            }
        result[arm] = {"thresholds": rule, "primary": report}
    return result
