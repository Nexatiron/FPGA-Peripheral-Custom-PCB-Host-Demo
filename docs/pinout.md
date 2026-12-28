# Board Pinout — FT232H + iCE40UP5K Sensor Hub

This document is the board-level wiring reference for the custom carrier PCB.
It collects the exact pin/net assignments used by the FPGA constraints
(`fpga/constraints/ice40up5k-sg48.pcf`) and the host software
(`host/sensor_hub.py`), and defines the supporting power, flash, ADC, and
expansion-header connections.

Signal conventions: active-low pins are written with a leading `~` or trailing
`_N`. FPGA I/O banks are 3.3 V LVCMOS (`VCCIO_0`, `VCCIO_1`/`SPI_VCCIO1`,
`VCCIO_2` all tied to `+3V3`).

---

## 1. Power rails

| Rail | Source | Nominal | Loads |
|------|--------|--------:|-------|
| `+5V_USB` | USB-C VBUS through PTC fuse / reverse protection and 5 V TVS | 5 V | AP2112K-3.3 input, FT232H `VREGIN` (pin 40) |
| `+3V3` | AP2112K-3.3 LDO (≥ 600 mA) from `+5V_USB`; 10 µF + 0.1 µF | 3.3 V | FT232H `VPHY`/`VPLL`/`VCCIO`; iCE40 `VCCIO_2`, `SPI_VCCIO1`, `VCCIO_0`; W25Q32 `VCC`; MCP3208 `VDD`/`VREF`; pull-ups, RGB LED anodes, J2/J3 |
| `+2V5` | 2.5 V LDO (e.g. AP2112K-2.5) from `+3V3`; 1 µF + 0.1 µF | 2.5 V | iCE40 `VPP_2V5` (pin 24), J3 pin 2 |
| `+1V2` | 1.2 V LDO (e.g. AP2112K-1.2) from `+3V3`; 1 µF + 0.1 µF | 1.2 V | iCE40 `VCC` (pin 5), `VCCPLL` (pin 29), hidden symbol pin 30 `VCC` |
| `GND` | USB ground plane, solid return | 0 V | All GND/AGND pins, exposed pad (pin 49) |
| `AGND` | Connected to `GND` at a single star point under MCP3208 | 0 V | MCP3208 AGND/DGND, analog input returns |

* Place a 0.1 µF ceramic decoupling capacitor at **every** iCE40 supply pin
  (`1`, `5`, `22`, `24`, `29`, `33`) and every FT232H supply input pin.
* FT232H `VCCA` (37), `VCCCORE` (38), and `VCCD` (39) are **internal regulator
  outputs**, not external supply inputs — decouple only (VCCD: 4.7 µF + 0.1 µF;
  VCCA: 0.1 µF; VCCCORE: per FT232H datasheet). Never drive them from `+3V3`.
* Power-up sequencing: bring `+1V2` up before or simultaneously with `+3V3`
  I/O rails, then `+2V5` (check the exact iCE40UP5K sequencing requirements
  below before release).

---

## 2. FT232H (QFN-48, USB-C ↔ MPSSE SPI / control)

