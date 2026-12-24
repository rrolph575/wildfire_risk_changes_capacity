"""
Regional wildfire risk maps from ABSOLUTE fire-weather severity (SoCal + TVA),
with and without a burnable / non-burnable mask.

Classifies each cell by how severe its fire weather is in absolute terms, with
no future/trend information at all.

WHY NOT THE EXCEEDANCE RATE `A`
    This project previously mapped `A`, the future (2025-2059) count of days/yr
    above each cell's own historical p98. That approach was retired: because
    every cell is compared against *its own* bar, the historical exceedance
    count B is ~7.3 days/yr everywhere by construction (2% of 365), so A
    measures only the *change* at that cell. In these two regions A carries
    essentially no information about absolute severity:
        corr(A, historical p98 FWI) = +0.005 (SoCal),  -0.487 (TVA)
    The TVA correlation is *negative*: the mildest cells have the lowest bar to
    clear, so they gain exceedance days fastest and light up as "high risk".
    This script drops the trend signal entirely.

METRIC
    Each cell's historical (2000-2014) p98 FWI value -- the FWI level reached on
    its worst 2% of days (~7 days/yr). Units are FWI_tc. This is `pct_maps` in
    the NPZ, the same field whose exceedance produced A. No future data is read.

    Note the two percentiles act on different axes and do not interact:
      * p98  is over TIME at one cell (which days) -> one FWI value per cell.
      * the 50/75/90 below are over SPACE across cells (which cells) and are
        only used to *pick* the cutoff numbers from each region's own spread.

THRESHOLDS (per region -- see CLASS_QUANTILES / FIXED_CUTOFFS)
    The regions are different fire-weather regimes: historical p98 spans
    21-316 in SoCal but only 14-47 in TVA, i.e. TVA's maximum falls below
    SoCal's 25th-percentile cell. One shared national cutoff would leave TVA
    with zero medium and zero high cells, so each region gets its own set, read
    off the 50th/75th/90th spatial percentile of hist-p98 among its own cells:
        none    hist p98 <  low cutoff        (the "no risk" class)
        low     hist p98 >= low cutoff
        medium  hist p98 >= medium cutoff
        high    hist p98 >= high cutoff
    By construction that is a 50 / 25 / 15 / 10 % split of cells in each region.

    CAVEAT, worth stating on any slide: the classes are region-relative. A SoCal
    "high" cell (FWI ~121) is far more severe than a TVA "high" cell (FWI ~41).
    Set FIXED_CUTOFFS to compare the regions on one absolute yardstick instead.

LAND MASK (matters -- it moves the cutoffs)
    The FWI grid is a full lat/lon rectangle and carries real values over water
    and over Mexico, not just over CONUS land: 27% of the SoCal box is ocean,
    with a median hist p98 of 46. Those cells cannot burn, so they are dropped
    before anything else. Including them pulls SoCal's median cell from FWI 99
    down to 83.5 and lets water set the class boundaries. Land = covered by the
    WHP raster (burnable sample is not nodata); see region_cells().

    Cutoffs are then computed over ALL in-region LAND cells, burnable or not,
    so the plain and _burnable maps use identical class boundaries and both
    agree with the GeoPackage.

Outputs (written to OUT_DIR/outputs/risk_<historical|future>/,
per FIELD_SOURCE; the shared _burnable_cache_*.npz stay in OUT_DIR):
  * abs_risk_hist_p98_socal.png           -- SoCal, 4-class map, no mask
  * abs_risk_hist_p98_tva.png             -- TVA, 4-class map, no mask
  * abs_risk_hist_p98_socal_burnable.png  -- SoCal, same map + burnable mask
  * abs_risk_hist_p98_tva_burnable.png    -- TVA, same map + burnable mask
  * abs_risk_hist_p98_risk_classes.gpkg   -- one vector layer, "risk_classes",
        every in-region cell for both regions as a square polygon (EPSG:4326).
        Fields: region, lon, lat, hist_p98_fwi, risk_class, risk_level (0-3),
        whp_burnable (1/0/-1), and cut_low / cut_medium / cut_high so the
        cutoffs that produced the classes travel with the data.

Filenames follow TAG, so they change with PCTILE.

Self-contained: sample_burnable() writes/reads the _burnable_cache_<region>.npz
files itself, so no other script in this project is needed to run it.

Run in the `rev` conda env (has geopandas + rasterio + matplotlib):
    conda activate rev
    python regional_absolute_risk_maps.py
"""

