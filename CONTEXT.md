# CONTEXT — jaar_road_detection (Baulanderschließung)

Briefing for discussing, reasoning about and making decisions on this project **without access
to the code**. Self-contained: every number needed for a discussion is in here. State as of
**2026-12-08** (pointer to the AP2 plan and answered questions added 2026-12-11). Where something
is unresolved, it says so.

> **AP2 execution plan:** the settled decisions for the AP2 model (Siamese change detection,
> pairs, input, comparisons, split, metrics, statewide run) are in **`docs/AP2_PLAN.md`**, checked
> against the code and data (history in `docs/phase-2/ap2_plan_history/`). Where this document and the plan differ, the
> plan wins.

---

## 1. Objective

Applied research project at HfT Stuttgart on **Planet satellite imagery of Baden-Württemberg
(BW)**. Two chained work packages:

- **AP1 — Road detection (closed; delivered and accepted on 2026-09-15).** A binary U-Net
  (road / not road) trained on masks derived from ATKIS Basis-DLM road vectors. Its main purpose
  is **pretraining**: its encoder is meant to be the warm start for the AP2 model. Deliverables:
  statewide classified road shapefile, pilot rasterization, trained model.
- **AP2 — Construction-site detection, in progress.** Detect construction sites (new
  development areas, large building projects) **and when they are active**, from a time series of
  monthly mosaics. The data basis is done (image archive, site inventory, labels), and so is Day 0
  of the AP2 plan (reference months, split, reviewed negatives). The method is chosen (Siamese
  change detection vs. the thesis model and a single-image U-Net, `docs/AP2_PLAN.md`), but **no
  AP2 dataset or model has been built yet**.

Both work packages use the same **pilot region: Region Mittlerer Oberrhein (Karlsruhe),
≈ 2,135 km²**.

The project builds on the author's own master's thesis code (a construction-site detection
pipeline on Planet imagery with a custom PyTorch U-Net). Parts were reused, adapted or
rewritten after an explicit audit (milestone M1.0).

**People:** Michael (technical contact; validates scope and schema decisions), Maryse (provided
a construction-site database, see §4.3), LGL (Landesamt für Geoinformation und Landentwicklung
BW: ATKIS road data, building layer, DOP orthophotos). Project language is English; the author
is not yet fluent in German, German terms are kept as-is.

---

## 2. Current architecture

Not an application or service: a set of **batch Python scripts** plus a **labeling kit in
QGIS**, all on one Linux workstation with a GPU.

```
Planet Basemaps API ─► monthly quads (GeoTIFF) ─► one VRT mosaic per month (all of BW)

ATKIS Basis-DLM ─► buffered road polygons ─► AP1 deliverable shapefiles

AP1: rasterize binary mask → 512×512 tiles → spatial train/val/test split
     → per-band normalization → U-Net training → visual QC

AP2: building layer (filtered by year) + visual check ─► 74 candidate sites (points, 5 discarded)
     ─► labeling kit: RGB crops 1×1 km per site and month + QGIS time slider
     ─► hand-drawn polygons per site and month (labels.gpkg) + per-site attributes (sites.gpkg)
     ─► Day 0 (done): reference months, proximity groups, split by group, reviewed negatives
     ─► [NOT BUILT] joint label rasters + 8-band stacks per site/month → pairs
         → Siamese models (AP1 encoder warm start) vs. single-image U-Net and the thesis model
```

**Where things live (for reference only):** code in `src/`; imagery in `data/planet/` (~2.5 TB);
vectors in `data/geopackages/` (`roads_gw.gpkg`, official AP2 labels `labels.gpkg`, site
attributes `sites.gpkg`); AP1 models in `data/models/`; reports in `docs/phase-1/` and
`docs/phase-2/`; weekly logbook in `docs/logbook/`. The AP2 labeling kit lives **outside the
repository** in `/data/site_crops/` (~1 GB with the Day 0 review sheets); labels edited there are
synced to the repository with `tools/sync_labels.py`. Entry point for the folders and flows:
`README.md`.

---

## 3. Stack and key dependencies

