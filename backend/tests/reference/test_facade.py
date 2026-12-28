"""Disposable, entirely synthetic deliveries. No supplier media or benchmark answers."""

import json
import time
from copy import deepcopy

import pytest
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError
from test_visual import SmallEncoder

from app.db import Building, Session
from app.reference import schema as s
from app.reference.audit import inspect_catalog
from app.reference.catalog import Filters, stats
from app.reference.facade import intake
from app.reference.facade.intake import ingest, sha
from app.reference.facade.plan import check_site, identity, plan
from app.reference.facade.policy import grant_event, principal
from app.reference.facade.review import Decision, decide, remask
from app.reference.maintenance import purge
from app.reference.registry import Access
from app.reference.retrieval import search
from app.reference.storage import objects
from app.reference.vision import reindex


@pytest.fixture
def delivery(buildings, pixels, tmp_path, monkeypatch, grant):
    monkeypatch.setenv("REFERENCE_COMMERCIAL", "true")
    monkeypatch.setenv("REFERENCE_FACADE_BUDGET_CENTS", "0")
    monkeypatch.setenv("REFERENCE_FACADE_NETWORK", "0")
    with Session.begin() as db:
        b = db.get(Building, buildings[0])
        b.status = b.address_status = "verified"
        area = db.scalar(
            select(s.Membership.label).where(
                s.Membership.building_id == b.id,
                s.Membership.kind == "project",
                s.Membership.zone == "inside",
            )
        )
        assert area
        site = s.FacadeSite(
            building_id=b.id,
            scope="br-sp-3550308",
            area=area,
            fingerprint=identity(b),
            trial=True,
        )
        db.add(site)
        db.flush()
        check_site(
            db,
            site.id,
            b.revision,
            "facade/planner",
            "Site checked on the synthetic fixture",
        )
    (tmp_path / "first.png").write_bytes(pixels())
    purposes = {
        "automated_retrieval": True,
        "retain_original": True,
        "derivatives": True,
        "review": True,
        "commercial": True,
        "embeddings": True,
        "retain_vectors": True,
        "live_search": True,
        "evaluation": True,
    }
    row = {
        "external_id": "one",
        "revision": "1",
        "task_id": site.id,
        "sha256": sha(pixels()),
        "file": "first.png",
        "street": b.payload["street"],
        "number": b.payload["number"],
        "kind": "archive",
        "captured_on": "2023-01-01",
        "angle": "front",
        "capture": "shot",
        "parent": "parent",
        "syndication": "publication",
        "photographer": "person",
        "campaign": "year",
        "session": "one",
        "route": "route",
        "origin": "licensed_archive",
        "visible_neighbors": False,
        "evidence": "number",
        "evidence_ref": "check01",
    }
    agreement = {
        "provider": "vendor",
        "source_id": "feed",
        "reference": "demo",
        "version": 1,
        "starts_at": 1000,
        "expires_at": time.time() + 5000,
        "territory": ["BR"],
        "proof_sha256": sha(b"test document"),
        "purposes": purposes,
    }
    grant = {**grant, "commercial": True}
    manifest = {"schema_version": 1, "provider": "vendor", "items": [row]}
    schedule = {
        "rights": grant,
        "purposes": deepcopy(purposes),
        "verified_origin": True,
    }
    auth = {
        "schema_version": 1,
        "terms": agreement,
        "sealed": False,
        "files": {"one": schedule},
    }
    path = tmp_path / "delivery.json"
    approval = tmp_path / "approval.json"

    def run(apply=True, **kwargs):
        path.write_text(json.dumps(manifest))
        auth["manifest_sha256"] = sha(path.read_bytes())
        approval.write_text(json.dumps(auth))
        return ingest(
            path,
            approval,
            actor="facade/registrar",
            approved_sha256=sha(approval.read_bytes()),
            apply=apply,
            **kwargs,
        )

    return manifest, auth, path, run


def item_info(bid=None):
    with Session() as db:
        query = select(s.FacadeItem).where(s.FacadeItem.image_id.is_not(None))
        if bid:
            query = query.where(s.FacadeItem.batch_id == bid)
        row = db.scalar(query)
        b = db.get(Building, row.building_id)
        return row, b.revision


