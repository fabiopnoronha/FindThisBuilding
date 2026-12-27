"""Frozen visual encoders and all-or-nothing publication of compatible indexes."""

import hashlib
import io
import os
import tempfile
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from PIL import Image
from sqlalchemy import select, update

from ..db import Session
from . import schema as s
from .images import SEARCHABLE
from .registry import Access, digest
from .storage import objects

INFERENCE_LOCK = threading.Lock()


class EncoderUnavailable(RuntimeError):
    pass


def normalized(vectors, dimension):
    array = np.asarray(vectors, dtype=np.float32)
    if array.ndim != 2 or array.shape[1] != dimension or not np.isfinite(array).all():
        raise ValueError("Invalid embedding dimensions or values")
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    if np.any(norms < 1e-9):
        raise ValueError("Zero vector")
    return np.ascontiguousarray(array / norms, dtype="<f4")


class TorchEncoder:
    """Global average pooling features, no classifier or trainable parameters."""

    def __init__(self, name, download=False):
        try:
            import torch
            import torchvision
            from torchvision import models
        except ImportError as e:
            raise EncoderUnavailable("Install requirements-vision.txt") from e
        choices = {
            "resnet50": (models.resnet50, models.ResNet50_Weights.IMAGENET1K_V2, 2048),
            "resnet18": (models.resnet18, models.ResNet18_Weights.IMAGENET1K_V1, 512),
        }
        if name not in choices:
            raise EncoderUnavailable("Unsupported visual encoder")
        constructor, weights, self.dim = choices[name]
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        if self.device == "cpu":
            torch.set_num_threads(
                max(1, min(8, int(os.getenv("REFERENCE_CPU_THREADS", "3"))))
            )
        file = (
            Path(torch.hub.get_dir())
            / "checkpoints"
            / Path(urlsplit(weights.url).path).name
        )
        if not file.exists():
            if not download:
                raise EncoderUnavailable(
                    "Weights missing. Run reindex --download-weights"
                )
            weights.get_state_dict(progress=False, check_hash=True)
        with file.open("rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        if not sha.startswith(file.stem.split("-")[-1]):
            raise EncoderUnavailable("Invalid weight digest")
        if (
            name == "resnet50"
            and sha
            != "11ad3fa62ca79e40addfd354a8ec4b7c75143b3038b8d2a807fbc68deab379ca"
        ):
            raise EncoderUnavailable("Unexpected ResNet-50 weights")
        net = constructor(weights=weights)
        if net.fc.in_features != self.dim:
            raise EncoderUnavailable("Unexpected encoder layout")
        net.fc = torch.nn.Identity()
        self.net = net.requires_grad_(False).to(self.device).eval()
        self.transform = weights.transforms()
        self.metadata = {
            "name": name,
            "model_version": f"torch={torch.__version__},torchvision={torchvision.__version__}",
            "weights": f"{weights}:{sha}",
            "dimensions": self.dim,
            "preprocessing": f"masked-rgb-1280-lanczos-jpeg91-v1:{self.transform!r}",
        }
        self.id = digest(self.metadata)

    def encode(self, inputs):
        batch = []
        for data in inputs:
            with Image.open(io.BytesIO(data)) as image:
                batch.append(self.transform(image.convert("RGB")))
        with INFERENCE_LOCK, self.torch.inference_mode():
            result = self.net(self.torch.stack(batch).to(self.device)).cpu().numpy()
        return normalized(result, self.dim)


@lru_cache(maxsize=2)
def encoder(name, download=False):
    return TorchEncoder(name, download)


def active_model(db):
    return db.scalars(
        select(s.ModelIndex).where(s.ModelIndex.active.is_(True))
    ).one_or_none()


def eligible_assets(db):
    access = Access(db)
    return {
        image.asset_id
        for image in db.scalars(select(s.Image).where(s.Image.status.in_(SEARCHABLE)))
        if access.permits(image, "machine_learning")
    }


def reindex(name=None, download=False, batch_size=12, force=False, model=None):
    if not 1 <= batch_size <= 128:
        raise ValueError("Use a batch size between 1 and 128")
    model = model or encoder(
        name or os.getenv("REFERENCE_ENCODER", "resnet50"), download
    )
    if model.id != digest(model.metadata):
        raise ValueError("Invalid encoder signature")
    with Session.begin() as db:
        run = s.Run(kind="reindex", status="running", fingerprint=model.id)
        db.add(run)
        db.flush()
        run_id = run.id
    try:
        # Never hold a SQLite writer lock across neural inference. Only publish
        # once all batches validate, with read-time checks for grants and changes.
        with Session() as db:
            permitted = eligible_assets(db)
            if not permitted:
                raise ValueError("No approved, ML-authorized images")
            existing = set(
                db.scalars(
                    select(s.Embedding.asset_id).where(s.Embedding.model_id == model.id)
                )
            )
            pending = [
                (aid, path)
                for aid, path in db.execute(
                    select(s.ImageAsset.id, s.ImageAsset.model_image).order_by(
                        s.ImageAsset.id
                    )
                )
                if aid in permitted and (force or aid not in existing)
            ]
        with tempfile.SpooledTemporaryFile(max_size=16 * 1024**2) as stage:
            for start in range(0, len(pending), batch_size):
                group = pending[start : start + batch_size]
                with Session() as db:
                    access = Access(db)
                    allowed = {
                        im.asset_id
                        for im in db.scalars(
                            select(s.Image).where(
                                s.Image.asset_id.in_([i for i, _ in group]),
                                s.Image.status.in_(SEARCHABLE),
                            )
                        )
                        if access.permits(im, "machine_learning")
                    }
                if len(allowed) != len(group):
                    raise RuntimeError("Image grant changed")
                vectors = normalized(
                    model.encode([objects().get(path) for _, path in group]), model.dim
                )
                if len(vectors) != len(group):
                    raise ValueError("Incomplete embedding batch")
                stage.write(vectors.tobytes())
            stage.seek(0)
            with Session.begin() as db:
                if permitted != eligible_assets(db):
                    raise RuntimeError(
                        "Grants or image selection changed. Retry reindex"
                    )
                record = db.get(s.ModelIndex, model.id)
                if not record:
                    record = s.ModelIndex(id=model.id, **model.metadata)
                    db.add(record)
                    db.flush()
                for aid, path in pending:
                    asset = db.get(s.ImageAsset, aid)
                    if asset.model_image != path:
                        raise RuntimeError("Image changed during indexing")
                    vec = stage.read(model.dim * 4)
                    if len(vec) != model.dim * 4:
                        raise RuntimeError("Incomplete index")
                    if aid in existing:
                        db.execute(
                            update(s.Embedding)
                            .where(
                                s.Embedding.model_id == model.id,
                                s.Embedding.asset_id == aid,
                            )
                            .values(vector=vec)
                        )
                    else:
                        db.add(s.Embedding(asset_id=aid, model_id=model.id, vector=vec))
                    asset.embedding_status = "ready"
                db.execute(
                    update(s.ModelIndex)
                    .where(s.ModelIndex.active, s.ModelIndex.id != model.id)
                    .values(active=False)
                )
                db.flush()
                record.active = True
                run = db.get(s.Run, run_id)
                run.status = "completed"
                run.counts = {
                    "encoded": len(pending),
                    "indexed": len(permitted),
                    "dimensions": model.dim,
                }
                counts = run.counts
        return {"run": run_id, "model": model.id, "name": record.name, **counts}
    except Exception as e:
        with Session.begin() as db:
            db.execute(
                update(s.Run)
                .where(s.Run.id == run_id)
                .values(status="failed", error=type(e).__name__)
            )
        raise


def exact_cosine(queries, references, dimensions):
    """Dense scores, no approximate index. Reference order is preserved."""
    q = normalized(queries, dimensions)
    x = normalized(references, dimensions)
    try:
        import faiss
    except ImportError:
        return np.clip(q @ x.T, -1, 1)
    index = faiss.IndexFlatIP(dimensions)
    index.add(x)
    scores, indices = index.search(q, len(x))
    result = np.empty_like(scores)
    np.put_along_axis(result, indices, scores, axis=1)
    return np.clip(result, -1, 1)
