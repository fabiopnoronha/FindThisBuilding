import io
import time

import pytest
from app import main, providers, web
from fastapi.testclient import TestClient
from PIL import Image

P = main.P


@pytest.fixture()
def client():
    main.rates.clear()
    with TestClient(main.app) as client:
        yield client


def wait(client, path):
    for i in range(150):
        s = client.get(path).raise_for_status().json()
        if s["status"] == "completed":
            return s
        assert s["status"] != "failed", s.get("warnings")
        time.sleep(0.05)
    pytest.fail("timeout")


def create(client, **payload):
    r = client.post(P, json=payload)
    assert r.status_code == 202, r.text
    return P + "/" + r.json()["investigation_id"]


def test_lifecycle(client):
    assert client.get("/api/v1/health").json()["buildings"] > 700
    assert P in client.get("/openapi.json").json()["paths"]
    path = create(client, text="Avenida Paulista, 1337")
    first = wait(client, path)
    assert first["result"]["address"]["number"] == "1337"
    assert first["result"]["verification_status"] != "verified"
    assert client.get(path + "/status").json()["status"] == "completed"
    assert len(client.get(path + "/events").json()) >= 8
    assert "_cache" not in first and "text" not in client.get(path + "/export").json()
    assert (
        client.post(
            path + "/clues",
            json={"clues": {"name": first["result"]["building_name"]}, "radius": 900},
        ).status_code
        == 202
    )
    current = wait(client, path)
    assert current["result"]["verification_status"] == "verified"
    selected = {"building_id": current["result"]["building_id"]}
    assert client.get("/api/v1/buildings/" + selected["building_id"]).status_code == 200
    assert (
        client.post(path + "/confirm", json=selected).json()["result"][
            "verification_status"
        ]
        == "user_confirmed"
    )
    assert client.post(path + "/reject", json=selected).status_code == 202
    assert all(
        c["building_id"] != selected["building_id"]
        for c in wait(client, path)["candidates"]
    )
    cookie = client.cookies["ftb"]
    client.cookies.clear()
    assert client.get(path).status_code == 404
    client.cookies.clear()
    client.cookies.set("ftb", cookie)
    assert client.delete(path).status_code == 200
    assert client.get(path).status_code == 404


def test_auth_and_validation(client, monkeypatch):
    assert client.post(P, json={"urls": ["http://127.0.0.1"]}).status_code == 422
    assert (
        client.post(
            P, json={"text": "x"}, headers={"Origin": "https://bad.example"}
        ).status_code
        == 403
    )
    assert client.post(P, json={"clues": {"postal_code": "23"}}).status_code == 422
    monkeypatch.setattr(main, "TOKEN", "testing")
    assert client.get(P).status_code == 401
    assert client.get(P, headers={"Authorization": "Bearer testing"}).status_code == 200
    assert client.post("/api/v1/session", json={"token": "testing"}).status_code == 200
    assert client.get(P).status_code == 200


def test_blocked_site(client, monkeypatch):
    async def blocked(self, url):
        raise ValueError("restricted")

    monkeypatch.setattr(web.Web, "get", blocked)
    s = wait(client, create(client, urls=["https://www.instagram.com/p/noaccess/"]))
    assert not s["result"] and "capturas" in s["warnings"][0]


def test_files(client):
    path = create(client, defer=True)
    for invalid in [b"hello", b"%PDF-foo", b"1234ftypmp42"]:
        assert (
            client.post(
                path + "/evidence", files={"file": ("a.jpg", invalid)}
            ).status_code
            == 422
        )
    photo = io.BytesIO()
    Image.new("RGB", (180, 110), "blue").save(photo, format="PNG")
    for i in range(2):
        assert (
            client.post(
                path + "/evidence?defer=true",
                files={"file": ("a.png", photo.getvalue())},
            ).status_code
            == 202
        )
    client.post(path + "/retry", json={}).raise_for_status()
    s = wait(client, path)
    assert s["usage"]["images"] == 1 and len(s["media"]) == 1
    assert client.get(path + "/media/" + s["media"][0]["key"]).status_code == 200
    assert client.delete(path).status_code == 200
    assert not (main.STORE / s["investigation_id"]).exists()


def test_offline_provider_contract_and_cache(client, monkeypatch):
    class Directory:
        async def search(self, query):
            return [dict(url="https://example.org/cedros", title="Cedros")]

    async def page(self, url):
        return (
            url,
            "text/html",
            "<main>Condomínio Cedros, Rua Orquídea, 47, São Paulo. Cyrela.</main>".encode(),
        )

    monkeypatch.setattr(providers, "providers", lambda budget: (None, [Directory()]))
    monkeypatch.setattr(web.Web, "get", page)
    path = create(client, text="Cyrela, Rua Orquídea")
    s = wait(client, path)
    assert s["result"]["building_name"] == "Cedros"
    assert s["result"]["sources"] == ["https://example.org/cedros"]
    client.post(path + "/retry", json={}).raise_for_status()
    s = wait(client, path)
    assert len(set(x["query"] for x in s["queries"])) == len(s["queries"])
    assert len(s["candidates"]) == 1


def test_reference_photo(client, tmp_path):
    from app import library
    from PIL import ImageDraw

    path = tmp_path / "front.jpg"
    im = Image.new("RGB", (340, 240), "white")
    draw = ImageDraw.Draw(im)
    for x in range(10, 320, 45):
        for y in range(10, 190, 38):
            draw.rectangle((x, y, x + 25, y + 24), fill="navy")
    im.save(path)
    meta = dict(
        name="Test Research Tower",
        street="Rua das Flores",
        number="112",
        city="São Paulo",
        state="SP",
        country="BR",
        sources=["https://example.com/catalog"],
        photos=["front.jpg"],
        verified_on="2026-01-05",
        image_credit="Test pattern",
    )
    with pytest.raises(ValueError):
        library.import_entry(meta, tmp_path)
    key = library.import_entry({**meta, "redistribution_allowed": True}, tmp_path)
    library.index_photos()
    route = create(client, defer=True)
    client.post(
        route + "/evidence", files={"file": ("front.jpg", path.read_bytes())}
    ).raise_for_status()
    data = wait(client, route)
    assert (
        data["result"]["building_id"] == key
        and data["result"]["verification_status"] == "inconclusive"
    )
    assert client.get(data["result"]["photo"]).headers["content-type"] == "image/jpeg"
    assert client.get("/api/v1/buildings/" + key + "/photo/3").status_code == 404
