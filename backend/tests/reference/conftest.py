"""Reference tests use isolated SQLite catalogs and only synthetic, in-memory photos."""

import io
import secrets

import app.reference.storage as storage
import numpy as np
import pytest
from app import main
from app.clues import DISTRICTS, STREETS
from app.db import Base, Building, Session
from app.ranking import INDEX
from app.reference.geography import Scope
from app.reference.images import Photo
from app.reference.imports import Filing, candidate
from app.reference.ingest import ingest
from app.reference.registry import digest, register
from app.reference.storage import objects
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, event, select


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + str(tmp_path / "reference.db"))

    @event.listens_for(engine, "connect")
    def fk(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    previous = Session.kw["bind"]
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(storage, "STORE", tmp_path / "media")
    monkeypatch.delenv("REFERENCE_STREET_VIEW_BROWSER_KEY", raising=False)
    monkeypatch.setenv("REFERENCE_COMMERCIAL", "false")
    monkeypatch.setenv("REFERENCE_S3_BUCKET", "")
    monkeypatch.setenv("REFERENCE_ADMIN_TOKEN", secrets.token_urlsafe(36))
    for k in ["REFERENCE_MIN_COSINE", "REFERENCE_MIN_MARGIN", "WIKIMEDIA_CONTACT"]:
        monkeypatch.delenv(k, raising=False)
    memo = [(d, d.copy()) for d in [STREETS, DISTRICTS, INDEX]]
    objects.cache_clear()
    Session.configure(bind=engine)
    Base.metadata.create_all(engine)
    with Session.begin() as db:
        register(db)
    main.rates.clear()
    yield
    main.rates.clear()
    Session.configure(bind=previous)
    for d, values in memo:
        d.clear()
        d.update(values)
    objects.cache_clear()
    engine.dispose()


@pytest.fixture(scope="session")
def scope():
    return Scope()


@pytest.fixture()
def load(scope):
    def run(*items, namespace="test", source="operator"):
        packets = [
            candidate(
                Filing.model_validate(
                    dict(
                        {
                            "name": "Torre de Teste",
                            "external_id": "one",
                            "building_type": "residential",
                            "addresses": [
                                {"street": "Rua dos Testes", "number": "123"}
                            ],
                            "longitude": -46.661,
                            "latitude": -23.566,
                        },
                        **item,
                    )
                ),
                source,
                scope,
                namespace,
            )
            for item in items
        ]
        return ingest(
            iter(packets), scope, "fixture", digest([p.fingerprint for p in packets])
        )

    return run


@pytest.fixture()
def buildings(load):
    load(
        {},
        {
            "external_id": "two",
            "name": "Outra Torre",
            "addresses": [{"street": "Rua dos Testes", "number": "124"}],
        },
    )
    with Session() as db:
        return [
            b.id for b in db.scalars(select(Building).order_by(Building.address_key))
        ]


@pytest.fixture()
def grant():
    return dict(
        license="Synthetic test license",
        credit="Test image",
        evidence="Generated in fixture",
        store_image=True,
        derivatives=True,
        display=True,
        machine_learning=True,
        commercial=False,
        redistribute=False,
    )


@pytest.fixture()
def photo(grant):
    return Photo(rights=grant, category="exterior_facade", detect_faces=False)


@pytest.fixture()
def pixels():
    def generate(seed=123, size=(480, 360), fmt="PNG"):
        rng = np.random.default_rng(seed)
        w, h = size
        original = Image.new("RGB", size, (90, 143, 118))
        draw = ImageDraw.Draw(original)
        for _ in range(160):
            x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
            draw.rectangle(
                (x, y, x + 23, y + 15),
                tuple(int(x) for x in rng.integers(0, 255, size=3)),
            )
        stream = io.BytesIO()
        original.save(stream, fmt)
        return stream.getvalue()

    return generate


@pytest.fixture()
def client(monkeypatch):
    import os

    with TestClient(main.app) as client:
        client.headers["X-Reference-Token"] = os.environ["REFERENCE_ADMIN_TOKEN"]
        yield client
