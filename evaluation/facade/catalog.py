"""Read only reviewed, permission-eligible sealed originals on the custodian host."""

from collections import Counter, defaultdict
from hashlib import sha256

from sqlalchemy import select

from app.db import Building, Session
from app.reference import schema as s
from app.reference.facade.plan import GEO, TARGET, key, selection
from app.reference.registry import Access

from .benchmark import fingerprint, require
from .split_check import WAVE_SIZES

# This is the study design, not an address list. Keep it out of the application.
ABSENT = {
    "Cerqueira César": (1, 1, 3, 9),
    "Itaim Bibi": (1, 1, 6, 17),
    "Jardim América": (0, 0, 0, 0),
    "Jardim Paulista": (2, 2, 7, 20),
    "Vila Nova Conceição": (1, 1, 4, 14),
}


def roster(db):
    """Freeze independent site roles before commissioning either capture process."""
    selected, _, groups = selection(db, True, include_lot=True)
    require(
        set(TARGET.areas) == set(ABSENT)
        and len(selected) == 250
        and TARGET.archive_views == 2
        and TARGET.field_views == 3,
        "scope or study design incomplete",
    )
    rows = []

    def order(s):
        return key("ftb-27-split-v1|" + s)

    for j, (wave, (total, missing)) in enumerate(WAVE_SIZES.items()):
        start = len(rows)
        for area, counts in ABSENT.items():
            allocation = defaultdict(list)
            for bid, (_, label, index) in selected.items():
                if label == area and index == j:
                    allocation[groups[bid]].append(bid)
            n = counts[j]
            adjacent = sorted(
                (g for g, bids in allocation.items() if len(bids) > 1), key=order
            )
            isolated = sorted(
                (g for g, bids in allocation.items() if len(bids) == 1), key=order
            )
            cut = (n + 1) // 2
            absent = set((adjacent[:cut] + isolated + adjacent[cut:])[:n])
            require(len(absent) == n, "incomplete geographic allocation")
            for group, bids in sorted(allocation.items()):
                for index, bid in enumerate(sorted(bids, key=order)):
                    rows.append(
                        {
                            "id": bid,
                            "area": area,
                            "group": group,
                            "selected": True,
                            "wave": wave,
                            "role": "Absent"
                            if index == 0 and group in absent
                            else "Enrolled",
                        }
                    )
        require(
            len(rows) - start == total
            and sum(r["role"] == "Absent" for r in rows[start:]) == missing,
            "inconsistent study configuration",
        )
    return rows


def included(wave):
    if wave == "Trial":
        return {"Trial"}
    if wave == "Development":
        return {"Trial", "Development"}
    return set(WAVE_SIZES)


def authority(db, access, item, im, asset):
    """Recheck the active grants, decisions and redacted bytes, independent of file labels."""
    batch = db.get(s.FacadeBatch, item.batch_id)
    site = db.get(s.FacadeSite, item.site_id)
    contract = db.get(s.FacadeContract, batch.contract_id)
    checks = item.checks
    proof = checks.get("derivative")
    require(
        item.status == "accepted"
        and batch.sealed
        and item.image_id == im.id
        and im.asset_id == asset.id
        and item.sha256 == asset.sha256
        and im.building_id == item.building_id == site.building_id
        and proof
        and asset.model_image == "sealed/model/" + proof
        and not checks.get("related_families")
        and access.permits(im, "evaluation"),
        "ineligible asset",
    )
    decisions = {
        d.action: d.actor
        for d in db.scalars(
            select(s.FacadeDecision)
            .where(
                s.FacadeDecision.item_id == item.id,
                s.FacadeDecision.derivative == proof,
            )
            .order_by(s.FacadeDecision.revision)
        )
    }
    for action in ("privacy", "identity", "rights"):
        require(
            checks.get(action)
            and checks[action] == decisions.get(action)
            and checks[action] not in (batch.approved_by, contract.approved_by),
            "missing independent review",
        )
    require(
        checks["rights"] not in (checks["identity"], checks["privacy"]),
        "shared approval",
    )
    return fingerprint(
        [
            item.binding,
            item.revision,
            item.schedule,
            item.checks,
            site.fingerprint,
            site.checked_at,
            im.rights,
            im.permission_id,
            batch.manifest_digest,
            batch.authorization_digest,
            contract.fingerprint,
            batch.permission_id,
            access.latest[im.source_id].id,
            asset.family_id,
        ]
    )


