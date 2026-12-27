import json
import math
import re
import unicodedata

from rapidfuzz import fuzz, process

from .config import DATA

CATALOG = json.loads((DATA / "catalog.json").read_text())
PLACES = json.loads((DATA / "places.json").read_text())
FIELDS = {
    "city": "Cidade",
    "neighborhood": "Bairro",
    "street": "Rua",
    "number": "Número da entrada",
    "postal_code": "CEP",
    "location": "Localização aproximada",
    "school": "Escola",
    "hospital": "Hospital",
    "landmark": "Ponto de referência",
    "intersection": "Cruzamento",
    "metro": "Estação de metrô",
    "developer": "Incorporadora",
    "builder": "Construtora",
    "architect": "Arquiteto",
    "year": "Ano de construção",
    "area": "Área privativa (m²)",
    "bedrooms": "Dormitórios",
    "suites": "Suítes",
    "parking": "Vagas",
    "price": "Preço anunciado",
    "condo": "Condomínio",
    "tax": "IPTU",
    "amenities": "Comodidades",
    "floors": "Andares",
    "notes": "Observações",
    "name": "Nome do edifício",
    "architecture": "Arquitetura",
    "reference": "Referência",
    "agency": "Imobiliária",
    "distance": "Distância (m)",
    "visual": "Correspondência visual",
}
LANDMARKS = {"landmark", "school", "hospital", "metro", "intersection", "location"}


def fold(value):
    s = (
        unicodedata.normalize("NFKD", str(value))
        .encode("ascii", "ignore")
        .decode()
        .lower()
    )
    s = re.sub(
        r"\b(?:construtora\s+)?(?:adolph?o\s+)?lindem?b[eé]rg\b", "lindenberg", s
    )
    s = re.sub(r"\b(?:construtora\s+)?(?:adolph?o\s+)?lindenberg\b", "lindenberg", s)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def expand(s):
    for abbr, word in [
        ("al", "Alameda"),
        ("av", "Avenida"),
        ("r", "Rua"),
        ("jd", "Jardim"),
        ("apto", "Apartamento"),
        ("pde", "Padre"),
        ("dr", "Doutor"),
        ("prof", "Professor"),
        ("vl", "Vila"),
    ]:
        s = re.sub(r"\b" + abbr + r"\.?\s+", word + " ", s, flags=re.I)
    return s


def cep(s):
    digits = re.sub("[. -]", "", s)
    return digits[:5] + "-" + digits[5:] if re.fullmatch(r"\d{8}", digits) else None


def money(text):
    m = re.search(r"([\d.]+(?:,\d+)?)\s*(milh[oõ]es|milh[aã]o|mil|mi|k)?", text, re.I)
    if not m or not m[1].strip(".") or len(m[1]) > 24:
        return text
    n = float(m[1].replace(".", "").replace(",", "."))
    return str(
        round(
            n * (1 if not m[2] else 1000 if m[2].lower() in ["mil", "k"] else 1000000)
        )
    )


def clue(field, value, quote="", source="manual", inferred=False):
    value = str(value).strip()
    if field in ("street", "neighborhood"):
        value = expand(value)
    if field == "postal_code":
        value = cep(value) or value
    if field in ("price", "tax", "condo"):
        value = money(value)
    if field in ("builder", "developer") and fold(value) == "lindenberg":
        value = "Lindenberg"
    return dict(
        field=field,
        value=value[:320],
        quote=(quote or str(value))[:500],
        source=source,
        inferred=inferred,
    )


STREETS = {fold(b["street"]): b["street"] for b in CATALOG}
DISTRICTS = {
    fold(b["neighborhood"]): b["neighborhood"] for b in CATALOG if b["neighborhood"]
}
DISTRICTS.update(
    {
        "jardins": "Jardins",
        "vila mariana": "Vila Mariana",
        "itaim bibi": "Itaim Bibi",
        "moema": "Moema",
        "vila olimpia": "Vila Olímpia",
        "perdizes": "Perdizes",
    }
)
PATTERNS = {
    "postal_code": r"\b(\d{5}-?\d{3})\b",
    "developer": r"\b((?:Adol(?:ph|f)o\s+)?Linde[nm]berg|Cyrela|Even|Tecnisa|Gafisa|Eztec|Tegra|Helbor|JHSF|Trisul|Mitre)\b",
    "builder": r"\bconstrutora\s+([\w-]+(?:\s+[Ll]inde[nm]berg)?)",
    "year": r"(?:constru[ií]d[oa](?: em)?|entregue(?: em)?|construção|ano)\s*:?\s*((?:19|20)\d\d)",
    "area": r"\b(\d{1,4}(?:[,.]\d+)?)\s*m(?:²|2|\^2)\b",
    "suites": r"\b(\d+|uma|duas|três)\s*su[ií]tes?\b",
    "bedrooms": r"\b(\d+|um|dois|três)\s*(?:dorm(?:s|it[oó]rios?)?|quartos?)\b",
    "floors": r"\b(\d+)\s*(?:andares|pavimentos)\b",
    "parking": r"\b(\d+|uma|duas|três)\s*(?:vagas?|garagens?)\b",
    "distance": r"\b(\d+)\s*(?:m|metros)\b",
    "condo": r"\bcond(?:om[ií]nio)?\.?\s*[:=-]?\s*(?:R\$\s*)?([\d.]+(?:,\d+)?(?:\s*mil)?)",
    "tax": r"IPTU\s*[:=-]?\s*(?:R\$\s*)?([\d.]+(?:,\d+)?)",
    "reference": r"(?:refer[eê]ncia|ref|c[oó]digo|c[oó]d)\.?\s*[:#-]?\s*([A-Z0-9-]*\d[A-Z0-9-]*)",
    "name": r"\b(?:edif[ií]cio|condom[ií]nio(?: residencial)?|residencial)\s+([^\n,;|.!:–-]{3,65})",
    "amenities": r"\b(piscina (?:na cobertura|rooftop|no rooftop)|piscina|rooftop|academia|sauna|coworking|sal[aã]o de festas(?: gourmet)?|espaço gourmet|quadra de tênis|jardim privativo|brinquedoteca|playground|churrasqueira)\b",
    "landmark": r"\b((?:Col[eé]gio|Hospital|Parque|Estaç[aã]o|Metr[oô]|Escola|Shopping|Praça|Igreja)\s+[^,.\n;|]{2,55})",
    "architecture": r"\b(fachada [^,;.\n]{3,55}|varandas? (?:curvas?|arredondadas?)|brises?|concreto aparente|tijolos? aparentes?)",
    "location": r"(-?\d{1,2}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,})",
}


