"""Fail-closed source and per-file grants for all retained images."""

import hashlib
import json
import time
import uuid
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select

from ..web import normalize
from .geography import REFERENCE_DATA
from .schema import FacadeItem, Permission, Source

REGISTRY = yaml.safe_load(
    (REFERENCE_DATA / "sources.yaml").read_text(encoding="utf-8")
)["sources"]
ORTHOPHOTO_MANIFESTS = {
    "geosampa-ortho": "ortho.lock.json",
    "geosampa-irgb": "irgb.lock.json",
}
RIGHTS = (
    "store_metadata",
    "external_links",
    "store_image",
    "derivatives",
    "machine_learning",
    "display",
    "commercial",
    "redistribute",
)
RESTRICTED = (
    "google.com",
    "google.com.br",
    "googleapis.com",
    "googleusercontent.com",
    "gstatic.com",
    "googleusercontent.com.br",
    "ggpht.com",
    "goo.gl",
    "mapillary.com",
    "fbcdn.net",
)


def stable(*parts):
    data = json.dumps(
        parts,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "FindThisBuilding/reference/" + data))


def digest(data):
    return hashlib.sha256(
        json.dumps(
            data,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
    ).hexdigest()


class Rights(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )
    license: str = Field(min_length=2, max_length=240)
    credit: str = Field(min_length=2, max_length=300)
    evidence: str = Field(min_length=5, max_length=500)
    store_image: StrictBool
    derivatives: StrictBool
    machine_learning: StrictBool
    display: StrictBool
    commercial: StrictBool = False
    redistribute: StrictBool = False
    expires_at: float | None = None


def register(db):
    for code, entry in REGISTRY.items():
        existing = db.get(Source, code)
        if existing:
            continue
        info = {k: v for k, v in entry.items() if k not in ("permissions", "evidence")}
        db.add(Source(id=code, **info))
        db.flush()
        db.add(
            Permission(
                id=stable("permissions", code, 1),
                source_id=code,
                version=1,
                evidence=entry.get("evidence", entry.get("url", entry["license"])),
                **entry["permissions"],
            )
        )
    db.flush()


def current_grant(db, code):
    source = db.get(Source, code)
    if source is None:
        raise ValueError("Unregistered source")
    grant = db.scalar(
        select(Permission)
        .where(Permission.source_id == code)
        .order_by(Permission.version.desc())
        .limit(1)
    )
    if not valid_grant(grant) or not grant.store_metadata:
        raise ValueError("Source metadata permission required")
    return source, grant


def valid_grant(grant):
    return bool(
        grant
        and grant.revoked_at is None
        and (grant.expires_at is None or grant.expires_at > time.time())
    )


def validate_url(value):
    if value is None:
        return None
    clean = normalize(value)
    if not clean.startswith("https://"):
        raise ValueError("Use HTTPS for references")
    return clean


def permit_image(db, source_id, rights, category, urls):
    source, grant = current_grant(db, source_id)
    if (
        source.limits.get("reference_only")
        or not grant.store_image
        or not grant.derivatives
    ):
        raise ValueError("Image storage is prohibited for this source")
    for value in urls:
        if not value:
            continue
        host = urlsplit(validate_url(value)).hostname
        if any(host == domain or host.endswith("." + domain) for domain in RESTRICTED):
            raise ValueError("Restricted imagery must be an external reference")
    if source.limits.get("categories") and category not in source.limits["categories"]:
        raise ValueError("Category is not licensed for this source")
    if rights.expires_at is not None and rights.expires_at <= time.time():
        raise ValueError("Expired image grant")
    if not rights.store_image or not rights.derivatives:
        raise ValueError("Storage and derivative permission required")
    for name in RIGHTS[2:]:
        if getattr(rights, name) and getattr(grant, name) is not True:
            raise ValueError("Source does not permit " + name)
    return grant


def allowed(image, grant, action, commercial=False):
    if not valid_grant(grant) or grant.source_id != image.source_id:
        return False
    if (
        image.rights.get("expires_at") is not None
        and image.rights["expires_at"] <= time.time()
    ):
        return False
    need = {"store_image", "derivatives", action}
    if commercial:
        need.add("commercial")
    return all(
        getattr(grant, k, None) is True and image.rights.get(k) is True for k in need
    )


class Access:
    """Check the acquisition grant AND the latest policy on every read."""

    def __init__(self, db):
        import os

        self.db = db
        self.grants = {}
        self.latest = {}
        for grant in db.scalars(select(Permission).order_by(Permission.version)):
            self.grants[grant.id] = grant
            self.latest[grant.source_id] = grant
        self.commercial = os.getenv("REFERENCE_COMMERCIAL", "false").lower() in (
            "true",
            "yes",
            "1",
        )

    def facade_id(self, image):
        # Image annotations alone must never turn a controlled item into a legacy image.
        marker = (image.visual_attributes or {}).get("facade_item")
        if marker:
            return marker
        if not hasattr(self, "_bindings"):
            self._bindings = dict(
                self.db.execute(
                    select(FacadeItem.image_id, FacadeItem.id).where(
                        FacadeItem.image_id.is_not(None)
                    )
                ).all()
            )
        return self._bindings.get(image.id)

    def permits(self, image, action):
        item_id = self.facade_id(image)
        if item_id and item_id != (image.visual_attributes or {}).get("facade_item"):
            return False
        base = {
            "evaluation": "machine_learning",
            "catalog": "store_image",
            "review": "display",
        }.get(action, action)
        if not item_id and action in ("review", "evaluation"):
            return False
        granted = all(
            allowed(image, g, base, self.commercial or bool(item_id))
            for g in (
                self.grants.get(image.permission_id),
                self.latest.get(image.source_id),
            )
        )
        if not item_id or not granted:
            return granted
        from .facade.policy import controlled

        return controlled(self, image, item_id, action)
