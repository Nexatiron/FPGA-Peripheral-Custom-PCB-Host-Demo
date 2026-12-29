#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# gen_schematic.py - Generate KiCad 10 schematic from design_spec.py.
#
# Connectivity strategy: every connected symbol pin gets a short wire ending in
# a global label.  Global labels keep net names identical to design_spec.NETS
# (local labels would acquire a sheet "/"-prefix in the netlist).  Multi-unit
# symbols such as the 4-unit iCE40UP5K are instantiated once per unit with
# their pins wired from the corresponding unit origin.
# -----------------------------------------------------------------------------
"""Generate sensor_hub.kicad_sch from the single-source design specification."""

from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import design_spec as spec
from kicad_lib import (SymbolLibrary, dump, new_uuid, q,
                       pin_global_outward, pin_global_point)

ROOT_UUID = "5d3b4a1e-8f2c-4b7a-9e11-2c6d9a4f1b80"
GRID = 1.27
LIB = SymbolLibrary()


def snap(v: float) -> float:
    """Snap schematic origin to KiCad's 50 mil connection grid."""
    return round(v / GRID) * GRID


def _prop(name: str, value: str, x: float, y: float, hide: bool = False):
    effects = ["effects", ["font", ["size", 1.27, 1.27]]]
    effects.append(["hide", "yes"] if hide else ["justify", "left"])
    return ["property", q(name), q(value), ["at", x, y, 0], effects]


def _global_label(text: str, x: float, y: float, angle: float = 0):
    justify = "right" if angle == 180 else "left"
    return [
        "global_label", q(text),
        ["shape", "input"],
        ["at", x, y, angle],
        ["fields_autoplaced", "yes"],
        ["effects", ["font", ["size", 0.95, 0.95]], ["justify", justify]],
        ["uuid", q(new_uuid())],
        ["property", q("Intersheetrefs"), q("${INTERSHEET_REFS}"),
         ["at", x - 3.0 if justify == "right" else x + 3.0, y, 0],
         ["effects", ["font", ["size", 1.27, 1.27]],
          ["justify", justify], ["hide", "yes"]]],
    ]


def _wire(x1: float, y1: float, x2: float, y2: float):
    return ["wire",
            ["pts", ["xy", x1, y1], ["xy", x2, y2]],
            ["stroke", ["width", 0], ["type", "default"]],
            ["uuid", q(new_uuid())],
            ]


def _symbol_instance(ref: str, c: dict, unit: int, x: float, y: float, rot: float):
    datasheet = ("https://www.ftdichip.com/Support/Documents/DataSheets/ICs/DS_FT232H.pdf"
                 if ref == "U2" else "")
    return [
        "symbol",
        ["lib_id", q(c["lib_id"])],
        ["at", x, y, rot],
        ["unit", unit],
        ["exclude_from_sim", "no"],
        ["in_bom", "yes"],
        ["on_board", "yes"],
        ["dnp", "no"],
        ["uuid", q(new_uuid())],
        _prop("Reference", ref, x + 2.54, y - 2.54),
        _prop("Value", c["value"], x + 2.54, y + 2.54),
        _prop("Footprint", c["footprint"], x, y, hide=True),
        _prop("Datasheet", datasheet, x, y, hide=True),
        _prop("Description", c["desc"], x, y, hide=True),
        ["instances",
         ["project", q(spec.BOARD_NAME),
          ["path", q("/" + ROOT_UUID), ["reference", q(ref)], ["unit", unit]]]],
    ]


def _unit_pins(sym: list) -> dict[int, dict[str, dict]]:
    """Return {unit_number: {pin_number: pin_info}} for a library symbol."""
    units = {}
    for item in sym:
        if not (isinstance(item, list) and item and item[0] == "symbol"):
            continue
        m = re.search(r"_(\d+)_(\d+)$", str(item[1]))
        if not m:
            continue
        unit = int(m.group(1))
        pins = LIB.pins([item])
        if pins:
            units[unit] = pins
    if not units:
        units[1] = LIB.pins(sym)
    return units


def _unit_offsets(n: int):
    """Deterministic placement offsets for multi-unit symbols."""
    if n == 4:
        return [(-25, -15), (25, -15), (-25, 45), (25, 45)]
    if n == 3:
        return [(-30, 0), (0, 40), (30, 0)]
    if n == 2:
        return [(-20, 0), (20, 0)]
    return [(0, 0)]


