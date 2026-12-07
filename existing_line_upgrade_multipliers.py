"""
Wildfire cost multipliers for UPGRADING EXISTING LINES in Sienna/Invest.

WHY: the first Sienna/Invest sweep (jpotts, Nov 2026) penalised only new
candidate corridors (>= 230 kV). Existing lines below 230 kV can be expanded
up to 2x their rating at an unpenalised $/MW. In TVA, as the penalty rose the
model moved capacity from new 500 kV corridors onto upgrades of 161 kV lines
through the same risky land: medium+high exposure of new lines fell by
46 GW-km, upgrades rose by 42.5 GW-km, and high-only exposure rose 59%.
These multipliers price upgrades by wildfire risk the same way as candidates.

METHOD (length-weighted, straight line):
  * Each line is a straight line between its two buses (no routed path exists
    for existing lines). Bus coordinates: node_coordinates.csv from a sweep run.
  * Sampled every ~90 m; each sample takes the combined risk class of the
    nearest cell of the future_with_fuel risk-class grid (the same grid behind
    the candidate penalties). Samples off the grid (ocean, outside the region
    box) are "outside" and get multiplier 1.0, as for candidates.
  * Zero-length lines (both buses at one point) take the class of that point.
  * share_c = fraction of the line's LENGTH in class c.
  * multiplier = sum_c share_c * m_c, with m = np.linspace(1, high, 4) for
    none/low/medium/high, and 1.0 for outside.

  Candidates are COST-weighted instead (each 90 m cell weighted by the routing
  cost surface), because a candidate's cost IS the sum of those cells along
  its least-cost path. An upgrade's cost in Sienna is a flat $/MW that does not
  come from our cost surface, and a straight line does not follow the real
  line's terrain, so length weighting is the honest choice here.

INPUTS:
  data/<SYS>_expandable_lines.csv  (from jpotts: name, voltage_kv, from_bus,
                                    to_bus; lines < 230 kV only)
  node_coordinates.csv             (in each sweep run folder)
  outputs/risk_future_with_fuel/abs_risk_future_fuel_<region>_risk_classes.gpkg

OUTPUTS (to outputs/cost_penalty_future_with_fuel/), per region:
  * <region>_existing_line_class_shares.csv -- one row per line: bus
        coordinates, length_km, share_none/low/medium/high/outside,
        in_sienna_inputs (False for list lines absent from the sweep's
        input_transmission.csv: 64 in TVA, 13 in SoCal).
  * <region>_existing_line_multipliers_high_of_<h>.csv -- name, buses,
        voltage, length_km, multiplier, pct_increase, in_sienna_inputs.
        Multiply Sienna's capital_cost_usd_per_mw by `multiplier`.
        <h> naming matches the candidate files (1.5 -> "1point5").

Fast (seconds); no batch job needed. Run in the `rev` env:
    REGIONS="tva socal" python existing_line_upgrade_multipliers.py
"""

import glob
import os

import geopandas as gpd
import numpy as np
import pandas as pd

from route_cost_sensitivity import CLASS_ORDER, HIGHS, high_tag

OUT_DIR = "/projects/alcaps/bfuchs/wildfire_risk_changes_capacity"
PRODUCT_DIR = os.path.join(OUT_DIR, "outputs", "cost_penalty_future_with_fuel")
RISK_GPKG = os.path.join(OUT_DIR, "outputs", "risk_future_with_fuel",
                         "abs_risk_future_fuel_{}_risk_classes.gpkg")
SWEEP = "/projects/alcaps/jpotts/wildfire_cost_penalty_future_with_fuel"
REGIONS = os.environ.get("REGIONS", "tva socal").split()

# region -> (Sienna system tag used in jpotts's files, an unpenalised sweep run)
SYSTEMS = {
    "tva": ("TVA", f"{SWEEP}/TVA/nowildfire_*"),
    "socal": ("SC_ESPRS",
              f"{SWEEP}/SC_ESPRS/wfpenalty_high_x10_*_nowildfire_dispatch"),
}
STEP_KM = 0.09


def load_grid(region):
    """Regular lon/lat grid of combined_level (0-3); -1 where no cell."""
    g = gpd.read_file(RISK_GPKG.format(region), ignore_geometry=True)
    lons, lats = np.sort(g.lon.unique()), np.sort(g.lat.unique())
    arr = np.full((len(lats), len(lons)), -1, dtype=int)
    arr[np.searchsorted(lats, g.lat), np.searchsorted(lons, g.lon)] = \
        g.combined_level.astype(int)
    half = (np.diff(lons).min() / 2, np.diff(lats).min() / 2)
    return lons, lats, arr, half


