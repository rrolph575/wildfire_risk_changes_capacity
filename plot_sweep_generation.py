"""
Generation capacity across jpotts's Sienna wildfire-penalty sweep: how much
new generation (and storage) each technology builds as the penalty
multiplier rises, and where the builds move.

DATA (per run, small files only): summary/generation_capacity.csv (one row per
unit; candidate rows carry build_capacity_mw), summary/storage_capacity.csv
(build_power_mw), node_coordinates.csv (lon/lat of every bus). Runs come from
sweep_results.runs(): the no-penalty baseline is plotted at multiplier 1.

TECHNOLOGY = technology_type / fuel / prime_mover, mapped to a short label
(Wind, Solar PV, Gas CT, ...). Each technology keeps one color in every
figure and region.

PLANT NETTING: many unit-level changes are solver ties between identical
sibling units (e.g. TVA Magnolia T2 +147 MW / T3 -147 MW at x10). Candidate
units of the same technology whose buses lie within NET_KM (2 km) of each
other are grouped into one plant (single linkage) and their changes summed.
Plant changes smaller than MIN_MW (5 MW) are not drawn.

OUTPUTS (outputs/sweep_viz/):
  * <region>_generation_change.png -- change in built MW vs the baseline,
        one line per technology that changes, against the multiplier;
        technologies that never change are listed under the plot.
  * <region>_generation_change_map_x10.png -- net change by plant at x10 over
        the risk classes. The map extent follows the built lines, widened by at
        most MAX_WIDEN_DEG for changed plants; plants farther out (e.g. TVA's
        Yum Yum Sol near Sioux City) are listed in a note on the map and still
        counted in the title totals. Lines for context, colored as on the reroute maps
        (blue and green are used by no technology): blue = built in both
        runs; green = added at x10 (the model's
        response to the wildfire cost penalty; PENALIZED names what it was on:
        new lines only in the first sweep, new lines and upgrades in the
        rerun, picked from VIZ_DIR); black = built only in the baseline, i.e.
        dropped at x10. Line style = kind, as on the reroute maps: new line
        >= 230 kV solid (its route), upgrade < 230 kV dashed (straight).
        Width ~ sqrt(MW). Upgrades whose two buses share
        a point are dots in the same colors (hollow = dropped). Circle area ~ |MW|; filled = more built, hollow = less
        built; every drawn plant is labeled with its net change, placed
        clear of other labels, circles and the size key (place_labels; a
        thin gray leader line when the label sits away from its circle).
  * sweep_generation_by_tech.csv -- region, run, mult, tech, build_mw,
        delta_mw (vs baseline). Includes storage (power MW).
  * sweep_generation_by_plant.csv -- region, run, mult, tech, plant, lon,
        lat, build_mw, delta_mw, for plants whose build ever changes > 1 MW.

Seconds, login node, `rev` env, after the route caches exist (the map reuses
plot_sweep_reroute_maps.Region for the background and lines):
    REGIONS="tva socal" python plot_sweep_generation.py
"""

import os
import re

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from existing_line_upgrade_multipliers import CLASS_ORDER
from plot_sweep_reroute_maps import STATUS_COLOR, Region, lighten, width
from plot_sweep_exposure_curve import end_labels, style
from regional_absolute_risk_maps import CLASS_COLORS, STATES_PATH
from sweep_results import REGIONS, VIZ_DIR, runs

# what the sweep's penalty was applied to (legend text): the first sweep
# (outputs/sweep_viz) penalized new lines only, the rerun
# (outputs/sweep_viz_upgrade_penalty) new lines and upgrades
PENALIZED = ("new lines and upgrades" if "upgrade_penalty" in VIZ_DIR
             else "new lines")

NET_KM = 2.0
MIN_MW = 5.0
MAP_MULT = 10.0
MAX_WIDEN_DEG = 2.0   # widen the map at most this far beyond the lines for a plant
REGION_LABEL = {"tva": "TVA", "socal": "SoCal"}
TEXT = "#191919"
TEXT2 = "#666666"

# fixed color per technology (reference categorical palette, fixed order)
# Blue and green are reserved for line status (built in both runs / added),
# shared with plot_sweep_reroute_maps.py, so no technology uses them. Red and
# magenta are close, but Nuclear/Storage are TVA-only and Gas GT SoCal-only,
# so they never share a figure. Hydro and Gas CC never change (grey if so).
TECH_COLOR = {"Storage": "#ee7fac", "Gas CT": "#f47230", "Wind": "#6a4ce2",
              "Solar PV": "#f2a600", "Gas GT": "#ee7fac", "Nuclear": "#ec4647"}
