"""Atomic, repeatable reference ingestion. New facts never replace a reviewed decision."""

from collections import Counter, defaultdict

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..db import Building, Session
from . import schema as s
from .discovery import Observation, Pilot, read_rows
from .geography import REFERENCE_DATA, Scope
from .normalize import (
    address_key,
    key,
    name_key,
    number_parts,
    street_key,
    street_parts,
)
from .registry import (
    ORTHOPHOTO_MANIFESTS,
    current_grant,
    digest,
    register,
    stable,
    validate_url,
)
from .resolution import Resolver, normalized


def street_view(d):
    if d.get("latitude") is None or d.get("longitude") is None:
        return None
    return f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={d['latitude']:.7f},{d['longitude']:.7f}"


def update_projection(row, payload, status, address_status, quality):
    row.payload = {**payload, "id": row.id}
    row.status = status
    row.address_status = address_status
    row.building_type = payload.get("building_type")
    row.name_key = name_key(payload.get("name")) or None
    row.address_key = normalized(payload)
    row.country = payload.get("country")
    row.state = payload.get("state")
    row.municipality = payload.get("city")
    row.latitude = payload.get("latitude")
    row.longitude = payload.get("longitude")
    row.precision = payload.get("precision")
    row.decade = payload.get("decade")
    row.quality = quality


def address_values(bid, a, config, record, main, status):
    raw = a.get("raw", a["street"])
    num, suffix = number_parts(a["number"])
    typ, name = street_parts(a["street"])
    k = address_key(
        a["street"], a["number"], config.country, config.state, config.municipality
    )
    return dict(
        id=stable(bid, "address", k),
        building_id=bid,
        key=k,
        street_type=typ,
        street_name=name,
        street_key=street_key(a["street"]),
        original=a.get("original") or f"{raw}, {a['number']}",
        normalized=f"{a['street']}, {num}{suffix}",
        number=num,
        suffix=suffix or None,
        complement=a.get("complement"),
        postal_code=a.get("cep"),
        codlog=a.get("codlog"),
        main=main,
        status=status,
        source_record_id=record,
    )


def create_review(bid, kind, details):
    signature = digest([bid, kind, details])
    return dict(
        id=stable("review", signature),
        signature=signature,
        kind=kind,
        building_id=bid,
        details=details,
        status="open",
    )


class Batch:
    """Flush in dependency order. Ignore identical primary keys only, never other violations."""

    order = (
        s.Neighborhood,
        s.Boundary,
        s.Street,
        s.StreetWay,
        s.SourceRecord,
        s.Development,
        s.Condominium,
        s.CondominiumMember,
        s.Address,
        s.Tower,
        s.Entrance,
        s.Alias,
        s.Membership,
        s.Cadastral,
        s.Geometry,
        s.Evidence,
        s.ExternalReference,
        s.History,
        s.Review,
    )

    def __init__(self, db):
        self.db = db
        self.pending = defaultdict(dict)

    def add(self, model, **kwargs):
        self.pending[model].setdefault(kwargs["id"], kwargs)
        return kwargs["id"]

    def flush(self):
        self.db.flush()
        factory = (
            pg_insert if self.db.bind.dialect.name == "postgresql" else sqlite_insert
        )
        for model in self.order:
            if not self.pending[model]:
                continue
            table = model.__table__
            rows = list(self.pending[model].values())
            for offset in range(0, len(rows), 1000):
                self.db.execute(
                    factory(table).on_conflict_do_nothing(index_elements=["id"]),
                    rows[offset : offset + 1000],
                )
        self.pending.clear()