def approve_step(action, actor=None, batch=None):
    row, rev = item_info(batch)
    body = Decision(
        action=action,
        revision=row.revision,
        building_revision=rev,
        attested=True,
        derivative=row.checks["derivative"],
        reason="Checked synthetic evidence",
    )
    with Session.begin() as db:
        return decide(
            db,
            row.id,
            body,
            "facade/" + (actor or ("rights" if action == "rights" else "photos")),
        )


def accept(batch=None):
    approve_step("privacy", batch=batch)
    approve_step("identity", batch=batch)
    return approve_step("rights", batch=batch)


def test_controlled_lifecycle(delivery, pixels, monkeypatch, client):
    m, a, _path, run = delivery
    m["items"] += [
        dict(m["items"][0], external_id="copy"),
        dict(m["items"][0], external_id="old", file="never.png", sha256=sha(b"no")),
    ]
    for k in ["copy", "old"]:
        a["files"][k] = deepcopy(a["files"]["one"])
    a["files"]["old"]["rights"]["expires_at"] = 1
    reads = []
    read = intake.read_local

    def read_once(base, filename, limit):
        reads.append(filename)
        return read(base, filename, limit)

    monkeypatch.setattr(intake, "read_local", read_once)
    assert run(False)["preflight"] == {"queued": 1, "duplicate": 1, "blocked": 1}
    assert not reads
    result = run()
    assert result["counts"] == {"pending": 1, "duplicate": 1, "blocked": 1}
    assert run()["existing"]
    assert reads == ["first.png"]
    row, rev = item_info()
    assert client.get("/api/v1/reference/images/" + row.image_id).status_code == 404
    assert (
        client.post(
            "/api/v1/reference/buildings/" + row.building_id + "/review",
            json={
                "action": "approve_image",
                "image_id": row.image_id,
                "revision": rev,
                "reason": "bypass attempt",
            },
        ).status_code
        == 422
    )
    with pytest.raises(ValueError):
        approve_step("rights")
    approve_step("privacy")
    approve_step("identity")
    with pytest.raises(ValueError):
        approve_step("rights", "photos")
    with pytest.raises(ValueError):
        approve_step("rights", "registrar")
    assert approve_step("rights")["status"] == "accepted"
    assert reindex(model=SmallEncoder())["indexed"] == 1
    with Session() as db:
        im = db.get(s.Image, row.image_id)
        assert Access(db).permits(im, "machine_learning")
        assert not Access(db).permits(im, "display")
        emb = db.scalar(select(s.Embedding))
        import numpy as np

        hit = search(
            db,
            [],
            Filters(category="exterior_facade"),
            query_vectors=np.frombuffer(emb.vector, dtype="<f4")[None, :],
            model_id=emb.model_id,
        )
        assert hit["candidates"][0]["id"] == row.building_id
        assert inspect_catalog(db, True)["ok"]
    with Session.begin() as db:
        grant_event(
            db, "contract", result["contract_id"], "facade/rights", "End of fixture"
        )
    with Session() as db:
        assert not Access(db).permits(db.get(s.Image, row.image_id), "machine_learning")
        assert not stats(db)["with_images"]
    assert purge()["withdrawn"] == 1
    assert purge(True)["objects"] == 3
    assert run()["counts"]["purged"] == 1
    with Session() as db:
        assert not db.scalar(select(s.Embedding))
        assert inspect_catalog(db, True)["ok"]
        assert db.get(s.FacadeItem, row.id).record_id


def test_sealed_and_expired(delivery, client):
    _, a, _, run = delivery
    a["sealed"] = True
    run()
    accept()
    row, _ = item_info()
    with Session.begin() as db:
        image = db.get(s.Image, row.image_id)
        access = Access(db)
        assert access.permits(image, "evaluation")
        assert not any(
            access.permits(image, k)
            for k in (
                "machine_learning",
                "display",
                "catalog",
                "review",
                "redistribute",
            )
        )
        assert db.get(s.ImageAsset, image.asset_id).model_image.startswith("sealed/")
        assert inspect_catalog(db, True)["counts"]["evaluation_only"] == 1
    assert (
        client.get("/api/v1/reference/buildings/" + row.building_id).json()["images"]
        == []
    )
    with pytest.raises(ValueError, match="No approved"):
        reindex(model=SmallEncoder())
    with Session.begin() as db:
        contract = db.scalar(select(s.FacadeContract))
        contract.terms = {**contract.terms, "expires_at": 1}
    with Session() as db:
        assert not Access(db).permits(db.get(s.Image, row.image_id), "evaluation")
    assert purge(True)["withdrawn"] == 1


