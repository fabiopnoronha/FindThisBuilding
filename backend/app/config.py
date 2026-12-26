import json
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT.parent / ".env")
DATA = ROOT / "data"
STORE = Path(os.getenv("STORAGE_DIR", ROOT / "storage")).resolve()
STORE.mkdir(parents=True, exist_ok=True)
DATABASE = os.getenv("DATABASE_URL", f"sqlite:///{STORE}/research.db")
TOKEN = os.getenv("APP_TOKEN", "")
MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "40")) * 1024**2
TTL = int(os.getenv("RETENTION_DAYS", "14"))
ORIGIN = os.getenv("APP_ORIGIN", "")
Mode = Literal["quick", "deep", "advanced"]


class Limits(BaseModel):
    queries: int = Field(ge=0, le=60)
    pages: int = Field(ge=0, le=100)
    seconds: int = Field(ge=1, le=600)
    usd: float = Field(ge=0)
    candidates: int = Field(ge=1, le=5)
    iterations: int = Field(ge=1, le=10)
    frames: int = Field(ge=1, le=60)


def limits(mode):
    params = {
        "quick": (4, 8, 30, 0.15, 5, 1, 3),
        "deep": (10, 18, 150, 0.75, 5, 3, 10),
        "advanced": (24, 40, 600, 3.0, 5, 5, 24),
    }
    defaults = dict(zip(Limits.model_fields, params[mode]))
    return Limits(
        **{**defaults, **json.loads(os.getenv(mode.upper() + "_LIMITS", "{}"))}
    )


WEIGHTS = {
    "geography": 25,
    "architecture": 20,
    "identity": 15,
    "specs": 15,
    "amenities": 10,
    "landmarks": 10,
    "other": 5,
}
WEIGHTS.update(json.loads(os.getenv("EVIDENCE_WEIGHTS", "{}")))
if sum(WEIGHTS.values()) != 100 or min(WEIGHTS.values()) < 0:
    raise ValueError("Evidence weights must be nonnegative and sum to 100")