| Component | Version / detail |
|---|---|
| Python | 3.13, one venv shared with the thesis code |
| Deep learning | PyTorch 2.9.1 (CUDA 13.0), GPU NVIDIA RTX A5000 24 GB |
| Geodata | rasterio 1.4.3, geopandas 1.1.1, fiona 1.10.1, pyogrio 0.11.1, shapely 2.1.2, pyproj 3.7.2, GDAL 3.8.4 (CLI) |
| Other | numpy 2.3.5, pandas 2.3.3, matplotlib 3.10.8, requests, python-dotenv |
| GIS | QGIS 3.34 (labeling, visual review; its system Python edits the QGIS project files) |
| Reports | Markdown → PDF with pandoc + pdflatex |

**Input data**

- **Planet Basemaps**, product `ps_monthly_sen2_normalized_analytic_8b_sr`: monthly
  "best-pixel" composite, 8 surface-reflectance bands (coastal blue … NIR, uint16) + band 9 =
  alpha mask (65532 valid / 0 no data), ~4.78 m/px, native EPSG:3857, 270 quads per month for BW.
- **Archive:** 2020-07 – 2026-09, **55 months**, March–November only (2020: only Jul/Aug/Nov;
  2026: Mar–Sep). 2020-07 covers only the eastern 47 % of BW and not the pilot region.
- **ATKIS Basis-DLM** road axes (LGL), for AP1.
- **Building layer (Gebäude)** with a `beginn` attribute, used to find AP2 candidates. Note:
  `beginn` is the start date of the ALKIS object version, not the start of construction
  (~6,000–11,000 buildings per year in the pilot region). It worked as a candidate filter only
  because every candidate was confirmed visually.
- **Thesis labels:** 135 sites, 13 inside the pilot region.
- **Maryse's construction-site database** (see §4.3, currently not used).

---

## 4. Decisions taken (why, and what was rejected)

### 4.1 General / data

