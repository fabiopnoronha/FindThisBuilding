import asyncio
import hashlib
import logging
import re
import secrets
import shutil
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from . import library
from .clues import FIELDS, cep
from .config import DATA, MAX_BYTES, ORIGIN, ROOT, STORE, TOKEN, TTL, Mode
from .db import Base, Building, Case, Session, engine
from .ranking import INDEX, identity
from .reference import api as reference_api
from .reference import integration, registry, schema
from .reference.images import Photo, add_image
from .research import Research, now
from .web import normalize, urls

API = "/api/v1"
logger = logging.getLogger("investigations")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field("", max_length=30000)
    urls: list[str] = Field(default_factory=list, max_length=12)
    clues: dict[str, str | None] = Field(default_factory=dict, max_length=40)
    radius: int | None = Field(None, ge=50, le=25000)
    mode: Mode | None = None
    defer: bool = False

    @model_validator(mode="after")
    def validate_input(self):
        for k, v in self.clues.items():
            if k not in FIELDS or k == "visual" or (v and len(v) > 320):
                raise ValueError("Invalid clue")
            if k == "postal_code" and v and not cep(v):
                raise ValueError("Invalid CEP")
        self.urls = list(
            dict.fromkeys([normalize(u) for u in self.urls] + urls(self.text))
        )
        return self


class Decision(BaseModel):
    building_id: str


class Login(BaseModel):
    token: str


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def put(state):
    with Session.begin() as db:
        row = db.get(Case, state["investigation_id"])
        if row:
            row.payload = state
            row.updated = time.time()


class LocalQueue:
    def __init__(self):
        self.jobs = {}
        self.slots = asyncio.Semaphore(3)

    async def execute(self, state):
        try:
            async with self.slots:
                await Research(state, put).run()
        except Exception as e:
            logger.error("Research job failed (%s)", type(e).__name__)
            state.update(status="failed", stage="Falha na pesquisa")
            state["warnings"].append(
                "Falha no processamento. Revise os dados e tente novamente."
            )
            put(state)
        finally:
            self.jobs.pop(state["investigation_id"], None)

    def submit(self, state):
        state.update(
            status="queued", stage="Na fila", result=None, candidates=[], confirmed=None
        )
        put(state)
        self.jobs[state["investigation_id"]] = asyncio.create_task(self.execute(state))


queue = LocalQueue()


def remove(key):
    with Session.begin() as db:
        db.execute(delete(Case).where(Case.id == key))
    shutil.rmtree(STORE / key, ignore_errors=True)


async def purge():
    while True:
        with Session() as db:
            expired = db.scalars(
                select(Case.id).where(Case.updated < time.time() - 86400 * TTL)
            ).all()
        for key in expired:
            if key not in queue.jobs:
                remove(key)
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    with Session.begin() as db:
        registry.register(db)
        integration.refresh(db)
        for row in db.scalars(select(Case)):
            if row.payload["status"] in ("queued", "running"):
                row.payload = {
                    **row.payload,
                    "status": "failed",
                    "stage": "Pesquisa interrompida",
                }
    library.index_photos()
    loop = asyncio.create_task(purge())
    yield
    tasks = [loop, *queue.jobs.values()]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="FindThisBuilding", version="1.0", lifespan=lifespan)
app.include_router(reference_api.router)
rates = defaultdict(deque)


@app.middleware("http")
async def boundary(request: Request, call_next):
    path = request.url.path
    if path.startswith(API):
        write = request.method not in ("GET", "HEAD")
        if write:
            origin = request.headers.get("origin")
            if origin and origin != (ORIGIN or str(request.base_url).rstrip("/")):
                return JSONResponse({"detail": "Origem inválida."}, 403)
            length = request.headers.get(
                "content-length", "0" if request.method == "DELETE" else ""
            )
            if not length.isdigit() or len(length) > 12:
                return JSONResponse({"detail": "Informe o tamanho da requisição."}, 411)
            maximum = (
                MAX_BYTES + 65536
                if path.endswith(("/evidence", "/images", "/reference/search"))
                else 512000
            )
            if int(length) > maximum:
                return JSONResponse({"detail": "Arquivo muito grande."}, 413)
            bucket = rates[request.client.host if request.client else "local"]
            while bucket and bucket[0] < time.monotonic() - 60:
                bucket.popleft()
            if len(bucket) >= 45:
                return JSONResponse({"detail": "Aguarde um minuto."}, 429)
            bucket.append(time.monotonic())
        sid = request.cookies.get("ftb", "")
        auth = request.headers.get("authorization", "")
        if auth:
            if not TOKEN or not secrets.compare_digest(
                auth.encode(), ("Bearer " + TOKEN).encode()
            ):
                return JSONResponse({"detail": "Acesso negado."}, 401)
            sid = digest(TOKEN)
        if (
            TOKEN
            and path not in (API + "/health", API + "/session")
            and not secrets.compare_digest(sid.encode(), digest(TOKEN).encode())
        ):
            return JSONResponse({"detail": "Informe sua chave de acesso."}, 401)
        if not re.fullmatch("[0-9a-f]{64}", sid):
            sid = secrets.token_hex(32)
        request.state.owner = digest(sid)
        result = await call_next(request)
        if (
            not auth
            and not TOKEN
            and sid != request.cookies.get("ftb")
            and path != API + "/fields"
        ):
            cookie(result, sid)
        result.headers["Cache-Control"] = "no-store"
        return result
    return await call_next(request)