| Pin | Name | Net / Connection |
|----:|------|------------------|
| 1 | `XCSI` | 12 MHz crystal input (load caps to GND per crystal spec) |
| 2 | `XCSO` | 12 MHz crystal output |
| 3 | `VPHY` | `+3V3` (0.1 µF) |
| 4 | `AGND` | `GND` (analog ground) |
| 5 | `REF` | 0.1 µF to `AGND` (see §8: verify against FT232H datasheet) |
| 6 | `DM` | USB-C `D−` via USBLC6-2SC6 ESD protector |
| 7 | `DP` | USB-C `D+` via USBLC6-2SC6 ESD protector |
| 8 | `VPLL` | `+3V3` (0.1 µF) |
| 9 | `AGND` | `GND` (analog ground) |
| 10 | `GND` | `GND` |
| 11 | `GND` | `GND` |
| 12 | `VCCIO` | `+3V3` (0.1 µF) |
| 13 | `ADBUS0` | `SPI_SCK` (MPSSE clock) |
| 14 | `ADBUS1` | `SPI_MOSI` (MPSSE DO) |
| 15 | `ADBUS2` | `SPI_MISO` (MPSSE DI) |
| 16 | `ADBUS3` | `SPI_CS_N` (MPSSE CS) |
| 17 | `ADBUS4` | Spare / optional flash multiplex control |
| 18 | `ADBUS5` | Spare |
| 19 | `ADBUS6` | Spare |
| 20 | `ADBUS7` | Spare |
| 21 | `ACBUS0` | `FPGA_CRESET_N` through 1 kΩ series resistor (see §7) |
| 22 | `GND` | `GND` |
| 23 | `GND` | `GND` |
| 24 | `VCCIO` | `+3V3` (0.1 µF) |
| 25 | `ACBUS1` | `FPGA_CDONE` input (configuration done indicator) |
| 26 | `ACBUS2` | Spare |
| 27 | `ACBUS3` | Spare |
| 28 | `ACBUS4` | Spare |
| 29 | `ACBUS5` | Spare |
| 30 | `ACBUS6` | Spare |
| 31 | `ACBUS7` | Spare |
| 32 | `ACBUS8` | Spare |
| 33 | `ACBUS9` | Spare |
| 34 | `~RESET` | 0.1 µF to `GND` (power-on reset; optional 10 kΩ pull-up to `+3V3`) |
| 35 | `GND` | `GND` |
| 36 | `GND` | `GND` |
| 37 | `VCCA` | Internal 1.8 V analog rail — 0.1 µF to `GND`, no external drive |
| 38 | `VCCCORE` | Internal core rail — decoupling to `GND` per datasheet, no external drive |
| 39 | `VCCD` | Internal 1.8 V rail — 4.7 µF + 0.1 µF to `GND`, no external drive |
| 40 | `VREGIN` | `+5V_USB` (0.1 µF) |
| 41 | `AGND` | `GND` (analog ground) |
| 42 | `TEST` | `GND` |
| 43 | `EEDATA` | `GND` (no external EEPROM) |
| 44 | `EECLK` | `GND` |
| 45 | `EECS` | `GND` |
| 46 | `VCCIO` | `+3V3` (0.1 µF) |
| 47 | `GND` | `GND` |
| 48 | `GND` | `GND` |
| 49 | `EP` | `GND` (exposed pad, solder to ground plane with thermal vias) |

The FT232H MPSSE runs SPI mode 0 (CPOL=0, CPHA=0), MSB first, at ≤ 1 MHz to
match `spi_slave.v`'s synchronous input sampling from the 12 MHz FPGA clock.

---

## 3. Lattice iCE40UP5K-SG48ITR (QFN-48, 49-pin KiCad symbol)

Exact physical-pin ↔ PCF-name ↔ net mapping. **Only the 27 signal pins below
appear in `ice40up5k-sg48.pcf`.**

### 3.1 Signal pins

