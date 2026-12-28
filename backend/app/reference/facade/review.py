"""Independent human decisions, optimistic concurrency and subject-level deduplication."""

from typing import Literal

from pydantic import Field, StrictBool
from sqlalchemy import delete, select
from sqlalchemy.orm.exc import StaleDataError

from ...db import Building, Session
from .. import schema as s
from ..images import Mask, Photo, prepare
from ..registry import Access, digest, stable
from ..reviews import Change, apply
from ..storage import objects
from .intake import forget_keys, reserve_keys, sha
from .plan import TARGET
from .policy import Strict, lock


class Decision(Strict):
    action: Literal["privacy", "identity", "rights", "reject", "distinct", "duplicate"]
    revision: int = Field(ge=1)
    building_revision: int = Field(ge=1)
    reason: str = Field(min_length=8, max_length=400)
    derivative: str = Field(pattern=r"^[a-f0-9]{64}$")
    attested: StrictBool

    @property
    def role(self):
        return self.action if self.action in ("privacy", "rights") else "identity"


def invalidate(db, bid):
    site = db.scalar(select(s.FacadeSite).where(s.FacadeSite.building_id == bid))
    if not site:
        return
    site.checked_by = site.checked_at = None
    for item in db.scalars(
        select(s.FacadeItem).where(
            s.FacadeItem.site_id == site.id,
            s.FacadeItem.status.in_(("accepted", "pending", "held")),
        )
    ):
        reset(db, item, "identity_changed")


def reset(db, item, reason):
    image = db.get(s.Image, item.image_id)
    image.status = "pending"
    db.execute(delete(s.Embedding).where(s.Embedding.asset_id == image.asset_id))
    db.get(s.ImageAsset, image.asset_id).embedding_status = "pending"
    item.status = "held" if item.checks.get("related_families") else "pending"
    item.checks = {
        k: v
        for k, v in item.checks.items()
        if k not in ("privacy", "identity", "rights")
    }
    item.detail = reason
    task = db.scalar(
        select(s.Review).where(s.Review.signature == digest(["facade", item.id]))
    )
    if task:
        task.status = "facade_review"


def independent(db, item, image):
    """Only a single site may count a capture / parent / syndication chain."""
    access = Access(db)
    current = db.get(s.ImageAsset, image.asset_id)
    peers = []
    for other, im, asset in db.execute(
        select(s.FacadeItem, s.Image, s.ImageAsset)
        .join(s.Image, s.Image.id == s.FacadeItem.image_id)
        .join(s.ImageAsset, s.ImageAsset.id == s.Image.asset_id)
        .where(s.FacadeItem.id != item.id, s.FacadeItem.status == "accepted")
    ):
        if not access.permits(im, "store_image"):
            continue
        if (
            asset.family_id == current.family_id
            or any(
                item.provenance[k] == other.provenance[k]
                for k in ("syndication", "session")
            )
            or {item.provenance["parent"], item.provenance["capture"]}.intersection(
                (other.provenance["parent"], other.provenance["capture"])
            )
        ):
            raise ValueError("Shared origin")
        if (
            other.building_id == item.building_id
            and other.provenance["captured_on"] == item.provenance["captured_on"]
        ):
            raise ValueError("Shared capture date")
        if other.building_id == item.building_id:
            batch = db.get(s.FacadeBatch, other.batch_id)
            if access.permits(im, "evaluation" if batch.sealed else "machine_learning"):
                peers.append(other)
    kind = item.provenance["kind"]
    n = TARGET.archive_views if kind == "archive" else TARGET.field_views
    if sum(p.provenance["kind"] == kind for p in peers) >= n:
        raise ValueError("No unfilled assignments for this capture process")
    sealed = db.get(s.FacadeBatch, item.batch_id).sealed
    for peer in peers:
        if db.get(s.FacadeBatch, peer.batch_id).sealed != sealed:
            raise ValueError("Keep study and live subjects separate")
        if (
            sealed
            and peer.provenance["kind"] != kind
            and (
                peer.provider == item.provider
                or any(
                    peer.provenance[k] == item.provenance[k]
                    for k in ("photographer", "route", "campaign")
                )
            )
        ):
            raise ValueError("Independent crews and organizations required")
    if len(peers) + 1 == TARGET.views and (
        len({p.provenance["angle"] for p in [*peers, item]}) < 3
        or len({p.provider for p in [*peers, item]}) < 2
    ):
        raise ValueError("Incomplete coverage of angles or organizations")


