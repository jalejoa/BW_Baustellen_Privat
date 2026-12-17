# AP2 PLAN — Siamese change detection (decisions + execution plan)

Decided on **2026-12-08** in a planning discussion outside the codebase. Revised and extended on
2026-12-08 … 2026-12-13 after a code/data review (F1–F5), a critique (B1–B3, A1–A7) and a final
check (C1–C6), each verified against the data. **This file is the single source for execution.**
The history of the reasoning (why options were rejected, what was verified) is in
`docs/phase-2/ap2_plan_history/`; references below such as "review F3", "B1" or "C2" point
there. Complements `CONTEXT.md`
(read that first). This document is meant to be executed by Claude Code: decisions here are
**settled** unless the author reopens them; do not re-debate them, ask if something conflicts
with the code. Items marked **[AUTHOR TO CONFIRM]** need a one-line answer from the author before
the step that uses them.

**Budget (revised 2026-12-13, C1):** **10–12 working days**. The plan grew with the F5 design
(joint rasters, guard bands, mixed references, negatives with contact-sheet review, per-series
review of val/test windows). Order of cuts if days must be saved:
1. the hyperparameter sweep;
2. FC-Siam-conc (run only FC-Siam-diff);
3. the outer-ring FP review, limited to a fixed sample.

Never cut the statewide evaluation, which is a deliverable.

**Units.** The Planet grid is EPSG:3857 with 4.777 m pixels *in projection units*. At ~49° N one
pixel covers **≈ 3.14 m on the ground** (4.777 × cos 49°). Distances below are given in pixels
with the ground equivalent: 256 px ≈ 0.8 km, 320 px ≈ 1 km, 512 px ≈ 1.6 km.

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
- **Month classes (added 2026-12-13).** Labeling was sparse inside a site's activity span:
  498/1039 site-months labeled for the new sites, 59/157 for the thesis sites. An unlabeled month
  inside the span is therefore **unknown**, not negative. The thesis did not mark start and end
  systematically, so its before/after months are unknown too.

  | Month t relative to a site | New sites | Thesis sites |
  |---|---|---|
  | Labeled month | positive (polygon) | positive (polygon) |
  | Inside span (first → last labeled month), unlabeled | **ignore** | **ignore** |
  | Calendar month immediately before the first labeled month, if imagery exists for it (guard band, A1) | **ignore** | ignore |
  | Earlier months before the start | negative | ignore |
  | Calendar month immediately after the last labeled month, if imagery exists for it (guard band, A1) | **ignore** | ignore |
  | Later months after the end | negative | ignore |
  | Checked by eye, no construction (`status = checked_no_construction` in the neighbour CSV) | negative | negative |
  | The site's own visually checked reference month (D1) | negative | **negative** |

  - "Ignore" pixels = the site's footprint (union of all its polygons) for that month. They are
    excluded from the loss and from every metric.
  - Guard bands (A1): early site preparation is often not visible as construction, and "finished"
    is subjective. So the month just before the first label and the month just after the last
    label are not used as negatives.
    - **Only consecutive calendar months (author, 2026-12-13).** The guard band applies only if
      that neighbour image is exactly one calendar month away. Across the winter gap (no
      Dec–Feb imagery) or the excluded 2023_11, the nearest image is 3–5 months away and is
      treated like any other before/after month.
    - Effect on the 66 labeled new sites: 38 starts and 60 ends keep a guard band; 19 starts
      and 5 ends do not.
  - **Manual overrides:** `data/geopackages/month_overrides.csv` (`site, month, class, reason`)
    sets the class of single site-months on top of this table. The dataset builder applies it
    last.
    - First entry: site 71 `2020_08` = ignore. It shows ground preparation, then a pause (grass
      by `2020_11`). How long it had been in that state is unknown, because there is no earlier
      imagery.
    - Cases found in the val/test series review go to the same file.
  - Do not interpolate polygons into unlabeled months (A2), and never for val/test. Optional
    training extra (§4): pixels positive in both bracketing labeled months may be positive in
    between.
