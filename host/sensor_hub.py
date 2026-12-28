"""SPI host API for the iCE40UP5K sensor hub peripheral.

The device is accessed over SPI mode 0 through an FT232H USB-to-SPI bridge.
Register framing is 3 bytes per 16-bit access with CS# held low:

    byte0 = {R/W (bit7, 1=read,0=write), addr[6:0]}
    byte1 = data[15:8] (write) or 0x00 (read dummy)
    byte2 = data[7:0]  (write) or 0x00 (read dummy)

For burst transfers, keep CS# low and send one command byte followed by N*2
data bytes. Data bytes correspond to consecutive register words starting at the
commanded address.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence
import time


# Register addresses
REG_ID = 0x00
REG_STATUS = 0x01
REG_CONTROL = 0x02
REG_ADC_CFG = 0x03
REG_ADC_DIV = 0x04
REG_GPIO_DIR = 0x05
REG_GPIO_OUT = 0x06
REG_GPIO_IN = 0x07
REG_PWM_PERIOD = 0x08
REG_PWM_DC0 = 0x09
REG_PWM_DC1 = 0x0A
REG_PWM_DC2 = 0x0B
REG_PWM_DC3 = 0x0C
REG_LED_CTRL = 0x0D
REG_ADC_INTERVAL = 0x0E
REG_ADC_LAST = 0x0F
REG_ADC_FIFO = 0x10

REG_MIN = REG_ID
REG_MAX = REG_ADC_FIFO
REG_ADDR_MASK = 0x7F

ID_VALUE = 0x1C40

# STATUS bits
STATUS_HEARTBEAT = 1 << 0
STATUS_USER_BTN = 1 << 1
STATUS_EXT_TRIG = 1 << 2
STATUS_ADC_BUSY = 1 << 3
STATUS_ADC_VALID = 1 << 4
STATUS_FRAME_ERR = 1 << 5
STATUS_WP_ERR = 1 << 6
STATUS_FIFO_COUNT_MASK = 0x1F << 7
STATUS_FIFO_COUNT_SHIFT = 7
STATUS_RESERVED_TOP_MASK = 0xE000
STATUS_TOP_EXPECTED = 0x2000  # [15:13] = 001

# CONTROL bits
CTRL_ADC_START = 1 << 0
CTRL_ADC_AUTO = 1 << 1
CTRL_PWM_EN = 1 << 2
CTRL_HEARTBEAT_EN = 1 << 3
CTRL_FIFO_CLR = 1 << 4
CTRL_RGB_OVERRIDE = 1 << 5
CTRL_WRITE_MASK = 0x003F

# ADC_CFG bits
ADC_CFG_CHANNEL_MASK = 0x7
ADC_CFG_DIFF_MODE = 1 << 3

# ADC_DIV bits
ADC_DIV_MASK = 0xF

# LED_CTRL bits
LED_CTRL_RGB_PWM_MASK = 0x7
LED_CTRL_CURRENT_SHIFT = 4
LED_CTRL_CURRENT_MASK = 0xF << LED_CTRL_CURRENT_SHIFT

# ADC_LAST / ADC_FIFO bits
ADC_SAMPLE_MASK = 0x0FFF
ADC_LAST_VALID = 1 << 12
ADC_FIFO_UNDERFLOW = 1 << 15

DEFAULT_CONTROL = CTRL_HEARTBEAT_EN
DEFAULT_ADC_DIV = 7
DEFAULT_PWM_PERIOD = 2400
DEFAULT_ADC_INTERVAL = 11999

REGISTER_NAMES = {
    REG_ID: "ID",
    REG_STATUS: "STATUS",
    REG_CONTROL: "CONTROL",
    REG_ADC_CFG: "ADC_CFG",
    REG_ADC_DIV: "ADC_DIV",
    REG_GPIO_DIR: "GPIO_DIR",
    REG_GPIO_OUT: "GPIO_OUT",
    REG_GPIO_IN: "GPIO_IN",
    REG_PWM_PERIOD: "PWM_PERIOD",
    REG_PWM_DC0: "PWM_DC0",
    REG_PWM_DC1: "PWM_DC1",
    REG_PWM_DC2: "PWM_DC2",
    REG_PWM_DC3: "PWM_DC3",
    REG_LED_CTRL: "LED_CTRL",
    REG_ADC_INTERVAL: "ADC_INTERVAL",
    REG_ADC_LAST: "ADC_LAST",
    REG_ADC_FIFO: "ADC_FIFO",
}


class SensorHubError(Exception):
    """Base exception for host-side sensor hub errors."""


class ValidationError(SensorHubError, ValueError):
    """Raised for invalid register addresses or values."""


class TransportError(SensorHubError):
    """Raised when the underlying SPI transport fails."""


def _u16(value: int, name: str = "value") -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value > 0xFFFF:
        raise ValidationError(f"{name} must be a 16-bit integer (0..0xFFFF), got {value!r}")
    return value


def _reg_addr(addr: int) -> int:
    if not isinstance(addr, int) or isinstance(addr, bool) or addr < REG_MIN or addr > REG_MAX:
        raise ValidationError(f"register address must be in 0x{REG_MIN:02X}..0x{REG_MAX:02X}, got {addr!r}")
    return addr


def _encode_command(addr: int, read: bool) -> int:
    addr = _reg_addr(addr)
    return ((0x80 if read else 0x00) | (addr & REG_ADDR_MASK)) & 0xFF


@dataclass
class Status:
    """Decoded STATUS register."""

    raw: int
    top: int
    fifo_count: int
    wp_err: bool
    frame_err: bool
    adc_valid: bool
    adc_busy: bool
    ext_trig: bool
    user_btn: bool
    heartbeat: bool

    def as_dict(self) -> Dict[str, Any]:
        return {
            "raw": self.raw,
            "top": self.top,
            "fifo_count": self.fifo_count,
            "wp_err": self.wp_err,
            "frame_err": self.frame_err,
            "adc_valid": self.adc_valid,
            "adc_busy": self.adc_busy,
            "ext_trig": self.ext_trig,
            "user_btn": self.user_btn,
            "heartbeat": self.heartbeat,
        }


def decode_status(raw: int) -> Status:
    raw = _u16(raw, "status")
    return Status(
        raw=raw,
        top=(raw >> 13) & 0x7,
        fifo_count=(raw & STATUS_FIFO_COUNT_MASK) >> STATUS_FIFO_COUNT_SHIFT,
        wp_err=bool(raw & STATUS_WP_ERR),
        frame_err=bool(raw & STATUS_FRAME_ERR),
        adc_valid=bool(raw & STATUS_ADC_VALID),
        adc_busy=bool(raw & STATUS_ADC_BUSY),
        ext_trig=bool(raw & STATUS_EXT_TRIG),
        user_btn=bool(raw & STATUS_USER_BTN),
        heartbeat=bool(raw & STATUS_HEARTBEAT),
    )


class SpiTransport:
    """Abstract full-duplex SPI transport.

    Implementations must perform a full-duplex transfer while keeping CS#
    asserted for the duration of the provided byte sequence.
    """

    def transfer(self, data: bytes) -> bytes:
        """Transfer bytes while CS# is asserted and return MISO bytes."""
        raise NotImplementedError

    def exchange(self, data: Sequence[int] | bytes | bytearray, cs: bool = True) -> bytes:
        """Exchange bytes with the target.

        Args:
            data: Bytes to clock out on MOSI.
            cs: Kept for API clarity; this transport always asserts CS# for a
                transfer call. All bytes passed in one call are sent with CS#
                held low.

        Returns:
            Bytes read from MISO during the transfer.
        """
        if not cs:
            raise TransportError("cs=False is not supported; transfers must be CS#-asserted")
        payload = bytes(data)
        result = self.transfer(payload)
        if not isinstance(result, (bytes, bytearray)):
            raise TransportError(f"transport returned {type(result).__name__}, expected bytes")
        result = bytes(result)
        if len(result) != len(payload):
            raise TransportError(
                f"transport length mismatch: wrote {len(payload)} bytes, read {len(result)} bytes"
            )
        return result

    def close(self) -> None:
        """Close the transport if needed."""
        return None


