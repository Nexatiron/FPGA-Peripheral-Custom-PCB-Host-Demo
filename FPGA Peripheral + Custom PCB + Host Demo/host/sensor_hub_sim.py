"""Deterministic simulator for the sensor hub register interface.

This simulates the SPI register protocol and core peripheral behaviors without
hardware or background threads. State advances when register accesses occur.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from sensor_hub import (
    ADC_CFG_CHANNEL_MASK,
    ADC_CFG_DIFF_MODE,
    ADC_DIV_MASK,
    ADC_FIFO_UNDERFLOW,
    ADC_LAST_VALID,
    ADC_SAMPLE_MASK,
    CTRL_ADC_AUTO,
    CTRL_ADC_START,
    CTRL_FIFO_CLR,
    CTRL_HEARTBEAT_EN,
    CTRL_PWM_EN,
    CTRL_RGB_OVERRIDE,
    CTRL_WRITE_MASK,
    DEFAULT_ADC_DIV,
    DEFAULT_ADC_INTERVAL,
    DEFAULT_CONTROL,
    DEFAULT_PWM_PERIOD,
    ID_VALUE,
    LED_CTRL_CURRENT_MASK,
    LED_CTRL_CURRENT_SHIFT,
    LED_CTRL_RGB_PWM_MASK,
    REG_ADC_CFG,
    REG_ADC_DIV,
    REG_ADC_FIFO,
    REG_ADC_INTERVAL,
    REG_ADC_LAST,
    REG_CONTROL,
    REG_GPIO_DIR,
    REG_GPIO_IN,
    REG_GPIO_OUT,
    REG_ID,
    REG_LED_CTRL,
    REG_MAX,
    REG_MIN,
    REG_PWM_DC0,
    REG_PWM_DC1,
    REG_PWM_DC2,
    REG_PWM_DC3,
    REG_PWM_PERIOD,
    REG_STATUS,
    STATUS_ADC_BUSY,
    STATUS_ADC_VALID,
    STATUS_EXT_TRIG,
    STATUS_FRAME_ERR,
    STATUS_HEARTBEAT,
    STATUS_TOP_EXPECTED,
    STATUS_USER_BTN,
    STATUS_WP_ERR,
    SpiTransport,
    SensorHub,
    _encode_command,
    _reg_addr,
    _u16,
)


def _sample_for(channel: int, diff: bool) -> int:
    base = 0x800 if diff else 0x400
    return (base + (channel & 0x7) * 0x111) & ADC_SAMPLE_MASK


@dataclass
class SimState:
    regs: List[int] = field(default_factory=lambda: [0] * (REG_MAX + 1))
    fifo: List[int] = field(default_factory=list)
    fifo_underflow: bool = False
    wp_err: bool = False
    frame_err: bool = False
    adc_valid_sticky: bool = False
    adc_busy: bool = False
    adc_pending: bool = False
    heartbeat: bool = True
    user_btn: bool = False
    ext_trig: bool = False
    gpio_in: int = 0
    auto_phase: int = 0

    def reset(self) -> None:
        self.regs = [0] * (REG_MAX + 1)
        self.fifo = []
        self.fifo_underflow = False
        self.wp_err = False
        self.frame_err = False
        self.adc_valid_sticky = False
        self.adc_busy = False
        self.adc_pending = False
        self.heartbeat = True
        self.user_btn = False
        self.ext_trig = False
        self.gpio_in = 0
        self.auto_phase = 0

        self.regs[REG_ID] = ID_VALUE
        self.regs[REG_CONTROL] = DEFAULT_CONTROL
        self.regs[REG_ADC_CFG] = 0
        self.regs[REG_ADC_DIV] = DEFAULT_ADC_DIV
        self.regs[REG_GPIO_DIR] = 0
        self.regs[REG_GPIO_OUT] = 0
        self.regs[REG_GPIO_IN] = 0
        self.regs[REG_PWM_PERIOD] = DEFAULT_PWM_PERIOD
        self.regs[REG_PWM_DC0] = 0
        self.regs[REG_PWM_DC1] = 0
        self.regs[REG_PWM_DC2] = 0
        self.regs[REG_PWM_DC3] = 0
        self.regs[REG_LED_CTRL] = 0
        self.regs[REG_ADC_INTERVAL] = DEFAULT_ADC_INTERVAL
        self.regs[REG_ADC_LAST] = 0
        self.regs[REG_ADC_FIFO] = 0


class SimTransport(SpiTransport):
    """In-memory SPI transport that models the sensor hub register block."""

    def __init__(self) -> None:
        self.state = SimState()
        self.state.reset()
        self.transfers: List[bytes] = []

    def reset_fpga(self, low_s: float = 0.0, settle_s: float = 0.0) -> bool:
        _ = low_s, settle_s
        self.state.reset()
        return True

    # --- helpers ---

    def _current_channel(self) -> int:
        return self.state.regs[REG_ADC_CFG] & ADC_CFG_CHANNEL_MASK

    def _diff_mode(self) -> bool:
        return bool(self.state.regs[REG_ADC_CFG] & ADC_CFG_DIFF_MODE)

    def _complete_conversion(self) -> None:
        sample = _sample_for(self._current_channel(), self._diff_mode())
        self.state.regs[REG_ADC_LAST] = (ADC_LAST_VALID | sample) & 0xFFFF
        self.state.adc_valid_sticky = True
        self.state.adc_busy = False
        self.state.adc_pending = False
        if len(self.state.fifo) < 16:
            self.state.fifo.append(sample)
        else:
            # FIFO full: keep newest sample in ADC_LAST but do not overwrite FIFO.
            pass

    def _maybe_auto_generate(self) -> None:
        """Deterministically generate one auto-mode sample when state is observed.

        This avoids background threads while making auto+FIFO polling work in a
        single-threaded host loop.
        """
        ctrl = self.state.regs[REG_CONTROL]
        if not (ctrl & CTRL_ADC_AUTO):
            self.state.auto_phase = 0
            return
        # Generate a sample every other "observation" so tests can see FIFO fill
        # gradually and polling loops make progress.
        self.state.auto_phase += 1
        if self.state.auto_phase % 2 == 1:
            self._complete_conversion()

    def _status_value(self) -> int:
        count = len(self.state.fifo) & 0x1F
        value = STATUS_TOP_EXPECTED
        value |= (count << 7)
        if self.state.wp_err:
            value |= STATUS_WP_ERR
        if self.state.frame_err:
            value |= STATUS_FRAME_ERR
        if self.state.adc_valid_sticky:
            value |= STATUS_ADC_VALID
        if self.state.adc_busy:
            value |= STATUS_ADC_BUSY
        if self.state.ext_trig:
            value |= STATUS_EXT_TRIG
        if self.state.user_btn:
            value |= STATUS_USER_BTN
        if self.state.heartbeat:
            value |= STATUS_HEARTBEAT
        return value & 0xFFFF

    def _read_reg(self, addr: int) -> int:
        addr = _reg_addr(addr)
        if addr == REG_STATUS:
            # Status observation also gives auto mode a chance to produce data.
            self._maybe_auto_generate()
            value = self._status_value()
            # Reading STATUS clears WP_ERR and FRAME_ERR and ADC_VALID sticky.
            self.state.wp_err = False
            self.state.frame_err = False
            self.state.adc_valid_sticky = False
            self.state.regs[REG_ADC_LAST] &= ~ADC_LAST_VALID
            return value

        if addr == REG_ID:
            return ID_VALUE

        if addr == REG_GPIO_IN:
            # Reflect GPIO_OUT bits for pins configured as outputs; input pins read gpio_in.
            out = self.state.regs[REG_GPIO_OUT] & 0xFF
            direction = self.state.regs[REG_GPIO_DIR] & 0xFF
            value = (out & direction) | (self.state.gpio_in & (~direction & 0xFF))
            self.state.regs[REG_GPIO_IN] = value
            return value

        if addr == REG_ADC_LAST:
            # A pending one-shot conversion completes when observed.
            if self.state.adc_pending:
                self._complete_conversion()
            else:
                self._maybe_auto_generate()
            return self.state.regs[REG_ADC_LAST] & 0xFFFF

        if addr == REG_ADC_FIFO:
            if self.state.adc_pending:
                self._complete_conversion()
            # Do not auto-generate on empty FIFO pop: an empty FIFO reads as
            # underflow. Auto mode generation is driven by STATUS/ADC_LAST
            # observation so polling loops still make progress.
            if self.state.fifo:
                sample = self.state.fifo.pop(0) & ADC_SAMPLE_MASK
                underflow = bool(self.state.fifo_underflow)
                self.state.fifo_underflow = False
                value = sample | (ADC_FIFO_UNDERFLOW if underflow else 0)
                self.state.regs[REG_ADC_FIFO] = value
                return value
            self.state.fifo_underflow = True
            value = ADC_FIFO_UNDERFLOW
            self.state.regs[REG_ADC_FIFO] = value
            return value

        # CONTROL pulse bits are self-clearing; they read as 0.
        if addr == REG_CONTROL:
            return self.state.regs[REG_CONTROL] & (CTRL_WRITE_MASK & ~(0x1 | 0x10))

        return self.state.regs[addr] & 0xFFFF

    def _write_reg(self, addr: int, value: int) -> None:
        addr = _reg_addr(addr)
        value = _u16(value, f"register 0x{addr:02X}")

        ro_regs = {REG_ID, REG_STATUS, REG_GPIO_IN, REG_ADC_LAST, REG_ADC_FIFO}
        if addr in ro_regs:
            self.state.wp_err = True
            return

        if addr == REG_CONTROL:
            value &= CTRL_WRITE_MASK
            # FIFO_CLR is a pulse: clear FIFO now, do not store bit.
            if value & CTRL_FIFO_CLR:
                self.state.fifo.clear()
                self.state.fifo_underflow = False
                self.state.regs[REG_ADC_FIFO] = 0
                self.state.adc_valid_sticky = False
                self.state.regs[REG_ADC_LAST] &= ~ADC_LAST_VALID
            # ADC_START is a pulse: trigger one-shot conversion.
            if value & CTRL_ADC_START:
                self.state.adc_busy = True
                self.state.adc_pending = True
            stored = value & ~(CTRL_ADC_START | CTRL_FIFO_CLR)
            self.state.regs[REG_CONTROL] = stored
            # HEARTBEAT_EN low freezes STATUS[0] low. The sim has no 0.35 s
            # divider, so an enabled heartbeat reads as 1.
            self.state.heartbeat = bool(stored & CTRL_HEARTBEAT_EN)
            # A start pulse completes immediately in this deterministic model when
            # ADC_LAST/STATUS/FIFO is later observed, but also make it visible to
            # a quick status poll by leaving adc_busy/pending set until observed.
            return

        if addr == REG_ADC_CFG:
            self.state.regs[REG_ADC_CFG] = value & (ADC_CFG_CHANNEL_MASK | ADC_CFG_DIFF_MODE)
            return
        if addr == REG_ADC_DIV:
            self.state.regs[REG_ADC_DIV] = value & ADC_DIV_MASK
            return
        if addr == REG_GPIO_DIR:
            self.state.regs[REG_GPIO_DIR] = value & 0x00FF
            return
        if addr == REG_GPIO_OUT:
            self.state.regs[REG_GPIO_OUT] = value & 0x00FF
            return
        if addr == REG_LED_CTRL:
            self.state.regs[REG_LED_CTRL] = value & (LED_CTRL_CURRENT_MASK | LED_CTRL_RGB_PWM_MASK | 0x00FF)
            return
        if addr in {REG_PWM_PERIOD, REG_PWM_DC0, REG_PWM_DC1, REG_PWM_DC2, REG_PWM_DC3, REG_ADC_INTERVAL}:
            self.state.regs[addr] = value & 0xFFFF
            return

        # Default: store writable value.
        self.state.regs[addr] = value & 0xFFFF

    def transfer(self, data: bytes) -> bytes:
        """Simulate an SPI transfer with register framing semantics."""
        payload = bytes(data)
        self.transfers.append(payload)
        if len(payload) == 0:
            return b""
        rx = bytearray(len(payload))

        cmd = payload[0]
        is_read = bool(cmd & 0x80)
        addr = cmd & 0x7F
        if addr < REG_MIN or addr > REG_MAX:
            self.state.frame_err = True
            # Return zeros for the whole transfer; real hardware behavior is
            # unspecified, but error latch is observable.
            return bytes(rx)

        # Remaining bytes are 16-bit data words for consecutive addresses.
        # For a command+2N byte transfer, MISO byte 0 is dummy, bytes 1..2N are
        # data words.
        n_words = (len(payload) - 1) // 2
        for i in range(n_words):
            reg = addr + i
            hi_idx = 1 + i * 2
            lo_idx = hi_idx + 1
            if reg > REG_MAX:
                self.state.frame_err = True
                # leave response bytes as zero
                continue
            if is_read:
                word = self._read_reg(reg)
                rx[hi_idx] = (word >> 8) & 0xFF
                rx[lo_idx] = word & 0xFF
            else:
                word = ((payload[hi_idx] << 8) | payload[lo_idx]) & 0xFFFF
                self._write_reg(reg, word)
                # MOSI write: MISO data bytes are not meaningful; leave zeros.
        # If there's a trailing odd byte, ignore but flag frame error.
        if (len(payload) - 1) % 2 != 0:
            self.state.frame_err = True
        return bytes(rx)


class SimSensorHub(SensorHub):
    """Convenience SensorHub pre-wired to a SimTransport."""

    def __init__(self) -> None:
        super().__init__(SimTransport(), auto_reset_sleep_s=0.0)

    @property
    def sim(self) -> SimTransport:
        assert isinstance(self.transport, SimTransport)
        return self.transport
