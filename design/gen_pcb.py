#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# gen_pcb.py - Generate a routed KiCad 10 PCB from design_spec.py.
#
# The installed pcbnew SWIG bindings segfault on footprint load in this
# environment, so the board is written directly as KiCad S-expressions.
# A 2-layer grid maze router (A*) connects every pad according to the
# single-source netlist, followed by a B.Cu ground pour.
# -----------------------------------------------------------------------------
"""Generate and route sensor_hub.kicad_pcb from the single-source spec."""

from __future__ import annotations

import heapq
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import design_spec as spec
from kicad_lib import dump, load_file, new_uuid, q

ROOT_UUID = "5d3b4a1e-8f2c-4b7a-9e11-2c6d9a4f1b80"
FOOTPRINT_DIR = "/usr/share/kicad/footprints"

# Routing grid: 0.25 mm pitch, offset so 0.5 mm-pitch QFN pad centres land
# exactly on grid points (QFN pads sit at x/y = n*0.5 + 0.0625 mm).
PITCH = 0.25
X0 = 0.0625
Y0 = 0.0
NX = int(math.ceil((spec.BOARD_WIDTH - X0) / PITCH))      # 360
NY = int(math.ceil((spec.BOARD_HEIGHT - Y0) / PITCH))     # 260
NCELL = NX * NY
DIAG = math.hypot(PITCH, PITCH)
HALF_DIAG = DIAG / 2.0

TRACE_W = 0.25
VIA_D = 0.60
VIA_DRILL = 0.30
CLEAR = spec.MIN_CLEARANCE                                # 0.15
VIA_COST = 18.0

# Inflation radii (distance from copper edge to grid-cell centre).
# Keep the small 0.05 mm guard band rather than HALF_DIAG so 0.5 mm-pitch
# QFN pads retain a clear escape corridor along their centre lines.
GUARD = 0.02
R_PAD = CLEAR + TRACE_W / 2 + GUARD
R_TRK = CLEAR + TRACE_W + GUARD
R_VPAD = CLEAR + VIA_D / 2 + GUARD
R_VTRK = CLEAR + VIA_D / 2 + TRACE_W / 2 + GUARD
R_VVIA = VIA_D + CLEAR + GUARD

LAYERS = ["F.Cu", "B.Cu"]


def _get(node, key):
    return next((x for x in node if isinstance(x, list) and x and x[0] == key), None)


def _num(node, key, idx=1, default=0.0):
    v = _get(node, key)
    return float(v[idx]) if v and len(v) > idx else default


def rot_pt(x: float, y: float, deg: float) -> tuple[float, float]:
    """KiCad PCB rotation (Y-down sheet, positive angle is visually CCW)."""
    r = math.radians(deg)
    cs, sn = math.cos(r), math.sin(r)
    return x * cs + y * sn, -x * sn + y * cs


class Pad:
    __slots__ = ("ref", "num", "net", "layers", "x", "y", "w", "h",
                 "angle", "shape", "cx", "cy", "grid", "through")

    def __init__(self, ref, num, net, layers, x, y, w, h, angle, shape):
        self.ref = ref
        self.num = num
        self.net = net
        self.layers = layers
        self.x, self.y = x, y
        self.w, self.h = w, h
        self.angle = angle
        self.shape = shape
        self.through = ("*.Cu" in layers or
                        ("F.Cu" in layers and "B.Cu" in layers))
        layer_mask = 0b11 if self.through else (
            0b01 if "F.Cu" in layers else (0b10 if "B.Cu" in layers else 0))
        self.cx = self.cy = 0.0
        self.grid = []

    def dist(self, px: float, py: float) -> float:
        """Distance from point (px,py) to the pad copper outline."""
        if self.shape in ("circle", "oval"):
            r = max(self.w, self.h) / 2.0
            return max(0.0, math.hypot(px - self.x, py - self.y) - r)
        ux, uy = rot_pt(px - self.x, py - self.y, -self.angle)
        dx = max(0.0, abs(ux) - self.w / 2.0)
        dy = max(0.0, abs(uy) - self.h / 2.0)
        return math.hypot(dx, dy)

    def seg_dist(self, x1, y1, x2, y2) -> float:
        """Minimum distance from a line segment to this pad."""
        vx, vy = x2 - x1, y2 - y1
        l2 = vx * vx + vy * vy
        if l2 < 1e-12:
            return self.dist(x1, y1)
        # Sample at <= 0.15 mm intervals (exact for convex pad shapes with margin)
        n = max(1, int(math.ceil(math.sqrt(l2) / 0.12)))
        best = 1e9
        for i in range(n + 1):
            t = i / n
            d = self.dist(x1 + t * vx, y1 + t * vy)
            if d < best:
                best = d
        return best


