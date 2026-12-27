# Data sources, permissions and cost

## Bundled data

The program reads district-wide derived data in `backend/data`, independent of the watchlist and evaluation files. No owner, unit number, registration identifier, transaction or financial dataset is used at runtime.

| File | Data and attribution |
|---|---|
| catalog.json | São Paulo municipal 2022 IPTU building references, address, building year, floors and typical parking count, joined to lot centers. [CEM-USP distribution](https://github.com/cem-usp/dash-iptu/blob/4c38d04a52aea8cf593a002ba4ab1a66da33dc1e/iptu_por_pontos/2022/SIRGAS_IPTU_2022_45_JARDIM_PAULISTA.gpkg) |
| parcels.json | Derived outlines from [district 45](https://github.com/gtvsantos/mapa-imoveis-sp/blob/7d606908aa1dc449659ee9f23244bf9835f3d34c/dist/45.json). These are parcel boundaries. |
| places.json | Local public points of interest and metro stations. [POIs](https://github.com/gtvsantos/mapa-imoveis-sp/blob/7d606908aa1dc449659ee9f23244bf9835f3d34c/contexto/poi/45.json) and [transport](https://github.com/gtvsantos/mapa-imoveis-sp/blob/7d606908aa1dc449659ee9f23244bf9835f3d34c/contexto/transporte.json). |

Municipal derivatives are attributed to Prefeitura de São Paulo, GeoSampa under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Preserve attribution, changes and share-alike terms on redistribution. The place data includes © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under [ODbL](https://opendatacommons.org/licenses/odbl/1-0/), and public data from INEP and CNES/DATASUS. See [upstream attribution](https://github.com/gtvsantos/mapa-imoveis-sp/tree/7d606908aa1dc449659ee9f23244bf9835f3d34c#licen%C3%A7as-e-atribui%C3%A7%C3%A3o). This project selects fields, aggregates across lots, normalizes text, decodes parcel rings and rounds coordinates. Cadastral names and construction dates can be outdated. A typical parking count may vary by apartment. Check the cited source before accepting a candidate.

To rebuild, save the four linked source files outside the repository as `45.gpkg`, `45.json`, `poi.json` and `transporte.json` respectively, then run `python backend/import_catalog.py /path/to/district` from the repository root. The importer joins by lot, rejects likely unit-level descriptions and writes only the selected aggregate fields. Review generated diffs before distribution.

## Connectors

The default is local analysis with network retrieval only for submitted URLs and their public linked media. Search, LLM, reverse lookup, external postal and geocoding services are optional. Verify your account, destination access, caching rights and data processing terms before enabling each one. Configure all keys in server environment variables. Some providers limit storage or display of results, particularly Google Maps Platform. Leave disabled if your agreement does not permit the case snapshots and map display.

| Provider and technical reference | Configuration and use | Default USD estimate |
|---|---|---:|
| [OpenAI Responses](https://platform.openai.com/docs/api-reference/responses), [Python SDK](https://github.com/openai/openai-python), [audio](https://platform.openai.com/docs/guides/speech-to-text) | OPENAI_API_KEY, OPENAI_MODEL, TRANSCRIPTION_MODEL. Structured evidence, photos, optional transcription and a web_search tool. OPENAI_SEARCH=0 restricts the model to extraction and transcription. | 0.40/M input tokens, 1.60/M output, 0.010/search, 0.006/audio minute |
| [Brave Web Search](https://api-dashboard.search.brave.com/app/documentation/web-search/get-started) | BRAVE_API_KEY for Portuguese web results | 0.005/query |
| [Tavily](https://docs.tavily.com/documentation/api-reference/endpoint/search) | TAVILY_API_KEY for basic search. TAVILY_KEYLESS=1 attempts anonymous requests only where supported, with no availability guarantee. | 0.008/query |
| [Google Geocoding](https://developers.google.com/maps/documentation/geocoding) and [Places Text Search](https://developers.google.com/maps/documentation/places/web-service/text-search) | GOOGLE_MAPS_API_KEY restricted to enabled APIs. Address coordinates and named landmarks. | 0.005/geocode, 0.032/place |
| [Cloud Vision Web Detection](https://cloud.google.com/vision/docs/detecting-web), [protocol](https://github.com/googleapis/googleapis/blob/master/google/cloud/vision/v1/image_annotator.proto) | VISION_API_KEY enables sending one normalized image in deep mode or up to four in advanced mode for reverse search | 0.0035/image |
| [Nominatim](https://operations.osmfoundation.org/policies/nominatim/) | NOMINATIM_CONTACT for identification, NOMINATIM_URL to select an operator. Low-volume single-process use only. Serialized with a 1.1 second minimum interval and case-level reuse. Use your own provider for production. | No billed unit assumed |
| [ViaCEP](https://viacep.com.br/) and [BrasilAPI](https://brasilapi.com.br/docs) | POSTAL_LOOKUP=1. Individual CEP resolution with BrasilAPI fallback when street is missing. No bulk requests. | No billed unit assumed |
| Maps and Street View | Outbound [Google Maps URLs](https://developers.google.com/maps/documentation/urls/get-started), panorama link only with coordinates. No Street View imagery downloaded. Local MapLibre layer requires no API account. | No app-side billed request |

These are configurable estimates for request admission, not provider quotes. Check [OpenAI](https://openai.com/api/pricing/), [Brave](https://brave.com/search/api/), [Tavily](https://tavily.com/pricing), [Maps](https://mapsplatform.google.com/pricing/) and [Vision](https://cloud.google.com/vision/pricing) prices for your plan. The budget reserves estimated spend before each request, reconciles reported model tokens and conservatively reserves up to two minutes per transcription. Errors may retain reservations. Actual bills, search tool context, third-party map tiles, compute and network costs can differ. Use billing limits with your provider as well.

## Public pages and restrictions

Instagram posts, Reels, Stories and carousels, YouTube, TikTok, Google Maps links, QuintoAndar, Loft, VivaReal, ZAP, Imovelweb, Órulo, MySide, public condominium directories, developer and agency sites use the same public-page reader with platform labels. It extracts permitted HTML and structured metadata, including exposed media links. It cannot retrieve hidden carousel slides, login-only Stories, scripted galleries, signed streams, DRM media or pages that deny automated access. It does not sign in, bypass challenges, use private endpoints or store platform credentials. A URL is an input, never a promise of access. Source restrictions are shown during investigation. Attach permitted screenshots, recordings or a description when needed.

There are no private directory API contracts, public company registry connector, live municipal WFS integration or verified building footprint service in this version. Do not add ownership lookups. The local municipal datasets are the current geographic fallback.

## Operator reference library

Only import reviewed facts and photographs you have permission to redistribute. Keep a separate folder outside the repository. Create a JSON array of records with `name`, `street`, `number` (string), `city`, `state`, `country`, `sources` (public URLs) and `verified_on` (ISO date). Optional fields include aliases, neighborhood, postal_code, latitude, longitude, developer, builder, architect, year, floors, area_min, area_max, amenities, absent and architecture. The `photos` array accepts relative filenames within that folder. Photos require `image_credit` and `redistribution_allowed: true`.

With the migrated database configured, run `cd backend` and `python -m app.library /path/to/records.json` from the virtual environment, then restart the service. Files are normalized to JPEG and compared by local embeddings and keypoints. Keep the database and reference folder together when moving deployments. There is no bundled rights-cleared image collection. Remove revoked images from storage and the reviewed record together.


## Residential reference data

See the [source register](backend/data/reference/sources.yaml), [layer licenses and credits](backend/data/reference/NOTICE.md) and [operator guide](REFERENCE_DATABASE.md). The five-area pilot uses pinned public extracts of municipal IPTU, GeoSampa parcels, IBGE CNEFE, postal records, OSM streets and footprints, reconstructed neighborhood polygons and optional GeoSampa orthophotos. Direct city services and Wikimedia were inaccessible during this build. Street View is link-only unless the optional official viewer is enabled. The stored positions come from independent sources.
