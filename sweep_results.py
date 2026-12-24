"""
Shared loader for jpotts's Sienna/Invest wildfire-penalty sweep: which lines
each run BUILDS, where they run, and how much of their length is in each
wildfire-risk class. Used by the plot_sweep_* scripts.

WHAT IS LOADED (per region, per run):
  * Built lines from <run>/summary/transmission_capacity.csv, branch_type ==
    "Line" and build_capacity_mw > 0:
      - kind "new":     status candidate (all >= 230 kV)
      - kind "upgrade": status existing  (all < 230 kV; asserted)
    Transformers also get capacity in every run (barely changing across runs)
    and are dropped; the count is printed. Existing lines >= 230 kV never get
    capacity (checked in all 31 runs, 2026-12-08); an assert guards this.
  * Runs: baseline = TVA nowildfire_*; SoCal any *_nowildfire_dispatch (all
    10 are identical). Penalty runs = wfpenalty_high_x<m>_*_wildfire_dispatch.
    The baseline is given multiplier 1.0 (no penalty) for plotting.
    A penalty run without summary/transmission_capacity.csv (unfinished or
    failed) is skipped with a WARNING, so plots then lack that multiplier.

GEOMETRY AND RISK-CLASS SHARES (length-weighted for both kinds):
  * new: the line's least-cost route from
        outputs/cost_penalty_future_with_fuel/<region>_route_risk_cost.gpkg
    matched on its bus pair (either order). Sampled every ~90 m along the
    route; each sample takes the class of the nearest future_with_fuel
    risk-class cell (off-grid -> "outside"). share_c = fraction of samples.
  * upgrade: straight line between its buses (no routed path exists); shares
    from <region>_existing_line_class_shares.csv (same sampling rule, written
    by existing_line_upgrade_multipliers.py).
  km_c = length_km * share_c; mwkm_c = build_mw * km_c.

ROUTE CACHE: the SoCal route GeoPackage is 477 MB with no index on bus names
(one filtered query took 83 s), so routes are pulled ONCE into a small cache:
    python sweep_results.py --extract-routes   (debug node for SoCal)
  -> outputs/sweep_viz/<region>_built_routes.csv: one row per new line built
     in any run: Sienna name and buses, route fid, length_km, share_*,
     n_samples, geometry as lon/lat WKT.
  Shares are computed at extraction, so rerun the extraction if the
  risk-class grid changes. Normal use reads only the cache and stops with a
  message if a built line is missing from it (e.g. after jpotts's rerun).

NORMAL USE (seconds, login node) prints per-run counts:
    REGIONS="tva socal" python sweep_results.py
  SWEEP=<dir> points at a different sweep (e.g. the rerun with upgrade
  penalties); default is jpotts's first sweep.

OUTPUTS: outputs/sweep_viz/<region>_built_routes.csv (only with
--extract-routes). Otherwise nothing is written.
"""

import glob
import os
import re
import sqlite3
import sys

import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely import wkb, wkt
from shapely.geometry import LineString

from existing_line_upgrade_multipliers import (CLASS_ORDER, OUT_DIR,
                                               PRODUCT_DIR, STEP_KM,
                                               load_grid, nearest)
from route_cost_sensitivity import high_tag

SWEEP = os.environ.get(
    "SWEEP", "/projects/alcaps/jpotts/wildfire_cost_penalty_future_with_fuel")
REGIONS = os.environ.get("REGIONS", "tva socal").split()
VIZ_DIR = os.environ.get(
    "VIZ_DIR", os.path.join(OUT_DIR, "outputs", "sweep_viz"))
SYS_DIR = {"tva": "TVA", "socal": "SC_ESPRS"}
BASE_GLOB = {"tva": "nowildfire_*", "socal": "*_nowildfire_dispatch"}
SHARES = [f"share_{k}" for k in CLASS_ORDER + ["outside"]]
ROUTE_CRS = 5070  # route_risk_cost.gpkg geometry CRS (checked)

# Bus locations corrected for the figures and the distance-from-load-center
# calculation. The model inputs place this Yum Yum solar bus in Nebraska; the
# plant is in western Tennessee (location looked up from public sources,
# 2026-12-24). The bus is on no upgradable line, so the cost multipliers are
# not affected. Remove the entry if the model's coordinate is corrected.
COORD_OVERRIDES = {"0YUM YUM SOL_364059": (-89.2514, 35.2525)}   # lon, lat


