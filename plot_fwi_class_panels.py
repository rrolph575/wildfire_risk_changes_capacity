"""
Slide figure: fire-weather classes, historical vs future, TVA and SoCal, as one
2 x 2 panel figure with a single shared legend on the left.

Same classes, colors, land mask and burnable overlay as the per-region maps from
regional_absolute_risk_maps.py (it reuses that script's functions), but drawn
for a slide: no titles, no axes, each panel labeled in its upper right
(region, period), and one legend for all four panels. The legend carries no
cutoff numbers or shares: those differ by region and by panel, and the slide's
table gives them.

    rows    TVA (top), SoCal (bottom)
    columns historical 2000-2014 p98 FWI (left),
            future 2025-2059 p98 FWI classed with the historical cutoffs (right)

The SoCal panels keep the dashed box: SoCal's cutoffs are the 50th/75th/90th-
percentile cells inside it (see PINNED_CUTOFFS in regional_absolute_risk_maps).

Outputs:
  * outputs/risk_future/fwi_class_panels_hist_future.png -- drawn at the size
        it is placed on the slide (FIG_W x FIG_H inches), 300 dpi.

Run in the `rev` env (login node, under a minute):
    /home/rrolph/.conda-envs/rev/bin/python plot_fwi_class_panels.py
"""

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

import regional_absolute_risk_maps as ram

OUT = os.path.join(ram._PROJ, "outputs", "risk_future",
                   "fwi_class_panels_hist_future.png")
LEGEND_W = 1.30            # inches, legend column on the left
GAP = 0.08                 # inches between panels
MAP_W = 2.20               # inches per map column
REGION_ORDER = ["tva", "socal"]
REGION_NAME = {"tva": "TVA", "socal": "SoCal"}
PERIODS = [("historical", "historical", "2000–2014"),
           ("future", "future", "2025–2059")]


def load(source):
    """Common field + per-region cells for one period ('historical'/'future')."""
    ram.FIELD_SOURCE = source
    ram.FIXED_CUTOFFS = ram.hist_cutoffs() if source == "future" else None
    common = ram.load_common()
    return common, {n: ram.region_cells(n, ram.REGIONS[n], common)
                    for n in REGION_ORDER}


def draw(ax, name, r, common, label):
    (x0, x1), (y0, y1) = ram.REGIONS[name]["xlim"], ram.REGIONS[name]["ylim"]
    ax.set_facecolor(ram.OCEAN_COLOR)
    if common["countries"] is not None:
        common["countries"].plot(ax=ax, color=ram.LAND_COLOR, linewidth=0,
                                 zorder=0)
    common["states"].plot(ax=ax, color=ram.LAND_COLOR, linewidth=0, zorder=0)
    code = np.where(r["burn"] == 1, r["level"].astype(np.int16), 4)
    cmap = ListedColormap([ram.CLASS_COLORS[s] for s in ram.CLASS_ORDER]
                          + [ram.NB_COLOR])
    img, extent = ram.rasterize(r, code, common["step"])
    ax.imshow(img, extent=extent, origin="lower", interpolation="nearest",
              cmap=cmap, vmin=0, vmax=4, zorder=2)
    if common["countries"] is not None:
        common["countries"].boundary.plot(ax=ax, color="0.2", linewidth=0.5,
                                          zorder=4)
    common["states"].boundary.plot(ax=ax, color="0.35", linewidth=0.3,
                                   zorder=4)
    if name in ram.REFERENCE_BOXES:
        (rx0, rx1), (ry0, ry1) = (ram.REFERENCE_BOXES[name]["xlim"],
                                  ram.REFERENCE_BOXES[name]["ylim"])
        ax.add_patch(Rectangle((rx0, ry0), rx1 - rx0, ry1 - ry0, fill=False,
                               edgecolor="black", linewidth=1.1,
                               linestyle=(0, (4, 2)), zorder=5))
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    # Keep the title clear of the reference box: when the box's right edge
    # runs through the top-right corner (TVA), sit the title just inside it.
    lx = 0.97
    if name in ram.REFERENCE_BOXES:
        fx = (rx1 - x0) / (x1 - x0)
        fy = (ry1 - y0) / (y1 - y0)
        if 0.6 < fx < 0.99 and fy > 0.7:
            lx = fx - 0.025
    ax.text(lx, 0.95, label, transform=ax.transAxes, ha="right", va="top",
            fontsize=9, fontweight="bold", color="black", zorder=10,
            linespacing=1.15,
            bbox=dict(fc="white", ec="none", alpha=0.8, pad=2))


def main():
    data = {src: load(src) for src, _, _ in PERIODS}
    heights = [MAP_W * np.diff(ram.REGIONS[n]["ylim"])[0]
               / np.diff(ram.REGIONS[n]["xlim"])[0] for n in REGION_ORDER]
    fig_w = LEGEND_W + 2 * (MAP_W + GAP)
    fig_h = sum(heights) + GAP
    fig = plt.figure(figsize=(fig_w, fig_h))

    top = fig_h
    for name, h in zip(REGION_ORDER, heights):
        top -= h
        for j, (src, word, years) in enumerate(PERIODS):
            left = LEGEND_W + GAP + j * (MAP_W + GAP)
            ax = fig.add_axes([left / fig_w, top / fig_h,
                               MAP_W / fig_w, h / fig_h])
            common, cells = data[src]
            draw(ax, name, cells[name], common,
                 f"{REGION_NAME[name]} {word} FWI\n{years}")
        top -= GAP

    handles = [Patch(fc=ram.CLASS_COLORS[s], ec="none", label=s)
               for s in reversed(ram.CLASS_ORDER)]
    handles.append(Patch(fc=ram.NB_COLOR, ec="none", label="non-burnable"))
    handles.append(Line2D([], [], color="black", lw=1.1, ls=(0, (4, 2)),
                          label="cutoff\nreference box"))
    fig.legend(handles=handles, loc="center left",
               bbox_to_anchor=(0.0, 0.5), frameon=False, fontsize=9,
               title="Fire-weather\nclass", title_fontproperties={
                   "size": 9.5, "weight": "bold"},
               handlelength=1.6, handleheight=1.3, labelspacing=0.7,
               alignment="left")
    fig.savefig(OUT, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"saved {OUT} ({fig_w:.2f} x {fig_h:.2f} in)")


if __name__ == "__main__":
    main()