- **Joint label raster.** The target of a crop at month t is built from **all** sites inside the
  crop, not only the site the crop was made for. Each site contributes its own class at t (table
  above). Where classes overlap, positive > ignore > negative.
  - To make this possible, the neighbour-months were labeled (2026-12-13). These are the months
    in which a site is labeled and a neighbour falls inside its 512 px window:
    `/data/site_crops/neighbour_months_to_label_512.csv`.
  - Priority 1 is done: 48 labeled, 4 checked without construction.
  - Priority 2 (124 rows) is optional. Its months fall under the table automatically (mostly
    "ignore").
  - Step 1 counts the ignore share per crop. Training micro-crops with more than ~50 % ignore
    are skipped (A3).
- **Unreviewed area (B2, C2; revised 2026-12-13).** Labels were drawn on the kit crops, which are
  **1 × 1 km on the ground (~320 px)**. They cover 39 % of the 512 px window. Even inside the kit
  crop, other construction was not systematically labeled (the labeling targeted one site, then
  the known neighbours). Only 858 of 2,288 negative months of the new sites have a kit crop at
  all.
  - The C2 pilot (sites 24, 27, 30; 18 months) took **1–2 min per 6 months**. It found a large
    unlabeled site inside site 24's window, now **site 71**.
  - **Training:** months and areas that were not reviewed stay as the table says (the outer ring
    is negative). The noise is tolerated.
  - **Val/test: per-series review of the whole window.** After the split is fixed, every val and
    test site gets one contact sheet with **all its months** over the full 512 px window, with
    the existing labels drawn. The author marks any unlabeled construction with its month range
    (estimate: 3–5 min per site, ~2–3 h for ~30 sites). Findings are labeled, or set to ignore
    via `month_overrides.csv` or an ignore polygon. After that, the **whole 512 window counts as
    reviewed** for val/test, in every month, negative months included.
  - Report the review result (n findings, how handled). Remaining FP blobs in the test windows
    are still reviewed by eye.
  - **Rejected:** using the `gebaeude_kr` `beginn` attribute to mark likely construction as
    ignore. `beginn` is the start date of the ALKIS object version, not the start of
    construction: the pilot region has ~6,000–11,000 buildings for every year 2017–2026
    (63,153 for 2019–2026 outside the known sites), and a median of 49 of them per site lie
    inside the already-reviewed kit crops without being construction.
- **General negatives (random locations, reviewed by eye).** These add urban fabric, fields and
  forest without construction, away from the known sites.
  - **Locations:** random points in the pilot region, stratified by building density. Density is
    the share of `gebaeude_kr` building area in a 500 m window.
  - **Strata:** dense urban / peri-urban / open (fields, forest), **30 points per stratum (~90
    in total)**. Uniform sampling would be almost only fields and forest.
  - **Exclusion (amended, A5):** negative windows must not overlap any site window. A negative
    point needs a distance > ~450 px (≈ 1.4 km on the ground) to every known site (centre to centre: half of 512 px plus
    half of 384 px). Negatives use a **384 px macro window** with a random 256 micro-crop. If
    the dense-urban stratum becomes too small, overlap is allowed only there. Check on Day 0.
  - **Months:** 6 Apr–Sep months per point, spread over 2020–2026 (excluded months never used: 2020_07, 2021_11, 2023_11, 2024_11). This
    allows (reference, t) pairs with an all-negative target.
  - **Review:** one contact sheet per point (the 6 months side by side) plus a CSV (`ok` /
    `discard`). A discarded point with construction is a candidate new site. If many are
    discarded, sample more.
  - **Hard negatives (A5):** what matters is diversity, not count. Add:
    - the 5 discarded sites **20, 29, 31, 32, 42** (bright roofs, solar panels, parked cars),
      which are exactly the known false positives;
    - ~15 targeted points: quarries / gravel pits, solar parks, large parking and logistics
      yards, harvested or ploughed fields in Jul–Sep. No ATKIS land-use layer is available
      locally (only Verkehr, Gebäude, DIM), so they are picked by eye unless such a layer is
      obtained. All are reviewed with the same contact sheets.
  - **How negatives enter training (A5):**
    - Single-image (D4b): each (point, month) with an all-negative target.
    - Siamese: (earlier month, later month) pairs among the point's months, all-negative target,
      sampled per epoch.
    - The **same sampling share** of negative points and negative months is used for D4b and
      the Siamese models (e.g. ~1/3 of the samples), so the comparison stays about architecture.
  - **Split:** each negative point goes to one split as a whole, following the proximity rule
    in D6.

