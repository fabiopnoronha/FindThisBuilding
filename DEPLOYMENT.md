# Running and deploying FindThisBuilding

## Windows, VS Code and Docker Desktop

1. Install Git for Windows, VS Code, and Docker Desktop with WSL 2 and Linux containers. Start Docker Desktop. In PowerShell run `git --version`, `docker version` and `docker compose version`. Use Compose v2.24+ for optional env files.
2. Sign into GitHub with an account that can access the project. Use Git Credential Manager or `gh auth login`. Do not embed credentials in the remote URL.
3. In an empty parent directory run the commands below. Skip cloning if you have a checkout already.

```powershell
git clone https://github.com/fabiopnoronha/FindThisBuilding.git
Set-Location FindThisBuilding
code .
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up --build -d --wait
Invoke-RestMethod http://localhost:3000/api/v1/health
```

Open `http://localhost:3000` for the application and `http://localhost:3000/docs` for the API. The default container has Portuguese and English OCR. On a first build allow time to download FFmpeg and the Python and Node dependencies. `docker compose logs -f app` shows startup errors. Use `docker compose up --build -d --wait` again after editing source. Use `docker compose stop` to stop it. The research volume holds SQLite, private media and authorized references. Removing that volume permanently deletes data.

VS Code can use the Docker, Python and ESLint or Prettier extensions as appropriate. Open a WSL shell in VS Code for the native commands in README.md. The frontend exports static files, so rebuild it before testing browser changes against FastAPI. Run the backend as one worker. Check `git diff` and `git status` before staging changes. Push a topic branch and open a pull request for the GitHub Actions backend and containerized Playwright checks. Keep real production secrets out of CI and client builds.

## Configuration

The local Compose port binds only to the host loopback interface. Leave `APP_ORIGIN` unset for same-origin local use. For a trusted HTTPS host use its exact origin without a trailing slash, set a high-entropy `APP_TOKEN`, restrict inbound network access and keep access logs free of query strings and identifying data. The built-in token grants one shared workspace. It is unsuitable for multiple mutually untrusted users. Never expose the default anonymous configuration publicly.

Mode JSON variables in `.env.example` can override individual limits. The time limit covers the research pass. Cost estimates accumulate across retries in the same case. Set USD and query caps to zero to disable paid calls and search queries. Omit all provider credentials and postal settings for local analysis. A submitted link can still initiate public retrieval, so restrict outbound networking for fully offline use. Change `RETENTION_DAYS` and `MAX_UPLOAD_MB` to positive integers. A relative `STORAGE_DIR` resolves from the process directory. Prefer absolute paths.

## PostgreSQL and PostGIS

SQLite needs no configuration. For a new local PostgreSQL deployment set a strong URL-safe `POSTGRES_PASSWORD` in `.env` and set `DATABASE_URL` to `postgresql+psycopg://research:<password>@db:5432/buildings` with the same value. Do not use the example placeholder. Then run the database before the app.

```sh
docker compose --profile postgres up -d --wait db
docker compose up --build -d --wait app
```

The database has no published port. The app applies Alembic migrations on startup. Switching URLs chooses a different database and does not migrate existing case data. Back up both storage and the database under the same privacy and expiry policy. PostGIS is available in the optional image. No spatial extension is required by current queries.

## Private AWS deployment

Build and tag the Dockerfile for the target architecture, scan it, push to your private ECR registry, and configure an ECS service with one task on port 3000 behind an authenticated HTTPS load balancer. Use RDS PostgreSQL with TLS, Secrets Manager for credentials, and encrypted persistent storage such as an EFS access point writable by UID 10001 for `/app/backend/storage`. Permit only trusted proxy headers and outbound services that you have reviewed. Use `/api/v1/health` for readiness. Limit requests at the proxy, bound CPU, memory and temporary disk, and isolate media processing before accepting untrusted public uploads.

Run migrations once per release and test restore, cancellation and deletion. Do not scale replicas until queue coordination is externalized. Public deployment also requires tenancy, abuse controls, incident handling, retention of backups, user notices, legal basis and an LGPD review with provider-specific agreements. No AWS resources are provisioned by this project.

## Mobile

Serve via HTTPS. On Android Chrome, install from the browser menu, then check whether FindThisBuilding appears as a share destination for URLs or text. Web Share Target availability depends on the browser and OS. On iPhone use Add to Home Screen and paste via **Colar link** or long-press inside the input. Upload a screenshot or recording when the source is private. The cached shell still needs a running API to investigate.


## Operating the residential reference catalog

