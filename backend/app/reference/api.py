"""Access-controlled catalog, review and visual retrieval API."""

import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import closing
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from ..config import MAX_BYTES, ORIGIN
from ..db import Building, Session
from . import schema as s
from .catalog import (
    Filters,
    browse,
    map_data,
    member_ids,
    project_building,
    stats,
)
from .exports import FORMATS, Format, street_export
from .facade.api import router as facade_router
from .geography import REFERENCE_DATA
from .images import PERSPECTIVES, Photo, add_image
from .integration import refresh
from .normalize import street_key
from .registry import Access, valid_grant
from .retrieval import search, similar
from .reviews import Change, apply
from .storage import objects
from .vision import active_model, reindex

PREFIX = "/api/v1/reference"
router = APIRouter(prefix=PREFIX, tags=["Reference database"])
logger = logging.getLogger("reference")
COOKIE = "ftb_reference"
SESSION_SECONDS = 8 * 3600


def secret():
    value = os.getenv("REFERENCE_ADMIN_TOKEN", "")
    if len(value) < 24:
        raise HTTPException(
            503,
            "Defina REFERENCE_ADMIN_TOKEN com pelo menos 24 caracteres no servidor.",
        )
    return value.encode()


def signature(key, expires):
    return hmac.new(
        key, ("reference/session/" + expires).encode(), hashlib.sha256
    ).hexdigest()


def admin(request: Request, x_reference_token: Annotated[str | None, Header()] = None):
    key = secret()
    if x_reference_token and secrets.compare_digest(key, x_reference_token.encode()):
        return "reviewer/api"
    value = request.cookies.get(COOKIE, "")
    deadline, _, mac = value.partition(".")
    if (
        len(deadline) <= 11
        and deadline.isascii()
        and deadline.isdigit()
        and int(deadline) > time.time()
        and secrets.compare_digest(mac.encode(), signature(key, deadline).encode())
    ):
        return "reviewer/session"
    raise HTTPException(401, "Informe sua chave de revisão.")


class Login(BaseModel):
    token: str = Field(max_length=1024)


@router.post("/session")
def login(data: Login, response: Response):
    key = secret()
    if not secrets.compare_digest(key, data.token.encode()):
        raise HTTPException(401, "Chave de revisão inválida.")
    deadline = str(int(time.time()) + SESSION_SECONDS)
    response.set_cookie(
        COOKIE,
        deadline + "." + signature(key, deadline),
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=ORIGIN.startswith("https://"),
        samesite="strict",
        path=PREFIX,
    )
    return {"ok": True}


@router.delete("/session")
def logout(response: Response):
    response.delete_cookie(COOKIE, path=PREFIX)
    return {"ok": True}


private = APIRouter(dependencies=[Depends(admin)])


def item(row, *fields):
    return {name: getattr(row, name) for name in fields}


def entry(db, bid):
    b = db.get(Building, bid)
    if not b:
        raise HTTPException(404, "Edifício não encontrado.")
    return b


@private.get("/coverage")
def coverage():
    with Session() as db:
        return stats(db)


@private.get("/sources")
def sources():
    with Session() as db:
        latest = Access(db).latest
        return {
            "categories": PERSPECTIVES,
            "sources": [
                dict(
                    **item(
                        source,
                        "id",
                        "name",
                        "kind",
                        "url",
                        "license",
                        "version",
                        "attribution",
                        "limits",
                    ),
                    permissions=item(
                        latest[source.id],
                        "version",
                        "store_metadata",
                        "external_links",
                        "store_image",
                        "derivatives",
                        "machine_learning",
                        "commercial",
                        "display",
                        "redistribute",
                        "revoked_at",
                        "expires_at",
                        "evidence",
                    )
                    if source.id in latest
                    else None,
                )
                for source in db.scalars(select(s.Source).order_by(s.Source.name))
            ],
        }


