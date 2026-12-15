#!/bin/bash

#SBATCH --account=alcaps
#SBATCH --partition=debug
#SBATCH --time=0-00:20:00
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --mem=16000           # MB
#SBATCH --mail-user=rebecca.fuchs@nlr.gov
#SBATCH --mail-type=FAIL
#SBATCH --job-name=sweep_routes
#SBATCH --output=logs/slurm-%j.out

# Build the route cache (<VIZ_DIR>/<region>_built_routes.csv) for the new
# lines built in a Sienna sweep: one scan of <region>_route_risk_cost.gpkg
# (SoCal: 477 MB, no index on bus names, too slow for a login node).
#
# Submit with, e.g. (SoCal, upgrade-penalty rerun):
#   sbatch --export=ALL,REGIONS=socal,VIZ_DIR=outputs/sweep_viz_upgrade_penalty submit_sweep_extract_routes.sh
# SWEEP defaults to jpotts's sweep folder (see sweep_results.py).

. $HOME/.bashrc
set -e

cd /projects/alcaps/bfuchs/wildfire_risk_changes_capacity
mkdir -p logs

# Call the env's Python directly (`conda activate` broke in batch jobs, Nov 2026).
PY=/home/rrolph/.conda-envs/rev/bin/python

echo "REGIONS=${REGIONS:-socal}  VIZ_DIR=${VIZ_DIR:-outputs/sweep_viz}  SWEEP=${SWEEP:-default}"
REGIONS=${REGIONS:-socal} VIZ_DIR=${VIZ_DIR:-outputs/sweep_viz} \
    /usr/bin/time -v $PY -u sweep_results.py --extract-routes
