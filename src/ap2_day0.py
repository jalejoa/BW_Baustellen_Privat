"""AP2 Day 0 (docs/AP2_PLAN.md D1, D6): reference months, 512 px site windows, proximity groups,
and the proposed train/val/test split.

usage:
  ap2_day0.py                 # write reference months + groups, and a split PROPOSAL for review
  ap2_day0.py --redraw        # draw the proposal again (otherwise the existing one is kept)
  ap2_day0.py --save-split    # copy the reviewed proposal to data/geopackages/ap2_split.csv

Input: data/geopackages/ap2_reference_review.csv (author's visual check; ref_month_override =
       a month, or "none" if the site has no clean month) is applied on top of the D1 rule.
Outputs (data/geopackages/):
  ap2_reference_months.csv    one row per site: first/last labeled month, reference month (D1)
  ap2_proximity_groups.csv    one row per site: 512 px window on the Planet grid, group, strata
  ap2_split.csv               only with --save-split, after the author approved the proposal
Proposal: /data/site_crops/_review_day0/split_proposal.csv (+ split_proposal_summary.txt)

Site keys: "n<point_id>" = new AP2 site (labels.gpkg/polygons_Karlsruhe),
           "t<order>"    = pilot-region thesis site (labels.gpkg/labels_masterthesis).
"""
import argparse
import os
import re
import shutil
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

REPO = Path("/data/jaar_road_detection")
GPKG = REPO / "data" / "geopackages"
MOSAICS = REPO / "data" / "planet" / "mosaics"
REVIEW = Path("/data/site_crops/_review_day0")   # review sheets (PNG/JPG, large, not versioned)
REVIEWS = REPO / "data" / "reviews"             # the author's review decisions (CSV/JSON, versioned)
DENSITY_TIF = REVIEW / "building_density_500m.tif"
RES = 4.77731426716          # Planet px in EPSG:3857 units (≈ 3.14 m on the ground at 49° N)
WIN = 512                    # site macro window (px)
GRID_REF_MONTH = "2024_06"   # all monthly VRTs share this grid (checked 2026-12-14)

THESIS_EXCLUDED = {52, 265, 257}       # superseded by new sites / no usable polygon (D6, C5)
OVERLAP_THESIS = {"n7", "n21", "n34", "n51"}  # overlap thesis-train sites 52/265 (D6)
EXCLUDED_MONTHS = {"2023_11", "2020_07", "2024_11", "2021_11"}  # 2023_11 QC outlier; 2020_07 no data in the pilot; 2024_11, 2021_11 defective mosaics (series review 2026-12-16)
TEST_TARGET, VAL_TARGET = 15, 15
SEED = 20261214

ym = lambda m: int(m[:4]) * 12 + int(m[5:7]) - 1


def archive_months():
    ms = sorted(m for m in os.listdir(MOSAICS) if re.fullmatch(r"\d{4}_\d{2}", m))
    return [m for m in ms if m not in EXCLUDED_MONTHS]


def load_overrides():
    return pd.read_csv(GPKG / "month_overrides.csv", dtype=str)


def load_polygons():
    """All label polygons (EPSG:3857) with columns site, month."""
    lab = gpd.read_file(GPKG / "labels.gpkg", layer="polygons_Karlsruhe").to_crs(3857)
    lab["site"] = "n" + lab.point_id.astype(int).astype(str)
    lab["month"] = pd.to_datetime(lab.month).dt.strftime("%Y_%m")
    reg = gpd.read_file(GPKG / "roads_gw.gpkg", layer="regionkarlsruhe").to_crs(3857).union_all()
    th = gpd.read_file(GPKG / "labels.gpkg", layer="labels_masterthesis").to_crs(3857)
    th = th[th.intersects(reg) & ~th.order.isin(THESIS_EXCLUDED)]
    th = th[th.label_date != "2024_21"]          # malformed date on thesis order 53 (D1): dropped
    th["site"] = "t" + th.order.astype(int).astype(str)
    th["month"] = th.label_date
    return gpd.GeoDataFrame(pd.concat([lab[["site", "month", "geometry"]],
                                       th[["site", "month", "geometry"]]], ignore_index=True), crs=3857)


