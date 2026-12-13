# AP2_PLAN — final check before Day 0 (2026-12-13)

Scope: the amended `docs/AP2_PLAN.md` after the verification section of `AP2_PLAN_critique_F5.md` (same folder).
Written in the planning chat without code access; facts to be confirmed on Day 0.

**Verdict:** the plan is ready for Day 0. The verification corrected two of the critique's points
for the better (B1: keep the 12 sites in training; B2: `beginn` rejected). Remaining items: one
**budget** issue (C1), two **substantive** gaps (C2, C3), and small consistency fixes (C4–C6).

---

## C1 — Budget: the plan no longer fits in 7–8 days
The plan grew (joint rasters, guard bands, reviewed-area masks, mixed references, ~110 negative
points with contact-sheet review, hard negatives, margin sliding window, masked batch Dice,
three-level table, micro/macro, object level, false-alarm area, outer-ring FP review). Realistic:

| Block | Plan | Realistic |
|---|---|---|
| Day 0 (backup, refs, split, negatives sampling + **author review of ~110 contact sheets**) | 1 | 1.5–2 |
| Step 1 builder | 1 | 2–3 |
| Steps 2–4 | 3 | 3 |
| Step 5 statewide | 2 | 2 |
| Step 6 report | 2 | 2 |
| **Total** | **7–8** | **~10–12** |

Proposal: set the budget to **10–12 working days** now (the author can extend), and keep the
existing rule "if step 1 overruns, cut the hyperparameter sweep first". If days must be saved:
run only FC-Siam-diff (drop conc), and limit the outer-ring FP review to a fixed sample.

## C2 — Negative months in val/test must have been looked at
- "Reviewed area" (B2) is spatial only. But the kit has ~2,157 crops for 65 sites (~33 of ~54
  months per site): many **negative months** (before start / after end) have **no kit crop**, so
  nobody looked at them, neither the site nor its neighbours.
- In training this is tolerable. In **val/test**, a negative month counts against precision.
- Proposal: in val/test, use as negatives only months with a kit crop, **or** generate crops with
  `crop_extra.py` for the test sites' negative months and check them by eye (~15 sites, fast).
  Reviewed area = space × month.

## C3 — D8 recall: replace `beginn` with labeled sites outside the pilot region
- With `beginn` being the ALKIS object-version date (6,000–11,000 per year), it is not a usable
  recall reference, not even a weak one.
- Better reference already on disk: the **~122 thesis sites outside the pilot region** (never
  used in AP2 training). Those whose labeled span covers `2025_06` (and, after a visual check,
  Maryse's sites) give an **out-of-region recall** for the Siamese model.
  - Day-0 count: how many thesis sites outside the pilot are active around 2025_06? If very few,
    widen to sites active at any June that can form a June→June pair, run inference on those
    windows only, and report it as "recall on known sites outside the pilot".
  - Caveat: the thesis model was trained on many of them, so this recall is valid for the AP2
    models only, not for D4a.
- Precision: from the stratified sample of detections (as planned). A random sample of
  non-detections cannot estimate recall for a rare class; keep it only to report a rough
  miss rate.

## C4 — Mixed references: restrict to Apr–Sep
D8 justifies June/June with "matches the training references, which are always Apr–Sep". The
mixed references (B3) are "any earlier month". Restrict them to **Apr–Sep months** so both
statements stay true and Oct/Nov/Mar seasonal change does not enter the references.

## C5 — Site counts
- 65 new + 14 thesis = 79 in the grouping, but thesis 52 and 265 are superseded by new labels and
  257 has no usable polygon → **12 thesis sites, 77 sites in total**. The "14" most likely
  includes 52 and 265. Re-check on Day 0, then fix: D6 ("The 13 thesis sites" → 12), the group
  counts, and `CONTEXT.md` (78 → 77).
- Fairness note: the 12 no-reference sites enter the single-image model through all their months
  but the Siamese models only through mixed-reference pairs. Small difference in training data;
  mention it in the report.

## C6 — CONTEXT.md is out of date in a few places
- Kit crops are **319 px (≈ 1.5 km)**, not 1 × 1 km (§2, §4.3, glossary).
- Open question 8 (masking zero-valued pixels) is decided (D2).
- 2020-07 already correctly described; review F3 now carries the correction.
- Candidate selection used `beginn` 2020–2025: keep the history, but add that `beginn` is the
  ALKIS object-version date.

---

## Verification against the data and decisions (2026-12-13, Claude Code)

| Item | Data | Decision |
|---|---|---|
| **C1** | (estimate) | Adopted: budget 10–12 days, with an order of cuts. |
| **C2** | Confirmed: only 858/2,288 negative months of the new sites have a kit crop. Pilot of 18 months (sites 24, 27, 30) took 1–2 min per 6 months. It found a large unlabeled site in site 24's window, partly **inside** its kit crop, so kit crops do not guarantee that no other construction is present. | The author chose to review rather than reuse. **Per-series review of the whole 512 window for every val/test site** (all months); afterwards the whole window counts as reviewed. The found site was added as site 71 (labeled, training-only). |
| **C3** | 117 thesis sites outside the pilot; **32 active during 2025_06** (13 labeled exactly then); 87 with some June active after a clean June. | Adopted. These 32 are reserved (never in AP2 training). `beginn` dropped as a recall reference. |
| **C4** | — | Adopted: mixed references Apr–Sep only. |
| **C5** | Confirmed: 14 = 12 + thesis 52/265. Without them, 77 sites form 39 groups (largest 10); 40 test-eligible sites in 28 groups. Plus site 71 → 78. | Counts fixed in the plan and CONTEXT; fairness note added. |
| **C6** | **Partly wrong.** Kit crops are **1 × 1 km on the ground** (`GROUND_SIZE_M = 1000` in `crop_sites.py`). They are ~320 px because EPSG:3857 pixels are 4.777 m in projection units but ≈ 3.14 m on the ground at 49° N. The "319 px ≈ 1.5 km" in the critique verification was a unit error (by Claude Code). | CONTEXT keeps "1 × 1 km"; Q8 marked decided; `beginn` note added. The plan now states every distance in pixels plus its ground equivalent (512 px ≈ 1.6 km). |

Also decided on 2026-12-13 (author): the guard band applies only to the consecutive calendar
month, and manual class overrides live in `data/geopackages/month_overrides.csv`.
