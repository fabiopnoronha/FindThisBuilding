# Data sources, permissions and cost

## Bundled data

The program reads district-wide derived data in `backend/data`, independent of the watchlist and evaluation files. No owner, individual unit identifier, transaction or financial dataset is used at runtime.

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
| Maps and Street View | Outbound [Google Maps URLs](https://developers.google.com/maps/documentation/urls/get-started), panorama links from existing coordinates and an optional authenticated viewer. No Street View imagery downloaded. Local MapLibre layer requires no API account. | No app-side billed request |

These configurable estimates govern request admission. Consult providers for current prices. Check [OpenAI](https://openai.com/api/pricing/), [Brave](https://brave.com/search/api/), [Tavily](https://tavily.com/pricing), [Maps](https://mapsplatform.google.com/pricing/) and [Vision](https://cloud.google.com/vision/pricing) prices for your plan. The budget reserves estimated spend before each request, reconciles reported model tokens and conservatively reserves up to two minutes per transcription. Errors may retain reservations. Actual bills, search tool context, third-party map tiles, compute and network costs can differ. Use billing limits with your provider as well.

## Public pages and restrictions

Instagram posts, Reels, Stories and carousels, YouTube, TikTok, Google Maps links, QuintoAndar, Loft, VivaReal, ZAP, Imovelweb, Órulo, MySide, public condominium directories, developer and agency sites use the same public-page reader with platform labels. It extracts permitted HTML and structured metadata, including exposed media links. It cannot retrieve hidden carousel slides, login-only Stories, scripted galleries, signed streams, DRM media or pages that deny automated access. It does not sign in, bypass challenges, use private endpoints or store platform credentials. A URL is an input, never a promise of access. Source restrictions are shown during investigation. Attach permitted screenshots, recordings or a description when needed.

Private directory APIs, company registry data and a live municipal WFS service remain unavailable. Footprint associations in this release are spatial inferences from an OSM extract. Do not add ownership lookups. The local municipal datasets are the current geographic fallback.

## Legacy operator reference library

For new collections use the [managed reference pipeline](REFERENCE_DATABASE.md). The older importer remains available for separately reviewed directory entries. It cannot modify a managed building. Only import reviewed facts and photographs you have permission to redistribute. Keep a separate folder outside the repository. Create a JSON array of records with `name`, `street`, `number` (string), `city`, `state`, `country`, `sources` (public URLs) and `verified_on` (ISO date). Optional fields include aliases, neighborhood, postal_code, latitude, longitude, developer, builder, architect, year, floors, area_min, area_max, amenities, absent and architecture. The `photos` array accepts relative filenames within that folder. Photos require `image_credit` and `redistribution_allowed: true`.

With the migrated database configured, run `cd backend` and `python -m app.library /path/to/records.json` from the virtual environment, then restart the service. Files are normalized to JPEG and compared by local embeddings and keypoints. Keep the database and reference folder together when moving deployments. There is no bundled rights-cleared image collection. Remove revoked images from storage and the reviewed record together.


## Residential reference data

See the [source register](backend/data/reference/sources.yaml), [layer licenses and credits](backend/data/reference/NOTICE.md) and [operator guide](REFERENCE_DATABASE.md). The five-area pilot uses pinned public extracts of municipal IPTU, GeoSampa parcels, IBGE CNEFE, postal records, OSM streets and footprints, reconstructed neighborhood polygons and optional GeoSampa orthophotos. Direct city services and Wikimedia were inaccessible during this build. Street View is link-only unless the optional official viewer is enabled. The stored positions come from independent sources.


### Evidence layers and access checks

The registry pins data releases and grants. The table records what the pilot actually read. An accessible mirror establishes access to a snapshot only. No recurring service availability is assumed. Use the [notice](backend/data/reference/NOTICE.md) for the exact revisions, licenses, attribution and transformation history. Refresh dates below are source vintages, not guarantees of freshness.

| Source and observed access | Coverage, content and format | Refresh and operational limits | Storage, commercial use and vision |
| --- | --- | --- | --- |
| GeoSampa via CEM-USP, bulk files read | Eight intersecting São Paulo districts. District boundaries, 2022 vertical residential uses and site-level names, street numbers, CODLOG, year, floors and 2024 lots in GeoPackages | Annual cadastral releases where available. No live municipal service confirmed. Pinned sequential downloads and local processing | CC BY-SA 4.0 with attribution and share-alike. Store selected building-level data only. No personal tax or owner records. |
| IBGE CNEFE via Bairros SP, split archive read | São Paulo municipality, apartment observations and street samples from the 2022 census. Geographic coordinates in SIRGAS 2000 | Census release. Reassemble and verify before filtering. No individual API requests | Attributed public statistics. Use aggregate address data and rounded samples only. No imagery. |
| CEP Brasil via Bairros SP, CSV read | 2018 segments, postal neighborhoods, CEP and some establishment names | Dated snapshot. Check current postal data for conflicts | CC BY 4.0. Commercial attribution required. No postal imagery. |
| Bairros SP GeoJSON read | Reconstructed postal geography for five named areas | Versioned community snapshot. No guaranteed schedule | ODbL 1.0. Publish the adapted database and credits as applicable. No imagery. |
| OSM road GeoPackage and outline extract read | All intersecting road sections, including unnamed ways, and available footprints. Approximate heights and inferred parcel associations | Community updates vary. This release uses fixed snapshots. No bulk Nominatim, Overpass or public tile requests | ODbL 1.0. Retain attribution and separate derived layers. No photos inferred from map rights. |
| GeoSampa parks and rail layers read | Park polygons, stations and rail lines in GeoJSON | Fixed community mirror, refresh frequency unconfirmed | CC BY-SA 4.0, map context only |
| GeoSampa 2020 RGB and infrared mosaics read | Two small São Paulo extracts. PNG and JPEG tiles, north-up in EPSG:31983, partial parcel coverage | 2020 flights. Optional fetch at at most two files per second per process, checked against hashes. No municipal credentials | CC BY-SA 4.0. Retain credits, license and adaptation notice. Store original tiles, derived contexts and vectors. Infrared colors and dated views are unsuitable façade evidence. |
| GeoSampa official building layer | Live availability unconfirmed. Local authorized GeoPackage or GeoJSON with explicit CRS | Manual release import only. Check the release metadata and columns | Check the precise municipal license before importing any new layer. No automatic image grant. |
| [Wikimedia Commons](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia) | Public MediaWiki geosearch and file metadata adapter. Live access blocked here | Contact required. One request per second per process. Run a single importer and stop on errors. Coverage and updates vary | Save a lead first. Review the subject and individual file rights. Supported CC0, CC BY and CC BY-SA variants still require an explicit per-file grant. |
| [Google Street View](https://developers.google.com/maps/documentation/streetview/policies) | Generated link at independently sourced coordinates. Optional official viewer with a browser key. No live coverage test | Check current Maps JavaScript API quotas, billing and [panorama documentation](https://developers.google.com/maps/documentation/javascript/streetview). On-demand viewing only | No Google pixels, screenshots, hashes, derived features, model training or bulk caching. Links do not prove panorama availability. |
| [Mapillary](https://www.mapillary.com/terms) | Restricted external link. No approved API contract available | Review account terms, quotas and attribution before adding any connector | No image download, redistribution or inference authorized by default |
| Developers, condominium sites and listing feeds | Public links, individually permitted pages and authorized building-level exports in CSV, JSON, GeoJSON or GeoPackage | No general real-estate API contract. Fields, area, credentials, quotas and cadence vary by issuer | Metadata or linking only by default. Import media through the licensed feed path with separate image grants. |
| User and licensed collections | Local manifests or deliberate single-photo contributions, private originals | Per submission, authenticated review, upload limits and grant expiry | Every purpose is separate. A license for display cannot enable machine learning or redistribution. |

Geospatial and CPU vision jobs use local resources without a paid search request. Hosting, transfers, S3 access, Maps viewer calls and licensed collections can incur charges. Check [Google's price list](https://developers.google.com/maps/billing-and-pricing/pricing) and [S3 pricing](https://aws.amazon.com/s3/pricing/) before enabling them. Operator costs are outside the investigation's AI budget.

## Façade pilot supply and rights

The [pilot](docs/reference/facade-pilot.md) expects 50 approved archive originals and 75 contracted field photographs across the first 25 buildings. Expansion would require 500 and 750 respectively. These are targets, with no signed provider agreement, live supply commitment or price quote bundled. A planner may assume ML rights are included in the negotiated price. An operator must still document and authorize each use. A purchase, public link or HTTP response alone supplies no such evidence.

| Channel | Implemented access | Permission and cost boundary |
| --- | --- | --- |
| `feed` and `operator` | Authorized, versioned JSON and local files or approved private objects | An independent per-asset rights schedule, territory, dates, attribution, contract proof and commercial scope are required. No procurement API. Reserve only reviewed BRL fees. |
| Wikimedia Commons | Optional [geosearch](https://www.mediawiki.org/wiki/API:Geosearch) leads and [imageinfo](https://www.mediawiki.org/wiki/API:Imageinfo) checks, then explicit file approval | Configure a monitored contact, check [usage rules](https://www.mediawiki.org/wiki/API:Etiquette) and [each file license](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia). No blanket clearance. Record credit and share-alike obligations. Mocked responses test paging and restrictions. No live coverage finding. |
| Google Street View and Mapillary | Existing links or licensed official browser viewer as applicable | Remain reference-only. No dataset downloads, captures, annotations, hashes or CNN inputs. No relabeling restricted images as partner files. |
| Developers, agents and condominiums | Rights-holder leads only | Negotiate a delivery separately. Prohibit scraped ads, customer investigations, screenshots and social media images in this collection. |

The default acquisition allowance is zero. Agreements must cover actual original retention, redaction, review, embeddings, vector retention, evaluation or live matching and any storage processor. No fine-tuning or resale occurs. Rights intersect at acquisition and use. Changing a YAML row does not update a registered source. Append a reviewed version with `facade-policy`. Use a contract-level withdrawal for an affected vendor without disabling an entire delivery channel.
