import hashlib
import io
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
from app.db import Building, Session
from app.reference import schema as s
from app.reference.catalog import Filters, stats
from app.reference.commons import Commons
from app.reference.images import PERSPECTIVES, Photo, add_image, prepare
from app.reference.maintenance import purge, revoke
from app.reference.registry import Access, Rights, digest
from app.reference.retrieval import search
from app.reference.reviews import Change, apply
from app.reference.storage import ObjectStore, objects
from app.reference.vision import (
    active_model,
    exact_cosine,
    normalized,
    reindex,
)
from PIL import Image
from sqlalchemy import select


def encode(im, fmt="JPEG"):
    data = io.BytesIO()
    im.save(data, fmt, quality=78)
    return data.getvalue()


class SmallEncoder:
    """Deterministic vectors for testing index transactions, not an identification model."""

    def __init__(self, name="test", fail=False):
        self.metadata = {
            "name": name,
            "dimensions": 3,
            "preprocessing": "unit-v1",
            "model_version": "1",
            "weights": "fixture",
        }
        self.id = digest(self.metadata)
        self.name = name
        self.dim = 3
        self.fail = fail

    def encode(self, blobs):
        if self.fail:
            raise RuntimeError("encoder failure")
        return np.asarray(
            [[float(v) for v in hashlib.sha256(data).digest()[:3]] for data in blobs]
        )


def add_approved(db, bid, photo, data):
    iid, _ = add_image(db, bid, data, photo)
    b = db.get(Building, bid)
    apply(
        db,
        b,
        Change(
            action="verify",
            revision=b.revision,
            reason="Verified with independent documentation",
        ),
        "qa",
    )
    apply(
        db,
        b,
        Change(
            action="approve_image",
            image_id=iid,
            revision=b.revision,
            reason="Photographer and license confirmed",
        ),
        "qa",
    )
    return iid


def vector(db, iid):
    asset = db.get(s.Image, iid).asset_id
    raw = db.scalar(
        select(s.Embedding.vector).where(
            s.Embedding.asset_id == asset, s.Embedding.model_id == active_model(db).id
        )
    )
    return np.frombuffer(raw, dtype="<f4")


def test_category_semantics():
    assert len(PERSPECTIVES) == 25
    assert PERSPECTIVES["architectural_render"] == "render"
    assert (
        len(
            {
                PERSPECTIVES[c]
                for c in (
                    "exterior_facade",
                    "lobby",
                    "aerial_view",
                    "view_from_apartment",
                    "surrounding_landmark",
                    "floor_plan",
                    "architectural_render",
                )
            }
        )
        == 7
    )


def test_object_security(tmp_path):
    store = ObjectStore(root=tmp_path)
    path = store.put("original", b"original")
    assert store.get(path) == b"original"
    assert store.put("original", b"original") == path
    store.path(path).write_bytes(b"different")
    with pytest.raises(ValueError):
        store.get(path)
    with pytest.raises(ValueError):
        store.get("../../secret")
    with pytest.raises(ValueError):
        store.put("private/other", b"")


def test_exif_quality_masks_and_private_original(photo, pixels):
    source = Image.open(io.BytesIO(pixels()))
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "EXIF removal check"
    raw = io.BytesIO()
    source.save(raw, "JPEG", exif=exif)
    fields = photo.model_dump()
    fields["masks"] = [dict(left=0, top=0, right=0.5, bottom=0.5)]
    result, model, thumb, attrs = prepare(raw.getvalue(), Photo.model_validate(fields))
    assert (result["width"], result["height"]) == (360, 480)
    assert "check_mask" in result["quality"]["flags"]
    for blob in (model, thumb):
        im = Image.open(io.BytesIO(blob))
        assert not im.getexif()
        assert abs(im.getpixel((25, 25))[0] - 39) <= 4
        assert im.width / im.height == pytest.approx(0.75, abs=0.01)
    assert len(result["phash"]) == 16
    for v, label in [(0, "dark"), (255, "bright")]:
        dark = encode(Image.new("RGB", (120, 80), (v, v, v)))
        meta, *_ = prepare(dark, photo)
        assert {label, "blur", "low_resolution"} <= set(meta["quality"]["flags"])
    with pytest.raises(ValueError):
        prepare(b"invalid", photo)


