"""Offline reference calculation for a controlled, sealed evaluation.

No downloads, no invocation of a provider, no connection to the live index.
Run only on a private evaluation workstation after permission and isolation checks.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter

import numpy as np

from app.reference.vision import exact_cosine

from . import BACKEND
from .split_check import guard

VERSION = "facade-locked-v1"
FLOORS = tuple(i / 100 for i in range(50, 101))
GAPS = tuple(i / 100 for i in range(101))


def require(test, message):
    if not test:
        raise ValueError(message)


def fingerprint(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def checked_vectors(rows, assets):
    """Map a Wave's opaque, reviewed images to their model derivatives."""
    expected = {r["image"]: r["derivative_sha256"] for r in rows}
    ids = assets["images"].tolist()
    hashes = assets["derivative_sha256"].tolist()
    features = assets["vectors"]
    signature = assets["model_signature"].item()
    require(
        isinstance(signature, str) and re.fullmatch("[0-9a-f]{64}", signature),
        "invalid model signature",
    )
    require(
        isinstance(ids, list)
        and isinstance(hashes, list)
        and len(ids) == len(hashes) == len(expected),
        "wrong vector count",
    )
    require(dict(zip(ids, hashes)) == expected, "asset or derivative mismatch")
    require(
        features.shape == (len(rows), 2048) and features.dtype == np.dtype("<f4"),
        "expected 2,048 float32 features",
    )
    require(
        np.isfinite(features).all()
        and np.allclose(np.linalg.norm(features, axis=1), 1, rtol=0, atol=1e-4),
        "invalid vector norm",
    )
    require(
        len({row.tobytes() for row in features}) == len(rows),
        "identical feature vectors need review",
    )
    index = {item: i for i, item in enumerate(ids)}
    return features[[index[r["image"]] for r in rows]], signature


def rank(rows, vecs, *, scorer=exact_cosine, dimensions=2048, latency=None):
    """The gallery and probes are physically separate arrays. Only gallery labels enter matching."""
    gids = [i for i, r in enumerate(rows) if r["kind"] == "G"]
    probes = [i for i, r in enumerate(rows) if r["kind"] != "G"]
    labels = sorted({rows[i]["site"] for i in gids})
    require(len(labels) >= 2, "at least two sites required")
    columns = [
        [k for k, i in enumerate(gids) if rows[i]["site"] == label] for label in labels
    ]
    require(all(len(c) == 3 for c in columns), "wrong gallery depth")
    # Explicit allowlist, no global model/index fallback or metadata in the scorer.
    gallery = np.ascontiguousarray(vecs[gids])
    gallery.flags.writeable = False
    sim = []
    for i in probes:
        start = perf_counter()
        result = scorer(vecs[[i]], gallery, dimensions)
        if latency is not None:
            latency.append((perf_counter() - start) * 1000)
        require(
            result.shape == (1, len(gids)) and np.isfinite(result).all(),
            "invalid score matrix",
        )
        sim.append(result[0])
    sim = np.array(sim)
    scores = np.array([sim[:, ix].max(axis=1) for ix in columns], dtype=np.float64).T
    scores = np.round(np.clip(scores, -1, 1), 6)
    return probes, labels, scores


def observations(rows, probes, labels, scores):
    """Attach answers only after ranking. Use the pessimistic rank for ties."""
    result = []
    addresses = {r["site"]: r.get("address") for r in rows if r["kind"] == "G"}
    for i, score in zip(probes, scores, strict=True):
        r = rows[i]
        order = np.argsort(-score, kind="stable")
        top = int(order[0])
        known = r["site"] in labels
        rank_value = (
            int(np.count_nonzero(score >= score[labels.index(r["site"])]))
            if known
            else None
        )
        result.append(
            {
                "site": r["site"],
                "kind": r["kind"],
                "known": known,
                "rank": rank_value,
                "provider": r.get("provider"),
                "eligible": r.get("verified") is True and not r.get("contradictory"),
                "address_correct": bool(
                    r.get("address")
                    and r["address"] == addresses.get(labels[top])
                    and score[top] > score[order[1]]
                ),
                "correct": bool(known and labels[top] == r["site"]),
                "score": float(score[top]),
                "gap": round(float(score[top] - score[order[1]]), 6),
            }
        )
    return result