| Pin | PCF / Symbol pin name | Net | Direction / Function |
|----:|-----------------------|-----|----------------------|
| 2 | `IOB_6a` | `CLK_12M` | Input, 12 MHz external clock |
| 3 | `IOB_9b` | `SPI_SCK` | Input, FT232H SPI clock |
| 4 | `IOB_8a` | `SPI_MOSI` | Input, FT232H SPI data |
| 6 | `IOB_13b` | `SPI_MISO` | Output, FPGA SPI data |
| 9 | `IOB_16a` | `SPI_CS_N` | Input, FT232H SPI chip select |
| 10 | `IOB_18a` | `ADC_CS_N` | Output, MCP3208 CS/SHDN |
| 11 | `IOB_20a` | `ADC_SCLK` | Output, MCP3208 SCLK |
| 12 | `IOB_22a` | `ADC_MOSI` | Output, MCP3208 DIN |
| 13 | `IOB_24a` | `ADC_MISO` | Input, MCP3208 DOUT |
| 18 | `IOB_31b` | `PWM0` | Output, J2 PWM0 |
| 19 | `IOB_29b` | `PWM1` | Output, J2 PWM1 |
| 20 | `IOB_25b_G3` | `PWM2` | Output, J2 PWM2 |
| 21 | `IOB_23b` | `PWM3` | Output, J2 PWM3 |
| 23 | `IOT_37a` | `GPIO0` | Bidirectional, J2 GPIO0 |
| 25 | `IOT_36b` | `GPIO1` | Bidirectional, J2 GPIO1 |
| 26 | `IOT_39a` | `GPIO2` | Bidirectional, J2 GPIO2 |
| 27 | `IOT_38b` | `GPIO3` | Bidirectional, J2 GPIO3 |
| 28 | `IOT_41a` | `GPIO4` | Bidirectional, J2 GPIO4 |
| 31 | `IOT_42b` | `GPIO5` | Bidirectional, J2 GPIO5 |
| 32 | `IOT_43a` | `GPIO6` | Bidirectional, J2 GPIO6 |
| 34 | `IOT_44b` | `GPIO7` | Bidirectional, J2 GPIO7 |
| 35 | `IOT_46b_G0` | `USER_BTN_N` | Input, active-low front-panel button |
| 39 | `RGB0` | `LED_RGB0` | Open-drain RGB LED 0 (sinks current) |
| 40 | `RGB1` | `LED_RGB1` | Open-drain RGB LED 1 |
| 41 | `RGB2` | `LED_RGB2` | Open-drain RGB LED 2 |
| 43 | `IOT_49a` | `EXT_TRIG` | Input, rising-edge ADC trigger |
| 45 | `IOB_5b` | `ADC_DONE` | Output, ~10 ms activity pulse |

### 3.2 Power, configuration and dedicated SPI flash pins

| Pin | Symbol pin name | Net | Notes |
|----:|-----------------|-----|-------|
| 1 | `VCCIO_2` | `+3V3` | Bank 2 I/O supply (0.1 µF) |
| 5 | `VCC` | `+1V2` | Core supply (1 µF + 0.1 µF) |
| 7 | `CDONE` | `FPGA_CDONE` | Configuration done → FT232H `ACBUS1`; 10 kΩ pull-up to `+3V3` |
| 8 | `~CRESET` | `FPGA_CRESET_N` | Active-low reset from FT232H `ACBUS0` via 1 kΩ; 10 kΩ pull-up to `+3V3` |
| 14 | `IOB_32a_SPI_SO` | `FLASH_SO` | W25Q32 `DO` (pin 2) |
| 15 | `IOB_34a_SPI_SCK` | `FLASH_SCK` | W25Q32 `CLK` (pin 6) |
| 16 | `IOB_35b_SPI_SS` | `FLASH_CS_N` | W25Q32 `/CS` (pin 1) |
| 17 | `IOB_33b_SPI_SI` | `FLASH_SI` | W25Q32 `DI` (pin 5) |
| 22 | `SPI_VCCIO1` | `+3V3` | Bank 1 / SPI I/O supply (0.1 µF) |
| 24 | `VPP_2V5` | `+2V5` | 2.5 V programming/auxiliary supply (0.1 µF) — see §8 |
| 29 | `VCCPLL` | `+1V2` | PLL supply (1 µF + 0.1 µF) — see §8 |
| 30 | `VCC` (hidden in symbol) | `+1V2` | Hidden passive pin in KiCad symbol; tie to `+1V2` |
| 33 | `VCCIO_0` | `+3V3` | Bank 0 I/O supply (0.1 µF) |
| 49 | `GND` | `GND` | Ground / exposed center pad — see pin-49 note below |