OTHER_COLOR = "#7a7a7a"
UPGRADE_DASH = (0, (3, 1.5))   # as on the reroute maps


def tech_label(tt, fuel, pm):
    if pm == "HY":
        return "Hydro"
    if pm.startswith("PV"):
        return "Solar PV"
    if pm == "WT":
        return "Wind"
    if fuel == "NATURAL_GAS":
        return {"CC": "Gas CC", "CT": "Gas CT", "GT": "Gas GT",
                "ST": "Gas steam"}.get(pm, f"Gas {pm}")
    return fuel.replace("_", " ").title()


def plant_name(node):
    """'1MAGNOL T3_364763' -> 'MAGNOL'; 'MNTV-G3A_24921' -> 'MNTV-G3A'."""
    name = node.rsplit("_", 1)[0] if node.rsplit("_", 1)[-1].isdigit() \
        else node
    toks = name.split()
    if len(toks) > 1 and any(c.isdigit() for c in toks[-1]):
        toks = toks[:-1]
    name = " ".join(toks)
    name = name[1:] if name[:1].isdigit() and len(name) > 1 else name
    short = re.sub(r"[-_ ][A-Z]{0,3}\d+[A-Z]*$", "", name)    # MNTV-G3A
    short = re.sub(r"\d+[A-Z]?$", "", short)                  # VALLEY7G
    return short or name


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = (np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2)
         * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def cluster(lon, lat, km):
    """Single-linkage groups of points within km of each other."""
    n = len(lon)
    lab = np.arange(n)
    d = haversine_km(lon[:, None], lat[:, None], lon[None, :], lat[None, :])
    changed = True
    while changed:                       # propagate min label over links
        new = np.where(d <= km, lab[None, :], n).min(1)
        changed = (new != lab).any()
        lab = new
    return lab


def load_units(region):
    """Long table of candidate generator units + storage, every run."""
    frames, coords = [], None
    for label, m, path in runs(region):
        g = pd.read_csv(os.path.join(path, "summary",
                                     "generation_capacity.csv"))
        g = g[g.status == "candidate"]
        g = g.assign(tech=[tech_label(*t) for t in zip(
            g.technology_type, g.fuel, g.prime_mover)],
            build_mw=g.build_capacity_mw)
        s = pd.read_csv(os.path.join(path, "summary", "storage_capacity.csv"))
        s = s[s.status == "candidate"].assign(tech="Storage",
                                              build_mw=lambda x: x.build_power_mw)
        u = pd.concat([g, s])[["name", "tech", "node", "build_mw"]]
        frames.append(u.assign(run=label, mult=m))
        if coords is None:
            coords = pd.read_csv(os.path.join(path, "node_coordinates.csv")
                                 ).set_index("node")
    u = pd.concat(frames, ignore_index=True)
    miss = set(u.node) - set(coords.index)
    if miss:
        raise SystemExit(f"[{region}] {len(miss)} generator buses lack "
                         f"coordinates, e.g. {sorted(miss)[:3]}")
    return u.join(coords, on="node")


def plants(u):
    """Net unit builds into plants (same tech, buses within NET_KM)."""
    sites = u.drop_duplicates("name")[["name", "tech", "node", "lon", "lat"]]
    out = []
    for tech, s in sites.groupby("tech"):
        lab = cluster(s.lon.to_numpy(), s.lat.to_numpy(), NET_KM)
        out.append(s.assign(pid=[f"{tech}|{i}" for i in lab]))
    sites = pd.concat(out).set_index("name")
    u = u.join(sites[["pid"]], on="name")
    p = u.groupby(["run", "mult", "tech", "pid"], as_index=False).agg(
        build_mw=("build_mw", "sum"), lon=("lon", "mean"),
        lat=("lat", "mean"))
    base = p[p.run == "baseline"].set_index("pid").build_mw
    p["delta_mw"] = p.build_mw - p.pid.map(base)
    # name each plant after its unit with the largest swing across runs
    sw = u.groupby(["pid", "node"]).build_mw.agg(lambda x: x.max() - x.min())
    top = sw.reset_index().sort_values("build_mw").groupby("pid").node.last()
    p["plant"] = p.pid.map(top).map(plant_name)
    return p


def by_tech(u, region):
    t = u.groupby(["run", "mult", "tech"], as_index=False).build_mw.sum()
    base = t[t.run == "baseline"].set_index("tech").build_mw
    t["delta_mw"] = t.build_mw - t.tech.map(base)
    return t.assign(region=region).sort_values(["mult", "tech"])


