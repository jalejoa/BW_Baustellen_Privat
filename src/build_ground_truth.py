"""
Build the `roads_ground_truth` layer in data/geopackages/roads_gw.gpkg.

*** DO NOT RUN THIS SCRIPT WITHOUT CHECKING WITH THE USER FIRST. ***
Since 2026-08-31, the live `roads_ground_truth` layer in the gpkg has manual
QGIS edits on top of this script's output: the user visually cleaned up
filled-in interior areas at roundabouts and highway on-/off-ramp loops
(buffer artifacts where the actual road ring was already correctly covered
by the line buffers, but the enclosed interior was also incorrectly filled
in -- see [[m1.1-schema-exploration-notes]] for the full description). Those
edits are NOT reproducible by re-running this script -- doing so would
silently overwrite and lose them. The `needs_review` backlog (933 features
across roads+rail as of 2026-08-31) was NOT systematically worked through as
part of that cleanup -- the user's judgment was that most of it is
insignificant ("minicuadros"), not a formal review pass.

Three sources, concatenated (not topologically dissolved -- overlap doesn't
matter for rasterizing a mask):
  - line_buffer (roads): `Strassenachse` only, buffered by breite_used/2 --
    see "Fahrbahnachse not buffered" below for why Fahrbahnachse is excluded
    from this source despite being in scope.
  - line_buffer (rail): Bahnstrecke/Gleis, buffered by a fixed width (see
    RAIL_WIDTH below) -- breite is 100% null for these objektart, so there's
    no real value to build a statistical fallback from.
  - polygon: `Strassenverkehr` polygons, used as-is (real surface geometry).

Fahrbahnachse not buffered (decided 2026-08-31, prompted by the user
noticing Fahrbahnachse lines look like they trace a `Strassenverkehr`
polygon edge rather than run through its middle). Checked both hypotheses
empirically:
  - Coverage by length: `Strassenachse` is only 21.7% covered by
    `Strassenverkehr` polygons (6,415,215 m total, 1,393,806 m covered) --
    confirms the polygon-coverage gap already on record (notes doc item 4)
    still applies to it, buffering stays necessary there.
  - `Fahrbahnachse` is 99.9% covered by length (389,736 m total, 389,412 m
    covered) -- essentially fully covered, a completely different situation
    from Strassenachse. Whether the covered portion runs along the polygon
    boundary or through its interior turned out to be genuinely mixed, not
    uniform: per-feature, 35.5% (798/2,246) run ≥90% of their length within
    1 m of the polygon boundary (edge-tracing), 56.2% (1,263/2,246) run ≤90%
    -- i.e. ≥90% of their length is NOT near the boundary (true centerline
    behavior), and 8.2% are mixed. Ruled out a trivial explanation (narrow
    carriageway making any centerline trivially close to both edges): median
    breite is similar in both groups (8.00 m edge-tracing vs. 7.50 m
    centerline-like), so it isn't just a width/tolerance artifact.
  - Since neither "always edge" nor "always centerline" holds, and the
    polygon already covers 99.9% of Fahrbahnachse's length with real surface
    geometry either way, buffering it adds redundant area at best (where the
    line is a true centerline, the polygon already covers the same ground)
    and geometrically wrong area at worst (where the line is a boundary
    trace, buffering it by breite/2 pushes the buffer half outside the real
    surface). Decision: drop Fahrbahnachse from the buffered line source
    entirely; accept the loss of the uncovered 0.1% (~324 m of 389,736 m)
    as negligible, consistent with other small accepted losses already on
    record (the single breite=0 outlier, the 70 unmatched polygons below).
    Fahrbahnachse is KEPT in `core_road_lines` (i.e. still contributes its
    `klasse` as a candidate for the polygon raster_class join below) --
    only its own buffered line_buffer row is dropped, not its role as join
    input.

In-scope line objektart (see docs/phase-1/m1.1-schema-exploration-notes.md,
scope decision log):
  - Strassenachse, Fahrbahnachse -- clearly roads, decided 2026-08-24.
  - Nicht öffentliche Straße is a `klasse` value under these two objektart
    (not a separate filter) -- confirmed in scope by Michael verbally
    (2026-08-31): if it's a road, include it regardless of public/private.
  - WegPfadSteig ('Befestigt' subset) was added 2026-08-26, then REVERTED
    2026-08-31 -- Michael's guidance on scope ("only go with Strassenachse",
    email 2026-08-26/31) settled on Strassenachse + Fahrbahnachse (+ Nicht
    öffentliche Straße) as the road network; WegPfadSteig and Fahrwegachse
    both stay excluded.
  - Bahnstrecke, Gleis (rail) ADDED 2026-08-31 -- Michael's original
    task-assignment email asked for the road shapefile to be "clustered for
    different road types", which this `raster_class` field is for (see
    below). Once the dataset is multi-class rather than a flat binary
    road/non-road mask, there's no reason to force rail into an in/out
    decision the way the earlier binary scope did -- it just becomes its
    own class instead.

breite fallback (roads): real breite where present, else the statewide
per-klasse median decided 2026-08-24 (see notes doc, breite/BRF findings).

RASTER_CLASS -- the categorization Michael's original email actually asked
for ("a shapefile that contains all roads, clustered for different road
types"), added 2026-08-31. Two-tier design, discussed and confirmed with the
user in the same session:
  - The full Widmung-based `klasse` values (Bundesautobahn, Bundesstraße,
    ...) are already in the data and satisfy the "clustered by road type"
    ask directly, at the vector level -- no extra field needed for that.
  - `raster_class` is a *coarser* grouping meant for the raster mask / model
    training classes specifically, not a replacement for `klasse`. At
    Planet's ~4.78 m/px resolution, the width gap between the road classes
    is mostly sub-pixel (Bundesstraße 7.5 m vs. Landesstraße 6.0 m vs.
    Kreisstraße 5.5 m vs. Gemeindestraße 6.0 m -- all roughly 1-1.5 px wide),
    so fine administrative distinctions aren't expected to be visually
    separable by the model; only Bundesautobahn (median 10.0 m, divided
    carriageway, distinct interchange geometry) stands out on its own.
    Grouped as:
      - autobahn: Bundesautobahn only.
      - arterial: Bundesstraße, Landesstraße/Staatsstraße (7.5 m / 6.0 m
        median breite, both low breite-nullness so the widths above are
        real, not fallback-derived).
      - local: Kreisstraße, Gemeindestraße, Nicht öffentliche Straße (5.5 m
        / 6.0 m / 5.5 m median -- indistinguishable by width from each
        other, and all three rely heavily on the statewide fallback median
        rather than a real per-feature breite: 0.3% / 98.9% / 88.4% null
        respectively).
      - rail: Bahnstrecke, Gleis -- semantically distinct from roads
        regardless of visual width, kept as its own class rather than
        merged into any road tier.
  - This also makes the user's planned ablation (train with vs. without
    Nicht öffentliche Straße, to check whether including private roads
    helps or hurts detection) trivial -- it's alone in its own `klasse`
    value inside the `local` group, so it can be filtered out without
    touching the other two classes in that group.

RAIL_WIDTH -- fixed buffer width for Bahnstrecke/Gleis, decided 2026-08-31
after breite was confirmed 100% null for both objektart (no non-null sample
to compute a statistical median from, unlike the road klasse fallbacks
above -- this has to be a literature estimate instead). Sourced from a real
DB Netz Regelquerschnitt drawing (Str. 5606, Walpertskirchener Spange,
single-track regional line, Vmax = 160 km/h,
https://www.bahnausbau-muenchen.de/files/WPS%20PFA6/10_Querschnitte/10-01-01_6-EB-4-R001-B9_Regelquerschnitt_Str-5606_freie%20Strecke-Regionalverkehr-eingleisig.pdf):
the drawing's own dimension chain from the track axis to the formation edge
puts the ballast/trackbed core (before the grass safety-walkway margin,
which is a separate 0.80 m Rettungsweg strip) at roughly 3.3 m from the
axis -- i.e. ~6.5 m total formation width including the safety margin, vs.
~3.3 m for just the ballast/track corridor. Cross-checked against generic
rail-engineering ballast-bed figures (sleeper ~2.6 m + ~0.35-0.5 m ballast
shoulder per side ~= 3.3-3.6 m), which land in the same range. 3.5 m chosen
as the visible-corridor estimate (not the full formation) -- the grass
safety margin is unlikely to be spectrally distinct from surrounding
vegetation in Planet imagery, so including it would likely just add mask
noise. Applied flat across all of Bahnstrecke's sub-klasse (Eisenbahn,
Stadtbahn, Güterverkehr, Standseilbahn, and the messy multi-value strings
like '["Eisenbahn", "S-Bahn", "Stadtbahn"]' seen in this export) and Gleis --
same "one flat number across a whole objektart" simplification already
accepted for the breite=6.0 filler value on road path/track classes
(see notes doc), not a rigorous per-subtype derivation. Revisit if this
turns out to matter for Stadtbahn (often narrower/street-level) or
Standseilbahn (funicular, likely much narrower) specifically.

Polygon raster_class -- the `Strassenverkehr` polygon layer has no `klasse`
road-hierarchy value of its own (checked 2026-08-31: it's 1:1 with
objektart, no sub-classes), so it can't be mapped directly. Assigned via a
spatial join to the *unbuffered* in-scope road lines: for each polygon, sum
the clipped (intersection) length of overlapping lines grouped by their
raster_class, and take the majority. This reuses the polygon<->line join
approach from the abandoned breite/area-derivation work (2026-08-24, see
notes doc) -- that attempt was abandoned because area/length is a poor
*continuous* width estimator (weak correlation against real breite, likely
digitizing noise: verges, intersection widenings, double-counted
Strassenachse+Fahrbahnachse pairs). None of that noise threatens a
*categorical* majority vote the same way -- getting the dominant class right
only needs the noise to not flip which class has the most overlapping
length, which is a much lower bar. Polygons with no intersecting core line
(should be rare, not yet quantified beyond "rare" from the earlier
exploration) are left with raster_class = None.

needs_review flags (added 2026-08-24, see notes doc): area_ratio (own-loop
fill artifact, didn't fire in practice) and overlap_ratio (neighboring-buffer
overlap, the real discriminator for roundabout/interchange clustering).
Computed separately for the road line_buffer set and the rail line_buffer set
(2026-08-31) -- combining them into one self-join would flag legitimate
road/rail crossings as if they were the same kind of artifact, which they
aren't; Gleis at stations with several parallel tracks close together can
have its own genuine overlap artifacts, so it still needs the check, just
scoped to itself.
"""
import geopandas as gpd
import pandas as pd

