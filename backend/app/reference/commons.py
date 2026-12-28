"""Wikimedia Commons discovery. Proximity is only a lead, never an image association."""

import os
import ssl
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from ..config import MAX_BYTES
from ..db import Building, Session
from . import schema as s
from .images import Photo, add_image
from .ingest import create_review
from .registry import current_grant, digest, stable, validate_url

ENDPOINT = "https://commons.wikimedia.org/w/api.php"
PERMITTED = {"cc by-sa 4.0", "cc by 4.0", "cc by 3.0", "cc by-sa 3.0", "cc0", "cc0 1.0"}


def text_value(value):
    return BeautifulSoup(str(value or ""), "html.parser").get_text(" ", strip=True)[
        :500
    ]


def metadata(page):
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}

    def field(name):
        return text_value(meta.get(name, {}).get("value"))

    if not info.get("url") or not info.get("descriptionurl"):
        return None
    image = validate_url(info["url"])
    link = validate_url(info["descriptionurl"])
    if (
        urlsplit(image).hostname != "upload.wikimedia.org"
        or urlsplit(link).hostname != "commons.wikimedia.org"
        or urlsplit(link).query
        or urlsplit(image).query
    ):
        return None
    return {
        "page_id": int(page["pageid"]),
        "title": text_value(page.get("title")),
        "page_url": link,
        "original_url": image,
        "license": field("LicenseShortName"),
        "terms": field("UsageTerms"),
        "credit": field("Artist"),
        "license_url": field("LicenseUrl"),
    }


class CommonsBusy(TimeoutError):
    """Shared provider cooldown. Preserve retryability without retaining private response bodies."""

    def __init__(self, delay):
        super().__init__("Commons cooldown")
        self.delay = max(1, delay)