def reference_month(first, months, overrides_ignore):
    """D1: latest Apr–Sep month >= 2 months before the first labeled month (None if none)."""
    c = [m for m in months if 4 <= int(m[5:7]) <= 9 and ym(first) - ym(m) >= 2]
    if not c:
        return None, "no Apr-Sep month >= 2 months before the first label (B1)"
    clean = [m for m in c if m not in overrides_ignore]   # months set to ignore are never a reference
    if not clean:
        return None, "every candidate month is set to ignore in month_overrides.csv"
    return clean[-1], ""


def site_table():
    months = archive_months()
    polys = load_polygons()
    ov = load_overrides()
    rv = GPKG / "ap2_reference_review.csv"   # author's visual check of the references (Day 0)
    review = (pd.read_csv(rv, dtype=str).fillna("").set_index("site") if rv.exists()
              else pd.DataFrame(columns=["ref_visual_ok", "author_note", "ref_month_override"]))
    with rasterio.open(MOSAICS / GRID_REF_MONTH / "mosaic.vrt") as s:
        inv = ~s.transform
    rows = []
    for site, g in polys.groupby("site"):
        fp = g.union_all()
        x0, y0, x1, y1 = fp.bounds
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        col, row = inv * (cx, cy)
        ign = set(ov[(ov.site == site.lstrip("nt")) & (ov["class"] == "ignore")].month) if site[0] == "n" else set()
        first, last = g.month.min(), g.month.max()   # thesis: Dec–Feb dates count for the start
        ref_rule, why = reference_month(first, months, ign)
        ref, vis, note = ref_rule, "", ""
        if site in review.index:
            v = review.loc[site]
            vis, note = v.ref_visual_ok, v.author_note
            if v.ref_month_override == "none":
                ref, why = None, f"author: no clean month ({note})"
            elif v.ref_month_override:
                ref = v.ref_month_override
        rows.append(dict(site=site, source="new" if site[0] == "n" else "thesis", site_id=int(site[1:]),
                         first_labeled=first, last_labeled=last, n_labeled_months=g.month.nunique(),
                         ref_month_rule=ref_rule, ref_month=ref, has_clean_ref=ref is not None, no_ref_reason=why,
                         ref_visual_ok=vis, ref_note=note,
                         cx=cx, cy=cy, win_col0=int(round(col)) - WIN // 2, win_row0=int(round(row)) - WIN // 2,
                         extent_px=round(max(x1 - x0, y1 - y0) / RES, 1),
                         area_ha=round(fp.area * np.cos(np.radians(49)) ** 2 / 1e4, 2)))
    S = pd.DataFrame(rows).sort_values(["source", "site_id"], ascending=[False, True]).reset_index(drop=True)
    # neighbours with a polygon at the reference month inside the 512 window
    act = [""] * len(S)
    with rasterio.open(MOSAICS / GRID_REF_MONTH / "mosaic.vrt") as s:
        T = s.transform
    from shapely.geometry import box
    for i, r in S.iterrows():
        if not r.has_clean_ref:
            continue
        xa, ya = T * (r.win_col0, r.win_row0)
        xb, yb = T * (r.win_col0 + WIN, r.win_row0 + WIN)
        w = box(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb))
        hit = polys[(polys.month == r.ref_month) & polys.intersects(w)]
        act[i] = " ".join(sorted(set(hit.site), key=lambda k: (k[0], int(k[1:]))))
    S["labeled_at_ref_in_window"] = act
    return S


def proximity_groups(S):
    x, y = S.win_col0.values, S.win_row0.values
    A = (np.abs(x[:, None] - x[None]) < WIN) & (np.abs(y[:, None] - y[None]) < WIN)
    lbl = -np.ones(len(S), int); c = 0
    for i in range(len(S)):
        if lbl[i] >= 0:
            continue
        stack = [i]; lbl[i] = c
        while stack:
            j = stack.pop()
            for k in np.where(A[j] & (lbl < 0))[0]:
                lbl[k] = c; stack.append(k)
        c += 1
    # renumber groups by first site order for readability
    order = {g: n + 1 for n, g in enumerate(dict.fromkeys(lbl))}
    return np.array([order[g] for g in lbl])


