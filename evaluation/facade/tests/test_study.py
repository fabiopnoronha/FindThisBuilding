"""Integration checks on private, synthetic cohorts. No catalog or network required."""

import io
from copy import deepcopy

import numpy as np
import pytest
from PIL import Image

from .. import study, variants
from ..benchmark import evaluate, panels, rank, summarize
from ..split_check import guard
from .test_benchmark import synthetic
from .test_split import fixture


def trial():
    plan, items = fixture()
    return plan, [
        dict(r, camera=None, subject=[0, 0], sign_masks=[])
        for r in items
        if r["partition"] == "Trial"
    ]


def test_trial_can_run_without_future_images():
    plan, items = trial()
    assert guard(plan, items, "Trial")["roles"] == {"G": 60, "Q": 50, "X": 15}
    report = evaluate(plan, items, "Trial", synthetic(items, "Trial"))
    assert report["development_only"] and report["gallery_identities"] == 20
    assert "thresholds" not in report
    assert report["primary"]["known"] == 40 and report["primary"]["absent"] == 10
    assert report["primary"]["address_top1"]["site_mean"] == 1
    with pytest.raises(ValueError, match="incomplete"):
        guard(plan, items)


def test_matched_panels_and_reused_queries():
    plan, items = fixture()
    left, right = panels(plan)
    assert len(set(left) | set(right)) == 80
    assert panels(list(reversed(plan))) == [left, right]
    lock = evaluate(plan, items, "Calibration", synthetic(items, "Calibration"))
    report = evaluate(plan, items, "Blind", synthetic(items, "Blind"), lock)
    for panel in report["matched_panels"]:
        assert panel["known"] == 80 and panel["absent"] == 120
    assert report["primary"]["absent"] == 120
    assert report["provider_held_out_probes"] == 280


def test_separation_and_review():
    plan, items = trial()
    other = next(r for r in items if r["kind"] == "X")
    for key, value in (
        ("parent", items[0]["capture_id"]),
        ("verified", False),
        ("delivery", "archive"),
        ("route", items[3]["route"]),
    ):
        damaged = deepcopy(items)
        damaged[items.index(other)][key] = value
        with pytest.raises(ValueError):
            guard(plan, damaged, "Trial")
    stats = summarize(
        [dict(site="x", kind="Q", known=False, score=0.99, gap=0.3, eligible=False)],
        {"minimum_cosine": 0.5, "minimum_margin": 0},
        {"x": "x"},
    )
    assert stats["all_abstained"] and "upper_95_only_if_independent" not in stats


def test_private_approval_is_invalidated_by_catalog_drift(tmp_path, monkeypatch):
    plan, items = trial()
    monkeypatch.setattr(study, "collect", lambda *a: (plan, items))
    template = study.template(plan, items, "Trial")
    earlier = study.write(tmp_path / "draft.json", template)
    assert study.read(tmp_path / "draft.json", earlier) == template
    with pytest.raises(FileExistsError):
        study.write(tmp_path / "draft.json", template)
    template["leakage_privacy_rights_audit_passed"] = template[
        "provenance_reconciled"
    ] = True
    for r in template["reviewed"].values():
        r["background_cleared"] = r["signage_checked"] = True
    digest = study.write(tmp_path / "Trial-review.json", template)
    with pytest.raises(ValueError, match="digest"):
        study.reviewed(tmp_path, "Trial", earlier)
    result = study.reviewed(tmp_path, "Trial", digest)
    assert len(result[1]) == 125 and not result[2]
    items[-1]["grant"] = "other"
    with pytest.raises(ValueError, match="stale"):
        study.reviewed(tmp_path, "Trial", digest)


def test_allowlisted_exact_search_and_ablation():
    _, rows = trial()
    rows = rows[:10]
    for i, row in enumerate(rows):
        if row["kind"] == "G":
            row["subject"] = [0, i // 5]
        if i == 3:
            row["camera"] = {"latitude": 0, "longitude": 0, "accuracy_m": 5}
    v = synthetic(rows, "Trial")["vectors"]

    def scorer(q, g, d):
        assert q.shape == (1, d) and not g.flags.writeable
        np.testing.assert_array_equal(g, v[[0, 1, 2, 5, 6, 7]])
        return q @ g.T

    ranked = rank(rows, v, scorer=scorer)
    options = {
        "ids": [r["image"] for r in rows],
        "masked": v,
        "classic": [{"embedding": list(a[:2])} for a in v],
        "orb": [(None, None)] * len(v),
    }
    results = dict(variants.alternate_scores(rows, ranked, options))
    geo = results["geography"]
    assert geo[0, 0] == 1 and geo[0, 1] < 0.01 and np.all(geo[1:] == 0)
    assert np.array_equal(results["late_fusion"][1:], ranked[2][1:])
    assert results["orb_ransac"].max() == 0
    options["ids"].reverse()
    with pytest.raises(ValueError, match="allowlist"):
        dict(variants.alternate_scores(rows, ranked, options))


def test_signs_masked_without_changing_architecture():
    f = io.BytesIO()
    Image.new("RGB", (90, 60), "red").save(f, "PNG")
    orig = f.getvalue()
    assert variants.sensitivity(orig, []) == orig
    result = variants.sensitivity(
        orig, [dict(left=0.1, top=0.1, right=0.5, bottom=0.5)]
    )
    with Image.open(io.BytesIO(result)) as im:
        assert im.getpixel((15, 15)) == (128, 128, 128)
        assert im.getpixel((45, 30)) == (255, 0, 0)