@pytest.mark.parametrize(
    "unapproved",
    [
        {"source_id": "street-view"},
        {"source_id": "mapillary"},
        {"source_id": "osm"},
        {"source_id": "geosampa-ortho"},
        {"source_id": "unregistered"},
        {"original_url": "https://maps.googleapis.com/maps/api/streetview"},
        {"page_url": "https://www.google.com/maps/@?api=1&map_action=pano"},
        {"page_url": "https://images.mapillary.com/a.jpg"},
    ],
)
def test_restricted_imagery_never_decoded(buildings, grant, unapproved, monkeypatch):
    monkeypatch.setattr(
        "app.reference.images.prepare",
        lambda *_: pytest.fail("Unauthorized image decoded"),
    )
    with Session.begin() as db, pytest.raises(ValueError):
        add_image(
            db,
            buildings[0],
            b"never",
            Photo(rights=grant, category="exterior_facade", **unapproved),
        )
    with Session() as db:
        assert not db.scalar(select(s.ImageAsset))


def test_dedup_and_multiple_independent_source_records(buildings, photo, pixels):
    bid = buildings[0]
    original = pixels()
    source = Image.open(io.BytesIO(original))
    with Session.begin() as db:
        iid, created = add_image(db, bid, original, photo)
        assert created and add_image(db, bid, original, photo) == (iid, False)
        add_image(
            db,
            bid,
            original,
            photo.model_copy(
                update={
                    "source_id": "feed",
                    "page_url": "https://example.org/authorized",
                }
            ),
        )
        add_image(db, bid, encode(source.resize((320, 240))), photo)
        add_image(db, bid, encode(source.crop((40, 25, 430, 330))), photo)
        assert db.query(s.ImageAsset).count() == 3
        assert db.query(s.Image).count() == 4
        assert db.query(s.ImageFamily).count() == 1
        assert db.query(s.SourceRecord).filter_by(source_id="feed").count() == 1
        assert all(r.status == "pending" for r in db.scalars(select(s.Image)))
        assert (
            objects().get(db.get(s.ImageAsset, db.get(s.Image, iid).asset_id).original)
            == original
        )
    with pytest.raises(ValueError):
        reindex(model=SmallEncoder())


def test_expired_permissions_and_revocation(
    buildings, photo, pixels, grant, monkeypatch
):
    with Session.begin() as db:
        expired = Photo(rights={**grant, "expires_at": time.time() - 1})
        with pytest.raises(ValueError):
            add_image(db, buildings[0], b"empty", expired)
        with pytest.raises(ValueError):
            Rights(**{**grant, "machine_learning": "yes"})
        with pytest.raises(ValueError):
            add_image(
                db, buildings[0], b"", Photo(rights={**grant, "derivatives": False})
            )
        first = add_approved(db, buildings[0], photo, pixels())
        second = add_approved(
            db, buildings[1], photo.model_copy(update={"source_id": "feed"}), pixels()
        )
        assert db.query(s.ImageAsset).count() == 1
    reindex(model=SmallEncoder())
    revoke("operator")
    with Session() as db:
        assert not Access(db).permits(db.get(s.Image, first), "display")
        assert Access(db).permits(db.get(s.Image, second), "display")
        assert stats(db)["with_images"] == 1
        monkeypatch.setenv("REFERENCE_COMMERCIAL", "yes")
        assert stats(db)["with_images"] == 0
    monkeypatch.setenv("REFERENCE_COMMERCIAL", "false")
    assert purge()["withdrawn"] == 1
    assert purge(True)["objects"] == 0
    revoke("feed")
    assert purge(True)["objects"] == 3
    with Session() as db:
        assert db.query(s.ImageAsset).count() == db.query(s.Embedding).count() == 0


