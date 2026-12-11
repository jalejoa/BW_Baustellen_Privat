# AP2 PLAN — Siamese change detection (decisions + execution plan)

Decided on **2026-12-08** in a planning discussion outside the codebase. **Revised on 2026-12-08**
after the code/data review (`AP2_PLAN_review.md`, findings F1–F4). Complements `CONTEXT.md`
(read that first). This document is meant to be executed by Claude Code: decisions here are
**settled** unless the author reopens them; do not re-debate them, ask if something conflicts
with the code. Items marked **[AUTHOR TO CONFIRM]** need a one-line answer from the author before
the step that uses them.

**Budget:** ~7–8 working days (2 calendar weeks at ~3–4 days/week). Extension possible, decided
at the checkpoint after step 4, not upfront.

**Principle:** first fulfil every deliverable of the AP2 brief, then add extras that cost hours,
not days.

---

## 1. Deliverables (from the AP2 brief) and how each is covered

| Deliverable | Covered by |
|---|---|
| ≥ 50 new labeled time series, ≥ 5 images each, as **compressed GeoTIFF** | Already labeled (65 sites, min 5 polygons/site) in `labels.gpkg`. **Missing: rasterization to compressed GeoTIFF** (step 1) |
| Train, tune and evaluate the Siamese model (F1, IoU) | Steps 3–4 |
| Compare with single-image detection (thesis): precision, recall, F1, **processing times**, on the **identical test set** | Steps 2 and 4 |
| Statewide evaluation, confusion matrix, qualitative analysis, recommendations for production use | Steps 5–6 |

---

## 2. Settled decisions

### D0 — Ground truth (from review F4)
- **Targets come only from the polygons in `labels.gpkg`.** `first_active_month` in `sites.gpkg`
  equals the first labeled polygon month (verified 65/65).
- The `phase` column of the labeling kit's `index.csv` was assigned before labeling and disagrees
  with the labels on 26/65 sites. **Never use it** for targets, reference selection or splitting.
- No polygon before the first labeled month means "no construction" (every site was revised month
  by month).

### D1 — Pair definition: fixed "before" reference (option A)
- A pair is **(reference image before construction, month t)**. Target = construction mask at t
  (= new construction, since the reference has none).
- Why: matches "neu auftretende Baulanderschließungen"; robust to monthly-composite noise; and
  makes the target **identical** to the single-image target, so both models are evaluated on the
  same images against the same masks (required by the brief).
- Rejected: consecutive months (sparse labels, composite noise). Random pairs within a series
  (option C) only as an optional training-time extra, never for evaluation.
- **Reference-month rule (revised after review F3):** one reference per site =
  **the latest April–September month that is at least 2 months before the site's first labeled
  month.** If no month satisfies it, use the latest available pre-activity month and **flag** the
  site (`ref_fallback = true`).
  - Why "latest" and not "earliest": less unrelated change (vegetation, neighbouring construction,
    composite drift) between reference and t; the earliest month can be up to ~6 years before t.
    The 2-month buffer guards against unlabeled early site preparation.
  - Expected fallbacks: the 9 new sites whose only candidate is `2020_07` (7, 9, 10, 33, 34, 38,
    52, 59, 69) and thesis sites 238, 254, 260. 2020_07/2020_08 are clean in the pilot region.
  - Thesis sites: start month = earliest `label_date` per site. Drop the polygons in Dec–Feb (no
    image) and **drop the malformed date "2024_21" on thesis order 53** (do not guess it).
  - Visual check of every chosen reference (no visible construction). For the 12 sites without a
    kit crop in their candidate months (5, 11, 12, 14, 15, 18, 21, 25, 27, 30, 46, 48), generate
    crops with `crop_extra.py`.
  - Known limitation (report it): one summer reference per site means pairs with t in Mar/Oct/Nov
    contain seasonal change.

