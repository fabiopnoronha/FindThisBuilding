"""Aggregate only building-scale fields from municipal point and parcel GeoPackages."""

import re
from collections import Counter, defaultdict

import numpy as np
import shapely

from .geography import geographic_json, project
from .normalize import cadastral_form, key, postal_form, title
from .prepare import gpkg

FIELDS = {
    "lot": "sqlc",
    "code": "CODLOG DO IMOVEL",
    "street": "NOME DE LOGRADOURO DO IMOVEL",
    "number": "NUMERO DO IMOVEL",
    "cep": "CEP DO IMOVEL",
    "label": "BAIRRO DO IMOVEL",
    "name": "REFERENCIA DO IMOVEL",
    "floor": "QUANTIDADE DE PAVIMENTOS",
    "year": "ANO DA CONSTRUCAO CORRIGIDO",
    "use": "TIPO DE USO DO IMOVEL",
    "extra": "COMPLEMENTO DO IMOVEL",
    "precise": "espacializado_por_lote",
}
VERTICAL = [
    f"Residencial vertical {grade} (qt)" for grade in ("Baixo", "Médio", "Alto")
]
OFFICE = [f"Comercial vertical {grade} (qt)" for grade in ("Baixo", "Médio", "Alto")]
PREFIX = re.compile(
    r"^(?:COND(?:OM(?:INIO)?)?|ED(?:IF(?:ICIO)?)?|RESID(?:ENCIAL)?)(?:\s+(?:ED(?:IF(?:ICIO)?)?|RESIDENCIAL))?[ .]+",
    re.I,
)
INVALID = re.compile(
    r"\b(?:AP(?:TO|T)?|APARTAMENTO|CJ|CONJ|SALA|LOJA|LOTE|ANTIGO|VAGAS?|VGS?|GAR(?:AGEM)?|Q[DT]|BL(?:OCO)?|TORRE|FUNDOS|SUBSOLO|SS|CASA|FINAL|FRENTE|ANDAR|ELEVADOR|PAV|BOX|TERREO|RUA|AVENIDA|ALAMEDA|BLOCO|AV|R|AL|JD|JARDIM PAULISTA|ITAIM BIBI|SAO PAULO|NRO|ESQ|LADO|DEPOSITO|DORMS?|DUPLEX|COM|SOBRELOJA|PISO|ANT|VIELA|PREDIO|CEP|ANTERIOR|SETOR|BLQ|COBERTURA)\b"
)
EXPLICIT_BLOCK = re.compile(r"\b(?:BL(?:OCO)?|TORRE)\.?\s+([A-Z0-9]{1,3})\b")
STALL = re.compile(r"\b(\d) (?:VG|VAGA)")
RESIDENTIAL = re.compile(
    r"^(Apartamento em condomínio|Flat residencial em condomínio|Prédio de apartamento)",
    re.I,
)
MIXED = re.compile(
    r"^(?:Escritório|Loja|Flat de uso comercial|Prédio de escritório|Hotel|Outras edificações de uso comercial)",
    re.I,
)


def clean_name(value):
    raw = " ".join((value or "").split()).strip(". -")
    name = PREFIX.sub("", raw).strip(". -")
    if not re.fullmatch(r"[A-ZÀ-Ú .'-]{4,64}", name) or INVALID.search(name):
        return None
    if len(key(name)) < 4 or name in {
        "CONDOMINIO",
        "EDIFICIO",
        "RESIDENCIAL",
        "RESID",
        "CERQUEIRA CESAR",
        "JARDIM AMERICA",
        "VILA NOVA CONCEICAO",
        "PINHEIROS",
    }:
        return None
    return title(name), bool(PREFIX.match(raw)), raw


def most(counter):
    return counter.most_common(1)[0][0] if counter else None


