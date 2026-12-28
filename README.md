# FPGA Peripheral + Custom PCB + Host Demo

A complete sensor-hub starter kit that runs from RTL to a KiCad board to host software:

- **FPGA peripheral** — `sensor_hub_top` in Verilog for the Lattice iCE40UP5K (SG48). It exposes 16-bit registers over SPI: 8 GPIO, 4 PWM channels, RGB LED control, a 12-bit ADC interface (MCP3208) with a 16-entry sample FIFO, and a heartbeat.
- **Custom PCB** — a 90 x 65 mm, 2-layer KiCad carrier board with USB-C, an FT232H USB-to-SPI bridge, the iCE40UP5K, a W25Q32 configuration flash, an MCP3208 ADC and two expansion headers. The schematic, board and project files come from one Python design spec (`design/design_spec.py`).
- **Host demo** — a Python application that talks to the board through the FT232H (SPI mode 0). A built-in simulator runs the demo and tests with no hardware.

**Result:** The host test suite passes 14/14 tests on the built-in simulator. The FPGA testbench is self-checking and ends with `27 checks, 0 errors` and `TESTBENCH PASSED`. The PCB design is complete in KiCad and **not yet manufactured**.

## Block diagram

```
 USB-C ──► FT232H (MPSSE SPI master) ──SPI mode 0──► iCE40UP5K sensor_hub_top
                                                      │
                ┌─────────────────────────────────────┼──────────────────────────┐
                ▼                                     ▼                          ▼
        MCP3208 12-bit ADC                4x PWM + 8x GPIO header (J2)    RGB LED, heartbeat
        (8 inputs on header J3)           user button, external trigger
```

The FT232H also reaches the W25Q32 flash to program the bitstream with `iceprog`.

## Repository layout

```
design/    Single-source spec + KiCad schematic / PCB / project generators
fpga/      Verilog RTL, PCF constraints, self-checking testbench, build scripts
pcb/       Generated KiCad schematic, board and project files
host/      Python host driver, device simulator, CLI demo, unit tests
docs/      Board pinout and wiring reference
```

## FPGA design (`fpga/`)

| File | Purpose |
|---|---|
| `rtl/sensor_hub_top.v` | Top level: register file, interrupts, FIFO, LED patterns, reset stretch |
| `rtl/spi_slave.v` | SPI mode 0 slave, 16-bit register access and burst transfers |
| `rtl/spi_adc_master.v` | SPI master for the MCP3208 (single-ended and differential reads) |
| `rtl/pwm.v` | 4-channel PWM with one shared period register |
| `rtl/gpio.v` | 8-bit GPIO with direction and pull-ups |
| `tb/tb_sensor_hub.v` | Self-checking testbench (27 checks, 0 errors) |
| `tb/ice40_cells_sim.v` | Behavioural models for `SB_GB`, `SB_IO`, `SB_RGBA_DRV` |
| `constraints/ice40up5k-sg48.pcf` | Pin constraints for the SG48 package |
| `scripts/sim.sh`, `scripts/build.sh` | Simulation, and Yosys → nextpnr-ice40 → icepack build |

- Clock: 12 MHz external oscillator. All timings come from this clock.
- SPI: mode 0, MSB first, 3-byte register access (command, data high, data low). Bursts auto-increment the address.
- 17 registers at `0x00`–`0x10`: `ID` (`0x1C40`), `STATUS`, `CONTROL`, ADC config and data, ADC FIFO, GPIO, PWM, `LED_CTRL`, `ADC_INTERVAL`.
- Writes to read-only registers set a sticky `WP_ERR` flag. A short frame sets `FRAME_ERR`. Both clear on a `STATUS` read.

### Simulate and build

```bash
./fpga/scripts/sim.sh      # iverilog self-checking testbench
./fpga/scripts/build.sh    # full bitstream build (needs yosys, nextpnr-ice40, icepack)
```

Tool setup, programming with `iceprog` and a troubleshooting table are in [`fpga/docs/build.md`](fpga/docs/build.md). The full register map is in [`fpga/docs/register_map.md`](fpga/docs/register_map.md).

## Custom PCB (`pcb/`, `design/`)

| Item | Value |
|---|---|
| Board | 90 x 65 mm, 2 layers, 1.6 mm FR-4 |
| Rules | 0.20 mm min track, 0.15 mm min clearance, 0.60/0.30 mm vias |
| Size | 52 components, 59 nets |
| Main parts | USB-C 16P, USBLC6-2SC6 ESD protection, FT232H (QFN-48), iCE40UP5K-SG48, W25Q32JV flash, MCP3208 ADC, 3.3 V / 2.5 V / 1.2 V LDOs, RGB LED, 12 MHz oscillator |
| Files | `pcb/sensor_hub.kicad_pro`, `.kicad_sch`, `.kicad_pcb` (KiCad 10 format) |

All board data lives in `design/design_spec.py`. Three scripts read the same spec, so RTL, pins, schematic and board stay in step:

```bash
python3 design/gen_schematic.py   # writes pcb/sensor_hub.kicad_sch
python3 design/gen_pcb.py         # writes pcb/sensor_hub.kicad_pcb (A* router + ground pour)
python3 design/gen_project.py     # writes pcb/sensor_hub.kicad_pro
```

> **Before manufacturing:** the board is a design that has not been built or tested. Open the project in KiCad, run ERC and DRC, and check the items in [`docs/pinout.md`](docs/pinout.md) §8 (datasheet items to double-check before manufacturing). Pin nets, power rails and FT232H pin map are in [`docs/pinout.md`](docs/pinout.md).

## Host software (`host/`)

- `sensor_hub.py` — transport layer, FT232H transport (`pyftdi`) and a high-level `SensorHub` register API.
- `sensor_hub_sim.py` — deterministic device simulator with the same register behaviour, so tests and the demo need no hardware.
- `demo.py` — command-line tool: read/write registers, bursts, GPIO, PWM, ADC reads and streams, LED control.
- `test_host.py` — 14 unit tests for the simulator and API.

```bash
# Run the tests (no hardware, no extra packages)
python3 -m unittest discover -s host -v

# Try the demo with the simulator
python3 host/demo.py --sim info
python3 host/demo.py --sim demo
python3 host/demo.py --sim pwm --period 2400 --duty 0:600 --duty 1:1200
python3 host/demo.py --sim adc --channel 2

# Talk to the real board (needs: python3 -m pip install -r host/requirements.txt)
python3 host/demo.py --device ftdi://ftdi:232h/1 info
```

Wiring, FT232H pin map, SPI framing and CLI examples are in [`host/README.md`](host/README.md).

## License

[MIT](LICENSE) © 2026 Nexatiron

---

*Built by [Nexatiron](https://github.com/Nexatiron) — Silicon & Hardware Design Studio.*