def areas(batch, scope):
    cfg = scope.config
    codes = {}
    for n in cfg.neighborhoods:
        nid = stable("neighborhood", cfg.id, n.id)
        batch.add(
            s.Neighborhood,
            id=nid,
            scope=cfg.id,
            code=n.id,
            name=n.name,
            aliases=n.aliases,
            country=cfg.country,
            municipality=cfg.municipality,
            state=cfg.state,
        )
        geometry = scope.polygons[n.id][1]
        codes[n.id] = batch.add(
            s.Boundary,
            id=stable(nid, cfg.boundary.version),
            source_id=cfg.boundary.source,
            version=cfg.boundary.version,
            neighborhood_id=nid,
            kind=cfg.boundary.kind,
            name=n.name,
            geometry=__import__("shapely").geometry.mapping(geometry),
            source_crs="EPSG:4326",
            buffer_m=n.buffer_m if n.buffer_m is not None else cfg.buffer_m,
            active=True,
        )
    for code, (name, g) in scope.districts.items():
        codes["district/" + name] = batch.add(
            s.Boundary,
            id=stable("district", cfg.id, code, cfg.districts.version),
            source_id=cfg.districts.source,
            neighborhood_id=None,
            kind="administrative",
            name=name,
            geometry=__import__("shapely").geometry.mapping(g),
            source_crs=cfg.metric_crs,
            buffer_m=None,
            version=cfg.districts.version,
            active=True,
        )
    return codes


def inventory(batch, scope):
    """Include every observed road, even when no apartment matches a given segment."""
    roads = defaultdict(dict)

    def add(raw, code, source, **meta):
        k = street_key(raw)
        if not k:
            return
        seg = roads[k].setdefault(
            code or "",
            dict(street=raw, cep=code, sources=[], points=[], codlogs=[], variants=[]),
        )
        if source not in seg["sources"]:
            seg["sources"].append(source)
        if raw != seg["street"] and raw not in seg["variants"]:
            seg["variants"].append(raw)
        if codlog := meta.pop("codlog", None):
            if codlog not in seg["codlogs"]:
                seg["codlogs"].append(codlog)
        seg.update(meta)
        return seg

    for seg in read_rows("streets"):
        add(seg["street"], seg["cep"], "ibge-cnefe", points=seg["points"])
    for row in read_rows("municipal"):
        for a in row["addresses"]:
            add(a["street"], a.get("cep"), "sp-iptu-2022", codlog=a.get("codlog"))
    for observed in read_rows("municipal_streets"):
        seg = add(
            observed["street"],
            observed["cep"],
            "sp-iptu-2022",
            codlog=observed["codlog"],
        )
        if not seg:
            continue
        raw = observed["raw"]
        if raw != seg["street"] and raw not in seg["variants"]:
            seg["variants"].append(raw)
        seg.setdefault("municipal", []).append(observed)
    postal_areas = {n.name for n in scope.config.neighborhoods}
    for p in read_rows("postal"):
        if (
            p["neighborhood"] not in postal_areas
            and street_key(p["street"]) not in roads
        ):
            continue
        add(
            p["street"],
            p["cep"],
            "postal",
            postal_neighborhood=p["neighborhood"],
            postal_segment=p["segment"],
        )
    from .roads import save_ways

    ways = list(read_rows("roads"))
    for row in ways:
        name = row["attributes"].get("name")
        if name and street_key(name) not in roads:
            add(name, None, "osm-roads")
        elif name:
            for seg in roads[street_key(name)].values():
                if name != seg["street"] and name not in seg["variants"]:
                    seg["variants"].append(name)
    save_ways(batch, scope, roads, ways)
    previous = {
        road.key: road
        for road in batch.db.scalars(
            select(s.Street).where(s.Street.scope == scope.config.id)
        )
    }
    for k, by_cep in roads.items():
        segments = list(by_cep.values())
        sources = {source for seg in segments for source in seg["sources"]}
        src = next(iter(sources)) if len(sources) == 1 else "resolution"
        if k in previous:
            previous[k].segments = segments
            previous[k].source_id = src
        else:
            batch.add(
                s.Street,
                id=stable(scope.config.id, k),
                scope=scope.config.id,
                key=k,
                street=segments[0]["street"],
                segments=segments,
                source_id=src,
            )
    return len(roads)


def keep_location(existing, packet):
    """Never project new memberships for a position that did not win resolution."""
    if not existing or existing.latitude is None or existing.longitude is None:
        return False
    return bool(
        {"latitude", "longitude"} & set(existing.review_locks or [])
        or (packet.data.get("latitude"), packet.data.get("longitude"))
        != (existing.latitude, existing.longitude)
    )


