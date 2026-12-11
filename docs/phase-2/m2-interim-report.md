# AP2 — Interim Report: Construction-Site Detection (Baulanderschließung)

Status: **final (v2)** · Date: 2026-12-08 · Covers work from 2026-09-21 to 2026-12-08.

## 1. Summary

AP1 (road detection) was completed on 2026-09-15. AP2 now builds the data basis for
detecting construction sites in multi-temporal satellite imagery over the pilot region
(Region Mittlerer Oberrhein, the same area as AP1).

So far, AP2 has:

- **Built a monthly image archive.** It has 55 Planet monthly mosaics (8 bands, surface
  reflectance) for all of Baden-Württemberg, 2020-07 to 2026-09, and the archive has been
  quality-checked. Planet access has now ended, so this archive is final.
- **Built a site inventory.** 70 construction sites were identified by visual interpretation;
  5 were discarded as false positives.
- **Built a labeling kit** of 2,157 per-site RGB crops and a QGIS project with a time slider.
- **Labeling is complete: 78 sites with 603 polygons.** 65 of the sites (518 polygons) come
  from the new labeling, which was revised site by site and passed a final quality check. The
  other 13 sites (85 polygons) come from an earlier master's thesis dataset, restricted to the
  pilot region.

No model has been trained yet. Next: build the training dataset with splits by site.

### Milestone status

| Milestone (plan) | Status |
|---|---|
| M2.0 — Source of construction-site locations | Done: candidates from the building layer filtered by year, confirmed by visual interpretation (§5) |
| M2.1 — Labeling unit | Defined in practice: one polygon per active construction area per site and month (§6) |
| M2.1b — Temporal resolution | Fixed by data availability: monthly mosaics only (§3) |
| M2.2 — Temporal sampling per site | Done: all months within the construction period ± 3 months, extended to ± 1 year where coverage was short, plus post-image candidates (§6) |
| M2.3 — Manual labeling | **Done** (2026-12-07): 65 active sites / 518 polygons, revised and QC-checked, plus 13 thesis sites |
| M2.4 — Train/val/test split by site | Not started; rule fixed: all months of a site go to the same split |
| M2.5 — First model (warm start from the AP1 encoder) | Not started |
| M2.6 — Evaluation and report | Not started |

## 2. Objective and scope

Goal: detect construction sites (new development areas, large building projects) and when they
are active, from a time series of satellite images. AP2 follows on from AP1 in three ways:

- It uses the **same imagery product, grid and CRS**.
- It uses the **same pilot region** (Region Mittlerer Oberrhein, about 2,135 km²).
- It plans to **reuse the AP1 road U-Net encoder** as a warm start.

Two method families are under consideration; neither has been chosen yet:

1. **Land-cover comparison.** Classify each date, then compare the classifications before and
   after.
2. **Direct change detection.** Compare the image time series itself, for example with a
   single-image segmentation model first and a Siamese (two-date) model later.

The labels being produced (§6) can serve both families: they are polygons per site and month,
not a single yes/no flag per site.

## 3. Image archive

| Item | Value |
|---|---|
| Product | Planet monthly basemap, `ps_monthly_sen2_normalized_analytic_8b_sr` |
| Bands | 8 spectral (coastal blue … NIR), `uint16`, plus band 9 = alpha mask |
| Resolution / CRS | ~4.78 m/px, EPSG:3857 (native, no resampling) |
| Extent | All of Baden-Württemberg (270 quads per month), one VRT per month |
| Period | 2020-07 to 2026-09, **55 months** |
| Volume | ~2.5 TB |

**Months on disk:**

| Year | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov |
|---|---|---|---|---|---|---|---|---|---|
| 2020 | – | – | – | – | ✓¹ | ✓ | – | – | ✓ |
| 2021 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 2022 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 2023 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 2024 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 2025 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 2026 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | – |

