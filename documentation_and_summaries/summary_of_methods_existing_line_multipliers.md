# Summary of methods: wildfire cost multipliers for upgrading existing lines

A plain-language walkthrough of `existing_line_upgrade_multipliers.py`. It gives
every existing line that Sienna/Invest may upgrade a wildfire cost multiplier,
so that upgrades are priced by wildfire risk the same way new candidate lines
already are (see `summary_of_methods_transmission_cost_penalty.md`).

## Goal

Close a gap in the first Sienna/Invest wildfire-penalty sweep (jpotts, Nov 2026).
In Sienna/Invest:

- **New candidate lines** must be **≥ 230 kV**. Their capital cost carried our
  wildfire penalty (`<region>_route_endpoint_costs_high_of_<h>.csv`).
- **Existing lines below 230 kV** can be **upgraded** to up to 2× their rating,
  at a flat $/MW. Lines at 230 kV and above cannot be upgraded. The upgrade
  option exists because low-voltage-only areas were showing unserved load.

The sweep penalised only the candidates. An upgrade through a high-risk valley
cost the same as one through a parking lot, so the model could avoid the penalty
without avoiding the risk.

## Why it mattered: what the first sweep did

Exposure = MW built × km of line in a risk class, straight from/to geometry,
TVA baseline (no penalty) vs high = 10:

| | Baseline | x10 | Change |
|---|---|---|---|
| New 500 kV corridors, medium+high (GW·km) | 82.7 | 36.7 | −46.0 |
| Upgrades < 230 kV, medium+high (GW·km) | 33.5 | 76.0 | +42.5 |
| **Total medium+high** | 116.2 | 112.7 | **−3%** |
| **Total high only** | 17.7 | 28.1 | **+59%** |

TVA swapped new 500 kV corridors for upgrades of 161 kV lines through the same
ground. The penalty cut new-line exposure by more than half, but upgrades
absorbed 92% of it, and high-risk exposure *rose*. SoCal upgrade MW did not
grow with the penalty, but the lines it does upgrade are mostly short 34.5 kV
ties in high-risk wind areas (median ×10 at high = 10), so its results will
also move once upgrades are penalised.

## Inputs

| Purpose | Path |
|---|---|
| Expandable lines (from jpotts) | `data/TVA_expandable_lines.csv` (1,915), `data/SC_ESPRS_expandable_lines.csv` (1,393): name, voltage_kv, from_bus, to_bus |
| Bus coordinates | `node_coordinates.csv` in the sweep's unpenalised run folders under `/projects/alcaps/jpotts/wildfire_cost_penalty_future_with_fuel/` |
| Risk classes | `outputs/risk_future_with_fuel/abs_risk_future_fuel_<region>_risk_classes.gpkg`, `combined_level` |

Every bus in both lists has coordinates. 64 TVA and 13 SoCal list lines are not
in the sweep's `input_transmission.csv`. They get multipliers anyway and are
flagged `in_sienna_inputs = False`, because they are too few to matter.

## Steps

1. **Path.** A straight line between the two buses. Existing lines have no
   routed path from us.
2. **Sample.** Every ~90 m along the line, take the combined risk class of the
   nearest grid cell (~2.8 km). Points off the grid (ocean, outside the region
   box) are `outside`. Zero-length lines (both buses at one point: 435 TVA,
   797 SoCal) take the class of that point.
3. **Shares.** `share_c` = fraction of the line's **length** in class c.
4. **Multiplier.** For each `high` in 1.5, 2, 3 … 10, the class multipliers are
   `np.linspace(1, high, 4)` for none / low / medium / high (the same as the
   candidates), and 1.0 for outside:

       multiplier = Σ_c share_c × m_c

   Toy example at high = 10 (none ×1, high ×10): a line that is half none and
   half high gets 0.5 × 1 + 0.5 × 10 = **×5.5**.

## Length-weighted, not cost-weighted (differs from the candidates)

The candidate multipliers are **cost-weighted**: each 90 m cell counts by its
routing-surface cost. That is exact for candidates, because a candidate's cost
*is* the sum of those cells along its least-cost path. (In SoCal, length shares
understated the candidate penalty by 7% median, because high-risk cells there
are expensive mountain cells.)

Upgrades are **length-weighted** instead, because:

- an upgrade's cost in Sienna is a flat $/MW that does not come from our cost
  surface, and
- a straight line does not follow the real line's terrain, so weighting by the
  cells it happens to cross would add false precision.

The resulting multiplier reads simply: "x% of this line's length runs through
high-risk land."

## What came out

| | TVA | SoCal |
|---|---|---|
| Lines / total length | 1,915 / 20,755 km | 1,393 / 6,673 km |
| Length share none / low / medium / high / outside | 34 / 22 / 26 / 15 / 4% | 60 / 17 / 10 / 13 / 0% |
| Median multiplier at high = 10, all lines | ×4.0 | ×1.0 |
| Median at high = 10, lines Sienna upgraded at x10 | ×4.7 | ×10 |

## Outputs (`outputs/cost_penalty_future_with_fuel/`)

- `<region>_existing_line_class_shares.csv`: one row per line, with bus
  coordinates, `length_km`, `share_none/low/medium/high/outside`, `n_samples`,
  and `in_sienna_inputs`.
- `<region>_existing_line_multipliers_high_of_<h>.csv` (20 files): name, buses,
  voltage, length_km, `multiplier`, `pct_increase`, `in_sienna_inputs`.
  Sienna multiplies `capital_cost_usd_per_mw` by `multiplier`. The `<h>` tags
  match the candidate files (1.5 → `1point5`), so each sweep level pairs the
  two files of the same tag. jpotts reads them directly from this folder.

## Limitations

- **Straight lines.** Real lines bend. Most lines are short (TVA's 161 kV
  network especially), so the class shares are a fair approximation, but a
  long line along a ridge may be misclassified.
- **Grid resolution.** The risk grid is ~2.8 km, so a line shorter than a cell
  takes one class.
- **Cost only.** Like the candidate penalty, this is a one-time build-cost
  penalty. It does not model lines being de-energised (public safety power
  shutoffs) or failing during fire weather, which is the mechanism by which
  low-voltage areas actually lose load.

## How it was run

Seconds, on a login node, in the `rev` env:

    REGIONS="tva socal" python existing_line_upgrade_multipliers.py
