"""Coverage of independent, authorized originals. Never expose benchmark roles."""

import json
import os
from collections import Counter, defaultdict

from sqlalchemy import select

from ...db import Building
from .. import schema as s
from ..catalog import project_building
from ..registry import Access, valid_grant
from ..vision import active_model
from .intake import budget_cents, reserved
from .plan import TARGET, eligible, plan
from .policy import current

STAGES = (
    "leads",
    "authorized",
    "downloaded",
    "rejected",
    "duplicate",
    "blocked",
    "pending",
    "accepted",
    "evaluation_only",
    "live",
    "indexed",
    "expired",
    "withdrawn",
    "failed",
    "queued",
    "complete",
    "checked",
    "sites",
    "remaining",
    "reserved_cents",
)


def inventory(db):
    access = Access(db)
    counts = {area: Counter({k: 0 for k in STAGES}) for area in TARGET.areas}
    results = []
    rows = defaultdict(list)
    model = active_model(db)
    indexed = (
        set(
            db.scalars(
                select(s.Embedding.asset_id).where(s.Embedding.model_id == model.id)
            )
        )
        if model
        else set()
    )
    leads = defaultdict(set)
    if (
        valid_grant(access.latest.get("commons"))
        and access.latest["commons"].external_links
    ):
        for bid, url in db.execute(
            select(s.ExternalReference.building_id, s.ExternalReference.url).where(
                s.ExternalReference.kind == "nearby_photo",
                s.ExternalReference.status != "superseded",
            )
        ):
            leads[bid].add(url)
    for item, batch, contract in db.execute(
        select(s.FacadeItem, s.FacadeBatch, s.FacadeContract)
        .join_from(s.FacadeItem, s.FacadeBatch)
        .join_from(s.FacadeBatch, s.FacadeContract)
        .order_by(s.FacadeItem.created_at, s.FacadeItem.id)
    ):
        rows[item.site_id].append((item, batch, contract))
    for site, b in db.execute(
        select(s.FacadeSite, Building)
        .join(Building)
        .where(s.FacadeSite.active)
        .order_by(s.FacadeSite.area, Building.address_key)
    ):
        count = counts[site.area]
        checked = eligible(db, site, b)
        count["sites"] += 1
        count["checked"] += int(checked)
        count["leads"] += len(leads[b.id])
        providers = set()
        angles = set()
        views = Counter()
        waiting = Counter()
        for item, batch, contract in rows[site.id]:
            status = item.status
            if status not in ("blocked", "duplicate", "purged"):
                count["reserved_cents"] += item.schedule.get("fee_cents", 0)
            if item.record_id:
                count["downloaded"] += 1
            image = db.get(s.Image, item.image_id) if item.image_id else None
            if status in (
                "withdrawn",
                "purged",
                "rejected",
                "duplicate",
                "failed",
                "blocked",
            ):
                count["withdrawn" if status == "purged" else status] += 1
                continue
            if (
                contract.revoked_at
                or not current(contract.terms, item.schedule)
                or not valid_grant(access.grants.get(batch.permission_id))
                or not valid_grant(access.latest.get(contract.source_id))
                or (image and not access.permits(image, "store_image"))
            ):
                count["expired"] += 1
                continue
            count["authorized"] += 1
            if status == "held":
                count["duplicate"] += 1
            if status in ("queued", "retry", "processing", "pending", "held"):
                count["pending" if image else "queued"] += 1
                waiting[item.provenance["kind"]] += 1
                continue
            if (
                status != "accepted"
                or not image
                or not access.permits(
                    image, "evaluation" if batch.sealed else "machine_learning"
                )
            ):
                count["blocked"] += 1
                continue
            views[item.provenance["kind"]] += 1
            providers.add(item.provider)
            angles.add(item.provenance["angle"])
            count["accepted"] += 1
            count["evaluation_only" if batch.sealed else "live"] += 1
            count["indexed"] += int(image.asset_id in indexed and not batch.sealed)
        missing = {
            kind: max(0, n - views[kind])
            for kind, n in (
                ("archive", TARGET.archive_views),
                ("field", TARGET.field_views),
            )
        }
        is_complete = (
            checked
            and not any(missing.values())
            and len(providers) >= 2
            and len(angles) >= 3
        )
        count["complete"] += int(is_complete)
        count["remaining"] += sum(missing.values())
        data = project_building(b)
        results.append(
            {
                "task_id": site.id,
                "building_id": b.id,
                "name": data["name"],
                "address": data["exact_address"],
                "area": site.area,
                "latitude": b.latitude,
                "longitude": b.longitude,
                "revision": b.revision,
                "checked": checked,
                "trial": site.trial,
                "complete": is_complete,
                "flags": b.payload.get("quality_flags", []),
                "accepted": sum(views.values()),
                "suppliers": len(providers),
                "perspectives": len(angles),
                "missing": missing,
                "available": {
                    kind: max(0, n - waiting[kind]) for kind, n in missing.items()
                },
            }
        )
    return results, counts


def trial_complete(db):
    sites, _ = inventory(db)
    return Counter(
        row["area"] for row in sites if row["trial"] and row["complete"]
    ) == Counter(TARGET.quotas())


def coverage(db):
    sites, by_area = inventory(db)
    totals = Counter({k: 0 for k in STAGES})
    for c in by_area.values():
        totals.update(c)
    total = reserved(db)
    totals["reserved_cents"] = total
    preview = plan(db) if not sites else None
    return {
        "totals": dict(totals),
        "by_area": by_area,
        "sites": sites,
        "trial_goals": TARGET.quotas(),
        "full_goals": TARGET.quotas(True),
        "trial_preview": preview,
        "views": TARGET.views,
        "budget_cents": budget_cents(),
        "cents_per_accepted": round(total / totals["accepted"], 2)
        if totals["accepted"]
        else None,
        "expansion_ready": Counter(
            r["area"] for r in sites if r["complete"] and r["trial"]
        )
        == Counter(TARGET.quotas()),
    }


def export_tasks(db, kind, window, path=None):
    """No provider contact. Export only confirmed public entrance data and unmet slots."""
    if kind not in ("archive", "field") or not window or len(window) > 100:
        raise ValueError("Specify delivery window")
    rows, _ = inventory(db)
    out = []
    for r in rows:
        n = r["available"][kind]
        if not r["checked"] or not n or not r["address"]:
            continue
        out.append(
            {
                "task_id": r["task_id"],
                "name": r["name"],
                "entrance": r["address"],
                "latitude": round(r["latitude"], 5),
                "longitude": round(r["longitude"], 5),
                "location_precision": "approximate",
                "views": n,
                "perspectives": ["frontal", "oblíqua esquerda", "oblíqua direita"][:n]
                if kind == "field"
                else ["fachada em dias distintos"],
                "window": window,
            }
        )
    if path:
        with os.fdopen(
            os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600),
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    return {
        "exported": bool(path),
        "eligible_sites": len(out),
        "slots": sum(v["views"] for v in out),
    }