¹ 2020-07 covers only the eastern 47 % of BW and does **not** include the pilot region. The
8-band SR product starts in 2020-07 for BW; 2020-03 and 2020-05 contain no data over BW.

**Design choices and constraints:**

- **December–February are excluded on purpose.** Snow cover, low sun angle and dormant
  vegetation make these months of little use for detecting construction activity.
- **Planet access has ended.** The API key is still valid, but Basemaps lists no mosaics. The
  archive is therefore frozen at 2020-07 – 2026-09: 2026-10 and later cannot be added.
- **Monthly mosaics are composites.** Each is a best-pixel composite of the month, not a single
  acquisition. The start or end of a construction can therefore only be dated to the month.

## 4. Image quality control

- **Truncated downloads.** 27 quads were incomplete because the download was interrupted. File
  size alone does not reveal this, so every quad was scanned (in two passes, as months were
  added) by checking that each internal tile lies inside the file. All damaged quads were re-downloaded,
  validated and replaced, and the affected VRTs were rebuilt. A re-scan found no damaged files.
- **Band 9 is an alpha mask** (65532 = valid, 0 = no data), not a constant quality band. It
  should be used to exclude no-data pixels from normalization statistics and from training
  tiles.
- **Monthly consistency check.** Two interior quads (Karlsruhe, Ulm) were checked over all 54
  months from 2020-08 to 2026-09 for per-band statistics, empty bands, zero fractions and
  outlier months (more than 3σ). First run on 2026-10-21 (50 months), re-run on 2026-12-08 on
  the full archive with the same results (`src/ap2_mosaic_qc.py`).
  - No empty or constant bands were found, and the alpha values are always valid.
  - **2023-11 (Karlsruhe)** is an outlier in bands 1–6, most likely haze or cloud that was not
    masked.
  - **2020-08** shows clipped reflectance in both quads (up to 18.6 % zeros in red).
  - **2026-07 (Ulm)** is flagged in band 7 (red edge) only, most likely harvest or drought.
  - The 2020–2021 sensor transition (Dove-R to SuperDove) shows no visible break.
- **Visual artefacts.** Bright green spots or lines from Planet's mosaicking are visible in a
  few months (for example 2024-08 and 2026-05).

![Monthly mean per band, quad 1072-1344 (Karlsruhe)](assets/m2-interim/ap2_mosaic_qc_means_1072-1344.png)

*Figure 1. Monthly mean surface reflectance per band, quad 1072-1344 (Karlsruhe). Outlier
months are circled; the 2023-11 jump is clearly visible.*

![Monthly mean per band, quad 1080-1340 (Ulm)](assets/m2-interim/ap2_mosaic_qc_means_1080-1340.png)

*Figure 2. The same for quad 1080-1340 (Ulm).*

**Decision (2026-12-08):**

- **2023-11 is excluded from training and validation.** It stays in the archive and in the
  labeling kit; the exclusion is applied when the dataset is built. No polygon lies on 2023-11;
  only the `during` months of the sites concerned are lost. It may later be used as a separate
  robustness test.
- **2020-08 is kept.** The first model is trained on the pilot region only, and there the month
  is usable: the 9 sites labeled on 2020-08 have no clipped pixels, and over the whole pilot
  region 1.4 % of the valid pixels have a red value of 0 (0 % in 2021-08). As a safeguard,
  pixels with a value of 0 in any band are treated as no data when the dataset is built. The
  decision should be revisited if the model is extended to the rest of BW.
- **2026-07 (Ulm, band 7 only) is kept:** the flag is limited to one band and fits a natural
  cause.

## 5. Construction-site inventory

- **70 construction sites** in the pilot region were identified in two steps: candidate
  locations from the **building layer (Gebäude), filtered by the year of its `beginn` attribute
  (2020–2025)**, then **visual interpretation** of the monthly mosaics to confirm the
  construction. Each site is a point with an approximate start and end date.
