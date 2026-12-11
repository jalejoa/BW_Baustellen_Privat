"""
M1.3 — Planet PlanetScope monthly basemap access / test download.

Chains the acquisition steps: list mosaics -> list quads over a bbox superset
-> filter down to the true AOI polygon -> download.

AOI defaults to `basisdlm_bundesland` (all of Baden-Wurttemberg, from
data/geopackages/roads_gw.gpkg) -- download is intentionally decoupled from
the M1.2 pilot area (regionkarlsruhe): acquire the imagery once for the whole
state now, restrict to the pilot region later at the tiling/training step
(M1.5), so scaling to full BW doesn't require re-downloading.

`--name-prefix` and `--start-date`/`--end-date` are required/provisional on
purpose: the exact product tier and date range are still open questions with
Michael (see docs/phase-1/m1.1-questions-for-michael.md and Fase 0 blockers
in plan_baulanderschliessung.md) -- this script does not assume an answer.
"""
import argparse
from datetime import date, timedelta

import geopandas as gpd

from config import PLANET_API_KEY, DATA_PLANET, DATA_QUADS, PROJECT_ROOT
from mosaics import get_mosaics_for_aoi, get_quads_for_aoi, filter_quads_by_aoi
from download_quads import download_quads_for_list

GPKG_PATH = PROJECT_ROOT / "data" / "geopackages" / "roads_gw.gpkg"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--name-prefix", required=True,
        help="Planet mosaic name prefix for your subscription tier, e.g. "
             "'ps_monthly_sen2_normalized_analytic_8b_sr_subscription' (8-band SR). "
             "Must be confirmed against your actual Planet account -- no default.",
    )
    parser.add_argument(
        "--aoi-layer", default="basisdlm_bundesland",
        help="Layer in roads_gw.gpkg to use as the true AOI (default: basisdlm_bundesland).",
    )
    parser.add_argument(
        "--start-date", default=(date.today() - timedelta(days=730)).isoformat(),
        help="ISO date. Default: 24 months ago -- provisional, not yet confirmed with Michael.",
    )
    parser.add_argument(
        "--end-date", default=date.today().isoformat(),
        help="ISO date. Default: today.",
    )
    parser.add_argument("--buffer-m", type=float, default=2000)
    parser.add_argument(
        "--max-quads", type=int, default=1,
        help="Cap on quads to download (default: 1, for the M1.3 test-scene check). "
             "Pass 0 for no cap (download every quad that passes the AOI filter).",
    )
    parser.add_argument(
        "--year-month", default=None,
        help="Pin the mosaic to a specific 'YYYY_MM' (e.g. 2026_07) instead of "
             "picking the most recent match -- makes the run reproducible regardless "
             "of when it's re-run.",
    )
    args = parser.parse_args()

    DATA_PLANET.mkdir(parents=True, exist_ok=True)

    aoi_gdf = gpd.read_file(GPKG_PATH, layer=args.aoi_layer)
    aoi_bbox_4326 = tuple(aoi_gdf.to_crs(4326).total_bounds)

    print(f"AOI layer: {args.aoi_layer} ({len(aoi_gdf)} feature(s)), bbox (4326): {aoi_bbox_4326}")

    mosaics_df = get_mosaics_for_aoi(
        bbox=aoi_bbox_4326,
        start_date=args.start_date,
        end_date=args.end_date,
        api_key=PLANET_API_KEY,
        name_prefix=args.name_prefix,
        save_path=str(DATA_PLANET / "mosaics_index.csv"),
    )
    print(f"{len(mosaics_df)} mosaic(s) matched name_prefix + date range.")
    if mosaics_df.empty:
        print("No mosaics found -- check --name-prefix and date range. Stopping.")
        return

    if args.year_month is not None:
        target_ym = args.year_month.replace("_", "-")
        matches = mosaics_df[mosaics_df["year_month"] == target_ym]
        if matches.empty:
            print(f"No mosaic found for year_month={target_ym!r}. Available: "
                  f"{sorted(mosaics_df['year_month'].unique())}. Stopping.")
            return
        latest = matches.iloc[0]
        print(f"Using pinned mosaic: {latest['name']} ({latest['mosaic_id']}, {latest['year_month']})")
    else:
        latest = mosaics_df.sort_values("time_end").iloc[-1]
        print(f"Using most recent mosaic: {latest['name']} ({latest['mosaic_id']}, {latest['year_month']})")

    quads_gdf = get_quads_for_aoi(
        bbox=aoi_bbox_4326,
        mosaic_id=latest["mosaic_id"],
        api_key=PLANET_API_KEY,
    )
    print(f"{len(quads_gdf)} quad(s) in bbox superset.")

    quads_gdf = filter_quads_by_aoi(quads_gdf, aoi_gdf, buffer_m=args.buffer_m)
    print(f"{len(quads_gdf)} quad(s) after filtering to AOI + {args.buffer_m:.0f} m buffer.")

    if quads_gdf.empty:
        print("No quads left after AOI filter. Stopping.")
        return

    quads_df = quads_gdf.drop(columns="geometry").copy()
    quads_df["year_month"] = latest["year_month"]

    logs = download_quads_for_list(
        quads_df=quads_df,
        api_key=PLANET_API_KEY,
        base_dir=DATA_QUADS,
        max_quads=(None if args.max_quads == 0 else args.max_quads),
    )
    print(logs)


if __name__ == "__main__":
    main()
