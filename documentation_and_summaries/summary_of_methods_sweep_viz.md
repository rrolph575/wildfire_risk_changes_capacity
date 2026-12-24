# Summary of methods: visualizing the Sienna/Invest wildfire-penalty sweep

A plain-language walkthrough of six scripts that show what jpotts's
Sienna/Invest sweep did as the wildfire penalty multiplier rose from ×1.5 to
×10: which lines it built, where they run, how much of them lies in risky
land, and how the generation it built changed.

| Script | What it makes |
|---|---|
| `sweep_results.py` | Shared loader (and the one-off route cache) |
| `plot_sweep_reroute_maps.py` | Maps of added / dropped / kept lines per multiplier |
| `plot_corridor_survival_heatmap.py` | Built MW per line, run by run |
| `plot_sweep_exposure_curve.py` | km and GW-km in each risk class vs multiplier, plus a count of lines crossing high risk |
| `plot_sweep_generation.py` | Change in built generation by technology vs multiplier, and a map of where it moved at ×10 |
| `sweep_system_cost.py` | System cost per multiplier, what the built lines cost before the penalty, and built generation by distance from load |

Related: `summary_of_methods_transmission_cost_penalty.md` (how the candidate
penalty was built) and `summary_of_methods_existing_line_multipliers.md` (the
upgrade multipliers written for the rerun).

## Goal

Make the sweep's response to the penalty visible, region by region, in a form
that can be rerun in one command for each new sweep.

## Two sweeps, two output folders

| | First sweep | Rerun (current) |
|---|---|---|
| Penalized | new lines only | new lines and upgrades |
| Representative days | 2 (by mistake) | 4 |
| Output folder (`VIZ_DIR`) | `outputs/sweep_viz/` | `outputs/sweep_viz_upgrade_penalty/` |
| Raw runs | gone (overwritten by the rerun) | `SWEEP` default, `/projects/alcaps/jpotts/wildfire_cost_penalty_future_with_fuel` |

The two differ in both the upgrade penalty and the number of representative
days, so a change between them cannot be put down to the upgrade penalty
alone. The first sweep's figures and CSVs are kept for reference; its maps
cannot be redrawn except the zoom figure (built from the survival CSV, see
below). Every script takes `VIZ_DIR` (where to write) and `SWEEP` (where the
runs are) from the environment. A penalty run without
`summary/transmission_capacity.csv` (unfinished or failed) is skipped with a
WARNING, so the figures then lack that multiplier; this happened to SoCal ×6
of the rerun until it finished on 2026-12-14.

## Key quantities: km and GW-km of built line in each risk class

For every line a run builds, we measure the fraction of its **length** in each
future_with_fuel risk class (none / low / medium / high, plus "outside" where
the line leaves the risk grid), and multiply by its length:

> km in class c = line length (km) × fraction of the line's length in class c
>
> MW-km in class c = built MW × km in class c (plotted as GW-km = MW-km / 1000)

The two answer different questions, so the exposure curve shows both side by
side (decided 2026-12-08):

- **km**: how much physical line runs through each risk class, which is how
  exposed the wires themselves are, whatever they carry.
- **GW-km**: how much of the new transfer capability depends on land in each
  class, which is what is at stake if those lines are shut off or lost to fire.

They can move in opposite directions (see SoCal below).

## Which lines, and how they are drawn

From each run's `summary/transmission_capacity.csv`, lines with
`build_capacity_mw > 0`:

- **New lines** (status `candidate`, all ≥ 230 kV): drawn and measured along
  their **least-cost route**, the same route the penalty was priced on
  (`outputs/cost_penalty_future_with_fuel/<region>_route_risk_cost.gpkg`),
  matched on the line's two buses. Every new line built in any run has a route
  (TVA 6 of 6, SoCal 22 of 22).
- **Upgrades** (status `existing`, all < 230 kV): a **straight line** between
  their two buses, since no routed path exists for existing lines. Fractions
  come from `<region>_existing_line_class_shares.csv`. Upgrade km is km of
  *existing* line the model chose to upgrade, not new line in the ground, so
  it is always shown separately from new lines.
- **Transformers** also get capacity in every run (244 per run in TVA). They
  are not lines and are left out. Existing lines ≥ 230 kV never get capacity in
  any of the 31 runs, which confirms the model's rule.

Both kinds use the same sampling rule: a point every ~90 m along the line,
each taking the class of the nearest risk-grid cell. Fractions are by length
for both. Note that the penalty itself was **cost-weighted** along each
candidate's route, so a route's length fraction in high risk can differ from
how strongly the penalty charged it.

