"""AP2 monthly mosaic QC on two interior quads (Karlsruhe 1072-1344, Ulm 1080-1340).

Reconstruction of the 2026-10-21 check (logbook 2026-W43), run on every month from 2020_08 on.
Per quad / month / band (1-8, alpha-valid pixels, full-res read sliced [::2, ::2] -- NOT
rasterio out_shape, which returns the averaged internal overviews): mean, std, p2/p98, % zeros,
n unique; alpha values and % no data.
Flags: std == 0, > 50 % zeros, unexpected alpha values, monthly mean outside 3 sigma vs. all
other months (leave-one-out, as in 2026-10) and, new, vs. the same calendar month in the other
years (only where >= 3 other years exist; informative, not used in `flags`).

usage: ap2_mosaic_qc.py OUT_CSV OUT_PNG_DIR
"""
import glob, os, sys
import numpy as np, pandas as pd, rasterio
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

Q = "/data/jaar_road_detection/data/planet/quads"
QUADS = {"1072-1344": "Karlsruhe", "1080-1340": "Ulm"}
BANDS = ["coastal_blue", "blue", "green_i", "green", "yellow", "red", "red_edge", "nir"]
out_csv, out_dir = sys.argv[1], sys.argv[2]
months = sorted(m for m in os.listdir(Q) if m[:4].isdigit() and m >= "2020_08")

rows = []
for quad, site in QUADS.items():
    for m in months:
        f = glob.glob(f"{Q}/{m}/*/{quad}.tif")
        if not f:
            print("missing", quad, m); continue
        with rasterio.open(f[0]) as s:
            a = s.read()[:, ::2, ::2]
        alpha = a[8]; av = np.unique(alpha); ok = alpha > 0
        for b in range(8):
            v = a[b][ok].astype(np.float64)
            rows.append(dict(quad=quad, site=site, month=m,
                             alpha_values=";".join(map(str, av)),
                             alpha_nodata_pct=100 * (~ok).mean(),
                             alpha_unexpected=bool(set(av) - {0, 65532}),
                             band=b + 1, band_name=BANDS[b], n_valid=v.size,
                             mean=v.mean(), std=v.std(), p2=np.percentile(v, 2),
                             p98=np.percentile(v, 98), zeros_pct=100 * (v == 0).mean(),
                             n_unique=np.unique(v).size))
        print(quad, m, flush=True)
d = pd.DataFrame(rows)

def loo_z(g):
    x = g["mean"].to_numpy(); z = np.empty_like(x)
    for i in range(len(x)):
        o = np.delete(x, i); z[i] = (x[i] - o.mean()) / o.std()
    return pd.Series(z, index=g.index)

d["mean_z_loo"] = d.groupby(["quad", "band"], group_keys=False)[["mean"]].apply(loo_z)
d["cal_month"] = d.month.str[5:]
def season_z(g):
    x = g["mean"].to_numpy(); z = np.full_like(x, np.nan)
    if len(x) >= 4:
        for i in range(len(x)):
            o = np.delete(x, i); z[i] = (x[i] - o.mean()) / o.std()
    return pd.Series(z, index=g.index)
d["mean_z_same_month"] = d.groupby(["quad", "band", "cal_month"], group_keys=False)[["mean"]].apply(season_z)
d["flag_std0"] = d["std"] == 0
d["flag_zeros50"] = d.zeros_pct > 50
d["flag_mean_3sigma"] = d.mean_z_loo.abs() > 3
d["flag_same_month_3sigma"] = d.mean_z_same_month.abs() > 3
d["flag_alpha"] = d.alpha_unexpected
# flag_same_month_3sigma is informative only: with 4-6 years per calendar month the
# leave-one-out std is unstable and it fires on most months (tested 2026-12-08).
F = ["flag_std0", "flag_zeros50", "flag_mean_3sigma", "flag_alpha"]
d["flags"] = d[F].apply(lambda r: ";".join(c[5:] for c in F if r[c]), axis=1)
d.drop(columns="cal_month").to_csv(out_csv, index=False, float_format="%.3f")

for quad, site in QUADS.items():
    q = d[d.quad == quad]; fig, ax = plt.subplots(figsize=(14, 6))
    ax.axvspan(pd.Timestamp("2020-07-15"), pd.Timestamp("2021-12-31"), color="0.9", alpha=0.6,
               label="2020-2021 (SuperDove transition)")
    for b in range(1, 9):
        g = q[q.band == b]; t = pd.to_datetime(g.month, format="%Y_%m")
        ax.plot(t, g["mean"], ".-", label=f"B{b} {BANDS[b-1]}")
        fl = g[g["flags"] != ""]
        ax.scatter(pd.to_datetime(fl.month, format="%Y_%m"), fl["mean"], s=90,
                   facecolors="none", edgecolors="k", zorder=5)
    ax.set_ylabel("mean SR (uint16 DN)"); ax.grid(alpha=0.3)
    ax.set_title(f"Quad {quad} ({site}) — monthly mean per band, alpha-valid px (circled = flagged), "
                 f"{len(q.month.unique())} months")
    ax.legend(ncol=3, fontsize=8); plt.tight_layout()
    plt.savefig(f"{out_dir}/ap2_mosaic_qc_means_{quad}.png", dpi=110); plt.close()

s = d[d["flags"] != ""].groupby(["site", "month", "flags"]).band.apply(lambda x: ",".join(map(str, x)))
print(s.to_string()); print("months:", len(months), "rows:", len(d))
z = d[(d.band == 6)].sort_values("zeros_pct", ascending=False).head(4)[["site", "month", "zeros_pct"]]
print("max zeros in red:\n", z.to_string(index=False))
