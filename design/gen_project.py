#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# gen_project.py - Emit sensor_hub.kicad_pro from design_spec.py.
# -----------------------------------------------------------------------------
"""Generate the KiCad project settings (net classes, design rules, ERC policy)."""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design_spec as spec

TEMPLATE = "/usr/share/kicad/demos/royalblue54L_feather/RoyalBlue54L-Feather.kicad_pro"


def build_project() -> dict:
    with open(TEMPLATE, encoding="utf-8") as f:
        proj = json.load(f)

    proj["meta"]["version"] = 1
    proj["board"]["design_settings"]["rules"].update({
        "min_track_width": spec.MIN_TRACK_WIDTH,
        "min_clearance": spec.MIN_CLEARANCE,
        "min_via_diameter": spec.MIN_VIA_DIAMETER,
        "min_through_hole_diameter": spec.MIN_VIA_DRILL,
        "min_via_annular_width": (spec.MIN_VIA_DIAMETER - spec.MIN_VIA_DRILL) / 2,
        "min_hole_clearance": 0.25,
        "min_hole_to_hole": 0.25,
        "min_copper_edge_clearance": 0.30,
        "min_silk_clearance": 0.0,
    })

    classes = []
    for priority, (name, cfg) in enumerate(spec.NET_CLASSES.items()):
        classes.append({
            "bus_width": 12,
            "clearance": cfg["clearance"],
            "diff_pair_gap": 0.25,
            "diff_pair_via_gap": 0.25,
            "diff_pair_width": 0.20,
            "line_style": 0,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.10,
            "name": name,
            "pcb_color": "rgba(0, 0, 0, 0.000)",
            "priority": 2147483647 if name == "Default" else priority,
            "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": cfg["track_width"],
            "via_diameter": cfg["via_diameter"],
            "via_drill": cfg["via_drill"],
            "wire_width": 6,
        })
    proj["net_settings"]["classes"] = classes
    proj["net_settings"]["netclass_assignments"] = {
        net: [spec.net_class(net)]
        for net in spec.NETS if spec.net_class(net) != "Default"
    }
    proj["net_settings"]["netclass_patterns"] = []

    # pin_to_pin: KiCad symbols mark iCE40 VCCPLL and FT232H VCCA as power_out
    # even though they are supply inputs in this design, and tie WP/HOLD/EEDATA
    # (bidirectional) to rails.  endpoint_off_grid: QFN 0.5 mm pin pitch and
    # global-label-on-pin schematic style.
    sev = proj["erc"]["rule_severities"]
    sev["pin_to_pin"] = "ignore"
    sev["endpoint_off_grid"] = "ignore"
    proj["erc"]["erc_exclusions"] = []
    proj["board"]["design_settings"]["drc_exclusions"] = []
    return proj


def generate(out_path: str) -> None:
    proj = build_project()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(proj, f, indent=2)
        f.write("\n")
    print(f"wrote {out_path}: {len(proj['net_settings']['classes'])} net classes")


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    generate(os.path.join(root, "pcb", f"{spec.BOARD_NAME}.kicad_pro"))
