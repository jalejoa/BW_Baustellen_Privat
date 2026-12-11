"""
Stage 3 of the pretraining dataset pipeline (M1.5) -- adapted from
build_pretrain_dataset.py::tile_dataset() in the thesis repo
(construction-detection). M1.0 audit verdict: Reuse as-is (row 3, base
sliding-window pattern), with one real adaptation:

The thesis version binarizes the mask (`m_bin = (m > 0)`) and writes THAT
to the output mask tile. Originally this project needed to preserve
multi-class values instead -- but Michael decided (2026-09-01) the
detection model is binary after all, so the thesis behavior is correct
here too, and this script writes the mask as-is (0=background, 1=road,
see rasterize_mask.py, which already burns only local/arterial/autobahn
as road and excludes rail).

Reads the image from the big VRT (`mosaic.vrt`, covers all of BW) using
absolute windows offset by `pilot_window.json`'s (col_off, row_off) --
keeps image and mask pixel-aligned without re-cropping the VRT itself
(it's virtual, so a windowed read is cheap regardless of the VRT's full
extent).

Negative (no-road) tiles (added 2026-09-01) -- the pos_min filter alone
would keep zero background-only tiles, meaning every tile the model ever
trained on would be GUARANTEED to contain at least one road pixel. That's
a real training bias, not just a missing edge case: the model would never
see a "there is genuinely nothing here" example, which pushes it toward
over-predicting road (inflated false positives) since nothing in training
ever contradicts the prior that road is always present somewhere in the
input. Including true background-only tiles breaks that bias.

Getting a real negative pool required distinguishing two different things
that both show up as "0%-road window": >99% of them are just the
rectangular pilot window's padding OUTSIDE the real (non-rectangular)
`regionkarlsruhe` AOI polygon, not real negative land -- meaningless, not a
genuine "no road" example (checked directly: of 1,214 windows with 0%
road, only 72 actually fall inside the real AOI; the other 1,142 are
padding, already known to be harmless-but-meaningless from the M1.5 QC
notes). So a 0%-road window is only kept as a genuine negative if it's
also >NEG_REGION_OVERLAP_MIN inside the real AOI polygon; naive padding
stays discarded exactly as before.

All 72 qualifying negatives are kept (no further subsampling -- already a
modest ~1:7 ratio against the ~500 positive tiles). **This is a
provisional choice, not a validated ratio** -- "use everything available"
because that happened to be a small, unobjectionable number, not because
1:7 was chosen deliberately as the right negative:positive balance. Revisit
if the trained model's false-positive rate suggests the ratio needs tuning
either direction.
"""
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.windows import Window
from shapely.geometry import box

from config import DATA_DIR, DATA_MOSAICS

WINDOW_JSON = DATA_DIR / "pretraining" / "pilot" / "pilot_window.json"
VRT_PATH = DATA_MOSAICS / "2026_07" / "mosaic.vrt"
GPKG = DATA_DIR / "geopackages" / "roads_gw.gpkg"
OUT_IMAGES_DIR = DATA_DIR / "pretraining" / "pilot" / "tiles" / "images"
OUT_MASKS_DIR = DATA_DIR / "pretraining" / "pilot" / "tiles" / "masks"

TILE_SIZE = 512
STRIDE = 512
POS_MIN = 0.01
NEG_REGION_OVERLAP_MIN = 0.5  # fraction of tile area that must fall inside the real AOI
BANDS = list(range(1, 9))  # skip band 9 (UDM, constant -- see M1.3 notes)

CLASS_NAME = {0: "background", 1: "road"}


def _iter_windows(width: int, height: int, ts: int, stride: int):
    max_top = height - ts
    max_left = width - ts
    if max_top < 0 or max_left < 0:
        return
    for top in range(0, max_top + 1, stride):
        for left in range(0, max_left + 1, stride):
            yield top, left