class FtdiSpiTransport(SpiTransport):
    """FT232H MPSSE SPI transport using pyftdi.

    Pin mapping (MPSSE / ADBUS):
      ADBUS0=SCLK, ADBUS1=MOSI, ADBUS2=MISO, ADBUS3=CS#
      ACBUS0=FPGA_CRESET_N (active low, output)
      ACBUS1=FPGA_CDONE (input)

    The SPI port is managed by pyftdi. Reset/CDONE GPIO control uses pyftdi's
    GPIO controller on the "gpio" port when available. If GPIO control is not
    available on the selected FTDI configuration, ``reset_fpga()`` raises a
    TransportError with guidance.
    """

    def __init__(self, url: str = "ftdi://ftdi:232h/1", frequency: float = 1_000_000, cs: int = 0):
        self.url = url
        self.frequency = float(frequency)
        self.cs = int(cs)
        self._spi = None
        self._port = None
        self._gpio = None

    def _ensure_open(self) -> None:
        if self._port is not None:
            return
        try:
            from pyftdi.spi import SpiController  # type: ignore
        except Exception as exc:  # pragma: no cover - exercised only without pyftdi
            raise TransportError(
                "pyftdi is required for FtdiSpiTransport. Install with 'pip install pyftdi'."
            ) from exc
        spi = SpiController()
        try:
            spi.configure(self.url)
            self._port = spi.get_port(cs=self.cs, freq_hz=self.frequency, mode=0)
            self._spi = spi
        except Exception as exc:  # pragma: no cover - hardware dependent
            try:
                spi.terminate()
            except Exception:
                pass
            raise TransportError(f"failed to open FTDI SPI device {self.url!r}: {exc}") from exc

    def transfer(self, data: bytes) -> bytes:
        self._ensure_open()
        assert self._port is not None
        try:
            return bytes(self._port.exchange(data, duplex=True))
        except Exception as exc:  # pragma: no cover - hardware dependent
            raise TransportError(f"SPI transfer failed: {exc}") from exc

    def reset_fpga(self, low_s: float = 0.001, settle_s: float = 0.001) -> Optional[bool]:
        """Pulse FPGA_CRESET_N low via ACBUS0 and optionally read CDONE.

        Returns:
            CDONE level (True/False) when readable, otherwise None.

        Notes:
            This uses pyftdi's GPIO port and assumes ACBUS0 is wired as CRESET#
            output and ACBUS1 as CDONE input. Exact ACBUS GPIO availability
            depends on the FTDI configuration; if unavailable, use an external
            reset or wire CRESET# to a dedicated GPIO and call this only when
            supported.
        """
        try:
            from pyftdi.gpio import GpioController  # type: ignore
        except Exception as exc:  # pragma: no cover - hardware dependent
            raise TransportError("pyftdi GPIO support is unavailable for reset_fpga()") from exc

        gpio = GpioController()
        # ACBUS pins are the upper byte in many FT232H GPIO mappings; direction
        # bit1=output(CRESET#), bit0=input(CDONE) => 0b10 on upper nibble/byte.
        # We request width=8 for the high port (ACBUS) where supported.
        try:
            # Common URL form for gpio is the same device; pyftdi selects gpio port.
            gpio.configure(self.url, direction=0x01, frequency=self.frequency)
            # If configure succeeds, drive bit0 as CRESET# (active low) and read bit1 as CDONE.
            # Fallback mapping for boards where ACBUS0 maps to gpio bit0.
            gpio.write(0x00)  # CRESET# low
            time.sleep(low_s)
            gpio.write(0x01)  # CRESET# high
            time.sleep(settle_s)
            pins = gpio.read()
            cdone = bool(pins & 0x02)
            return cdone
        except Exception as exc:  # pragma: no cover - hardware dependent
            raise TransportError(
                "failed to toggle FPGA reset via FT232H GPIO. Ensure ACBUS0/ACBUS1 are wired "
                "and pyftdi GPIO access is available for this device; otherwise reset the FPGA "
                f"externally. Underlying error: {exc}"
            ) from exc
        finally:
            try:
                gpio.close()
            except Exception:
                pass

    def close(self) -> None:
        if self._spi is not None:
            try:
                self._spi.terminate()
            except Exception:
                pass
        self._spi = None
        self._port = None




