"""Reproducible São Paulo source adapters. Raw unit records never leave the input folder."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import ssl
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import httpx
import shapely
from shapely.geometry import shape

from .geography import REFERENCE_DATA, Scope, geographic_json, project, read_config
from .normalize import postal_form, title

LOCK = json.loads((REFERENCE_DATA / "sources.lock.json").read_text())
CENSUS_DIGEST = "6071947b633a096e093c7a04399ba6b24f8bcfef41b8d034c462cd70dc6fecc3"
DISTRICTS = {
    "BELA VISTA": "Bela Vista",
    "CONSOLACAO": "Consolação",
    "JARDIM PAULISTA": "Jardim Paulista",
    "MOEMA": "Moema",
    "ITAIM BIBI": "Itaim Bibi",
    "MORUMBI": "Morumbi",
    "PINHEIROS": "Pinheiros",
    "VILA MARIANA": "Vila Mariana",
}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(folder, files, offline=False):
    """Only fetch pinned public files from our reviewed manifest. Never follow redirects."""
    folder.mkdir(exist_ok=True, parents=True)
    with httpx.Client(
        verify=ssl.create_default_context(),
        timeout=120,
        headers={"User-Agent": "FindThisBuilding/1.0"},
    ) as client:
        for filename in files:
            spec = LOCK[filename]
            path = folder / filename
            if not path.exists():
                if offline:
                    raise FileNotFoundError(path)
                if not spec["url"].startswith("https://raw.githubusercontent.com/"):
                    raise ValueError("Unapproved bulk source")
                with client.stream("GET", spec["url"]) as resp:
                    resp.raise_for_status()
                    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
                        temp = Path(out.name)
                        try:
                            for chunk in resp.iter_bytes():
                                out.write(chunk)
                                if out.tell() > spec["size"]:
                                    raise ValueError("Unexpected download length")
                            out.close()
                            if checksum(temp) != spec["sha256"]:
                                raise ValueError(
                                    f"Invalid source checksum for {filename}"
                                )
                            os.replace(temp, path)
                        finally:
                            temp.unlink(missing_ok=True)
            if checksum(path) != spec["sha256"]:
                raise ValueError(
                    f"Unrecognized local file {path}. Refusing to overwrite"
                )


def encode(row):
    return json.dumps(
        row, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
    )


def export(path, rows):
    with (
        path.open("wb") as f,
        gzip.GzipFile(filename="", fileobj=f, mtime=0, mode="wb") as out,
    ):
        for row in rows:
            out.write((encode(row) + "\n").encode())
    print(path.name, len(rows), flush=True)


def gpkg(file, fields, **kwargs):
    import pyogrio.raw as ogr

    info, _, geom, cols = ogr.read(file, columns=fields, **kwargs)
    if not info["crs"] or geom is None:
        raise ValueError(f"Missing CRS/geometry in {file}")
    if set(info["fields"]) != set(fields):
        raise ValueError(f"Unexpected schema in {file}")
    return info["crs"], geom, dict(zip(info["fields"], cols))


def write_geo(path, features, attribution):
    path.write_text(
        encode(
            dict(type="FeatureCollection", attribution=attribution, features=features)
        )
        + "\n",
        encoding="utf8",
    )


def feature(code, name, geometry, **extra):
    return dict(
        type="Feature", properties=dict(id=code, name=name, **extra), geometry=geometry
    )


def boundaries(folder, target):
    cfg = read_config(target / "scope.yaml")
    names = {n.name: n.id for n in cfg.neighborhoods}
    data = json.loads((folder / "neighborhoods.geojson").read_text(encoding="utf8"))
    features = []
    for f in data["features"]:
        name = f["properties"]["bairro"]
        if name in names:
            geometry = project(shape(f["geometry"]), "EPSG:4326")
            features.append(feature(names[name], name, geographic_json(geometry)))
    if len(features) != len(names):
        raise ValueError("Incomplete postal layer")
    write_geo(
        target / cfg.boundary.file,
        features,
        "Bairros SP V1 · IBGE CNEFE 2022, Zimmermann 2018 CC BY 4.0, © OpenStreetMap contributors ODbL 1.0",
    )
    crs, geom, cols = gpkg(folder / "districts.gpkg", ["ds_codigo", "ds_nome"])
    features = []
    for i, blob in enumerate(geom):
        code = cols["ds_codigo"][i]
        if cols["ds_nome"][i] not in DISTRICTS:
            continue
        g = shapely.make_valid(shapely.from_wkb(blob))
        # Keep source limits separate from the reconstructed postal polygons.
        features.append(
            feature(
                str(code),
                DISTRICTS[cols["ds_nome"][i]],
                geographic_json(project(g, crs)),
                source_crs=crs,
            )
        )
    write_geo(
        target / cfg.districts.file,
        features,
        "Prefeitura de São Paulo · GeoSampa · CC BY-SA 4.0",
    )
    return Scope(target / "scope.yaml")


def postal_index(path):
    postal = {}
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.reader(f, delimiter=";"):
            if len(row) < 5 or row[2] != "São Paulo":
                continue
            code, _, _, district, location, *extra = row
            name = re.split(r"\s+[-–]\s+|, |\s+\(", location)[0].strip()
            detail = extra[0].strip() if extra else ""
            number = re.search(r",\s*(\d+[A-Za-z]?)\b", location)
            prop = dict(
                cep=code, neighborhood=district, street=name, segment=location.strip()
            )
            if number and re.match(r"^(?:Edifício|Condomínio)\b", detail, re.I):
                prop.update(name=detail, number=number[1])
            postal[code] = prop
    return postal


def census(folder, scope, postal):
    """Stream IBGE CSV. Read no personal establishment names or apartment identifiers."""
    archive = folder / "3550308_SAO_PAULO.zip"
    if not archive.exists():
        with archive.open("xb") as output:
            for part in ["cnefe.00", "cnefe.01"]:
                with (folder / part).open("rb") as input:
                    while blob := input.read(2**20):
                        output.write(blob)
    if checksum(archive) != CENSUS_DIGEST:
        raise ValueError("IBGE archive did not match its public checksum")
    west, south, east, north = scope.extent
    points = defaultdict(list)
    street_groups = defaultdict(list)
    names = defaultdict(Counter)
    blocks = defaultdict(Counter)
    with (
        zipfile.ZipFile(archive) as source,
        source.open("3550308_SAO_PAULO.csv") as raw,
    ):
        reader = csv.reader(io.TextIOWrapper(raw, encoding="utf8"), delimiter=";")
        header = next(reader)
        if (
            header[25:28] != ["LATITUDE", "LONGITUDE", "NV_GEO_COORD"]
            or header[13] != "NUM_ENDERECO"
        ):
            raise ValueError("Unknown CNEFE layout")
        for row in reader:
            if (
                row[27] not in ("1", "2", "3")
                or row[2] != scope.config.municipality_code
            ):
                continue
            try:
                lat = float(row[25])
                lon = float(row[26])
            except ValueError:
                continue
            if not west <= lon <= east or not south <= lat <= north:
                continue
            raw_street = " ".join(w.strip() for w in row[10:13] if w.strip())
            code = row[8].zfill(8)
            if not raw_street:
                continue
            number = row[13].lstrip("0")
            modifier = row[14].strip()
            if modifier and re.fullmatch("[A-Z]", modifier):
                number += modifier
            k = (raw_street, code, number)
            residence = "APARTAMENTO" in row[15:24:2]
            points[k].append((lon, lat, residence))
            for j in (15, 17, 19, 21, 23):
                if (
                    row[j] in ("EDIFICIO", "PREDIO")
                    and re.fullmatch(r"[A-ZÀ-Ú0-9 .'-]{4,64}", row[j + 1])
                    and not row[j + 1].isdigit()
                ):
                    names[k][row[j + 1]] += 1
                if row[j] in ("BLOCO", "TORRE") and re.fullmatch(
                    "[A-Z0-9]{1,4}", row[j + 1]
                ):
                    blocks[k][row[j] + " " + row[j + 1]] += 1
    import statistics

    results = []
    for k, coords in sorted(points.items()):
        raw_street, code, num = k
        lon = statistics.median(x[0] for x in coords)
        lat = statistics.median(x[1] for x in coords)
        # CNEFE coordinates are SIRGAS 2000 geographic, longitude first here.
        g = project(shapely.Point(lon, lat), "EPSG:4674")
        if not scope.area.covers(scope.point(g.x, g.y)):
            continue
        post = postal.get(code, {})
        normalized = postal_form(raw_street, post.get("street"))
        street_groups[(normalized, code)].append([round(g.x, 6), round(g.y, 6)])
        if not num or not re.fullmatch(r"\d{1,6}[A-Z]?", num):
            continue
        count = sum(int(x[2]) for x in coords)
        # Restrict census output to apartment groups. Detached addresses are excluded.
        if not count:
            continue
        results.append(
            dict(
                raw=raw_street,
                street=normalized,
                cep=code,
                number=num,
                apartments=count,
                name=title(names[k].most_common(1)[0][0])
                if names[k] and names[k].most_common(1)[0][1] >= 2
                else None,
                blocks=[b for b, c in sorted(blocks[k].items()) if c >= 2],
                longitude=round(g.x, 7),
                latitude=round(g.y, 7),
            )
        )
    roads = [
        dict(
            street=st,
            cep=code,
            points=sorted({(round(x, 4), round(y, 4)) for x, y in pts}),
        )
        for (st, code), pts in sorted(street_groups.items())
    ]
    return results, roads


def export_postal(target, scope, postal):
    codes = set()
    for file in ["streets", "municipal", "municipal_streets"]:
        path = target / (file + ".jsonl.gz")
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    codes.add(row.get("cep"))
                    codes.update(a.get("cep") for a in row.get("addresses", []))
    labels = {n.name for n in scope.config.neighborhoods}
    export(
        target / "postal.jsonl.gz",
        [
            r
            for c, r in sorted(postal.items())
            if c in codes or r["neighborhood"] in labels
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Dedicated local cache outside the checkout"
    )
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--steps",
        nargs="+",
        choices=[
            "boundaries",
            "census",
            "municipal",
            "roads",
            "footprints",
            "municipal_streets",
        ],
        default=[
            "boundaries",
            "census",
            "municipal",
            "roads",
            "footprints",
            "municipal_streets",
        ],
    )
    args = parser.parse_args()
    folder = args.folder
    target = REFERENCE_DATA
    if "boundaries" in args.steps:
        fetch(folder, ["districts.gpkg", "neighborhoods.geojson"], args.offline)
        boundaries(folder, target)
    scope = Scope()
    if "footprints" in args.steps:
        from .footprints import prepare_footprints

        files = sorted(name for name in LOCK if name.startswith("osm-building-"))
        fetch(folder, files, args.offline)
        prepare_footprints(folder, target, scope, files)
    if "roads" in args.steps:
        from .roads import prepare_roads

        fetch(
            folder,
            ["road_osm.gpkg", "parques.geojson", "linhas.geojson", "estacoes.geojson"],
            args.offline,
        )
        prepare_roads(folder, target, scope)
    if set(args.steps) & {"census", "municipal", "municipal_streets"}:
        fetch(folder, ["cep_sp.csv"], args.offline)
        postal = postal_index(folder / "cep_sp.csv")
        if "census" in args.steps:
            fetch(folder, ["cnefe.00", "cnefe.01"], args.offline)
            records, roads = census(folder, scope, postal)
            export(target / "census.jsonl.gz", records)
            export(target / "streets.jsonl.gz", roads)
        if "municipal" in args.steps:
            from .municipal import aggregate

            fetch(
                folder,
                [n for n in LOCK if n.endswith(".gpkg") and n != "road_osm.gpkg"],
                args.offline,
            )
            export(target / "municipal.jsonl.gz", aggregate(folder, scope, postal))
        if "municipal_streets" in args.steps:
            from .municipal import municipal_streets

            fetch(
                folder,
                [f"{int(d):02}.gpkg" for d in sorted(scope.districts)],
                args.offline,
            )
            export(
                target / "municipal_streets.jsonl.gz",
                municipal_streets(folder, scope, postal),
            )
        export_postal(target, scope, postal)


if __name__ == "__main__":
    main()
