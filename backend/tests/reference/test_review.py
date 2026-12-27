import json
import time

from app import main
from app.db import Building, Case, Session
from app.reference import schema as s
from app.reference.api import PREFIX as API
from sqlalchemy import select


def detail(client, bid):
    return client.get(f"{API}/buildings/{bid}").raise_for_status().json()


def act(client, bid, action, **kwargs):
    revision = kwargs.pop("revision", None) or detail(client, bid)["revision"]
    return client.post(
        f"{API}/buildings/{bid}/review",
        json=dict(
            revision=revision,
            action=action,
            reason="Reviewed documentary evidence",
            **kwargs,
        ),
    )


def test_secure_by_default_and_cookie(client, monkeypatch):
    token = client.headers.pop("X-Reference-Token")
    assert client.get(API + "/coverage").status_code == 401
    assert client.get(API + "/streets/export").status_code == 401
    assert client.post(API + "/session", json={"token": "wrong"}).status_code == 401
    assert (
        client.post(
            API + "/session",
            json={"token": token},
            headers={"Origin": "https://invalid.test"},
        ).status_code
        == 403
    )
    assert client.post(API + "/session", json={"token": token}).status_code == 200
    assert client.get(API + "/sources").headers["cache-control"] == "no-store"
    assert client.delete(API + "/session").status_code == 200
    assert client.get(API + "/buildings").status_code == 401
    monkeypatch.delenv("REFERENCE_ADMIN_TOKEN")
    assert client.get(API + "/map").status_code == 503


def test_double_auth(client, monkeypatch):
    monkeypatch.setattr(main, "TOKEN", "application")
    assert client.get(API + "/reviews").status_code == 401
    assert (
        client.get(
            API + "/reviews", headers={"Authorization": "Bearer application"}
        ).status_code
        == 200
    )


def test_read_models_and_filters(buildings, client):
    result = client.get(API + "/coverage").raise_for_status().json()
    assert result["buildings"] == result["pending"] == 2
    assert result["with_images"] == 0 and result["with_embeddings"] == 0
    assert result["external_links"] == 2
    assert client.get(API + "/boundaries").json()["type"] == "FeatureCollection"
    assert len(client.get(API + "/layers/roads").json()["features"]) > 1000
    assert client.get(API + "/layers/no").status_code == 404
    assert client.get(API + "/streets/export?format=zip").status_code == 422
    assert client.get(API + "/streets/export?scope=empty").status_code == 409
    assert len(client.get(API + "/map").json()["points"]) == 2
    assert client.get(API + "/buildings?q=torre+de+teste").json()["total"] == 1
    assert client.get(API + "/buildings?street=R.+dos+Testes").json()["total"] == 2
    assert client.get(API + "/buildings?source=operator").json()["total"] == 2
    assert client.get(API + "/buildings?quality=review").json()["total"] == 2
    assert client.get(API + "/buildings?has_images=true").json()["total"] == 0
    assert (
        client.get(API + "/buildings?min_images=1&has_images=false").status_code == 422
    )
    assert client.get(API + "/buildings?decade=1990").json()["total"] == 0
    assert client.get(API + "/buildings?radius_m=10").status_code == 422
    assert (
        client.get(API + "/map?latitude=-23.1&longitude=-46&radius_m=100").json()[
            "points"
        ]
        == []
    )
    assert (
        client.get(
            API + "/buildings?latitude=-23.566&longitude=-46.661&radius_m=1"
        ).json()["total"]
        == 2
    )
    assert (
        client.get(
            API + "/buildings", params={"attributes": json.dumps({"name": "Outra"})}
        ).json()["total"]
        == 1
    )
    assert len(client.get(API + "/buildings?limit=1").json()["items"]) == 1
    d = detail(client, buildings[0])
    assert d["name"] == "Torre de Teste" and not d["exact_address"]
    assert d["links"][0]["status"] == "availability_unknown"
    assert d["links"][0]["url"].startswith("https://www.google.com/maps/")
    assert d["history"][0]["action"] == "discover"
    assert all("case_id" not in item for item in d["reviews"])
    assert client.get(API + "/reviews?kind=check_source").json()["total"] == 2
    assert client.get(API + "/runs").json()[0]["status"] == "completed"