class SensorHub:
    """High-level register API for the FPGA sensor hub."""

    def __init__(self, transport: SpiTransport, auto_reset_sleep_s: float = 0.001):
        self.transport = transport
        self.auto_reset_sleep_s = auto_reset_sleep_s

    def close(self) -> None:
        self.transport.close()

    def __enter__(self) -> "SensorHub":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # --- low-level register access ---

    def read_reg(self, addr: int) -> int:
        """Read a single 16-bit register."""
        addr = _reg_addr(addr)
        cmd = _encode_command(addr, read=True)
        resp = self.transport.exchange(bytes([cmd, 0x00, 0x00]))
        # resp[0] is dummy during command byte; resp[1:3] are the word.
        return (resp[1] << 8) | resp[2]

    def write_reg(self, addr: int, value: int) -> None:
        """Write a single 16-bit register."""
        addr = _reg_addr(addr)
        value = _u16(value, f"register 0x{addr:02X} value")
        cmd = _encode_command(addr, read=False)
        self.transport.exchange(bytes([cmd, (value >> 8) & 0xFF, value & 0xFF]))

    def burst_read(self, addr: int, count: int) -> List[int]:
        """Read ``count`` consecutive registers starting at ``addr``.

        The transfer keeps CS# asserted for one command byte plus ``count*2``
        data bytes.
        """
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValidationError(f"count must be a non-negative integer, got {count!r}")
        if count == 0:
            return []
        addr = _reg_addr(addr)
        end = addr + count - 1
        if end > REG_MAX:
            raise ValidationError(
                f"burst read range 0x{addr:02X}..0x{end:02X} exceeds register map max 0x{REG_MAX:02X}"
            )
        tx = bytearray([_encode_command(addr, read=True)]) + bytearray(count * 2)
        rx = self.transport.exchange(bytes(tx))
        # rx[0] dummy; rx[1:] are N words in order.
        out: List[int] = []
        for i in range(count):
            hi = rx[1 + i * 2]
            lo = rx[1 + i * 2 + 1]
            out.append((hi << 8) | lo)
        return out

    def burst_write(self, addr: int, values: Sequence[int]) -> None:
        """Write consecutive registers starting at ``addr``."""
        values = list(values)
        count = len(values)
        if count == 0:
            return
        addr = _reg_addr(addr)
        end = addr + count - 1
        if end > REG_MAX:
            raise ValidationError(
                f"burst write range 0x{addr:02X}..0x{end:02X} exceeds register map max 0x{REG_MAX:02X}"
            )
        tx = bytearray([_encode_command(addr, read=False)])
        for i, value in enumerate(values):
            v = _u16(value, f"register 0x{addr + i:02X} value")
            tx.append((v >> 8) & 0xFF)
            tx.append(v & 0xFF)
        self.transport.exchange(bytes(tx))

    # --- convenience operations ---

    def reset(self, settle_s: Optional[float] = None) -> Optional[bool]:
        """Reset the FPGA if the transport supports it, then wait for POR settle."""
        settle = self.auto_reset_sleep_s if settle_s is None else settle_s
        result = None
        reset_fn = getattr(self.transport, "reset_fpga", None)
        if callable(reset_fn):
            result = reset_fn()
        time.sleep(settle)
        return result

    def read_id(self) -> int:
        return self.read_reg(REG_ID)

    def read_status(self, clear_errors: bool = True) -> Status:
        """Read STATUS and decode it.

        Note: the hardware clears WP_ERR and FRAME_ERR on STATUS read. Use the
        returned Status object if you need the pre-clear flags from this read.
        """
        _ = clear_errors  # hardware behavior; parameter documents intent.
        return decode_status(self.read_reg(REG_STATUS))

    def read_control(self) -> int:
        return self.read_reg(REG_CONTROL)

    def write_control(self, value: int) -> None:
        self.write_reg(REG_CONTROL, _u16(value, "control") & CTRL_WRITE_MASK)

    def set_control(
        self,
        *,
        adc_start: Optional[bool] = None,
        adc_auto: Optional[bool] = None,
        pwm_en: Optional[bool] = None,
        heartbeat_en: Optional[bool] = None,
        fifo_clr: Optional[bool] = None,
        rgb_override: Optional[bool] = None,
        read_modify_write: bool = True,
    ) -> int:
        """Update CONTROL bits and return the value written.

        Self-clearing bits (ADC_START, FIFO_CLR) are written as 1 only when
        explicitly requested. When read_modify_write is False, unspecified bits
        default to 0 except HEARTBEAT_EN which defaults to its reset value (1).
        """
        if read_modify_write:
            current = self.read_control() & CTRL_WRITE_MASK
            # Do not preserve self-clearing pulses.
            current &= ~(CTRL_ADC_START | CTRL_FIFO_CLR)
        else:
            current = DEFAULT_CONTROL

        def apply(bit: int, value: Optional[bool]) -> None:
            nonlocal current
            if value is None:
                return
            if value:
                current |= bit
            else:
                current &= ~bit

        apply(CTRL_ADC_START, adc_start)
        apply(CTRL_ADC_AUTO, adc_auto)
        apply(CTRL_PWM_EN, pwm_en)
        apply(CTRL_HEARTBEAT_EN, heartbeat_en)
        apply(CTRL_FIFO_CLR, fifo_clr)
        apply(CTRL_RGB_OVERRIDE, rgb_override)
        current &= CTRL_WRITE_MASK
        self.write_control(current)
        return current

    def gpio_set_dir(self, mask: int) -> None:
        self.write_reg(REG_GPIO_DIR, _u16(mask, "gpio_dir") & 0x00FF)

    def gpio_write(self, value: int) -> None:
        self.write_reg(REG_GPIO_OUT, _u16(value, "gpio_out") & 0x00FF)

    def gpio_read(self) -> int:
        return self.read_reg(REG_GPIO_IN) & 0x00FF

    def pwm_setup(self, period: int, duty_channels: Sequence[int], enable: bool = True) -> None:
        """Configure PWM period/duties and optionally enable PWM."""
        if len(duty_channels) != 4:
            raise ValidationError("duty_channels must contain exactly 4 values for PWM0..PWM3")
        period = _u16(period, "pwm_period")
        duties = [_u16(v, f"pwm_dc{i}") for i, v in enumerate(duty_channels)]
        # Write period and duties in one burst (0x08..0x0C).
        self.burst_write(REG_PWM_PERIOD, [period, *duties])
        self.set_control(pwm_en=enable)

    def adc_config(self, channel: int, diff: bool = False) -> None:
        if not isinstance(channel, int) or isinstance(channel, bool) or channel < 0 or channel > 7:
            raise ValidationError(f"ADC channel must be 0..7, got {channel!r}")
        value = (channel & ADC_CFG_CHANNEL_MASK) | (ADC_CFG_DIFF_MODE if diff else 0)
        self.write_reg(REG_ADC_CFG, value)

    def adc_set_div(self, div: int) -> None:
        if not isinstance(div, int) or isinstance(div, bool) or div < 0 or div > 0xF:
            raise ValidationError(f"ADC div must be 0..15, got {div!r}")
        self.write_reg(REG_ADC_DIV, div & ADC_DIV_MASK)

    def adc_set_interval(self, cycles: int) -> None:
        self.write_reg(REG_ADC_INTERVAL, _u16(cycles, "adc_interval"))

    def adc_trigger(self) -> None:
        self.set_control(adc_start=True)

    def adc_last(self) -> Dict[str, Any]:
        raw = self.read_reg(REG_ADC_LAST)
        return {
            "raw": raw,
            "valid": bool(raw & ADC_LAST_VALID),
            "sample": raw & ADC_SAMPLE_MASK,
        }

    def adc_fifo_count(self) -> int:
        # STATUS read clears error flags as a side effect; use decoded count only.
        return self.read_status().fifo_count

    def adc_pop(self) -> Dict[str, Any]:
        raw = self.read_reg(REG_ADC_FIFO)
        return {
            "raw": raw,
            "underflow": bool(raw & ADC_FIFO_UNDERFLOW),
            "sample": raw & ADC_SAMPLE_MASK,
        }

    def adc_read_channel(self, channel: int, diff: bool = False, timeout_s: float = 0.1, poll_s: float = 0.001) -> int:
        """Trigger a one-shot conversion and return the sample."""
        self.adc_config(channel, diff=diff)
        self.set_control(adc_auto=False)
        self.adc_trigger()
        deadline = time.monotonic() + timeout_s
        while True:
            last = self.adc_last()
            if last["valid"]:
                return int(last["sample"])
            if time.monotonic() >= deadline:
                raise TimeoutError(f"timed out waiting for ADC sample on channel {channel}")
            time.sleep(poll_s)

    def adc_stream(self, channels: Sequence[int], count: int, diff: bool = False, interval_cycles: int = DEFAULT_ADC_INTERVAL,
                   timeout_s: float = 1.0, poll_s: float = 0.001) -> List[Dict[str, Any]]:
        """Collect samples using ADC auto mode and FIFO polling.

        The firmware samples the configured channel; to sample multiple channels
        this helper round-robins by reconfiguring ADC_CFG between drain cycles.
        For deterministic single-channel streaming, pass one channel.
        """
        if not channels:
            raise ValidationError("channels must not be empty")
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValidationError(f"count must be a non-negative integer, got {count!r}")
        for ch in channels:
            if not isinstance(ch, int) or isinstance(ch, bool) or ch < 0 or ch > 7:
                raise ValidationError(f"ADC channel must be 0..7, got {ch!r}")
        results: List[Dict[str, Any]] = []
        self.adc_set_interval(interval_cycles)
        self.set_control(adc_auto=False, fifo_clr=True)
        # Clear sticky ADC_VALID by reading STATUS (also clears error latches).
        self.read_status()
        # Drain any stale FIFO entries.
        for _ in range(16):
            if self.read_status().fifo_count == 0:
                break
            self.adc_pop()

        deadline = time.monotonic() + timeout_s
        ch_index = 0
        # Prime first channel.
        self.adc_config(channels[ch_index], diff=diff)
        self.set_control(adc_auto=True)
        try:
            while len(results) < count:
                status = self.read_status()
                n = status.fifo_count
                if n == 0:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"timed out waiting for ADC FIFO samples ({len(results)}/{count} collected)"
                        )
                    time.sleep(poll_s)
                    continue
                for _ in range(n):
                    if len(results) >= count:
                        break
                    entry = self.adc_pop()
                    if entry["underflow"]:
                        continue
                    results.append({
                        "channel": channels[ch_index % len(channels)],
                        "sample": entry["sample"],
                        "raw": entry["raw"],
                    })
                    ch_index += 1
                    # For multi-channel round-robin, switch channel after popping a sample.
                    if len(channels) > 1 and len(results) < count:
                        self.adc_config(channels[ch_index % len(channels)], diff=diff)
                deadline = time.monotonic() + timeout_s
        finally:
            # Stop auto conversions; leave FIFO contents as-is.
            try:
                self.set_control(adc_auto=False)
            except Exception:
                pass
        return results

    def led_set(self, current_code: int, rgb_bits: int, manual: bool = False) -> None:
        if not isinstance(current_code, int) or isinstance(current_code, bool) or current_code < 0 or current_code > 0xF:
            raise ValidationError(f"current_code must be 0..15, got {current_code!r}")
        if not isinstance(rgb_bits, int) or isinstance(rgb_bits, bool) or rgb_bits < 0 or rgb_bits > 0x7:
            raise ValidationError(f"rgb_bits must be 0..7, got {rgb_bits!r}")
        value = ((current_code & 0xF) << LED_CTRL_CURRENT_SHIFT) | (rgb_bits & LED_CTRL_RGB_PWM_MASK)
        self.write_reg(REG_LED_CTRL, value)
        self.set_control(rgb_override=manual)

    def dump_registers(self) -> Dict[str, int]:
        """Read all registers 0x00..0x10 in a single burst."""
        values = self.burst_read(REG_MIN, REG_MAX - REG_MIN + 1)
        return {REGISTER_NAMES[REG_MIN + i]: value for i, value in enumerate(values)}

    def format_register_dump(self) -> str:
        dump = self.dump_registers()
        lines = []
        for addr in range(REG_MIN, REG_MAX + 1):
            name = REGISTER_NAMES[addr]
            value = dump[name]
            lines.append(f"0x{addr:02X} {name:<12} 0x{value:04X} ({value})")
        return "\n".join(lines)
