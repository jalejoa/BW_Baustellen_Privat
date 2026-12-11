"""
Compute the M1.1 taxonomy table (klasse -> raster_class -> feature count -> km)
for the pilot-area scope (Mittlerer Oberrhein / Karlsruhe clip), per Michael's
guidance (2026-08-31 in-person comment via the user): work with the pilot
clip for now, not statewide BW.

Read-only against `roadskarlsruhe` in data/geopackages/roads_gw.gpkg -- does
NOT touch `roads_ground_truth` (which has manual QGIS edits on top, see the
warning in build_ground_truth.py). Uses original (unbuffered) line geometry
so length is a real km figure, not a buffer-polygon area/perimeter proxy.

Scope: `Strassenachse` (final road scope, decided 2026-08-31 -- see
docs/phase-1/m1.1-schema-exploration-notes.md) + rail (`Bahnstrecke`,
`Gleis`). Lines only -- polygons (`Strassenverkehr`) have no linear-length
statistic, per the user's decision this session.
"""
import geopandas as gpd

GPKG = "/data/jaar_road_detection/data/geopackages/roads_gw.gpkg"

RASTER_CLASS = {
    "Bundesautobahn": "autobahn",
    "Bundesstraße": "arterial",
    "Landesstraße, Staatsstraße": "arterial",
    "Kreisstraße": "local",
    "Gemeindestraße": "local",
    "Nicht öffentliche Straße": "local",
}


def main():
    lines = gpd.read_file(GPKG, layer="roadskarlsruhe")

    roads = lines[
        (lines["objektart"] == "Strassenachse")
        & (lines["klasse"].isin(RASTER_CLASS))
    ].copy()
    roads["raster_class"] = roads["klasse"].map(RASTER_CLASS)

    rail = lines[lines["objektart"].isin(["Bahnstrecke", "Gleis"])].copy()
    rail["klasse"] = rail["objektart"]  # Bahnstrecke/Gleis have no klasse value
    rail["raster_class"] = "rail"

    combined = gpd.pd.concat([roads, rail], ignore_index=True)
    combined["length_km"] = combined.geometry.length / 1000.0

    print("=== By klasse (detail) ===")
    by_klasse = combined.groupby(["raster_class", "klasse"]).agg(
        n_features=("klasse", "size"), km=("length_km", "sum")
    ).round({"km": 2})
    print(by_klasse.sort_values(["raster_class", "km"], ascending=[True, False]))

    print("\n=== By raster_class (M1.1 table) ===")
    by_class = combined.groupby("raster_class").agg(
        n_features=("raster_class", "size"), km=("length_km", "sum")
    ).round({"km": 2})
    by_class["km"] = by_class["km"]
    by_class = by_class.sort_values("km", ascending=False)
    print(by_class)
    print(f"\nTotal: {len(combined)} features, {combined['length_km'].sum():.2f} km")


if __name__ == "__main__":
    main()