Unused signal pins (`36` `IOT_48b`, `37` `IOT_45a_G1`, `38` `IOT_50b`, `42`
`IOT_51a`, `44` `IOB_3b_G6`, `46` `IOB_0a`, `47` `IOB_2a`, `48` `IOB_4a`) may
be left unconnected (or tied to GND as a test-point spare); they are not
referenced by the RTL or PCF.

**Pin 49 / package note (checked in `/usr/share/kicad/symbols/FPGA_Lattice.kicad_sym`,
symbol `ICE40UP5K-SG48ITR`):** the KiCad symbol defines numbered pins 1–49,
where **pin 49 is `GND` (`power_in`)** and **pin 30 is a hidden `VCC` (`passive`)**.
The SG48 QFN package has 48 perimeter leads plus an exposed center thermal pad;
KiCad assigns number `49` to that exposed pad, so the given mapping "pin 49 GND"
is consistent with the symbol. Verify that the chosen QFN-48 footprint numbers
its exposed pad `49` (not `EP` or `50`), connect it solidly to `GND` with
thermal vias, and do not expect a perimeter lead at position 49. Note also that
the symbol types `VCCPLL` (29) as `power_out` even though the board net is
`+1V2` — see §8.

The three RGB pins are open-drain outputs of `SB_RGBA_DRV`; wire each LED with
its anode to `+3V3` and cathode to `RGB0`/`RGB1`/`RGB2` (with a series resistor
if required by the LED and selected `RGBx_CURRENT` drive setting).

`CLK_12M` (pin 2) expects a 3.3 V CMOS 12 MHz clock. Use a 12 MHz crystal
oscillator module with output through a 22 Ω series resistor and 0.1 µF
decoupling, or, if using a bare 2-pin crystal, add the required load capacitors
and confirm the oscillator topology (the current pin map provides only one clock
input pin, so a bare crystal needs a second pin for the inverter output).

---

## 4. MCP3208 (12-bit, 8-channel SPI ADC)

| Pin | Name | Net / Connection |
|----:|------|------------------|
| 1 | `CH0` | J3 `ADC_CH0` |
| 2 | `CH1` | J3 `ADC_CH1` |
| 3 | `CH2` | J3 `ADC_CH2` |
| 4 | `CH3` | J3 `ADC_CH3` |
| 5 | `CH4` | J3 `ADC_CH4` |
| 6 | `CH5` | J3 `ADC_CH5` |
| 7 | `CH6` | J3 `ADC_CH6` |
| 8 | `CH7` | J3 `ADC_CH7` |
| 9 | `DGND` | `GND` (digital return) |
| 10 | `CS/SHDN` | `ADC_CS_N` (FPGA pin 10) |
| 11 | `DIN` | `ADC_MOSI` (FPGA pin 12) |
| 12 | `SCLK` | `ADC_SCLK` (FPGA pin 11) |
| 13 | `DOUT` | `ADC_MISO` (FPGA pin 13) |
| 14 | `AGND` | `AGND` (star-connected to `GND`) |
| 15 | `VREF` | `+3V3` (0.1 µF + 10 µF to `AGND`; `VREF ≤ VDD`) |
| 16 | `VDD` | `+3V3` (0.1 µF to `AGND`) |

### 4.1 `ADC_DONE` indicator

FPGA pin 45 (`IOB_5b`) emits `ADC_DONE`, a ~10 ms high pulse after each
completed conversion (driven by `adc_activity` in `sensor_hub_top.v`). Bring it
to a test point and optionally an LED; there is no dedicated J2 pin, but it
also drives `RGB1` automatically when `CONTROL[5] = 0`.

---

## 5. W25Q32JV SPI configuration flash (SOIC-8 / WSON-8)