def pad_net(c: dict, num: str) -> str | None:
    if num in c["pins"]:
        return c["pins"][num]
    if num == "49" and c["ref"] == "U2":
        return "GND"       # exposed pad tied to ground on PCB only
    return None


def load_pads() -> tuple[list[dict], list[Pad]]:
    footprints = []
    pads = []
    for c in spec.COMPONENTS:
        lib, name = c["footprint"].split(":")
        doc = load_file(f"{FOOTPRINT_DIR}/{lib}.pretty/{name}.kicad_mod")
        fx, fy, frot = c["pcb"]
        footprints.append(dict(comp=c, lib=lib, name=name, doc=doc))
        for item in doc[1:]:
            if not (isinstance(item, list) and item and item[0] == "pad"):
                continue
            num = str(item[1])
            lay_node = _get(item[1:], "layers")
            layers = [str(v) for v in lay_node[1:]] if lay_node else []
            if not ({"F.Cu", "B.Cu", "*.Cu"} & set(layers)):
                continue                    # paste-only aperture pad
            at = _get(item[1:], "at")
            sz = _get(item[1:], "size")
            lx, ly = float(at[1]), float(at[2])
            lang = float(at[3]) if len(at) > 3 else 0.0
            w, h = float(sz[1]), float(sz[2])
            dx, dy = rot_pt(lx, ly, frot)
            p = Pad(c["ref"], num, pad_net(c, num), layers,
                    fx + dx, fy + dy, w, h, (frot + lang) % 360, str(item[3]))
            pads.append(p)
    return footprints, pads


