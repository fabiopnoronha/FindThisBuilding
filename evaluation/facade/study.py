"""Explicit, one-use study plans and approvals kept outside the repository."""

import hashlib
import json
import os
import stat
import time
from typing import Literal

from pydantic import Field, StrictBool
from sqlalchemy.exc import IntegrityError

from app.db import Session
from app.reference import schema as s
from app.reference.facade.policy import Checksum, Strict
from app.reference.images import Mask
from app.reference.vision import encoder

from . import BACKEND
from .benchmark import check_lock, evaluate, fingerprint, precommit, require
from .catalog import inventory, isolated, roster
from .split_check import guard
from .variants import features


class Inspection(Strict):
    derivative: Checksum
    background_cleared: StrictBool = False
    signage_checked: StrictBool = False
    sign_masks: list[Mask] = Field(default_factory=list, max_length=50)


class Approval(Strict):
    stage: Literal["Trial", "Development", "Final"]
    snapshot: Checksum
    reviewed: dict[str, Inspection]
    provenance_reconciled: StrictBool = False
    leakage_privacy_rights_audit_passed: StrictBool = False
    independent_absent_sites_justification: Checksum | None = None


def write(path, value):
    # A failed write or interrupted blind attempt must not silently become a rerun.
    data = json.dumps(value, sort_keys=True, allow_nan=False, indent=2).encode()
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as dest:
        dest.write(data)
        dest.flush()
        os.fsync(dest.fileno())
    return hashlib.sha256(data).hexdigest()


def read(path, expected=None):
    require(
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_size <= 32 * 1024 * 1024,
        "invalid sealed file",
    )
    raw = path.read_bytes()
    if expected is not None:
        require(
            hashlib.sha256(raw).hexdigest() == expected, "sealed file digest mismatch"
        )
    return json.loads(raw)


def private_dir(vault):
    require(
        vault and vault.is_absolute() and not vault.is_symlink(),
        "absolute private vault required",
    )
    root = vault.resolve(strict=True)
    require(
        root.is_dir() and not root.is_relative_to(BACKEND.parent),
        "use an external vault",
    )
    if os.name == "posix":
        require(
            stat.S_IMODE(root.stat().st_mode) & 0o077 == 0
            and root.stat().st_uid == os.getuid(),
            "use private vault permissions",
        )
    return root


def stage(wave):
    return "Final" if wave in ("Calibration", "Blind") else wave


def collect(root, wave):
    plan = read(root / "roster.json")
    with Session() as db:
        require(plan == roster(db), "geography or assignment changed")
        rows = inventory(db, plan, wave)
        isolated(db, plan, rows, wave)
    needed = {"Trial": 125, "Development": 250, "Final": 1250}[stage(wave)]
    require(len(rows) == needed, "incomplete authorized photo set")
    return plan, rows


def template(plan, rows, wave):
    return Approval(
        stage=stage(wave),
        snapshot=fingerprint([plan, rows]),
        reviewed={
            r["image"]: Inspection(derivative=r["derivative_sha256"]) for r in rows
        },
    ).model_dump(mode="json")


def reviewed(root, wave, digest):
    require(digest, "independent approval digest is required")
    approval = Approval.model_validate(
        read(root / (stage(wave) + "-review.json"), digest)
    )
    plan, rows = collect(root, wave)
    require(
        approval.snapshot == fingerprint([plan, rows])
        and approval.stage == stage(wave)
        and approval.provenance_reconciled
        and approval.leakage_privacy_rights_audit_passed,
        "unapproved or stale study",
    )
    require(set(approval.reviewed) == {r["image"] for r in rows}, "wrong review set")
    for r in rows:
        review = approval.reviewed[r["image"]]
        require(
            review.background_cleared
            and review.signage_checked
            and review.derivative == r["derivative_sha256"],
            "outstanding image review",
        )
        r.update(
            visible_others=[],
            sign_masks=[box.model_dump() for box in review.sign_masks],
            approval=digest,
        )
    guard(plan, rows, wave if stage(wave) != "Final" else None)
    return plan, rows, approval.independent_absent_sites_justification is not None


def reserve_blind(plan):
    # Opaque lock per enrolled study cohort, independent of vault, model and file names.
    # Include all identities, never roles, labels, paths, or answers in the application DB.
    try:
        with Session.begin() as db:
            for entry in plan:
                db.add(
                    s.FacadeControl(
                        key="study-" + fingerprint(entry["id"]), value=time.time()
                    )
                )
    except IntegrityError:
        raise ValueError("study already consumed, a new holdout is required") from None


def score(root, wave, digest, lock_digest, cost):
    dest = root / (wave + "-report.json")
    require(not dest.exists(), "refusing to overwrite a report")
    plan, rows, independent = reviewed(root, wave, digest)
    model = encoder("resnet50", download=False)
    lock = None
    if wave == "Blind":
        require(lock_digest, "approved calibration checksum required")
        lock = read(root / "Calibration-report.json", lock_digest)
        check_lock(lock, precommit(plan, rows, model.id, independent=independent))
        require(
            lock.get("comparisons") and lock.get("gallery_identities") == 40,
            "incomplete calibration",
        )
        reserve_blind(plan)
    start = time.perf_counter()
    assets, variants = features(rows, wave, model)
    report = evaluate(
        plan, rows, wave, assets, lock, independent=independent, variants=variants
    )
    report["duration_seconds"] = time.perf_counter() - start
    report["marginal_compute_brl_cents"] = cost
    report["encoding_ms"] = variants["encoding_ms"]
    report["model"] = model.metadata
    report["camera_coverage"] = sum(
        bool(r["camera"]) for r in rows if r["partition"] == wave and r["kind"] == "Q"
    )
    report["sign_masked_images"] = sum(
        bool(r["sign_masks"]) for r in rows if r["partition"] == wave
    )
    # Recheck after potentially long CPU work. Report no scores on any drift.
    require(
        (plan, rows, independent) == reviewed(root, wave, digest),
        "study changed during evaluation",
    )
    return write(dest, report)
