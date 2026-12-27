"""Local source adapters. Explicitly select building-level fields, never household records."""

import csv
import json
import math
import re
from pathlib import Path
from typing import Literal

import shapely
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pyproj import CRS

from ..clues import cep
from .discovery import Candidate, Observation
from .geography import Scope, geographic_json, project
from .ingest import ingest
from .normalize import key, number_list, street
from .prepare import checksum
from .registry import digest, validate_url

SOURCES = {"operator", "feed", "developer", "condominium", "osm", "geosampa-buildings"}
COMPOUND = {
    "aliases",
    "historical_names",
    "commercial_names",
    "historical_streets",
    "addresses",
    "towers",
    "sizes",
    "floor_plans",
    "cadastral_references",
    "geometry",
    "evidence_status",
}
AMENITIES = {
    "pool",
    "indoor_pool",
    "gym",
    "tennis_court",
    "sports_court",
    "playground",
    "party_room",
    "gourmet_area",
    "sauna",
    "garden",
    "rooftop",
    "concierge",
}
LABELS = {
    "pool": "Piscina",
    "indoor_pool": "Piscina coberta",
    "gym": "Academia",
    "tennis_court": "Quadra de tênis",
    "sports_court": "Quadra poliesportiva",
    "playground": "Playground",
    "party_room": "Salão de festas",
    "gourmet_area": "Área gourmet",
    "sauna": "Sauna",
    "garden": "Jardim",
    "rooftop": "Rooftop",
    "concierge": "Portaria",
}


class Fields(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        str_max_length=500,
        allow_inf_nan=False,
        coerce_numbers_to_str=True,
    )
    name: str | None = None
    official_name: str | None = None
    condominium_name: str | None = None
    development_name: str | None = None
    tower_name: str | None = None
    building_type: (
        Literal[
            "residential", "mixed_use", "residential_tower", "apartments", "condominium"
        ]
        | None
    ) = None
    postal_neighborhood: str | None = None
    advertised_neighborhood: str | None = None
    official_district: str | None = None
    year: int | None = Field(None, gt=0, lt=3000)
    decade: int | None = Field(None, gt=0, lt=3000, multiple_of=10)
    developer: str | None = None
    builder: str | None = None
    architect: str | None = None
    tower_count: int | None = Field(None, gt=0)
    floors: int | None = Field(None, gt=0)
    units: int | None = Field(None, gt=0)
    units_per_floor: int | None = Field(None, gt=0)
    architecture: str | None = None
    facade_colors: str | None = None
    facade_materials: str | None = None
    balcony_type: str | None = None
    window_design: str | None = None
    entrance_features: str | None = None
    visual_landmarks: str | None = None
    sizes: list[float] | None = Field(None, min_length=1, max_length=150)
    area_min: float | None = Field(None, gt=0)
    area_max: float | None = Field(None, gt=0)
    floor_plans: list[str] | None = Field(None, max_length=40)
    bedrooms: int | None = Field(None, ge=0)
    suites: int | None = Field(None, ge=0)
    parking: int | None = Field(None, ge=0)
    duplex: bool | None = None
    penthouse: bool | None = None
    pool: bool | None = None
    indoor_pool: bool | None = None
    gym: bool | None = None
    tennis_court: bool | None = None
    sports_court: bool | None = None
    playground: bool | None = None
    party_room: bool | None = None
    gourmet_area: bool | None = None
    sauna: bool | None = None
    garden: bool | None = None
    rooftop: bool | None = None
    concierge: bool | None = None
    amenities: str | None = None
    distinctive_features: str | None = None

    @model_validator(mode="after")
    def validate_areas(self):
        if self.sizes and min(self.sizes) <= 0:
            raise ValueError("Invalid apartment size")
        if self.area_min and self.area_max and self.area_min > self.area_max:
            raise ValueError("Invalid size range")
        return self