def test_remask_and_review_revision(delivery):
    _, _, _, run = delivery
    run()
    accept()
    reindex(model=SmallEncoder())
    row, _ = item_info()
    mask = {"left": 0, "top": 0, "right": 0.25, "bottom": 0.25}
    remask(row.id, row.revision, [mask], "Additional privacy region", "facade/privacy")
    with pytest.raises(StaleDataError):
        remask(row.id, row.revision, [mask], "Stale reason", "facade/privacy")
    changed, _ = item_info()
    assert (
        changed.status == "pending"
        and changed.checks["derivative"] != row.checks["derivative"]
    )
    assert "rights" not in changed.checks
    with Session() as db:
        assert not db.scalar(select(s.Embedding))
    assert purge(True)["objects"] == 2
    assert accept()["status"] == "accepted"


def test_scope_and_authentication(monkeypatch):
    monkeypatch.setenv(
        "REFERENCE_FACADE_PRINCIPALS",
        json.dumps({"named": {"sha256": sha(b"p" * 36), "roles": ["planner"]}}),
    )
    assert principal("p" * 36, "planner") == "facade/named"
    with pytest.raises(PermissionError):
        principal("p" * 36, "rights")
    with pytest.raises(PermissionError):
        principal("named", "planner")
    with Session() as db:
        assert plan(db)["sites"] == 0


def test_reservation_and_conflicting_retry(delivery, pixels):
    m, a, path, run = delivery
    a["files"]["one"]["fee_cents"] = 1
    assert run(False)["over_budget"]
    with pytest.raises(ValueError, match="ceiling"):
        run()
    a["files"]["one"]["fee_cents"] = 0
    run()
    with pytest.raises(ValueError, match="digest"):
        ingest(
            path,
            path.parent / "approval.json",
            apply=True,
            actor="x",
            approved_sha256="0" * 64,
        )
    m["items"][0]["sha256"] = sha(pixels(24))
    with pytest.raises(ValueError, match="media revision"):
        run()
    m["items"][0]["sha256"] = sha(pixels())
    a["terms"]["version"] = 2
    with pytest.raises(ValueError, match="Conflicting"):
        run()


@pytest.mark.parametrize(
    "restriction",
    [
        "expired",
        "rights",
        "machine_learning",
        "territory",
        "origin",
        "street",
        "access",
        "restricted",
        "camera",
    ],
)
def test_denial_before_access(delivery, monkeypatch, restriction):
    m, a, _path, run = delivery
    v = m["items"][0]
    f = a["files"]["one"]
    if restriction == "expired":
        a["terms"]["expires_at"] = 1
    if restriction == "rights":
        f["purposes"]["embeddings"] = False
    if restriction == "machine_learning":
        f["rights"]["machine_learning"] = False
    if restriction == "territory":
        a["terms"]["territory"] = ["US"]
    if restriction == "origin":
        f["verified_origin"] = False
    if restriction == "street":
        v["number"] = "124"
    if restriction == "access":
        a["terms"]["purposes"]["automated_retrieval"] = False
    if restriction == "restricted":
        v["page_url"] = "https://www.google.com/maps/photos"
    if restriction == "camera":
        v["camera"] = {"latitude": 35, "longitude": 32, "accuracy_m": 10}
    monkeypatch.setattr(
        intake, "read_local", lambda *a: pytest.fail("unauthorized file opened")
    )
    assert run()["counts"] == {"blocked": 1}