### D1 — Pair definition: fixed "before" reference (option A)
- A pair is **(reference image before construction, month t)**. Target = **construction active
  at t** (the D0 class at t). With a clean reference this equals new construction.
- **Mixed references in training (B3, amended 2026-12-13).** In D8 the reference (`2024_06`)
  already contains construction at every site active then, a case the clean-reference pairs
  never show.
  - In **training only**, a fixed share of pairs (~30 %) uses as reference **any earlier
    April–September month of the site** (C4), before or inside the span. The target is
    unchanged (the class at t). The Apr–Sep restriction keeps all references in the same season
    as the D8 pair.
  - Val/test keep the clean reference.
  - Limitation to report: the test set measures only clean-reference pairs; the
    "reference with construction" case is measured only in D8.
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
  - **Sites without any clean reference (B1, corrected 2026-12-13).** (After Day 0: 17 sites, see
    "Day 0 results" in §3.) 12 sites have their first
    labeled month in `2020_08`, the first month with imagery: new 7, 9, 10, 33, 34, 38, 52, 59,
    69 and thesis 238, 254, 260.
    - `2020_07` is **100 % no-data** at all 12 (alpha band = 0); it does not cover the pilot
      region. The earlier note "2020_07 is clean in the pilot region" (review F3) was wrong.
    - So no pre-construction image exists for them, and they get no clean reference
      (`ref_fallback` is dropped).
    - **They are excluded from validation and test.**
    - **They stay in training** for both model families: the single-image model uses their
      months directly; the Siamese models use them only through mixed-reference pairs (B3).
  - Thesis sites: start month = earliest `label_date` per site. Drop the polygons in Dec–Feb (no
    image) and **drop the malformed date "2024_21" on thesis order 53** (do not guess it).
  - Visual check of every chosen reference (no visible construction). A checked reference month
    is a verified negative of that site (D0), also for thesis sites. For the 12 sites without a
    kit crop in their candidate months (5, 11, 12, 14, 15, 18, 21, 25, 27, 30, 46, 48), generate
    crops with `crop_extra.py`.
  - Known limitation (report it): one summer reference per site means pairs with t in Mar/Oct/Nov
    contain seasonal change.
  - Site 6 was corrected on 2026-12-13: its start moved from 2024_07 to 2024_09, so its reference
    moves from 2024_05 to 2024_07. Always compute references from the current `labels.gpkg`,
    never from older lists.
- **Crop window (added 2026-12-13):**
  - **Training:** one **512 × 512 px macro crop** (≈ 1.6 km on the ground) per site on the Planet grid. At
    every epoch, a **256 × 256 px micro-crop** is drawn **uniformly among all positions that
    contain the site**, and the same window is used for the reference and for t.
    - Why: the thesis used 314 px macros with ±20 px jitter, so the site was always near the
      centre. That teaches a centre bias. Its 30 % "negative" crops mostly still contained
      construction.
    - With 512 px, the site (median extent ≈ 38 px, max ≈ 137 px) can sit anywhere in the
      256 window. Neighbour sites inside the window get their own classes through the joint
      label raster (D0).
  - **Validation and test:** no random crop. The model runs as a **sliding window** (256 px,
    stride 128, logits averaged in the overlaps) over each site's 512 macro window.
    - The window is read with a **64 px margin** (640 px), and only the inner 512 is evaluated,
      so border pixels have full context (A6).
    - Metrics count the whole window after the per-series review (D0, C2), minus ignore and
      no-data pixels, so the background around the site counts too.
  - The same windows and masks are used for every compared model (D4a, D4b, Siamese).
  - Fairness note (C5): the 13 sites without a clean reference (B1 + site 71) enter the
    single-image model with all their months, but the Siamese models only through
    mixed-reference pairs. This is a small difference in training data; mention it in the
    report.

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
  ReduceLROnPlateau, width 64); **pos_weight recomputed on AP2 data**, on non-ignore pixels only.
