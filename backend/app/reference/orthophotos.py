"""GeoSampa 2020, north-up EPSG:31983 at 0.1 m/px. One context crop per parcel."""

import hashlib
import io
import json
import re
import ssl
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

import httpx
import shapely
from PIL import Image
from sqlalchemy import select, update

from ..db import Building, Session
from . import schema as s
from .geography import REFERENCE_DATA, project
from .images import Photo, add_image
from .registry import REGISTRY, Rights, current_grant, digest, register
from .storage import objects

REVISION = "88e53d64cc5e6934a753f14eaf6b28fcc26b1626"
ROOT = (
    f"https://raw.githubusercontent.com/skitsnygg/sao-paulo-pool-estimator/{REVISION}/"
)
SPEC = REGISTRY["geosampa-ortho"]
SOURCE_CRS = "EPSG:31983"
RESOLUTION = 0.1


class Tiles:
    def __init__(self, folder, store):
        self.folder = Path(folder)
        self.store = store
        self.manifest = json.loads((REFERENCE_DATA / "ortho.lock.json").read_text())
        self.paths = list(self.manifest)
        self.bounds = []
        for path, spec in self.manifest.items():
            if not re.fullmatch(
                r"data/annotations/(jardins|vila_olimpia|moema|pinheiros)_seg/images/r\d{4}_c\d{4}\.png",
                path,
            ):
                raise ValueError("Unexpected orthophoto path")
            area = shapely.box(*spec["bounds"])
            if abs(area.area - 102.4**2) > 0.001:
                raise ValueError("Unexpected pixel scale")
            self.bounds.append(area)
        self.tree = shapely.STRtree(self.bounds)

    def fetch(self, offline):
        with httpx.Client(
            verify=ssl.create_default_context(),
            timeout=80,
            follow_redirects=False,
            headers={"User-Agent": "FindThisBuilding/1.0"},
        ) as client:
            for path, spec in self.manifest.items():
                file = self.folder / path
                if not file.is_file():
                    if offline:
                        raise FileNotFoundError(file)
                    time.sleep(1 / SPEC["limits"]["downloads_per_second"])
                    with client.stream("GET", ROOT + path) as resp:
                        resp.raise_for_status()
                        data = bytearray()
                        for chunk in resp.iter_bytes():
                            data.extend(chunk)
                            if len(data) > 5_000_000:
                                raise ValueError("Oversized tile")
                    if hashlib.sha256(data).hexdigest() != spec["sha256"]:
                        raise ValueError("Source checksum mismatch")
                    file.parent.mkdir(parents=True, exist_ok=True)
                    with file.open("xb") as out:
                        out.write(data)
                blob = file.read_bytes()
                if hashlib.sha256(blob).hexdigest() != spec["sha256"]:
                    raise ValueError("Cached tile changed")
                self.store.put("orthophoto", blob)

    @lru_cache(maxsize=16)
    def tile(self, path):
        data = self.store.get("orthophoto/" + self.manifest[path]["sha256"])
        with Image.open(io.BytesIO(data)) as image:
            if image.size != (1024, 1024) or image.format != "PNG":
                raise ValueError("Unexpected raster dimensions")
            return image.convert("RGB")

    def crop(self, geometry, padding=5):
        west, south, east, north = geometry.bounds
        box = shapely.box(
            west - padding, south - padding, east + padding, north + padding
        )
        hits = sorted(self.tree.query(box, predicate="intersects"))
        if not hits or not shapely.union_all([self.bounds[i] for i in hits]).covers(
            box
        ):
            return None
        left, _, _, top = box.bounds
        width = round((east - west + 2 * padding) / RESOLUTION)
        height = round((north - south + 2 * padding) / RESOLUTION)
        if width * height > 15_000_000:
            return None
        raster = Image.new("RGB", (width, height))
        lineage = []
        for index in hits:
            path = self.paths[index]
            spec = self.manifest[path]
            x, _, _, y = spec["bounds"]
            raster.paste(
                self.tile(path),
                (round((x - left) / RESOLUTION), round((top - y) / RESOLUTION)),
            )
            lineage.append({"url": ROOT + path, **spec})
        buf = io.BytesIO()
        raster.save(buf, "PNG", compress_level=3)
        return buf.getvalue(), lineage


def collect(folder, offline=False):
    store = objects()
    tiles = Tiles(folder, store)
    with Session.begin() as db:
        register(db)
        _, grant = current_grant(db, "geosampa-ortho")
        if not grant.store_image or not grant.derivatives:
            raise ValueError("Ortho source disabled")
        run = s.Run(
            status="running",
            kind="orthophoto",
            scope="br-sp-3550308",
            fingerprint=digest(tiles.manifest),
        )
        db.add(run)
        db.flush()
        run_id = run.id
    try:
        tiles.fetch(offline)
        with Session.begin() as db:
            run = db.get(s.Run, run_id)
            counts = Counter(tiles=len(tiles.paths))
            processed = set(
                db.scalars(
                    select(s.Image.building_id).where(
                        s.Image.source_id == "geosampa-ortho"
                    )
                )
            )
            query = (
                select(Building, s.Geometry.geojson)
                .join(s.Geometry)
                .where(
                    s.Geometry.kind == "parcel",
                    Building.status != "merged",
                    Building.country == "BR",
                    Building.municipality == "São Paulo",
                    Building.state == "SP",
                )
                .order_by(Building.id, s.Geometry.id)
            )
            for building, geo in db.execute(query):
                if building.id in processed:
                    counts["existing"] += 1
                    continue
                if (building.payload.get("year") or 0) > 2020:
                    counts["later_construction"] += 1
                    continue
                region = project(shapely.geometry.shape(geo), "EPSG:4326", SOURCE_CRS)
                crop = tiles.crop(region)
                if not crop:
                    counts["no_full_coverage"] += 1
                    continue
                data, lineage = crop
                page = (
                    lineage[0]["url"]
                    .replace("raw.githubusercontent.com", "github.com")
                    .replace("/" + REVISION + "/", "/blob/" + REVISION + "/")
                )
                photo = Photo(
                    source_id="geosampa-ortho",
                    category="aerial_view",
                    captured_on="2020",
                    latitude=building.latitude,
                    longitude=building.longitude,
                    detect_faces=False,
                    page_url=page,
                    original_url=lineage[0]["url"],
                    rights=Rights(
                        credit=SPEC["attribution"],
                        license=SPEC["license"],
                        evidence=SPEC["evidence"],
                        store_image=True,
                        derivatives=True,
                        display=True,
                        commercial=True,
                        machine_learning=True,
                        redistribute=True,
                    ),
                )
                iid, added = add_image(
                    db,
                    building.id,
                    data,
                    photo,
                    run=run,
                    store=store,
                    ortho_tiles=lineage,
                )
                processed.add(building.id)
                counts["images"] += int(added)
                counts[db.get(s.Image, iid).status] += int(added)
            run.counts = dict(counts)
            run.status = "completed"
        return {"run": run_id, **counts}
    except Exception as exc:
        with Session.begin() as db:
            db.execute(
                update(s.Run)
                .where(s.Run.id == run_id)
                .values(status="failed", error=type(exc).__name__)
            )
        raise
    finally:
        tiles.tile.cache_clear()
