"""Address equivalence for searching. Never change the historic UUID key function."""

import re
import unicodedata

from rapidfuzz.fuzz import ratio


def key(value):
    value = (
        unicodedata.normalize("NFKD", str(value or ""))
        .encode("ascii", "ignore")
        .decode()
    )
    return " ".join(re.sub("[^a-z0-9]+", " ", value.lower()).split())


ABBREVIATIONS = {
    "alm": "Almirante",
    "br": "Barão",
    "comen": "Comendador",
    "con": "Cônego",
    "tte": "Tenente",
    "desem": "Desembargador",
    "jr": "Júnior",
    "r": "Rua",
    "rua": "Rua",
    "av": "Avenida",
    "avda": "Avenida",
    "avenida": "Avenida",
    "al": "Alameda",
    "alam": "Alameda",
    "alameda": "Alameda",
    "tva": "Travessa",
    "trav": "Travessa",
    "tv": "Travessa",
    "travessa": "Travessa",
    "pca": "Praça",
    "pc": "Praça",
    "praca": "Praça",
    "vd": "Viaduto",
    "vdo": "Viaduto",
    "lg": "Largo",
    "estr": "Estrada",
    "rod": "Rodovia",
    "dr": "Doutor",
    "dra": "Doutora",
    "prof": "Professor",
    "profa": "Professora",
    "pres": "Presidente",
    "pde": "Padre",
    "pe": "Padre",
    "brig": "Brigadeiro",
    "dep": "Deputado",
    "maest": "Maestro",
    "min": "Ministro",
    "cel": "Coronel",
    "gen": "General",
    "gal": "General",
    "eng": "Engenheiro",
    "engº": "Engenheiro",
    "sdo": "Senador",
    "sen": "Senador",
    "cons": "Conselheiro",
    "cap": "Capitão",
    "des": "Desembargador",
    "ver": "Vereador",
    "bto": "Bento",
    "rvdo": "Reverendo",
    "sta": "Santa",
    "sto": "Santo",
    "jard": "Jardim",
    "jd": "Jardim",
    "vsc": "Visconde",
    "visc": "Visconde",
    "cde": "Conde",
    "cbg": "Cônego",
    "marq": "Marquês",
    "mq": "Marquês",
    "mal": "Marechal",
}
LOWER = {"de", "da", "do", "das", "dos", "e", "di", "du", "d", "del"}
TYPES = {
    "rua",
    "avenida",
    "alameda",
    "travessa",
    "largo",
    "praca",
    "viela",
    "estrada",
    "viaduto",
    "rodovia",
    "passagem",
    "parque",
    "acesso",
    "vila",
    "ponte",
    "via",
    "praca",
    "túnel",
}


def title(value):
    value = " ".join(value.strip().split())
    if not value.isupper():
        return value
    return " ".join(
        word.lower()
        if word.lower() in LOWER
        else word
        if word
        in {
            "II",
            "III",
            "IV",
            "VI",
            "VII",
            "VIII",
            "IX",
            "XI",
            "XII",
            "XXIII",
            "XV",
            "XIII",
        }
        else word.title()
        for word in value.split()
    )


def street(value):
    words = re.sub(r"(?<=\w)\.(?=\w)", ". ", value.strip()).split()
    if not words:
        return ""
    result = []
    for i, word in enumerate(words):
        token = key(word)
        if (
            (i < 3 or token == "jr")
            and token in ABBREVIATIONS
            and not (i > 0 and token in {"r", "av", "al", "tv", "pc"})
        ):
            result.append(ABBREVIATIONS[token])
        else:
            result.append(
                title(word.rstrip(".,;")) if word.isupper() else word.rstrip(".,;")
            )
    return " ".join(result).strip()


def street_key(value):
    return " ".join(w for w in key(street(value)).split() if w not in LOWER)


def name_key(value):
    return re.sub(
        r"^(?:(?:ed|edif|edificio|cond|condominio|residencial|res|condominial)\s+)+",
        "",
        key(value),
    )


def number_parts(number):
    match = re.fullmatch(
        r"0*(\d{1,7})(?:\s*[- ]?\s*([A-Za-z]{1,3}))?", str(number).strip()
    )
    if not match or int(match[1]) == 0:
        raise ValueError("Expected a public entrance number")
    return str(int(match[1])), (match[2] or "").upper()


def number_list(value):
    """Explicit multiple numbers, never expand an ambiguous range."""
    values = []
    for part in re.split(r"(?:[/,;]|\be\b)", str(value), flags=re.I):
        num, suffix = number_parts(part)
        values.append(num + suffix)
    return list(dict.fromkeys(values))


def address_key(street_name, number, country="BR", state="SP", city="São Paulo"):
    return "|".join(
        [
            key(country),
            key(state),
            key(city),
            street_key(street_name),
            "".join(number_parts(number)),
        ]
    )


def match_streets(a, b):
    return ratio(street_key(a), street_key(b))


def street_parts(value):
    first, _, tail = street(value).partition(" ")
    return (first, tail) if key(first) in TYPES and tail else (None, street(value))


def postal_form(raw, postal_street):
    """Prefer accented postal spelling only with a matching street and CEP."""
    if not postal_street:
        return street(raw)

    def equivalent(s):
        words = street_key(s).split()
        if len(words) > 2 and words[1] in {"doutor", "doutora", "dona"}:
            words.pop(1)
        return " ".join(words).replace("manoel", "manuel")

    if equivalent(raw) == equivalent(postal_street):
        return postal_street
    return street(raw)


def cadastral_form(raw, postal_street):
    """Expand titles and initials against a co-located postal segment only."""
    original = postal_form(raw, postal_street)
    if not postal_street or original == postal_street:
        return original
    observed = street_key(original).split()
    expected = street_key(postal_street).split()
    if (
        len(observed) < 3
        or len(observed) != len(expected)
        or observed[0] != expected[0]
    ):
        return original
    titles = {
        "lib": "libertador",
        "comte": "comandante",
        "maj": "major",
        "mme": "madame",
        "mons": "monsenhor",
        "almte": "almirante",
        "vd": "viaduto",
    }
    mismatch = [(x, y) for x, y in zip(observed, expected) if x != y]
    if len(mismatch) != 1:
        return original
    a, b = mismatch[0]
    if (
        titles.get(a) == b
        or (len(a) == 1 and b.startswith(a))
        or len(a) >= 6
        and a.startswith(b[:3])
        and ratio(a, b) >= 92
    ):
        return postal_street
    return original
