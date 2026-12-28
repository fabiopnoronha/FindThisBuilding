"""Bounded Commons lead generation. No originals are downloaded by this command."""

import math
import time
from collections import defaultdict

from sqlalchemy import select

from ...db import Building, Session
from .. import schema as s
from ..commons import Commons
from ..geography import transform_for
from ..ingest import create_review
from ..registry import current_grant, digest, stable
from .plan import GEO, eligible
from .policy import lock


def discover(
    *, apply=False, network=False, requests=25, radius=150, seconds=120, client=None
):
    if not (1 <= requests <= 100 and 10 <= radius <= 500 and 1 <= seconds <= 240):
        raise ValueError("Invalid discovery limits")
    transform = transform_for("EPSG:4326", GEO.metric_crs)
    cells = defaultdict(list)
    with Session() as db:
        _, grant = current_grant(db, "commons")
        if not grant.external_links:
            raise ValueError("Commons lead storage not permitted")
        for site, b in db.execute(
            select(s.FacadeSite, Building)
            .join(Building)
            .where(s.FacadeSite.active)
            .order_by(Building.id)
        ):
            if not eligible(db, site, b):
                continue
            x, y = transform.transform(b.longitude, b.latitude)
            cells[(math.floor(x / (radius / 2)), math.floor(y / (radius / 2)))].append(
                (b.id, b.latitude, b.longitude)
            )
        previous = {
            r.details.get("page_id")
            for r in db.scalars(select(s.Review).where(s.Review.kind == "nearby_photo"))
        }
    report = {"cells": len(cells), "requests": 0, "new_leads": 0, "images": 0}
    if not apply or not cells:
        return report
    if not network:
        raise ValueError("Network access disabled")
    deadline = time.monotonic() + seconds
    client = client or Commons(max_requests=requests, deadline=deadline)
    fingerprint = digest([list(cells.values()), radius, grant.id])
    with Session.begin() as db:
        lock(db, "facade_discovery")
        cursor = db.scalar(
            select(s.Run)
            .where(
                s.Run.kind == "facade_discovery",
                s.Run.fingerprint == fingerprint,
                s.Run.status == "in_progress",
            )
            .order_by(s.Run.created_at.desc())
        )
        if cursor is None:
            cursor = s.Run(
                kind="facade_discovery",
                fingerprint=fingerprint,
                status="in_progress",
                counts={"cell": 0, "continuation": {}},
            )
            db.add(cursor)
            db.flush()
        run_id = cursor.id
        position = cursor.counts
    for idx, points in enumerate(cells.values()):
        if idx < position["cell"]:
            continue
        bid, lat, lon = points[0]
        continuation = position["continuation"] if idx == position["cell"] else {}
        while report["requests"] < requests and time.monotonic() < deadline:
            report["requests"] += 1
            before = report["new_leads"]
            leads = client.query(
                generator="geosearch",
                ggscoord=f"{lat}|{lon}",
                ggsradius=radius if len(points) == 1 else math.ceil(radius * 1.71),
                ggslimit=30,
                ggsnamespace=6,
                **continuation,
            )
            with Session.begin() as db:
                lock(db, "facade_discovery")
                cursor = db.get(s.Run, run_id)
                active = current_grant(db, "commons")[1]
                if not active.external_links or active.id != grant.id:
                    raise ValueError("Commons disabled")
                if cursor.status != "in_progress" or cursor.counts != position:
                    raise ValueError("Another discovery worker advanced this area")
                for lead in leads:
                    if lead["page_id"] in previous:
                        continue
                    previous.add(lead["page_id"])
                    url = lead["page_url"]
                    rid = stable("commons", bid, url)
                    if not db.get(s.ExternalReference, rid):
                        db.add(
                            s.ExternalReference(
                                id=rid,
                                building_id=bid,
                                source_id="commons",
                                url=url,
                                kind="nearby_photo",
                                status="unverified",
                            )
                        )
                        db.add(
                            s.Review(
                                **create_review(
                                    bid,
                                    "nearby_photo",
                                    {
                                        "link": url,
                                        "page_id": lead["page_id"],
                                        "search_area": [p[0] for p in points],
                                    },
                                )
                            )
                        )
                        report["new_leads"] += 1
                more = bool(client.continuation and continuation != client.continuation)
                position = {
                    "cell": idx if more else idx + 1,
                    "continuation": client.continuation if more else {},
                    "requests": position.get("requests", 0) + 1,
                    "new_leads": position.get("new_leads", 0)
                    + report["new_leads"]
                    - before,
                }
                cursor.counts = position
                if position["cell"] == len(cells):
                    cursor.status = "completed"
            if not more:
                break
            continuation = client.continuation
    report["remaining_cells"] = len(cells) - position["cell"]
    return report