- **Masked loss (A7):** BCE and Dice exclude ignore and no-data pixels from prediction and
  target. Dice is computed **over the whole batch**, not per sample: the current
  `bce_dice_loss` (`src/model.py`) sums per sample and then averages, which is unstable on
  all-negative crops (general negatives, negative months). Change it for AP2.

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
- **Comparison table in three levels (A6, adopted 2026-12-13).** AP2 deliberately improves the
  process (window, sampling, negatives, ignore class); the thesis set-up is not reproduced.

  | Row | Model | Evaluated on | What it shows |
  |---|---|---|---|
  | 1 | Thesis model | Thesis test set, thesis protocol (numbers **as published**) | Starting point, as reported |
  | 2 | Thesis model as delivered (D4a) | AP2 test set, AP2 protocol | Same model under the new, stricter evaluation |
  | 3+ | Single-image retrained (D4b), Siamese AP1, Siamese scratch | AP2 test set, AP2 protocol | What the new process and architecture achieve |

  - Row 2 vs. rows 3+ is the like-for-like comparison the brief asks for ("identischer
    Test-Datensatz").
  - Row 1 vs. row 2 shows how much of the published thesis performance depended on its
    evaluation set-up.
  - Row 1 vs. rows 3+ is the headline, but it mixes both effects. One short paragraph under the
    table explains this.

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
  thesis-train sites 52 and 265), and excluding the 12 sites without a clean reference (D1, B1). Reason: the thesis model was trained/validated
  on 11 of the 13 pilot thesis sites; any of them in test would inflate D4a.
- **The 12 usable pilot thesis sites go to train/val only** (C5): 53, 61, 67, 238, 242, 245, 246,
  247, 254, 259, 260, 264. Thesis 52 and 265 are superseded by new sites 7/21/34/51, and 257 has
  no usable polygon. Total: **65 + 1 (site 71) new + 12 thesis = 78 sites**.
- **Proximity groups (added 2026-12-13).** Two sites whose 512 px macro windows overlap
  (centroid offset < 512 px in x and y, ≈ 1.6 km on the ground) share pixels, so they go to the **same split**.
  - Groups are built by connecting overlapping windows (connected components), and the split is
    drawn per group, not per site.
  - 44 of 78 sites have a neighbour closer than ~250 px (≈ 0.8 km on the ground).
  - A group that contains a thesis site, or one of 7/21/34/51, goes to train/val as a whole.
  - **Computed on 2026-12-13 (A4, C5):** without thesis 52/265, 77 sites form **39 groups**; the
    largest has 10 sites and contains thesis sites. No giant component, so the masking fallback
    of the critique is not needed.
    - **45 test-eligible sites in 32 groups** (largest: 5); **40 sites in 28 groups** after
      removing the B1 sites. A ~15-site test set is feasible.
    - Site 71 (added later) joins site 24's group and is training-only (no clean reference).
    - Final counts after Day 0 (81 sites, 40 groups, saved split): see "Day 0 results" in §3.
  - General negative points (D0) join the group of any site whose window they overlap.
    Otherwise they are assigned to a split at random, in the same proportions.
- Stratify the test set by hand: urban/rural, site size, construction years. (The former rule
  "include 2 fallback-reference sites" is dropped: those sites have no clean reference, B1.)
