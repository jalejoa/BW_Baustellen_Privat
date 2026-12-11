"""
Generic OGC WCS 2.0.1 coverage downloader, clipped to an AOI bbox.

Not tied to a specific service: pass --base-url to point it at any
WCS 2.0.1 endpoint (e.g. the different LGL-BW WCS services), pick a subset
of coverages by 1-based index range (--start/--end) instead of always
downloading every CoverageId, and clip each one to an AOI polygon's bbox
via GetCoverage trim subsetting.

Axis order assumption: the AOI bbox (minx, miny, maxx, maxy) is passed to
the WCS subset in the same order as the coverage's own axisLabels (as
reported by DescribeCoverage's gml:boundedBy), i.e. first label <-> x/easting,
second label <-> y/northing. Holds for the LGL-BW services checked so far
(axisLabels="E N"); a service publishing a reversed axis order would need
this assumption revisited.
"""
import argparse
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import geopandas as gpd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import PROJECT_ROOT

WCS_VERSION = "2.0.1"

NS = {
    "wcs": "http://www.opengis.net/wcs/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
}


def create_session() -> requests.Session:
    """
    Create a requests.Session with retry logic. These are open-data
    services (no auth required).
    """
    session = requests.Session()

    retries = Retry(
        total=5,
        backoff_factor=1,
        status_forcelist=[429, 502, 503],
    )

    adapter = HTTPAdapter(max_retries=retries)
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    return session


def get_coverage_ids(base_url: str, session: requests.Session, timeout: int = 60) -> list[str]:
    """
    Fetch GetCapabilities and return the CoverageId list, in the order the
    service reports them.
    """
    params = {"service": "WCS", "version": WCS_VERSION, "request": "GetCapabilities"}
    r = session.get(base_url, params=params, timeout=timeout)
    r.raise_for_status()

    root = ET.fromstring(r.content)
    return [el.text for el in root.findall(".//wcs:CoverageId", NS)]


def describe_coverage(base_url: str, coverage_id: str, session: requests.Session, timeout: int = 60) -> dict:
    """
    Fetch DescribeCoverage for one coverage and return its axis labels and
    CRS, read from gml:boundedBy/gml:Envelope.
    """
    params = {
        "service": "WCS", "version": WCS_VERSION, "request": "DescribeCoverage",
        "coverageid": coverage_id,
    }
    r = session.get(base_url, params=params, timeout=timeout)
    r.raise_for_status()

    root = ET.fromstring(r.content)
    envelope = root.find(".//gml:boundedBy/gml:Envelope", NS)

    axis_labels = tuple(envelope.get("axisLabels").split())
    srs_name = envelope.get("srsName")

    epsg_match = re.search(r"EPSG/0/(\d+)", srs_name)
    epsg = int(epsg_match.group(1)) if epsg_match else None

    return {"axis_labels": axis_labels, "srs_name": srs_name, "epsg": epsg}


def get_aoi_bbox(gpkg_path: str | Path, layer: str, dst_epsg: int) -> tuple[float, float, float, float]:
    """
    Read an AOI layer and return its bbox (minx, miny, maxx, maxy)
    reprojected to dst_epsg.
    """
    aoi_gdf = gpd.read_file(gpkg_path, layer=layer)
    return tuple(aoi_gdf.to_crs(epsg=dst_epsg).total_bounds)


def download_coverage(
    base_url: str,
    coverage_id: str,
    axis_labels: tuple[str, str],
    bbox: tuple[float, float, float, float],
    out_path: str | Path,
    session: requests.Session,
    fmt: str = "image/tiff",
    overwrite: bool = False,
    timeout: int = 300,
) -> dict:
    """
    Download one coverage, clipped to bbox via GetCoverage trim subsetting.
    Returns a dict with status information.
    """
    out_path = Path(out_path)

    if out_path.exists() and not overwrite:
        return {"path": str(out_path), "status": "skipped"}

    out_path.parent.mkdir(parents=True, exist_ok=True)

    minx, miny, maxx, maxy = bbox
    x_label, y_label = axis_labels

    params = {
        "service": "WCS", "version": WCS_VERSION, "request": "GetCoverage",
        "coverageid": coverage_id,
        "format": fmt,
        "subset": [f"{x_label}({minx},{maxx})", f"{y_label}({miny},{maxy})"],
    }

    try:
        with session.get(base_url, params=params, stream=True, timeout=timeout) as r:
            r.raise_for_status()
            with open(out_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

        return {"path": str(out_path), "status": "downloaded"}

    except Exception as e:
        return {"path": str(out_path), "status": f"failed: {e}"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="WCS 2.0.1 endpoint base URL.")
    parser.add_argument(
        "--aoi-gpkg", default=str(PROJECT_ROOT / "data" / "geopackages" / "roads_gw.gpkg"),
        help="Geopackage containing the AOI layer (default: roads_gw.gpkg).",
    )
    parser.add_argument(
        "--aoi-layer", default="regionkarlsruhe",
        help="Layer to use as AOI (default: regionkarlsruhe, the pilot area).",
    )
    parser.add_argument(
        "--start", type=int, default=1,
        help="1-based index (in GetCapabilities order) of the first coverage to download (default: 1).",
    )
    parser.add_argument(
        "--end", type=int, default=None,
        help="1-based index of the last coverage to download, inclusive (default: last available).",
    )
    parser.add_argument("--out-dir", required=True, help="Directory to save downloaded coverages into.")
    parser.add_argument("--format", default="image/tiff", help="WCS output format (default: image/tiff).")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    session = create_session()

    coverage_ids = get_coverage_ids(args.base_url, session)
    print(f"{len(coverage_ids)} coverage(s) available: {coverage_ids}")

    end = args.end if args.end is not None else len(coverage_ids)
    selected = coverage_ids[args.start - 1:end]
    print(f"Selected {len(selected)} coverage(s) (index {args.start}..{end}): {selected}")

    if not selected:
        print("No coverages selected -- check --start/--end. Stopping.")
        return

    meta = describe_coverage(args.base_url, selected[0], session)
    print(f"CRS: EPSG:{meta['epsg']}, axis labels: {meta['axis_labels']}")

    bbox = get_aoi_bbox(args.aoi_gpkg, args.aoi_layer, meta["epsg"])
    print(f"AOI layer: {args.aoi_layer}, bbox (EPSG:{meta['epsg']}): {bbox}")

    out_dir = Path(args.out_dir)
    for coverage_id in selected:
        out_path = out_dir / f"{coverage_id}.tif"
        result = download_coverage(
            base_url=args.base_url,
            coverage_id=coverage_id,
            axis_labels=meta["axis_labels"],
            bbox=bbox,
            out_path=out_path,
            session=session,
            fmt=args.format,
            overwrite=args.overwrite,
        )
        print(result)


if __name__ == "__main__":
    main()