def decide(db, iid, decision, actor):
    lock(db, "acquisition")
    item = db.get(s.FacadeItem, iid, with_for_update=True)
    if (
        not item
        or not item.image_id
        or item.status not in ("pending", "held", "accepted")
    ):
        raise ValueError("Item unavailable")
    image = db.get(s.Image, item.image_id)
    b = db.get(Building, item.building_id)
    asset = db.get(s.ImageAsset, image.asset_id)
    batch = db.get(s.FacadeBatch, item.batch_id)
    if (
        item.revision != decision.revision
        or b.revision != decision.building_revision
        or decision.derivative != asset.model_image.rsplit("/", 1)[1]
    ):
        raise StaleDataError()
    contract = db.get(s.FacadeContract, batch.contract_id)
    if not decision.attested or actor in (batch.approved_by, contract.approved_by):
        raise ValueError("Independent signed decision required")
    action = decision.action
    checks = item.checks.copy()
    if action != "reject" and not Access(db).permits(image, "review"):
        raise ValueError("Invalid review authority")
    if action in ("reject", "duplicate"):
        apply(
            db,
            b,
            Change(
                action="reject_image",
                revision=b.revision,
                reason=decision.reason,
                image_id=image.id,
            ),
            actor,
            controlled_id=iid,
        )
        item.status = "rejected" if action == "reject" else "duplicate"
        item.detail = "reviewed_" + action
    elif action == "distinct":
        if item.status != "held" or not checks.get("related_families"):
            raise ValueError("No disputed family")
        if not checks.get("privacy"):
            raise ValueError("Privacy review required")
        # Isolate a false positive without changing any other asset's family.
        fid = stable("family", asset.sha256)
        if not db.get(s.ImageFamily, fid):
            db.add(s.ImageFamily(id=fid, status="single", reason="reviewed_distinct"))
            db.flush()
        asset.family_id = fid
        checks["related_families"] = []
        item.status = "pending"
        item.detail = None
    else:
        if checks.get(action):
            raise ValueError("Already decided")
        if action != "privacy" and (not checks.get("privacy") or item.status == "held"):
            raise ValueError("Resolve privacy or duplicate review first")
        if action == "rights" and actor in (
            checks.get("identity"),
            checks.get("privacy"),
        ):
            raise ValueError("Rights reviewer must be independent")
        if action == "identity" and actor == checks.get("rights"):
            raise ValueError("Independent identification required")
        checks[action] = actor
        if all(checks.get(k) for k in ("identity", "privacy", "rights")):
            independent(db, item, image)
            apply(
                db,
                b,
                Change(
                    action="approve_image",
                    revision=b.revision,
                    reason=decision.reason,
                    image_id=image.id,
                ),
                actor,
                controlled_id=iid,
            )
            item.status = "accepted"
            item.detail = None
    item.checks = checks
    if item.status in ("accepted", "rejected", "duplicate"):
        task = db.scalar(
            select(s.Review).where(s.Review.signature == digest(["facade", iid]))
        )
        if task:
            task.status = "resolved"
    db.add(
        s.FacadeDecision(
            item_id=iid,
            revision=decision.revision,
            action=action,
            actor=actor,
            reason=decision.reason,
            derivative=decision.derivative,
        )
    )
    db.add(
        s.History(
            actor=actor,
            building_id=b.id,
            action="facade_" + action,
            reason=decision.reason,
            run_id=batch.run_id,
            after={"item": iid, "revision": decision.revision, "status": item.status},
        )
    )
    db.flush()
    return {
        "status": item.status,
        "revision": item.revision,
        "building_revision": b.revision,
    }


def remask(iid, revision, masks, reason, actor):
    """Add masks to an existing claim. Never replace the original or remove old masks."""
    if (
        not isinstance(masks, list)
        or len(masks) > 80
        or not 8 <= len(reason.strip()) <= 400
    ):
        raise ValueError("Additional masks and reason required")

    def state(db):
        item = db.get(s.FacadeItem, iid)
        if not item or item.revision != revision or not item.image_id:
            raise StaleDataError()
        im = db.get(s.Image, item.image_id)
        if not Access(db).permits(im, "derivatives") or item.status not in (
            "held",
            "pending",
            "accepted",
        ):
            raise ValueError("Not authorized")
        asset = db.get(s.ImageAsset, im.asset_id)
        if db.scalar(
            select(s.Image.id).where(s.Image.asset_id == asset.id, s.Image.id != im.id)
        ):
            raise ValueError("Shared derivative requires joint review")
        return item, im, asset

    with Session() as db:
        item, im, asset = state(db)
        additions = [*item.checks.get("required_masks", []), *masks]
        if not additions:
            raise ValueError("Additional masks required")
        photo = Photo(
            rights=im.rights,
            category="exterior_facade",
            masks=[*asset.mask_regions, *[Mask.model_validate(x) for x in additions]],
            detect_faces=False,
        )
    meta, model, thumb, attrs = prepare(objects().get(asset.original), photo)
    prefix = "sealed/" if asset.original.startswith("sealed/") else ""
    old = [asset.model_image, asset.thumbnail]
    keys = [prefix + "model/" + sha(model), prefix + "thumbnail/" + sha(thumb)]
    with Session.begin() as db:
        lock(db, "acquisition")
        state(db)
        reserve_keys(db, keys)
    objects().put(prefix + "model", model)
    objects().put(prefix + "thumbnail", thumb)
    with Session.begin() as db:
        lock(db, "acquisition")
        item, im, asset = state(db)
        reset(db, item, "mask_changed")
        asset.model_image, asset.thumbnail = keys
        asset.quality, asset.phash, asset.mask_regions = (
            meta["quality"],
            meta["phash"],
            meta["mask_regions"],
        )
        asset.embedding_status = "pending"
        im.visual_attributes = {**attrs, "facade_item": iid}
        item.checks = {
            **item.checks,
            "derivative": sha(model),
            "privacy_flags": meta["quality"]["flags"],
            "required_masks": [],
        }
        db.execute(delete(s.Embedding).where(s.Embedding.asset_id == asset.id))
        db.add(
            s.History(
                actor=actor,
                building_id=im.building_id,
                action="facade_mask",
                reason=reason,
                before={"derivative": old[0].split("/")[-1]},
                after={"derivative": sha(model)},
            )
        )
        reserve_keys(db, set(old) - set(keys))
        forget_keys(db, keys)
        db.flush()
        return {"status": item.status, "revision": item.revision}