import os

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.colors import ListedColormap
import geopandas as gpd

# NOTE: `rasterio` is imported lazily inside sample_burnable() so the plotting
# pipeline can run in the `reeds2` env (no rasterio). The WHP burnable flags are
# cached to an .npz per region; regenerate the cache once in the `rev` env
# (which has rasterio) by deleting the cache files or running:
#   conda run -n rev python regional_absolute_risk_maps.py

# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
# Historical p-th percentile FWI, built by historical_fwi_percentiles.py in
# this project. Previously this read `pct_maps` out of the upstream
# fwi_tc_AminusB_*.npz -- but that file's headline product is the retired A-B
# trend metric, we only ever used one of its seven arrays, and producing it
# required reading the future run too. The replacement reads only the 15
# historical files and carries a source-vintage stamp.
NPZ_PATH = ("/projects/alcaps/bfuchs/wildfire_risk_changes_capacity/outputs/"
            "risk_historical/fwi_tc_hist2000_2014_percentiles.npz")
STATES_PATH = "/projects/rev/projects/scapes/maps/conus_state_boundaries.gpkg"
WHP_PATH = ("/projects/rev/projects/ntps/fy26/underground_transmission/data/"
            "rasters/wildfire/resampled/wildfire_hazard_potential_conus_90m.tif")

# Which period's p-th percentile FWI field to classify.
#   "historical" -- 2000-2014, from NPZ_PATH `pct_maps`. Cutoffs are derived
#                   from the field itself via CLASS_QUANTILES.
#   "future"     -- 2025-2059 ssp245, from FUTURE_NPZ `fut_pct_maps`, built by
#                   future_fwi_projected_hazard.py. Cutoffs are NOT re-derived:
#                   they are held fixed at the historical ones (see below).
# Env-overridable so the README's run order works as written:
#   FIELD_SOURCE=historical python regional_absolute_risk_maps.py
# Before 2026-11-04 this was hardcoded and the env var was silently ignored.
FIELD_SOURCE = os.environ.get("FIELD_SOURCE", "future")

_PROJ = "/projects/alcaps/bfuchs/wildfire_risk_changes_capacity"
FUTURE_NPZ = os.path.join(_PROJ, "outputs", "risk_future",
                          "fwi_tc_future2025_2059_projected_hazard.npz")
HIST_CLASSES_GPKG = os.path.join(_PROJ, "outputs", "risk_historical",
                                 "abs_risk_hist_p98_risk_classes.gpkg")

PCTILE = 98                          # percentile that defines "a bad
                                     # fire-weather day" (98th -> worst 2%)

# Spatial percentiles, within each region, used to pick that region's cutoffs.
# Only used when the cutoffs are derived (FIELD_SOURCE = "historical").
CLASS_QUANTILES = {"low": 50, "medium": 75, "high": 90}

# Fixed absolute FWI cutoffs per region, or None to derive them.
#
# CRITICAL for FIELD_SOURCE = "future": the cutoffs must stay FIXED at the
# historical values, not be re-derived from the future field. Re-deriving would
# force the same 50/25/15/10 split by construction, and since warming is
# roughly uniform in space the ranking barely moves -- the map would look
# almost identical to the historical one and the projection signal would
# vanish entirely. Holding them fixed lets the class shares move, so "more
# cells now clear today's high bar" IS the result.
#
# Left None below: main() loads the exact historical cutoffs from the
# cut_low / cut_medium / cut_high columns of HIST_CLASSES_GPKG, so the two
# products cannot drift apart.
FIXED_CUTOFFS = None