- **5 sites were discarded** after review with the per-site crops (§6):
  - **Sites 20, 31 and 32:** only a change in roof brightness. With a consistent contrast
    stretch, no construction is visible; the apparent change came from viewing the mosaic with
    QGIS's global stretch.
  - **Site 29:** a rooftop solar panel installation (roof change only).
  - **Site 42:** a parking lot whose visible change is parked cars.
- **65 sites remain active.**
- **Dates come from the labels, and they are dates of visible activity.** For each site:
  - `first_active_month` is the first month in which construction is **visible** in the
    imagery;
  - `last_active_month` is the last month in which **active** construction is visible.

  These are not the true start and end of the works. The works may have started before the
  first labeled month and ended after the last one; with monthly composites and no
  December–February images, the real dates can only be bracketed between the labeled month and
  the nearest image without activity. These intervals are still to be computed.
- **Activity periods.** First active year: 2020: 11, 2021: 19, 2022: 14, 2023: 11, 2024: 8,
  2025: 1, 2026: 1. The span from the first to the last active month is 5–52 calendar months
  (median 19).
- **Pre- and post-construction reference images.** For each site a representative
  post-construction image is chosen by hand, **always between April and September**, as a rule
  in the year after the last active month. October and November are excluded: low sun, long
  shadows, darker and sometimes blurred mosaics. A few sites keep a post image a few months
  after the works in the same year, or two years later, where that was the clearest view. An
  automatic choice by image-quality metrics did not reproduce the manual picks. **64 of the 65
  active sites have a post image**; site 53 is active until the end of the archive and has
  none. Two sites also have a pre-construction reference image (53 and 68). The months are stored per site
  (`first_active_month`, `last_active_month`, `post_image`, `pre_image`).
- **Spatial distribution.** The sites cover the whole pilot region, from dense urban areas
  around Karlsruhe to smaller towns and the rural east (Figure 3).

![Pilot region and site inventory](assets/m2-interim/ap2_region_sites_map.png)

*Figure 3. Pilot region (Region Mittlerer Oberrhein) on the Planet mosaic of July 2025, with the
active sites of the new inventory (yellow), the 13 master's thesis sites used (blue) and the
discarded sites (red). Numbered sites are shown in Figures 4–6.*

## 6. Labeling

### 6.1 Labeling kit

So that labeling can be done on any PC without the full BW mosaics, small crops are cut around
each site:

- **Size:** 1 × 1 km on the ground, centred on the site point (about 320 × 320 px in EPSG:3857),
  with no resampling.
- **Colour:** RGB 8-bit from bands 6/4/2 (red, green, blue).
- **Contrast stretch:** one 2–98 % percentile stretch per site, computed over all of the site's
  months together. Colour changes between months are therefore real and not a contrast
  re-adjustment.
- **Months:** every available month from the site's start to its end, plus the 3 available
  months before and after. During the revision this was extended: one year before and after
  for sites with short coverage, and April/May/August/September of the year after the works
  for choosing the post-construction image.
- **Volume:** **2,157 crops** (16–55 per active site, median 33), plus an index table that
  gives each crop's phase (pre: 373 / during: 1,139 / post: 645).
- **Display stretch limits.** Because the stretch is baked into 8-bit crops, very bright
  surfaces (new roofs, concrete, bare soil) can be clipped to white in summer, e.g. at site 65.
  This affects only visual interpretation: the raw mosaics are not saturated, and the model will
  use the raw 8-band reflectance. The raw mosaic can be inspected in QGIS when needed.
- **Defective mosaics.** Several November mosaics (2023-11, 2024-11) are blurred, hazy or
  colour-shifted at many sites; one of them (site 55, 2024-11) was removed from the kit.
- **QGIS project:** one group per site. Each crop has a fixed time range so that the Temporal
  Controller shows exactly one month per step.

### 6.2 Labeling protocol

- **What a label is:** one polygon per active construction area, per site and month, drawn on
  the RGB crop of that month. The model itself will use all 8 bands.