def parcels(folder, scope):
    lots = {}
    for district in sorted(scope.districts):
        source = f"{int(district)}_lots.gpkg"
        crs, wkb, cols = gpkg(folder / source, ["sqlc", *VERTICAL, *OFFICE])
        if crs != scope.crs:
            raise ValueError(f"Unexpected CRS {crs} in {source}")
        geoms = shapely.from_wkb(wkb)
        selected = np.nonzero(shapely.intersects(scope.area, geoms))[0]
        for i in selected:
            ref = cols["sqlc"][i]
            g = geoms[i]
            if not g.is_valid:
                g = shapely.make_valid(g)
            if g.is_empty or g.geom_type not in ("Polygon", "MultiPolygon"):
                continue
            lots[ref] = (
                source,
                crs,
                g,
                sum(int(cols[c][i]) for c in VERTICAL),
                sum(int(cols[c][i]) for c in OFFICE),
            )
    return lots


def read_points(folder, scope, lots):
    groups = defaultdict(lambda: defaultdict(Counter))
    mixed = set()
    for district in sorted(scope.districts):
        source = f"{int(district):02}.gpkg"
        crs, wkb, cols = gpkg(folder / source, list(FIELDS.values()))
        if crs != scope.crs:
            raise ValueError(f"Unexpected CRS {crs} in {source}")
        c = {name: cols[column] for name, column in FIELDS.items()}
        geometries = shapely.from_wkb(wkb)
        inside = shapely.intersects(scope.area, geometries)
        for i, ref in enumerate(c["lot"]):
            if ref not in lots and not inside[i]:
                continue
            use = c["use"][i] or ""
            if MIXED.search(use):
                mixed.add(ref)
                continue
            if not RESIDENTIAL.search(use):
                continue
            if "uso misto" in use:
                mixed.add(ref)
            # No individual tax number, unit identifier or monetary fields.
            counters = groups[ref]
            counters["use"][use] += 1
            counters["source"][source] += 1
            num = c["number"][i]
            if (
                c["street"][i]
                and num is not None
                and np.isfinite(num)
                and num > 0
                and int(num) == num
            ):
                digits = re.sub(r"\D", "", c["cep"][i] or "")
                counters["address"][
                    (
                        c["street"][i].strip(),
                        str(int(num)),
                        digits if len(digits) == 8 else None,
                        c["code"][i],
                    )
                ] += 1
            if geometries[i] is not None:
                counters["point"][
                    (geometries[i].x, geometries[i].y, bool(c["precise"][i]))
                ] += 1
            for k in ["floor", "year"]:
                if c[k][i] is not None and np.isfinite(c[k][i]) and c[k][i] > 0:
                    counters[k][int(c[k][i])] += 1
            value = clean_name(c["name"][i])
            if value:
                counters["name"][value] += 1
            label = c["label"][i] or ""
            if PREFIX.match(label) and (alt := clean_name(label)):
                counters["alias"][alt[0]] += 1
            if re.fullmatch(
                r"(JARDIM|JD|CERQUEIRA|C |ITAIM|VILA|VL)[A-Z .]{1,27}", label
            ) and not INVALID.search(
                label.replace("JD ", "JARDIM ")
                .replace("JARDIM PAULISTA", "PAULISTA")
                .replace("ITAIM BIBI", "ITAIM")
            ):
                counters["label"][label] += 1
            extra = c["extra"][i] or ""
            if m := STALL.search(extra):
                counters["parking"][int(m[1])] += 1
            if m := EXPLICIT_BLOCK.search(extra):
                counters["tower"]["Bloco " + m[1]] += 1
    return groups, mixed


def summarize_address(raw, num, code, identifier, count, postal):
    postal_street = postal.get(code, {}).get("street")
    name = postal_form(raw, postal_street)
    return dict(
        raw=raw, number=num, cep=code, street=name, codlog=identifier, count=count
    )