# Per-region cutoffs PINNED for the historical pass instead of derived. Any
# listed region keeps these numbers; every other one is derived as usual.
# (The future pass is unaffected: it reads every region's cutoffs back from the
# historical gpkg, so it inherits these.)
#
# SoCal is pinned at the cutoffs derived from its ORIGINAL box (lon -121..-114,
# lat 32.5..35.5, 2026-08-18 sync against the 2026-08-05 fwi_tc). On 2026-11-04
# the box was expanded to cover the full routing extent. Re-deriving on the
# bigger box dropped the cutoffs to 89.7 / 99.5 / 110.1 and promoted 52% of the
# original cells by one class (high 10% -> 27%), purely because desert was added
# to the ranking. Pinning keeps every original-box cell's class unchanged and
# applies the same yardstick to the added ground. The cost: SoCal is no longer
# a 50/25/15/10 split -- the whole new box comes out ~73/18/6/3.
#
# TVA has TWO boxes, and only one of them changed on 2026-12-24.
#
#   1. The REFERENCE box (lon -90.30..-82.55, lat 33.05..37.51) sets the
#      cutoffs. It is the footprint of the 230 kV-and-up system: the span of
#      the 73 buses at 230 kV and above, padded ~0.25 deg. It is where new
#      candidate lines can be built, so the yardstick is calibrated on the
#      ground where the new-line decisions are made. THIS BOX DID NOT CHANGE.
#      It is listed in REFERENCE_BOXES below and drawn dashed on the maps.
#
#   2. The COVERAGE box (lon -90.45..-81.65, lat 32.15..37.51) is the ground
#      the classes are mapped over. It is listed in REGIONS below. Until
#      2026-12-24 it was identical to the reference box. On that date it was
#      widened to the span of all 2,042 model buses, because upgrades of
#      existing lines below 230 kV are now penalized too, and those lines
#      reach further east and south than the 230 kV-and-up footprint.
#
# The cutoffs below are pinned to the values derived from box 1. Every cell
# inside box 1 therefore keeps the class it had before, and the ground added
# in box 2 is measured against the same yardstick instead of being re-ranked.
# The values are full precision, as stored in cut_* of the historical gpkg, so
# no cell sitting exactly on a cutoff can change class.
PINNED_CUTOFFS = {
    "socal": {"low": 98.709900, "medium": 111.765953, "high": 125.249133},
    "tva":   {"low": 35.134498596191406, "medium": 38.78022766113281,
              "high": 40.775414276123044},
}

# The lat/lon box each pinned region's cutoffs were derived from, drawn as a
# dashed outline on that region's maps. The cutoffs above are the 50th/75th/
# 90th-percentile hist-p98 FWI of the land cells inside it.
REFERENCE_BOXES = {
    "socal": {"xlim": (-121.0, -114.0), "ylim": (32.5, 35.5)},
    "tva":   {"xlim": (-90.30, -82.55), "ylim": (33.05, 37.51)},
}

CLASS_ORDER = ["none", "low", "medium", "high"]
# Sequential ramp: one hue, light -> dark, with a neutral grey for the "none"
# class. Monotonic in lightness so the order survives greyscale and CVD.
CLASS_COLORS = {"none": "#cfcfcf", "low": "#fc9272",
                "medium": "#ef3b2c", "high": "#99000d"}
NB_COLOR = "#6b8fb5"                 # non-burnable underlay (matches sibling)

# Basemap. The FWI grid is CONUS-only, so without these the ocean and the grey
# "none" cells are the same empty white. Ocean is the axes background; land is
# painted back over it from the state + country polygons, so anything still
# blue is water and a pale-cream cell is land the grid does not cover (Mexico).
OCEAN_COLOR = "#dbe7f0"
LAND_COLOR = "#fbfaf7"

