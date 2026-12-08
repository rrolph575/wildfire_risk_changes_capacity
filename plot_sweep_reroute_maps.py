"""
Reroute maps for jpotts's Sienna wildfire-penalty sweep: for each penalty
multiplier, which built lines were ADDED, DROPPED or KEPT relative to the
no-penalty baseline, drawn over the future_with_fuel risk classes.

ENCODING:
  * colour = change vs baseline, NOT the kind of line: green = built only in
             the penalty run, black = built only in the baseline, blue =
             built in both. A green dashed line is an existing < 230 kV line
             upgraded at x<m> but not in the baseline; nothing new is built.
  * style  = kind: new candidate line solid (its least-cost route), upgrade
             of an existing < 230 kV line dashed (straight line between buses)
  * width  ~ sqrt(MW built) (the baseline's MW for dropped lines)
  * dots   = upgrades whose two buses sit at one point (zero length)
  * background = risk class (project ramp, lightened); SoCal also shows the
    dashed box its pinned cutoffs were derived from.
  Every panel of a region shares one extent: all lines built in any run,
  padded 0.3 deg. Data and geometry come from sweep_results.load().

OUTPUTS (outputs/sweep_viz/), per region:
  * <region>_reroute_map_x<m>.png  -- one map per multiplier (10 per region;
        1.5 -> "1point5")
  * <region>_reroute_maps_grid.png -- all 10 multipliers, 2 x 5
  * <region>_reroute_maps_summary.png -- three multipliers (x2, x5, x10), 1 x 3

Seconds per region, login node, after the route cache exists (see
sweep_results.py). Run in the `rev` env:
    REGIONS="tva socal" python plot_sweep_reroute_maps.py
"""

import os

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap, to_rgb
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

from existing_line_upgrade_multipliers import CLASS_ORDER, load_grid
from regional_absolute_risk_maps import (CLASS_COLORS, LAND_COLOR, OCEAN_COLOR,
                                         REFERENCE_BOXES, STATES_PATH)
from route_cost_sensitivity import high_tag
from sweep_results import REGIONS, VIZ_DIR, load

SUMMARY_MULTS = (2, 5, 10)
REGION_LABEL = {"tva": "TVA", "socal": "SoCal"}
# kept blue, added green, dropped black (shared with plot_sweep_generation.py)
STATUS_COLOR = {"added": "#008a17", "dropped": "#191919", "kept": "#257de0"}
STATUS_Z = {"kept": 5, "dropped": 6, "added": 7}
LEGEND_TITLE = ("colour = change vs no-penalty baseline   ·   line style = "
                "kind of line   ·   width = MW built")
TEXT = "#191919"
TEXT2 = "#666666"
BG_ALPHA = 0.45   # lightens the risk ramp so the lines stay readable
PAD = 0.3


def lighten(c, a=BG_ALPHA):
    """Risk colour blended with white (opaque, so cells never double up)."""
    return tuple(1 - a + a * v for v in to_rgb(c))


def width(mw, mw_max):
    return 0.6 + 3.6 * np.sqrt(max(mw, 0) / mw_max)


def edges(v):
    """Cell edges from sorted cell centres (handles uneven spacing)."""
    mid = (v[1:] + v[:-1]) / 2
    return np.concatenate([[v[0] - (mid[0] - v[0])], mid,
                           [v[-1] + (v[-1] - mid[-1])]])


