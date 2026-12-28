"""Expire or withdraw storage grants without deleting shared content still in use."""

import time
from collections import Counter

from sqlalchemy import delete, select

from ..db import Session
from . import schema as s
from .facade.policy import lock
from .registry import ORTHOPHOTO_MANIFESTS, Access, current_grant, digest, valid_grant
from .storage import objects


def revoke(code):
    with Session.begin() as db:
        source, current = current_grant(db, code)
        if not current.store_image:
            raise ValueError("Expected an image source")
        current.revoked_at = time.time()
        return {"source": code, "revoked": current.version}


def purge(apply=False):
    counts = Counter()
    keys = set()
    keep = set()
    with Session.begin() as db:
        if apply:
            lock(db, "acquisition")
        keys.update(db.scalars(select(s.ObjectCleanup.key)))
        if db.scalar(
            select(s.FacadeItem.id).where(
                s.FacadeItem.status == "processing", s.FacadeItem.next_try > time.time()
            )
        ):
            raise ValueError("Finish active intake before cleanup")
        access = Access(db)
        retained = set()
        ml = set()
        removed = set()
        for im in db.scalars(select(s.Image)):
            if access.permits(im, "store_image") and im.status != "rejected":
                retained.add(im.asset_id)
                if access.permits(im, "machine_learning") and im.status in (
                    "approved",
                    "georeferenced",
                ):
                    ml.add(im.asset_id)
                continue
            counts["withdrawn"] += 1
            removed.add(im.id)
            if apply:
                db.add(
                    s.History(
                        building_id=im.building_id,
                        action="withdraw_image",
                        actor="maintenance",
                        reason="expired, rejected or withdrawn",
                        before={"image_id": im.id, "record": im.record_id},
                    )
                )
                item_id = access.facade_id(im)
                if item_id:
                    item = db.get(s.FacadeItem, item_id)
                    item.status = "purged"
                    item.provenance = {}
                    item.checks = {
                        "reserved_cents": item.checks.get("reserved_cents", 0)
                    }
                    item.schedule = {}
                    task = db.scalar(
                        select(s.Review).where(
                            s.Review.signature == digest(["facade", item_id])
                        )
                    )
                    if task:
                        task.status = "withdrawn"
                db.delete(im)
        if apply and removed:
            for task in db.scalars(
                select(s.Review).where(
                    s.Review.kind == "image", s.Review.status == "open"
                )
            ):
                if task.details.get("image_id") in removed:
                    task.status = "withdrawn"
            db.flush()
        for asset in db.scalars(select(s.ImageAsset)):
            if asset.id not in ml and apply:
                db.execute(delete(s.Embedding).where(s.Embedding.asset_id == asset.id))
                asset.embedding_status = "restricted"
            if asset.id in retained:
                keep.update((asset.thumbnail, asset.original, asset.model_image))
            else:
                keys.update((asset.thumbnail, asset.original, asset.model_image))
                counts["orphan_assets"] += 1
                if apply:
                    db.delete(asset)
        for source, manifest in ORTHOPHOTO_MANIFESTS.items():
            if source not in access.latest or valid_grant(access.latest[source]):
                continue
            import json

            from .geography import REFERENCE_DATA

            keys.update(
                "orthophoto/" + v["sha256"]
                for v in json.loads((REFERENCE_DATA / manifest).read_text()).values()
            )
        if apply:
            from .facade.intake import forget_keys, reserve_keys

            reserve_keys(db, keys - keep)
            forget_keys(db, keep)
    if apply:
        for key in keys - keep:
            try:
                objects().delete(key)
            except Exception:
                # Object providers have different transient errors. Persist no vendor response.
                counts["retry_objects"] += 1
                with Session.begin() as db:
                    job = db.scalar(
                        select(s.ObjectCleanup).where(s.ObjectCleanup.key == key)
                    )
                    if job:
                        job.attempts += 1
            else:
                with Session.begin() as db:
                    forget_keys(db, [key])
    return {"applied": apply, **counts, "objects": len(keys - keep)}
