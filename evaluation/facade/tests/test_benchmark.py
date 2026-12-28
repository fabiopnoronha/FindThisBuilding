"""Software checks on fictional unit vectors. No image recognition is measured."""

import copy
import unittest

import numpy as np

from ..benchmark import (
    cluster_estimate,
    evaluate,
    observations,
    passes,
    summarize,
)
from .test_split import fixture


def synthetic(rows, wave, variant="distinct"):
    part = [r for r in rows if r["partition"] == wave]
    gallery = sorted({r["site"] for r in part if r["kind"] == "G"})
    # Independent coordinates prevent exact reuse. Primary probes have known top rank/ties.
    v = np.zeros((len(part), 2048), np.float32)
    for i, r in enumerate(part):
        if r["site"] in gallery:
            target = gallery.index(r["site"])
            if variant == "mislabel" and r["kind"] == "Q":
                target = (target + 1) % len(gallery)
            v[i, target] = 0.8
            v[i, i + 100] = 0.6
        elif variant == "contamination":
            v[i, 0] = 0.8
            v[i, i + 100] = 0.6
        else:
            v[i, i + 100] = 1
    return {
        "images": np.array([r["image"] for r in part]),
        "derivative_sha256": np.array([r["derivative_sha256"] for r in part]),
        "vectors": v,
        "model_signature": np.array("a" * 64),
    }


class Evaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.rows = fixture()
        cls.lock = evaluate(
            cls.plan, cls.rows, "Calibration", synthetic(cls.rows, "Calibration")
        )

    def test_role_limits(self):
        rep = evaluate(
            self.plan, self.rows, "Blind", synthetic(self.rows, "Blind"), self.lock
        )
        self.assertTrue(rep["numerical_gate_only"])
        self.assertTrue(rep["requires_manual_approval"])
        self.assertEqual(rep["stress_only"]["probes"], 180)
        self.assertEqual(rep["primary"]["known"], 160)
        self.assertEqual(rep["primary"]["absent"], 120)
        self.assertEqual(rep["primary"]["absent_site_risk"]["sites"], 60)
        self.assertNotIn("upper_95_only_if_independent", rep["primary"])
        self.assertIsNone(rep["primary"]["known_recall"]["interval_95"])

    def test_false_match(self):
        rep = evaluate(
            self.plan,
            self.rows,
            "Blind",
            synthetic(self.rows, "Blind", "contamination"),
            self.lock,
        )
        self.assertFalse(rep["numerical_gate_only"])
        self.assertEqual(rep["primary"]["absent_accepted_sites"], 60)
        self.assertEqual(rep["primary"]["absent_accepted_queries"], 120)

    def test_wrong_known(self):
        rep = evaluate(
            self.plan,
            self.rows,
            "Blind",
            synthetic(self.rows, "Blind", "mislabel"),
            self.lock,
        )
        self.assertEqual(rep["primary"]["wrong_accepted_known"], 160)
        self.assertFalse(rep["numerical_gate_only"])

    def test_signature_and_manifest(self):
        assets = synthetic(self.rows, "Blind")
        lock = copy.deepcopy(self.lock)
        lock["precommit"]["version"] = "other"
        self.assertRaisesRegex(
            ValueError,
            "mismatched",
            evaluate,
            self.plan,
            self.rows,
            "Blind",
            assets,
            lock,
        )
        assets["model_signature"] = np.array("f" * 64)
        self.assertRaisesRegex(
            ValueError,
            "mismatched",
            evaluate,
            self.plan,
            self.rows,
            "Blind",
            assets,
            self.lock,
        )
        assets["model_signature"] = np.array("a" * 64)
        rows = copy.deepcopy(self.rows)
        rows[0]["image"] = "replacement"
        self.assertRaisesRegex(
            ValueError,
            "mismatched",
            evaluate,
            self.plan,
            rows,
            "Blind",
            assets,
            self.lock,
        )

    def test_damaged_vectors(self):
        for damage in (
            "missing",
            "other-derivative",
            "duplicate",
            "nan",
            "wrong-size",
            "bad-norm",
            "extra-asset",
        ):
            x = synthetic(self.rows, "Blind")
            if damage == "missing":
                x["images"] = x["images"][:-1]
            if damage == "other-derivative":
                x["derivative_sha256"][0] = "d" * 64
            if damage == "duplicate":
                x["vectors"][0] = x["vectors"][1]
            if damage == "nan":
                x["vectors"][0][0] = np.nan
            if damage == "wrong-size":
                x["vectors"] = x["vectors"][:, 0:512]
            if damage == "bad-norm":
                x["vectors"][0] *= 2
            if damage == "extra-asset":
                x["images"][0] = "off-list"
            with self.subTest(damage=damage):
                self.assertRaises(
                    ValueError, evaluate, self.plan, self.rows, "Blind", x, self.lock
                )

    def test_failure_to_calibrate(self):
        self.assertRaisesRegex(
            ValueError,
            "no safe",
            evaluate,
            self.plan,
            self.rows,
            "Calibration",
            synthetic(self.rows, "Calibration", "contamination"),
        )

    def test_tie_and_abstention(self):
        item = observations(
            [{"site": "x", "kind": "Q"}], [0], ["x", "y"], np.array([[0.9, 0.9]])
        )[0]
        self.assertEqual(item["rank"], 2)
        self.assertFalse(passes(item, 0.5, 0))
        result = summarize(
            [item], {"minimum_cosine": 0.5, "minimum_margin": 0}, {"x": "group"}
        )
        self.assertIsNone(result["selective_precision"])
        self.assertEqual(result["known_recall"]["site_mean"], 0)

    def test_cluster_confidence(self):
        sites = [str(i) for i in range(60)]
        unknown = [
            {"site": s, "kind": "Q", "known": False, "score": 0.2, "gap": 0.1}
            for s in sites
            for _ in range(2)
        ]
        rule = {"minimum_cosine": 0.5, "minimum_margin": 0.02}
        unique = {s: s for s in sites}
        self.assertAlmostEqual(
            summarize(unknown, rule, unique, independent=True)[
                "upper_95_only_if_independent"
            ],
            0.0487,
            4,
        )
        self.assertNotIn(
            "upper_95_only_if_independent",
            summarize(unknown, rule, dict.fromkeys(sites, "one")),
        )
        report = cluster_estimate({s: int(s) % 2 for s in sites}, unique)
        self.assertLess(report["interval_95"][0], 0.5)
        self.assertGreater(report["interval_95"][1], 0.5)
