"""Explicit evidence gates for candidate resolution. Pure distance is never sufficient."""

from collections import defaultdict
from math import inf

import shapely
from rapidfuzz.fuzz import ratio
from sqlalchemy import select

from ..clues import CATALOG, distance
from ..db import Building
from ..ranking import identity
from .geography import project
from .normalize import address_key, key, name_key
from .registry import stable
from .schema import Address, Alias, Geometry, SourceRecord


def normalized(data):
    if not data.get("street") or not data.get("number"):
        return None
    try:
        return address_key(
            data["street"], data["number"], data["country"], data["state"], data["city"]
        )
    except (KeyError, ValueError):
        return None


def separation(a, b):
    if any(
        item.get(field) is None
        for item in (a, b)
        for field in ("latitude", "longitude")
    ):
        return inf
    return distance(a["latitude"], a["longitude"], b["latitude"], b["longitude"])


def overlap(a, b, crs):
    if not a or not b:
        return 0
    x, y = (project(shapely.geometry.shape(g), "EPSG:4326", crs) for g in (a, b))
    union = x.union(y).area
    return x.intersection(y).area / union if union > 0 else 0


class Resolver:
    def __init__(self, db):
        self.known = {}
        self.legacy = set()
        self.addresses = defaultdict(set)
        self.codes = defaultdict(set)
        self.names = defaultdict(set)
        self.linked = {}
        self.shapes = {}
        self.entities = {b.id: b for b in db.scalars(select(Building))}
        for item in CATALOG:
            identifier = identity(item)
            if identifier not in self.entities:
                self.index(identifier, item)
                self.legacy.add(identifier)
        for k, row in self.entities.items():
            self.known[k] = row.payload
            if row.status != "merged":
                self.index(k, row.payload)
            if row.status is None:
                self.legacy.add(k)
        for bid, ref in db.execute(
            select(SourceRecord.building_id, SourceRecord.key).where(
                SourceRecord.source_id == "resolution",
                SourceRecord.key.like("anchor/%"),
            )
        ):
            self.linked[ref] = bid
        for bid, addr, codlog, num in db.execute(
            select(
                Address.building_id, Address.key, Address.codlog, Address.number
            ).where(Address.status != "superseded")
        ):
            if self.entities[bid].status == "merged":
                continue
            self.addresses[addr].add(bid)
            if codlog:
                self.codes[(codlog, num)].add(bid)
        for bid, g in db.execute(
            select(Geometry.building_id, Geometry.geojson).where(
                Geometry.kind == "footprint"
            )
        ):
            self.shapes[bid] = g
        for bid, alias in db.execute(
            select(Alias.building_id, Alias.normalized).where(
                Alias.kind != "historical_street"
            )
        ):
            if self.entities[bid].status != "merged":
                self.names[alias].add(bid)

    def index(self, k, data):
        self.known[k] = data
        if addr := normalized(data):
            self.addresses[addr].add(k)
        for n in [data.get("name"), *data.get("aliases", [])]:
            if n:
                self.names[name_key(n)].add(k)

    @staticmethod
    def anchor(packet):
        return "anchor/" + stable(
            packet.scope.config.id, packet.anchor.source, packet.external_id
        )

    def choose(self, packet):
        cfg = packet.scope.config.resolution
        data = packet.data
        addr = normalized(data)
        origin = self.anchor(packet)
        if origin in self.linked:
            # Any changed address still requires review by the projection writer.
            return self.linked[origin], []
        if packet.link_to:
            if packet.link_to not in self.known:
                raise ValueError("Unknown explicit building link")
            return packet.link_to, []
        possible = set(self.addresses.get(addr, ()))
        for a in packet.addresses:
            if a.get("codlog"):
                possible.update(self.codes.get((a["codlog"], a["number"]), ()))
        for n in [data.get("name"), *data.get("aliases", [])]:
            if n:
                possible.update(self.names.get(name_key(n), ()))
        matches = []
        suspect = []
        footprint = next(
            (o.geometry for o in packet.observations if o.geometry_kind == "footprint"),
            None,
        )
        for k in sorted(possible):
            old = self.known[k]
            if not all(
                key(old.get(field)) == key(data.get(field))
                for field in ("country", "state", "city")
            ):
                continue
            exact = addr is not None and k in self.addresses[addr]
            delta = separation(data, old)
            close = delta <= cfg.address_tolerance_m
            same_street_code = any(
                k in self.codes[(a["codlog"], a["number"])]
                for a in packet.addresses
                if a.get("codlog") and (a["number"] == old.get("number"))
            )
            score = max(
                (
                    ratio(name_key(a), name_key(b))
                    for a in [data.get("name"), *data.get("aliases", [])]
                    for b in [old.get("name"), *old.get("aliases", [])]
                    if a and b
                ),
                default=None,
            )
            similar = score is not None and score >= cfg.name_similarity
            common_shape = (
                overlap(footprint, self.shapes.get(k), packet.scope.crs)
                >= cfg.min_footprint_overlap
            )
            tower_conflict = bool(
                data.get("tower_name")
                and old.get("tower_name")
                and key(data["tower_name"]) != key(old["tower_name"])
            )
            is_collision = bool(score is not None and not similar) or tower_conflict
            if not exact and not close and not common_shape:
                continue
            if exact or same_street_code or similar:
                suspect.append(k)
            if (delta != inf and not close and not common_shape) or tower_conflict:
                continue
            # Preserve the released ID for the same address and cadastral location.
            if k in self.legacy and exact and (close or similar):
                if is_collision:
                    packet.flags.append("legacy_name_conflict")
                matches.append(k)
                continue
            if is_collision or "duplicate_candidate" in packet.flags:
                continue
            if exact and (similar or common_shape or same_street_code and close):
                matches.append(k)
            elif similar and (common_shape or same_street_code and close):
                matches.append(k)
        if len(matches) == 1 and len(suspect) <= 1:
            return matches[0], []
        if suspect:
            packet.flags.append("duplicate_candidate")
        base = identity(data) if addr else None
        if base and base not in self.known:
            return base, suspect
        # Disambiguate multiple towers and unnumbered parcels without a name,
        # postal code or cadastral reference acting as the unique key by itself.
        return stable(
            origin,
            addr,
            data.get("longitude"),
            data.get("latitude"),
            data.get("tower_name"),
        ), suspect

    def remember(self, k, packet, projection):
        self.linked[self.anchor(packet)] = k
        self.legacy.discard(k)
        self.index(k, projection)
        for a in packet.addresses:
            self.addresses[
                address_key(
                    a["street"],
                    a["number"],
                    projection["country"],
                    projection["state"],
                    projection["city"],
                )
            ].add(k)
            if a.get("codlog"):
                self.codes[a["codlog"], a["number"]].add(k)
        for o in packet.observations:
            if o.geometry_kind == "footprint":
                self.shapes[k] = o.geometry
