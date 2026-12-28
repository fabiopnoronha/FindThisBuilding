"""Authorized reference images, independent of private investigation uploads."""

import hashlib
import io
import re
from datetime import date

import cv2
import numpy as np
from PIL import Image as PILImage
from PIL import ImageOps
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select

from .. import media
from ..db import Building
from . import schema as s
from .ingest import create_review
from .registry import (
    ORTHOPHOTO_MANIFESTS,
    Access,
    Rights,
    digest,
    permit_image,
    stable,
    validate_url,
)
from .storage import objects

GROUPS = {
    "building": (
        "exterior_facade",
        "exterior_side",
        "exterior_rear",
        "building_entrance",
        "condominium_sign",
        "street_number",
        "pedestrian_entrance",
        "garage_entrance",
        "balcony",
        "window",
    ),
    "common": (
        "lobby",
        "elevator_hall",
        "swimming_pool",
        "gym",
        "garden",
        "rooftop",
        "common_area",
    ),
    "aerial": ("aerial_view",),
    "surroundings": ("surrounding_street", "surrounding_landmark"),
    "view": ("view_from_apartment",),
    "plan": ("floor_plan",),
    "render": ("architectural_render",),
    "historical": ("historical_photo",),
    "unknown": ("other",),
}
PERSPECTIVES = {k: g for g, values in GROUPS.items() for k in values}
DIRECT = ("building", "common")
SEARCHABLE = ("approved", "georeferenced")


class Mask(BaseModel):
    """Normalized rectangle in the orientation-corrected image."""

    model_config = ConfigDict(extra="forbid")
    left: float = Field(ge=0, lt=1)
    top: float = Field(ge=0, lt=1)
    right: float = Field(gt=0, le=1)
    bottom: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def rectangle(self):
        if self.right <= self.left or self.bottom <= self.top:
            raise ValueError("Invalid privacy mask")
        return self


class Photo(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )
    source_id: str = "operator"
    rights: Rights
    category: str = "other"
    tower_id: str | None = Field(None, max_length=36)
    page_url: str | None = Field(None, max_length=2048)
    original_url: str | None = Field(None, max_length=2048)
    captured_on: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    heading: float | None = Field(None, ge=0, lt=360)
    media_group: str | None = Field(None, min_length=1, max_length=150)
    masks: list[Mask] = Field(default_factory=list, max_length=80)
    detect_faces: bool = True

    @field_validator("category")
    @classmethod
    def recognized(cls, value):
        if value not in PERSPECTIVES:
            raise ValueError("Unknown image category")
        return value

    @field_validator("captured_on")
    @classmethod
    def capture_date(cls, value):
        if value is not None:
            if not re.fullmatch(r"\d{4}(-\d\d(-\d\d)?)?", value):
                raise ValueError("Invalid date")
            date.fromisoformat(value + "-01" * (2 - value.count("-")))
        return value

    @field_validator("page_url", "original_url")
    @classmethod
    def permitted_link(cls, value):
        return validate_url(value)

    @model_validator(mode="after")
    def pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply a coordinate pair")
        return self


def decode(blob):
    if media.signature(blob) != "image":
        raise ValueError("Expected a single still image")
    with PILImage.open(io.BytesIO(blob)) as photo:
        if photo.width * photo.height > 40_000_000 or max(photo.size) > 20000:
            raise ValueError("Oversized photo")
        if getattr(photo, "n_frames", 1) != 1:
            raise ValueError("Animated images require frame selection")
        image = ImageOps.exif_transpose(photo).convert("RGB")
        image.info.clear()
        return image, photo.format


def jpeg(image, limit):
    copy = image.copy()
    copy.thumbnail((limit, limit), PILImage.Resampling.LANCZOS)
    sink = io.BytesIO()
    copy.save(sink, "JPEG", quality=91)
    return sink.getvalue()


def faces(image):
    reduced = image.copy()
    reduced.thumbnail((900, 900))
    gray = cv2.cvtColor(np.array(reduced), cv2.COLOR_RGB2GRAY)
    classifier = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    for x, y, w, h in classifier.detectMultiScale(
        gray, scaleFactor=1.12, minNeighbors=6, minSize=(26, 26)
    ):
        yield Mask(
            left=max(0, (x - w * 0.16) / reduced.width),
            top=max(0, (y - h * 0.2) / reduced.height),
            right=min(1, (x + w * 1.16) / reduced.width),
            bottom=min(1, (y + h * 1.2) / reduced.height),
        )


