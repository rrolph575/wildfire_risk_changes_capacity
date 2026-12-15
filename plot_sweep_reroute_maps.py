"""
Reroute maps for jpotts's Sienna wildfire-penalty sweep: for each penalty
multiplier, which built lines were ADDED, DROPPED or KEPT relative to the
no-penalty baseline, drawn over the future_with_fuel risk classes.

ENCODING:
  * color = change vs baseline, NOT the kind of line: green = added (built
             at this penalty, not in baseline), black = dropped (built in
             baseline, not at this penalty), blue = built in both (MW may
             differ). Each panel compares ONE penalty run with the baseline
             only; an "added" line may also be built at other multipliers.
             A green dashed line is an existing < 230 kV line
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
  * <region>_reroute_maps_baseline_x10.png -- for slides, 1 x 2: all lines
        built with no penalty (purple) | x10 vs baseline (usual colors).
        Slide-only extras: thin black boxes around lines added at x10 and
        lines built in both whose MW changes by > BOX_MIN_DMW (one box per
        group that would overlap; the same boxes in both panels), lines are drawn at least MIN_LW pt wide, the title counts
        by kind ("1 new line + 8 upgrades added", two lines when mixed), and an added/dropped legend sample
        is dashed when every such line is an upgrade.
  * <region>_reroute_maps_zoom.png -- close-up of the same three panels,
        drawing ONLY the lines whose build changes by > 1 MW in some run (the
        rows of <region>_corridor_survival.csv, written by
        plot_corridor_survival_heatmap.py); new lines are named. Built from
        that CSV, so it also works after a sweep's raw runs are gone:
        ZOOM_ONLY=1 skips the full maps (which need the raw runs), e.g. the
        first sweep:
    VIZ_DIR=outputs/sweep_viz ZOOM_ONLY=1 REGIONS=tva python plot_sweep_reroute_maps.py

Seconds per region, login node, after the route cache exists (see
sweep_results.py). Run in the `rev` env:
    REGIONS="tva socal" python plot_sweep_reroute_maps.py
"""

import os

import geopandas as gpd
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap, to_rgb
from matplotlib.lines import Line2D
from matplotlib.patches import Ellipse, Patch, Rectangle
from matplotlib.transforms import offset_copy

from existing_line_upgrade_multipliers import CLASS_ORDER, load_grid
from regional_absolute_risk_maps import (CLASS_COLORS, LAND_COLOR, OCEAN_COLOR,
                                         REFERENCE_BOXES, STATES_PATH)
from route_cost_sensitivity import high_tag
from shapely import wkt
from existing_line_upgrade_multipliers import PRODUCT_DIR
from sweep_results import REGIONS, VIZ_DIR, load

SUMMARY_MULTS = (2, 5, 10)
REGION_LABEL = {"tva": "TVA", "socal": "SoCal"}
# kept blue, added green, dropped black (shared with plot_sweep_generation.py)
STATUS_COLOR = {"added": "#008a17", "dropped": "#191919", "kept": "#257de0",
                "built": "#6a3d9a"}   # built = baseline panel only (no change)
STATUS_Z = {"kept": 5, "dropped": 6, "added": 7, "built": 5}
LEGEND_TITLE = ("color = change vs no-penalty baseline   ·   line style = "
                "kind of line   ·   width = MW built")
TEXT = "#191919"
TEXT2 = "#666666"
BG_ALPHA = 0.45   # lightens the risk ramp so the lines stay readable
PAD = 0.3
SHARED_GRID = 0.02    # deg: route points this close count as the same corridor
SHARED_FRAC = 0.5     # a line sharing more than this with a drawn one is offset
SHARED_STEP = 3.0     # points between parallel lines on one corridor
ZOOM_PAD = 0.12
ZOOM_ONLY = os.environ.get("ZOOM_ONLY") == "1"
MIN_LW = 1.0          # pt: thinnest line in the slide figure (baseline_x10)
RING_PAD = 0.07       # deg added around an added line's extent for its box
RING_MIN_R = 0.10     # deg: smallest half-size of a box (dots, short lines)
BOX_MIN_DMW = 20.0    # MW: a line built in both runs is boxed if its MW
                      # changes by more than this (5 MW boxed small
                      # reshuffles among parallel upgrades)