class Region:
    def __init__(self, region):
        self.region = region
        self.b, self.geoms = load(region)
        self.runs = list(dict.fromkeys(self.b.run))           # baseline first
        self.mult = dict(zip(self.b.run, self.b.mult))
        self.mw = self.b.pivot_table(index="name", columns="run",
                                     values="build_mw", fill_value=0.0)
        self.kind = self.b.drop_duplicates("name").set_index("name").kind
        self.mw_max = self.mw.to_numpy().max()

        xs = np.concatenate([self.geoms[n][0] for n in self.mw.index])
        ys = np.concatenate([self.geoms[n][1] for n in self.mw.index])
        self.xlim = (xs.min() - PAD, xs.max() + PAD)
        self.ylim = (ys.min() - PAD, ys.max() + PAD)
        # panel width / height on screen (lon scaled by cos(lat))
        self.ratio = ((self.xlim[1] - self.xlim[0])
                      * np.cos(np.deg2rad(np.mean(self.ylim)))
                      / (self.ylim[1] - self.ylim[0]))

        lons, lats, arr, _ = load_grid(region)
        self.grid = (edges(lons), edges(lats),
                     np.ma.masked_less(arr, 0))
        self.states = gpd.read_file(
            STATES_PATH, bbox=(self.xlim[0], self.ylim[0],
                               self.xlim[1], self.ylim[1])).to_crs(4326)

    def changes(self, run):
        """{name: (status, mw)} for one penalty run vs the baseline."""
        base, now = self.mw["baseline"], self.mw[run]
        out = {}
        for n in self.mw.index:
            if base[n] > 0 and now[n] > 0:
                out[n] = ("kept", now[n])
            elif now[n] > 0:
                out[n] = ("added", now[n])
            elif base[n] > 0:
                out[n] = ("dropped", base[n])
        return out

    def draw(self, ax, run, small=False):
        ax.set_facecolor(OCEAN_COLOR)
        self.states.plot(ax=ax, color=LAND_COLOR, linewidth=0, zorder=0)
        ex, ey, arr = self.grid
        cmap = ListedColormap([lighten(CLASS_COLORS[k]) for k in CLASS_ORDER])
        ax.pcolormesh(ex, ey, arr, cmap=cmap, vmin=-0.5, vmax=3.5,
                      shading="flat", zorder=1, rasterized=True)
        self.states.boundary.plot(ax=ax, color="0.45", linewidth=0.4,
                                  zorder=2)
        box = REFERENCE_BOXES.get(self.region)
        if box:
            (x0, x1), (y0, y1) = box["xlim"], box["ylim"]
            ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False,
                                   ls=(0, (4, 3)), lw=0.9, ec=TEXT2,
                                   zorder=3))

        ch = self.changes(run)
        scale = 0.6 if small else 1.0
        for n, (st, mw) in ch.items():
            x, y = self.geoms[n]
            c, z = STATUS_COLOR[st], STATUS_Z[st]
            if len(x) == 2 and x[0] == x[1] and y[0] == y[1]:
                ax.plot(x[:1], y[:1], "o", ms=max(3, 2 * width(mw, self.mw_max))
                        * scale, mfc=c, mec="white", mew=0.5, zorder=z)
                continue
            ls = "-" if self.kind[n] == "new" else (0, (3, 1.5))
            ax.plot(x, y, color=c, lw=width(mw, self.mw_max) * scale, ls=ls,
                    solid_capstyle="round", zorder=z)

        n_add = sum(s == "added" for s, _ in ch.values())
        n_drop = sum(s == "dropped" for s, _ in ch.values())
        ax.set_title(f"×{self.mult[run]:g}   {n_add} only at ×"
                     f"{self.mult[run]:g}, {n_drop} only in baseline",
                     fontsize=8 if small else 11,
                     color=TEXT, loc="left")
        ax.set_xlim(*self.xlim)
        ax.set_ylim(*self.ylim)
        ax.set_aspect(1 / np.cos(np.deg2rad(np.mean(self.ylim))))
        ax.tick_params(labelsize=6 if small else 8, colors=TEXT2)
        if small:
            ax.set_xticks([])
            ax.set_yticks([])

    def legend(self, fig, ncol, y=0.0, mult=None):
        at = f"at ×{mult:g}" if mult else "in that panel's run"
        lab = {"added": f"only {at}", "dropped": "only in baseline",
               "kept": "in both"}
        h = [Line2D([], [], color=STATUS_COLOR[s], lw=2.5, label=lab[s])
             for s in ("added", "dropped", "kept")]
        h += [Line2D([], [], color=TEXT2, lw=1.8,
                     label="new line ≥ 230 kV (route)"),
              Line2D([], [], color=TEXT2, lw=1.8, ls=(0, (3, 1.5)),
                     label="upgrade < 230 kV (straight)"),
              Line2D([], [], color=TEXT2, marker="o", ls="", ms=5,
                     label="dot = upgrade whose two buses share one map point")]
        for mw in self._width_keys():
            h.append(Line2D([], [], color=TEXT2, lw=width(mw, self.mw_max),
                            label=f"{mw:,.0f} MW"))
        h += [Patch(fc=lighten(CLASS_COLORS[k]), ec="0.6", lw=0.4,
                    label=f"{k} risk") for k in CLASS_ORDER]
        if self.region in REFERENCE_BOXES:
            h.append(Patch(fill=False, ec=TEXT2, ls=(0, (4, 3)),
                           label="cutoff reference box"))
        fig.legend(handles=h, loc="lower center", ncol=ncol, fontsize=7.5,
                   frameon=False, bbox_to_anchor=(0.5, y),
                   labelcolor=TEXT, handlelength=2.6, title=LEGEND_TITLE,
                   title_fontproperties={"size": 8})

    def _width_keys(self):
        top = float(f"{self.mw_max:.1g}")
        return [k for k in (top / 10, top / 3, top) if k > 0]

    def penalty_runs(self):
        return [r for r in self.runs if r != "baseline"]