def prepare(blob, photo):
    image, fmt = decode(blob)
    masks = photo.masks.copy()
    if photo.detect_faces:
        masks.extend(faces(image))
    w, h = image.size
    for m in masks:
        image.paste(
            (39, 49, 59),
            (
                int(m.left * w),
                int(m.top * h),
                int(np.ceil(m.right * w)),
                int(np.ceil(m.bottom * h)),
            ),
        )
    model = jpeg(image, 1280)
    thumb = jpeg(image, 520)
    gray = cv2.imdecode(np.frombuffer(thumb, np.uint8), 0)
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    flags = []
    if min(w, h) < 180:
        flags.append("low_resolution")
    if blur < 28:
        flags.append("blur")
    if brightness < 32:
        flags.append("dark")
    if brightness > 224:
        flags.append("bright")
    if masks:
        flags.append("check_mask")
    if photo.category == "other":
        flags.append("check_category")
    color = image.copy()
    color.thumbnail((100, 100))
    attrs = {
        "mean_rgb": [int(c) for c in np.asarray(color).mean((0, 1))],
        "aspect_ratio": round(w / h, 3),
        "method": "OpenCV/Pillow",
        "inferred": True,
    }
    return (
        dict(
            width=w,
            height=h,
            format=fmt,
            size_bytes=len(blob),
            phash=media.descriptor(thumb)["hash"],
            quality={
                "laplacian_variance": round(blur, 2),
                "brightness": round(brightness, 2),
                "flags": flags,
            },
            mask_regions=[m.model_dump() for m in masks],
        ),
        model,
        thumb,
        attrs,
    )


def find_family(db, bid, thumb, phash, store):
    on_building = set(
        db.scalars(select(s.Image.asset_id).where(s.Image.building_id == bid))
    )
    # Cheap hash shortlist across the catalog. Check crops within the building using ORB + RANSAC.
    candidates = []
    for aid, other in db.execute(select(s.ImageAsset.id, s.ImageAsset.phash)):
        dist = (int(phash, 16) ^ int(other, 16)).bit_count()
        if dist <= 6 or aid in on_building:
            candidates.append((dist, aid))
    access = Access(db)
    for _, aid in sorted(candidates):
        if not any(
            access.permits(image, "derivatives")
            for image in db.scalars(
                select(s.Image).where(
                    s.Image.asset_id == aid, s.Image.status != "rejected"
                )
            )
        ):
            continue
        old = db.get(s.ImageAsset, aid)
        reference = store.get(old.thumbnail)
        if media.compare(thumb, reference) >= 0.76:
            return old.family_id
    return None