def extract(text, source="text"):
    results = []
    for key, pattern in PATTERNS.items():
        for m in list(re.finditer(pattern, text, re.I))[:15]:
            v = m[1].strip()
            if key == "name" and (
                re.match(r"(?:R\$|\d|com\b|de\b)", v, re.I)
                or fold(v) in ("residencial", "comercial")
            ):
                continue
            if key in ("suites", "parking", "bedrooms"):
                v = {"uma": 1, "um": 1, "duas": 2, "dois": 2, "tres": 3}.get(fold(v), v)
            results.append(clue(key, v, m[0], source))
    for m in re.finditer(
        r"R\$\s*([\d.,]+(?:\s*(?:milhões|milhão|mil|mi))?)", text, re.I
    ):
        if not re.search(
            r"(iptu|cond(?:om[ií]nio)?)\s*[.:\-]?\s*$",
            text[max(0, m.start() - 18) : m.start()],
            re.I,
        ):
            results.append(clue("price", m[1], m[0], source))
            break
    for m in re.finditer(
        r"\b(?:R(?:ua)?|Al(?:ameda)?|Av(?:enida)?|Praça|Travessa)\.?\s+([^\n,;|•:–—\d]{2,55})",
        text,
        re.I,
    ):
        raw = m[0].strip(" .-")
        name = fold(expand(raw))
        known = next(
            (
                s
                for s in sorted(STREETS, key=len, reverse=True)
                if name == s or name.startswith(s + " ")
            ),
            None,
        )
        value = STREETS[known] if known else expand(raw)
        results.append(clue("street", value, raw, source))
        number = re.match(
            r"[\s,º°.-]*(?:n[º°o.]?\s*)?(\d{1,6}(?:-?[a-z](?!\w))?)(?!\d|\s*(?:m[²2]|vagas|dorm|su[ií]te))\b",
            text[m.end() :],
            re.I,
        )
        if number and not (known and name != known):
            results.append(clue("number", number[1], number[0].strip(), source))
    for m in re.finditer(
        r"\b(?:(?:Vila|Vl\.?|V\.?)\s+Nova\s+Concei[çc][aã]o|(?:Jd\.?|Jardim|Vila|Bela|Itaim|Cerqueira)\s+\w+)|\b(?:Pinheiros|Moema|Perdizes|Jardins)\b",
        text,
        re.I,
    ):
        district = DISTRICTS.get(fold(expand(m[0])))
        if district:
            results.append(clue("neighborhood", district, m[0], source))
    if re.search(r"\bS[aã]o Paulo\b", text, re.I):
        results.append(clue("city", "São Paulo", source=source))
    return results


def combine(items, corrections):
    seen = set()
    out = []
    manual = []
    for k, v in corrections.items():
        if not v:
            continue
        parts = (
            v.split(";")
            if k in LANDMARKS | {"architecture", "amenities"} and k != "location"
            else [v]
        )
        manual.extend(clue(k, part) for part in parts if part.strip())
    extra = extract(corrections.get("notes") or "", "notes")
    for c in manual + extra + list(items):
        k = c["field"]
        signature = (
            k,
            fold(c["value"]) if k in LANDMARKS | {"amenities", "architecture"} else "",
        )
        if signature in seen or k in corrections and c["source"] != "manual":
            continue
        seen.add(signature)
        out.append(c)
        if len(out) >= 80:
            break
    return out


def distance(lat, lon, y, x):
    rad = math.radians
    a = (
        math.sin(rad(lat - y) / 2) ** 2
        + math.cos(rad(lat)) * math.cos(rad(y)) * math.sin(rad(lon - x) / 2) ** 2
    )
    return 12742000 * math.asin(min(1, math.sqrt(a)))


def point(value):
    if re.fullmatch(PATTERNS["location"], value):
        lat, lon = map(float, value.split(","))
        if abs(lat) <= 90 and abs(lon) <= 180:
            return [lat, lon]
    key = fold(value)
    if len(key) < 5:
        return None
    found = process.extractOne(
        key, PLACE_KEYS, scorer=fuzz.token_sort_ratio, score_cutoff=82
    )
    if found:
        _, x, y = PLACES[found[2]]
        return [y, x]
    return None


PLACE_KEYS = [fold(row[0]) for row in PLACES]
