"""
Stage 1 of the pretraining dataset pipeline (see M1.0 audit row 3):
assemble downloaded Planet quads into a GDAL VRT (virtual mosaic, no pixels
rewritten) and record the resulting grid (CRS, transform, width/height).

Pure raster step -- no dependency on the road vector data, so it can run
ahead of the M1.1 taxonomy/breite decisions that block mask rasterization
(Stage 2) and tile cropping (Stage 3). See docs/phase-1/m1.3-planetscope-access.md
and the pause note in jaar-road-detection-status memory.

Adapted from build_pretrain_dataset.py's build_vrt() in the thesis repo
(construction-detection) -- copied near-verbatim (M1.0 verdict: reuse as-is,
base pattern), only the config import and CLI defaults changed.
"""
import argparse
import json
import subprocess
from pathlib import Path
from typing import Optional

import rasterio
from rasterio.warp import transform_bounds

from config import DATA_MOSAICS


def build_vrt(
    quads_dir: Path,
    out_vrt: Path,
    out_grid_json: Path,
    *,
    epsg: Optional[int] = None,
    res: Optional[float] = None,
) -> dict:
    """
    Assembles Planet quads into a GDAL VRT (no physical mosaic written).
    Uses osgeo.gdal.BuildVRT with fallback to gdalbuildvrt CLI.
    Returns grid dict compatible with a future rasterize_mask()/tile_dataset().

    Parameters
    ----------
    quads_dir : Path
        Directory containing Planet .tif quad files (flat, one mosaic's worth --
        e.g. data/planet/quads/<year_month>/<mosaic_id>/).
    out_vrt : Path
        Output VRT path.
    out_grid_json : Path
        Output grid JSON path.
    epsg : int | None
        Target CRS as EPSG code. None = use native quad CRS (3857 for Planet
        basemap quads, confirmed in the M1.3 test scene -- default kept native
        since reprojection direction (raster vs. ATKIS vector) isn't decided yet).
    res : float | None
        Target pixel resolution in metres. None = use native quad resolution.

    Returns
    -------
    dict
        Grid dictionary (epsg, transform, width, height, bounds, res,
        template_raster).
    """
    paths = sorted(quads_dir.glob("*.tif"))
    if not paths:
        raise FileNotFoundError(f"No .tif files found in: {quads_dir}")

    print(f"[vrt] Found {len(paths)} quads in {quads_dir}")

    # Read native CRS and resolution from the first quad
    with rasterio.open(paths[0]) as ref:
        native_crs = ref.crs
        native_res = ref.res[0]  # assume square pixels

    target_epsg = epsg if epsg is not None else int(native_crs.to_epsg())
    target_res  = res  if res  is not None else native_res
    dst_crs = rasterio.crs.CRS.from_epsg(target_epsg)

    # Compute unified bounds across all quads in target CRS
    all_bounds = []
    for p in paths:
        with rasterio.open(p) as src:
            left, bottom, right, top = transform_bounds(
                src.crs, dst_crs, *src.bounds, densify_pts=21
            )
            all_bounds.append((left, bottom, right, top))

    g_left   = min(b[0] for b in all_bounds)
    g_bottom = min(b[1] for b in all_bounds)
    g_right  = max(b[2] for b in all_bounds)
    g_top    = max(b[3] for b in all_bounds)

    out_vrt.parent.mkdir(parents=True, exist_ok=True)
    file_list = [str(p) for p in paths]

    # Build VRT -- try Python binding first, fall back to CLI
    _build_vrt_gdal(file_list, out_vrt, target_epsg, target_res)

    # Read back the VRT to get authoritative grid metadata
    with rasterio.open(out_vrt) as vrt:
        vrt_tr = vrt.transform
        vrt_w  = vrt.width
        vrt_h  = vrt.height

    grid = {
        "epsg": target_epsg,
        "transform": list(vrt_tr),
        "width": vrt_w,
        "height": vrt_h,
        "bounds": [g_left, g_bottom, g_right, g_top],
        "res": target_res,
        "template_raster": str(out_vrt),
    }
    out_grid_json.parent.mkdir(parents=True, exist_ok=True)
    out_grid_json.write_text(json.dumps(grid, indent=2), encoding="utf-8")

    print(f"[vrt] Written: {out_vrt}  ({vrt_w}x{vrt_h} px)")
    print(f"[vrt] Grid JSON: {out_grid_json}")
    return grid


def _build_vrt_gdal(
    file_list: list[str],
    out_vrt: Path,
    epsg: int,
    res: float,
) -> None:
    """Try osgeo.gdal.BuildVRT; fall back to gdalbuildvrt CLI."""
    srs = f"EPSG:{epsg}"
    try:
        from osgeo import gdal  # type: ignore
        opts = gdal.BuildVRTOptions(
            outputSRS=srs,
            xRes=res,
            yRes=res,
            separate=False,
        )
        ds = gdal.BuildVRT(str(out_vrt), file_list, options=opts)
        if ds is None:
            raise RuntimeError("gdal.BuildVRT returned None")
        ds.FlushCache()
        ds = None
        print("[vrt] Built via osgeo.gdal.BuildVRT")
    except ImportError:
        _build_vrt_cli(file_list, out_vrt, srs, res)


def _build_vrt_cli(
    file_list: list[str],
    out_vrt: Path,
    srs: str,
    res: float,
) -> None:
    """Fallback: call gdalbuildvrt as a subprocess."""
    cmd = [
        "gdalbuildvrt",
        "-a_srs", srs,
        "-tr", str(res), str(res),
        str(out_vrt),
        *file_list,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"gdalbuildvrt failed (rc={result.returncode}):\n{result.stderr}"
        )
    print("[vrt] Built via gdalbuildvrt CLI")


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Build a VRT mosaic from downloaded Planet quads.")
    ap.add_argument("--quads_dir", type=Path, required=True,
                     help="Directory with one mosaic's Planet .tif quads, e.g. "
                          "data/planet/quads/2026_07/<mosaic_id>/")
    ap.add_argument("--year_month", type=str, required=True,
                     help="Used to name the output, e.g. 2026_07")
    ap.add_argument("--epsg", type=int, default=None,
                     help="Target CRS (default: native quad CRS, no reprojection)")
    ap.add_argument("--res", type=float, default=None,
                     help="Pixel resolution in metres (default: native)")
    return ap.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    out_dir = DATA_MOSAICS / args.year_month
    build_vrt(
        quads_dir=args.quads_dir,
        out_vrt=out_dir / "mosaic.vrt",
        out_grid_json=out_dir / "mosaic.grid.json",
        epsg=args.epsg,
        res=args.res,
    )
