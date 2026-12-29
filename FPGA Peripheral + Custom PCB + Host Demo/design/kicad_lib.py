#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# kicad_lib.py - Minimal S-expression helpers and KiCad 10 symbol extraction.
# -----------------------------------------------------------------------------
"""Parse KiCad symbol libraries, resolve `extends`, and emit S-expressions."""

from __future__ import annotations

import copy
import math
import re
import uuid

SYMBOL_DIR = "/usr/share/kicad/symbols"
FOOTPRINT_DIR = "/usr/share/kicad/footprints"

_TOKEN_RE = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+')
_SAFE_ATOM = re.compile(r'^[A-Za-z0-9_.+\-/~{}:]+$')
_UUID_RE = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')


class Q(str):
    """A string atom quoted in the source file; dump() preserves the quotes."""


def q(value) -> Q:
    return Q(str(value))


def tokenize(text: str) -> list[str]:
    out = []
    for tok in _TOKEN_RE.findall(text):
        if tok.startswith('"'):
            out.append(Q(tok[1:-1].replace('\\"', '"').replace('\\n', '\n')))
        else:
            out.append(tok)
    return out


def parse(tokens: list[str], i: int = 0):
    tok = tokens[i]
    if tok == '(':
        i += 1
        out = []
        while tokens[i] != ')':
            val, i = parse(tokens, i)
            out.append(val)
        return out, i + 1
    return tok, i + 1


def parse_text(text: str):
    toks = tokenize(text)
    tree, _ = parse(toks)
    return tree


def load_file(path: str):
    return parse_text(open(path, encoding="utf-8").read())


_NUM_RE = re.compile(r"^[+-]?\d+(\.\d+)?([eE][+-]?\d+)?$")


def _quote(s) -> str:
    """Preserve source quoting; quote strings that are not bare-safe tokens."""
    if isinstance(s, Q):
        return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'
    s = str(s)
    if s in ("yes", "no") or _NUM_RE.match(s) or _SAFE_ATOM.match(s):
        return s
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def dump(node, indent: int = 0) -> str:
    """Serialize a parsed s-expression back to KiCad syntax.

    The leading atom of every list is an unquoted keyword; scalar values are
    quoted unless numeric or boolean.
    """
    if isinstance(node, list):
        if not node:
            return "()"
        head = node[0] if isinstance(node[0], str) else ""
        if isinstance(head, Q):
            head = _quote(head)
        if len(node) == 2 and not isinstance(node[1], list):
            val = '"' + str(node[1]) + '"' if head == "page" else _quote(node[1])
            return f"({head} {val})"
        inner = "".join("\n" + " " * (indent + 1) + dump(x, indent + 1) for x in node[1:])
        return f"({head}" + inner + "\n" + " " * indent + ")"
    return _quote(node)


def new_uuid() -> str:
    return str(uuid.uuid4())


def _prop(node, key: str, default=""):
    for item in node:
        if isinstance(item, list) and len(item) >= 3 and item[0] == "property" and item[1] == key:
            return item[2]
    return default


class SymbolLibrary:
    """Cache of KiCad .kicad_sym libraries with `extends` resolution."""

    def __init__(self):
        self._libs: dict[str, list] = {}
        self._resolved: dict[tuple[str, str], list] = {}

    def raw(self, lib: str):
        if lib not in self._libs:
            self._libs[lib] = load_file(f"{SYMBOL_DIR}/{lib}.kicad_sym")
        return self._libs[lib]

    def raw_symbol(self, lib: str, name: str):
        tree = self.raw(lib)
        for item in tree[1:]:
            if isinstance(item, list) and len(item) > 1 and item[0] == "symbol" and item[1] == name:
                return item
        raise KeyError(f"symbol {lib}:{name} not found")

    def get(self, lib: str, name: str) -> list:
        """Return a resolved symbol node named 'Lib:Name' ready for lib_symbols."""
        key = (lib, name)
        if key in self._resolved:
            return copy.deepcopy(self._resolved[key])
        raw = self.raw_symbol(lib, name)
        parents = [x[1] for x in raw if isinstance(x, list) and x and x[0] == "extends"]
        if parents:
            parent = self.get(lib, parents[0])
            merged = copy.deepcopy(parent)
            pname = parent[1].split(":")[-1]
            merged[1] = q(f"{lib}:{name}")
            # Rename subunit symbol names to match the derived symbol
            for item in merged[1:]:
                if isinstance(item, list) and len(item) > 1 and item[0] == "symbol" and isinstance(item[1], str):
                    suffix = item[1][len(pname):] if item[1].startswith(pname) else ""
                    item[1] = q(name + suffix)
            # Override properties from derived symbol
            derived_props = {x[1] for x in raw if isinstance(x, list) and x and x[0] == "property"}
            merged[:] = [x for x in merged if not (isinstance(x, list) and x and x[0] == "property" and x[1] in derived_props)]
            for item in raw[1:]:
                if isinstance(item, list) and item and item[0] != "extends":
                    merged.append(copy.deepcopy(item))
        else:
            merged = copy.deepcopy(raw)
            merged[1] = q(f"{lib}:{name}")
        self._resolved[key] = merged
        return copy.deepcopy(merged)

    def pins(self, sym: list) -> dict[str, dict]:
        """Return pin_number -> {name, type, x, y, angle, length}, in mm."""
        out = {}

        def walk(node):
            for item in node:
                if not isinstance(item, list) or not item:
                    continue
                if item[0] == "pin":
                    etype = item[1] if len(item) > 1 and isinstance(item[1], str) else "passive"
                    at = next((x for x in item if isinstance(x, list) and x and x[0] == "at"), None)
                    length = next((x[1] for x in item if isinstance(x, list) and x and x[0] == "length"), "0")
                    name = next((x[1] for x in item if isinstance(x, list) and len(x) > 1 and x[0] == "name"), "")
                    number = next((x[1] for x in item if isinstance(x, list) and len(x) > 1 and x[0] == "number"), "")
                    if at:
                        out[str(number)] = dict(
                            name=str(name), type=str(etype),
                            x=float(at[1]), y=float(at[2]),
                            angle=float(at[3]) if len(at) > 3 else 0.0,
                            length=float(length),
                        )
                elif item[0] == "symbol":
                    walk(item)

        walk(sym)
        return out


def pin_outward_vector(angle: float) -> tuple[float, float]:
    """Unit vector (dx, dy) in schematic coordinates pointing away from body."""
    rad = math.radians(angle)
    return (-math.cos(rad), -math.sin(rad))


def pin_global_point(comp_x: float, comp_y: float, rotation: float,
                     pin_x: float, pin_y: float) -> tuple[float, float]:
    """Transform symbol-library (Y-up) pin coordinate to sheet (Y-down) point."""
    rad = math.radians(rotation)
    c, s = math.cos(rad), math.sin(rad)
    # Symbol library coordinates are Y-up; sheet coordinates are Y-down.
    # Convert local (pin_x, pin_y) -> (pin_x, -pin_y), then apply the
    # counter-clockwise screen rotation used by KiCad schematic instances.
    return (comp_x + pin_x * c - pin_y * s,
            comp_y - pin_x * s - pin_y * c)


def pin_global_outward(rotation: float, angle: float) -> tuple[float, float]:
    """Unit vector pointing away from the symbol body in sheet coordinates."""
    total = math.radians(angle + rotation)
    return (-math.cos(total), math.sin(total))
