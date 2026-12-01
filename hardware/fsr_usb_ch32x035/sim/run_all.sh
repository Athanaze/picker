#!/usr/bin/env bash
# Standalone reproducible runner for the CH32X035F7P6 FSR analog & ADC ngspice suite.
# Edit the 3 user multimeter measurements in params.inc, then run: ./run_all.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"
mkdir -p out

echo "[1/5] Running sim1_dc_sweep.cir ..."
ngspice -b sim1_dc_sweep.cir > out/sim1.log 2>&1

echo "[2/5] Running sim2a_transient_settling.cir ..."
ngspice -b sim2a_transient_settling.cir > out/sim2a.log 2>&1

echo "[3/5] Running sim2b_charge_pump.cir ..."
ngspice -b sim2b_charge_pump.cir > out/sim2b.log 2>&1

echo "[4/5] Running sim3_filter_ac_step.cir ..."
ngspice -b sim3_filter_ac_step.cir > out/sim3.log 2>&1

if grep -i -E "error|failed|no such variable|cannot" out/sim1.log out/sim2a.log out/sim2b.log out/sim3.log; then
  echo "ERROR: ngspice reported errors in logs above!" >&2
  exit 1
fi

echo "[5/5] Cross-checking physics & rendering plots ..."
MPLCONFIGDIR="${MPLCONFIGDIR:-/tmp/mpl_hw_adc_sim}" python3 analyze_and_plot.py --sim-dir "$HERE" "$@"
echo "All ngspice simulations, analytical checks, and PNG plots succeeded."
