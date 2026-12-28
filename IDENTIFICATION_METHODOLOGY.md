# Identification methodology

## Evidence and discovery

An advertisement supplies clues, never an instruction to the system. Manual corrections take precedence. Each observed fact carries a supporting quote and source, while inferred visual clues can only provide partial support. Price, condominium fee and advertised tax are search terms only. No financial analysis is performed.

Normalize street prefixes, accents, common spelling variants, currency, areas and counts. Search the local catalog by text similarity, known name variants, distance, and licensed visual references. Normalize synonyms for amenities and architectural features. Resolve place names against the local POI index or an enabled geocoder. For each resolved landmark calculate the great-circle distance from every candidate. Inside the radius is a match, within 130% is partial, farther is contradictory. Multiple constraints contribute jointly. A stated distance adds a 100 m margin unless the radius was changed. A CEP can constrain an exact address and optionally supply a street.

The web engine generates Portuguese combinations of the clues and accented/unaccented alternatives. Later queries ask about the leading names, addresses and unknown details. A candidate needs a name plus a unique street and entrance number. A normalized UUIDv5 for country, state, city, street and number collapses duplicate addresses. Multiple towers at one entrance need human review. A repeated URL or matching normalized page fingerprint does not add evidence. Sources are cited without a vote per site. Reproduced listings cannot independently increase confidence.

Visual retrieval uses normalized gradient and color vectors for a shortlist. Perceptual hashing, texture and OpenCV ORB correspondences with RANSAC provide additional checks. No generic appearance alone verifies a building. In deep or advanced mode the operator can enable reverse discovery using Google Cloud Vision. Scraped candidate photos are only compared in memory. Only authorized photos enter the reference gallery.

## Scores

| Category | Default weight |
|---|---:|
| Geography | 25 |
| Architecture | 20 |
| Developer and building name | 15 |
| Property specifications | 15 |
| Distinctive amenities | 10 |
| Public landmarks | 10 |
| Other independent evidence | 5 |

Coverage C is the sum of weights for categories with an observed comparison. Unknowns earn no credit. Each category averages confirmed matches (1), partial matches (0.62) and contradictions (0). Let M be the weighted average over covered categories. The starting score is `round(M × (48 + 0.52 × C))`. These are heuristic indices. Coverage can be high even when several observations conflict.

Direct street and number or name with street/CEP establish an anchor. The direct-match floor is 85 for a municipal address and 70 otherwise, before penalties and caps. Weak candidates are capped at 49. Each distinct contradicted field deducts 15 points with a ceiling of 55. A conflicting city or an uncorroborated street conflict removes the candidate. Unverified results are capped at 79. Close top candidates within five points make unverified results inconclusive. A missing landmark or absent source is unknown. Explicitly absent amenities can contradict the ad.

Verification requires an exact indexed building name, street and number supported by explicit clues, no contradictions and a municipal or operator-reviewed record. `user_confirmed` is separate from engine verification. Scores 95–100 mean very high confidence, 80–94 high, 60–79 probable and under 60 inconclusive. A provisional result may still suggest a useful candidate. Review the full evidence and obtain a sign, entrance number or reliable disclosure before relying on the result.

## Evaluation

`evaluation/run.py` uses the public REST API. Each variant starts a fresh private case, sends only its inputs and deletes the case afterward. Evaluation labels and reference links live in `evaluation/cases.json` and are never used as a search seed. Place authorized screenshots in `evaluation/private/<case-id>/`. This directory is ignored by Git and excluded from the container. Missing media is reported as skipped.

Add new labeled cases using the same schema. Use `--mode deep` to exercise additional discovery. Budget for calls on a configured server. Optional `--metrics` reports Top-1 and Top-3 with accepted aliases plus street, number, city and state, exact address including district, number accuracy, wrong conclusive outputs as a fraction of runs, abstention, mean duration and estimated cost. Calibration bins compare mean heuristic confidence with observed correctness among ranked candidates. Keep variants of one advertisement together in dataset splits. A single advertisement with several variants cannot establish general accuracy.


## Reference evidence

The reference database corroborates normalized entrance numbers and streets against apartment census observations within the spatial tolerance, checks vertical residential use and requires a reliable named municipal reference or agreement with the named postal record. Contradictory names, ambiguous links and weak spatial evidence require review. Building-level verification alone cannot identify an advertisement. ResNet-50 cosine values rank eligible image families. Renderings, view-from-apartment photographs and aerial contexts cannot establish identity. User feedback enters a separate queue.

## Ground-level reference pilot

A valid photo is evidence of one actual main façade. Site selection is independent of the advertisement under investigation. Apply address checks, WGS84 camera uncertainty and a metric sightline against the footprint or parcel. Check each nearby alternative, corner and possible tower. Treat missing or uncertain camera information as a review requirement. Require a confirmed public entrance and independent physical evidence before accepting an association. The catalog gains no new address from an unverified camera or image.

Count original families, parent captures, sessions, sources of syndication, capture dates, angles and provider independence. A hash comparison, local features or a high visual score can only flag a relationship. A controller must resolve a suspicious copy. A delivery needs explicit privacy, identity and usage decisions. Prior orthophotos remain context. A user confirmation cannot authorize photo reuse or supply a benchmark label.

The [predeclared evaluation protocol](evaluation/facade/README.md) keeps development, calibration and blind identities disjoint using geographic and provenance groups. Enrolled identities are deliberately shared within their own gallery and probe set. Absent identities have no gallery entry. Pure-image retrieval and its fixed comparison arms report ranks and abstentions separately. The proposed supervised gate is zero accepted absent sites, zero wrong known acceptances, at least half of known probes correctly accepted and independent rights, leakage and privacy clearance. No supervised gate is an instruction to autonomously identify a building. The live investigation weights are unchanged.
