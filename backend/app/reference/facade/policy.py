"""Authenticated principals and independently reviewed, versioned file schedules."""

import hashlib
import hmac
import json
import os
import re
import time
from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    field_validator,
    model_validator,
)
from sqlalchemy import select, update

from .. import schema as s
from ..images import Mask, Photo
from ..registry import (
    REGISTRY,
    RIGHTS,
    Rights,
    current_grant,
    digest,
    permit_image,
    stable,
    valid_grant,
    validate_url,
)
from .plan import GEO

Token = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_.:-]{0,119}$")]
Checksum = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Source = Literal["feed", "operator", "commons"]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Principal(Strict):
    sha256: Checksum
    roles: list[
        Literal["planner", "registrar", "privacy", "identity", "rights", "custodian"]
    ]


def principal(token, role):
    """Only a server-maintained, one-to-one credential map can name an actor."""
    if (
        not token
        or not 32 <= len(token) <= 256
        or token in (os.getenv("REFERENCE_ADMIN_TOKEN"), os.getenv("APP_TOKEN"))
    ):
        raise PermissionError("Individual credential required")
    hashed = hashlib.sha256(token.encode()).hexdigest()
    try:
        users = json.loads(os.getenv("REFERENCE_FACADE_PRINCIPALS", "{}"))
        users = {k: Principal.model_validate(v) for k, v in users.items()}
    except (AttributeError, ValueError):
        raise PermissionError("Invalid principal configuration") from None
    matches = [
        name for name, user in users.items() if hmac.compare_digest(user.sha256, hashed)
    ]
    if (
        len(matches) != 1
        or not re.fullmatch(r"[a-z][a-z0-9_-]{1,60}", matches[0])
        or role not in users[matches[0]].roles
    ):
        raise PermissionError("Individual authorization required")
    return "facade/" + matches[0]


def lock(db, name):
    """Lock an existing row on PostgreSQL and acquire a writer reservation on SQLite."""
    if (
        db.execute(
            update(s.FacadeControl)
            .where(s.FacadeControl.key == name)
            .values(value=s.FacadeControl.value)
        ).rowcount
        == 0
    ):
        db.add(s.FacadeControl(key=name))
        db.flush()
    return db.get(s.FacadeControl, name, populate_existing=True)


def append_policy(db, source_id, version, flags, proof, actor, expires_at=None):
    if source_id not in ("feed", "operator", "commons") or not re.fullmatch(
        r"[a-f0-9]{64}", proof
    ):
        raise ValueError("Expected a reviewed policy and proof digest")
    if set(flags) != set(RIGHTS) or not all(type(v) is bool for v in flags.values()):
        raise ValueError("Specify each purpose explicitly")
    if any(
        v and REGISTRY[source_id]["permissions"].get(k) is not True
        for k, v in flags.items()
    ):
        raise ValueError("Exceeds source capability")
    lock(db, "registry")
    last = db.scalar(
        select(s.Permission)
        .where(s.Permission.source_id == source_id)
        .order_by(s.Permission.version.desc())
    )
    if not last or version != last.version + 1:
        raise ValueError("Stale source version")
    if expires_at is not None and not time.time() < expires_at < 1e11:
        raise ValueError("Invalid end date")
    db.add(
        s.Permission(
            id=stable("permissions", source_id, version),
            source_id=source_id,
            version=version,
            evidence=f"{actor}/{proof}",
            expires_at=expires_at,
            **flags,
        )
    )
    db.flush()
    return {"source": source_id, "version": version}


class Camera(Strict):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    heading: float | None = Field(None, ge=0, lt=360)
    accuracy_m: float = Field(ge=0, le=75)


