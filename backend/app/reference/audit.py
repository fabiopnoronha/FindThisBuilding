"""Read-only checks for a restored reference catalog and its external objects."""

from collections import Counter

import numpy as np
from sqlalchemy import select

from . import schema as s
from .images import PERSPECTIVES, SEARCHABLE
from .registry import ORTHOPHOTO_MANIFESTS, Access, digest
from .storage import KEY, objects


def inspect_catalog(db, verify_objects=False):
    """Do not expose customer data, paths or credentials in diagnostic output."""
    faults, counts = Counter(), Counter()
    connection = db.connection()
    if connection.dialect.name == "sqlite":
        if connection.exec_driver_sql("PRAGMA integrity_check").scalars().all() != [
            "ok"
        ]:
            faults["sqlite_integrity"] += 1
        for _ in connection.exec_driver_sql("PRAGMA foreign_key_check"):
            faults["foreign_key"] += 1
    access = Access(db)
    retained, eligible, tiles = set(), set(), set()
    for im in db.scalars(select(s.Image).execution_options(yield_per=250)):
        counts["references"] += 1
        if PERSPECTIVES.get(im.category) != im.perspective:
            faults["invalid_perspective"] += 1
        if not access.permits(im, "store_image") or im.status == "rejected":
            counts["awaiting_purge"] += 1
            continue
        retained.add(im.asset_id)
        if im.status in SEARCHABLE and access.permits(im, "machine_learning"):
            eligible.add(im.asset_id)
        if im.source_id in ORTHOPHOTO_MANIFESTS:
            for tile in (im.visual_attributes or {}).get("orthophoto_tiles", []):
                tiles.add("orthophoto/" + str(tile.get("sha256", "")))

    def check_key(kind, key, size=None):
        if not KEY.fullmatch(key) or not key.removeprefix("sealed/").startswith(
            kind + "/"
        ):
            faults["invalid_object_key"] += 1
            return
        if verify_objects:
            try:
                # ObjectStore checks SHA-256 on every read, including S3.
                blob = objects().get(key)
            except (OSError, ValueError):
                faults["unreadable_object"] += 1
            else:
                counts["objects_checked"] += 1
                if size is not None and len(blob) != size:
                    faults["size_mismatch"] += 1

    for asset in db.scalars(select(s.ImageAsset).execution_options(yield_per=250)):
        counts["assets"] += 1
        if asset.id not in retained:
            counts["assets_without_grant"] += 1
            continue
        if asset.original.removeprefix("sealed/") != "original/" + asset.sha256:
            faults["inconsistent_hash"] += 1
        check_key("original", asset.original, asset.size_bytes)
        check_key("model", asset.model_image)
        check_key("thumbnail", asset.thumbnail)
    for tile in tiles:
        check_key("orthophoto", tile)
    counts["source_tiles_referenced"] = len(tiles)

    models = {}
    for model in db.scalars(select(s.ModelIndex)):
        signature = {
            k: getattr(model, k)
            for k in ("name", "model_version", "weights", "dimensions", "preprocessing")
        }
        if digest(signature) != model.id or model.dimensions < 1:
            faults["encoder_signature"] += 1
        models[model.id] = model
    indexed = set()
    for item in db.scalars(select(s.Embedding).execution_options(yield_per=200)):
        counts["vectors"] += 1
        model = models.get(item.model_id)
        if item.asset_id not in eligible:
            counts["ineligible_vectors"] += 1
            continue
        if model is None or len(item.vector) != model.dimensions * 4:
            faults["vector_dimension"] += 1
            continue
        v = np.frombuffer(item.vector, dtype="<f4")
        if not np.isfinite(v).all() or not np.isclose(
            np.linalg.norm(v), 1.0, atol=1e-5
        ):
            faults["vector_norm"] += 1
            continue
        if model.active:
            indexed.add(item.asset_id)
    counts["eligible"] = len(eligible)
    counts["indexed"] = len(indexed)
    counts["awaiting_index"] = len(eligible - indexed)
    counts["pending_cleanup"] = len(list(db.scalars(select(s.ObjectCleanup.id))))
    for entry in db.scalars(
        select(s.FacadeItem).where(s.FacadeItem.image_id.is_not(None))
    ):
        im = db.get(s.Image, entry.image_id)
        batch = db.get(s.FacadeBatch, entry.batch_id)
        asset = db.get(s.ImageAsset, im.asset_id)
        if (
            (im.visual_attributes or {}).get("facade_item") != entry.id
            or im.record_id != entry.record_id
            or asset.sha256 != entry.sha256
            or im.building_id != entry.building_id
            or any(
                k.startswith("sealed/") != batch.sealed
                for k in (asset.original, asset.model_image, asset.thumbnail)
            )
        ):
            faults["invalid_facade_binding"] += 1
        if batch.sealed and entry.status == "accepted":
            counts["evaluation_only"] += 1
        if batch.sealed and im.asset_id in indexed:
            faults["sealed_reference_in_live_index"] += 1
    return {
        "ok": not faults,
        "verified_objects": verify_objects,
        "counts": dict(counts),
        "errors": dict(faults),
    }
