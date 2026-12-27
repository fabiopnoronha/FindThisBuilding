"""Public building-level projections and geographically bounded catalog queries."""

from collections import Counter, defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, or_, select

from ..clues import distance
from ..db import Building
from . import schema as s
from .images import PERSPECTIVES, SEARCHABLE
from .normalize import key, street_key
from .registry import Access
from .vision import active_model


class Filters(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )
    q: str = Field("", max_length=160)
    neighborhood: str | None = Field(None, max_length=120)
    zone: Literal["inside", "buffer", "any"] = "any"
    street: str | None = Field(None, max_length=240)
    status: Literal["verified", "reported", "inferred", "conflicting"] | None = None
    quality: Literal["complete", "review", "incomplete", "conflict"] | None = None
    source: str | None = Field(None, max_length=88)
    decade: int | None = Field(None, ge=1000, le=3000)
    has_images: bool | None = None
    min_images: int = Field(0, ge=0, le=100000)
    category: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    radius_m: int | None = Field(None, gt=0, le=100000)
    attributes: dict[str, str | int | float | bool] = Field(
        default_factory=dict, max_length=24
    )
    limit: int = Field(30, ge=1, le=200)
    offset: int = Field(0, ge=0)

    @field_validator("category")
    @classmethod
    def check_category(cls, v):
        if v is not None and v not in PERSPECTIVES:
            raise ValueError("Unknown image category")
        return v

    @model_validator(mode="after")
    def radius(self):
        if sum(
            v is not None for v in (self.latitude, self.longitude, self.radius_m)
        ) not in [0, 3]:
            raise ValueError("Provide latitude, longitude and radius together")
        if self.has_images is False and (self.min_images or self.category):
            raise ValueError("Conflicting image filters")
        return self


def address(data):
    first = ", ".join(str(data[k]) for k in ("street", "number") if data.get(k))
    return (
        " · ".join(
            filter(
                None,
                [
                    first,
                    data.get("neighborhood"),
                    data.get("city"),
                    data.get("state"),
                    data.get("postal_code"),
                ],
            )
        )
        or None
    )


def project_building(b):
    d = b.payload
    text = address(d)
    return {
        "id": b.id,
        "name": d.get("name"),
        "address": text,
        "exact_address": text
        if b.address_status == "verified" and d.get("number")
        else None,
        "street": d.get("street"),
        "number": d.get("number"),
        "latitude": b.latitude,
        "longitude": b.longitude,
        "precision": b.precision,
        "neighborhood": d.get("neighborhood"),
        "project_neighborhoods": d.get("project_neighborhoods", []),
        "status": b.status,
        "address_status": b.address_status,
        "quality": b.quality,
        "decade": b.decade,
        "revision": b.revision,
        "verification_method": d.get("verification_method"),
        "flags": d.get("quality_flags", []),
    }


def canonical_ids(db):
    return dict(db.execute(select(s.Merge.source, s.Merge.target)).all())


def member_ids(db, bid):
    return [bid, *db.scalars(select(s.Merge.source).where(s.Merge.target == bid))]


def image_info(db, category=None):
    access = Access(db)
    redirects = canonical_ids(db)
    images = defaultdict(dict)
    query = (
        select(s.Image, s.ImageAsset.family_id)
        .join(s.ImageAsset)
        .where(s.Image.status.in_(SEARCHABLE))
    )
    if category:
        query = query.where(s.Image.category == category)
    for im, family in db.execute(query.order_by(s.Image.created_at)):
        if not access.permits(im, "store_image"):
            continue
        target = redirects.get(im.building_id, im.building_id)
        images[target].setdefault(family, im)
    return images


def attr_match(data, attributes):
    for field, expected in attributes.items():
        actual = data.get(field)
        if actual is None:
            return False
        if isinstance(expected, str):
            if key(expected) not in key(actual):
                return False
        elif expected != actual:
            return False
    return True


