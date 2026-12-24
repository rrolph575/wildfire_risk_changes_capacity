"""
Exposure curve for jpotts's Sienna wildfire-penalty sweep: km and GW-km of
built line in each wildfire-risk class against the penalty multiplier, and the
number of built lines that cross any high-risk land.

MEASURES (both shown, side by side; user decision 2026-12-08):
  * km   -- how much physical line runs through each risk class: exposure of
            the wires themselves, regardless of what they carry.
  * GW-km -- built capacity x km in each class: how much of the new transfer
            capability depends on land in that class (what is at stake if those
            lines are de-energised or lost to fire).
They can disagree: in SoCal the penalty split one large import line into
several smaller parallel ones in the same corridor, so high km rises while
high GW-km falls.
km_c = sum over built lines of length_km * share_c, length-weighted shares
from sweep_results.load(): new lines along their least-cost route, upgrades
along the straight line between their buses. Upgrade km is km of EXISTING
line chosen for upgrade, not new line in the ground; the two kinds are kept
in separate panels. MW-km_c = build_mw * km_c (plotted / 1000 as GW-km; the
CSV keeps MW-km). The baseline (no penalty) is plotted at multiplier 1.

LAYOUT: one row per region; columns = new lines km | new lines GW-km |
upgrades km | upgrades GW-km (each by risk class) | lines crossing high-risk
land (count, new and upgrade). Each panel has its own y-axis.

OUTPUTS (outputs/sweep_viz/):
  * sweep_exposure_curve.png
  * sweep_exposure_curve_slide.png -- the same panels drawn at slide size
        (SLIDE_W x SLIDE_H in, 200 dpi; place at 100%): one title per
        column, region label at the left of each row, one shared legend
        (risk classes, line kinds) instead of end labels, no y-axis labels
        (the column title gives the unit).
  * sweep_exposure_by_class.csv -- one row per region x run x kind: n_lines,
        n_touch_high, mw, km, km_<class>, mwkm_<class> (class = none, low,
        medium, high, outside).

Seconds, login node, after the route caches exist (see sweep_results.py):
    REGIONS="tva socal" python plot_sweep_exposure_curve.py
"""

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from existing_line_upgrade_multipliers import CLASS_ORDER
from regional_absolute_risk_maps import CLASS_COLORS
from sweep_results import REGIONS, VIZ_DIR, load

CLASSES = CLASS_ORDER + ["outside"]
REGION_LABEL = {"tva": "TVA", "socal": "SoCal"}
KIND_COLOR = {"new": "#257de0", "upgrade": "#f47230"}   # categorical 1, 2
KIND_LABEL = {"new": "new lines", "upgrade": "upgrades"}
LINE_COLOR = dict(CLASS_COLORS, none="#9a9a9a", outside="#c8c8c8")
TEXT = "#191919"
TEXT2 = "#666666"
SLIDE_W, SLIDE_H = 9.2, 3.2        # inches on the slide (slide 20)


def table(region):
    b, _ = load(region)
    g = b.groupby(["run", "mult", "kind"])
    t = pd.DataFrame({"n_lines": g.size(),
                      "n_touch_high": g.share_high.apply(
                          lambda s: int((s > 0).sum())),
                      "mw": g.build_mw.sum(), "km": g.length_km.sum()})
    for k in CLASSES:
        t[f"km_{k}"] = g[f"km_{k}"].sum()
    for k in CLASSES:
        t[f"mwkm_{k}"] = g[f"mwkm_{k}"].sum()
    # a kind with no lines in some run still needs a zero row
    t = t.unstack("kind", fill_value=0).stack("kind", future_stack=True).reset_index()
    return t.sort_values(["mult", "kind"]).assign(region=region)


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bdbdbd")
    ax.grid(axis="y", color="#e6e6e6", lw=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=8, colors=TEXT2)
    ax.set_ylim(bottom=0)


