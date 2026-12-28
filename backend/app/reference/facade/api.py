"""Same-origin administrator endpoints. No supplier filesystem paths or split labels."""

from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Response
from pydantic import Field, StrictBool
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from ...db import Building, Session
from .. import schema as s
from ..registry import Access
from ..storage import objects
from .plan import check_site, plan
from .policy import Strict, principal
from .report import coverage
from .review import Decision, decide

router = APIRouter(prefix="/facades")
Key = Annotated[str | None, Header(alias="X-Facade-Key")]


class Check(Strict):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=8, max_length=400)
    attested: StrictBool


def actor(key, role):
    try:
        return principal(key, role)
    except PermissionError:
        raise HTTPException(
            403, "Use sua chave individual com permissão para esta ação."
        ) from None


@contextmanager
def writing():
    try:
        with Session.begin() as db:
            yield db
    except (IntegrityError, StaleDataError):
        raise HTTPException(409, "O registro mudou. Atualize a revisão.") from None
    except ValueError:
        raise HTTPException(
            422, "Confira a autorização, a origem e a separação entre revisores."
        ) from None


@router.get("/coverage")
def report():
    with Session() as db:
        return coverage(db)


@router.post("/plan")
def activate(key: Key = None):
    with writing() as db:
        return plan(db, apply=True, actor=actor(key, "planner"))


@router.post("/sites/{site_id}/check")
def check(site_id: str, body: Check, key: Key = None):
    if not body.attested:
        raise HTTPException(422, "Confirme a verificação da entrada.")
    with writing() as db:
        return check_site(
            db, site_id, body.revision, actor(key, "planner"), body.reason
        )


@router.get("/items")
def items(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    task: str | None = None,
):
    with Session() as db:
        query = select(s.FacadeItem).order_by(
            s.FacadeItem.created_at.desc(), s.FacadeItem.id
        )
        if task:
            query = query.where(s.FacadeItem.site_id == task)
        items = list(db.scalars(query.offset(offset).limit(limit + 1)))
        access = Access(db)
        rows = []
        for item in items[:limit]:
            im = db.get(s.Image, item.image_id) if item.image_id else None
            b = db.get(Building, item.building_id)
            reviewable = bool(im and access.permits(im, "review"))
            history = list(
                db.scalars(
                    select(s.FacadeDecision)
                    .where(s.FacadeDecision.item_id == item.id)
                    .order_by(s.FacadeDecision.revision)
                )
            )
            checks = item.checks
            batch = db.get(s.FacadeBatch, item.batch_id)
            row = {
                "id": item.id,
                "status": item.status,
                "detail": item.detail,
                "revision": item.revision,
                "building_revision": b.revision,
                "task": item.site_id,
                "provider": item.provider,
                "reviewable": reviewable,
                "contract": batch.contract_id,
                "history": [
                    {
                        "action": d.action,
                        "actor": d.actor,
                        "time": d.created_at,
                        "reason": d.reason,
                    }
                    for d in history
                ],
            }
            if reviewable:
                row.update(
                    credit=im.credit,
                    license=im.license,
                    share_alike=item.schedule.get("share_alike", False),
                    camera=item.provenance.get("camera"),
                    evidence=item.provenance["evidence"],
                    angle=item.provenance["angle"],
                    captured_on=im.captured_on,
                    flags=checks.get("flags", []) + checks.get("privacy_flags", []),
                    alternatives=checks.get("alternatives", []),
                    distance_m=checks.get("distance_m"),
                    derivative=checks["derivative"],
                    done=[
                        k for k in ("privacy", "identity", "rights") if checks.get(k)
                    ],
                )
            rows.append(row)
        return {"items": rows, "more": len(items) > limit}


@router.get("/items/{iid}/preview")
def redacted_preview(iid: str, role: str, key: Key = None):
    if role not in ("privacy", "rights", "identity"):
        raise HTTPException(403, "Perfil inválido.")
    actor(key, role)
    with Session() as db:
        item = db.get(s.FacadeItem, iid)
        image = db.get(s.Image, item.image_id) if item and item.image_id else None
        if (
            not image
            or not Access(db).permits(image, "review")
            or (role != "privacy" and not item.checks.get("privacy"))
        ):
            raise HTTPException(404, "Prévia indisponível.")
        path = db.get(s.ImageAsset, image.asset_id).model_image
        if not path.endswith("/" + item.checks["derivative"]):
            raise HTTPException(409, "A imagem mudou.")
    try:
        blob = objects().get(path)
    except (ValueError, OSError):
        raise HTTPException(404, "Prévia indisponível.") from None
    # A withdrawal during a slow storage read must also block the response.
    with Session() as db:
        selected = db.get(s.FacadeItem, iid)
        current = (
            db.get(s.Image, selected.image_id)
            if selected and selected.image_id
            else None
        )
        if (
            not current
            or selected.revision != item.revision
            or not Access(db).permits(current, "review")
        ):
            raise HTTPException(409, "A autorização mudou.")
    return Response(
        blob,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/items/{iid}/decision")
def decision(iid: str, body: Decision, key: Key = None):
    with writing() as db:
        return decide(db, iid, body, actor(key, body.role))