class Entrance(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        str_max_length=300,
        coerce_numbers_to_str=True,
        allow_inf_nan=False,
    )
    street: str = Field(min_length=2, max_length=240)
    number: str
    complement: str | None = None
    codlog: str | None = None
    postal_code: str | None = None
    kind: Literal["main", "pedestrian", "garage", "service", "other"] | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    tower: str | None = None

    @field_validator("postal_code")
    @classmethod
    def postal(cls, v):
        if v and not cep(v):
            raise ValueError("Invalid CEP")
        return cep(v) if v else None

    @model_validator(mode="after")
    def check(self):
        number_list(self.number)
        if self.complement and re.search(
            r"\b(?:ap(?:to|artamento)?|unidade|sala|cj|conjunto)\b",
            self.complement,
            re.I,
        ):
            raise ValueError("Private unit identifiers are out of scope")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Missing entrance coordinate")
        return self

    def normalized(self):
        for n in number_list(self.number):
            d = dict(
                raw=self.street,
                street=street(self.street),
                number=n,
                complement=self.complement,
                original=f"{self.street}, {self.number}",
                cep=self.postal_code,
                codlog=self.codlog,
            )
            if self.kind:
                d["entrance"] = dict(
                    kind=self.kind,
                    latitude=self.latitude,
                    longitude=self.longitude,
                    tower=self.tower,
                )
            yield d


class Filing(Fields):
    external_id: str = Field(min_length=1, max_length=190)
    link_to: str | None = None
    url: str | None = None
    country: str | None = None
    state: str | None = None
    city: str | None = None
    aliases: list[str] = Field(default_factory=list, max_length=50)
    historical_names: list[str] = Field(default_factory=list, max_length=50)
    commercial_names: list[str] = Field(default_factory=list, max_length=50)
    historical_streets: list[str] = Field(default_factory=list, max_length=50)
    towers: list[str] = Field(default_factory=list, max_length=100)
    addresses: list[Entrance] = Field(default_factory=list, max_length=100)
    condominium_key: str | None = None
    development_key: str | None = None
    cadastral_references: list[str] = Field(default_factory=list, max_length=10000)
    longitude: float | None = Field(None, ge=-180, le=180)
    latitude: float | None = Field(None, ge=-90, le=90)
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
    geometry: dict | None = None
    geometry_kind: Literal["footprint", "parcel"] = "footprint"
    evidence_status: dict[
        str, Literal["reported", "inferred", "conflicting", "unknown"]
    ] = Field(default_factory=dict)


def properties(row, source):
    if source == "osm":
        tags = row.get("tags", row)
        if tags.get("building") not in (
            "apartments",
            "residential",
            "dormitory",
            "mixed_use",
            "condominium",
        ):
            return None
        osm_id = row.get("@id") or row.get("id") or tags.get("@id")
        if not osm_id:
            raise ValueError("OSM record ID required")
        fields = {
            "external_id": str(osm_id),
            "name": tags.get("name"),
            "building_type": "mixed_use"
            if tags["building"] == "mixed_use"
            else "residential",
            "architect": tags.get("architect"),
            "facade_materials": tags.get("building:material"),
            "facade_colors": tags.get("building:colour"),
            "geometry": row.get("geometry"),
        }
        if re.fullmatch(r"(way|relation|node)/\d+", str(osm_id)):
            fields["url"] = "https://www.openstreetmap.org/" + str(osm_id)
        if (
            str(tags.get("building:levels", "")).isdigit()
            and int(tags["building:levels"]) > 0
        ):
            fields["floors"] = int(tags["building:levels"])
        if tags.get("addr:street") and tags.get("addr:housenumber"):
            fields["addresses"] = [
                dict(
                    street=tags["addr:street"],
                    number=tags["addr:housenumber"],
                    postal_code=tags.get("addr:postcode"),
                )
            ]
        if alias := tags.get("alt_name"):
            fields["aliases"] = alias.split(";")
        return fields
    values = {
        k: v
        for k, v in row.items()
        if k in Filing.model_fields and v is not None and v != ""
    }
    for field in COMPOUND.intersection(values):
        if isinstance(values[field], str):
            values[field] = json.loads(values[field])
    if row.get("street") and row.get("number"):
        main = {
            k: row[k]
            for k in ("street", "number", "codlog", "complement", "postal_code")
            if row.get(k)
        }
        values["addresses"] = [main, *values.get("addresses", [])]
    if row.get("street") and not row.get("number"):
        raise ValueError("Supply street numbers separately")
    return values