def make_row(db, access, role, item, im, asset):
    grant = authority(db, access, item, im, asset)
    b = db.get(Building, item.building_id)
    p = item.provenance
    kind = "Q" if p["kind"] == "archive" else "G" if role["role"] == "Enrolled" else "X"
    complexes = sorted(
        db.scalars(
            select(s.CondominiumMember.condominium_id).where(
                s.CondominiumMember.building_id == b.id
            )
        )
    )
    return {
        "site": b.id,
        "image": im.id,
        "kind": kind,
        "date": im.captured_on,
        "partition": role["wave"],
        "provider": item.provider,
        "complex": fingerprint(complexes or [b.id]),
        "category": im.category,
        "family": asset.family_id,
        "sha256": asset.sha256,
        "derivative_sha256": item.checks["derivative"],
        "grant": grant,
        "capture_id": p["capture"],
        "delivery": p["kind"],
        **{
            k: p[k]
            for k in (
                "photographer",
                "campaign",
                "route",
                "syndication",
                "parent",
                "angle",
                "session",
                "camera",
            )
        },
        "rights_current": True,
        "identity_review": True,
        "privacy_review": True,
        "separate_review": True,
        "background_review": p["visible_neighbors"]
        or bool(item.checks.get("alternatives")),
        "verified": b.status == "verified"
        and b.address_status == "verified"
        and bool(b.address_key),
        "address": fingerprint(b.address_key),
        "subject": [b.latitude, b.longitude],
        "fee_cents": item.schedule.get("fee_cents", 0),
    }


def inventory(db, plan, wave):
    sites = {s["id"]: s for s in plan if s["selected"] and s["wave"] in included(wave)}
    access = Access(db)
    rows = []
    for item, im, asset in db.execute(
        select(s.FacadeItem, s.Image, s.ImageAsset)
        .join(s.Image, s.FacadeItem.image_id == s.Image.id)
        .join(s.ImageAsset, s.Image.asset_id == s.ImageAsset.id)
        .join(s.FacadeBatch, s.FacadeBatch.id == s.FacadeItem.batch_id)
        .where(
            s.FacadeItem.status == "accepted",
            s.FacadeBatch.sealed.is_(True),
            s.FacadeItem.building_id.in_(sites),
        )
    ):
        rows.append(make_row(db, access, sites[item.building_id], item, im, asset))
    return sorted(rows, key=lambda r: r["image"])


def isolated(db, plan, rows, wave):
    """Reject other photos of sealed identities and shared content in live galleries."""
    gallery = {r["family"] for r in rows}
    protected = {r["id"] for r in plan if r["selected"] and r["wave"] in included(wave)}
    ids = {r["image"] for r in rows}
    for im, asset in db.execute(select(s.Image, s.ImageAsset).join(s.ImageAsset)):
        if im.id in ids or im.status == "rejected":
            continue
        require(
            asset.family_id not in gallery
            and (im.building_id not in protected or im.category == "aerial_view"),
            "off-list ground-level reference or shared image family",
        )
    if gallery:
        require(
            not db.scalar(
                select(s.Embedding.asset_id)
                .join(s.ImageAsset)
                .where(s.ImageAsset.family_id.in_(gallery))
            ),
            "sealed asset present in live index",
        )


def read_derivative(row):
    from app.reference.storage import objects

    def approved():
        with Session() as db:
            item = db.scalar(
                select(s.FacadeItem).where(s.FacadeItem.image_id == row["image"])
            )
            require(item is not None, "missing sealed asset")
            im = db.get(s.Image, item.image_id)
            asset = db.get(s.ImageAsset, im.asset_id)
            require(
                authority(db, Access(db), item, im, asset) == row["grant"],
                "grant changed",
            )
            return asset.model_image

    path = approved()
    blob = objects().get(path, limit=16 * 1024 * 1024)
    require(
        sha256(blob).hexdigest() == row["derivative_sha256"] and path == approved(),
        "derivative changed",
    )
    return blob


def readiness(db, wave):
    plan = roster(db)
    rows = inventory(db, plan, wave)
    wanted = [r for r in plan if r["wave"] in included(wave)]
    n = Counter(r["site"] for r in rows)
    return {
        "wave": wave,
        "sites_required": len(wanted),
        "geographic_groups": len({r["group"] for r in wanted}),
        "in_scope": GEO.id,
        "photos_required": 5 * len(wanted),
        "eligible_originals": len(rows),
        "sites_with_five": sum(v == 5 for v in n.values()),
        "blind_neighborhoods_without_support": [
            a
            for a in TARGET.areas
            if not any(r["area"] == a and r["wave"] == "Blind" for r in plan)
        ],
        "next": "review_manifest"
        if len(wanted) == sum(v == 5 for v in n.values())
        else "acquisition",
    }
