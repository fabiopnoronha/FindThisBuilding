"""Entity candidates from independent municipal, postal and census observations."""

import gzip
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

import shapely
from rapidfuzz.fuzz import ratio

from .geography import REFERENCE_DATA, Scope, project
from .normalize import address_key, name_key, street_key
from .registry import REGISTRY, digest, stable


def read_rows(name):
    with gzip.open(
        REFERENCE_DATA / (name + ".jsonl.gz"), "rt", encoding="utf8"
    ) as rows:
        for row in rows:
            yield json.loads(row)


@lru_cache(maxsize=1)
def source_lock():
    return json.loads((REFERENCE_DATA / "sources.lock.json").read_text())


def source_url(filename):
    repo, path = source_lock()[filename]["url"].split("/dash-iptu/")
    return (
        repo.replace("raw.githubusercontent.com/", "github.com/")
        + "/dash-iptu/blob/"
        + path
    )


def clean(data):
    return {k: v for k, v in data.items() if v is not None and v != "" and v != []}


def formatted_cep(digits):
    if not digits:
        return None
    return (
        digits[:5] + "-" + digits[5:] if re.fullmatch(r"[0-9]{8}", digits) else digits
    )


@dataclass
class Observation:
    source: str
    key: str
    values: dict
    url: str | None = None
    crs: str | None = None
    statuses: dict = field(default_factory=dict)
    method: str | None = None
    geometry: dict | None = None
    geometry_kind: str | None = None

    def __post_init__(self):
        self.values = clean(self.values)
        if not self.url:
            self.url = REGISTRY[self.source].get("url")

    @property
    def checksum(self):
        return digest(vars(self))


@dataclass
class Candidate:
    scope: Scope
    external_id: str
    data: dict
    observations: list[Observation]
    addresses: list[dict] = field(default_factory=list)
    labels: list[dict] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    status: str = "reported"
    address_status: str = "reported"
    method: str = "source"
    primary: int = 0
    condominium_key: str | None = None
    development_key: str | None = None
    references: list[dict] = field(default_factory=list)
    aliases: list[tuple] = field(default_factory=list)
    towers: list[str] = field(default_factory=list)
    link_to: str | None = None

    @property
    def anchor(self):
        return self.observations[self.primary]

    @property
    def fingerprint(self):
        cfg = self.scope.config
        return digest(
            [
                self.external_id,
                self.data,
                self.status,
                self.address_status,
                self.labels,
                self.addresses,
                self.aliases,
                self.towers,
                self.flags,
                self.method,
                self.condominium_key,
                self.development_key,
                self.references,
                self.link_to,
                [o.checksum for o in self.observations],
                cfg.boundary.version,
            ]
        )

    def finish(self, parcel=None):
        cfg = self.scope.config
        d = self.data
        d.update(country=cfg.country, state=cfg.state, city=cfg.municipality)
        if self.addresses:
            a = self.addresses[0]
            d.update(
                street=a["street"],
                number=a["number"],
                postal_code=formatted_cep(a.get("cep")),
            )
        else:
            self.address_status = "unknown"
            self.flags.append("missing_address")
        if not d.get("name"):
            self.flags.append("missing_name")
        if d.get("latitude") is not None and d.get("longitude") is not None:
            lon, lat = d["longitude"], d["latitude"]
            memberships = self.scope.classify(lon, lat, parcel)
            for m in memberships:
                self.labels.append(
                    dict(
                        label=m["name"],
                        kind="project",
                        source_id=cfg.boundary.source,
                        zone=m["zone"],
                        uncertain=m["uncertain"],
                        distance_m=m["distance_m"],
                        boundary_code=m["id"],
                    )
                )
            if not memberships:
                self.flags.append("outside_scope")
            inside = [m["name"] for m in memberships if m["zone"] == "inside"]
            if memberships and not inside:
                self.flags.append("buffer_only")
            if any(m["uncertain"] and m["zone"] == "inside" for m in memberships):
                self.flags.append("boundary")
            if inside:
                d["project_neighborhoods"] = inside
            district = self.scope.district(lon, lat)
            if district:
                d["official_district"] = district
                self.labels.append(
                    dict(
                        label=district,
                        kind="administrative",
                        source_id=cfg.districts.source,
                    )
                )
        else:
            self.flags.append("missing_coordinates")
        if self.addresses:
            for kind, field_name, source in [
                ("postal", "postal_neighborhood", "postal"),
                ("advertised", "advertised_neighborhood", self.anchor.source),
                ("cadastral", "municipal_label", self.anchor.source),
            ]:
                if d.get(field_name):
                    self.labels.append(
                        dict(
                            label=d[field_name],
                            kind=kind,
                            source_id=source
                            if self.anchor.source
                            in ("sp-iptu-2022", "sp-lots-2024", "ibge-cnefe")
                            else self.anchor.source,
                        )
                    )
            d["neighborhood"] = (
                d.get("postal_neighborhood")
                or d.get("advertised_neighborhood")
                or next(iter(d.get("project_neighborhoods", [])), None)
            )
        if d.get("year"):
            d["decade"] = int(d["year"]) // 10 * 10
        if "review_postal_code" in self.flags or "postal_conflict" in self.flags:
            d.pop("postal_code", None)
        d["sources"] = list(dict.fromkeys(o.url for o in self.observations if o.url))
        d["aliases"] = list(
            dict.fromkeys(
                a[0]
                for a in self.aliases
                if a[0] != d.get("name") and a[1] != "historical_street"
            )
        )
        d["source_ids"] = sorted(set(o.source for o in self.observations))
        d["verification_method"] = self.method
        self.data = clean(d)
        self.flags = list(dict.fromkeys(self.flags))
        return self