def test_no_ml_grant(buildings, pixels, grant):
    with Session.begin() as db:
        image = Photo(rights={**grant, "machine_learning": False}, category="balcony")
        add_approved(db, buildings[0], image, pixels())
    with pytest.raises(ValueError):
        reindex(model=SmallEncoder())


def test_cosine_and_safe_publication(buildings, photo, pixels):
    assert np.allclose(
        exact_cosine([[2, 0]], [[1, 0], [0, -1], [-1, 0]], 2), [[1, 0, -1]]
    )
    for invalid in ([[0, 0]], [[1, 0, 0]], [[float("nan"), 1]]):
        with pytest.raises(ValueError):
            normalized(invalid, 2)
    with Session.begin() as db:
        iid = add_approved(db, buildings[0], photo, pixels())
    encoder = SmallEncoder()
    result = reindex(model=encoder)
    assert result["encoded"] == 1
    assert reindex(model=encoder)["encoded"] == 0
    with pytest.raises(RuntimeError):
        reindex(model=SmallEncoder("failure", fail=True))
    with Session() as db:
        assert active_model(db).id == encoder.id
        a = vector(db, iid)
        assert np.linalg.norm(a) == pytest.approx(1.0)
        with pytest.raises(ValueError):
            search(db, [], query_vectors=[a], model_id="incompatible")
        r = search(db, [], query_vectors=[a], model_id=encoder.id)
        assert r["status"] == "candidate" and r["metric"] == "cosine"
        assert r["candidates"][0]["visual_similarity"] == pytest.approx(1)
        assert "probability" not in r["candidates"][0]
        assert (
            search(
                db,
                [],
                Filters(radius_m=30, latitude=-23, longitude=-46),
                query_vectors=[a],
                model_id=encoder.id,
            )["candidates"]
            == []
        )
        assert (
            search(
                db,
                [],
                Filters(category="garden"),
                query_vectors=[a],
                model_id=encoder.id,
            )["candidates"]
            == []
        )
        assert (
            search(db, [], query_vectors=[-a], model_id=encoder.id)["reason"]
            == "weak_similarity"
        )
    replacement = SmallEncoder("new")
    reindex(model=replacement)
    with Session() as db:
        assert db.query(s.ModelIndex).filter_by(active=True).one().id == replacement.id
        assert db.query(s.Embedding).count() == 2
        with pytest.raises(ValueError):
            search(db, [], query_vectors=[a], model_id=encoder.id)


def test_context_tie_and_video_frames(buildings, photo, pixels):
    model = SmallEncoder()
    with Session.begin() as db:
        same = photo.model_copy(update={"media_group": "movie"})
        ids = [add_approved(db, buildings[0], same, pixels(k)) for k in (1, 2)]
        add_approved(db, buildings[1], photo, pixels(1))
        context = add_approved(
            db,
            buildings[0],
            photo.model_copy(update={"category": "view_from_apartment"}),
            pixels(23),
        )
    reindex(model=model)
    with Session() as db:
        a, b = [vector(db, k) for k in ids]
        r = search(db, [], query_vectors=[a], model_id=model.id)
        assert r["status"] == "insufficient_evidence" and r["reason"] == "ambiguous"
        r = search(db, [], query_vectors=[a, b], model_id=model.id)
        assert len(r["candidates"]) == 2
        assert all(len(item["support"]) == 1 for item in r["candidates"])
        r = search(
            db,
            [],
            Filters(category="view_from_apartment"),
            query_vectors=[vector(db, context)],
            model_id=model.id,
        )
        assert r["status"] == "insufficient_evidence" and r["reason"] == "context_only"