def color(tech):
    return TECH_COLOR.get(tech, OTHER_COLOR)


def change_figure(t, region):
    moving = t.groupby("tech").delta_mw.apply(lambda d: d.abs().max() > 1)
    techs = list(moving[moving].index)
    still = list(moving[~moving].index)
    base = t[t.run == "baseline"].set_index("tech").build_mw
    xmax = t.mult.max()
    fig, ax = plt.subplots(figsize=(8, 4.4))
    labels = []
    ax.axhline(0, color="#9a9a9a", lw=0.8, zorder=1)
    for tech in techs:
        d = t[t.tech == tech]
        ax.plot(d.mult, d.delta_mw, color=color(tech), lw=2, marker="o",
                ms=4, zorder=3)
        labels.append((d.delta_mw.iloc[-1],
                       f"{tech} (base {base[tech]:,.0f} MW)"))
    style(ax)
    lo = min(0, t[t.tech.isin(techs)].delta_mw.min())
    hi = max(0, t[t.tech.isin(techs)].delta_mw.max())
    pad = 0.12 * max(hi - lo, 10)
    ax.set_ylim(lo - pad, hi + pad)
    end_labels(ax, xmax, labels)
    ticks = sorted(t.mult.unique())
    ax.set_xticks(ticks)
    ax.set_xticklabels(["base"] + ["" if m == 1.5 else f"×{m:g}"
                                   for m in ticks[1:]])
    ax.set_xlim(0.7, xmax + 3.2)
    ax.set_xlabel("wildfire penalty multiplier", fontsize=8.5, color=TEXT)
    ax.set_ylabel("change in built MW vs no-penalty baseline", fontsize=8.5,
                  color=TEXT)
    tot = t[(t.run == "baseline") & (t.tech != "Storage")].build_mw.sum()
    ax.set_title(f"{REGION_LABEL[region]}: new generation and storage built, "
                 f"change by technology (baseline builds {tot:,.0f} MW of "
                 "generation)", fontsize=10, color=TEXT, loc="left")
    note = ("No change (< 1 MW) at any multiplier: " + ", ".join(still)
            + ".   " if still else "")
    note += ("Storage is power MW. x-axis: base = no penalty; the unlabeled "
             "tick is ×1.5.")
    fig.text(0.01, 0.0, note, fontsize=8, color=TEXT2, va="bottom",
             wrap=True)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    return fig


