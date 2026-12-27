"""Public OSM geometry. Infer spatial links only, never names or residential use."""

import gzip
import json
from collections import Counter, defaultdict

import shapely
from sqlalchemy import select

from ..db import Building
from . import schema as s
from .discovery import Observation
from .geography import REFERENCE_DATA, geographic_json, project
from .registry import REGISTRY, stable
from .roads import layer

SOURCE = "osm-footprints"
SOURCE_CRS = "WGS84 local grid: x=(lon+46.6559)*101970, z=-(lat+23.5614)*111320"
FILENAME = "footprints.geojson.gz"


def decode(row):
    """Reverse the distributor's tile transform, including the south-positive axis."""
    path = row["p"]
    if len(path) < 4 or path[0] != path[-1]:
        return None
    polygon = shapely.Polygon(
        [(x / 101970 - 46.6559, -z / 111320 - 23.5614) for x, z in path]
    )
    if not polygon.is_valid or polygon.is_empty or not polygon.area:
        return None
    props = {"way": int(row["id"])}
    # The distributor uses height or levels times 3.1 with clamping. Never save the fallback.
    if row.get("known") is True and 2 <= row["h"] <= 250:
        props["estimated_height_m"] = row["h"]
    return dict(type="Feature", properties=props, geometry=geographic_json(polygon))


def prepare_footprints(folder, target, scope, files):
    metadata = json.loads((folder / "osm-building-manifest.json").read_bytes())
    src = REGISTRY[SOURCE]
    if (
        metadata.get("license") != src["license"]
        or metadata["osmBase"] != src["version"]
    ):
        raise ValueError("Review OSM version and terms before updating the source")
    clip = project(scope.area, scope.crs)
    shapely.prepare(clip)
    result = {}
    skipped = 0
    for name in files:
        if name.endswith("-manifest.json"):
            continue
        if (
            name.removeprefix("osm-building-").removesuffix(".json")
            not in metadata["tiles"]
        ):
            raise ValueError("Unknown OSM footprint tile")
        for row in json.loads((folder / name).read_bytes()):
            feature = decode(row)
            if not feature:
                skipped += 1
                continue
            if not clip.intersects(shapely.geometry.shape(feature["geometry"])):
                continue
            way = row["id"]
            if way in result and result[way] != feature:
                raise ValueError("Inconsistent OSM way geometry")
            result[way] = feature
    layer(target / FILENAME, [result[k] for k in sorted(result)], src["attribution"])
    print("OSM map footprints", len(result), "invalid shapes skipped", skipped)


def within_parcels(features, parcels, scope):
    cfg = scope.config.resolution
    shapes = shapely.from_geojson([json.dumps(f["geometry"]) for f in features])
    shapes = project_array(shapes, scope.crs)
    tree = shapely.STRtree(shapes)
    result = defaultdict(dict)
    for bid, parcel in parcels:
        p = project(shapely.geometry.shape(parcel), "EPSG:4326", scope.crs)
        if p.area <= 0:
            continue
        for index in tree.query(p, predicate="intersects"):
            g = shapes[index]
            if g.area <= 0:
                continue
            area = g.intersection(p).area
            fraction = area / g.area
            # Ignore ancillary structures in the association, retain all polygons on the map.
            if (
                fraction < cfg.footprint_containment
                or area / p.area < cfg.min_parcel_share
            ):
                continue
            f = features[index]
            way = f["properties"]["way"]
            result[bid][way] = (f, round(fraction, 4), round(area / p.area, 4))
    counts = Counter(way for matches in result.values() for way in matches)
    for bid, matches in result.items():
        for way, (f, fraction, share) in sorted(matches.items()):
            ambiguous = len(matches) != 1 or counts[way] != 1
            yield bid, f, fraction, share, ambiguous


def project_array(shapes, crs):
    """Vectorized WGS84 to local metres for the spatial index."""
    from .geography import transform_for

    if len(shapes) and (
        not shapely.is_valid(shapes).all() or shapely.is_empty(shapes).any()
    ):
        raise ValueError("Invalid OSM layer")
    return shapely.transform(
        shapes, transform_for("EPSG:4326", crs).transform, interleaved=False
    )


def enrich(writer):
    from .ingest import create_review

    source, _ = writer.source(SOURCE)
    with gzip.open(REFERENCE_DATA / FILENAME, "rt", encoding="utf-8") as file:
        features = json.load(file)["features"]
    writer.counts["map_footprints"] = len(features)
    existing = set(
        writer.db.execute(
            select(s.SourceRecord.building_id, s.SourceRecord.digest).where(
                s.SourceRecord.source_id == SOURCE,
                s.SourceRecord.version == source.version,
            )
        ).tuples()
    )
    parcels = writer.db.execute(
        select(s.Geometry.building_id, s.Geometry.geojson)
        .join(Building)
        .where(
            s.Geometry.kind == "parcel",
            Building.status != "merged",
            Building.country == writer.scope.config.country,
            Building.state == writer.scope.config.state,
            Building.municipality == writer.scope.config.municipality,
        )
    )
    for bid, f, fraction, share, ambiguous in within_parcels(
        features, parcels, writer.scope
    ):
        props = f["properties"]
        way = props["way"]
        kind = "footprint_candidate" if ambiguous else "footprint"
        facts = {kind: {"osm_way": way, "containment": fraction, "parcel_share": share}}
        if not ambiguous and props.get("estimated_height_m") is not None:
            facts["estimated_height_m"] = props["estimated_height_m"]
        observation = Observation(
            SOURCE,
            f"{source.version}/way/{way}",
            facts,
            url=f"https://www.openstreetmap.org/way/{way}",
            crs=SOURCE_CRS,
            method="parcel_intersection",
            statuses={key: "inferred" for key in facts},
            geometry=f["geometry"],
            geometry_kind=kind,
        )
        writer.counts[kind] += 1
        if (bid, observation.checksum) in existing:
            continue
        rid = writer.facts(bid, observation)
        if ambiguous:
            writer.batch.add(
                s.Review,
                **create_review(
                    bid, "ambiguous_footprint", {"version": source.version}
                ),
            )
        writer.batch.add(
            s.History,
            id=stable("history", bid, rid),
            building_id=bid,
            action="link_footprint",
            actor="ingestion",
            reason="parcel_intersection",
            before=None,
            after={"source_record": rid, "kind": kind},
            run_id=writer.run.id,
        )
        writer.counts["observations"] += 1
    writer.batch.flush()