class Commons:
    def __init__(self, contact=None, transport=None, *, max_requests=30, deadline=None):
        contact = contact or os.getenv("WIKIMEDIA_CONTACT", "")
        if (
            not contact
            or not contact.isascii()
            or not ("@" in contact or contact.startswith("https://"))
        ):
            raise ValueError(
                "Set WIKIMEDIA_CONTACT to a monitored email or project page"
            )
        self.contact = contact
        self.transport = transport
        self.remaining = max_requests
        self.deadline = deadline or time.monotonic() + 120
        self.continuation = {}

    def pace(self, delay=0):
        """The shared database serializes callers. No network I/O while holding the lock."""
        from .facade.policy import lock

        # Recheck after every wait. A different worker may have received Retry-After.
        while True:
            with Session.begin() as db:
                source, grant = current_grant(db, "commons")
                if not grant.external_links:
                    raise ValueError("source_disabled")
                slot = lock(db, "commons")
                now = time.time()
                if delay:
                    slot.value = max(slot.value, now + delay)
                    return
                wait = max(0, slot.value - now)
                if time.monotonic() + wait >= self.deadline:
                    raise CommonsBusy(wait)
                if not wait:
                    rate = min(1.0, float(source.limits.get("downloads_per_second", 1)))
                    if rate <= 0:
                        raise ValueError("source_disabled")
                    slot.value = now + 1 / rate
                    return
            time.sleep(wait)

    def get(self, url, params=None, *, authorize=None):
        if url != ENDPOINT and (
            urlsplit(validate_url(url)).hostname != "upload.wikimedia.org"
            or not urlsplit(url).path.startswith("/wikipedia/commons/")
        ):
            raise ValueError("Invalid Commons resource")
        if self.remaining <= 0:
            raise TimeoutError("Commons request limit")
        self.remaining -= 1
        self.pace()
        if authorize:
            authorize()
        with httpx.Client(
            verify=ssl.create_default_context(),
            timeout=max(0.1, min(25, self.deadline - time.monotonic())),
            follow_redirects=False,
            headers={"User-Agent": "FindThisBuilding/1.0 (" + self.contact + ")"},
            transport=self.transport,
        ) as client:
            with client.stream("GET", url, params=params) as response:
                if (
                    response.status_code in (429, 503)
                    or "Retry-After" in response.headers
                ):
                    value = response.headers.get("Retry-After", "60")
                    try:
                        delay = (
                            int(value)
                            if value.isdecimal()
                            else parsedate_to_datetime(value).timestamp() - time.time()
                        )
                    except (ValueError, OverflowError, TypeError):
                        delay = 60
                    self.pace(max(1, delay))
                    raise CommonsBusy(delay)
                response.raise_for_status()
                limit = 2_000_000 if url == ENDPOINT else MAX_BYTES
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if time.monotonic() >= self.deadline:
                        raise TimeoutError("Commons deadline")
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("Oversize response")
        return bytes(data)

    def query(self, **params):
        import json

        data = json.loads(
            self.get(
                ENDPOINT,
                dict(
                    action="query",
                    format="json",
                    formatversion=2,
                    prop="imageinfo",
                    iiprop="url|extmetadata",
                    maxlag=5,
                    **params,
                ),
            )
        )
        if data.get("error"):
            if data["error"].get("code") == "maxlag":
                self.pace(60)
                raise CommonsBusy(60)
            raise ValueError("Commons could not complete the query")
        self.continuation = {
            k: v
            for k, v in data.get("continue", {}).items()
            if k in ("continue", "ggscontinue", "iicontinue")
            and isinstance(v, (int, str))
            and len(str(v)) <= 500
        }
        return [
            item
            for page in data.get("query", {}).get("pages", [])
            if (item := metadata(page))
        ]

    def discover(self, bid, radius=150, limit=12):
        if not 10 <= radius <= 1000 or not 1 <= limit <= 30:
            raise ValueError("Invalid search bounds")
        with Session() as db:
            _, grant = current_grant(db, "commons")
            if not grant.external_links:
                raise ValueError("No Commons metadata grant")
            b = db.get(Building, bid)
            if not b or b.latitude is None or b.longitude is None:
                raise ValueError("Building coordinates required")
            coords = f"{b.latitude}|{b.longitude}"
        leads = self.query(
            generator="geosearch",
            ggscoord=coords,
            ggsradius=radius,
            ggslimit=limit,
            ggsnamespace=6,
        )
        with Session.begin() as db:
            for lead in leads:
                # Only link the source page. Do not retain absent or unreviewed pixel data.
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
                                {"link": url, "page_id": lead["page_id"]},
                            )
                        )
                    )
            db.add(
                s.Run(
                    kind="commons",
                    status="completed",
                    fingerprint=digest([bid, radius, limit]),
                    counts={"leads": len(leads)},
                )
            )
        return leads

    def reviewed_bytes(self, page_id, photo, license_url, authorize):
        """Check the current file page, credit and reviewed grant before reading pixels."""
        authorize()
        results = self.query(pageids=int(page_id))
        if len(results) != 1:
            raise ValueError("license_drift")
        meta = results[0]
        if not (
            meta["page_id"] == page_id
            and meta["license"].lower() in PERMITTED
            and meta["license"] == photo.rights.license
            and meta["credit"]
            and meta["credit"] == photo.rights.credit
            and meta["page_url"] == photo.page_url
            and meta["original_url"] == photo.original_url
            and meta["license_url"] == license_url
            and urlsplit(license_url).hostname
            in ("creativecommons.org", "www.creativecommons.org")
        ):
            raise ValueError("license_drift")
        return self.get(photo.original_url, authorize=authorize)

    def acquire(self, bid, page_id, photo: Photo):
        from .registry import permit_image

        if photo.source_id != "commons":
            raise ValueError("Expected Commons source")
        with Session() as db:
            grant = permit_image(
                db,
                "commons",
                photo.rights,
                photo.category,
                [photo.page_url, photo.original_url],
            )
            if not grant.external_links:
                raise ValueError("Source disabled")
            if not db.get(Building, bid):
                raise ValueError("Building missing")
        results = self.query(pageids=int(page_id))
        if len(results) != 1:
            raise ValueError("Recheck source page")
        meta = results[0]
        if not (
            meta["license"].lower() in PERMITTED
            and meta["license"] == photo.rights.license
            and meta["page_url"] == photo.page_url
            and meta["original_url"] == photo.original_url
            and meta["credit"]
            and meta["credit"] in photo.rights.credit
        ):
            raise ValueError(
                "Photographer, license or URL changed. Re-check all terms before acquisition"
            )
        data = self.get(photo.original_url)
        with Session.begin() as db:
            iid, created = add_image(db, bid, data, photo)
        return {"image_id": iid, "created": created}