def test_manual_verification_stale_lock_and_correction(buildings, client):
    bid = buildings[0]
    prev = detail(client, bid)
    r = act(
        client,
        bid,
        "verify",
        url="https://example.org/confirmed",
        fields={"name": "Residencial das Águas", "year": 1994, "floors": 12},
    )
    assert r.status_code == 200 and r.json()["status"] == "verified"
    assert (
        client.get("/api/v1/buildings/" + bid).json()["name"] == "Residencial das Águas"
    )
    assert (
        act(
            client, bid, "correct", revision=prev["revision"], fields={"year": 2010}
        ).status_code
        == 409
    )
    assert (
        act(
            client,
            bid,
            "correct",
            fields={"street": "Av. Teste", "number": "491B", "postal_code": "13310045"},
        ).status_code
        == 200
    )
    d = detail(client, bid)
    assert d["street"] == "Avenida Teste" and d["facts"]["postal_code"] == "13310-045"
    assert d["exact_address"].startswith("Avenida Teste, 491B")
    assert d["id"] == bid and d["status"] == "verified"
    assert (
        act(
            client,
            bid,
            "add_entrance",
            entrance=dict(street="Al. do Jardim", number="34", kind="garage"),
        ).status_code
        == 200
    )
    assert (
        act(
            client,
            bid,
            "add_evidence",
            fields={"year": 2004},
            url="https://example.org/source",
        ).status_code
        == 200
    )
    assert (
        act(
            client,
            bid,
            "link",
            url="https://www.mapillary.com/app/?pKey=1",
            source_id="mapillary",
        ).status_code
        == 200
    )
    assert (
        act(
            client, bid, "link", url="https://wrong.org", source_id="street-view"
        ).status_code
        == 422
    )
    assert (
        act(
            client, bid, "link", url="https://127.0.0.1", source_id="operator"
        ).status_code
        == 422
    )
    d = detail(client, bid)
    assert d["facts"]["year"] == 1994 and d["quality"] == "conflict"
    assert len(d["entrances"]) == 1
    assert len([a for a in d["addresses"] if a["main"]]) == 1
    review = next(r for r in d["reviews"] if r["kind"] == "conflict_year")
    assert act(client, bid, "resolve", review_id=review["id"]).status_code == 200
    assert act(client, bid, "resolve", review_id=review["id"]).status_code == 422
    assert detail(client, bid)["quality"] == "review"
    assert any(
        h["action"] == "correct" and h["before"]["facts"]["street"] != "Avenida Teste"
        for h in d["history"]
    )


def test_merge_and_split_are_reversible(buildings, client):
    first, second = buildings
    second_data = detail(client, second)
    assert (
        act(
            client,
            first,
            "merge",
            target_id=second,
            target_revision=second_data["revision"],
        ).status_code
        == 200
    )
    assert client.get(API + "/coverage").json()["buildings"] == 1
    d = detail(client, first)
    assert d["merged"][0]["id"] == second and len(d["addresses"]) == 2
    assert detail(client, second)["id"] == first
    assert client.get("/api/v1/buildings/" + second).json()["id"] == first
    assert (
        act(
            client,
            first,
            "split",
            target_id=second,
            target_revision=d["merged"][0]["revision"],
        ).status_code
        == 200
    )
    assert detail(client, second)["id"] == second
    assert detail(client, second)["facts"] == second_data["facts"]
    assert client.get(API + "/coverage").json()["buildings"] == 2
    assert (
        client.get("/api/v1/buildings/" + second).json()["name"] == second_data["name"]
    )
    assert (
        act(
            client,
            first,
            "merge",
            target_id=first,
            target_revision=detail(client, first)["revision"],
        ).status_code
        == 422
    )


def test_images_require_a_grant_and_review(
    buildings, client, pixels, photo, monkeypatch
):
    monkeypatch.setattr("app.reference.api.update_index", lambda: None)
    bid, other = buildings
    data = pixels()

    def send(blob, metadata):
        return client.post(
            f"{API}/buildings/{bid}/images",
            files={"file": ("photo.jpg", blob)},
            data={"metadata": json.dumps(metadata)},
        )

    fields = photo.model_dump()
    assert send(data, {}).status_code == 422
    assert send(data, {**fields, "source_id": "geosampa-ortho"}).status_code == 422
    assert send(b"bad", fields).status_code == 422
    image = send(data, fields).raise_for_status().json()
    assert image["status"] == "pending"
    assert send(data, fields).json()["created"] is False
    iid = image["id"]
    assert client.get(API + "/images/" + iid).headers["content-type"] == "image/jpeg"
    assert client.get(API + "/images/" + iid + "?size=original").status_code == 422
    assert client.get(API + "/coverage").json()["images"] == 0
    assert (
        act(
            client, bid, "recategorize", image_id=iid, category="building_entrance"
        ).status_code
        == 200
    )
    assert act(client, bid, "approve_image", image_id=iid).status_code == 200
    assert (
        client.get(API + "/coverage").json()["image_categories"]["building_entrance"]
        == 1
    )
    assert (
        client.get(API + "/buildings?category=building_entrance").json()["total"] == 1
    )
    target = detail(client, other)
    assert (
        act(
            client,
            bid,
            "move_image",
            image_id=iid,
            target_id=other,
            target_revision=target["revision"],
        ).status_code
        == 200
    )
    assert detail(client, other)["images"][0]["status"] == "pending"
    assert act(client, other, "reject_image", image_id=iid).status_code == 200
    assert client.get(API + "/images/" + iid).status_code == 404
    assert (
        client.post(API + "/search", files={"files": ("one.png", data)}).json()[
            "status"
        ]
        == "insufficient_evidence"
    )


