# Implementation status

## Functional baseline

The private MVP is runnable without keys. The Next.js export and FastAPI service handle mixed text, links and attachments, persisted investigation stages, an interactive local map, source-linked evidence, follow-up corrections, candidate rejection/confirmation, history, deletion and JSON export. The catalog has 876 address keys in one district. The application can suggest a name and number without the complete address being present in the submitted description.

Local media processing covers supported images, PDF pages, FFmpeg sampling, Tesseract and OpenCV comparison. Reviewed photo import requires authorization. The engine has three bounded modes, asynchronous searches, structured AI adapters, geographic constraints, cost accounting, per-case cache reuse and an optional shared access token.

## Checks performed

- 27 Python tests passed, including text normalization, SSRF safeguards, source parsing, offline provider contracts, extraction, camera evidence, scene selection, candidate ranking, API lifecycle, access controls and reference photo handling. The test client currently emits an upstream httpx deprecation warning.
- The Next.js production build passed. Four Playwright tests passed with desktop and phone-size Chromium, covering share input, mode selection, correction, confirmation, reload, export and deletion.
- Docker Compose validated. The local Docker build used the workspace proxy CA as a temporary BuildKit secret. GitHub Actions passed the checked-in Dockerfile, backend tests and browser suite on the application commit. SQLite startup and PostgreSQL migration plus JSON storage on PostGIS 3.5 passed.
- The cloud development setup installed dependencies and served the production frontend and health route on the workspace network. A new cloud task after publication has not been validated.

## First evaluation case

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
- The municipal catalog does not cover the entire city. Parcel centers are approximate. Direct company registry and live municipal connectors are absent. No licensed photo set is bundled. Text concepts use a controlled vocabulary and fuzzy similarity. There is no pretrained dense semantic or OpenCLIP model. The application cannot establish every inter-site provenance relationship.
- The engine keeps unreviewed web findings private. Only indexed public facts and explicitly reviewed reference imports enter the shared knowledge base. The single-user token does not provide separate authenticated tenants. The in-process queue, decoder isolation, retention and budget estimates require production review.
- Physical Android/iPhone sharing, Windows Docker Desktop and AWS rollout remain unverified. See ROADMAP.md. Start the next session by supplying authorized screenshots under `evaluation/private/reel-01/` and running the black-box evaluation. Preserve the distinction between an independently verified result, a likely match and a user's decision.
