"""Candidate resolution, evidence accounting and presentation."""

import uuid
from urllib.parse import quote

from rapidfuzz.fuzz import ratio, token_set_ratio

from .clues import CATALOG, FIELDS, LANDMARKS, distance, fold, point
from .config import WEIGHTS

MUNICIPAL = "https://github.com/cem-usp/dash-iptu/blob/4c38d04a52aea8cf593a002ba4ab1a66da33dc1e/iptu_por_pontos/2022/SIRGAS_IPTU_2022_45_JARDIM_PAULISTA.gpkg"
GEO = "https://github.com/gtvsantos/mapa-imoveis-sp/blob/7d606908aa1dc449659ee9f23244bf9835f3d34c/dist/45.json"
GROUPS = {
    "geography": {
        "street",
        "postal_code",
        "number",
        "city",
        "neighborhood",
        "location",
    },
    "identity": {"name", "developer", "architect", "builder"},
    "architecture": {"architecture", "visual", "floors", "year"},
    "specs": {"area", "parking", "suites", "bedrooms"},
    "amenities": {"amenities"},
    "landmarks": LANDMARKS - {"location"},
    "other": {"reference"},
}
CATEGORY = {key: g for g, fields in GROUPS.items() for key in fields}
ADDR = (
    "street",
    "number",
    "neighborhood",
    "city",
    "state",
    "country",
    "postal_code",
    "latitude",
    "longitude",
)


def identity(b):
    key = "|".join(
        fold(b.get(k) or "") for k in ("country", "state", "city", "street", "number")
    )
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


for b in CATALOG:
    b.update(id=identity(b), sources=[MUNICIPAL, GEO], municipal=True)
INDEX = {b["id"]: b for b in CATALOG}


def merge(extra):
    pool = INDEX.copy()
    for b in extra:
        if not b.get("street") or not b.get("name") or not b.get("number"):
            continue
        key = identity(b)
        old = pool.get(key, {})
        combined = {**b, **{k: v for k, v in old.items() if v is not None}, "id": key}
        combined["sources"] = list(
            dict.fromkeys(old.get("sources", []) + b.get("sources", []))
        )
        combined["aliases"] = list(
            set(old.get("aliases", []) + b.get("aliases", []) + [b["name"]])
            - {combined["name"]}
        )
        pool[key] = combined
    return pool


def concepts(value):
    text = fold(value)
    for phrase, term in (
        ("piscina no rooftop", "piscina na cobertura"),
        ("piscina rooftop", "piscina na cobertura"),
        ("piscina no terraco", "piscina na cobertura"),
        ("fitness", "academia"),
        ("sala de ginastica", "academia"),
        ("sacada", "varanda"),
        ("pastilhas ceramicas", "pastilhas"),
        ("tijolo a vista", "tijolo aparente"),
        ("espaco de trabalho compartilhado", "coworking"),
        ("pavimentos", "andares"),
    ):
        text = text.replace(phrase, term)
    return text


def compare(c, b, anchors, radius):
    k = c["field"]
    query = fold(c["value"])
    actual = b.get(k)
    if k in LANDMARKS:
        loc = anchors.get(c["value"])
        if not loc or b.get("latitude") is None or b.get("longitude") is None:
            return "unknown", None
        meters = round(distance(*loc, b["latitude"], b["longitude"]))
        return (
            "match"
            if meters <= radius
            else "partial"
            if meters <= radius * 1.3
            else "contradiction"
        ), f"{meters} m"
    if k == "visual":
        return (
            "match"
            if b.get("similarity", 0) >= 0.93
            else "partial"
            if b.get("similarity", 0) >= 0.65
            else "unknown"
        ), None
    if k == "neighborhood" and any(
        fold(v) == query
        for v in [
            b.get("advertised_neighborhood"),
            b.get("postal_neighborhood"),
            *b.get("project_neighborhoods", []),
        ]
        if v
    ):
        return ("match" if actual and fold(actual) == query else "partial"), actual
    if (
        k == "number"
        and actual
        and fold(actual).replace(" ", "") == query.replace(" ", "")
    ):
        return "match", actual
    if k in ("developer", "builder", "name"):
        options = [b["name"], *b.get("aliases", [])]
        if not actual and k != "name":
            alias = next(
                (a for a in options if len(query) > 3 and query in fold(a)), None
            )
            if alias:
                return "partial", f"Referência cadastral: {alias}"
        if k == "name" and any(fold(opt) == query for opt in options):
            return "match", b["name"]
    if k in ("architecture", "amenities") and "sem " + query in fold(
        str(actual or "") + " " + b.get("absent", "")
    ):
        return "contradiction", b.get("absent") or actual
    if k == "area" and b.get("area_min") and b.get("area_max"):
        try:
            v = float(c["value"].replace(",", "."))
        except ValueError:
            return "unknown", None
        within = b["area_min"] <= v <= b["area_max"]
        return (
            "match" if within else "contradiction",
            f"{b['area_min']}–{b['area_max']} m²",
        )
    if actual is None or actual == "":
        return "unknown", None
    if k in ("year", "area", "floors", "parking", "bedrooms", "suites"):
        try:
            x = float(c["value"].replace(",", "."))
            y = float(actual)
        except (ValueError, TypeError):
            return "unknown", None
        diff = abs(x - y)
        if diff == 0:
            return "match", actual
        return (
            "partial"
            if diff <= {"year": 3, "area": x * 0.12, "floors": 2}.get(k, 0)
            else "contradiction"
        ), actual
    if k in ("architecture", "amenities"):
        if concepts(query) in concepts(actual):
            return "match", actual
        return (
            "partial" if token_set_ratio(query, fold(actual)) > 85 else "unknown"
        ), actual
    if (
        k == "neighborhood"
        and query == "jardins"
        and fold(actual)
        in ["cerqueira cesar", "jardim paulista", "jardim america", "jardim europa"]
    ):
        return "partial", actual
    if query == fold(actual):
        return "match", actual
    if (
        k not in ("number", "postal_code", "reference")
        and ratio(query, fold(actual)) >= 84
    ):
        return "partial", actual
    return "contradiction", actual


