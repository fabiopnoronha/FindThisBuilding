# Identification API

Use `/api/v1` on the same origin as the site. Interactive OpenAPI is available at `/docs` with JSON at `/openapi.json`. The default local installation sets an HttpOnly, SameSite=Strict `ftb` cookie. Preserve it across calls. A configured `APP_TOKEN` enables single-workspace access via `Authorization: Bearer <secret>` or `POST /session` with JSON `{"token":"..."}`. All callers with that secret share a workspace. For untrusted tenants use separate deployments pending multi-user authentication.

## Example

```python
import httpx
import time

with httpx.Client(base_url="http://localhost:3000/api/v1/") as client:
    start = client.post("investigations", json={
        "text": "Av. Paulista, 1337",
        "mode": "quick",
        "clues": {"city": "São Paulo"}
    }).raise_for_status().json()
    path = "investigations/" + start["investigation_id"]
    while True:
        state = client.get(path + "/status").raise_for_status().json()
        if state["status"] in ("failed", "completed"):
            break
        time.sleep(1)
    print(client.get(path + "/export").raise_for_status().json())
```

## Contract

| Method | Route | Response or purpose |
|---|---|---|
| GET | /health | Health and count of indexed addresses |
| GET | /fields | Accepted clue keys mapped to Portuguese labels |
| GET | /investigations | Last 30 investigations of this workspace |
| POST | /investigations | 202 with UUID and initial state |
| GET | /investigations/{id} | Public fields of this investigation, including clues and source documents |
| GET | /investigations/{id}/status | Current stage, warnings, findings and usage |
| GET | /investigations/{id}/events | Ordered JSON event list with UTC timestamps |
| GET | /investigations/{id}/candidates | Ranked list, up to five |
| POST | /investigations/{id}/evidence | One multipart `file`, optional `?defer=true` |
| GET | /investigations/{id}/media/{key} | Private normalized JPEG from the media list |
| POST | /investigations/{id}/clues | Append evidence, apply corrections and re-run |
| POST | /investigations/{id}/retry | Same input shape as clues. Send `{}` for a new pass |
| POST | /investigations/{id}/confirm | `{"building_id":"…"}` records a private decision |
| POST | /investigations/{id}/reject | Same body, excludes the candidate and recomputes |
| GET | /investigations/{id}/export | Download `identification.json` |
| DELETE | /investigations/{id} | Cancel the job, remove the case and delete its directory |
| GET | /buildings/{id} | Indexed record or a discovered building visible to this workspace |
| GET | /buildings/{id}/photo/{index} | Authorized reference image, zero-based |
| GET | /parcels | Local parcel rings in longitude/latitude order |

Create/update accepts `text`, `urls`, `mode` (quick/deep/advanced), `radius` (50–25,000 meters), `clues` and `defer`. Use strings for all clue values. Example correction `{"clues":{"area":"90","parking":null,"amenities":"academia; sauna"}}`. Null suppresses the field even on subsequent reanalysis. Messages are additive, with recent clues taking precedence. To batch attachments, create with `{"defer":true}`, upload each with `?defer=true`, then submit `POST .../retry`. The deferred flag only applies to creation and upload.

Jobs progress through draft, queued, running, completed or failed. A completed job can have `result: null` or an inconclusive top candidate. A candidate includes `building_id`, `building_name`, `address` (street, number, neighborhood, city, state, country, postal_code, latitude, longitude), `verification_status`, `confidence_score`, `evidence_coverage`, `evidence`, `contradictions`, `sources`, `google_maps_url` and nullable `street_view_url`. Evidence includes field, value, supporting quote, origin, inference flag, observed value, category and status. Unknown address components are nullable. The export includes investigation ID, UTC date, state, duration, accumulated usage and estimated USD, confirmation ID, result and its alternatives. Treat evidence quotes as sensitive.

Write requests need Content-Length. Errors use a JSON `detail`. Expect 401 for a missing key, 403 for an unexpected browser origin, 404 for inaccessible records, 409 for edits during processing, 411 for absent length, 413 for size, 422 for invalid input and 429 for rate limits. The service accepts at most 12 explicit URLs per request, 20 URLs in a case, 30 files and 80,000 total text characters. Poll after submitting before another edit.


## Internal reference API