@private.get("/runs")
def runs(limit: int = Query(30, ge=1, le=100)):
    with Session() as db:
        return [
            item(
                r,
                "id",
                "kind",
                "created_at",
                "updated_at",
                "status",
                "counts",
                "error",
                "scope",
                "fingerprint",
            )
            | {"counts": {k: v for k, v in r.counts.items() if k != "continuation"}}
            for r in db.scalars(
                select(s.Run).order_by(s.Run.created_at.desc()).limit(limit)
            )
        ]


def filters(request: Request):
    try:
        values = dict(request.query_params)
        if values.get("attributes"):
            values["attributes"] = json.loads(values["attributes"])
        return Filters.model_validate(values)
    except ValueError:
        raise HTTPException(422, "Filtros inválidos.")


@private.get("/buildings")
def buildings(f: Filters = Depends(filters)):
    with Session() as db:
        return browse(db, f)


@private.get("/map")
def points(f: Filters = Depends(filters)):
    with Session() as db:
        return map_data(db, f)


@private.get("/streets/export", response_class=Response)
def export_streets(
    format: Format = "json",
    scope: str = Query("br-sp-3550308", pattern=r"^[A-Za-z0-9_-]{1,80}$"),
):
    with Session() as db:
        try:
            payload = street_export(db, scope, format)
        except ValueError:
            raise HTTPException(409, "O acervo não permite esta exportação.")
    return Response(
        payload,
        media_type=FORMATS[format],
        headers={
            "Content-Disposition": f'attachment; filename="streets-{scope}.{format}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@private.get("/streets")
def streets(street: str = Query(min_length=1, max_length=240)):
    with Session() as db:
        return [
            dict(
                **item(r, "street", "scope", "source_id", "segments"),
                ways=[
                    item(
                        w,
                        "geojson",
                        "attributes",
                        "source_id",
                        "source_key",
                        "source_crs",
                        "version",
                    )
                    for w in db.scalars(
                        select(s.StreetWay).where(s.StreetWay.street_id == r.id)
                    )
                ],
            )
            for r in db.scalars(
                select(s.Street).where(s.Street.key == street_key(street))
            )
        ]


@private.get("/layers/{layer}")
def map_layer(layer: str):
    if layer not in ("roads", "context", "footprints"):
        raise HTTPException(404, "Camada indisponível.")
    return FileResponse(
        REFERENCE_DATA / (layer + ".geojson.gz"),
        headers={"Content-Encoding": "gzip"},
        media_type="application/geo+json",
    )


@private.get("/tiles/{z}/{x}/{y}.pbf", response_class=Response)
def map_tile(z: int, x: int, y: int):
    """Serve a single local XYZ tile from the read-only public TMS archive."""
    if not 9 <= z <= 15 or not (0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "Coordenadas de mapa inválidas.")
    archive = (REFERENCE_DATA / "map.mbtiles").resolve()
    if not archive.is_file():
        raise HTTPException(503, "Cartografia local indisponível.")
    with closing(
        sqlite3.connect(archive.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as handle:
        result = handle.execute(
            "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
            (z, x, 2**z - 1 - y),
        ).fetchone()
    if not result:
        return Response(status_code=204)
    return Response(
        result[0],
        media_type="application/vnd.mapbox-vector-tile",
        headers={"Content-Encoding": "gzip"},
    )


@private.get("/boundaries")
def boundaries():
    import shapely

    def label(geometry):
        # One label per region even when it crosses tile edges.
        g = shapely.geometry.shape(geometry)
        return list(shapely.maximum_inscribed_circle(g, tolerance=0.00005).coords[0])

    with Session() as db:
        features = [
            {
                "type": "Feature",
                "geometry": row.geometry,
                "properties": {
                    **item(
                        row, "id", "name", "version", "kind", "source_id", "buffer_m"
                    ),
                    "label_point": label(row.geometry),
                },
            }
            for row in db.scalars(
                select(s.Boundary).where(
                    s.Boundary.active, s.Boundary.neighborhood_id.is_not(None)
                )
            )
        ]
        return {"type": "FeatureCollection", "features": features}


@private.get("/geometries")
def geometries():
    with Session() as db:
        return {
            "type": "FeatureCollection",
            "features": [
                dict(
                    type="Feature",
                    properties=dict(id=bid, kind=kind),
                    geometry=geometry,
                )
                for bid, kind, geometry in db.execute(
                    select(s.Geometry.building_id, s.Geometry.kind, s.Geometry.geojson)
                    .join(Building)
                    .where(Building.status != "merged")
                )
            ],
        }


def photo_view(image, asset, access, indexed):
    return dict(
        **item(
            image,
            "id",
            "building_id",
            "source_id",
            "tower_id",
            "status",
            "category",
            "perspective",
            "credit",
            "license",
            "rights",
            "original_url",
            "page_url",
            "captured_on",
            "created_at",
            "latitude",
            "longitude",
            "heading",
            "visual_attributes",
            "media_group",
        ),
        **item(
            asset,
            "width",
            "height",
            "size_bytes",
            "format",
            "quality",
            "phash",
            "sha256",
            "family_id",
        ),
        display=access.permits(image, "display") and image.status != "rejected",
        indexed=asset.id in indexed
        and image.status in ("approved", "georeferenced")
        and access.permits(image, "machine_learning"),
    )


def review_data(row):
    return item(
        row,
        "id",
        "building_id",
        "kind",
        "status",
        "details",
        "created_at",
        "updated_at",
    )


@private.get("/reviews")
def queue(
    kind: str | None = None,
    neighborhood: str | None = None,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    with Session() as db:
        stmt = (
            select(s.Review, Building)
            .join(Building)
            .where(
                s.Review.status == "open",
                or_(Building.status != "merged", Building.status.is_(None)),
            )
        )
        if kind:
            stmt = stmt.where(s.Review.kind == kind)
        if neighborhood:
            stmt = stmt.where(
                Building.id.in_(
                    select(s.Membership.building_id).where(
                        s.Membership.kind == "project",
                        s.Membership.zone == "inside",
                        s.Membership.label == neighborhood,
                    )
                )
            )
        count = db.scalar(select(func.count()).select_from(stmt.subquery()))
        priority = case(
            (s.Review.kind == "image", 0),
            (s.Review.kind == "feedback", 1),
            (s.Review.kind == "duplicate_candidate", 2),
            (s.Review.kind.like("%conflict%"), 3),
            else_=4,
        )
        rows = db.execute(
            stmt.order_by(priority, s.Review.created_at.desc(), s.Review.id)
            .limit(limit)
            .offset(offset)
        )
        kinds = db.execute(
            select(s.Review.kind, func.count())
            .join(Building)
            .where(
                s.Review.status == "open",
                or_(Building.status != "merged", Building.status.is_(None)),
            )
            .group_by(s.Review.kind)
        )
        return dict(
            total=count,
            kinds=dict(kinds.all()),
            items=[
                dict(**review_data(r), building=project_building(b)) for r, b in rows
            ],
        )


def panorama_key(access):
    permission = access.latest.get("street-view")
    if not valid_grant(permission) or not permission.external_links:
        return None
    # Never substitute the private server API key for a referrer-restricted browser key.
    return os.getenv("REFERENCE_STREET_VIEW_BROWSER_KEY") or None


@private.get("/buildings/{bid}/panorama")
def panorama(bid: str):
    with Session() as db:
        b = entry(db, bid)
        key = panorama_key(Access(db))
        if not key:
            raise HTTPException(503, "Visualização do Street View desativada.")
        if b.status == "merged" or b.latitude is None or b.longitude is None:
            raise HTTPException(404, "Coordenadas indisponíveis.")
        return dict(browser_key=key, latitude=b.latitude, longitude=b.longitude)


@private.get("/buildings/{bid}")
def detail(bid: str):
    with Session() as db:
        selected = entry(db, bid)
        if selected.status == "merged":
            bid = db.scalar(select(s.Merge.target).where(s.Merge.source == bid))
        b = entry(db, bid)
        ids = member_ids(db, bid)

        def children(model):
            return db.scalars(
                select(model)
                .where(model.building_id.in_(ids))
                .order_by(model.created_at.desc())
            )

        access = Access(db)
        active = active_model(db)
        indexed = (
            set(
                db.scalars(
                    select(s.Embedding.asset_id).where(
                        s.Embedding.model_id == active.id
                    )
                )
            )
            if active
            else set()
        )
        # Keep internal decisions, derivative revisions and proof IDs in the
        # controlled workflow even after their underlying photos are withdrawn.
        deliveries = db.execute(
            select(s.FacadeItem.record_id, s.FacadeBatch.run_id)
            .join(s.FacadeBatch)
            .where(s.FacadeItem.building_id.in_(ids))
        ).all()
        acquisition_records = {record for record, _ in deliveries if record}
        acquisition_runs = {run for _, run in deliveries}
        images = [
            photo_view(im, a, access, indexed)
            for im, a in db.execute(
                select(s.Image, s.ImageAsset)
                .join(s.ImageAsset)
                .where(s.Image.building_id.in_(ids))
                .order_by(s.Image.created_at.desc())
            )
            if not access.facade_id(im) or access.permits(im, "display")
        ]
        evidence = [
            dict(
                **item(
                    o,
                    "id",
                    "field",
                    "value",
                    "status",
                    "method",
                    "source_record_id",
                    "created_at",
                    "building_id",
                ),
                source=src.source_id,
                source_version=src.version,
                url=src.url,
                crs=src.source_crs,
            )
            for o, src in db.execute(
                select(s.Evidence, s.SourceRecord)
                .join(s.SourceRecord)
                .where(s.Evidence.building_id.in_(ids))
                .order_by(s.Evidence.field, s.Evidence.created_at.desc())
            )
        ]
        facts = {k: v for k, v in b.payload.items() if k != "references"}
        return dict(
            **project_building(b),
            facts=facts,
            street_view_enabled=bool(panorama_key(access)),
            attributes=evidence,
            review_locks=b.review_locks or [],
            memberships=[
                item(
                    m,
                    "kind",
                    "label",
                    "source_id",
                    "distance_m",
                    "uncertain",
                    "zone",
                    "boundary_id",
                )
                for m in children(s.Membership)
            ],
            addresses=[
                item(
                    a,
                    "id",
                    "normalized",
                    "original",
                    "main",
                    "postal_code",
                    "codlog",
                    "complement",
                    "status",
                    "source_record_id",
                    "building_id",
                )
                for a in children(s.Address)
            ],
            entrances=[
                item(
                    e,
                    "address_id",
                    "kind",
                    "latitude",
                    "longitude",
                    "tower_id",
                    "status",
                )
                for e in children(s.Entrance)
            ],
            towers=[item(t, "id", "name", "status") for t in children(s.Tower)],
            condominiums=[
                dict(id=c.id, name=c.name, development_id=c.development_id)
                for c in db.scalars(
                    select(s.Condominium)
                    .join(s.CondominiumMember)
                    .where(s.CondominiumMember.building_id.in_(ids))
                )
            ],
            aliases=[item(a, "name", "kind", "building_id") for a in children(s.Alias)],
            geometries=[
                item(g, "kind", "geojson", "source_crs", "source_record_id")
                for g in children(s.Geometry)
            ],
            references=[
                item(r, "reference", "kind", "record_count", "source_record_id")
                for r in children(s.Cadastral)
            ],
            links=[
                item(link, "url", "source_id", "kind", "status")
                for link in children(s.ExternalReference)
                if link.status != "superseded"
                and valid_grant(access.latest.get(link.source_id))
                and access.latest[link.source_id].external_links
            ],
            images=images,
            history=[
                item(
                    h,
                    "action",
                    "actor",
                    "reason",
                    "before",
                    "after",
                    "created_at",
                    "building_id",
                )
                for h in children(s.History)
                if not h.actor.startswith("facade/")
                and not h.action.startswith("facade_")
                and h.run_id not in acquisition_runs
                and (h.before or {}).get("record") not in acquisition_records
            ],
            reviews=[
                review_data(r)
                for r in children(s.Review)
                if r.status == "open" and r.building_id == bid
            ],
            merged=[project_building(db.get(Building, i)) for i in ids[1:]],
            similar=similar(db, bid),
        )


@private.get("/images/{iid}")
def image_file(iid: str, size: str = "thumbnail"):
    if size not in ("thumbnail", "model"):
        raise HTTPException(422, "Tamanho inválido.")

    def permitted_path():
        with Session() as db:
            image = db.get(s.Image, iid)
            if (
                not image
                or image.status == "rejected"
                or not Access(db).permits(image, "display")
            ):
                raise HTTPException(404, "Imagem indisponível.")
            asset = db.get(s.ImageAsset, image.asset_id)
            return asset.model_image if size == "model" else asset.thumbnail

    path = permitted_path()
    try:
        blob = objects().get(path)
    except (OSError, ValueError):
        raise HTTPException(404, "Imagem indisponível.") from None
    if path != permitted_path():
        raise HTTPException(409, "A imagem mudou.")
    return Response(
        blob,
        media_type="image/jpeg",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@private.post("/buildings/{bid}/images", status_code=201)
def upload(bid: str, file: UploadFile = File(), metadata: str = Form()):
    try:
        photo = Photo.model_validate_json(metadata)
        if photo.source_id not in {"operator", "feed"}:
            raise ValueError("Dedicated source importer required")
        with Session.begin() as db:
            b = entry(db, bid)
            iid, created = add_image(db, b.id, file.file.read(MAX_BYTES + 1), photo)
            if created:
                b.updated_at = time.time()
            return {
                "id": iid,
                "created": created,
                "status": db.get(s.Image, iid).status,
            }
    except (ValueError, OSError):
        raise HTTPException(
            422, "Verifique a imagem, a categoria, os créditos e as permissões de uso."
        )
    except (StaleDataError, IntegrityError):
        raise HTTPException(409, "O cadastro mudou. Atualize e tente novamente.")


def update_index():
    try:
        with Session() as db:
            current = active_model(db)
        reindex(name=current.name if current else None)
    except Exception as exc:
        logger.warning(
            "Deferred reference indexing (%s). Run reindex after checking the model and permissions.",
            type(exc).__name__,
        )


@private.post("/buildings/{bid}/review")
def review(bid: str, body: Change, tasks: BackgroundTasks, actor: str = Depends(admin)):
    try:
        with Session.begin() as db:
            b = entry(db, bid)
            apply(db, b, body, actor)
        with Session() as db:
            refresh(db)
        if body.action == "approve_image":
            tasks.add_task(update_index)
        return project_building(b)
    except (ValueError, ValidationError):
        raise HTTPException(
            422, "Decisão inválida. Confira a evidência, o endereço e as permissões."
        )
    except (StaleDataError, IntegrityError):
        raise HTTPException(
            409, "Revisão desatualizada ou duplicada. Recarregue o cadastro."
        )


@private.post("/search")
def visual(
    files: list[UploadFile] = File(),
    filters: str = Form("{}"),
    groups: str | None = Form(None),
):
    try:
        f = Filters.model_validate_json(filters)
        if not 1 <= len(files) <= 12:
            raise ValueError("Too many files")
        group_ids = json.loads(groups) if groups else None
        if group_ids is not None and (
            not isinstance(group_ids, list)
            or not all(isinstance(k, str) for k in group_ids)
        ):
            raise ValueError("Use video group labels")
        data = [file.file.read(MAX_BYTES + 1) for file in files]
        if sum(map(len, data)) > MAX_BYTES:
            raise ValueError("Upload too large")
        with Session() as db:
            return search(db, data, f, query_groups=group_ids)
    except (ValueError, OSError):
        raise HTTPException(422, "Envie fotos válidas e revise os filtros.")


private.include_router(facade_router)
router.include_router(private)
