# AP2_PLAN review — findings checked against code and data

**Date:** 2026-12-08 (findings F1–F4) · **Updated:** 2026-12-11 (status of each finding, F5) · 2026-12-13 (F5 applied)
**Scope:** `docs/AP2_PLAN.md`, as first written in the planning chat on 2026-12-08, checked
against the actual code, checkpoints and data on the workstation. Read `CONTEXT.md` and
`AP2_PLAN.md` first.

## Status of the findings (2026-12-11)

| # | Finding | Status |
|---|---|---|
| F1 | Thesis model is 8-band, no NDVI/NDWI | **Applied** in AP2_PLAN D2 (8 bands for all models; NDVI/NDWI → extras) |
| F2 | D4a leakage (thesis sites in thesis train/val; overlap with new sites 7, 21, 34, 51) | **Applied** in AP2_PLAN D6 (test only from 61 eligible new sites; thesis sites train/val only) |
| F3 | Reference month for the "before" image | **Applied** in AP2_PLAN D1 (latest Apr–Sep month ≥ 2 months before start). **Corrected 2026-12-13:** `2020_07` has no data in the pilot region, so the 12 "fallback" sites have no clean reference (see correction below and AP2_PLAN D1, B1) |
| F4 | `first_active_month` = first labeled polygon; `index.csv` `phase` unreliable | **Applied** in AP2_PLAN D0 |
| F5 | Unlabeled months inside the active span (new 2026-12-11, see below) | **Applied** to the plan on 2026-12-13 (D0, D1, D6, D7) |
| — | D4a checkpoint/threshold | **Confirmed:** `cs_ft_v1_frozen_bcedice_unetv5`, threshold 0.5 |
| — | D8 date pair | **Confirmed:** `2024_06` → `2025_06` (justification in AP2_PLAN D8) |

---

**Bottom line of the 2026-12-08 review:**
- Most of the plan was consistent with the project.
- There were **two real conflicts**: the input channels in D2 and data leakage in the D4a
  comparison.
- There were **two gaps**: the reference month in D1, and the meaning of a field (the latter was
  resolved).

## Summary (as of 2026-12-08)

| # | Plan item | Finding | Proposed resolution |
|---|---|---|---|
| F1 | D2 (10 channels, "same as the thesis model") | Thesis model uses **8 bands only**, no NDVI/NDWI | 8 channels for every model |
| F2 | D4a (thesis model on the AP2 test set) | Thesis model was **trained/validated on 11 of the 13 pilot thesis sites**, and on 2 thesis sites that overlap 4 new sites | Test drawn only from new sites, excluding the 4 overlapping ones |
| F3 | D1 (reference = earliest valid pre-activity month, Apr–Sep) | Every new site has ≥ 1 candidate, but 9 sites have only `2020_07`; the 13 thesis sites have no start month field | Explicit rule + derive thesis start from labels |
| F4 | D1 input field `first_active_month` | Field = first labeled polygon month (65/65). `index.csv` `phase` column disagrees on 26 sites | Labels are the ground truth |

---

## F1 — Input channels (D2): the thesis model is 8-band, not 8 + NDVI + NDWI

**Origin of the error.** In the planning chat the author said that NDVI and NDWI were used in the
thesis. They were considered but **not implemented** in the thesis code (the code is what was
actually done).

**Facts (verified in the thesis repository `construction-detection`):**
- **Architecture:** a 4-level U-Net (`model.py`, `in_channels=8`, base width 64), the same class
  shape as AP1.
- **Checkpoints:** all three thesis checkpoints have a first-layer weight of shape `(64, 8, 3, 3)`:
  - `building_pretrain/unet_8b_v5` (pretraining on building segmentation);
  - `construction_ft/cs_ft_v1_frozen_bcedice_unetv5`;
  - `construction_ft/cs_ft_v2_thr05_bcetversky_unfreeze_unetv5_a085`.
- **No indices:** the thesis code (`src/`) never mentions NDVI or NDWI.
- **Imagery:** the same Planet product as AP1/AP2 (`ps_monthly_sen2_normalized_analytic_8b_sr`).
- **Normalization (differs from AP1):**
  - per band, clip to global p2/p98 percentiles computed on the thesis train split, then min-max
    to [0, 1];
  - stats are stored in `p2_p98_train.json` (e.g. band 0: 152–1319, band 7: 804–4434);
  - AP1 uses a per-band z-score instead.
- **Training sampling:** 256×256 crops sampled on the fly, centred near positive pixels with
  ±20 px jitter, from site-centred "macro" patches. AP1 uses 512×512 tiles.
- **Thresholds:** the thesis notebook uses 0.5 and 0.7 in different places (final: 0.5, confirmed
  2026-12-11).

**Options considered:**
- **(a) 8 channels for every model (chosen).**
- **(b) 10 channels for the AP2 models only (rejected):** it mixes "input features" with
  "architecture" in D4a.
- **(c) NDVI/NDWI as an optional extra experiment.**

---

## F2 — Leakage in D4a: the thesis model has already seen part of the AP2 sites

