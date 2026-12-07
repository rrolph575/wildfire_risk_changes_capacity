"""
Wildfire cost-penalty SENSITIVITIES: reprice every route for a range of
multiplier sets without re-running the 90 m route sampling.

route_risk_cost_analysis.py writes <region>_route_class_costs.csv: each route's
ORIGINAL cost split by risk class. Any multiplier set m then reprices a route
exactly:

    adjusted = m_none*orig_none + m_low*orig_low + m_medium*orig_medium
               + m_high*orig_high + 1.0*orig_outside
    pct_increase = 100 * (adjusted / orig_sum - 1)

As in the main endpoint file, the costs handed over are on the ROUTING
PIPELINE's basis: its own `cost` scaled by pct_increase (see the distance-
weighting note in route_risk_cost_analysis.py).

MULTIPLIER SETS: for each `high` in HIGHS, np.linspace(1, high, 4) gives
none / low / medium / high, evenly spaced from 1.0 (e.g. high=4 -> 1, 2, 3, 4).
NOTE high=1.5 gives 1, 1.167, 1.333, 1.5, which is NOT the main product's
1.0 / 1.1 / 1.3 / 1.5. The main <region>_route_endpoint_costs.csv is untouched.

Outputs (to outputs/cost_penalty_<RISK_SOURCE>/), per region:
  * <region>_route_endpoint_costs_high_of_<h>.csv -- same columns and same rows
        (duplicates included) as <region>_route_endpoint_costs.csv. <h> has no
        decimal point: 1.5 -> "1point5", 2 -> "2".
  * sensitivity_multipliers.csv -- the four multipliers behind each file.

CHECK (run before sending anything): --check reprices with the main product's
1.0 / 1.1 / 1.3 / 1.5 and compares with the existing endpoint file. It should
match to rounding.

Fast (seconds); no batch job needed. Run in the `rev` env:
    REGIONS="tva socal" python route_cost_sensitivity.py           # write files
    REGIONS="tva socal" python route_cost_sensitivity.py --check   # verify only
"""

import os
import sys

import numpy as np
import pandas as pd

OUT_DIR = "/projects/alcaps/bfuchs/wildfire_risk_changes_capacity"
RISK_SOURCE = os.environ.get("RISK_SOURCE", "future_with_fuel")
PRODUCT_DIR = os.path.join(OUT_DIR, "outputs", f"cost_penalty_{RISK_SOURCE}")
REGIONS = os.environ.get("REGIONS", "tva socal").split()

CLASS_ORDER = ["none", "low", "medium", "high"]
HIGHS = [1.5, 2, 3, 4, 5, 6, 7, 8, 9, 10]
MAIN_PRODUCT = [1.0, 1.1, 1.3, 1.5]      # what the main endpoint file used


def high_tag(h):
    """1.5 -> '1point5', 2 -> '2', 2.0 -> '2' (no '.' in file names)."""
    h = float(h)
    return str(int(h)) if h.is_integer() else repr(h).replace(".", "point")


def reprice(cc, mults):
    """Endpoint table for one multiplier set, same columns as the main file."""
    adj = sum(m * cc[f"orig_cost_{c}"] for c, m in zip(CLASS_ORDER, mults))
    adj = adj + cc["orig_cost_outside"]
    pct = 100.0 * (adj / cc["orig_cost_sum"] - 1.0)
    added = cc["cost_before_penalty"] * pct / 100.0
    out = cc[["start_BusName", "end_BusName", "start_lat", "start_lon",
              "end_lat", "end_lon", "length_km", "voltage",
              "cost_before_penalty"]].copy()
    out["cost_after_penalty"] = cc["cost_before_penalty"] + added
    out["added_cost"] = added
    out["pct_increase"] = pct.round(3)
    return out


def check(region, cc):
    """Reprice with the main product's multipliers; compare with its file."""
    main = pd.read_csv(os.path.join(PRODUCT_DIR,
                                    f"{region}_route_endpoint_costs.csv"))
    new = reprice(cc, MAIN_PRODUCT)
    ok = len(main) == len(new) and (main["start_BusName"].values
                                    == new["start_BusName"].values).all()
    print(f"[{region}] rows {len(new):,} vs main {len(main):,}; "
          f"same row order: {ok}")
    for col in ("cost_after_penalty", "added_cost", "pct_increase"):
        rel = ((new[col] - main[col]).abs()
               / main["cost_before_penalty"].abs()).max()
        print(f"   {col:20s} max |diff| / cost_before = {rel:.2e}")
    return ok


def main():
    check_only = "--check" in sys.argv
    manifest = []
    for region in REGIONS:
        cc = pd.read_csv(os.path.join(PRODUCT_DIR,
                                      f"{region}_route_class_costs.csv"))
        ok = check(region, cc)
        if check_only:
            continue
        if not ok:
            raise SystemExit(f"[{region}] row mismatch with the main file; "
                             f"not writing sensitivities")
        for h in HIGHS:
            mults = np.linspace(1.0, float(h), 4)
            out = reprice(cc, mults)
            name = f"{region}_route_endpoint_costs_high_of_{high_tag(h)}.csv"
            out.to_csv(os.path.join(PRODUCT_DIR, name), index=False)
            print(f"   saved {name}: median +{out.pct_increase.median():.1f}%")
            manifest.append({"region": region, "file": name, "high": h,
                             **{f"mult_{c}": round(float(m), 6)
                                for c, m in zip(CLASS_ORDER, mults)}})
    if manifest:
        mf = os.path.join(PRODUCT_DIR, "sensitivity_multipliers.csv")
        pd.DataFrame(manifest).to_csv(mf, index=False)
        print(f"saved -> {mf}")


if __name__ == "__main__":
    main()