class Router:
    def __init__(self, pads: list[Pad]):
        self.pads = pads
        self.net_names = list(spec.NETS)
        self.net_id = {n: i + 1 for i, n in enumerate(self.net_names)}
        self.pad_owner = np.zeros((2, NY, NX), dtype=np.int16)
        self.trk_owner = np.zeros((2, NY, NX), dtype=np.int16)
        self.via_pad_owner = np.zeros((2, NY, NX), dtype=np.int16)
        self.via_trk_owner = np.zeros((2, NY, NX), dtype=np.int16)
        self.via_via_owner = np.zeros((NY, NX), dtype=np.int16)
        self.segments = []      # (x1,y1,x2,y2,layer,net_id)
        self.vias = []          # (x,y,net_id)
        self._build_pad_obstacles()

    @staticmethod
    def _gx(x):
        return (x - X0) / PITCH

    @staticmethod
    def _gy(y):
        return (y - Y0) / PITCH

    @staticmethod
    def _xy(gx, gy):
        return X0 + gx * PITCH, Y0 + gy * PITCH

    def _mark_rect(self, arr, x1, y1, x2, y2, owner):
        gx1 = max(0, int(math.floor(self._gx(x1))))
        gx2 = min(NX - 1, int(math.ceil(self._gx(x2))))
        gy1 = max(0, int(math.floor(self._gy(y1))))
        gy2 = min(NY - 1, int(math.ceil(self._gy(y2))))
        if gx1 > gx2 or gy1 > gy2:
            return
        sub = arr[gy1:gy2 + 1, gx1:gx2 + 1]
        if owner < 0:
            sub[:, :] = -1
        else:
            conflict = (sub != 0) & (sub != owner)
            sub[sub == 0] = owner
            sub[conflict] = -1

    def _mark_pad(self, arr, p: Pad, radius: float, owner: int):
        ex = max(p.w, p.h) / 2 + radius
        gx1 = max(0, int(math.floor(self._gx(p.x - ex))))
        gx2 = min(NX - 1, int(math.ceil(self._gx(p.x + ex))))
        gy1 = max(0, int(math.floor(self._gy(p.y - ex))))
        gy2 = min(NY - 1, int(math.ceil(self._gy(p.y + ex))))
        for gy in range(gy1, gy2 + 1):
            y = Y0 + gy * PITCH
            for gx in range(gx1, gx2 + 1):
                x = X0 + gx * PITCH
                if p.dist(x, y) <= radius:
                    cur = arr[gy, gx]
                    if cur == 0:
                        arr[gy, gx] = owner
                    elif cur != owner:
                        arr[gy, gx] = -1

    def _build_pad_obstacles(self):
        for p in self.pads:
            nid = self.net_id.get(p.net, -1) if p.net else -1
            ls = [0] if "F.Cu" in p.layers else []
            if p.through:
                ls = [0, 1]
            elif "B.Cu" in p.layers:
                ls = [1]
            for l in ls:
                self._mark_pad(self.pad_owner[l], p, R_PAD, nid)
                self._mark_pad(self.via_pad_owner[l], p, R_VPAD, nid)
        # keep copper inside board edge with clearance
        margin = CLEAR + TRACE_W / 2 + 0.3
        for arr in (self.pad_owner, self.trk_owner,
                    self.via_pad_owner, self.via_trk_owner):
            arr[:, :int(margin / PITCH), :] = -1
            arr[:, NY - int(margin / PITCH):, :] = -1
            arr[:, :, :int(margin / PITCH)] = -1
            arr[:, :, NX - int(margin / PITCH):] = -1
        self.via_via_owner[:int(margin / PITCH), :] = -1
        self.via_via_owner[NY - int(margin / PITCH):, :] = -1
        self.via_via_owner[:, :int(margin / PITCH)] = -1
        self.via_via_owner[:, NX - int(margin / PITCH):] = -1

    def _mark_segment(self, x1, y1, x2, y2, layer: int, nid: int):
        ex = max(R_TRK, R_VTRK) + 0.1
        gx1 = max(0, int(math.floor((min(x1, x2) - ex - X0) / PITCH)))
        gx2 = min(NX - 1, int(math.ceil((max(x1, x2) + ex - X0) / PITCH)))
        gy1 = max(0, int(math.floor((min(y1, y2) - ex - Y0) / PITCH)))
        gy2 = min(NY - 1, int(math.ceil((max(y1, y2) + ex - Y0) / PITCH)))
        vx, vy = x2 - x1, y2 - y1
        l2 = vx * vx + vy * vy
        for gy in range(gy1, gy2 + 1):
            y = Y0 + gy * PITCH
            for gx in range(gx1, gx2 + 1):
                x = X0 + gx * PITCH
                t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - x1) * vx + (y - y1) * vy) / l2))
                d = math.hypot(x - x1 - t * vx, y - y1 - t * vy)
                if d <= R_TRK:
                    cur = self.trk_owner[layer, gy, gx]
                    if cur == 0:
                        self.trk_owner[layer, gy, gx] = nid
                    elif cur != nid:
                        self.trk_owner[layer, gy, gx] = -1
                if d <= R_VTRK:
                    cur = self.via_trk_owner[layer, gy, gx]
                    if cur == 0:
                        self.via_trk_owner[layer, gy, gx] = nid
                    elif cur != nid:
                        self.via_trk_owner[layer, gy, gx] = -1

    def _mark_via(self, gx, gy, nid):
        r = int(math.ceil(R_VVIA / PITCH))
        for yy in range(max(0, gy - r), min(NY, gy + r + 1)):
            for xx in range(max(0, gx - r), min(NX, gx + r + 1)):
                d = math.hypot((xx - gx) * PITCH, (yy - gy) * PITCH)
                if d <= R_VVIA:
                    cur = self.via_via_owner[yy, xx]
                    if cur == 0:
                        self.via_via_owner[yy, xx] = nid
                    elif cur != nid:
                        self.via_via_owner[yy, xx] = -1

    def _anchor(self, p: Pad, nid: int, layer: int) -> tuple[int, int] | None:
        gx = int(round(self._gx(p.x)))
        gy = int(round(self._gy(p.y)))
        if 0 <= gx < NX and 0 <= gy < NY:
            if self.pad_owner[layer, gy, gx] in (0, nid) and self.trk_owner[layer, gy, gx] in (0, nid):
                return gx, gy
        # search nearby cells that can be reached without violating clearance
        best = None
        for rad in (1, 2, 3, 4):
            for dy in range(-rad, rad + 1):
                for dx in range(-rad, rad + 1):
                    xx, yy = gx + dx, gy + dy
                    if not (0 <= xx < NX and 0 <= yy < NY):
                        continue
                    if (self.pad_owner[layer, yy, xx] in (0, nid)
                            and self.trk_owner[layer, yy, xx] in (0, nid)):
                        sx, sy = self._xy(xx, yy)
                        if math.hypot(sx - p.x, sy - p.y) > 1.2:
                            continue
                        # stub clearance against other-net pads
                        for other in self.pads:
                            if other is p or other.net == p.net:
                                continue
                            if other.seg_dist(p.x, p.y, sx, sy) < CLEAR + TRACE_W / 2 + 0.02:
                                break
                        else:
                            d = math.hypot(sx - p.x, sy - p.y)
                            if best is None or d < best[0]:
                                best = (d, xx, yy)
            if best:
                return best[1], best[2]
        return None

    def _free(self, layer, gx, gy, nid):
        return (self.pad_owner[layer, gy, gx] in (0, nid)
                and self.trk_owner[layer, gy, gx] in (0, nid))

    def _via_ok(self, gx, gy, nid):
        return (self.via_pad_owner[0, gy, gx] in (0, nid)
                and self.via_pad_owner[1, gy, gx] in (0, nid)
                and self.via_trk_owner[0, gy, gx] in (0, nid)
                and self.via_trk_owner[1, gy, gx] in (0, nid)
                and self.via_via_owner[gy, gx] in (0, nid))

    def astar(self, sources: set[int], targets: set[int], nid: int,
              layer_cost=(1.0, 1.0), via_cost=VIA_COST):
        """A* from the routed tree (sources) to a terminal anchor (targets)."""
        tg = [(n // NCELL, (n % NCELL) // NX, (n % NCELL) % NX) for n in targets]
        tx, ty = tg[0][2], tg[0][1]

        def h(gx, gy):
            dx, dy = abs(gx - tx), abs(gy - ty)
            return max(dx, dy) + (DIAG / PITCH - 1.0) * min(dx, dy)

        heap = []
        gscore = {}
        parent = {}
        for s in sources:
            gscore[s] = 0.0
            heapq.heappush(heap, (h(s % NX, (s % NCELL) // NX), 0.0, s))
        goal = None
        expansions = 0
        dirs = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                (1, 1, DIAG / PITCH), (1, -1, DIAG / PITCH),
                (-1, 1, DIAG / PITCH), (-1, -1, DIAG / PITCH))
        while heap:
            _f, g, cur = heapq.heappop(heap)
            if g > gscore.get(cur, 1e18) + 1e-9:
                continue
            if cur in targets:
                goal = cur
                break
            expansions += 1
            if expansions > 450000:
                break
            l = cur // NCELL
            rem = cur % NCELL
            gy, gx = rem // NX, rem % NX
            for dx, dy, cost in dirs:
                nx, ny = gx + dx, gy + dy
                if not (0 <= nx < NX and 0 <= ny < NY):
                    continue
                if not self._free(l, nx, ny, nid):
                    continue
                if dx and dy and not (self._free(l, gx + dx, gy, nid)
                                      and self._free(l, gx, gy + dy, nid)):
                    continue
                nb = l * NCELL + ny * NX + nx
                ng = g + cost * layer_cost[l]
                if ng < gscore.get(nb, 1e18) - 1e-9:
                    gscore[nb] = ng
                    parent[nb] = cur
                    heapq.heappush(heap, (ng + h(nx, ny), ng, nb))
            ol = 1 - l
            if self._via_ok(gx, gy, nid):
                nb = ol * NCELL + gy * NX + gx
                ng = g + via_cost
                if ng < gscore.get(nb, 1e18) - 1e-9:
                    gscore[nb] = ng
                    parent[nb] = cur
                    heapq.heappush(heap, (ng + h(gx, gy), ng, nb))
        if goal is None:
            return None, expansions
        path = [goal]
        while path[-1] in parent:
            path.append(parent[path[-1]])
        path.reverse()
        return path, expansions

    def _add_path(self, path, nid, terminal: Pad):
        """Emit track segments, vias and the exact pad-to-grid stub."""
        # stub from pad centre to anchor on the layer where the path arrived
        last = path[-1]
        ax, ay = self._xy(last % NX, (last % NCELL) // NX)
        if math.hypot(ax - terminal.x, ay - terminal.y) > 0.005:
            self._emit_segment(terminal.x, terminal.y, ax, ay, last // NCELL, nid)

        # convert grid path into collinear runs + vias
        i = 0
        while i < len(path) - 1:
            l1 = path[i] // NCELL
            gx1, gy1 = path[i] % NX, (path[i] % NCELL) // NX
            l2 = path[i + 1] // NCELL
            gx2, gy2 = path[i + 1] % NX, (path[i + 1] % NCELL) // NX
            if l1 != l2:
                vx, vy = self._xy(gx1, gy1)
                # skip via if inside a through-hole pad of this net
                inside = any(p.net == terminal.net and p.through and p.dist(vx, vy) <= 0.02
                             for p in self.pads)
                if not inside:
                    self.vias.append((vx, vy, nid))
                    self._mark_via(gx1, gy1, nid)
                i += 1
                continue
            dx, dy = gx2 - gx1, gy2 - gy1
            j = i + 1
            while j + 1 < len(path):
                ln = path[j + 1] // NCELL
                if ln != l1:
                    break
                nx, ny = path[j + 1] % NX, (path[j + 1] % NCELL) // NX
                px, py = path[j] % NX, (path[j] % NCELL) // NX
                if nx - px != dx or ny - py != dy:
                    break
                j += 1
            sx, sy = self._xy(gx1, gy1)
            ex, ey = self._xy(path[j] % NX, (path[j] % NCELL) // NX)
            self._emit_segment(sx, sy, ex, ey, l1, nid)
            i = j

    def _emit_segment(self, x1, y1, x2, y2, layer, nid):
        if math.hypot(x2 - x1, y2 - y1) < 0.005:
            return
        self.segments.append((round(x1, 4), round(y1, 4),
                              round(x2, 4), round(y2, 4), layer, nid))
        self._mark_segment(x1, y1, x2, y2, layer, nid)

    def route_net(self, name: str) -> tuple[int, int]:
        nid = self.net_id[name]
        terms = [p for p in self.pads if p.net == name]
        if len(terms) < 2:
            return 0, 0
        # order terminals by nearest-neighbour from the first pad
        ordered = [terms[0]]
        remaining = terms[1:]
        while remaining:
            last = ordered[-1]
            nxt = min(remaining, key=lambda p: math.hypot(p.x - last.x, p.y - last.y))
            remaining.remove(nxt)
            ordered.append(nxt)
        # anchors per terminal and layer
        anchors = []
        for p in ordered:
            a = {}
            for l, lname in enumerate(LAYERS):
                if "F.Cu" in p.layers and l == 0 or p.through or ("B.Cu" in p.layers and l == 1):
                    cell = self._anchor(p, nid, l)
                    if cell:
                        a[l] = cell
            if not a:
                return -1, 0            # failed to place terminal anchor
            anchors.append(a)

        def node(l, cell):
            return l * NCELL + cell[1] * NX + cell[0]

        tree = set()
        for l, cell in anchors[0].items():
            tree.add(node(l, cell))
        failed = 0
        expansions = 0
        for idx in range(1, len(ordered)):
            targets = {node(l, cell) for l, cell in anchors[idx].items()}
            if targets & tree:
                continue
            lc, vc = ((2.0, 1.0), 4.0) if name == "GND" else ((1.0, 1.05), VIA_COST)
            path, ex = self.astar(tree, targets, nid, lc, vc)
            expansions += ex
            if path is None:
                failed += 1
                continue
            self._add_path(path, nid, ordered[idx])
            for n in path:
                tree.add(n)
            for l, cell in anchors[idx].items():
                tree.add(node(l, cell))
        return failed, expansions

    def route_all(self):
        # Ground first (B.Cu backbone), then increasing-MST-length nets
        def mst_len(net):
            pts = [(p.x, p.y) for p in self.pads if p.net == net]
            if len(pts) < 2:
                return 0.0
            used = {0}
            total = 0.0
            while len(used) < len(pts):
                d, j = min(((math.hypot(pts[i][0] - pts[k][0], pts[i][1] - pts[k][1]), k)
                            for i in used for k in range(len(pts)) if k not in used),
                           key=lambda t: t[0])
                total += d
                used.add(j)
            return total

        qfn_nets = {p.net for p in self.pads if p.ref in ("U2", "U6") and p.net}
        order = ["GND"] + sorted(
            (n for n in self.net_names if n != "GND"),
            key=lambda n: (0 if n in qfn_nets else 1, mst_len(n), n))
        t0 = time.time()
        total_fail = 0
        for i, net in enumerate(order, 1):
            failed, ex = self.route_net(net)
            total_fail += failed
            print(f"  [{i:2d}/{len(order)}] {net:16s} pads={sum(1 for p in self.pads if p.net == net):3d} "
                  f"failed={failed} exp={ex:7d}")
        print(f"routed {len(self.segments)} track segments, {len(self.vias)} vias "
              f"in {time.time() - t0:.1f}s; unrouted terminals={total_fail}")
        return total_fail


def _fp_board(doc, c, net_id):
    """Convert a .kicad_mod tree into a board footprint with nets assigned."""
    fp = list(doc)
    fp[1] = q(c["footprint"])
    # remove source layer entry; insert canonical board layer + position + uuid
    fp = [x for x in fp[1:] if not (isinstance(x, list) and x and x[0] == "layer"
                                    and len(x) > 1 and x[1] == "F.Cu")]
    fx, fy, frot = c["pcb"]
    at = ["at", fx, fy] if frot == 0 else ["at", fx, fy, frot]
    out = [fp[0], ["layer", "F.Cu"], ["uuid", q(new_uuid())], at]
    for x in fp[1:]:
        if isinstance(x, list) and x and x[0] == "property" and len(x) >= 3:
            x = list(x)
            if x[1] == "Reference":
                x[2] = q(c["ref"])
                # hide silkscreen reference to keep assembly text off pads
                x.insert(4, ["hide", "yes"])
            elif x[1] == "Value":
                x[2] = q(c["value"])
            out.append(x)
        elif isinstance(x, list) and x and x[0] == "pad":
            x = list(x)
            num = str(x[1])
            # pad angle = footprint angle + local pad angle
            pat = _get(x[1:], "at")
            if pat is not None and len(pat) > 3:
                pat[:] = ["at", pat[1], pat[2],
                          (frot + float(pat[3])) % 360]
            elif frot:
                pat_i = next(i for i, v in enumerate(x) if isinstance(v, list) and v and v[0] == "at")
                x[pat_i] = ["at", x[pat_i][1], x[pat_i][2], frot]
            net = pad_net(c, num)
            nid = net_id[net] if net else 0
            x.append(["net", nid, q(net or "")])
            out.append(x)
        else:
            out.append(x)
    out += [["path", q("/" + ROOT_UUID)],
            ["sheetname", q("/")],
            ["sheetfile", q(spec.BOARD_NAME + ".kicad_sch")]]
    return out


def build_board(router: Router, footprints: list[dict]) -> list:
    net_id = router.net_id
    doc = [
        "kicad_pcb",
        ["version", 20250513],
        ["generator", q("design_spec.py")],
        ["generator_version", q("10.0")],
        ["general", ["thickness", spec.BOARD_THICKNESS], ["legacy_teardrops", "no"]],
        ["paper", q("A4")],
        ["title_block",
         ["title", q(spec.PROJECT_TITLE)],
         ["date", q("2026-12-27")],
         ["rev", q(spec.SPEC_VERSION)],
         ["company", q("FPGA Peripheral + Custom PCB + Host Demo")],
         ["comment", 1, q("Generated from design/design_spec.py; do not edit by hand")],
         ["comment", 2, q("2-layer 90x65mm, 0.15mm clearance, 0.25mm tracks")]],
        ["layers",
         ["0", q("F.Cu"), "signal"],
         ["2", q("B.Cu"), "signal"],
         ["9", q("F.Adhes"), "user"],
         ["11", q("B.Adhes"), "user"],
         ["13", q("F.Paste"), "user"],
         ["15", q("B.Paste"), "user"],
         ["5", q("F.SilkS"), "user"],
         ["7", q("B.SilkS"), "user"],
         ["1", q("F.Mask"), "user"],
         ["3", q("B.Mask"), "user"],
         ["17", q("Dwgs.User"), "user"],
         ["19", q("Cmts.User"), "user"],
         ["21", q("Eco1.User"), "user"],
         ["23", q("Eco2.User"), "user"],
         ["25", q("Edge.Cuts"), "user"],
         ["27", q("Margin"), "user"],
         ["31", q("F.CrtYd"), "user"],
         ["29", q("B.CrtYd"), "user"],
         ["35", q("F.Fab"), "user"],
         ["33", q("B.Fab"), "user"]],
        ["setup",
         ["stackup",
          ["layer", q("F.SilkS"), ["type", q("Top Silk Screen")]],
          ["layer", q("F.Paste"), ["type", q("Top Solder Paste")]],
          ["layer", q("F.Mask"), ["type", q("Top Solder Mask")], ["thickness", 0.01]],
          ["layer", q("F.Cu"), ["type", q("copper")], ["thickness", 0.035]],
          ["layer", q("dielectric 1"), ["type", q("core")], ["thickness", 1.51],
           ["material", q("FR4")], ["epsilon_r", 4.5], ["loss_tangent", 0.02]],
          ["layer", q("B.Cu"), ["type", q("copper")], ["thickness", 0.035]],
          ["layer", q("B.Mask"), ["type", q("Bottom Solder Mask")], ["thickness", 0.01]],
          ["layer", q("B.Paste"), ["type", q("Bottom Solder Paste")]],
          ["layer", q("B.SilkS"), ["type", q("Bottom Silk Screen")]],
          ["copper_finish", q("ENIG")]],
         ["pad_to_mask_clearance", 0],
         ["allow_soldermask_bridges_in_footprints", "no"]],
        ["net", 0, q("")],
    ]
    for name in router.net_names:
        doc.append(["net", router.net_id[name], q(name)])

    for f in footprints:
        doc.append(_fp_board(f["doc"], f["comp"], net_id))

    # board outline
    W, H = spec.BOARD_WIDTH, spec.BOARD_HEIGHT
    doc.append(["gr_rect", ["start", 0, 0], ["end", W, H],
                ["stroke", ["width", 0.05], ["type", "solid"]],
                ["fill", "no"], ["layer", q("Edge.Cuts")], ["uuid", q(new_uuid())]])
    # silkscreen board title
    doc.append(["gr_text", q("iCE40UP5K + FT232H SPI SENSOR HUB"),
                ["at", 45, 3.5, 0], ["layer", q("F.SilkS")],
                ["effects", ["font", ["size", 1.2, 1.2], ["thickness", 0.18]],
                 ["justify", "left", "bottom"]],
                ["uuid", q(new_uuid())]])

    for x1, y1, x2, y2, layer, nid in router.segments:
        doc.append(["segment", ["start", x1, y1], ["end", x2, y2],
                    ["width", TRACE_W], ["layer", q(LAYERS[layer])],
                    ["net", nid], ["uuid", q(new_uuid())]])
    for x, y, nid in router.vias:
        doc.append(["via", ["at", x, y], ["size", VIA_D], ["drill", VIA_DRILL],
                    ["layers", q("F.Cu"), q("B.Cu")],
                    ["net", nid], ["uuid", q(new_uuid())]])

    # B.Cu ground pour
    gnd = router.net_id["GND"]
    doc.append(["zone",
                ["net", gnd],
                ["net_name", q("GND")],
                ["layer", q("B.Cu")],
                ["uuid", q(new_uuid())],
                ["hatch", "edge", 0.5],
                ["connect_pads", ["clearance", CLEAR]],
                ["min_thickness", 0.20],
                ["filled_areas_thickness", "no"],
                ["island_removal_mode", 1],
                ["fill", "yes", ["thermal_gap", 0.30], ["thermal_bridge_width", 0.35]],
                ["polygon", ["pts",
                             ["xy", 0.5, 0.5], ["xy", W - 0.5, 0.5],
                             ["xy", W - 0.5, H - 0.5], ["xy", 0.5, H - 0.5]]]])
    doc.append(["embedded_fonts", "no"])
    return doc


def generate(out_path: str) -> None:
    footprints, pads = load_pads()
    router = Router(pads)
    print(f"spec: {len(footprints)} footprints, {len(pads)} copper pads, "
          f"{len(spec.NETS)} nets, grid {NX}x{NY} @ {PITCH}mm")
    failed = router.route_all()
    board = build_board(router, footprints)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(dump(board) + "\n")
    print(f"wrote {out_path} ({len(board)} top-level items, unrouted terminals={failed})")


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    generate(os.path.join(root, "pcb", f"{spec.BOARD_NAME}.kicad_pcb"))
