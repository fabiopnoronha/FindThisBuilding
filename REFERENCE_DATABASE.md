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