# Region extents (lon/lat, EPSG:4326). These are the COVERAGE boxes: the ground
# the classes are mapped over. TVA is the span of all 2,042 model buses
# (node_coordinates.csv in a sweep run: lon -90.16..-81.92, lat 32.43..37.27)
# padded ~0.25 deg, so every existing line that can be upgraded lies inside the
# risk coverage. One bus, 0YUM YUM SOL_364059, is listed at lon -96.26,
# lat 42.34 and is left out as a suspected bad coordinate. Until 2026-12-24 the
# TVA coverage box was lon -90.30..-82.55, lat 33.05..37.51 (the span of the 73
# buses at 230 kV and up in tva_bus_geographic_data.csv, padded ~0.25 deg);
# that earlier box is now TVA's reference box (see PINNED_CUTOFFS). The north
# edge is unchanged: it already clears the northernmost bus by 0.24 deg.
# SoCal is the full extent of the
# routed lines in sienna_transmission/sc_lcp_test_4/sc_lcp_route_points.gpkg
# (lon -122.50..-107.10, lat 31.32..42.28) padded ~0.5 deg, so every route lies
# inside the risk coverage and none loses an unpenalised stretch off the edge.
# It was the standard box lon -121..-114, lat 32.5..35.5 until 2026-11-04;
# products built on that box are in git history up to cee4e04. See
# documentation_and_summaries/summary_of_methods_absolute_regional_thresholds.md
# -- the boxes are load-bearing, since the cutoffs come from the cells inside.
REGIONS = {
    "socal": {"label": "Southern California routing area",
              "xlim": (-123.0, -106.5), "ylim": (31.0, 42.5)},
    "tva":   {"label": "TVA coverage area",
              "xlim": (-90.45, -81.65), "ylim": (32.15, 37.51)},
}

# OUT_DIR holds the shared burnable caches (both field sources use the same
# ones). The maps and GeoPackage go to a per-method subfolder so the historical
# and future products stay separated.
OUT_DIR = _PROJ
PRODUCT_DIR = os.path.join(
    OUT_DIR, "outputs",
    "risk_historical" if FIELD_SOURCE == "historical" else "risk_future")
TAG = (f"abs_risk_hist_p{PCTILE}" if FIELD_SOURCE == "historical"
       else f"abs_risk_future_p{PCTILE}")


# ----------------------------------------------------------------------------
def sample_burnable(name, lon_sub, lat_sub):
    """Per-point burnable class from the WHP raster (nearest 90 m cell):
    1 = burnable (WHP > 0), 0 = non-burnable (WHP == 0), -1 = nodata/off-raster.

    The -1 class is what the land mask keys on: the WHP raster covers CONUS
    land only, so ocean and Mexico come back as nodata. See region_cells().

    Cached to `_burnable_cache_<name>.npz` so this only needs rasterio (the
    `rev` env) on first run; later runs (e.g. in `reeds2`) load the cache. Call
    it with the full in-region rectangle, never a masked subset, or the cached
    array will be rewritten at the wrong length."""
    cache = os.path.join(OUT_DIR, f"_burnable_cache_{name}.npz")
    if os.path.exists(cache):
        c = np.load(cache)
        if c["cls"].shape[0] == lon_sub.shape[0]:
            print("  (burnable flags from cache)", end="")
            return c["cls"]

    import rasterio                                   # lazy: rev env only
    from rasterio.warp import transform as warp_transform
    with rasterio.open(WHP_PATH) as r:
        nodata = r.nodata
        xs, ys = warp_transform("EPSG:4326", r.crs.to_string(),
                                list(lon_sub), list(lat_sub))
        vals = np.fromiter((v[0] for v in r.sample(zip(xs, ys))),
                           dtype=np.int64, count=len(xs))
    cls = np.where(vals > 0, 1, 0).astype(np.int8)
    cls[vals == nodata] = -1
    np.savez(cache, cls=cls)
    print("  (burnable flags computed + cached)", end="")
    return cls


def grid_step(lon, lat):
    """Grid spacing in degrees, inferred from the unique coordinate values.
    The source field is a regular lon/lat grid, so this is a single number."""
    steps = []
    for v in (lon, lat):
        u = np.unique(np.round(v, 6))
        steps.append(np.median(np.diff(u)))
    return float(np.median(steps))


# ----------------------------------------------------------------------------
def hist_cutoffs():
    """The exact per-region cutoffs the historical classes were built with.

    Read from the historical GeoPackage rather than hardcoded, so the future
    classification cannot drift away from the historical one it is measured
    against."""
    g = gpd.read_file(HIST_CLASSES_GPKG, layer="risk_classes")
    cuts = {}
    for name in REGIONS:
        r = g[g["region"] == name]
        if r.empty:
            raise SystemExit(f"no '{name}' rows in {HIST_CLASSES_GPKG}")
        cuts[name] = {k: float(r[f"cut_{k}"].iloc[0])
                      for k in ("low", "medium", "high")}
    return cuts