Thesis split: random by site (`site_splits.csv`), 93 train / 27 val / 19 test.

**The 13 pilot-region thesis sites used in AP2** (85 polygons):

| Thesis `order` | Thesis split | Polygons | Labeled months |
|---|---|---|---|
| 53 | train | 2 | 2024_09 … "2024_21" (typo in thesis labels) |
| 61 | train | 25 | 2023_02 – 2025_09 |
| 67 | train | 3 | 2022_09 – 2025_04 |
| 245 | train | 7 | 2021_05 – 2022_05 |
| 257 | train | 1 | 2023_01 |
| 259 | train | 4 | 2021_09 – 2022_03 |
| 264 | train | 3 | 2022_05 – 2023_05 |
| 242 | val | 3 | 2021_08 – 2023_10 |
| 246 | val | 13 | 2021_07 – 2023_10 |
| 247 | val | 5 | 2022_02 – 2023_07 |
| 254 | val | 4 | 2020_08 – 2022_01 |
| 238 | test | 7 | 2020_08 – 2021_07 |
| 260 | test | 8 | 2020_08 – 2023_04 |

**Overlap with new sites:**
- Thesis sites 52 and 265 were both in the **thesis train split**.
- They are excluded from AP2 because the new labels take precedence there.
- They overlap **new sites 7, 21, 34 and 51**.

**Implication:**
- Any of these sites in the AP2 test set would inflate D4a.
- D4b and the Siamese models are not affected.

**Remaining confounder:** D4a compares models trained on different label sets, possibly made with
different criteria. Report it as "the thesis model as delivered".

---

## F3 — Reference month for the "before" image (D1)

> **Correction (2026-12-13).** The statements below that treat `2020_07` as a usable reference
> are wrong. `2020_07` is 100 % no-data (alpha = 0) at all 12 sites (new 7, 9, 10, 33, 34, 38,
> 52, 59, 69; thesis 238, 254, 260), as `CONTEXT.md` already said. All 12 have their first
> labeled month in `2020_08`, the first month with imagery, so **they have no pre-construction
> image at all**. They count as "no candidate", not "single candidate". Handling: AP2_PLAN D1
> (excluded from val/test, kept in training).

**New sites (65):**
- **Usable archive:** 54 months (55 minus the excluded 2023_11).
- **Candidates:** every site has ≥ 1 Apr–Sep month before its first labeled month (median 8,
  max 32).
- **Single candidate (`2020_07`):** 9 sites (7, 9, 10, 33, 34, 38, 52, 59, 69).
- **No crop in the labeling kit for the candidate months:** 12 sites (5, 11, 12, 14, 15, 18, 21,
  25, 27, 30, 46, 48). Not blocking, because the builder reads the VRT mosaics.
- **With the adopted rule:** the latest Apr–Sep month ≥ 2 months before the start.
  - The reference is 1–9 months before the start (median 6).
  - Fallbacks are exactly the 9 sites above.

**Thesis sites:**
- There is no `first_active_month` field; the start is derived from the earliest `label_date`.
- Sites 238, 254 and 260 start at 2020_08, so 2020_07 is a fallback reference.
- 17 of 85 polygons are in Dec–Feb (no image).
- Order 53 has the malformed date "2024_21".
- **Order 257 has no usable polygon** (its only label is in January). Effectively there are
  **12 thesis sites / 68 usable polygons**.

---

## F4 — Meaning of `first_active_month` (resolved)

- `first_active_month` equals the first labeled polygon month for all 65 new sites.
- The `phase` column of `index.csv` was assigned when the kit was generated, **before** labeling,
  and disagrees with the labels on 26 of 65 sites.
- **Rule:** the polygons in `labels.gpkg` are the ground truth.

---

## F5 — Unlabeled months inside the active span (2026-12-11, applied 2026-12-13)

**Facts:**
- **Not every month was labeled, by design.** Labels were drawn on a subset of months per site,
  enough to cover the evolution of the site.
- **The author confirms that construction is present in the unlabeled months between start and
  end.**
- **New sites:** 498 of 1,039 archive months between `first_active_month` and
  `last_active_month` have a polygon. Only 2 of 65 sites are fully labeled across their span.
- **Thesis sites:** 59 of 157 archive months inside the labeled span have a polygon.

**Implication:** a month without a polygon inside the active span is **unknown**, not negative.
Using it as "no construction" would create false negatives. AP2_PLAN D0's statement "no polygon
before the first labeled month means no construction" is correct only **before** the start (and,
for new sites, after the end). It must not be extended to the gaps.

**Month classes per site (proposal):**

| Months | New sites | Thesis sites |
|---|---|---|
| Labeled | positive (polygon mask) | positive (polygon mask) |
| Inside span, unlabeled | **unknown → not used** | **unknown → not used** |
| Before start | negative for the site (no construction; revised) | unknown (not revised) → not used |
| After end | negative for construction (finished) | unknown → not used |

**General negatives (author):** negatives are needed in general. They can come from any month,
at locations away from the identified construction sites.
