import pandas as pd
import geopandas as gpd
from shapely.geometry import box

from config import BASEMAPS_API_URL
from download_quads import create_session


def paginated_get(session, url, item_key, **kwargs):
    while True:
        rv = session.get(url, **kwargs)
        rv.raise_for_status()
        page = rv.json()

        for item in page[item_key]:
            yield item

        if '_next' in page['_links']:
            url = page['_links']['_next']
        else:
            break

def get_mosaics_for_aoi(
    bbox,
    start_date,
    end_date,
    api_key: str,
    name_prefix: str = "ps_",
    save_path: str | None = None,
) -> pd.DataFrame:
    """
    Fetch Planet mosaics, filter by prefix and time overlap,
    and return a reference table with:
    mosaic_id, name, time_start, time_end, year_month.

    Args:
        name_prefix: Filters mosaics to a specific Planet product by matching
            the start of the mosaic name. This determines which dataset is
            downloaded throughout the pipeline. Must match your Planet
            subscription tier. Example values:
              - "ps_monthly_sen2_normalized_analytic_8b_sr_subscription"
                → 8-band SR monthly mosaics (required by this project's U-Net)
              - "ps_monthly_analytic_msrgb_subscription"
                → 3-band RGB monthly mosaics (incompatible with 8-band model)
            Use a prefix that is long enough to uniquely identify the product
            (e.g. "ps_monthly" matches multiple tiers; be more specific if
            your account has access to more than one monthly product).
    """
    session = create_session(api_key)

    url = f"{BASEMAPS_API_URL}/mosaics"

    mosaics = list(paginated_get(session, url, item_key="mosaics"))

    if not mosaics:
        df_empty = pd.DataFrame(columns=["mosaic_id", "name", "time_start", "time_end", "year_month"])
        if save_path is not None:
            df_empty.to_csv(save_path, index=False)
        return df_empty

    records = []
    for m in mosaics:
        records.append({
            "mosaic_id": m.get("id"),
            "name": m.get("name"),
            "time_start": m.get("first_acquired"),
            "time_end":   m.get("last_acquired"),
        })

    df = pd.DataFrame(records)
    if df.empty:
        if save_path is not None:
            df.to_csv(save_path, index=False)
        return df

    df = df[df["name"].str.startswith(name_prefix)].copy()

    df["time_start"] = pd.to_datetime(df["time_start"]).dt.tz_localize(None)
    df["time_end"]   = pd.to_datetime(df["time_end"]).dt.tz_localize(None)

    mask = (df["time_end"] >= start_date) & (df["time_start"] <= end_date)

    df = df[mask].copy()

    df["year_month"] = df["time_start"].dt.strftime("%Y-%m")

    if save_path is not None:
        df.to_csv(save_path, index=False)

    return df


def get_quads_for_aoi(
    bbox,
    mosaic_id: str,
    api_key: str,
    buffer_deg: float = 0.0,
) -> gpd.GeoDataFrame:
    """
    Fetch all quads covering a fixed AOI bbox for a single mosaic
    (full-coverage pretraining use case, as opposed to per-point/per-site
    lookup). Returns a GeoDataFrame with mosaic_id, quad_id, geometry
    (EPSG:4326).

    Args:
        bbox: (minx, miny, maxx, maxy) in EPSG:4326 degrees.
        mosaic_id: single mosaic to query (one call per month/mosaic —
            loop over mosaic_id values from get_mosaics_for_aoi for a
            date range).
    """
    session = create_session(api_key)

    minx, miny, maxx, maxy = bbox
    minx -= buffer_deg
    miny -= buffer_deg
    maxx += buffer_deg
    maxy += buffer_deg

    bbox_str = f"{minx},{miny},{maxx},{maxy}"

    url = f"{BASEMAPS_API_URL}/mosaics/{mosaic_id}/quads"
    params = {"bbox": bbox_str}

    records = []
    for q in paginated_get(session, url, item_key="items", params=params):
        qid = q.get("id")
        qbbox = q.get("bbox", None)
        if not qbbox:
            continue

        qminx, qminy, qmaxx, qmaxy = qbbox
        geom = box(qminx, qminy, qmaxx, qmaxy)

        records.append({
            "mosaic_id": mosaic_id,
            "quad_id": qid,
            "geometry": geom,
        })

    if not records:
        return gpd.GeoDataFrame(columns=["mosaic_id", "quad_id", "geometry"], crs="EPSG:4326")

    quads_gdf = gpd.GeoDataFrame(records, geometry="geometry", crs="EPSG:4326")
    quads_gdf = quads_gdf.drop_duplicates(subset=["mosaic_id", "quad_id"])

    return quads_gdf


def filter_quads_by_aoi(
    quads_gdf: gpd.GeoDataFrame,
    aoi_gdf: gpd.GeoDataFrame,
    buffer_m: float = 2000,
    metric_crs: str = "EPSG:25832",
) -> gpd.GeoDataFrame:
    """
    Keep only quads intersecting the true AOI polygon (e.g. basisdlm_bundesland
    from the BW WFS), buffered by buffer_m, instead of the full bbox superset
    returned by get_quads_for_aoi. The buffer accounts for full-coverage fixed
    tiling downstream (M1.5): a tile only needs to touch the AOI to require full
    pixel coverage, so the margin should be >= one tile footprint, not half.

    Args:
        quads_gdf: output of get_quads_for_aoi (any CRS).
        aoi_gdf: the true AOI polygon(s), any CRS.
        buffer_m: buffer distance in meters, applied in metric_crs.
        metric_crs: projected CRS used to compute the buffer (default: this
            project's working CRS, EPSG:25832 — see m1.1-schema-exploration-notes.md).
    """
    aoi_buffered = aoi_gdf.geometry.to_crs(metric_crs).buffer(buffer_m).to_crs(quads_gdf.crs)
    aoi_union = aoi_buffered.union_all()

    mask = quads_gdf.intersects(aoi_union)
    return quads_gdf[mask].copy()