def lighten(c, a=BG_ALPHA):
    """Risk color blended with white (opaque, so cells never double up)."""
    return tuple(1 - a + a * v for v in to_rgb(c))


def width(mw, mw_max):
    return 0.6 + 3.6 * np.sqrt(max(mw, 0) / mw_max)


def edges(v):
    """Cell edges from sorted cell centers (handles uneven spacing)."""
    mid = (v[1:] + v[:-1]) / 2
    return np.concatenate([[v[0] - (mid[0] - v[0])], mid,
                           [v[-1] + (v[-1] - mid[-1])]])


class Region:
    def __init__(self, region, zoom=False):
        self.region = region
        self.zoom = zoom
        if zoom:
            self._from_survival()
            pad = ZOOM_PAD
        else:
            self.b, self.geoms = load(region)
            self.runs = list(dict.fromkeys(self.b.run))   # baseline first
            self.mult = dict(zip(self.b.run, self.b.mult))
            self.mw = self.b.pivot_table(index="name", columns="run",
                                         values="build_mw", fill_value=0.0)
            self.kind = self.b.drop_duplicates("name").set_index("name").kind
            pad = PAD
        self.mw_max = self.mw.to_numpy().max()

        xs = np.concatenate([self.geoms[n][0] for n in self.mw.index])
        ys = np.concatenate([self.geoms[n][1] for n in self.mw.index])
        self.xlim = (xs.min() - pad, xs.max() + pad)
        self.ylim = (ys.min() - pad, ys.max() + pad)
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

    def _from_survival(self):
        """MW per changed line per run from <region>_corridor_survival.csv;
        geometry from the route cache (new) and bus points (upgrades)."""
        t = pd.read_csv(os.path.join(
            VIZ_DIR, f"{self.region}_corridor_survival.csv")).set_index("name")
        self.runs = [c for c in t.columns
                     if c == "baseline" or c.startswith("x")]
        self.mult = {c: 1.0 if c == "baseline" else
                     float(c[1:].replace("point", ".")) for c in self.runs}
        self.mw = t[self.runs]
        self.kind = t.kind
        rc = pd.read_csv(os.path.join(
            VIZ_DIR, f"{self.region}_built_routes.csv")).set_index("name")
        us = pd.read_csv(os.path.join(
            PRODUCT_DIR, f"{self.region}_existing_line_class_shares.csv")
        ).set_index("name")
        self.geoms = {}
        for n, k in self.kind.items():
            if k == "new":
                self.geoms[n] = tuple(np.asarray(wkt.loads(rc.wkt[n]).xy))
            else:
                u = us.loc[n]
                self.geoms[n] = (np.array([u.from_lon, u.to_lon]),
                                 np.array([u.from_lat, u.to_lat]))

    def _parallel_offsets(self, ch):
        """{name: (dx, dy) points} for new lines that run along a corridor
        already taken by a bigger built line, so parallel lines stay visible
        instead of being drawn on top of each other."""
        cos = np.cos(np.deg2rad(np.mean(self.ylim)))
        cells = lambda n: {(round(a / SHARED_GRID), round(b / SHARED_GRID))
                           for a, b in zip(*self.geoms[n])}
        new = sorted((n for n in ch if self.kind[n] == "new"
                      and len(self.geoms[n][0]) > 2),
                     key=lambda n: -ch[n][1])
        drawn, out = [], {}
        for n in new:
            c = cells(n)
            k = sum(len(c & d) > SHARED_FRAC * len(c) for d in drawn)
            drawn.append(c)
            if k:
                x, y = self.geoms[n]
                vx, vy = (x[-1] - x[0]) * cos, y[-1] - y[0]
                L = np.hypot(vx, vy) or 1.0
                out[n] = (-vy / L * SHARED_STEP * k, vx / L * SHARED_STEP * k)
        return out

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

    def built(self, run):
        """{name: ("built", mw)}: every line built in one run (no change)."""
        return {n: ("built", self.mw[run][n]) for n in self.mw.index
                if self.mw[run][n] > 0}

    def draw(self, ax, run, small=False, ch=None, title=None, title_fs=None,
             min_lw=0.0, boxed=()):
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

        if ch is None:
            ch = self.changes(run)
        scale = 0.6 if small and not self.zoom else 1.0
        shift = self._parallel_offsets(ch)
        for n, (st, mw) in ch.items():
            x, y = self.geoms[n]
            c, z = STATUS_COLOR[st], STATUS_Z[st]
            if len(x) == 2 and x[0] == x[1] and y[0] == y[1]:
                ax.plot(x[:1], y[:1], "o",
                        ms=(6 + 3 * width(mw, self.mw_max)) * scale,
                        mfc=c, mec="white", mew=1.2, zorder=z)
                continue
            ls = "-" if self.kind[n] == "new" else (0, (3, 1.5))
            tr = ax.transData
            if n in shift:
                dx, dy = shift[n]
                tr = offset_copy(tr, fig=ax.figure, x=dx * scale,
                                 y=dy * scale, units="points")
            ax.plot(x, y, color=c,
                    lw=max(width(mw, self.mw_max) * scale, min_lw), ls=ls,
                    solid_capstyle="round", zorder=z, transform=tr)
            if self.zoom and self.kind[n] == "new":
                i = len(x) // 2
                ax.annotate(short_new(n), (x[i], y[i]), xytext=(5, 0),
                            textcoords="offset points", fontsize=7.5,
                            color=c, zorder=9, va="center")

        if len(boxed):
            self._rings(ax, list(boxed))
        n_add = sum(s == "added" for s, _ in ch.values())
        n_drop = sum(s == "dropped" for s, _ in ch.values())
        if title is None:
            title = f"×{self.mult[run]:g}   {n_add} added, {n_drop} dropped"
        self.title_text = ax.set_title(
                     title, fontsize=title_fs or (8 if small else 11),
                     color=TEXT, loc="left")
        ax.set_xlim(*self.xlim)
        ax.set_ylim(*self.ylim)
        ax.set_aspect(1 / np.cos(np.deg2rad(np.mean(self.ylim))))
        ax.tick_params(labelsize=6 if small else 8, colors=TEXT2)
        if small:
            ax.set_xticks([])
            ax.set_yticks([])

    def _rings(self, ax, names):
        """One thin black box around each group of added lines/dots; lines
        whose boxes would overlap share one box."""
        cos = np.cos(np.deg2rad(np.mean(self.ylim)))
        # point sets in screen-equal degrees (x scaled by cos(lat))
        groups = [np.column_stack([self.geoms[n][0] * cos, self.geoms[n][1]])
                  for n in names]

        def box(pts):
            mid = (pts.min(0) + pts.max(0)) / 2
            half = np.maximum((pts.max(0) - pts.min(0)) / 2 + RING_PAD,
                              RING_MIN_R)
            return mid - half, mid + half

        merged = True
        while merged:
            merged = False
            for i in range(len(groups)):
                for j in range(i + 1, len(groups)):
                    (lo1, hi1), (lo2, hi2) = box(groups[i]), box(groups[j])
                    if np.all(lo1 < hi2) and np.all(lo2 < hi1):
                        groups[i] = np.vstack([groups[i], groups.pop(j)])
                        merged = True
                        break
                if merged:
                    break
        for g in groups:
            (x0, y0), (x1, y1) = box(g)
            ax.add_patch(Rectangle((x0 / cos, y0), (x1 - x0) / cos, y1 - y0,
                                   fill=False, ec=TEXT, lw=0.7, zorder=8))

    def legend(self, fig, ncol, y=0.0, mult=None, fontsize=7.5,
               baseline_panel=False, side=False, dashed=(), box_label=None):
        at = f"×{mult:g}" if mult else "this penalty"
        lab = {"added": f"added: built at {at}, not in baseline",
               "dropped": f"dropped: built in baseline, not at {at}",
               "kept": "built in both (MW may differ)"}
        h = [Line2D([], [], color=STATUS_COLOR[s], lw=2.5, label=lab[s],
                    ls=(0, (3, 1.5)) if s in dashed else "-")
             for s in ("added", "dropped", "kept")]
        if box_label:
            h.insert(1, Line2D([], [], ls="", marker="s", ms=11, mfc="none",
                               mec=TEXT, mew=0.7, label=box_label))
        if baseline_panel:
            h.insert(0, Line2D([], [], color=STATUS_COLOR["built"], lw=2.5,
                               label="built in baseline (left panel)"))
        h += [Line2D([], [], color=TEXT2, lw=1.8,
                     label="new line ≥ 230 kV (route)"),
              Line2D([], [], color=TEXT2, lw=1.8, ls=(0, (3, 1.5)),
                     label="upgrade < 230 kV (straight)"),
              Line2D([], [], color=TEXT2, marker="o", ls="", ms=9,
                     label="dot = upgrade whose two buses share one map point")]
        for mw in self._width_keys():
            h.append(Line2D([], [], color=TEXT2, lw=width(mw, self.mw_max),
                            label=f"{mw:,.0f} MW"))
        h += [Patch(fc=lighten(CLASS_COLORS[k]), ec="0.6", lw=0.4,
                    label=f"{k} risk") for k in CLASS_ORDER]
        if self.region in REFERENCE_BOXES:
            h.append(Patch(fill=False, ec=TEXT2, ls=(0, (4, 3)),
                           label="cutoff reference box"))
        title = LEGEND_TITLE
        if baseline_panel:
            title = title.replace("color = change vs no-penalty baseline",
                                  "color (right panel) = change vs baseline")
        if side:   # one narrow column right of the maps
            title = title.replace("   ·   ", "\n")
            for x in h:
                x.set_label(x.get_label().replace(
                    "upgrade whose two buses share one map point",
                    "upgrade whose two buses\nshare one map point"))
            fig.legend(handles=h, loc="center left", ncol=1,
                       fontsize=fontsize, frameon=False,
                       bbox_to_anchor=(y, 0.5), labelcolor=TEXT,
                       handlelength=2.2, title=title, alignment="left",
                       title_fontproperties={"size": fontsize + 0.5})
            return
        fig.legend(handles=h, loc="lower center", ncol=ncol,
                   fontsize=fontsize, frameon=False, bbox_to_anchor=(0.5, y),
                   labelcolor=TEXT, handlelength=2.6, title=title,
                   title_fontproperties={"size": fontsize + 0.5})

    def _width_keys(self):
        top = float(f"{self.mw_max:.1g}")
        return [k for k in (top / 10, top / 3, top) if k > 0]

    def penalty_runs(self):
        return [r for r in self.runs if r != "baseline"]


