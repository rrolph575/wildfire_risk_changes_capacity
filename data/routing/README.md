# Routing cost surface (local copy)

`lcp_default_agg_costs_conus_90m.tif` is a local copy of the unpenalised
least-cost-path cost surface from the sienna transmission routing pipeline
(owner: mrivers). Both TVA and SoCal read it through `region_inputs.py`.

| | |
|---|---|
| Source | `/kfs2/projects/rev/projects/sienna_transmission/tva_lcp/tva_lcp_default_agg_costs.tif` |
| Source date | 2026-07-16 08:52 (mtime kept by `cp -p`) |
| Copied | 2026-11-04 |
| Size | 1,474,572,595 bytes |
| sha256 | `b48d2a03d44374f11b7a0b244de2b8d4c87e345c0f35761540afc028c1a6001c` |
| Grid | 90 m, EPSG:5070, full CONUS (87,541 x 44,684) |

## Why one file serves both regions

mrivers confirmed (2026-11-04): "the agg_cost.tif and final_routing_layer.tif
are the same for southern California and TVA since I used the same input
layers."

That matches what we checked before the SoCal copies were deleted:
- The SoCal run's `config_build_routing_layer_file.json` is the same as TVA's
  apart from the output path.
- Over a 150 km LA-basin window, SoCal parts 1, 83 and 378 were cell-identical
  to this raster.

## Why there is a local copy

Upstream is not stable. Between 2026-11-03 and 11-04 the SoCal run folder was
renamed (`sc_lcp_test_4/` to `sc_lcp/`) and all 500 of its per-part cost
rasters were deleted. The copy keeps this pipeline runnable whatever happens
upstream.

**It can go stale.** If the routing pipeline is rebuilt with updated layers,
this copy will not change. To check, compare the upstream sha256 with the one
above:

    sha256sum /kfs2/projects/rev/projects/sienna_transmission/tva_lcp/tva_lcp_default_agg_costs.tif

The `.tif` is gitignored (1.5 GB binary); this README is committed.
