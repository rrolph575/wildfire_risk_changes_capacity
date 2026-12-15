"""System cost and local-vs-remote build-out across the wildfire-penalty sweep.

Answers two questions for each region (TVA, SoCal) and each penalty multiplier:

  Q1  Does the model build more LOCAL generation instead of remote generation
      plus transmission? Built generation MW (change vs the no-penalty
      baseline) is binned by distance from the region's demand-weighted load
      center, next to the change in built transmission MW.
  Q2  What does the penalty do to system cost, and what do the lines each
      penalty run chose ACTUALLY cost? Every line built in a run is re-priced
      at its ORIGINAL (unpenalized) $/MW, taken from the no-penalty run's
      input_transmission.csv (= reVRt route cost before the wildfire
      multiplier). The difference to the penalized price is the penalty.

Cost bases are not mixed: 'objective' items are as optimized and discounted to
the base year; 'overnight' items are built MW x $/MW, undiscounted. The
unserved-energy penalty (1e8 $/MWh) is left out of every system-cost number.

Inputs (read only): jpotts's sweep runs, summary/*.csv and node_coordinates.csv
  (SWEEP env, default /projects/alcaps/jpotts/wildfire_cost_penalty_future_with_fuel)
  plus, for checks only, outputs/cost_penalty_future_with_fuel/
  <region>_route_endpoint_costs.csv and ..._high_of_10.csv,
  <region>_existing_line_multipliers_high_of_10.csv.

Outputs (VIZ_DIR env, default outputs/sweep_viz_upgrade_penalty/):
  <region>_system_cost_by_multiplier.csv  one row per run: costs + MW by kind
  <region>_built_lines_original_vs_penalized_x10.csv  lines built at x10,
      original vs penalized $, and Marie's whole-route cost before penalty
  <region>_generation_by_distance.csv     built generation MW per distance bin
  sweep_system_cost.png                   both regions, 2 panels each
  sweep_system_cost_costs.png, sweep_generation_by_distance.png  the same
      panels split by kind (TVA left, SoCal right), for slides

Run (seconds, login node OK):
  REGIONS="tva socal" /home/rrolph/.conda-envs/rev/bin/python sweep_system_cost.py
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from existing_line_upgrade_multipliers import OUT_DIR
from sweep_results import REGIONS, runs

VIZ_DIR = os.environ.get(
    "VIZ_DIR", os.path.join(OUT_DIR, "outputs", "sweep_viz_upgrade_penalty"))
COST_DIR = os.path.join(OUT_DIR, "outputs", "cost_penalty_future_with_fuel")
NAME = {"tva": "TVA", "socal": "SoCal"}
BINS_KM = [0, 100, 300, np.inf]
BIN_LABELS = ["< 100 km", "100-300 km", "> 300 km"]
BIN_COLORS = ["#2b8cbe", "#fdae61", "#d7191c"]


def summ(path, f):
    return pd.read_csv(os.path.join(path, "summary", f))


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def load_center(path):
    """Demand-weighted (annual MWh) lon/lat of the baseline run."""
    ns = summ(path, "nodal_summary.csv")
    xy = pd.read_csv(os.path.join(path, "node_coordinates.csv"))
    d = ns.merge(xy, on="node")
    w = d.annual_demand_mwh
    assert w.sum() > 0
    return np.average(d.lon, weights=w), np.average(d.lat, weights=w)


def orig_cost_per_mw(base_path):
    """name -> unpenalized $/MW, from the no-penalty run's inputs."""
    it = summ(base_path, "input_transmission.csv")
    it = it[it.branch_type == "Line"]
    return it.set_index("name").capital_cost_usd_per_mw


def built_lines(path):
    tc = summ(path, "transmission_capacity.csv")
    tc = tc[(tc.branch_type == "Line") & (tc.build_capacity_mw > 0)].copy()
    tc["kind"] = tc.status.map({"candidate": "new", "existing": "upgrade"})
    return tc