def passes(r, floor, gap):
    return (
        r.get("eligible", True)
        and r["score"] >= floor
        and r["gap"] > 0
        and r["gap"] >= gap
    )


def calibrate(obs):
    """Freeze on primary calibration probes only. Break equal yields conservatively."""
    eligible = [r for r in obs if r["kind"] == "Q"]
    require(
        any(r["known"] for r in eligible) and any(not r["known"] for r in eligible),
        "incomplete calibration",
    )
    best = None
    for floor in FLOORS:
        retained = [r for r in eligible if passes(r, floor, 0)]
        for gap in GAPS:
            accepted = [r for r in retained if r["gap"] >= gap]
            if not accepted or not all(r["correct"] for r in accepted):
                continue
            state = (len(accepted), gap, floor)
            if best is None or state > best:
                best = state
    if best is None:
        raise ValueError("no safe nonempty operating point, keep the blind set sealed")
    return {"minimum_cosine": best[2], "minimum_margin": best[1]}


def grouping(roster, rows):
    """Estimate dependence by joining shared geographic and capture groups."""
    sites = {r["site"] for r in rows}
    parent = {s: s for s in sites}

    def root(s):
        while parent[s] != s:
            parent[s] = parent[parent[s]]
            s = parent[s]
        return s

    start = {}
    initial = {r["id"]: r["group"] for r in roster}
    for row in rows:
        sid = row["site"]
        for tag in [("location", initial[sid])] + [
            (k, row[k]) for k in ("campaign", "photographer", "route")
        ]:
            a = root(start.setdefault(tag, sid))
            b = root(sid)
            parent[max(a, b)] = min(a, b)
    return {s: root(s) for s in sites}


def cluster_estimate(values, clusters):
    """Resample clusters, never individual photographs. Warn on little support."""
    groups = defaultdict(list)
    for site, value in sorted(values.items()):
        groups[clusters[site]].append(value)
    n = len(groups)
    info = {
        "sites": len(values),
        "clusters": n,
        "site_mean": float(np.mean(list(values.values()))) if values else None,
    }
    if n < 10 or len(set(values.values())) < 2:
        info.update(interval_95=None, reason="fewer than ten groups or constant values")
        return info
    stats = np.array([[sum(v), len(v)] for v in groups.values()])
    samples = stats[np.random.default_rng(20261227).integers(n, size=(5000, n))].sum(
        axis=1
    )
    info["interval_95"] = np.quantile(
        samples[:, 0] / samples[:, 1], [0.025, 0.975]
    ).tolist()
    return info