def test_commons_leads_remain_external(buildings):
    seen = []

    def mock(request):
        seen.append(request)
        assert request.url.host == "commons.wikimedia.org"
        return httpx.Response(
            200,
            json={
                "query": {
                    "pages": [
                        dict(
                            pageid=91,
                            title="File:Photograph.jpg",
                            imageinfo=[
                                {
                                    "url": "https://upload.wikimedia.org/wikipedia/commons/0/00/Photo.png",
                                    "descriptionurl": "https://commons.wikimedia.org/wiki/File:Photo.png",
                                    "extmetadata": {
                                        "LicenseShortName": {"value": "CC BY 4.0"},
                                        "Artist": {"value": "<b>Institution</b>"},
                                    },
                                }
                            ],
                        )
                    ]
                }
            },
        )

    with pytest.raises(ValueError):
        Commons()
    client = Commons("test@example.org", transport=httpx.MockTransport(mock))
    leads = client.discover(buildings[0])
    assert len(seen) == 1 and seen[0].url.params["ggsnamespace"] == "6"
    assert leads[0]["credit"] == "Institution"
    with Session() as db:
        assert (
            db.query(s.Image).count() == 0
            and db.query(s.ExternalReference).filter_by(source_id="commons").count()
            == 1
        )


def test_real_pretrained_encoder_if_installed(buildings, pixels, photo):
    torch = pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    if not (
        Path(torch.hub.get_dir()) / "checkpoints" / "resnet50-11ad3fa6.pth"
    ).is_file():
        pytest.skip("Run reindex --download-weights before the real encoder check")
    from app.reference.vision import encoder

    model = encoder("resnet50")
    assert model.dim == 2048 and isinstance(model.net.fc, torch.nn.Identity)
    assert not model.net.training and not any(
        p.requires_grad for p in model.net.parameters()
    )
    original = pixels()
    with Session.begin() as db:
        iid = add_approved(db, buildings[0], photo, original)
    reindex(model=model)
    with Session() as db:
        v = vector(db, iid)
        assert v.shape == (2048,) and np.linalg.norm(v) == pytest.approx(1)
        result = search(db, [original, original])
        assert result["independent_queries"] == 1
        assert (
            result["status"] == "candidate"
            and result["candidates"][0]["id"] == buildings[0]
        )
        assert result["candidates"][0]["visual_similarity"] > 0.999


def test_purge_keeps_audit_and_requires_new_submission(buildings, photo, pixels):
    bid = buildings[0]
    raw = pixels(36)
    with Session.begin() as db:
        iid, _ = add_image(db, bid, raw, photo)
        db.get(s.Image, iid).status = "rejected"
    assert purge(apply=True)["orphan_assets"] == 1
    with Session.begin() as db:
        with pytest.raises(ValueError, match="Withdrawn"):
            add_image(db, bid, raw, photo)
        photo.rights.evidence = "Newly granted use, second submission"
        fresh, created = add_image(db, bid, raw, photo)
        assert created and fresh != iid and db.get(s.Image, fresh).status == "pending"
        assert db.query(s.ImageFamily).count() == 1
        assert db.query(s.History).filter_by(action="withdraw_image").count() == 1


def test_restoration_audit_detects_corruption_and_never_reads_withdrawn_media(
    buildings, photo, pixels
):
    from app.reference.audit import inspect_catalog

    with Session.begin() as db:
        add_approved(db, buildings[0], photo, pixels(37))
        assert inspect_catalog(db)["counts"]["awaiting_index"] == 1
    reindex(model=SmallEncoder())
    with Session.begin() as db:
        result = inspect_catalog(db, verify_objects=True)
        assert result["ok"] and result["counts"]["objects_checked"] == 3
        assert result["counts"]["indexed"] == 1
        emb = db.scalar(select(s.Embedding))
        emb.vector = b"broken"
        db.flush()
        assert inspect_catalog(db)["errors"] == {"vector_dimension": 1}
        emb.vector = np.array([np.nan, 0, 1], dtype="<f4").tobytes()
        active_model(db).weights = "unrecognized"
        db.flush()
        path = objects().path(db.scalar(select(s.ImageAsset)).thumbnail)
        path.write_bytes(b"damaged")
        assert inspect_catalog(db, verify_objects=True)["errors"] == {
            "encoder_signature": 1,
            "unreadable_object": 1,
            "vector_norm": 1,
        }
    revoke(photo.source_id)
    with Session() as db:
        result = inspect_catalog(db, verify_objects=True)
        assert result["counts"].get("objects_checked", 0) == 0
        assert result["counts"]["awaiting_purge"] == 1


