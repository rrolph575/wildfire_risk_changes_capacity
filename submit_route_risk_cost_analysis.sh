#!/bin/bash

#SBATCH --account=alcaps
#SBATCH --partition=standard  # SoCal needs more than debug's 1 h cap
#SBATCH --time=0-16:00:00     # TVA: 5-15 min per source. SoCal (35,439 routes,
                              # ~50x TVA's total route length): estimated 4-12 h
                              # for ONE source -- unmeasured, so generous. For
                              # several SoCal sources raise toward the 48 h max.
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --mem=32000           # MB. TVA measured peak 1.03 GB; SoCal's cost
                              # windows are ~4x larger, so 32 GB for headroom
#SBATCH --mail-user=rebecca.fuchs@nlr.gov
#SBATCH --mail-type=FAIL
#SBATCH --job-name=route_risk_cost
#SBATCH --output=logs/slurm-%j.out

# Per-route wildfire cost penalty for the existing TVA least-cost paths.
# Measured on a login node before this script existed: 6 min 48 s, 1.03 GB peak.
# It loads two 6,296 x 8,268 float32 cost windows (~208 MB each) into memory and
# walks 1,509 routes over them, so it is the one step in this project that
# genuinely wants a compute node.
#
# Reads whichever penalty raster RISK_SOURCE selects inside
# route_risk_cost_analysis.py, and writes its outputs alongside it in
# outputs/cost_penalty_<source>/. Currently set to "future".
#
# Depends on that raster existing, so run transmission_cost_risk_penalty.py
# (with the matching RISK_SOURCE) first if it is missing or the risk classes /
# multipliers have changed.
#
# Submit with:  sbatch submit_route_risk_cost_analysis.sh

. $HOME/.bashrc
set -e   # any failing command (e.g. a Python error) fails the job

cd /projects/alcaps/bfuchs/wildfire_risk_changes_capacity
mkdir -p logs

# Call the env's Python directly. `conda activate` stopped working in batch
# jobs in Nov 2026 ("conda: command not found" after the cluster's conda
# module changed), and the job then ran without numpy yet reported COMPLETED.
PY=/home/rrolph/.conda-envs/rev/bin/python

# Sources to re-cost, space separated. Override at submit time with e.g.
#   sbatch --export=ALL,SOURCES="future_with_fuel" submit_route_risk_cost_analysis.sh
for src in ${SOURCES:-historical future future_with_fuel}; do
    echo "===================== RISK_SOURCE = $src ====================="
    RISK_SOURCE=$src $PY route_risk_cost_analysis.py
    echo
done