- **Other construction in the same crop is also digitised.** A site and month can therefore
  have more than one polygon. This avoids teaching the model that visible construction outside
  the main site is background (false negatives).
- **Sampling strategy:** more sites with about 4–8 labeled months each are preferred over
  densely labeling a few sites, which gives more spatial diversity.
- **Preparation phases:** the labeled months can include site preparation (earth movement,
  equipment). The main construction activity is usually in the later months; see Figures 4–6.

![Site 5 timeline](assets/m2-interim/site005_timeline.png)

*Figure 4. Site 5: all labeled months. The 2023–2024 months show site preparation (earth
movement, equipment); from March 2025 (red frame) the main construction phase, with the building
visible, until April 2026.*

![Site 33 timeline](assets/m2-interim/site033_timeline.png)

*Figure 5. Site 33: a large site (≈15 ha) on the edge of an industrial area. Earth movement and
site preparation run from 2020 to late 2021; from March 2022 (red frame) the buildings appear and
are completed by 2023.*

![Site 19 timeline](assets/m2-interim/site019_timeline.png)

*Figure 6. Site 19: a compact site in a built-up area. The 2024 months show demolition and
excavation; from March 2025 (red frame) the new building is visible; its roof later changes
appearance (likely roof-top installations). The polygon follows the active area as it changes shape.*

### 6.3 Label sources and progress

| Source | Sites | Polygons | Notes |
|---|---:|---:|---|
| New labeling (`polygons_Karlsruhe`) | 65 | 518 | 5–16 per site (median 7) |
| Master's thesis dataset (`labels_masterthesis`), pilot region only | 13 | 85 | 135 sites in total, 13 inside the pilot region |
| **Total** | **78** | **603** | |

- **Master's thesis labels.** An earlier labeled set from the author's master's thesis is
  reused, limited to sites inside the pilot region.
  - Two thesis sites coincide with sites of the new inventory (sites 7 and 34). For these,
    **the new labels take precedence** and the thesis polygons are not used.
  - The thesis labels may partly duplicate or overlap new ones. Where an area was labeled
    again, this was deliberate: the new process has more months available per site.
  - 17 of the 85 thesis polygons fall in months that are not in the archive (mostly December to
    February). They cannot be paired with imagery and will be left out of training.
- **Label revision.** A mismatch between some crops and the dates assigned to them in the
  QGIS time slider had damaged a number of labels. All sites were therefore revised one by
  one (2026-11-30 to 2026-12-07), with extra months added where the end of the activity was not
  visible.
- **Final label QC (2026-12-07, re-run 2026-12-08 after edits to sites 5 and 36), all checks passed:** every polygon is a valid `Polygon` in
  EPSG:25832, dated to the first of a month within 2020-08 – 2026-09, lies on a month that has a
  crop and inside its own site's crop; no same-month duplicates (overlap > 50 %), no polygons
  below 200 m², and no labels on discarded sites. By crop phase, 451 polygons are on `during`
  crops, 34 on `pre` and 33 on `post` crops.
- **The official labels** are kept in the project repository (`data/geopackages/labels.gpkg`),
  with both the new and the thesis layers.

## 7. Decisions so far