**Runs.** Baseline = no penalty (TVA `nowildfire_*`; SoCal any
`*_nowildfire_dispatch`, all ten being identical), plotted at multiplier 1.
Penalty runs = `wfpenalty_high_x<m>_*_wildfire_dispatch`, m = 1.5, 2 … 10.

## Steps

1. **Route cache (once per sweep).** The SoCal route file is 477 MB with no
   index on bus names; one filtered query took 83 s. So
   `python sweep_results.py --extract-routes` scans each file once and saves
   only the routes of built new lines, with their class fractions, to
   `outputs/sweep_viz/<region>_built_routes.csv`. Run it on a debug node
   (TVA's 17 MB file takes 5 s and is fine on the login node). Rerun it if the
   sweep changes or the risk grid changes. The plotting scripts stop with a
   message if a built line is missing from the cache.
2. **Loader.** `sweep_results.load(region)` returns one row per (run, built
   line) with MW, length, class fractions and km per class. Running
   `python sweep_results.py` prints a per-run table.
3. **Figures.** Each plotting script reads the loader. All take seconds on the
   login node.

## Outputs (in `VIZ_DIR`, see above)

- `<region>_reroute_map_x<m>.png`: one map per multiplier (1.5 → `1point5`).
  Color is the change against the baseline, not the kind of line: green =
  built only in that penalty run, black = built only in the baseline, blue =
  built in both. Line style is the kind: new lines (≥ 230 kV) solid, upgrades
  (< 230 kV) dashed. So a green dashed line is an existing line upgraded at that
  multiplier but not in the baseline, and nothing new is built there.
  Width ∝ √MW; zero-length upgrades as dots; risk classes underneath; SoCal
  also shows the dashed box its cutoffs come from. New lines that share most
  of a corridor (more than half their route within 0.02° of an already drawn
  line) are drawn side by side, 3 pt apart, so parallel lines such as
  SoCal's MWC345 imports do not hide each other.
- `<region>_reroute_maps_grid.png`: all ten multipliers, 2 × 5.
- `<region>_reroute_maps_summary.png`: ×2, ×5 and ×10 side by side.
- `<region>_reroute_maps_zoom.png`: a close-up of the ×2, ×5 and ×10 panels
  that draws only the lines whose build changes by more than 1 MW in some run
  (the rows of the corridor-survival CSV), with new lines named. It is built
  from that CSV, so `ZOOM_ONLY=1` redraws it even where the raw runs are gone
  (the first sweep).
- `<region>_reroute_maps_baseline_x10.png`: the slide figure (deck slides
  14 and 17), drawn at slide size. Left: every line built with no penalty,
  in purple. Right: ×10 against that baseline, in the usual colors. Extras
  that only this figure has:
  - **Boxes.** A thin black box marks each line added at ×10 and each line
    built in both runs whose MW changes by more than 20 MW
    (`BOX_MIN_DMW`). Boxes that would overlap merge into one, and the same
    boxes are drawn in both panels so a change can be compared before and
    after; an empty box on the left marks a line built only at ×10. The
    cutoff was 5 MW at first, but that also boxed small reshuffles among
    parallel upgrades (eight east-Mississippi 161 kV upgrades each moving
    about 16 MW, net about −3 MW), so it was raised (decided 2026-12-15).
  - **Minimum width.** Lines are drawn at least 1 pt wide (`MIN_LW`), so
    upgrades of 2–10 MW stay visible; the √MW scale holds above that.
  - **Title counts by kind**, e.g. "8 upgrades added, 18 upgrades dropped"
    (TVA) or, when new lines and upgrades are mixed, "7 new lines +
    2 upgrades added, / 2 new lines + 17 upgrades dropped" (SoCal).
  - **Legend.** The "added" and "dropped" samples are dashed when every
    line in that group is an upgrade. The legend starts to the right of the
    ×10 title when that title is wider than its panel.
- `<region>_corridor_survival.png` / `.csv`: lines whose built MW changes by
  more than 1 MW across the sweep. Rows are new lines, then upgrades, each sorted
  by high-risk fraction. Cell color is MW as a % of that line's own maximum
  (new lines carry hundreds of MW, many upgrades tens). The CSV has the raw MW.
- `sweep_exposure_curve.png` / `sweep_exposure_by_class.csv`: per region,
  km and GW-km by class for new lines, the same for upgrades, and the
  number of built lines crossing any high-risk land. The CSV keeps MW-km.
- `<region>_built_routes.csv`: the route cache (step 1).
- `<region>_generation_change.png`: change in built MW against the baseline,
  one line per technology that changes, labeled with its baseline build;
  technologies that never change are listed under the plot.
- `<region>_generation_change_map_x10.png`: net change by plant at ×10 over
  the risk classes (filled = more built, hollow = less, area ∝ MW). The map
  covers the built lines and is widened for changed plants by at most 2°
  (`MAX_WIDEN_DEG`); a plant farther out is listed in a note on the map and
  still counted in the title totals. The model inputs place TVA's Yum Yum Sol
  bus in Nebraska; the figures and the distance-from-load-center calculation
  use its real location in western Tennessee (`COORD_OVERRIDES` in
  `sweep_results.py`).
  Each plant label is placed clear of other labels, plant circles, the size
  key and the note: beside its circle if there is room, otherwise farther
  out with a thin gray leader line. Lines are
  context, colored as on the reroute maps: blue = built in both runs;
  green = added at ×10; black = dropped at ×10 (built only in the
  baseline). Line style is the kind, also as on the reroute maps: new lines
  solid, upgrades dashed. Blue and green are reserved for line status, so no technology
  uses them (Wind is violet, Nuclear red, Storage magenta). Added
  and dropped lines are the model's response to the wildfire cost penalty
  (the only thing that differs between the runs). The legend names what was
  penalized, picked from `VIZ_DIR`: "new lines" for the first sweep, where
  upgrades that appear are an indirect response, and "new lines and
  upgrades" for the rerun.
  Upgrades whose two buses share a point are dots in the same colors (hollow =
  dropped). Where an added line shares a corridor with a line built in both
  runs (SoCal's MWC345 imports), the added one is drawn on top.
- `sweep_generation_by_tech.csv` (MW built and change, per technology and
  run) and `sweep_generation_by_plant.csv` (plants that ever change > 1 MW).
- From `sweep_system_cost.py` (rerun only; its default `VIZ_DIR` is the
  rerun folder): `<region>_system_cost_by_multiplier.csv` (one row per run:
  costs and MW by kind), `<region>_built_lines_original_vs_penalized_x10.csv`
  (every line built at ×10 at its original and penalized $/MW, plus the
  whole reVRt route cost before the penalty), and
  `<region>_generation_by_distance.csv` (built generation MW by distance from
  the region's demand-weighted load center: < 100, 100–300, > 300 km).
  Figures: `sweep_system_cost.png` (both regions) and, split for slides,
  `sweep_system_cost_costs.png` and `sweep_generation_by_distance.png`.
  Cost bases are not mixed: objective items are as optimized and
  discounted; overnight items are built MW × $/MW, undiscounted. The
  unserved-energy penalty is left out of every system-cost number.

## What came out (first sweep, upgrades unpenalized, 2 representative days)

**TVA.** As the penalty rises, new-line km in high risk falls from 91 to 53,
but upgrade km in high risk rises from 158 to 293. In total, high-risk km
**rises** from 249 to 345 (+39%). In GW-km the direction is the same but
smaller: new lines 34.9 → 26.3, upgrades 7.3 → 24.4, total 42.2 → 50.7
(+20%). The number of upgrades crossing high-risk land goes from 15 to 23. Nothing changes after ×7. Two details:

- ×6 is not monotone: it briefly builds a fifth new line again.
- The largest new line, Union–West Point (509 MW, 11% of its length in
  high risk), is dropped by ×5. From ×7 the model instead builds Cogen
  Caledonia–West Point (111 MW), which has **more** of its length in high risk
  (25%). Under a cost-weighted penalty, a shorter route through cheap, high-risk
  ground can cost less than a longer one through mostly low-risk ground.

**SoCal.** Upgrades barely respond (34 upgrades cross high-risk land in every
run; about 17–18 km of upgrades in high risk throughout). New lines move
instead, and their km in high risk **rises** with the penalty, from 166 to
288 km (+74%), while their MW-km in high risk **falls** from 129 to
96 GW·km (−25%).

The two measures disagree because of the long (~400 km, ~20% high-risk)
import corridor into MWC345. At baseline the model builds one large
McCullough–MWC345 line (up to 1,185 MW). As the penalty rises it cuts that
line's MW and adds Eldorado–MWC345 (×5) and Innovation–MWC345 (×7) over the
same approach to the same bus. Less power crosses high-risk land, but on
more parallel lines, so km goes up. Read the km curve as "line presence in
risky land", which is the question it was chosen for; it does not say that
the penalty pushed more power through high risk.

Other SoCal changes: Buck–Colorado River (500 kV) gives way to Buck–Dracker
(230 kV) by ×9, and Eagle Mountain–Oberon appears from ×5. Both are 0% high.

**Small builds count fully in km.** A line counts by its whole length
however little MW it carries. Example: the jump in SoCal upgrade "none" km at
×1.5 (37 → 110 km) is a single 78 km 161 kV upgrade (Pilot Knob–EC161)
carrying **2.4 MW**, which replaces a 2.4 MW new line (N. Gila–Pilot Knob).
Such near-zero builds look like solver noise; they are left in, not filtered.

**Limitation: zero-length upgrades.** Upgrades are drawn straight between
their buses' coordinates (jpotts's `node_coordinates.csv`), and many buses
share one point (in TVA, 1,321 of 2,042 buses share a coordinate with another
bus, up to 22 at one point). So 22% of TVA's and 57% of SoCal's expandable
lines have zero length; on the maps they are dots. Two consequences:

- They add **0 km** to the exposure curves.
- Their upgrade multiplier (`existing_line_upgrade_multipliers.py`) comes
  from the risk class at that **one point**, not along a route: e.g.
  Okolona–Egypt sits in medium (×7 at high = 10), DeKalb–Kemper CT just
  outside the TVA risk grid (×1.0).

In SoCal these are almost all wind/solar collector ties at one plant, where
zero length is about right. In TVA, 16 upgraded lines join buses that are
clearly different places (DeKalb–Kemper CT 305 MW, Okolona–Egypt 206 MW,
S. Calvert–Westlake 141 MW, ...), about 1,240 MW or 14% of the upgrade MW
built in any run. Their exposure is therefore undercounted and their penalty
rests on a single point. Left as a documented limitation (decided
2026-12-08); no better coordinates or line lengths were sought.

## Generation capacity

Read from each run's `summary/generation_capacity.csv` (one row per unit;
candidate rows hold `build_capacity_mw`) and `summary/storage_capacity.csv`
(`build_power_mw`), with bus locations from `node_coordinates.csv`.
Technology = type / fuel / prime mover (Wind, Solar PV, Gas CT, ...); each
keeps one color in every figure.

**Netting by plant.** Many unit-level changes are ties between identical
sibling units: at ×10 TVA's Magnolia T2 gains 147 MW while T3 loses 147 MW,
and Cumberland, Marshall T6/T8 and SoCal's Mountainview and ALTA II/III do
the same. These are not real responses. Candidate units of one technology
whose buses lie within 2 km of each other are therefore summed into one
plant before anything is drawn, and plant changes under 5 MW are left off
the map.

**TVA: generation barely responds.** The baseline builds about 25,100 MW of
new generation; ×10 changes it by under 25 MW in total: solar −20 MW, nuclear
+4 MW, storage −2 MW. Between plants, about 25 MW of nuclear moves from Watts
Bar and Browns Ferry to Sequoyah. The reason: 220 of the 255 candidate
generators are already built to their maximum in the baseline (unserved
energy is so costly that the model builds all it may), so there is no room
left to shift.

**SoCal: one swap, mostly at ×10.** Up to ×7 the only changes are about
80 MW moving from Gas GT to Gas CT. From ×8, and mostly at ×10, the model builds about 290 MW
less wind at WTGCP in central Utah (north of where the long MWC345 import
line ends) and about 300 MW more Gas CT in the Los Angeles basin (Valley
+242 MW, Alamitos +62 MW). Storage does not change. The two collector
upgrades at that wind site (GECOLLEC–MILPP1, 145 MW, and CPCOLLEC–MILPP2,
56 MW; both buses at the same point as the wind units) are dropped at ×10
along with the wind. Whether that wind was
reaching load over the penalized import corridor is plausible from the map
but has not been checked against line flows.

## How it was run

`rev` env, by full path (see the batch notes in the README):

```bash
PY=/home/rrolph/.conda-envs/rev/bin/python
export VIZ_DIR=outputs/sweep_viz_upgrade_penalty         # the rerun
# route cache: SoCal on a debug node (sbatch submit_sweep_extract_routes.sh,
# REGIONS and VIZ_DIR passed with --export), TVA on the login node
REGIONS=tva   $PY -u sweep_results.py --extract-routes
$PY sweep_results.py                                     # per-run table
$PY plot_corridor_survival_heatmap.py                    # before the zoom map
$PY plot_sweep_reroute_maps.py
$PY plot_sweep_exposure_curve.py
$PY plot_sweep_generation.py                             # ~15 s
$PY sweep_system_cost.py
```

For a new sweep, set `SWEEP=<sweep folder>` and a new `VIZ_DIR`, and rebuild
the route cache first. Slide figures were put into the deck by replacing
the image in place (python-pptx), not by rebuilding the deck.
