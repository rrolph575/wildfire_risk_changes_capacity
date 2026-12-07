#!/bin/bash

#SBATCH --account=alcaps
#SBATCH --partition=debug   # debug caps walltime at 1h
#SBATCH --time=0-01:00:00   # measured 1 min 17 s for the historical pass on
                            # the 2026-11-04 box, incl. the burnable-cache rebuild
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --mem=16000         # MB. Measured peak 0.73 GB; ample
#SBATCH --mail-user=rebecca.fuchs@nlr.gov
#SBATCH --mail-type=END,FAIL
#SBATCH --job-name=risk_maps
#SBATCH --output=logs/slurm-%j.out

# Regional absolute-severity risk classes (TVA + SoCal) from the p98 FWI field.
# Each FIELD_SOURCE writes to its own folder:
#   historical -> outputs/risk_historical/  TVA cutoffs derived from its box;
#                                           SoCal cutoffs PINNED (see below)
#   future     -> outputs/risk_future/      every region's cutoffs read back
#                                           from the historical gpkg
#
# Runs historical THEN future by default. The order matters: the future pass
# reads its cutoffs from the gpkg the historical pass just wrote.
#
# SoCal cutoffs are PINNED (PINNED_CUTOFFS in regional_absolute_risk_maps.py)
# at the values derived from the original box (lon -121..-114, lat 32.5..35.5),
# even though the box was expanded on 2026-11-04 to cover the routing extent.
# Those are the same values as ABS_THRESHOLDS in future_fwi_projected_hazard.py,
# so the existing future .npz (days/yr counted against them for all CONUS cells)
# stays valid and does NOT need re-running. If the pinned values ever change,
# update ABS_THRESHOLDS and re-run submit_future_fwi_projected_hazard.sh first.
#
# The SoCal burnable cache (_burnable_cache_socal.npz) is rebuilt automatically
# whenever the box changes (its length no longer matches).
#
# Submit with:  sbatch submit_regional_risk_maps.sh
# One source only, e.g.:
#   sbatch --export=ALL,FIELD_SOURCES=historical submit_regional_risk_maps.sh

. $HOME/.bashrc
set -e   # any failing command (e.g. a Python error) fails the job

cd /projects/alcaps/bfuchs/wildfire_risk_changes_capacity
mkdir -p logs

# Call the env's Python directly. `conda activate` stopped working in batch
# jobs in Nov 2026 ("conda: command not found" after the cluster's conda
# module changed), and the job then ran without numpy yet reported COMPLETED.
PY=/home/rrolph/.conda-envs/rev/bin/python

for fs in ${FIELD_SOURCES:-historical future}; do
    echo "===================== FIELD_SOURCE = $fs ====================="
    FIELD_SOURCE=$fs $PY regional_absolute_risk_maps.py
    echo
done