def hydrate_existing(existing, packet):
    """Only fill gaps. Conflicting input is preserved in evidence and sent for review."""
    locks = set(existing.review_locks or [])
    old = existing.payload
    if old.get("reviewed"):
        locks.update(old)
    locked_location = keep_location(existing, packet)
    data = old.copy()
    if locked_location:
        packet.flags[:] = [
            item
            for item in packet.flags
            if item
            not in {"outside_scope", "missing_coordinates", "buffer_only", "boundary"}
        ]
    for field, value in packet.data.items():
        if locked_location and field in {
            "project_neighborhoods",
            "official_district",
            "coordinate_source",
            "neighborhood",
            "precision",
        }:
            continue
        old_value = old.get(field)
        if (
            field in {"sources", "aliases", "source_ids", "project_neighborhoods"}
            and field not in locks
        ):
            data[field] = list(dict.fromkeys((old_value or []) + value))
        elif field == "verification_method":
            continue
        elif old_value is None and field not in locks:
            data[field] = value
        elif old_value != value and (
            field in locks
            or field
            in {
                "street",
                "number",
                "name",
                "year",
                "floors",
                "developer",
                "postal_code",
                "building_type",
            }
        ):
            if key(old_value) != key(value):
                packet.flags.append("conflict_" + field)
                for obs in packet.observations:
                    if field in obs.values:
                        obs.statuses[field] = "conflicting"
    return data


