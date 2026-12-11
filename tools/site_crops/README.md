# Labeling-kit scripts (copy)

Copy of the scripts in `/data/site_crops/_scripts/`. They build and maintain the AP2 labeling
kit (8-bit RGB crops per site and month, `index.csv`, QGIS project `site_crops.qgz` with the
Temporal Controller). The working copies live next to the kit; this copy is kept for backup and
reproducibility. One-off patch scripts (`patch_qgz*.py`) are not included.

- `crop_sites.py`: initial crop generation for all sites.
- `crop_extra.py`: extra months for one site (`crop_extra.py SITE REF_MONTH PHASE YYYY_MM ...`).
- `add_crop.py`: add one month to a site reusing the site's original stretch (older helper;
  `crop_extra.py` replaced it).
- `make_qgz.py`, `add_layers_qgz.py`: build the QGIS project and add layers (QGIS must be
  closed; run with the system `/usr/bin/python3` of QGIS).
- `stretch_layers.py`: per-layer 2–98 % stretch for sites that need it (run after
  `add_layers_qgz.py`).
- `fix_temporal.py`: one-off patch of the layers' temporal ranges in the `.qgz` (whole month per
  layer; project range 2020-07..2026-09).