def summarize(observations, operating_point, clusters, independent=False):
    rows = observations
    known = [r for r in rows if r["known"]]
    unknown = [r for r in rows if not r["known"]]

    def accept(r):
        return passes(
            r, operating_point["minimum_cosine"], operating_point["minimum_margin"]
        )

    def metric(op):
        values = defaultdict(list)
        for r in known:
            values[r["site"]].append(float(op(r)))
        return cluster_estimate(
            {k: sum(vals) / len(vals) for k, vals in values.items()}, clusters
        )

    accepted = [r for r in rows if accept(r)]
    hits = sum(r["correct"] for r in accepted)
    false_by_site = {r["site"]: 0 for r in unknown}
    for r in unknown:
        if accept(r):
            false_by_site[r["site"]] = 1
    n = len(false_by_site)
    result = {
        "probes": len(rows),
        "known": len(known),
        "absent": len(unknown),
        "accepted": len(accepted),
        "abstained": len(rows) - len(accepted),
        "abstention_rate": 1 - len(accepted) / len(rows) if rows else None,
        "all_abstained": not accepted,
        "correct_accepted": hits,
        "wrong_accepted_known": sum(accept(r) and not r["correct"] for r in known),
        "selective_precision": hits / len(accepted) if accepted else None,
        "coverage": len(accepted) / len(rows) if rows else None,
        "absent_accepted_queries": sum(accept(r) for r in unknown),
        "absent_accepted_sites": sum(false_by_site.values()),
        "absent_site_risk": cluster_estimate(false_by_site, clusters),
    }
    if known:
        result.update(
            top1=metric(lambda r: r["rank"] == 1),
            top3=metric(lambda r: r["rank"] <= 3),
            mrr=metric(lambda r: 1 / r["rank"]),
            known_recall=metric(lambda r: r["correct"] and accept(r)),
            address_top1=metric(lambda r: r.get("address_correct", False)),
            address_recall=metric(
                lambda r: accept(r) and r.get("address_correct", False)
            ),
        )
    if (
        independent
        and n
        and not any(false_by_site.values())
        and result["absent_site_risk"]["clusters"] == n
    ):
        result["upper_95_only_if_independent"] = 1 - 0.05 ** (1 / n)
    return result


def code_hash():
    home = Path(__file__).parent
    files = (
        list(home.glob("*.py"))
        + list((BACKEND / "app").rglob("*.py"))
        + list((BACKEND / "data" / "reference").glob("*.yaml"))
    )
    versions = {}
    for package in (
        "numpy",
        "torch",
        "torchvision",
        "pillow",
        "faiss-cpu",
        "opencv-python-headless",
        "shapely",
        "pyproj",
    ):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = None
    return fingerprint(
        [
            versions,
            {
                str(path.relative_to(BACKEND.parent)): hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
                for path in files
            },
        ]
    )


def panels(plan):
    ordered = sorted(
        (
            r["id"]
            for r in plan
            if r["selected"] and r["wave"] == "Blind" and r["role"] == "Enrolled"
        ),
        key=lambda sid: fingerprint(["fixed-panels-v1", sid]),
    )
    require(len(ordered) == 80, "wrong blind gallery size")
    return [ordered[:40], ordered[40:]]


def precommit(plan, items, signature, *, independent=False):
    return {
        "version": VERSION,
        "guarded_manifest": fingerprint([plan, items]),
        "model_signature": signature,
        "code_and_dependencies": code_hash(),
        "panels": fingerprint(panels(plan)),
        "independent_absent_review": independent,
        "gallery": {
            wave: fingerprint(
                sorted(
                    (r["image"], r["derivative_sha256"])
                    for r in items
                    if r["kind"] == "G" and r["partition"] == wave
                )
            )
            for wave in ("Trial", "Development", "Calibration", "Blind")
        },
    }


def check_lock(lock, pinned):
    require(
        lock is not None
        and lock.get("wave") == "Calibration"
        and lock.get("precommit") == pinned,
        "mismatched split, model or evaluator",
    )
    rule = lock["thresholds"]
    require(
        rule["minimum_cosine"] in FLOORS and rule["minimum_margin"] in GAPS,
        "unrecognized rule",
    )
    return rule


def matched_panels(plan, rows, ranked, rule, clusters):
    probes, labels, scores = ranked
    results = []
    for group in panels(plan):
        # These are exact submatrices of the very same gallery and primary queries.
        ix = [
            j
            for j, p in enumerate(probes)
            if rows[p]["kind"] == "Q"
            and (rows[p]["site"] not in labels or rows[p]["site"] in group)
        ]
        obs = observations(
            rows,
            [probes[j] for j in ix],
            group,
            scores[np.ix_(ix, [labels.index(g) for g in group])],
        )
        results.append(summarize(obs, rule, clusters))
    return results