class Writer:
    def __init__(self, db, run, scope):
        self.batch = Batch(db)
        self.run = run
        self.scope = scope
        self.boundaries = areas(self.batch, scope)
        self.resolver = Resolver(db)
        self.db = db
        self.counts = Counter()
        self.sources = {}
        self.seen = set(
            db.execute(
                select(s.SourceRecord.key, s.SourceRecord.digest).where(
                    s.SourceRecord.source_id == "resolution",
                    s.SourceRecord.key.like("anchor/%"),
                )
            ).tuples()
        )
        self.batch.flush()

    def source(self, code):
        if code not in self.sources:
            self.sources[code] = current_grant(self.db, code)
        return self.sources[code]

    def facts(self, bid, obs, fingerprint=None):
        source, _ = self.source(obs.source)
        ref = obs.key if fingerprint else stable(bid, obs.key) + "/" + obs.key
        checksum = fingerprint or obs.checksum
        rid = stable("record", obs.source, ref, checksum)
        self.batch.add(
            s.SourceRecord,
            id=rid,
            building_id=bid,
            source_id=source.id,
            key=ref,
            digest=checksum,
            version=source.version,
            run_id=self.run.id,
            url=validate_url(obs.url),
            source_crs=obs.crs,
        )
        for name, value in obs.values.items():
            self.batch.add(
                s.Evidence,
                id=stable(rid, name),
                building_id=bid,
                field=name,
                value=value,
                status=obs.statuses.get(name, "reported"),
                method=obs.method,
                source_record_id=rid,
            )
        if obs.geometry:
            self.batch.add(
                s.Geometry,
                id=stable("shape", rid),
                building_id=bid,
                geojson=obs.geometry,
                source_record_id=rid,
                source_crs=obs.crs or "EPSG:4326",
                kind=obs.geometry_kind,
            )
        return rid

    def add(self, packet):
        anchor = self.resolver.anchor(packet)
        fingerprint = packet.fingerprint
        if (anchor, fingerprint) in self.seen:
            self.counts["unchanged"] += 1
            return self.resolver.linked[anchor]
        bid, suspect = self.resolver.choose(packet)
        existing = self.resolver.entities.get(bid)
        if existing and existing.status == "merged":
            self.batch.add(
                s.Review, **create_review(bid, "merged_input", {"source": anchor})
            )
            self.counts["merged_skipped"] += 1
            return bid
        keep_position = keep_location(existing, packet)
        if existing:
            before = existing.payload.copy()
            data = hydrate_existing(existing, packet)
            self.counts["enriched"] += 1
        else:
            before = None
            data = packet.data.copy()
            row = Building(id=bid, payload={})
            self.resolver.entities[bid] = row
            self.db.add(row)
            self.counts["created"] += 1
        if existing:
            row = existing
        if "legacy_name_conflict" in packet.flags:
            packet.status = "conflicting"
        if "duplicate_candidate" in packet.flags and packet.status == "verified":
            packet.status = "reported"
        flags = sorted(set(packet.flags) | set((before or {}).get("quality_flags", [])))
        data["quality_flags"] = flags
        status = packet.status
        addr_status = packet.address_status
        if existing:
            status = row.status or (
                "verified" if before.get("reviewed") else packet.status
            )
            addr_status = row.address_status or (
                "verified" if before.get("reviewed") else packet.address_status
            )
            if (
                not row.review_locks
                and not before.get("reviewed")
                and any(i.startswith("conflict_") for i in flags)
            ):
                status = "conflicting"
        data["reference_status"] = status
        data["address_status"] = addr_status
        quality = (
            "conflict"
            if status == "conflicting" or any("conflict" in f for f in flags)
            else "incomplete"
            if not data.get("name") or not data.get("number")
            else "review"
            if flags
            else "complete"
        )
        update_projection(row, data, status, addr_status, quality)
        self.facts(
            bid, Observation("resolution", anchor, {}, method="resolution"), fingerprint
        )
        records = {}
        for obs in packet.observations:
            records.setdefault(obs.source, self.facts(bid, obs))
        record = records[packet.anchor.source]
        cfg = packet.scope.config
        for number, a in enumerate(packet.addresses):
            is_current = normalized(data) == address_key(
                a["street"], a["number"], cfg.country, cfg.state, cfg.municipality
            )
            if (
                not is_current
                and number == 0
                and (
                    set(row.review_locks or []) & {"street", "number"}
                    or (before or {}).get("reviewed")
                )
                and (a.get("entrance") or {}).get("kind") in (None, "main")
            ):
                # Keep the contradictory source observation for review. An old
                # primary address is not automatically a new secondary entrance.
                continue
            values = address_values(
                bid,
                a,
                cfg,
                record,
                is_current,
                addr_status if is_current else "reported",
            )
            aid = self.batch.add(s.Address, **values)
            if a.get("entrance"):
                entry = a["entrance"]
                self.batch.add(
                    s.Entrance,
                    id=stable("entrance", aid, entry),
                    building_id=bid,
                    address_id=aid,
                    kind=entry["kind"],
                    latitude=entry.get("latitude"),
                    longitude=entry.get("longitude"),
                    tower_id=stable("tower", bid, entry["tower"])
                    if entry.get("tower")
                    else None,
                    status="reported",
                    source_record_id=record,
                )
        if packet.condominium_key:
            cid = stable(
                "condominium", cfg.id, packet.anchor.source, packet.condominium_key
            )
            did = None
            if packet.development_key and data.get("development_name"):
                did = self.batch.add(
                    s.Development,
                    id=stable(
                        "development",
                        cfg.id,
                        packet.anchor.source,
                        packet.development_key,
                    ),
                    name=data["development_name"],
                    developer=data.get("developer"),
                    source_record_id=record,
                )
            self.batch.add(
                s.Condominium,
                id=cid,
                name=data.get("condominium_name"),
                development_id=did,
                source_record_id=record,
            )
            self.batch.add(
                s.CondominiumMember,
                id=stable(cid, bid),
                building_id=bid,
                condominium_id=cid,
            )
        for tower in packet.towers:
            self.batch.add(
                s.Tower,
                id=stable("tower", bid, tower),
                building_id=bid,
                name=tower,
                status="reported",
                source_record_id=record,
            )
        for candidate, kind in packet.aliases:
            folded = (
                street_key(candidate)
                if kind == "historical_street"
                else name_key(candidate)
            )
            if folded:
                self.batch.add(
                    s.Alias,
                    id=stable(bid, kind, folded),
                    building_id=bid,
                    name=candidate,
                    kind=kind,
                    normalized=folded,
                    source_record_id=record,
                )
        for m in packet.labels:
            if keep_position and (
                m["kind"] == "project"
                or (
                    m["kind"] == "administrative"
                    and cfg.districts
                    and m["source_id"] == cfg.districts.source
                )
            ):
                continue
            label = m["label"]
            code = m.get("boundary_code", "district/" + label)
            self.batch.add(
                s.Membership,
                id=stable(bid, m["kind"], label, m["source_id"]),
                building_id=bid,
                source_id=m["source_id"],
                label=label,
                kind=m["kind"],
                zone=m.get("zone"),
                distance_m=m.get("distance_m"),
                uncertain=m.get("uncertain", False),
                boundary_id=self.boundaries.get(code)
                if m["kind"] == "project"
                or m["source_id"] == (cfg.districts.source if cfg.districts else None)
                else None,
            )
        for ref in packet.references:
            rid = records[ref["source"]]
            self.batch.add(
                s.Cadastral,
                id=stable(bid, rid, ref["reference"]),
                building_id=bid,
                reference=ref["reference"],
                kind=ref["kind"],
                record_count=ref.get("record_count"),
                source_record_id=rid,
            )
        if (
            not (set(row.review_locks or []) & {"latitude", "longitude"})
            and (url := street_view(data))
            and self.source("street-view")[1].external_links
        ):
            self.batch.add(
                s.ExternalReference,
                id=stable("street-view", bid, url),
                building_id=bid,
                source_id="street-view",
                url=url,
                kind="panorama_link",
                status="availability_unknown",
            )
        for flag in set(packet.flags):
            details = {"candidates": suspect} if flag == "duplicate_candidate" else {}
            if flag.startswith("conflict_"):
                details.update(
                    incoming=packet.data.get(flag.removeprefix("conflict_")),
                    source_record=record,
                )
            self.batch.add(s.Review, **create_review(bid, flag, details))
        self.batch.add(
            s.History,
            id=stable("history", bid, self.run.id, fingerprint),
            building_id=bid,
            action="enrich" if before else "discover",
            actor="ingestion",
            reason=packet.method,
            before=before,
            after={"status": status, "flags": flags, "source_record": record},
            run_id=self.run.id,
        )
        self.resolver.remember(bid, packet, data)
        self.seen.add((anchor, fingerprint))
        self.counts["observations"] += len(packet.observations)
        self.counts["processed"] += 1
        if self.counts["processed"] % 300 == 0:
            self.batch.flush()
        return bid