class Delivery(Strict):
    external_id: Token
    revision: Token
    task_id: str = Field(min_length=36, max_length=36)
    sha256: Checksum
    file: str | None = Field(None, max_length=350)
    page_id: int | None = Field(None, gt=0)
    page_url: str | None = Field(None, max_length=1500)
    original_url: str | None = Field(None, max_length=1500)
    license_url: str | None = Field(None, max_length=250)
    street: str = Field(min_length=2, max_length=240)
    number: str = Field(min_length=1, max_length=24)
    tower_id: str | None = Field(None, min_length=36, max_length=36)
    kind: Literal["archive", "field"]
    camera: Camera | None = None
    captured_on: date
    angle: Literal["front", "left", "right", "wide", "detail_with_facade"]
    capture: Token
    parent: Token
    syndication: Token
    photographer: Token
    campaign: Token
    session: Token
    route: Token
    origin: Literal["photographer", "licensed_archive", "commons"]
    edits: list[Literal["orientation", "mask", "color", "crop", "resize"]] = Field(
        default_factory=list, max_length=10
    )
    visible_neighbors: StrictBool
    evidence: Literal["sign", "number", "job_record", "frontage"]
    evidence_ref: Token
    masks: list[Mask] = Field(default_factory=list, max_length=80)

    @field_validator("captured_on", mode="before")
    @classmethod
    def local_day(cls, v):
        if (
            not isinstance(v, str)
            or not re.fullmatch(r"\d{4}-\d\d-\d\d", v)
            or date.fromisoformat(v) > date.today()
        ):
            raise ValueError("A full local capture date is required")
        return v

    @field_validator("page_url", "original_url", "license_url")
    @classmethod
    def clean(cls, v):
        if v is None:
            return None
        parts = urlsplit(v)
        if (
            parts.query
            or parts.username
            or parts.password
            or parts.fragment
            or parts.port not in (None, 443)
        ):
            raise ValueError("Supply permanent HTTPS URLs only")
        return validate_url(v)

    @model_validator(mode="after")
    def provenance(self):
        for value in (
            self.session,
            self.capture,
            self.parent,
            self.syndication,
            self.photographer,
            self.campaign,
            self.route,
            self.evidence_ref,
        ):
            if value in {"unknown", "none", "missing", "na", "tbd", "0", "null"}:
                raise ValueError("Missing origin")
        if self.origin == "commons":
            if self.file or not (
                self.page_url
                and self.original_url
                and self.page_id
                and self.license_url
            ):
                raise ValueError("Missing Commons provenance")
        elif not self.file or self.page_id or self.license_url:
            raise ValueError("Expected an authorized delivery")
        if self.kind == "field" and self.origin != "photographer":
            raise ValueError("Field assignments require a direct capture")
        return self


class Manifest(Strict):
    schema_version: Literal[1]
    provider: Token
    items: list[Delivery] = Field(min_length=1, max_length=250)

    @model_validator(mode="after")
    def unique(self):
        if len({v.external_id for v in self.items}) != len(self.items):
            raise ValueError("Repeated media key")
        return self


class Purposes(Strict):
    automated_retrieval: StrictBool = False
    retain_original: StrictBool = False
    derivatives: StrictBool = False
    review: StrictBool = False
    commercial: StrictBool = False
    embeddings: StrictBool = False
    retain_vectors: StrictBool = False
    evaluation: StrictBool = False
    live_search: StrictBool = False
    fine_tuning: StrictBool = False
    third_party: StrictBool = False
    external_display: StrictBool = False
    redistribution: StrictBool = False


class Terms(Strict):
    provider: Token
    source_id: Source
    reference: Token
    version: int = Field(ge=1)
    starts_at: float = Field(gt=0)
    expires_at: float = Field(gt=0, lt=1e11)
    territory: list[str] = Field(min_length=1, max_length=40)
    proof_sha256: Checksum
    purposes: Purposes


class Schedule(Strict):
    rights: Rights
    purposes: Purposes
    verified_origin: StrictBool = False
    fee_cents: int = Field(0, ge=0, le=10000000)
    share_alike: StrictBool = False

    @model_validator(mode="after")
    def opaque(self):
        for text in (self.rights.credit, self.rights.evidence, self.rights.license):
            if "://" in text or "?" in text:
                raise ValueError("Keep proof outside the application")
        return self


class Authorization(Strict):
    schema_version: Literal[1]
    manifest_sha256: Checksum
    terms: Terms
    sealed: StrictBool = True
    files: dict[Token, Schedule] = Field(min_length=1, max_length=250)


def permits(terms, sch, *actions):
    return all(
        t.get("purposes", {}).get(k) is True for t in (terms, sch) for k in actions
    )


def current(terms, sch):
    now = time.time()
    return (
        GEO.country in terms["territory"]
        and terms["starts_at"] <= now < terms["expires_at"]
        and sch.get("verified_origin") is True
        and (
            sch["rights"].get("expires_at") is None or now < sch["rights"]["expires_at"]
        )
    )


