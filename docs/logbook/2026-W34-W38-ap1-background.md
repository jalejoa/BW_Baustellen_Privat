# AP1 background — 2026-08-19 to 2026-09-15 (reconstructed)

Summary of AP1 (Fase 1, road detection), reconstructed from the milestone docs and Claude's
project memory. No session transcripts survive for this period, so this is organized by
milestone, not by session. Details live in the linked docs.

## Timeline

| Date | Milestone / event | Doc |
|---|---|---|
| 2026-08-19 | Repo initialized; M1.0 audit of the thesis pipeline (what to reuse) | [[m1.0-thesis-pipeline-audit]] |
| 2026-08-24 – 08-31 | M1.1 ATKIS schema exploration, taxonomy, questions to Michael | [[m1.1-schema-exploration-notes]], [[m1.1-questions-for-michael]], [[m1.1-taxonomy-proposal]] |
| 2026-08-25 | M1.3 Planet access: product `ps_monthly_sen2_normalized_analytic_8b_sr`, test quad, CRS EPSG:3857 vs ATKIS 25832 | [[m1.3-planetscope-access]] |
| 2026-08-26 | Full 2026_07 download over all of BW (270 quads, 45 GB); VRT built (Stage 1) | [[m1.3-planetscope-access]] |
| 2026-08-31 | `roads_ground_truth` built; manual QGIS cleanup of roundabout/ramp interiors (script no longer reproducible — do not re-run `build_ground_truth.py`) | [[m1.1-schema-exploration-notes]] |
| 2026-08-31+ | M1.4a pilot road lines; M1.5 rasterization + tiling + spatial splits (pilot = Region Karlsruhe) | [[plan_baulanderschliessung]] |
| 2026-09-01 | Michael confirms the model is **binary** (road / not road), rail excluded; mask collapsed to binary, 72 negative tiles added (581 tiles) | [[m1.6-class-imbalance-question]] |
| 2026-09-01 – 09-02 | M1.6 U-Net training + ablation; final model `unet_pilot_v1_plateau` (test IoU 0.444, F1 0.600) | [[m1.6-hyperparameter-ablation-plan]] |
| 2026-09-02 | M1.4b statewide road-lines shapefile (1,019,560 features); M1.7 closing report drafted | [[m1.7-fase1-closing-report]] |
| 2026-09-09 | `data/AP1/` delivery package (shapefile, pilot rasterization, trained model, German README) | — |
| 2026-09-11 | Next step flagged: semi-automatic detection of construction sites (AP2) | — |
| 2026-09-15 | AP1 sent to Michael and **accepted**. Phase 1 closed | [[m1.7-fase1-closing-report]] |

## Carried forward into AP2

- Planet quads are 9 bands: 8 spectral + band 9 alpha (see [[2026-W43]] for the corrected
  reading of band 9).
- `acquire_quads.py` defaults `--start-date` to 24 months back; older months must pass it
  explicitly.
