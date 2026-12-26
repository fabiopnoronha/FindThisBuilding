# Architecture

One container runs one Uvicorn process. A static Next.js App Router export, React, Tailwind, a shadcn-style Radix Slot button and MapLibre run in the browser. FastAPI hosts the export and REST API on the same origin. The browser polls persisted stages and shows genuine partial results. All provider keys stay server-side.

## Investigation path

1. `backend/app/main.py` validates requests and authorizes the session. SQLAlchemy stores a private JSON snapshot per case. `LocalQueue.submit` starts an asyncio task with three execution slots. The queue owns cancellation. Interrupted tasks become failed on restart and can be retried.
2. `web.py` restricts URL schemes, ports and hostnames. DNS resolution checks each returned IP. Each redirect is revalidated, requests use a cookie-free session and robots checks, and response sizes and time are bounded. HTML, JSON-LD, Open Graph and Google Maps text are data. Script code is never executed.
3. `clues.py` normalizes Portuguese passages. `providers.py` isolates structured model analysis and search behind Analyst and Search protocols. The tools available to the research model are limited to public search. The extraction model has no tools. Explicit text must quote an input span. Visual model findings are inferred.
4. `media.py` verifies signatures, reduces resolution, decodes pages, samples scene changes and periodic frames, runs OCR and computes perceptual hashes and HOG/HSV vectors. FFmpeg uses file-only protocols, a MOV-family demuxer and process timeouts. Private files use content hashes under the case UUID.
5. `research.py` first checks local candidates, then enriches available evidence. It batches independent searches, limits discovery pages, normalizes source URLs, suppresses duplicates and refines queries for leading candidates. `ranking.py` resolves stable address keys and accounts for supporting, unknown and contradictory evidence.
6. `library.py` indexes explicitly reviewed photos and reference facts. Only the operator imports material for redistribution. A user confirmation records a decision and may update the review time of an existing public record. It never promotes a scraped record or a private photograph.
7. `db.py` uses SQLite or PostgreSQL with SQLAlchemy JSON columns. The PostGIS image supplies a compatible PostgreSQL service. Geographic distance currently runs in Python. Alembic owns schema revisions. Private cached search responses, observations and API usage are deleted with a case. Expiry is measured from the most recent saved update and checked hourly.

## Extension points

- Add a provider in `providers.py` and register it in `providers()` with request accounting, documented terms and mocked contract tests. Treat credentials and outbound destinations as configuration. Only enable caching when permitted by the account terms.
- Each city can supply a reviewed catalog and a place index. Address keys include country, state and city. Replace the default locale-specific parser, postal resolver, search language and map layer for other countries. The current defaults assume São Paulo and Brazilian Portuguese.
- To scale workers, replace the in-process queue and startup interruption logic together. Add distributed leases, per-tenant authorization and an object store before running multiple replicas. A process-local rate limiter and SQLite volume are for small private deployments.
- The browser never caches API records in the service worker. A share target accepts text and URLs through a GET navigation. The app clears that query in the browser. Disable query logging on upstream proxies to avoid retaining private shared links.
