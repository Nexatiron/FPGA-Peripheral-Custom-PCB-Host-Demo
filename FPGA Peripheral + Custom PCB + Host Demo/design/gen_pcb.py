#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# gen_pcb.py - Generate a routed KiCad 10 PCB from design_spec.py.
#
# The installed pcbnew SWIG bindings segfault on footprint load in this
# environment, so the board is written directly as KiCad S-expressions.
# A 2-layer grid maze router with negotiated-congestion rip-up connects every
# pad according to the single-source netlist, followed by a B.Cu ground pour.
# -----------------------------------------------------------------------------
"""Generate and route sensor_hub.kicad_pcb from the single-source spec."""

from __future__ import annotations

import heapq
import math
import os
import sys
import time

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
# Keep a small guard band rather than HALF_DIAG so 0.5 mm-pitch QFN pads
# retain a clear escape corridor along their centre lines.
GUARD = 0.02
R_PAD = CLEAR + TRACE_W / 2 + GUARD
R_TRK = CLEAR + TRACE_W + GUARD
R_VPAD = CLEAR + VIA_D / 2 + GUARD
R_VTRK = CLEAR + VIA_D / 2 + TRACE_W / 2 + GUARD
R_VVIA = VIA_D + CLEAR + GUARD

LAYERS = ["F.Cu", "B.Cu"]

