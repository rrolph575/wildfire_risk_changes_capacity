"""
Per-region routing inputs, in one place so the cost and route scripts agree.

Both transmission_cost_risk_penalty.py and route_risk_cost_analysis.py need the
same three upstream files, and both previously hardcoded the TVA paths. Holding
them here means adding a region is one edit, not two that can drift apart.

    cost_tif     the unpenalised least-cost-path cost surface (90 m, EPSG:5070)
    routes_csv   route endpoints, used to drop routes leaving the region
    routes_gpkg  the routed LineStrings, re-costed by route_risk_cost_analysis

COST SURFACE: ONE FILE FOR BOTH REGIONS. The routing pipeline builds a single
full-CONUS cost surface from the same input layers for every region. mrivers
confirmed this on 2026-11-04 ("the agg_cost.tif and final_routing_layer.tif
are the same for southern California and TVA since I used the same input
layers"). Both regions read a local copy in data/routing/. Its source, sha256,
and the reason for the copy are in data/routing/README.md.

SOCAL routes come from the sc_lcp routing run (named sc_lcp_test_4 until
2026-11-04), which was split into 500 parts. routes_gpkg is the merged file:
combine_route.py in that folder joins the 500 part gpkgs into 35,439 routes.
"""

import os

_REV = "/kfs2/projects/rev/projects/sienna_transmission"
_SC = f"{_REV}/sc_lcp"
_COST = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "data", "routing", "lcp_default_agg_costs_conus_90m.tif")

REGION_INPUTS = {
    "tva": {
        "cost_tif":    _COST,
        "routes_csv":  f"{_REV}/tva_lcp/tva_routes.csv",
        "routes_gpkg": f"{_REV}/tva_lcp/tva_lcp_route_points.gpkg",
    },
    "socal": {
        "cost_tif":    _COST,
        "routes_csv":  f"{_REV}/data/sc_routes.csv",
        "routes_gpkg": f"{_SC}/sc_lcp_route_points.gpkg",
    },
}


def region_input(region, key):
    """One input path, or a clear explanation of what is missing.

    Fails loudly and specifically rather than letting a None reach rasterio as
    an unreadable path -- the resulting error would name a file, not the reason
    the file is absent."""
    if region not in REGION_INPUTS:
        raise SystemExit(f"unknown REGION {region!r}; "
                         f"expected one of {sorted(REGION_INPUTS)}")
    path = REGION_INPUTS[region].get(key)
    if path is None:
        raise SystemExit(
            f"REGION={region} has no '{key}' yet.\n"
            f"  The {region} routing products have not been supplied. Add the "
            f"path to REGION_INPUTS in region_inputs.py once they arrive.")
    return path