def check_file(db, delivery, terms, schedule, sealed, grant_id=None):
    """Run before file access, decoding and publication. Suppliers never provide rights."""
    data = terms.model_dump(mode="json")
    sch = schedule.model_dump(mode="json")
    if not current(data, sch):
        raise ValueError("expired_or_unproven")
    if not permits(
        data,
        sch,
        "automated_retrieval",
        "retain_original",
        "derivatives",
        "review",
        "commercial",
        "embeddings",
        "retain_vectors",
        "evaluation" if sealed else "live_search",
    ):
        raise ValueError("incomplete_authority")
    if os.getenv("REFERENCE_S3_BUCKET") and not permits(data, sch, "third_party"):
        raise ValueError("incomplete_authority")
    rights = schedule.rights
    if not (
        rights.display
        and rights.commercial
        and rights.machine_learning
        and rights.store_image
        and rights.derivatives
    ):
        raise ValueError("insufficient_file_grant")
    if rights.redistribute and not permits(data, sch, "redistribution"):
        raise ValueError("excess_purpose")
    if (terms.source_id == "commons") != (delivery.origin == "commons"):
        raise ValueError("source_mismatch")
    license_text = rights.license.casefold()
    if re.search(
        r"\b(?:nc|nd|non[ -]?commercial|no[ -]?deriv(?:ative)?s?|unknown|unverified)\b",
        license_text,
    ):
        raise ValueError("license_review_required")
    if (
        re.search(r"\b(?:by[ -]sa|share[ -]?alike)\b", license_text)
        and not schedule.share_alike
    ):
        raise ValueError("license_review_required")
    if terms.source_id == "commons":
        from ..commons import PERMITTED

        if rights.license.lower() not in PERMITTED or (
            "by-sa" in rights.license.lower() and not schedule.share_alike
        ):
            raise ValueError("license_review_required")
    permit_image(
        db,
        terms.source_id,
        rights,
        "exterior_facade",
        [delivery.original_url, delivery.page_url],
    )
    if grant_id:
        origin = db.get(s.Permission, grant_id)
        if (
            not valid_grant(origin)
            or origin.source_id != terms.source_id
            or not origin.store_metadata
            or any(
                getattr(rights, k) and getattr(origin, k) is not True
                for k in RIGHTS[2:]
            )
        ):
            raise ValueError("acquisition_authority_changed")
    return Photo(
        source_id=terms.source_id,
        rights=rights,
        category="exterior_facade",
        masks=delivery.masks,
        page_url=delivery.page_url,
        original_url=delivery.original_url,
        tower_id=delivery.tower_id,
        captured_on=delivery.captured_on.isoformat(),
        media_group=digest(["session", delivery.session]),
        **(
            delivery.camera.model_dump(exclude={"accuracy_m"})
            if delivery.camera
            else {}
        ),
    )


def preload(access, images):
    """Load controlled relationships once per short-lived permission snapshot."""
    from ...db import Building
    from .plan import eligible

    ids = {im.id for im in images if (im.visual_attributes or {}).get("facade_item")}
    if not ids:
        return
    stmt = (
        select(s.FacadeItem, s.FacadeBatch, s.FacadeContract, s.FacadeSite, Building)
        .join_from(s.FacadeItem, s.FacadeBatch)
        .join_from(s.FacadeBatch, s.FacadeContract)
        .join_from(s.FacadeItem, s.FacadeSite)
        .join_from(s.FacadeItem, Building)
        .where(s.FacadeItem.image_id.in_(ids))
    )
    # Retain strong references while SQLAlchemy resolves the per-image db.get calls.
    access.controlled_rows = access.db.execute(stmt).all()
    access.checked_sites = {}
    for _, _, _, site, b in access.controlled_rows:
        if site.id not in access.checked_sites:
            access.checked_sites[site.id] = eligible(access.db, site, b)