def load_common():
    """The p-th percentile FWI field to classify, plus the basemap layers."""
    days = None
    if FIELD_SOURCE == "historical":
        d = np.load(NPZ_PATH, allow_pickle=True)
        pex = list(d["percentiles"].astype(int))
        P = d["pct_maps"][pex.index(PCTILE)]
        base = tuple(int(v) for v in d["hist_window"])
    elif FIELD_SOURCE == "future":
        d = np.load(FUTURE_NPZ, allow_pickle=True)
        pex = list(d["percentiles"].astype(int))
        P = d["fut_pct_maps"][pex.index(PCTILE)]
        base = tuple(int(v) for v in d["future_window"])
        # days/yr above each fixed absolute threshold, keyed "<region>_<level>"
        days = {str(k): v for k, v in zip(d["abs_threshold_labels"],
                                          d["days_per_year_maps"])}
    else:
        raise SystemExit(f"FIELD_SOURCE must be historical/future, "
                         f"got {FIELD_SOURCE!r}")
    lat, lon = d["lat"], d["lon"]
    finite = np.isfinite(P)
    lon, lat, P = lon[finite], lat[finite], P[finite]
    if days is not None:                      # same mask, so indices stay aligned
        days = {k: v[finite] for k, v in days.items()}
    print(f"Loaded {FIELD_SOURCE} p{PCTILE} FWI ({base[0]}-{base[1]}): "
          f"{P.size:,} finite cells (range {P.min():.1f}-{P.max():.1f})")

    states = gpd.read_file(STATES_PATH).to_crs(4326)
    countries = None
    try:                                      # optional context border layer
        world = gpd.read_file(gpd.datasets.get_path("naturalearth_lowres"))
        countries = world[world["name"].isin(["Canada", "Mexico"])].to_crs(4326)
    except Exception as e:                     # deprecated in newer geopandas
        print(f"  (skipping country borders: {e})")
    return {"lon": lon, "lat": lat, "P": P, "states": states,
            "countries": countries, "baseline": base, "days": days,
            "step": grid_step(lon, lat)}


def region_cells(name, cfg, common):
    """Land cells in the region, that region's cutoffs, and each cell's class.

    The FWI grid is a full lat/lon rectangle, so it carries real values over the
    ocean and over Mexico as well as over CONUS land. Those cells are dropped
    here: they cannot burn, and leaving them in drags the regional cutoffs down
    badly (SoCal's median cell is FWI 83.5 with the ocean in, 99.0 without --
    27% of that box is off-raster water). Land is defined as "covered by the
    WHP raster", i.e. the burnable sample is not nodata; to instead set cutoffs
    over burnable land only, change the mask below to `burn == 1`.

    sample_burnable() is called once here, on the full in-region rectangle, so
    the cached flags stay the same shape the sibling script wrote them in --
    never call it again with the masked subset.

    Returns a dict of the land-masked cell arrays (lon, lat, hist p98, burnable
    flag), the cutoffs, the per-cell class 0-3, and the region's full grid
    origin/shape (taken before the land mask, so an all-water column still
    occupies its column when the classes are rasterized for plotting)."""
    lon, lat, P, step = common["lon"], common["lat"], common["P"], common["step"]
    (x0, x1), (y0, y1) = cfg["xlim"], cfg["ylim"]
    inreg = (lon >= x0) & (lon <= x1) & (lat >= y0) & (lat <= y1)
    lon_s, lat_s, P_s = lon[inreg], lat[inreg], P[inreg]

    grid = make_grid(lon_s, lat_s)

    days_s = None
    if common.get("days") is not None:
        days_s = {lvl: common["days"][f"{name}_{lvl}"][inreg]
                  for lvl in ("low", "medium", "high")}

    burn = sample_burnable(name, lon_s, lat_s)   # 1 burnable, 0 non, -1 nodata
    land = burn != -1
    lon_s, lat_s, P_s, burn = lon_s[land], lat_s[land], P_s[land], burn[land]
    if days_s is not None:
        days_s = {k: v[land] for k, v in days_s.items()}

    if FIXED_CUTOFFS is not None:
        cuts = {k: float(v) for k, v in FIXED_CUTOFFS[name].items()}
    elif name in PINNED_CUTOFFS:
        cuts = {k: float(v) for k, v in PINNED_CUTOFFS[name].items()}
    else:
        cuts = {k: float(np.percentile(P_s, q))
                for k, q in CLASS_QUANTILES.items()}

    # 0 = none, 1 = low, 2 = medium, 3 = high (highest cutoff the cell meets).
    level = np.zeros(P_s.size, dtype=np.int8)
    for i, s in enumerate(CLASS_ORDER[1:], start=1):
        level[P_s >= cuts[s]] = i
    return {"lon": lon_s, "lat": lat_s, "P": P_s, "burn": burn,
            "cuts": cuts, "level": level, "grid": grid, "days": days_s}


