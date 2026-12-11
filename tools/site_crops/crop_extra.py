"""Fast extra-month crops for an existing site (replaces add_crop.py, which re-reads all ~40
original months from the statewide VRTs for EVERY new month just to recompute the stretch).
Recovers the site's linear 2-98 % stretch (lo/hi per band) by fitting one existing crop REF_MONTH
against its raw mosaic window, checks it reproduces REF (max diff <= 1), then writes the new
months and appends them to index.csv. Usage (venv python, run from anywhere):
  crop_extra.py SITE REF_MONTH PHASE YYYY_MM [YYYY_MM ...]   e.g. crop_extra.py 68 2026_05 post 2026_06 2026_07
Then add to QGIS (QGIS closed): /usr/bin/python3 add_layers_qgz.py SITE PHASE YYYY_MM ..."""
import math, time, numpy as np, pandas as pd, rasterio
from rasterio.windows import Window
import sys
PID, REF, PHASE, NEW = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4:]
MOS = "/data/jaar_road_detection/data/planet/mosaics"; OUT = "/data/site_crops"
with rasterio.open(f"{OUT}/site_{PID:03d}/{REF}.tif") as s: ref = s.read(); tr = s.transform; crs = s.crs
H, W = ref.shape[1:]

def read(m):
    t = time.time()
    with rasterio.open(f"{MOS}/{m}/mosaic.vrt") as s:
        col, row = ~s.transform * (tr.c, tr.f)
        w = Window(int(round(col)), int(round(row)), W, H)
        assert rasterio.windows.transform(w, s.transform) == tr, "grid mismatch"
        a = s.read([6, 4, 2], window=w, boundless=True, fill_value=0)
    print(f"read {m} {time.time()-t:.1f}s", flush=True); return a

# recover the site's linear stretch (lo/hi per band) from the existing REF crop
raw = read(REF); ok = (raw > 0).all(axis=0); lo, hi = [], []
for b in range(3):
    m = ok & (ref[b] > 1) & (ref[b] < 255)
    a, c = np.polyfit(raw[b][m].astype(float), ref[b][m] + 0.5, 1)
    l = (1 - c) / a; lo.append(l); hi.append(l + 254 / a)
print("lo", np.round(lo, 2), "hi", np.round(hi, 2))

def stretch(a):
    o = np.zeros(a.shape, np.uint8); v = (a > 0).all(axis=0)
    for b in range(3):
        sc = (a[b].astype(np.float32) - lo[b]) / max(hi[b] - lo[b], 1) * 254 + 1
        o[b] = np.where(v, np.clip(sc, 1, 255), 0).astype(np.uint8)
    return o

d = np.abs(stretch(raw).astype(int) - ref.astype(int))
print(f"check vs existing {REF}: max diff {d.max()}, pixels differing {(d>0).mean():.4%}")
assert d.max() <= 1

rows = []
for m in NEW:
    o = stretch(read(m)); fp = f"{OUT}/site_{PID:03d}/{m}.tif"
    with rasterio.open(fp, "w", driver="GTiff", height=H, width=W, count=3, dtype="uint8", crs=crs, transform=tr,
                       nodata=0, compress="DEFLATE", predictor=2, photometric="RGB") as dst:
        dst.write(o); dst.colorinterp = [rasterio.enums.ColorInterp.red, rasterio.enums.ColorInterp.green, rasterio.enums.ColorInterp.blue]
    print(f"ok {fp} valid={float((o[0]>0).mean()):.3f}", flush=True)
    rows.append(dict(point_id=PID, month=m, phase=PHASE, date=m.replace("_", "-") + "-01", path=f"site_{PID:03d}/{m}.tif"))
i = pd.read_csv(f"{OUT}/index.csv")
i = pd.concat([i, pd.DataFrame(rows)]).drop_duplicates(["point_id", "month"]).sort_values(["point_id", "month"])
i.to_csv(f"{OUT}/index.csv", index=False); print("index rows", len(i))
