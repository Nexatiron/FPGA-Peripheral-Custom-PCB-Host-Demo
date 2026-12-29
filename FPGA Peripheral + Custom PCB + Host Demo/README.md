# FPGA Sensor Hub — Custom PCB + Host Demo

A complete USB-attached sensor hub built around a **Lattice iCE40UP5K** FPGA and an
**FT232H** USB-to-SPI bridge on a custom carrier PCB. The FPGA exposes a 16-bit
register interface over SPI mode 0, with an MCP3208 SPI ADC master, 8-bit GPIO,
4-channel PWM, and a 16-entry ADC sample FIFO. A Python host library, simulator,
test suite, and CLI let you exercise the design with or without hardware.

## Repository layout

| Path | Contents |
|------|----------|
| `fpga/rtl/` | Verilog RTL (`sensor_hub_top`, `spi_slave`, `spi_adc_master`, `gpio`, `pwm`) |
| `fpga/tb/` | Self-checking Icarus Verilog testbench + iCE40 cell simulation models |
| `fpga/constraints/` | iCE40UP5K-SG48 pin constraints (`.pcf`) |
| `fpga/scripts/` | `sim.sh` (testbench) and `build.sh` (Yosys → nextpnr-ice40 → icepack) |
| `fpga/docs/` | [Build/programming guide](fpga/docs/build.md), [register map](fpga/docs/register_map.md) |
| `pcb/` | KiCad schematic, PCB, and project files (`sensor_hub.*`) |
| `docs/` | [Board pinout & wiring reference](docs/pinout.md) |
| `design/` | Python generators that produce the KiCad schematic, PCB, and project from a shared spec |
| `host/` | Python host API, FT232H MPSSE transport, deterministic simulator, CLI demo, and unit tests ([host README](host/README.md)) |

## Quick start

### Simulate the FPGA

```bash
./fpga/scripts/sim.sh
```

Requires `iverilog` and `vvp` (e.g. from [oss-cad-suite](https://github.com/YosysHQ/oss-cad-suite-build/releases)).

### Build the bitstream

```bash
./fpga/scripts/build.sh
```

Requires `yosys`, `nextpnr-ice40`, and `icepack`; output lands in `fpga/build/`.
See [fpga/docs/build.md](fpga/docs/build.md) for toolchain setup and flash programming.

### Run the host demo (no hardware needed)

```bash
python3 host/demo.py --sim info
python3 host/demo.py --sim demo
python3 -m unittest discover -s host -v
```

For real hardware, install `host/requirements.txt` (`pyftdi`) and pass
`--device ftdi://ftdi:232h/1`. See [host/README.md](host/README.md) for the full
CLI, wiring map, and API.

## Regenerating the KiCad files

The `design/` scripts share `design_spec.py` as the single source of truth for
nets, pin assignments, and design rules. Run `python3 design/gen_schematic.py`,
`gen_pcb.py`, and `gen_project.py` to regenerate the corresponding files in `pcb/`
(note: `gen_project.py` currently uses a KiCad demo `.kicad_pro` template from
`/usr/share/kicad/demos/`).

## License

[MIT](LICENSE) — Copyright (c) 2026 Nexatiron.
