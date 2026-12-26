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
