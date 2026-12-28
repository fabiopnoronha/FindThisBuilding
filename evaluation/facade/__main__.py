"""Offline, non-billable façade study on an isolated host with local weights."""

import argparse
import json
import os
from pathlib import Path

from app.db import Session
from app.reference.facade.policy import principal
from app.reference.vision import EncoderUnavailable

from .catalog import readiness, roster
from .split_check import WAVE_SIZES
from .study import collect, private_dir, score, stage, template, write


def run(args):
    if args.command == "readiness":
        with Session() as db:
            return readiness(db, args.wave)
    principal(os.getenv("FACADE_REVIEW_KEY"), "custodian")
    root = private_dir(args.vault)
    if args.command == "reserve":
        with Session() as db:
            plan = roster(db)
        sha = write(root / "roster.json", plan)
    elif args.command == "template":
        plan, rows = collect(root, args.wave)
        sha = write(
            root / (stage(args.wave) + "-review.json"), template(plan, rows, args.wave)
        )
    else:
        if args.marginal_cents is not None and args.marginal_cents < 0:
            raise ValueError("Negative costs")
        sha = score(
            root, args.wave, args.approval_sha256, args.lock_sha256, args.marginal_cents
        )
    return {"command": args.command, "file_sha256": sha}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("readiness", "Show anonymous counts without loading a model"),
        ("reserve", "Reserve the private 250-site study design before procurement"),
        ("template", "Prepare an unapproved per-image audit template"),
        ("score", "Evaluate reviewed sealed assets and write one new private report"),
    ):
        p = subs.add_parser(name, help=help_text)
        if name != "reserve":
            p.add_argument("--wave", choices=WAVE_SIZES, default="Trial")
        if name != "readiness":
            p.add_argument("--vault", type=Path, required=True)
        if name == "score":
            p.add_argument("--approval-sha256", required=True)
            p.add_argument(
                "--lock-sha256", help="Approved calibration checksum for Blind"
            )
            p.add_argument(
                "--marginal-cents",
                type=int,
                help="Measured local marginal compute in BRL cents",
            )
    args = parser.parse_args()
    try:
        result = run(args)
    except (
        ValueError,
        PermissionError,
        OSError,
        KeyError,
        TypeError,
        EncoderUnavailable,
    ) as exc:
        # In particular, never echo a validation exception containing a private input.
        safe = (
            str(exc)
            if type(exc) == ValueError and len(str(exc)) < 90 and str(exc).isascii()
            else "check grants, vault, local weights and required inputs"
        )
        parser.error("Study blocked. " + safe)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
