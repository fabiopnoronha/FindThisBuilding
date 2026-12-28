"""Operator commands. Migrate first using Alembic. Never run against a test fixture database."""

import argparse
import json
from pathlib import Path

from ..config import MAX_BYTES
from ..db import Session
from .catalog import Filters, browse, stats
from .exports import FORMATS, street_export
from .geography import Scope
from .images import Photo, add_image
from .imports import SOURCES, import_file
from .ingest import seed_pilot
from .registry import ORTHOPHOTO_MANIFESTS, register


def photo_file(path):
    return Photo.model_validate_json(path.read_text(encoding="utf-8"))


def photo_import(manifest):
    rows = json.loads(manifest.read_text(encoding="utf-8"))
    root = manifest.parent.resolve()
    result = []
    with Session.begin() as db:
        register(db)
        for data in rows:
            path = (root / data["file"]).resolve()
            if (
                not path.is_relative_to(root)
                or not path.is_file()
                or path.stat().st_size > MAX_BYTES
            ):
                raise ValueError("Invalid local photo")
            photo = Photo.model_validate(data["metadata"])
            if photo.source_id not in {"operator", "feed"}:
                raise ValueError("Use dedicated image source importer")
            iid, created = add_image(db, data["building_id"], path.read_bytes(), photo)
            result.append({"image_id": iid, "created": created})
    return result


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    seed = commands.add_parser(
        "seed", help="Import all pilot streets and residential candidates"
    )
    seed.add_argument("--force", action="store_true")
    bulk = commands.add_parser("import", help="Local CSV, JSON, GeoJSON or GeoPackage")
    bulk.add_argument("file", type=Path)
    bulk.add_argument("--source", choices=sorted(SOURCES), required=True)
    bulk.add_argument(
        "--namespace", required=True, help="Stable dataset key across releases"
    )
    bulk.add_argument("--layer")
    bulk.add_argument(
        "--mapping", type=Path, help="JSON mapping from canonical to local column names"
    )
    bulk.add_argument("--scope", type=Path)
    ortho = commands.add_parser(
        "orthophotos",
        help="Acquire approved 2020 tiles and crop complete parcel contexts",
    )
    ortho.add_argument("folder", type=Path)
    ortho.add_argument("--layer", choices=["all", *ORTHOPHOTO_MANIFESTS], default="all")
    ortho.add_argument("--offline", action="store_true")
    photo = commands.add_parser(
        "photos", help="Review-authorized local originals and grants"
    )
    photo.add_argument("manifest", type=Path)
    index = commands.add_parser(
        "reindex", help="Publish a compatible embedding index atomically"
    )
    index.add_argument("--model", choices=["resnet50", "resnet18"])
    index.add_argument("--download-weights", action="store_true")
    index.add_argument("--force", action="store_true")
    index.add_argument("--batch-size", type=int, default=12)
    query = commands.add_parser("search")
    query.add_argument("--filters", default="{}", help="JSON filters")
    query.add_argument("images", type=Path, nargs="*")
    commons = commands.add_parser(
        "commons", help="Discover leads or import one approved Wikimedia image"
    )
    commons.add_argument("building_id")
    commons.add_argument("--radius", type=int, default=150)
    commons.add_argument("--page-id", type=int)
    commons.add_argument("--grant", type=Path)
    roads = commands.add_parser(
        "streets",
        help="Export all public street data as JSON, road geometry as GeoJSON, or a CSV summary",
    )
    roads.add_argument("output", type=Path)
    roads.add_argument("--scope", default="br-sp-3550308")
    coverage = commands.add_parser("stats")
    coverage.add_argument("--streets", action="store_true")
    audit = commands.add_parser(
        "audit",
        help="Check object keys, permissions, model metadata and normalized vectors",
    )
    audit.add_argument(
        "--objects", action="store_true", help="Read stored objects and verify SHA-256"
    )
    cleanup = commands.add_parser(
        "purge", help="Preview expired or rejected media release"
    )
    cleanup.add_argument("--apply", action="store_true")
    revoke = commands.add_parser(
        "revoke", help="Stop serving and using a source's images"
    )
    revoke.add_argument("source")
    from .facade import cli

    cli.commands(commands)
    args = parser.parse_args()
    if args.command.startswith("facade-"):
        return cli.execute(args, parser)
    if args.command == "seed":
        return seed_pilot(args.force)
    if args.command == "import":
        mapping = json.loads(args.mapping.read_bytes()) if args.mapping else None
        scope = Scope(args.scope) if args.scope else Scope()
        return import_file(
            args.file,
            args.source,
            args.namespace,
            mapping=mapping,
            layer=args.layer,
            scope=scope,
        )
    if args.command == "orthophotos":
        from .orthophotos import collect

        return collect(args.folder, args.offline, args.layer)
    if args.command == "photos":
        return photo_import(args.manifest)
    if args.command == "commons":
        from .commons import Commons

        client = Commons()
        if bool(args.page_id) != bool(args.grant):
            raise ValueError("Use --page-id and --grant together")
        return (
            client.acquire(args.building_id, args.page_id, photo_file(args.grant))
            if args.grant
            else client.discover(args.building_id, args.radius)
        )
    if args.command == "reindex":
        from .vision import reindex

        return reindex(args.model, args.download_weights, args.batch_size, args.force)
    if args.command == "search":
        from .retrieval import search

        filters = Filters.model_validate_json(args.filters)
        if (
            len(args.images) > 12
            or sum(f.stat().st_size for f in args.images) > MAX_BYTES
        ):
            raise ValueError("Oversize input")
        with Session() as db:
            return (
                search(db, [f.read_bytes() for f in args.images], filters)
                if args.images
                else browse(db, filters)
            )
    if args.command == "streets":
        fmt = args.output.suffix.lower().lstrip(".")
        if fmt not in FORMATS:
            raise ValueError("Use .csv, .json or .geojson")
        with Session() as db:
            data = street_export(db, args.scope, fmt)
        with args.output.open("xb") as dest:
            dest.write(data)
        return {"file": str(args.output), "bytes": len(data)}
    if args.command == "stats":
        with Session() as db:
            result = stats(db)
        if not args.streets:
            result["streets"] = len(result["streets"])
        return result
    if args.command == "audit":
        from .audit import inspect_catalog

        with Session() as db:
            return inspect_catalog(db, args.objects)
    if args.command == "revoke":
        from .maintenance import revoke

        return revoke(args.source)
    if args.command == "purge":
        from .maintenance import purge

        return purge(args.apply)


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if isinstance(result, dict) and result.get("ok") is False:
        raise SystemExit(1)
