#!/usr/bin/env python3
"""CLI demo for the FPGA sensor hub host API."""

from __future__ import annotations

import argparse
import sys
import time
from typing import List, Optional

from sensor_hub import (
    FtdiSpiTransport,
    REG_MAX,
    REG_MIN,
    SensorHub,
    SensorHubError,
    ValidationError,
)
from sensor_hub_sim import SimSensorHub


def _parse_int(text: str) -> int:
    try:
        return int(text, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer value: {text!r}") from exc


def _parse_duty_arg(text: str) -> tuple[int, int]:
    if ":" not in text:
        raise argparse.ArgumentTypeError("duty must be CH:VAL (e.g. 0:1200)")
    ch_s, val_s = text.split(":", 1)
    try:
        ch = int(ch_s, 0)
        val = int(val_s, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid duty spec: {text!r}") from exc
    if ch < 0 or ch > 3:
        raise argparse.ArgumentTypeError("duty channel must be 0..3")
    return ch, val


def make_hub(args: argparse.Namespace) -> SensorHub:
    if args.sim or not args.device:
        return SimSensorHub()
    transport = FtdiSpiTransport(url=args.device, frequency=args.freq)
    return SensorHub(transport)


def cmd_info(hub: SensorHub, args: argparse.Namespace) -> int:
    _ = args
    hub_id = hub.read_id()
    status = hub.read_status()
    print(f"ID: 0x{hub_id:04X}")
    print("STATUS:")
    for k, v in status.as_dict().items():
        if k == "raw":
            print(f"  {k}: 0x{v:04X}")
        elif k == "top":
            print(f"  {k}: {v} (expected 1)")
        else:
            print(f"  {k}: {v}")
    print("REGISTERS:")
    print(hub.format_register_dump())
    return 0


def cmd_read(hub: SensorHub, args: argparse.Namespace) -> int:
    value = hub.read_reg(args.addr)
    print(f"0x{args.addr:02X} = 0x{value:04X} ({value})")
    return 0


def cmd_write(hub: SensorHub, args: argparse.Namespace) -> int:
    hub.write_reg(args.addr, args.value)
    print(f"wrote 0x{args.addr:02X} = 0x{args.value:04X}")
    return 0


def cmd_burst(hub: SensorHub, args: argparse.Namespace) -> int:
    values = hub.burst_read(args.addr, args.count)
    for i, value in enumerate(values):
        addr = args.addr + i
        print(f"0x{addr:02X} = 0x{value:04X} ({value})")
    return 0


def cmd_gpio(hub: SensorHub, args: argparse.Namespace) -> int:
    if args.dir is not None:
        hub.gpio_set_dir(args.dir)
        print(f"GPIO_DIR = 0x{args.dir & 0xFF:02X}")
    if args.out is not None:
        hub.gpio_write(args.out)
        print(f"GPIO_OUT = 0x{args.out & 0xFF:02X}")
    value = hub.gpio_read()
    print(f"GPIO_IN  = 0x{value:02X}")
    return 0


def cmd_pwm(hub: SensorHub, args: argparse.Namespace) -> int:
    duties: List[int] = [0, 0, 0, 0]
    for ch, val in args.duty:
        duties[ch] = val
    hub.pwm_setup(args.period, duties, enable=not args.disable)
    print(f"PWM period={args.period} duties={duties} enabled={not args.disable}")
    return 0


def cmd_adc(hub: SensorHub, args: argparse.Namespace) -> int:
    if args.stream is not None:
        samples = hub.adc_stream([args.channel], count=args.stream, diff=args.diff, timeout_s=args.timeout)
        for i, item in enumerate(samples):
            print(f"{i:4d} ch={item['channel']} sample=0x{item['sample']:03X} ({item['sample']})")
        return 0

    sample = hub.adc_read_channel(args.channel, diff=args.diff, timeout_s=args.timeout)
    print(f"ADC ch={args.channel} diff={int(args.diff)} sample=0x{sample:03X} ({sample})")
    return 0


def cmd_led(hub: SensorHub, args: argparse.Namespace) -> int:
    hub.led_set(current_code=args.current, rgb_bits=args.rgb, manual=args.manual)
    print(f"LED current=0x{args.current:X} rgb=0b{args.rgb:03b} manual={args.manual}")
    return 0


def cmd_demo(hub: SensorHub, args: argparse.Namespace) -> int:
    _ = args
    print("=== Sensor Hub demo ===")
    print(f"ID: 0x{hub.read_id():04X}")
    st = hub.read_status()
    print(f"STATUS: raw=0x{st.raw:04X} heartbeat={st.heartbeat} fifo={st.fifo_count}")

    print("\n-- GPIO blink pattern --")
    hub.gpio_set_dir(0xFF)
    for pattern in [0x01, 0x03, 0x07, 0x0F, 0x00]:
        hub.gpio_write(pattern)
        readback = hub.gpio_read()
        print(f"  wrote 0x{pattern:02X} readback 0x{readback:02X}")
        time.sleep(0.01)

    print("\n-- PWM sweep --")
    hub.pwm_setup(period=2400, duty_channels=[0, 0, 0, 0], enable=True)
    for duty in [0, 600, 1200, 1800, 2400]:
        hub.pwm_setup(period=2400, duty_channels=[duty, 2400 - duty, duty // 2, 2400 // 2], enable=True)
        print(f"  period=2400 duties={[duty, 2400 - duty, duty // 2, 2400 // 2]}")
        time.sleep(0.01)
    hub.set_control(pwm_en=False)
    print("  PWM disabled")

    print("\n-- ADC multi-channel sampling --")
    for ch in range(4):
        sample = hub.adc_read_channel(ch, timeout_s=0.2)
        print(f"  ch{ch}: 0x{sample:03X} ({sample})")

    print("\n-- ADC stream (auto + FIFO) --")
    samples = hub.adc_stream([0], count=8, timeout_s=0.5)
    for i, item in enumerate(samples):
        print(f"  {i}: ch={item['channel']} sample=0x{item['sample']:03X}")

    print("\n-- LED control --")
    hub.led_set(current_code=0x5, rgb_bits=0b101, manual=True)
    print("  LED set to current=0x5 rgb=0b101 manual=True")
    hub.led_set(current_code=0x0, rgb_bits=0b000, manual=False)
    print("  LED manual override disabled")

    print("\nDemo complete.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Host demo for iCE40 sensor hub over FT232H SPI")
    parser.add_argument("--sim", action="store_true", help="use deterministic simulator (default when no --device)")
    parser.add_argument("--device", help="FTDI URL, e.g. ftdi://ftdi:232h/1")
    parser.add_argument("--freq", type=float, default=1_000_000, help="SPI frequency in Hz (default: 1000000)")

    sub = parser.add_subparsers(dest="command", required=True)

    p_info = sub.add_parser("info", help="show ID, decoded status, and register dump")
    p_info.set_defaults(func=cmd_info)

    p_read = sub.add_parser("read", help="read a register")
    p_read.add_argument("addr", type=_parse_int)
    p_read.set_defaults(func=cmd_read)

    p_write = sub.add_parser("write", help="write a register")
    p_write.add_argument("addr", type=_parse_int)
    p_write.add_argument("value", type=_parse_int)
    p_write.set_defaults(func=cmd_write)

    p_burst = sub.add_parser("burst", help="burst read N registers")
    p_burst.add_argument("addr", type=_parse_int)
    p_burst.add_argument("count", type=_parse_int)
    p_burst.set_defaults(func=cmd_burst)

    p_gpio = sub.add_parser("gpio", help="set/read GPIO")
    p_gpio.add_argument("dir", nargs="?", type=_parse_int, help="GPIO direction mask")
    p_gpio.add_argument("out", nargs="?", type=_parse_int, help="GPIO output value")
    p_gpio.set_defaults(func=cmd_gpio)

    p_pwm = sub.add_parser("pwm", help="configure PWM")
    p_pwm.add_argument("--period", type=_parse_int, default=2400)
    p_pwm.add_argument("--duty", action="append", type=_parse_duty_arg, default=[], metavar="CH:VAL")
    p_pwm.add_argument("--disable", action="store_true")
    p_pwm.set_defaults(func=cmd_pwm)

    p_adc = sub.add_parser("adc", help="read ADC sample(s)")
    p_adc.add_argument("--channel", type=int, default=0, choices=list(range(8)))
    p_adc.add_argument("--diff", action="store_true", help="differential mode")
    p_adc.add_argument("--stream", type=_parse_int, metavar="COUNT", help="stream COUNT samples via auto/FIFO")
    p_adc.add_argument("--timeout", type=float, default=1.0)
    p_adc.set_defaults(func=cmd_adc)

    p_led = sub.add_parser("led", help="set LED control")
    p_led.add_argument("--current", type=_parse_int, default=0)
    p_led.add_argument("--rgb", type=_parse_int, default=0)
    p_led.add_argument("--manual", action="store_true")
    p_led.set_defaults(func=cmd_led)

    p_demo = sub.add_parser("demo", help="run scripted demo")
    p_demo.set_defaults(func=cmd_demo)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.sim and not args.device:
        args.sim = True

    hub = None
    try:
        hub = make_hub(args)
        return args.func(hub, args)
    except (SensorHubError, TimeoutError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        if hub is not None:
            try:
                hub.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
