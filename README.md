# FPGA Sensor Hub — Custom PCB + Host Demo

A complete USB-attached sensor hub built around a **Lattice iCE40UP5K** FPGA and an
**FT232H** USB-to-SPI bridge on a custom carrier PCB. The FPGA exposes a 16-bit
register interface over SPI mode 0, with an MCP3208 SPI ADC master, 8-bit GPIO,
4-channel PWM, and a 16-entry ADC sample FIFO. A Python host library, simulator,
test suite, and CLI let you exercise the design with or without hardware.

## Hardware previews

**3D board render (top)**

![3D render of the sensor hub PCB](docs/images/board_3d.png)

**Front copper + silkscreen (F.Cu, F.SilkS, Edge.Cuts)**

![Front copper layer of the sensor hub PCB](docs/images/board_front.png)

**Back copper + silkscreen (B.Cu, B.SilkS, Edge.Cuts, mirrored)**

![Back copper layer of the sensor hub PCB](docs/images/board_back.png)

**Schematic**

![Sensor hub schematic](docs/images/schematic.png)

> Preview images are generated from the KiCad sources in `pcb/`. The current
> auto-generated routing is **not fabrication-ready** — `kicad-cli pcb drc`
> reports shorts, clearance violations, and crossing tracks (ERC passes with
> 0 violations). Use the schematic/layout as a starting point and re-route before
> ordering boards.

## Repository layout

| Path | Contents |
|------|----------|
| `fpga/rtl/` | Verilog RTL (`sensor_hub_top`, `spi_slave`, `spi_adc_master`, `gpio`, `pwm`) |
| `fpga/tb/` | Self-checking Icarus Verilog testbench + iCE40 cell simulation models |
| `fpga/constraints/` | iCE40UP5K-SG48 pin constraints (`.pcf`) |
| `fpga/scripts/` | `sim.sh` (testbench) and `build.sh` (Yosys → nextpnr-ice40 → icepack) |
| `fpga/docs/` | [Build/programming guide](fpga/docs/build.md), [register map](fpga/docs/register_map.md) |
| `pcb/` | KiCad schematic, PCB, and project files (`sensor_hub.*`) |
| `docs/` | [Board pinout & wiring reference](docs/pinout.md), preview images |
| `design/` | Python generators that produce the KiCad schematic, PCB, and project from a shared spec |
| `host/` | Python host API, FT232H MPSSE transport, deterministic simulator, CLI demo, and unit tests ([host README](host/README.md)) |

## Opening the PCB in KiCad

The KiCad files are **KiCad 10.0** format and require KiCad 10.x to open.

1. Open `pcb/sensor_hub.kicad_pro` from KiCad's project manager, then click the
   PCB editor icon (or open `pcb/sensor_hub.kicad_pcb` directly).
2. `pcb/sensor_hub.kicad_prl` (saved viewport/visible layers) is intentionally
   not committed. On first open, press **Home** to zoom to fit and ensure
   `F.Cu`, `B.Cu`, `Edge.Cuts`, and `F.SilkS` are enabled in the Appearance panel.
3. The schematic uses **global labels** instead of drawn wires to connect nets,
   so symbols appear unlinked only if you expect wire segments.

To regenerate previews locally:

```bash
kicad-cli pcb render --side top --width 1400 --height 1000 -o docs/images/board_3d.png pcb/sensor_hub.kicad_pcb
kicad-cli pcb export svg --layers F.Cu,F.SilkS,Edge.Cuts --mode-single --page-size-mode 2 --exclude-drawing-sheet -o /tmp/front.svg pcb/sensor_hub.kicad_pcb
kicad-cli pcb export svg --layers B.Cu,B.SilkS,Edge.Cuts --mirror --mode-single --page-size-mode 2 --exclude-drawing-sheet -o /tmp/back.svg pcb/sensor_hub.kicad_pcb
# Convert the SVGs to PNG (e.g. via Inkscape, rsvg-convert, or a browser screenshot)
kicad-cli sch export pdf -o /tmp/schematic.pdf pcb/sensor_hub.kicad_sch
pdftoppm -png -r 150 -singlefile /tmp/schematic.pdf docs/images/schematic
```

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
