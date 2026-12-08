"""
Exposure curve for jpotts's Sienna wildfire-penalty sweep: km of built line
in each wildfire-risk class against the penalty multiplier, and the number of
built lines that cross any high-risk land.

MEASURE: km, not MW-km (user decision 2026-12-08: for wildfire risk what
matters is whether a line runs through risky land, not how much it carries).
km_c = sum over built lines of length_km * share_c, length-weighted shares
from sweep_results.load(): new lines along their least-cost route, upgrades
along the straight line between their buses. Upgrade km is km of EXISTING
line chosen for upgrade, not new line in the ground; the two kinds are kept
in separate panels. MW-km is in the CSV only, for comparison with earlier
GW-km figures. The baseline (no penalty) is plotted at multiplier 1.

LAYOUT: one row per region; columns = new lines km by class | upgrades km by
class | lines crossing high-risk land (count, new and upgrade). Each panel
has its own y-axis (km of new lines and of upgrades differ in scale).

OUTPUTS (outputs/sweep_viz/):
  * sweep_exposure_curve.png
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

    fig, axes = plt.subplots(len(tabs), 3, figsize=(14, 3.9 * len(tabs)),
                             squeeze=False)
    for row, t in zip(axes, tabs):
        region = t.region.iloc[0]
        xmax = t.mult.max()
        for ax, kind in zip(row[:2], ("new", "upgrade")):
            d = t[t.kind == kind]
            labels = []
            for k in CLASSES:
                y = d[f"km_{k}"]
                if k == "outside" and y.max() < 0.5:
                    continue
                ax.plot(d.mult, y, color=LINE_COLOR[k], lw=2,
                        marker="o", ms=4, ls=":" if k == "outside" else "-")
                labels.append((y.iloc[-1], k))
            style(ax)
            end_labels(ax, xmax, labels)
            ax.set_title(f"{REGION_LABEL[region]}: {KIND_LABEL[kind]}, "
                         "km in each risk class", fontsize=10, color=TEXT,
                         loc="left")
            ax.set_ylabel("km of built line", fontsize=8.5, color=TEXT)
        ax = row[2]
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
            ax.set_xlabel("wildfire penalty multiplier (base = no penalty; unlabelled tick = ×1.5)",
                          fontsize=8.5, color=TEXT)
    fig.tight_layout()
    out = os.path.join(VIZ_DIR, "sweep_exposure_curve.png")
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"saved {os.path.basename(out)}")


if __name__ == "__main__":
    main()