def filtered(db, f: Filters, images=None, ids=None):
    stmt = select(Building).where(
        Building.status.is_not(None), Building.status != "merged"
    )
    if ids is not None:
        stmt = stmt.where(Building.id.in_(ids))
    for field in ("status", "quality", "decade"):
        value = getattr(f, field)
        if value is not None:
            stmt = stmt.where(getattr(Building, field) == value)
    if f.neighborhood or f.zone != "any":
        labels = select(s.Membership.building_id).where(s.Membership.kind == "project")
        if f.neighborhood:
            names = [
                n.name
                for n in db.scalars(select(s.Neighborhood))
                if key(f.neighborhood) in [key(name) for name in [n.name, *n.aliases]]
            ]
            labels = labels.where(s.Membership.label.in_(names or [f.neighborhood]))
        if f.zone != "any":
            labels = labels.where(s.Membership.zone == f.zone)
        stmt = stmt.where(Building.id.in_(labels))
        if f.zone == "buffer" and not f.neighborhood:
            stmt = stmt.where(
                Building.id.not_in(
                    select(s.Membership.building_id).where(
                        s.Membership.kind == "project", s.Membership.zone == "inside"
                    )
                )
            )
    if f.street:
        historical = select(s.Alias.building_id).where(
            s.Alias.kind == "historical_street",
            s.Alias.normalized == street_key(f.street),
        )
        current = select(s.Address.building_id).where(
            s.Address.status != "superseded",
            s.Address.street_key == street_key(f.street),
        )
        stmt = stmt.where(or_(Building.id.in_(current), Building.id.in_(historical)))
    if f.source:
        stmt = stmt.where(
            Building.id.in_(
                select(s.SourceRecord.building_id).where(
                    s.SourceRecord.source_id == f.source
                )
            )
        )
    if f.radius_m:
        lat_span = f.radius_m / 110000
        stmt = stmt.where(
            Building.latitude.between(f.latitude - lat_span, f.latitude + lat_span),
            Building.longitude.is_not(None),
        )
    if f.min_images or f.category or f.has_images is not None:
        if images is None:
            images = image_info(db, f.category)
        ids = [k for k, items in images.items() if len(items) >= max(1, f.min_images)]
        stmt = stmt.where(
            Building.id.in_(ids)
            if f.has_images is not False
            else Building.id.not_in(list(images))
        )
    terms = key(f.q).split()
    if terms:
        extra = defaultdict(list)
        for bid, name in db.execute(
            select(s.Address.building_id, s.Address.normalized).where(
                s.Address.status != "superseded"
            )
        ):
            extra[bid].append(name)
        for bid, name in db.execute(select(s.Alias.building_id, s.Alias.name)):
            extra[bid].append(name)
    for b in db.scalars(
        stmt.order_by(
            Building.name_key.is_(None),
            Building.name_key,
            Building.address_key,
            Building.id,
        )
    ):
        data = b.payload
        if terms:
            combined = key(
                " ".join(
                    str(x or "")
                    for x in [
                        data.get("name"),
                        data.get("street"),
                        data.get("number"),
                        data.get("postal_code"),
                        data.get("developer"),
                        *data.get("aliases", []),
                        *extra[b.id],
                        b.id,
                    ]
                )
            )
            if not all(t in combined for t in terms):
                continue
        if (
            f.radius_m
            and distance(f.latitude, f.longitude, b.latitude, b.longitude) > f.radius_m
        ):
            continue
        if not attr_match(data, f.attributes):
            continue
        yield b


def browse(db, f):
    images = image_info(db, f.category)
    access = Access(db)
    rows = list(filtered(db, f, images))
    results = []
    for b in rows[f.offset : f.offset + f.limit]:
        photos = images.get(b.id, {})
        thumb = next(
            (im.id for im in photos.values() if access.permits(im, "display")), None
        )
        results.append(
            dict(**project_building(b), image_count=len(photos), thumbnail_id=thumb)
        )
    return dict(total=len(rows), offset=f.offset, items=results)


def map_data(db, f):
    images = image_info(db, f.category)
    points = []
    for b in filtered(db, f, images):
        if b.latitude is None or b.longitude is None:
            continue
        d = b.payload
        points.append(
            [
                b.longitude,
                b.latitude,
                b.id,
                b.status,
                d.get("name"),
                d.get("street"),
                d.get("number"),
                len(images.get(b.id, ())),
            ]
        )
    return {"points": points}