def subgroup_support(plan, rows, primary, rule, clusters):
    areas = {s["id"]: s["area"] for s in plan if s["selected"]}
    gallery_providers = {r["provider"] for r in rows if r["kind"] == "G"}
    held_out = [r for r in primary if r["provider"] not in gallery_providers]
    # Report sample support, never infer accuracy in zero-support neighborhoods.
    return {
        "areas": {
            area: {
                "enrolled_sites": len(
                    {
                        r["site"]
                        for r in primary
                        if areas[r["site"]] == area and r["known"]
                    }
                ),
                "absent_sites": len(
                    {
                        r["site"]
                        for r in primary
                        if areas[r["site"]] == area and not r["known"]
                    }
                ),
            }
            for area in sorted(set(areas.values()))
        },
        "provider_held_out": summarize(held_out, rule, clusters) if held_out else None,
        "provider_held_out_probes": len(held_out),
    }


def evaluate(plan, items, wave, assets, lock=None, *, independent=False, variants=None):
    require(wave in ("Trial", "Development", "Calibration", "Blind"), "invalid wave")
    partial = wave in ("Trial", "Development")
    guard(plan, items, wave if partial else None)
    rows = sorted(
        (r for r in items if r["partition"] == wave), key=lambda r: r["image"]
    )
    vectors, signature = checked_vectors(rows, assets)
    pinned = precommit(plan, items, signature, independent=independent)
    require(
        fingerprint(
            sorted(
                (r["image"], r["derivative_sha256"]) for r in rows if r["kind"] == "G"
            )
        )
        == pinned["gallery"][wave],
        "gallery mismatch",
    )
    if wave == "Blind":
        rule = check_lock(lock, pinned)
    latency = []
    ranked = rank(rows, vectors, latency=latency)
    obs = observations(rows, *ranked)
    primary = [r for r in obs if r["kind"] == "Q"]
    secondary = [r for r in obs if r["kind"] == "X"]
    clusters = grouping(plan, rows)
    require(
        (len(primary), len(secondary))
        == {
            "Trial": (50, 15),
            "Development": (50, 15),
            "Calibration": (120, 60),
            "Blind": (280, 180),
        }[wave],
        "role count error",
    )
    if wave == "Calibration":
        rule = calibrate(primary)
    elif partial:
        # No acceptance or threshold fitting on development. Export ranks only.
        rule = {"minimum_cosine": 2, "minimum_margin": 2}
    report = {
        "wave": wave,
        "precommit": pinned,
        "gallery_identities": len(ranked[1]),
        "gallery_images": sum(r["kind"] == "G" for r in rows),
        "vectors_sha256": hashlib.sha256(vectors.tobytes()).hexdigest(),
        "per_query_exact_search_ms": {
            "median": float(np.median(latency)),
            "p95": float(np.quantile(latency, 0.95)),
        },
        "acquisition_fee_brl_cents": sum(r.get("fee_cents", 0) for r in rows),
        **subgroup_support(plan, rows, primary, rule, clusters),
    }
    stats = summarize(primary, rule, clusters, independent)
    if partial:
        keys = ("known", "absent", "top1", "top3", "mrr", "address_top1")
        report.update(development_only=True, primary={k: stats[k] for k in keys})
        cohort = report["provider_held_out"]
        if cohort:
            report["provider_held_out"] = {k: cohort[k] for k in keys if k in cohort}
    else:
        report.update(thresholds=rule, primary=stats)
    if variants is not None:
        from .variants import comparisons

        report["comparisons"] = comparisons(
            rows, ranked, variants, clusters, lock, partial
        )
    if wave == "Blind":
        report.update(
            stress_only=summarize(secondary, rule, clusters),
            matched_panels=matched_panels(plan, rows, ranked, rule, clusters),
            calibration_gallery_identities=40,
            calibration_report_sha256=fingerprint(lock),
            numerical_gate_only=bool(
                stats["correct_accepted"] >= 80
                and stats["absent_accepted_sites"] == 0
                and stats["wrong_accepted_known"] == 0
            ),
            requires_manual_approval=True,
        )
    return report
