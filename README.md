# Sensor Hub Host (FT232H SPI)

This directory contains a small Python host-side starter kit for the iCE40UP5K sensor hub peripheral. It talks to the FPGA over SPI mode 0 using an FT232H USB-to-SPI bridge (MPSSE).

## Files

- `sensor_hub.py` – transport abstraction, FT232H transport (`pyftdi`), and high-level `SensorHub` register API.
- `sensor_hub_sim.py` – deterministic simulator (no hardware) implementing the same register behavior for tests/demos.
- `demo.py` – CLI for info/read/write/burst/GPIO/PWM/ADC/LED operations and a scripted demo.
- `test_host.py` – `unittest` suite for the simulator/API.
- `requirements.txt` – Python dependency for real hardware (`pyftdi`).

## Wiring / FT232H MPSSE pin map

The host expects the FT232H in MPSSE SPI mode:

| FT232H pin | Signal | Direction | Notes |
|---|---|---:|---|
| ADBUS0 | SCLK | out | SPI clock, mode 0 (CPOL=0, CPHA=0) |
| ADBUS1 | MOSI | out | MSB-first |
| ADBUS2 | MISO | in | MSB-first |
| ADBUS3 | CS# | out | Held low for the full register transaction/burst |
| ACBUS0 | FPGA_CRESET_N | out | Active-low FPGA reset (optional host control) |
| ACBUS1 | FPGA_CDONE | in | Configuration done (optional readback) |

Power/reset note: after POR/reset, wait at least ~1 ms before accessing registers (the RTL reset stretch is ~21 us at 12 MHz; 1 ms is a safe host-side delay).

## SPI register framing

Each 16-bit register access is 3 bytes with CS# held low:

- byte0: `{R/W, addr[6:0]}` where bit7 is `1=read`, `0=write`
- byte1: data[15:8] for write, or `0x00` dummy for read
- byte2: data[7:0] for write, or `0x00` dummy for read

Burst transfers keep CS# low: send one command byte then `N*2` data bytes for consecutive registers (address auto-increments). For reads, MISO byte 0 is dummy and subsequent MISO bytes are the returned register words.

## Setup

Python 3 is required. The simulator and tests have no third-party dependencies.

For real FT232H hardware:

```bash
python3 -m pip install -r host/requirements.txt
```

### FTDI driver / udev (Linux)

`pyftdi` uses `libusb`/`pyusb` and typically requires udev access to the FT232H.

Example udev rule (`/etc/udev/rules.d/99-ftdi.rules`):

```udev
SUBSYSTEM=="usb", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6014", MODE="0666", GROUP="plugdev"
```

Then reload rules:

```bash
sudo udevadm control --reload-rules
sudo udevadm trigger
```

You may also need to unload/conflict with kernel FTDI serial drivers depending on distro (`ftdi_sio`/`usbserial`) when using MPSSE via libusb.

## CLI usage

Run from the project root (or `host/` by adjusting paths):

```bash
# Simulator (default when no --device is given)
python3 host/demo.py --sim info
python3 host/demo.py --sim demo

# Read/write registers
python3 host/demo.py --sim read 0x00
python3 host/demo.py --sim write 0x06 0x00A5
python3 host/demo.py --sim burst 0x08 5

# GPIO (dir/out optional)
python3 host/demo.py --sim gpio 0xFF 0x0F

# PWM
python3 host/demo.py --sim pwm --period 2400 --duty 0:600 --duty 1:1200 --duty 2:1800 --duty 3:2400

# ADC one-shot / stream
python3 host/demo.py --sim adc --channel 2
python3 host/demo.py --sim adc --channel 0 --stream 8

# LED control
python3 host/demo.py --sim led --current 0x5 --rgb 0x5 --manual
```

Real hardware example:

```bash
python3 host/demo.py --device ftdi://ftdi:232h/1 --freq 1000000 info
python3 host/demo.py --device ftdi://ftdi:232h/1 adc --channel 0 --stream 16
```

## Running tests

```bash
python3 -m unittest discover -s host -v
```

## API quick start

```python
from sensor_hub import FtdiSpiTransport, SensorHub
from sensor_hub_sim import SimSensorHub

# Hardware
# hub = SensorHub(FtdiSpiTransport("ftdi://ftdi:232h/1", frequency=1_000_000))
# hub.reset()  # optional if ACBUS GPIO reset is wired/configured

# Simulator
hub = SimSensorHub()
print(hex(hub.read_id()))
print(hub.read_status())
hub.gpio_set_dir(0xFF)
hub.gpio_write(0x55)
sample = hub.adc_read_channel(0)
print(sample)
```

## Notes

- `read_status()` returns decoded fields and corresponds to a STATUS register read; hardware clears `WP_ERR`/`FRAME_ERR` and ADC-valid sticky state on STATUS read.
- `FtdiSpiTransport.reset_fpga()` is best-effort and depends on pyftdi GPIO access to ACBUS pins. If unavailable, reset the FPGA externally and wait 1 ms before register access.
- The simulator is deterministic and advances ADC/auto-FIFO state during register accesses (no background threads), making it suitable for unit tests and CI.
