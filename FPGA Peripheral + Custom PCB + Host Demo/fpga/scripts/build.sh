#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# build.sh - Synthesize, place-and-route and pack sensor_hub_top for iCE40UP5K
# -----------------------------------------------------------------------------
# Usage:
#   ./build.sh          full bitstream build (yosys -> nextpnr-ice40 -> icepack)
#   ./build.sh --sim    run the iverilog testbench instead of the FPGA build
# -----------------------------------------------------------------------------
set -euo pipefail

FPGA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPTS_DIR="${FPGA_DIR}/scripts"
BUILD_DIR="${FPGA_DIR}/build"
TOP="sensor_hub_top"
PCF="${FPGA_DIR}/constraints/ice40up5k-sg48.pcf"
JSON="${BUILD_DIR}/${TOP}.json"
ASC="${BUILD_DIR}/${TOP}.asc"
BIN="${BUILD_DIR}/${TOP}.bin"

if [[ "${1:-}" == "--sim" ]]; then
    exec "${SCRIPTS_DIR}/sim.sh"
elif [[ $# -ne 0 ]]; then
    echo "Usage: $0 [--sim]" >&2
    exit 2
fi

for tool in yosys nextpnr-ice40 icepack; do
    if ! command -v "${tool}" >/dev/null 2>&1; then
        echo "ERROR: '${tool}' not found in PATH (see fpga/docs/build.md)." >&2
        exit 1
    fi
done

mkdir -p "${BUILD_DIR}"
mapfile -t RTL_FILES < <(find "${FPGA_DIR}/rtl" -maxdepth 1 -name '*.v' | sort)
if [[ ${#RTL_FILES[@]} -eq 0 ]]; then
    echo "ERROR: no Verilog sources found in ${FPGA_DIR}/rtl" >&2
    exit 1
fi

echo "=== 1/3 Synthesis (yosys) ==="
yosys -p "synth_ice40 -top ${TOP} -json ${JSON}" "${RTL_FILES[@]}" \
    | tee "${BUILD_DIR}/yosys.log"

echo "=== 2/3 Place & route (nextpnr-ice40) ==="
nextpnr-ice40 --up5k --package sg48 --pcf "${PCF}" \
    --json "${JSON}" --asc "${ASC}" --freq 12 \
    | tee "${BUILD_DIR}/nextpnr.log"

echo "=== Resource utilization ==="
grep -A 20 "Device utilisation" "${BUILD_DIR}/nextpnr.log" \
    || echo "(utilization table not found in nextpnr.log)"

echo "=== 3/3 Bitstream packing (icepack) ==="
icepack "${ASC}" "${BIN}"

echo "=== Done ==="
echo "Bitstream: ${BIN}"
echo "ASC      : ${ASC}"
echo "To program the W25Q32 configuration flash: iceprog -d i:0x0403:0x6014:c ${BIN}"
