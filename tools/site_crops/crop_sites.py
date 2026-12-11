"""One-off: RGB 1x1 km crops around construction_sites_visual points, all months
start..end plus 3 available mosaics before/after. Output outside the repo.
Usage: python crop_sites.py OUT_DIR [--only POINT_ID] [--months M1,M2]
"""
import argparse
import math
import os
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window
from pyproj import Transformer
from shapely.geometry import box

REPO = Path("/data/jaar_road_detection")
MOSAICS = REPO / "data" / "planet" / "mosaics"
GPKG = REPO / "data" / "geopackages" / "roads_gw.gpkg"
RGB = [6, 4, 2]  # SuperDove: red, green, blue
GROUND_SIZE_M = 1000.0
N_MARGIN = 3

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--only", type=int)
ap.add_argument("--months")
args = ap.parse_args()
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)

sites = gpd.read_file(GPKG, layer="construction_sites_visual", fid_as_index=True)
sites.index = sites.index.astype(int)
sites.index.name = "point_id"
avail = sorted(m for m in os.listdir(MOSAICS) if (MOSAICS / m / "mosaic.vrt").exists())
to3857 = Transformer.from_crs(25832, 3857, always_xy=True)
to4326 = Transformer.from_crs(25832, 4326, always_xy=True)

rows, fps = [], []
for pid, r in sites.iterrows():
    if args.only and pid != args.only:
        continue
    s = pd.Timestamp(r.start).strftime("%Y_%m")
    e = pd.Timestamp(r.end).strftime("%Y_%m")
    during = [m for m in avail if s <= m <= e]
    pre = [m for m in avail if m < s][-N_MARGIN:]
    post = [m for m in avail if m > e][:N_MARGIN]
    plan = [(m, "pre") for m in pre] + [(m, "during") for m in during] + [(m, "post") for m in post]
    if args.months:
        keep = args.months.split(",")
        plan = [p for p in plan if p[0] in keep]

    x, y = r.geometry.x, r.geometry.y
    lat = to4326.transform(x, y)[1]
    cx, cy = to3857.transform(x, y)

    stacks = []
    win = None
    for m, phase in plan:
        with rasterio.open(MOSAICS / m / "mosaic.vrt") as src:
            res = src.res[0]
            n = int(round(GROUND_SIZE_M / math.cos(math.radians(lat)) / res))
            col, row = ~src.transform * (cx, cy)
            win = Window(int(round(col - n / 2)), int(round(row - n / 2)), n, n)
            a = src.read(RGB, window=win, boundless=True, fill_value=0)
            tr = rasterio.windows.transform(win, src.transform)
            stacks.append((m, phase, a, tr, src.crs))

    # per-site stretch: 2-98 percentile per band over all months, valid pixels only
    allpix = np.stack([a for _, _, a, _, _ in stacks])  # T,3,H,W
    valid = (allpix > 0).all(axis=1, keepdims=True)
    lo, hi = [], []
    for b in range(3):
        v = allpix[:, b][valid[:, 0]]
        lo.append(np.percentile(v, 2) if v.size else 0)
        hi.append(np.percentile(v, 98) if v.size else 1)

    sdir = out / f"site_{pid:03d}"
    sdir.mkdir(exist_ok=True)
    for m, phase, a, tr, crs in stacks:
        o = np.zeros(a.shape, np.uint8)
        ok = (a > 0).all(axis=0)
        for b in range(3):
            sc = (a[b].astype(np.float32) - lo[b]) / max(hi[b] - lo[b], 1) * 254 + 1
            o[b] = np.where(ok, np.clip(sc, 1, 255), 0).astype(np.uint8)
        fp = sdir / f"{m}.tif"
        prof = dict(driver="GTiff", height=a.shape[1], width=a.shape[2], count=3,
                    dtype="uint8", crs=crs, transform=tr, nodata=0, compress="DEFLATE",
                    predictor=2, photometric="RGB")
        with rasterio.open(fp, "w", **prof) as dst:
            dst.write(o)
            dst.colorinterp = [rasterio.enums.ColorInterp.red, rasterio.enums.ColorInterp.green,
                               rasterio.enums.ColorInterp.blue]
        rows.append(dict(point_id=pid, month=m, phase=phase,
                         date=pd.Timestamp(m.replace("_", "-") + "-01"),
                         path=str(fp.relative_to(out))))
    l, t = tr * (0, 0)
    rr, bb = tr * (a.shape[2], a.shape[1])
    fps.append(dict(point_id=pid, start=r.start, end=r.end, n_crops=len(stacks),
                    first=stacks[0][0], last=stacks[-1][0], geometry=box(l, bb, rr, t)))
    print(f"site_{pid:03d}: {len(stacks)} crops ({len(plan)} planned), {a.shape[1]}x{a.shape[2]} px")

idx = pd.DataFrame(rows)
idx.to_csv(out / "index.csv", index=False)
gpkg_out = out / "sites.gpkg"
pts = sites.loc[[f["point_id"] for f in fps]].reset_index()
pts = pts.merge(pd.DataFrame(fps).drop(columns="geometry"), on=["point_id", "start", "end"])
pts.to_file(gpkg_out, layer="sites", driver="GPKG")
gpd.GeoDataFrame(fps, crs=3857).to_crs(25832).to_file(gpkg_out, layer="footprints", driver="GPKG")
print(f"total crops: {len(idx)}")
