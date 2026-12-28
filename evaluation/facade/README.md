# Offline façade study

This command is separate from the application and the [advertisement evaluator](../run.py). It never calls an ad service, live search, OCR or a model provider. It operates on a private, permission-current copy of the reference store on an isolated workstation. Use local, approved model weights and a local object store. Keep the workstation inaccessible to ordinary users, and reconcile live withdrawals before and after each run. Do not use customer investigations as evaluation inputs.

## Before any orders

The study uses the same deterministic geographic selection as the [collection pilot](../../docs/reference/facade-pilot.md). From the repository root, activate the same Python 3.12 environment, configure the correct absolute `STORAGE_DIR` and, if necessary, `DATABASE_URL`. Use the custodian's personal `FACADE_REVIEW_KEY` for writes. The readiness check needs no model, images or key. Create a new private folder outside the checkout, readable only by the custodian.

```sh
python -m evaluation.facade readiness
install -d -m 700 "$VAULT"
python -m evaluation.facade reserve --vault "$VAULT"
```

Preserve the SHA-256 of `roster.json` in a separate trusted study log. The roster is a private assignment of canonical IDs to geographic groups, waves and ground-truth roles, without images or names. Changes to the selected roster or group boundaries stop scoring. A different allocation requires a new, independently reviewed design. The collection API never reads this vault.

| Stage | Sites | Absent | Enrolled | Gallery | Primary known | Primary absent | Extra stress |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Trial | 25 | 5 | 20 | 60 | 40 | 10 | 15 |
| Development | 25 | 5 | 20 | 60 | 40 | 10 | 15 |
| Calibration | 60 | 20 | 40 | 120 | 80 | 40 | 60 |
| Blind | 140 | 60 | 80 | 240 | 160 | 120 | 180 |
| Total | 250 | 90 | 160 | 480 | 320 | 180 | 270 |

The trial and second development wave form the development pool. The software reports each development wave separately. A trial needs 125 eligible captures, the second development review covers all first 250, and the final study needs all 1,250 originals. Keep proof of the 25-site selection and signed operator checks before commissioning more. The current allocation contains **no blind observations in Jardim América**. A pilot can explain failure modes there, never validate a neighborhood accuracy claim.

Each enrolled identity needs three field gallery captures and two archive probes. For each absent identity reserve two equivalent archive probes and three field stress captures only. Stress images never enter threshold selection. Reserve independent organizations within an enrolled site, and independent crews, campaigns and routes across waves and between gallery, primary and stress roles. Use identical selection procedures for known and unknown probes. Do not share roles, thresholds or expected results with crews or the application.

The spatial grouping algorithm links the same canonical building, condominium, tower or street entrance, municipal parcels, parcel gaps up to 10 m and centers within 50 m. It includes transitive links through eligible reserves. Resolve duplicate aliases before selection. Audit cross-street backgrounds, neighboring towers and physical complexes. Reject unresolved co-visibility and never split connected groups to fill quotas. The actual capture audit then checks SHA-256 values, derivative digests, perceptual families, root and capture IDs, syndication, sessions, producer, route and campaign. Reconcile vendor aliases across feeds. A match, doubt or provider conflict must be resolved or replaced before the freeze. No statistical method can infer missing ownership, authorship or independence.

## Review and freeze

Use the [intake workflow](../../docs/reference/facade-pilot.md) with sealed authorization. Before reviewing a derivative, preserve the masked-image inspection notes and any normalized signage or branding rectangles in the restricted study workspace. All access is subject to the file grant. The template command checks the plan and requires the complete stage inventory. It emits no pixels.

```sh
python -m evaluation.facade template --wave Trial --vault "$VAULT"
```

The resulting `Trial-review.json` contains the current snapshot checksum and a record for each internal image ID. Verify the intended subject, entrance, independent source lineage, crew and background separation, category, masks and rights against the approved records. Mark `background_cleared` and `signage_checked` only after inspection. Supply `sign_masks` for visible names, numbers, watermarks or supplier branding, using the same normalized rectangles as ingestion. An empty array means an inspected image with no such regions. Do not mask architectural details. A separate sensitivity pass covers these rectangles in addition to permanent privacy masks.

The custodian must record clearance of unresolved participant links, same-scene images, live galleries, stale caches, private evidence and holdout contamination before setting `provenance_reconciled` and `leakage_privacy_rights_audit_passed`. Leave `independent_absent_sites_justification` null unless the independent-site assumption has been separately justified and documented. The optional field takes a proof SHA-256. These declarations supplement the database-level checks. They cannot grant a license or rescue an unapproved upload.