| Decision | Why | Rejected alternatives |
|---|---|---|
| Planet monthly basemap, not daily scenes | Already composited and cloud-reduced, same product every month; daily-scene post-processing did not fit the time budget | PlanetScope daily scenes (better temporal resolution, much more processing); Sentinel-2 (free, but 10–20 m/px) |
| Keep native EPSG:3857, no resampling | Avoids interpolating Planet pixels; masks are rasterized on the Planet grid | Reproject everything to EPSG:25832 |
| Download all of BW, not only the pilot | Same product and extent as AP1; allows scaling without re-downloading | Pilot region only |
| Exclude December–February | Snow, low sun, dormant vegetation: little value for detecting construction (author's domain judgement) | Full-year series |
| Add 2021 as a full season | "Before construction" baseline | — |
| Band 9 = alpha mask | Confirmed in the data (0 / 65532) | Treat it as a quality (UDM) band |

### 4.2 AP1 (roads) — final model: test IoU 0.444, F1 0.600, precision 0.579, recall 0.636

| Decision | Why | Rejected alternatives |
|---|---|---|
| **Binary** model (road / not road) | Confirmed by Michael on 2026-09-01 | Multi-class by road type (asked in the original brief; the 4-class taxonomy is kept only as vector metadata) |
| Rail excluded from the mask | Not a road | Rail as positive |
| Train on the pilot region only | Working assumption agreed at the start | All of BW (identified as the biggest untested lever) |
| **Spatial** split | Avoids leakage between neighbouring tiles | Random per-tile split from the thesis (rewritten) |
| Tempered weighted BCE (pos_weight = √(bg/fg) ≈ 5.98) + Dice, α = 0.5, ReduceLROnPlateau, base width 64 | Best of 11 runs; favours recall on thin/rural roads | Unweighted loss, cosine LR, α 0.3/0.7, width 32/128; Tversky (never actually ran in the thesis code because of a bug) |
| Patch 512×512 | Inherited from the thesis | **Never validated** against another size |

### 4.3 AP2 (construction sites)

**Current numbers (2026-12-17, after AP2 Day 0):** 74 sites identified, 5 discarded, **69 active**
(site 71 found on 2026-12-13, sites 72–74 on 2026-12-15, all during negatives reviews), labeled
with **617 polygons**. In addition, there are **12 usable pilot thesis sites** (thesis 52/265
are superseded by new sites and 257 has no usable polygon) → **81 sites**. Labeling kit: 2,317
crops of 1 × 1 km on the ground (~320 px, because one EPSG:3857 pixel of 4.777 m covers
≈ 3.14 m on the ground at 49° N).

| Decision | Why | Rejected alternatives |
|---|---|---|
| Own site inventory: candidates from the building layer filtered by year of `beginn` (2020–2025), each confirmed visually in the monthly mosaics | Gives sites with visible activity inside the archive period | Using an external database as the primary source |
| **Maryse's database: received but not used for now** | Some of its sites in the pilot region were checked *after* the visual inventory was done; none of the checked ones showed construction in progress. The inventory already has enough sites to train | Merging it in now. **Kept as a reserve** if more labels are needed to make training more robust |
| Label polygons per site **and month**, on 1×1 km RGB crops (bands 6/4/2) | Usable for single-image segmentation and later for a two-date (Siamese) model; crops are portable | One yes/no flag per site; labeling on full mosaics |
| Contrast stretch 2–98 % **per site** (same for all its months), baked into 8-bit crops | Colour changes between months are real, not contrast re-adjustments | QGIS global stretch (it caused false positives: sites 20, 31, 32) |
| Any other construction visible in a crop is also digitized | Avoids teaching the model that construction is background | Labeling only the main site |
| Site dates = first / last month with **visible activity** | Monthly composites cannot date the works exactly | Visual start/end estimates |
| One hand-picked post-construction image per site, **April–September only**, as a rule the year after | Comparable season; Oct/Nov have low sun, long shadows and defective mosaics. 64 of 65 sites have one | Automatic choice by image-quality metrics (matched only 5 of 34 manual picks) |
| Thesis labels only inside the pilot region; new labels win where both exist | Same AOI as AP1; avoids conflicting labels | Using all 135 thesis sites |
| All months of a site go to the same split | Avoids train/test leakage | Split per image |
| Exclude 2020-07, 2021-11, 2023-11, 2024-11 (kept on disk) | 2020-07 has no data in the pilot region; the three November mosaics are defective (haze, cloud masks) at many sites (series review 2026-12-16); no polygons on them | Keep them as hard examples; per-site ignore |
| Keep 2020-08 for the pilot-region model | Clipping is local: 1.4 % of pilot pixels have red = 0, none at the 9 sites labeled in that month | Exclude it (decided, then reverted on 2026-12-08) |
| Discard sites 20, 29, 31, 32, 42 | False positives: roof brightness, solar panels, parked cars | — |
| Planned first model: single-image segmentation (construction / no construction) with the AP1 encoder as warm start; Siamese model afterwards | Reuses AP1; labels support both | — (land-cover comparison still under consideration, see §6) |

---

## 5. Constraints

- **Frozen data.** Planet access **ended** in November 2026 (key valid, no mosaics listed). The
  archive is final: no new months, no re-downloads, no replacement of damaged files.
- **Temporal resolution.** Monthly composites: activity can only be dated to the month, and each
  mosaic blends several acquisitions. No Dec–Feb.
- **Spatial resolution.** ~4.78 m/px: thin streets and small sites are near the limit.
- **Small sample.** 81 sites (69 new + 12 thesis) is small for a deep model.
- **Seasonal scope.** Post-construction images are only April–September, so the model is
  expected to be reliable on April–September imagery; October/November performance is unknown.
- **Infrastructure.** One workstation (RTX A5000, 24 GB). The data disk (9.1 TB) is 88 % full
  (~1.1 TB free), Planet imagery alone ~2.5 TB. An antivirus scan once saturated disk I/O for
  hours.
- **Costs.** No cloud costs. The relevant cost was Planet access, which is no longer available.
  LGL data are open data (dl-de/by-2-0: the source must be credited).
- **Time.** The author works about 3 days per week on the project.
- **Not applicable:** latency, exchange/broker. This is not a real-time or trading system;
  everything runs in batch.

---

## 6. Open problems and pending questions

Honest list of what is **not** resolved.

**AP2 — model and dataset (the main open front)**
1. **No AP2 model and no dataset builder exist yet** (milestones M2.4–M2.6 not started).
2. ~~Method not chosen~~ **Answered (AP2_PLAN D1, D3, D4):** Siamese change detection
   (FC-Siam-diff vs. FC-Siam-conc, shared AP1 encoder) on pairs of (pre-construction reference,
   month t). It is compared against the thesis model as delivered and against a single-image
   U-Net retrained on the same data.
3. **Train/val/test split by site (M2.4) — rule answered (AP2_PLAN D6), split saved 2026-12-15:**
   - test ≈ 15 sites drawn only from new sites, excluding 7, 21, 34 and 51 (they overlap
     thesis-train sites) and the sites without a clean reference (17 after Day 0); whole
     proximity groups go to one split; the thesis sites go to train/val only;
   - stratified by hand; fixed once, before training.
   - **Saved (`data/geopackages/ap2_split.csv`): test 15 sites / val 14 / train 52**, in 40
     proximity groups. Details in AP2_PLAN §3 "Day 0 results".
4. **Negatives and unlabeled months (answered 2026-12-13, see AP2_PLAN D0/D1/D6):**
   - Unlabeled months inside a site's span → ignore.
   - Before/after the span: negative for new sites, ignore for thesis sites.
   - Targets come from joint label rasters of all sites inside a crop. The neighbour-months were
     labeled to support this.
   - Training uses 512 px macro windows with a random 256 micro-crop; val/test use a sliding
     window. Proximity groups keep sites in the same split.
   - Negatives (`ap2_negatives.gpkg`), all reviewed by eye: 89 random points stratified by
     building density, the 5 discarded sites, and 24 hard negatives from ATKIS (quarries, solar
     parks, parking, fields) → 118 points / 679 point-months; split train 77 / val 19 / test 22.
5. **"Finished" vs. "active":** when a site stops being construction is subjective; an explicit
   per-site, per-month status (none / active / finished / unclear) was considered, not built.
6. **Consistency between thesis and new labels:** possibly made with different criteria; not
   checked.
7. **Real start/end intervals** (between the labeled month and the nearest image without
   activity): postponed by the author.
8. **Masking zero-valued pixels** when building the dataset: **decided** (AP2_PLAN D2). Zero
   pixels are excluded from loss and metrics.
9. **17 of the 85 thesis polygons** fall in months that are not in the archive (mostly Dec–Feb)
   and will be left out.
10. ~~Is the AP1 road encoder actually useful?~~ **Answered by design (AP2_PLAN D5):** a
    from-scratch ablation of the same Siamese model will measure it. The result is still
    pending.
11. **When to bring in Maryse's database:** only if more labels are needed. No criterion yet for
    "needed" (e.g. a validation-metric plateau, or poor performance on specific site types).
    Its sites would also need to be checked for visible activity first.

**AP1 — questions left open**
12. Recall vs. precision priority for roads: recall was chosen without a firm answer on the end
    use.
13. Patch size, augmentation, weight decay and statewide training were **never tested**.

**Data and infrastructure**
14. **8-bit crops clip very bright surfaces** (e.g. site 65): affects only visual
    interpretation, not the model data; not checked on the other sites.
15. ~~Defective November mosaics~~ **Handled (2026-12-16):** 2021-11, 2023-11 and 2024-11 are
    excluded; isolated defects in other months are set to ignore in `month_overrides.csv`.
16. **Reproducibility:** code, docs, logbook and label files are committed and pushed to the
    private GitHub remote (since 2026-12-15); the environment is pinned in `requirements.txt` only since
    2026-12-08 and has not been tested on another machine.
17. **Labeling kit outside the repository:** labels edited in QGIS must be copied back to the
    official files after every edit.
18. **LGL DOP orthophoto WMS** was failing on 2026-12-08 (server-side "dataset not found"); it is
    only a visual reference, not a model input.
19. Whether to ask IT to exclude the data disk from antivirus scans and `updatedb`.

---

## 7. Glossary

| Term | Meaning |
|---|---|
| AP1 / AP2 | Arbeitspaket 1 (roads) / 2 (construction sites) |
| Baulanderschließung | Development of building land; the project's overall theme |
| ATKIS Basis-DLM | Official German topographic vector dataset (roads, land use) |
| LGL | State surveying office of BW |
| DOP | Digital orthophoto (20 cm aerial imagery from LGL) |
| Quad / mosaic / VRT | Planet tile (one GeoTIFF) / all quads of a month / virtual GDAL mosaic over them |
| Crop | 1×1 km RGB image of one site and one month, used for labeling |
| Pre / during / post | Crop phase relative to a site's activity period |
| Pilot region | Region Mittlerer Oberrhein (Karlsruhe), the training area for both APs |
| Warm start | Initializing the AP2 model with the AP1 encoder weights |
