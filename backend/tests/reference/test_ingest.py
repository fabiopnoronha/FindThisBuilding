import json

import pytest
import shapely
from app import clues, ranking
from app.db import Building, Session
from app.reference import schema as s
from app.reference.catalog import Filters, browse, stats
from app.reference.discovery import read_rows
from app.reference.geography import Geography, project
from app.reference.imports import import_file
from app.reference.ingest import seed_pilot
from app.reference.integration import refresh
from app.reference.normalize import (
    address_key,
    name_key,
    number_list,
    street,
    street_key,
)
from app.reference.reviews import Change, apply
from shapely.geometry import Point, box, mapping
from sqlalchemy import select


def test_normalization():
    assert street("Al. Jaú") == "Alameda Jaú"
    assert street_key("R. Dr. José Maria Lisboa") == street_key(
        "Rua Doutor Jose Maria Lisboa"
    )
    assert street_key("Av. Prof. João") == street_key("Avenida Professor Joao")
    assert name_key("Condomínio Edifício Águas") == name_key("Águas")
    assert number_list("038 / 26-A e 38") == ["38", "26A"]
    assert address_key("R. da Consolação", "0007B") == address_key(
        "Rua Consolacao", "7-B"
    )
    assert address_key("Rua do Norte", "1", city="Niterói") != address_key(
        "Rua Norte", "1"
    )
    with pytest.raises(ValueError):
        number_list("123 apto 9")


def test_scope_and_buffers(scope):
    assert len(scope.boundaries) == 5
    assert scope.config.buffer_m == 250
    for k, polygon in scope.boundaries.items():
        pt = project(polygon.representative_point(), scope.crs)
        assert any(
            c["zone"] == "inside" and c["id"] == k for c in scope.classify(pt.x, pt.y)
        )
        point = project(
            polygon.buffer(95).difference(polygon).representative_point(), scope.crs
        )
        result = next(c for c in scope.classify(point.x, point.y) if c["id"] == k)
        assert (
            result["zone"] == "buffer"
            and result["uncertain"]
            and result["distance_m"] <= 96
        )
    d = scope.config.model_dump()
    d["boundary"]["kind"] = "administrative"
    with pytest.raises(ValueError):
        Geography.model_validate(d)
    with pytest.raises(ValueError):
        project(Point(400, 500), "EPSG:4326")
    with pytest.raises(ValueError):
        project(Point(0, 0), None)


def test_repeated_addresses_and_towers(load):
    data = dict(
        aliases=["Torre Azul"],
        historical_names=["Edifício das Águas"],
        commercial_names=["Luz"],
        historical_streets=["Rua Velha"],
        condominium_key="cond1",
        condominium_name="Condomínio Castanheiras",
        development_key="phase",
        development_name="Parque das Flores",
        tower_name="Leste",
        addresses=[
            {
                "street": "R. dos Testes",
                "number": "012-A / 14",
                "postal_code": "01411001",
                "kind": "pedestrian",
                "tower": "Leste",
            },
            {"street": "Al. Primavera", "number": "10", "kind": "garage"},
        ],
        cadastral_references=["LOT-a", "LOT-b"],
        advertised_neighborhood="Jardins",
        postal_neighborhood="Bairro postal",
        sizes=[50, 90, 120],
        bedrooms=2,
        parking=0,
        pool=True,
        gym=False,
        year=1984,
    )
    assert load(data)["created"] == 1
    assert load(data)["unchanged"] == 1
    assert load({**data, "tower_name": "Oeste", "external_id": "west"})["created"] == 1
    with Session() as db:
        assert db.query(s.Condominium).count() == 1
        assert db.query(s.Development).count() == 1
        assert db.query(s.CondominiumMember).count() == 2
        assert db.query(s.Cadastral).count() == 4
        assert db.query(s.Address).count() == 6
        assert db.query(s.Entrance).count() == 6
        assert (
            db.query(s.Entrance).filter(s.Entrance.tower_id.is_not(None)).count() == 4
        )
        assert db.query(s.Alias).count() == 8
        assert db.query(s.Address).filter_by(main=True).count() == 2
        assert db.query(s.Review).filter_by(kind="duplicate_candidate").count() == 1
        for b in db.scalars(select(Building)):
            assert b.payload["number"] == "12A"
            assert b.decade == 1980
            assert b.payload["parking"] == 0
            assert b.payload["area_min"] == 50 and b.payload["area_max"] == 120
            assert (
                b.payload["amenities"] == "Piscina"
                and b.payload["absent"] == "Academia"
            )
            assert b.payload.get("official_district") != "Jardins"
            assert (
                b.payload["postal_neighborhood"] != b.payload["advertised_neighborhood"]
            )
            assert b.status != "verified"


