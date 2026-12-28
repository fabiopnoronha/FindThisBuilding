"""Build a geography-aware worklist. No photographic labels enter runtime discovery."""

import time
from collections import Counter, defaultdict
from hashlib import sha256
from math import cos, radians, sin

import yaml
from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt
from shapely import STRtree
from shapely.geometry import LineString, Point, shape
from sqlalchemy import select

from ...db import Building
from .. import schema as s
from ..geography import REFERENCE_DATA, project, read_config, transform_for
from ..normalize import address_key
from ..registry import digest


class Targets(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    scope: str
    archive_views: int = Field(ge=0, le=10)
    field_views: int = Field(ge=0, le=10)
    center_m: float = Field(gt=0)
    parcel_gap_m: float = Field(ge=0)
    max_camera_m: float = Field(gt=0)
    areas: dict[str, list[NonNegativeInt]]

    @property
    def views(self):
        return self.archive_views + self.field_views

    def quotas(self, full=False):
        return {a: sum(q) if full else q[0] for a, q in self.areas.items()}


GEO = read_config(REFERENCE_DATA / "scope.yaml")
TARGET = Targets.model_validate(
    yaml.safe_load((REFERENCE_DATA / "facade.yaml").read_text(encoding="utf-8"))
)
if (
    TARGET.scope != GEO.id
    or TARGET.views < 3
    or set(TARGET.areas) != {n.name for n in GEO.neighborhoods}
    or any(not lots for lots in TARGET.areas.values())
):
    raise ValueError("Check acquisition targets against the configured geography")


def identity(b):
    return digest(
        [
            b.id,
            b.status,
            b.address_status,
            b.address_key,
            b.payload.get("name"),
            b.payload.get("street"),
            b.payload.get("number"),
            b.latitude,
            b.longitude,
            b.payload.get("quality_flags"),
        ]
    )


def key(text):
    return sha256(text.encode()).hexdigest()


def valid_building(b):
    return (
        b
        and b.status == "verified"
        and b.address_status == "verified"
        and b.country == GEO.country
        and b.state == GEO.state
        and b.municipality == GEO.municipality
        and b.latitude is not None
        and b.longitude is not None
        and b.quality != "conflict"
        and all(b.payload.get(k) for k in ("street", "number", "name"))
    )


def memberships(db):
    result = defaultdict(dict)
    for bid, label, flag in db.execute(
        select(
            s.Membership.building_id, s.Membership.label, s.Membership.uncertain
        ).where(s.Membership.kind == "project", s.Membership.zone == "inside")
    ):
        result[bid][label] = flag or result[bid].get(label, False)
    return result


def group_locations(db, buildings):
    """Connected components, including bridges through reserves. Never merge entities."""
    parent = {bid: bid for bid in buildings}

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        a, b = root(a), root(b)
        parent[max(a, b)] = min(a, b)

    for statement in (
        select(s.CondominiumMember.building_id, s.CondominiumMember.condominium_id),
        select(s.Address.building_id, s.Address.key).where(
            s.Address.status != "superseded"
        ),
        select(s.Cadastral.building_id, s.Cadastral.reference).where(
            s.Cadastral.kind == "municipal_lot"
        ),
    ):
        first = {}
        for bid, token in db.execute(statement):
            if bid in parent and token:
                union(bid, first.setdefault(token, bid))
    transform = transform_for("EPSG:4326", GEO.metric_crs)
    centers = [
        (
            bid,
            Point(*(round(v, 2) for v in transform.transform(b.longitude, b.latitude))),
        )
        for bid, b in buildings.items()
    ]
    parcels = [
        (bid, project(shape(g), "EPSG:4326", GEO.metric_crs))
        for bid, g in db.execute(
            select(s.Geometry.building_id, s.Geometry.geojson).where(
                s.Geometry.kind == "parcel"
            )
        )
        if bid in parent
    ]
    for rows, distance in ((centers, TARGET.center_m), (parcels, TARGET.parcel_gap_m)):
        tree = STRtree([g for _, g in rows])
        for bid, g in rows:
            for j in tree.query(g, predicate="dwithin", distance=distance):
                union(bid, rows[j][0])
    return {bid: key("geog-v1|" + root(bid))[:12] for bid in buildings}


def selection(db, full=False, *, include_lot=False):
    labels = memberships(db)
    flagged = set(
        db.scalars(
            select(s.Review.building_id).where(
                s.Review.kind == "duplicate_candidate", s.Review.status == "open"
            )
        )
    )
    buffer = set(
        db.scalars(
            select(s.Membership.building_id).where(
                s.Membership.kind == "project", s.Membership.zone == "buffer"
            )
        )
    )
    pool = {}
    areas = defaultdict(list)
    excluded = Counter()
    for b in db.scalars(
        select(Building).where(Building.status == "verified").order_by(Building.id)
    ):
        if not valid_building(b) or b.id in flagged:
            excluded["review"] += 1
            continue
        if not labels[b.id]:
            excluded["buffer" if b.id in buffer else "outside"] += 1
            continue
        if len(labels[b.id]) != 1:
            excluded["overlap"] += 1
            continue
        area = next(iter(labels[b.id]))
        if area in TARGET.areas:
            pool[b.id] = b
            areas[area].append(b.id)
    group = group_locations(db, pool)
    lots = defaultdict(list)

    def tie(v):
        return key("ftb-27-split-v1|" + v)

    chosen = {}
    for area, quotas in TARGET.areas.items():

        def priority(i, area=area):
            return labels[i][area], pool[i].quality != "complete", key("ftb-sp-v1|" + i)

        ranks = {}
        seen = Counter()
        for i in sorted(areas[area], key=priority):
            street = pool[i].payload["street"]
            ranks[i] = seen[street]
            seen[street] += 1
        order = sorted(
            areas[area],
            key=lambda i: (ranks[i] > 0, *priority(i)[:2], ranks[i], priority(i)[2]),
        )
        for i in order[: sum(quotas)]:
            lots[group[i]].append((area, i))
    for area, quotas in TARGET.areas.items():
        left = quotas.copy()
        for token in sorted(lots, key=lambda g: (-len(lots[g]), tie(g))):
            members = lots[token]
            if any(a != area for a, _ in members):
                continue
            n = len(members)
            available = [j for j, v in enumerate(left) if v >= n]
            if not available:
                continue
            j = min(
                available,
                key=lambda j: (
                    (quotas[j] - left[j] + n / 2) / quotas[j],
                    tie(token + str(j)),
                ),
            )
            left[j] -= n
            if full or j == 0:
                for _, i in members:
                    chosen[i] = (pool[i], area, j if include_lot else j == 0)
    return chosen, excluded, group


def plan(db, *, full=False, apply=False, actor=None):
    selected, excluded, groups = selection(db, full)
    current = {
        site.building_id: site
        for site in db.scalars(select(s.FacadeSite).where(s.FacadeSite.active))
    }
    if apply:
        if not actor:
            raise ValueError("A named planner is required")
        if full:
            from .report import trial_complete

            if not trial_complete(db):
                raise ValueError("Trial acceptance required before expansion")
        if {i for i, t in current.items() if full or t.trial} - set(selected):
            raise ValueError("Existing assignments changed. Reconcile before extending")
        for bid, (b, area, trial) in selected.items():
            if bid in current:
                continue
            site = s.FacadeSite(
                building_id=bid,
                scope=GEO.id,
                area=area,
                trial=trial,
                fingerprint=identity(b),
            )
            db.add(site)
            db.add(
                s.History(
                    actor=actor,
                    building_id=bid,
                    action="facade_plan",
                    reason="Provisional assignment",
                    after={"area": area},
                )
            )
        db.flush()
    totals = Counter(a for _, a, _ in selected.values())
    return {
        "applied": apply,
        "sites": len(selected),
        "target_photos": len(selected) * TARGET.views,
        "geographic_groups": len({groups[i] for i in selected}),
        "needs_review": sum(
            bool(b.payload.get("quality_flags")) for b, _, _ in selected.values()
        ),
        "by_area": {
            area: {"sites": totals[area], "gap": quota - totals[area]}
            for area, quota in TARGET.quotas(full).items()
        },
        "excluded": dict(excluded),
        "authorized_spend_cents": 0,
    }


def eligible(db, site, b, checked=True):
    if not (
        site
        and site.active
        and valid_building(b)
        and site.building_id == b.id
        and site.scope == GEO.id
    ):
        return False
    if checked and (not site.checked_by or identity(b) != site.fingerprint):
        return False
    labels = set(
        db.scalars(
            select(s.Membership.label).where(
                s.Membership.building_id == b.id,
                s.Membership.kind == "project",
                s.Membership.zone == "inside",
            )
        )
    )
    return labels == {site.area} and not db.scalar(
        select(s.Review.id).where(
            s.Review.building_id == b.id,
            s.Review.kind == "duplicate_candidate",
            s.Review.status == "open",
        )
    )


def check_site(db, site_id, revision, actor, reason):
    site = db.get(s.FacadeSite, site_id, with_for_update=True)
    b = db.get(Building, site.building_id) if site else None
    if not eligible(db, site, b, False) or revision != b.revision:
        raise ValueError("Refresh the address and resolve conflicting assignments")
    if len(reason.strip()) < 8 or len(reason) > 400:
        raise ValueError("Entrance evidence required")
    site.checked_by = actor
    site.checked_at = time.time()
    site.check_note = reason
    site.fingerprint = identity(b)
    db.add(
        s.History(
            building_id=b.id,
            action="check_facade_entrance",
            actor=actor,
            reason=reason,
            after={"revision": revision, "fingerprint": site.fingerprint},
        )
    )
    db.flush()
    return {"checked": True}


def location(db, b, item):
    """Review aids only. A camera point is not an entrance or proof of identity."""
    requested = address_key(
        item.street, item.number, b.country, b.state, b.municipality
    )
    main = address_key(
        b.payload["street"], b.payload["number"], b.country, b.state, b.municipality
    )
    if requested != main and not db.scalar(
        select(s.Address.id).where(
            s.Address.building_id == b.id,
            s.Address.status == "verified",
            s.Address.key == requested,
        )
    ):
        raise ValueError("entrance_mismatch")
    if item.tower_id:
        t = db.get(s.Tower, item.tower_id)
        if not t or t.building_id != b.id:
            raise ValueError("tower_mismatch")
    flags = list(b.payload.get("quality_flags", []))
    if not item.tower_id and db.scalar(
        select(s.Tower.id).where(s.Tower.building_id == b.id)
    ):
        flags.append("check_tower")
    alt = []
    result = {
        "flags": flags,
        "alternatives": alt,
        "camera_crs": "EPSG:4326",
        "metric_crs": GEO.metric_crs,
    }
    if item.camera is None:
        flags.append("camera_unknown")
        return result
    c = item.camera
    pos = project(Point(c.longitude, c.latitude), "EPSG:4326", GEO.metric_crs)
    center = project(Point(b.longitude, b.latitude), "EPSG:4326", GEO.metric_crs)
    shapes = {
        g.kind: project(shape(g.geojson), "EPSG:4326", GEO.metric_crs)
        for g in db.scalars(
            select(s.Geometry).where(
                s.Geometry.building_id == b.id,
                s.Geometry.kind.in_(("footprint", "parcel")),
            )
        )
    }
    target = shapes.get("footprint", shapes.get("parcel", center))
    distance = pos.distance(target)
    result.update(
        distance_m=round(distance, 1),
        geometry="footprint"
        if "footprint" in shapes
        else "parcel"
        if "parcel" in shapes
        else "center",
    )
    if distance > TARGET.max_camera_m + c.accuracy_m:
        raise ValueError("camera_too_far")
    if c.heading is None:
        flags.append("heading_unknown")
    else:
        angle = radians(c.heading)
        ray = LineString(
            [
                pos,
                (
                    pos.x + TARGET.max_camera_m * sin(angle),
                    pos.y + TARGET.max_camera_m * cos(angle),
                ),
            ]
        )
        if ray.distance(target) > c.accuracy_m + 5:
            flags.append("check_sightline")
    # Alternatives are for inspection only, never automatic reassignment.
    for other in db.scalars(
        select(Building).where(
            Building.id != b.id,
            Building.status != "merged",
            Building.latitude.between(b.latitude - 0.002, b.latitude + 0.002),
            Building.longitude.between(b.longitude - 0.002, b.longitude + 0.002),
        )
    ):
        p = project(Point(other.longitude, other.latitude), "EPSG:4326", GEO.metric_crs)
        if p.distance(center) < 50 and (
            c.heading is None or ray.distance(p) < c.accuracy_m + 15
        ):
            alt.append(other.id)
    if alt:
        flags.append("check_neighbors")
    return result
