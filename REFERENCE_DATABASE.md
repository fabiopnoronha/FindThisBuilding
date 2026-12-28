# Residential building reference database

The pilot covers all streets present in the selected extracts across Jardim Paulista, Cerqueira César, Jardim América, Itaim Bibi and Vila Nova Conceição. The map distinguishes overlap with a 250 m external buffer. Coverage is incomplete. See the [source notices](backend/data/reference/NOTICE.md) and [status](IMPLEMENTATION_STATUS.md).

## Start locally

Copy `.env.example` to `.env`. Set `REFERENCE_ADMIN_TOKEN` to an independent random secret of at least 24 characters. Run `docker compose up --build`. The container migrates and seeds automatically. Sign in at [the catalog](http://localhost:3000/admin). If you also use `APP_TOKEN`, sign in to the main app first. Never expose the internal service without HTTPS and access control.

For a native installation use the README instructions, then run these commands inside `backend` with the virtual environment activated.

```sh
alembic upgrade head
python -m app.reference seed
python -m app.reference stats
python -m app.reference search --filters '{"neighborhood":"Itaim Bibi","zone":"inside","status":"verified"}'
```

Set `REFERENCE_VISION=1` before building for CPU PyTorch and FAISS. Use `REFERENCE_IMPORTS=1` for GeoPackage and S3. Add the optional georeferenced imagery and index it with the following commands. The data and weights require network access on the first run.

```sh
docker compose exec -w /app/backend app python -m app.reference orthophotos storage/tiles
docker compose exec -w /app/backend app python -m app.reference reindex --download-weights
docker compose exec -w /app/backend app python -m app.reference stats
```

Aerial images provide geographic context only. The application accepts authorized originals for human review. Google Street View opens via an external link by default. A dedicated website-restricted `REFERENCE_STREET_VIEW_BROWSER_KEY` enables the official viewer on demand. Google images never enter storage or the embedding index.

Use `python -m app.reference --help` for local import, source discovery, indexing and withdrawal. The authenticated REST API under `/api/v1/reference` accepts the reviewer key in `X-Reference-Token`. See [OpenAPI](http://localhost:3000/docs).


## Reading the pilot

Street names are normalized search keys. Separately named sections can describe one physical road. The inventory includes postal entries without a residential match, census street samples, municipal names and all OSM ways intersecting the configured geography. It preserves unnamed ways separately. The scope has no priority-street list, price threshold, age threshold or apartment-size filter.

Use **Cobertura** to see the inside and buffer totals. Select a neighborhood, or search the street list and open a row. Select **Filtros** to combine verification status, construction decade, area, image count, source, geographic radius and data quality. The street view of the directory lists observed postal and cadastral segments even when there are zero eligible apartment buildings. Parity spans are observed minima and maxima among at least three different numbers, never official street limits. A CODLOG is a street reference.

For downloads choose **Todas as vias**. The equivalent commands write new files and refuse to replace an existing file.

```sh
python -m app.reference streets streets.json
python -m app.reference streets streets.geojson
python -m app.reference streets streets.csv
```

JSON includes normalized keys, aliases, raw spellings, postal segments, rounded census points, municipal number summaries by source file, the road network and attribution. Join `streets[].id` to `ways.features[].properties.street_id`. A null link represents an unnamed road. GeoJSON contains the full OSM ways, including the original lengths, speed limits, lane counts, directional information and surface when provided. The semicolon-delimited UTF-8 CSV is a summary. Treat CEP and CODLOG as text when opening spreadsheets. The exports omit application cases, manual edits and user media.

## Provenance and spatial matching

- `backend/data/reference/scope.yaml` selects the jurisdiction, project boundaries, source versions, metric reference system and thresholds. Each project definition is distinct from an official district. The initial five boundaries are reconstructed postal polygons. No official polygon for the real-estate meaning of each neighborhood was verified. Official district polygons are stored separately. Postal, advertised, municipal and project labels can disagree.
- Imported geometries are reprojected to WGS84 with longitude first. São Paulo distance tests use SIRGAS 2000 / UTM zone 23S, EPSG:31983. Original CRS information stays with the source. The outside buffer is 250 m. Points near an edge, lots crossing it and overlap between project areas are marked for review. A global buffer-only count excludes buildings inside another selected neighborhood.
- A new city needs a new scope ID, jurisdiction, versioned project polygons in GeoJSON, versioned sources and a suitable local metric CRS. Use `--scope` for local building imports. The bulk adapters, Brazilian parser, static map and labels are specific to São Paulo. Do not substitute a district polygon for an unverified neighborhood.
- The municipal builder reads only selected columns. It groups residences by lot and identifies mixed use where supported. A group can contain several physical towers. The CNEFE adapter counts apartment observations, uses robust coordinate medians, and drops apartment numbers and household details. Census-only and lot-only objects are candidates. Neither observation counts nor tax units are residential-unit counts.
- Candidate generation first uses source keys, addresses, CODLOG plus number, aliases and names. Resolution combines normalized street, number, spatial compatibility, footprint overlap or similar names. The default proximity check is 75 m with a 5 m parcel tolerance. Proximity alone never merges records. The original UUID remains stable after corrections. The database also supports many buildings per condominium, multiple addresses per building, alternative entrances and source-specific cadastral references.
- A corroborated street and number require a unique normalized apartment census match near the municipal position or parcel. Documentary identity additionally requires vertical residential use in 2024 and a consistent municipal building name. The typed name must appear in at least three observations and at least 80% of that municipal group without obvious truncation, or agree with the named building in the postal source. Repeated municipal rows measure consistency within one source. They do not constitute independent corroboration of a name. Conflicts, ambiguous addresses and multiple possible buildings require review. Unresolved CEPs are withheld from the main projection.
- For the separate OSM overlay, a footprint covering at least 7% of a parcel and at least 90% contained in it may be linked. Multiple qualifying outlines or a shared outline are candidates only. Spatial links and heights are inferred. The original supplier's placeholder height is discarded. No footprint alone creates a residential identity.
- The evidence view distinguishes verified, reported, inferred, conflicting and unknown values. Missing optional keys in the JSON projection mean unknown, including amenities. The source records and per-attribute evidence preserve alternative claims. The original source can be wrong, so review older names and approximate coordinates before reuse.

## Recreating public inputs

Run inside `backend` using a private cache directory outside the checkout. Install `requirements-reference.txt` first. Allow several GB of working space. The pinned manifest contains SHA-256 digests, sizes and public HTTPS locations. Downloads are sequential, bounded, and fail on redirects or mismatches. Keep raw municipal and census data out of version control.

```sh
python -m app.reference.prepare /absolute/path/to/private-cache
python -m app.reference.prepare /absolute/path/to/private-cache --offline
cd ../frontend
npm ci
npm run tiles
cd ../backend
python -m app.reference seed --force
```

The second preparation command is an optional offline replay using the same cache. To refresh one layer use `--steps boundaries census municipal municipal_streets roads footprints` with only the required names. Generate tiles using Node 22.13+ or Node 24. The MBTiles file is a public, read-only XYZ/TMS basemap, independent from application data. Review terms, input versions and field names before changing a manifest. Preserve the data license notices. Use a staging database for new vintages and inspect differences before promotion. For an unchanged version, even forced ingestion skips existing anchor and observation fingerprints. A failed input transaction rolls back the batch and retains a failed run marker.

## Importing new buildings

Provide authorized CSV, JSON array, GeoJSON FeatureCollection or GeoPackage data. Use a stable source namespace and external ID. The internal scope isolates jurisdictions. CLI sources are `operator`, `developer`, `feed`, `condominium`, `geosampa-buildings` and `osm`. The OSM adapter selects eligible building tags. Map headers to the canonical fields with a JSON object keyed by canonical name. Quoted JSON arrays may be placed in CSV cells. For a GeoPackage specify a layer with its declared CRS. See `app/reference/imports.py` for the validated schema.

```sh
python -m app.reference import permits.geojson --source developer --namespace approved-portfolio
python -m app.reference import sites.csv --source feed --namespace contracts-a --mapping columns.json
python -m app.reference import buildings.gpkg --source geosampa-buildings --namespace city --layer footprints
```

This fictitious input illustrates the schema. Keep it out of the live catalog.

```json
[{
  "external_id": "sample-001",
  "name": "Residencial de Exemplo",
  "addresses": [
    {"street": "R. de Exemplo", "number": "25-A", "kind": "pedestrian"},
    {"street": "Al. de Exemplo", "number": "102", "kind": "garage"}
  ],
  "building_type": "residential",
  "condominium_key": "sample-complex",
  "towers": ["Torre Norte", "Torre Sul"],
  "facade_materials": "Concreto aparente",
  "sizes": [80, 105],
  "evidence_status": {"facade_materials": "inferred"}
}]
```

Include historical names, commercial names, prior streets, separated entrances and tower names as explicit fields. A `link_to` must refer to a known building. Limit imports to public building-level information. Never import appraisals, unit lists, household or owner details. Third-party importers cannot assign a verified status. Use **Revisão** to correct the primary address, resolve conflicts, merge duplicate identities or split a previous merge. Every operation requires a reason and current revision. An earlier source is retained with a reversible canonical redirect. Manually locked values outrank subsequent imports.


## Controlled façade acquisition

Follow the [operator guide](docs/reference/facade-pilot.md) for any new pilot delivery. The `Fachadas` tab and `python -m app.reference facade-plan` preview the same worklist. Migration `004` attaches opaque, version-bound tasks, acquisition contracts, batches, per-file authority, decision history and a cleanup queue to the existing tables. Existing building UUIDs, references and more general category coverage goals remain intact. The five-photo goal applies only to licensed, independent, accepted main façade originals.

The [offline evaluator](evaluation/facade/README.md) uses sealed derivatives with explicit evaluation permission. The standard index and galleries exclude these files. The operator must use the controlled withdrawal and cleanup process before any rollback. Use the legacy commands below for unrelated data only.

## Authorized image workflow

The first release contains checksums and source URLs in Git. The optional `orthophotos` command gets the imagery and puts it in private storage. The two published extracts are independently resumable.

```sh
python -m app.reference orthophotos /private/cache --layer geosampa-ortho
python -m app.reference orthophotos /private/cache --layer geosampa-irgb
python -m app.reference orthophotos /private/cache --offline
```

The RGB extract has 104 north-up PNG tiles. The infrared extract has 56 overlapping JPEG tiles of sheet 3316-113. The 2020 grid polygon is in SIRGAS 2000 / UTM 23S. Its bounding box midpoint anchors a north-up 5,586 × 6,033 pixel raster at 10 cm per pixel. The importer uses each tile's pixel offsets. This inferred registration was checked against parcel boundaries and road centerlines. It is suitable for context only. False-color infrared imagery must never be used to infer façade colors. Both adapters require coverage of the **whole** lot plus a five-meter margin and skip construction years known to postdate the flight. The flight year does not establish the current appearance of any building.

For permitted ground-level images, supply a UTF-8 JSON array with one manifest entry per original. Replace the placeholders below with real authorization records. Enable individual rights only when documented. Use a separate manifest for each independent submission and keep it outside the checkout. Files are resolved below the manifest directory. A frame group is a stable ID shared by all frames from the same recording.

```json
[
  {
    "file": "images/entrance.jpg",
    "building_id": "<existing UUID>",
    "metadata": {
      "source_id": "operator",
      "category": "building_entrance",
      "rights": {
        "license": "<specific license or agreement>",
        "credit": "<required attribution>",
        "evidence": "<grant record reference>",
        "store_image": true,
        "derivatives": true,
        "display": true,
        "machine_learning": false,
        "commercial": false,
        "redistribute": false
      }
    }
  }
]
```

1. Review the underlying license, contact, dates and permitted uses. Use `operator` for direct contributions or `feed` for licensed imagery. Optional metadata includes `captured_on`, `page_url`, `original_url`, `latitude`, `longitude`, `heading`, `tower_id`, `media_group` and a Unix expiry time in `rights.expires_at`. Unknown or missing rights never enable extra uses.
2. Avoid people, readable vehicle registrations and private-unit details. The importer keeps the authorized original private and applies orientation correction and face masks to display and model derivatives. The local face detector can miss faces. Provide `masks` as rectangles with normalized `left`, `top`, `right` and `bottom` after orientation, including for license plates. If the original cannot be retained, redact before upload. Never put originals in the Git repository.
3. Run `python -m app.reference photos /private/collection/manifest.json` or add photos on the building page. Storage uses SHA-256 object names. pHash and geometric keypoints identify likely copies. Correct the category and inspect the image, identity, rights, exposure, sharpness and privacy masks before approval. Pending items are excluded from visual search.
4. User confirmation creates a review lead for an indexed identity. A separately consented contribution of an original uploaded still creates an independent, pending reference. Deleting a case removes its private files and clears the case ID on the retained feedback record. Withdraw the separately licensed copy through the review queue and purge it if necessary. Model output cannot approve a photo.
5. To research possible nearby photos, configure a monitored `WIKIMEDIA_CONTACT`. Run `python -m app.reference commons BUILDING_UUID --radius 150`. Verify the subject, license and credit on the file page. Pass `--page-id ID --grant /private/grant.json` with the metadata object above, source `commons`, exact credit, page URL and original URL. The importer rechecks the Commons file record and supported license before downloading. A nearby photo alone never identifies a building.

## Indexing and visual retrieval

Install the appropriate CPU or CUDA PyTorch wheels and `requirements-vision.txt` for native use. Use a persistent, private `TORCH_HOME`. Download weights only from the trusted Torchvision distribution.

```sh
python -m app.reference reindex --download-weights --model resnet50
python -m app.reference audit --objects
python -m app.reference search --filters '{"neighborhood":"Jardim Paulista","category":"building_entrance"}' /private/a.jpg /private/b.jpg
```

The frozen encoder uses the ImageNet V2 weight transforms, no classifier, evaluation mode, no gradients and global average pooling. The default stores 2,048 float32 values per asset, normalized to unit length. The model ID includes the encoder name, full weight digest, library versions, dimensions and preprocessing. The optional `resnet18` encoder has 512 dimensions. A model change builds or reuses a compatible index and publishes the active version transactionally. An exception leaves the previous version available. Use `--force` to recompute. When weights are absent, the catalog and other investigation methods remain usable.

Queries compare exact cosine similarity with FAISS IndexFlatIP or the NumPy fallback. The best distinct support per query, image family and recording contributes to the aggregate. The default search uses building and common-area photos. Views **from** a building, surroundings, aerial imagery, renderings, plans and historical images require explicit category selection and cannot establish identity. Weak similarity, small margins, contradictions and unverified identities produce `insufficient_evidence`. A score of 0.9 does not imply a 90% probability. Thresholds are uncalibrated.

## Restore, audit and withdrawal

- Back up the relational database, authorization records, source manifests and object storage together. Restore to an isolated location, run migrations, then `python -m app.reference audit --objects`. The audit reads licensed objects, checks hashes and byte lengths, validates encoder signatures and vector norms, and runs SQLite integrity checks. It exits nonzero on integrity failures. Without `--objects` it avoids storage downloads. Inspect pending cleanup and indexing counts separately.
- `python -m app.reference revoke SOURCE_ID` withdraws a whole source. It immediately blocks future use under that grant. Reject an individual photograph from its building page. Preview cleanup with `python -m app.reference purge`. After checking the report, use `--apply` to remove withdrawn records, unneeded embeddings and unshared objects. Keep the audit trail. Include caches, old object versions and backups in the same retention policy. Regularly run cleanup under your operational policy.
- A rejected or expired submission requires a new grant before re-import. Set `REFERENCE_COMMERCIAL=true` where commercial rights are required. Enforce a separate review of the upstream agreement for new data releases. Changes to source YAML do not renew a revoked grant in an existing database.
- The general catalog still uses one shared reviewer credential. Controlled façade decisions additionally require a server-registered, individual key. Use an audited access gateway for deployment and secure the operator host separately.
