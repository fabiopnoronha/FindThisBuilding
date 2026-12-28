# Façade collection pilot

A planner can prepare **25 sites and 125 slots** from the existing São Paulo reference catalog. A supplier delivers the photos. The operator does not need to take them. Planning is local, reversible by restoring the pre-intake snapshot and costs nothing. The application never places an order or contacts a photographer. New funding starts at zero.

This guide covers the controlled workflow added with Alembic `004`. Keep the existing [reference guide](../../REFERENCE_DATABASE.md) for legacy references and orthophotos. Do not import study media with the general photo importer or the customer investigation flow. Never put private images, exports, assignments, approvals, legal documents or study reports in the checkout or a public bucket.

## 1. Inspect a clean plan

Use Docker Desktop in Linux container mode on Windows. Copy `.env.example` to `.env` once and configure `REFERENCE_ADMIN_TOKEN` for the private UI. Keep a backup of both the database and reference objects. From the repository root run

```sh
docker compose up --build -d --wait
docker compose exec -w /app/backend app python -m app.reference facade-plan
docker compose exec -w /app/backend app python -m app.reference facade-plan --full
docker compose exec -w /app/backend app python -m app.reference audit --objects
```

Open [Fachadas](http://localhost:3000/admin?aba=fachadas). A fresh catalog shows a simulation until a named planner creates the private list. The UI requires HTTPS or localhost for hashing protected previews. It needs neither a Google key nor a paid search account. Only the dedicated reviewer view can request a new redacted image before acceptance.

The rest of the intake commands assume a POSIX shell in `backend` with the project virtual environment active. For a native development installation, set `STORAGE_DIR` to the absolute path of the isolated store before running

```sh
alembic upgrade head
python -m app.reference seed
python -m app.reference facade-plan
python -m app.reference facade-discover
python -m app.reference facade-ingest --help
```

A Docker operator can prefix any command with `docker compose exec -w /app/backend app` at the repository root. For private, approved files mount the delivery folder read-only using a local Compose override. Use a separate private writable mount for exported work orders. Grant the container user (UID 10001) the necessary access. For personal keys set the secret in the operator's command environment and use `docker compose exec -e FACADE_REVIEW_KEY -w /app/backend app …`. Do not bake a delivery, contract, raw operator key or private vault into the image. Native Windows file opening is not supported for intake. Linux containers enforce component-by-component path checks.

| Project geography | First sites | First originals | Expanded sites | Expanded originals |
| --- | ---: | ---: | ---: | ---: |
| Cerqueira César | 4 | 20 | 36 | 180 |
| Itaim Bibi | 7 | 35 | 70 | 350 |
| Jardim América | 1 | 5 | 1 | 5 |
| Jardim Paulista | 8 | 40 | 85 | 425 |
| Vila Nova Conceição | 5 | 25 | 58 | 290 |
| Total | 25 | 125 | 250 | 1,250 |

The counts are targets. See [facade.yaml](../../backend/data/reference/facade.yaml) and [scope.yaml](../../backend/data/reference/scope.yaml). The planner considers verified identities and addresses, canonical non-merged buildings, one inside project membership and no unresolved duplicate. It prefers wider street coverage and fewer open data issues without a street priority list. It computes connected groups over the eligible pool, including reserves. It holds out overlapping assignments and buffer-only buildings. A group that cannot fit stays out. Keep shortages visible. Never substitute a district or silently replace a previously activated building.

The December snapshot gives 20 geographic groups in the first 25, with 11 boundary or postal-code flags. **Every entrance still needs an independent check.** An existing catalog verification establishes documentary identity. Neither a municipal point nor an aerial crop proves the camera saw the named building. The 351 aerial vectors are excluded from ground-level targets.

## 2. Authorize people and reserve the study

Use independent, high-entropy keys per person. Generate one in a secrets manager, at least 32 random bytes encoded as printable characters. Provide its SHA-256 hex digest to the server securely. For a local check, read the raw key without putting it in shell history

```sh
read -rs FACADE_REVIEW_KEY
export FACADE_REVIEW_KEY
python -c 'import hashlib,os;print(hashlib.sha256(os.environ["FACADE_REVIEW_KEY"].encode()).hexdigest())'
```

The server receives `REFERENCE_FACADE_PRINCIPALS` as JSON. A schematic entry is `{"planner01":{"sha256":"<64 lower-case hex characters>","roles":["planner"]}}`. Substitute actual digests before use. Assign each personal key once. Store a private roster mapping opaque operator IDs to staff outside the app. Rotate and remove compromised keys, restart the API after changing configuration and review the audit history. The shared catalog token and the public app token never qualify as personal keys. The CLI reads `FACADE_REVIEW_KEY` only from the operator environment. Unset it when finished. Pass the browser key only in the personal review form. Disable header and body logging in proxies.

| Role | Responsibility |
| --- | --- |
| `planner` | Prepare and check sites, export assignments and request permitted metadata |
| `registrar` | Independently reconcile the authorization digest with the agreement, accept files and resume jobs |
| `privacy` | Inspect redacted derivatives and add stronger masks |
| `identity` | Verify the subject and entrance, resolve copy concerns or reject a file |
| `rights` | Clear uses independently, version source permissions and withdraw authority |
| `custodian` | Reserve the offline study and handle its private audit and scoring |

The contract and batch registrar cannot approve the photos. The rights reviewer must be different from the privacy and identity reviewers. Separate all duties where staffing permits. Use a trusted workstation and an authenticated, access-controlled gateway. This is individual key authentication, with no identity provider, legal signature service or purchase authorization built in.

Before any purchase, have the custodian reserve the sealed assignment file as described in [the evaluation guide](../../evaluation/facade/README.md). Assign distinct organizations, routes, campaigns and photographers as required there. Keep role assignments away from suppliers, ordinary operators, the search engine and the mobile app.

## 3. Activate, check and export

```sh
python -m app.reference facade-plan --apply
python -m app.reference facade-coverage
python -m app.reference facade-check-site "$TASK" --revision "$BUILDING_REVISION" --reason "$ENTRANCE_EVIDENCE" --apply
python -m app.reference facade-export "$PRIVATE/field.json" --kind field --window "$APPROVED_WINDOW"
python -m app.reference facade-export "$PRIVATE/field.json" --kind field --window "$APPROVED_WINDOW" --apply
python -m app.reference facade-export "$PRIVATE/archive.json" --kind archive --window "$APPROVED_WINDOW" --apply
```

`facade-coverage` contains sensitive assignments. Keep terminal capture private. Use the returned task ID and current building revision or use **Ver cadastro e mapa** in the UI. Check the actual public entrance number, primary or verified alternate address, applicable tower, corner lots, geographic flags and competing neighbors against independently permitted evidence. Do not use restricted imagery to label the study. Do not enter personal data, contract scans or signed URLs in reasons. Check the assignment again after a material correction. A different binding requires new review and, where needed, withdrawal and a fresh approved revision.

These commands create only local files. Without `--apply`, the export reports counts. With it, files are created exclusively with private permissions. No checked sites means zero eligible exports. Exported tasks contain an opaque identifier, confirmed public name and entrance, approximate position, outstanding perspectives, count and window. The identifiers are not customer, legal or evaluation identifiers. Send only approved assignments under a separate purchasing process. Keep provider returns and agreement approvals separate.

Each site needs two archive originals and three field captures, five local dates and sessions, at least three perspectives, and at least two independent organizations. Commission different days and angles. Require the main façade in all five frames. A view from an apartment, isolated sign or lobby, aerial view, render, panorama crop, frame sequence, screenshot, generated image or historical image cannot fill a slot. Enforce this in the human subject review. No image classifier establishes rights or independence.

For optional metadata leads, configure a monitored `WIKIMEDIA_CONTACT` and set `REFERENCE_FACADE_NETWORK=1` only after authorization. Then use

```sh
python -m app.reference facade-discover --requests 10 --radius 150 --seconds 60 --apply --network
```

The command groups nearby checked sites in metric cells. It deduplicates page IDs and saves pagination position for the unchanged scope, radius and grant. It stores page references for review. A nearby picture is a lead, never an automatic association. Shared database pacing permits at most one request per second or the lower source cap. A cooldown, restriction, maxlag or transport failure can end this invocation. Reissue it after the cooldown. No images are fetched by discovery.

## 4. Validate a private batch

The schemas come from the Pydantic models used by the worker. Generate these public schema definitions separately from actual contracts or deliveries.

```sh
python -m app.reference facade-schema manifest > "$PRIVATE/manifest.schema.json"
python -m app.reference facade-schema authorization > "$PRIVATE/authorization.schema.json"
python -m app.reference facade-schema decision > "$PRIVATE/decision.schema.json"
```

A provider supplies a version 1 manifest with a stable, reconciled organization token and at most 250 items. Keys use lower-case, pseudonymous tokens. Use the same tokens for a syndicated original, parent capture, crew, photographer, route or campaign across suppliers. Resolve aliases before approval. Splitting one supplier into two namespaces does not make it independent. A service cannot establish the truth of a vendor's origin claims from pixels alone.

| Delivery data | How to prepare it |
| --- | --- |
| `external_id`, `revision`, `task_id`, `sha256` | Use the opaque site task and a stable media revision. Hash the exact supplied bytes. |
| `file` or Commons identifiers | Prefer a relative, regular JPEG, PNG, WEBP or supported HEIC file under the manifest directory. No remote downloads from supplier URLs. A preauthorized private storage reference must be `object:original/<sha256>` in the configured store. |
| `street`, `number`, optional `tower_id` | Supply a verified entrance. Never include a unit, resident, owner or private access code. |
| `origin`, `kind`, `captured_on`, `angle` | Provide the real origin, archive or field process, local date in `YYYY-MM-DD` and visible perspective. A field job requires direct photography. |
| `capture`, `parent`, `syndication`, `session`, `photographer`, `campaign`, `route`, `edits` | Reconcile lineage independently. Use one root ID for all edits of a capture. Missing or invented origins cannot establish independence. |
| `evidence`, `evidence_ref`, `visible_neighbors`, optional `camera` | Point to the private job or physical evidence. Supply WGS84 camera coordinates with accuracy and optional heading. Camera position never sets building coordinates. |
| `masks` | Normalized rectangles with `left`, `top`, `right` and `bottom` in orientation-corrected coordinates. Cover plates, people, interiors, identifying text and other private details. |

Local input is bounded by `MAX_UPLOAD_MB` per file, 40 million pixels, 20,000 pixels per edge and one frame. Use still originals. Do not submit archives. Use a trusted delivery root without symlinks or hard links. Intake checks signatures, EXIF orientation, dimensions and integrity. Original bytes remain private. Model inputs and thumbnails strip metadata and preserve proportions. Frontal face detection is an aid. It does not reliably catch all faces or vehicle plates. Require manual masks and a separate visual privacy check. If an agreement forbids keeping the supplied original, require a supplier-redacted deliverable specifically licensed for retention or refuse it.

The rights team prepares a **separate** version 1 authorization. Never use supplier checkboxes as approval. The operator must validate the proof independently, including the identity of the party granting rights. A digest proves byte consistency only.

1. Set `manifest_sha256` from the exact delivered manifest bytes. Keep the signed original agreement and any scans in a protected evidence vault. In `terms` use an opaque `reference`, version, SHA-256 of the agreement, provider, source, Unix UTC start/end seconds and a territory list that covers `BR`. Select `feed` for a licensed delivery, `operator` for authorized local materials, or `commons` for an individually reviewed Commons original.
2. Set `sealed: true` for the study. Never mix evaluation-only and operational assets. A live batch requires a separate approval and `live_search` permission, with identities independent of the holdout. There is no switch to publish a sealed item. Release retires that study and requires a new holdout and legal review.
3. Provide exactly one `files` entry per external media ID. Each has `rights`, `purposes`, `verified_origin`, optional `fee_cents` and `share_alike`. Include the verified license label, required credit and an opaque proof reference. No signed links, embedded credentials or contract text. Explicit file exclusions win. Unknown or noncommercial, no-derivatives and incompatible terms are ineligible.
4. Explicitly authorize automated retrieval, retaining the supplied original, derivatives, internal review, commercial use, embedding generation, vector retention and the selected evaluation or live purpose at both levels. The base rights must cover storage, derivatives, display for review, machine learning and commercial use. Public display requires additional `external_display` authority. Fine-tuning, outside processors and redistribution are separate purposes, unused by this workflow. Explicitly approve the storage processor and location before enabling S3. Do not send data to third-party AI services.
5. Preserve the exact approved authorization bytes. Send their independently verified SHA-256 through a separate trusted channel to the registrar. Matching digests bind the schedule to this delivery. Reuse of a key with changed bytes, building, assignment or file schedule fails. An authorized new revision is required for a correction. A retry cannot revive a withdrawn or rejected file.

```sh
python -m app.reference facade-ingest "$DELIVERY/manifest.json" "$PRIVATE/authorization.json"
python -m app.reference facade-ingest "$DELIVERY/manifest.json" "$PRIVATE/authorization.json" --approved-sha256 "$APPROVED_SHA256" --limit 25 --seconds 120 --apply
python -m app.reference facade-resume "$DELIVERY/manifest.json"
python -m app.reference facade-resume "$DELIVERY/manifest.json" --limit 25 --seconds 120 --apply
```

The first line reads two JSON documents and does not open photographs. Inspect preflight counts, missing permissions, duplicate keys and budget. A zero-cost file still needs authorization. Set `REFERENCE_FACADE_BUDGET_CENTS` only to a separately approved cumulative limit in Brazilian centavos. Costs are reservations of eligible scheduled fees, including later rejections, not payment confirmation or an estimate of investigation costs. A failed or duplicate retry cannot double charge. The dashboard divides reservations by currently accepted originals and leaves that measure blank when none are accepted.

The worker uses the existing database for claims. One invocation runs serially, 1–250 items, 1–240 seconds, a 512 MiB batch ceiling and five-minute leases. Run one worker per SQLite catalog. Jobs check time between blocking operations. The limit is cooperative. A file or SDK timeout may outlast it. Restart `facade-resume` with the unchanged manifest after network or storage recovery. Three failed attempts lead to manual inspection. The status and sanitized reason appear under the task. Missing authority, invalid inputs and provenance conflicts require review before resubmission. Stop other writers before maintenance.

Both `--network` and the independent environment switch are required to acquire a reviewed Commons original. Provide its actual page ID, canonical HTTPS file page, canonical original URL, reviewed license URL, exact attribution and approved file hash. The client rechecks metadata, credit, license and origin before downloading, refuses redirects and compares the file digest before decoding. It never bypasses a restriction or uses Street View, Mapillary or listing pages as pixel sources. Preserve attribution and applicable adaptation terms for every derivative.

## 5. Decide and index

Use **Fachadas** to inspect and sign each decision with a personal key. The API returns the current revision, building revision and masked-image SHA-256. The private browser preview checks the digest, avoids browser caching and drops its temporary object URL after two minutes. The CLI accepts the same body.

```sh
python -m app.reference facade-review "$ITEM" "$PRIVATE/decision.json" --apply
python -m app.reference facade-mask "$ITEM" "$PRIVATE/masks.json" --revision "$ITEM_REVISION" --reason "$MASK_REASON" --apply
python -m app.reference facade-coverage
```

Start with privacy. A suspected copy must be explicitly marked `distinct` or `duplicate` after comparison with the original evidence. Confirm the real façade, public number, entrance, tower, neighbor alternatives, obstruction, reflection, angle, date and independent provenance in the identity decision. Rights review must cover attribution, derivative restrictions, source and agreement versions, commercial use and the actual purpose. Each new decision needs current revisions, an inspected derivative digest, explicit attestation and a reason. If evidence is insufficient, reject or retain for review. Alerts are review aids. Neither OCR nor a camera ray clears a photo.

For stronger redaction, `masks.json` is an array of additional rectangles. If a reviewed duplicate requires stronger masks, the earlier image loses its approvals and vector immediately. Use `[]` to apply all required additions with no further rectangles. Previously applied masks stay in force. Reinspect the new derivative.

For a separately approved live batch only, install the [optional visual dependencies](../../REFERENCE_DATABASE.md#indexing-and-visual-retrieval) and approved local weights. Coalesce publication once after review.

```sh
python -m app.reference facade-resume "$DELIVERY/manifest.json" --apply --index
python -m app.reference audit --objects
```

An all-sealed batch skips the live rebuild. The active index changes only after compatible, eligible vectors pass validation. A withdrawn image loses eligibility even if physical deletion is pending. Run the [separate study command](../../evaluation/facade/README.md) for evaluation.

Only after full acceptance of all first-wave slots and renewed authorization may a planner run `python -m app.reference facade-plan --full --apply`. No fee, order or agreement follows from that action. Resolve any missing supplier, angle, geographic slot or budget overrun separately. Do not relax the counting rules to meet the target.

## 6. Suspend, withdraw and restore

```sh
python -m app.reference facade-policy "$PRIVATE/policy.json" --apply
python -m app.reference facade-withdraw item "$ITEM" --reason "$REASON" --apply
python -m app.reference facade-withdraw contract "$CONTRACT" --reason "$REASON" --apply
python -m app.reference facade-withdraw source "$SOURCE" --reason "$REASON" --apply
python -m app.reference purge
python -m app.reference purge --apply
python -m app.reference audit --objects
```

Choose only the intended scope. Source withdrawal affects all uses of that source, including unrelated suppliers. Prefer item or contract withdrawal when sufficient. A policy document supplies `source_id`, the next integer `version`, an opaque SHA-256 `proof`, optional `expires_at` and boolean `flags` for every source permission in [the registry](../../backend/data/reference/sources.yaml). Existing rows are immutable except withdrawal. Configuration edits alone cannot grant new rights to an old image.

Pause ingestion, masking and other reference writers before purging. Preview the plan, execute it and repeat after any storage failures. The committed cleanup queue protects retries. Authorized shared objects survive. The audit must show no unexpected pending cleanup, stale embeddings or broken bindings. Clear derivative caches, staging files, controlled local downloads and private study outputs when authority ends. Neither the database nor a successful object deletion erases prior backups or versioned bucket history.

Use private encrypted storage with a retention period limited by contract, purpose and applicable privacy rules. Explicitly schedule noncurrent object-version deletion and backup expiration. Maintain an independently protected withdrawal log and proof retention schedule. On restore isolate the host, restore the database and object snapshot together, reapply grants and withdrawals since the snapshot, purge, audit, reindex and review the study locks before restoring any access. A downgrade to `003` is refused while controlled photos remain linked or cleanup is outstanding. Prefer a coordinated pre-intake snapshot for rollback. Never serve the old application over a database containing sealed photos.
