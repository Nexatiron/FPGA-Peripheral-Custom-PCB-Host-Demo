# FPGA Build, Simulation and Programming Guide

Target: **Lattice iCE40UP5K-SG48ITR**, top module `sensor_hub_top`, 12 MHz
external clock. Scripts live in `fpga/scripts/` and resolve all paths relative
to themselves, so they can be invoked from any working directory.

| Script | Purpose |
|--------|---------|
| `fpga/scripts/sim.sh` | Compile and run the self-checking Icarus Verilog testbench |
| `fpga/scripts/build.sh` | Full Yosys → nextpnr-ice40 → icepack bitstream build |
| `fpga/scripts/build.sh --sim` | Shortcut that invokes `sim.sh` |

---

## 1. Toolchain setup

### Option A — oss-cad-suite (recommended, all tools in one bundle)

```bash
# Download the latest release tarball from
# https://github.com/YosysHQ/oss-cad-suite-build/releases
tar -xzf oss-cad-suite-linux-x64-<date>.tgz -C /opt
source /opt/oss-cad-suite/environment
yosys -V && nextpnr-ice40 --version && icepack -h
```

`oss-cad-suite` includes `yosys`, `nextpnr-ice40`, `icepack`, `iceprog`, and
`iverilog`. Add the `source ...` line to your shell profile to make the tools
persistent.

### Option B — Ubuntu / Debian packages

```bash
sudo apt update
sudo apt install build-essential git pkg-config libftdi1-dev libusb-1.0-0-dev \
                 iverilog yosys nextpnr-ice40 fpga-utils
# fpga-utils provides icepack / iceprog on recent Ubuntu/Debian; if your
# release does not ship them, build icestorm from
# https://github.com/YosysHQ/icestorm and install FTDI udev rules below.
```

Verify the required binaries are on `PATH`:

```bash
for t in iverilog vvp yosys nextpnr-ice40 icepack iceprog; do
    command -v "$t" || echo "MISSING: $t"
done
```

> **Workspace note:** this environment currently has `iverilog` (13.0) and
> `yosys` (0.71) installed, but **not** `nextpnr-ice40` or `icepack`. Therefore
> `sim.sh` and standalone `yosys synth_ice40` can be run here, while the full
> `build.sh` place-and-route/packing stages require installing the tools above.

---

## 2. Simulation

```bash
./fpga/scripts/sim.sh
# or
./fpga/scripts/build.sh --sim
```

`sim.sh` runs:

```bash
iverilog -g2012 -Wall -s tb_sensor_hub -o <tmp>.vvp rtl/*.v tb/*.v
vvp <tmp>.vvp
```

`tb/ice40_cells_sim.v` provides behavioural models for `SB_GB`, `SB_IO` and
`SB_RGBA_DRV`. Successful output ends with `27 checks, 0 errors` and
`TESTBENCH PASSED`. The temporary `.vvp` file is removed on exit.

Four `-Wall` warnings of the form `@* is sensitive to all 4 words in array
'pwm_dc'` come from `sensor_hub_top.v` and are benign.

---

## 3. FPGA build

```bash
./fpga/scripts/build.sh
```

The script performs, into `fpga/build/`:

1. **Synthesis** — `yosys -p "synth_ice40 -top sensor_hub_top -json fpga/build/sensor_hub_top.json" fpga/rtl/*.v`
   (log: `fpga/build/yosys.log`).
2. **Place & route** — `nextpnr-ice40 --up5k --package sg48 \
   --pcf fpga/constraints/ice40up5k-sg48.pcf --json fpga/build/sensor_hub_top.json \
   --asc fpga/build/sensor_hub_top.asc --freq 12` (log: `fpga/build/nextpnr.log`,
   device utilization table printed to the console).
3. **Packing** — `icepack fpga/build/sensor_hub_top.asc fpga/build/sensor_hub_top.bin`.

To synthesize without nextpnr (useful when only Yosys is installed):

```bash
mkdir -p fpga/build && yosys -p "synth_ice40 -top sensor_hub_top -stat -json fpga/build/sensor_hub_top.json" \
    fpga/rtl/*.v
```

Pin locations come only from `fpga/constraints/ice40up5k-sg48.pcf`; power and
configuration pins are wired on the PCB (see `docs/pinout.md`).

---

## 4. Programming the W25Q32 configuration flash

The FT232H (VID `0403`, PID `6014`) provides the MPSSE interface used by
`iceprog` to program the W25Q32JV attached to the FPGA's dedicated SPI
configuration pins (`FLASH_SCK`, `FLASH_SO`, `FLASH_SI`, `FLASH_CS_N`).

1. Set the board's SPI isolation/mux/jumpers to the **flash programming** path
   (see `docs/pinout.md` §5) so FT232H `ADBUS0..3` drive the flash, not the
   FPGA user SPI port.