| Pin | Name | Net / Connection |
|----:|------|------------------|
| 1 | `/CS` | `FLASH_CS_N` (FPGA pin 16, `IOB_35b_SPI_SS`) |
| 2 | `DO` (`SO`) | `FLASH_SO` (FPGA pin 14, `IOB_32a_SPI_SO`) |
| 3 | `/WP` | `+3V3` via 10 kΩ (hardware write protect inactive; may be driven by FT232H spare GPIO) |
| 4 | `GND` | `GND` |
| 5 | `DI` (`SI`) | `FLASH_SI` (FPGA pin 17, `IOB_33b_SPI_SI`) |
| 6 | `CLK` | `FLASH_SCK` (FPGA pin 15, `IOB_34a_SPI_SCK`) |
| 7 | `/HOLD` or `/RESET` | `+3V3` via 10 kΩ (0.1 µF to GND optional for `/RESET`) |
| 8 | `VCC` | `+3V3` (0.1 µF) |

**Programming path:** `iceprog` talks to the flash using the FT232H MPSSE pins
`ADBUS0..3` (`SPI_SCK`, `SPI_MOSI`, `SPI_MISO`, `SPI_CS_N`). Those same four
FT232H pins are used in normal operation for the FPGA user SPI register port
(`spi_sck`, `spi_mosi`, `spi_miso`, `spi_cs_n`). Provide a 2:1 isolation
mechanism — e.g. jumpers, 0 Ω link options, or a 3.3 V SPI bus mux controlled
by an FT232H spare GPIO — so the FT232H MPSSE can be routed either to
`FLASH_SCK/SO/SI/CS_N` (programming mode, FPGA held in `CRESET`) or to
`SPI_SCK/MOSI/MISO/CS_N` (runtime mode). Add small series resistors
(22–100 Ω) on the SPI nets to reduce ringing. Do not allow the FPGA user SPI
pins and the flash SPI pins to be driven by the master at the same time.

---

## 6. Expansion headers

### 6.1 J2 — 2×8, 2.54 mm GPIO / PWM / control header

| Pin | Net | Pin | Net |
|----:|-----|----:|-----|
| 1 | `+3V3` | 2 | `GND` |
| 3 | `GPIO0` | 4 | `GPIO1` |
| 5 | `GPIO2` | 6 | `GPIO3` |
| 7 | `GPIO4` | 8 | `GPIO5` |
| 9 | `GPIO6` | 10 | `GPIO7` |
| 11 | `PWM0` | 12 | `PWM1` |
| 13 | `PWM2` | 14 | `PWM3` |
| 15 | `EXT_TRIG` | 16 | `USER_BTN_N` |

* `GPIO[7:0]` are bidirectional with an internal weak pull-up enabled in
  `gpio.v` (`SB_IO` `PIN_TYPE = 6'b1010_01`, `PULLUP = 1`). Direction is set by
  `GPIO_DIR` (`1` = output), output level by `GPIO_OUT`, input state read from
  `GPIO_IN`. Add ESD protection / series resistors if cables leave the enclosure.
* `PWM[3:0]` are 3.3 V LVCMOS outputs sharing the `PWM_PERIOD` counter
  (default 5 kHz at 12 MHz); disabled until `CONTROL[2] = 1`.
* `USER_BTN_N`: on-board momentary pushbutton from this net to `GND` with a
  10 kΩ pull-up to `+3V3` (the header pin allows a second external button).
  The FPGA synchronizes it and inverts it into `STATUS[1]`.
* `EXT_TRIG`: external rising-edge trigger for one-shot ADC conversion; add a
  10 kΩ pull-down to `GND` (and optional 100 nF / Schmitt buffer for noisy
  sources). The FPGA synchronizes it, exposes its level in `STATUS[2]`, and
  starts a conversion on each rising edge.

### 6.2 J3 — 2×6, 2.54 mm analog / power header (MCP3208 inputs)

