# Critique of the F5 extension of AP2_PLAN (2026-12-13)

Scope: only the parts of `AP2_PLAN.md` marked "added 2026-12-13" (D0 month classes, joint label
raster, general negatives; D1 crop window; D6 proximity groups; D7 metrics; execution table).
Written in the planning chat without code access: every **fact** below must be checked against
the data before acting on it. Findings are ordered by severity.

**Bottom line:** the ignore class and the joint raster are the right design. There are **three
blockers** to resolve before day 0/1 (B1–B3) and seven smaller amendments (A1–A7). None of them
reopens D2–D5.

---

## Blockers

### B1 — 2020_07 coverage contradicts CONTEXT.md
- `CONTEXT.md` §3: "2020-07 covers only the eastern 47 % of BW **and not the pilot region**."
- `AP2_PLAN.md` D1 and review F3: 2020_07 is the fallback reference for 12 sites (new 7, 9, 10,
  33, 34, 38, 52, 59, 69; thesis 238, 254, 260) and "is clean in the pilot region (0 % zero
  pixels)".
- One of the two statements is wrong. **Check the 2020_07 alpha band (band 9) at those 12 sites.**
- If 2020_07 has no data there: those 12 sites have **no clean reference**. Proposal: exclude
  them from Siamese pairs **and** from the single-image training (D4b) so both models train on the
  same sites; drop the "2 fallback sites in test" rule of D6; keep them for the statewide context
  only. Update CONTEXT.md or the plan, whichever is wrong.

