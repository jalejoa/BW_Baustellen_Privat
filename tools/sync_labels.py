"""Compare the labeling kit with the repository and, on request, copy the kit's edits into the repo.

usage:
  sync_labels.py            show the differences (nothing is written)
  sync_labels.py --apply    show them, then copy into the repo:
                              labels.gpkg  layer polygons_Karlsruhe  <- kit labels_merged.gpkg
                              sites.gpkg   layers sites, footprints  <- kit sites.gpkg
The thesis layer (labels_masterthesis) is only compared, never copied: the repo copy is the
reference (the kit lacks t247 2023_04 since before 2026-12-15).

Close QGIS first: an open project keeps edits in the -wal file. The repo side can be undone with
git (git checkout -- data/geopackages/labels.gpkg data/geopackages/sites.gpkg).
Run with /home/ayala/masterthesis/venv/bin/python from the repository root.
"""
import sys
from collections import Counter
from pathlib import Path

import geopandas as gpd
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
KIT = Path("/data/site_crops")
KIT_LABELS, KIT_SITES = KIT / "labels_merged.gpkg", KIT / "sites.gpkg"
REPO_LABELS, REPO_SITES = REPO / "data/geopackages/labels.gpkg", REPO / "data/geopackages/sites.gpkg"


def month(v):
    s = str(v)
    return s[:7].replace("-", "_") if "-" in s[:7] else s[:7]


def poly_keys(g, site_col, month_col):
    """Multiset of (site, month, geometry) with geometries normalised and rounded to 1 cm."""
    wkt = g.geometry.normalize().to_wkt(rounding_precision=2)
    return Counter(zip(g[site_col].astype(int), g[month_col].map(month), wkt))


def compare_polygons(layer, site_col, month_col):
    a = gpd.read_file(REPO_LABELS, layer=layer)
    b = gpd.read_file(KIT_LABELS, layer=layer)
    ka, kb = poly_keys(a, site_col, month_col), poly_keys(b, site_col, month_col)
    only_repo, only_kit = ka - kb, kb - ka
    # a polygon that changed shape shows up on both sides with the same (site, month)
    rep = Counter((s, m) for s, m, _ in only_repo.elements())
    kit = Counter((s, m) for s, m, _ in only_kit.elements())
    changed = rep & kit
    removed, added = rep - changed, kit - changed
    print(f"\n[{layer}] repo {len(a)} polygons, kit {len(b)}")
    for name, c in (("added in kit", added), ("removed in kit", removed), ("reshaped in kit", changed)):
        if c:
            by_site = {}
            for (s, m), n in sorted(c.items()):
                by_site.setdefault(s, []).append(m + (f" x{n}" if n > 1 else ""))
            print(f"  {name}: " + "; ".join(f"site {s}: {', '.join(ms)}" for s, ms in by_site.items()))
    if not (added or removed or changed):
        print("  no differences")
    return bool(added or removed or changed)


def compare_sites(layer):
    a = gpd.read_file(REPO_SITES, layer=layer).set_index("point_id")
    b = gpd.read_file(KIT_SITES, layer=layer).set_index("point_id")
    print(f"\n[sites.gpkg / {layer}] repo {len(a)}, kit {len(b)}")
    diff = False
    for s in sorted(set(b.index) - set(a.index)):
        print(f"  new site in kit: {s}"); diff = True
    for s in sorted(set(a.index) - set(b.index)):
        print(f"  site missing in kit: {s}"); diff = True
    cols = [c for c in a.columns if c != "geometry" and c in b.columns]
    for s in sorted(set(a.index) & set(b.index)):
        ch = [f"{c}: {a.at[s, c]!r} -> {b.at[s, c]!r}" for c in cols
              if str(a.at[s, c]) != str(b.at[s, c]) and not (pd.isna(a.at[s, c]) and pd.isna(b.at[s, c]))]
        if a.at[s, "geometry"].distance(b.at[s, "geometry"]) > 0.01 or \
                not a.at[s, "geometry"].equals_exact(b.at[s, "geometry"], 0.01):
            ch.append("geometry moved/changed")
        if ch:
            print(f"  site {s}: " + "; ".join(ch)); diff = True
    if set(a.columns) != set(b.columns):
        print(f"  columns differ: repo {sorted(a.columns)} kit {sorted(b.columns)}"); diff = True
    if not diff:
        print("  no differences")
    return diff


def main():
    apply = "--apply" in sys.argv[1:]
    for f in (KIT_LABELS, KIT_SITES):
        if Path(str(f) + "-wal").exists():
            print(f"WARNING: {f.name}-wal exists: QGIS may be open with unsaved edits. Close QGIS first.")
    d_k = compare_polygons("polygons_Karlsruhe", "point_id", "month")
    compare_polygons("labels_masterthesis", "order", "label_date")       # report only
    d_s = compare_sites("sites") | compare_sites("footprints")
    if not apply:
        print("\nDry run: nothing written. Re-run with --apply to copy polygons_Karlsruhe and sites.gpkg.")
        return
    if d_k:
        gpd.read_file(KIT_LABELS, layer="polygons_Karlsruhe").to_file(
            REPO_LABELS, layer="polygons_Karlsruhe", driver="GPKG")
        print("copied polygons_Karlsruhe -> data/geopackages/labels.gpkg")
    if d_s:
        for layer in ("sites", "footprints"):
            gpd.read_file(KIT_SITES, layer=layer).to_file(REPO_SITES, layer=layer, driver="GPKG")
        print("copied sites, footprints -> data/geopackages/sites.gpkg")
    if not (d_k or d_s):
        print("nothing to copy")
    else:
        print("check with: git diff --stat data/geopackages/")


if __name__ == "__main__":
    main()
