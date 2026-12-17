"""AP2 Day 0 review sheets (docs/AP2_PLAN.md D0, D1, C2). RGB = bands 6/4/2, one 2–98 % stretch per
sheet (same for all its panels), drawn on the Planet grid around the 512 px site window.

usage:
  ap2_review_sheets.py refs [SITE ...]          reference month vs. first labeled month (D1)
  ap2_review_sheets.py series [SITE ...]        all months of every val/test window (D0/C2);
                                                needs data/geopackages/ap2_split.csv
Inputs: data/geopackages/ap2_reference_months.csv, ap2_proximity_groups.csv (from ap2_day0.py)
Output: sheets in /data/site_crops/_review_day0/{refs,series}/; the CSV to fill in per review in
        data/reviews/ (review_refs.csv, review_series.csv; created once, never overwritten).

Overlay colours: yellow = the sheet's own site, cyan = any other site, both only in months where
that site has a polygon; dashed white = the own site's footprint (union of all its months).
"""
import sys
from concurrent.futures import ProcessPoolExecutor

import matplotlib
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from ap2_day0 import GPKG, GRID_REF_MONTH, MOSAICS, REVIEW, REVIEWS, WIN, archive_months, load_polygons  # noqa: E402

RGB = [6, 4, 2]


def read_rgb(month, col0, row0, size):
    with rasterio.open(MOSAICS / month / "mosaic.vrt") as s:
        return s.read(RGB, window=Window(col0, row0, size, size), boundless=True, fill_value=0)


def stretch_params(arrs):
    a = np.concatenate([x.reshape(3, -1) for x in arrs], 1)
    v = a[:, (a > 0).all(0)]
    return np.percentile(v, 2, axis=1), np.percentile(v, 98, axis=1)


def to_img(a, lo, hi):
    img = np.clip((a.transpose(1, 2, 0) - lo) / np.maximum(hi - lo, 1), 0, 1)
    img[(a == 0).all(0)] = (1, 0, 1)  # no data = magenta
    return img


def grid_transform():
    with rasterio.open(MOSAICS / GRID_REF_MONTH / "mosaic.vrt") as s:
        return s.transform


def draw(ax, geom, col0, row0, T, **kw):
    inv = ~T
    geoms = getattr(geom, "geoms", [geom])
    for g in geoms:
        for ring in [g.exterior, *g.interiors]:
            xy = np.array([inv * p for p in ring.coords])
            ax.plot(xy[:, 0] - col0, xy[:, 1] - row0, **kw)


def overlay(ax, polys, month, site, col0, row0, T, size):
    from shapely.geometry import box
    xa, ya = T * (col0, row0); xb, yb = T * (col0 + size, row0 + size)
    w = box(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb))
    for r in polys[(polys.month == month) & polys.intersects(w)].itertuples():
        draw(ax, r.geometry, col0, row0, T, color="yellow" if r.site == site else "cyan", lw=1.1)


def win_box(ax, off, size=WIN):
    ax.plot([off, off + size, off + size, off, off], [off, off, off + size, off + size, off], color="w", lw=0.6, ls=":")


# ---------------------------------------------------------------- reference months (D1)
def ref_sheet(args):
    r, g = args
    polys = load_polygons(); T = grid_transform()
    fp = polys[polys.site == r.site].union_all()
    a_ref = read_rgb(r.ref_month, g.win_col0, g.win_row0, WIN)
    a_first = read_rgb(r.first_labeled, g.win_col0, g.win_row0, WIN) if r.first_labeled in archive_months() else None
    lo, hi = stretch_params([a_ref])
    fig, axs = plt.subplots(1, 2, figsize=(16, 8.4))
    for ax, a, m, title in [(axs[0], a_ref, r.ref_month, f"REFERENCE {r.ref_month}  (rate this one)"),
                            (axs[1], a_first, r.first_labeled, f"first labeled {r.first_labeled} (context)")]:
        ax.axis("off"); ax.set_title(title, fontsize=13)
        if a is None:
            ax.text(.5, .5, "no image for this month", ha="center", transform=ax.transAxes); continue
        ax.imshow(to_img(a, lo, hi))
        draw(ax, fp, g.win_col0, g.win_row0, T, color="w", lw=0.9, ls="--")
        overlay(ax, polys, m, r.site, g.win_col0, g.win_row0, T, WIN)
    nb = f" — labeled at ref in window: {r.labeled_at_ref_in_window}" if isinstance(r.labeled_at_ref_in_window, str) else ""
    fig.suptitle(f"{r.site} (group {g.group}) — active {r.first_labeled} … {r.last_labeled} — 512 px ≈ 1.6 km{nb}\n"
                 "dashed white = site footprint (all months); yellow = own polygon; cyan = other sites' polygons",
                 fontsize=12)
    fig.tight_layout()
    out = REVIEW / "refs" / f"ref_{r.site}.png"
    fig.savefig(out, dpi=80); plt.close(fig)
    return r.site


def refs(only):
    R = pd.read_csv(GPKG / "ap2_reference_months.csv")
    P = pd.read_csv(GPKG / "ap2_proximity_groups.csv").set_index("site")
    R = R[R.has_clean_ref & (R.site.isin(only) if only else True)]
    (REVIEW / "refs").mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(8) as ex:
        for s in ex.map(ref_sheet, [(r, P.loc[r.site]) for _, r in R.iterrows()]):
            print(s, flush=True)
    csv = REVIEWS / "review_refs.csv"
    if not csv.exists():
        R[["site", "ref_month", "first_labeled", "labeled_at_ref_in_window"]].assign(ref_ok="", note="") \
            .to_csv(csv, index=False)