### D2 — Input: 8 Planet bands (revised after review F1)
- **All models use the 8 Planet SR bands.** The thesis model is 8-band (first-layer weights
  `(64, 8, 3, 3)`); NDVI/NDWI were never implemented in the thesis. The AP1 encoder is 8-band, so
  the warm start is a **direct weight load, no conv surgery**.
- Normalization: AP2 models use per-band z-score with stats from the **AP2 train split only**.
  The thesis model (D4a) uses **its own** preprocessing: per-band clip to p2/p98 + min-max with
  the thesis stats from `p2_p98_train.json`.
- Zero-valued pixels are masked (excluded from loss and metrics). Needed for the statewide run
  (2020_08 zeros outside Karlsruhe, e.g. Ulm).

### D3 — Architecture: FC-Siam-diff / FC-Siam-conc with shared AP1 encoder
- Weight-shared encoder (AP1 warm start), U-Net decoder; compare diff vs. conc fusion.
- Loss and scheduler reused from AP1 (`src/train.py`: tempered weighted BCE + Dice, α = 0.5,
  ReduceLROnPlateau, width 64); **pos_weight recomputed on AP2 data**.

### D4 — Two comparisons, not one
- **(a) "Thesis model as delivered"** on the AP2 test set, with its own preprocessing and its own
  threshold. **Confirmed by the author (2026-12-11):** the thesis's final model is
  `cs_ft_v1_frozen_bcedice_unetv5` (encoder frozen, BCE + Dice), threshold **0.5**.
  - Secondary row (cheap, threshold sweep only): same checkpoint with the threshold re-tuned on
    the AP2 validation set. Report both; the primary one is "as delivered".
  - Report D4a explicitly as "the thesis model as delivered", **not** as an architecture
    comparison (different training labels, possibly different labeling criteria).
  - Optional anecdotal check: thesis-model metrics on thesis-test sites 238 and 260 vs. on the new
    AP2 test sites (distribution-shift indication only).
- **(b) Single-image U-Net retrained on the same AP2 data with the same AP1 warm start.** Isolates
  "Siamese vs. single image".

### D5 — Encoder ablation
- Same Siamese model **trained from scratch** vs. with AP1 warm start. Answers open question 10
  of `CONTEXT.md` (is the AP1 encoder useful?). Run overnight; one extra run.
- Limitation to report: the AP1 encoder was trained on pilot-region imagery (road labels), so it
  may have seen the pixels of AP2 test sites, though never with construction labels. The statewide
  evaluation (outside the pilot region) is the clean generalization check.

### D6 — Split (revised after review F2)
- Split **by site** (all months of a site in one split), fixed **once, before any training**, and
  never changed afterwards. Single split (no cross-validation) because of the time budget; state
  this limitation in the report.
- **Test set ≈ 15 sites drawn only from the new sites, excluding 7, 21, 34 and 51** (they overlap
  thesis-train sites 52 and 265) → 61 eligible sites. Reason: the thesis model was trained/validated
  on 11 of the 13 pilot thesis sites; any of them in test would inflate D4a.
- **The 13 thesis sites go to train/val only.**
- Stratify the test set by hand: urban/rural, site size, construction years, and **include 2
  sites whose reference is a fallback** (`ref_fallback = true`, from 9, 10, 33, 38, 52, 59, 69) —
  not zero, not all.
- Show the proposed split to the author before saving it.

### D7 — Metrics
- Pixel level: precision, recall, F1, IoU (brief).
- **Object level (extra, cheap):** per site and month, construction detected yes/no; per site,
  error in months of the first detected activity vs. labeled start.
- Processing time: inference time per km² and for the statewide run, for every compared model.