def check_multipliers(region, base_path, x10_path):
    """x10 $/MW / baseline $/MW must equal our high_of_10 multipliers."""
    a = summ(base_path, "input_transmission.csv").set_index("name")
    b = summ(x10_path, "input_transmission.csv").set_index("name")
    r = (b.capital_cost_usd_per_mw / a.capital_cost_usd_per_mw).dropna()
    # upgrades: by line name
    up = pd.read_csv(os.path.join(
        COST_DIR, f"{region}_existing_line_multipliers_high_of_10.csv"))
    m = up.set_index("name").multiplier.reindex(r.index).dropna()
    err_up = (r.loc[m.index] - m).abs().max() if len(m) else np.nan
    # new lines: by endpoint pair + voltage, either orientation
    ep = pd.read_csv(os.path.join(
        COST_DIR, f"{region}_route_endpoint_costs_high_of_10.csv"))
    ep["mult"] = 1 + ep.pct_increase / 100
    key = {}
    for s, e, v, mu in zip(ep.start_BusName, ep.end_BusName, ep.voltage,
                           ep.mult):
        key[(s, e, float(v))] = key[(e, s, float(v))] = mu
    cand = a[a.status == "candidate"]
    got = []
    for n, row in cand.iterrows():
        mu = key.get((row.from_node, row.to_node, float(row.voltage_kv)))
        if mu is not None and n in r.index:
            got.append(abs(r[n] - mu) / mu)
    err_new = max(got) if got else np.nan
    print(f"   check x10/baseline $/MW vs high_of_10 multipliers: "
          f"upgrades n={len(m)} max abs err={err_up:.2g}; "
          f"new lines n={len(got)}/{len(cand)} max rel err={err_new:.2g}")
    return key


def route_cost_before(region):
    """(from, to, kV) -> Marie's whole-route cost before penalty, $."""
    ep = pd.read_csv(os.path.join(COST_DIR,
                                  f"{region}_route_endpoint_costs.csv"))
    out = {}
    for s, e, v, c in zip(ep.start_BusName, ep.end_BusName, ep.voltage,
                          ep.cost_before_penalty):
        out[(s, e, float(v))] = out[(e, s, float(v))] = c
    return out


def gen_by_distance(path, center, xy):
    g = summ(path, "generation_capacity.csv")
    g = g[g.build_capacity_mw > 0].merge(xy, on="node", how="left")
    assert g.lon.notna().all(), "generator node without coordinates"
    g["dist_km"] = haversine_km(g.lon, g.lat, *center)
    g["bin"] = pd.cut(g.dist_km, BINS_KM, labels=BIN_LABELS, right=False)
    return g.groupby("bin", observed=False).build_capacity_mw.sum()


