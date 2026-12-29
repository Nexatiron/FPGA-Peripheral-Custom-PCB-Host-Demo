"""Unit tests for the simulated sensor hub host API."""

from __future__ import annotations

import unittest

from sensor_hub import (
    ADC_FIFO_UNDERFLOW,
    ADC_LAST_VALID,
    CTRL_ADC_AUTO,
    CTRL_ADC_START,
    CTRL_FIFO_CLR,
    CTRL_HEARTBEAT_EN,
    CTRL_PWM_EN,
    CTRL_RGB_OVERRIDE,
    DEFAULT_ADC_DIV,
    DEFAULT_ADC_INTERVAL,
    DEFAULT_CONTROL,
    DEFAULT_PWM_PERIOD,
    ID_VALUE,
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
    REG_PWM_DC0,
    REG_PWM_DC3,
    REG_PWM_PERIOD,
    REG_STATUS,
    STATUS_FRAME_ERR,
    STATUS_TOP_EXPECTED,
    STATUS_WP_ERR,
    ValidationError,
    decode_status,
)
from sensor_hub_sim import SimSensorHub


class SimSensorHubTests(unittest.TestCase):
    def setUp(self) -> None:
        self.hub = SimSensorHub()

    def test_id_and_defaults(self) -> None:
        self.assertEqual(self.hub.read_id(), ID_VALUE)
        self.assertEqual(self.hub.read_reg(REG_CONTROL), DEFAULT_CONTROL)
        self.assertEqual(self.hub.read_reg(REG_ADC_DIV), DEFAULT_ADC_DIV)
        self.assertEqual(self.hub.read_reg(REG_PWM_PERIOD), DEFAULT_PWM_PERIOD)
        self.assertEqual(self.hub.read_reg(REG_ADC_INTERVAL), DEFAULT_ADC_INTERVAL)
        st = self.hub.read_status()
        self.assertEqual(st.top, 1)
        self.assertEqual(st.raw & 0xE000, STATUS_TOP_EXPECTED)
        self.assertTrue(st.heartbeat)
        self.assertEqual(st.fifo_count, 0)
        self.assertFalse(st.wp_err)
        self.assertFalse(st.frame_err)

    def test_rw_register_round_trip(self) -> None:
        self.hub.write_reg(REG_GPIO_DIR, 0x00F0)
        self.hub.write_reg(REG_GPIO_OUT, 0x00A5)
        self.assertEqual(self.hub.read_reg(REG_GPIO_DIR), 0x00F0)
        self.assertEqual(self.hub.read_reg(REG_GPIO_OUT), 0x00A5)
        self.hub.write_reg(REG_PWM_PERIOD, 1234)
        self.assertEqual(self.hub.read_reg(REG_PWM_PERIOD), 1234)

    def test_read_only_write_protection_and_status_clears_errors(self) -> None:
        self.hub.write_reg(REG_ID, 0xDEAD)
        self.assertEqual(self.hub.read_id(), ID_VALUE)
        st = self.hub.read_status()
        self.assertTrue(st.wp_err)
        # Reading STATUS clears WP_ERR/FRAME_ERR latches.
        st2 = self.hub.read_status()
        self.assertFalse(st2.wp_err)
        self.assertFalse(st2.frame_err)

        # Invalid address during raw transfer sets FRAME_ERR.
        raw = self.hub.sim.transfer(bytes([0x80 | 0x7F, 0x00, 0x00]))
        self.assertEqual(raw, b"\x00\x00\x00")
        st3 = self.hub.read_status()
        self.assertTrue(st3.frame_err)
        self.assertFalse(self.hub.read_status().frame_err)

    def test_burst_read_write(self) -> None:
        self.hub.burst_write(REG_PWM_PERIOD, [2000, 10, 20, 30, 40])
        values = self.hub.burst_read(REG_PWM_PERIOD, 5)
        self.assertEqual(values, [2000, 10, 20, 30, 40])
        self.assertEqual(self.hub.read_reg(REG_PWM_DC0), 10)
        self.assertEqual(self.hub.read_reg(REG_PWM_DC3), 40)

    def test_gpio_helpers(self) -> None:
        self.hub.gpio_set_dir(0x0F)
        self.hub.gpio_write(0xA5)
        # Low nibble outputs driven by GPIO_OUT, high nibble reads input (default 0).
        self.assertEqual(self.hub.gpio_read(), 0x05)
        self.hub.sim.state.gpio_in = 0xF0
        self.assertEqual(self.hub.gpio_read(), 0xF5)

    def test_pwm_setup(self) -> None:
        self.hub.pwm_setup(period=2400, duty_channels=[100, 200, 300, 400], enable=True)
        self.assertEqual(self.hub.burst_read(REG_PWM_PERIOD, 5), [2400, 100, 200, 300, 400])
        ctrl = self.hub.read_control()
        self.assertTrue(ctrl & CTRL_PWM_EN)

    def test_adc_one_shot_and_last(self) -> None:
        self.hub.adc_config(channel=3, diff=False)
        self.hub.set_control(adc_auto=False)
        self.hub.adc_trigger()
        # CONTROL pulse bits are self-clearing.
        self.assertEqual(self.hub.read_control() & CTRL_ADC_START, 0)
        last = self.hub.adc_last()
        self.assertTrue(last["valid"])
        self.assertEqual(last["sample"], 0x400 + 3 * 0x111)
        sample = self.hub.adc_read_channel(5, diff=True)
        self.assertEqual(sample, 0x800 + 5 * 0x111)

    def test_adc_fifo_auto_and_underflow(self) -> None:
        self.hub.adc_config(2, diff=False)
        self.hub.set_control(fifo_clr=True, adc_auto=True)
        # Poll status to let deterministic sim produce samples.
        count = 0
        for _ in range(20):
            count = self.hub.read_status().fifo_count
            if count >= 3:
                break
        self.assertGreaterEqual(count, 3)
        first = self.hub.adc_pop()
        self.assertFalse(first["underflow"])
        self.assertEqual(first["sample"], 0x400 + 2 * 0x111)
        # Drain remaining FIFO.
        for _ in range(32):
            if self.hub.read_status().fifo_count == 0:
                break
            self.hub.adc_pop()
        # Now empty: underflow.
        empty = self.hub.adc_pop()
        self.assertTrue(empty["underflow"])
        self.assertEqual(empty["raw"] & ADC_FIFO_UNDERFLOW, ADC_FIFO_UNDERFLOW)

    def test_heartbeat_enable_freezes_status_bit(self) -> None:
        self.assertTrue(self.hub.read_status().heartbeat)
        self.hub.set_control(heartbeat_en=False)
        self.assertFalse(self.hub.read_status().heartbeat)
        self.hub.set_control(heartbeat_en=True)
        self.assertTrue(self.hub.read_status().heartbeat)

    def test_fifo_clr_clears_adc_valid(self) -> None:
        self.hub.adc_config(channel=1)
        self.hub.adc_trigger()
        self.assertTrue(self.hub.adc_last()["valid"])
        self.hub.set_control(fifo_clr=True)
        self.assertFalse(self.hub.adc_last()["valid"])
        self.assertFalse(self.hub.read_status().adc_valid)

    def test_led_control(self) -> None:
        self.hub.led_set(current_code=0xA, rgb_bits=0b011, manual=True)
        led = self.hub.read_reg(REG_LED_CTRL)
        self.assertEqual((led >> 4) & 0xF, 0xA)
        self.assertEqual(led & 0x7, 0b011)
        self.assertTrue(self.hub.read_control() & CTRL_RGB_OVERRIDE)
        self.hub.led_set(current_code=0x1, rgb_bits=0b100, manual=False)
        self.assertFalse(self.hub.read_control() & CTRL_RGB_OVERRIDE)

    def test_status_decoding(self) -> None:
        raw = (
            STATUS_TOP_EXPECTED
            | (7 << 7)
            | STATUS_WP_ERR
            | STATUS_FRAME_ERR
            | ADC_LAST_VALID >> 8  # not a status bit; ensure no confusion
        )
        # Construct a real status-like value.
        raw = STATUS_TOP_EXPECTED | (9 << 7) | 0b1111111
        st = decode_status(raw)
        self.assertEqual(st.top, 1)
        self.assertEqual(st.fifo_count, 9)
        self.assertTrue(st.wp_err)
        self.assertTrue(st.frame_err)
        self.assertTrue(st.adc_valid)
        self.assertTrue(st.adc_busy)
        self.assertTrue(st.ext_trig)
        self.assertTrue(st.user_btn)
        self.assertTrue(st.heartbeat)

    def test_invalid_address_and_value_errors(self) -> None:
        with self.assertRaises(ValidationError):
            self.hub.read_reg(-1)
        with self.assertRaises(ValidationError):
            self.hub.read_reg(0x11)
        with self.assertRaises(ValidationError):
            self.hub.write_reg(REG_GPIO_OUT, 0x1_0000)
        with self.assertRaises(ValidationError):
            self.hub.burst_read(REG_ADC_LAST, 3)
        with self.assertRaises(ValidationError):
            self.hub.adc_config(channel=8)
        with self.assertRaises(ValidationError):
            self.hub.pwm_setup(100, [1, 2, 3])

    def test_dump_registers(self) -> None:
        dump = self.hub.dump_registers()
        self.assertIn("ID", dump)
        self.assertIn("ADC_FIFO", dump)
        self.assertEqual(dump["ID"], ID_VALUE)
        self.assertEqual(len(dump), 17)


if __name__ == "__main__":
    unittest.main()
