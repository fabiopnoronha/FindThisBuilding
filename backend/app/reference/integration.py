"""Bridge to the existing investigation engine. No private case data enters the search index."""

from sqlalchemy import select

from ..clues import CATALOG, DISTRICTS, STREETS, fold
from ..db import Building, Session
from ..ranking import INDEX, identity
from . import schema as s
from .ingest import create_review
from .registry import stable

LEGACY = {identity(item): item for item in CATALOG}


def refresh(db):
    for name in db.scalars(select(s.Street.street)):
        STREETS.setdefault(fold(name), name)
    for n in db.scalars(select(s.Neighborhood)):
        for spelling in [n.name, *n.aliases]:
            DISTRICTS[fold(spelling)] = n.name
    merged = dict(db.execute(select(s.Merge.source, s.Merge.target)).all())
    results = dict(LEGACY)
    aliases = {}
    for row in db.scalars(select(Building)):
        data = row.payload
        if data.get("street"):
            STREETS.setdefault(fold(data["street"]), data["street"])
        if row.status == "merged":
            results.pop(row.id, None)
            if row.id in merged and data.get("name"):
                aliases.setdefault(merged[row.id], []).append(data["name"])
            continue
        if row.status == "conflicting" or not all(
            data.get(k) for k in ("name", "street", "number")
        ):
            if row.status is not None:
                results.pop(row.id, None)
            continue
        if row.status is None:
            results[row.id] = data
            continue
        public = {
            k: v
            for k, v in data.items()
            if k not in ("review_locks", "cadastral_references")
        }
        public.update(
            id=row.id,
            municipal=row.status == "verified"
            and "sp-iptu-2022" in data.get("source_ids", []),
            reviewed=bool(data.get("reviewed") and row.status == "verified"),
        )
        results[row.id] = public
    for bid, values in aliases.items():
        if bid in results:
            results[bid] = {
                **results[bid],
                "aliases": list(
                    dict.fromkeys(results[bid].get("aliases", []) + values)
                ),
            }
    INDEX.update(results)
    for bid in list(INDEX):
        if bid not in results:
            INDEX.pop(bid, None)


def note_confirmation(db, state, candidate):
    bid = candidate["building_id"]
    redirect = db.scalar(select(s.Merge.target).where(s.Merge.source == bid))
    bid = redirect or bid
    building = db.get(Building, bid)
    if not building:
        if bid not in INDEX:
            return
        # Only existing, independently maintained reference material can be persisted.
        building = Building(id=bid, payload=INDEX[bid])
        db.add(building)
        db.flush()
    case_id = state["investigation_id"]
    fid = stable("confirmation", case_id, bid)
    count = sum(
        1
        for item in state["_files"]
        if item.get("supplied") and item["kind"] == "image"
    )
    if not db.get(s.Feedback, fid):
        db.add(
            s.Feedback(
                id=fid,
                building_id=bid,
                case_id=case_id,
                status="pending",
                image_count=count,
            )
        )
        db.add(
            s.Review(
                **create_review(
                    bid, "feedback", {"feedback_id": fid, "available_uploads": count}
                )
            )
        )


def visual_candidates(state, folder, limit):
    from .retrieval import search

    # Query the shared index in memory for locally supplied files only. One frame
    # per original video. No persisted query vectors or external downloads.
    supplied = {f["key"] for f in state["_files"] if f.get("supplied")}
    items = [m for m in state["media"] if m.get("origin") in supplied][: min(12, limit)]
    if not items:
        return None
    groups = [m["origin"] for m in items]
    with Session() as db:
        result = search(
            db, [(folder / m["key"]).read_bytes() for m in items], query_groups=groups
        )
        if result["candidates"]:
            result["_versions"] = {
                row["id"]: support_version(db, db.get(s.Image, row["id"]))
                for row in result["candidates"][0]["support"]
            }
        return result


def support_version(db, image):
    """Do not revive an earlier score after reapproval or a stronger mask."""
    from .registry import digest

    if image is None:
        return None
    asset = db.get(s.ImageAsset, image.asset_id)
    iid = (image.visual_attributes or {}).get("facade_item")
    item = db.get(s.FacadeItem, iid) if iid else None
    return digest(
        [
            image.building_id,
            image.category,
            asset.model_image,
            asset.family_id,
            item.revision if item else None,
        ]
    )


def without_stale_visual(db, state):
    """Never return or reuse a prior visual result after its support is withdrawn."""
    support = state.get("_reference_support")
    if not support:
        return state
    from .registry import Access
    from .vision import active_model

    access = Access(db)
    active = active_model(db)
    if active and active.id == support["model"]:
        for iid in support["images"]:
            image = db.get(s.Image, iid)
            if (
                not image
                or image.status != "approved"
                or not access.permits(image, "machine_learning")
                or (
                    "versions" in support
                    and support["versions"].get(iid) != support_version(db, image)
                )
            ):
                break
            if not db.scalar(
                select(s.Embedding.id).where(
                    s.Embedding.asset_id == image.asset_id,
                    s.Embedding.model_id == active.id,
                )
            ):
                break
        else:
            return state
    clean = {**state}
    clean.pop("_reference_support", None)
    clean.pop("reference_match", None)
    clean["_visual"] = {
        k: v for k, v in state.get("_visual", {}).items() if k != support["building_id"]
    }
    clean["result"] = None
    clean["candidates"] = []
    clean["confirmed"] = None
    clean["warnings"] = [
        *state.get("warnings", []),
        "Uma imagem de referência mudou. Refaça a busca para atualizar o resultado.",
    ]
    return clean