def end_labels(ax, x, items, gap=0.055):
    """Direct labels at the line ends, pushed apart so none overlap
    (gap = minimum spacing as a fraction of the y-range)."""
    lo, hi = ax.get_ylim()
    d = gap * (hi - lo)
    items = sorted(items, key=lambda t: t[0])
    ys = [y for y, _ in items]
    for i in range(1, len(ys)):
        ys[i] = max(ys[i], ys[i - 1] + d)
    shift = max(0.0, ys[-1] - hi) if ys else 0.0
    for (y0, text), y in zip(items, ys):
        ax.annotate(text, (x, y0), xytext=(x + 0.25, y - shift),
                    textcoords="data", va="center", fontsize=7.5,
                    color=TEXT)


def main():
    os.makedirs(VIZ_DIR, exist_ok=True)
    tabs = [table(r) for r in REGIONS]
    allt = pd.concat(tabs, ignore_index=True)
    cols = ["region", "run", "mult", "kind", "n_lines", "n_touch_high",
            "mw", "km"] + [f"km_{k}" for k in CLASSES] + \
        [f"mwkm_{k}" for k in CLASSES]
    csv = os.path.join(VIZ_DIR, "sweep_exposure_by_class.csv")
    allt[cols].round(3).to_csv(csv, index=False)
    print(f"saved {os.path.basename(csv)} ({len(allt)} rows)")

    fig, axes = plt.subplots(len(tabs), 5, figsize=(23, 3.9 * len(tabs)),
                             squeeze=False)
    panels = [(kind, m) for kind in ("new", "upgrade")
              for m in ("km", "gwkm")]
    for row, t in zip(axes, tabs):
        region = t.region.iloc[0]
        xmax = t.mult.max()
        for ax, (kind, measure) in zip(row[:4], panels):
            d = t[t.kind == kind]
            labels = []
            for k in CLASSES:
                y = (d[f"km_{k}"] if measure == "km"
                     else d[f"mwkm_{k}"] / 1000)
                if k == "outside" and y.max() < (0.5 if measure == "km"
                                                 else 0.05):
                    continue
                ax.plot(d.mult, y, color=LINE_COLOR[k], lw=2,
                        marker="o", ms=4, ls=":" if k == "outside" else "-")
                labels.append((y.iloc[-1], k))
            style(ax)
            end_labels(ax, xmax, labels)
            unit = "km" if measure == "km" else "GW-km"
            ax.set_title(f"{REGION_LABEL[region]}: {KIND_LABEL[kind]}, "
                         f"{unit} in each risk class", fontsize=10,
                         color=TEXT, loc="left")
            ax.set_ylabel("km of built line" if measure == "km"
                          else "GW-km (built capacity × km)",
                          fontsize=8.5, color=TEXT)
        ax = row[4]
        labels = []
        for kind in ("new", "upgrade"):
            d = t[t.kind == kind]
            ax.plot(d.mult, d.n_touch_high, color=KIND_COLOR[kind], lw=2,
                    marker="o", ms=4, drawstyle="steps-mid")
            labels.append((d.n_touch_high.iloc[-1], KIND_LABEL[kind]))
        style(ax)
        end_labels(ax, xmax, labels)
        ax.set_title(f"{REGION_LABEL[region]}: built lines crossing any "
                     "high-risk land", fontsize=10, color=TEXT, loc="left")
        ax.set_ylabel("number of lines", fontsize=8.5, color=TEXT)
        ax.yaxis.get_major_locator().set_params(integer=True)
        for ax in row:
            ticks = sorted(t.mult.unique())
            ax.set_xticks(ticks)
            # x1.5 sits too close to base and x2 for a label; tick only
            ax.set_xticklabels(["base"] + ["" if m == 1.5 else f"×{m:g}"
                                          for m in ticks[1:]])
            ax.set_xlim(0.7, xmax + 1.6)   # room for end labels
            ax.set_xlabel("wildfire penalty multiplier",
                          fontsize=8.5, color=TEXT)
    fig.tight_layout(rect=(0, 0.045, 1, 1))
    fig.text(0.01, 0.005,
             "km: how much physical line runs through each risk class "
             "(exposure of the wires, whatever they carry).\n"
             "GW-km: built capacity × km in each class (how much transfer "
             "capability depends on that land if lines are shut off or "
             "lost to fire).   x-axis: base = no penalty; the unlabeled "
             "tick is ×1.5.",
             fontsize=9, color=TEXT2, va="bottom")
    slide_figure(tabs)
    out = os.path.join(VIZ_DIR, "sweep_exposure_curve.png")
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"saved {os.path.basename(out)}")