# ---------------------------------------------------------------- per-series review (D0, C2)
MARGIN = 64


def series_sheet(args):
    site, g, months, first, last, ref = args
    polys = load_polygons(); T = grid_transform()
    c0, r0, size = g.win_col0 - MARGIN, g.win_row0 - MARGIN, WIN + 2 * MARGIN
    arrs = [read_rgb(m, c0, r0, size) for m in months]
    lo, hi = stretch_params([arrs[months.index(ref)] if ref in months else arrs[0]])
    nc = 8; nr = int(np.ceil(len(months) / nc))
    fig, axs = plt.subplots(nr, nc, figsize=(nc * 4, nr * 4.35))
    for ax in axs.flat:
        ax.axis("off")
    for ax, m, a in zip(axs.flat, months, arrs):
        ax.imshow(to_img(a, lo, hi)); win_box(ax, MARGIN)
        overlay(ax, polys, m, site, c0, r0, T, size)
        tag = " REF" if m == ref else (" ●" if first <= m <= last else "")
        ax.set_title(m + tag, fontsize=13, color="red" if tag == " ●" else "k")
    fig.suptitle(f"{site} (group {g.group}, {g.split}) — active {first} … {last}, ref {ref} — dotted box = "
                 "evaluated 512 px window; yellow = own polygons, cyan = other sites; red title = inside span",
                 fontsize=15)
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.6 / fig.get_figheight()))
    fig.savefig(REVIEW / "series" / f"series_{g.split}_{site}.jpg", dpi=160, pil_kwargs={"quality": 92}); plt.close(fig)  # ~native px per panel
    return site


def series(only):
    sp = pd.read_csv(GPKG / "ap2_split.csv")
    P = pd.read_csv(GPKG / "ap2_proximity_groups.csv").merge(sp[["site", "split"]], on="site").set_index("site")
    R = pd.read_csv(GPKG / "ap2_reference_months.csv").set_index("site")
    sites = [s for s in P.index if P.loc[s, "split"] in ("val", "test") and (not only or s in only)]
    months = archive_months()
    (REVIEW / "series").mkdir(parents=True, exist_ok=True)
    jobs = [(s, P.loc[s], months, R.loc[s, "first_labeled"], R.loc[s, "last_labeled"], R.loc[s, "ref_month"]) for s in sites]
    with ProcessPoolExecutor(6) as ex:
        for s in ex.map(series_sheet, jobs):
            print(s, flush=True)
    csv = REVIEWS / "review_series.csv"
    if not csv.exists():
        pd.DataFrame(dict(site=sites, split=[P.loc[s, "split"] for s in sites], reviewed="", findings="")) \
            .to_csv(csv, index=False)


# ---------------------------------------------------------------- strips for doubtful references
def strip_sheet(args):
    r, g = args
    from ap2_day0 import ym
    polys = load_polygons(); T = grid_transform()
    fp = polys[polys.site == r.site].union_all()
    months = [m for m in archive_months() if ym(r.ref_month) - 12 <= ym(m) <= ym(r.first_labeled)]
    size = int(max(160, g.extent_px + 96))
    c0, r0 = g.win_col0 + WIN // 2 - size // 2, g.win_row0 + WIN // 2 - size // 2
    arrs = [read_rgb(m, c0, r0, size) for m in months]
    lo, hi = stretch_params([arrs[months.index(r.ref_month)]])
    nc = 6; nr = int(np.ceil(len(months) / nc))
    fig, axs = plt.subplots(nr, nc, figsize=(nc * 3.4, nr * 3.7), squeeze=False)
    for ax in axs.flat:
        ax.axis("off")
    for ax, m, a in zip(axs.flat, months, arrs):
        ax.imshow(to_img(a, lo, hi))
        draw(ax, fp, c0, r0, T, color="w", lw=0.9, ls="--")
        overlay(ax, polys, m, r.site, c0, r0, T, size)
        ax.set_title(m + (" REF" if m == r.ref_month else " FIRST LABEL" if m == r.first_labeled else ""),
                     fontsize=12, color="red" if m == r.ref_month else "k")
    fig.suptitle(f"{r.site} — reference {r.ref_month}, first label {r.first_labeled} — {size} px ≈ "
                 f"{size * 3.14 / 1000:.1f} km — plough (seasonal, like neighbouring fields) or site preparation "
                 "(stays bare)?", fontsize=12)
    fig.tight_layout()
    fig.savefig(REVIEW / "refs" / f"strip_{r.site}.png", dpi=75); plt.close(fig)
    return r.site


def strips(only):
    R = pd.read_csv(REVIEWS / "review_refs.csv").merge(
        pd.read_csv(GPKG / "ap2_reference_months.csv")[["site", "last_labeled"]], on="site")
    P = pd.read_csv(GPKG / "ap2_proximity_groups.csv").set_index("site")
    R = R[R.site.isin(only)] if only else R[R.ref_ok.isin(["duda", "no"])]
    with ProcessPoolExecutor(8) as ex:
        for s in ex.map(strip_sheet, [(r, P.loc[r.site]) for _, r in R.iterrows()]):
            print(s, end=" ", flush=True)


if __name__ == "__main__":
    {"refs": refs, "series": series, "strip": strips}[sys.argv[1]](sys.argv[2:])
