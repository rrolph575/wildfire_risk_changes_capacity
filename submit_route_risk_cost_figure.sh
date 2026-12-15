#!/bin/bash

#SBATCH --account=alcaps
#SBATCH --partition=debug
#SBATCH --time=0-00:30:00
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --mem=16000           # MB
#SBATCH --mail-user=rebecca.fuchs@nlr.gov
#SBATCH --mail-type=FAIL
#SBATCH --job-name=route_risk_fig
#SBATCH --output=logs/slurm-%j.out

# Redraw <region>_route_risk_cost.png from the saved GeoPackage, skipping the
# multi-hour sampling (route_risk_cost_analysis.py's "figure" mode). It runs as a
# batch job because the SoCal GeoPackage (35,400 routes) took over 2 min to load
# on a login node.
#
# Submit with, e.g.:
#   sbatch --export=ALL,REGION=socal,RISK_SOURCE=future_with_fuel submit_route_risk_cost_figure.sh

. $HOME/.bashrc
set -e

cd /projects/alcaps/bfuchs/wildfire_risk_changes_capacity
mkdir -p logs

# Call the env's Python directly (`conda activate` broke in batch jobs, Nov 2026).
PY=/home/rrolph/.conda-envs/rev/bin/python

echo "REGION=${REGION:-tva}  RISK_SOURCE=${RISK_SOURCE:-future_with_fuel}"
REGION=${REGION:-tva} RISK_SOURCE=${RISK_SOURCE:-future_with_fuel} \
    $PY route_risk_cost_analysis.py figure