GPKG = "/data/jaar_road_detection/data/geopackages/roads_gw.gpkg"

# Statewide per-klasse median breite (m) for roads, decided 2026-08-24 -- see
# notes doc.
FALLBACK_MEDIAN = {
    "Bundesautobahn": 10.00,
    "Bundesstraße": 7.50,
    "Landesstraße, Staatsstraße": 6.00,
    "Kreisstraße": 5.50,
    "Gemeindestraße": 6.00,
    "Nicht öffentliche Straße": 5.50,
}

# klasse -> coarse raster mask / training class, decided 2026-08-31 -- see
# module docstring for the full reasoning.
RASTER_CLASS = {
    "Bundesautobahn": "autobahn",
    "Bundesstraße": "arterial",
    "Landesstraße, Staatsstraße": "arterial",
    "Kreisstraße": "local",
    "Gemeindestraße": "local",
    "Nicht öffentliche Straße": "local",
}

# Fixed buffer width (m) for Bahnstrecke/Gleis -- see module docstring for
# sourcing.
RAIL_WIDTH = 3.5

OUT_COLS = [
    "id", "objektart", "klasse", "raster_class", "source",
    "breite_original", "breite_used", "breite_source",
    "area_ratio", "overlap_ratio", "needs_review", "geometry",
]


