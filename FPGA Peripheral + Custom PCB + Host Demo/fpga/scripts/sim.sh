#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# sim.sh - Compile and run the self-checking iverilog testbench
# -----------------------------------------------------------------------------
set -euo pipefail

FPGA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VVP="$(mktemp "${TMPDIR:-/tmp}/sensor_hub_tb.XXXXXX.vvp")"
trap 'rm -f "${VVP}"' EXIT

iverilog -g2012 -Wall -s tb_sensor_hub -o "${VVP}" \
    "${FPGA_DIR}"/rtl/*.v "${FPGA_DIR}"/tb/*.v

vvp "${VVP}"