Freeze the exact approved file and retain an independently checked SHA-256. For development use `Development-review.json`. For calibration and blind scoring generate and approve **one** `Final-review.json` with the complete roster before examining calibration outputs. Retain checksums, model and environment versions and all prior operator records. The application never receives the split manifest.

## Compute and evaluate

Install [the visual dependencies](../../backend/requirements-vision.txt). Load the official Torchvision ResNet-50 ImageNet V2 checkpoint using the [documented acquisition procedure](../../REFERENCE_DATABASE.md#indexing-and-visual-retrieval) before disconnecting. Verify its pinned digest. The study command cannot download weights. Use the same hardware, package versions and environment for calibration and blind scoring. Limit workers and use the existing `REFERENCE_CPU_THREADS` setting. Each output path must be new.

```sh
python -m evaluation.facade score --wave Trial --vault "$VAULT" --approval-sha256 "$TRIAL_SHA"
python -m evaluation.facade template --wave Development --vault "$VAULT"
python -m evaluation.facade score --wave Development --vault "$VAULT" --approval-sha256 "$DEVELOPMENT_SHA"
python -m evaluation.facade template --wave Calibration --vault "$VAULT"
python -m evaluation.facade score --wave Calibration --vault "$VAULT" --approval-sha256 "$FINAL_SHA"
python -m evaluation.facade score --wave Blind --vault "$VAULT" --approval-sha256 "$FINAL_SHA" --lock-sha256 "$CALIBRATION_REPORT_SHA"
```

Advance one stage at a time with actual authorizations. Pass `--marginal-cents N` only for a measured compute cost in BRL centavos. Null means unknown. The separate acquisition figure sums approved scheduled fees of the included photos. Neither includes a fabricated vendor charge. The report includes observed encoder and exact-search timing. Results are private.

The frozen encoder uses the full model signature, including official transforms and checkpoint digest, evaluation mode, no gradient tracking, global average pooling, no classifier, and normalized 2,048-component vectors. Every image is loaded by reviewed ID and redacted digest with rights checked before and after the object read. Each gallery is a separate, read-only in-memory array rebuilt from the ordered allowlist. No embeddings are published to the operational index. The scorer receives one probe vector at a time. Only the gallery labels are used to group the best score per identity. Probe labels enter after ranking. Identifiers, sources, filenames, locations, EXIF and OCR are excluded from the visual score.

The comparison arms use exactly the same gallery and query order. The first covers reviewed sign and watermark masks. The others use HOG with HSV, ORB with RANSAC, a camera-only distance score and a fixed 80% cosine plus 20% geographic score. A missing camera yields an all-tied geographic ranking and unmodified cosine in the combined arm. The camera is never copied from the target building. Missing geographic support is counted. Report the subset whose probe organizations never occur in that wave's gallery. No provider feature influences rank.

For each arm, choose the safe, nonempty calibration rule maximizing correctly accepted known primary probes. The floor grid is 0.50–1.00 and the gap grid is 0.00–1.00, in 0.01 steps. Break equal yields by larger margin then larger floor. Round cosine to six decimals. Use the worst rank among ties and abstain on a top tie. Require at least two eligible identities. A wrong known acceptance or any absent acceptance disqualifies that operating point. No safe main rule stops calibration. An auxiliary arm with no safe rule abstains. No blind retuning is allowed.

The calibration report checksum locks preprocessing, code, package versions, model, rights, approved masks, role manifest, gallery digests, thresholds and two fixed hash panels. A blind attempt marks the entire study cohort as consumed in the isolated database before reading pixels. Preserve the vault and database together. Never bypass this by cloning, resetting or restoring the study. A failed or interrupted blind attempt requires a fresh holdout. Revalidate at the eventual deployment gallery size and repeat with a fresh independent holdout if evaluation photos are released.

Primary results include pessimistic Top-1 and Top-3, reciprocal rank, exact address accuracy, known recall including abstentions, wrong accepted known identities, coverage, abstention, selective precision and absent acceptance per query and per site. One accepted primary probe makes the entire absent site a false acceptance. Compare the 40-site calibration gallery with the 80-site blind gallery. The two 40-site blind panels use their own known probes and repeat the same absent probes. Never add their denominators. Challenge-only results are separate.

Intervals resample whole connected geographic and capture groups 5,000 times. Suppress intervals with fewer than ten groups or constant outcomes. A one-sided exact zero-error upper bound is reported only for an independently justified sample with one absent site per distinct cluster. For 60 independent absent sites and no errors the theoretical 95% upper bound is approximately 4.87%. That is a design calculation.

The proposed **supervised research gate** requires zero critical leakage, rights or privacy failures, zero wrong accepted known identities, zero accepted absent sites and at least 80 correct acceptances among the 160 known blind probes. A numerical pass still needs human review. Do not turn cosine into a probability or enable autonomous identification.
