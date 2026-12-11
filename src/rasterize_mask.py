"""
Stage 2 of the pretraining dataset pipeline (M1.5) -- adapted from
build_pretrain_dataset.py::rasterize_mask() in the thesis repo
(construction-detection). M1.0 audit verdict: Adapt (row 4) -- the
rasterio.features.rasterize() call is reusable, but this project needs a
windowed extent (not the full grid), which the thesis version doesn't
handle.

Binary mask (background=0, road=1) -- Michael decided (2026-09-01) the
detection model is binary, not multi-class, superseding the earlier
raster_class taxonomy work. `raster_class` stays on `roads_ground_truth`
as metadata (still useful, e.g. for the with/without-`Nicht öffentliche
Straße` training ablation), but only `local`/`arterial`/`autobahn` are
burned into the mask as road (value 1). `rail` is excluded entirely --
Michael, asked directly, said to leave it out (rail was never confirmed
in scope as "road" in the first place, see the open item in
[[m1.1-schema-exploration-notes]]) -- so rail features are skipped and
those pixels stay background, same as any other non-road pixel.

Windowed extent: the VRT mosaic (`mosaic.vrt`) covers all of BW (the full
Planet acquisition), but `roads_ground_truth` is pilot-area only
(Mittlerer Oberrhein / Regierungsbezirk Karlsruhe). Rasterizing against the
full BW grid would produce a mask that's almost entirely empty fill --
instead, this script computes a pixel window from the `regionkarlsruhe` AOI
polygon (+ a small buffer) and only rasterizes that window. The window is
saved to JSON so Stage 3 (tile_dataset) reads the exact same window from
the big VRT for the image side, keeping image/mask pixel-aligned.
"""
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.windows import Window, transform as window_transform

from config import DATA_DIR, DATA_MOSAICS

GPKG = DATA_DIR / "geopackages" / "roads_gw.gpkg"
GRID_JSON = DATA_MOSAICS / "2026_07" / "mosaic.grid.json"
OUT_DIR = DATA_DIR / "pretraining" / "pilot"
OUT_MASK = OUT_DIR / "road_mask.tif"
OUT_WINDOW_JSON = OUT_DIR / "pilot_window.json"

AOI_BUFFER_M = 200.0  # margin around the pilot AOI, in metres

# Binary mask: any of these raster_class values burns as road (1). `rail`
# is deliberately absent -- excluded from the mask entirely (see module
# docstring), not just given a low priority.
ROAD_CLASSES = {"local", "arterial", "autobahn"}
ROAD_BURN_VALUE = 1


def compute_pilot_window(grid: dict, aoi_bounds_3857: tuple) -> Window:
    """Pixel window into the big VRT grid covering the (buffered) AOI bounds."""
    big_transform = Affine(*grid["transform"])
    inv = ~big_transform

    left, bottom, right, top = aoi_bounds_3857
    col0, row0 = inv * (left, top)
    col1, row1 = inv * (right, bottom)

    col_off = max(0, int(np.floor(min(col0, col1))))
    row_off = max(0, int(np.floor(min(row0, row1))))
    col_end = min(grid["width"], int(np.ceil(max(col0, col1))))
    row_end = min(grid["height"], int(np.ceil(max(row0, row1))))

    return Window(col_off, row_off, col_end - col_off, row_end - row_off)


def main():
    with open(GRID_JSON) as f:
        grid = json.load(f)
    dst_crs = rasterio.crs.CRS.from_epsg(int(grid["epsg"]))

    region = gpd.read_file(GPKG, layer="regionkarlsruhe").to_crs(dst_crs)
    aoi_bounds = region.buffer(AOI_BUFFER_M).total_bounds  # (minx, miny, maxx, maxy)

    win = compute_pilot_window(grid, tuple(aoi_bounds))
    win_transform = window_transform(win, Affine(*grid["transform"]))
    dst_w, dst_h = int(win.width), int(win.height)
    print(f"[mask] pilot window: col_off={win.col_off} row_off={win.row_off} "
          f"width={dst_w} height={dst_h}")

    roads = gpd.read_file(GPKG, layer="roads_ground_truth").to_crs(dst_crs)
    print(f"[mask] {len(roads)} roads_ground_truth features loaded")
    assert roads["raster_class"].isna().sum() == 0, "unassigned raster_class present"

    roads = roads[roads["raster_class"].isin(ROAD_CLASSES)]
    print(f"[mask] {len(roads)} features after excluding rail/unmatched "
          f"(road classes only: {sorted(ROAD_CLASSES)})")

    shapes = (
        (geom, ROAD_BURN_VALUE)
        for geom in roads.geometry
        if geom is not None and not geom.is_empty
    )

    mask_arr = rasterize(
        shapes=shapes,
        out_shape=(dst_h, dst_w),
        transform=win_transform,
        all_touched=False,
        fill=0,
        dtype="uint8",
    )

    profile = {
        "driver": "GTiff",
        "height": dst_h,
        "width": dst_w,
        "count": 1,
        "dtype": "uint8",
        "crs": dst_crs,
        "transform": win_transform,
        "tiled": True,
        "blockxsize": 512,
        "blockysize": 512,
        "compress": "DEFLATE",
        "predictor": 2,
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with rasterio.open(OUT_MASK, "w", **profile) as dst:
        dst.write(mask_arr, 1)

    total = mask_arr.size
    n_road = (mask_arr == ROAD_BURN_VALUE).sum()
    print(f"[mask] Written: {OUT_MASK}")
    print(f"[mask] road ({ROAD_BURN_VALUE}): {n_road} px ({100.0 * n_road / total:.3f}%)")

    window_info = {
        "epsg": grid["epsg"],
        "transform": list(win_transform)[:6],
        "width": dst_w,
        "height": dst_h,
        "col_off": int(win.col_off),
        "row_off": int(win.row_off),
        "res": grid["res"],
        "big_grid_json": str(GRID_JSON),
        "mask_path": str(OUT_MASK),
        "road_classes": sorted(ROAD_CLASSES),
        "road_burn_value": ROAD_BURN_VALUE,
    }
    OUT_WINDOW_JSON.write_text(json.dumps(window_info, indent=2), encoding="utf-8")
    print(f"[mask] Window JSON: {OUT_WINDOW_JSON}")


if __name__ == "__main__":
    main()
