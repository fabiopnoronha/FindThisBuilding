"""Exact visual retrieval with attribution, family caps and explicit abstention."""

import os
from collections import defaultdict

import numpy as np
from sqlalchemy import select

from .. import media
from . import schema as s
from .catalog import Filters, canonical_ids, filtered, project_building
from .images import DIRECT, PERSPECTIVES, SEARCHABLE, decode, jpeg
from .registry import Access
from .vision import EncoderUnavailable, active_model, encoder, exact_cosine


def no_match(reason="no_eligible_reference"):
    return {
        "status": "insufficient_evidence",
        "reason": reason,
        "candidates": [],
        "metric": "cosine",
    }


def references(db, model, f):
    conditions = [s.Image.status.in_(SEARCHABLE), s.Embedding.model_id == model.id]
    if f.category:
        conditions.append(s.Image.category == f.category)
    else:
        conditions.append(s.Image.perspective.in_(DIRECT))
    statement = (
        select(s.Image, s.ImageAsset, s.Embedding.vector)
        .join_from(s.Image, s.ImageAsset)
        .join_from(s.ImageAsset, s.Embedding)
        .where(*conditions)
        .order_by(s.Image.id)
    )
    access = Access(db)
    redirect = canonical_ids(db)
    for im, asset, raw in db.execute(statement):
        if not access.permits(im, "machine_learning"):
            continue
        vector = np.frombuffer(raw, dtype="<f4")
        yield (
            redirect.get(im.building_id, im.building_id),
            im,
            asset,
            vector,
            access.permits(im, "display"),
        )


def aggregate(scores, hits):
    # For each independent query accept at most one match. A video or image
    # family can contribute only once. No voting by the number of web copies.
    used_queries = set()
    used_families = set()
    used_videos = set()
    chosen = []
    for score, row, col in sorted(
        ((float(scores[i, j]), i, j) for i in range(scores.shape[0]) for j in hits),
        reverse=True,
    ):
        _, im, asset, _, display = hits[col]
        if (
            row in used_queries
            or asset.family_id in used_families
            or (im.media_group and im.media_group in used_videos)
        ):
            continue
        used_queries.add(row)
        used_families.add(asset.family_id)
        if im.media_group:
            used_videos.add(im.media_group)
        chosen.append(
            dict(
                query=row,
                id=im.id,
                category=im.category,
                perspective=im.perspective,
                similarity=round(score, 6),
                source=im.source_id,
                url=(im.page_url or im.original_url) if display else None,
                display=display,
                credit=im.credit if display else None,
                license=im.license if display else None,
                verification_status=im.status,
            )
        )
    # One building gets one score. Unmatched queries cannot increase it.
    return sum(x["similarity"] for x in chosen) / scores.shape[0], chosen


def search(
    db,
    blobs,
    f=None,
    *,
    query_vectors=None,
    model_id=None,
    exclude=None,
    query_groups=None,
):
    f = f or Filters()
    if query_vectors is None:
        if not 1 <= len(blobs) <= 12:
            raise ValueError("Submit one to twelve images")
        if query_groups is not None and len(query_groups) != len(blobs):
            raise ValueError("Missing video group")
        if any(media.signature(blob) != "image" for blob in blobs):
            raise ValueError("Expected still images")
    model = active_model(db)
    if not model:
        return no_match("no_index")
    refs = list(references(db, model, f))
    if not refs:
        return no_match()
    buildings = {
        b.id: b
        for b in filtered(db, f, ids={item[0] for item in refs})
        if b.id != exclude
    }
    refs = [item for item in refs if item[0] in buildings]
    if not refs:
        return no_match()
    if query_vectors is not None:
        if model_id != model.id:
            raise ValueError("Incompatible model or preprocessing version")
        queries = query_vectors
    else:
        clean = []
        groups = set()
        for i, blob in enumerate(blobs):
            group = query_groups[i] if query_groups else None
            if group and group in groups:
                continue
            query = jpeg(decode(blob)[0], 1280)
            if any(media.compare(query, q) >= 0.76 for q in clean):
                continue
            if group:
                groups.add(group)
            clean.append(query)
        try:
            enc = encoder(model.name)
        except EncoderUnavailable:
            return no_match("encoder_unavailable")
        if enc.id != model.id:
            return no_match("incompatible_model")
        queries = enc.encode(clean)
    scores = exact_cosine(queries, [x[3] for x in refs], model.dimensions)
    grouped = defaultdict(dict)
    for col, item in enumerate(refs):
        grouped[item[0]][col] = item
    ranked = []
    for bid, hits in grouped.items():
        similarity, support = aggregate(scores, hits)
        building = buildings[bid]
        d = building.payload
        contradictions = [
            flag for flag in d.get("quality_flags", []) if "conflict" in flag
        ]
        shared = {k: d[k] for k in f.attributes if k in d}
        result = dict(
            **project_building(building),
            visual_similarity=round(similarity, 6),
            support=support,
            sources=d.get("sources", []),
            matching_attributes=shared,
            contradictions=contradictions,
        )
        ranked.append(result)
    ranked.sort(key=lambda r: (-r["visual_similarity"], r["id"]))
    first = ranked[0]
    gap = (
        first["visual_similarity"] - ranked[1]["visual_similarity"]
        if len(ranked) > 1
        else None
    )
    reason = None
    if f.category and PERSPECTIVES[f.category] not in DIRECT:
        reason = "context_only"
    elif (
        first["status"] != "verified"
        or not first["exact_address"]
        or first["contradictions"]
    ):
        reason = "unverified_identity"
    elif first["visual_similarity"] < float(os.getenv("REFERENCE_MIN_COSINE", "0.9")):
        reason = "weak_similarity"
    elif gap is not None and gap < float(os.getenv("REFERENCE_MIN_MARGIN", "0.06")):
        reason = "ambiguous"
    # Even an excellent nearest neighbor remains a candidate until corroborated.
    return {
        "status": "insufficient_evidence" if reason else "candidate",
        "reason": reason,
        "model": model.id,
        "metric": "cosine",
        "independent_queries": len(queries),
        "margin": round(gap, 6) if gap is not None else None,
        "candidates": ranked[: min(5, f.limit)],
    }


def similar(db, bid, limit=4):
    active = active_model(db)
    if not active:
        return no_match("no_index")
    cats = db.scalars(
        select(s.Image.category)
        .where(s.Image.building_id == bid, s.Image.status.in_(SEARCHABLE))
        .distinct()
    )
    for category in sorted(cats, key=lambda c: PERSPECTIVES[c] not in DIRECT):
        f = Filters(category=category, limit=limit)
        if original := next(
            (item for item in references(db, active, f) if item[0] == bid), None
        ):
            return search(
                db, [], f, query_vectors=[original[3]], model_id=active.id, exclude=bid
            )
    return no_match()
