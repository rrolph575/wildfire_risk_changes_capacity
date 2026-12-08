"""
Corridor survival heatmap for jpotts's Sienna wildfire-penalty sweep: for
every built line whose MW changes across the sweep, how much is built in each
run (baseline, x1.5 ... x10).

LAYOUT: rows = lines whose built MW differs by more than CHANGE_MW between
any two runs (lines built identically in every run are left out; their count
is printed and noted on the figure). New candidate lines first, then upgrades;
within each block, rows are sorted by the line's high-risk share of length
(highest first), so the lines the penalty "should" push out sit on top.
Columns = runs in multiplier order.

CELL COLOUR = MW built as a % of that line's largest MW in any run (one-hue
ramp; empty = not built). Per-row scaling because new 500 kV lines carry
hundreds of MW while many upgrades carry tens; one shared scale would leave
the upgrades blank. Each row label gives the line's max MW, kind, voltage and
high-risk share; the CSV has the raw MW.

OUTPUTS (outputs/sweep_viz/), per region:
  * <region>_corridor_survival.png
  * <region>_corridor_survival.csv -- one row per plotted line: name, kind,
        voltage_kv, length_km, share_high, then built MW per run.

Seconds, login node, after the route cache exists (see sweep_results.py):
    REGIONS="tva socal" python plot_corridor_survival_heatmap.py
"""

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from sweep_results import REGIONS, VIZ_DIR, load

CHANGE_MW = 1.0
REGION_LABEL = {"tva": "TVA", "socal": "SoCal"}
# one-hue blue ramp (dataviz reference sequential, steps 150 -> 650)
RAMP = LinearSegmentedColormap.from_list(
    "blue", ["#b6d5f8", "#6aabf1", "#257de0", "#1b64be", "#0f4a96"])
EMPTY = "#f2f2f2"
TEXT = "#191919"
TEXT2 = "#666666"


def short(name, kind):
    """Readable line label from the Sienna name."""
    if kind == "new":
        s = name.replace("candidate_line_", "").rsplit("_", 1)[0]
        a, b = s.split("_to_")
    else:
        a, b = name.rsplit("-i_", 1)[0].split("-", 1)
    strip = lambda x: x.rsplit("_", 1)[0].strip()
    return f"{strip(a)} – {strip(b)}"


def main():
    os.makedirs(VIZ_DIR, exist_ok=True)
    for region in REGIONS:
        b, _ = load(region)
        runs = list(dict.fromkeys(b.run))
        mult = dict(zip(b.run, b.mult))
        mw = b.pivot_table(index="name", columns="run", values="build_mw",
                           fill_value=0.0)[runs].rename_axis(columns=None)
        info = b.drop_duplicates("name").set_index("name")[
            ["kind", "voltage_kv", "length_km", "share_high"]]
        changed = mw.max(1) - mw.min(1) > CHANGE_MW
        n_same = int((~changed).sum())
        keep = changed.index[changed]
        t = info.loc[keep].join(mw.loc[keep])
        t["_k"] = t.kind.map({"new": 0, "upgrade": 1})
        t = t.sort_values(["_k", "share_high"], ascending=[True, False]
                          ).drop(columns="_k")

        csv = os.path.join(VIZ_DIR, f"{region}_corridor_survival.csv")
        t.round(3).to_csv(csv)
        print(f"[{region}] {len(t)} lines change by > {CHANGE_MW:g} MW "
              f"({(t.kind == 'new').sum()} new, "
              f"{(t.kind == 'upgrade').sum()} upgrades); {n_same} built "
              f"identically in every run left out -> {os.path.basename(csv)}")

        vals = t[runs].to_numpy()
        rowmax = vals.max(1, keepdims=True)
        pct = np.where(vals > 0, 100 * vals / rowmax, np.nan)

        h = 1.2 + 0.24 * len(t)
        fig, ax = plt.subplots(figsize=(10.5, h))
        ax.set_facecolor(EMPTY)
        im = ax.pcolormesh(np.ma.masked_invalid(pct), cmap=RAMP, vmin=0,
                           vmax=100, edgecolors="white", linewidth=1.5)
        ax.set_ylim(len(t), 0)
        ax.set_xticks(np.arange(len(runs)) + 0.5)
        ax.set_xticklabels(["baseline"] + [f"×{mult[r]:g}" for r in runs[1:]],
                           fontsize=8, color=TEXT)
        ax.xaxis.tick_top()
        ax.set_yticks(np.arange(len(t)) + 0.5)
        ax.set_yticklabels(
            [f"{short(n, r.kind)}  ({'new' if r.kind == 'new' else 'upg'} "
             f"{r.voltage_kv:g} kV, high {r.share_high:.0%}, "
             f"max {m:,.0f} MW)"
             for (n, r), m in zip(t.iterrows(), rowmax[:, 0])],
            fontsize=7, color=TEXT)
        n_new = int((t.kind == "new").sum())
        if 0 < n_new < len(t):
            ax.axhline(n_new, color=TEXT, lw=1.2)
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
        cb.set_label("MW built, % of the line's max", fontsize=8, color=TEXT)
        cb.ax.tick_params(labelsize=7, colors=TEXT2)
        cb.outline.set_visible(False)
        ax.set_title(
            f"{REGION_LABEL[region]}: built MW per line across the penalty "
            f"sweep (grey = not built)\nnew lines above the rule, upgrades "
            f"below; each block sorted by high-risk share. "
            f"{n_same} lines built identically in every run not shown.",
            fontsize=9.5, color=TEXT, loc="left", pad=22)
        out = os.path.join(VIZ_DIR, f"{region}_corridor_survival.png")
        fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        print(f"   saved {os.path.basename(out)}")


if __name__ == "__main__":
    main()
