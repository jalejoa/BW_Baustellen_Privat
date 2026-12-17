"""AP2 Day 0: general and hard negatives (docs/AP2_PLAN.md D0, A5) + their contact sheets.

usage:
  ap2_negatives.py sample                  random points (3 strata x 30) + discarded sites 20/29/31/32/42
  ap2_negatives.py add-author FILE [CRS]   author's hard-negative points (gpkg/csv with x,y); default CRS 25832
  ap2_negatives.py apply-review [JSON]      author's review -> gpkg (review, months, months_removed);
                                           reads data/reviews/review_negatives.csv and
                                           data/reviews/negatives_months_removed.json (or the JSON file given)
  ap2_negatives.py resample [NEG_ID ...]    replace discarded random points (NEG_ID: windows with a new site)
  ap2_negatives.py shift NEG_ID DCOL DROW   move a window (px), e.g. off a neighbouring site window
  ap2_negatives.py assign SPLIT REASON ID.. fix the split of some negative points by hand
  ap2_negatives.py sheets [NEG_ID ...]     contact sheets (6 months side by side, 384 px window)

Rules: building density = share of gebaeude_kr area in a 500 m window (ap2_day0.make_density_raster);
strata open < 0.02 <= peri-urban < 0.15 <= dense urban; 384 px macro window that must not overlap
any site's 512 px window (Chebyshev centre distance >= 448 px), nor another negative window
(>= 384 px), and must lie inside the pilot region; 6 Apr–Sep months in 6 different years 2020–2026.
Output: data/geopackages/ap2_negatives.gpkg (layer negatives, EPSG:3857),
        /data/site_crops/_review_day0/negatives/neg_XXX.png (sheets),
        data/reviews/review_negatives.csv + negatives_months_removed.json (the author's decisions)
"""
import sys
from concurrent.futures import ProcessPoolExecutor

import geopandas as gpd
import matplotlib
import numpy as np
import pandas as pd
import rasterio
from shapely.geometry import Point

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from ap2_day0 import (DENSITY_TIF, GPKG, GRID_REF_MONTH, MOSAICS, RES, REVIEW, REVIEWS, WIN,  # noqa: E402
                      archive_months, make_density_raster)
from ap2_review_sheets import read_rgb, stretch_params, to_img  # noqa: E402

NWIN = 384
SEP_SITE = WIN // 2 + NWIN // 2        # 448 px: no overlap with a site window
STRATA = [("open", 0.0, 0.02), ("peri-urban", 0.02, 0.15), ("dense urban", 0.15, 9.0)]
N_PER_STRATUM, N_MONTHS = 30, 6
DISCARDED = [20, 29, 31, 32, 42]
SEED = 20261214
OUT_GPKG = GPKG / "ap2_negatives.gpkg"
OUT_DIR = REVIEW / "negatives"                    # sheets
REVIEW_CSV = REVIEWS / "review_negatives.csv"     # decision per point (ok / discard, note)
REMOVED_JSON = REVIEWS / "negatives_months_removed.json"   # {"<neg_id>": [months], "discard": [ids]}


def grid():
    with rasterio.open(MOSAICS / GRID_REF_MONTH / "mosaic.vrt") as s:
        return s.transform


