"""Build an identification-only catalog from district GeoSampa and IPTU files."""

import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

source = Path(sys.argv[1])
out = Path(__file__).parent / "data"
db = sqlite3.connect(f"file:{source / '45.gpkg'}?mode=ro", uri=True)
groups = defaultdict(list)
for row in db.execute("""SELECT sqlc,"NOME DE LOGRADOURO DO IMOVEL","NUMERO DO IMOVEL",
"CEP DO IMOVEL","BAIRRO DO IMOVEL","REFERENCIA DO IMOVEL","QUANTIDADE DE PAVIMENTOS",
"ANO DA CONSTRUCAO CORRIGIDO","COMPLEMENTO DO IMOVEL" FROM SIRGAS_IPTU_2022_45_JARDIM_PAULISTA
WHERE "TIPO DE USO DO IMOVEL" NOT LIKE 'Garagem%'"""):
    groups[row[0]].append(row[1:])

words = dict(
    R="Rua",
    AL="Alameda",
    AV="Avenida",
    PC="Praça",
    PDE="Padre",
    PRES="Presidente",
    MIN="Ministro",
    DR="Doutor",
    BRIG="Brigadeiro",
    JAU="Jaú",
    JOAO="João",
    CRISTOVAO="Cristóvão",
    EUGENIO="Eugênio",
    FRANCA="Franca",
    TIETE="Tietê",
    REBOUCAS="Rebouças",
    LUIS="Luís",
    ANTONIO="Antônio",
    DE="de",
    DA="da",
    DOS="dos",
    DO="do",
    SAO="São",
    CESAR="César",
)
districts = {
    "JARDIM PAULISTA": "Jardim Paulista",
    "JD PAULISTA": "Jardim Paulista",
    "C CESAR": "Cerqueira César",
    "CERQUEIRA CESAR": "Cerqueira César",
    "JARDIM AMERICA": "Jardim América",
    "BELA VISTA": "Bela Vista",
    "PINHEIROS": "Pinheiros",
    "JARDIM EUROPA": "Jardim Europa",
}


def mode(items):
    return next(iter(dict(Counter(i for i in items if i).most_common())), None)


def title(s):
    return " ".join(words.get(w, w.title()) for w in s.split())


def clean(s):
    return re.sub(
        r"^(?:ED(?:IF(?:ICIO)?)?|COND(?:OM(?:INIO)?)?)\.?\s+", "", s or ""
    ).strip(" .-")


catalog = []
features = []
for lot in json.loads((source / "45.json").read_text())["lots"]:
    rows = groups[lot["id"]]
    if not rows or not lot["c"]:
        continue
    street, num, cep = [mode(r[i] for r in rows) for i in range(3)]
    if not street or not num or not cep:
        continue
    for ring in lot["g"] or []:
        x = y = 0
        path = []
        for dx, dy in zip(ring[::2], ring[1::2]):
            x += dx
            y += dy
            path.append([x / 1e6, y / 1e6])
        if len(path) > 2:
            features.append(path + [path[0]])
    refs = Counter(r[4] for r in rows if r[4])
    names = [
        clean(s)
        for s, n in refs.most_common()
        if (
            re.match(r"^(ED|COND|RESID)\b|^(EDIF|CONDOM)", s)
            or (n >= 3 and len(s.split()) >= 2)
        )
        and not re.search(
            r"\d|\b(GAR|VG|VGS|VAGA|GARAGEM|APTO|AP|ANTIGO|SALA|FRENTE|VAGAS|ANDAR|BLOCO|SUBSOLO|FUNDOS|AND|QTO|S[ .]SOLO|JD|SAO PAULO)\b",
            s,
        )
        and s not in districts
        and len(clean(s)) >= 4
    ]
    if not names:
        continue
    aliases = {
        clean(r[3])
        for r in rows
        if re.match(r"^ED(IF|\.| )", r[3] or "") and not re.search(r"\d", r[3])
    }
    parking = mode(
        m[1] for r in rows if (m := re.search(r"\b(\d) (?:VG|VAGA)", r[7] or ""))
    )
    catalog.append(
        dict(
            name=title(names[0]),
            aliases=sorted(title(a) for a in aliases if len(a) > 3 and a != names[0]),
            street=title(street),
            number=str(int(num)),
            postal_code=cep,
            neighborhood=mode(districts.get(r[3]) for r in rows),
            city="São Paulo",
            state="SP",
            country="BR",
            longitude=lot["c"][0],
            latitude=lot["c"][1],
            floors=mode(r[5] for r in rows),
            year=mode(r[6] for r in rows),
            parking=int(parking) if parking else None,
        )
    )
poi = json.loads((source / "poi.json").read_text())
places = [
    [name, x / 1e5, y / 1e5] for name, x, y in zip(poi["n"], poi["x"], poi["y"]) if name
]
places.extend(
    ["Metrô " + s[0], s[5], s[6]]
    for s in json.loads((source / "transporte.json").read_text())["st"]
    if s[4] == "existente"
)
for key, items in [("catalog", catalog), ("places", places), ("parcels", features)]:
    (out / f"{key}.json").write_text(
        json.dumps(items, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    print(key, len(items))