def make_grid(lon, lat):
    """Origin, per-axis spacing and shape of the regular lon/lat lattice the
    cells sit on. Shared by every map script so they all tile the same way.

    The spacing is PER AXIS on purpose. The lon and lat steps differ slightly
    (~0.02812 vs ~0.02808 deg), and grid_step() returns their median. Using
    that one shared step drifts by ~0.0007 cell per column. On the 2026-11-04
    SoCal box (588 columns) that rounded two cells into one column and left an
    empty white stripe at lon -109.28. The old ~250-column box never drifted
    far enough to show it."""
    lon, lat = np.asarray(lon), np.asarray(lat)
    dx = float(np.median(np.diff(np.unique(np.round(lon, 6)))))
    dy = float(np.median(np.diff(np.unique(np.round(lat, 6)))))
    lon0, lat0 = float(lon.min()), float(lat.min())
    return {"lon0": lon0, "lat0": lat0, "dx": dx, "dy": dy,
            "nx": int(np.rint((lon.max() - lon0) / dx)) + 1,
            "ny": int(np.rint((lat.max() - lat0) / dy)) + 1}


def rasterize(r, code, step):
    """Per-cell integer codes painted onto the region's regular grid.

    The cells are a complete lon/lat lattice, so drawing them as an image tiles
    exactly -- unlike scatter markers, whose point size has to be guessed from
    the axes geometry and leaves seams when the layout reflows. Cells with no
    value (ocean, outside CONUS) stay masked and let the basemap show through.
    """
    g = r["grid"]
    # Per-axis spacing from make_grid(); `step` is the fallback for any
    # caller that builds its own grid dict without dx/dy.
    dx, dy = g.get("dx", step), g.get("dy", step)
    col = np.rint((r["lon"] - g["lon0"]) / dx).astype(int)
    row = np.rint((r["lat"] - g["lat0"]) / dy).astype(int)
    img = np.full((g["ny"], g["nx"]), -1, dtype=np.int16)
    img[row, col] = code
    extent = [g["lon0"] - dx / 2, g["lon0"] + (g["nx"] - 0.5) * dx,
              g["lat0"] - dy / 2, g["lat0"] + (g["ny"] - 0.5) * dy]
    return np.ma.masked_less(img, 0), extent


def class_shares(level, mask=None):
    """% of cells (optionally within `mask`) in each class, in CLASS_ORDER."""
    lv = level if mask is None else level[mask]
    if lv.size == 0:
        return [float("nan")] * len(CLASS_ORDER)
    return [100 * (lv == i).mean() for i in range(len(CLASS_ORDER))]


