"""Private operator commands. No network, writes or acquisition by default."""

import argparse
import json
import os
from pathlib import Path

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from ...db import Session
from .. import schema as s
from ..vision import reindex
from . import intake, policy
from .discovery import discover
from .plan import check_site, plan
from .report import coverage, export_tasks
from .review import Decision, decide, remask


def commands(group):
    def add(name, description):
        parser = group.add_parser(
            "facade-" + name, help=description, description=description
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Commit reviewed changes. Default is metadata preview only.",
        )
        return parser

    p = add("plan", "Allocate available sites without ordering photos")
    p.add_argument(
        "--full",
        action="store_true",
        help="Expansion requires accepted trial and separate approval",
    )
    p = add("check-site", "Record an independent entrance check")
    p.add_argument("task")
    p.add_argument("--revision", required=True, type=int)
    p.add_argument("--reason", required=True)
    p = add("export", "Write public checked assignments to a new private JSON file")
    p.add_argument("output", type=Path)
    p.add_argument("--kind", required=True, choices=("archive", "field"))
    p.add_argument("--window", required=True)
    p = add("discover", "Collect metadata leads only for checked sites")
    p.add_argument("--requests", type=int, default=25)
    p.add_argument("--radius", type=int, default=150)
    p.add_argument("--seconds", type=int, default=120)
    p.add_argument("--network", action="store_true")
    for key in ("ingest", "resume"):
        p = add(
            key,
            "Validate or process a licensed delivery"
            if key == "ingest"
            else "Resume the exact submitted delivery",
        )
        p.add_argument("manifest", type=Path)
        if key == "ingest":
            p.add_argument("authorization", type=Path)
            p.add_argument(
                "--approved-sha256",
                help="Independently verified SHA-256 of the reviewed approval file",
            )
        p.add_argument("--limit", type=int, default=25)
        p.add_argument("--seconds", type=int, default=120)
        p.add_argument(
            "--network", action="store_true", help="Allow reviewed Commons files only"
        )
        p.add_argument(
            "--index",
            action="store_true",
            help="Rebuild once after deliveries, only for approved live assets",
        )
    group.add_parser("facade-coverage", help="Private totals, missing slots and tasks")
    p = add("withdraw", "Block one item, one agreement or a complete source")
    p.add_argument("kind", choices=("contract", "item", "source"))
    p.add_argument("target")
    p.add_argument("--reason", required=True)
    p = add("policy", "Append a new source policy with independent proof")
    p.add_argument("policy", type=Path)
    p = add(
        "review", "Sign a review decision bound to current revisions and derivative"
    )
    p.add_argument("item")
    p.add_argument("decision", type=Path)
    p = add("mask", "Add privacy masks and invalidate related approvals")
    p.add_argument("item")
    p.add_argument("rectangles", type=Path)
    p.add_argument("--revision", required=True, type=int)
    p.add_argument("--reason", required=True)
    p = group.add_parser(
        "facade-schema", help="JSON Schema for private operator documents"
    )
    p.add_argument("name", choices=("manifest", "authorization", "decision"))


def run(args):
    cmd = args.command.removeprefix("facade-")
    if cmd == "schema":
        return {
            "manifest": policy.Manifest,
            "authorization": policy.Authorization,
            "decision": Decision,
        }[args.name].model_json_schema()
    if cmd == "coverage":
        with Session() as db:
            return coverage(db)

    def actor(role):
        return (
            policy.principal(os.getenv("FACADE_REVIEW_KEY", ""), role)
            if args.apply
            else None
        )

    if cmd in ("ingest", "resume"):
        user = actor("registrar")
        if args.apply and args.network and os.getenv("REFERENCE_FACADE_NETWORK") != "1":
            raise ValueError("Network disabled")
        result = intake.ingest(
            args.manifest,
            getattr(args, "authorization", None),
            approved_sha256=getattr(args, "approved_sha256", None),
            apply=args.apply,
            actor=user,
            limit=args.limit,
            seconds=args.seconds,
            network=args.network,
        )
        if args.index and args.apply:
            from sqlalchemy import select

            from ..vision import eligible_assets

            with Session() as db:
                active = eligible_assets(db)
                ready = any(
                    v in active
                    for v in db.scalars(
                        select(s.Image.asset_id)
                        .join(s.FacadeItem, s.Image.id == s.FacadeItem.image_id)
                        .where(
                            s.FacadeItem.batch_id == result["batch_id"],
                            s.FacadeItem.status == "accepted",
                        )
                    )
                )
            result["index"] = (
                reindex() if ready else {"skipped": "no_approved_live_assets"}
            )
        return result
    if cmd == "discover":
        actor("planner")
        return discover(
            apply=args.apply,
            network=args.network and os.getenv("REFERENCE_FACADE_NETWORK") == "1",
            requests=args.requests,
            radius=args.radius,
            seconds=args.seconds,
        )
    if cmd == "mask":
        if not args.apply:
            return {"applied": False}
        return remask(
            args.item,
            args.revision,
            json.loads(intake.file_bytes(args.rectangles, 50000)),
            args.reason,
            actor("privacy"),
        )
    with Session.begin() as db:
        if cmd == "plan":
            return plan(db, full=args.full, apply=args.apply, actor=actor("planner"))
        if cmd == "export":
            actor("planner")
            return export_tasks(
                db, args.kind, args.window, args.output if args.apply else None
            )
        if not args.apply:
            return {"applied": False, "operation": cmd}
        if cmd == "check-site":
            return check_site(
                db, args.task, args.revision, actor("planner"), args.reason
            )
        if cmd == "withdraw":
            return {
                "withdrawn": policy.grant_event(
                    db, args.kind, args.target, actor("rights"), args.reason
                )
            }
        if cmd == "policy":
            body = json.loads(intake.file_bytes(args.policy, 50000))
            return policy.append_policy(db, actor=actor("rights"), **body)
        if cmd == "review":
            decision = Decision.model_validate_json(
                intake.file_bytes(args.decision, 50000)
            )
            return decide(db, args.item, decision, actor(decision.role))
    raise ValueError("Unknown acquisition command")


def execute(args, parser: argparse.ArgumentParser):
    try:
        return run(args)
    except PermissionError:
        parser.error("Individual principal unavailable or missing required role")
    except (IntegrityError, StaleDataError):
        parser.error("Concurrent or conflicting change. Refresh before retrying.")
    except (ValueError, TypeError, OSError, httpx.HTTPError, RuntimeError) as exc:
        from pydantic import ValidationError

        # Validation errors can contain entire documents, including proof references.
        if isinstance(exc, ValidationError):
            parser.error("Invalid document. Check facade-schema and required fields.")
        if type(exc) is ValueError and str(exc) in SAFE_REASONS:
            parser.error(str(exc))
        parser.error(
            "Operation rejected. Verify scope, credentials, permission, network and private files."
        )


SAFE_REASONS = {
    "Trial acceptance required before expansion",
    "Network disabled",
    "Network access disabled",
    "Set WIKIMEDIA_CONTACT to a monitored email or project page",
    "Acquisition ceiling exceeded",
    "Independent authorization digest required",
    "Conflicting authorization revision",
    "Unknown delivery digest",
    "Unknown task",
    "Unchecked site",
    "Privacy review required",
    "Rights reviewer must be independent",
    "Stale source version",
    "Authorization does not cover this exact manifest",
    "Refresh the address and resolve conflicting assignments",
}
