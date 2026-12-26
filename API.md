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
