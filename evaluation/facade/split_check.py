"""Standalone metadata preflight for a private manifest. This is not a rights engine.

This pilot-only guard expects prior review and stable, globally reconciled provenance.
It does not fetch, read or classify photos. An image index must also be audited.
"""

import re
from collections import Counter, defaultdict
from datetime import date

WAVE_SIZES = {
    "Trial": (25, 5),
    "Development": (25, 5),
    "Calibration": (60, 20),
    "Blind": (140, 60),
}
SOURCE_FIELDS = (
    "session",
    "family",
    "sha256",
    "derivative_sha256",
    "syndication",
    "capture_id",
    "parent",
)
PARTITION_FIELDS = ("photographer", "campaign", "route")
REQUIRED = (
    "site",
    "image",
    "kind",
    "date",
    "partition",
    "provider",
    "complex",
    "angle",
    "category",
    *SOURCE_FIELDS,
    *PARTITION_FIELDS,
)


def guard(plan, items, through=None):
    """Fail on the first incompatible manifest fact. Keep identifiers out of logs."""

    def check(ok, msg):
        if not ok:
            raise ValueError(msg)

    items = list(items)
    active = [row for row in plan if row["selected"]]
    sites = {row["id"]: row for row in active}
    check(len(sites) == len(active) == 250, "roster integrity")
    groups = {}
    for row in active:
        check(
            row["role"] in ("Absent", "Enrolled") and row["wave"] in WAVE_SIZES,
            "invalid assignment",
        )
        check(
            groups.setdefault(row["group"], row["wave"]) == row["wave"],
            "geographic group crossed waves",
        )
    for wave, (count, absent) in WAVE_SIZES.items():
        part = [r for r in active if r["wave"] == wave]
        missing = [r for r in part if r["role"] == "Absent"]
        check(len(part) == count and len(missing) == absent, "wrong wave size")
        check(
            len({r["group"] for r in missing}) == absent,
            "multiple absent sites in one geographic group",
        )
    # Only development waves can be assessed before the whole corpus is ready.
    if through is not None:
        check(through in ("Trial", "Development"), "invalid partial assessment")
        waves = ["Trial"] if through == "Trial" else ["Trial", "Development"]
        sites = {k: r for k, r in sites.items() if r["wave"] in waves}
        groups = {k: v for k, v in groups.items() if v in waves}
    seen = {k: set() for k in ("image", *SOURCE_FIELDS)}
    origins = set()
    assigned = defaultdict(dict)
    by_site = defaultdict(list)
    for item in items:
        check(
            all(isinstance(item.get(k), str) and item[k].strip() for k in REQUIRED),
            "missing lineage",
        )
        check(
            all(
                item.get(k) is True
                for k in (
                    "rights_current",
                    "identity_review",
                    "privacy_review",
                    "separate_review",
                )
            ),
            "uncleared image",
        )
        for field in (
            "image",
            "provider",
            "complex",
            *SOURCE_FIELDS,
            *PARTITION_FIELDS,
        ):
            token = item[field]
            check(
                re.fullmatch("[a-z0-9][a-z0-9_.:-]{0,127}", token) is not None
                and token
                not in {
                    "unknown",
                    "pending",
                    "null",
                    "none",
                    "na",
                    "tbd",
                    "missing",
                    "unspecified",
                    "0",
                },
                "noncanonical origin token",
            )
        check(
            item["angle"] in {"front", "left", "right", "wide", "detail_with_facade"},
            "unknown viewpoint",
        )
        check(item["category"] == "exterior_facade", "wrong subject")
        check(item.get("verified") is True and item.get("address"), "unverified site")
        check(item["site"] in sites, "outside roster")
        site = sites[item["site"]]
        check(item["partition"] == site["wave"], "wrong partition")
        kind = item["kind"]
        check(kind in ("G", "Q", "X"), "unknown gallery role")
        check(site["role"] == "Enrolled" or kind != "G", "absent identity in gallery")
        check(
            item.get("delivery") == ("archive" if kind == "Q" else "field"),
            "unequal capture protocol",
        )
        check(
            isinstance(item.get("visible_others"), list) and not item["visible_others"],
            "unresolved co-visibility",
        )
        check(
            all(
                re.fullmatch("[a-f0-9]{64}", item[field])
                for field in ("sha256", "derivative_sha256")
            ),
            "bad hash",
        )
        check(
            item["sha256"] not in seen["derivative_sha256"]
            and item["derivative_sha256"] not in seen["sha256"],
            "reused file across representations",
        )
        check(
            re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", item["date"]) is not None,
            "imprecise date",
        )
        date.fromisoformat(item["date"])
        ancestry = {item["parent"], item["capture_id"]}
        check(ancestry.isdisjoint(origins), "reused capture ancestry")
        origins.update(ancestry)
        for k, bucket in seen.items():
            check(item[k] not in bucket, "reused " + k)
            bucket.add(item[k])
        # Group acquisition by side and wave. The same provider may supply
        # multiple teams. Require provider separation within an enrolled site.
        side = kind  # Absent-site stress captures also require distinct crews.
        for k in PARTITION_FIELDS:
            bucket = assigned[k]
            group = (site["wave"], side)
            check(bucket.setdefault(item[k], group) == group, "shared " + k)
        check(
            assigned["complex"].setdefault(item["complex"], site["id"]) == site["id"],
            "shared physical complex",
        )
        by_site[item["site"]].append(item)
    for sid, row in sites.items():
        pics = by_site[sid]
        check(len(pics) == 5, "incomplete site")
        check(len({i["address"] for i in pics}) == 1, "contradictory address")
        check(len({i["date"] for i in pics}) == 5, "reused capture day at site")
        check(len({i["complex"] for i in pics}) == 1, "inconsistent complex")
        check(len({i["angle"] for i in pics}) >= 3, "insufficient viewpoint diversity")
        check(len({i["provider"] for i in pics}) >= 2, "single provider")
        c = Counter(x["kind"] for x in pics)
        if row["role"] == "Enrolled":
            check(c == {"G": 3, "Q": 2}, "closed-set role allocation")
            check(
                not {x["provider"] for x in pics if x["kind"] == "G"}
                & {x["provider"] for x in pics if x["kind"] == "Q"},
                "provider crossed gallery and query",
            )
        else:
            check(c == {"Q": 2, "X": 3}, "open-set role allocation")
    return {
        "sites": len(sites),
        "geographic_groups": len(groups),
        "roles": dict(Counter(r["kind"] for r in items)),
    }