def test_s3_object_contract_and_integrity(tmp_path, monkeypatch):
    class Bucket:
        blob = None

        def put_object(self, **p):
            assert p["ServerSideEncryption"] == "AES256"
            assert p["Bucket"] == "test" and p["Key"].startswith("reference/model/")
            self.key = p["Key"]
            self.blob = p["Body"]

        def get_object(self, **p):
            assert p == {"Bucket": "test", "Key": self.key}
            self.stream = io.BytesIO(self.blob)
            return {"Body": self.stream}

        def delete_object(self, **p):
            assert p == {"Bucket": "test", "Key": self.key}
            self.blob = None

    fake = Bucket()
    store = ObjectStore(root=tmp_path, bucket="test", client=fake)
    key = store.put("model", b"photo")
    assert store.get(key) == b"photo" and fake.stream.closed
    assert not store.path(key).exists()
    fake.blob = b"mismatch"
    with pytest.raises(ValueError, match="integrity"):
        store.get(key)
    assert fake.stream.closed
    with pytest.raises(ValueError, match="Invalid"):
        store.delete("../unsafe")
    store.delete(key)
    assert fake.blob is None
    pytest.importorskip("boto3")
    monkeypatch.setenv("REFERENCE_S3_ENDPOINT", "http://example.org/")
    with pytest.raises(ValueError, match="HTTPS"):
        ObjectStore(bucket="test")


def test_per_image_grant_rejects_whitespace_or_nonfinite_expiry(photo):
    for overrides in ({"evidence": "      "}, {"expires_at": float("inf")}):
        with pytest.raises(ValueError):
            Rights.model_validate({**photo.rights.model_dump(), **overrides})


def test_orthophoto_manifests_and_ir_geometry(tmp_path):
    import shapely
    from app.reference.orthophotos import Tiles

    visible = Tiles(tmp_path, objects(), "geosampa-ortho")
    ir = Tiles(tmp_path, objects(), "geosampa-irgb")
    assert len(visible.manifest) == 104 and len(ir.manifest) == 56
    assert visible.format == "PNG" and ir.format == "JPEG"
    assert len({p["sha256"] for p in ir.manifest.values()}) == len(ir.manifest)
    # The municipal 3316-113 grid bounds center the 5586 x 6033 infrared sheet.
    area = shapely.union_all(ir.bounds)
    x, y = (327804.232 + 328342.584) / 2, (7389734.696 + 7390317.729) / 2
    assert area.bounds == pytest.approx(
        (x - 279.3, y - 301.65, x + 279.3, y + 301.65), abs=1e-5, rel=0
    )
    assert area.area == pytest.approx(558.6 * 603.3)
    assert ir.crop(shapely.box(0, 0, 1, 1)) is None
    with pytest.raises(FileNotFoundError):
        ir.fetch(True)


def test_ir_context_is_separate_and_cannot_become_a_facade(buildings, pixels, photo):
    from app.reference.orthophotos import Tiles

    photo.source_id = "geosampa-irgb"
    photo.category = "aerial_view"
    raw = pixels(55)
    with Session.begin() as db:
        with pytest.raises(ValueError, match="dedicated"):
            add_image(db, buildings[0], raw, photo)
        spec = next(iter(Tiles(".", objects(), photo.source_id).manifest.values()))
        iid, _ = add_image(db, buildings[0], raw, photo, ortho_tiles=[spec])
        im = db.get(s.Image, iid)
        assert im.visual_attributes["context_only"]
        assert "mean_rgb" not in im.visual_attributes
        assert im.perspective == "aerial"
        b = db.get(Building, buildings[0])
        with pytest.raises(ValueError, match="licensed"):
            apply(
                db,
                b,
                Change(
                    action="recategorize",
                    revision=b.revision,
                    category="exterior_facade",
                    image_id=iid,
                    reason="Manual attempt to assign subject",
                ),
                "qa",
            )
