"""Index only operator-reviewed, redistribution-authorized building material."""

import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from . import media
from .clues import cep, expand
from .config import STORE
from .db import Building, Session
from .ranking import INDEX, identity
from .web import normalize

REFERENCES = STORE / "references"
VECTORS = {}


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2)
    street: str
    number: str
    city: str
    state: str
    country: str
    neighborhood: str | None = None
    aliases: list[str] = []
    postal_code: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    developer: str | None = None
    builder: str | None = None
    architect: str | None = None
    year: int | None = None
    floors: int | None = None
    area_min: float | None = None
    area_max: float | None = None
    amenities: str | None = None
    absent: str | None = None
    architecture: str | None = None
    sources: list[str] = Field(min_length=1)
    verified_on: str
    photos: list[str] = Field(default_factory=list, max_length=12)
    image_credit: str | None = None
    redistribution_allowed: bool = False


def import_entry(record, directory):
    entry = Reference.model_validate(record)
    b = entry.model_dump(
        exclude_none=True, exclude={"photos", "redistribution_allowed"}
    )
    b["sources"] = [normalize(link) for link in entry.sources]
    b["street"] = expand(entry.street)
    if entry.postal_code:
        b["postal_code"] = cep(entry.postal_code)
        if not b["postal_code"]:
            raise ValueError("Invalid postal code")
    if entry.photos and not (entry.redistribution_allowed and entry.image_credit):
        raise ValueError("Photo credit and permission are required")
    if entry.area_min and entry.area_max and entry.area_min > entry.area_max:
        raise ValueError("Invalid area range")
    key = identity(b)
    base = INDEX.get(key, {})
    b = {**base, **b, "id": key, "reviewed": True}
    b["sources"] = list(dict.fromkeys(b["sources"] + base.get("sources", [])))
    b["aliases"] = list(dict.fromkeys(b["aliases"] + base.get("aliases", [])))
    with Session() as db:
        existing = db.get(Building, key)
        if existing and (existing.status or existing.review_locks):
            raise ValueError(
                "Managed record. Submit additional evidence through reference review"
            )
    images = []
    for filename in entry.photos:
        path = (directory / filename).resolve()
        if not path.is_relative_to(directory.resolve()) or not path.is_file():
            raise ValueError("Invalid reference path")
        blob = path.read_bytes()
        if media.signature(blob) != "image":
            raise ValueError("Expected a photo")
        with Image.open(io.BytesIO(blob)) as im:
            data = media.jpeg(im)
        filename = media.save(REFERENCES, data, "jpg")
        images.append(dict(file=filename, **media.descriptor(data)))
    b["references"] = images
    b["photo"] = f"/api/v1/buildings/{key}/photo/0" if images else None
    with Session.begin() as db:
        existing = db.get(Building, key)
        if existing:
            if existing.status or existing.review_locks:
                raise ValueError(
                    "Managed record. Submit additional evidence through reference review"
                )
            existing.payload = b
        else:
            db.add(Building(id=key, payload=b))
    INDEX[key] = b
    return key


def index_photos():
    VECTORS.clear()
    for key, b in INDEX.items():
        for i, ref in enumerate(b.get("references", [])):
            if (REFERENCES / ref["file"]).is_file():
                VECTORS[key, i] = np.array(ref["embedding"])


def neighbors(data, vector, limit):
    if not VECTORS:
        return []
    query = np.asarray(vector)
    nearest = sorted(VECTORS, key=lambda k: np.linalg.norm(query - VECTORS[k]))[:limit]
    hits = []
    for key, i in nearest:
        ref = INDEX[key]["references"][i]
        score = media.compare(data, (REFERENCES / ref["file"]).read_bytes())
        if score >= 0.65:
            hits.append((key, i, float(score)))
    return hits


if __name__ == "__main__":
    source = Path(sys.argv[1])
    for record in json.loads(source.read_text(encoding="utf8")):
        print(import_entry(record, source.parent))
