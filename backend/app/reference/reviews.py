"""Reviewer decisions, provenance, and reversible redirects. Never re-key a building."""

import time
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm.exc import StaleDataError

from ..db import Building
from . import schema as s
from .images import PERSPECTIVES
from .imports import Entrance, Fields
from .ingest import address_values, create_review, street_view, update_projection
from .normalize import key
from .registry import (
    ORTHOPHOTO_MANIFESTS,
    Access,
    current_grant,
    digest,
    stable,
    validate_url,
)


class Correction(Fields):
    street: str | None = Field(None, min_length=2, max_length=240)
    number: str | None = None
    postal_code: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    precision: (
        Literal[
            "entrance",
            "building_centroid",
            "parcel_centroid",
            "approximate",
            "geocoded",
            "surveyed",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def check(self):
        if not all(
            v is not None and v != ""
            for v in self.model_dump(exclude_unset=True).values()
        ):
            raise ValueError("Do not erase evidence by setting a null value")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply both coordinates")
        return self


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int = Field(ge=1)
    action: Literal[
        "verify",
        "correct",
        "resolve",
        "add_evidence",
        "merge",
        "split",
        "approve_image",
        "reject_image",
        "recategorize",
        "move_image",
        "add_entrance",
        "link",
    ]
    reason: str = Field(min_length=5, max_length=500)
    url: str | None = Field(None, max_length=2000)
    source_id: str | None = Field(None, max_length=88)
    fields: Correction | None = None
    entrance: Entrance | None = None
    review_id: str | None = Field(None, max_length=36)
    image_id: str | None = Field(None, max_length=36)
    category: str | None = None
    target_id: str | None = Field(None, max_length=36)
    target_revision: int | None = Field(None, ge=1)

    @model_validator(mode="after")
    def requirements(self):
        if self.action in {"merge", "split", "move_image"} and not (
            self.target_id and self.target_revision
        ):
            raise ValueError("Choose the other building with its current revision")
        if (
            self.action
            in {"approve_image", "reject_image", "recategorize", "move_image"}
            and not self.image_id
        ):
            raise ValueError("Choose a photograph")
        if self.action == "recategorize" and self.category not in PERSPECTIVES:
            raise ValueError("Invalid category")
        if self.action == "resolve" and not self.review_id:
            raise ValueError("Select a review")
        if self.action == "add_entrance" and not self.entrance:
            raise ValueError("Select an entrance")
        if self.action in {"correct", "add_evidence"} and not (
            self.fields and self.fields.model_fields_set
        ):
            raise ValueError("Supply a changed fact")
        if self.action == "link" and not (self.url and self.source_id):
            raise ValueError("Source URL required")
        if self.url:
            self.url = validate_url(self.url)
        return self


def source_record(db, bid, body, values):
    fingerprint = digest([bid, body.model_dump()])
    run = s.Run(
        kind="review",
        status="completed",
        fingerprint=fingerprint,
        counts={"observations": len(values)},
    )
    db.add(run)
    db.flush()
    source, grant = current_grant(db, "reviewer")
    record = s.SourceRecord(
        source_id=source.id,
        version=source.version,
        building_id=bid,
        digest=fingerprint,
        key="review/" + run.id,
        run_id=run.id,
        url=body.url,
    )
    db.add(record)
    db.flush()
    for name, val in values.items():
        db.add(
            s.Evidence(
                building_id=bid,
                field=name,
                value=val,
                status="reported" if body.action == "add_evidence" else "verified",
                method="human_" + body.action,
                source_record_id=record.id,
            )
        )
    return record


def set_address(db, b, data, a, record, main):
    cfg = SimpleNamespace(
        country=data["country"], state=data["state"], municipality=data["city"]
    )
    values = address_values(b.id, a, cfg, record.id, main, "verified")
    current = db.get(s.Address, values["id"])
    if main:
        for row in db.scalars(
            select(s.Address).where(
                s.Address.building_id == b.id,
                s.Address.main,
                s.Address.id != values["id"],
            )
        ):
            row.status = "superseded"
            row.main = False
    if current:
        if main:
            current.status = "verified"
            current.main = True
            current.postal_code = values["postal_code"]
            current.source_record_id = record.id
    else:
        db.add(s.Address(**values))
    if entry := a.get("entrance"):
        tower_id = stable("tower", b.id, entry["tower"]) if entry.get("tower") else None
        if tower_id and not db.get(s.Tower, tower_id):
            raise ValueError("Unknown tower")
        db.flush()
        db.add(
            s.Entrance(
                building_id=b.id,
                address_id=values["id"],
                tower_id=tower_id,
                kind=entry["kind"],
                latitude=entry.get("latitude"),
                longitude=entry.get("longitude"),
                status="verified",
                source_record_id=record.id,
            )
        )


def lock_labels(db, b, data, changes):
    for k, kind in (
        ("postal_neighborhood", "postal"),
        ("advertised_neighborhood", "advertised"),
        ("official_district", "administrative"),
    ):
        if k not in changes:
            continue
        iid = stable(b.id, kind, changes[k], "reviewer")
        if not db.get(s.Membership, iid):
            db.add(
                s.Membership(
                    id=iid,
                    building_id=b.id,
                    kind=kind,
                    label=changes[k],
                    source_id="reviewer",
                )
            )
    if "latitude" in changes:
        from .geography import Scope

        scope = Scope()
        if (data["country"], data["state"], data["city"]) != (
            scope.config.country,
            scope.config.state,
            scope.config.municipality,
        ):
            raise ValueError("Load matching polygon scope before updating coordinates")
        lon, lat = data["longitude"], data["latitude"]
        data.update(
            coordinate_source="reviewer", precision=changes.get("precision", "surveyed")
        )
        labels = scope.classify(lon, lat)
        data["project_neighborhoods"] = [
            m["name"] for m in labels if m["zone"] == "inside"
        ]
        for m in db.scalars(
            select(s.Membership).where(
                s.Membership.building_id == b.id,
                s.Membership.kind.in_(["project", "administrative"]),
                s.Membership.boundary_id.is_not(None),
            )
        ):
            db.delete(m)
        db.flush()
        for m in labels:
            nid = stable("neighborhood", scope.config.id, m["id"])
            boundary = db.get(s.Boundary, stable(nid, scope.config.boundary.version))
            db.add(
                s.Membership(
                    building_id=b.id,
                    kind="project",
                    label=m["name"],
                    zone=m["zone"],
                    uncertain=m["uncertain"],
                    distance_m=m["distance_m"],
                    boundary_id=boundary.id if boundary else None,
                    source_id=scope.config.boundary.source,
                )
            )
        district = scope.district(lon, lat)
        if (
            "official_district" not in (b.review_locks or [])
            and "official_district" not in changes
        ):
            data["official_district"] = district
        if district:
            boundary = db.scalar(
                select(s.Boundary).where(
                    s.Boundary.kind == "administrative",
                    s.Boundary.name == district,
                    s.Boundary.active,
                )
            )
            if boundary:
                db.add(
                    s.Membership(
                        building_id=b.id,
                        kind="administrative",
                        label=district,
                        boundary_id=boundary.id,
                        source_id=boundary.source_id,
                    )
                )
        db.execute(
            update(s.ExternalReference)
            .where(
                s.ExternalReference.building_id == b.id,
                s.ExternalReference.kind == "panorama_link",
            )
            .values(status="superseded")
        )
        url = street_view(data)
        if current_grant(db, "street-view")[1].external_links:
            existing = db.scalar(
                select(s.ExternalReference).where(
                    s.ExternalReference.building_id == b.id,
                    s.ExternalReference.url == url,
                )
            )
            if existing:
                existing.status = "availability_unknown"
            else:
                db.add(
                    s.ExternalReference(
                        id=stable("street-view", b.id, url),
                        building_id=b.id,
                        source_id="street-view",
                        kind="panorama_link",
                        url=url,
                        status="availability_unknown",
                    )
                )
    data["neighborhood"] = (
        data.get("postal_neighborhood")
        or data.get("advertised_neighborhood")
        or next(iter(data.get("project_neighborhoods", [])), None)
    )


def correct(db, b, body, flags):
    changes = body.fields.model_dump(exclude_unset=True) if body.fields else {}
    data = {**b.payload, **changes}
    if "year" in changes:
        data["decade"] = data["year"] // 10 * 10
    address_status = b.address_status
    status = b.status
    verify = body.action == "verify"
    if verify and not all(
        data.get(k) for k in ("name", "street", "number", "city", "state", "country")
    ):
        raise ValueError("Name and address required")
    main = None
    if verify or {"street", "number", "postal_code"}.intersection(changes):
        if changes.keys() & {"street", "number"} and "postal_code" not in changes:
            data.pop("postal_code", None)
        entry = Entrance(
            street=data.get("street"),
            number=data.get("number"),
            postal_code=data.get("postal_code"),
        )
        options = list(entry.normalized())
        if len(options) != 1:
            raise ValueError(
                "Specify one main address and add other entrances separately"
            )
        main = options[0]
        data.update(
            street=main["street"], number=main["number"], postal_code=main.get("cep")
        )
        changes.update(
            street=data["street"],
            number=data["number"],
            postal_code=data.get("postal_code"),
        )
        address_status = "verified"
    if verify:
        changes.update(
            name=data["name"],
            city=data["city"],
            state=data["state"],
            country=data["country"],
        )
        data.update(
            reviewed=True,
            verification_method="human",
            verified_on=time.strftime("%Y-%m-%d", time.gmtime()),
        )
        status = "verified"
    changes = {k: v for k, v in changes.items() if v is not None}
    record = source_record(db, b.id, body, changes)
    if main:
        set_address(db, b, data, main, record, True)
    lock_labels(db, b, data, changes)
    if body.url:
        data["sources"] = list(dict.fromkeys([*data.get("sources", []), body.url]))
    data["source_ids"] = list(dict.fromkeys([*data.get("source_ids", []), "reviewer"]))
    cleared = set()
    if "name" in changes:
        cleared.update(
            {
                "missing_name",
                "name_conflict",
                "check_name",
                "possible_truncation",
                "legacy_name_conflict",
            }
        )
    if main:
        cleared.add("missing_address")
    if "postal_code" in changes:
        cleared.update({"postal_conflict", "review_postal_code"})
    if "latitude" in changes:
        cleared.update({"missing_coordinates", "coordinate_conflict"})
    cleared.update("conflict_" + k for k in changes)
    if cleared:
        db.execute(
            update(s.Review)
            .where(
                s.Review.building_id == b.id,
                s.Review.kind.in_(cleared),
                s.Review.status == "open",
            )
            .values(status="resolved")
        )
    flags.difference_update(cleared)
    b.review_locks = sorted(set(b.review_locks or []) | set(changes))
    update_projection(b, data, status, address_status, b.quality)
    return record


def other(db, b, body):
    target = db.get(Building, body.target_id)
    if not target or target.id == b.id:
        raise ValueError("Unknown or identical building")
    if target.revision != body.target_revision:
        raise StaleDataError()
    return target


def image_action(db, b, body, actor, controlled_id=None):
    image = db.get(s.Image, body.image_id)
    if not image or image.building_id != b.id:
        raise ValueError("Unknown photograph")
    controlled = (image.visual_attributes or {}).get("facade_item")
    if controlled and controlled != controlled_id:
        raise ValueError("Use the controlled acquisition review")
    previous = {"status": image.status, "category": image.category, "building_id": b.id}
    if body.action != "reject_image" and not Access(db).permits(
        image, "review" if controlled else "display"
    ):
        raise ValueError("Cannot review an inaccessible image")
    if body.action == "recategorize":
        permitted = db.get(s.Source, image.source_id).limits.get("categories")
        if permitted and body.category not in permitted:
            raise ValueError("Not licensed for that category")
        image.category = body.category
        image.perspective = PERSPECTIVES[body.category]
        image.status = "pending"
    elif body.action == "reject_image":
        image.status = "rejected"
    elif body.action == "approve_image":
        if image.category == "other":
            raise ValueError("A reviewable category is required")
        if image.status == "rejected":
            raise ValueError("Resolve a rejected image before approval")
        image.status = "approved"
    elif body.action == "move_image":
        target = other(db, b, body)
        if target.status == "merged" or image.source_id in ORTHOPHOTO_MANIFESTS:
            raise ValueError("Invalid image association")
        image.building_id = target.id
        image.tower_id = None
        image.status = "pending"
        target.updated_at = time.time()
        db.add(
            s.History(
                building_id=target.id,
                action="receive_image",
                actor=actor,
                reason=body.reason,
                after={"image_id": image.id, "previous_id": b.id},
            )
        )
    for item in db.scalars(
        select(s.Review).where(
            s.Review.building_id == b.id,
            s.Review.kind == "image",
            s.Review.status == "open",
        )
    ):
        if item.details.get("image_id") == image.id:
            item.status = "resolved"
    if image.status == "pending":
        details = {"image_id": image.id, "from": b.id, "revision": body.revision}
        db.add(s.Review(**create_review(image.building_id, "image", details)))
    return previous, dict(
        image_id=image.id,
        status=image.status,
        category=image.category,
        building_id=image.building_id,
    )


def redirect(db, b, body, actor):
    source = other(db, b, body)
    if body.action == "merge":
        if source.status == "merged" or db.scalar(
            select(s.Merge).where(s.Merge.target == source.id)
        ):
            raise ValueError("Redirect chains are prohibited")
        db.add(s.Merge(source=source.id, target=b.id, previous_status=source.status))
        source.status = "merged"
    else:
        link = db.scalar(
            select(s.Merge).where(s.Merge.source == source.id, s.Merge.target == b.id)
        )
        if not link:
            raise ValueError("No such merge")
        source.status = link.previous_status
        db.delete(link)
    db.add(
        s.History(
            building_id=source.id,
            action=body.action,
            actor=actor,
            reason=body.reason,
            after={"canonical_id": b.id if body.action == "merge" else source.id},
        )
    )


def apply(db, b, body, actor, *, controlled_id=None):
    if b.revision != body.revision:
        raise StaleDataError()
    if b.status == "merged":
        raise ValueError("Review the canonical building")
    flags = set(b.payload.get("quality_flags", []))
    before = {"revision": b.revision, "status": b.status, "facts": b.payload}
    after = {"target_id": body.target_id, "review_id": body.review_id}
    record = None
    if body.action == "resolve":
        item = db.get(s.Review, body.review_id)
        if (
            not item
            or item.building_id != b.id
            or item.status != "open"
            or item.kind == "image"
        ):
            raise ValueError("Invalid review")
        item.status = "resolved"
        if item.kind == "feedback":
            feedback = db.get(s.Feedback, item.details["feedback_id"])
            if feedback:
                feedback.status = "reviewed"
        db.flush()
        if not db.scalar(
            select(s.Review.id).where(
                s.Review.building_id == b.id,
                s.Review.kind == item.kind,
                s.Review.status == "open",
            )
        ):
            flags.discard(item.kind)
    elif body.action in ("correct", "verify"):
        record = correct(db, b, body, flags)
    elif body.action == "add_evidence":
        values = body.fields.model_dump(exclude_unset=True)
        record = source_record(db, b.id, body, values)
        for k, v in values.items():
            if b.payload.get(k) is not None and key(v) != key(b.payload[k]):
                flags.add("conflict_" + k)
                db.add(
                    s.Review(
                        **create_review(
                            b.id,
                            "conflict_" + k,
                            {"incoming": v, "source_record": record.id},
                        )
                    )
                )
    elif body.action == "add_entrance":
        record = source_record(db, b.id, body, {"entrance": body.entrance.model_dump()})
        for a in body.entrance.normalized():
            set_address(db, b, b.payload, a, record, False)
    elif body.action == "link":
        source, grant = current_grant(db, body.source_id)
        if not grant.external_links:
            raise ValueError("No permission for external links")
        from urllib.parse import urlsplit

        host = urlsplit(body.url).hostname
        if source.id == "street-view" and host not in (
            "www.google.com",
            "maps.google.com",
            "www.google.com.br",
            "maps.app.goo.gl",
        ):
            raise ValueError("Only Google Maps links are allowed here")
        db.add(
            s.ExternalReference(
                building_id=b.id,
                source_id=body.source_id,
                url=body.url,
                kind="external",
                status="reported",
            )
        )
        after["url"] = body.url
    elif body.action in ("merge", "split"):
        redirect(db, b, body, actor)
    else:
        previous, new = image_action(db, b, body, actor, controlled_id)
        before["image"] = previous
        after["image"] = new
    if b.status == "conflicting" and not any("conflict" in f for f in flags):
        b.status = "reported"
    b.payload = {
        **b.payload,
        "quality_flags": sorted(flags),
        "reference_status": b.status,
        "address_status": b.address_status,
    }
    b.quality = (
        "conflict"
        if any("conflict" in f for f in flags)
        else "incomplete"
        if not (b.payload.get("name") and b.payload.get("number"))
        else "review"
        if flags
        else "complete"
    )
    if body.action in {
        "correct",
        "verify",
        "merge",
        "split",
        "add_entrance",
        "add_evidence",
    }:
        from .facade.review import invalidate

        invalidate(db, b.id)
        if body.action in {"merge", "split"}:
            invalidate(db, body.target_id)
    b.updated_at = time.time()
    after.update(status=b.status, facts=b.payload)
    db.add(
        s.History(
            building_id=b.id,
            actor=actor,
            action=body.action,
            reason=body.reason,
            before=before,
            after=after,
            run_id=record.run_id if record else None,
        )
    )
    db.flush()