def add_image(
    db, bid, blob, photo: Photo, *, run=None, store=None, ortho_tiles=None, managed=None
):
    """A user submission always starts in review. Only a pinned orthophoto can be georeferenced."""
    building = db.get(Building, bid)
    if not building or building.status == "merged":
        raise ValueError("Unknown or inactive building")
    if photo.tower_id:
        tower = db.get(s.Tower, photo.tower_id)
        if not tower or tower.building_id != bid:
            raise ValueError("Incorrect tower")
    if (photo.source_id in ORTHOPHOTO_MANIFESTS) != bool(ortho_tiles):
        raise ValueError("Use the dedicated orthophoto importer")
    grant = permit_image(
        db,
        photo.source_id,
        photo.rights,
        photo.category,
        [photo.page_url, photo.original_url],
    )
    store = store or objects()
    sha = hashlib.sha256(blob).hexdigest()
    if managed is None and db.scalar(
        select(s.FacadeItem.id).where(
            s.FacadeItem.sha256 == sha,
            s.FacadeItem.status.not_in(("blocked", "failed")),
        )
    ):
        raise ValueError("Managed original requires its own approved acquisition")
    fingerprint = digest(
        [sha, photo.model_dump(), ortho_tiles] + ([managed.item_id] if managed else [])
    )
    iid = stable("image", bid, photo.source_id, fingerprint)
    if db.get(s.Image, iid):
        return iid, False
    # A purge keeps the immutable audit record. Re-importing the exact same
    # withdrawn submission must not silently restore the image or its grant.
    if db.get(s.SourceRecord, stable("photo-record", iid)):
        raise ValueError("Withdrawn submission. Obtain a new, documented grant")
    current = db.scalar(select(s.ImageAsset).where(s.ImageAsset.sha256 == sha))
    if current and managed:
        raise ValueError("duplicate_original")
    if current:
        # An existing object must never silently bypass the new contributor's redactions.
        attrs = prepare(blob, photo)
        if current.mask_regions != attrs[0]["mask_regions"]:
            raise ValueError("A different privacy mask already exists for this file")
        asset = current
        visual = attrs[-1]
    else:
        if managed:
            meta, model, thumb, visual = managed.prepared
            visual = {**visual, "facade_item": managed.item_id}
            family_id = managed.family_id
        else:
            meta, model, thumb, visual = prepare(blob, photo)
            family_id = find_family(db, bid, thumb, meta["phash"], store)
            if family_id and db.scalar(
                select(s.FacadeItem.id)
                .join(s.Image, s.Image.id == s.FacadeItem.image_id)
                .join(s.ImageAsset)
                .where(s.ImageAsset.family_id == family_id)
            ):
                raise ValueError(
                    "Use the reviewed acquisition workflow for related copies"
                )
        if not family_id:
            family_id = stable("family", sha)
            if not db.get(s.ImageFamily, family_id):
                db.add(s.ImageFamily(id=family_id, status="single", reason="sha256"))
        else:
            family = db.get(s.ImageFamily, family_id)
            family.status = "related"
            family.reason = "perceptual_hash_or_orb"
        db.flush()
        asset = s.ImageAsset(
            id=stable("asset", sha),
            sha256=sha,
            family_id=family_id,
            original=managed.keys["original"]
            if managed
            else store.put("original", blob),
            model_image=managed.keys["model"] if managed else store.put("model", model),
            thumbnail=managed.keys["thumbnail"]
            if managed
            else store.put("thumbnail", thumb),
            embedding_status="pending"
            if photo.rights.machine_learning
            else "restricted",
            **meta,
        )
        db.add(asset)
        db.flush()
    if not run:
        run = s.Run(
            kind="image",
            status="completed",
            fingerprint=fingerprint,
            counts={"images": 1},
        )
        db.add(run)
        db.flush()
    record = s.SourceRecord(
        id=stable("photo-record", iid),
        source_id=photo.source_id,
        building_id=bid,
        run_id=run.id,
        key="photo/" + sha + "/" + bid,
        digest=fingerprint,
        version=db.get(s.Source, photo.source_id).version,
        url=photo.page_url or photo.original_url,
        source_crs="EPSG:31983"
        if ortho_tiles
        else "EPSG:4326"
        if photo.latitude is not None
        else None,
    )
    db.add(record)
    db.flush()
    if ortho_tiles:
        visual.update(orthophoto_tiles=ortho_tiles, acquisition_year=2020)
        if photo.source_id == "geosampa-irgb":
            # Infrared composites cannot establish the actual facade colors.
            visual.pop("mean_rgb", None)
            visual.update(
                spectrum="false_color_infrared",
                sheet="3316-113",
                registration="inferred_from_municipal_grid",
                context_only=True,
            )
    status = (
        "georeferenced" if ortho_tiles and not asset.quality["flags"] else "pending"
    )
    image = s.Image(
        id=iid,
        building_id=bid,
        asset_id=asset.id,
        record_id=record.id,
        permission_id=grant.id,
        license=photo.rights.license,
        credit=photo.rights.credit,
        perspective=PERSPECTIVES[photo.category],
        status=status,
        visual_attributes=visual,
        **photo.model_dump(exclude={"detect_faces", "masks"}),
    )
    db.add(image)
    if status == "pending" and not managed:
        db.add(
            s.Review(
                **create_review(
                    bid, "image", {"image_id": iid, "flags": asset.quality["flags"]}
                )
            )
        )
    db.add(
        s.History(
            building_id=bid,
            actor="ingestion",
            action="add_image",
            reason=photo.source_id,
            run_id=run.id,
            after={"image_id": iid, "status": status, "category": image.category},
        )
    )
    db.flush()
    return iid, True