def census_record(row):
    return Observation(
        "ibge-cnefe",
        stable("cnefe", row["raw"], row["cep"], row["number"]),
        dict(
            street=row["street"],
            original_street=row["raw"],
            number=row["number"],
            postal_code=formatted_cep(row["cep"]),
            census_apartment_count=row["apartments"],
            name=row["name"],
            blocks=row["blocks"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            precision="census_median",
        ),
        crs="EPSG:4674",
        method="CNEFE address group",
        statuses={"latitude": "inferred", "longitude": "inferred"},
    )


def postal_observation(record):
    return Observation(
        "postal",
        record["cep"],
        dict(
            street=record["street"],
            number=record.get("number"),
            name=record.get("name"),
            postal_code=formatted_cep(record["cep"]),
            postal_neighborhood=record["neighborhood"],
        ),
    )


def observed_address(row):
    return {k: row[k] for k in ["street", "number", "raw", "cep"]}


def census_candidate(row, scope, postal, ambiguous):
    obs = census_record(row)
    packet = Candidate(
        scope,
        "ibge/" + obs.key,
        dict(
            name=row["name"],
            building_type="residential",
            precision="census_median",
            longitude=row["longitude"],
            latitude=row["latitude"],
            census_apartment_count=row["apartments"],
            coordinate_source="ibge-cnefe",
        ),
        [obs],
        [observed_address(row)],
        status="inferred",
    )
    post = postal.get(row["cep"])
    if post and street_key(row["street"]) == street_key(post["street"]):
        packet.observations.append(postal_observation(post))
        packet.data["postal_neighborhood"] = post["neighborhood"]
    if ambiguous:
        packet.flags.append("duplicate_candidate")
    packet.flags.append("census_only")
    return packet.finish()


def name_agreement(a, b):
    return name_key(a) == name_key(b) or ratio(name_key(a), name_key(b)) >= 93


class Pilot:
    def __init__(self, scope=None):
        self.scope = scope or Scope()
        self.cfg = self.scope.config.resolution
        self.postal = {p["cep"]: p for p in read_rows("postal")}
        self.named = defaultdict(list)
        for p in self.postal.values():
            if p.get("name"):
                self.named[address_key(p["street"], p["number"])].append(p)
        self.census = list(read_rows("census"))
        self.by_address = defaultdict(list)
        self.by_postal = defaultdict(list)
        for i, c in enumerate(self.census):
            self.by_address[address_key(c["street"], c["number"])].append(i)
            self.by_postal[c["cep"], c["number"]].append(i)
        self.municipal = list(read_rows("municipal"))
        self.counts = Counter(
            address_key(a["street"], a["number"])
            for row in self.municipal
            for a in row["addresses"]
        )
        self.used = set()
        self.ambiguous = set()

    def census_match(self, packet, a, center, shape):
        k = address_key(a["street"], a["number"])
        matches = self.by_address[k]
        if len(matches) > 1 or self.counts[k] > 1:
            packet.flags.append("duplicate_candidate")
            self.ambiguous.update(matches)
            return None
        if not matches:
            # CEP+number and a close spelling are review hints, never an automatic merge.
            for i in self.by_postal[a.get("cep"), a["number"]]:
                candidate = self.census[i]
                if (
                    ratio(street_key(candidate["street"]), street_key(a["street"]))
                    >= self.cfg.name_similarity
                ):
                    self.ambiguous.add(i)
                    packet.flags.append("possible_street_alias")
            return None
        idx = matches[0]
        c = self.census[idx]
        p = self.scope.point(c["longitude"], c["latitude"])
        distance = center.distance(p)
        if distance > self.cfg.address_tolerance_m and (
            shape is None or shape.distance(p) > self.cfg.boundary_tolerance_m
        ):
            packet.flags.append("coordinate_conflict")
            self.ambiguous.add(idx)
            return None
        self.used.add(idx)
        packet.observations.append(census_record(c))
        return c

    def parcel_candidate(self, row):
        lot = row["lot"]
        parcel = (
            project(
                shapely.from_geojson(json.dumps(row["parcel"])),
                "EPSG:4326",
                self.scope.crs,
            )
            if row["parcel"]
            else None
        )
        center = self.scope.point(row["longitude"], row["latitude"])
        data = {
            k: row[k]
            for k in (
                "latitude",
                "longitude",
                "precision",
                "building_type",
                "year",
                "floors",
                "parking",
                "municipal_label",
            )
        }
        data["coordinate_source"] = (
            "sp-lots-2024" if parcel is not None else "sp-iptu-2022"
        )
        packet = Candidate(
            self.scope, "sp-lot/" + lot, data, [], addresses=row["addresses"]
        )
        names = row["names"]
        if names:
            data["name"] = names[0]["name"]
            packet.aliases.extend(
                (r["name"], "reported")
                for r in names[1:]
                if name_agreement(names[0]["name"], r["name"])
            )
        packet.aliases.extend((n, "reported") for n in row["aliases"])
        if row["point_source"]:
            observed = clean(
                dict(
                    municipal_label=row["municipal_label"],
                    name=data.get("name"),
                    cadastral_names=names,
                    aliases=row["aliases"],
                    residential_record_count=row["n"],
                    building_type=row["building_type"],
                    use_classes=row["uses"],
                    parking=data.get("parking"),
                    addresses=row["addresses"],
                    year=data.get("year"),
                    floors=data.get("floors"),
                    blocks=row["blocks"],
                )
            )
            if row.get("point"):
                lon, lat, precise = row["point"]
                observed.update(
                    latitude=lat,
                    longitude=lon,
                    precision="municipal_lot_point"
                    if precise
                    else "municipal_approximate",
                )
            if row["addresses"]:
                a = row["addresses"][0]
                observed.update(
                    clean(
                        dict(
                            street=a["street"],
                            number=a["number"],
                            codlog=a["codlog"],
                            postal_code=formatted_cep(a.get("cep")),
                        )
                    )
                )
            packet.observations.append(
                Observation(
                    "sp-iptu-2022",
                    lot,
                    observed,
                    source_url(row["point_source"]),
                    row["crs"],
                    {
                        "building_type": "inferred",
                        "parking": "inferred",
                        "year": "reported",
                        "floors": "reported",
                    },
                    "IPTU building-level mode",
                )
            )
            packet.references.append(
                dict(
                    kind="municipal_lot",
                    reference=lot,
                    record_count=row["n"],
                    source="sp-iptu-2022",
                )
            )
        if parcel is not None:
            packet.observations.append(
                Observation(
                    "sp-lots-2024",
                    lot,
                    dict(
                        vertical_records_2024=row["vertical_2024"],
                        longitude=data["longitude"],
                        latitude=data["latitude"],
                        precision=data["precision"],
                    ),
                    source_url(row["parcel_source"]),
                    row["crs"],
                    {"latitude": "inferred", "longitude": "inferred"},
                    "2024 parcel geometry",
                    row["parcel"],
                    "parcel",
                )
            )
            packet.references.append(
                dict(
                    kind="municipal_lot",
                    reference=lot,
                    record_count=row["vertical_2024"],
                    source="sp-lots-2024",
                )
            )
        if row["point_source"] and not row["vertical_2024"]:
            packet.flags.append("check_current_use")
        if any("em condomínio" in s for s in row["uses"]):
            packet.condominium_key = "sp-condominium/" + lot
        if row["blocks"]:
            packet.towers = row["blocks"]
            packet.flags.append("check_towers")
        if not packet.addresses:
            packet.status = "inferred"
            return packet.finish(parcel)
        if len(packet.addresses) > 1:
            packet.flags.append("multiple_addresses")
        a = packet.addresses[0]
        address = address_key(a["street"], a["number"])
        match = self.census_match(packet, a, center, parcel)
        for secondary in packet.addresses[1:]:
            self.census_match(packet, secondary, center, parcel)
        post = self.postal.get(a["cep"])
        if post and street_key(post["street"]) == street_key(a["street"]):
            packet.observations.append(postal_observation(post))
            data["postal_neighborhood"] = post["neighborhood"]
        elif post:
            packet.flags.append("postal_conflict")
        if match:
            packet.address_status = "verified"
            if a.get("cep") and match["cep"] != a["cep"]:
                alternate = self.postal.get(match["cep"])
                # An individual building and its street segment can have different CEPs.
                if (
                    post
                    and alternate
                    and street_key(post["street"])
                    == street_key(alternate["street"])
                    == street_key(a["street"])
                ):
                    packet.flags.append("review_postal_code")
                    packet.observations.append(postal_observation(alternate))
                    packet.observations[0].statuses["postal_code"] = "conflicting"
                    for o in packet.observations:
                        if o.source == "ibge-cnefe":
                            o.statuses["postal_code"] = "conflicting"
                else:
                    packet.flags.append("postal_conflict")
            data["census_apartment_count"] = match["apartments"]
        if self.named[address]:
            for p in self.named[address]:
                if p != post:
                    packet.observations.append(postal_observation(p))
                full_name = re.sub(
                    r"^(?:Condomínio )?(?:Edifício )?", "", p["name"]
                ).strip()
                if not full_name:
                    continue
                if data.get("name") and not name_agreement(data["name"], full_name):
                    packet.flags.append("name_conflict")
                elif data.get("name") and name_key(data["name"]) == name_key(full_name):
                    packet.aliases.append((data["name"], "cadastral"))
                    data["name"] = full_name
                elif not data.get("name"):
                    data["name"] = full_name
        if (
            match
            and match.get("name")
            and data.get("name")
            and not name_agreement(match["name"], data["name"])
        ):
            packet.flags.append("name_conflict")
        if any(not name_agreement(n["name"], names[0]["name"]) for n in names[1:]):
            packet.flags.append("name_conflict")
        # A typed municipal reference must dominate the lot. Repetition checks
        # consistency within one source, never the number of independent sources.
        explicit = bool(
            names
            and names[0]["explicit"]
            and names[0]["count"]
            >= max(self.cfg.min_name_records, self.cfg.min_name_share * row["n"])
            and len(names[0]["raw"]) < 20
            and not re.search(
                r"\b(?:RES|S[V]?|APT|SERV|JARD|CONC|PAUL|VIL|E|DE|D|ST|VL|COND|[A-Z])$",
                names[0]["raw"],
            )
        )
        direct = bool(
            names
            and any(
                name_key(n["name"]) == name_key(names[0]["name"])
                for n in self.named[address]
            )
        )
        if any(f.endswith("_conflict") for f in packet.flags):
            packet.status = "conflicting"
        elif (
            match
            and (explicit or direct)
            and row["vertical_2024"]
            and not set(packet.flags) - {"review_postal_code"}
        ):
            packet.status = "verified"
            packet.method = "municipal_postal_census" if direct else "municipal_census"
        if (
            data.get("name")
            and len(names) > 0
            and len(names[0]["raw"]) >= 20
            and not direct
        ):
            packet.flags.append("possible_truncation")
        if packet.status != "verified" and data.get("name") and not packet.flags:
            packet.flags.append("check_name")
        if packet.status == "verified":
            packet.observations.append(
                Observation(
                    "resolution",
                    lot,
                    dict(
                        address_key=address,
                        name=data.get("name"),
                        street=a["street"],
                        number=a["number"],
                        corroboration=[o.source for o in packet.observations],
                    ),
                    statuses={
                        f: "verified"
                        for f in ["address_key", "name", "street", "number"]
                    },
                    method=packet.method,
                )
            )
        return packet.finish(parcel)

    def __iter__(self):
        for row in self.municipal:
            yield self.parcel_candidate(row)
        for i, row in enumerate(self.census):
            if i not in self.used:
                yield census_candidate(
                    row, self.scope, self.postal, i in self.ambiguous
                )
