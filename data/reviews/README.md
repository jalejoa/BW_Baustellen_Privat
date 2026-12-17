# Review decisions (AP2 Day 0)

The author's decisions from the visual reviews. These files are the **record of why** a reference
month, a negative point or a month was kept or dropped. The review sheets themselves (PNG/JPG,
~450 MB) stay outside the repository in `/data/site_crops/_review_day0/`.

| File | Review | Filled by | Read by |
|---|---|---|---|
| `review_refs.csv` | Reference month per site (D1): `ref_ok` = ok / duda / no, note | author | `ap2_review_sheets.py strip` (sites marked duda/no). The decisions that count are copied into `data/geopackages/ap2_reference_review.csv`, read by `ap2_day0.py` |
| `review_series.csv` | All months of every val/test window (D0, C2), stop 3 | author | by hand: findings went to `month_overrides.csv`, `labels.gpkg`, `sites.gpkg` (logbook 2026-W51, 2026-12-16) |
| `review_negatives.csv` | Negative points (D0, A5): `decision` = ok / discard, note | author | `ap2_negatives.py apply-review` |
| `negatives_months_removed.json` | Months removed per negative point (`{"<neg_id>": [months], "discard": [ids]}`) | Claude, from the author's notes | `ap2_negatives.py apply-review` |
| `review_hard_candidates.csv` | ATKIS hard-negative candidates: choose, decision, months_removed | author | copy of `data/geopackages/hard_negatives/review_candidates.csv`; the chosen 24 are neg_id 111–134 |

Rules:
- Edit these files, not the copies in `/data/site_crops/_review_day0/` (those are the state of
  2026-12-17 and are no longer read).
- `apply-review` always recomputes from `months_all`, so `negatives_months_removed.json` must
  hold **all** removals, not only new ones.