def stats(db):
    images = image_info(db)
    active = active_model(db)
    access = Access(db)
    vectors = (
        set(
            db.scalars(
                select(s.Embedding.asset_id).where(s.Embedding.model_id == active.id)
            )
        )
        if active
        else set()
    )
    categories = Counter({c: 0 for c in PERSPECTIVES})
    visual = set()
    photos = Counter()
    covered = set()
    goals = Counter()
    for bid, members in images.items():
        counts = Counter(im.category for im in members.values())
        categories.update(counts)
        photos[bid] = len(members)
        covered.add(bid)
        if any(
            im.asset_id in vectors and access.permits(im, "machine_learning")
            for im in members.values()
        ):
            visual.add(bid)
        goals["exteriors"] += (
            sum(
                counts[c] for c in ("exterior_facade", "exterior_side", "exterior_rear")
            )
            >= 3
        )
        goals["entrance"] += (
            sum(
                counts[c]
                for c in ("building_entrance", "pedestrian_entrance", "garage_entrance")
            )
            >= 1
        )
        goals["common"] += (
            sum(total for c, total in counts.items() if PERSPECTIVES[c] == "common")
            >= 2
        )
        goals["street"] += counts["surrounding_street"] >= 1
    buildings = {
        b.id: b for b in db.scalars(select(Building).where(Building.status != "merged"))
    }
    all_ids = set(buildings)
    inside = defaultdict(set)
    buffers = defaultdict(set)
    for n in db.scalars(select(s.Neighborhood)):
        inside[n.name]
    for bid, label, zone in db.execute(
        select(s.Membership.building_id, s.Membership.label, s.Membership.zone).where(
            s.Membership.kind == "project"
        )
    ):
        if bid in all_ids:
            (inside if zone == "inside" else buffers)[label].add(bid)
    verified = {bid for bid, b in buildings.items() if b.status == "verified"}
    reviewed = {
        bid
        for bid, b in buildings.items()
        if b.payload.get("reviewed") and bid in verified
    }
    exact = {
        bid
        for bid, b in buildings.items()
        if b.address_status == "verified" and b.payload.get("number")
    }

    with_footprint = set(
        db.scalars(select(s.Geometry.building_id).where(s.Geometry.kind == "footprint"))
    )
    with_parcel = set(
        db.scalars(select(s.Geometry.building_id).where(s.Geometry.kind == "parcel"))
    )

    def counts(group):
        return {
            "buildings": len(group),
            "verified": len(group & verified),
            "manually_verified": len(group & reviewed),
            "exact": len(group & exact),
            "with_images": len(group & covered),
            "with_footprint": len(group & with_footprint),
            "with_parcel": len(group & with_parcel),
            "with_embeddings": len(group & visual),
            "images": sum(photos[bid] for bid in group),
        }

    by_area = [
        dict(
            name=n,
            **counts(group),
            buffer=len(buffers[n]),
            buffer_verified=len(buffers[n] & verified),
        )
        for n, group in sorted(inside.items())
    ]
    within = all_ids.intersection(set().union(*inside.values()))
    duplicates = set(
        db.scalars(
            select(s.Review.building_id).where(
                s.Review.kind == "duplicate_candidate", s.Review.status == "open"
            )
        )
    )
    streets = defaultdict(set)
    for k, bid in db.execute(
        select(s.Address.street_key, s.Address.building_id).where(
            s.Address.status != "superseded"
        )
    ):
        if bid in all_ids:
            streets[k].add(bid)
    street_inventory = {
        road.key: (road.street, len(road.segments))
        for road in db.scalars(select(s.Street))
    }
    for b in buildings.values():
        if st := b.payload.get("street"):
            street_inventory.setdefault(street_key(st), (st, 0))
    by_street = [
        dict(street=st, segments=n, **counts(streets[k]))
        for k, (st, n) in sorted(street_inventory.items())
    ]
    return dict(
        **counts(all_ids),
        unnamed_street_ways=db.scalar(
            select(func.count())
            .select_from(s.StreetWay)
            .where(s.StreetWay.street_id.is_(None))
        ),
        street_ways=db.scalar(select(func.count()).select_from(s.StreetWay)),
        inside=counts(within),
        buffer_only=counts(set().union(*buffers.values()) - within),
        pending=len(all_ids - verified),
        duplicate_candidates=len(all_ids & duplicates),
        conflicting=sum(b.quality == "conflict" for b in buildings.values()),
        coordinates=sum(
            b.latitude is not None and b.longitude is not None
            for b in buildings.values()
        ),
        external_links=db.scalar(select(func.count()).select_from(s.ExternalReference)),
        open_reviews=db.scalar(
            select(func.count())
            .select_from(s.Review)
            .where(s.Review.status == "open", s.Review.building_id.in_(all_ids))
        ),
        observations=db.scalar(select(func.count()).select_from(s.Evidence)),
        image_categories=dict(categories),
        coverage_goals=dict(goals),
        images_per_building=dict(Counter(photos[bid] for bid in all_ids)),
        model=active.name if active else None,
        neighborhoods=by_area,
        streets=by_street,
    )