- Show the proposed split to the author before saving it.

### D7 — Metrics
- Pixel level: precision, recall, F1, IoU (brief). They are computed on the sliding-window
  prediction over each test site's 512 window (fully reviewed, D0/C2), excluding ignore and
  no-data pixels (D0, D1).
  - Aggregation (A6): **micro** (TP/FP/FN summed over all test site-months) is primary;
    per-site **macro** is secondary, because large sites dominate micro.
  - State the test composition: positive months, negative months, negative points.
- **False-alarm area per km²** on the general negative points of the test split (A5): the most
  useful number for the production recommendation.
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
  - **Inside the labeled period:** 2024–2025 lies within the 2020–2026 archive, and 32 known
    thesis sites outside the pilot region are active in `2025_06`, so recall can be measured
    (see below).
  - **Rejected:**
    - Pairs mixing seasons (e.g. a spring reference with an autumn target), because seasonal
      change would dominate.
    - Pairs several years apart, because more unrelated change accumulates and the question is
      less operational.
    - 2020_07, because its BW coverage is incomplete.
- **Target definition (B3):** a true positive is **construction active in `2025_06`**, not only
  "new since `2024_06`". This is the criterion for the visual verification.
- No statewide labels exist → **sampling-based confusion matrix**:
  - **Precision:** stratified random sample of detections, visually verified.
  - **Recall (C3, adopted 2026-12-13):** on known sites outside the pilot region. Of the 117
    thesis sites outside the pilot region, **32 are active during `2025_06`** (13 with a polygon
    exactly in `2025_06`). For each, record whether the model detects it in the
    `2024_06` → `2025_06` run. Report it as "recall on known sites outside the pilot".
    - These 32 sites are **reserved: never used in any AP2 training**, not even if more data is
      needed later.
    - Valid for the AP2 models only, not for D4a (the thesis model was trained on many of them).
    - If 32 is too few, widen to thesis sites active in any June with a clean previous June,
      running inference on those windows only (87 such sites).
  - Non-detections: a random sample only gives a rough miss rate; a rare class makes it useless
    for recall.
  - The LGL building layer (`beginn`) is **not** used as a recall reference: it is the ALKIS
    object-version date, not the construction start.

---

## 3. Execution plan

Each step has a check that must pass before moving on. The day numbers are the original 7–8-day estimate; the realistic total is 10–12 days (see Budget): Day 0 ≈ 1.5–2, step 1 ≈ 2–3.

| Day | Step | Check |
|---|---|---|
| 0 | **Backup** labels (`labels.gpkg`, `sites.gpkg`), labeling kit, code (commit + remote copy). **Compute reference months** (D1), **build proximity groups and fix the test split** (D6); save both to files. **Sample the general negatives** with the new exclusion distance, plus the hard negatives (D0), and hand the contact sheets to the author for review. After the split: **per-series review sheets of all val/test windows** (D0, C2) | Author has seen and approved the split; backup exists outside the workstation; val/test series reviewed and findings handled |
| 1 | **Step 1 — Dataset builder:** rasterize labels to compressed GeoTIFF on the Planet grid as **joint label rasters** (positive / negative / ignore, D0) on 512 px macro windows; build 8-band stacks per site/month; build pairs (D1); exclude 2020-07, 2021-11, 2023-11, 2024-11 (`EXCLUDED_MONTHS`); mask zero-valued pixels; targets from `labels.gpkg` only (D0); random 256 micro-crop sampler with mixed references (B3) for training, sliding window with 64 px margin for val/test (D1); guard bands (A1); month overrides (`month_overrides.csv`); masked batch Dice (D3) | Pixel counts of rasterized masks match polygon areas; ignore areas checked on a few sites with neighbours; a few pairs visually checked in QGIS; reference months visually checked |
| 2 | **Step 2 — Baselines:** thesis model inference on the test set with its own preprocessing (D4a); train retrained single-image model (D4b) | Metrics for both on the test set, same masks |
| 3–4 | **Step 3 — Siamese:** FC-Siam-diff vs. conc, 2–3 learning rates. **Overnight:** from-scratch ablation (D5) | Validation F1/IoU logged for every run; best config chosen on validation only |
| 4 | **Step 4 — Test evaluation:** all models on the test set, pixel + object metrics, timings | One comparison table in three levels (D4): thesis as published / thesis as delivered / thesis re-thresholded / single-image retrained / Siamese AP1 / Siamese scratch; micro + macro; false-alarm area; outer-ring FP review (B2) |
| — | **Checkpoint:** decide whether to extend (see §4) | — |
| 5–6 | **Step 5 — Statewide:** inference on one date pair, timing, stratified sample of detections (precision), recall on the 32 reserved thesis sites outside the pilot (D8), confusion matrix | Confusion matrix with sample sizes stated; recall on known sites reported |
| 7–8 | **Step 6 — Report:** qualitative analysis (typical false positives/negatives), recommendations for production use, limitations, future work | Report PDF |