def test_links_and_limit(tmp_path):
    p = tmp_path / "asset"
    p.write_bytes(b"0123")
    for name in [
        "/etc/passwd",
        "../asset",
        "..\\file",
        "C:asset",
        "//invalid",
        "asset",
    ]:
        with pytest.raises(ValueError):
            intake.read_local(tmp_path, name, 2)
    link = tmp_path / "link"
    link.symlink_to(p)
    with pytest.raises(OSError):
        intake.read_local(tmp_path, "link", 10)


def test_missing_object_resume_and_outbox(delivery, pixels, monkeypatch):
    _, _, path, run = delivery
    photo = path.parent / "first.png"
    photo.unlink()
    assert run()["counts"] == {"retry": 1}
    assert run()["attempted"] == 0
    photo.write_bytes(pixels())
    with Session.begin() as db:
        db.scalar(select(s.FacadeItem)).next_try = 0
    assert ingest(path, apply=True, actor="facade/registrar")["counts"] == {
        "pending": 1
    }
    row, _ = item_info()
    with Session.begin() as db:
        grant_event(db, "item", row.id, "facade/rights", "retract item")
    with monkeypatch.context() as patch:

        def problem(k):
            raise OSError("simulated provider outage")

        patch.setattr(objects(), "delete", problem)
        assert purge(True)["retry_objects"] == 3
    assert purge(True)["objects"] == 3
    with Session() as db:
        assert not db.scalar(select(s.ObjectCleanup))


def test_real_intake_encoder_when_available(delivery):
    from pathlib import Path

    torch = pytest.importorskip("torch")
    if not (
        Path(torch.hub.get_dir()) / "checkpoints" / "resnet50-11ad3fa6.pth"
    ).exists():
        pytest.skip("Install frozen weights first")
    _, _, _, run = delivery
    run()
    accept()
    assert reindex()["dimensions"] == 2048
    with Session() as db:
        assert inspect_catalog(db, True)["counts"]["indexed"] == 1


def test_permissions_are_append_only_and_contract_specific(
    delivery, pixels, monkeypatch
):
    from app.reference.facade.policy import append_policy
    from app.reference.registry import RIGHTS, current_grant

    m, a, path, run = delivery
    first = run()
    accept()
    m["provider"] = a["terms"]["provider"] = "second"
    m["items"][0].update(
        capture="other",
        parent="other",
        session="other",
        syndication="other",
        sha256=sha(pixels(222)),
        captured_on="2023-02-02",
    )
    (path.parent / "first.png").write_bytes(pixels(222))
    second = run()
    accept(second["batch_id"])
    row, _ = item_info(second["batch_id"])
    with Session.begin() as db:
        grant_event(db, "contract", first["contract_id"], "facade/rights", "first ends")
        assert Access(db).permits(db.get(s.Image, row.image_id), "machine_learning")
        _, grant = current_grant(db, "feed")
        flags = {k: bool(getattr(grant, k)) for k in RIGHTS}
        flags["machine_learning"] = False
        append_policy(db, "feed", 2, flags, sha(b"restriction"), "facade/registrar")
        assert not Access(db).permits(db.get(s.Image, row.image_id), "machine_learning")
    assert purge(True)["withdrawn"] == 1
    with Session() as db:
        assert db.get(s.Image, row.image_id) and not db.scalar(select(s.Embedding))
        with pytest.raises(ValueError):
            append_policy(
                db, "street-view", 2, flags, sha(b"denied"), "facade/registrar"
            )


def test_export_and_counts(delivery, tmp_path):
    from app.reference.facade.report import coverage, export_tasks

    _m, _a, _path, run = delivery
    out = tmp_path / "vendor.json"
    with Session() as db:
        assert export_tasks(db, "field", "April", out)["slots"] == 3
        assert set(json.loads(out.read_text())[0]) == {
            "task_id",
            "name",
            "entrance",
            "latitude",
            "longitude",
            "location_precision",
            "views",
            "perspectives",
            "window",
        }
        with pytest.raises(FileExistsError):
            export_tasks(db, "field", "April", out)
    run()
    with Session() as db:
        assert coverage(db)["totals"]["pending"] == 1
    accept()
    with Session() as db:
        report = coverage(db)
        assert report["totals"]["accepted"] == 1
        assert report["totals"]["remaining"] == 4
        assert not report["expansion_ready"]
        with pytest.raises(ValueError, match="Trial acceptance"):
            plan(db, full=True, apply=True, actor="planner")