def aggregate(folder, scope, postal):
    lots = parcels(folder, scope)
    groups, mixed = read_points(folder, scope, lots)
    rows = []
    for lot in sorted(set(groups) | {k for k, v in lots.items() if v[3] > 0}):
        counters = groups[lot]
        source, crs, geometry, vertical, offices = lots.get(
            lot, (None, None, None, None, None)
        )
        pt = most(counters["point"])
        if not pt and geometry is None:
            continue
        if geometry is not None:
            center = geometry.centroid
            precision = "parcel_centroid"
            if not geometry.covers(center):
                center = geometry.representative_point()
                precision = "parcel_interior"
        else:
            center = shapely.Point(pt[0], pt[1])
            precision = "municipal_lot_point" if pt[2] else "municipal_approximate"
        wgs = project(center, scope.crs)
        addresses = [
            summarize_address(*address, count, postal)
            for address, count in counters["address"].most_common()
        ]
        names = [
            dict(name=name, explicit=explicit, raw=raw, count=count)
            for (name, explicit, raw), count in counters["name"].most_common()
            if explicit or count >= 3
        ]
        row = dict(
            lot=lot,
            point_source=most(counters["source"]),
            parcel_source=source,
            crs=crs or scope.crs,
            longitude=round(wgs.x, 7),
            latitude=round(wgs.y, 7),
            precision=precision,
            uses=dict(counters["use"]),
            n=sum(counters["use"].values()),
            vertical_2024=vertical,
            building_type="mixed_use" if lot in mixed or offices else "residential",
            addresses=addresses,
            cep=addresses[0]["cep"] if addresses else None,
            names=names,
            aliases=[a for a, c in counters["alias"].most_common() if c >= 2],
            blocks=[b for b, c in counters["tower"].most_common() if c >= 2],
            municipal_label=most(counters["label"]),
            year=most(counters["year"]),
            floors=most(counters["floor"]),
            parking=most(counters["parking"]),
            parcel=geographic_json(project(geometry, scope.crs))
            if geometry is not None
            else None,
        )
        if pt:
            point = project(shapely.Point(pt[0], pt[1]), scope.crs)
            row["point"] = [round(point.x, 7), round(point.y, 7), pt[2]]
        rows.append(row)
    return rows


def municipal_streets(folder, scope, postal):
    """Summarize every observed street, independently from the residential use filter."""
    fields = ("street", "code", "cep", "number", "precise")
    rows = []
    for district in sorted(scope.districts):
        file = f"{int(district):02}.gpkg"
        crs, wkb, columns = gpkg(folder / file, [FIELDS[k] for k in fields])
        if crs != scope.crs:
            raise ValueError(f"Review the source CRS of {file}")
        c = {k: columns[FIELDS[k]] for k in fields}
        geometries = shapely.from_wkb(wkb)
        subset = np.nonzero(shapely.intersects(scope.area, geometries))[0]
        zones = {}
        for code, boundary in scope.boundaries.items():
            zones[scope.polygons[code][0]] = (
                shapely.intersects(boundary, geometries[subset]),
                shapely.intersects(scope.buffers[code], geometries[subset]),
            )
        grouped = defaultdict(lambda: defaultdict(set))
        for j, i in enumerate(subset):
            raw = (c["street"][i] or "").strip()
            if not raw:
                continue
            digits = re.sub(r"\D", "", c["cep"][i] or "")
            cep = digits if len(digits) == 8 else None
            codlog = c["code"][i] or None
            group = grouped[(raw, cep, codlog)]
            for label, (inside, near) in zones.items():
                if inside[j]:
                    group["inside"].add(label)
                elif near[j]:
                    group["buffer"].add(label)
            number = c["number"][i]
            if (
                number is None
                or not np.isfinite(number)
                or number <= 0
                or int(number) != number
            ):
                continue
            number = int(number)
            group["numbers"].add(number)
            if c["precise"][i]:
                group["by_parcel"].add(number)
        for (raw, cep, codlog), group in grouped.items():
            record = dict(
                street=cadastral_form(raw, postal.get(cep, {}).get("street")),
                raw=raw,
                codlog=codlog,
                cep=cep,
                source_file=file,
                source_crs=crs,
                inside=sorted(group["inside"]),
                buffer=sorted(group["buffer"]),
                distinct_numbers=len(group["numbers"]),
                parcel_located_numbers=len(group["by_parcel"]),
            )
            for parity, label in enumerate(("even", "odd")):
                values = [number for number in group["numbers"] if number % 2 == parity]
                if len(values) >= 3:
                    record[label] = [min(values), max(values)]
            rows.append(record)
    return sorted(
        rows,
        key=lambda r: (
            r["street"],
            r["cep"] or "",
            r["raw"],
            r["codlog"] or "",
            r["source_file"],
        ),
    )