def controlled(access, image, item_id, action):
    """Per-use restrictions in addition to the acquisition and latest source grants."""
    from ...db import Building
    from .plan import eligible

    db = access.db
    item = db.get(s.FacadeItem, item_id)
    if (
        not item
        or item.image_id != image.id
        or item.status not in ("pending", "held", "accepted")
    ):
        return False
    batch = db.get(s.FacadeBatch, item.batch_id)
    contract = db.get(s.FacadeContract, batch.contract_id)
    terms = contract.terms
    sch = item.schedule
    if (
        contract.revoked_at
        or not current(terms, sch)
        or contract.source_id != image.source_id
        or digest(terms) != contract.fingerprint
        or sch.get("rights") != image.rights
    ):
        return False
    original = access.grants.get(batch.permission_id)
    if (
        not valid_grant(original)
        or not original.store_metadata
        or not access.latest[image.source_id].store_metadata
    ):
        return False
    if not all(
        getattr(original, k) is True
        for k in ("store_image", "derivatives", "commercial")
    ):
        return False
    if not permits(terms, sch, "retain_original", "derivatives", "commercial"):
        return False
    if os.getenv("REFERENCE_S3_BUCKET") and not permits(terms, sch, "third_party"):
        return False
    if action == "store_image":
        return True
    site = db.get(s.FacadeSite, item.site_id)
    if not (
        site
        and item.building_id == image.building_id
        and image.tower_id == item.provenance.get("tower_id")
        and item.checks.get("site_fingerprint") == site.fingerprint
        and image.category == "exterior_facade"
        and image.status != "rejected"
        and (
            access.checked_sites[site.id]
            if site.id in getattr(access, "checked_sites", {})
            else eligible(db, site, db.get(Building, item.building_id))
        )
    ):
        return False
    if action == "derivatives":
        return True
    if item.checks.get("required_masks"):
        return False
    if action == "review":
        return (
            item.status in ("pending", "held")
            and permits(terms, sch, "review")
            and original.display is True
        )
    if item.status != "accepted" or image.status != "approved":
        return False
    reviewers = [item.checks.get(role) for role in ("privacy", "identity", "rights")]
    if (
        not all(reviewers)
        or reviewers[2] in reviewers[:2]
        or {batch.approved_by, contract.approved_by}.intersection(reviewers)
    ):
        return False
    asset = db.get(s.ImageAsset, image.asset_id)
    prefix = "sealed/" if batch.sealed else ""
    if (
        not asset
        or asset.sha256 != item.sha256
        or asset.model_image != prefix + "model/" + item.checks.get("derivative", "")
    ):
        return False
    if action == "catalog":
        return not batch.sealed
    if action == "display":
        return (
            not batch.sealed
            and original.display is True
            and permits(terms, sch, "external_display")
        )
    if action in ("machine_learning", "evaluation"):
        if batch.sealed != (action == "evaluation"):
            return False
        return original.machine_learning is True and permits(
            terms,
            sch,
            "embeddings",
            "retain_vectors",
            "evaluation" if batch.sealed else "live_search",
        )
    return False


def grant_event(db, kind, target, actor, reason):
    if not reason or not 5 <= len(reason.strip()) <= 400:
        raise ValueError("Provide an audit reason")
    if kind == "contract":
        obj = db.get(s.FacadeContract, target, with_for_update=True)
        if not obj:
            raise ValueError("Unknown contract")
        if obj.revoked_at:
            return 0
        obj.revoked_at = time.time()
        stmt = (
            select(s.FacadeItem)
            .join(s.FacadeBatch)
            .where(s.FacadeBatch.contract_id == target)
        )
    elif kind == "source":
        if target not in ("feed", "operator", "commons"):
            raise ValueError("Unknown source")
        _, grant = current_grant(db, target)
        grant.revoked_at = time.time()
        stmt = (
            select(s.FacadeItem)
            .join(s.FacadeBatch)
            .join(s.FacadeContract)
            .where(s.FacadeContract.source_id == target)
        )
    else:
        stmt = select(s.FacadeItem).where(s.FacadeItem.id == target)
        if not db.get(s.FacadeItem, target):
            raise ValueError("Unknown item")
    total = 0
    for item in db.scalars(stmt):
        if item.status in ("withdrawn", "purged"):
            continue
        item.status = "withdrawn"
        item.detail = kind
        item.lease = None
        db.add(
            s.History(
                actor=actor,
                action="withdraw_facade",
                reason=reason,
                building_id=item.building_id,
                before={"item": item.id, "kind": kind},
            )
        )
        total += 1
    db.flush()
    return total