def slide_figure(tabs):
    """The exposure panels at slide size: columns titled once, rows
    labeled by region on the left, one legend at the bottom."""
    from matplotlib.lines import Line2D
    fig, axes = plt.subplots(len(tabs), 5, figsize=(SLIDE_W, SLIDE_H),
                             squeeze=False, sharex=True)
    titles = ["New lines: km", "New lines: GW-km", "Upgrades: km",
              "Upgrades: GW-km", "Lines crossing\nhigh-risk land"]
    panels = [(kind, m) for kind in ("new", "upgrade")
              for m in ("km", "gwkm")]
    shown = set()
    for r, (row, t) in enumerate(zip(axes, tabs)):
        region = t.region.iloc[0]
        for ax, (kind, measure) in zip(row[:4], panels):
            d = t[t.kind == kind]
            for k in CLASSES:
                y = (d[f"km_{k}"] if measure == "km"
                     else d[f"mwkm_{k}"] / 1000)
                if k == "outside" and y.max() < (0.5 if measure == "km"
                                                 else 0.05):
                    continue
                shown.add(k)
                ax.plot(d.mult, y, color=LINE_COLOR[k], lw=1.5,
                        marker="o", ms=2.5, ls=":" if k == "outside" else "-")
        ax = row[4]
        for kind in ("new", "upgrade"):
            d = t[t.kind == kind]
            ax.plot(d.mult, d.n_touch_high, color=KIND_COLOR[kind], lw=1.5,
                    marker="o", ms=2.5, drawstyle="steps-mid")
        ax.yaxis.get_major_locator().set_params(integer=True)
        for c, ax in enumerate(row):
            style(ax)
            ax.tick_params(labelsize=7, pad=1.5, length=2.5)
            if r == 0:
                ax.set_title(titles[c], fontsize=9.5, color=TEXT,
                             fontweight="bold", loc="left")
        row[0].annotate(REGION_LABEL[region], (0, 0.5),
                        xytext=(-30, 0), xycoords="axes fraction",
                        textcoords="offset points", rotation=90,
                        ha="right", va="center", fontsize=11,
                        fontweight="bold", color=TEXT)
    xmax = max(t.mult.max() for t in tabs)
    ticks = [1, 4, 7, 10]               # "base" and "×2" would collide
    for ax in axes[-1]:
        ax.set_xticks(ticks)
        ax.set_xticklabels(["base"] + [f"×{m}" for m in ticks[1:]])
    for ax in axes.flat:
        ax.set_xlim(0.6, xmax + 0.4)
    h = [Line2D([], [], color=LINE_COLOR[k], lw=1.8,
                ls=":" if k == "outside" else "-",
                label=("outside risk grid" if k == "outside"
                       else f"{k} risk"))
         for k in CLASSES if k in shown]
    h += [Line2D([], [], color=KIND_COLOR[k], lw=1.8,
                 label=f"{KIND_LABEL[k]} (last column)")
          for k in ("new", "upgrade")]
    fig.legend(handles=h, loc="lower center", ncol=len(h), fontsize=7.5,
               frameon=False, bbox_to_anchor=(0.53, 0.0),
               handlelength=1.8, columnspacing=1.2, labelcolor=TEXT)
    fig.text(0.53, 0.075, "wildfire penalty multiplier (base = no penalty)",
             ha="center", fontsize=7.5, color=TEXT)
    fig.subplots_adjust(left=0.075, right=0.995, top=0.85, bottom=0.2,
                        wspace=0.32, hspace=0.22)
    out = os.path.join(VIZ_DIR, "sweep_exposure_curve_slide.png")
    fig.savefig(out, dpi=200, facecolor="white")
    plt.close(fig)
    print(f"saved {os.path.basename(out)}")


if __name__ == "__main__":
    main()