2. Connect USB-C and check the device is enumerated:

   ```bash
   lsusb | grep 0403:6014
   ```

3. Add a udev rule for non-root access (optional but recommended):

   ```bash
   sudo tee /etc/udev/rules.d/99-ft232h.rules >/dev/null <<'EOF'
   SUBSYSTEM=="usb", ATTR{idVendor}=="0403", ATTR{idProduct}=="6014", MODE="0666"
   EOF
   sudo udevadm control --reload-rules
   sudo udevadm trigger
   ```

4. Erase, program, and verify:

   ```bash
   iceprog -d i:0x0403:0x6014:c fpga/build/sensor_hub_top.bin
   # Optional read-back check into a file:
   iceprog -d i:0x0403:0x6014:c -r fpga/build/readback.bin -o 0x00000 -l 0x10000
   cmp fpga/build/sensor_hub_top.bin fpga/build/readback.bin
   ```

   `iceprog` asserts `~CRESET` (via FT232H `ACBUS0`), writes/erases the flash,
   then releases reset; `FPGA_CDONE` (to `ACBUS1`) should go high after boot.
   Some `iceprog` versions report `CDONE: high` at the end of a successful
   program.

5. Switch the SPI mux/jumpers back to the **runtime FPGA SPI** position, then
   run the host demo (`host/sensor_hub.py`) over the FT232H MPSSE SPI port.
   Verify `ID == 0x1C40` and `STATUS[15:13] == 3'b001`.

---

## 5. Troubleshooting

| Symptom | Likely cause / fix |
|---------|--------------------|
| `ERROR: 'nextpnr-ice40' not found` / `'icepack' not found` | Tools are not on `PATH`; install oss-cad-suite or apt packages (§1) and `source` the environment. |
| `nextpnr-ice40: unknown package pin` in PCF | Pin name mismatch with the SG48 database; compare with `fpga/constraints/ice40up5k-sg48.pcf` and `docs/pinout.md`, or temporarily use the numeric physical pin (e.g. `set_io clk_12m 2`). |
| nextpnr reports an error for `pwm[0]`/`gpio[0]` bus bits | Use indexed `set_io pwm[0] ...` syntax (as in the supplied PCF), not `set_io pwm ...`. |
| `TESTBENCH FAILED` on ID / default registers | Testbench waits 300 `clk_12m` cycles for the ~21 µs power-on reset; keep SPI SCLK within the oversampling limit (≤ 1 MHz on hardware) and check that `CS#` starts high. |
| `iceprog: Can't open FTDI device` | Missing udev rule/permissions, kernel `ftdi_sio` driver binding, or another process holding the FTDI device. Check `lsusb`, `/dev/bus/usb`, and close other host programs. |
| `iceprog: Error reading flash ID` | SPI mux in runtime instead of programming position, `~CRESET` not asserted, missing W25Q32 `+3V3`, or bad flash wiring (`FLASH_SO`/`FLASH_SI` swapped). |
| `CDONE` stays low after programming | Check `+1V2`, `+2V5`, `+3V3` rails and decoupling; confirm `~CRESET` is released (high), flash holds a valid bitstream, and `VPP_2V5` meets the iCE40UP5K requirement (`docs/pinout.md` §8). |
| SPI read of `ID` returns `0x0000` | SPI mux not in runtime position, `CDONE` low, no 12 MHz `CLK_12M` on pin 2, or host read before POR finished. Verify `SPI_CS_N`/`SPI_SCK`/`SPI_MOSI`/`SPI_MISO` nets and mode 0 framing. |
| `STATUS[5]` (`FRAME_ERR`) or `STATUS[6]` (`WP_ERR`) set | `CS#` was deasserted mid-byte, or a write targeted a read-only register (`0x00`, `0x01`, `0x07`, `0x0F`, `0x10`). Both flags are sticky and clear on a `STATUS` read. |
| ADC always returns `0` / `ADC_VALID` never sets | Set `CONTROL[0]` (`ADC_START`) or `CONTROL[1]` (`ADC_AUTO`), check `ADC_DIV` (default 7 → 750 kHz), verify MCP3208 `CS/SHDN`, `SCLK`, `DIN`, `DOUT`, `VDD`, and `VREF`. Remember `STATUS[4]` and `ADC_LAST[12]` clear on a `STATUS` read. |
| RGB LEDs never light | They are open-drain: anodes must be at `+3V3`; set `CONTROL[5] = 1` and `LED_CTRL[2:0]` for manual override, or leave override off for heartbeat/ADC/PWM0 patterns. `LED_CTRL[7:4]` does not change drive current in the current RTL. |
| nextpnr timing failure | Confirm only the 12 MHz clock is used and `--freq 12` is set; inspect `fpga/build/nextpnr.log`. Use `--timing-allow-fail` only for diagnostic builds, never for a production bitstream. |