def change_map(R, p, region):
    run = [r for r in R.runs if R.mult[r] == MAP_MULT][0]
    d_all = p[(p.run == run) & (p.delta_mw.abs() >= MIN_MW)]
    # widen the reroute-map extent for changed plants, but at most
    # MAX_WIDEN_DEG; plants farther out are listed in a note instead
    near = ((d_all.lon > R.xlim[0] - MAX_WIDEN_DEG)
            & (d_all.lon < R.xlim[1] + MAX_WIDEN_DEG)
            & (d_all.lat > R.ylim[0] - MAX_WIDEN_DEG)
            & (d_all.lat < R.ylim[1] + MAX_WIDEN_DEG))
    d, far = d_all[near], d_all[~near]
    pad = 0.7                               # room for the largest circle
    x0, x1 = min(R.xlim[0], d.lon.min() - pad), max(R.xlim[1], d.lon.max() + pad)
    y0, y1 = min(R.ylim[0], d.lat.min() - pad), max(R.ylim[1], d.lat.max() + pad)
    if (x0, x1, y0, y1) != (*R.xlim, *R.ylim):
        R.xlim, R.ylim = (x0, x1), (y0, y1)
        R.states = gpd.read_file(STATES_PATH, bbox=(x0, y0, x1, y1)
                                 ).to_crs(4326)
        R.ratio = ((x1 - x0) * np.cos(np.deg2rad((y0 + y1) / 2)) / (y1 - y0))

    fig, ax = plt.subplots(figsize=(max(7, 6.6 * R.ratio), 6.6))
    R.draw(ax, run)                         # background (lines redrawn below)
    for art in list(ax.lines):
        art.remove()
    for n, (st, mw) in R.changes(run).items():
        x, y = R.geoms[n]
        c = STATUS_COLOR[st]
        ls = "-" if R.kind[n] == "new" else UPGRADE_DASH
        z = {"kept": 5, "dropped": 6, "added": 7}[st]
        if len(x) == 2 and x[0] == x[1] and y[0] == y[1]:
            ax.plot(x[:1], y[:1], "o", ms=max(3, 2 * width(mw, R.mw_max)),
                    mfc="white" if st == "dropped" else c, mec=c, mew=1,
                    zorder=z)
            continue
        ax.plot(x, y, color=c, lw=width(mw, R.mw_max), ls=ls,
                solid_capstyle="round", dash_capstyle="butt", zorder=z)
    ax.set_title("")
    smax = max(d.delta_mw.abs().max(), 1.0)
    area = lambda mw: 30 + 900 * abs(mw) / smax
    labels = []                    # placed after the legends, see below
    for r in d.sort_values("delta_mw", key=abs, ascending=False).itertuples():
        c = color(r.tech)
        if r.delta_mw > 0:
            ax.scatter(r.lon, r.lat, s=area(r.delta_mw), fc=c, ec="white",
                       lw=0.8, zorder=10)
        else:
            ax.scatter(r.lon, r.lat, s=area(r.delta_mw), fc="none", ec=c,
                       lw=2.2, zorder=10)
        labels.append((f"{r.plant} {r.delta_mw:+,.0f}", r.lon, r.lat,
                       np.sqrt(area(r.delta_mw)) / 2))   # radius, points
    if len(far):
        ax.text(0.99, 0.99, "Not on map (far outside the region):\n" + "\n".join(
                    f"{r.plant} {r.delta_mw:+,.0f} MW ({r.tech}, "
                    f"{r.lon:.1f}, {r.lat:.1f})" for r in far.itertuples())
                + "\nincluded in the totals above",
                transform=ax.transAxes, ha="right", va="top", fontsize=7.5,
                color=TEXT, zorder=12,
                bbox=dict(fc="white", ec="0.8", alpha=0.9, pad=3))
    gain = d_all[d_all.delta_mw > 0].delta_mw.sum()
    loss = d_all[d_all.delta_mw < 0].delta_mw.sum()
    ax.set_title(f"{REGION_LABEL[region]}: change in built generation by plant "
                 f"at ×{MAP_MULT:g} vs no-penalty baseline   "
                 f"(+{gain:,.0f} / {loss:,.0f} MW)", fontsize=11, color=TEXT,
                 loc="left")

    techs = list(dict.fromkeys(d.sort_values("tech").tech))
    h = [Line2D([], [], marker="o", ls="", ms=8, mfc=color(t), mec="white",
                label=t) for t in techs]
    h += [Line2D([], [], marker="o", ls="", ms=8, mfc=TEXT2, mec="white",
                 label="more built"),
          Line2D([], [], marker="o", ls="", ms=8, mfc="none", mec=TEXT2,
                 mew=2, label="less built")]
    h.append(Line2D([], [], color=STATUS_COLOR["kept"], lw=2,
                    label="built in both runs"))
    h.append(Line2D([], [], color=STATUS_COLOR["added"], lw=2,
                    label=f"added at ×{MAP_MULT:g} (response to the "
                          f"wildfire cost penalty on {PENALIZED})"))
    h.append(Line2D([], [], color=STATUS_COLOR["dropped"], lw=2,
                    label=f"dropped at ×{MAP_MULT:g} (baseline only)"))
    h.append(Line2D([], [], color=TEXT2, lw=1.8,
                    label="new line ≥ 230 kV (route)"))
    h.append(Line2D([], [], color=TEXT2, lw=1.8, ls=UPGRADE_DASH,
                    dash_capstyle="butt", label="upgrade < 230 kV (straight)"))
    h.append(Line2D([], [], marker="o", ls="", ms=5, mfc="white",
                    mec=STATUS_COLOR["dropped"],
                    label="dot = upgrade whose two buses share one map "
                          "point; hollow = dropped"))
    h += [Patch(fc=lighten(CLASS_COLORS[k]), ec="0.6", lw=0.4,
                label=f"{k} risk") for k in CLASS_ORDER]
    fig.legend(handles=h, loc="lower center", ncol=4, fontsize=7.5,
               frameon=False, bbox_to_anchor=(0.5, -0.10), labelcolor=TEXT,
               title=(f"color = technology · filled = more, hollow = less "
                      f"· area ~ MW · units within {NET_KM:g} km netted into "
                      f"one plant · changes < {MIN_MW:g} MW not drawn"),
               title_fontproperties={"size": 8})
    key = [Line2D([], [], marker="o", ls="", mfc="none", mec=TEXT2,
                  ms=np.sqrt(area(mw)), label=f"{mw:,.0f} MW")
           for mw in (smax / 4, smax)]
    ax.legend(handles=key, loc="lower left", fontsize=7.5, labelcolor=TEXT,
              title="size", title_fontsize=7.5, borderpad=1.0,
              labelspacing=1.6, handletextpad=1.4, framealpha=0.85,
              edgecolor="0.8")
    place_labels(ax, labels)
    return fig