def node_coordinates(path):
    """node_coordinates.csv of one run (node, lon, lat), with COORD_OVERRIDES
    applied."""
    xy = pd.read_csv(os.path.join(path, "node_coordinates.csv"))
    for node, (lon, lat) in COORD_OVERRIDES.items():
        xy.loc[xy.node == node, ["lon", "lat"]] = lon, lat
    return xy


def runs(region):
    """[(label, multiplier, path)], baseline first, then by multiplier."""
    d = os.path.join(SWEEP, SYS_DIR[region])
    base = sorted(glob.glob(os.path.join(d, BASE_GLOB[region])))
    if not base:
        raise SystemExit(f"[{region}] no baseline run under {d}")
    out = [("baseline", 1.0, base[0])]
    pen = []
    for p in glob.glob(os.path.join(d, "wfpenalty_high_x*_wildfire_dispatch")):
        m = float(re.search(r"_x([0-9.]+)_", os.path.basename(p)).group(1))
        if not os.path.exists(os.path.join(p, "summary",
                                           "transmission_capacity.csv")):
            # unfinished/failed run (e.g. SoCal x6 of the rerun, 2026-12-11)
            print(f"   WARNING [{region}] x{m:g} has no results yet; "
                  f"skipped: {os.path.basename(p)}")
            continue
        pen.append((f"x{high_tag(m)}", m, p))
    return out + sorted(pen, key=lambda t: t[1])


def read_built(path):
    """Built lines of one run; prints dropped transformers."""
    tc = pd.read_csv(os.path.join(path, "summary", "transmission_capacity.csv"))
    built = tc[tc.build_capacity_mw > 0]
    lines = built[built.branch_type == "Line"].copy()
    bad = lines[(lines.status == "existing") & (lines.voltage_kv >= 230)]
    assert bad.empty, f"existing >=230 kV lines built: {list(bad.name)}"
    lines["kind"] = lines.status.map({"candidate": "new", "existing": "upgrade"})
    assert lines.kind.notna().all(), lines.status.unique()
    n_xf = len(built) - len(lines)
    return lines.rename(columns={"build_capacity_mw": "build_mw"})[
        ["name", "kind", "from_node", "to_node", "voltage_kv", "build_mw"]
    ], n_xf


def all_built(region, verbose=False):
    """Long table: one row per (run, built line)."""
    frames = []
    for label, m, path in runs(region):
        b, n_xf = read_built(path)
        if verbose:
            print(f"   {label:>9}: dropped {n_xf} transformers with build > 0")
        frames.append(b.assign(run=label, mult=m))
    return pd.concat(frames, ignore_index=True)


# ---------------------------------------------------------------- routes ----

def gpkg_geom(blob):
    """GeoPackage geometry blob -> shapely (strip the GP header)."""
    env = (blob[3] >> 1) & 7
    return wkb.loads(bytes(blob[8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env]:]))


def route_shares(line, grid, to_ll):
    """Length-weighted class shares of a projected (metres) route."""
    lons, lats, arr, half = grid
    n = int(np.ceil(line.length / 1000 / STEP_KM)) + 1
    pts = [line.interpolate(d) for d in np.linspace(0, line.length, n)]
    lo, la = to_ll.transform([p.x for p in pts], [p.y for p in pts])
    lo, la = np.asarray(lo), np.asarray(la)
    i, j = nearest(lats, la), nearest(lons, lo)
    c = arr[i, j]
    off = (np.abs(lons[j] - lo) > half[0]) | (np.abs(lats[i] - la) > half[1])
    c = np.where(off, -1, c)
    out = {f"share_{k}": float(np.mean(c == lvl))
           for lvl, k in enumerate(CLASS_ORDER)}
    out["share_outside"] = float(np.mean(c < 0))
    out["n_samples"] = n
    return out


