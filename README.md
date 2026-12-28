# FindThisBuilding

Identify the name and street address of a building from an advertisement, description, photograph, PDF or video. The interface is in Brazilian Portuguese. The first local index covers part of São Paulo, Brazil.

**Try it without keys.** With Docker Desktop running, execute `docker compose up --build` in the repository and visit `http://localhost:3000`. Paste `Av. Paulista, 1337` and select **Identificar edifício**. Review the candidate, map, supporting quotes, contradictions and sources. Add a building name or a nearby landmark to refine the search. A high score alone never verifies a building.

The browser can combine multiple public links, media and optional clues in the same investigation. **Adicionar pistas** includes a search radius. Choose **Busca rápida**, **Busca profunda** or **Investigação avançada**. Check the investigation history from the same browser. Use **Exportar JSON** for downstream processing and **Excluir** to remove the investigation.

## São Paulo reference database

Docker applies migrations and seeds every street in the available sources for five project neighborhoods and their 250 m buffers. Set an independent, random `REFERENCE_ADMIN_TOKEN` of at least 24 characters in `.env` and open [the internal catalog](http://localhost:3000/admin). Open **Cobertura** to download the street catalog in JSON, CSV or GeoJSON. The optional vision build can index licensed photographs. See [the operator guide](REFERENCE_DATABASE.md), [data credits](backend/data/reference/NOTICE.md) and [pilot results](IMPLEMENTATION_STATUS.md). The catalog preserves alternate entrances, source evidence and human corrections. A building identity in the catalog and a match to a new advertisement have separate verification requirements.

### First 25 façades

Open [Fachadas](http://localhost:3000/admin?aba=fachadas) to simulate a five-neighborhood plan for 25 buildings and 125 independent exterior photos. The [operator guide](docs/reference/facade-pilot.md) covers entrance checks, licensed supplier deliveries, personal review credentials, budgets and withdrawal. The [offline CNN study](evaluation/facade/README.md) keeps evaluation images out of live search. A new installation includes no private assignment list or ground-level photos. Planning has no network requirement and cannot place orders.

```sh
docker compose exec -w /app/backend app python -m app.reference facade-plan
```

## What works locally

- A persistent building index that extends the original 876-address catalog with municipal and census evidence across five neighborhoods. Local maps use public roads, parcels and building outlines. The recorded coordinate precision varies by source.
- Brazilian text normalization, public page metadata extraction when allowed, Tesseract OCR, PDF reading, FFmpeg video sampling, image comparison, distance checks and explainable ranking of up to five candidates.
- FastAPI, persistent SQLite storage, a Next.js static frontend, an installable manifest with a text/URL share target and separate private investigation history.

For live discovery, copy `.env.example` to `.env` and configure a supported provider. Public platforms may return a login, restricted media or no useful text. Upload a permitted capture or paste a caption in those cases. No paid credentials are required for the offline workflow. See [source terms and costs](DATA_SOURCES.md) before enabling providers.

This application only identifies buildings. The [Jardins watchlist](https://github.com/fabiopnoronha/buildingsinjardinstofollow) is a separate project. Its data is never read by the engine. The evaluation fixture is isolated from runtime discovery.

## Development

Use Python 3.12, Node 22.13+, FFmpeg, Tesseract with English and optionally Portuguese data, and DejaVu fonts for tests. The commands below assume a POSIX shell and `uv`. See [deployment](DEPLOYMENT.md) for Docker Desktop, Windows, VS Code, GitHub, PostgreSQL and AWS.

```sh
uv venv --python 3.12
uv pip install -r backend/requirements.txt pytest ruff
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/alembic -c backend/alembic.ini upgrade head
(cd backend && ../.venv/bin/python -m app.reference seed)
.venv/bin/uvicorn app.main:app --app-dir backend --port 3000 --no-access-log
```

Run the following checks from a second shell. Use a local disposable database and no paid credentials for browser tests. The server must already be running for Playwright and the evaluator. Set the same disposable REFERENCE_ADMIN_TOKEN on the server and Playwright processes for administrator flows. These tests are skipped if the variable is absent. Install backend/requirements-reference.txt for the optional GeoPackage and S3 checks.

```sh
(cd backend && ../.venv/bin/python -m pytest -q)
.venv/bin/python -m pytest -q evaluation/facade/tests
(cd frontend && npx playwright install chromium && npm test)
.venv/bin/python evaluation/run.py
```

OpenAPI is available at `/docs` and `/openapi.json`. The [API guide](API.md) includes a cookie-based example. [Architecture](ARCHITECTURE.md), [methodology](IDENTIFICATION_METHODOLOGY.md), [implementation status](IMPLEMENTATION_STATUS.md) and the [roadmap](ROADMAP.md) describe the boundaries of this release.