def core_road_lines(lines: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Unbuffered in-scope road lines, with raster_class attached. Used both
    to build the road line_buffer source and as the join target for
    assigning polygon raster_class."""
    src = lines[lines["objektart"].isin(["Strassenachse", "Fahrbahnachse"])].copy()
    src = gpd.GeoDataFrame(src, geometry="geometry", crs=lines.crs)

    src["raster_class"] = src["klasse"].map(RASTER_CLASS)
    unresolved_class = src["raster_class"].isna()
    if unresolved_class.any():
        raise ValueError(
            f"{unresolved_class.sum()} road features have a klasse with no "
            f"raster_class mapping: {sorted(src.loc[unresolved_class, 'klasse'].unique())}"
        )
    return src


def build_line_source(core: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Strassenachse only -- Fahrbahnachse is excluded here, see module
    docstring ("Fahrbahnachse not buffered"). `core` still contains both,
    since it's shared with the polygon raster_class join."""
    src = core[core["objektart"] == "Strassenachse"].copy()

    src["breite_original"] = src["breite"]
    src["breite_used"] = src["breite"]

    missing = src["breite_used"].isna()
    src.loc[missing, "breite_used"] = src.loc[missing, "klasse"].map(FALLBACK_MEDIAN)

    unresolved = src["breite_used"].isna()
    if unresolved.any():
        raise ValueError(
            f"{unresolved.sum()} features have null breite and no fallback entry for "
            f"their klasse: {sorted(src.loc[unresolved, 'klasse'].unique())}"
        )

    src["breite_source"] = "real"
    src.loc[missing, "breite_source"] = "fallback"

    src["line_length"] = src.geometry.length

    src["geometry"] = src.geometry.buffer(
        src["breite_used"] / 2, cap_style="flat", join_style="round"
    )
    src["source"] = "line_buffer"

    return src


def build_rail_source(lines: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    src = lines[lines["objektart"].isin(["Bahnstrecke", "Gleis"])].copy()
    src = gpd.GeoDataFrame(src, geometry="geometry", crs=lines.crs)

    src["breite_original"] = src["breite"]  # always null for these objektart
    src["breite_used"] = RAIL_WIDTH
    src["breite_source"] = "literature"
    src["raster_class"] = "rail"

    src["line_length"] = src.geometry.length

    src["geometry"] = src.geometry.buffer(
        src["breite_used"] / 2, cap_style="flat", join_style="round"
    )
    src["source"] = "line_buffer"

    return src


def add_review_flags(src: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    expected_area = src["line_length"] * src["breite_used"]
    src["area_ratio"] = src.geometry.area / expected_area

    sindex = src.sindex
    overlap_ratio = []
    own_area = src.geometry.area.values
    for i, geom in enumerate(src.geometry.values):
        candidates = list(sindex.intersection(geom.bounds))
        candidates = [j for j in candidates if j != i]
        if not candidates:
            overlap_ratio.append(0.0)
            continue
        total = 0.0
        for j in candidates:
            other = src.geometry.values[j]
            if geom.intersects(other):
                total += geom.intersection(other).area
        overlap_ratio.append(total / own_area[i] if own_area[i] > 0 else 0.0)

    src["overlap_ratio"] = overlap_ratio
    src["needs_review"] = (src["area_ratio"] > 1.3) | (src["overlap_ratio"] > 0.5)
    return src


def assign_polygon_raster_class(polys: gpd.GeoDataFrame, core: gpd.GeoDataFrame) -> pd.Series:
    """Dominant raster_class per polygon, by summed clipped length of
    unbuffered core road lines intersecting it. See module docstring."""
    sindex = core.sindex
    core_geoms = core.geometry.values
    core_classes = core["raster_class"].values

    result = []
    for geom in polys.geometry.values:
        candidates = list(sindex.intersection(geom.bounds))
        lengths = {}
        for j in candidates:
            line = core_geoms[j]
            if not geom.intersects(line):
                continue
            clipped_len = geom.intersection(line).length
            if clipped_len <= 0:
                continue
            rc = core_classes[j]
            lengths[rc] = lengths.get(rc, 0.0) + clipped_len
        result.append(max(lengths, key=lengths.get) if lengths else None)

    return pd.Series(result, index=polys.index)


def build_polygon_source(polys: gpd.GeoDataFrame, core: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    sub = polys[polys["objektart"] == "Strassenverkehr"].copy()
    sub["source"] = "polygon"
    sub["breite_original"] = None
    sub["breite_used"] = None
    sub["breite_source"] = "polygon"
    sub["area_ratio"] = None
    sub["overlap_ratio"] = None
    sub["needs_review"] = False
    sub["raster_class"] = assign_polygon_raster_class(sub, core)
    return sub


def main():
    lines = gpd.read_file(GPKG, layer="roadskarlsruhe")
    polys = gpd.read_file(GPKG, layer="roadskarlsruhe_polygon")

    core = core_road_lines(lines)

    line_src = build_line_source(core)
    print(f"[line_buffer/roads] {len(line_src)} features "
          f"({(line_src['breite_source'] == 'real').sum()} real, "
          f"{(line_src['breite_source'] == 'fallback').sum()} fallback)")
    print(line_src.groupby("objektart").size())
    line_src = add_review_flags(line_src)
    print(f"[needs_review/roads] {line_src['needs_review'].sum()} / {len(line_src)} flagged")

    rail_src = build_rail_source(lines)
    print(f"[line_buffer/rail] {len(rail_src)} features (fixed width {RAIL_WIDTH} m)")
    print(rail_src.groupby("objektart").size())
    rail_src = add_review_flags(rail_src)
    print(f"[needs_review/rail] {rail_src['needs_review'].sum()} / {len(rail_src)} flagged")

    poly_src = build_polygon_source(polys, core)
    print(f"[polygon] {len(poly_src)} features "
          f"({poly_src['raster_class'].isna().sum()} unmatched, no raster_class)")

    out = pd.concat(
        [line_src[OUT_COLS], rail_src[OUT_COLS], poly_src[OUT_COLS]], ignore_index=True
    )
    out = gpd.GeoDataFrame(out, geometry="geometry", crs=lines.crs)

    out.to_file(GPKG, layer="roads_ground_truth", driver="GPKG")
    print(f"[done] roads_ground_truth: {len(out)} features written")
    print(out.groupby("raster_class").size())


if __name__ == "__main__":
    main()