def make_density_raster():
    """50 m grid (EPSG:25832) over the pilot region: band 1 = share of gebaeude_kr building area in
    a 500 m moving window (buildings rasterized at 5 m), band 2 = 1 inside regionkarlsruhe."""
    from rasterio.features import rasterize
    from rasterio.transform import from_origin
    reg = gpd.read_file(GPKG / "roads_gw.gpkg", layer="regionkarlsruhe").to_crs(25832)
    b = gpd.read_file(GPKG / "roads_gw.gpkg", layer="gebaeude_kr", columns=[]).to_crs(25832)
    x0, y0, x1, y1 = reg.total_bounds
    x0, y0, x1, y1 = x0 - 3000, y0 - 3000, x1 + 3000, y1 + 3000
    r, k = 5, 10
    W, H = int((x1 - x0) / r) // k * k, int((y1 - y0) / r) // k * k
    m = rasterize(((g, 1) for g in b.geometry), out_shape=(H, W), transform=from_origin(x0, y1, r, r), dtype="uint8")
    frac = m.reshape(H // k, k, W // k, k).mean((1, 3))
    H2, W2 = frac.shape
    c = np.pad(np.cumsum(np.cumsum(np.pad(frac, 5), 0), 1), ((1, 0), (1, 0)))
    d = (c[10:10 + H2, 10:10 + W2] - c[:H2, 10:10 + W2] - c[10:10 + H2, :W2] + c[:H2, :W2]) / 100
    tr = from_origin(x0, y1, 50, 50)
    inreg = rasterize(((g, 1) for g in reg.geometry), out_shape=(H2, W2), transform=tr, dtype="uint8")
    prof = dict(driver="GTiff", width=W2, height=H2, count=2, dtype="float32", crs="EPSG:25832",
                transform=tr, compress="deflate")
    with rasterio.open(DENSITY_TIF, "w", **prof) as o:
        o.write(d.astype("float32"), 1); o.write(inreg.astype("float32"), 2)


def building_density(S):
    """Share of gebaeude_kr building area in a 500 m window at the window centre."""
    from pyproj import Transformer
    if not DENSITY_TIF.exists():
        make_density_raster()
    t = Transformer.from_crs(3857, 25832, always_xy=True)
    with rasterio.open(DENSITY_TIF) as s:
        return [round(float(v[0]), 3) for v in s.sample([t.transform(a, b) for a, b in zip(S.cx, S.cy)])]


def month_class_counts(r, months):
    """Approximate D0 class counts per site (overrides and neighbours not applied)."""
    if r.source == "thesis":
        return pd.Series(dict(pos=r.n_pos, neg=0))
    f, l = ym(r.first_labeled), ym(r.last_labeled)
    neg = sum(1 for m in months if (ym(m) < f - 1 or ym(m) > l + 1))
    return pd.Series(dict(pos=r.n_pos, neg=neg))


def propose_split(S, rng):
    G = S.groupby("group")
    pool = {g: ("train" if d.no_valtest.any() else "val" if d.bad_test.any() else "testval") for g, d in G}
    S["pool"] = S.group.map(pool)
    strata = ["dens_cls", "size_cls", "year_cls"]

    def score(sel, ref):
        if len(sel) == 0:
            return 9
        return sum(np.abs(sel[c].value_counts(normalize=True).reindex(ref[c].unique(), fill_value=0)
                          - ref[c].value_counts(normalize=True)).sum() for c in strata)

    def draw(groups, target, ref, n_iter=50000):
        sizes = S.groupby("group").size()
        best, bs = None, 99
        for _ in range(n_iter):
            g = rng.permutation(groups); tot = 0; pick = []
            for k in g:
                if tot + sizes[k] <= target + 1:
                    pick.append(k); tot += sizes[k]
                if tot >= target:
                    break
            if abs(tot - target) > 1:
                continue
            sc = score(S[S.group.isin(pick)], ref)
            if sc < bs:
                best, bs = pick, sc
        return best, bs

    tv = S[S.pool == "testval"]
    test_g, ts = draw(sorted(tv.group.unique()), TEST_TARGET, tv)
    vpool = S[S.pool.isin(["testval", "val"]) & ~S.group.isin(test_g)]
    val_g, vs = draw(sorted(vpool.group.unique()), VAL_TARGET, S[S.pool != "train"])
    S["split"] = np.where(S.group.isin(test_g), "test", np.where(S.group.isin(val_g), "val", "train"))
    return S, ts, vs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--save-split", action="store_true")
    ap.add_argument("--redraw", action="store_true", help="draw a new split instead of keeping the proposal")
    a = ap.parse_args()
    prop = REVIEW / "split_proposal.csv"
    if a.save_split:
        P = pd.read_csv(prop)
        P[["site", "source", "site_id", "group", "split"]].to_csv(GPKG / "ap2_split.csv", index=False)
        print("saved", GPKG / "ap2_split.csv", P.split.value_counts().to_dict())
        return

    REVIEW.mkdir(parents=True, exist_ok=True)
    months = archive_months()
    S = site_table()
    S["group"] = proximity_groups(S)
    S["building_density_500m"] = building_density(S)
    polys = load_polygons()
    S["n_pos"] = S.site.map(polys[polys.month.isin(months)].groupby("site").month.nunique()).fillna(0).astype(int)
    S[["pos_months", "neg_months"]] = S.apply(lambda r: month_class_counts(r, months), axis=1).values

    S[["site", "source", "site_id", "first_labeled", "last_labeled", "n_labeled_months", "ref_month_rule",
       "ref_month", "has_clean_ref", "no_ref_reason", "ref_visual_ok", "ref_note", "labeled_at_ref_in_window"]] \
        .to_csv(GPKG / "ap2_reference_months.csv", index=False)
    S[["site", "source", "site_id", "group", "win_col0", "win_row0", "extent_px", "area_ha",
       "building_density_500m"]].to_csv(GPKG / "ap2_proximity_groups.csv", index=False)

    # split proposal (D6, option (a) of 2026-12-14: groups with a no-reference site go to train)
    S["bad_test"] = (S.source == "thesis") | S.site.isin(OVERLAP_THESIS)
    S["no_valtest"] = ~S.has_clean_ref
    S["no_valtest"] = S.group.map(S.groupby("group").no_valtest.any())
    S["dens_cls"] = pd.cut(S.building_density_500m, [-1, 0.095, 0.18, 9], labels=["rural", "mixed", "urban"])
    S["size_cls"] = pd.qcut(S.area_ha, 3, labels=["small", "medium", "large"])
    S["year_cls"] = pd.cut(S.first_labeled.str[:4].astype(int), [0, 2021, 2023, 9999],
                           labels=["2020-21", "2022-23", "2024-26"])
    S, ts, vs = propose_split(S, np.random.default_rng(SEED))
    if prop.exists() and not a.redraw:
        # keep the reviewed proposal; only (1) groups that became train-only and (2) new sites go to train
        prev = pd.read_csv(prop).set_index("site").split
        drawn = S.split.copy()
        S["split"] = [prev.get(k, "train") for k in S.site]
        S.loc[S.pool == "train", "split"] = "train"
        for k, a_, b_ in zip(S.site, S.site.map(prev), S.split):
            if a_ != b_:
                print(f"split change: {k} {a_} -> {b_}")
        ts = vs = float("nan")
    cols = ["site", "source", "site_id", "group", "pool", "split", "first_labeled", "last_labeled", "ref_month",
            "dens_cls", "size_cls", "year_cls", "building_density_500m", "area_ha", "pos_months", "neg_months"]
    S[cols].sort_values(["split", "group", "site_id"]).to_csv(prop, index=False)

    lines = [f"Split proposal (seed {SEED}); stratification score test {ts:.2f}, val {vs:.2f} (0 = identical shares)", ""]
    lines.append(S.groupby("split").agg(sites=("site", "size"), groups=("group", "nunique"),
                                        thesis=("source", lambda x: (x == "thesis").sum()),
                                        pos_months=("pos_months", "sum"), neg_months=("neg_months", "sum")).to_string())
    for c in ["dens_cls", "size_cls", "year_cls"]:
        lines += ["", pd.crosstab(S.split, S[c]).to_string()]
    for sp in ["test", "val"]:
        lines += ["", f"{sp}: " + ", ".join(f"[{g}] " + " ".join(d.site) for g, d in S[S.split == sp].groupby("group"))]
    txt = "\n".join(lines)
    (REVIEW / "split_proposal_summary.txt").write_text(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
