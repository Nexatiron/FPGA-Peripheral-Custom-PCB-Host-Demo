# Register Map — `sensor_hub_top` (iCE40UP5K)

Source of truth: `fpga/rtl/sensor_hub_top.v` (with `spi_slave.v`, `spi_adc_master.v`,
`pwm.v`, `gpio.v`). All registers are **16 bits wide**, MSB first on SPI.
Unimplemented / reserved bits read as `0`; writes to reserved bits are ignored.
Writing any read-only register sets the sticky `WP_ERR` bit in `STATUS[6]`, and
does not modify the register.

## Address summary

| Addr | Name | Access | Reset / Default | Description |
|-----:|------|--------|-----------------|-------------|
| `0x00` | `ID` | RO | `0x1C40` | Constant device / family ID |
| `0x01` | `STATUS` | RO | `0x2000` (dynamic bits 0) | Live status, FIFO depth, sticky error flags |
| `0x02` | `CONTROL` | RW | `0x0008` | Global enables and self-clearing command pulses |
| `0x03` | `ADC_CFG` | RW | `0x0000` | MCP3208 channel and single-ended/differential mode |
| `0x04` | `ADC_DIV` | RW | `0x0007` | ADC SCLK clock divider |
| `0x05` | `GPIO_DIR` | RW | `0x0000` | GPIO[7:0] direction (`1` = output) |
| `0x06` | `GPIO_OUT` | RW | `0x0000` | GPIO[7:0] output drive value |
| `0x07` | `GPIO_IN` | RO | pin-dependent | GPIO[7:0] live input state |
| `0x08` | `PWM_PERIOD` | RW | `0x0960` (2400) | Shared PWM period in `clk_12m` cycles |
| `0x09` | `PWM_DC0` | RW | `0x0000` | PWM channel 0 duty (clock cycles) |
| `0x0A` | `PWM_DC1` | RW | `0x0000` | PWM channel 1 duty (clock cycles) |
| `0x0B` | `PWM_DC2` | RW | `0x0000` | PWM channel 2 duty (clock cycles) |
| `0x0C` | `PWM_DC3` | RW | `0x0000` | PWM channel 3 duty (clock cycles) |
| `0x0D` | `LED_CTRL` | RW | `0x0000` | RGB LED current code and manual PWM override |
| `0x0E` | `ADC_INTERVAL` | RW | `0x2EDF` (11999) | Auto-conversion reload interval |
| `0x0F` | `ADC_LAST` | RO | `0x0000` | Most recent ADC sample + sticky valid flag |
| `0x10` | `ADC_FIFO` | RO (pop) | `0x8000` when empty | 16-entry ADC sample FIFO, pops on read |

Addresses `0x11`–`0x7F` are unimplemented and read as `0x0000`.

## Register details

### `0x00` — `ID` (RO, reset `0x1C40`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:0 | `DEVICE_ID` | RO | Fixed `16'h1C40` (iCE40 family identifier) |

### `0x01` — `STATUS` (RO)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:13 | `MAGIC` | RO | Fixed `3'b001` (always `0x2000` in this field) |
| 12 | `RESERVED` | RO | Tied `0` |
| 11:7 | `FIFO_COUNT` | RO | Number of samples currently in the 16-entry ADC FIFO (`0..16`) |
| 6 | `WP_ERR` | RO (sticky) | Set by a write to any RO register; **cleared on a `STATUS` read** |
| 5 | `FRAME_ERR` | RO (sticky) | Set when `CS#` is deasserted mid-byte; **cleared on a `STATUS` read** |
| 4 | `ADC_VALID` | RO (sticky) | Set on each completed ADC conversion; **cleared on `STATUS` read** or on a `CONTROL` write with `FIFO_CLR` (`bit 4`) set |
| 3 | `ADC_BUSY` | RO | `1` while an MCP3208 conversion frame is in progress |
| 2 | `EXT_TRIG` | RO | Synchronized state of `EXT_TRIG` (pin 43) |
| 1 | `USER_BTN` | RO | Synchronized active-low `USER_BTN_N` inverted (`1` = button pressed) |
| 0 | `HEARTBEAT` | RO | Toggles every `2^22` clock cycles (~0.35 s at 12 MHz); frozen low when `CONTROL[3] = 0` |