def _pin_label(net: str, px: float, py: float, rot: float, angle: float,
               labels: list) -> None:
    """Attach a global label directly to a pin connection point."""
    dx, dy = pin_global_outward(rot, angle)
    if abs(dx) > 0.5:
        angle_out = 180 if dx < 0 else 0
    else:
        angle_out = 90 if dy < 0 else 270
    labels.append(_global_label(net, px, py, angle_out))


def generate(out_path: str) -> None:
    lib_symbols = []
    wires = []
    labels = []
    no_connects = []
    instances = []
    power_out_nets = set()

    # Place every component from design_spec (one instance per used symbol unit)
    for c in spec.COMPONENTS:
        lib, name = c["lib_id"].split(":")
        sym = LIB.get(lib, name)
        if not any(x[0] == "symbol" and x[1] == f"{lib}:{name}" for x in lib_symbols):
            lib_symbols.append(sym)
        units = _unit_pins(sym)
        for unit in units.values():
            for pnum, net in c["pins"].items():
                if net and pnum in unit and unit[pnum]["type"] == "power_out":
                    power_out_nets.add(net)

        ox, oy, rot = c["sch"]
        ox, oy = snap(ox), snap(oy)
        offsets = _unit_offsets(len(units))

        for unit_num, pin_map in sorted(units.items()):
            x, y = ox + offsets[unit_num - 1][0], oy + offsets[unit_num - 1][1]
            for pnum, net in c["pins"].items():
                if pnum not in pin_map:
                    continue
                p = pin_map[pnum]
                px, py = pin_global_point(x, y, rot, p["x"], p["y"])
                if net is None:
                    no_connects.append(["no_connect", ["at", px, py],
                                        ["uuid", q(new_uuid())]])
                    continue
                _pin_label(net, px, py, rot, p["angle"], labels)
            instances.append(_symbol_instance(c["ref"], c, unit_num, x, y, rot))

    # Add PWR_FLAG only for nets that have no power_out driver in the design.
    # Connecting a PWR_FLAG to an already-driven rail triggers ERC pin_to_pin.
    need_flag = sorted((spec.POWER_NETS | {"ADC_VREF"}) - power_out_nets)
    flag_sym = LIB.get("power", "PWR_FLAG")
    if not any(x[0] == "symbol" and x[1] == "power:PWR_FLAG" for x in lib_symbols):
        lib_symbols.append(flag_sym)
    for i, net in enumerate(need_flag):
        px, py = 385, 30 + i * 20
        pref = f"#PWR{i + 1:02d}"
        instances.append([
            "symbol",
            ["lib_id", q("power:PWR_FLAG")],
            ["at", px, py, 0],
            ["unit", 1],
            ["exclude_from_sim", "no"],
            ["in_bom", "no"],
            ["on_board", "no"],
            ["dnp", "no"],
            ["uuid", q(new_uuid())],
            _prop("Reference", pref, px, py - 2.54, hide=True),
            _prop("Value", "PWR_FLAG", px, py - 5.08),
            _prop("Footprint", "", px, py, hide=True),
            _prop("Datasheet", "", px, py, hide=True),
            ["instances",
             ["project", q(spec.BOARD_NAME),
              ["path", q("/" + ROOT_UUID), ["reference", q(pref)], ["unit", 1]]]],
        ])
        labels.append(_global_label(net, px, py, 0))

    doc = [
        "kicad_sch",
        ["version", 20250114],
        ["generator", q("design_spec.py")],
        ["generator_version", q("10.0")],
        ["uuid", q(ROOT_UUID)],
        ["paper", q("A3")],
        ["title_block",
         ["title", q(spec.PROJECT_TITLE)],
         ["date", q("2026-12-27")],
         ["rev", q(spec.SPEC_VERSION)],
         ["company", q("FPGA Peripheral + Custom PCB + Host Demo")],
         ["comment", 1, q("Generated from design/design_spec.py; do not edit by hand")],
         ["comment", 2, q("2-layer 90x65mm board, iCE40UP5K-SG48ITR + FT232H + MCP3208")],
         ],
        ["lib_symbols", *lib_symbols],
        *wires,
        *labels,
        *no_connects,
        *instances,
        ["sheet_instances", ["path", q("/"), ["page", q("1")]]],
        ["embedded_fonts", "no"],
    ]

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(dump(doc) + "\n")
    print(f"wrote {out_path}: {len(instances)} symbol instances, "
          f"{len(labels)} global labels, {len(spec.NETS)} nets, "
          f"PWR_FLAG on {', '.join(need_flag)}")


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    generate(os.path.join(root, "pcb", "sensor_hub.kicad_sch"))
