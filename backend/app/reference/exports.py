"""Portable exports of the public street layers. Never export cases, reviews or images."""

import csv
import io
import json
from collections import defaultdict
from typing import Literal

from sqlalchemy import select

from . import schema as s
from .registry import current_grant

Format = Literal["json", "geojson", "csv"]
FORMATS = {
    "json": "application/json",
    "geojson": "application/geo+json",
    "csv": "text/csv",
}
PUBLIC_STREET_SOURCES = (
    "ibge-cnefe",
    "postal",
    "sp-iptu-2022",
    "osm-roads",
    "bairros-sp",
)


def inventory(db, scope):
    sources = {}
    for code in PUBLIC_STREET_SOURCES:
        src, grant = current_grant(db, code)
        if not grant.redistribute:
            raise ValueError("Street data redistribution unavailable")
        sources[code] = {
            k: getattr(src, k)
            for k in ("name", "version", "license", "attribution", "url")
        }
    streets = {}
    for r in db.scalars(
        select(s.Street).where(s.Street.scope == scope).order_by(s.Street.key)
    ):
        if any(not set(segment["sources"]).issubset(sources) for segment in r.segments):
            raise ValueError("Street has a source outside the public release")
        streets[r.id] = dict(
            id=r.id, name=r.street, key=r.key, segments=r.segments, way_ids=[]
        )
    if not streets:
        raise ValueError("No street data for this scope")
    ways = []
    for w in db.scalars(
        select(s.StreetWay)
        .where(
            s.StreetWay.scope == scope,
            s.StreetWay.source_id == "osm-roads",
            s.StreetWay.version == sources["osm-roads"]["version"],
        )
        .order_by(s.StreetWay.source_key)
    ):
        if w.street_id in streets:
            streets[w.street_id]["way_ids"].append(w.source_key)
        ways.append(
            dict(
                type="Feature",
                id=w.source_key,
                geometry=w.geojson,
                properties=dict(
                    **w.attributes,
                    street_id=w.street_id,
                    source=w.source_id,
                    version=w.version,
                    source_crs=w.source_crs,
                ),
            )
        )
    return {
        "schema_version": "1.0",
        "scope": scope,
        "crs": "EPSG:4326",
        "sources": sources,
        "notes": [
            "All observed street keys. Distinct spellings may describe the same road.",
            "Municipal number ranges reflect observations by parity, not official numbering limits.",
            "Street sample points are rounded census locations, not entrances.",
            "A null street_id keeps an unnamed OSM way separate.",
            "Project polygons can overlap. Postal and administrative classifications differ.",
        ],
        "streets": list(streets.values()),
        "ways": {"type": "FeatureCollection", "features": ways},
    }


def safe(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "-", "+", "@")) else text


def summary_csv(data):
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=";")
    writer.writerow(
        [
            "street_id",
            "street",
            "name_variants",
            "segments",
            "postal_codes",
            "codlogs",
            "postal_neighborhoods",
            "project_inside",
            "project_buffer",
            "osm_ways",
            "sources",
            "attribution",
            "licenses",
        ]
    )
    attribution = " | ".join(s["attribution"] for s in data["sources"].values())
    licenses = " | ".join(sorted({s["license"] for s in data["sources"].values()}))
    for r in data["streets"]:
        values = defaultdict(set)
        for segment in r["segments"]:
            for name in ["cep", "postal_neighborhood"]:
                if segment.get(name):
                    values[name].add(segment[name])
            for name in ["codlogs", "variants", "sources"]:
                values[name].update(segment.get(name, []))
            for group in segment.get("municipal", []):
                for name in ["inside", "buffer"]:
                    values[name].update(group[name])
        if r["way_ids"]:
            values["sources"].add("osm-roads")
        fields = {k: " | ".join(sorted(v)) for k, v in values.items()}
        writer.writerow(
            [
                safe(v)
                for v in [
                    r["id"],
                    r["name"],
                    fields.get("variants", ""),
                    len(r["segments"]),
                    fields.get("cep", ""),
                    fields.get("codlogs", ""),
                    fields.get("postal_neighborhood", ""),
                    fields.get("inside", ""),
                    fields.get("buffer", ""),
                    len(r["way_ids"]),
                    fields["sources"],
                    attribution,
                    licenses,
                ]
            ]
        )
    return out.getvalue().encode("utf-8-sig")


def street_export(db, scope, fmt: Format = "json"):
    data = inventory(db, scope)
    if fmt == "csv":
        return summary_csv(data)
    if fmt == "geojson":
        data = {
            **data["ways"],
            "sources": {"osm-roads": data["sources"]["osm-roads"]},
            "scope": scope,
            "attribution": data["sources"]["osm-roads"]["attribution"],
        }
    return (
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")