### `0x02` — `CONTROL` (RW, reset `0x0008`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:6 | `RESERVED` | — | Reads `0`, writes ignored |
| 5 | `RGB_OVERRIDE` | RW | `1`: RGB LEDs driven by `LED_CTRL[2:0]`; `0`: automatic heartbeat / ADC activity / PWM0 pattern |
| 4 | `FIFO_CLR` | WO (pulse) | Clears ADC FIFO pointers/count (and `STATUS[4]` if written `1`); self-clears after one `clk_12m` cycle |
| 3 | `HEARTBEAT_EN` | RW | Enable heartbeat toggle (default `1`) |
| 2 | `PWM_EN` | RW | Enable PWM outputs `pwm[3:0]` |
| 1 | `ADC_AUTO` | RW | Enable periodic auto-conversions using `ADC_INTERVAL` |
| 0 | `ADC_START` | WO (pulse) | Triggers one ADC conversion; self-clears after one `clk_12m` cycle |

Writing `CONTROL` with bits `[5:0]` sets the non-pulse bits to the written values;
`ADC_START` and `FIFO_CLR` are single-cycle strobes and do not latch.

### `0x03` — `ADC_CFG` (RW, reset `0x0000`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:4 | `RESERVED` | — | Reads `0`, writes ignored |
| 3 | `DIFF` | RW | `0` = single-ended (`SGL/DIFF = 1` on MCP3208), `1` = differential (`SGL/DIFF = 0`) |
| 2:0 | `CHANNEL` | RW | Channel select `0..7`. In differential mode `channel[2]` is forced `0` internally, selecting pairs `CH0/CH1`, `CH2/CH3`, `CH4/CH5`, `CH6/CH7` with `channel[1:0]`. |

### `0x04` — `ADC_DIV` (RW, reset `0x0007`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:4 | `RESERVED` | — | Reads `0`, writes ignored |
| 3:0 | `ADC_DIV` | RW | ADC SCLK divider `N = 0..15`; `f_ADC_SCLK = 12 MHz / (2 * (N + 1))`. Default `7` → `750 kHz`. |

Check the MCP3208 datasheet maximum `f_CLK` for the chosen `VDD` before lowering
`ADC_DIV` below `2` (which produces ≥ 2 MHz).

### `0x05` — `GPIO_DIR` (RW, reset `0x0000`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:8 | `RESERVED` | — | Reads `0`, writes ignored |
| 7:0 | `DIR` | RW | Per-bit direction: `1` = output (driven by `GPIO_OUT`), `0` = input (weak pull-up enabled via `SB_IO.PULLUP`) |

### `0x06` — `GPIO_OUT` (RW, reset `0x0000`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:8 | `RESERVED` | — | Reads `0`, writes ignored |
| 7:0 | `OUT` | RW | Output drive value for GPIO bits configured as outputs |

### `0x07` — `GPIO_IN` (RO)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:8 | `RESERVED` | RO | `0` |
| 7:0 | `IN` | RO | Live pin state of `gpio[7:0]` (includes bits driven as outputs) |

### `0x08` — `PWM_PERIOD` (RW, reset `2400` = `0x0960`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:0 | `PERIOD` | RW | PWM period in `clk_12m` cycles. `f_PWM = 12 MHz / PERIOD`; default `2400` → `5 kHz`. `0` forces all PWM outputs low. |

### `0x09`–`0x0C` — `PWM_DC0`..`PWM_DC3` (RW, reset `0x0000`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:0 | `DUTY` | RW | Duty in `clk_12m` cycles; output is high while `counter < DUTY` and `CONTROL[2] = 1`. `0` = always off; `>= PWM_PERIOD` = always high (when `PWM_PERIOD != 0` and `PWM_EN = 1`). |