def short_new(name):
    """'candidate_line_8UNION MS_360033_to_8WEST POINT_360035_500kV' ->
    'Union MS – West Point'."""
    s = name.replace("candidate_line_", "").rsplit("_", 1)[0]
    a, b = s.split("_to_")
    f = lambda x: (x.rsplit("_", 1)[0].strip().lstrip("0123456789").title()
                   .replace(" Ms", " MS").replace("Caled", "Caledonia"))
    return f"{f(a)} – {f(b)}"


def zoom_figure(region):
    path = os.path.join(VIZ_DIR, f"{region}_corridor_survival.csv")
    if not os.path.exists(path):
        print(f"   no {os.path.basename(path)}; run "
              "plot_corridor_survival_heatmap.py first; zoom skipped")
        return
    Z = Region(region, zoom=True)
    pick = [r for r in Z.runs if r != "baseline"
            and Z.mult[r] in SUMMARY_MULTS]
    ph = 6.5
    fig, axes = plt.subplots(1, len(pick), figsize=(
        max(12, len(pick) * ph * Z.ratio + 0.8), ph + 1.3))
    for ax, run in zip(np.atleast_1d(axes), pick):
        Z.draw(ax, run, small=True)
    fig.suptitle(f"{REGION_LABEL[region]}: close-up of the {len(Z.mw)} "
                 "lines whose build changes with the penalty (lines built "
                 "the same in every run not drawn)", fontsize=12, color=TEXT)
    fig.tight_layout(rect=(0, 0.1, 1, 0.95))
    Z.legend(fig, ncol=7, y=0.0)
    save(fig, f"{region}_reroute_maps_zoom.png")