def nearest(axis, v):
    i = np.clip(np.searchsorted(axis, v), 1, len(axis) - 1)
    return np.where(np.abs(axis[i - 1] - v) <= np.abs(axis[i] - v), i - 1, i)


def km(lon1, lat1, lon2, lat2):
    p = np.pi / 180
    a = (np.sin((lat2 - lat1) * p / 2) ** 2 + np.cos(lat1 * p)
         * np.cos(lat2 * p) * np.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742.0 * np.arcsin(np.sqrt(a))


def class_shares(r, lons, lats, arr, half):
    n = int(np.ceil(r.length_km / STEP_KM)) + 1
    lo = np.linspace(r.from_lon, r.to_lon, n)
    la = np.linspace(r.from_lat, r.to_lat, n)
    i, j = nearest(lats, la), nearest(lons, lo)
    c = arr[i, j]
    # off the grid entirely (beyond the outer cells) -> outside
    off = (np.abs(lons[j] - lo) > half[0]) | (np.abs(lats[i] - la) > half[1])
    c = np.where(off, -1, c)
    out = {f"share_{k}": float(np.mean(c == lvl))
           for lvl, k in enumerate(CLASS_ORDER)}
    out["share_outside"] = float(np.mean(c < 0))
    out["n_samples"] = n
    return out


def main():
    for region in REGIONS:
        sys_tag, run_glob = SYSTEMS[region]
        run = glob.glob(run_glob)[0]
        lines = pd.read_csv(os.path.join(OUT_DIR, "data",
                                         f"{sys_tag}_expandable_lines.csv"))
        nodes = pd.read_csv(os.path.join(run, "node_coordinates.csv")
                            ).set_index("node")
        sienna = pd.read_csv(os.path.join(run, "summary",
                                          "input_transmission.csv"))

        missing = set(lines.from_bus) | set(lines.to_bus)
        missing -= set(nodes.index)
        if missing:
            raise SystemExit(f"[{region}] {len(missing)} buses lack "
                             f"coordinates, e.g. {sorted(missing)[:3]}")
        for end in ("from", "to"):
            xy = nodes.loc[lines[f"{end}_bus"], ["lon", "lat"]].to_numpy()
            lines[f"{end}_lon"], lines[f"{end}_lat"] = xy[:, 0], xy[:, 1]
        lines["length_km"] = km(lines.from_lon, lines.from_lat,
                                lines.to_lon, lines.to_lat).round(4)
        lines["in_sienna_inputs"] = lines.name.isin(sienna.name)

        lons, lats, arr, half = load_grid(region)
        sh = pd.DataFrame([class_shares(r, lons, lats, arr, half)
                           for r in lines.itertuples()])
        cs = pd.concat([lines, sh], axis=1)
        tot = cs[[f"share_{k}" for k in CLASS_ORDER + ["outside"]]].sum(1)
        assert np.allclose(tot, 1.0), "class shares do not sum to 1"

        f = os.path.join(PRODUCT_DIR,
                         f"{region}_existing_line_class_shares.csv")
        cs.to_csv(f, index=False)
        w = cs.length_km
        print(f"[{region}] {len(cs):,} lines ({(~cs.in_sienna_inputs).sum()} "
              f"not in Sienna inputs), {w.sum():,.0f} km, "
              f"{(w == 0).sum()} zero-length -> {os.path.basename(f)}")
        print("   length-weighted shares: " + ", ".join(
            f"{k} {np.average(cs[f'share_{k}'], weights=w):.1%}"
            for k in CLASS_ORDER + ["outside"]))

        for h in HIGHS:
            m = np.linspace(1.0, float(h), 4)
            mult = cs.share_outside + sum(
                mi * cs[f"share_{k}"] for k, mi in zip(CLASS_ORDER, m))
            out = cs[["name", "from_bus", "to_bus", "voltage_kv",
                      "length_km"]].copy()
            out["multiplier"] = mult.round(6)
            out["pct_increase"] = (100 * (mult - 1)).round(3)
            out["in_sienna_inputs"] = cs.in_sienna_inputs
            assert out.multiplier.between(1 - 1e-9, h + 1e-9).all()
            name = (f"{region}_existing_line_multipliers_high_of_"
                    f"{high_tag(h)}.csv")
            out.to_csv(os.path.join(PRODUCT_DIR, name), index=False)
            print(f"   saved {name}: median +{out.pct_increase.median():.1f}%"
                  f", max +{out.pct_increase.max():.0f}%")


if __name__ == "__main__":
    main()
