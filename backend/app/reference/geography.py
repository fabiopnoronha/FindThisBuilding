"""Versioned geography. Project membership never substitutes for a postal address."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

import shapely
import yaml
from pydantic import BaseModel, Field, model_validator
from pyproj import CRS, Transformer
from shapely.geometry import Point, mapping, shape

from ..config import DATA

REFERENCE_DATA = DATA / "reference"


class Layer(BaseModel):
    file: str
    source: str
    version: str
    kind: Literal["reconstructed_postal", "administrative", "project", "official"]
    url: str
    license: str


class Neighborhood(BaseModel):
    id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    buffer_m: int | None = Field(None, ge=0, le=50000)


class Resolution(BaseModel):
    address_tolerance_m: float = Field(75, gt=0)
    boundary_tolerance_m: float = Field(5, ge=0)
    name_similarity: float = Field(91, ge=0, le=100)
    min_name_records: int = Field(3, ge=1)
    min_name_share: float = Field(0.8, ge=0.5, le=1)
    footprint_containment: float = Field(0.9, gt=0.5, le=1)
    min_parcel_share: float = Field(0.07, gt=0, le=1)
    min_footprint_overlap: float = Field(0.7, ge=0, le=1)


class Geography(BaseModel):
    id: str
    country: str
    state: str
    municipality: str
    municipality_code: str
    metric_crs: str
    buffer_m: int = Field(250, ge=0, le=50000)
    review_distance_m: int = Field(35, ge=0, le=5000)
    resolution: Resolution = Field(default_factory=Resolution)
    boundary: Layer
    districts: Layer | None = None
    neighborhoods: list[Neighborhood] = Field(min_length=1)

    @model_validator(mode="after")
    def validate(self):
        crs = CRS.from_user_input(self.metric_crs)
        if not crs.is_projected or crs.axis_info[0].unit_name != "metre":
            raise ValueError("metric_crs must be projected in metres")
        if self.boundary.kind == "administrative" or len(
            {n.id for n in self.neighborhoods}
        ) != len(self.neighborhoods):
            raise ValueError(
                "Each neighborhood needs a distinct non-administrative boundary"
            )
        return self


def read_config(path: Path) -> Geography:
    return Geography.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=64)
def transform_for(source, target):
    return Transformer.from_crs(source, target, always_xy=True)


def project(geometry, source, target="EPSG:4326"):
    if not source:
        raise ValueError("Missing coordinate reference system")
    transformed = shapely.transform(
        geometry, transform_for(source, target).transform, interleaved=False
    )
    if transformed.is_empty or not shapely.is_valid(transformed):
        raise ValueError("Invalid geometry after transformation")
    if target == "EPSG:4326":
        west, south, east, north = transformed.bounds
        if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
            raise ValueError("Coordinates outside WGS84 bounds")
    return transformed


def geographic_json(g, decimals=7):
    # Round only after all metric calculations. Preserve small holes when possible.
    result = json.loads(shapely.to_geojson(shapely.set_precision(g, 10**-decimals)))
    if not result.get("coordinates"):
        return mapping(g)
    return result


def read_polygons(path):
    content = json.loads(path.read_text(encoding="utf-8"))
    if content.get("type") != "FeatureCollection":
        raise ValueError(f"Expected GeoJSON FeatureCollection in {path.name}")
    source = content.get("crs", {}).get("properties", {}).get("name", "EPSG:4326")
    result = {}
    for f in content["features"]:
        key = f["properties"]["id"]
        geometry = project(shape(f["geometry"]), source)
        if geometry.geom_type not in ("Polygon", "MultiPolygon") or key in result:
            raise ValueError(f"Duplicate or invalid polygon for {key}")
        result[key] = (f["properties"]["name"], geometry)
    return result


class Scope:
    def __init__(self, path=REFERENCE_DATA / "scope.yaml"):
        path = Path(path)
        self.config = cfg = read_config(path)
        self.crs = cfg.metric_crs
        self.polygons = read_polygons(path.parent / cfg.boundary.file)
        self.districts = (
            read_polygons(path.parent / cfg.districts.file) if cfg.districts else {}
        )
        self.boundaries = {}
        self.buffers = {}
        for n in cfg.neighborhoods:
            name, g = self.polygons[n.id]
            if n.name != name:
                raise ValueError(f"Boundary label differs for {n.id}")
            polygon = project(g, "EPSG:4326", self.crs)
            self.boundaries[n.id] = polygon
            radius = n.buffer_m if n.buffer_m is not None else cfg.buffer_m
            self.buffers[n.id] = polygon.buffer(radius)
            shapely.prepare(polygon)
            shapely.prepare(self.buffers[n.id])
        self.area = shapely.union_all(list(self.buffers.values()))
        shapely.prepare(self.area)
        self.extent = project(self.area, self.crs).bounds
        for _, g in self.districts.values():
            shapely.prepare(g)

    def point(self, lon, lat):
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("Coordinates outside WGS84 bounds")
        return Point(*transform_for("EPSG:4326", self.crs).transform(lon, lat))

    def district(self, lon, lat):
        point = Point(lon, lat)
        matches = [name for name, g in self.districts.values() if g.covers(point)]
        return matches[0] if len(matches) == 1 else None

    def classify(self, lon, lat, parcel=None):
        pt = self.point(lon, lat)
        results = []
        for key, boundary in self.boundaries.items():
            inside = boundary.covers(pt)
            near_parcel = parcel is not None and self.buffers[key].intersects(parcel)
            if not inside and not near_parcel and not self.buffers[key].covers(pt):
                continue
            d = boundary.boundary.distance(pt)
            crosses = parcel is not None and boundary.boundary.intersects(parcel)
            results.append(
                {
                    "id": key,
                    "name": self.polygons[key][0],
                    "zone": "inside" if inside else "buffer",
                    "distance_m": round(d, 2),
                    "uncertain": not inside
                    or d <= self.config.review_distance_m
                    or crosses,
                }
            )
        if sum(x["zone"] == "inside" for x in results) > 1:
            for x in results:
                x["uncertain"] = True
        return sorted(
            results, key=lambda r: (r["zone"] != "inside", r["distance_m"], r["id"])
        )