def test_resolution_never_by_proximity_alone_and_no_cross_namespace_update(load):
    load({})
    load(
        dict(
            external_id="two",
            name="Torre Verde",
            addresses=[{"street": "Rua Secundária", "number": "400"}],
        )
    )
    load(
        dict(
            external_id="three",
            name="Torre Verde",
            addresses=[{"street": "Rua Paralela", "number": "100"}],
        )
    )
    assert load(dict(developer="Empresa X"), namespace="other")["enriched"] == 1
    assert load(dict(name="Complexo comercial"), namespace="third")["created"] == 1
    with Session() as db:
        assert db.query(Building).count() == 4
        assert db.query(s.Review).filter_by(kind="duplicate_candidate").count() >= 1


def test_manual_lock_keeps_disagreement_visible(load):
    load(dict(architect="Autor A"))
    with Session.begin() as db:
        b = db.scalar(select(Building))
        bid = b.id
        apply(
            db,
            b,
            Change(
                action="verify",
                revision=b.revision,
                reason="Reviewed public building documents",
                fields={
                    "name": "Edifício Éden",
                    "architect": "Autor B",
                    "street": "Al. das Rosas",
                    "number": "7",
                },
            ),
            "qa",
        )
    load(dict(name="Outro nome", year=1975, architect="Autor C"))
    with Session() as db:
        row = db.get(Building, bid)
        assert (
            row.status == "verified"
            and row.payload["reviewed"]
            and row.payload["name"] == "Edifício Éden"
        )
        assert (
            row.payload["street"] == "Alameda das Rosas"
            and row.payload["number"] == "7"
        )
        assert row.payload["architect"] == "Autor B" and row.payload["year"] == 1975
        assert db.query(s.Review).filter_by(kind="conflict_name").count() == 1
        assert db.query(s.Address).filter_by(main=True).count() == 1
        assert (
            db.query(s.Evidence).filter_by(field="name", status="conflicting").count()
            == 1
        )
        assert db.query(s.History).filter_by(action="verify").count() == 1
        assert (
            db.query(s.History).filter_by(action="enrich").one().before["name"]
            == "Edifício Éden"
        )


def test_csv_json_geojson(tmp_path):
    source = tmp_path / "file.csv"
    source.write_text(
        "key;nome;street;number;postal_code;latitude;longitude;owner\n1;Residencial São Luís;Av. das Rosas;223;01000-080;-23.566;-46.661;private\n",
        encoding="utf8",
    )
    options = dict(
        source="feed",
        namespace="example",
        mapping={"external_id": "key", "name": "nome"},
    )
    assert import_file(source, **options)["created"] == 1
    assert import_file(source, **options)["unchanged"] == 1
    path = tmp_path / "input.json"
    path.write_text(
        json.dumps(
            [
                {
                    "external_id": "a",
                    "name": "Outra Torre",
                    "street": "R. do Sol",
                    "number": 21,
                    "suites": 1,
                }
            ]
        )
    )
    assert import_file(path, "developer", "developer")["created"] == 1
    geo = tmp_path / "buildings.geojson"
    attrs = {
        "@id": "way/20",
        "building": "apartments",
        "name": "Residencial São Luís",
        "addr:street": "Avenida das Rosas",
        "addr:housenumber": "223",
        "building:levels": "10",
    }
    geo.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    dict(
                        type="Feature",
                        geometry=mapping(box(-46.6611, -23.5661, -46.6609, -23.5659)),
                        properties=attrs,
                    ),
                    dict(
                        type="Feature",
                        properties={**attrs, "building": "office"},
                        geometry=None,
                    ),
                    dict(
                        type="Feature",
                        properties={**attrs, "@id": "way/21"},
                        geometry=mapping(box(-40, -22, -39, -21)),
                    ),
                ],
            }
        )
    )
    assert import_file(geo, "osm", "extract")["enriched"] == 1
    with Session() as db:
        assert db.query(Building).count() == 2
        row = db.scalar(select(Building).where(Building.name_key == "sao luis"))
        assert row.payload["floors"] == 10
        assert "owner" not in row.payload and "private" not in str(row.payload)
        assert db.query(s.Evidence).filter_by(field="owner").count() == 0
        assert (
            db.query(s.Geometry).filter_by(kind="footprint").one().building_id == row.id
        )
        assert (
            db.query(s.SourceRecord).filter_by(source_id="osm").one().url
            == "https://www.openstreetmap.org/way/20"
        )