### Day 0 results (2026-12-14 … 2026-12-17)

Day 0 is done. Details per day in `docs/logbook/2026-W51.md`. Numbers that replace the
estimates above:

- **Sites: 81** = 69 new (sites 72, 73, 74 added from the negatives review) + 12 pilot thesis;
  617 polygons in `polygons_Karlsruhe`. Kit: 2,317 crops.
- **Excluded months: 2020_07** (no data), **2021_11, 2023_11, 2024_11** (defective mosaics;
  2021_11 and 2024_11 added after the series review, no polygons in them).
- **References (D1):** 64 clean, all checked by eye (`ap2_reference_months.csv`,
  `ap2_reference_review.csv`). **17 sites without a clean reference** (training only): the 12
  B1 sites plus 71, 73, n30, n48 and t245.
- **Proximity groups:** 40 (largest: 10 sites).
- **Split (`ap2_split.csv`, approved): test 15 sites / 12 groups, val 14 / 9, train 52 / 19**
  (all 12 thesis sites in train). Groups with a no-reference site go wholly to train (option a).
- **Negatives (`ap2_negatives.gpkg`): 118 kept points / 679 point-months**:
  - 89 random (open 30, peri-urban 30, dense urban 29; 16 random points discarded for
    construction);
  - 5 discarded sites (fixed to train);
  - 24 hard negatives from ATKIS Basis-DLM (8 quarries, 5 solar parks, 4 parking, 7 fields;
    `data/geopackages/hard_negatives/`), more than the planned ~15 because the author kept all
    clean solar/parking candidates.
- **Negative split (D6):** no point overlaps a site window, so all non-fixed points are assigned
  at random in the site proportions (64 / 17 / 19 %), stratified by density stratum or ATKIS
  type: **train 77 points (446 point-months), val 19 (109), test 22 (124)**.
- **Month overrides:** 24 rows in `month_overrides.csv` (reference strips and series review).

**Main risk:** step 1 (the dataset builder does not exist yet). If it overruns, cut the
hyperparameter sweep first, never the statewide evaluation (it is a deliverable).

---

## 4. Out of scope now — candidates if time is extended (in this order)

1. ~~Random reference sampling~~ — promoted to D1 (mixed references, B3). Remaining extra:
   positive interpolation between bracketing labeled months (D0, A2).
2. Synthetic pairs à la STAR / ChangeStar (pairs across sites / with non-construction background)
   to fight the small sample size.
3. U-TAE on the full monthly series (answers "when is the site active"; outside the "pairwise"
   brief, so only as an extra experiment).
4. Remote-sensing foundation models (e.g. DOFA, handles arbitrary band counts; caveat: ViT patch
   of 16 px ≈ 50 m on the ground, pretrained on other sensors).
5. Cross-validation by site groups instead of a single split.
6. NDVI/NDWI as extra input channels (low expected gain: they are band combinations a CNN can
   learn).

Items not done go to "future work" in the recommendations.