def place_labels(ax, labels):
    """Label each plant (largest first) at the first spot that overlaps no
    placed label, plant circle, size key or note: beside the circle in 8
    directions, then farther out with a thin leader line. If no spot is
    free, the label goes right of its circle anyway."""
    fig = ax.figure
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    px = fig.dpi / 72                                   # pixels per point
    circles = [(*ax.transData.transform((x, y)), (r + 1) * px)
               for _, x, y, r in labels]
    taken = [t.get_window_extent(rend) for t in ax.texts]
    if ax.get_legend():
        taken.append(ax.get_legend().get_window_extent(rend))
    frame = ax.get_window_extent(rend)

    def hits_circle(bb):
        for cx, cy, cr in circles:
            nx, ny = min(max(cx, bb.x0), bb.x1), min(max(cy, bb.y0), bb.y1)
            if np.hypot(cx - nx, cy - ny) < cr:
                return True
        return False

    def put(text, x, y, rad, ux, uy, extra, leader=False):
        d = rad + extra
        return ax.annotate(
            text, (x, y), xytext=(ux * d, uy * d), textcoords="offset points",
            ha="left" if ux > 0 else "right",
            va="center" if abs(uy) < 1 else ("bottom" if uy > 0 else "top"),
            fontsize=7.5, color=TEXT, zorder=11,
            bbox=dict(fc="white", ec="none", alpha=0.75, pad=1),
            arrowprops=None if not leader else dict(
                arrowstyle="-", color=TEXT2, lw=0.6, shrinkA=0,
                shrinkB=rad))

    dirs = [(1, 0.5), (-1, 0.5), (1, -0.5), (-1, -0.5),
            (0.3, 1), (-0.3, 1), (0.3, -1), (-0.3, -1)]
    for text, x, y, rad in labels:
        placed = None
        for extra in (3, 14, 28, 44, 62):
            for ux, uy in dirs:
                # measured without the leader (its extent would include it)
                a = put(text, x, y, rad, ux, uy, extra)
                bb = a.get_window_extent(rend)
                a.remove()
                if (frame.x0 <= bb.x0 and bb.x1 <= frame.x1
                        and frame.y0 <= bb.y0 and bb.y1 <= frame.y1
                        and not any(bb.overlaps(t) for t in taken)
                        and not hits_circle(bb)):
                    put(text, x, y, rad, ux, uy, extra, leader=extra > 3)
                    placed = bb
                    break
            if placed:
                break
        if placed is None:
            placed = put(text, x, y, rad, 1, 0.5, 3).get_window_extent(rend)
        taken.append(placed)


def save(fig, name):
    fig.savefig(os.path.join(VIZ_DIR, name), dpi=150, bbox_inches="tight",
                facecolor="white")
    plt.close(fig)
    print(f"   saved {name}")


def main():
    os.makedirs(VIZ_DIR, exist_ok=True)
    tech_rows, plant_rows = [], []
    for region in REGIONS:
        u = load_units(region)
        t = by_tech(u, region)
        p = plants(u).assign(region=region)
        swing = p.groupby("pid").delta_mw.apply(lambda d: d.abs().max() > 1)
        p = p[p.pid.map(swing)]
        tech_rows.append(t)
        plant_rows.append(p)
        print(f"[{region}] {u.name.nunique()} candidate units, "
              f"{p.pid.nunique()} plants change > 1 MW")
        save(change_figure(t, region), f"{region}_generation_change.png")
        save(change_map(Region(region), p, region),
             f"{region}_generation_change_map_x{MAP_MULT:g}.png")

    cols = ["region", "run", "mult", "tech", "build_mw", "delta_mw"]
    pd.concat(tech_rows)[cols].round(3).to_csv(
        os.path.join(VIZ_DIR, "sweep_generation_by_tech.csv"), index=False)
    cols = ["region", "run", "mult", "tech", "plant", "lon", "lat",
            "build_mw", "delta_mw"]
    pd.concat(plant_rows).sort_values(["region", "mult", "tech", "plant"])[
        cols].round(4).to_csv(
        os.path.join(VIZ_DIR, "sweep_generation_by_plant.csv"), index=False)
    print("   saved sweep_generation_by_tech.csv, sweep_generation_by_plant.csv")


if __name__ == "__main__":
    main()