def region_tables(region):
    rs = runs(region)
    base_path = rs[0][2]
    orig = orig_cost_per_mw(base_path)
    center = load_center(base_path)
    xy = pd.read_csv(os.path.join(base_path, "node_coordinates.csv"))
    print(f"[{region}] {len(rs) - 1} penalty runs; load center "
          f"{center[0]:.2f}, {center[1]:.2f}")
    rc = route_cost_before(region)
    x10 = [p for lab, m, p in rs if m == 10]
    if x10:
        check_multipliers(region, base_path, x10[0])

    rows, gen_rows = [], []
    for label, m, path in rs:
        cs = summ(path, "cost_summary.csv").set_index("item").value_usd
        tl = built_lines(path)
        tl["orig_usd_per_mw"] = tl.name.map(orig)
        assert tl.orig_usd_per_mw.notna().all(), "built line not in baseline"
        tl["pen_usd"] = tl.build_capacity_mw * tl.capital_cost_usd_per_mw
        tl["orig_usd"] = tl.build_capacity_mw * tl.orig_usd_per_mw
        # overnight_investment_usd in the file must equal MW x penalized $/MW
        assert np.allclose(tl.pen_usd, tl.overnight_investment_usd, rtol=1e-4)  # CSV rounds tiny MW
        row = {
            "run": label, "mult": m,
            "objective_excl_unserved_usd": cs["objective_value"]
            - cs["operation_terms_unserved_energy_penalty"],
            "investment_terms_usd": cs["investment_terms"],
            "operation_excl_unserved_usd": cs["operation_terms_excluding_penalty"],
            "unserved_penalty_usd": cs["operation_terms_unserved_energy_penalty"],
            "overnight_generation_usd": cs["overnight_investment_generation"],
            "overnight_storage_usd": cs["overnight_investment_storage"],
            "overnight_transmission_penalized_usd":
                cs["overnight_investment_transmission"],
        }
        for k in ("new", "upgrade"):
            t = tl[tl.kind == k]
            row[f"{k}_mw"] = t.build_capacity_mw.sum()
            row[f"{k}_penalized_usd"] = t.pen_usd.sum()
            row[f"{k}_original_usd"] = t.orig_usd.sum()
        # METHOD A (user's choice 2026-12-11): a built new line costs Marie's
        # WHOLE route cost before penalty, however many MW Sienna built on it.
        # Sienna itself costs MW x $/MW (method B, *_original_usd above).
        nl = tl[tl.kind == "new"]
        full = [rc.get((a, b, float(v)), np.nan) for a, b, v in
                zip(nl.from_node, nl.to_node, nl.voltage_kv)]
        assert not np.isnan(full).any(), "built new line without a route cost"
        row["n_new_lines"] = len(nl)
        row["new_full_route_original_usd"] = float(np.sum(full))
        # upgrades are not in Marie's routes: original $/MW x MW built
        row["real_transmission_usd"] = (row["new_full_route_original_usd"]
                                        + row["upgrade_original_usd"])
        row["real_generation_storage_usd"] = (
            cs["overnight_investment_generation"]
            + cs["overnight_investment_storage"])
        row["real_build_total_usd"] = (row["real_transmission_usd"]
                                       + row["real_generation_storage_usd"])
        row["overnight_transmission_original_usd"] = (
            row["new_original_usd"] + row["upgrade_original_usd"])
        row["lines_penalized_usd"] = (
            row["new_penalized_usd"] + row["upgrade_penalized_usd"])
        row["penalty_on_transmission_usd"] = (
            row["lines_penalized_usd"]
            - row["overnight_transmission_original_usd"])
        # transformers etc. are in the file total but not in our line sums
        row["overnight_transmission_other_usd"] = (
            cs["overnight_investment_transmission"]
            - row["new_penalized_usd"] - row["upgrade_penalized_usd"])
        rows.append(row)
        gb = gen_by_distance(path, center, xy)
        gen_rows.append({"run": label, "mult": m,
                         **{f"gen_mw_{b}": gb[b] for b in BIN_LABELS},
                         "gen_mw_total": gb.sum()})
        if m == 10:
            x10_lines = tl
    df = pd.DataFrame(rows)
    gdf = pd.DataFrame(gen_rows)
    for c in df.columns[2:]:
        df[f"d_{c}"] = df[c] - df[c].iloc[0]
    for c in gdf.columns[2:]:
        gdf[f"d_{c}"] = gdf[c] - gdf[c].iloc[0]

    # lines built at x10: original vs penalized, plus Marie's route cost
    if x10:
        t = x10_lines.copy()
        t["route_cost_before_penalty_usd"] = [
            rc.get((a, b, float(v)), np.nan) if k == "new" else np.nan
            for a, b, v, k in zip(t.from_node, t.to_node, t.voltage_kv, t.kind)]
        t["multiplier"] = t.capital_cost_usd_per_mw / t.orig_usd_per_mw
        t = t.rename(columns={"build_capacity_mw": "build_mw",
                              "capital_cost_usd_per_mw": "pen_usd_per_mw"})
        t = t[["name", "kind", "from_node", "to_node", "voltage_kv",
               "build_mw", "max_capacity_mw", "orig_usd_per_mw",
               "pen_usd_per_mw", "multiplier", "orig_usd", "pen_usd",
               "route_cost_before_penalty_usd"]]
        t = t.sort_values(["kind", "pen_usd"], ascending=[True, False])
        t.to_csv(os.path.join(
            VIZ_DIR, f"{region}_built_lines_original_vs_penalized_x10.csv"),
            index=False)
    df.to_csv(os.path.join(VIZ_DIR, f"{region}_system_cost_by_multiplier.csv"),
              index=False)
    gdf.to_csv(os.path.join(VIZ_DIR, f"{region}_generation_by_distance.csv"),
               index=False)
    return df, gdf


