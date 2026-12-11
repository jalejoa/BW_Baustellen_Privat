"""
M1.4b deliverable: classified road-network shapefile, statewide (BW), LINES.

Statewide counterpart of M1.4a (src/export_road_lines_pilot.py) -- same
logic, pointed at the statewide ATKIS layers instead of the pilot clip.
Corresponds to AP1's "Landesweite Ableitung und Bereitstellung der
Strassengeometrien im Shape-Format" deliverable in its literal (statewide)
scope.

Read-only against `basisdlmverkehrslinie` in roads_gw.gpkg -- does not
touch roads_ground_truth or any pilot layer.

Scope matches the M1.1 decision (see docs/phase-1/m1.1-schema-exploration-notes.md):
Strassenachse only (Fahrbahnachse/Fahrwegachse/WegPfadSteig dropped) + rail
(Bahnstrecke, Gleis). Same RASTER_CLASS mapping as
export_road_lines_pilot.py / build_ground_truth.py / compute_road_km_stats.py.
"""
import geopandas as gpd
import pandas as pd

GPKG = "/data/jaar_road_detection/data/geopackages/roads_gw.gpkg"
LAYER = "basisdlmverkehrslinie"
OUT_SHP = "/data/jaar_road_detection/data/shapefiles/statewide/roads_lines_bw_3857.shp"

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
    lines = gpd.read_file(GPKG, layer=LAYER)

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