def ingest(packets, scope, kind, fingerprint, seed=False):
    with Session.begin() as db:
        run = s.Run(
            kind=kind, status="running", scope=scope.config.id, fingerprint=fingerprint
        )
        db.add(run)
        db.flush()
        run_id = run.id
    try:
        with Session.begin() as db:
            register(db)
            run = db.get(s.Run, run_id)
            writer = Writer(db, run, scope)
            if seed:
                writer.counts["streets"] = inventory(writer.batch, scope)
            for packet in packets:
                writer.add(packet)
            writer.batch.flush()
            if seed:
                from .footprints import enrich

                enrich(writer)
            run.status = "completed"
            run.counts = dict(writer.counts)
            result = dict(run=run_id, **writer.counts)
        return result
    except Exception as exc:
        with Session.begin() as db:
            db.execute(
                update(s.Run)
                .where(s.Run.id == run_id)
                .values(status="failed", error=type(exc).__name__)
            )
        raise


def seed_pilot(force=False):
    from .prepare import checksum

    files = sorted(
        p
        for p in REFERENCE_DATA.iterdir()
        if p.suffix in {".geojson", ".yaml", ".gz", ".json"}
        and p.name not in ORTHOPHOTO_MANIFESTS.values()
    )
    signature = digest(["pilot-v1.1", [(p.name, checksum(p)) for p in files]])
    if not force:
        with Session() as db:
            prev = db.scalar(
                select(s.Run).where(
                    s.Run.kind == "pilot",
                    s.Run.status == "completed",
                    s.Run.fingerprint == signature,
                )
            )
            if prev:
                return {"run": prev.id, "cached": True, **prev.counts}
    scope = Scope()
    return ingest(Pilot(scope), scope, "pilot", signature, seed=True)
