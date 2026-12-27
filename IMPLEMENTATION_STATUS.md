# Implementation status

## Reference database v1

The [reference module](REFERENCE_DATABASE.md) extends the existing database and investigator. The first clean import produced 3,268 candidate building records, 2,120 corroborated street and number pairs, 2,807 municipal parcels, 594 unambiguous inferred footprint associations, 750 normalized street keys and 2,743 road sections. Every available street is eligible. Of the building records, 2,184 are inside project boundaries and 1,084 are buffer-only. The 457 documentary verifications include 293 distinct buildings inside and 164 outside. None received human verification. The public street downloads cover all 750 normalized street keys and include 584 unnamed road sections in the JSON and GeoJSON network. They include no investigation media or user corrections.

| Project neighborhood | Inside | Documentarily verified | Aerial contexts |
| --- | ---: | ---: | ---: |
| Cerqueira César | 365 | 43 | 0 |
| Itaim Bibi | 481 | 81 | 255 |
| Jardim América | 13 | 1 | 0 |
| Jardim Paulista | 980 | 102 | 47 |
| Vila Nova Conceição | 348 | 67 | 2 |

Project memberships overlap. The target of 50 verified buildings per neighborhood remains open for Cerqueira César and Jardim América. The optional imagery import produced 351 aerial parcel crops including 47 in the buffer, each indexed with frozen ResNet-50 on CPU. The 39 false-color infrared contexts use the estimated alignment of a single municipal grid sheet. [Coverage and index counts](docs/reference/pilot-v1.json) distinguish direct and contextual photo categories. No ground-level or common-area photos were authorized. The target of 1,250 independent reference photographs remains open. A matching aerial query correctly abstained. No recognition accuracy is claimed. A second clean build reproduced the same coverage and index counts. The audit checked 1,203 objects linked to image records and all 351 embeddings. The standalone archive adds 10 remaining pinned source tiles and includes original license notices. It was prepared separately from the working database.

The local checks included 80 passing backend tests, 8 desktop and mobile browser workflows, a Next.js production build, SQLite, PostgreSQL 16 with PostGIS 3.5, reversible migration tests and an optional vision image build. Access to some live providers was blocked. Wikimedia and S3 integration tests do not establish live access. The optional Google panorama viewer needs a restricted browser key.

## Original application baseline

The private MVP is runnable without keys. The Next.js export and FastAPI service handle mixed text, links and attachments, persisted investigation stages, an interactive local map, source-linked evidence, follow-up corrections, candidate rejection/confirmation, history, deletion and JSON export. The original catalog had 876 address keys in one district. The application can suggest a name and number without the complete address being present in the submitted description.

Local media processing covers supported images, PDF pages, FFmpeg sampling, Tesseract and OpenCV comparison. Reviewed photo import requires authorization. The engine has three bounded modes, asynchronous searches, structured AI adapters, geographic constraints, cost accounting, per-case cache reuse and an optional shared access token.

## Checks before reference integration

- 27 Python tests passed, including text normalization, SSRF safeguards, source parsing, offline provider contracts, extraction, camera evidence, scene selection, candidate ranking, API lifecycle, access controls and reference photo handling. The test client currently emits an upstream httpx deprecation warning.
- The Next.js production build passed. Four Playwright tests passed with desktop and phone-size Chromium, covering share input, mode selection, correction, confirmation, reload, export and deletion.
- Docker Compose validated. The local Docker build used the workspace proxy CA as a temporary BuildKit secret. GitHub Actions passed the checked-in Dockerfile, backend tests and browser suite on the application commit. SQLite startup and PostgreSQL migration plus JSON storage on PostGIS 3.5 passed.
- The cloud development setup installed dependencies and served the production frontend and health route on the workspace network. A new cloud task after publication has not been validated.

## Original evaluation case

The expected building names, address and reference URLs are confined to `evaluation/cases.json` as evaluation labels. The production catalog comes from a general municipal import. The evaluator creates separate private cases and deletes them. The caption was reconstructed from the supplied advertised clues. This is a single case, not a statistical benchmark.

| Variant | Local result with provider credentials absent |
|---|---|
| URL only | Instagram inaccessible. No identification, upload and text alternatives offered. |
| Reconstructed caption | Correct address and accepted short name ranked first. Probable, heuristic score 69, coverage 55. |
| Screenshots only | Skipped. Original screenshots were unavailable. |
| Caption with screenshots | Skipped for the same reason. |
| Developer and street | Correct top candidate, inconclusive at 59. |
| Specifications and neighborhood | No sufficiently specific candidate. |
| Incomplete and contradictory | Inconclusive at 36. |

## Unverified and incomplete

- Live OpenAI analysis, transcription and web search, Brave, Tavily, external geocoders, postal providers and Google Cloud Vision need authorized network access and applicable credentials. No paid provider success is claimed. The generic public HTML reader cannot guarantee extraction on any named platform. Instagram access was unavailable during evaluation.
- The municipal catalog does not cover the entire city. Parcel centers are approximate. Direct company registry and live municipal connectors are absent. The Git repository contains manifests for the licensed aerial extracts. No licensed ground-level collection is bundled. Text concepts use a controlled vocabulary and fuzzy similarity. There is no pretrained dense semantic or OpenCLIP model. The application cannot establish every inter-site provenance relationship.
- The engine keeps unreviewed web findings private. Only indexed public facts and explicitly reviewed reference imports enter the shared knowledge base. The single-user token does not provide separate authenticated tenants. The in-process queue, decoder isolation, retention and budget estimates require production review.
- Physical Android/iPhone sharing, Windows Docker Desktop and AWS rollout remain unverified. See ROADMAP.md. Start the next session by supplying authorized screenshots under `evaluation/private/reel-01/` and running the black-box evaluation. Preserve the distinction between an independently verified result, a likely match and a user's decision.
