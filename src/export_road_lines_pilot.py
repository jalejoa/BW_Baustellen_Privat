"""
M1.4a deliverable: classified road-network shapefile, pilot area, LINES.

Corresponds to AP1's "Landesweite Ableitung und Bereitstellung der
Strassengeometrien im Shape-Format" deliverable -- re-read 2026-08-31+ and
clarified with the user that this deliverable is the classified line network
itself (Strassenachse + rail axes, tagged with raster_class), NOT the
buffered/polygon reference data. The buffer-to-polygon step described in
AP1's intro paragraph ("Referenzdaten hierfuer... ueber eine Pufferung...")
is specific to the *rasterization* deliverable (M1.5, training masks over
the representative/pilot dataset), not this one.

Read-only against `roadskarlsruhe` (pilot clip) in roads_gw.gpkg -- does not
touch roads_ground_truth (that stays the M1.5 rasterization reference, with
its own manual QGIS edits, see the warning in build_ground_truth.py).

Scope matches the final decision (see docs/phase-1/m1.1-schema-exploration-notes.md):
Strassenachse only (Fahrbahnachse dropped, 99.9% polygon-covered) + rail
(Bahnstrecke, Gleis). Same RASTER_CLASS mapping as build_ground_truth.py /
compute_road_km_stats.py.
"""
import geopandas as gpd
import pandas as pd

GPKG = "/data/jaar_road_detection/data/geopackages/roads_gw.gpkg"
OUT_SHP = "/data/jaar_road_detection/data/shapefiles/pilot/roads_lines_pilot_3857.shp"

RASTER_CLASS = {
    "Bundesautobahn": "autobahn",
    "Bundesstraße": "arterial",
    "Landesstraße, Staatsstraße": "arterial",
    "Kreisstraße": "local",
    "Gemeindestraße": "local",
    "Nicht öffentliche Straße": "local",
}

OUT_COLS = ["id", "objektart", "klasse", "breite", "raster_class", "geometry"]


def main():
    lines = gpd.read_file(GPKG, layer="roadskarlsruhe")

    roads = lines[
        (lines["objektart"] == "Strassenachse")
        & (lines["klasse"].isin(RASTER_CLASS))
    ].copy()
    roads["raster_class"] = roads["klasse"].map(RASTER_CLASS)

    rail = lines[lines["objektart"].isin(["Bahnstrecke", "Gleis"])].copy()
    rail["klasse"] = rail["objektart"]
    rail["raster_class"] = "rail"

    combined = pd.concat([roads, rail], ignore_index=True)
    combined = gpd.GeoDataFrame(combined, geometry="geometry", crs=lines.crs)

    assert combined["raster_class"].isna().sum() == 0, "unmapped raster_class found"
    assert combined.geometry.is_valid.all(), "invalid geometry found"
    assert combined.geometry.isna().sum() == 0, "null geometry found"

    combined_3857 = combined[OUT_COLS].to_crs(3857)
    combined_3857.to_file(OUT_SHP, driver="ESRI Shapefile")

    print(f"exported: {OUT_SHP}")
    print(f"features: {len(combined_3857)}")
    print(f"CRS: {combined_3857.crs}")
    print(f"geom types: {combined_3857.geom_type.value_counts().to_dict()}")
    print(f"invalid after reprojection: {(~combined_3857.geometry.is_valid).sum()}")
    print()
    print(combined_3857["raster_class"].value_counts())


if __name__ == "__main__":
    main()