### B2 — Most of the 512 window was never reviewed for other construction
- Labels were drawn on **1 × 1 km** crops (≈ 209 px). The 512 px macro window is ≈ 2.45 km wide:
  about **83 % of its area was never looked at** for unlabeled construction (the rule "any other
  construction visible in a crop is also digitized" only covered the 1 km crop). Neighbour
  labeling covers only *known* sites.
- Effect: real but unknown construction in the outer ring becomes **negative** in training and a
  **false positive** in val/test metrics. This biases precision down unevenly across models.
- Proposal:
  - **Val/test metrics:** compute pixel metrics only inside the **reviewed area** (union of the
    1 km crop footprints of the sites in the window) — the rest is ignore. Then review by eye the
    false-positive blobs in the outer ring of the test windows and report them qualitatively
    ("n FP blobs, of which m were real unlabeled construction").
  - **Training:** keep the outer ring as negative (noise is tolerable there), but set to
    **ignore** a buffer (~30 m) around every building of `gebaeude_kr` with `beginn` 2019–2026
    that is not part of a known site. This is the same source used to find candidates, so it
    catches most unlabeled construction automatically.
  - Check: how many such buildings fall in the outer rings (if almost none, the problem is small).

### B3 — D8 statewide inference is out of distribution for the Siamese model
- In training (D1), the reference is **always clean** (before construction). In D8 the reference
  is `2024_06` everywhere: every site active in June 2024 enters with **construction already in
  the reference**. The model never saw that case.
- Also, with "after the end = negative", the target is **active construction at t**, not "new
  since the reference". That must be stated for D8: a TP in the statewide confusion matrix is
  "active construction in 2025_06", otherwise the visual verification has no clear criterion.
- Proposal (hours, sampler change in step 1):
  - Define the target everywhere as **"construction active at t"** (it already is, by D0).
  - In **training only**, a fixed share of pairs (e.g. 30 %) uses as reference **any earlier
    month of the site** (pre-activity or in-span), target unchanged (class at t). This is §4
    item 1 promoted, because D8 needs it. Val/test keep the clean reference (D1 unchanged).
  - Report as limitation: the test set measures only clean-reference pairs; D8 is where the
    "reference with construction" case is measured.

---

## Amendments

### A1 — Guard bands at start and end (consistency with D1 and CONTEXT open question 5)
- D1 adds a 2-month buffer before the reference "to guard against unlabeled early site
  preparation", but D0 makes the months right before the start **negative**. Same at the end:
  "finished vs. active is subjective" (CONTEXT §6.5), yet `last + 1` is negative.
- Proposal: the month **immediately before** the first labeled month and the month **immediately
  after** the last labeled month are **ignore** for new sites. Cheap and removes the most
  contradictory targets.
- Thesis sites: their reference month is visually checked (D1), so it is a **verified negative**
  even though thesis before-start months are otherwise ignore. Use it as negative for both the
  single-image and the Siamese model.

### A2 — Ignore class: keep it, do not interpolate (answer to question 1)
- Correct trade-off. Labeled months are ~50 %, but consecutive months are highly correlated, so
  interpolation would add little information and real label noise (footprints move, parts
  finish).
- Never interpolate for val/test.
- Optional extra for §4: in training, pixels that are positive in **both** bracketing labeled
  months can be positive in the unlabeled months between them (intersection only; rest ignore).
- Sampler: draw (site, month) mostly from **labeled** months; unlabeled in-span months only add
  background negatives and should not take a large share of batches.

### A3 — Joint raster precedence (answer to question 2)
- positive > ignore > negative has no case where an ignore footprint swallows a positive. The real
  failure modes are B2 (unknown construction treated as negative) and A4 (label leakage across
  splits through neighbour labels).
- Check in step 1: a site whose own footprint (union of all its polygons) is much larger than its
  polygon at t produces a large ignore area in unlabeled months; fine, but count ignore share per
  crop and skip training crops that are > ~50 % ignore.

### A4 — Proximity groups: compute first, then decide (answer to question 4)
- Overlapping 512 windows means centroid distance < ~2.45 km; with 44/78 sites having a neighbour
  < 1.2 km, a **giant connected component** is likely.
- Day-0 check: size distribution of the components. If the largest component exceeds ~20 % of
  sites, or a stratified ~15-site test is not possible:
  - **Fallback:** split **by site**, and remove label leakage by masking instead of grouping:
    in train/val targets, set the footprint (+ ~100 m buffer) of every **test** site to ignore;
    in test metrics, set the footprint of every **train/val** site to ignore. The shared image
    pixels remain (weak, unsupervised exposure, same kind as the AP1-encoder caveat in D5);
    report it.
- **General negatives** must not inflate the groups (see A5).

### A5 — General negatives (answer to question 5)
- **Count is not the issue**: every positive window already has a large negative background, and
  sites contribute negative months. What the negatives add is **diversity**, so the important
  part is **hard negatives**, which random points rarely hit.
- **Buffer:** 300 m is smaller than the window half-width (~1.22 km), so most negative windows
  will overlap site windows and join proximity groups. Use a buffer such that windows never
  overlap: distance to any site > ~2.2 km (512 site window + 384 negative window), and a
  **384 px macro** for negatives (random 256 micro-crop inside). If the dense-urban stratum
  becomes too small, allow overlap only there.
- **Add hard negatives (verified by eye, same contact-sheet review):**
  - the 5 **discarded sites 20, 29, 31, 32, 42** (roof brightness, solar panels, parked cars) —
    exactly the known false positives;
  - ~15 targeted points from ATKIS land use: quarries / gravel pits, solar parks, large parking
    and logistics yards, and harvested/ploughed fields in Jul–Sep (strong change without
    construction, critical for the Siamese model).
- **How they enter:**
  - Single-image (D4b): each (point, month) with an all-negative target.
  - Siamese: pairs (earlier month, later month) among the point's 6 months, all-negative target
    (up to 15 pairs per point, sampled per epoch).
  - **Same sampling ratio for D4b and Siamese** (e.g. ~1/3 of samples from negative points and
    negative months), otherwise D4b vs. Siamese is not only an architecture comparison.
  - In test: report negative points separately as **false-alarm area per km²** — the most useful
    number for the production recommendation.

### A6 — Crop window and comparison with the thesis (answer to question 3; revised after author feedback)
- **Author's position (adopted):** AP2 deliberately improves the process (window, sampling,
  negatives, ignore class). The thesis set-up is **not reproduced** (no site-centred evaluation).
- **The comparison table has three levels, all side by side:**

  | Row | Model | Evaluated on | What it shows |
  |---|---|---|---|
  | 1 | Thesis model | Thesis test set, thesis protocol (numbers **as published**) | Starting point, as reported |
  | 2 | Thesis model as delivered (D4a) | **AP2 test set, AP2 protocol** | The same model under the new, stricter evaluation |
  | 3+ | Single-image retrained (D4b), Siamese AP1, Siamese scratch | AP2 test set, AP2 protocol | What the new process and architecture achieve |

  - **Row 2 vs. rows 3+** is the direct, like-for-like comparison required by the brief
    ("identischer Test-Datensatz"): same images, windows, masks and months. Any difference here
    is attributable to the models.
  - **Row 1 vs. row 2** shows how much of the thesis's published performance depended on its
    evaluation set-up (site-centred crops, different test sites). Same model, only the
    evaluation changes.
  - **Row 1 vs. rows 3+** is the headline "thesis → AP2" comparison. It belongs in the table, but
    its difference mixes two effects (evaluation change and model improvement); rows 1 → 2 → 3+
    separate them. The report explains this in one short paragraph under the table.
