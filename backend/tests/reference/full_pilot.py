"""Opt-in full-volume rehearsal. Explicitly run pytest on this file in a clean process.

All synthetic images are random patterns. Nothing in this exercise measures identification.
The fixture creates a disposable database and object store, never a production catalog.
"""

import json
from pathlib import Path

import cv2
import pytest
from sqlalchemy import select

from app.db import Building, Session
from app.reference import schema as s
from app.reference.audit import inspect_catalog
from app.reference.facade.intake import ingest, sha
from app.reference.facade.plan import check_site, plan
from app.reference.facade.report import coverage
from app.reference.facade.review import Decision, decide
from app.reference.ingest import seed_pilot


def test_trial_volume(tmp_path, pixels, grant, monkeypatch):
    torch = pytest.importorskip("torch")
    if not (
        Path(torch.hub.get_dir()) / "checkpoints" / "resnet50-11ad3fa6.pth"
    ).is_file():
        pytest.skip("Local, pinned CPU or GPU weights required")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from evaluation.facade import study
    from evaluation.facade.catalog import readiness, roster

    monkeypatch.setenv("REFERENCE_COMMERCIAL", "true")
    monkeypatch.setenv("REFERENCE_FACADE_BUDGET_CENTS", "0")
    monkeypatch.setenv("REFERENCE_FACADE_NETWORK", "0")
    cv2.setNumThreads(1)
    with Session() as db:
        assert Path(db.get_bind().url.database).resolve().parent == tmp_path.resolve()
    seed_pilot()
    with Session.begin() as db:
        summary = plan(db, apply=True, actor="facade/fixture")
        assert summary["sites"] == 25 and summary["target_photos"] == 125
        reserved = roster(db)
        sites = list(
            db.scalars(select(s.FacadeSite).order_by(s.FacadeSite.building_id))
        )
        entries = []
        for site in sites:
            b = db.get(Building, site.building_id)
            check_site(
                db, site.id, b.revision, "facade/planner", "Synthetic site review"
            )
            entries.append((site.id, b.payload["street"], str(b.payload["number"])))
    study.write(tmp_path / "roster.json", reserved)
    purposes = dict.fromkeys(
        [
            "automated_retrieval",
            "retain_original",
            "derivatives",
            "review",
            "commercial",
            "embeddings",
            "retain_vectors",
            "evaluation",
        ],
        True,
    )
    licensed = {
        "rights": {**grant, "commercial": True},
        "purposes": purposes,
        "verified_origin": True,
    }
    for j, angle in enumerate(["front", "left", "right", "wide", "front"]):
        provider = "test-field" if j < 3 else "test-archive"
        records = []
        for i, (task, street, number) in enumerate(entries):
            token = f"test-{i}-{j}"
            data = pixels(seed=1000 + 25 * j + i, size=(320, 260))
            file = tmp_path / (token + ".png")
            file.write_bytes(data)
            records.append(
                dict(
                    external_id=token,
                    revision="1",
                    task_id=task,
                    sha256=sha(data),
                    file=file.name,
                    street=street,
                    number=number,
                    kind="field" if j < 3 else "archive",
                    captured_on=f"2024-01-0{j + 1}",
                    angle=angle,
                    capture=token,
                    parent=token,
                    syndication=token,
                    photographer=token,
                    campaign=token,
                    session=token,
                    route=token,
                    origin="photographer" if j < 3 else "licensed_archive",
                    visible_neighbors=False,
                    evidence="job_record",
                    evidence_ref=token,
                )
            )
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps({"schema_version": 1, "provider": provider, "items": records})
        )
        agreement = {
            "provider": provider,
            "source_id": "feed",
            "reference": "synthetic",
            "version": 1,
            "starts_at": 1,
            "expires_at": 4_000_000_000,
            "territory": ["BR"],
            "proof_sha256": sha(b"Synthetic test only"),
            "purposes": purposes,
        }
        auth = tmp_path / "auth.json"
        auth.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "manifest_sha256": sha(manifest.read_bytes()),
                    "terms": agreement,
                    "sealed": True,
                    "files": {r["external_id"]: licensed for r in records},
                }
            )
        )
        batch = ingest(
            manifest,
            auth,
            apply=True,
            actor="facade/registrar",
            approved_sha256=sha(auth.read_bytes()),
            seconds=240,
        )
        for _ in range(3):
            if batch["status"] == "completed":
                break
            batch = ingest(manifest, apply=True, actor="facade/registrar", seconds=240)
        assert batch["status"] == "completed"
        assert sum(batch["counts"].get(k, 0) for k in ["pending", "held"]) == 25
        with Session.begin() as db:
            for item in db.scalars(
                select(s.FacadeItem).where(s.FacadeItem.batch_id == batch["batch_id"])
            ):
                b = db.get(Building, item.building_id)
                sequence = [
                    "privacy",
                    *(["distinct"] if item.status == "held" else []),
                    "identity",
                    "rights",
                ]
                for action in sequence:
                    decision = Decision(
                        action=action,
                        revision=item.revision,
                        building_revision=b.revision,
                        reason="Synthetic exercise",
                        attested=True,
                        derivative=item.checks["derivative"],
                    )
                    decide(db, item.id, decision, "facade/" + action)
        print("Completed synthetic batch", j + 1, flush=True)
    with Session() as db:
        stats = coverage(db)
        assert stats["expansion_ready"]
        assert stats["totals"]["accepted"] == stats["totals"]["evaluation_only"] == 125
        assert stats["totals"]["indexed"] == stats["totals"]["live"] == 0
        assert inspect_catalog(db, True)["ok"]
        assert readiness(db, "Trial")["sites_with_five"] == 25
    plan_rows, rows = study.collect(tmp_path, "Trial")
    review = study.template(plan_rows, rows, "Trial")
    review["provenance_reconciled"] = review["leakage_privacy_rights_audit_passed"] = (
        True
    )
    for record in review["reviewed"].values():
        record["signage_checked"] = record["background_cleared"] = True
    digest = study.write(tmp_path / "Trial-review.json", review)
    result = study.score(tmp_path, "Trial", digest, None, None)
    report = study.read(tmp_path / "Trial-report.json", result)
    assert report["development_only"] and report["gallery_images"] == 60
    assert report["primary"]["known"] == 40 and report["primary"]["absent"] == 10
    assert len(report["comparisons"]) == 5
    assert "thresholds" not in report