def cookie(response, sid):
    response.set_cookie(
        "ftb",
        sid,
        max_age=TTL * 86400,
        httponly=True,
        samesite="strict",
        secure=ORIGIN.startswith("https://"),
    )


@app.post(API + "/session")
async def login(body: Login):
    if not TOKEN or not secrets.compare_digest(TOKEN.encode(), body.token.encode()):
        raise HTTPException(401, "Chave inválida.")
    res = JSONResponse({"ok": True})
    cookie(res, digest(TOKEN))
    return res


@app.get(API + "/health")
async def health():
    return {"status": "ok", "buildings": len(INDEX)}


@app.get(API + "/parcels")
async def parcels():
    return FileResponse(DATA / "parcels.json")


@app.get(API + "/fields")
async def fields():
    return {k: v for k, v in FIELDS.items() if k != "visual"}


def public(state):
    return {k: v for k, v in state.items() if not k.startswith("_")}


async def load(id: str, request: Request):
    with Session() as db:
        row = db.get(Case, id)
        if row is None or row.owner != request.state.owner:
            raise HTTPException(404, "Investigação não encontrada.")
        return integration.without_stale_visual(db, row.payload)


async def editable(id: str, request: Request):
    s = await load(id, request)
    if id in queue.jobs:
        raise HTTPException(409, "Pesquisa em andamento.")
    return s


def update(s, body):
    if body.text.strip():
        s["messages"].append(body.text.strip())
        s["text"] = "\n".join(s["messages"])
    s["urls"] = list(dict.fromkeys(s["urls"] + body.urls))
    if len(s["urls"]) > 20 or len(s["text"]) > 80000:
        raise HTTPException(422, "Limite de evidências atingido.")
    s["corrections"].update(body.clues)
    if len(s["messages"]) > 60:
        raise HTTPException(422, "Limite de mensagens atingido.")
    if body.mode:
        s["mode"] = body.mode
    if body.radius:
        s["radius_explicit"] = (
            s.get("radius_explicit", False) or s["radius"] != body.radius
        )
        s["radius"] = body.radius


P = API + "/investigations"


@app.post(P, status_code=202)
async def create(body: Input, request: Request):
    if not body.defer and not (
        body.text.strip() or body.urls or any(body.clues.values())
    ):
        raise HTTPException(422, "Adicione uma pista.")
    key = str(uuid.uuid4())
    s = dict(
        investigation_id=key,
        date=now(),
        mode="quick",
        status="draft",
        stage="Preparando",
        text="",
        messages=[],
        urls=[],
        corrections={},
        clues=[],
        documents={},
        events=[],
        queries=[],
        media=[],
        warnings=[],
        radius=600,
        rejected=[],
        confirmed=None,
        candidates=[],
        result=None,
        _files=[],
        _found=[],
        _visual={},
    )
    update(s, body)
    with Session.begin() as db:
        db.add(Case(id=key, owner=request.state.owner, payload=s))
    if not body.defer:
        queue.submit(s)
    return public(s)


@app.get(P)
async def history(request: Request):
    with Session() as db:
        rows = db.scalars(
            select(Case)
            .where(Case.owner == request.state.owner)
            .order_by(Case.updated.desc())
            .limit(30)
        )
        return [
            dict(
                investigation_id=r.id,
                date=r.payload["date"],
                status=r.payload["status"],
                title=(
                    integration.without_stale_visual(db, r.payload).get("result") or {}
                ).get("building_name")
                or r.payload["text"][:65]
                or "Pesquisa por pistas",
            )
            for r in rows
        ]


@app.get(P + "/{id}")
async def read(s=Depends(load)):
    return public(s)


@app.get(P + "/{id}/status")
async def status(s=Depends(load)):
    return {
        k: s.get(k)
        for k in [
            "status",
            "stage",
            "warnings",
            "usage",
            "processing_time_seconds",
            "candidates",
            "clues",
        ]
    }


@app.get(P + "/{id}/events")
async def events(s=Depends(load)):
    return s["events"]


@app.get(P + "/{id}/candidates")
async def candidates(s=Depends(load)):
    return s["candidates"]


@app.get(P + "/{id}/export")
async def export(s=Depends(load)):
    record = {
        k: s.get(k)
        for k in (
            "investigation_id",
            "status",
            "date",
            "result",
            "confirmed",
            "research_cost",
            "processing_time_seconds",
            "usage",
        )
    }
    return JSONResponse(
        record,
        headers={"Content-Disposition": 'attachment; filename="identification.json"'},
    )