def test_confirmation_does_not_promote_upload_or_prediction(
    buildings, client, pixels, photo, monkeypatch
):
    bid = buildings[0]
    path = "/api/v1/investigations"
    cid = client.post(path, json={"defer": True}).json()["investigation_id"]
    endpoint = path + "/" + cid
    assert (
        client.post(
            endpoint + "/evidence?defer=true", files={"file": ("img.png", pixels())}
        ).status_code
        == 202
    )
    with Session.begin() as db:
        case = db.get(Case, cid)
        state = case.payload
        candidate = {"building_id": bid, "building_name": "Unverified conjecture"}
        case.payload = {
            **state,
            "candidates": [candidate],
            "media": [dict(key="display", origin=state["_files"][0]["key"])],
        }
    assert (
        client.post(endpoint + "/confirm", json={"building_id": bid}).status_code == 200
    )
    assert (
        client.post(endpoint + "/confirm", json={"building_id": bid}).status_code == 200
    )
    with Session() as db:
        assert db.get(Building, bid).status == "reported"
        assert db.get(Building, bid).payload["name"] == "Torre de Teste"
        assert db.query(s.Image).count() == 0 and db.query(s.Feedback).count() == 1
    body = dict(metadata=photo.model_dump(), media_key="display", consent=False)
    assert client.post(endpoint + "/contribute", json=body).status_code == 422
    allowed = {**body, "consent": True}
    assert client.post(endpoint + "/contribute", json=allowed).status_code == 201
    assert client.post(endpoint + "/contribute", json=allowed).status_code == 409
    assert client.delete(endpoint).status_code == 200
    with Session() as db:
        assert db.query(s.Feedback).one().case_id is None
        assert db.query(s.Image).one().status == "pending"
        assert db.query(s.Embedding).count() == 0


def test_private_local_vector_tiles(client):
    import sqlite3
    from contextlib import closing

    from app.reference.geography import REFERENCE_DATA

    with closing(
        sqlite3.connect(
            (REFERENCE_DATA / "map.mbtiles").as_uri() + "?mode=ro", uri=True
        )
    ) as archive:
        z, x, row = archive.execute(
            "select zoom_level,tile_column,tile_row from tiles where zoom_level=15 limit 1"
        ).fetchone()
    path = f"{API}/tiles/{z}/{x}/{2**z - 1 - row}.pbf"
    result = client.get(path)
    assert (
        result.status_code == 200
        and result.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    )
    assert result.content and result.headers["content-encoding"] == "gzip"
    assert client.get(API + "/tiles/15/0/0.pbf").status_code == 204
    assert client.get(API + "/tiles/99/0/0.pbf").status_code == 404
    client.headers.pop("X-Reference-Token")
    assert client.get(path).status_code == 401


def test_street_view_is_optional_and_never_uses_server_secret(
    client, buildings, monkeypatch
):
    bid = buildings[0]
    path = f"{API}/buildings/{bid}/panorama"
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "server-test-only")
    assert client.get(path).status_code == 503
    assert not detail(client, bid)["street_view_enabled"]
    monkeypatch.setenv("REFERENCE_STREET_VIEW_BROWSER_KEY", "browser-test-only")
    r = client.get(path)
    assert r.json() == dict(
        browser_key="browser-test-only", latitude=-23.566, longitude=-46.661
    )
    assert r.headers["cache-control"] == "no-store"
    assert detail(client, bid)["street_view_enabled"]
    with Session.begin() as db:
        grant = db.scalar(
            select(s.Permission).where(s.Permission.source_id == "street-view")
        )
        grant.revoked_at = time.time()
    assert client.get(path).status_code == 503
    assert not detail(client, bid)["links"]


def test_validate_media_before_index_exists(client, pixels):
    requests = [(b"unrecognized", {}), (pixels(), {"groups": json.dumps([])})]
    for blob, params in requests:
        assert (
            client.post(
                API + "/search", files={"files": ("q.jpg", blob)}, data=params
            ).status_code
            == 422
        )


def test_historical_streets(load, client):
    load(dict(historical_streets=["Al. da Associação"]))
    assert client.get(API + "/buildings?street=Alameda+Associacao").json()["total"] == 1
    assert client.get(API + "/buildings?q=associacao").json()["total"] == 1