| Pin | Net | Pin | Net |
|----:|-----|----:|-----|
| 1 | `+3V3` | 2 | `+2V5` |
| 3 | `GND` | 4 | `AGND` |
| 5 | `ADC_CH0` | 6 | `ADC_CH1` |
| 7 | `ADC_CH2` | 8 | `ADC_CH3` |
| 9 | `ADC_CH4` | 10 | `ADC_CH5` |
| 11 | `ADC_CH6` | 12 | `ADC_CH7` |

Analog inputs should be 0–`VREF` (0–3.3 V) and can include optional RC
low-pass filtering (e.g. 100 Ω + 1 nF to `AGND`) near the MCP3208.

---

## 7. Reset and CDONE chain

```
                       10k
                 +3V3 --/\/\--+---- FPGA_CRESET_N (iCE40 pin 8, ~CRESET)
                              |     |
FT232H ACBUS0 (pin 21) --1k---+     +-- 100nF -- GND (optional debounce)
                                    +-- test point / optional reset button to GND

iCE40 CDONE (pin 7) --330R-- FPGA_CDONE -- FT232H ACBUS1 (pin 25)
       +3V3 --10k-- FPGA_CDONE
```

* Holding `FPGA_CRESET_N` low puts the iCE40 in configuration reset and is how
  `iceprog` forces the FPGA to release the dedicated SPI flash pins. The
  1 kΩ series resistor from `ACBUS0` limits current if `ACBUS0` and the
  10 kΩ pull-up / reset button contend.
* `FPGA_CDONE` high indicates a valid bitstream loaded from W25Q32; `ACBUS1`
  can poll it after `iceprog` or a power cycle. Keep the series resistor small
  enough that the pull-up and FT232H input threshold are met.
* Keep the `~CRESET` capacitor small (≤ 100 nF) so `iceprog`'s reset pulse
  timing is not distorted.

---

## 8. Datasheet items to double-check before manufacturing

1. **FT232H `REF` (pin 5):** this pin is shown with a 0.1 µF capacitor to
   `AGND` in the pin map. Confirm the exact function, recommended external
   capacitor value/voltage rating, and whether any other connection is required
   in the current FT232H datasheet and FTDI reference schematic (FTDI application
   notes have changed across revisions). Also verify the 12 MHz crystal load
   capacitance and `XCSI`/`XCSO` wiring, and the decoupling values on `VCCA`,
   `VCCCORE`, and `VCCD`.
2. **iCE40UP5K `VPP_2V5` (pin 24):** confirm the allowed voltage range,
   tolerance, current capability, power-on ramp/sequencing relative to `VCC`
   (`+1V2`) and `VCCIO` (`+3V3`), and whether 2.5 V must remain present during
   normal operation or only during configuration/OTP programming, against the
   latest Lattice iCE40 UltraPlus datasheet and pinout application note.
3. **iCE40UP5K `VCCPLL` (pin 29):** the KiCad symbol marks this as `power_out`
   (internal regulator output), while the board net ties it to the external
   `+1V2` rail. Confirm with the Lattice datasheet/reference design whether the
   pin should be driven from the external 1.2 V regulator or only decoupled
   (and with what capacitor value); driving an internal LDO output from an
   external regulator can be problematic.
4. **iCE40UP5K pin 30 (hidden `VCC`):** verify in the SG48 pinout table whether
   pin 30 is a separate 1.2 V core pin or a duplicate/hidden symbol pin, and
   make sure the footprint and schematic netlist agree.
5. **Package pin 49:** verify the exposed-pad numbering in the chosen QFN-48
   footprint matches the KiCad symbol's pin 49 (`GND`).
6. **SPI flash programming path:** verify that the selected isolation/mux
   approach meets `iceprog` timing and does not contend with the FPGA's
   dedicated SPI configuration pins during hot reconfiguration.
7. **MCP3208 `VREF` and `f_SCLK`:** verify the VDD-dependent maximum SPI clock
   (`ADC_DIV` default 7 gives 750 kHz) and `VREF ≤ VDD` from the MCP3208
   datasheet; if a lower-noise reference is used, ensure it cannot exceed `VDD`.
