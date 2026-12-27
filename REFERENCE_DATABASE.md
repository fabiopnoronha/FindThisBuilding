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