# Occupancy arrays are flat lists indexed by cell = layer*NCELL + gy*NX + gx
# (or gy*NX + gx for single-layer-via arrays).
COUNT_KEYS = ("trk", "vtrk_trk", "vtrk_via", "via")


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
    """2-layer grid maze router with negotiated-congestion rip-up.

    Each routing iteration removes the previous route of every net, then routes
    nets against soft conflict penalties from all other nets' copper.  Cells
    involved in clearance violations accumulate a history penalty for the next
    pass.  Iterating until conflicts and unrouted terminals reach zero yields a
    DRC-clean board without hard-blocking fine-pitch escape corridors.
    """

    def __init__(self, pads: list[Pad]):
        self.pads = pads
        self.net_names = list(spec.NETS)
        self.net_id = {n: i + 1 for i, n in enumerate(self.net_names)}
        self.id_net = {i + 1: n for i, n in enumerate(self.net_names)}
        # Static pad keep-outs (never modified during route rip-up)
        self.base_pad_owner = [[0] * NCELL for _ in range(2)]
        self.base_via_pad_owner = [[0] * NCELL for _ in range(2)]
        self.edge_ok = [True] * NCELL
        # Dynamic per-net keep-out counts (cells covered by N distinct nets)
        self.trk_keep = [[0] * NCELL for _ in range(2)]        # track center vs track edge
        self.vtrk_from_trk = [[0] * NCELL for _ in range(2)]   # via center vs track edge
        self.vtrk_from_via = [[0] * NCELL for _ in range(2)]   # track center vs via edge
        self.via_keep = [0] * NCELL                            # via center vs via edge
        # Negotiated congestion: conflict cells and history costs
        self.bad_trk = [[0.0] * NCELL for _ in range(2)]
        self.bad_via = [0.0] * NCELL
        self.h_trk = [[0.0] * NCELL for _ in range(2)]
        self.h_via = [0.0] * NCELL
        self.cost_trk = [[1.0] * NCELL for _ in range(2)]
        self.cost_via = [1.0] * NCELL
        self.routes: dict[int, tuple[list, list]] = {}
        self.own: dict[int, dict[str, list[list[int]]]] = {}
        self.segments: list = []      # flat (x1,y1,x2,y2,layer,nid)
        self.vias: list = []          # flat (x,y,nid)
        self._arrays = {
            "trk": self.trk_keep,
            "vtrk_trk": self.vtrk_from_trk,
            "vtrk_via": self.vtrk_from_via,
            "via": self.via_keep,
        }
        self._seg_cache: dict[tuple, list[int]] = {}
        self._via_cache: dict[tuple[int, int], tuple[list[int], list[int]]] = {}
        self._anchor_cache: dict[tuple, tuple[int, int] | None] = {}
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

    @staticmethod
    def _cell(gy, gx):
        return gy * NX + gx

    def _mark_pad(self, arr, p: Pad, radius: float, owner: int):
        ex = max(p.w, p.h) / 2 + radius
        gx1 = max(0, int(math.floor(self._gx(p.x - ex))))
        gx2 = min(NX - 1, int(math.ceil(self._gx(p.x + ex))))
        gy1 = max(0, int(math.floor(self._gy(p.y - ex))))
        gy2 = min(NY - 1, int(math.ceil(self._gy(p.y + ex))))
        for gy in range(gy1, gy2 + 1):
            y = Y0 + gy * PITCH
            row = gy * NX
            for gx in range(gx1, gx2 + 1):
                x = X0 + gx * PITCH
                if p.dist(x, y) <= radius:
                    pos = row + gx
                    cur = arr[pos]
                    if cur == 0:
                        arr[pos] = owner
                    elif cur != owner:
                        arr[pos] = -1

    def _build_pad_obstacles(self):
        for p in self.pads:
            nid = self.net_id.get(p.net, -1) if p.net else -1
            ls = [0] if "F.Cu" in p.layers else []
            if p.through:
                ls = [0, 1]
            elif "B.Cu" in p.layers:
                ls = [1]
            for l in ls:
                self._mark_pad(self.base_pad_owner[l], p, R_PAD, nid)
                self._mark_pad(self.base_via_pad_owner[l], p, R_VPAD, nid)
        # keep copper inside board edge with clearance
        margin = CLEAR + TRACE_W / 2 + 0.3
        m = int(margin / PITCH)
        for gy in range(NY):
            row = gy * NX
            for gx in range(NX):
                if gy < m or gy >= NY - m or gx < m or gx >= NX - m:
                    self.edge_ok[row + gx] = False
                    self.base_pad_owner[0][row + gx] = -1
                    self.base_pad_owner[1][row + gx] = -1
                    self.base_via_pad_owner[0][row + gx] = -1
                    self.base_via_pad_owner[1][row + gx] = -1

    # ------------------------------------------------------------------
    # Dynamic keep-out bookkeeping (subtract own net before routing it)
    # ------------------------------------------------------------------
    def _cells_segment(self, x1, y1, x2, y2, radius) -> list[int]:
        key = (x1, y1, x2, y2, radius)
        cached = self._seg_cache.get(key)
        if cached is not None:
            return cached
        ex = radius + 0.1
        gx1 = max(0, int(math.floor((min(x1, x2) - ex - X0) / PITCH)))
        gx2 = min(NX - 1, int(math.ceil((max(x1, x2) + ex - X0) / PITCH)))
        gy1 = max(0, int(math.floor((min(y1, y2) - ex - Y0) / PITCH)))
        gy2 = min(NY - 1, int(math.ceil((max(y1, y2) + ex - Y0) / PITCH)))
        vx, vy = x2 - x1, y2 - y1
        l2 = vx * vx + vy * vy
        out = []
        for gy in range(gy1, gy2 + 1):
            y = Y0 + gy * PITCH
            row = gy * NX
            for gx in range(gx1, gx2 + 1):
                x = X0 + gx * PITCH
                t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - x1) * vx + (y - y1) * vy) / l2))
                if math.hypot(x - x1 - t * vx, y - y1 - t * vy) <= radius:
                    out.append(row + gx)
        self._seg_cache[key] = out
        return out

    def _via_cells(self, gx, gy) -> tuple[list[int], list[int]]:
        key = (gx, gy)
        cached = self._via_cache.get(key)
        if cached is not None:
            return cached
        r = int(math.ceil(max(R_VVIA, R_VTRK) / PITCH))
        cv = []
        ct = []
        for yy in range(max(0, gy - r), min(NY, gy + r + 1)):
            row = yy * NX
            for xx in range(max(0, gx - r), min(NX, gx + r + 1)):
                d = math.hypot((xx - gx) * PITCH, (yy - gy) * PITCH)
                if d <= R_VVIA:
                    cv.append(row + xx)
                if d <= R_VTRK:
                    ct.append(row + xx)
        self._via_cache[key] = (cv, ct)
        return cv, ct

    def _mark(self, key, layer, cells, own):
        arr = self._arrays[key] if layer is None else self._arrays[key][layer]
        for c in cells:
            arr[c] += 1
        own[key].append(list(cells))

    def remove_net(self, nid):
        if nid not in self.own:
            return
        for key, chunks in self.own.pop(nid).items():
            arr = self._arrays[key]
            flat = isinstance(arr[0], int)
            for chunk in chunks:
                if flat:
                    for c in chunk:
                        arr[c] -= 1
                else:
                    for c in chunk:
                        arr[c // NCELL][c % NCELL] -= 1
        self.routes.pop(nid, None)

    def add_net(self, nid, segs, vias):
        self.remove_net(nid)
        own = {k: [] for k in COUNT_KEYS}
        self.own[nid] = own
        self.routes[nid] = (list(segs), list(vias))
        for x1, y1, x2, y2, l, _ in segs:
            self._mark("trk", l, self._cells_segment(x1, y1, x2, y2, R_TRK), own)
            self._mark("vtrk_trk", l, self._cells_segment(x1, y1, x2, y2, R_VTRK), own)
        for x, y, _ in vias:
            gx = int(round(self._gx(x)))
            gy = int(round(self._gy(y)))
            cv, ct = self._via_cells(gx, gy)
            self._mark("via", None, cv, own)
            for l in (0, 1):
                self._mark("vtrk_via", l, ct, own)

    def flatten(self):
        self.segments = []
        self.vias = []
        for nid, (segs, vias) in self.routes.items():
            for s in segs:
                self.segments.append((*s[:5], nid))
            for v in vias:
                self.vias.append((*v[:2], nid))

    # ------------------------------------------------------------------
    # A* path search with soft conflict penalties
    # ------------------------------------------------------------------
    def _track_penalty(self, pos, l):
        return self.cost_trk[l][pos]

    def _via_penalty(self, pos):
        return self.cost_via[pos]

    def _anchor(self, p: Pad, nid: int, layer: int) -> tuple[int, int] | None:
        key = (id(p), layer)
        if key in self._anchor_cache:
            return self._anchor_cache[key]
        gx = int(round(self._gx(p.x)))
        gy = int(round(self._gy(p.y)))
        owner = self.base_pad_owner[layer]
        if (0 <= gx < NX and 0 <= gy < NY and self.edge_ok[gy * NX + gx]
                and owner[gy * NX + gx] in (0, nid)):
            self._anchor_cache[key] = (gx, gy)
            return gx, gy
        # search nearby cells that can be reached without hitting another pad
        best = None
        for rad in (1, 2, 3, 4):
            for dy in range(-rad, rad + 1):
                for dx in range(-rad, rad + 1):
                    xx, yy = gx + dx, gy + dy
                    if not (0 <= xx < NX and 0 <= yy < NY and self.edge_ok[yy * NX + xx]):
                        continue
                    if owner[yy * NX + xx] not in (0, nid):
                        continue
                    sx, sy = self._xy(xx, yy)
                    if math.hypot(sx - p.x, sy - p.y) > 1.2:
                        continue
                    for other in self.pads:
                        if other is p or other.net == p.net:
                            continue
                        if other.seg_dist(p.x, p.y, sx, sy) < CLEAR + TRACE_W / 2 + 0.02:
                            break
                    else:
                        d = math.hypot(sx - p.x, sy - p.y)
                        score = (d, self._track_penalty(yy * NX + xx, layer))
                        if best is None or score < best[0]:
                            best = (score, xx, yy)
            if best:
                res = (best[1], best[2])
                self._anchor_cache[key] = res
                return res
        self._anchor_cache[key] = None
        return None

    def astar(self, sources: set[int], targets: set[int], nid: int,
              layer_cost=(1.0, 1.0), via_cost=VIA_COST):
        """A* from the routed tree (sources) to a terminal anchor (targets)."""
        tx = next(iter(targets)) % NX
        ty = (next(iter(targets)) % NCELL) // NX
        dcoef = DIAG / PITCH - 1.0

        def h(gx, gy):
            dx, dy = abs(gx - tx), abs(gy - ty)
            return max(dx, dy) + dcoef * min(dx, dy)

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
        pad0, pad1 = self.base_pad_owner
        vp0, vp1 = self.base_via_pad_owner
        edge = self.edge_ok
        ct0, ct1 = self.cost_trk
        cv = self.cost_via
        while heap:
            _f, g, cur = heapq.heappop(heap)
            if g > gscore.get(cur, 1e18) + 1e-9:
                continue
            if cur in targets:
                goal = cur
                break
            expansions += 1
            if expansions > 180000:
                break
            l = cur // NCELL
            rem = cur % NCELL
            gy, gx = rem // NX, rem % NX
            pad = pad0 if l == 0 else pad1
            ct = ct0 if l == 0 else ct1
            lc = layer_cost[l]
            for dx, dy, cost in dirs:
                nx, ny = gx + dx, gy + dy
                if not (0 <= nx < NX and 0 <= ny < NY):
                    continue
                pos = ny * NX + nx
                if not edge[pos]:
                    continue
                o = pad[pos]
                if o and o != nid:
                    continue
                if dx and dy:
                    o1 = pad[gy * NX + nx]
                    o2 = pad[ny * NX + gx]
                    if (o1 and o1 != nid) or (o2 and o2 != nid):
                        continue
                nb = l * NCELL + pos
                ng = g + cost * lc * ct[pos]
                if ng < gscore.get(nb, 1e18) - 1e-9:
                    gscore[nb] = ng
                    parent[nb] = cur
                    heapq.heappush(heap, (ng + h(nx, ny), ng, nb))
            pos = gy * NX + gx
            if (vp0[pos] in (0, nid) and vp1[pos] in (0, nid)):
                ol = 1 - l
                nb = ol * NCELL + pos
                ng = g + via_cost * cv[pos]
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

    def _add_path(self, path, nid, terminal: Pad, segs: list, vias: list):
        """Emit track segments, vias and the exact pad-to-grid stub."""
        last = path[-1]
        ax, ay = self._xy(last % NX, (last % NCELL) // NX)
        if math.hypot(ax - terminal.x, ay - terminal.y) > 0.005:
            self._emit_segment(terminal.x, terminal.y, ax, ay, last // NCELL, nid, segs)

        i = 0
        while i < len(path) - 1:
            l1 = path[i] // NCELL
            gx1, gy1 = path[i] % NX, (path[i] % NCELL) // NX
            l2 = path[i + 1] // NCELL
            gx2, gy2 = path[i + 1] % NX, (path[i + 1] % NCELL) // NX
            if l1 != l2:
                vx, vy = self._xy(gx1, gy1)
                inside = any(p.net == terminal.net and p.through and p.dist(vx, vy) <= 0.02
                             for p in self.pads)
                if not inside:
                    vias.append((vx, vy, nid))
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
            self._emit_segment(sx, sy, ex, ey, l1, nid, segs)
            i = j

    def _emit_segment(self, x1, y1, x2, y2, layer, nid, segs):
        if math.hypot(x2 - x1, y2 - y1) < 0.005:
            return
        segs.append((round(x1, 4), round(y1, 4),
                     round(x2, 4), round(y2, 4), layer, nid))

    def route_net(self, name: str) -> tuple[int, int]:
        nid = self.net_id[name]
        terms = [p for p in self.pads if p.net == name]
        self.remove_net(nid)
        if len(terms) < 2:
            return 0, 0
        ordered = [terms[0]]
        remaining = terms[1:]
        while remaining:
            last = ordered[-1]
            nxt = min(remaining, key=lambda p: math.hypot(p.x - last.x, p.y - last.y))
            remaining.remove(nxt)
            ordered.append(nxt)
        anchors = []
        for p in ordered:
            a = {}
            for l in (0, 1):
                if ("F.Cu" in p.layers and l == 0 or p.through or ("B.Cu" in p.layers and l == 1)):
                    cell = self._anchor(p, nid, l)
                    if cell:
                        a[l] = cell
            if not a:
                self.add_net(nid, [], [])
                return -1, 0
            anchors.append(a)

        def node(l, cell):
            return l * NCELL + cell[1] * NX + cell[0]

        tree = {node(l, cell) for l, cell in anchors[0].items()}
        segs, vias = [], []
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
            self._add_path(path, nid, ordered[idx], segs, vias)
            tree.update(path)
            for l, cell in anchors[idx].items():
                tree.add(node(l, cell))
        self.add_net(nid, segs, vias)
        return failed, expansions

    # ------------------------------------------------------------------
    # Negotiated-congestion driver
    # ------------------------------------------------------------------
    @staticmethod
    def _mst_len(pads, net):
        pts = [(p.x, p.y) for p in pads if p.net == net]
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

    # ------------------------------------------------------------------
    # Exact geometric conflict detection (PathFinder-like rip-up driver)
    # ------------------------------------------------------------------
    @staticmethod
    def _pt_seg_dist(px, py, x1, y1, x2, y2):
        vx, vy = x2 - x1, y2 - y1
        l2 = vx * vx + vy * vy
        t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((px - x1) * vx + (py - y1) * vy) / l2))
        return math.hypot(px - x1 - t * vx, py - y1 - t * vy)

    @classmethod
    def _seg_seg_dist(cls, x1, y1, x2, y2, u1, v1, u2, v2):
        def cross(ax, ay, bx, by):
            return ax * by - ay * bx
        r_x, r_y = x2 - x1, y2 - y1
        s_x, s_y = u2 - u1, v2 - v1
        den = cross(r_x, r_y, s_x, s_y)
        qpx, qpy = u1 - x1, v1 - y1
        if abs(den) > 1e-12:
            t = cross(qpx, qpy, s_x, s_y) / den
            u = cross(qpx, qpy, r_x, r_y) / den
            if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
                return 0.0
        return min(cls._pt_seg_dist(x1, y1, u1, v1, u2, v2),
                   cls._pt_seg_dist(x2, y2, u1, v1, u2, v2),
                   cls._pt_seg_dist(u1, v1, x1, y1, x2, y2),
                   cls._pt_seg_dist(u2, v2, x1, y1, x2, y2))

    def _conflicts(self, pres_fac: float) -> tuple[int, set[int]]:
        """Find exact clearance violations between different nets and update costs."""
        for l in (0, 1):
            self.bad_trk[l] = [0.0] * NCELL
            self.h_trk[l] = [max(0.0, v - 0.02) for v in self.h_trk[l]]
        self.bad_via = [0.0] * NCELL
        self.h_via = [max(0.0, v - 0.02) for v in self.h_via]
        segs = [s for segs, _ in self.routes.values() for s in segs]
        vias = [v for _, vias in self.routes.values() for v in vias]
        d_tt = TRACE_W + CLEAR - 0.005
        d_tv = TRACE_W / 2 + VIA_D / 2 + CLEAR - 0.005
        d_vv = VIA_D + CLEAR - 0.005
        B = 2.0
        nb_x = int(math.ceil(spec.BOARD_WIDTH / B)) + 1
        nb_y = int(math.ceil(spec.BOARD_HEIGHT / B)) + 1

        def buckets(x1, y1, x2, y2, r):
            bx1 = max(0, int((min(x1, x2) - r) // B))
            bx2 = min(nb_x - 1, int((max(x1, x2) + r) // B))
            by1 = max(0, int((min(y1, y2) - r) // B))
            by2 = min(nb_y - 1, int((max(y1, y2) + r) // B))
            return [(by * nb_x + bx) for by in range(by1, by2 + 1)
                    for bx in range(bx1, bx2 + 1)]

        grid: dict[int, list[int]] = {}
        for i, (x1, y1, x2, y2, l, nid) in enumerate(segs):
            for b in buckets(x1, y1, x2, y2, d_tt / 2 + 0.1):
                grid.setdefault(b, []).append(i)
        total = 0
        bad_nets: set[int] = set()

        def mark_seg(s):
            x1, y1, x2, y2, l, nid = s
            for c in self._cells_segment(x1, y1, x2, y2, 0.20):
                self.bad_trk[l][c] = 1.0
                self.h_trk[l][c] += 0.4

        def mark_via(v):
            x, y, nid = v
            gx = int(round(self._gx(x)))
            gy = int(round(self._gy(y)))
            p = gy * NX + gx
            self.bad_via[p] = 1.0
            self.h_via[p] += 0.4
            for c in self._cells_segment(x, y, x, y, 0.35):
                self.bad_trk[0][c] = 1.0
                self.bad_trk[1][c] = 1.0
                self.h_trk[0][c] += 0.2
                self.h_trk[1][c] += 0.2

        # track-to-track on the same layer
        seen = set()
        for i, a in enumerate(segs):
            x1, y1, x2, y2, l, nid = a
            for b in buckets(x1, y1, x2, y2, d_tt / 2 + 0.1):
                for j in grid.get(b, ()):
                    if j <= i:
                        continue
                    pair = (i, j)
                    if pair in seen:
                        continue
                    seen.add(pair)
                    u1, v1, u2, v2, ln, nid2 = segs[j]
                    if ln != l or nid == nid2:
                        continue
                    if (max(x1, x2) + d_tt < min(u1, u2) or max(u1, u2) + d_tt < min(x1, x2)
                            or max(y1, y2) + d_tt < min(v1, v2) or max(v1, v2) + d_tt < min(y1, y2)):
                        continue
                    if self._seg_seg_dist(x1, y1, x2, y2, u1, v1, u2, v2) < d_tt:
                        total += 1
                        bad_nets.update((nid, nid2))
                        mark_seg(a)
                        mark_seg(segs[j])
        # via-to-track (both copper layers)
        for v in vias:
            vx, vy, vnid = v
            for b in buckets(vx, vy, vx, vy, d_tv + 0.1):
                for j in grid.get(b, ()):
                    x1, y1, x2, y2, l, nid = segs[j]
                    if vnid == nid:
                        continue
                    if self._pt_seg_dist(vx, vy, x1, y1, x2, y2) < d_tv:
                        total += 1
                        bad_nets.update((vnid, nid))
                        mark_via(v)
                        mark_seg(segs[j])
        # via-to-via
        for i, a in enumerate(vias):
            for j in range(i + 1, len(vias)):
                b = vias[j]
                if a[2] == b[2]:
                    continue
                if math.hypot(a[0] - b[0], a[1] - b[1]) < d_vv:
                    total += 1
                    bad_nets.update((a[2], b[2]))
                    mark_via(a)
                    mark_via(b)
        for l in (0, 1):
            bt = self.bad_trk[l]
            ht = self.h_trk[l]
            ct = self.cost_trk[l]
            for p in range(NCELL):
                ct[p] = 1.0 + pres_fac * bt[p] + ht[p]
        cv = self.cost_via
        bv = self.bad_via
        hv = self.h_via
        for p in range(NCELL):
            cv[p] = 1.0 + 2.0 * pres_fac * bv[p] + hv[p]
        return total, bad_nets

    def route_all(self, max_iter=14):
        power = {"GND", "+1V2", "+2V5", "+3V3", "+5V_USB", "+1V8_CORE"}
        lengths = {n: self._mst_len(self.pads, n) for n in self.net_names}
        signals = sorted((n for n in self.net_names if n not in power),
                         key=lambda n: (lengths[n], n))
        order = signals + ["+1V2", "+2V5", "+3V3", "+5V_USB", "+1V8_CORE", "GND"]
        t0 = time.time()
        pres_fac = 4.0
        for it in range(1, max_iter + 1):
            failed = {}
            for net in order:
                f, _ = self.route_net(net)
                if f:
                    failed[net] = f
            conflicts, bad_nets = self._conflicts(pres_fac)
            print(f"  pass {it:2d}: unrouted={sum(failed.values()):3d} "
                  f"conflicts={conflicts:4d} nets={len(bad_nets):2d} "
                  f"vias={sum(len(v) for _, v in self.routes.values()):3d} "
                  f"fac={pres_fac:.0f} elapsed={time.time() - t0:.1f}s", flush=True)
            if conflicts == 0 and not failed:
                break
            pres_fac = min(20000.0, pres_fac * 3.5)
            bad = set(failed) | {self.id_net[n] for n in bad_nets}
            rest = [n for n in order if n not in bad]
            order = sorted(bad, key=lambda n: (-failed.get(n, 0), lengths[n])) + rest
        self.flatten()
        total_fail = sum(1 for n in self.net_names if len(self.routes[self.net_id[n]][0]) == 0
                         and sum(1 for p in self.pads if p.net == n) > 1)
        print(f"routed {len(self.segments)} track segments, {len(self.vias)} vias "
              f"in {time.time() - t0:.1f}s; unrouted nets={total_fail}", flush=True)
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
    out = ["footprint", fp[0], ["layer", q("F.Cu")], ["uuid", q(new_uuid())], at]
    for x in fp[1:]:
        if isinstance(x, list) and x and x[0] == "property" and len(x) >= 3:
            x = list(x)
            if x[1] == "Reference":
                x[2] = q(c["ref"])
                # hide silkscreen reference to keep assembly text off pads
                layer_i = next((i for i, v in enumerate(x)
                                if isinstance(v, list) and v and v[0] == "layer"), 3)
                x.insert(layer_i + 1, ["hide", "yes"])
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
                ["fill", "yes", ["thermal_gap", 0.30], ["thermal_bridge_width", 0.35],
                 ["island_removal_mode", 1], ["island_area_min", 10]],
                ["polygon", ["pts",
                             ["xy", 0.5, 0.5], ["xy", W - 0.5, 0.5],
                             ["xy", W - 0.5, H - 0.5], ["xy", 0.5, H - 0.5]]]])
    doc.append(["embedded_fonts", "no"])
    return doc


def generate(out_path: str) -> None:
    footprints, pads = load_pads()
    router = Router(pads)
    print(f"spec: {len(footprints)} footprints, {len(pads)} copper pads, "
          f"{len(spec.NETS)} nets, grid {NX}x{NY} @ {PITCH}mm", flush=True)
    failed = router.route_all()
    board = build_board(router, footprints)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(dump(board) + "\n")
    print(f"wrote {out_path} ({len(board)} top-level items, unrouted nets={failed})", flush=True)


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    generate(os.path.join(root, "pcb", f"{spec.BOARD_NAME}.kicad_pcb"))