def site_centres_px():
    """Window centres (grid px) of the 78 sites + discarded sites + every thesis site (all of BW)."""
    P = pd.read_csv(GPKG / "ap2_proximity_groups.csv")
    c = [np.c_[P.win_col0 + WIN // 2, P.win_row0 + WIN // 2]]
    inv = ~grid()
    th = gpd.read_file(GPKG / "labels.gpkg", layer="labels_masterthesis").to_crs(3857).dissolve("order")
    b = th.geometry.bounds
    c.append(np.array([inv * xy for xy in zip((b.minx + b.maxx) / 2, (b.miny + b.maxy) / 2)]))
    st = gpd.read_file(GPKG / "sites.gpkg", layer="sites").to_crs(3857)
    c.append(np.array([inv * (p.x, p.y) for p in st.geometry]))
    return np.vstack(c), P


def pick_months(rng):
    by_year = {}
    for m in archive_months():
        if 4 <= int(m[5:7]) <= 9:
            by_year.setdefault(m[:4], []).append(m)
    years = sorted(rng.choice(sorted(by_year), N_MONTHS, replace=False))
    return ",".join(str(rng.choice(by_year[y])) for y in years)


def overlapping_sites(col, row, P):
    d = np.maximum(np.abs(P.win_col0 + WIN // 2 - col), np.abs(P.win_row0 + WIN // 2 - row))
    return " ".join(P.site[d < SEP_SITE])


def candidates(extra_centres=()):
    """Grid px of 50 m density cells usable as a negative centre, and their density."""
    if not DENSITY_TIF.exists():
        make_density_raster()
    T = grid(); inv = ~T
    centres, P = site_centres_px()
    reg = gpd.read_file(GPKG / "roads_gw.gpkg", layer="regionkarlsruhe").to_crs(3857).union_all()
    inner = reg.buffer(-NWIN / 2 * RES * 1.42)       # whole 384 px window inside the region
    with rasterio.open(DENSITY_TIF) as s:
        d, inreg, dt = s.read(1), s.read(2), s.transform
    rr, cc = np.where(inreg == 1)
    xs, ys = rasterio.transform.xy(dt, rr, cc)
    pts = gpd.GeoSeries(gpd.points_from_xy(xs, ys), crs=25832).to_crs(3857)
    px = np.array([inv * (p.x, p.y) for p in pts])
    ok = pts.within(inner).values
    for c in list(centres) + list(extra_centres):
        ok &= np.maximum(np.abs(px[:, 0] - c[0]), np.abs(px[:, 1] - c[1])) >= SEP_SITE
    return px, d[rr, cc], ok, P, T


def draw_stratum(name, n_want, px, dens, ok, taken, rng):
    lo, hi = {s[0]: s[1:] for s in STRATA}[name]
    cand = np.where(ok & (dens >= lo) & (dens < hi))[0]
    print(f"{name}: {len(cand)} candidate cells (50 m)")
    rows = []
    for i in rng.permutation(cand):
        c, r = px[i]
        if any(max(abs(c - a), abs(r - b)) < NWIN for a, b in taken):
            continue
        rows.append(dict(kind="random", source_ref="", stratum=name, col=c, row=r)); taken.append((c, r))
        if len(rows) == n_want:
            break
    print(f"  sampled {len(rows)}")
    return rows


def sample():
    rng = np.random.default_rng(SEED)
    px, dens, ok, P, T = candidates()
    inv = ~T
    rows, taken = [], []
    # hard negatives first: discarded sites (centred on the site point)
    st = gpd.read_file(GPKG / "sites.gpkg", layer="sites").to_crs(3857).set_index("point_id")
    for sid in DISCARDED:
        c, r = inv * (st.loc[sid].geometry.x, st.loc[sid].geometry.y)
        rows.append(dict(kind="hard_discarded", source_ref=f"site {sid}", stratum="", col=c, row=r))
        taken.append((c, r))
    for name, _, _ in STRATA:
        rows += draw_stratum(name, N_PER_STRATUM, px, dens, ok, taken, rng)
    write(rows, rng, P, T, append=False)


def apply_review(removed):
    """Copy the author's decisions (review_negatives.csv) into the gpkg: review = ok / discard,
    months minus the months with visible construction (kept in months_removed)."""
    g = gpd.read_file(OUT_GPKG, layer="negatives")
    rv = pd.read_csv(REVIEW_CSV, dtype=str).fillna("")
    rv["neg_id"] = rv.neg_id.astype(int)
    rv = rv.set_index("neg_id")
    g["months_all"] = g["months_all"].fillna(g.months) if "months_all" in g else g.months
    g["review"] = ["" if k not in rv.index or rv.loc[k, "decision"] == "" else
                   ("discard" if rv.loc[k, "decision"] in ("discard", "no") or k in removed.get("discard", [])
                    else "ok") for k in g.neg_id]
    g["review_note"] = [rv.loc[k, "note"] if k in rv.index else "" for k in g.neg_id]
    rem = {int(k): v for k, v in removed.items() if k != "discard"}
    g["months_removed"] = [",".join(rem.get(k, [])) for k in g.neg_id]
    g["months"] = [",".join(m for m in a.split(",") if m not in rem.get(k, [])) for k, a in zip(g.neg_id, g.months_all)]
    g.to_file(OUT_GPKG, layer="negatives", driver="GPKG")
    print(g.groupby(["stratum", "review"]).size().to_string())


def resample(pending_sites):
    """Replace discarded random points so that every stratum has N_PER_STRATUM kept points.
    pending_sites: extra site centres (grid px) not yet in the site tables, e.g. a new site."""
    g = gpd.read_file(OUT_GPKG, layer="negatives")
    rng = np.random.default_rng(SEED + int(g.neg_id.max()))
    px, dens, ok, P, T = candidates(pending_sites)
    taken = [(c + NWIN // 2, r + NWIN // 2) for c, r in zip(g.win_col0, g.win_row0)]
    rows = []
    for name, _, _ in STRATA:
        kept = ((g.kind == "random") & (g.stratum == name) & (g.review != "discard")).sum()
        if kept < N_PER_STRATUM:
            rows += draw_stratum(name, N_PER_STRATUM - kept, px, dens, ok, taken, rng)
    if rows:
        write(rows, rng, P, T, append=True)


def shift_window(neg_id, dcol, drow):
    """Move a negative window by (dcol, drow) px, e.g. so that a hard negative no longer overlaps a
    site window (it then needs no proximity group). Recomputes geometry and overlaps."""
    g = gpd.read_file(OUT_GPKG, layer="negatives")
    i = g.index[g.neg_id == int(neg_id)][0]
    T = grid(); _, P = site_centres_px()
    g.loc[i, "win_col0"] += int(dcol); g.loc[i, "win_row0"] += int(drow)
    c, r = g.loc[i, "win_col0"] + NWIN // 2, g.loc[i, "win_row0"] + NWIN // 2
    g.loc[i, "geometry"] = Point(*(T * (c, r)))
    g.loc[i, "overlaps_site_windows"] = overlapping_sites(c, r, P)
    g.to_file(OUT_GPKG, layer="negatives", driver="GPKG")
    print(g.loc[i, ["neg_id", "source_ref", "win_col0", "win_row0", "overlaps_site_windows"]].to_dict())


def assign_split(split, ids, why):
    """Fix the split of negative points by hand (split_fixed, split_note); the rest follow D6."""
    g = gpd.read_file(OUT_GPKG, layer="negatives")
    for c in ("split_fixed", "split_note"):
        if c not in g:
            g[c] = ""
    m = g.neg_id.isin([int(k) for k in ids])
    g.loc[m, "split_fixed"] = split; g.loc[m, "split_note"] = why
    g.to_file(OUT_GPKG, layer="negatives", driver="GPKG")
    print(g.loc[m, ["neg_id", "source_ref", "split_fixed", "overlaps_site_windows"]].to_string())


def split_points():
    """D6 for negative points: split_fixed wins; else the split of every site whose window the
    point overlaps (recomputed now); else random in the site proportions of ap2_split.csv,
    stratified by stratum (random points) or ATKIS type (author points). Discarded points: ''."""
    g = gpd.read_file(OUT_GPKG, layer="negatives")
    S = pd.read_csv(GPKG / "ap2_split.csv").set_index("site").split
    _, P = site_centres_px()
    g["overlaps_site_windows"] = [overlapping_sites(c + NWIN // 2, r + NWIN // 2, P)
                                  for c, r in zip(g.win_col0, g.win_row0)]
    share = S.value_counts(normalize=True).reindex(["train", "val", "test"])
    g["split"], g["split_rule"] = "", ""
    use = g.review.fillna("") != "discard"
    for i in g.index[use]:
        fixed, ov = str(g.at[i, "split_fixed"] or ""), str(g.at[i, "overlaps_site_windows"] or "").split()
        if fixed and fixed != "nan":
            g.at[i, "split"], g.at[i, "split_rule"] = fixed, "fixed"
        elif ov:
            sp = {S[s] for s in ov if s in S}
            if len(sp) != 1:
                raise SystemExit(f"neg {g.at[i, 'neg_id']} overlaps sites in several splits: {ov}")
            g.at[i, "split"], g.at[i, "split_rule"] = sp.pop(), "overlap " + " ".join(ov)
    strat = np.where(g.kind == "random", g.stratum.fillna(""),
                     g.kind + ":" + g.source_ref.fillna("").str.extract(r"ATKIS (\w+):", expand=False).fillna(""))
    rng = np.random.default_rng(SEED + 7)
    for key in sorted(set(strat[use & (g.split == "")])):
        idx = g.index[use & (g.split == "") & (strat == key)].to_numpy()
        rng.shuffle(idx)
        q = share.values * len(idx)
        n = np.floor(q).astype(int)
        for j in np.argsort(-(q - n))[: len(idx) - n.sum()]:
            n[j] += 1
        lab = np.repeat(share.index.values, n)
        g.loc[idx, "split"], g.loc[idx, "split_rule"] = lab, "random " + key
    g.to_file(OUT_GPKG, layer="negatives", driver="GPKG")
    k = g[use]
    print("site shares:", share.round(3).to_dict())
    print(pd.crosstab([k.kind, k.stratum.fillna("")], k.split, margins=True).to_string())
    pm = k.assign(n=k.months.str.split(",").str.len()).pivot_table(index="kind", columns="split", values="n", aggfunc="sum", margins=True)
    print("point-months:\n" + pm.to_string())


def write(rows, rng, P, T, append):
    old = gpd.read_file(OUT_GPKG, layer="negatives") if append and OUT_GPKG.exists() else None
    start = 0 if old is None else int(old.neg_id.max())
    out = []
    for k, r in enumerate(rows, start + 1):
        col0, row0 = int(round(r["col"])) - NWIN // 2, int(round(r["row"])) - NWIN // 2
        x, y = T * (col0 + NWIN // 2, row0 + NWIN // 2)
        with rasterio.open(DENSITY_TIF) as s:
            from pyproj import Transformer
            dv = float(next(s.sample([Transformer.from_crs(3857, 25832, always_xy=True).transform(x, y)]))[0])
        out.append(dict(neg_id=k, kind=r["kind"], source_ref=r["source_ref"], stratum=r["stratum"],
                        building_density_500m=round(dv, 3), win_col0=col0, win_row0=row0,
                        months=r.get("months") or pick_months(rng), overlaps_site_windows=overlapping_sites(col0 + NWIN // 2, row0 + NWIN // 2, P),
                        geometry=Point(x, y)))
    g = gpd.GeoDataFrame(out, crs=3857)
    if old is not None:
        g = pd.concat([old, g], ignore_index=True)
    g.to_file(OUT_GPKG, layer="negatives", driver="GPKG")
    print(g.groupby(["kind", "stratum"]).size().to_string())
    print("overlapping a site window:", g[g.overlaps_site_windows != ""][["neg_id", "source_ref", "overlaps_site_windows"]].to_string())


def add_author(path, crs="25832"):
    """Append the author's hard negatives (gpkg, or csv with x, y). Optional columns: note
    (or type) -> source_ref; months (comma list) -> kept as given instead of drawn at random,
    e.g. the months already reviewed on the candidate sheets."""
    f = gpd.read_file(path) if not path.endswith(".csv") else None
    if f is None:
        t = pd.read_csv(path, dtype={"months": str})
        f = gpd.GeoDataFrame(t, geometry=gpd.points_from_xy(t.x, t.y), crs=int(crs))
    f = f.to_crs(3857)
    inv = ~grid(); _, P = site_centres_px()
    note = f["note"] if "note" in f else f.get("type", pd.Series([""] * len(f)))
    months = f["months"] if "months" in f else pd.Series([""] * len(f))
    rows = [dict(kind="hard_author", source_ref=str(n) if pd.notna(n) else "", stratum="", col=(inv * (p.x, p.y))[0],
                 row=(inv * (p.x, p.y))[1], months=m if isinstance(m, str) and m else None)
            for p, n, m in zip(f.geometry, note, months)]
    write(rows, np.random.default_rng(SEED + 1), P, grid(), append=True)


def sheet(r):
    months = r["months"].split(",")
    arrs = [read_rgb(m, r["win_col0"], r["win_row0"], NWIN) for m in months]
    lo, hi = stretch_params(arrs)
    fig, axs = plt.subplots(2, 3, figsize=(15, 10.6))
    for ax, m, a in zip(axs.flat, months, arrs):
        ax.imshow(to_img(a, lo, hi)); ax.set_title(m, fontsize=13); ax.axis("off")
    lab = r["stratum"] or r["source_ref"]
    fig.suptitle(f"neg {r['neg_id']:03d} — {r['kind']} — {lab} — density {r['building_density_500m']:.2f} — "
                 f"384 px ≈ 1.2 km — any construction in any month? → discard", fontsize=13)
    fig.tight_layout()
    fig.savefig(OUT_DIR / f"neg_{r['neg_id']:03d}.png", dpi=75); plt.close(fig)
    return r["neg_id"]


def sheets(only):
    g = gpd.read_file(OUT_GPKG, layer="negatives")
    if only:
        g = g[g.neg_id.isin([int(x) for x in only])]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(8) as ex:
        for k in ex.map(sheet, [r.to_dict() for _, r in g.drop(columns="geometry").iterrows()]):
            print(k, end=" ", flush=True)
    csv = REVIEW_CSV
    allg = gpd.read_file(OUT_GPKG, layer="negatives")
    rev = pd.read_csv(csv) if csv.exists() else pd.DataFrame(columns=["neg_id", "kind", "stratum", "decision", "note"])
    new = allg[~allg.neg_id.isin(rev.neg_id)][["neg_id", "kind", "stratum"]].assign(decision="", note="")
    pd.concat([rev, new], ignore_index=True).to_csv(csv, index=False)


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "sample":
        sample()
    elif cmd == "add-author":
        add_author(*args)
    elif cmd == "apply-review":      # optional: path of a JSON file; default REMOVED_JSON
        import json
        apply_review(json.loads(open(args[0] if args else REMOVED_JSON).read()))
    elif cmd == "resample":          # optional: NEG_ID of discarded points whose window holds a new site
        g = gpd.read_file(OUT_GPKG, layer="negatives").set_index("neg_id")
        resample([(g.loc[int(k), "win_col0"] + NWIN // 2, g.loc[int(k), "win_row0"] + NWIN // 2) for k in args])
    elif cmd == "shift":             # NEG_ID DCOL DROW
        shift_window(*args)
    elif cmd == "assign":            # SPLIT "REASON" NEG_ID ...
        assign_split(args[0], args[2:], args[1])
    elif cmd == "sheets":
        sheets(args)
    elif cmd == "split":             # D6 split of all kept negative points
        split_points()