def test_commons_metadata_only_paging_and_budget(delivery, monkeypatch):
    import httpx

    from app.reference.commons import Commons
    from app.reference.facade.discovery import discover

    seen = []

    def respond(req):
        seen.append(req)
        assert req.url.host == "commons.wikimedia.org"
        info = {
            "url": "https://upload.wikimedia.org/wikipedia/commons/1/10/A.jpg",
            "descriptionurl": "https://commons.wikimedia.org/wiki/File:A.jpg",
        }
        return httpx.Response(
            200,
            json={
                "continue": {"ggscontinue": "next"},
                "query": {"pages": [{"pageid": 99, "imageinfo": [info]}]},
            },
        )

    test = Commons("test@example.org", transport=httpx.MockTransport(respond))
    assert discover(client=test)["images"] == 0 and not seen
    with pytest.raises(ValueError):
        discover(apply=True)
    report = discover(apply=True, network=True, requests=2, client=test)
    assert report["new_leads"] == 1 and len(seen) == 2
    assert seen[1].url.params.get("ggscontinue") == "next"
    with Session() as db:
        assert db.scalar(select(s.Image.id)) is None


def test_copy_gate_and_malformed_photo(delivery, pixels, monkeypatch):
    m, a, path, run = delivery
    run()
    accept()

    def new_bytes(name, data):
        m["items"][0].update(external_id=name, sha256=sha(data))
        a["files"] = {name: deepcopy(next(iter(a["files"].values())))}
        (path.parent / "first.png").write_bytes(data)
        return run()

    assert new_bytes("bad", b"not a photograph")["counts"] == {"blocked": 1}
    import io

    from PIL import Image

    stream = io.BytesIO()
    source = Image.open(io.BytesIO(pixels()))
    source.crop((18, 8, 456, 355)).save(stream, "JPEG", quality=91)
    result = new_bytes("cropped", stream.getvalue())
    assert result["counts"] == {"held": 1}
    with pytest.raises(ValueError):
        approve_step("identity", batch=result["batch_id"])


def test_partial_object_write_recovered(delivery, monkeypatch):
    _, _, _, run = delivery
    with monkeypatch.context() as patch:
        orig = objects().put

        def fail(k, blob):
            if k == "model":
                raise OSError("disk full")
            return orig(k, blob)

        patch.setattr(objects(), "put", fail)
        assert run()["counts"] == {"retry": 1}
    assert purge(True)["objects"] == 3
    with Session.begin() as db:
        db.scalar(select(s.FacadeItem)).next_try = 0
    assert run()["counts"] == {"pending": 1}
    with Session() as db:
        assert inspect_catalog(db, True)["ok"]


def test_private_review_api(delivery, client, monkeypatch):
    _m, _a, _path, run = delivery
    users = {
        "reviewer": ["privacy", "identity"],
        "officer": ["rights"],
        "planner": ["planner"],
    }
    monkeypatch.setenv(
        "REFERENCE_FACADE_PRINCIPALS",
        json.dumps(
            {k: {"sha256": sha((k * 8).encode()), "roles": v} for k, v in users.items()}
        ),
    )

    def headers(k):
        return {"X-Facade-Key": k * 8}

    base = "/api/v1/reference/facades"
    run()
    row, ver = item_info()
    detail = client.get(base + "/items").json()["items"][0]
    assert (
        detail["id"] == row.id
        and "provenance" not in detail
        and "schedule" not in detail
    )
    assert client.get(base + "/coverage").json()["totals"]["pending"] == 1
    item = base + "/items/" + row.id
    assert client.get(item + "/preview?role=privacy").status_code == 403
    assert (
        client.get(
            item + "/preview?role=rights", headers=headers("officer")
        ).status_code
        == 404
    )
    preview = client.get(item + "/preview?role=privacy", headers=headers("reviewer"))
    assert preview.status_code == 200 and sha(preview.content) == detail["derivative"]
    decision = {
        "reason": "verified in fixture",
        "attested": True,
        "revision": detail["revision"],
        "building_revision": ver,
        "action": "privacy",
        "derivative": detail["derivative"],
    }
    assert client.post(item + "/decision", json=decision).status_code == 403

    def step(action, who):
        decision.update(action=action)
        response = client.post(item + "/decision", json=decision, headers=headers(who))
        assert response.status_code == 200
        decision.update(revision=response.json()["revision"])

    stale = decision.copy()
    step("privacy", "reviewer")
    assert (
        client.post(
            item + "/decision", json=stale, headers=headers("reviewer")
        ).status_code
        == 409
    )
    step("identity", "reviewer")
    step("rights", "officer")
    assert (
        client.get(
            item + "/preview?role=rights", headers=headers("officer")
        ).status_code
        == 404
    )
    assert client.get(base + "/coverage").json()["totals"]["accepted"] == 1