All routes below are relative to `/api/v1/reference`. If set, `APP_TOKEN` still applies. Supply the independent `X-Reference-Token` header or call `POST /session` with a JSON `token` to obtain the eight-hour HttpOnly reviewer cookie. `DELETE /session` clears that cookie. Access is disabled with a 503 response if the server's `REFERENCE_ADMIN_TOKEN` has fewer than 24 characters. Use TLS and keep tokens out of query strings.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /coverage | Counts for the whole catalog, inside and buffered geography, streets, image categories and coverage objectives |
| GET | /sources | Sources, limitations, credits and latest permissions |
| GET | /runs | Recent ingestion runs and counts, optional limit from 1 to 100 |
| GET | /buildings | Filterable and paginated directory |
| GET | /buildings/{bid} | Source records, evidence, addresses, towers, alternative names, images, membership, review history and visual neighbors |
| GET | /buildings/{bid}/panorama | Optional browser configuration for an on-demand official panorama |
| GET | /map | Filtered map points |
| GET | /streets?street=... | Street spelling variants, CEP and CODLOG segments, observations and road sections |
| GET | /streets/export | Public street data in `format=json`, `csv` or `geojson` for one `scope` |
| GET | /boundaries, /geometries | Active neighborhood polygons and building shapes |
| GET | /layers/{layer} | Compressed GeoJSON for roads, footprints or context |
| GET | /tiles/{z}/{x}/{y}.pbf | Local MapLibre vector tiles at zoom levels 9 through 15 |
| GET | /reviews | Outstanding reviews and linked buildings |
| GET | /images/{iid} | Display-authorized JPEG derivative, `size=thumbnail` or `model` |
| POST | /buildings/{bid}/images | Multipart `file` and JSON string `metadata` using the [photo manifest schema](REFERENCE_DATABASE.md) |
| POST | /buildings/{bid}/review | One review decision with the current revision and a reason |
| POST | /search | Multipart visual search with one to twelve repeated `files`, JSON string `filters` and optional JSON string `groups` |

Directory and map filters include `q`, `street`, `neighborhood`, `zone` (inside, buffer or any), `status`, `quality`, `source`, `decade`, `has_images`, `min_images`, `category`, `attributes` (a JSON object), `limit` and `offset`. Supply `latitude`, `longitude` and `radius_m` together. Browser filters use query parameters. Multipart filters use typed JSON. Example from an authorized local terminal with the reviewer token in an environment variable and workspace authentication disabled.

```sh
curl --fail -H "X-Reference-Token: $REFERENCE_ADMIN_TOKEN" \
  -F 'files=@/private/entrance.jpg' -F 'files=@/private/lobby.jpg' \
  -F 'filters={"neighborhood":"Itaim Bibi","zone":"inside"}' \
  -F 'groups=["camera-a","camera-b"]' \
  http://localhost:3000/api/v1/reference/search
```

Supply one group per file and reuse a group for frames from one recording. The service returns at most five candidates and can return `insufficient_evidence` with a reason even if the candidate list is nonempty. Cosine similarity is a retrieval metric. An API consumer must respect the status and the verification, contradiction and source fields before displaying a conclusion.

Send a review decision such as `{"revision":3,"action":"correct","fields":{"number":"21A"},"reason":"Confirmed on the documented entrance plaque"}` only after reading that revision. A 409 requires a reload. Valid actions also include `verify`, `add_evidence`, `add_entrance`, `link`, `resolve`, `merge`, `split`, `approve_image`, `reject_image`, `recategorize` and `move_image`. Supply `image_id` for image actions and both `target_id` and `target_revision` for two-building actions. Check OpenAPI for the full request models.

The regular workspace route `POST /api/v1/investigations/{id}/contribute` accepts JSON with `consent: true`, `media_key` and a `metadata` photo object. It requires a confirmed, independently indexed building and a deliberately supplied original still. Only the new, permissioned copy enters the review queue. Reject it and purge unneeded assets to withdraw it. Ordinary confirmation never grants image rights.

## Protected façade workflow

All paths below are relative to `/api/v1/reference/facades` and require the normal reference session or `X-Reference-Token` and any application access boundary. Writes and redacted previews additionally require the matching personal `X-Facade-Key`. Never use that key as a URL parameter. Derive roles on the server. The API has no file path, arbitrary URL fetch, ordering or payment endpoint.

| Method | Path | Additional authorization and semantics |
| --- | --- | --- |
| GET | `/coverage` | Counts by area, remaining slots, open tasks, budget and expansion readiness. A fresh catalog includes a read-only `trial_preview`. |
| POST | `/plan` | Planner only. Prepare the first wave without external effects. Repeated calls retain existing task IDs. |
| POST | `/sites/{site_id}/check` | Planner only. Send the current building `revision`, a meaningful `reason` and boolean `attested`. |
| GET | `/items?task=…&offset=0&limit=50` | Private delivery summaries, review history and current revision. At most 100 per page. No raw schedules, private object paths or split labels. |
| GET | `/items/{iid}/preview?role=privacy` | Use the applicable review role. The first preview is privacy-only. Identity and rights reviewers can inspect after privacy clearance. JPEG responses are private and non-cacheable. |
| POST | `/items/{iid}/decision` | Submit `action`, `revision`, `building_revision`, inspected `derivative` SHA-256, `reason` and `attested`. Return the new status and revisions. |

Use `privacy`, `identity`, `rights`, `distinct`, `duplicate` or `reject`. The last three require the identity role. A wrong personal credential returns 403. An inaccessible preview returns 404. A stale decision returns 409. Invalid evidence or reviewer separation returns 422. Refresh before a new decision. The general `/review` endpoint cannot approve these items. Use [the operator CLI](docs/reference/facade-pilot.md) for intake, stronger redactions, source policies, explicit withdrawal, cleanup and indexing. The [offline study](evaluation/facade/README.md) has no HTTP endpoints.