- **Fairness:** all AP2-protocol rows run the same sliding window, which is also how production
  (D8) runs. That the thesis model was trained with a centre bias is a property of that model;
  exposing it under the new evaluation is part of the result.
- Sliding window: read the window with a **margin (e.g. 64 px)** and evaluate only the inner 512,
  so border pixels have full context.
- Aggregation: **micro** (sum TP/FP/FN over all test site-months) as primary; per-site macro as
  secondary (large sites dominate micro). State the test composition (positive months / negative
  months / negative points).

### A7 — Loss with ignore pixels (question 6, conflict check with D3)
- D3 reuses BCE + Dice. Both must be **masked** (ignore and no-data excluded from prediction and
  target). Compute Dice **over the whole batch**, not per sample: all-negative crops (general
  negatives, negative months) make per-sample Dice unstable. pos_weight computed on non-ignore
  pixels only.
- No conflict with D2 (8 bands), D4 (same windows/masks for all), D5 (unchanged). D8: see B3.

---

## Proposed order of work

| When | Item |
|---|---|
| Before day 0 | B1 check (2020_07 at 12 sites); A4 component sizes; count of `beginn` 2019–2026 buildings in outer rings (B2) |
| Day 0 | Split (with A4 fallback if needed); negatives with new buffer + hard negatives (A5) |
| Day 1 (builder) | Guard bands (A1), reviewed-area mask for val/test and building-layer ignore for training (B2), mixed-reference sampler (B3), masked batch Dice (A7), sliding window with margin (A6) |
| Step 4 / report | Three-level comparison table (A6), micro + macro metrics, false-alarm area, outer-ring FP review (B2) |

---

## Verification against the data (2026-12-13, Claude Code)

The critique was written without code access, so its facts were checked against the data before
the plan was amended. All checks were read-only.

| Item | Claim in the critique | Data | Consequence |
|---|---|---|---|
| **B1** | 2020_07 contradicts CONTEXT.md | **Confirmed, and worse.** `2020_07` is 100 % no-data (alpha band = 0) at all 12 sites. All 12 have their first labeled month in `2020_08`, the first month with imagery, so no pre-construction image exists. Review F3 was wrong; CONTEXT.md was right. | Excluded from val/test. **Kept in training** for both model families (Siamese only through mixed-reference pairs, B3). This differs from the critique's proposal, which excluded them from training. The "2 fallback sites in test" rule is dropped. |
| **B2** | Labels drawn on 1 × 1 km crops; ~83 % of the 512 window unreviewed | The kit crops are **319 px (≈ 1.5 km)**. Reviewed share of the 512 window = **39 %**; unreviewed = 61 %. | The problem is real but smaller. Val/test metrics count the reviewed area only, plus a by-eye review of outer-ring FPs (adopted). |
| **B2** | Ignore buffer around `gebaeude_kr` buildings with `beginn` 2019–2026 | **Not viable.** `beginn` is the ALKIS object-version date: ~6,000–11,000 buildings per year for 2017–2026 in the pilot region (63,153 for 2019–2026 outside known sites). A median of 49 per site lie inside the already-reviewed kit crops without being construction. | Rejected. The training outer ring stays negative. The `beginn` caveat was also added to D8. |
| **B3** | Reference contains construction in D8 | Accepted as stated. | Mixed references (~30 %) in training; target = active at t; D8 TP definition. |
| **A1–A3** | Guard bands, no interpolation, ignore-share check | Accepted. | D0. |
| **A4** | Giant connected component likely | **Not the case.** 79 sites form 39 groups; the largest has 11 and contains thesis sites. There are 45 test-eligible sites in 32 groups (largest 5), or 40 in 28 groups without the B1 sites. | Proximity groups kept; the masking fallback is not needed. Pilot-region thesis sites counted: 14 (257 excluded), not 12; to re-check on Day 0. |
| **A5** | Discarded sites 20, 29, 31, 32, 42 as hard negatives; ATKIS land use for targeted points | The 5 discarded sites are confirmed in `sites.gpkg`. **No ATKIS land-use layer is available locally** (`roads_gw.gpkg` has Verkehr, Gebäude, DIM only). | Discarded sites adopted. Targeted points are picked by eye unless a land-use layer is obtained. The new exclusion distance and 384 px negative window are adopted; dense-urban feasibility to be checked on Day 0. |
| **A6** | Three-level comparison table, margin, micro/macro | Accepted. | D4, D1, D7. |
| **A7** | Dice must be batch-wise and masked | **Confirmed:** `src/model.py:134-136` sums per sample, then averages. | D3: change it for AP2. |