def save(fig, name):
    path = os.path.join(VIZ_DIR, name)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"   saved {name}")


def main():
    os.makedirs(VIZ_DIR, exist_ok=True)
    for region in REGIONS:
        R = Region(region)
        lab = REGION_LABEL[region]
        print(f"[{region}] {len(R.mw)} distinct built lines, "
              f"{len(R.penalty_runs())} penalty runs")

        for run in R.penalty_runs():
            fig, ax = plt.subplots(figsize=(max(6.5, 6.4 * R.ratio), 6.4))
            R.draw(ax, run)
            fig.suptitle(f"{lab}: built lines at wildfire penalty "
                         f"×{R.mult[run]:g} vs no-penalty baseline",
                         fontsize=12, color=TEXT, x=0.5, y=0.99)
            R.legend(fig, ncol=5, y=-0.1, mult=R.mult[run])
            save(fig, f"{region}_reroute_map_x{high_tag(R.mult[run])}.png")

        runs = R.penalty_runs()
        ph = 3.3                                  # panel height, inches
        fig, axes = plt.subplots(2, 5, figsize=(max(14, 5 * ph * R.ratio
                                                    + 1), 2 * ph + 1.2))
        for ax, run in zip(axes.flat, runs):
            R.draw(ax, run, small=True)
        for ax in axes.flat[len(runs):]:
            ax.axis("off")
        fig.suptitle(f"{lab}: built lines vs no-penalty baseline, every "
                     "penalty multiplier", fontsize=13, color=TEXT)
        fig.tight_layout(rect=(0, 0.07, 1, 0.97))
        R.legend(fig, ncol=8, y=0.0)
        save(fig, f"{region}_reroute_maps_grid.png")

        pick = [r for r in runs if R.mult[r] in SUMMARY_MULTS]
        ph = 4.4
        fig, axes = plt.subplots(1, len(pick), figsize=(
            max(12, len(pick) * ph * R.ratio + 0.8), ph + 1.3))
        for ax, run in zip(np.atleast_1d(axes), pick):
            R.draw(ax, run, small=True)
        fig.suptitle(f"{lab}: built lines vs no-penalty baseline at low, "
                     "mid and high penalty", fontsize=13, color=TEXT)
        fig.tight_layout(rect=(0, 0.1, 1, 0.95))
        R.legend(fig, ncol=7, y=0.0)
        save(fig, f"{region}_reroute_maps_summary.png")


if __name__ == "__main__":
    main()
