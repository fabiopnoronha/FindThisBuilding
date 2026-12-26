import pytest
from app import providers, web
from app.clues import cep, clue, combine, distance, extract, fold, point
from app.ranking import assess, identity, merge, rank

RECORD = dict(
    name="Cedros",
    street="Rua Orquídea",
    number="47",
    city="São Paulo",
    state="SP",
    country="BR",
    developer="Cyrela",
    latitude=-23.56,
    longitude=-46.65,
    amenities="academia",
    absent="sem piscina",
    year=2019,
)


def test_urls():
    assert web.urls(
        "Veja https://instagram.com/p/Example?utm_source=x e https://www.instagram.com/p/Example/"
    ) == ["https://www.instagram.com/p/Example/"]
    assert (
        web.normalize("http://m.instagram.com/reel/Example?igsh=abcd")
        == "https://www.instagram.com/reel/Example/"
    )
    assert "Rua Teste" in web.map_text("https://maps.google.com/maps/place/Rua+Teste")
    assert web.platform("https://www.vivareal.com.br/") == "VivaReal"


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "0.0.0.0",
        "127.1",
        "2130706433",
        "127.0.0.1",
        "192.168.0.12",
        "169.254.169.254",
        "[::1]",
        "user@example.org",
        "example.org:5678",
        "0x7f.0.0.1",
    ],
)
def test_blocked_url(host):
    with pytest.raises(ValueError):
        web.normalize("http://" + host)


def test_html():
    content = '<meta property="og:description" content="São Paulo #Centro"><script type="application/ld+json">{"image":["/1.jpg","/2.jpg"]}</script><main>Imóvel 96 m²</main>'
    doc = web.parse_page("https://www.instagram.com/p/test/", content.encode())
    assert (
        len(doc["images"]) == 2
        and doc["hashtags"] == ["#Centro"]
        and "Imóvel" in doc["text"]
    )


def test_brazilian_clues():
    assert cep("01311100") == "01311-100" and not cep("012301")
    assert fold("Construtora Adolpho Lindemberg") == fold("Lindenberg")
    items = extract(
        "Av. Paulista, 1337. Apto 85m2 2 dorms 2 suítes 3 vagas R$ 1,79 mi Condomínio R$ 2.500 IPTU R$ 823"
    )
    values = {c["field"]: c["value"] for c in items}
    assert values == dict(
        street="Avenida Paulista",
        number="1337",
        area="85",
        bedrooms="2",
        suites="2",
        parking="3",
        price="1790000",
        condo="2500",
        tax="823",
    )
    assert not any(c["field"] == "number" for c in extract("R. Bela Cintra, 78m²"))
    revised = combine(
        items, {"street": "Al. Itu", "parking": None, "notes": "academia"}
    )
    assert any(c["value"] == "Alameda Itu" for c in revised)
    assert not any(c["field"] == "parking" for c in revised)
    assert any(c["value"] == "academia" for c in revised)


def test_geo():
    assert point("Colégio Dante Alighieri")
    assert 109 < distance(0, 0, 0.001, 0) < 112
    near = clue("school", "A")
    far = clue("metro", "B")
    result = assess(
        RECORD, [near, far], {"A": [-23.56, -46.65], "B": [-23.569, -46.65]}, 200
    )
    assert len(result["contradictions"]) == 1
    assert not assess(
        RECORD, [near, far], {"A": [-23.56, -46.65], "B": [-23.569, -46.65]}, 1200
    )["contradictions"]


def test_resolution():
    b = providers.candidate(
        "Condomínio Cedros, Rua Orquídea, 47, São Paulo",
        "https://example.org",
        "São Paulo",
    )
    assert identity(b) == identity(RECORD)
    pool = merge([b, {**b, "name": "Cedros II"}])
    assert pool[identity(b)]["aliases"] == ["Cedros II"]
    assert not providers.candidate(
        "Edifício Cedros, Rua Orquídea, 47, Rua ABC, 4",
        "https://example.org",
        "São Paulo",
    )
    assert (
        rank(pool, [clue("name", "Cedros")], [], 500, 1)[0]["verification_status"]
        == "inconclusive"
    )


def test_contradictions_and_coverage():
    clues = [clue("street", "Rua Orquídea"), clue("developer", "Cyrela")]
    original = assess(RECORD, clues, {}, 500)
    assert original["evidence_coverage"] == 40
    assert (
        assess(RECORD, clues + [clue("area", "89")], {}, 500)["confidence_score"]
        == original["confidence_score"]
    )
    wrong = assess(
        RECORD, clues + [clue("year", "1978"), clue("amenities", "piscina")], {}, 500
    )
    assert (
        wrong["confidence_score"] < original["confidence_score"]
        and len(wrong["contradictions"]) == 2
    )
    assert not assess(RECORD, [clue("street", "Rua Wilma")], {}, 500)


def test_structured_outputs():
    raw = [
        {"field": k, "value": v, "quote": q, "inferred": False}
        for k, v, q in [
            ("area", "91", "91m2"),
            ("street", "Foo", "invented"),
            ("tool", "do something", "91m2"),
        ]
    ]
    output = providers.validated(providers.Findings(clues=raw), "91m2", "test")
    assert len(output) == 1 and output[0]["quote"] == "91m2"
    assert providers.validated(providers.Findings(clues=raw), "", "image", True)[0][
        "inferred"
    ]


def test_limits_and_search():
    state = {"warnings": []}
    b = providers.Budget(state, 0.02)
    assert b.reserve("test", 0.02) and not b.reserve("test", 0.001)
    assert providers.providers(b) == (None, [])
    queries = list(
        providers.queries(extract("Cyrela, Rua Oscar Freire, 94 m², 2 vagas"), "", [])
    )
    assert any("Cyrela Rua Oscar Freire" in q for q in queries)
    assert any("condominio" in q for q in queries)