@pytest.mark.parametrize(
    "bad",
    [
        {"postal_code": "abc"},
        {"number": "17 apto 2"},
        {"complement": "Apartamento 9"},
        {"longitude": 190, "latitude": -20},
        {"latitude": 4},
        {"country": "AR"},
        {"url": "http://localhost/"},
    ],
)
def test_invalid_batch_rolls_back(tmp_path, bad):
    f = tmp_path / "records.json"
    rec = dict(external_id="a", street="Al. dos Testes", number="30")
    f.write_text(json.dumps([rec, {**rec, "external_id": "b", **bad}]))
    with pytest.raises(ValueError):
        import_file(f, "operator", "test")
    with Session() as db:
        assert db.query(Building).count() == 0
        assert db.query(s.Run).one().status == "failed"


def test_projected_gpkg(tmp_path):
    ogr = pytest.importorskip("pyogrio.raw")
    import numpy as np

    p = tmp_path / "projected.gpkg"
    point = project(Point(-46.661, -23.566), "EPSG:4326", "EPSG:31983")
    poly = box(point.x - 8, point.y - 8, point.x + 8, point.y + 8)
    ogr.write(
        p,
        np.array([poly.wkb], dtype=object),
        [np.array([v]) for v in ("sp1", "Avenida Teste", "302")],
        ["external_id", "street", "number"],
        layer="footprints",
        driver="GPKG",
        geometry_type="Polygon",
        crs="EPSG:31983",
    )
    assert (
        import_file(p, "geosampa-buildings", "city", layer="footprints")["created"] == 1
    )
    with Session() as db:
        b = db.scalar(select(Building))
        assert abs(b.latitude + 23.566) < 1e-6 and b.precision == "building_centroid"
        g = db.scalar(select(s.Geometry))
        assert g.source_crs == "EPSG:31983" and g.kind == "footprint"
        assert shapely.geometry.shape(g.geojson).contains(
            Point(b.longitude, b.latitude)
        )


def test_pilot_dataset_is_complete_for_manifest_and_repeatable():
    import csv
    import io

    from app.reference.exports import street_export

    result = seed_pilot()
    assert seed_pilot()["cached"]
    assert result["created"] > 2000
    with Session() as db:
        info = stats(db)
        data = json.loads(street_export(db, "br-sp-3550308", "json"))
        assert len(data["streets"]) == len(info["streets"])
        observed = sum(
            len(segment.get("municipal", []))
            for road in data["streets"]
            for segment in road["segments"]
        )
        assert observed == sum(1 for _ in read_rows("municipal_streets"))
        assert len(data["ways"]["features"]) == info["street_ways"]
        assert (
            sum(
                1
                for way in data["ways"]["features"]
                if way["properties"]["street_id"] is None
            )
            == info["unnamed_street_ways"]
        )
        features = json.loads(street_export(db, "br-sp-3550308", "geojson"))
        assert (
            features["features"] == data["ways"]["features"] and features["attribution"]
        )
        csv_text = street_export(db, "br-sp-3550308", "csv").decode("utf-8-sig")
        assert len(list(csv.DictReader(io.StringIO(csv_text), delimiter=";"))) == len(
            data["streets"]
        )
        assert (
            info["with_footprint"] > 0 and info["with_footprint"] < info["with_parcel"]
        )
        assert (
            db.query(s.Evidence).filter_by(field="footprint", status="verified").count()
            == 0
        )
        assert (
            info["inside"]["buildings"] + info["buffer_only"]["buildings"]
            == info["buildings"]
        )
        assert len(info["neighborhoods"]) == 5 and all(
            n["buildings"] for n in info["neighborhoods"]
        )
        assert info["manually_verified"] == 0
        assert info["street_ways"] == sum(1 for _ in read_rows("roads"))
        street_keys = {r.key for r in db.scalars(select(s.Street))}
        assert {
            street_key(row["street"]) for row in read_rows("streets")
        } <= street_keys
        assert {
            street_key(r["attributes"]["name"])
            for r in read_rows("roads")
            if r["attributes"].get("name")
        } <= street_keys
        assert info["external_links"] == info["coordinates"]
        assert (
            db.query(s.Image).count() == 0
            and db.query(s.ExternalReference)
            .filter(s.ExternalReference.panorama_id.is_not(None))
            .count()
            == 0
        )
        assert (
            browse(db, Filters(zone="buffer"))["total"]
            == info["buffer_only"]["buildings"]
        )
        for b in db.scalars(select(Building).where(Building.status == "verified")):
            assert (
                b.payload.get("name")
                and b.address_status == "verified"
                and b.payload.get("number")
            )
            assert {"ibge-cnefe", "sp-iptu-2022", "sp-lots-2024"} <= set(
                b.payload["source_ids"]
            )
            assert not any("conflict" in flag for flag in b.payload["quality_flags"])
        assert (
            not db.connection().exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        )
        refresh(db)
        assert all(
            row.get("name") and row.get("number") for row in ranking.INDEX.values()
        )
        assert clues.DISTRICTS["vila nova conceicao"] == "Vila Nova Conceição"
        assert any(
            c["value"] == "Vila Nova Conceição"
            for c in clues.extract("Vila Nova Conceição")
            if c["field"] == "neighborhood"
        )
        assert not {"price", "valuation", "owner", "telephone", "unit_number"} & set(
            db.scalars(select(s.Evidence.field).distinct())
        )