def candidate(record, source, scope, namespace, crs="EPSG:4326"):
    cfg = scope.config
    for value, expected in [
        (record.country, cfg.country),
        (record.state, cfg.state),
        (record.city, cfg.municipality),
    ]:
        if value and key(value) != key(expected):
            raise ValueError("Jurisdiction differs from selected scope")
    if (record.longitude is None) != (record.latitude is None):
        raise ValueError("Missing coordinate")
    if record.url:
        validate_url(record.url)
    data = record.model_dump(include=set(Fields.model_fields), exclude_none=True)
    if not data.get("name"):
        data["name"] = (
            record.official_name
            or record.condominium_name
            or record.development_name
            or record.tower_name
        )
    statuses = record.evidence_status.copy()
    geometry = metric = None
    if record.geometry:
        geom = project(shapely.geometry.shape(record.geometry), crs)
        if geom.geom_type == "Point":
            data.update(
                longitude=geom.x,
                latitude=geom.y,
                precision=record.precision or "approximate",
            )
        elif geom.geom_type in ("Polygon", "MultiPolygon"):
            metric = project(geom, "EPSG:4326", scope.crs)
            geometry = geographic_json(geom)
            center = project(metric.centroid, scope.crs)
            data.update(
                longitude=center.x,
                latitude=center.y,
                precision="parcel_centroid"
                if record.geometry_kind == "parcel"
                else "building_centroid",
            )
            statuses.update(latitude="inferred", longitude="inferred")
        else:
            raise ValueError("Expected a polygon, multipolygon or point")
    if record.latitude is not None:
        if (
            metric
            and metric.distance(scope.point(record.longitude, record.latitude))
            > cfg.resolution.address_tolerance_m
        ):
            raise ValueError("Coordinates contradict geometry")
        data.update(
            longitude=record.longitude,
            latitude=record.latitude,
            precision=record.precision or "approximate",
        )
        statuses.pop("latitude", None)
        statuses.pop("longitude", None)
    if data.get("latitude") is not None:
        data["coordinate_source"] = source
    if record.sizes:
        for attr, op in [("area_min", min), ("area_max", max)]:
            if attr not in data:
                data[attr] = op(record.sizes)
                statuses[attr] = "inferred"
    for flag, field in [(True, "amenities"), (False, "absent")]:
        items = [LABELS[k] for k in sorted(AMENITIES) if data.get(k) is flag]
        if items:
            data[field] = ", ".join(filter(None, [data.get(field), *items]))
    addresses = [a for entry in record.addresses for a in entry.normalized()]
    if not addresses and not record.link_to and not geometry:
        raise ValueError("Require an address, footprint or explicit building link")
    values = {
        **data,
        "addresses": addresses,
        "towers": record.towers,
        "aliases": record.aliases,
        "historical_names": record.historical_names,
        "commercial_names": record.commercial_names,
        "historical_streets": record.historical_streets,
        "cadastral_references": record.cadastral_references,
    }
    if addresses:
        main = addresses[0]
        values.update(
            street=main["street"], number=main["number"], postal_code=main.get("cep")
        )
    external_id = namespace + "/" + record.external_id
    obs = Observation(
        source,
        external_id,
        values,
        record.url,
        crs
        if record.geometry
        else "EPSG:4326"
        if record.latitude is not None
        else None,
        statuses,
        "source import",
        geometry,
        record.geometry_kind if geometry else None,
    )
    packet = Candidate(
        scope,
        external_id,
        data,
        [obs],
        addresses=addresses,
        link_to=record.link_to,
        condominium_key=namespace + "/" + record.condominium_key
        if record.condominium_key
        else None,
        development_key=namespace + "/" + record.development_key
        if record.development_key
        else None,
    )
    if record.official_district:
        packet.labels.append(
            dict(
                kind="administrative", label=record.official_district, source_id=source
            )
        )
    packet.towers = list(
        dict.fromkeys(
            record.towers
            + ([record.tower_name] if record.tower_name else [])
            + [a.tower for a in record.addresses if a.tower]
        )
    )
    for group, kind in [
        (record.aliases, "reported"),
        (record.historical_names, "historical"),
        (record.commercial_names, "commercial"),
        (record.historical_streets, "historical_street"),
    ]:
        packet.aliases.extend((a, kind) for a in group)
    packet.references = [
        dict(kind="municipal", source=source, reference=r)
        for r in record.cadastral_references
    ]
    if "conflicting" in statuses.values():
        packet.status = "conflicting"
        packet.flags.extend(
            "conflict_" + k for k, v in statuses.items() if v == "conflicting"
        )
    elif statuses.get("name") in {"inferred", "unknown"}:
        packet.status = "inferred"
    packet.flags.append("check_source")
    packet.finish(metric)
    if record.official_district and key(record.official_district) != key(
        packet.data.get("official_district")
    ):
        packet.flags.append("conflict_district")
    return packet