# ----------------------------------------------------------------------------
def plot_region(name, cfg, common, with_burnable):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    states, countries = common["states"], common["countries"]
    b0, b1 = common["baseline"]
    (x0, x1), (y0, y1) = cfg["xlim"], cfg["ylim"]
    r = region_cells(name, cfg, common)
    burn, cuts, level = r["burn"], r["cuts"], r["level"]
    print(f"[{name}] {r['P'].size:,} in-region land cells; cutoffs "
          + ", ".join(f"{s} >= {cuts[s]:.1f}" for s in CLASS_ORDER[1:]), end="")
    if with_burnable:
        print(f"; {100*(burn == 1).mean():.1f}% burnable", end="")
    print()

    panel_w = 8.0
    panel_h = panel_w * (y1 - y0) / (x1 - x0)
    fig, ax = plt.subplots(figsize=(panel_w, panel_h + 2.4),
                           constrained_layout=True)

    # Basemap under the data: ocean-blue background, land painted back on top of
    # it. State fills use one colour so internal borders stay invisible here;
    # the boundary lines go on at zorder 4.
    ax.set_facecolor(OCEAN_COLOR)
    if countries is not None:
        countries.plot(ax=ax, color=LAND_COLOR, linewidth=0, zorder=0)
    states.plot(ax=ax, color=LAND_COLOR, linewidth=0, zorder=0)

    # Codes 0-3 are the classes; 4 is the non-burnable overlay, which replaces
    # the class colour so the two never fight over one cell.
    code = level.astype(np.int16)
    if with_burnable:
        code = np.where(burn == 1, code, 4)
        shares = class_shares(level, burn == 1)   # % over burnable cells only
        denom_lbl = "of burnable cells"
    else:
        shares = class_shares(level)
        denom_lbl = "of land cells"

    cmap = ListedColormap([CLASS_COLORS[s] for s in CLASS_ORDER] + [NB_COLOR])
    img, extent = rasterize(r, code, common["step"])
    ax.imshow(img, extent=extent, origin="lower", interpolation="nearest",
              cmap=cmap, vmin=0, vmax=4, zorder=2)

    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
    ax.set_aspect("equal")

    if countries is not None:
        countries.boundary.plot(ax=ax, color="0.2", linewidth=0.8, zorder=4)
    states.boundary.plot(ax=ax, color="0.35", linewidth=0.4, zorder=4)

    # Where the cutoffs came from, for regions whose cutoffs are pinned.
    if name in REFERENCE_BOXES:
        from matplotlib.patches import Rectangle
        (rx0, rx1), (ry0, ry1) = (REFERENCE_BOXES[name]["xlim"],
                                  REFERENCE_BOXES[name]["ylim"])
        ax.add_patch(Rectangle((rx0, ry0), rx1 - rx0, ry1 - ry0, fill=False,
                               edgecolor="black", linewidth=1.6,
                               linestyle=(0, (6, 3)), zorder=5))
        # Label above the box, or just inside its top edge when the box
        # reaches the top of the map (TVA) and there is no room above.
        above = ry1 + 0.4 < y1
        ax.text(rx0 + 0.1, ry1 + 0.1 if above else ry1 - 0.1,
                f"cutoff reference box (lon {rx0:g} to {rx1:g}, "
                f"lat {ry0:g} to {ry1:g})",
                fontsize=8.5, ha="left", va="bottom" if above else "top",
                zorder=6,
                bbox=dict(facecolor="white", edgecolor="none", alpha=0.85,
                          pad=1.5))

    # Legend carries the actual cutoff numbers and the class shares, so the
    # figure is readable without the caption. One row, so the ramp is read in
    # order none -> high.
    def sq(color, lbl):
        return Line2D([0], [0], marker="s", linestyle="None", color=color,
                      markersize=12, label=lbl)
    handles = [sq(CLASS_COLORS["none"],
                  f"none (< {cuts['low']:.0f})  {shares[0]:.0f}%")]
    handles += [sq(CLASS_COLORS[s], f"{s} (≥ {cuts[s]:.0f})  {shares[i]:.0f}%")
                for i, s in enumerate(CLASS_ORDER[1:], start=1)]
    if with_burnable:
        handles.append(sq(NB_COLOR, "non-burnable"))

    ax.set_xlabel("Longitude"); ax.set_ylabel("Latitude")
    ax.set_xticks([]); ax.set_yticks([])
    if FIXED_CUTOFFS is not None:
        how = "fixed cutoffs"
    elif name in PINNED_CUTOFFS:
        how = ("cutoffs are the 50th/75th/90th-percentile cells "
               "inside the dashed box")
    else:
        how = ("cutoffs are this region's "
               f"{CLASS_QUANTILES['low']}th/{CLASS_QUANTILES['medium']}th/"
               f"{CLASS_QUANTILES['high']}th-percentile cells")
    ax.set_title(f"class labels are FWI cutoffs; share is {denom_lbl}; {how}",
                 fontsize=9)

    fig.legend(handles=handles, loc="outside lower center",
               ncol=len(handles), fontsize=10, frameon=True,
               borderpad=0.8, handletextpad=0.6, columnspacing=1.4)

    suffix = " (burnable mask)" if with_burnable else ""
    fig.suptitle(f"{cfg['label']}: wildfire risk from absolute fire-weather "
                 f"severity\n({FIELD_SOURCE} {b0}-{b1} p{PCTILE} FWI"
                 + (", cutoffs fixed at historical" if FIELD_SOURCE == "future"
                    else ", no trend information")
                 + f"){suffix}", fontsize=12)
    out = os.path.join(PRODUCT_DIR,
                       f"{TAG}_{name}{'_burnable' if with_burnable else ''}.png")
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  saved -> {out}")