| Date       | Decision                                                                        | Reason                                            |
| ---------- | ------------------------------------------------------------------------------- | ------------------------------------------------- |
| 2026-09-22 | Download all of BW, not only the pilot region                                   | Same product and extent as the AP1 download       |
| 2026-09-29 | Exclude December–February                                                       | Snow, low sun, dormant vegetation                 |
| 2026-09-30 | Add 2021 as a full-season year                                                  | Pre-construction ("before") baseline              |
| 2026-10-10 | Treat band 9 as an alpha / validity mask                                        | Confirmed from the data (values 0 / 65532)        |
| 2026-10-11 | Label on per-site RGB crops with a per-site stretch                             | Portable; colour changes between months are real  |
| 2026-10-25 | Discard sites 20 and 42                                                         | False positives (roof brightness, parked cars)    |
| 2026-11-10 | All months of a site go to the same split                                       | Avoids leakage between train and test             |
| 2026-11-11 | Site dates are derived from the labels                                          | Labels are more precise than the visual estimates |
| 2026-11-11 | Include thesis labels in the pilot region only; new labels win where both exist | Same AOI as AP1; avoids conflicting labels        |
| 2026-12-02 | Discard sites 29, 31 and 32                                                     | Roof changes only (solar panels, brightness)      |
| 2026-12-07 | Label dates are first / last month of **visible activity**, not start / end    | Monthly composites cannot date the works exactly  |
| 2026-12-07 | One hand-picked post-construction image per site, as a rule the year after   | Automatic choice did not match the manual picks   |
| 2026-12-08 | Exclude 2023-11 from training and validation (kept on disk)                     | Mosaic QC outlier (unmasked haze); no labels on it |
| 2026-12-08 | Keep 2020-08 for the pilot-region model; mask zero-valued pixels                | Clipping is local (1.4 % of pilot pixels, none at the labeled sites) |
| 2026-12-08 | Post image only from April–September (no October/November)                      | Low sun, shadows and defective autumn mosaics add noise; model scope is Apr–Sep imagery |

## 8. Open questions and risks

1. **Temporal resolution.** Monthly composites allow dating only to the month, and blend
   several acquisitions. Higher temporal resolution is no longer obtainable from Planet.
2. **Suspicious months (2020-08, 2023-11). Resolved (§4):** 2023-11 is excluded; 2020-08 is
   kept for the pilot region, with zero-valued pixels masked. Other defective months may still appear at single sites (e.g. 2024-11); these are
   handled by the per-site notes and the April–September rule for post images.
3. **Sample size.** 78 sites is small for a deep model. The warm start from the AP1 encoder and
   the multiple months per site partly compensate. Data augmentation and the use of
   pre-/post-construction months as negatives will matter.
4. **Negatives.** Pre- and post-construction months and the area around each site give natural
   negatives. Their share still needs to be set.
5. **Label consistency between sources.** The thesis and new labels were made with possibly different criteria. This should be checked on a few sites before training.
6. **"Finished" vs. "active".** When a construction becomes a finished building, the label stops.
   That boundary is somewhat subjective; a per-site, per-month status (none / active / finished
   / unclear) was considered to make it explicit.
7. **Seasonal scope.** Post-construction images are only from April–September, so the model
   sees finished sites only in good light. It is expected to work best on April–September
   imagery and may give false positives in October/November (low sun, long shadows, defective
   mosaics). Metrics will be reported per month to quantify this.
8. **Image artefacts and no-data** (2020-07 coverage, mosaic artefacts) must be masked at
   training time using the alpha band.

## 9. Next steps

1. **Finish the site attributes:** the intervals that bracket the real start and end (first /
   last active month and post images are done).
2. **Check label consistency** between the thesis and new labels on a few sites.
3. **Build the dataset:**
   - rasterize the polygons per site and month on the mosaic grid;
   - cut 8-band tiles with masks;
   - apply the alpha mask;
   - leave out the excluded month 2023-11 and mask zero-valued pixels (relevant for 2020-08);
   - make splits by site;
   - compute normalization statistics.
4. **First model:** single-image segmentation (construction / no construction), warm-started
   from the AP1 U-Net encoder, with evaluation per site and per month.
5. **Afterwards:** a two-date (Siamese) model, and comparison with the land-cover approach.

## Annex A — Site inventory

| Item | Value |
|---|---|
| Sites identified | 70 |
| Discarded | 5 (sites 20, 29, 31, 32, 42) |
| Active | 65 |
| Labeled (new labeling) | 65 (518 polygons) |
| Labeled (thesis, pilot region) | 13 (85 polygons) |
| Crops for labeling | 2,157 |
| Crops per active site | 16–55 (median 33) |
