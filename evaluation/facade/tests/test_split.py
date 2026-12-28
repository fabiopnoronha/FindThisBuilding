"""Adversarial metadata unit tests only. Fictional identifiers never enter the app."""

import hashlib
import unittest

from ..split_check import WAVE_SIZES, guard


def fixture():
    plan = [
        {
            "selected": True,
            "id": f"fictional-{j}-{n}",
            "area": "Example",
            "group": f"group-{j}-{n}",
            "wave": wave,
            "role": "Absent" if n >= total - absent else "Enrolled",
        }
        for j, (wave, (total, absent)) in enumerate(WAVE_SIZES.items())
        for n in range(total)
    ]
    items = []
    for n, site in enumerate(r for r in plan if r["selected"]):
        for j, k in enumerate("GGGQQ" if site["role"] == "Enrolled" else "XXXQQ"):
            stub = "unit-test-" + str(n) + "-" + str(j)
            run = ("fixture-" + site["wave"] + "-" + k).lower()
            items.append(
                {
                    "site": site["id"],
                    "image": stub,
                    "kind": k,
                    "delivery": "archive" if k == "Q" else "field",
                    "date": "2000-01-0" + str(j + 1),
                    "partition": site["wave"],
                    "provider": "fixture-" + ("a" if j < 3 else "b"),
                    "complex": "fixture-" + str(n),
                    "angle": ["front", "left", "right", "wide", "left"][j],
                    "category": "exterior_facade",
                    "session": stub,
                    "family": stub,
                    "sha256": hashlib.sha256(stub.encode()).hexdigest(),
                    "derivative_sha256": hashlib.sha256(
                        ("redacted-" + stub).encode()
                    ).hexdigest(),
                    "syndication": stub,
                    "capture_id": stub,
                    "parent": stub,
                    "address": f"street-{n}",
                    "verified": True,
                    "photographer": run,
                    "campaign": run,
                    "route": run,
                    "rights_current": True,
                    "identity_review": True,
                    "privacy_review": True,
                    "separate_review": True,
                    "visible_others": [],
                }
            )
    return plan, items


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.plan, self.items = fixture()
        self.g = next(x for x in self.items if x["kind"] == "G")
        self.q = next(
            x for x in self.items if x["site"] == self.g["site"] and x["kind"] == "Q"
        )
        self.b = next(
            x for x in self.items if x["partition"] == "Blind" and x["kind"] == "Q"
        )
        self.x = next(x for x in self.items if x["kind"] == "X")

    def test_consistency_only(self):
        result = guard(self.plan, self.items)
        self.assertEqual(result["roles"], {"G": 480, "Q": 500, "X": 270})
        self.assertEqual(result["sites"], 250)

    def test_wrong_identity(self):
        self.x["kind"] = "G"
        self.assertRaisesRegex(
            ValueError, "absent identity", guard, self.plan, self.items
        )

    def test_shared_provenance(self):
        for key in [
            "sha256",
            "derivative_sha256",
            "session",
            "family",
            "syndication",
            "capture_id",
            "route",
            "campaign",
            "photographer",
            "complex",
        ]:
            old = self.b[key]
            self.b[key] = self.g[key]
            with self.subTest(key=key):
                self.assertRaisesRegex(
                    ValueError, "shared|reused", guard, self.plan, self.items
                )
            self.b[key] = old

    def test_gallery_overlap(self):
        for key in [
            "date",
            "session",
            "family",
            "route",
            "campaign",
            "photographer",
            "provider",
        ]:
            old = self.q[key]
            self.q[key] = self.g[key]
            with self.subTest(key=key):
                self.assertRaises(ValueError, guard, self.plan, self.items)
            self.q[key] = old

    def test_uncleared(self):
        for k, v in [
            ("rights_current", False),
            ("rights_current", "true"),
            ("privacy_review", False),
            ("identity_review", None),
            ("separate_review", False),
            ("date", "2024"),
            ("session", ""),
            ("category", "aerial_view"),
            ("category", "architectural_render"),
            ("visible_others", ["another facade"]),
            ("partition", "Calibration"),
        ]:
            old = self.b[k]
            self.b[k] = v
            with self.subTest(key=k, value=v):
                self.assertRaises(ValueError, guard, self.plan, self.items)
            self.b[k] = old

    def test_origin_normalization(self):
        for k, v in [
            ("image", "example "),
            ("campaign", "UNKNOWN"),
            ("provider", "unknown"),
            ("complex", "different"),
            ("angle", "new"),
            ("sha256", self.g["derivative_sha256"]),
        ]:
            old = self.q[k]
            self.q[k] = v
            with self.subTest(k=k, v=v):
                self.assertRaises(ValueError, guard, self.plan, self.items)
            self.q[k] = old

    def test_angle_variation(self):
        for r in self.items:
            if r["site"] == self.g["site"]:
                r["angle"] = "front"
        self.assertRaisesRegex(ValueError, "viewpoint", guard, self.plan, self.items)

    def test_group_spill(self):
        next(r for r in self.plan if r["wave"] == "Blind")["group"] = self.plan[0][
            "group"
        ]
        self.assertRaisesRegex(
            ValueError, "geographic group", guard, self.plan, self.items
        )

    def test_missing(self):
        self.assertRaisesRegex(
            ValueError, "incomplete", guard, self.plan, self.items[:-1]
        )