def baseline_x10_figure(R, region):
    """Two big panels for slides, drawn at slide size (fonts are real points
    at ~3.4 in tall): everything built with no penalty | x10 vs that
    baseline (added / dropped / built in both); legend in a column on the
    right."""
    x10 = [r for r in R.penalty_runs() if R.mult[r] == 10]
    if not x10:
        return
    run = x10[0]
    ph, lw = 3.0, 2.3                          # panel height, legend width
    pw = ph * R.ratio
    W = 2 * pw + 0.25 + lw
    fig = plt.figure(figsize=(W, ph + 0.4))
    axes = [fig.add_axes((0.0, 0.0, pw / W, ph / (ph + 0.4))),
            fig.add_axes(((pw + 0.15) / W, 0.0, pw / W, ph / (ph + 0.4)))]
    ch = R.changes(run)
    dmw = (R.mw[run] - R.mw["baseline"]).abs()
    boxed = [n for n, (s, _) in ch.items()
             if s == "added" or (s == "kept" and dmw[n] > BOX_MIN_DMW)]
    # same boxes in both panels, so the eye can compare before and after
    nb = len(R.built("baseline"))
    R.draw(axes[0], "baseline", small=True, ch=R.built("baseline"),
           title=f"No penalty: {nb} lines built", title_fs=10.5, min_lw=MIN_LW,
           boxed=boxed)

    def kinds(status):
        return {R.kind[n] for n, (s, _) in ch.items() if s == status}

    def count(status):
        n = {k: sum(s == status and R.kind[m] == k for m, (s, _) in ch.items())
             for k in ("new", "upgrade")}
        parts = [f"{n['new']} new line{'s' * (n['new'] != 1)}"] * bool(
            n["new"]) + [f"{n['upgrade']} upgrade{'s' * (n['upgrade'] != 1)}"
                         ] * bool(n["upgrade"])
        return f"{' + '.join(parts) or 'nothing'} {status}"

    mixed = any(len(kinds(s)) > 1 for s in ("added", "dropped"))
    R.draw(axes[1], run, small=True,
           title=f"×10: {count('added')},{chr(10) if mixed else ' '}"
                 f"{count('dropped')}",
           title_fs=10.5, min_lw=MIN_LW, boxed=boxed)
    dashed = [s for s in ("added", "dropped") if kinds(s) == {"upgrade"}]
    # legend starts right of the maps, or of a title wider than its panel
    fig.canvas.draw()                      # lays out the title text
    t = R.title_text.get_window_extent(fig.canvas.get_renderer())
    x0 = max((2 * pw + 0.3) / W,
             fig.transFigure.inverted().transform((t.x1, 0))[0] + 0.01)
    R.legend(fig, ncol=1, y=x0, mult=10, fontsize=8.5,
             baseline_panel=True, side=True, dashed=dashed,
             box_label=("box (same in both panels) = around lines added\n"
                        f"or with MW change at ×10 (> {BOX_MIN_DMW:g} MW)"))
    save(fig, f"{region}_reroute_maps_baseline_x10.png")


def save(fig, name):
    path = os.path.join(VIZ_DIR, name)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"   saved {name}")


def main():
    os.makedirs(VIZ_DIR, exist_ok=True)
    for region in REGIONS:
        if ZOOM_ONLY:
            print(f"[{region}] ZOOM_ONLY: close-up from the survival CSV")
            zoom_figure(region)
            continue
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
        baseline_x10_figure(R, region)
        zoom_figure(region)


if __name__ == "__main__":
    main()