### D8 — Statewide evaluation
- Run inference over all of BW for **one pair of dates** only. All 55 mosaics are on local disk.
- **Date pair confirmed by the author (2026-12-11): `2024_06` → `2025_06`.** Justification:
  - **Same season (June/June):** no phenological or illumination change between the two
    dates, so detected change is not driven by vegetation or sun angle. It matches the training
    references, which are always Apr–Sep.
  - **One year apart:** matches a realistic production question ("which new developments
    started in the last year?"), which is how LGL would use the model operationally.
  - **Mosaic quality:** both months pass the mosaic QC (`reports/ap2_mosaic_qc_stats.csv`):
    no flags, 0 % no-data in both control quads (Karlsruhe, Ulm). Neither is a defective month
    like 2023-11, or a partially covered month like 2020-07 (only the eastern ~47 % of BW).
  - **Inside the labeled period:** 2024–2025 lies within the 2020–2026 archive and the
    construction years of the inventory, so the LGL building layer (`beginn` 2024–2025) can
    serve as a weak reference for recall.
  - **Rejected:**
    - Pairs mixing seasons (e.g. a spring reference with an autumn target), because seasonal
      change would dominate.
    - Pairs several years apart, because more unrelated change accumulates and the question is
      less operational.
    - 2020_07, because its BW coverage is incomplete.
- No statewide labels exist → **sampling-based confusion matrix**: stratified random sample of
  detections and non-detections, visually verified. LGL building layer (`beginn`) as weak
  reference to estimate recall.

---

## 3. Execution plan

Each step has a check that must pass before moving on.

| Day | Step | Check |
|---|---|---|
| 0 | **Backup** labels (`labels.gpkg`, `sites.gpkg`), labeling kit, code (commit + remote copy). **Compute reference months** (D1) and **fix the test split** (D6); save both to files | Author has seen and approved the split; backup exists outside the workstation |
| 1 | **Step 1 — Dataset builder:** rasterize labels to compressed GeoTIFF on the Planet grid; build 8-band stacks per site/month; build pairs (D1); exclude 2023-11; mask zero-valued pixels; targets from `labels.gpkg` only (D0) | Pixel counts of rasterized masks match polygon areas; a few pairs visually checked in QGIS; reference months visually checked |
| 2 | **Step 2 — Baselines:** thesis model inference on the test set with its own preprocessing (D4a); train retrained single-image model (D4b) | Metrics for both on the test set, same masks |
| 3–4 | **Step 3 — Siamese:** FC-Siam-diff vs. conc, 2–3 learning rates. **Overnight:** from-scratch ablation (D5) | Validation F1/IoU logged for every run; best config chosen on validation only |
| 4 | **Step 4 — Test evaluation:** all models on the test set, pixel + object metrics, timings | One comparison table: thesis as delivered / thesis re-thresholded / single-image retrained / Siamese AP1 / Siamese scratch |
| — | **Checkpoint:** decide whether to extend (see §4) | — |
| 5–6 | **Step 5 — Statewide:** inference on one date pair, timing, stratified sample, visual verification, confusion matrix | Confusion matrix with sample sizes stated |
| 7–8 | **Step 6 — Report:** qualitative analysis (typical false positives/negatives), recommendations for production use, limitations, future work | Report PDF |

**Main risk:** step 1 (the dataset builder does not exist yet). If it overruns, cut the
hyperparameter sweep first, never the statewide evaluation (it is a deliverable).

---

## 4. Out of scope now — candidates if time is extended (in this order)

1. Random reference sampling: several pre-activity months per site as references during training
   (teaches invariance to the reference gap and season) — cheap data multiplier.
2. Synthetic pairs à la STAR / ChangeStar (pairs across sites / with non-construction background)
   to fight the small sample size.
3. U-TAE on the full monthly series (answers "when is the site active"; outside the "pairwise"
   brief, so only as an extra experiment).
4. Remote-sensing foundation models (e.g. DOFA, handles arbitrary band counts; caveat: ViT patch
   of 16 px ≈ 76 m at 4.78 m/px, pretrained on other sensors).
5. Cross-validation by site groups instead of a single split.
6. NDVI/NDWI as extra input channels (low expected gain: they are band combinations a CNN can
   learn).

Items not done go to "future work" in the recommendations.