# ----------------------------------------------------------------------------
def write_risk_gpkg(common):
    """One GeoPackage with every in-region cell classified none/low/medium/high.

    Cells are square polygons (cell-center +/- half the grid step) so they tile
    without gaps in GIS. The cutoffs used are carried as columns."""
    import pandas as pd
    from shapely.geometry import box

    half = common["step"] / 2.0

    frames = []
    for name, cfg in REGIONS.items():
        r = region_cells(name, cfg, common)
        lon_s, lat_s, P_s = r["lon"], r["lat"], r["P"]
        burn, cuts, level = r["burn"], r["cuts"], r["level"]
        gdf = gpd.GeoDataFrame(
            {"region": name,
             "lon": lon_s,
             "lat": lat_s,
             f"{'hist' if FIELD_SOURCE == 'historical' else 'future'}"
             f"_p{PCTILE}_fwi": P_s.astype(float),
             "risk_level": level,
             "risk_class": np.array(CLASS_ORDER, dtype=object)[level],
             "whp_burnable": burn.astype(int),
             "cut_low": cuts["low"],
             "cut_medium": cuts["medium"],
             "cut_high": cuts["high"],
             # days/yr in the future window above each of those fixed cutoffs.
             # Only present for FIELD_SOURCE = "future"; NaN-filled otherwise.
             **({f"days_per_year_{lvl}": r["days"][lvl]
                 for lvl in ("low", "medium", "high")}
                if r.get("days") is not None else {})},
            geometry=[box(x - half, y - half, x + half, y + half)
                      for x, y in zip(lon_s, lat_s)],
            crs="EPSG:4326")
        counts = {s: int((gdf["risk_class"] == s).sum()) for s in CLASS_ORDER}
        print(f"[{name}] gpkg cells: {counts}")
        frames.append(gdf)

    out = os.path.join(PRODUCT_DIR, f"{TAG}_risk_classes.gpkg")
    gpd.GeoDataFrame(pd.concat(frames, ignore_index=True),
                     crs="EPSG:4326").to_file(
        out, layer="risk_classes", driver="GPKG")
    print(f"  saved -> {out}")


# ----------------------------------------------------------------------------
def main():
    global FIXED_CUTOFFS
    os.makedirs(PRODUCT_DIR, exist_ok=True)
    if FIELD_SOURCE == "future" and FIXED_CUTOFFS is None:
        FIXED_CUTOFFS = hist_cutoffs()
        print("Cutoffs held fixed at the historical values (not re-derived):")
        for n, c in FIXED_CUTOFFS.items():
            print(f"  {n:6s} low {c['low']:.1f}  medium {c['medium']:.1f}  "
                  f"high {c['high']:.1f}")
    common = load_common()
    for name, cfg in REGIONS.items():
        plot_region(name, cfg, common, with_burnable=False)
    for name, cfg in REGIONS.items():
        plot_region(name, cfg, common, with_burnable=True)
    write_risk_gpkg(common)


if __name__ == "__main__":
    main()