The app container applies migrations and seeds the packaged text and geographic data before starting Uvicorn. For a new pilot in Docker Desktop, set a private `REFERENCE_ADMIN_TOKEN` of at least 24 characters in `.env`. Keep it separate from `APP_TOKEN`. Open `http://localhost:3000/admin`. The public investigation workflow needs neither the admin credential nor external imagery.

Enable `REFERENCE_IMPORTS=1` before building for GeoPackage imports and S3. Set `REFERENCE_VISION=1` for CPU PyTorch, Torchvision and FAISS. Rebuild the app when those flags change. Allow several GB of build space for the vision stack. The first weight download and optional aerial sources require outbound access. Run from the repository root.

```powershell
docker compose up -d --build --wait app
docker compose exec -w /app/backend app python -m app.reference stats
docker compose exec -w /app/backend app python -m app.reference orthophotos storage/tiles
docker compose exec -w /app/backend app python -m app.reference reindex --download-weights
docker compose exec -w /app/backend app python -m app.reference audit --objects
```

For a native CUDA deployment, install matching official PyTorch and Torchvision wheels in the server environment. Keep the weight cache private and persistent. Re-index if the encoder, weights, preprocessing or library versions change. Inference checks the active encoder signature. Never send private query images to an image discovery service without permission.

### Updates and recovery

1. Back up the database and reference objects together. Use an offline copy or the SQLite backup API, or a consistent PostgreSQL dump plus a matching object inventory. Include object versioning, expiry and revocation in backup design. Never commit a working database.
2. Install PostGIS before the reference migrations if spatial GiST indexes are required. Execute migrations once per release. `alembic check` ignores extension-owned tables and the three migration-managed GiST indexes. CI also checks these indexes explicitly and validates the public layer geometries. Test any downgrade on a disposable copy. Downgrading to 001 drops reference tables.
3. For updated source releases, check rights, publication dates, version identifiers, CRS and digests first. Rebuild extracts in isolation using [the reference guide](REFERENCE_DATABASE.md). Review the diff, run `python -m app.reference seed --force` and check conflicts and per-area coverage. Do not infer deletion or demolition from a missing observation. Restart a running service after CLI updates to its in-memory text index.
4. Run `python -m app.reference audit --objects` after every restore. Check outstanding cleanup and indexing separately, then exercise health, authenticated directory search and a known authorized query before switching traffic.

### Storage and browser credentials

By default all image objects live under `STORAGE_DIR/reference`. With `REFERENCE_S3_BUCKET` set, the backend uses a private `reference/` prefix, the AWS SDK credential chain, server-side AES256 encryption and SHA-256 integrity checks. Prefer a workload IAM role with GetObject, PutObject and DeleteObject limited to that prefix and Block Public Access enabled. A custom `REFERENCE_S3_ENDPOINT` must be HTTPS. Backfill objects separately and verify them before changing stores. S3 storage, retrieval and egress may be billable. No bucket is provisioned by the application.

`REFERENCE_STREET_VIEW_BROWSER_KEY` is optional, visible to authorized browsers and must be restricted to the expected HTTPS origins and the Maps JavaScript API. Check billing limits and Google terms. Do not reuse a private server key. A missing browser key leaves the external panorama links available.

### Licensed façade intake

Deploy the schema and application at revision `004` together. Set `REFERENCE_ADMIN_TOKEN` for the private catalog. Configure the digest-only `REFERENCE_FACADE_PRINCIPALS` registry in the service's secret store and reload the service after rotations. Keep `FACADE_REVIEW_KEY` out of the service and pass one operator's key only to the relevant CLI process. Do not log `X-Facade-Key` or review bodies at gateways. Serve review previews over HTTPS or localhost. Keep `REFERENCE_FACADE_NETWORK=0` and `REFERENCE_FACADE_BUDGET_CENTS=0` until individually authorized.

In Linux containers mount authorized deliveries read-only, with a separate private writable export directory. The [collection guide](docs/reference/facade-pilot.md) gives Docker Desktop commands and backup requirements. S3 use requires explicit `third_party` approval for controlled deliveries in addition to a processor agreement, approved region and private credentials. The isolated [study host](evaluation/facade/README.md) needs a matched database snapshot, local private objects, an outside vault and verified local visual weights. The application container deliberately excludes evaluation code, labels and reports.

Pause reference writers for purge and restore. Keep a protected record of withdrawals and study consumption independent of restorable snapshots. Verify that the object cleanup queue drains and that revoked backups age out. Revision `003` cannot enforce the newer per-file grants. Roll back to a matched pre-intake backup or withdraw and purge managed images first. Never route older application versions to sealed media.