@app.post(P + "/{id}/evidence", status_code=202)
async def evidence(
    id: str,
    request: Request,
    file: UploadFile = File(),
    defer: bool = False,
    s=Depends(editable),
):
    blob = await file.read(MAX_BYTES + 1)
    s = await editable(id, request)
    if len(s["_files"]) >= 30:
        raise HTTPException(422, "Limite de arquivos atingido.")
    try:
        Research(s, put).attach(blob, supplied=True)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if defer:
        put(s)
    else:
        queue.submit(s)
    return public(s)


@app.get(P + "/{id}/media/{key}")
async def photo(key: str, s=Depends(load)):
    if not any(m["key"] == key for m in s["media"]):
        raise HTTPException(404)
    return FileResponse(STORE / s["investigation_id"] / key, media_type="image/jpeg")


@app.post(P + "/{id}/retry", status_code=202)
@app.post(P + "/{id}/clues", status_code=202)
async def revise(body: Input = Input(), s=Depends(editable)):
    update(s, body)
    queue.submit(s)
    return public(s)


def chosen(s, body):
    b = next((b for b in s["candidates"] if b["building_id"] == body.building_id), None)
    if b is None:
        raise HTTPException(404)
    return b


@app.post(P + "/{id}/reject", status_code=202)
async def reject(body: Decision, s=Depends(editable)):
    chosen(s, body)
    s["rejected"].append(body.building_id)
    queue.submit(s)
    return public(s)


@app.post(P + "/{id}/confirm")
async def confirm(body: Decision, s=Depends(editable)):
    b = chosen(s, body)
    s["confirmed"] = body.building_id
    s["result"] = {
        **b,
        "verification_status": "user_confirmed",
        "investigation_date": now(),
        "alternative_candidates": [a for a in s["candidates"] if a != b],
    }
    with Session.begin() as db:
        integration.note_confirmation(db, s, b)
    put(s)
    return public(s)


class Contribution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: bool = Field(strict=True)
    media_key: str = Field(min_length=1, max_length=150)
    metadata: Photo


@app.post(P + "/{id}/contribute", status_code=201)
async def contribute(body: Contribution, s=Depends(editable)):
    """Only a deliberately contributed, user-uploaded original may enter the review queue."""
    if (
        not s.get("confirmed")
        or not body.consent
        or body.metadata.source_id != "operator"
        or not body.metadata.rights.display
    ):
        raise HTTPException(
            422, "Confirme a identificação e a autorização de uso da foto."
        )
    origin = next(
        (m.get("origin") for m in s["media"] if m["key"] == body.media_key), None
    )
    allowed = any(
        f["key"] == origin and f.get("supplied") and f["kind"] == "image"
        for f in s["_files"]
    )
    if not allowed:
        raise HTTPException(422, "Escolha uma foto original enviada por você.")
    if origin in s.get("_contributed", []):
        raise HTTPException(409, "Foto já enviada para revisão.")

    def submit():
        with Session.begin() as db:
            bid = s["confirmed"]
            target = db.scalar(
                select(schema.Merge.target).where(schema.Merge.source == bid)
            )
            building = db.get(Building, target or bid)
            if not building:
                raise HTTPException(
                    409, "O cadastro ainda precisa de uma referência independente."
                )
            blob = (STORE / s["investigation_id"] / origin).read_bytes()
            iid, created = add_image(db, building.id, blob, body.metadata)
            if created:
                building.updated_at = time.time()

    try:
        await asyncio.to_thread(submit)
    except (ValueError, OSError):
        raise HTTPException(422, "Verifique a atribuição e a autorização da imagem.")
    except (IntegrityError, StaleDataError):
        raise HTTPException(409, "O cadastro mudou. Tente novamente.")
    s.setdefault("_contributed", []).append(origin)
    put(s)
    return {"submitted": True}


@app.get(API + "/buildings/{id}/photo/{index}")
async def reference_photo(id: str, index: int):
    refs = INDEX.get(id, {}).get("references", [])
    if not 0 <= index < len(refs):
        raise HTTPException(404)
    path = library.REFERENCES / refs[index]["file"]
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg")


@app.get(API + "/buildings/{id}")
async def building(id: str, request: Request):
    if id in INDEX:
        return {k: v for k, v in INDEX[id].items() if k != "references"}
    with Session() as db:
        target = db.scalar(select(schema.Merge.target).where(schema.Merge.source == id))
        if target and target in INDEX:
            return {
                **{k: v for k, v in INDEX[target].items() if k != "references"},
                "previous_id": id,
            }
        for r in db.scalars(select(Case).where(Case.owner == request.state.owner)):
            for b in r.payload["_found"]:
                if identity(b) == id:
                    return dict(**b, id=id)
    raise HTTPException(404)


@app.delete(P + "/{id}")
async def discard(id: str, s=Depends(load)):
    task = queue.jobs.get(id)
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        queue.jobs.pop(id, None)
    remove(id)
    return {"deleted": True}


out = ROOT.parent / "frontend" / "out"
if out.is_dir():

    @app.get("/admin", include_in_schema=False)
    async def reference_ui():
        return FileResponse(out / "admin.html")

    app.mount("/", StaticFiles(directory=out, html=True), name="web")