def test_cached_result_becomes_inconclusive(delivery):
    from app.reference.integration import without_stale_visual

    _, _, _, run = delivery
    run()
    accept()
    model = reindex(model=SmallEncoder())["model"]
    row, _ = item_info()
    state = {
        "_reference_support": {
            "model": model,
            "images": [row.image_id],
            "building_id": row.building_id,
        },
        "_visual": {row.building_id: 0.65},
        "result": {"building_name": "Test"},
        "candidates": [{"match": True}],
    }
    with Session.begin() as db:
        assert without_stale_visual(db, state)["result"]
        grant_event(db, "item", row.id, "facade/rights", "removed in test")
    with Session() as db:
        clean = without_stale_visual(db, state)
        assert not clean["result"] and not clean["candidates"] and not clean["_visual"]


def test_sealed_study_reads_only_reviewed_derivatives(delivery, monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from evaluation.facade.catalog import inventory, isolated, read_derivative
    from evaluation.facade.study import reserve_blind

    _, a, _, run = delivery
    a["sealed"] = True
    run()
    row, _ = item_info()
    plan = [dict(id=row.building_id, role="Enrolled", wave="Trial", selected=True)]
    with Session() as db:
        assert not inventory(db, plan, "Trial")
    accept()
    with Session() as db:
        reviewed = inventory(db, plan, "Trial")
        isolated(db, plan, reviewed, "Trial")
    assert len(reviewed) == 1 and reviewed[0]["kind"] == "Q"
    blob = read_derivative(reviewed[0])
    assert (
        blob.startswith(b"\xff\xd8") and sha(blob) == reviewed[0]["derivative_sha256"]
    )
    with Session.begin() as db:
        grant_event(db, "item", row.id, "facade/rights", "Study withdrawal")
    with pytest.raises(ValueError):
        read_derivative(reviewed[0])
    reserve_blind(plan)
    with pytest.raises(ValueError, match="already consumed"):
        reserve_blind(plan)


def test_restarted_operator_processes(delivery, tmp_path):
    """Persist each step before launching another process. No model downloads."""
    import os
    import secrets
    import subprocess
    import sys
    from pathlib import Path

    m, a, path, run = delivery
    m["items"] += [
        dict(m["items"][0], external_id="again"),
        dict(
            m["items"][0], external_id="expired", file="never.png", sha256=sha(b"none")
        ),
    ]
    for k in ["again", "expired"]:
        a["files"][k] = deepcopy(a["files"]["one"])
    a["files"]["expired"]["rights"]["expires_at"] = 1
    run(False)
    auth = tmp_path / "approval.json"
    keys = {
        role: secrets.token_urlsafe(36)
        for role in ("registrar", "privacy", "identity", "rights")
    }
    with Session() as db:
        uri = str(db.get_bind().url)
    grants = {
        role: {"roles": [role], "sha256": sha(key.encode())}
        for role, key in keys.items()
    }

    def command(role, *args):
        result = subprocess.run(
            [sys.executable, "-m", "app.reference", *map(str, args)],
            timeout=90,
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "DATABASE_URL": uri,
                "STORAGE_DIR": str(tmp_path / "media"),
                "FACADE_REVIEW_KEY": keys[role],
                "REFERENCE_FACADE_PRINCIPALS": json.dumps(grants),
                "REFERENCE_FACADE_NETWORK": "0",
                "REFERENCE_ENCODER": "resnet50",
            },
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    batch = command(
        "registrar",
        "facade-ingest",
        path,
        auth,
        "--approved-sha256",
        sha(auth.read_bytes()),
        "--apply",
    )
    assert batch["counts"] == {"pending": 1, "duplicate": 1, "blocked": 1}
    assert command("registrar", "facade-resume", path, "--apply")["attempted"] == 0
    for role in ("privacy", "identity", "rights"):
        row, revision = item_info()
        body = dict(
            action=role,
            revision=row.revision,
            attested=True,
            building_revision=revision,
            reason="Synthetic workflow check",
            derivative=row.checks["derivative"],
        )
        decision = tmp_path / "decision.json"
        decision.write_text(json.dumps(body))
        state = command(role, "facade-review", row.id, decision, "--apply")
    assert state["status"] == "accepted"
    try:
        import torch
    except ImportError:
        torch = None
    if (
        torch
        and (
            Path(torch.hub.get_dir()) / "checkpoints" / "resnet50-11ad3fa6.pth"
        ).exists()
    ):
        publish = command("registrar", "facade-resume", path, "--index", "--apply")
        assert publish["index"]["indexed"] == 1
        assert (
            command("registrar", "search", tmp_path / "first.png")["candidates"][0][
                "id"
            ]
            == row.building_id
        )
    command(
        "rights",
        "facade-withdraw",
        "contract",
        batch["contract_id"],
        "--reason",
        "Synthetic test ended",
        "--apply",
    )
    assert not command("registrar", "search", tmp_path / "first.png")["candidates"]
    assert command("rights", "purge")["withdrawn"] == 1
    assert command("rights", "purge", "--apply")["objects"] == 3
    assert command("rights", "audit", "--objects")["ok"]


def test_stronger_mask_on_second_delivery_disables_existing_vector(delivery):
    m, a, _, run = delivery
    result = run()
    accept()
    original, _ = item_info()
    assert reindex(model=SmallEncoder())["indexed"] == 1
    second = dict(
        m["items"][0],
        external_id="replacement",
        masks=[dict(left=0, top=0, right=0.4, bottom=0.4)],
    )
    m["items"] = [second]
    a["files"] = {"replacement": a["files"]["one"]}
    assert run(False)["preflight"] == {"duplicate": 1}
    assert item_info()[0].status == "accepted"
    assert run()["counts"] == {"duplicate": 1}
    current, _ = item_info(result["batch_id"])
    assert current.status == "pending" and current.detail == "privacy_conflict"
    with Session() as db:
        image = db.get(s.Image, current.image_id)
        access = Access(db)
        assert not any(
            access.permits(image, k) for k in ("review", "display", "machine_learning")
        )
        assert not db.scalar(select(s.Embedding))
    remask(
        current.id,
        current.revision,
        [],
        "Apply stricter supplier redaction",
        "facade/another",
    )
    changed, _ = item_info()
    assert (
        changed.checks["derivative"] != original.checks["derivative"]
        and not changed.checks["required_masks"]
    )
    assert accept()["status"] == "accepted"


def test_stronger_masks_in_first_batch_are_combined_before_preview(delivery):
    m, a, _, run = delivery
    second = dict(
        m["items"][0],
        external_id="another",
        masks=[dict(left=0, top=0, right=0.2, bottom=0.25)],
    )
    m["items"].append(second)
    a["files"]["another"] = deepcopy(a["files"]["one"])
    assert run()["counts"] == {"duplicate": 1, "pending": 1}
    with Session() as db:
        assert second["masks"][0] in db.scalar(select(s.ImageAsset)).mask_regions


def test_cannot_erase_seal_or_rebind_to_corrected_address(delivery, client):
    _, a, _, run = delivery
    a["sealed"] = True
    run()
    accept()
    row, _ = item_info()
    response = client.get("/api/v1/reference/buildings/" + row.building_id)
    assert row.id not in response.text and row.image_id not in response.text
    with Session.begin() as db:
        im = db.get(s.Image, row.image_id)
        im.visual_attributes = {}
    with Session() as db:
        im = db.get(s.Image, row.image_id)
        assert not Access(db).permits(im, "display") and not Access(db).permits(
            im, "machine_learning"
        )
        assert not inspect_catalog(db)["ok"]
    with Session.begin() as db:
        im = db.get(s.Image, row.image_id)
        im.visual_attributes = {"facade_item": row.id}
        b = db.get(Building, row.building_id)
        b.payload = {**b.payload, "number": "777"}
        db.flush()
        check_site(db, row.site_id, b.revision, "facade/planner", "Address reconfirmed")
        assert not Access(db).permits(im, "evaluation")


@pytest.mark.parametrize(
    "license_text", ["CC BY-NC 4.0", "CC BY-ND 2.0", "Unknown", "CC BY-SA 4.0"]
)
def test_incompatible_license_text_before_read(delivery, monkeypatch, license_text):
    _, a, _, run = delivery
    a["files"]["one"]["rights"]["license"] = license_text
    monkeypatch.setattr(
        intake, "read_local", lambda *args: pytest.fail("Should not read")
    )
    assert run()["counts"] == {"blocked": 1}


def test_shared_commons_cooldown_and_deadline():
    import httpx

    from app.reference.commons import Commons, CommonsBusy

    sent = []

    def limited(request):
        sent.append(request)
        return httpx.Response(429, headers={"Retry-After": "125"})

    for _ in range(2):
        c = Commons(
            "test@example.org",
            transport=httpx.MockTransport(limited),
            deadline=time.monotonic() + 10,
        )
        with pytest.raises(CommonsBusy):
            c.query(pageids=1)
    assert len(sent) == 1
    with Session() as db:
        assert db.get(s.FacadeControl, "commons").value >= time.time() + 115


def test_discovery_continues_at_prior_page(delivery):
    from app.reference.facade.discovery import discover

    class Client:
        continuation = {}
        calls = []

        def query(self, **params):
            self.calls.append(params)
            self.continuation = (
                {"ggscontinue": "opaque"} if len(self.calls) == 1 else {}
            )
            return []

    client = Client()
    first = discover(client=client, requests=1, network=True, apply=True)
    assert first["remaining_cells"] == 1
    second = discover(client=client, requests=1, network=True, apply=True)
    assert second["remaining_cells"] == 0 and client.calls[1]["ggscontinue"] == "opaque"
    with Session() as db:
        run = db.scalar(select(s.Run).where(s.Run.kind == "facade_discovery"))
        assert run.status == "completed" and run.counts["requests"] == 2


def test_refuse_unapproved_object_processor_and_invalid_limits(delivery, monkeypatch):
    _, _, _, run = delivery
    for options in (dict(limit=0), dict(seconds=600), dict(network=True)):
        with pytest.raises(ValueError):
            run(**options)
    with Session() as db:
        assert db.scalar(select(s.FacadeBatch)) is None
    monkeypatch.setenv("REFERENCE_S3_BUCKET", "no-transfer")
    monkeypatch.setattr(
        intake, "read_local", lambda *args: pytest.fail("no storage permission")
    )
    monkeypatch.setattr(intake, "objects", lambda: pytest.fail("no S3 connection"))
    assert run()["counts"] == {"blocked": 1}


def test_reapproval_does_not_restore_old_cached_match(delivery):
    from app.reference.integration import support_version, without_stale_visual

    *_, run = delivery
    run()
    accept()
    model = reindex(model=SmallEncoder())["model"]
    row, _ = item_info()
    with Session() as db:
        version = support_version(db, db.get(s.Image, row.image_id))
    state = {
        "_reference_support": {
            "model": model,
            "images": [row.image_id],
            "versions": {row.image_id: version},
            "building_id": row.building_id,
        },
        "result": {"building_name": "Synthetic building"},
    }
    remask(
        row.id,
        row.revision,
        [dict(left=0.1, top=0.1, right=0.2, bottom=0.2)],
        "Additional test mask",
        "facade/privacy",
    )
    accept()
    reindex(model=SmallEncoder())
    with Session() as db:
        assert not without_stale_visual(db, state)["result"]