### `0x0D` — `LED_CTRL` (RW, reset `0x0000`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:8 | `RESERVED` | — | Reads `0`, writes ignored |
| 7:4 | `CURRENT` | RW | Stored LED current code. **RTL note:** `rgb_cur` is computed from these bits in `sensor_hub_top.v` but is not connected to `SB_RGBA_DRV`; the actual LED drive current is set at synthesis time by `RGB0_CURRENT`, `RGB1_CURRENT`, `RGB2_CURRENT = 0b000011` (`CURRENT_MODE = 0b0`). |
| 3 | `RESERVED` | — | Reads `0`, writes ignored |
| 2:0 | `MANUAL_RGB` | RW | Manual PWM bits used only when `CONTROL[5] = 1`: bit `0` → `RGB0`, bit `1` → `RGB1`, bit `2` → `RGB2` (`1` = LED on; LEDs are wired from +3V3 to the open-drain FPGA pin, so `1` sinks current). |

When `CONTROL[5] = 0`, automatic LED mapping is:
`RGB0` (pin 39) = heartbeat (if `HEARTBEAT_EN`), `RGB1` (pin 40) = `ADC_DONE` activity stretch (~10 ms after each conversion), `RGB2` (pin 41) = `pwm[0]`.

### `0x0E` — `ADC_INTERVAL` (RW, reset `11999` = `0x2EDF`)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:0 | `INTERVAL` | RW | 16-bit reload value for the auto-conversion down-counter (see timing formulas below). Default gives ~1 ms auto-conversion period at 12 MHz. |

### `0x0F` — `ADC_LAST` (RO)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15:13 | `RESERVED` | RO | `3'b000` |
| 12 | `VALID` | RO | Sticky flag set on every completed conversion; cleared on `STATUS` read or `CONTROL[4]` (`FIFO_CLR`) write |
| 11:0 | `SAMPLE` | RO | Last 12-bit MCP3208 conversion result (right-aligned) |

### `0x10` — `ADC_FIFO` (RO, pop-on-read)

| Bits | Field | Access | Description |
|-----:|-------|--------|-------------|
| 15 | `UNDERFLOW` | RO | `1` when the FIFO was empty at the time of this read |
| 14:12 | `RESERVED` | RO | `3'b000` |
| 11:0 | `SAMPLE` | RO | Oldest 12-bit sample; **each read pops one entry** when `FIFO_COUNT > 0` |

The FIFO is 16 words deep. New samples are dropped (not pushed) while full;
reads from an empty FIFO return `0x8000` and do not change the read pointer.
A rising edge on `EXT_TRIG` (pin 43) also starts a one-shot conversion.

## SPI framing

* Mode 0: `CPOL = 0`, `CPHA = 0`, MSB first. Master drives `MOSI` on the falling
  edge of `SPI_SCK`, slave updates `MISO` on the falling edge, both sample on the
  rising edge. `spi_slave.v` synchronizes `SCK`, `CS#`, and `MOSI` to the 12 MHz
  system clock; keep `f_SCLK <= 1 MHz` for ≥ 12× oversampling (the testbench uses
  ~1.67 MHz; FT232H MPSSE should be configured for ≤ 1 MHz).
* Every 16-bit register access is **3 bytes**:

| Byte | MOSI (master → FPGA) | MISO (FPGA → master) |
|-----:|----------------------|----------------------|
| 0 | `[1'b0, addr6:0]` for write, `[1'b1, addr6:0]` for read | `0x00` |
| 1 | write `data[15:8]`, read `0x00` (dummy) | read `reg_rdata[15:8]`, write `0x00` |
| 2 | write `data[7:0]`, read `0x00` (dummy) | read `reg_rdata[7:0]`, write `0x00` |

* **Burst mode:** while `CS#` stays low, byte 0 is sent only once. Each subsequent
  pair of bytes completes a 16-bit word; after each complete word the 7-bit
  register address auto-increments (`addr = (addr + 1) & 0x7F`), so a single
  `CS#` assertion can stream consecutive registers. Deassert `CS#` between
  different starting addresses / switching between read and write.
* Deasserting `CS#` mid-byte latches `STATUS[5]` (`FRAME_ERR`), cleared by
  reading `STATUS`.

### Burst read example — `GPIO_DIR`, `GPIO_OUT`, `GPIO_IN`, `PWM_PERIOD`

Read 4 consecutive words starting at `0x05` (12 data bytes after the command):

13 bytes total with `CS#` low: 1 command byte (`0x85` = read from `0x05`) followed
by 12 dummy bytes. MISO delivers one 16-bit word for every two dummy bytes:

| Byte # | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|--------|---|---|---|---|---|---|---|---|---|---|----|----|----|
| MOSI | `0x85` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` | `0x00` |
| MISO | `0x00` | `0x05` hi | `0x05` lo | `0x06` hi | `0x06` lo | `0x07` hi | `0x07` lo | `0x08` hi | `0x08` lo | — | — | — | — |

Only 8 data bytes are needed for 4 words (bytes 0..8); the extra bytes shown
would wrap to `0x09`..`0x0B` if sent. Word 0 = `GPIO_DIR`, word 1 = `GPIO_OUT`,
word 2 = `GPIO_IN`, word 3 = `PWM_PERIOD`. `CS# high` after the last word.

### Burst write example — `PWM_DC0..PWM_DC3`

Write four 16-bit duty values starting at `0x09` (1 command byte + 8 data bytes):

```
CS# low
MOSI: 09  D0_hi D0_lo  D1_hi D1_lo  D2_hi D2_lo  D3_hi D3_lo
MISO: 00  00    00     00    00     00    00     00    00
CS# high
```

### Single read example — `ID`

```
CS# low
MOSI: 80 00 00     (R/W=1, addr=0x00, two dummy bytes)
MISO: 00 1C 40     (returns 0x1C40)
CS# high
```

## ADC conversion timing

Let `f_CLK = 12 MHz` (`T_CLK = 83.33 ns`) and `N = ADC_DIV[3:0]` (`0..15`).

1. **ADC SPI clock:**

   `f_ADC_SCLK = f_CLK / (2 * (N + 1))`

   | `ADC_DIV` | `f_ADC_SCLK` | 24-bit frame time |
   |----------:|-------------:|------------------:|
   | 0 | 6.000 MHz | 4.0 µs |
   | 2 | 2.000 MHz | 12.0 µs |
   | 3 | 1.500 MHz | 16.0 µs |
   | 7 (default) | 750 kHz | 32.0 µs |
   | 15 | 375 kHz | 64.0 µs |

2. **One conversion duration** (24 SCLK periods at `2*(N+1)` system clocks each,
   plus one `clk_12m` cycle for `CS#` assertion):

   `t_CONV ≈ 24 / f_ADC_SCLK = 48 * (N + 1) * T_CLK`

   With the default `N = 7`: `t_CONV = 32 µs` (384 `clk_12m` cycles).

3. **MCP3208 frame** (CPOL=0, CPHA=0, 24 bits):
   `MOSI = {5'b00000, 1'b1, ~DIFF, (DIFF ? 1'b0 : CHANNEL[2]), CHANNEL[1:0], 14'b0}`;
   `MISO[11:0]` is the right-aligned 12-bit result captured on rising edges
   `13..24`. `adc_valid` pulses for one `clk_12m` cycle at the final falling
   edge, latching `ADC_LAST` and pushing the sample into the FIFO if not full.

4. **Auto-conversion period** (`CONTROL[1] = 1`): the down-counter loads
   `ADC_INTERVAL` (`M`) on reset, `FIFO_CLR`, while `ADC_BUSY`, and on every
   reload; `auto_start` fires when the counter reaches `0` and the ADC is idle
   with FIFO space. Nominal period between start pulses:

   `T_AUTO ≈ (M + 1) * T_CLK = (ADC_INTERVAL + 1) / 12 MHz` (plus `t_CONV` while busy)

   With default `M = 11999`: `(11999 + 1) / 12 MHz = 1.000 ms` (~1 kHz sampling),
   or ~1.032 ms including a default 32 µs conversion. Because conversions are
   gated by `!ADC_BUSY && !FIFO_FULL`, no samples are lost and `M` must be large
   enough to allow `t_CONV` to finish; for `M` near 0 the effective rate is
   limited by `t_CONV` and FIFO backpressure.

5. **Conversion triggers:** `CONTROL[0]` (`ADC_START` pulse), `CONTROL[1]`
   (`ADC_AUTO`), or a rising edge on `EXT_TRIG`. `ADC_DONE` (pin 45) is a
   ~10 ms high pulse stretched from `adc_valid` for visual indication and also
   drives the automatic `RGB1` LED.
