"""Resumable local delivery. Claims are durable before any photo is opened."""

import hashlib
import os
import random
import stat
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import cv2
import httpx
from PIL import Image as PILImage
from PIL import UnidentifiedImageError
from sqlalchemy import delete, func, select
from sqlalchemy.orm.exc import StaleDataError

from ... import media
from ...config import MAX_BYTES
from ...db import Building, Session
from .. import schema as s
from ..images import Mask, add_image, prepare
from ..registry import Access, current_grant, digest, stable
from ..storage import objects
from .plan import eligible, location
from .policy import Authorization, Manifest, Schedule, Terms, check_file, lock

MAX_BATCH_BYTES = 512 * 1024 * 1024
MAX_ATTEMPTS = 3
LEASE_SECONDS = 300
TERMINAL = {"withdrawn", "purged", "rejected", "blocked", "failed", "duplicate"}


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def file_bytes(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("invalid_manifest")
    with path.open("rb") as f:
        content = f.read(limit + 1)
    if len(content) > limit:
        raise ValueError("oversize_manifest")
    return content


def read_local(root, filename, limit):
    """Open every component below a trusted root without following symlinks, including races."""
    if not filename or "\\" in filename or ":" in filename or "\x00" in filename:
        raise ValueError("invalid_file")
    parts = PurePosixPath(filename).parts
    if (
        not parts
        or parts[0] == "/"
        or ".." in parts
        or PurePosixPath(filename).is_absolute()
        or len(parts) > 20
    ):
        raise ValueError("invalid_file")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(root, flags | os.O_DIRECTORY)
    try:
        for i, part in enumerate(parts):
            child = os.open(
                part,
                flags if i == len(parts) - 1 else flags | os.O_DIRECTORY,
                dir_fd=fd,
            )
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError("invalid_file")
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(limit + 1)
        if len(data) > limit:
            raise ValueError("oversize")
        return data
    finally:
        os.close(fd)


def budget_cents():
    return max(
        0, min(1_000_000_000, int(os.getenv("REFERENCE_FACADE_BUDGET_CENTS", "0")))
    )


def reserved(db):
    return int(db.scalar(select(func.sum(s.FacadeBatch.reserved_cents))) or 0)


def item_key(provider, v):
    return stable("facade-item", provider, v.external_id, v.revision)


def provenance(v):
    return v.model_dump(mode="json", exclude={"file", "masks"})


def assignment(db, v):
    site = db.get(s.FacadeSite, v.task_id)
    b = db.get(Building, site.building_id) if site else None
    if not eligible(db, site, b):
        raise ValueError("unchecked_site")
    return site, b


def reason(exc):
    text = str(exc)
    if text in {
        "unchecked_site",
        "expired_or_unproven",
        "incomplete_authority",
        "insufficient_file_grant",
        "source_mismatch",
        "excess_purpose",
        "license_review_required",
        "entrance_mismatch",
        "tower_mismatch",
        "camera_too_far",
        "invalid_file",
        "oversize",
        "hash_mismatch",
        "contract_revoked",
        "duplicate_original",
        "license_drift",
        "origin_conflict",
        "acquisition_authority_changed",
        "source_disabled",
        "privacy_conflict",
        "missing_credentials",
        "file_limit",
        "network_disabled",
        "grant_changed",
        "invalid_binding",
        "restricted_source",
    }:
        return text
    return "invalid_input_or_permission"


def stronger_masks(db, existing, delivery, actor):
    """A newly authorized copy can add protection but cannot relax any old mask."""
    if not delivery.masks:
        return
    extra = list(existing.checks.get("required_masks", []))
    masks = existing.checks.get("submitted_masks", []) + extra
    if existing.image_id:
        image = db.get(s.Image, existing.image_id)
        masks = db.get(s.ImageAsset, image.asset_id).mask_regions + extra
    changed = False
    for region in delivery.masks:
        if not any(
            m["left"] <= region.left
            and m["top"] <= region.top
            and m["right"] >= region.right
            and m["bottom"] >= region.bottom
            for m in masks
        ):
            extra.append(region.model_dump())
            changed = True
    if not changed:
        return
    if existing.image_id:
        from .review import reset

        reset(db, existing, "privacy_conflict")
    elif existing.status == "processing":
        # Prevent publication by a worker that decoded under a previous mask.
        existing.lease = None
        existing.next_try = 0
        existing.status = "retry"
    existing.checks = {**existing.checks, "required_masks": extra}
    db.add(
        s.History(
            building_id=existing.building_id,
            actor=actor,
            action="facade_privacy_hold",
            reason="An approved delivery requires stronger masks",
        )
    )


def register_batch(db, manifest, md, approval, ad, actor, apply):
    terms = approval.terms
    if (
        approval.manifest_sha256 != md
        or terms.provider != manifest.provider
        or set(approval.files) != {v.external_id for v in manifest.items}
    ):
        raise ValueError("Authorization does not cover this exact manifest")
    if apply:
        if not actor:
            raise PermissionError("Registrar required")
        lock(db, "acquisition")
    batch_id = stable("facade-batch", md)
    existing = db.get(s.FacadeBatch, batch_id)
    if existing:
        if existing.authorization_digest != ad:
            raise ValueError("Conflicting authorization revision")
        return {
            "batch_id": batch_id,
            "existing": True,
            "reserved_cents": existing.reserved_cents,
        }
    _, grant = current_grant(db, terms.source_id)
    cid = stable("facade-contract", terms.provider, terms.reference, terms.version)
    c = db.get(s.FacadeContract, cid)
    contract_data = terms.model_dump(mode="json")
    fingerprint = digest(contract_data)
    if c and (c.revoked_at or c.fingerprint != fingerprint):
        raise ValueError("Revoked or conflicting contract")
    rows = []
    amount = 0
    seen = {}
    totals = Counter()
    for v in manifest.items:
        item_id = item_key(manifest.provider, v)
        schedule = approval.files[v.external_id]
        if db.get(s.FacadeItem, item_id):
            raise ValueError(
                "Existing media revision. Resume the original batch or submit a new revision"
            )
        site = db.get(s.FacadeSite, v.task_id)
        if not site:
            raise ValueError("Unknown task")
        detail = None
        checks = {}
        status = "queued"
        try:
            check_file(db, v, terms, schedule, approval.sealed, grant.id)
            site, b = assignment(db, v)
            checks = {
                **location(db, b, v),
                "site_fingerprint": site.fingerprint,
                "submitted_masks": [m.model_dump() for m in v.masks],
            }
            origin = seen.get(v.sha256) or db.scalar(
                select(s.FacadeItem).where(
                    s.FacadeItem.sha256 == v.sha256,
                    s.FacadeItem.status.in_(
                        ("queued", "retry", "processing", "pending", "held", "accepted")
                    ),
                )
            )
            if origin or db.scalar(
                select(s.ImageAsset.id).where(s.ImageAsset.sha256 == v.sha256)
            ):
                status, detail = "duplicate", "duplicate_original"
                if apply and origin:
                    stronger_masks(db, origin, v, actor)
            elif db.scalar(
                select(s.FacadeItem.id).where(
                    s.FacadeItem.sha256 == v.sha256,
                    s.FacadeItem.status.in_(("withdrawn", "rejected", "purged")),
                )
            ):
                raise ValueError("origin_conflict")
            else:
                checks["reserved_cents"] = schedule.fee_cents
                amount += schedule.fee_cents
        except ValueError as e:
            status, detail = "blocked", reason(e)
        totals[status] += 1
        rows.append(
            s.FacadeItem(
                id=item_id,
                provider=terms.provider,
                external_id=v.external_id,
                upstream_revision=v.revision,
                batch_id=batch_id,
                site_id=v.task_id,
                building_id=site.building_id,
                binding=digest(
                    [site.building_id, site.fingerprint, v.model_dump(mode="json")]
                ),
                sha256=v.sha256,
                provenance=provenance(v),
                schedule=schedule.model_dump(mode="json"),
                checks=checks,
                status=status,
                detail=detail,
            )
        )
        if status == "queued":
            seen[v.sha256] = rows[-1]
    over = reserved(db) + amount > budget_cents()
    if apply:
        if over:
            raise ValueError("Acquisition ceiling exceeded")
        if not c:
            db.add(
                s.FacadeContract(
                    id=cid,
                    provider=terms.provider,
                    reference=terms.reference,
                    version=terms.version,
                    source_id=terms.source_id,
                    terms=contract_data,
                    fingerprint=fingerprint,
                    approved_by=actor,
                )
            )
        run = s.Run(
            kind="facade",
            fingerprint=md,
            status="queued" if totals["queued"] else "completed",
            counts=dict(totals),
        )
        db.add(run)
        db.flush()
        db.add(
            s.FacadeBatch(
                id=batch_id,
                run_id=run.id,
                contract_id=cid,
                permission_id=grant.id,
                manifest_digest=md,
                authorization_digest=ad,
                approved_by=actor,
                sealed=approval.sealed,
                reserved_cents=amount,
            )
        )
        db.flush()
        db.add_all(rows)
        db.flush()
    return {
        "batch_id": batch_id,
        "existing": False,
        "reserved_cents": amount,
        "over_budget": over,
        "preflight": dict(totals),
    }


def precheck(db, item, v):
    if not item or item.status != "processing" or item.next_try < time.time():
        raise ValueError("invalid_binding")
    site, b = assignment(db, v)
    if (
        item.building_id != b.id
        or item.site_id != site.id
        or item.binding != digest([b.id, site.fingerprint, v.model_dump(mode="json")])
    ):
        raise ValueError("invalid_binding")
    batch = db.get(s.FacadeBatch, item.batch_id)
    contract = db.get(s.FacadeContract, batch.contract_id)
    if contract.revoked_at:
        raise ValueError("contract_revoked")
    if reserved(db) > budget_cents():
        raise ValueError("grant_changed")
    sch = Schedule.model_validate(item.schedule)
    photo = check_file(
        db,
        v,
        Terms.model_validate(contract.terms),
        sch,
        batch.sealed,
        batch.permission_id,
    )
    if item.checks.get("required_masks"):
        photo.masks.extend(
            Mask.model_validate(m) for m in item.checks["required_masks"]
        )
        if len(photo.masks) > 80:
            raise ValueError("privacy_conflict")
    return photo, batch


def claim(iid, v):
    with Session.begin() as db:
        lock(db, "acquisition")
        item = db.get(s.FacadeItem, iid)
        if (
            item.status not in ("queued", "processing", "retry")
            or item.next_try > time.time()
        ):
            return None
        if item.attempts >= MAX_ATTEMPTS:
            item.status = "failed"
            item.detail = "attempt_limit"
            return None
        item.status = "processing"
        item.lease = s.uuid4()
        item.attempts += 1
        item.next_try = time.time() + LEASE_SECONDS
        item.detail = None
        try:
            photo, batch = precheck(db, item, v)
        except ValueError as exc:
            item.status = "blocked"
            item.detail = reason(exc)
            item.lease = None
            return None
        return item.lease, photo, batch.sealed


def held_item(db, iid, lease, v):
    item = db.get(s.FacadeItem, iid)
    if not item or item.lease != lease:
        raise ValueError("grant_changed")
    photo, batch = precheck(db, item, v)
    return item, photo, batch


def retry(iid, lease, code, delay=None):
    with Session.begin() as db:
        item = db.get(s.FacadeItem, iid, with_for_update=True)
        if not item or item.lease != lease:
            return
        item.lease = None
        item.detail = code
        item.status = (
            "blocked"
            if delay is None
            else "failed"
            if item.attempts >= MAX_ATTEMPTS
            else "retry"
        )
        if code == "duplicate_original":
            item.status = "duplicate"
        item.next_try = time.time() + max(
            delay or 0, 2**item.attempts + random.uniform(0, 1)
        )


@dataclass
class Staged:
    item_id: str
    prepared: tuple
    keys: dict
    family_id: str | None


def candidates(db):
    access = Access(db)
    # Include other sites even when pHash disagrees. A crop can change every bit.
    from .policy import preload

    refs = {}
    rows = db.execute(
        select(s.Image, s.ImageAsset)
        .join(s.ImageAsset)
        .where(
            s.Image.status != "rejected",
            s.Image.perspective.in_(("building", "common")),
        )
    ).all()
    preload(access, (im for im, _ in rows))
    for im, asset in rows:
        if access.permits(im, "derivatives"):
            refs[asset.id] = (asset.family_id, asset.thumbnail, im.id)
    return refs


def compare_copies(thumb, refs, deadline):
    matches = set()
    from .policy import preload

    # No unbounded cache of private image descriptors. Revalidate small pages
    # immediately before reading and recheck the full snapshot before commit.
    entries = list(refs.values())
    prepared = media.comparison_input(thumb)
    for start in range(0, len(entries), 16):
        page = entries[start : start + 16]
        if time.monotonic() > deadline:
            raise TimeoutError()
        with Session() as db:
            access = Access(db)
            images = list(
                db.scalars(select(s.Image).where(s.Image.id.in_([e[2] for e in page])))
            )
            preload(access, images)
            if len(page) != len(images) or any(
                not access.permits(im, "derivatives") for im in images
            ):
                raise OSError("Comparison scope changed")
        for family, path, _ in page:
            if time.monotonic() > deadline:
                raise TimeoutError()
            if media.compare(thumb, objects().get(path), prepared=prepared) >= 0.76:
                matches.add(family)
    return matches


def reserve_keys(db, keys):
    for key in keys:
        if not db.scalar(select(s.ObjectCleanup.id).where(s.ObjectCleanup.key == key)):
            db.add(s.ObjectCleanup(key=key))
    db.flush()


def forget_keys(db, keys):
    db.execute(delete(s.ObjectCleanup).where(s.ObjectCleanup.key.in_(list(keys))))


def persist(iid, v, lease, photo, sealed, data, deadline):
    if sha(data) != v.sha256:
        raise ValueError("hash_mismatch")
    with Session() as db:
        held_item(db, iid, lease, v)
        refs = candidates(db)
    prepared = prepare(data, photo)
    meta, model, thumb, _ = prepared
    copies = compare_copies(thumb, refs, deadline)
    prefix = "sealed/" if sealed else ""
    parts = {"original": data, "model": model, "thumbnail": thumb}
    keys = {kind: prefix + kind + "/" + sha(blob) for kind, blob in parts.items()}
    with Session.begin() as db:
        lock(db, "acquisition")
        held_item(db, iid, lease, v)
        reserve_keys(db, keys.values())
    # The committed cleanup queue also covers process death between object writes.
    for kind, blob in parts.items():
        if time.monotonic() > deadline:
            raise TimeoutError()
        if objects().put(prefix + kind, blob) != keys[kind]:
            raise ValueError("hash_mismatch")
    with Session.begin() as db:
        lock(db, "acquisition")
        item, photo, batch = held_item(db, iid, lease, v)
        if time.monotonic() > deadline:
            raise TimeoutError()
        if db.scalar(select(s.ImageAsset.id).where(s.ImageAsset.sha256 == item.sha256)):
            raise ValueError("duplicate_original")
        if refs != candidates(db):
            raise OSError("Concurrent catalog change")
        # Suspected copies cannot contribute to coverage pending a separate review.
        staged = Staged(iid, prepared, keys, min(copies) if copies else None)
        image_id, created = add_image(
            db,
            item.building_id,
            data,
            photo,
            run=db.get(s.Run, batch.run_id),
            managed=staged,
        )
        if not created:
            raise ValueError("duplicate_original")
        im = db.get(s.Image, image_id)
        item.image_id = im.id
        item.record_id = im.record_id
        item.status = "held" if copies else "pending"
        item.detail = "copy_review" if copies else None
        item.lease = None
        item.next_try = 0
        flags = meta["quality"]["flags"][:]
        if min(meta["width"], meta["height"]) < 1080:
            flags.append("short_edge")
        if v.visible_neighbors:
            flags.append("check_neighbors")
        item.checks = {
            **item.checks,
            "privacy_flags": flags,
            "required_masks": [],
            "related_families": sorted(copies),
            "derivative": keys["model"].rsplit("/", 1)[-1],
        }
        db.add(
            s.Review(
                building_id=item.building_id,
                kind="facade",
                signature=digest(["facade", iid]),
                status="facade_review",
                details={"item_id": iid},
            )
        )
        forget_keys(db, keys.values())


def summary(db, batch, write=False):
    counts = dict(
        db.execute(
            select(s.FacadeItem.status, func.count())
            .where(s.FacadeItem.batch_id == batch.id)
            .group_by(s.FacadeItem.status)
        ).all()
    )
    status = (
        "in_progress"
        if any(k in counts for k in ("queued", "processing", "retry"))
        else "completed"
    )
    if write:
        run = db.get(s.Run, batch.run_id)
        run.status = status
        run.counts = counts
    return {
        "batch_id": batch.id,
        "contract_id": batch.contract_id,
        "status": status,
        "counts": counts,
    }


def resume(
    root, manifest, md, *, apply=False, limit=25, seconds=120, network=False, actor=None
):
    if not 1 <= limit <= 250 or not 1 <= seconds <= 240:
        raise ValueError("Invalid job bounds")
    batch_id = stable("facade-batch", md)
    with Session() as db:
        batch = db.get(s.FacadeBatch, batch_id)
        if not batch:
            raise ValueError("Unknown delivery digest")
        if not apply:
            return summary(db, batch)
        if not actor:
            raise PermissionError("Registrar required")
    from ..commons import Commons, CommonsBusy

    deadline = time.monotonic() + seconds
    consumed = attempted = 0
    client = None
    for v in manifest.items:
        if (
            attempted >= limit
            or time.monotonic() >= deadline
            or consumed + MAX_BYTES > MAX_BATCH_BYTES
        ):
            break
        if v.origin == "commons" and not network:
            continue
        iid = item_key(manifest.provider, v)
        work = claim(iid, v)
        if not work:
            continue
        lease, photo, sealed = work
        attempted += 1
        try:
            if v.origin == "commons":
                client = client or Commons(max_requests=limit * 2, deadline=deadline)

                def authorize(iid=iid, lease=lease, v=v):
                    with Session() as db:
                        held_item(db, iid, lease, v)

                data = client.reviewed_bytes(v.page_id, photo, v.license_url, authorize)
            elif v.file.startswith("object:"):
                key = v.file.removeprefix("object:")
                if key != "original/" + v.sha256:
                    raise ValueError("invalid_file")
                data = objects().get(key, limit=MAX_BYTES)
            else:
                data = read_local(root, v.file, MAX_BYTES)
            consumed += len(data)
            persist(iid, v, lease, photo, sealed, data, deadline)
        except (PILImage.DecompressionBombError, UnidentifiedImageError, cv2.error):
            retry(iid, lease, "invalid_file")
        except (ValueError, SyntaxError, OverflowError, TypeError) as exc:
            retry(iid, lease, reason(exc))
        except (
            FileNotFoundError,
            NotADirectoryError,
            IsADirectoryError,
            PermissionError,
        ):
            retry(iid, lease, "unavailable_file", 5)
        except CommonsBusy as exc:
            retry(iid, lease, "provider_unavailable", exc.delay)
            break
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            retry(
                iid,
                lease,
                "provider_unavailable",
                60 if code == 429 or code >= 500 else None,
            )
            break
        except (OSError, httpx.HTTPError, StaleDataError):
            retry(iid, lease, "storage_or_network", 5)
            if v.origin == "commons":
                break
    with Session.begin() as db:
        return {
            **summary(db, db.get(s.FacadeBatch, batch_id), True),
            "attempted": attempted,
            "bytes": consumed,
        }


def ingest(
    path,
    authorization=None,
    *,
    approved_sha256=None,
    apply=False,
    actor=None,
    network=False,
    limit=25,
    seconds=120,
):
    if not 1 <= limit <= 250 or not 1 <= seconds <= 240:
        raise ValueError("Invalid job bounds")
    if apply and network and os.getenv("REFERENCE_FACADE_NETWORK") != "1":
        raise ValueError("Network disabled")
    raw = file_bytes(Path(path), 4 * 1024**2)
    manifest = Manifest.model_validate_json(raw)
    md = sha(raw)
    result = {}
    if authorization:
        raw_auth = file_bytes(Path(authorization), 4 * 1024**2)
        ad = sha(raw_auth)
        if apply and ad != approved_sha256:
            raise ValueError("Independent authorization digest required")
        auth = Authorization.model_validate_json(raw_auth)
        with Session.begin() as db:
            result = register_batch(db, manifest, md, auth, ad, actor, apply)
        if not apply:
            return {**result, "applied": False}
    return {
        **result,
        **resume(
            Path(path).parent,
            manifest,
            md,
            apply=apply,
            limit=limit,
            seconds=seconds,
            network=network,
            actor=actor,
        ),
        "applied": apply,
    }
