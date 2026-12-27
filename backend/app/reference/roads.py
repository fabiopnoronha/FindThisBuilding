"""OpenStreetMap road centerlines, plus separate municipal map context."""

import gzip
import json
import math

import shapely

from . import schema as s
from .geography import geographic_json, project
from .normalize import street_key
from .registry import current_grant, stable

OSM_FIELDS = {
    "id_osm": "osm_id",
    "logradouro": "name",
    "logradouro_alt1": "alternative_name",
    "logradouro_alt2": "alternative_name_2",
    "logradouro_alt3": "alternative_name_3",
    "logradouro_ref": "reference",
    "tipo_via": "highway",
    "faixas": "lanes",
    "limite_velocidade": "maxspeed",
    "limite_velocidade_pesados": "maxspeed_hgv",
    "motocicleta": "motorcycle",
    "mao_unica": "oneway",
    "superficie": "surface",
    "elevado": "bridge",
    "comprimento": "length_m",
}


def layer(path, features, attribution):
    text = json.dumps(
        dict(type="FeatureCollection", features=features, attribution=attribution),
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    with (
        path.open("wb") as f,
        gzip.GzipFile(filename="", fileobj=f, mtime=0, mode="wb") as stream,
    ):
        stream.write(text.encode("utf-8"))


def prepare_roads(folder, target, scope):
    import pyogrio

    from .prepare import export, gpkg
    from .registry import REGISTRY

    gp = folder / "road_osm.gpkg"
    crs = pyogrio.read_info(gp)["crs"]
    if crs != "EPSG:4326":
        raise ValueError("Check source bounds before applying the WGS84 spatial filter")
    frame = project(scope.area.envelope.buffer(4300).envelope, scope.crs)
    clip = project(scope.area, scope.crs)
    shapely.prepare(clip)
    roads = []
    overlay = []
    crs, geometries, fields = gpkg(gp, list(OSM_FIELDS), bbox=frame.bounds)
    for i, g in enumerate(shapely.from_wkb(geometries)):
        if not g.is_valid or not g.intersects(frame):
            continue
        attr = {}
        for k, name in OSM_FIELDS.items():
            value = fields[k][i]
            if value is not None and value != "":
                if name == "length_m":
                    if not math.isfinite(value):
                        continue
                    value = round(float(value), 2)
                attr[name] = value
        if clip.intersects(g):
            roads.append(
                dict(source_crs=crs, attributes=attr, geometry=geographic_json(g))
            )
        clipped = g.intersection(frame)
        if clipped.geom_type not in ("LineString", "MultiLineString"):
            continue
        overlay.append(
            dict(
                type="Feature",
                properties={"name": attr.get("name"), "road": attr.get("highway")},
                geometry=geographic_json(clipped.simplify(0.000008), 6),
            )
        )
    export(
        target / "roads.jsonl.gz",
        sorted(roads, key=lambda r: r["attributes"]["osm_id"]),
    )
    layer(target / "roads.geojson.gz", overlay, REGISTRY["osm-roads"]["attribution"])
    context = []
    for filename, kind in [
        ("parques", "park"),
        ("linhas", "rail"),
        ("estacoes", "station"),
    ]:
        data = json.loads((folder / (filename + ".geojson")).read_bytes())
        # These are RFC 7946 files already converted to longitude/latitude by the distributor.
        source = data.get("crs", {}).get("properties", {}).get("name", "EPSG:4326")
        for f in data["features"]:
            g = shapely.geometry.shape(f["geometry"])
            if not g.is_valid:
                g = shapely.make_valid(g)
            g = project(g, source)
            if not g.intersects(frame):
                continue
            p = f["properties"]
            label = p.get("nome", p.get("linha", ""))
            context.append(
                dict(
                    type="Feature",
                    properties=dict(name=label, kind=kind),
                    geometry=geographic_json(g.intersection(frame)),
                )
            )
    layer(
        target / "context.geojson.gz",
        context,
        REGISTRY["geosampa-context"]["attribution"],
    )
    print("Map features", len(overlay), len(context))


def save_ways(batch, scope, roads, ways):
    source, _ = current_grant(batch.db, "osm-roads")
    for row in ways:
        attrs = row["attributes"]
        code = attrs["osm_id"]
        k = street_key(attrs.get("name") or "")
        street_id = stable(scope.config.id, k) if k and k in roads else None
        batch.add(
            s.StreetWay,
            id=stable("way", scope.config.id, source.version, code),
            source_id=source.id,
            scope=scope.config.id,
            version=source.version,
            source_key=code,
            street_id=street_id,
            geojson=row["geometry"],
            source_crs=row["source_crs"],
            attributes=attrs,
        )
