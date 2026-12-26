# Roadmap

## 1. Expand verified coverage

Add current São Paulo district data with reproducible imports and clear licenses. Review names, alternate entrances, neighborhoods, parcel centroids and demolished or renamed buildings. Disambiguate towers sharing an entrance. Add an operator review queue for new web discoveries with provenance and revocation.

## 2. Validate external discovery

Run live contracts for each enabled provider with explicit account permissions, cost assertions and approved retention. Collect permitted test pages, carousels, recordings and captions. Add platform-specific acquisition only through documented public interfaces. Implement stronger near-duplicate syndication detection. Expand non-residential and non-Portuguese coverage with independent fixtures.

## 3. Improve visual and geographic retrieval

Acquire a licensed reference set. Compare current HOG/HSV, pHash and geometric keypoint retrieval with a pretrained embedding model. Evaluate same-scene matching across entrances, balconies, pools and skyline views. Test dense semantic retrieval, calibrated landmark uncertainty, real footprints and indexed PostGIS queries. Avoid recognizing individuals or inferring apartment numbers.

## 4. Production hardening

Introduce tenant-specific login, revocable sessions, managed job leases, process-isolated decoders and storage lifecycle controls. Review provider limits and LGPD obligations. Exercise migrations, restore, mobile share targets and deployment in an isolated staging account. Add monitoring for queue depth, false positives, spend and blocked sources without recording private evidence.

## Evaluation gates

Collect diverse independent cases with explicit ground truth, include negative examples and assign train and evaluation sets by building. Measure top-k and exact address performance, unsafe conclusive errors, abstention, calibration, time and cost before changing thresholds. Keep all reference answers outside runtime inputs.