def rows(path, layer=None):
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            header = f.readline()
            f.seek(0)
            delimiter = ";" if header.count(";") > header.count(",") else ","
            for row in csv.DictReader(f, delimiter=delimiter):
                yield row, "EPSG:4326"
    elif suffix in (".json", ".geojson"):
        content = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(content, list):
            for row in content:
                yield row, "EPSG:4326"
        elif content.get("type") == "FeatureCollection":
            crs = CRS.from_user_input(
                content.get("crs", {}).get("properties", {}).get("name", "EPSG:4326")
            ).to_string()
            for feature in content["features"]:
                if feature["type"] != "Feature":
                    raise ValueError("Invalid feature")
                properties = feature.get("properties") or {}
                if "id" in feature:
                    properties.setdefault("id", feature["id"])
                yield {**properties, "geometry": feature.get("geometry")}, crs
        else:
            raise ValueError("Expected a JSON array or GeoJSON FeatureCollection")
    elif suffix == ".gpkg":
        import pyogrio
        from pyogrio import raw

        info = pyogrio.read_info(path, layer=layer)
        if info["driver"] != "GPKG" or not info.get("crs"):
            raise ValueError("Declared GeoPackage CRS required")
        crs = CRS.from_user_input(info["crs"]).to_string()
        meta, _, geometries, arrays = raw.read(path, layer=layer)
        for i, geometry in enumerate(geometries):
            d = {}
            for field, array in zip(meta["fields"], arrays, strict=True):
                value = array[i].item() if hasattr(array[i], "item") else array[i]
                if isinstance(value, float) and math.isnan(value):
                    continue
                if isinstance(value, float) and value.is_integer():
                    value = int(value)
                d[field] = value
            if geometry:
                d["geometry"] = shapely.geometry.mapping(shapely.from_wkb(geometry))
            yield d, crs
    else:
        raise ValueError("Expected CSV, JSON, GeoJSON or GeoPackage")


def import_file(path, source, namespace, *, mapping=None, layer=None, scope=None):
    path = Path(path)
    if source not in SOURCES or not re.fullmatch("[a-zA-Z0-9_.-]{1,90}", namespace):
        raise ValueError("Invalid dataset namespace or source")
    scope = scope or Scope()

    def packets():
        for i, (raw, crs) in enumerate(rows(path, layer), 1):
            raw = {
                **raw,
                **{
                    dest: raw[src]
                    for dest, src in (mapping or {}).items()
                    if src in raw
                },
            }
            fields = properties(raw, source)
            if fields is None:
                continue
            try:
                record = Filing.model_validate(fields)
                packet = candidate(record, source, scope, namespace, crs)
            except ValueError as err:
                raise ValueError(f"Invalid building record {i}") from err
            if "outside_scope" not in packet.flags:
                yield packet

    return ingest(
        packets(),
        scope,
        "import/" + source,
        digest([checksum(path), source, namespace, layer, mapping]),
    )