def draw_cost(a1, region, df):
    """Real build cost of each penalty run's system, no wildfire multipliers:
    new lines at Marie's full route cost (method A), upgrades at original
    $/MW x MW, generation + storage as built (never penalized). Overnight."""
    p = df.iloc[1:]
    x = p.mult
    B = 1e9
    a1.plot(x, p.d_real_build_total_usd / B, "k-o",
            label="total build cost (transmission + generation)")
    a1.plot(x, p.d_new_full_route_original_usd / B, "-o", color="#d7191c",
            label="new lines (full route cost, no penalty)")
    a1.plot(x, p.d_upgrade_original_usd / B, "--s", color="#d7191c",
            mfc="white", label="line upgrades (original $/MW × MW)")
    a1.plot(x, p.d_real_generation_storage_usd / B, "-s", color="#1a9641",
            label="generation + storage")
    a1.plot(x, p.d_operation_excl_unserved_usd / B, ":^", color="grey",
            label="operation (discounted; not in total)")
    a1.axhline(0, color="k", lw=0.6)
    a1.set_xlabel("penalty multiplier on high-risk class (×)")
    a1.set_ylabel("change vs no-penalty run (billion $)")
    a1.set_title(f"{NAME[region]}: real cost of the penalty-built system")
    a1.legend(fontsize=7.5, loc="upper left")


def draw_gen(a2, region, df, gdf):
    p = df.iloc[1:]
    g = gdf.iloc[1:]
    w = 0.25
    for i, (b, c) in enumerate(zip(BIN_LABELS, BIN_COLORS)):
        a2.bar(g.mult + (i - 1) * w, g[f"d_gen_mw_{b}"], w, color=c,
               label=f"generation {b} from load center")
    a2.plot(p.mult, p.d_new_mw, "k-o", label="new lines (MW)")
    a2.plot(p.mult, p.d_upgrade_mw, "k--s", mfc="white",
            label="line upgrades (MW)")
    a2.axhline(0, color="k", lw=0.6)
    a2.set_xlabel("penalty multiplier on high-risk class (×)")
    a2.set_ylabel("change in built MW vs no-penalty run")
    a2.set_title(f"{NAME[region]}: generation by distance vs transmission")
    a2.legend(fontsize=7.5, loc="lower left")


def save(fig, name):
    fig.tight_layout()
    out = os.path.join(VIZ_DIR, name)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print("wrote", out)


def plot(results):
    """All panels in one figure, plus one figure per panel kind (for slides;
    regions side by side)."""
    n = len(results)
    fig, axes = plt.subplots(n, 2, figsize=(13, 4.6 * n), squeeze=False)
    for (region, (df, gdf)), (a1, a2) in zip(results.items(), axes):
        draw_cost(a1, region, df)
        draw_gen(a2, region, df, gdf)
    save(fig, "sweep_system_cost.png")
    for name, draw in (("sweep_system_cost_costs.png", "cost"),
                       ("sweep_generation_by_distance.png", "gen")):
        fig, axes = plt.subplots(1, n, figsize=(6.5 * n, 4.6), squeeze=False)
        for (region, (df, gdf)), ax in zip(results.items(), axes[0]):
            if draw == "cost":
                draw_cost(ax, region, df)
            else:
                draw_gen(ax, region, df, gdf)
        save(fig, name)



def main():
    os.makedirs(VIZ_DIR, exist_ok=True)
    results = {r: region_tables(r) for r in REGIONS}
    for r, (df, gdf) in results.items():
        cols = ["run", "d_objective_excl_unserved_usd",
                "d_overnight_transmission_original_usd",
                "penalty_on_transmission_usd", "d_operation_excl_unserved_usd",
                "d_new_mw", "d_upgrade_mw"]
        print(f"\n[{r}] ($M / MW)")
        show = df[cols].copy()
        for c in cols[1:5]:
            show[c] = (show[c] / 1e6).round(0)
        print(show.round(1).to_string(index=False))
        print(gdf[["run"] + [f"d_gen_mw_{b}" for b in BIN_LABELS]]
              .round(0).to_string(index=False))
    plot(results)


if __name__ == "__main__":
    main()