def assess(b, clues, anchors, radius):
    evidence = []
    scores = {}
    positives = set()
    negatives = set()
    exact = set()
    for c in clues:
        k = c["field"]
        group = CATEGORY.get(k)
        if not group:
            continue
        status, value = compare(c, b, anchors, radius)
        if c["inferred"] and status == "match":
            status = "partial"
        evidence.append(
            dict(**c, label=FIELDS[k], status=status, observed=value, category=group)
        )
        if status == "unknown":
            continue
        scores.setdefault(group, []).append(
            {"match": 1, "partial": 0.62, "contradiction": 0}[status]
        )
        if status == "contradiction":
            negatives.add(k)
        else:
            positives.add(k)
        if status == "match":
            exact.add(k)
    if not positives - {
        "city",
        "number",
        "parking",
        "suites",
        "bedrooms",
        "year",
        "floors",
        "area",
        "amenities",
        "architecture",
    }:
        return
    geographic = positives & ({"street", "postal_code", "neighborhood"} | LANDMARKS)
    if not (
        geographic
        or positives & {"visual", "name", "reference", "developer", "builder"}
    ):
        return
    if geographic == {"neighborhood"} and not positives & {
        "name",
        "developer",
        "builder",
        "architect",
        "visual",
        "reference",
        "area",
    }:
        return
    if negatives & {"city"}:
        return
    if "street" in negatives and not positives & {"name", "reference", "visual"}:
        return
    coverage = sum(WEIGHTS[g] for g in scores)
    weighted = sum(WEIGHTS[g] * sum(v) / len(v) for g, v in scores.items())
    score = round(weighted / max(coverage, 1) * (48 + 0.52 * coverage))
    # A matching street number or name on a known street is a stronger anchor than a district.
    direct = bool(
        {"street", "number"} <= exact
        or "name" in exact
        and exact & {"street", "postal_code"}
    )
    strong = (
        direct
        or bool(
            geographic
            and positives
            & {"developer", "name", "builder", "visual", "reference", "architect"}
        )
        or bool(
            "street" in exact
            and len(
                positives
                & {
                    "area",
                    "suites",
                    "parking",
                    "floors",
                    "year",
                    "bedrooms",
                    "amenities",
                }
            )
            >= 3
        )
    )
    if direct:
        score = max(score, 85 if b.get("municipal") else 70)
    if not strong:
        score = min(score, 49)
    if negatives:
        score = max(0, min(55, score - 15 * len(negatives)))
    if not score:
        return
    indexed = INDEX.get(b.get("id"), b)
    trusted_name = any(
        c["field"] == "name" and fold(c["value"]) == fold(indexed["name"])
        for c in clues
    )
    verified = (
        direct
        and not negatives
        and (b.get("municipal") or b.get("reviewed"))
        and "name" in exact
        and trusted_name
        and {"street", "number"} <= exact
    )
    if not verified:
        score = min(score, 79)
    if not strong and not positives & {
        "name",
        "reference",
        "developer",
        "visual",
        "area",
        "landmark",
        "school",
        "metro",
        "location",
        "postal_code",
        "architect",
        "builder",
        "year",
        "floors",
        "parking",
        "amenities",
        "architecture",
        "hospital",
        "intersection",
    }:
        return
    return dict(
        confidence_score=score,
        evidence_coverage=coverage,
        verification_status="verified"
        if verified
        else "probable"
        if score >= 60
        else "inconclusive",
        evidence=evidence,
        contradictions=[e for e in evidence if e["status"] == "contradiction"],
    )


def report(b, metrics):
    addr = {k: b.get(k) for k in ADDR}
    query = quote(
        ", ".join(
            str(addr[k])
            for k in ("street", "number", "neighborhood", "city", "state", "country")
            if addr[k]
        )
    )
    lat, lon = addr["latitude"], addr["longitude"]
    return dict(
        building_id=b["id"],
        building_name=b["name"],
        address=addr,
        sources=b.get("sources", []),
        google_maps_url="https://www.google.com/maps/search/?api=1&query=" + query,
        street_view_url=f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat},{lon}"
        if lat is not None and lon is not None
        else None,
        photo=b.get("photo"),
        image_credit=b.get("image_credit"),
        **metrics,
    )


def rank(pool, clues, rejected, radius, limit):
    anchors = {
        c["value"]: c.get("point") or point(c["value"])
        for c in clues
        if c["field"] in LANDMARKS
    }
    matches = []
    for key, b in pool.items():
        if key in rejected:
            continue
        metrics = assess(b, clues, anchors, radius)
        if metrics:
            matches.append(report(b, metrics))
    matches.sort(
        key=lambda r: (r["confidence_score"], r["evidence_coverage"]), reverse=True
    )
    if (
        len(matches) > 1
        and matches[0]["confidence_score"] - matches[1]["confidence_score"] < 5
    ):
        for m in matches:
            if m["verification_status"] != "verified":
                m.update(
                    confidence_score=min(55, m["confidence_score"]),
                    verification_status="inconclusive",
                )
    return matches[:limit]