def main():
    with open(WINDOW_JSON) as f:
        win_info = json.load(f)

    mask_path = Path(win_info["mask_path"])
    col_off, row_off = win_info["col_off"], win_info["row_off"]
    pilot_w, pilot_h = win_info["width"], win_info["height"]

    region = gpd.read_file(GPKG, layer="regionkarlsruhe").to_crs(epsg=win_info["epsg"])
    region_geom = region.union_all()

    OUT_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    OUT_MASKS_DIR.mkdir(parents=True, exist_ok=True)

    tile_ids = []
    total = kept = kept_negative = 0
    class_pixel_totals = {v: 0 for v in CLASS_NAME}
    tiles_with_class = {v: 0 for v in CLASS_NAME if v != 0}

    with rasterio.open(VRT_PATH) as si, rasterio.open(mask_path) as sm:
        assert (sm.width, sm.height) == (pilot_w, pilot_h)
        img_dtype = si.dtypes[0]

        for top, left in _iter_windows(pilot_w, pilot_h, TILE_SIZE, STRIDE):
            total += 1

            mask_win = Window(left, top, TILE_SIZE, TILE_SIZE)
            m = sm.read(1, window=mask_win)

            pos_frac = float((m > 0).sum()) / (TILE_SIZE * TILE_SIZE)
            is_negative = False
            if pos_frac < POS_MIN:
                if pos_frac == 0.0:
                    tr_msk_check = rasterio.windows.transform(mask_win, sm.transform)
                    minx, maxy = tr_msk_check * (0, 0)
                    maxx, miny = tr_msk_check * (TILE_SIZE, TILE_SIZE)
                    tile_box = box(minx, miny, maxx, maxy)
                    overlap = tile_box.intersection(region_geom).area / tile_box.area
                    is_negative = overlap > NEG_REGION_OVERLAP_MIN
                if not is_negative:
                    continue

            img_win = Window(col_off + left, row_off + top, TILE_SIZE, TILE_SIZE)
            I = si.read(BANDS, window=img_win)

            tid = f"tile_{top}_{left}"

            tr_img = rasterio.windows.transform(img_win, si.transform)
            prof_img = {
                "driver": "GTiff", "height": TILE_SIZE, "width": TILE_SIZE,
                "count": len(BANDS), "dtype": img_dtype, "crs": si.crs,
                "transform": tr_img, "tiled": True,
                "blockxsize": 256, "blockysize": 256,
                "compress": "DEFLATE", "predictor": 2, "nodata": 0,
            }
            with rasterio.open(OUT_IMAGES_DIR / f"{tid}.tif", "w", **prof_img) as dst:
                dst.write(I)

            tr_msk = rasterio.windows.transform(mask_win, sm.transform)
            prof_msk = {
                "driver": "GTiff", "height": TILE_SIZE, "width": TILE_SIZE,
                "count": 1, "dtype": "uint8", "crs": sm.crs,
                "transform": tr_msk, "tiled": True,
                "blockxsize": 256, "blockysize": 256,
                "compress": "DEFLATE", "predictor": 2,
            }
            with rasterio.open(OUT_MASKS_DIR / f"{tid}_mask.tif", "w", **prof_msk) as dst:
                dst.write(m, 1)

            for v in CLASS_NAME:
                n = int((m == v).sum())
                class_pixel_totals[v] += n
                if v != 0 and n > 0:
                    tiles_with_class[v] += 1

            tile_ids.append(tid)
            kept += 1
            if is_negative:
                kept_negative += 1

    print(f"[tiles] Kept {kept} / {total} windows (pos_min={POS_MIN}), "
          f"of which {kept_negative} genuine negatives (0% road, "
          f">{NEG_REGION_OVERLAP_MIN:.0%} inside real AOI)")
    print("[tiles] Pixel count by class (kept tiles only):")
    total_px = sum(class_pixel_totals.values())
    for v, name in CLASS_NAME.items():
        n = class_pixel_totals[v]
        print(f"[tiles]   {name} ({v}): {n} px ({100.0 * n / total_px:.3f}%)")
    print("[tiles] Tile count containing each class (a tile can contain several):")
    for v, name in CLASS_NAME.items():
        if v == 0:
            continue
        print(f"[tiles]   {name}: {tiles_with_class[v]} / {kept} tiles "
              f"({100.0 * tiles_with_class[v] / kept:.1f}%)")

    ids_path = DATA_DIR / "pretraining" / "pilot" / "tiles" / "tile_ids.json"
    ids_path.write_text(json.dumps(tile_ids, indent=2), encoding="utf-8")
    print(f"[tiles] Tile ID list: {ids_path}")


if __name__ == "__main__":
    main()