def test_footprints_require_unique_containment(scope):
    from app.reference.footprints import decode, within_parcels

    geom = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
    feature = decode({"id": 1, "known": False, "h": 12, "p": geom})
    assert feature["properties"] == {"way": 1}
    assert not decode({"id": 1, "known": True, "h": 31, "p": geom[:-1]})
    g = shapely.geometry.shape(feature["geometry"])
    assert abs(g.bounds[0] + 46.6559) < 1e-6 and abs(g.bounds[3] + 23.5614) < 1e-6
    parcel = ("b", mapping(g.buffer(0.000025)))
    single = list(within_parcels([feature], [parcel], scope))
    assert len(single) == 1 and not single[0][-1]
    adjacent = ("far", mapping(box(-46.65, -23.55, -46.64, -23.54)))
    assert not list(within_parcels([feature], [adjacent], scope))
    other = decode({"id": 2, "known": True, "h": 31, "p": geom})
    assert other["properties"]["estimated_height_m"] == 31
    assert all(r[-1] for r in within_parcels([feature, other], [parcel], scope))
    assert all(
        r[-1]
        for r in within_parcels([feature], [parcel, ("neighbor", parcel[1])], scope)
    )


def test_legacy_import_does_not_overwrite_managed_rows(buildings, tmp_path):
    from app import library

    bid = buildings[0]
    with Session() as db:
        original = db.get(Building, bid).payload
    record = {k: original[k] for k in ("street", "number", "city", "state", "country")}
    record.update(
        name="Changed", verified_on="2023-01-01", sources=["https://example.org/"]
    )
    with pytest.raises(ValueError, match="Managed"):
        library.import_entry(record, tmp_path)
    with Session() as db:
        assert db.get(Building, bid).payload == original


def test_refresh_keeps_manually_relocated_entrance_and_active_map_memberships(
    load, scope
):
    load({})
    lon, lat = -46.68250, -23.58730
    with Session.begin() as db:
        row = db.scalar(select(Building))
        bid = row.id
        apply(
            db,
            row,
            Change(
                action="correct",
                revision=row.revision,
                reason="Surveyed main door",
                fields=dict(
                    street="Rua dos Jacarandás",
                    number="17",
                    longitude=lon,
                    latitude=lat,
                    precision="entrance",
                ),
            ),
            "qa",
        )
        expected = {m["name"]: m["zone"] for m in scope.classify(lon, lat)}
        assert expected
    load(dict(year=1998, addresses=[dict(street="Rua dos Testes", number="124")]))
    with Session() as db:
        row = db.get(Building, bid)
        assert row.payload["year"] == 1998
        assert (row.latitude, row.longitude, row.precision) == (lat, lon, "entrance")
        assert row.payload["coordinate_source"] == "reviewer"
        assert row.payload["official_district"] == scope.district(lon, lat)
        assert set(row.payload["project_neighborhoods"]) == {
            k for k, v in expected.items() if v == "inside"
        }
        actual = db.scalars(select(s.Membership).where(s.Membership.kind == "project"))
        assert {m.label: m.zone for m in actual} == expected
        active = db.scalars(
            select(s.Address).where(s.Address.status != "superseded")
        ).all()
        assert len(active) == 1 and active[0].number == "17"
        links = db.scalars(
            select(s.ExternalReference).where(
                s.ExternalReference.status != "superseded"
            )
        ).all()
        assert len(links) == 1 and f"{lat:.7f},{lon:.7f}" in links[0].url
        assert db.query(s.Review).filter_by(kind="conflict_number").count() == 1