def extract_routes(region):
    """One scan of the route gpkg -> cache of routes for built new lines."""
    new = all_built(region).query("kind == 'new'").drop_duplicates("name")
    gpkg = os.path.join(PRODUCT_DIR, f"{region}_route_risk_cost.gpkg")
    con = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    con.execute("create temp table want(a text, b text)")
    con.executemany("insert into want values (?, ?)",
                    list(zip(new.from_node, new.to_node)) +
                    list(zip(new.to_node, new.from_node)))
    rows = con.execute(
        "select r.fid, r.start_BusName, r.end_BusName, r.voltage, r.geom "
        "from route_risk_cost r join want w "
        "on r.start_BusName = w.a and r.end_BusName = w.b "
        "order by r.fid").fetchall()
    grid = load_grid(region)
    to_ll = Transformer.from_crs(ROUTE_CRS, 4326, always_xy=True)
    found = {}
    for fid, a, b, v, blob in rows:
        key = frozenset((a, b))
        if key in found:
            print(f"   duplicate route for {a} - {b}: kept fid "
                  f"{found[key]['fid']}, skipped fid {fid}")
            continue
        g = gpkg_geom(blob)
        ll = LineString(np.column_stack(to_ll.transform(*g.xy)))
        found[key] = dict(fid=fid, start_BusName=a, end_BusName=b,
                          route_voltage=v, length_km=g.length / 1000,
                          **route_shares(g, grid, to_ll),
                          wkt=wkt.dumps(ll, rounding_precision=5))
    out = []
    for r in new.itertuples():
        f = found.get(frozenset((r.from_node, r.to_node)))
        if f is None:
            raise SystemExit(f"[{region}] no route for {r.name}")
        out.append(dict(name=r.name, from_node=r.from_node,
                        to_node=r.to_node, voltage_kv=r.voltage_kv, **f))
    out = pd.DataFrame(out)
    assert np.allclose(out[SHARES].sum(1), 1.0)
    os.makedirs(VIZ_DIR, exist_ok=True)
    f = os.path.join(VIZ_DIR, f"{region}_built_routes.csv")
    out.to_csv(f, index=False)
    print(f"[{region}] {len(out)} routes -> {f}")


# ---------------------------------------------------------------- public ----

def load(region, verbose=False):
    """(built, geoms): built = one row per (run, built line) with length_km,
    share_*, km_*, mwkm_*; geoms = {name: (lons, lats)} for every line."""
    b = all_built(region, verbose)

    cache = os.path.join(VIZ_DIR, f"{region}_built_routes.csv")
    if not os.path.exists(cache):
        raise SystemExit(f"[{region}] no route cache; run "
                         "`python sweep_results.py --extract-routes` first")
    rc = pd.read_csv(cache).set_index("name")
    miss = set(b.name[b.kind == "new"]) - set(rc.index)
    if miss:
        raise SystemExit(f"[{region}] {len(miss)} built new lines not in the "
                         f"route cache (e.g. {sorted(miss)[0]}); rerun "
                         "--extract-routes")
    us = pd.read_csv(os.path.join(
        PRODUCT_DIR, f"{region}_existing_line_class_shares.csv")
    ).set_index("name")
    miss = set(b.name[b.kind == "upgrade"]) - set(us.index)
    if miss:
        raise SystemExit(f"[{region}] {len(miss)} upgrades lack class shares "
                         f"(e.g. {sorted(miss)[0]})")

    attrs = pd.concat([rc[["length_km"] + SHARES],
                       us[["length_km"] + SHARES]])
    attrs = attrs[~attrs.index.duplicated()]
    b = b.join(attrs, on="name")
    for k in CLASS_ORDER + ["outside"]:
        b[f"km_{k}"] = b.length_km * b[f"share_{k}"]
        b[f"mwkm_{k}"] = b.build_mw * b[f"km_{k}"]

    geoms = {n: tuple(np.asarray(wkt.loads(w).xy))
             for n, w in rc.wkt.items()}
    for n in set(b.name[b.kind == "upgrade"]):
        r = us.loc[n]
        geoms[n] = (np.array([r.from_lon, r.to_lon]),
                    np.array([r.from_lat, r.to_lat]))
    return b, geoms


def run_summary(b):
    """Per run x kind: line count, MW, km, high km, lines touching high."""
    g = b.groupby(["mult", "run", "kind"], sort=True)
    return pd.DataFrame({
        "n_lines": g.size(),
        "mw": g.build_mw.sum(),
        "km": g.length_km.sum(),
        "km_high": g.km_high.sum(),
        "n_touch_high": g.share_high.apply(lambda s: int((s > 0).sum())),
    }).reset_index()


def main():
    if "--extract-routes" in sys.argv:
        for region in REGIONS:
            extract_routes(region)
        return
    pd.set_option("display.width", 140)
    for region in REGIONS:
        print(f"[{region}] sweep: {SWEEP}")
        b, _ = load(region, verbose=True)
        s = run_summary(b).round(1)
        print(s.pivot(index="run", columns="kind",
                      values=["n_lines", "mw", "km", "km_high",
                              "n_touch_high"])
              .reindex([r for r, _, _ in runs(region)]).to_string())


if __name__ == "__main__":
    main()
