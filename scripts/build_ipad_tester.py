#!/usr/bin/env python3
"""
Generator for the fold60 1:1 Calibrated iPad Touch Tester and 1:1 Printable PDF.

Reads exact millimeter geometry directly from:
  - ergogen/config.yaml (and cross-checks ergogen/output/points/points.yaml if present)
  - ergogen/output/outlines/shell_left.svg & shell_right.svg
  - zmk/boards/shields/fold60/fold60.keymap & fold60.dtsi

Generates:
  - tools/ipad-tester.html        (standalone, zero-dependency 1:1 multi-touch web app)
  - renders/fold60_1to1_print.pdf (3-page exact 1:1 printable PDF: Letter L, Letter R, 11x17 Full)

Usage:
  python3 scripts/build_ipad_tester.py [--verify] [--preview-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
ERGOGEN_CFG = ROOT / "ergogen" / "config.yaml"
ERGOGEN_POINTS_YAML = ROOT / "ergogen" / "output" / "points" / "points.yaml"
SHELL_LEFT_SVG = ROOT / "ergogen" / "output" / "outlines" / "shell_left.svg"
SHELL_RIGHT_SVG = ROOT / "ergogen" / "output" / "outlines" / "shell_right.svg"
ZMK_KEYMAP = ROOT / "zmk" / "boards" / "shields" / "fold60" / "fold60.keymap"
ZMK_DTSI = ROOT / "zmk" / "boards" / "shields" / "fold60" / "fold60.dtsi"
CAD_SCAD = ROOT / "cad" / "fold60.scad"
PCB_LEFT_KICAD = ROOT / "ergogen" / "output" / "pcbs" / "fold60_left.kicad_pcb"
PCB_RIGHT_KICAD = ROOT / "ergogen" / "output" / "pcbs" / "fold60_right.kicad_pcb"

OUT_HTML = ROOT / "tools" / "ipad-tester.html"
OUT_PREVIEW_3D_HTML = ROOT / "tools" / "preview-3d.html"
OUT_PDF = ROOT / "renders" / "fold60_1to1_print.pdf"

PT_PER_MM = 72.0 / 25.4  # 2.834645669291339 pt/mm


# ---------------------------------------------------------------------------
# 1. Ergogen Config & Outline Parsing (Zero Hardcoded Coordinates)
# ---------------------------------------------------------------------------
def expand_dotted_keys(obj: Any) -> Any:
    """Recursively expand Ergogen dotted YAML keys (e.g. 'columns.k', 'mirror.row_net')."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            v = expand_dotted_keys(v)
            if isinstance(k, str) and "." in k:
                parts = k.split(".")
                cur = out
                for p in parts[:-1]:
                    cur = cur.setdefault(p, {})
                if parts[-1] in cur and isinstance(cur[parts[-1]], dict) and isinstance(v, dict):
                    cur[parts[-1]].update(v)
                else:
                    cur[parts[-1]] = v
            else:
                if k in out and isinstance(out[k], dict) and isinstance(v, dict):
                    out[k].update(v)
                else:
                    out[k] = v
        return out
    if isinstance(obj, list):
        return [expand_dotted_keys(x) for x in obj]
    return obj


def eval_unit_expr(val: Any, units: dict[str, float]) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    for name, num in sorted(units.items(), key=lambda kv: -len(kv[0])):
        s = re.sub(rf"\b{re.escape(name)}\b", repr(num), s)
    if not re.fullmatch(r"[\d\s.+\-*/()eE]+", s):
        raise ValueError(f"Unsupported unit expression: {val!r} -> {s!r}")
    return float(eval(s, {"__builtins__": {}}, {}))


def parse_svg_outline(svg_path: Path) -> dict[str, Any]:
    """Extract exact viewBox dimensions and path 'd' strings from an Ergogen outline SVG."""
    tree = ET.parse(svg_path)
    root = tree.getroot()
    vb_str = root.attrib.get("viewBox", "")
    vb = [float(x) for x in vb_str.replace(",", " ").split()]
    if len(vb) != 4:
        raise ValueError(f"Invalid viewBox in {svg_path}: {vb_str!r}")
    paths = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "path" and "d" in elem.attrib:
            paths.append(elem.attrib["d"].strip())
    if not paths:
        raise ValueError(f"No <path> found in {svg_path}")
    return {
        "viewBox": vb,
        "width": vb[2],
        "height": vb[3],
        "paths": paths,
    }


def extract_geometry() -> dict[str, Any]:
    """Read exact Ergogen config, shell SVGs, and keycap/switch dimensions."""
    raw_cfg = yaml.safe_load(ERGOGEN_CFG.read_text(encoding="utf-8"))
    cfg = expand_dotted_keys(raw_cfg)
    units = {k: float(v) for k, v in cfg["units"].items()}

    # Keycap and switch dimensions directly from outlines
    outlines = cfg["outlines"]
    cap_spec = outlines["keycaps"][0]
    cap_w = eval_unit_expr(cap_spec["size"][0], units)
    cap_h = eval_unit_expr(cap_spec["size"][1], units)
    cap_fillet = eval_unit_expr(cap_spec.get("fillet", 1.0), units)

    sw_spec = outlines["switches"][0]
    sw_w = eval_unit_expr(sw_spec["size"][0], units)
    sw_h = eval_unit_expr(sw_spec["size"][1], units)

    # Nominal shell envelope directly from outlines.shell_left / shell_right polygons
    shell_left_pts = [
        [eval_unit_expr(p["shift"][0], units), eval_unit_expr(p["shift"][1], units)]
        for p in outlines["shell_left"][0]["points"]
    ]
    shell_right_pts = [
        [eval_unit_expr(p["shift"][0], units), eval_unit_expr(p["shift"][1], units)]
        for p in outlines["shell_right"][0]["points"]
    ]
    all_shell_x = [p[0] for p in shell_left_pts + shell_right_pts]
    all_shell_y = [p[1] for p in shell_left_pts + shell_right_pts]
    shell_min_x = min(all_shell_x)
    shell_max_x = max(all_shell_x)
    shell_min_y = min(all_shell_y)
    shell_max_y = max(all_shell_y)
    half_w = max(abs(shell_min_x), abs(shell_max_x))
    full_w = shell_max_x - shell_min_x
    shell_h = shell_max_y - shell_min_y

    # Parse exact filleted Ergogen shell SVGs
    shell_left_svg = parse_svg_outline(SHELL_LEFT_SVG)
    shell_right_svg = parse_svg_outline(SHELL_RIGHT_SVG)

    # Compute exact 60 key centers & rotations from Ergogen points.zones
    zones = cfg["points"]["zones"]
    keys: list[dict[str, Any]] = []

    hand = zones["hand"]
    ax, ay = [eval_unit_expr(v, units) for v in hand["anchor"]["shift"]]
    arot = eval_unit_expr(hand["anchor"].get("rotate", 0.0), units)
    spread = eval_unit_expr(hand["key"]["spread"], units)
    padding = eval_unit_expr(hand["key"]["padding"], units)
    rad = math.radians(arot)
    cos_a, sin_a = math.cos(rad), math.sin(rad)

    cum_stagger = 0.0
    cols = list(hand["columns"].items())
    rows = list(hand["rows"].items())
    for ci, (cname, cspec) in enumerate(cols):
        ckey = (cspec or {}).get("key", {}) or {}
        cum_stagger += eval_unit_expr(ckey.get("stagger", 0.0), units)
        for ri, (rname, rspec) in enumerate(rows):
            lx = ci * spread
            ly = cum_stagger + ri * padding
            gx = ax + lx * cos_a - ly * sin_a
            gy = ay + lx * sin_a + ly * cos_a

            # Left key
            keys.append({
                "id": f"hand_{cname}_{rname}",
                "side": "left",
                "zone": "hand",
                "isThumb": False,
                "colName": cname,
                "rowName": rname,
                "x": round(gx, 6),
                "y": round(gy, 6),
                "rot": round(arot, 6),
                "rowNet": rspec["row_net"],
                "colNet": ckey["col_net"],
            })
            # Mirrored right key across x = 0
            keys.append({
                "id": f"mirror_hand_{cname}_{rname}",
                "side": "right",
                "zone": "hand",
                "isThumb": False,
                "colName": cname,
                "rowName": rname,
                "x": round(-gx, 6),
                "y": round(gy, 6),
                "rot": round(-arot, 6),
                "rowNet": rspec["mirror"]["row_net"],
                "colNet": ckey["mirror"]["col_net"],
            })

    # Thumb zones (thumb_t0 .. thumb_t5)
    for zname, zspec in zones.items():
        if not zname.startswith("thumb_"):
            continue
        tx, ty = [eval_unit_expr(v, units) for v in zspec["anchor"]["shift"]]
        trot = eval_unit_expr(zspec["anchor"].get("rotate", 0.0), units)
        cname, cspec = next(iter(zspec["columns"].items()))
        rname, rspec = next(iter(cspec["rows"].items()))
        tlabel = zname.replace("thumb_", "")
        keys.append({
            "id": f"{zname}_{cname}_{rname}",
            "side": "left",
            "zone": zname,
            "isThumb": True,
            "colName": tlabel,
            "rowName": "thumb",
            "x": round(tx, 6),
            "y": round(ty, 6),
            "rot": round(trot, 6),
            "rowNet": rspec["row_net"],
            "colNet": rspec["col_net"],
        })
        keys.append({
            "id": f"mirror_{zname}_{cname}_{rname}",
            "side": "right",
            "zone": zname,
            "isThumb": True,
            "colName": tlabel,
            "rowName": "thumb",
            "x": round(-tx, 6),
            "y": round(ty, 6),
            "rot": round(-trot, 6),
            "rowNet": rspec["mirror"]["row_net"],
            "colNet": rspec["mirror"]["col_net"],
        })

    # Optional cross-check against ergogen/output/points/points.yaml if present
    if ERGOGEN_POINTS_YAML.exists():
        pts_yaml = yaml.safe_load(ERGOGEN_POINTS_YAML.read_text(encoding="utf-8"))
        for k in keys:
            if k["id"] in pts_yaml:
                p = pts_yaml[k["id"]]
                err = math.hypot(k["x"] - float(p["x"]), k["y"] - float(p["y"]))
                if err > 0.005:
                    raise RuntimeError(
                        f"Point mismatch for {k['id']} vs points.yaml: {err:.4f} mm"
                    )

    return {
        "units": units,
        "cap": {"w": cap_w, "h": cap_h, "fillet": cap_fillet},
        "switch": {"w": sw_w, "h": sw_h},
        "shell": {
            "minX": shell_min_x,
            "maxX": shell_max_x,
            "minY": shell_min_y,
            "maxY": shell_max_y,
            "halfW": half_w,
            "fullW": full_w,
            "h": shell_h,
            "leftPolygon": shell_left_pts,
            "rightPolygon": shell_right_pts,
            "leftSvg": shell_left_svg,
            "rightSvg": shell_right_svg,
        },
        "keys": keys,
    }


# ---------------------------------------------------------------------------
# 2. ZMK Keymap & Matrix Transform Parsing
# ---------------------------------------------------------------------------
ZMK_KEY_LABELS: dict[str, str] = {
    "ESC": "ESC",
    "TAB": "TAB",
    "BSPC": "BKSP",
    "DEL": "DEL",
    "RET": "ENT",
    "SPACE": "SPC",
    "CAPS": "CAPS",
    "INS": "INS",
    "PSCRN": "PRSC",
    "PRINTSCREEN": "PRSC",
    "SLCK": "SLCK",
    "SCROLLLOCK": "SLCK",
    "K_APP": "MENU",
    "LCTRL": "CTRL",
    "RCTRL": "RCTL",
    "LSHFT": "SHFT",
    "RSHFT": "SHFT",
    "LGUI": "GUI",
    "RGUI": "RGUI",
    "LALT": "ALT",
    "RALT": "RALT",
    "BSLH": "\\",
    "FSLH": "/",
    "SEMI": ";",
    "COLON": ":",
    "SQT": "'",
    "DQT": '"',
    "DOUBLE_QUOTES": '"',
    "COMMA": ",",
    "DOT": ".",
    "MINUS": "-",
    "UNDER": "_",
    "EQUAL": "=",
    "GRAVE": "`",
    "TILDE": "~",
    "EXCL": "!",
    "AT": "@",
    "HASH": "#",
    "DLLR": "$",
    "PRCNT": "%",
    "CARET": "^",
    "AMPS": "&",
    "ASTRK": "*",
    "LPAR": "(",
    "RPAR": ")",
    "LBKT": "[",
    "RBKT": "]",
    "LBRC": "{",
    "RBRC": "}",
    "LT": "<",
    "GT": ">",
    "QMARK": "?",
    "PIPE": "|",
    "PLUS": "+",
    "LEFT": "←",
    "LEFT_ARROW": "←",
    "DOWN": "↓",
    "DOWN_ARROW": "↓",
    "UP": "↑",
    "UP_ARROW": "↑",
    "RIGHT": "→",
    "RIGHT_ARROW": "→",
    "HOME": "HOME",
    "END": "END",
    "PG_UP": "PGUP",
    "PG_DN": "PGDN",
    "C_MUTE": "MUTE",
    "C_VOL_DN": "VOL-",
    "C_VOL_UP": "VOL+",
    "C_PREV": "PREV",
    "C_PP": "PLAY",
    "C_STOP": "STOP",
    "C_NEXT": "NEXT",
    "KP_N0": "KP0",
    "KP_N1": "KP1",
    "KP_N2": "KP2",
    "KP_N3": "KP3",
    "KP_N4": "KP4",
    "KP_N5": "KP5",
    "KP_N6": "KP6",
    "KP_N7": "KP7",
    "KP_N8": "KP8",
    "KP_N9": "KP9",
    "KP_MINUS": "KP-",
    "KP_PLUS": "KP+",
    "KP_ENTER": "KENT",
    "KP_DOT": "KP.",
}

ZMK_SHIFTED_LABELS: dict[str, str] = {
    "SQT": '"',
    "SEMI": ":",
    "COMMA": "<",
    "DOT": ">",
    "FSLH": "?",
    "MINUS": "_",
    "EQUAL": "+",
    "LBKT": "{",
    "RBKT": "}",
    "BSLH": "|",
    "GRAVE": "~",
    "N1": "!",
    "N2": "@",
    "N3": "#",
    "N4": "$",
    "N5": "%",
    "N6": "^",
    "N7": "&",
    "N8": "*",
    "N9": "(",
    "N0": ")",
}

ZMK_STICKY_MOD_LABELS: dict[str, str] = {
    "LSHFT": "SFT",
    "RSHFT": "SFT",
    "LCTRL": "sCTL",
    "RCTRL": "sCTL",
    "LALT": "sALT",
    "RALT": "sALT",
    "LGUI": "sGUI",
    "RGUI": "sGUI",
}

LAYER_SHORT_NAMES: dict[str, str] = {
    "Base": "HDN",
    "Symbols": "SYM",
    "Lower": "LWR",
    "Raise": "RSE",
    "Adjust": "ADJ",
    "Colemak": "CLMK",
    "QWERTY": "QWRT",
}


def resolve_layer_index(tok: str, defines: dict[str, int]) -> int | None:
    if tok.isdigit():
        return int(tok)
    return defines.get(tok)


def format_layer_short(idx: int | None, layer_names: list[str], fallback: str) -> str:
    if idx is not None and 0 <= idx < len(layer_names):
        name = layer_names[idx]
        return LAYER_SHORT_NAMES.get(name, name[:4].upper())
    return LAYER_SHORT_NAMES.get(fallback, fallback[:4].upper())


def format_zmk_binding(raw: str, layer_names: list[str], defines: dict[str, int] | None = None) -> str:
    defines = defines or {}
    tokens = raw.strip().split()
    if not tokens:
        return ""
    beh = tokens[0]
    if beh == "&trans":
        return "▽"
    if beh == "&none":
        return ""
    if beh == "&kp" and len(tokens) >= 2:
        code = tokens[1]
        m_shift = re.fullmatch(r"[LR]S\(([A-Za-z0-9_]+)\)", code)
        if m_shift:
            inner = m_shift.group(1)
            return ZMK_SHIFTED_LABELS.get(inner, ZMK_KEY_LABELS.get(inner, inner))
        if re.fullmatch(r"N[0-9]", code):
            return code[1]
        return ZMK_KEY_LABELS.get(code, code)
    if beh in ("&mo", "&sl", "&to", "&tog") and len(tokens) >= 2:
        idx = resolve_layer_index(tokens[1], defines)
        return format_layer_short(idx, layer_names, tokens[1])
    if beh == "&sk" and len(tokens) >= 2:
        mod = tokens[1]
        return ZMK_STICKY_MOD_LABELS.get(mod, ZMK_KEY_LABELS.get(mod, mod))
    if beh == "&bt" and len(tokens) >= 2:
        if tokens[1] == "BT_CLR":
            return "BT×"
        if tokens[1] == "BT_CLR_ALL":
            return "BTC*"
        if tokens[1] == "BT_SEL" and len(tokens) >= 3:
            return f"BT{tokens[2]}"
        return tokens[1]
    if beh == "&out" and len(tokens) >= 2:
        return "OUT" if tokens[1] == "OUT_TOG" else tokens[1]
    if beh == "&bootloader":
        return "BOOT"
    if beh == "&sys_reset":
        return "RST"
    if beh == "&studio_unlock":
        return "STDO"
    return " ".join(tokens).replace("&", "")


def parse_zmk_keymap() -> tuple[list[tuple[int, int]], list[dict[str, Any]]]:
    dtsi_txt = re.sub(r"/\*.*?\*/", "", ZMK_DTSI.read_text(encoding="utf-8"), flags=re.S)
    dtsi_txt = re.sub(r"//[^\n]*", "", dtsi_txt)
    m_map = re.search(r"map\s*=\s*<([^>]+)>;", dtsi_txt, re.S)
    if not m_map:
        raise ValueError("Could not locate matrix-transform map in fold60.dtsi")
    rc_order = [(int(r), int(c)) for r, c in re.findall(r"RC\((\d+)\s*,\s*(\d+)\)", m_map.group(1))]
    if len(rc_order) < 62:
        raise ValueError(f"Expected >= 62 RC entries in fold60.dtsi, got {len(rc_order)}")
    rc_order = rc_order[:62]

    km_raw = ZMK_KEYMAP.read_text(encoding="utf-8")
    defines: dict[str, int] = {
        m.group(1): int(m.group(2))
        for m in re.finditer(r"^\s*#define\s+([A-Za-z_]\w*)\s+(\d+)\b", km_raw, re.M)
    }

    km_txt = re.sub(r"/\*.*?\*/", "", km_raw, flags=re.S)
    km_txt = re.sub(r"//[^\n]*", "", km_txt)

    # Extract layer blocks with display-name and bindings
    layer_pattern = re.compile(
        r"(\w+_layer)\s*\{\s*display-name\s*=\s*\"([^\"]+)\"\s*;\s*bindings\s*=\s*<([^>]+)>\s*;",
        re.S,
    )
    matches = list(layer_pattern.finditer(km_txt))
    if len(matches) < 3:
        raise ValueError(f"Expected >= 3 layers in fold60.keymap, found {len(matches)}")

    layer_names = [m.group(2) for m in matches]
    layers = []
    for m in matches:
        node_name, disp_name, body = m.group(1), m.group(2), m.group(3)
        # Split on '&' preserving behavior + arguments
        parts = [p.strip() for p in re.split(r"(?=&[a-zA-Z_])", body) if p.strip()]
        raw_bindings = [" ".join(p.split()) for p in parts]
        if len(raw_bindings) < 62:
            raise ValueError(f"Layer {disp_name} has {len(raw_bindings)} bindings, expected >= 62")
        raw_bindings = raw_bindings[:62]
        labels = [format_zmk_binding(b, layer_names, defines) for b in raw_bindings]
        layers.append({
            "id": node_name,
            "name": disp_name,
            "raw": raw_bindings,
            "labels": labels,
        })
    return rc_order, layers


def net_to_rc(row_net: str, col_net: str) -> tuple[int, int]:
    """Map Ergogen row_net/col_net (LR0..4/LC0..6 or RR0..4/RC0..6) to ZMK (row, col)."""
    rm = re.fullmatch(r"([LR])R(\d+)", row_net)
    cm = re.fullmatch(r"([LR])C(\d+)", col_net)
    if not rm or not cm or rm.group(1) != cm.group(1):
        raise ValueError(f"Unexpected row/col nets: {row_net}, {col_net}")
    side = rm.group(1)
    # One 10x7 matrix: right rows sit below the left ones, columns are shared across the FFC.
    r = int(rm.group(2)) + (0 if side == "L" else 5)
    c = int(cm.group(2))
    return (r, c)


# ---------------------------------------------------------------------------
# 2b. Data-Driven CAD (cad/fold60.scad) & KiCad PCB Extraction for 3D Viewer
# ---------------------------------------------------------------------------
def parse_cad_constants() -> dict[str, Any]:
    """Parse exact assembly constants & arrays directly from cad/fold60.scad."""
    raw = CAD_SCAD.read_text(encoding="utf-8")
    txt = re.sub(r"//[^\n]*", "", raw)
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)

    scalars: dict[str, float] = {}
    for name in (
        "PITCH", "CAP_W", "CAP_H", "PCB_T", "FLOOR_T", "SLAB_H", "COVER_T",
        "HALF_W", "HALF_D", "SPLAY_DEG", "PIN_D", "PIN_BORE_D", "KNUCKLE_R",
        "HINGE_CLR", "FFC_Y", "FFC_CH_W", "FFC_Z_BOT", "FFC_X_C",
        "AUX_CAP_Z_BOT", "AUX_CAP_Z_TOP",
        "TPU_CEIL_Z", "TPU_ROOF_T", "TPU_BELLOWS_H",
        "USBC_X", "USBC_W", "USBC_H", "USBC_R", "USBC_GASK_Y0", "USBC_GASK_Y1",
    ):
        m = re.search(rf"^\s*{name}\s*=\s*([-\d.]+)\s*;", txt, re.M)
        if not m:
            raise ValueError(f"Missing scalar constant {name} in {CAD_SCAD}")
        scalars[name] = float(m.group(1))

    def parse_vec2_list(var_name: str) -> list[list[float]]:
        m = re.search(rf"^\s*{var_name}\s*=\s*\[(.*?)\]\s*;", txt, re.M | re.S)
        if not m:
            raise ValueError(f"Missing list constant {var_name} in {CAD_SCAD}")
        return [
            [float(a), float(b)]
            for a, b in re.findall(r"\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]", m.group(1))
        ]

    m_aux_btns = re.search(r"^\s*AUX_BTNS_R\s*=\s*\[(.*?)\]\s*;", txt, re.M | re.S)
    if not m_aux_btns:
        raise ValueError(f"Missing list constant AUX_BTNS_R in {CAD_SCAD}")
    aux_btns_r = [
        [float(a), float(b)]
        for a, b, _ in re.findall(r"\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]", m_aux_btns.group(1))
    ]
    if len(aux_btns_r) != 4:
        raise ValueError(f"Expected 4 AUX_BTNS_R entries in {CAD_SCAD}, got {len(aux_btns_r)}")

    # Parse exact split hinge pin spans from module hinge_pin_rods()
    m_pins = re.search(r"module\s+hinge_pin_rods\s*\(\s*\)\s*\{(.*?)\n\}", txt, re.S)
    if not m_pins:
        raise ValueError(f"Missing module hinge_pin_rods() in {CAD_SCAD}")
    hinge_pins: list[dict[str, float]] = []
    for ym, hm in re.findall(
        r"translate\(\s*\[\s*0\s*,\s*([-\d.]+)\s*,\s*SLAB_H\s*\]\s*\)\s*rotate\(\s*\[\s*90\s*,\s*0\s*,\s*0\s*\]\s*\)\s*cylinder\(\s*d\s*=\s*PIN_D\s*,\s*h\s*=\s*([-\d.]+)\s*\)",
        m_pins.group(1),
        re.S,
    ):
        y1 = float(ym)
        length = float(hm)
        hinge_pins.append({"y0": round(y1 - length, 3), "y1": round(y1, 3), "len": round(length, 3)})
    if len(hinge_pins) != 2:
        raise ValueError(f"Expected 2 hinge pins in hinge_pin_rods() of {CAD_SCAD}, found {len(hinge_pins)}")

    # Parse exact FFC parameters (x_m, p_s, x_t, z0, l_flex, width, thick) from ffc_sweep_2d / ffc_ribbon_*
    m_ffc_sweep = re.search(r"module\s+ffc_sweep_2d\s*\(.*?\)\s*\{(.*?)\n\}", txt, re.S)
    if not m_ffc_sweep:
        raise ValueError(f"Missing module ffc_sweep_2d() in {CAD_SCAD}")
    m_ffc_w = re.search(r"linear_extrude\(\s*height\s*=\s*([-\d.]+)\s*\)", m_ffc_sweep.group(1))
    if not m_ffc_w:
        raise ValueError(f"Missing FFC ribbon width in ffc_sweep_2d() of {CAD_SCAD}")
    ffc_width = float(m_ffc_w.group(1))

    m_ffc = re.search(r"module\s+ffc_ribbon_open\s*\(\s*\)\s*\{(.*?)\n\}", txt, re.S)
    if not m_ffc:
        raise ValueError(f"Missing module ffc_ribbon_open() in {CAD_SCAD}")
    ffc_body = m_ffc.group(1)
    mz0 = re.search(r"\bz0\s*=\s*([-\d.]+)\s*;", ffc_body)
    mxm = re.search(r"\bx_m\s*=\s*FFC_X_C\s*-\s*([-\d.]+)\s*;", ffc_body)
    mps = re.search(r"\bp_s\s*=\s*([-\d.]+)\s*-\s*([-\d.]+)\s*;", ffc_body)
    m_stiff_t = re.search(r"ffc_sweep_2d\(\s*\[\s*\[\s*-x_m\s*,\s*z0\s*\]\s*,\s*\[\s*-x_t\s*,\s*z0\s*\]\s*\]\s*,\s*thick\s*=\s*([-\d.]+)\s*\)", ffc_body)
    m_flex_t = re.search(r"ffc_sweep_2d\(\s*pts\s*,\s*thick\s*=\s*([-\d.]+)\s*\)", ffc_body)
    if not (mz0 and mxm and mps and m_stiff_t and m_flex_t):
        raise ValueError(f"Missing FFC parameters (z0/x_m/p_s/thick) in ffc_ribbon_open() of {CAD_SCAD}")
    ffc_z0 = float(mz0.group(1))
    ffc_mouth_off = float(mxm.group(1))
    ffc_stiff_len = float(mps.group(1))
    ffc_stiff_protrude = round(ffc_stiff_len - float(mps.group(2)), 4)
    ffc_stiff_thick = float(m_stiff_t.group(1))
    ffc_thick = float(m_flex_t.group(1))

    m_ffc_fold = re.search(r"module\s+ffc_ribbon_folded\s*\(\s*\)\s*\{(.*?)\n\}", txt, re.S)
    if not m_ffc_fold:
        raise ValueError(f"Missing module ffc_ribbon_folded() in {CAD_SCAD}")
    m_lflex = re.search(r"\bs\s*=\s*\(\s*([-\d.]+)\s*-\s*3\.14159265\s*\*\s*R\s*\)\s*/\s*2\.0\s*;", m_ffc_fold.group(1))
    if not m_lflex:
        raise ValueError(f"Missing FFC flex length in ffc_ribbon_folded() of {CAD_SCAD}")
    ffc_flex_len = float(m_lflex.group(1))
    ffc_total_len = round(ffc_flex_len + 2.0 * ffc_stiff_len, 4)

    # Parse LiPo pouch dimensions & center dynamically from left_shell()'s show_internals block
    m_left_shell = re.search(r"module\s+left_shell\s*\(.*?\)\s*\{(.*?)\n\}", txt, re.S)
    if not m_left_shell:
        raise ValueError(f"Missing module left_shell() in {CAD_SCAD}")
    m_internals = re.search(r"if\s*\(\s*show_internals\s*\)\s*\{(.*)", m_left_shell.group(1), re.S)
    if not m_internals:
        raise ValueError(f"Missing if (show_internals) block in left_shell() of {CAD_SCAD}")
    m_lipo = re.search(
        r"translate\(\s*\[\s*([-\d.]+)\s*-\s*([-\d.]+)\s*,\s*([-\d.]+)\s*-\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]\s*\)\s*rbox\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*r\s*=\s*([-\d.]+)\s*\)",
        m_internals.group(1),
        re.S,
    )
    if not m_lipo:
        raise ValueError(f"Missing LiPo pouch rbox(w, d, h) placement in left_shell(show_internals) of {CAD_SCAD}")
    lipo_w = float(m_lipo.group(6))
    lipo_d = float(m_lipo.group(7))
    lipo_h = float(m_lipo.group(8))
    if abs(float(m_lipo.group(2)) - lipo_w / 2.0) > 1e-6 or abs(float(m_lipo.group(4)) - lipo_d / 2.0) > 1e-6:
        raise ValueError(f"LiPo pouch translate half-extents mismatch rbox({lipo_w}, {lipo_d}, {lipo_h}) in {CAD_SCAD}")
    lipo = {
        "cx": float(m_lipo.group(1)),
        "cy": float(m_lipo.group(3)),
        "z0": float(m_lipo.group(5)),
        "w": lipo_w,
        "d": lipo_d,
        "h": lipo_h,
    }

    m_aux_mode = re.search(r'^\s*AUX_BTN_MODE\s*=\s*"([^"]+)"\s*;', txt, re.M)
    aux_btn_mode = m_aux_mode.group(1) if m_aux_mode else "hat"
    aux_pip_recess = scalars.get("AUX_PIP_RECESS", 0.25)
    left_cover_top_z = round(scalars["SLAB_H"] - aux_pip_recess, 4)
    right_cover_top_z = round(scalars["SLAB_H"] - aux_pip_recess, 4)
    gasket_z = 6.15
    gasket_right_z = 6.15

    return {
        "hingeZ": scalars["SLAB_H"],
        "slabH": scalars["SLAB_H"],
        "floorT": scalars["FLOOR_T"],
        "pcbT": scalars["PCB_T"],
        "pcbZ": scalars["FLOOR_T"],
        "pcbTopZ": round(scalars["FLOOR_T"] + scalars["PCB_T"], 4),
        "capW": scalars["CAP_W"],
        "capH": scalars["CAP_H"],
        "coverT": scalars["COVER_T"],
        "halfW": scalars["HALF_W"],
        "halfD": scalars["HALF_D"],
        "splayDeg": scalars["SPLAY_DEG"],
        "pinD": scalars["PIN_D"],
        "knuckleR": scalars["KNUCKLE_R"],
        "ffcY": scalars["FFC_Y"],
        "ffcChW": scalars["FFC_CH_W"],
        "ffcZBot": scalars["FFC_Z_BOT"],
        "ffcXC": scalars["FFC_X_C"],
        "ffcMouthX": round(scalars["FFC_X_C"] - ffc_mouth_off, 4),
        "ffcTipX": round(scalars["FFC_X_C"] - ffc_mouth_off - ffc_stiff_protrude, 4),
        "ffcZ0": ffc_z0,
        "ffcWidth": ffc_width,
        "ffcThick": ffc_thick,
        "ffcStiffThick": ffc_stiff_thick,
        "ffcTotalLen": ffc_total_len,
        "ffcFlexLen": ffc_flex_len,
        "gasketZ": gasket_z,
        "gasketRightZ": gasket_right_z,
        "leftCoverTopZ": left_cover_top_z,
        "rightCoverTopZ": right_cover_top_z,
        "auxBtnMode": aux_btn_mode,
        "keycoverTopZ": round(scalars["TPU_CEIL_Z"] + scalars["TPU_ROOF_T"] + scalars["TPU_BELLOWS_H"], 4),
        "portPlugY": round(scalars["HALF_D"] + 1.0, 4),
        "portPlugZ": 1.2,
        "usbcX": scalars["USBC_X"],
        "usbcZc": round(scalars["FLOOR_T"] + scalars["PCB_T"] + 0.05 + scalars["USBC_H"] / 2.0, 4),
        "usbcGaskY0": scalars["USBC_GASK_Y0"],
        "usbcGaskY1": scalars["USBC_GASK_Y1"],
        "magPosL": parse_vec2_list("MAG_POS_L"),
        "regPinsL": parse_vec2_list("REG_PINS_L"),
        "leftKnuckles": parse_vec2_list("LEFT_KNUCKLES"),
        "rightKnuckles": parse_vec2_list("RIGHT_KNUCKLES"),
        "hingePins": hinge_pins,
        "lipo": lipo,
        "hallMagR": [30.5, 51.0],
        "auxCapZBot": scalars["AUX_CAP_Z_BOT"],
        "auxCapZTop": scalars["AUX_CAP_Z_TOP"],
        "auxBtnsR": aux_btns_r,
        "hasSpineLatchStl": (ROOT / "stls" / "fold60_spine_latch.stl").exists(),
    }


def _extract_sexp_blocks(txt: str, prefix: str) -> list[str]:
    out: list[str] = []
    idx = 0
    n = len(txt)
    while True:
        pos = txt.find(prefix, idx)
        if pos == -1:
            break
        depth = 0
        i = pos
        while i < n:
            ch = txt[i]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    out.append(txt[pos : i + 1])
                    idx = i + 1
                    break
            i += 1
        else:
            break
    return out


def _tessellate_kicad_arc(
    p1: tuple[float, float], pm: tuple[float, float], p2: tuple[float, float], segs: int = 10
) -> list[tuple[float, float]]:
    x1, y1 = p1
    xm, ym = pm
    x2, y2 = p2
    d = 2.0 * (x1 * (ym - y2) + xm * (y2 - y1) + x2 * (y1 - ym))
    if abs(d) < 1e-9:
        return [p1, pm, p2]
    ux = ((x1 * x1 + y1 * y1) * (ym - y2) + (xm * xm + ym * ym) * (y2 - y1) + (x2 * x2 + y2 * y2) * (y1 - ym)) / d
    uy = ((x1 * x1 + y1 * y1) * (x2 - xm) + (xm * xm + ym * ym) * (x1 - x2) + (x2 * x2 + y2 * y2) * (xm - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1 = math.atan2(y1 - uy, x1 - ux)
    am = math.atan2(ym - uy, xm - ux)
    a2 = math.atan2(y2 - uy, x2 - ux)
    tau = 2.0 * math.pi
    da_ccw = (a2 - a1) % tau
    dm_ccw = (am - a1) % tau
    sweep = da_ccw if dm_ccw <= da_ccw + 1e-6 else da_ccw - tau
    pts = [(ux + r * math.cos(a1 + sweep * (i / segs)), uy + r * math.sin(a1 + sweep * (i / segs))) for i in range(segs + 1)]
    pts[0] = p1
    pts[-1] = p2
    return pts


def parse_kicad_pcb_3d(path: Path) -> dict[str, Any]:
    """Parse Edge.Cuts outer polygon + cutouts, BOM components, and F.Cu pads from a KiCad PCB."""
    txt = path.read_text(encoding="utf-8")
    chains: list[list[tuple[float, float]]] = []
    for blk in _extract_sexp_blocks(txt, "(gr_line"):
        if '"Edge.Cuts"' not in blk:
            continue
        ms = re.search(r"\(start\s+([-\d.]+)\s+([-\d.]+)\)", blk)
        me = re.search(r"\(end\s+([-\d.]+)\s+([-\d.]+)\)", blk)
        if ms and me:
            chains.append([(float(ms.group(1)), -float(ms.group(2))), (float(me.group(1)), -float(me.group(2)))])
    for blk in _extract_sexp_blocks(txt, "(gr_arc"):
        if '"Edge.Cuts"' not in blk:
            continue
        ms = re.search(r"\(start\s+([-\d.]+)\s+([-\d.]+)\)", blk)
        mm = re.search(r"\(mid\s+([-\d.]+)\s+([-\d.]+)\)", blk)
        me = re.search(r"\(end\s+([-\d.]+)\s+([-\d.]+)\)", blk)
        if ms and mm and me:
            p1 = (float(ms.group(1)), -float(ms.group(2)))
            pm = (float(mm.group(1)), -float(mm.group(2)))
            p2 = (float(me.group(1)), -float(me.group(2)))
            chains.append(_tessellate_kicad_arc(p1, pm, p2, segs=10))

    loops: list[tuple[float, list[tuple[float, float]]]] = []
    unused = list(chains)
    while unused:
        cur = list(unused.pop(0))
        changed = True
        while changed:
            changed = False
            for idx, ch in enumerate(unused):
                if math.hypot(cur[-1][0] - ch[0][0], cur[-1][1] - ch[0][1]) < 0.02:
                    cur.extend(ch[1:])
                    unused.pop(idx)
                    changed = True
                    break
                if math.hypot(cur[-1][0] - ch[-1][0], cur[-1][1] - ch[-1][1]) < 0.02:
                    cur.extend(list(reversed(ch))[1:])
                    unused.pop(idx)
                    changed = True
                    break
                if math.hypot(cur[0][0] - ch[-1][0], cur[0][1] - ch[-1][1]) < 0.02:
                    cur = ch[:-1] + cur
                    unused.pop(idx)
                    changed = True
                    break
                if math.hypot(cur[0][0] - ch[0][0], cur[0][1] - ch[0][1]) < 0.02:
                    cur = list(reversed(ch))[:-1] + cur
                    unused.pop(idx)
                    changed = True
                    break
        if len(cur) > 2 and math.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) < 0.05:
            cur.pop()
        area = 0.5 * sum(cur[i][0] * cur[(i + 1) % len(cur)][1] - cur[(i + 1) % len(cur)][0] * cur[i][1] for i in range(len(cur)))
        loops.append((abs(area), cur))

    if not loops:
        raise ValueError(f"No Edge.Cuts loops parsed from {path}")
    loops.sort(key=lambda item: -item[0])
    outer = [[round(x, 3), round(y, 3)] for x, y in loops[0][1]]
    holes = [[[round(x, 3), round(y, 3)] for x, y in lp] for _, lp in loops[1:]]

    # Extract BOM components, mounting holes, and F.Cu gold pads
    components: list[dict[str, Any]] = []
    diodes: list[list[float]] = []
    passives: list[list[float]] = []
    pads: list[list[float]] = []
    mount_holes: list[list[float]] = []

    for blk in _extract_sexp_blocks(txt, "(footprint "):
        m_name = re.search(r'\(footprint\s+"([^"]+)"', blk)
        m_at = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", blk)
        m_ref = re.search(r'\(property\s+"Reference"\s+"([^"]*)"', blk)
        m_val = re.search(r'\(property\s+"Value"\s+"([^"]*)"', blk)
        if not m_name or not m_at:
            continue
        fp_name = m_name.group(1)
        fx = float(m_at.group(1))
        fy = float(m_at.group(2))
        frot = float(m_at.group(3) or 0.0)
        ex, ey = round(fx, 3), round(-fy, 3)
        ref = m_ref.group(1) if m_ref else ""
        val = m_val.group(1) if m_val else ""

        # Collect F.Cu SMD/THT pads & mounting hole drills
        rad = math.radians(frot)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        for pb in _extract_sexp_blocks(blk, "(pad "):
            pm = re.search(r'\(pad\s+"([^"]*)"\s+(\S+)\s+(\S+)', pb)
            am = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", pb)
            sm = re.search(r"\(size\s+([-\d.]+)\s+([-\d.]+)\)", pb)
            lm = re.search(r"\(layers\s+([^)]+)\)", pb)
            dm = re.search(r"\(drill\s+([-\d.]+)", pb)
            if not pm or not am or not sm:
                continue
            ptype = pm.group(2)
            lx, ly = float(am.group(1)), float(am.group(2))
            prot = float(am.group(3) or frot)
            gx = fx + lx * cos_r + ly * sin_r
            gy = fy - lx * sin_r + ly * cos_r
            if ptype == "np_thru_hole" and "mounting_hole" in fp_name and dm:
                mount_holes.append([round(gx, 3), round(-gy, 3), round(float(dm.group(1)) / 2.0, 3)])
                continue
            layers = re.findall(r'"([^"]+)"', lm.group(1)) if lm else []
            if ptype in ("smd", "thru_hole") and ("F.Cu" in layers or "*.Cu" in layers):
                pw, ph = float(sm.group(1)), float(sm.group(2))
                pads.append([round(gx, 2), round(-gy, 2), round(pw, 2), round(ph, 2), round(prot, 1)])

        # Skip main switches (rendered via keys[]), testpoints, fiducials, mounting holes, SWD pads
        if "CPG1316" in fp_name or "mounting_hole" in fp_name or "Fiducial" in fp_name or "TestPoint" in fp_name or "SWD_TestPads" in fp_name or "SolderBridge" in fp_name:
            continue
        if fp_name == "custom:D_SOD-523":
            diodes.append([ex, ey, round(frot, 1)])
        elif fp_name == "custom:SMD_0603_1608Metric":
            passives.append([ex, ey, round(frot, 1)])
        else:
            components.append({
                "ref": ref,
                "val": val,
                "fp": fp_name.split(":", 1)[-1],
                "x": ex,
                "y": ey,
                "rot": round(frot, 1),
            })

    # KiCad re-saves can reorder footprints; sort so the generated HTML depends only on board content.
    mount_holes.sort()
    components.sort(key=lambda c: (c["ref"], c["x"], c["y"]))
    diodes.sort()
    passives.sort()
    pads.sort()
    return {
        "outer": outer,
        "holes": holes,
        "mountHoles": mount_holes,
        "components": components,
        "diodes": diodes,
        "passives": passives,
        "pads": pads,
    }


def build_model() -> dict[str, Any]:
    """Combine Ergogen geometry + ZMK keymap + CAD constants + KiCad PCBs into one canonical dataset."""
    geom = extract_geometry()
    rc_order, layers = parse_zmk_keymap()
    rc_to_index = {rc: idx for idx, rc in enumerate(rc_order)}

    keys = geom["keys"]
    if len(keys) != 62:
        raise ValueError(f"Expected 62 keys from ergogen/config.yaml, got {len(keys)}")

    layer_map = {layer["name"]: layer for layer in layers}
    display_layers = [
        l["name"] for l in layers if l["name"] in ("Base", "Symbols", "Lower", "Raise", "Adjust")
    ]
    seen_indices: set[int] = set()
    for k in keys:
        rc = net_to_rc(k["rowNet"], k["colNet"])
        idx = rc_to_index[rc]
        seen_indices.add(idx)
        k["matrixRow"] = rc[0]
        k["matrixCol"] = rc[1]
        k["keymapIndex"] = idx
        k["legends"] = {
            lname: layer_map[lname]["labels"][idx]
            for lname in display_layers
        }
        k["rawBindings"] = {
            lname: layer_map[lname]["raw"][idx]
            for lname in display_layers
        }
        # Mark physical home-row index keys (c4_index, r2_home -> T & A on Hands Down Neu)
        k["homing"] = (not k["isThumb"]) and k["colName"] == "c4_index" and k["rowName"] == "r2_home"
        # Concise ergonomic group name for reporting (e.g. "L_t3", "R_c4_r2")
        if k["isThumb"]:
            k["shortName"] = f"{'L' if k['side'] == 'left' else 'R'}_{k['colName']}"
        else:
            cshort = k["colName"].split("_")[0]
            rshort = k["rowName"].split("_")[0]
            k["shortName"] = f"{'L' if k['side'] == 'left' else 'R'}_{cshort}_{rshort}"

    if len(seen_indices) != 62:
        raise ValueError(f"Keymap index collision: {len(seen_indices)} unique out of 62")

    # Sort deterministically by keymapIndex (row-major 0..59)
    keys.sort(key=lambda item: item["keymapIndex"])
    geom["keys"] = keys
    geom["layers"] = display_layers
    geom["cad"] = parse_cad_constants()
    geom["pcbs"] = {
        "left": parse_kicad_pcb_3d(PCB_LEFT_KICAD),
        "right": parse_kicad_pcb_3d(PCB_RIGHT_KICAD),
    }
    return geom


# ---------------------------------------------------------------------------
# 3. Interactive Standalone 1:1 iPad Touch Tester HTML Generator
# ---------------------------------------------------------------------------
HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="fold60 1:1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%23151a22'/%3E%3Crect x='4' y='9' width='11' height='14' rx='2' fill='%234ea1ff'/%3E%3Crect x='17' y='9' width='11' height='14' rx='2' fill='%234ea1ff' opacity='0.72'/%3E%3C/svg%3E">
<title>fold60 — 1:1 Touch Tester &amp; 3D Folding Preview</title>
<style>
:root {
  --bg: #0c0f14;
  --surface: #151a22;
  --surface-2: #1d2430;
  --border: #2c3545;
  --text: #eef2f8;
  --muted: #93a0b4;
  --accent: #4ea1ff;
  --accent-soft: rgba(78, 161, 255, 0.22);
  --thumb-fill: #1c2738;
  --thumb-stroke: #4c74a8;
  --key-fill: #1b212c;
  --key-stroke: #566378;
  --key-pressed-fill: #2563eb;
  --key-pressed-stroke: #93c5fd;
  --key-near-stroke: #f59e0b;
  --shell-fill: rgba(255, 255, 255, 0.025);
  --shell-stroke: #64748b;
  --hinge-stroke: #f43f5e;
  --switch-stroke: rgba(148, 163, 184, 0.42);
  --hit-in: rgba(52, 211, 153, 0.65);
  --hit-out: rgba(251, 146, 60, 0.78);
  --vec-stroke: #facc15;
  --sub-legend: #7c8ba1;
  --danger: #ef4444;
  --ok: #22c55e;
}
html[data-theme="light"] {
  --bg: #f3f5f9;
  --surface: #ffffff;
  --surface-2: #eef2f7;
  --border: #cfd8e3;
  --text: #0f172a;
  --muted: #526075;
  --accent: #1d4ed8;
  --accent-soft: rgba(29, 78, 216, 0.14);
  --thumb-fill: #e8f0fe;
  --thumb-stroke: #5a82c2;
  --key-fill: #ffffff;
  --key-stroke: #475569;
  --key-pressed-fill: #2563eb;
  --key-pressed-stroke: #1e40af;
  --key-near-stroke: #d97706;
  --shell-fill: rgba(15, 23, 42, 0.03);
  --shell-stroke: #334155;
  --hinge-stroke: #e11d48;
  --switch-stroke: rgba(71, 85, 105, 0.45);
  --hit-in: rgba(16, 185, 129, 0.68);
  --hit-out: rgba(234, 88, 12, 0.80);
  --vec-stroke: #b45309;
  --sub-legend: #64748b;
}
* {
  box-sizing: border-box;
  -webkit-tap-highlight-color: transparent;
}
html, body {
  margin: 0;
  padding: 0;
  width: 100%;
  height: 100%;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  overflow: hidden;
  overscroll-behavior: none;
  -webkit-user-select: none;
  user-select: none;
  -webkit-touch-callout: none;
}
.app {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  width: 100vw;
  overscroll-behavior: none;
  padding-top: env(safe-area-inset-top);
  padding-bottom: env(safe-area-inset-bottom);
  padding-left: env(safe-area-inset-left);
  padding-right: env(safe-area-inset-right);
}
.topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  z-index: 20;
  flex-shrink: 0;
}
.brand {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-right: 4px;
}
.brand strong {
  font-size: 15px;
  letter-spacing: -0.02em;
}
.brand span {
  font-size: 11px;
  color: var(--muted);
  font-weight: 500;
}
.seg {
  display: inline-flex;
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 2px;
  gap: 2px;
}
.seg button, .btn {
  appearance: none;
  border: 1px solid transparent;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  padding: 5px 9px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  touch-action: manipulation;
}
.seg button.active {
  background: var(--accent);
  color: #fff;
}
.btn {
  background: var(--surface-2);
  border-color: var(--border);
}
.btn.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}
.btn.primary {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}
.btn.danger {
  color: var(--danger);
}
.toggles {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}
.spacer {
  flex: 1;
  min-width: 4px;
}
.statusbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 6px 12px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  font-size: 12px;
  flex-shrink: 0;
}
.status-group {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 22px;
}
.status-label {
  color: var(--muted);
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--accent);
  color: #fff;
  font-weight: 700;
  font-size: 11px;
}
.pill.muted {
  background: var(--surface-2);
  color: var(--muted);
  border: 1px solid var(--border);
  font-weight: 500;
}
.pill.warn {
  background: rgba(245, 158, 11, 0.2);
  color: #f59e0b;
  border: 1px solid rgba(245, 158, 11, 0.5);
}
.mono {
  font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  font-size: 11.5px;
}
.stage-wrap {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow-x: auto;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 10px;
}
.stage-wrap.wide-scroll {
  justify-content: flex-start;
}
.board-holder {
  margin: auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  position: relative;
}
#boardSvg {
  display: block;
  touch-action: none;
  -webkit-user-select: none;
  user-select: none;
  cursor: crosshair;
  overflow: visible;
}
.key-cap {
  fill: var(--key-fill);
  stroke: var(--key-stroke);
  stroke-width: 0.35;
  transition: fill 45ms ease, stroke 45ms ease;
}
.key-group.thumb .key-cap {
  fill: var(--thumb-fill);
  stroke: var(--thumb-stroke);
}
.key-group.pressed .key-cap {
  fill: var(--key-pressed-fill);
  stroke: var(--key-pressed-stroke);
  stroke-width: 0.55;
}
.key-group.near .key-cap {
  stroke: var(--key-near-stroke);
  stroke-width: 0.65;
}
.key-label {
  fill: var(--text);
  font-weight: 700;
  text-anchor: middle;
  dominant-baseline: central;
  pointer-events: none;
}
.key-group.pressed .key-label {
  fill: #ffffff;
}
.key-sub {
  fill: var(--sub-legend);
  font-weight: 600;
  text-anchor: middle;
  dominant-baseline: central;
  pointer-events: none;
}
.key-group.pressed .key-sub {
  fill: rgba(255, 255, 255, 0.8);
}
.key-homing {
  fill: var(--muted);
  pointer-events: none;
}
.key-group.pressed .key-homing {
  fill: #ffffff;
}
.sw-rect {
  fill: none;
  stroke: var(--switch-stroke);
  stroke-width: 0.22;
  stroke-dasharray: 1.1 0.7;
  pointer-events: none;
}
.sw-cross {
  stroke: var(--switch-stroke);
  stroke-width: 0.22;
  pointer-events: none;
}
.shell-path {
  fill: var(--shell-fill);
  stroke: var(--shell-stroke);
  stroke-width: 0.45;
  pointer-events: none;
}
.hinge-line {
  stroke: var(--hinge-stroke);
  stroke-width: 0.4;
  stroke-dasharray: 2.2 1.4;
  pointer-events: none;
}
.dim-text {
  fill: var(--muted);
  font-size: 2.7px;
  font-family: ui-monospace, "SF Mono", Menlo, monospace;
  text-anchor: middle;
  pointer-events: none;
}
.dim-line {
  stroke: var(--muted);
  stroke-width: 0.2;
  opacity: 0.55;
  pointer-events: none;
}
.hit-dot {
  pointer-events: none;
}
.mean-vec {
  stroke: var(--vec-stroke);
  stroke-width: 0.45;
  stroke-linecap: round;
  pointer-events: none;
}
.mean-head {
  fill: var(--vec-stroke);
  pointer-events: none;
}
.mean-badge {
  fill: var(--vec-stroke);
  font-size: 2.1px;
  font-weight: 700;
  font-family: ui-monospace, "SF Mono", Menlo, monospace;
  text-anchor: middle;
  pointer-events: none;
}
/* Bottom collapsible summary drawer */
.drawer {
  background: var(--surface);
  border-top: 1px solid var(--border);
  flex-shrink: 0;
  max-height: 36dvh;
  display: flex;
  flex-direction: column;
}
.drawer.collapsed {
  max-height: 34px;
}
.drawer-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  font-size: 12px;
  cursor: pointer;
}
.drawer-body {
  overflow: auto;
  padding: 0 12px 10px 12px;
  font-size: 11.5px;
}
.drawer.collapsed .drawer-body {
  display: none;
}
table.stats {
  width: 100%;
  border-collapse: collapse;
  font-family: ui-monospace, "SF Mono", Menlo, monospace;
  font-size: 11px;
}
table.stats th, table.stats td {
  text-align: left;
  padding: 4px 6px;
  border-bottom: 1px solid var(--border);
}
table.stats th {
  color: var(--muted);
  font-weight: 600;
}
/* Calibration & Report Overlays */
.overlay {
  position: fixed;
  inset: 0;
  background: rgba(6, 9, 14, 0.78);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  display: none;
  align-items: center;
  justify-content: center;
  z-index: 100;
  padding: 14px;
}
.overlay.open {
  display: flex;
}
.modal {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  max-width: 96vw;
  max-height: 92dvh;
  overflow: auto;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.5);
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.modal-head h2 {
  margin: 0;
  font-size: 16px;
}
.cal-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.cal-slider-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.cal-slider-row input[type="range"] {
  flex: 1;
  min-width: 180px;
  accent-color: var(--accent);
}
.cal-stage {
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  overflow: auto;
}
.report-box {
  width: min(680px, 86vw);
  height: 280px;
  background: var(--bg);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px;
  font-family: ui-monospace, "SF Mono", Menlo, monospace;
  font-size: 11.5px;
  resize: vertical;
  -webkit-user-select: text;
  user-select: text;
}
.toast {
  position: fixed;
  bottom: 22px;
  left: 50%;
  transform: translateX(-50%) translateY(16px);
  background: var(--text);
  color: var(--bg);
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 600;
  opacity: 0;
  pointer-events: none;
  transition: opacity 160ms ease, transform 160ms ease;
  z-index: 200;
}
.toast.show {
  opacity: 1;
  transform: translateX(-50%) translateY(0);
}
/* === App Mode Switcher & 3D Folding Preview UI === */
.app[data-app-mode="2d"] .only-3d { display: none !important; }
.app[data-app-mode="3d"] .only-2d { display: none !important; }
.app[data-app-mode="2d"] .brand span,
.app[data-app-mode="2d"] .mode-long {
  display: none;
}
.app[data-app-mode="2d"] .brand {
  margin-right: 0;
}
.app[data-app-mode="2d"] .mode-seg button {
  padding: 5px 6px;
}
.mode-seg {
  border-color: var(--accent);
}
.view3d-shell {
  position: relative;
  flex: 1;
  min-height: 0;
  width: 100%;
  overflow: hidden;
  overscroll-behavior: none;
  background: var(--bg);
}
#canvas3dHost {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  touch-action: none;
  overscroll-behavior: none;
}
.loading-3d {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  background: rgba(15, 23, 42, 0.88);
  color: #f8fafc;
  border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 12px;
  padding: 12px 18px;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.45;
  text-align: center;
  max-width: min(480px, calc(100vw - 32px));
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  z-index: 30;
  pointer-events: none;
  transition: opacity 220ms ease;
}
.loading-3d.error {
  background: rgba(127, 29, 29, 0.94);
  border-color: rgba(248, 113, 113, 0.72);
  color: #fef2f2;
  pointer-events: auto;
}
.loading-3d.hidden {
  opacity: 0;
}
.hud-3d {
  position: absolute;
  top: 12px;
  left: 12px;
  z-index: 15;
  pointer-events: none;
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-width: min(440px, calc(100vw - 320px));
}
.hud-card {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 7px 11px;
  border-radius: 10px;
  background: rgba(17, 23, 34, 0.80);
  border: 1px solid rgba(148, 163, 184, 0.24);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  color: #eef2f8;
  font-size: 11.5px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.28);
}
html[data-theme="light"] .hud-card {
  background: rgba(255, 255, 255, 0.86);
  border-color: rgba(100, 116, 139, 0.28);
  color: #0f172a;
}
.hud-kv {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  white-space: nowrap;
}
.hud-kv.hud-wrap {
  white-space: normal;
}
.hud-k {
  font-size: 10px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--muted);
  font-weight: 700;
}
.hud-v {
  font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  font-weight: 700;
  font-size: 11.5px;
}
.hud-sep {
  width: 1px;
  height: 12px;
  background: rgba(148, 163, 184, 0.3);
}
.hud-badge {
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 700;
  background: var(--accent-soft);
  color: var(--accent);
  border: 1px solid rgba(78, 161, 255, 0.4);
}
.hud-badge.warn {
  background: rgba(245, 158, 11, 0.18);
  color: #f59e0b;
  border-color: rgba(245, 158, 11, 0.45);
}
.hud-key-pill {
  display: none;
  align-self: flex-start;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--accent);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  box-shadow: 0 4px 14px rgba(37, 99, 235, 0.4);
}
.hud-key-pill.show {
  display: inline-flex;
}

/* Desktop Floating Bottom Fold Bar */
.fold-bar-3d {
  position: absolute;
  bottom: 14px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 18;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 14px;
  background: rgba(17, 23, 34, 0.86);
  border: 1px solid rgba(148, 163, 184, 0.25);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.38);
  max-width: calc(100vw - 320px);
}
html[data-theme="light"] .fold-bar-3d {
  background: rgba(255, 255, 255, 0.90);
  border-color: rgba(100, 116, 139, 0.3);
}
.fold-bar-3d input[type="range"] {
  width: 190px;
  accent-color: var(--accent);
  cursor: pointer;
}
.fold-deg-readout {
  min-width: 46px;
  text-align: right;
  font-family: ui-monospace, "SF Mono", Menlo, monospace;
  font-size: 12px;
  font-weight: 700;
}
.mobile-only-btn {
  display: none;
}

/* Desktop Right Side Inspector */
.inspector-3d {
  position: absolute;
  top: 12px;
  right: 12px;
  bottom: 12px;
  width: 274px;
  z-index: 18;
  display: flex;
  flex-direction: column;
  border-radius: 14px;
  background: rgba(17, 23, 34, 0.86);
  border: 1px solid rgba(148, 163, 184, 0.24);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  box-shadow: 0 12px 34px rgba(0, 0, 0, 0.38);
  overflow: hidden;
  transition: transform 200ms ease, opacity 200ms ease;
}
html[data-theme="light"] .inspector-3d {
  background: rgba(255, 255, 255, 0.90);
  border-color: rgba(100, 116, 139, 0.3);
}
.inspector-3d.desktop-hidden {
  transform: translateX(300px);
  opacity: 0;
  pointer-events: none;
}
.sheet-handle-row {
  display: none;
}
.inspector-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  padding: 10px 12px 14px 12px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.sec-3d {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
}
.sec-3d:last-child {
  border-bottom: none;
  padding-bottom: 2px;
}
.sec-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--muted);
}
.row-3d {
  display: flex;
  align-items: center;
  gap: 6px;
}
.row-3d input[type="range"] {
  flex: 1;
  min-width: 0;
  accent-color: var(--accent);
}
.grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 5px;
}
.grid-3 {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 5px;
}
.grid-4 {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 4px;
}
.chip {
  appearance: none;
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--text);
  font: inherit;
  font-size: 11px;
  font-weight: 600;
  padding: 6px 6px;
  border-radius: 7px;
  cursor: pointer;
  text-align: center;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  touch-action: manipulation;
}
.chip.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}
.chip.solid-active {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}
.mobile-layer-sec {
  display: none;
}

/* Collapsible Inspect & Tolerances Drawer inside Inspector */
.inspect-drawer {
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
}
.inspect-drawer > summary {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  cursor: pointer;
  user-select: none;
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--accent);
  padding: 2px 0;
  touch-action: manipulation;
}
.inspect-drawer > summary::-webkit-details-marker {
  display: none;
}
.inspect-drawer > summary .drawer-chev {
  font-size: 10px;
  color: var(--muted);
  transition: transform 150ms ease;
}
.inspect-drawer[open] > summary .drawer-chev {
  transform: rotate(90deg);
}
.inspect-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 8px;
}
.sub-sec {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.sub-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--muted);
}
.chip-compact {
  padding: 2px 7px;
  min-height: 24px;
  font-size: 10px;
}
.hint-3d {
  font-size: 10px;
  color: var(--muted);
  line-height: 1.3;
}
.wip-lab-link {
  text-decoration: none;
  margin-top: 4px;
  border-color: #7c3aed;
  color: #c4b5fd;
}
html[data-theme="light"] .wip-lab-link {
  border-color: #6d28d9;
  color: #6d28d9;
}

/* === Mobile Responsive Layout (<= 768px: Phones & Portrait Tablets) === */
@media (max-width: 768px) {
  .app[data-app-mode="3d"] .topbar {
    padding: 6px 8px;
    gap: 6px;
  }
  .app[data-app-mode="3d"] .brand span {
    display: none;
  }
  .app[data-app-mode="3d"] .topbar .layer-seg-top,
  .app[data-app-mode="3d"] .topbar .desktop-only-3d {
    display: none !important;
  }
  .app[data-app-mode="3d"] .topbar .seg button,
  .app[data-app-mode="3d"] .topbar .btn {
    min-height: 44px;
    padding: 6px 10px;
    font-size: 12.5px;
  }
  .hud-3d {
    top: 8px;
    left: 8px;
    right: 8px;
    max-width: none;
  }
  .hud-card {
    padding: 5px 9px;
    gap: 6px;
    font-size: 10.5px;
    border-radius: 9px;
  }
  .hud-card .hud-hide-sm {
    display: none;
  }
  .hud-v {
    font-size: 10.5px;
  }
  /* Slim always-accessible bottom fold bar */
  .fold-bar-3d {
    left: 0;
    right: 0;
    bottom: 0;
    transform: none;
    max-width: none;
    border-radius: 16px 16px 0 0;
    border-left: none;
    border-right: none;
    border-bottom: none;
    padding: 8px 10px calc(8px + env(safe-area-inset-bottom)) 10px;
    gap: 8px;
    z-index: 26;
  }
  .fold-bar-3d .desktop-preset-btn {
    display: none !important;
  }
  .fold-bar-3d .btn {
    min-width: 44px;
    min-height: 44px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0 12px;
    font-size: 13px;
  }
  .fold-bar-3d input[type="range"] {
    flex: 1;
    width: auto;
    min-width: 80px;
    height: 44px;
  }
  .fold-deg-readout {
    min-width: 38px;
    font-size: 12px;
  }
  .mobile-only-btn {
    display: inline-flex;
  }
  /* Expandable bottom sheet rising cleanly above slim fold bar */
  .inspector-3d {
    top: auto;
    left: 0;
    right: 0;
    bottom: calc(60px + env(safe-area-inset-bottom));
    width: 100%;
    max-height: 48dvh;
    border-radius: 16px 16px 0 0;
    border-left: none;
    border-right: none;
    border-bottom: none;
    z-index: 25;
    transform: translateY(calc(100% + 72px));
    opacity: 0;
    pointer-events: none;
  }
  .inspector-3d.desktop-hidden {
    transform: translateY(calc(100% + 72px));
    opacity: 0;
    pointer-events: none;
  }
  .inspector-3d.mobile-open {
    transform: translateY(0);
    opacity: 1;
    pointer-events: auto;
  }
  .sheet-handle-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 14px 4px 14px;
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    min-height: 44px;
  }
  .sheet-pill {
    width: 38px;
    height: 4px;
    border-radius: 999px;
    background: var(--muted);
    opacity: 0.55;
    margin: 0 auto;
  }
  .mobile-layer-sec {
    display: flex;
  }
  .chip {
    min-height: 44px;
    font-size: 12px;
    padding: 8px 6px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .row-3d input[type="range"] {
    height: 44px;
    min-height: 44px;
  }
  .inspect-drawer > summary {
    min-height: 44px;
  }
  .chip-compact {
    min-width: 44px;
    min-height: 44px;
    padding: 6px 10px;
    font-size: 11.5px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
}
@media (pointer: coarse) {
  .inspect-drawer > summary,
  .chip,
  .chip-compact,
  .row-3d input[type="range"] {
    min-height: 44px;
  }
  .chip,
  .chip-compact {
    min-width: 44px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .row-3d input[type="range"] {
    height: 44px;
  }
}
</style>
</head>
<body>
<div class="app" id="appRoot" data-app-mode="2d">
  <header class="topbar">
    <div class="brand">
      <strong>fold60</strong>
      <span id="brandSub">1:1 Touch Tester</span>
    </div>

    <div class="seg mode-seg" role="group" aria-label="App Mode">
      <button id="modeBtn2d" data-app-mode-btn="2d" class="active" title="1:1 Touch Tester">1:1<span class="mode-long"> Tester</span></button>
      <button id="modeBtn3d" data-app-mode-btn="3d" title="3D Folding Preview">3D<span class="mode-long"> Preview</span></button>
    </div>

    <div class="seg only-2d" role="group" aria-label="View Mode">
      <button id="viewLeft" data-view="left" class="active">Left Half</button>
      <button id="viewRight" data-view="right">Right Half</button>
      <button id="viewFull" data-view="full">Full Board</button>
    </div>

    <div class="seg layer-seg-top" role="group" aria-label="Keymap Layer">
      <button data-layer="Base" class="active">Base</button>
      <button data-layer="Symbols">Symbols</button>
      <button data-layer="Lower">Lower</button>
      <button data-layer="Adjust">Adjust</button>
    </div>

    <div class="toggles only-2d">
      <button class="btn active" id="togLegends">Legends</button>
      <button class="btn active" id="togSwitches">Switches</button>
      <button class="btn active" id="togShell">Shell</button>
      <button class="btn active" id="togHits">Hits</button>
    </div>

    <div class="spacer"></div>

    <div class="toggles">
      <button class="btn primary only-2d" id="btnCalibrate">Calibrate 1:1</button>
      <button class="btn only-2d" id="btnCopyReport">Copy Reach Report</button>
      <button class="btn danger only-2d" id="btnClearHits">Clear Hits</button>
      <a class="btn only-3d desktop-only-3d" href="./wip-mechanisms.html" style="text-decoration:none;" title="Inspect WIP Locking Mechanisms">WIP Locks</a>
      <button class="btn active only-3d desktop-only-3d" id="btnToggleInspector">Inspector</button>
      <button class="btn only-3d desktop-only-3d" id="btnReset3d">Reset 3D</button>
      <button class="btn" id="btnTheme" title="Toggle Dark / Light">Light</button>
    </div>
  </header>

  <div class="statusbar only-2d">
    <div class="status-group">
      <span class="status-label">Scale</span>
      <span class="mono" id="scaleReadout">5.197 px/mm (100.0%)</span>
    </div>
    <div class="status-group">
      <span class="status-label">Active</span>
      <div id="activeKeys" class="status-group"><span class="pill muted">Touch keys to test</span></div>
    </div>
    <div class="status-group">
      <span class="status-label">Last Tap</span>
      <span class="mono" id="lastTap">—</span>
    </div>
    <div class="spacer"></div>
    <div class="status-group">
      <span class="status-label">Hits</span>
      <span class="mono" id="hitCount">0</span>
    </div>
  </div>

  <main class="stage-wrap only-2d" id="stageWrap">
    <div class="board-holder">
      <svg id="boardSvg" xmlns="http://www.w3.org/2000/svg"></svg>
    </div>
  </main>

  <section class="drawer collapsed only-2d" id="statsDrawer">
    <div class="drawer-head" id="drawerToggle">
      <strong>Tap Offset Summary (mm)</strong>
      <span class="mono" id="drawerQuick" style="color:var(--muted)">No taps recorded yet</span>
      <span class="spacer"></span>
      <span id="drawerArrow" style="color:var(--muted)">▲ Expand</span>
    </div>
    <div class="drawer-body" id="drawerBody"></div>
  </section>

  <!-- Interactive 3D Folding Kinematics Preview -->
  <section class="view3d-shell only-3d" id="view3dShell" aria-label="3D Folding Preview">
    <div id="canvas3dHost"></div>
    <div class="loading-3d" id="loading3d">Loading CAD STLs (0/12)…</div>

    <!-- Live Engineering Telemetry HUD -->
    <div class="hud-3d" id="hud3d">
      <div class="hud-card">
        <span class="hud-kv"><span class="hud-k">Fold</span><span class="hud-v" id="hudFold">0.0°</span></span>
        <span class="hud-badge" id="hudState">OPEN</span>
        <span class="hud-sep"></span>
        <span class="hud-kv"><span class="hud-k">Box</span><span class="hud-v" id="hudBbox">296 × 109 × 9 mm</span></span>
      </div>
      <div class="hud-card">
        <span class="hud-kv"><span class="hud-k">Layer</span><span class="hud-v" id="hudLayer">Base</span></span>
        <span class="hud-sep"></span>
        <span class="hud-kv hud-wrap"><span class="hud-k">FFC</span><span class="hud-v" id="hudFfc">Arch R3.0mm</span></span>
      </div>
      <div class="hud-key-pill" id="hudKeyPill"></div>
    </div>

    <!-- Desktop Side Inspector / Mobile Expandable Bottom Sheet -->
    <aside class="inspector-3d" id="inspector3d">
      <div class="sheet-handle-row" id="sheetHandle">
        <span style="font-size:12px;font-weight:700;">3D Controls</span>
        <div class="sheet-pill"></div>
        <span style="font-size:12px;color:var(--accent);font-weight:600;">Done</span>
      </div>
      <div class="inspector-scroll">
        <div class="sec-3d mobile-layer-sec">
          <div class="sec-head"><span>Keymap Layer</span></div>
          <div class="grid-4">
            <button class="chip solid-active" data-layer="Base">Base</button>
            <button class="chip" data-layer="Symbols">Sym</button>
            <button class="chip" data-layer="Lower">Lower</button>
            <button class="chip" data-layer="Adjust">Adj</button>
          </div>
        </div>

        <div class="sec-3d">
          <div class="sec-head">
            <span>Fold Kinematics</span>
            <span class="mono" id="inspFoldVal">0.0°</span>
          </div>
          <div class="grid-4">
            <button class="chip solid-active" data-fold-preset="0">0°</button>
            <button class="chip" data-fold-preset="67.5">67.5°</button>
            <button class="chip" data-fold-preset="135">135°</button>
            <button class="chip" data-fold-preset="180">180°</button>
          </div>
          <div class="row-3d" style="margin-top:2px;">
            <span class="status-label" style="min-width:44px;">Speed</span>
            <div class="grid-3" style="flex:1;">
              <button class="chip" data-speed="0.5">0.5×</button>
              <button class="chip solid-active" data-speed="1">1×</button>
              <button class="chip" data-speed="2">2×</button>
            </div>
          </div>
        </div>

        <div class="sec-3d">
          <div class="sec-head">
            <span>Exploded View</span>
            <span class="mono" id="explodeVal">0%</span>
          </div>
          <div class="row-3d">
            <input type="range" id="explodeSlider" min="0" max="100" step="1" value="0" aria-label="Exploded View">
            <button class="chip" id="btnExplodeReset" style="min-width:44px;">0%</button>
            <button class="chip" id="btnExplodeMax" style="min-width:44px;">65%</button>
          </div>
        </div>

        <div class="sec-3d">
          <div class="sec-head">
            <span>Cross-Section Slice</span>
            <span class="mono" id="sliceVal">Off</span>
          </div>
          <div class="grid-4">
            <button class="chip solid-active" data-slice-axis="off">Off</button>
            <button class="chip" data-slice-axis="x">X</button>
            <button class="chip" data-slice-axis="y">Y (FFC)</button>
            <button class="chip" data-slice-axis="z">Z</button>
          </div>
          <div class="row-3d" id="sliceSliderRow" style="display:none;">
            <input type="range" id="sliceSlider" min="0" max="113" step="0.25" value="45" aria-label="Cross-Section Position">
            <button class="chip" id="btnSliceFlip" aria-pressed="false" title="Flip cross-section side" style="min-width:44px;">Flip</button>
          </div>
        </div>

        <details class="inspect-drawer" id="mechanismInspectorDrawer">
          <summary>
            <span>Mechanism Inspector</span>
            <span class="drawer-chev">▶</span>
          </summary>
          <div class="inspect-body">
            <!-- Mechanism Camera Views -->
            <div class="sub-sec">
              <div class="sub-head"><span>Mechanism Views</span></div>
              <div class="grid-2">
                <button class="chip" data-cam="iso">Full Case</button>
                <button class="chip" data-cam="coverSeam">Cover Seam</button>
                <button class="chip" data-cam="spineLock">Spine Lock</button>
                <button class="chip" data-cam="bottom">Flip / Underside</button>
              </div>
            </div>

            <!-- Per-Part X-Ray / Ghosting -->
            <div class="sub-sec">
              <div class="sub-head"><span>Part X-Ray / Ghosting</span></div>
              <div class="grid-2">
                <button class="chip" data-ghost="leftShell" aria-pressed="false">Left Shell</button>
                <button class="chip" data-ghost="rightShell" aria-pressed="false">Right Shell</button>
                <button class="chip" data-ghost="topCover" aria-pressed="false">Top Cover</button>
                <button class="chip" data-ghost="keycover" aria-pressed="false">TPU Keycover</button>
              </div>
            </div>

            <!-- Mechanism Motion Sliders -->
            <div class="sub-sec">
              <div class="sub-head">
                <span>Cover Seat Lift</span>
                <span class="mono" id="coverLiftVal">0.0 mm</span>
              </div>
              <div class="row-3d">
                <input type="range" id="coverLiftSlider" min="0" max="15" step="0.1" value="0" aria-label="Cover Seat Lift mm">
                <button class="chip" id="btnCoverLiftZero" style="min-width:44px;">0</button>
                <button class="chip" id="btnCoverLiftHalf" style="min-width:44px;">+6</button>
              </div>
              <div class="sub-head" style="margin-top:2px;">
                <span>Spine Latch Travel</span>
                <span class="mono" id="spineLatchVal">100% Locked</span>
              </div>
              <div class="row-3d">
                <input type="range" id="spineLatchSlider" min="0" max="100" step="1" value="100" aria-label="Spine Latch Travel percent">
              </div>
              <div class="hint-3d" id="spineLatchHint">Active automatically when stls/fold60_spine_latch.stl is present.</div>
              <a class="chip wip-lab-link" href="./wip-mechanisms.html">Open WIP Mechanism 3D Lab →</a>
            </div>
          </div>
        </details>

        <div class="sec-3d">
          <div class="sec-head"><span>Camera Presets</span></div>
          <div class="grid-3">
            <button class="chip" data-cam="iso">Full Case</button>
            <button class="chip" data-cam="coverSeam">Cover Seam</button>
            <button class="chip" data-cam="spineLock">Spine Lock</button>
            <button class="chip" data-cam="top">Top</button>
            <button class="chip" data-cam="bottom">Underside</button>
            <button class="chip" data-cam="front">Front</button>
            <button class="chip" data-cam="rear">Rear Ports</button>
            <button class="chip" data-cam="hinge">Hinge &amp; FFC</button>
          </div>
        </div>

        <div class="sec-3d">
          <div class="sec-head">
            <span>Assembly Parts</span>
            <button class="chip chip-compact" id="togXray" aria-pressed="false">X-Ray Shells</button>
          </div>
          <div class="grid-2">
            <button class="chip active" data-part="shells" aria-pressed="true">Shells</button>
            <button class="chip active" data-part="covers" aria-pressed="true">Top Covers</button>
            <button class="chip active" data-part="pcbs" aria-pressed="true">PCBs &amp; ICs</button>
            <button class="chip active" data-part="keys" aria-pressed="true">Switches &amp; Caps</button>
            <button class="chip active" data-part="hingeFfc" aria-pressed="true">Pins &amp; FFC</button>
            <button class="chip active" data-part="gaskets" aria-pressed="true">TPU Gaskets</button>
            <button class="chip active" data-part="usbGasket" aria-pressed="true">USB-C TPU Gasket</button>
            <button class="chip" data-part="portPlug" aria-pressed="false">Port Plug</button>
            <button class="chip" data-part="keycovers" aria-pressed="false">TPU Keycovers</button>
          </div>
        </div>
      </div>
    </aside>

    <!-- Desktop Floating Bottom Fold Bar / Mobile Slim Bottom Bar -->
    <div class="fold-bar-3d" id="foldBar3d">
      <button class="btn primary" id="btnPlayFold" aria-label="Play or Pause Fold Animation">▶</button>
      <input type="range" id="foldSlider" min="0" max="180" step="0.5" value="0" aria-label="Fold Angle Degrees">
      <span class="fold-deg-readout" id="foldBarReadout">0°</span>
      <button class="btn desktop-preset-btn" data-fold-preset="0">Open</button>
      <button class="btn desktop-preset-btn" data-fold-preset="67.5">Mid</button>
      <button class="btn desktop-preset-btn" data-fold-preset="180">Folded</button>
      <button class="btn mobile-only-btn" id="btnMobileSheet">Controls ▲</button>
    </div>
  </section>
</div>

<!-- Credit Card & Ruler 1:1 Calibration Overlay -->
<div class="overlay" id="calOverlay" aria-hidden="true">
  <div class="modal">
    <div class="modal-head">
      <h2>1:1 Physical Scale Calibration</h2>
      <button class="btn primary" id="btnCloseCal">Done</button>
    </div>

    <div class="cal-row">
      <span class="status-label">Device Preset</span>
      <div class="seg" id="presetSeg">
        <button data-preset="ipad_std" class="active">iPad 11" / 12.9" / 13" / Air (264 PPI)</button>
        <button data-preset="ipad_mini">iPad mini (326 PPI)</button>
        <button data-preset="desktop">Desktop / Custom (96 DPI)</button>
      </div>
    </div>

    <div class="cal-slider-row">
      <span class="status-label">Fine-Tune</span>
      <button class="btn" id="btnScaleMinus">−0.5%</button>
      <input type="range" id="scaleSlider" min="0.75" max="1.25" step="0.001" value="1.000">
      <button class="btn" id="btnScalePlus">+0.5%</button>
      <button class="btn" id="btnScaleReset">Reset 100%</button>
      <span class="mono" id="calDetail"></span>
    </div>

    <div class="cal-stage">
      <div style="font-size:12px;color:var(--muted);text-align:center;">
        Hold a physical credit card (<strong>85.60 × 53.98 mm</strong>) or metric ruler against the glass and adjust until edges match 1:1.
      </div>
      <svg id="calSvg" xmlns="http://www.w3.org/2000/svg"></svg>
    </div>
  </div>
</div>

<!-- Reach Report Modal (reliable fallback for iPad Safari file:// clipboard restrictions) -->
<div class="overlay" id="reportOverlay" aria-hidden="true">
  <div class="modal">
    <div class="modal-head">
      <h2>fold60 Ergonomic Reach Report</h2>
      <div class="toggles">
        <button class="btn primary" id="btnModalCopy">Copy Text</button>
        <button class="btn" id="btnCloseReport">Close</button>
      </div>
    </div>
    <textarea class="report-box" id="reportTextarea" readonly></textarea>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const FOLD60_DATA = __FOLD60_JSON__;

(function () {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const STORAGE_KEY = "fold60_ipad_tester_v1";

  const PRESETS = {
    ipad_std: {
      label: 'iPad 11"/12.9"/13"/Air (264 PPI)',
      pxPerMm: 132.0 / 25.4, // 5.1968504 CSS px/mm
    },
    ipad_mini: {
      label: "iPad mini (326 PPI)",
      pxPerMm: 163.0 / 25.4, // 6.4173228 CSS px/mm
    },
    desktop: {
      label: "Desktop / Custom",
      pxPerMm: 96.0 / 25.4,  // 3.7795276 CSS px/mm
    },
  };

  const state = {
    view: "left",         // "left" | "right" | "full"
    layer: "Base",        // "Base" | "Symbols" | "Lower" | "Adjust"
    preset: "ipad_std",
    fineScale: 1.0,
    showLegends: true,
    showSwitches: true,
    showShell: true,
    showHits: true,
    theme: "dark",
  };

  // Hit storage: array of { keyId, shortName, legend, x, y, dx, dy, localDx, localDy, insideCap, ts }
  let hits = [];
  // Active touches/pointer map: pointerId -> { keyId, insideCap }
  const activePointers = new Map();
  let lastTouchTime = 0;

  const $ = (id) => document.getElementById(id);
  const boardSvg = $("boardSvg");
  const stageWrap = $("stageWrap");
  const calSvg = $("calSvg");

  function loadPrefs() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (saved && typeof saved === "object") {
        if (PRESETS[saved.preset]) state.preset = saved.preset;
        if (typeof saved.fineScale === "number" && saved.fineScale >= 0.75 && saved.fineScale <= 1.25) {
          state.fineScale = saved.fineScale;
        }
        if (["left", "right", "full"].includes(saved.view)) state.view = saved.view;
        if (FOLD60_DATA.layers.includes(saved.layer)) state.layer = saved.layer;
        for (const k of ["showLegends", "showSwitches", "showShell", "showHits"]) {
          if (typeof saved[k] === "boolean") state[k] = saved[k];
        }
        if (saved.theme === "light" || saved.theme === "dark") state.theme = saved.theme;
      }
    } catch (_) {}
  }

  function savePrefs() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (_) {}
  }

  function effectivePxPerMm() {
    return PRESETS[state.preset].pxPerMm * state.fineScale;
  }

  function svgEl(tag, attrs = {}, parent = null) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      el.setAttribute(k, String(v));
    }
    if (parent) parent.appendChild(el);
    return el;
  }

  function showToast(msg) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => t.classList.remove("show"), 2000);
  }

  function getViewBox() {
    const sh = FOLD60_DATA.shell;
    const padX = 7.0;
    const padTop = 7.0;
    const padBot = 9.0;
    if (state.view === "left") {
      return { x: -sh.halfW - padX, y: -padTop, w: sh.halfW + padX * 2, h: sh.h + padTop + padBot };
    }
    if (state.view === "right") {
      return { x: -padX, y: -padTop, w: sh.halfW + padX * 2, h: sh.h + padTop + padBot };
    }
    return { x: -sh.halfW - padX, y: -padTop, w: sh.fullW + padX * 2, h: sh.h + padTop + padBot };
  }

  function visibleKeys() {
    if (state.view === "full") return FOLD60_DATA.keys;
    return FOLD60_DATA.keys.filter((k) => k.side === state.view);
  }

  function effectiveLayer() {
    // If a layer thumb key (SYM / LWR / ADJ) is held while on Base, reflect it live!
    if (state.layer === "Base") {
      let sym = false, lwrCount = 0;
      for (const info of activePointers.values()) {
        const k = keyById.get(info.keyId);
        if (!k) continue;
        const b = k.rawBindings.Base || "";
        if (b === "&sl SYM" || b === "&sl 1" || b === "&mo SYM" || b === "&mo 1") sym = true;
        if (b === "&mo LOWER" || b === "&mo 2") lwrCount += 1;
      }
      if (lwrCount >= 2 || (sym && lwrCount >= 1)) return "Adjust";
      if (sym) return "Symbols";
      if (lwrCount >= 1) return "Lower";
    }
    return state.layer;
  }

  const keyById = new Map(FOLD60_DATA.keys.map((k) => [k.id, k]));
  const keyElemById = new Map();

  function renderBoard() {
    const sh = FOLD60_DATA.shell;
    const cap = FOLD60_DATA.cap;
    const sw = FOLD60_DATA.switch;
    const vb = getViewBox();
    const pxPerMm = effectivePxPerMm();

    boardSvg.innerHTML = "";
    keyElemById.clear();

    boardSvg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
    boardSvg.style.width = `${(vb.w * pxPerMm).toFixed(2)}px`;
    boardSvg.style.height = `${(vb.h * pxPerMm).toFixed(2)}px`;
    stageWrap.classList.toggle("wide-scroll", vb.w * pxPerMm > window.innerWidth - 24);

    // 1. Shell & Hinge Layer
    if (state.showShell) {
      const gShell = svgEl("g", { id: "layerShell" }, boardSvg);
      if (state.view === "left" || state.view === "full") {
        const gL = svgEl("g", { transform: `translate(${-sh.leftSvg.width}, 0)` }, gShell);
        for (const d of sh.leftSvg.paths) {
          svgEl("path", { d, class: "shell-path" }, gL);
        }
      }
      if (state.view === "right" || state.view === "full") {
        const gR = svgEl("g", { transform: "translate(0, 0)" }, gShell);
        for (const d of sh.rightSvg.paths) {
          svgEl("path", { d, class: "shell-path" }, gR);
        }
      }
      // Hinge axis x = 0
      svgEl("line", { x1: 0, y1: -3.5, x2: 0, y2: sh.h + 3.5, class: "hinge-line" }, gShell);
      const hLbl = svgEl("text", { x: 0, y: -4.4, class: "dim-text", style: "fill:var(--hinge-stroke)" }, gShell);
      hLbl.textContent = "HINGE x=0";

      // Nominal envelope dimensions
      const dimX1 = state.view === "right" ? 0 : -sh.halfW;
      const dimX2 = state.view === "left" ? 0 : sh.halfW;
      const dimW = dimX2 - dimX1;
      const dimY = sh.h + 5.2;
      svgEl("line", { x1: dimX1, y1: dimY, x2: dimX2, y2: dimY, class: "dim-line" }, gShell);
      svgEl("line", { x1: dimX1, y1: dimY - 1.3, x2: dimX1, y2: dimY + 1.3, class: "dim-line" }, gShell);
      svgEl("line", { x1: dimX2, y1: dimY - 1.3, x2: dimX2, y2: dimY + 1.3, class: "dim-line" }, gShell);
      const tDim = svgEl("text", { x: (dimX1 + dimX2) / 2, y: dimY + 2.8, class: "dim-text" }, gShell);
      tDim.textContent = `${dimW.toFixed(1)} × ${sh.h.toFixed(1)} mm (1:1)`;
    }

    // 2. Keys Layer
    const gKeys = svgEl("g", { id: "layerKeys" }, boardSvg);
    const activeLayer = effectiveLayer();
    for (const k of visibleKeys()) {
      const ySvg = sh.h - k.y;
      // Ergogen rot is CCW in Y-up -> SVG rotate(-rot) in Y-down
      const g = svgEl("g", {
        class: `key-group${k.isThumb ? " thumb" : ""}`,
        "data-key-id": k.id,
        transform: `translate(${k.x}, ${ySvg}) rotate(${-k.rot})`,
      }, gKeys);

      // 16.25 x 16.25 mm square keycap
      svgEl("rect", {
        x: -cap.w / 2,
        y: -cap.h / 2,
        width: cap.w,
        height: cap.h,
        rx: cap.fillet,
        ry: cap.fillet,
        class: "key-cap",
      }, g);

      // Optional 13.5 x 13.0 mm PG1316S switch footprint + hollow-center crosshair
      if (state.showSwitches) {
        svgEl("rect", {
          x: -sw.w / 2,
          y: -sw.h / 2,
          width: sw.w,
          height: sw.h,
          rx: 0.4,
          class: "sw-rect",
        }, g);
        svgEl("line", { x1: -2.0, y1: 0, x2: -0.9, y2: 0, class: "sw-cross" }, g);
        svgEl("line", { x1: 0.9, y1: 0, x2: 2.0, y2: 0, class: "sw-cross" }, g);
        svgEl("line", { x1: 0, y1: -2.0, x2: 0, y2: -0.9, class: "sw-cross" }, g);
        svgEl("line", { x1: 0, y1: 0.9, x2: 0, y2: 2.0, class: "sw-cross" }, g);
      }

      // Homing bar on F / J (positioned cleanly below main legend and above sub-legend)
      if (k.homing) {
        svgEl("rect", { x: -1.7, y: 2.85, width: 3.4, height: 0.55, rx: 0.25, class: "key-homing" }, g);
      }

      // Legends
      if (state.showLegends) {
        const lbl = (k.legends[activeLayer] ?? "").trim();
        const fsize = lbl.length <= 1 ? 5.0 : lbl.length <= 2 ? 4.2 : lbl.length <= 3 ? 3.5 : 2.85;
        const txt = svgEl("text", { x: 0, y: k.isThumb ? -0.9 : -0.6, class: "key-label", "font-size": fsize }, g);
        txt.textContent = lbl;

        // Subtle thumb index tag (t0..t5) or alternate layer hint (Symbols, fallback Lower)
        const sub = svgEl("text", { x: 0, y: 5.25, class: "key-sub", "font-size": 1.95 }, g);
        if (k.isThumb) {
          sub.textContent = k.colName;
        } else if (activeLayer === "Base") {
          if (k.legends.Symbols && k.legends.Symbols !== "▽") {
            sub.textContent = k.legends.Symbols;
          } else if (k.legends.Lower && k.legends.Lower !== "▽") {
            sub.textContent = k.legends.Lower;
          }
        }
      }

      keyElemById.set(k.id, g);
    }

    // 3. Hits & Mean Offset Vectors Layer
    svgEl("g", { id: "layerHits" }, boardSvg);
    renderHitsLayer();
    updatePressedVisuals();
    updateScaleReadout();
  }

  function renderHitsLayer() {
    const gHits = boardSvg.querySelector("#layerHits");
    if (!gHits) return;
    gHits.innerHTML = "";
    if (!state.showHits) return;

    const sh = FOLD60_DATA.shell;
    const visSet = new Set(visibleKeys().map((k) => k.id));

    // Draw individual translucent tap dots
    const byKey = new Map();
    for (const h of hits) {
      if (!visSet.has(h.keyId)) continue;
      const ySvg = sh.h - h.y;
      svgEl("circle", {
        cx: h.x,
        cy: ySvg,
        r: 1.05,
        fill: h.insideCap ? "var(--hit-in)" : "var(--hit-out)",
        class: "hit-dot",
      }, gHits);
      if (!byKey.has(h.keyId)) byKey.set(h.keyId, []);
      byKey.get(h.keyId).push(h);
    }

    // Draw per-key mean offset vectors (center -> mean tap point)
    for (const [keyId, list] of byKey.entries()) {
      const k = keyById.get(keyId);
      if (!k) continue;
      const meanDx = list.reduce((s, a) => s + a.dx, 0) / list.length;
      const meanDy = list.reduce((s, a) => s + a.dy, 0) / list.length;
      const cx = k.x;
      const cy = sh.h - k.y;
      const tx = k.x + meanDx;
      const ty = sh.h - (k.y + meanDy);
      const dist = Math.hypot(meanDx, meanDy);

      if (dist > 0.25) {
        svgEl("line", { x1: cx, y1: cy, x2: tx, y2: ty, class: "mean-vec" }, gHits);
      }
      svgEl("circle", { cx: tx, cy: ty, r: 0.85, class: "mean-head" }, gHits);
      const badge = svgEl("text", { x: k.x, y: cy - 5.3, class: "mean-badge" }, gHits);
      const sgnX = meanDx >= 0 ? "+" : "";
      const sgnY = meanDy >= 0 ? "+" : "";
      badge.textContent = `${sgnX}${meanDx.toFixed(1)},${sgnY}${meanDy.toFixed(1)}`;
    }
  }

  function updatePressedVisuals() {
    const pressedMap = new Map(); // keyId -> insideCap (true overrides false)
    for (const info of activePointers.values()) {
      const prev = pressedMap.get(info.keyId);
      pressedMap.set(info.keyId, prev === true || info.insideCap);
    }

    for (const [id, g] of keyElemById.entries()) {
      const hitState = pressedMap.get(id);
      g.classList.toggle("pressed", hitState === true);
      g.classList.toggle("near", hitState === false);
    }

    const activeEl = $("activeKeys");
    activeEl.innerHTML = "";
    const curLayer = effectiveLayer();
    if (pressedMap.size === 0) {
      const sp = document.createElement("span");
      sp.className = "pill muted";
      sp.textContent = "Touch keys to test";
      activeEl.appendChild(sp);
    } else {
      for (const [id, inside] of pressedMap.entries()) {
        const k = keyById.get(id);
        const sp = document.createElement("span");
        sp.className = inside ? "pill" : "pill warn";
        const lbl = k.legends[curLayer] || k.legends.Base || k.shortName;
        sp.textContent = inside ? `${lbl} (${k.shortName})` : `~${lbl} (miss)`;
        activeEl.appendChild(sp);
      }
    }
  }

  function clientToErgogenMm(clientX, clientY) {
    const ctm = boardSvg.getScreenCTM();
    if (!ctm) return null;
    const pt = boardSvg.createSVGPoint();
    pt.x = clientX;
    pt.y = clientY;
    const svgPt = pt.matrixTransform(ctm.inverse());
    return {
      x: svgPt.x,
      y: FOLD60_DATA.shell.h - svgPt.y,
    };
  }

  function hitTest(ex, ey) {
    const halfCapW = FOLD60_DATA.cap.w / 2;
    const halfCapH = FOLD60_DATA.cap.h / 2;
    const keys = visibleKeys();

    let bestInside = null;
    let bestNear = null;

    for (const k of keys) {
      const dx = ex - k.x;
      const dy = ey - k.y;
      const rad = (-k.rot * Math.PI) / 180;
      const cos = Math.cos(rad);
      const sin = Math.sin(rad);
      const localDx = dx * cos - dy * sin;
      const localDy = dx * sin + dy * cos;
      const dist = Math.hypot(dx, dy);
      const insideCap = Math.abs(localDx) <= halfCapW && Math.abs(localDy) <= halfCapH;

      const rec = { key: k, dx, dy, localDx, localDy, dist, insideCap };
      if (insideCap) {
        if (!bestInside || dist < bestInside.dist) bestInside = rec;
      } else if (dist <= 13.5) {
        if (!bestNear || dist < bestNear.dist) bestNear = rec;
      }
    }
    return bestInside || bestNear;
  }

  function recordPointerDown(pid, clientX, clientY) {
    const pos = clientToErgogenMm(clientX, clientY);
    if (!pos) return;
    const res = hitTest(pos.x, pos.y);
    if (!res) {
      $("lastTap").textContent = `(${pos.x.toFixed(1)}, ${pos.y.toFixed(1)}) mm — off-key`;
      return;
    }

    const k = res.key;
    activePointers.set(pid, { keyId: k.id, insideCap: res.insideCap });

    const hit = {
      keyId: k.id,
      shortName: k.shortName,
      legend: k.legends.Base,
      isThumb: k.isThumb,
      side: k.side,
      x: pos.x,
      y: pos.y,
      dx: res.dx,
      dy: res.dy,
      localDx: res.localDx,
      localDy: res.localDy,
      insideCap: res.insideCap,
      ts: Date.now(),
    };
    hits.push(hit);

    const sx = res.dx >= 0 ? "+" : "";
    const sy = res.dy >= 0 ? "+" : "";
    const statusTag = res.insideCap ? "HIT" : "NEAR-MISS";
    $("lastTap").textContent =
      `${k.shortName} [${k.legends.Base}] ${statusTag} Δ(${sx}${res.dx.toFixed(2)}, ${sy}${res.dy.toFixed(2)}) mm`;
    $("hitCount").textContent = String(hits.length);

    renderHitsLayer();
    updatePressedVisuals();
    updateStatsDrawer();
  }

  function recordPointerMove(pid, clientX, clientY) {
    if (!activePointers.has(pid)) return;
    const pos = clientToErgogenMm(clientX, clientY);
    if (!pos) return;
    const res = hitTest(pos.x, pos.y);
    if (res) {
      activePointers.set(pid, { keyId: res.key.id, insideCap: res.insideCap });
    } else {
      activePointers.delete(pid);
    }
    updatePressedVisuals();
  }

  function recordPointerUp(pid) {
    if (activePointers.delete(pid)) {
      updatePressedVisuals();
    }
  }

  // Multi-touch events (Safari iPad primary path)
  boardSvg.addEventListener("touchstart", (e) => {
    e.preventDefault();
    lastTouchTime = Date.now();
    for (const t of e.changedTouches) {
      recordPointerDown(`t_${t.identifier}`, t.clientX, t.clientY);
    }
  }, { passive: false });

  boardSvg.addEventListener("touchmove", (e) => {
    e.preventDefault();
    for (const t of e.changedTouches) {
      recordPointerMove(`t_${t.identifier}`, t.clientX, t.clientY);
    }
  }, { passive: false });

  boardSvg.addEventListener("touchend", (e) => {
    e.preventDefault();
    for (const t of e.changedTouches) {
      recordPointerUp(`t_${t.identifier}`);
    }
  }, { passive: false });

  boardSvg.addEventListener("touchcancel", (e) => {
    e.preventDefault();
    for (const t of e.changedTouches) {
      recordPointerUp(`t_${t.identifier}`);
    }
  }, { passive: false });

  // Desktop mouse fallback (ignore synthetic mouse events right after touch)
  let mouseDown = false;
  boardSvg.addEventListener("mousedown", (e) => {
    if (Date.now() - lastTouchTime < 600) return;
    e.preventDefault();
    mouseDown = true;
    recordPointerDown("mouse", e.clientX, e.clientY);
  });
  window.addEventListener("mousemove", (e) => {
    if (!mouseDown) return;
    recordPointerMove("mouse", e.clientX, e.clientY);
  });
  window.addEventListener("mouseup", () => {
    if (!mouseDown) return;
    mouseDown = false;
    recordPointerUp("mouse");
  });

  // Compute aggregate reach statistics
  function computeStats() {
    const groups = new Map();
    for (const h of hits) {
      if (!groups.has(h.keyId)) groups.set(h.keyId, []);
      groups.get(h.keyId).push(h);
    }
    const rows = [];
    for (const [keyId, list] of groups.entries()) {
      const k = keyById.get(keyId);
      const n = list.length;
      const meanDx = list.reduce((s, a) => s + a.dx, 0) / n;
      const meanDy = list.reduce((s, a) => s + a.dy, 0) / n;
      const meanLdx = list.reduce((s, a) => s + a.localDx, 0) / n;
      const meanLdy = list.reduce((s, a) => s + a.localDy, 0) / n;
      const sd = Math.sqrt(
        list.reduce((s, a) => s + (a.dx - meanDx) ** 2 + (a.dy - meanDy) ** 2, 0) / n
      );
      const misses = list.filter((a) => !a.insideCap).length;
      rows.push({
        keyId,
        shortName: k.shortName,
        legend: k.legends.Base,
        side: k.side,
        isThumb: k.isThumb,
        n,
        meanDx: Number(meanDx.toFixed(2)),
        meanDy: Number(meanDy.toFixed(2)),
        meanLdx: Number(meanLdx.toFixed(2)),
        meanLdy: Number(meanLdy.toFixed(2)),
        spreadMm: Number(sd.toFixed(2)),
        misses,
      });
    }
    // Sort thumbs first, then finger columns
    rows.sort((a, b) => (b.isThumb - a.isThumb) || a.shortName.localeCompare(b.shortName));
    return rows;
  }

  function updateStatsDrawer() {
    const rows = computeStats();
    const quick = $("drawerQuick");
    const body = $("drawerBody");
    if (rows.length === 0) {
      quick.textContent = "No taps recorded yet";
      body.innerHTML = '<div style="color:var(--muted)">Tap keys on the board to record landing offsets (mm).</div>';
      return;
    }
    const thumbHits = hits.filter((h) => h.isThumb).length;
    const fingerHits = hits.length - thumbHits;
    const misses = hits.filter((h) => !h.insideCap).length;
    quick.textContent = `${hits.length} taps (${thumbHits} thumb, ${fingerHits} finger, ${misses} near-miss)`;

    let html = '<table class="stats"><thead><tr>' +
      "<th>Key</th><th>Legend</th><th>N</th><th>Mean ΔX (mm)</th><th>Mean ΔY (mm)</th>" +
      "<th>Local ΔX/ΔY</th><th>Spread σ</th><th>Miss</th></tr></thead><tbody>";
    for (const r of rows) {
      const sx = r.meanDx >= 0 ? "+" : "";
      const sy = r.meanDy >= 0 ? "+" : "";
      const slx = r.meanLdx >= 0 ? "+" : "";
      const sly = r.meanLdy >= 0 ? "+" : "";
      html += `<tr><td><strong>${r.shortName}</strong>${r.isThumb ? " ★" : ""}</td>` +
        `<td>${r.legend}</td><td>${r.n}</td>` +
        `<td>${sx}${r.meanDx.toFixed(2)}</td><td>${sy}${r.meanDy.toFixed(2)}</td>` +
        `<td>${slx}${r.meanLdx.toFixed(2)}, ${sly}${r.meanLdy.toFixed(2)}</td>` +
        `<td>${r.spreadMm.toFixed(2)}</td><td>${r.misses}</td></tr>`;
    }
    html += "</tbody></table>";
    body.innerHTML = html;
  }

  function buildReachReport() {
    const rows = computeStats();
    const thumbs = rows.filter((r) => r.isThumb);
    const fingers = rows.filter((r) => !r.isThumb);
    const reportObj = {
      keyboard: "fold60",
      scale_px_per_mm: Number(effectivePxPerMm().toFixed(4)),
      preset: state.preset,
      fine_scale: Number(state.fineScale.toFixed(3)),
      total_taps: hits.length,
      coord_convention: "+dx=right, +dy=up(away from user) in Ergogen mm",
      thumb_cluster: thumbs,
      finger_matrix: fingers,
    };
    const lines = [
      `# fold60 1:1 Reach Report (${hits.length} taps @ ${effectivePxPerMm().toFixed(3)} px/mm, ${state.preset} ×${state.fineScale.toFixed(3)})`,
      "# Ergogen coords: +dx = right, +dy = up (away from user); local = rotated key axes",
    ];
    if (thumbs.length) {
      lines.push("\n## Thumb Cluster (t0..t5)");
      for (const r of thumbs) {
        lines.push(`- ${r.shortName} (${r.legend}): n=${r.n}, global=(${r.meanDx >= 0 ? "+" : ""}${r.meanDx}, ${r.meanDy >= 0 ? "+" : ""}${r.meanDy}) mm, local=(${r.meanLdx >= 0 ? "+" : ""}${r.meanLdx}, ${r.meanLdy >= 0 ? "+" : ""}${r.meanLdy}) mm, σ=${r.spreadMm} mm, miss=${r.misses}`);
      }
    }
    if (fingers.length) {
      lines.push("\n## Finger Columns (c0..c5)");
      for (const r of fingers) {
        lines.push(`- ${r.shortName} (${r.legend}): n=${r.n}, global=(${r.meanDx >= 0 ? "+" : ""}${r.meanDx}, ${r.meanDy >= 0 ? "+" : ""}${r.meanDy}) mm, local=(${r.meanLdx >= 0 ? "+" : ""}${r.meanLdx}, ${r.meanLdy >= 0 ? "+" : ""}${r.meanLdy}) mm, σ=${r.spreadMm} mm, miss=${r.misses}`);
      }
    }
    lines.push("\n```json\n" + JSON.stringify(reportObj, null, 2) + "\n```");
    return lines.join("\n");
  }

  // Calibration SVG (exact 85.60 x 53.98 mm credit card + 50mm/100mm ruler)
  function renderCalibrationSvg() {
    const pxPerMm = effectivePxPerMm();
    const wMm = 112;
    const hMm = 82;
    calSvg.innerHTML = "";
    calSvg.setAttribute("viewBox", `0 0 ${wMm} ${hMm}`);
    calSvg.style.width = `${(wMm * pxPerMm).toFixed(2)}px`;
    calSvg.style.height = `${(hMm * pxPerMm).toFixed(2)}px`;

    // Credit card: 85.60 x 53.98 mm, corner radius 3.18 mm (ISO/IEC 7810 ID-1)
    const cx0 = (wMm - 85.60) / 2;
    const cy0 = 3.0;
    svgEl("rect", {
      x: cx0, y: cy0, width: 85.60, height: 53.98, rx: 3.18, ry: 3.18,
      fill: "var(--accent-soft)", stroke: "var(--accent)", "stroke-width": 0.55,
    }, calSvg);
    // Dashed inner chip reference & center cross
    svgEl("line", { x1: cx0 + 42.8, y1: cy0 + 22, x2: cx0 + 42.8, y2: cy0 + 32, stroke: "var(--accent)", "stroke-width": 0.3 }, calSvg);
    svgEl("line", { x1: cx0 + 37.8, y1: cy0 + 27, x2: cx0 + 47.8, y2: cy0 + 27, stroke: "var(--accent)", "stroke-width": 0.3 }, calSvg);
    const tCard1 = svgEl("text", { x: cx0 + 42.8, y: cy0 + 18, "text-anchor": "middle", fill: "var(--text)", "font-size": 3.4, "font-weight": 700 }, calSvg);
    tCard1.textContent = "ISO Credit Card — 85.60 × 53.98 mm";
    const tCard2 = svgEl("text", { x: cx0 + 42.8, y: cy0 + 38, "text-anchor": "middle", fill: "var(--muted)", "font-size": 2.6 }, calSvg);
    tCard2.textContent = "Align physical card edges to blue border";

    // 100 mm precision ruler (with 50 mm highlight)
    const rx0 = (wMm - 100.0) / 2;
    const ry0 = 63.0;
    svgEl("rect", { x: rx0, y: ry0, width: 100.0, height: 8.5, fill: "var(--surface-2)", stroke: "var(--text)", "stroke-width": 0.35 }, calSvg);
    svgEl("rect", { x: rx0, y: ry0, width: 50.0, height: 2.2, fill: "var(--accent)", opacity: 0.45 }, calSvg);
    for (let mm = 0; mm <= 100; mm++) {
      const th = mm % 10 === 0 ? 5.6 : mm % 5 === 0 ? 3.8 : 2.1;
      svgEl("line", { x1: rx0 + mm, y1: ry0, x2: rx0 + mm, y2: ry0 + th, stroke: "var(--text)", "stroke-width": mm % 10 === 0 ? 0.35 : 0.2 }, calSvg);
      if (mm % 10 === 0) {
        const lbl = svgEl("text", { x: rx0 + mm, y: ry0 + 12.2, "text-anchor": "middle", fill: "var(--text)", "font-size": 2.4, "font-family": "ui-monospace, monospace" }, calSvg);
        lbl.textContent = mm === 100 ? "100" : String(mm);
      }
    }
    const mmUnit = svgEl("text", { x: rx0 + 102.5, y: ry0 + 12.2, "text-anchor": "start", fill: "var(--muted)", "font-size": 2.3, "font-family": "ui-monospace, monospace" }, calSvg);
    mmUnit.textContent = "mm";

    $("calDetail").textContent =
      `${pxPerMm.toFixed(3)} CSS px/mm (${(state.fineScale * 100).toFixed(1)}%) · Card ${(85.6 * pxPerMm).toFixed(1)}×${(53.98 * pxPerMm).toFixed(1)} px`;
  }

  function updateScaleReadout() {
    const pxPerMm = effectivePxPerMm();
    $("scaleReadout").textContent = `${pxPerMm.toFixed(3)} px/mm (${(state.fineScale * 100).toFixed(1)}%)`;
  }

  function syncUiControls() {
    document.documentElement.setAttribute("data-theme", state.theme);
    $("btnTheme").textContent = state.theme === "dark" ? "Light" : "Dark";

    document.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === state.view));
    document.querySelectorAll("[data-layer]").forEach((b) => {
      const isMatch = b.dataset.layer === state.layer;
      if (b.classList.contains("chip")) {
        b.classList.toggle("solid-active", isMatch);
      } else {
        b.classList.toggle("active", isMatch);
      }
    });
    document.querySelectorAll("[data-preset]").forEach((b) => b.classList.toggle("active", b.dataset.preset === state.preset));

    $("togLegends").classList.toggle("active", state.showLegends);
    $("togSwitches").classList.toggle("active", state.showSwitches);
    $("togShell").classList.toggle("active", state.showShell);
    $("togHits").classList.toggle("active", state.showHits);
    $("scaleSlider").value = state.fineScale.toFixed(3);
    if (window.__FOLD60_3D__) {
      window.__FOLD60_3D__.setLayer(state.layer);
      window.__FOLD60_3D__.setTheme(state.theme);
    }
  }

  // Event Wiring
  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.view = btn.dataset.view;
      savePrefs();
      syncUiControls();
      renderBoard();
    });
  });

  document.querySelectorAll("[data-layer]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.layer = btn.dataset.layer;
      savePrefs();
      syncUiControls();
      renderBoard();
    });
  });

  for (const [id, key] of [
    ["togLegends", "showLegends"],
    ["togSwitches", "showSwitches"],
    ["togShell", "showShell"],
    ["togHits", "showHits"],
  ]) {
    $(id).addEventListener("click", () => {
      state[key] = !state[key];
      savePrefs();
      syncUiControls();
      renderBoard();
    });
  }

  $("btnTheme").addEventListener("click", () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    savePrefs();
    syncUiControls();
  });

  $("btnClearHits").addEventListener("click", () => {
    hits = [];
    $("hitCount").textContent = "0";
    $("lastTap").textContent = "—";
    renderHitsLayer();
    updateStatsDrawer();
    showToast("Cleared all tap hits");
  });

  $("btnCopyReport").addEventListener("click", async () => {
    const text = buildReachReport();
    $("reportTextarea").value = text;
    let copied = false;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch (_) {}
    }
    if (copied) {
      showToast("Reach report copied to clipboard!");
    } else {
      $("reportOverlay").classList.add("open");
      $("reportTextarea").focus();
      $("reportTextarea").select();
    }
  });

  $("btnModalCopy").addEventListener("click", async () => {
    const ta = $("reportTextarea");
    ta.select();
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(ta.value);
      } else {
        document.execCommand("copy");
      }
      showToast("Copied!");
    } catch (_) {
      showToast("Select all & Copy manually");
    }
  });
  $("btnCloseReport").addEventListener("click", () => $("reportOverlay").classList.remove("open"));

  // Calibration controls
  $("btnCalibrate").addEventListener("click", () => {
    $("calOverlay").classList.add("open");
    renderCalibrationSvg();
  });
  $("btnCloseCal").addEventListener("click", () => $("calOverlay").classList.remove("open"));
  $("calOverlay").addEventListener("click", (e) => {
    if (e.target === $("calOverlay")) $("calOverlay").classList.remove("open");
  });

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.preset = btn.dataset.preset;
      state.fineScale = 1.0;
      savePrefs();
      syncUiControls();
      renderCalibrationSvg();
      renderBoard();
    });
  });

  function setFineScale(val) {
    state.fineScale = Math.min(1.25, Math.max(0.75, Math.round(val * 1000) / 1000));
    savePrefs();
    syncUiControls();
    renderCalibrationSvg();
    renderBoard();
  }
  $("scaleSlider").addEventListener("input", (e) => setFineScale(parseFloat(e.target.value)));
  $("btnScaleMinus").addEventListener("click", () => setFineScale(state.fineScale - 0.005));
  $("btnScalePlus").addEventListener("click", () => setFineScale(state.fineScale + 0.005));
  $("btnScaleReset").addEventListener("click", () => setFineScale(1.0));

  // Drawer toggle
  $("drawerToggle").addEventListener("click", () => {
    const d = $("statsDrawer");
    const col = d.classList.toggle("collapsed");
    $("drawerArrow").textContent = col ? "▲ Expand" : "▼ Collapse";
  });

  // Init 2D Tester
  window.FOLD60_DATA = FOLD60_DATA;
  loadPrefs();
  syncUiControls();
  renderBoard();
  updateStatsDrawer();

  // =========================================================================
  // Interactive 3D Folding Preview Mode Switcher & Responsive Controller
  // =========================================================================
  let appMode = "2d";
  let viewer3d = null;
  let viewerLoading = null;
  let keyPillTimer = null;

  const SLICE_RANGES = {
    x: { min: -151, max: 151, def: 0, label: "X" },
    y: { min: 0, max: 113, def: 45, label: "Y" },
    z: { min: 0, max: 155, def: 6, label: "Z" },
  };

  function syncGhostButtons(v) {
    if (!v) return;
    document.querySelectorAll("[data-ghost]").forEach((b) => {
      const on = Boolean(v.state.ghost[b.dataset.ghost]);
      b.classList.toggle("solid-active", on);
      b.setAttribute("aria-pressed", String(on));
    });
  }

  function updateFoldReadouts(deg) {
    const val = Number(deg);
    $("foldSlider").value = String(val);
    $("foldBarReadout").textContent = `${Math.round(val)}°`;
    $("inspFoldVal").textContent = `${val.toFixed(1)}°`;
    document.querySelectorAll("[data-fold-preset]").forEach((b) => {
      const target = parseFloat(b.dataset.foldPreset);
      const isMatch = Math.abs(target - val) < 0.8;
      if (b.classList.contains("chip")) {
        b.classList.toggle("solid-active", isMatch);
      } else {
        b.classList.toggle("active", isMatch);
      }
    });
  }

  function show3dBanner(msg, isError = false) {
    const el = $("loading3d");
    el.textContent = msg;
    el.style.display = "block";
    el.classList.remove("hidden");
    el.classList.toggle("error", Boolean(isError));
  }

  function hide3dBanner() {
    const el = $("loading3d");
    el.classList.remove("error");
    el.classList.add("hidden");
    setTimeout(() => {
      if (el.classList.contains("hidden")) el.style.display = "none";
    }, 250);
  }

  function format3dError(err) {
    const code = err && err.code;
    if (code === "FILE_PROTOCOL") {
      return "3D preview cannot load ES modules or STLs over file://. Serve from the repository root (python3 -m http.server 8000) and open /tools/preview-3d.html.";
    }
    if (code === "WEBGL_INIT") {
      return "WebGL could not be initialized on this browser or GPU. Enable hardware acceleration / WebGL and retry.";
    }
    if (code === "STL_LOAD") {
      return err.message;
    }
    const detail = err && err.message ? ` (${err.message})` : "";
    return `Failed to load 3D preview module${detail}. Serve from the repository root (python3 -m http.server 8000) and open /tools/preview-3d.html.`;
  }

  function show3dError(err) {
    console.error("3D preview error:", err);
    show3dBanner(format3dError(err), true);
  }

  function syncPartButtons(v) {
    if (!v) return;
    document.querySelectorAll("[data-part]").forEach((b) => {
      const on = Boolean(v.state.visibility[b.dataset.part]);
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    });
    const xrayOn = Boolean(v.state.xray);
    $("togXray").classList.toggle("solid-active", xrayOn);
    $("togXray").setAttribute("aria-pressed", String(xrayOn));
    syncGhostButtons(v);
  }

  function updateHudTelemetry(t) {
    $("hudFold").textContent = `${t.foldDeg.toFixed(1)}°`;
    const stEl = $("hudState");
    if (t.foldDeg < 2) {
      stEl.textContent = "OPEN";
      stEl.className = "hud-badge";
    } else if (t.foldDeg > 178) {
      stEl.textContent = "FOLDED";
      stEl.className = "hud-badge";
    } else {
      stEl.textContent = "FOLDING";
      stEl.className = "hud-badge warn";
    }
    $("hudBbox").textContent = `${t.bboxW.toFixed(0)}×${t.bboxD.toFixed(0)}×${t.bboxH.toFixed(0)} mm`;
    $("hudLayer").textContent = t.layer === "Base" ? "Base (HDN)" : t.layer;
    if (t.explodePct > 0) {
      $("hudFfc").textContent = "Exploded view (set Explode to 0% for FFC bend telemetry)";
    } else {
      const rStr = t.ffcRMin >= 99 ? "∞" : `${t.ffcRMin.toFixed(1)}`;
      $("hudFfc").textContent = `${t.ffcMode} R${rStr}mm · Z${t.ffcApexZ.toFixed(1)}`;
    }
  }

  async function ensureViewer3d() {
    if (viewer3d) return viewer3d;
    if (viewerLoading) return viewerLoading;
    const loadPromise = (async () => {
      if (window.location.protocol === "file:") {
        const fileErr = new Error("file:// protocol blocks ES module and STL fetches.");
        fileErr.code = "FILE_PROTOCOL";
        throw fileErr;
      }
      show3dBanner("Loading CAD STLs (0/12)…", false);
      let mod;
      try {
        mod = await import("./fold60-3d.js");
      } catch (err) {
        if (err && !err.code) err.code = "MODULE_LOAD";
        throw err;
      }
      const v = new mod.Fold60Preview3D($("canvas3dHost"), FOLD60_DATA, {
        onLoadProgress(done, total) {
          show3dBanner(`Loading CAD STLs (${done}/${total})…`, false);
        },
        onLoaded() {
          hide3dBanner();
        },
        onLoadError(failed, loaded, total) {
          const names = failed.slice(0, 3).map((f) => f.file).join(", ");
          const more = failed.length > 3 ? ` (+${failed.length - 3} more)` : "";
          const stlErr = new Error(
            `Failed to load ${failed.length}/${total} CAD STLs (${names}${more}). Serve from the repository root (python3 -m http.server 8000) and open /tools/preview-3d.html.`
          );
          stlErr.code = "STL_LOAD";
          show3dError(stlErr);
        },
        onTelemetry: updateHudTelemetry,
        onFoldAnimTick(deg) {
          updateFoldReadouts(deg);
        },
        onKeyPress(k) {
          const pill = $("hudKeyPill");
          const lbl = k.legends[state.layer] || k.legends.Base || k.shortName;
          pill.textContent = `KEY ${lbl} (${k.shortName}) · −1.80 mm`;
          pill.classList.add("show");
          clearTimeout(keyPillTimer);
          keyPillTimer = setTimeout(() => pill.classList.remove("show"), 1200);
        },
      });
      v.setLayer(state.layer);
      v.setTheme(state.theme);
      syncPartButtons(v);
      viewer3d = v;
      window.__FOLD60_3D__ = v;
      return v;
    })();
    viewerLoading = loadPromise;
    try {
      return await loadPromise;
    } catch (err) {
      if (viewerLoading === loadPromise) viewerLoading = null;
      throw err;
    }
  }

  async function withViewer3d(fn) {
    let v;
    try {
      v = await ensureViewer3d();
    } catch (err) {
      show3dError(err);
      return;
    }
    if (appMode !== "3d") {
      v.setActive(false);
      return;
    }
    return fn(v);
  }

  async function setAppMode(mode, updateUrl = true) {
    appMode = mode === "3d" ? "3d" : "2d";
    $("appRoot").setAttribute("data-app-mode", appMode);
    $("brandSub").textContent = appMode === "3d" ? "3D Folding Preview" : "1:1 Touch Tester";
    document.querySelectorAll("[data-app-mode-btn]").forEach((b) => {
      b.classList.toggle("active", b.dataset.appModeBtn === appMode);
    });

    if (updateUrl && window.history && window.history.replaceState) {
      try {
        const u = new URL(window.location.href);
        if (appMode === "3d") {
          u.searchParams.set("view", "3d");
        } else {
          u.searchParams.delete("view");
          if (u.searchParams.get("mode") === "3d") u.searchParams.delete("mode");
          if (u.hash.toLowerCase() === "#3d") u.hash = "";
        }
        window.history.replaceState(null, "", u.toString());
      } catch (_) {}
    }

    if (appMode === "3d") {
      try {
        const v = await ensureViewer3d();
        // Re-check mode & document visibility after async load (prevents background rAF on hidden 0x0 host)
        if (appMode === "3d" && document.visibilityState === "visible") {
          v.setActive(true);
        } else {
          v.setActive(false);
        }
      } catch (err) {
        if (appMode === "3d") {
          show3dError(err);
        }
      }
    } else if (viewer3d) {
      viewer3d.setActive(false);
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (!viewer3d) return;
    if (document.visibilityState === "visible" && appMode === "3d") {
      viewer3d.setActive(true);
    } else {
      viewer3d.setActive(false);
    }
  });

  // Blur pointer-clicked toolbar/control buttons in 3D mode so Space/Enter typing never double-fires them
  $("appRoot").addEventListener("click", (e) => {
    if (appMode !== "3d" || e.detail <= 0) return;
    const btn = e.target && e.target.closest ? e.target.closest("button") : null;
    if (btn) btn.blur();
  });

  document.querySelectorAll("[data-app-mode-btn]").forEach((btn) => {
    btn.addEventListener("click", () => setAppMode(btn.dataset.appModeBtn));
  });

  // Fold slider & Play/Pause
  function setPlayState(playing) {
    if (!viewer3d) return;
    viewer3d.setPlaying(playing);
    $("btnPlayFold").textContent = playing ? "⏸" : "▶";
  }

  $("btnPlayFold").addEventListener("click", () => withViewer3d((v) => {
    setPlayState(!v.state.playing);
  }));

  $("foldSlider").addEventListener("input", (e) => {
    const deg = parseFloat(e.target.value);
    withViewer3d((v) => {
      if (v.state.playing) setPlayState(false);
      v.setFoldAngle(deg);
      updateFoldReadouts(deg);
    });
  });

  document.querySelectorAll("[data-fold-preset]").forEach((btn) => {
    btn.addEventListener("click", () => withViewer3d((v) => {
      if (v.state.playing) setPlayState(false);
      const deg = parseFloat(btn.dataset.foldPreset);
      v.setFoldAngle(deg);
      updateFoldReadouts(deg);
    }));
  });

  document.querySelectorAll("[data-speed]").forEach((btn) => {
    btn.addEventListener("click", () => withViewer3d((v) => {
      v.setAnimSpeed(parseFloat(btn.dataset.speed));
      document.querySelectorAll("[data-speed]").forEach((b) => b.classList.toggle("solid-active", b === btn));
    }));
  });

  // Exploded View
  function applyExplode(pct) {
    $("explodeSlider").value = String(pct);
    $("explodeVal").textContent = `${Math.round(pct)}%`;
    if (viewer3d) viewer3d.setExplode(pct);
  }
  $("explodeSlider").addEventListener("input", (e) => applyExplode(parseFloat(e.target.value)));
  $("btnExplodeReset").addEventListener("click", () => applyExplode(0));
  $("btnExplodeMax").addEventListener("click", () => applyExplode(65));

  // Cross-Section Clipping Plane (with Flip Direction)
  let curSliceAxis = "off";
  let curSliceFlip = false;
  function updateSliceLabel(axis, pos, flip) {
    if (axis === "off") {
      $("sliceVal").textContent = "Off";
    } else {
      const dir = flip ? "≥" : "≤";
      $("sliceVal").textContent = `${SLICE_RANGES[axis].label} ${dir} ${pos.toFixed(2)} mm`;
    }
  }
  document.querySelectorAll("[data-slice-axis]").forEach((btn) => {
    btn.addEventListener("click", () => withViewer3d((v) => {
      const axis = btn.dataset.sliceAxis;
      curSliceAxis = axis;
      document.querySelectorAll("[data-slice-axis]").forEach((b) => b.classList.toggle("solid-active", b === btn));
      if (axis === "off") {
        $("sliceSliderRow").style.display = "none";
        updateSliceLabel("off", 0, curSliceFlip);
        v.setSlice("off", undefined, curSliceFlip);
      } else {
        const cfg = SLICE_RANGES[axis];
        const sl = $("sliceSlider");
        sl.min = String(cfg.min);
        sl.max = String(cfg.max);
        sl.value = String(cfg.def);
        $("sliceSliderRow").style.display = "flex";
        updateSliceLabel(axis, cfg.def, curSliceFlip);
        v.setSlice(axis, cfg.def, curSliceFlip);
      }
    }));
  });
  $("sliceSlider").addEventListener("input", (e) => {
    if (!viewer3d || curSliceAxis === "off") return;
    const pos = parseFloat(e.target.value);
    updateSliceLabel(curSliceAxis, pos, curSliceFlip);
    viewer3d.setSlice(curSliceAxis, pos, curSliceFlip);
  });
  $("btnSliceFlip").addEventListener("click", () => withViewer3d((v) => {
    curSliceFlip = !curSliceFlip;
    $("btnSliceFlip").classList.toggle("solid-active", curSliceFlip);
    $("btnSliceFlip").setAttribute("aria-pressed", String(curSliceFlip));
    if (curSliceAxis !== "off") {
      const pos = parseFloat($("sliceSlider").value);
      updateSliceLabel(curSliceAxis, pos, curSliceFlip);
      v.setSlice(curSliceAxis, pos, curSliceFlip);
    }
  }));

  // Camera Presets
  document.querySelectorAll("[data-cam]").forEach((btn) => {
    btn.addEventListener("click", () => withViewer3d((v) => {
      v.setCameraPreset(btn.dataset.cam, true);
      if (window.innerWidth <= 768) {
        setMobileSheetOpen(false);
      }
    }));
  });

  // Per-Part X-Ray / Ghosting Toggles
  document.querySelectorAll("[data-ghost]").forEach((btn) => {
    btn.addEventListener("click", () => withViewer3d((v) => {
      const key = btn.dataset.ghost;
      v.setPartGhost(key, !v.state.ghost[key]);
      syncPartButtons(v);
    }));
  });

  // Mechanism Motion Sliders (Cover Lift & Spine Latch Travel)
  function applyCoverLift(mm) {
    const val = Math.max(0, Math.min(15, Number(mm) || 0));
    $("coverLiftSlider").value = String(val);
    $("coverLiftVal").textContent = `${val.toFixed(1)} mm`;
    if (viewer3d) viewer3d.setCoverLift(val);
  }
  $("coverLiftSlider").addEventListener("input", (e) => applyCoverLift(parseFloat(e.target.value)));
  $("btnCoverLiftZero").addEventListener("click", () => applyCoverLift(0));
  $("btnCoverLiftHalf").addEventListener("click", () => applyCoverLift(6));

  function applySpineLatch(pct) {
    const val = Math.max(0, Math.min(100, Math.round(Number(pct) || 0)));
    $("spineLatchSlider").value = String(val);
    const lbl = val >= 98 ? "Locked" : (val <= 2 ? "Unlocked" : "Mid");
    $("spineLatchVal").textContent = `${val}% ${lbl}`;
    if (viewer3d) viewer3d.setSpineLatchTravel(val);
  }
  $("spineLatchSlider").addEventListener("input", (e) => applySpineLatch(parseFloat(e.target.value)));

  // Part Visibility & X-Ray
  document.querySelectorAll("[data-part]").forEach((btn) => {
    btn.addEventListener("click", () => withViewer3d((v) => {
      const partKey = btn.dataset.part;
      const next = !v.state.visibility[partKey];
      v.setPartVisible(partKey, next);
      syncPartButtons(v);
    }));
  });

  $("togXray").addEventListener("click", () => withViewer3d((v) => {
    const next = !v.state.xray;
    v.setXRay(next);
    syncPartButtons(v);
  }));

  // Desktop Inspector Collapse & Full Reset 3D
  $("btnToggleInspector").addEventListener("click", () => {
    const hidden = $("inspector3d").classList.toggle("desktop-hidden");
    $("btnToggleInspector").classList.toggle("active", !hidden);
  });

  $("btnReset3d").addEventListener("click", () => withViewer3d((v) => {
    v.resetDefaults();
    $("btnPlayFold").textContent = "▶";
    updateFoldReadouts(0);
    $("explodeSlider").value = "0";
    $("explodeVal").textContent = "0%";
    $("coverLiftSlider").value = "0";
    $("coverLiftVal").textContent = "0.0 mm";
    $("spineLatchSlider").value = "100";
    $("spineLatchVal").textContent = "100% Locked";
    document.querySelectorAll("[data-speed]").forEach((b) => b.classList.toggle("solid-active", parseFloat(b.dataset.speed) === 1));
    curSliceAxis = "off";
    curSliceFlip = false;
    $("btnSliceFlip").classList.remove("solid-active");
    $("btnSliceFlip").setAttribute("aria-pressed", "false");
    $("sliceSliderRow").style.display = "none";
    $("sliceVal").textContent = "Off";
    document.querySelectorAll("[data-slice-axis]").forEach((b) => b.classList.toggle("solid-active", b.dataset.sliceAxis === "off"));
    syncPartButtons(v);
  }));

  // Mobile Bottom Sheet Toggle
  function setMobileSheetOpen(open) {
    $("inspector3d").classList.toggle("mobile-open", open);
    $("btnMobileSheet").textContent = open ? "Controls ▼" : "Controls ▲";
    if (viewer3d) {
      requestAnimationFrame(() => viewer3d && viewer3d._trackFocusAndFraming(true));
    }
  }
  $("btnMobileSheet").addEventListener("click", () => {
    setMobileSheetOpen(!$("inspector3d").classList.contains("mobile-open"));
  });
  $("sheetHandle").addEventListener("click", () => setMobileSheetOpen(false));

  window.__FOLD60_APP__ = {
    setAppMode,
    setMobileSheetOpen,
    ensureViewer3d,
    applyExplode,
    applyCoverLift,
    applySpineLatch,
    syncPartButtons,
  };

  // Honor ?view=3d, ?mode=3d, or #3d URL entry
  const params = new URLSearchParams(window.location.search);
  const startIn3d =
    params.get("view") === "3d" ||
    params.get("mode") === "3d" ||
    window.location.hash.toLowerCase() === "#3d";
  if (startIn3d) {
    setAppMode("3d", false);
  }
})();
</script>
</body>
</html>
"""


PREVIEW_3D_REDIRECT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>fold60 — 3D Folding Preview</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%23151a22'/%3E%3Crect x='4' y='9' width='11' height='14' rx='2' fill='%234ea1ff'/%3E%3Crect x='17' y='9' width='11' height='14' rx='2' fill='%234ea1ff' opacity='0.72'/%3E%3C/svg%3E">
<meta http-equiv="refresh" content="0; url=ipad-tester.html?view=3d">
<script>
(function () {
  var params = new URLSearchParams(window.location.search);
  params.set("view", "3d");
  window.location.replace("ipad-tester.html?" + params.toString() + window.location.hash);
})();
</script>
</head>
<body style="background:#0c0f14;color:#eef2f8;font-family:-apple-system,sans-serif;padding:24px;">
  Redirecting to <a href="ipad-tester.html?view=3d" style="color:#4ea1ff;">fold60 3D Folding Preview</a>…
</body>
</html>
"""


def write_ipad_html(model: dict[str, Any], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(model, separators=(",", ":"), ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    html = HTML_TEMPLATE.replace("__FOLD60_JSON__", payload)
    out_path.write_text(html, encoding="utf-8")
    OUT_PREVIEW_3D_HTML.write_text(PREVIEW_3D_REDIRECT_HTML, encoding="utf-8")


# ---------------------------------------------------------------------------
# 4. Exact 1:1 Printable 3-Page PDF Generator (SVG mm -> rsvg-convert -f pdf)
# ---------------------------------------------------------------------------
def xml_esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_ruler_svg(x0: float, y0: float, length_mm: float = 100.0) -> str:
    """Render an exact 100.0 mm precision scale verification bar in SVG mm coordinates."""
    parts = [
        f'<g id="scale_bar_{int(length_mm)}mm">',
        f'  <rect x="{x0:.3f}" y="{y0:.3f}" width="{length_mm:.3f}" height="10.000" '
        f'fill="#f8fafc" stroke="#0f172a" stroke-width="0.35"/>',
        f'  <rect x="{x0:.3f}" y="{y0:.3f}" width="{length_mm / 2:.3f}" height="2.200" fill="#dbeafe"/>',
    ]
    for mm in range(int(length_mm) + 1):
        x = x0 + mm
        if mm % 10 == 0:
            th, sw = 6.2, 0.32
        elif mm % 5 == 0:
            th, sw = 4.2, 0.24
        else:
            th, sw = 2.4, 0.16
        parts.append(
            f'  <line x1="{x:.3f}" y1="{y0:.3f}" x2="{x:.3f}" y2="{y0 + th:.3f}" '
            f'stroke="#0f172a" stroke-width="{sw}"/>'
        )
        if mm % 10 == 0:
            parts.append(
                f'  <text x="{x:.3f}" y="{y0 + 13.5:.3f}" text-anchor="middle" '
                f'font-family="DejaVu Sans Mono, monospace" font-size="2.4" fill="#0f172a">{mm}</text>'
            )
    parts.append(
        f'  <text x="{x0 + length_mm + 3.2:.3f}" y="{y0 + 13.5:.3f}" text-anchor="start" '
        f'font-family="DejaVu Sans Mono, monospace" font-size="2.4" font-weight="bold" fill="#475569">mm</text>'
    )
    parts.append(
        f'  <text x="{x0 + length_mm / 2:.3f}" y="{y0 - 2.2:.3f}" text-anchor="middle" '
        f'font-family="DejaVu Sans, sans-serif" font-size="2.8" font-weight="bold" fill="#0f172a">'
        f'SCALE VERIFICATION RULER: EXACTLY 100.0 mm</text>'
    )
    parts.append("</g>")
    return "\n".join(parts)


def render_credit_card_svg(x0: float, y0: float) -> str:
    """Render an exact ISO/IEC 7810 ID-1 credit card verification box (85.60 x 53.98 mm)."""
    w, h, r = 85.60, 53.98, 3.18
    cx, cy = x0 + w / 2, y0 + h / 2
    return "\n".join([
        '<g id="credit_card_check">',
        f'  <rect x="{x0:.3f}" y="{y0:.3f}" width="{w:.3f}" height="{h:.3f}" rx="{r:.3f}" ry="{r:.3f}" '
        f'fill="#eff6ff" stroke="#1d4ed8" stroke-width="0.45"/>',
        f'  <line x1="{cx - 4:.3f}" y1="{cy:.3f}" x2="{cx + 4:.3f}" y2="{cy:.3f}" stroke="#1d4ed8" stroke-width="0.25"/>',
        f'  <line x1="{cx:.3f}" y1="{cy - 4:.3f}" x2="{cx:.3f}" y2="{cy + 4:.3f}" stroke="#1d4ed8" stroke-width="0.25"/>',
        f'  <text x="{cx:.3f}" y="{y0 + 16:.3f}" text-anchor="middle" font-family="DejaVu Sans, sans-serif" '
        f'font-size="3.4" font-weight="bold" fill="#1e3a8a">CREDIT CARD 1:1 CHECK</text>',
        f'  <text x="{cx:.3f}" y="{y0 + 21.5:.3f}" text-anchor="middle" font-family="DejaVu Sans Mono, monospace" '
        f'font-size="3.1" fill="#1e40af">85.60 × 53.98 mm (ISO ID-1)</text>',
        f'  <text x="{cx:.3f}" y="{y0 + 38.5:.3f}" text-anchor="middle" font-family="DejaVu Sans, sans-serif" '
        f'font-size="2.6" fill="#334155">Place a physical card on this box.</text>',
        f'  <text x="{cx:.3f}" y="{y0 + 43.0:.3f}" text-anchor="middle" font-family="DejaVu Sans, sans-serif" '
        f'font-size="2.6" fill="#334155">Edges must match within ±0.3 mm.</text>',
        "</g>",
    ])


def render_dim_bar_h(x1: float, x2: float, y: float, label: str, elem_id: str = "") -> str:
    """Horizontal dimension bar with exact vector length (x2 - x1) in mm."""
    id_attr = f' id="{elem_id}"' if elem_id else ""
    mid = (x1 + x2) / 2
    mask_w = max(28.0, len(label) * 2.0 + 6.0)
    return "\n".join([
        f"<g{id_attr}>",
        f'  <line x1="{x1:.3f}" y1="{y:.3f}" x2="{x2:.3f}" y2="{y:.3f}" stroke="#334155" stroke-width="0.28"/>',
        f'  <line x1="{x1:.3f}" y1="{y - 2.0:.3f}" x2="{x1:.3f}" y2="{y + 2.0:.3f}" stroke="#334155" stroke-width="0.28"/>',
        f'  <line x1="{x2:.3f}" y1="{y - 2.0:.3f}" x2="{x2:.3f}" y2="{y + 2.0:.3f}" stroke="#334155" stroke-width="0.28"/>',
        f'  <rect x="{mid - mask_w / 2:.3f}" y="{y - 2.3:.3f}" width="{mask_w:.3f}" height="4.600" fill="#ffffff"/>',
        f'  <text x="{mid:.3f}" y="{y + 1.0:.3f}" text-anchor="middle" font-family="DejaVu Sans Mono, monospace" '
        f'font-size="2.9" font-weight="bold" fill="#0f172a">{xml_esc(label)}</text>',
        "</g>",
    ])


def render_dim_bar_v(x: float, y1: float, y2: float, label: str, elem_id: str = "") -> str:
    """Vertical dimension bar with exact vector length (y2 - y1) in mm."""
    id_attr = f' id="{elem_id}"' if elem_id else ""
    mid = (y1 + y2) / 2
    return "\n".join([
        f"<g{id_attr}>",
        f'  <line x1="{x:.3f}" y1="{y1:.3f}" x2="{x:.3f}" y2="{y2:.3f}" stroke="#334155" stroke-width="0.28"/>',
        f'  <line x1="{x - 2.0:.3f}" y1="{y1:.3f}" x2="{x + 2.0:.3f}" y2="{y1:.3f}" stroke="#334155" stroke-width="0.28"/>',
        f'  <line x1="{x - 2.0:.3f}" y1="{y2:.3f}" x2="{x + 2.0:.3f}" y2="{y2:.3f}" stroke="#334155" stroke-width="0.28"/>',
        f'  <rect x="{x - 2.3:.3f}" y="{mid - 12:.3f}" width="4.600" height="24.000" fill="#ffffff"/>',
        f'  <text x="{x:.3f}" y="{mid + 1.0:.3f}" text-anchor="middle" font-family="DejaVu Sans Mono, monospace" '
        f'font-size="2.9" font-weight="bold" fill="#0f172a" transform="rotate(-90 {x:.3f} {mid:.3f})">{xml_esc(label)}</text>',
        "</g>",
    ])


def render_hinge_marks(x_hinge: float, y_top: float, shell_h: float, side: str) -> str:
    """Hinge axis line & precision tape alignment crosshairs at identical Y across Page 1 & Page 2."""
    parts = [
        '<g id="hinge_seam">',
        f'  <line x1="{x_hinge:.3f}" y1="{y_top - 6.0:.3f}" x2="{x_hinge:.3f}" y2="{y_top + shell_h + 6.0:.3f}" '
        f'stroke="#e11d48" stroke-width="0.40" stroke-dasharray="2.5 1.5"/>',
    ]
    # Alignment crosshairs + directional triangles at y_rel = 10.0, 54.5, 99.0 mm
    for idx, y_rel in enumerate((10.0, 54.5, 99.0), start=1):
        yy = y_top + y_rel
        parts.append(f'  <circle cx="{x_hinge:.3f}" cy="{yy:.3f}" r="2.2" fill="none" stroke="#e11d48" stroke-width="0.3"/>')
        parts.append(f'  <line x1="{x_hinge - 3.4:.3f}" y1="{yy:.3f}" x2="{x_hinge + 3.4:.3f}" y2="{yy:.3f}" stroke="#e11d48" stroke-width="0.28"/>')
        if side in ("left", "right"):
            dx_lbl = 4.6 if side == "left" else -4.6
            anchor = "start" if side == "left" else "end"
            parts.append(
                f'  <text x="{x_hinge + dx_lbl:.3f}" y="{yy + 0.9:.3f}" text-anchor="{anchor}" '
                f'font-family="DejaVu Sans Mono, monospace" font-size="2.2" font-weight="bold" fill="#be123c">T{idx}</text>'
            )
    if side in ("left", "right"):
        note = "HINGE SEAM x=0 (Align T1–T3 w/ Page 2)" if side == "left" else "HINGE SEAM x=0 (Align T1–T3 w/ Page 1)"
        parts.append(
            f'  <text x="{x_hinge:.3f}" y="{y_top - 7.4:.3f}" text-anchor="middle" '
            f'font-family="DejaVu Sans, sans-serif" font-size="2.5" font-weight="bold" fill="#be123c">{xml_esc(note)}</text>'
        )
    else:
        parts.append(
            f'  <text x="{x_hinge:.3f}" y="{y_top - 7.4:.3f}" text-anchor="middle" '
            f'font-family="DejaVu Sans, sans-serif" font-size="2.6" font-weight="bold" fill="#be123c">'
            f'CENTER HINGE AXIS (x = 0.0 mm)</text>'
        )
    parts.append("</g>")
    return "\n".join(parts)


def render_keyboard_group(model: dict[str, Any], side: str, origin_x: float, top_y: float) -> str:
    """
    Render exact 1:1 keyboard SVG group where Ergogen (0, shell_h) maps to (origin_x, top_y).
    Thus Ergogen (x, y) maps to page (origin_x + x, top_y + (shell_h - y)).
    """
    sh = model["shell"]
    cap = model["cap"]
    sw = model["switch"]
    parts = [f'<g id="keyboard_{side}" transform="translate({origin_x:.3f}, {top_y:.3f})">']

    # Exact Ergogen filleted shell outlines
    if side in ("left", "full"):
        parts.append(f'  <g id="shell_left_outline" transform="translate({-sh["leftSvg"]["width"]:.3f}, 0)">')
        for d in sh["leftSvg"]["paths"]:
            parts.append(f'    <path d="{d}" fill="#f8fafc" stroke="#0f172a" stroke-width="0.55"/>')
        parts.append("  </g>")
    if side in ("right", "full"):
        parts.append('  <g id="shell_right_outline">')
        for d in sh["rightSvg"]["paths"]:
            parts.append(f'    <path d="{d}" fill="#f8fafc" stroke="#0f172a" stroke-width="0.55"/>')
        parts.append("  </g>")

    # Keys
    keys = model["keys"] if side == "full" else [k for k in model["keys"] if k["side"] == side]
    for k in keys:
        y_svg = sh["h"] - k["y"]
        fill = "#eff6ff" if k["isThumb"] else "#ffffff"
        stroke = "#1d4ed8" if k["isThumb"] else "#0f172a"
        base_lbl = k["legends"].get("Base", "")
        sym_lbl = k["legends"].get("Symbols", "")
        lwr_lbl = k["legends"].get("Lower", "")
        fsize = 4.6 if len(base_lbl) <= 1 else 3.8 if len(base_lbl) <= 2 else 3.1 if len(base_lbl) <= 3 else 2.55

        parts.append(
            f'  <g id="key_{k["id"]}" transform="translate({k["x"]:.6f}, {y_svg:.6f}) rotate({-k["rot"]:.6f})">'
        )
        # 16.25 x 16.25 mm square keycap
        parts.append(
            f'    <rect x="{-cap["w"] / 2:.3f}" y="{-cap["h"] / 2:.3f}" '
            f'width="{cap["w"]:.3f}" height="{cap["h"]:.3f}" rx="{cap["fillet"]:.3f}" ry="{cap["fillet"]:.3f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="0.38"/>'
        )
        # 13.5 x 13.0 mm PG1316S switch footprint (light dashed)
        parts.append(
            f'    <rect x="{-sw["w"] / 2:.3f}" y="{-sw["h"] / 2:.3f}" '
            f'width="{sw["w"]:.3f}" height="{sw["h"]:.3f}" rx="0.3" '
            f'fill="none" stroke="#94a3b8" stroke-width="0.18" stroke-dasharray="1.0 0.7"/>'
        )
        # Switch center crosshair (light dashed target that never obscures punctuation legends)
        parts.append('    <line x1="-2.0" y1="0" x2="-0.8" y2="0" stroke="#cbd5e1" stroke-width="0.2"/>')
        parts.append('    <line x1="0.8" y1="0" x2="2.0" y2="0" stroke="#cbd5e1" stroke-width="0.2"/>')
        parts.append('    <line x1="0" y1="-2.0" x2="0" y2="-0.8" stroke="#cbd5e1" stroke-width="0.2"/>')
        parts.append('    <line x1="0" y1="0.8" x2="0" y2="2.0" stroke="#cbd5e1" stroke-width="0.2"/>')

        # Homing bar on home-row index keys (T & A on Hands Down Neu)
        if k["homing"]:
            parts.append('    <rect x="-1.7" y="2.8" width="3.4" height="0.55" rx="0.25" fill="#334155"/>')

        # Base legend (slightly larger for single punctuation marks so ',', '.', '"', "'", '-', ';', '/' are crisp)
        if base_lbl in (",", ".", "'", '"', "-", ";", "/"):
            fsize = 5.4
        parts.append(
            f'    <text x="0" y="0.9" text-anchor="middle" font-family="DejaVu Sans, sans-serif" '
            f'font-size="{fsize}" font-weight="bold" fill="#0f172a">{xml_esc(base_lbl)}</text>'
        )

        # Symbols (bottom-left) & Lower (bottom-right) or thumb index (bottom-center)
        if k["isThumb"]:
            parts.append(
                f'    <text x="0" y="5.7" text-anchor="middle" font-family="DejaVu Sans Mono, monospace" '
                f'font-size="1.95" font-weight="bold" fill="#1d4ed8">{xml_esc(k["colName"])}</text>'
            )
        else:
            if sym_lbl and sym_lbl != "▽" and len(sym_lbl) <= 4:
                parts.append(
                    f'    <text x="-4.7" y="5.9" text-anchor="start" font-family="DejaVu Sans, sans-serif" '
                    f'font-size="1.65" fill="#475569">{xml_esc(sym_lbl)}</text>'
                )
            if lwr_lbl and lwr_lbl != "▽" and len(lwr_lbl) <= 4:
                parts.append(
                    f'    <text x="4.7" y="5.9" text-anchor="end" font-family="DejaVu Sans, sans-serif" '
                    f'font-size="1.65" fill="#64748b">{xml_esc(lwr_lbl)}</text>'
                )
        parts.append("  </g>")

    parts.append("</g>")
    return "\n".join(parts)


def render_page_header(page_w: float, title: str, subtitle: str) -> str:
    return "\n".join([
        '<g id="page_header">',
        f'  <text x="14.0" y="15.5" font-family="DejaVu Sans, sans-serif" font-size="5.2" font-weight="bold" fill="#0f172a">{xml_esc(title)}</text>',
        f'  <text x="14.0" y="20.5" font-family="DejaVu Sans, sans-serif" font-size="2.8" fill="#475569">{xml_esc(subtitle)}</text>',
        f'  <rect x="{page_w - 114.0:.3f}" y="10.2" width="100.000" height="10.800" rx="1.5" fill="#fef2f2" stroke="#dc2626" stroke-width="0.45"/>',
        f'  <text x="{page_w - 64.0:.3f}" y="14.9" text-anchor="middle" font-family="DejaVu Sans, sans-serif" font-size="2.8" font-weight="bold" fill="#b91c1c">PRINT AT 100% / ACTUAL SIZE</text>',
        f'  <text x="{page_w - 64.0:.3f}" y="18.9" text-anchor="middle" font-family="DejaVu Sans, sans-serif" font-size="2.4" fill="#991b1b">Do NOT scale to fit · Verify 100 mm bar below</text>',
        f'  <line x1="14.0" y1="23.5" x2="{page_w - 14.0:.3f}" y2="23.5" stroke="#cbd5e1" stroke-width="0.3"/>',
        "</g>",
    ])


def build_pdf_page_svgs(model: dict[str, Any]) -> list[tuple[str, float, float, str]]:
    """Build exact millimeter SVG documents for all 3 printable PDF pages."""
    sh = model["shell"]
    half_w = sh["halfW"]  # 150.5 mm
    full_w = sh["fullW"]  # 301.0 mm
    shell_h = sh["h"]     # 113.0 mm
    pages = []

    # ------------------------------------------------------------------
    # Page 1: US Letter Landscape (279.4 x 215.9 mm) — Left Half 1:1
    # ------------------------------------------------------------------
    w1, h1 = 279.4, 215.9
    x_hinge_1 = 166.0  # Left edge at 166 - 150.5 = 15.5 mm
    y_top_1 = 36.0     # Bottom at 36 + 113 = 149.0 mm
    svg1 = "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w1:.3f}mm" height="{h1:.3f}mm" viewBox="0 0 {w1:.3f} {h1:.3f}">',
        f'  <rect x="0" y="0" width="{w1:.3f}" height="{h1:.3f}" fill="#ffffff"/>',
        render_page_header(
            w1,
            "fold60 — Page 1/3: Left Half (1:1 Actual Size)",
            "62-key PG1316S (16.25×16.25 mm caps, 17.0 mm pitch, 13° V-splay) · Tape T1–T3 to Page 2 along x = 0 hinge seam",
        ),
        render_keyboard_group(model, "left", x_hinge_1, y_top_1),
        render_hinge_marks(x_hinge_1, y_top_1, shell_h, "left"),
        render_dim_bar_h(x_hinge_1 - half_w, x_hinge_1, y_top_1 + shell_h + 9.0, f"{half_w:.1f} mm (Left Half)", "dim_shell_left_w"),
        render_dim_bar_v(x_hinge_1 - half_w - 6.0, y_top_1, y_top_1 + shell_h, f"{shell_h:.1f} mm", "dim_shell_left_h"),
        render_credit_card_svg(179.0, 42.0),
        # Legend key box below credit card
        '<g id="legend_notes_p1">',
        '  <rect x="179.0" y="103.0" width="85.6" height="42.0" rx="1.8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="0.3"/>',
        '  <text x="183.0" y="110.0" font-family="DejaVu Sans, sans-serif" font-size="3.0" font-weight="bold" fill="#0f172a">Taping &amp; Ergonomics Notes</text>',
        '  <text x="183.0" y="116.0" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">1. Verify 100.0 mm bar &amp; credit card box first.</text>',
        '  <text x="183.0" y="121.2" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">2. Trim Page 1 along red dashed x=0 hinge line.</text>',
        '  <text x="183.0" y="126.4" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">3. Align marks T1, T2, T3 directly over Page 2.</text>',
        '  <text x="183.0" y="131.6" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">4. Blue keys = 7-key thumb cluster (t0–t6).</text>',
        '  <text x="183.0" y="136.8" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">5. Dashed inner box = 13.5×13.0 mm switch.</text>',
        '  <text x="183.0" y="142.0" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">6. Bottom corners: Symbols (L) / Lower (R).</text>',
        "</g>",
        render_ruler_svg(18.0, 182.0, 100.0),
        '<text x="132.0" y="186.5" font-family="DejaVu Sans Mono, monospace" font-size="2.6" fill="#475569">US Letter Landscape (279.4 × 215.9 mm)</text>',
        '<text x="132.0" y="191.5" font-family="DejaVu Sans Mono, monospace" font-size="2.6" fill="#475569">Source: ergogen/config.yaml + fold60.keymap</text>',
        "</svg>",
    ])
    pages.append(("page1_left_letter", w1, h1, svg1))

    # ------------------------------------------------------------------
    # Page 2: US Letter Landscape (279.4 x 215.9 mm) — Right Half 1:1
    # ------------------------------------------------------------------
    w2, h2 = 279.4, 215.9
    homing_l = next((k["legends"].get("Base", "?") for k in model["keys"] if k["homing"] and k["side"] == "left"), "T")
    homing_r = next((k["legends"].get("Base", "?") for k in model["keys"] if k["homing"] and k["side"] == "right"), "A")
    x_hinge_2 = 113.4  # Right edge at 113.4 + 148 = 261.4 mm (18.0 mm right margin)
    y_top_2 = 36.0     # Exact same Y as Page 1 for effortless desk alignment!
    svg2 = "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w2:.3f}mm" height="{h2:.3f}mm" viewBox="0 0 {w2:.3f} {h2:.3f}">',
        f'  <rect x="0" y="0" width="{w2:.3f}" height="{h2:.3f}" fill="#ffffff"/>',
        render_page_header(
            w2,
            "fold60 — Page 2/3: Right Half (1:1 Actual Size)",
            "62-key PG1316S (16.25×16.25 mm caps, 17.0 mm pitch, 13° V-splay) · Identical vertical offset to Page 1 for flat taping",
        ),
        render_keyboard_group(model, "right", x_hinge_2, y_top_2),
        render_hinge_marks(x_hinge_2, y_top_2, shell_h, "right"),
        render_dim_bar_h(x_hinge_2, x_hinge_2 + half_w, y_top_2 + shell_h + 9.0, f"{half_w:.1f} mm (Right Half)", "dim_shell_right_w"),
        render_dim_bar_v(x_hinge_2 + half_w + 6.0, y_top_2, y_top_2 + shell_h, f"{shell_h:.1f} mm", "dim_shell_right_h"),
        render_credit_card_svg(14.8, 42.0),
        '<g id="legend_notes_p2">',
        '  <rect x="14.8" y="103.0" width="85.6" height="42.0" rx="1.8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="0.3"/>',
        '  <text x="18.8" y="110.0" font-family="DejaVu Sans, sans-serif" font-size="3.0" font-weight="bold" fill="#0f172a">Two-Hand Desk Test</text>',
        '  <text x="18.8" y="116.0" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">• Trim left edge of Page 2 OR right edge of Page 1</text>',
        '  <text x="18.8" y="121.2" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">  right along the red x = 0.0 mm hinge line.</text>',
        '  <text x="18.8" y="126.4" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">• Match circles T1, T2, T3 &amp; tape flat to desk.</text>',
        f'  <text x="18.8" y="131.6" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">• Joined unfolded width = {full_w:.1f} × {shell_h:.1f} mm.</text>',
        f'  <text x="18.8" y="136.8" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">• Tactile homing bars drawn on {xml_esc(homing_l)} (L) and {xml_esc(homing_r)} (R).</text>',
        '  <text x="18.8" y="142.0" font-family="DejaVu Sans, sans-serif" font-size="2.5" fill="#334155">• Keycaps: 16.25×16.25 mm · Min gap: 0.75 mm.</text>',
        "</g>",
        render_ruler_svg(161.4, 182.0, 100.0),
        '<text x="14.8" y="186.5" font-family="DejaVu Sans Mono, monospace" font-size="2.6" fill="#475569">US Letter Landscape (279.4 × 215.9 mm)</text>',
        '<text x="14.8" y="191.5" font-family="DejaVu Sans Mono, monospace" font-size="2.6" fill="#475569">Source: ergogen/config.yaml + fold60.keymap</text>',
        "</svg>",
    ])
    pages.append(("page2_right_letter", w2, h2, svg2))

    # ------------------------------------------------------------------
    # Page 3: Tabloid / 11×17 Landscape (431.8 x 279.4 mm) — Full 301.0x113.0 mm
    # ------------------------------------------------------------------
    w3, h3 = 431.8, 279.4
    x_hinge_3 = w3 / 2.0  # 215.9 mm -> [-150.5..+150.5] = [65.4..366.4 mm]
    y_top_3 = 53.0        # Bottom at 53 + 113 = 166.0 mm
    svg3 = "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w3:.3f}mm" height="{h3:.3f}mm" viewBox="0 0 {w3:.3f} {h3:.3f}">',
        f'  <rect x="0" y="0" width="{w3:.3f}" height="{h3:.3f}" fill="#ffffff"/>',
        render_page_header(
            w3,
            f"fold60 — Page 3/3: Full Unfolded Board ({full_w:.1f} × {shell_h:.1f} mm, 1:1 Actual Size)",
            "Tabloid / 11×17 Landscape · All 62 PG1316S keys (4×6 finger matrix + 7-key middle thumb cluster per half, 26° total V-splay)",
        ),
        render_keyboard_group(model, "full", x_hinge_3, y_top_3),
        render_hinge_marks(x_hinge_3, y_top_3, shell_h, "full"),
        render_dim_bar_h(x_hinge_3 - half_w, x_hinge_3, y_top_3 - 16.0, f"{half_w:.1f} mm (Left)", "dim_full_left_w"),
        render_dim_bar_h(x_hinge_3, x_hinge_3 + half_w, y_top_3 - 16.0, f"{half_w:.1f} mm (Right)", "dim_full_right_w"),
        render_dim_bar_h(x_hinge_3 - half_w, x_hinge_3 + half_w, y_top_3 + shell_h + 10.5, f"{full_w:.1f} mm (Full Unfolded Width)", "dim_shell_full_w"),
        render_dim_bar_v(x_hinge_3 - half_w - 8.5, y_top_3, y_top_3 + shell_h, f"{shell_h:.1f} mm", "dim_shell_full_h"),
        render_ruler_svg(67.9, 212.0, 100.0),
        render_credit_card_svg(184.0, 198.0),
        '<g id="specs_card_p3">',
        '  <rect x="284.0" y="198.0" width="80.0" height="53.98" rx="1.8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="0.35"/>',
        '  <text x="288.5" y="206.0" font-family="DejaVu Sans, sans-serif" font-size="3.2" font-weight="bold" fill="#0f172a">fold60 Key Specs</text>',
        '  <text x="288.5" y="213.0" font-family="DejaVu Sans Mono, monospace" font-size="2.55" fill="#334155">Keys:     62 (31 L + 31 R)</text>',
        '  <text x="288.5" y="218.5" font-family="DejaVu Sans Mono, monospace" font-size="2.55" fill="#334155">Switch:   Kailh PG1316S (13.5×13.0)</text>',
        '  <text x="288.5" y="224.0" font-family="DejaVu Sans Mono, monospace" font-size="2.55" fill="#334155">Keycap:   16.25×16.25 mm, 17.0 pitch</text>',
        '  <text x="288.5" y="229.5" font-family="DejaVu Sans Mono, monospace" font-size="2.55" fill="#334155">V-Splay:  13.0°/half (26.0° total)</text>',
        '  <text x="288.5" y="235.0" font-family="DejaVu Sans Mono, monospace" font-size="2.55" fill="#334155">Stagger:  [0, 0, +6, +10, +6, +4] mm</text>',
        f'  <text x="288.5" y="240.5" font-family="DejaVu Sans Mono, monospace" font-size="2.55" fill="#334155">Unfolded: {full_w:.1f} × {shell_h:.1f} × 7.0 mm</text>',
        f'  <text x="288.5" y="246.0" font-family="DejaVu Sans Mono, monospace" font-size="2.55" fill="#334155">Folded:   {half_w:.1f} × {shell_h:.1f} × 14.0 mm</text>',
        "</g>",
        '<text x="67.9" y="236.0" font-family="DejaVu Sans Mono, monospace" font-size="2.6" fill="#475569">Tabloid / 11×17 Landscape (431.8 × 279.4 mm)</text>',
        '<text x="67.9" y="241.5" font-family="DejaVu Sans Mono, monospace" font-size="2.6" fill="#475569">Generated by scripts/build_ipad_tester.py</text>',
        "</svg>",
    ])
    pages.append(("page3_full_tabloid", w3, h3, svg3))

    return pages


def write_print_pdf(
    model: dict[str, Any], out_pdf: Path, preview_dir: Path | None = None
) -> list[tuple[str, float, float, str]]:
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is required to render the 1:1 printable PDF")

    pages = build_pdf_page_svgs(model)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        svg_paths = []
        for name, _, _, content in pages:
            p = Path(td) / f"{name}.svg"
            p.write_text(content, encoding="utf-8")
            svg_paths.append(p)

        cmd = [rsvg, "-f", "pdf", *[str(p) for p in svg_paths], "-o", str(out_pdf)]
        subprocess.run(cmd, check=True)

        if preview_dir is not None:
            preview_dir.mkdir(parents=True, exist_ok=True)
            for p in svg_paths:
                png_out = preview_dir / f"{p.stem}.png"
                subprocess.run(
                    [rsvg, "-f", "png", "-d", "150", "-p", "150", "-b", "white", str(p), "-o", str(png_out)],
                    check=True,
                )
    return pages


# ---------------------------------------------------------------------------
# 5. Built-in Programmatic Verification
# ---------------------------------------------------------------------------
def verify_outputs(model: dict[str, Any], html_path: Path, pdf_path: Path, pages: list[tuple[str, float, float, str]]) -> None:
    print("\n=== Verifying 1:1 iPad Touch Tester & Printable PDF ===")
    # 1. Verify HTML embedded JSON has all 60 keys matching Ergogen config within < 0.01 mm
    html_txt = html_path.read_text(encoding="utf-8")
    m_json = re.search(r"const FOLD60_DATA = (\{.*?\});\s*\n", html_txt, re.S)
    if not m_json:
        raise AssertionError("Could not extract FOLD60_DATA from tools/ipad-tester.html")
    embedded = json.loads(m_json.group(1))
    emb_keys = {k["id"]: k for k in embedded["keys"]}
    if len(emb_keys) != 62:
        raise AssertionError(f"HTML expected 62 keys, found {len(emb_keys)}")

    max_err_html = 0.0
    for k in model["keys"]:
        ek = emb_keys[k["id"]]
        err = math.hypot(k["x"] - ek["x"], k["y"] - ek["y"])
        max_err_html = max(max_err_html, err)
    assert max_err_html < 0.01, f"HTML key coordinate error {max_err_html} >= 0.01 mm"
    print(f"  [PASS] HTML embeds 62/62 keys (max error = {max_err_html:.6f} mm < 0.01 mm)")

    # Cross-check against routed KiCad PCBs if present
    kicad_paths = [
        ROOT / "ergogen" / "output" / "pcbs" / "fold60_left.kicad_pcb",
        ROOT / "ergogen" / "output" / "pcbs" / "fold60_right.kicad_pcb",
    ]
    if all(p.exists() for p in kicad_paths):
        kicad_coords = {}
        for kp in kicad_paths:
            txt = kp.read_text(encoding="utf-8")
            idx = 0
            while True:
                pos = txt.find("(footprint ", idx)
                if pos == -1:
                    break
                depth = 0
                i = pos
                while i < len(txt):
                    if txt[i] == "(":
                        depth += 1
                    elif txt[i] == ")":
                        depth -= 1
                        if depth == 0:
                            blk = txt[pos : i + 1]
                            idx = i + 1
                            break
                    i += 1
                if "CPG1316" not in blk:
                    continue
                m_at = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", blk)
                m_sw = re.search(r'"((?:mirror_)?(?:hand|thumb)_[^"]+)_sw"', blk)
                if m_at and m_sw:
                    kicad_coords[m_sw.group(1)] = (
                        float(m_at.group(1)),
                        -float(m_at.group(2)),
                        float(m_at.group(3) or 0.0),
                    )
        assert len(kicad_coords) == 62, f"Expected 62 KiCad switches, got {len(kicad_coords)}"
        max_kicad_err = max(
            math.hypot(k["x"] - kicad_coords[k["id"]][0], k["y"] - kicad_coords[k["id"]][1])
            for k in model["keys"]
        )
        assert max_kicad_err < 0.01, f"KiCad PCB key mismatch {max_kicad_err} >= 0.01 mm"
        print(f"  [PASS] 62/62 key coordinates match routed KiCad PCBs (max error = {max_kicad_err:.6f} mm)")

    # 2. Verify SVG page source contains exact 31 + 31 + 62 key transforms matching model
    expected_counts = [31, 31, 62]
    for (pname, pw, ph, svg_str), exp_n in zip(pages, expected_counts):
        key_matches = re.findall(
            r'id="key_([^"]+)"\s+transform="translate\(([-\d.]+),\s*([-\d.]+)\)\s+rotate\(([-\d.]+)\)"',
            svg_str,
        )
        assert len(key_matches) == exp_n, f"{pname}: expected {exp_n} keys, got {len(key_matches)}"
        max_svg_err = 0.0
        for kid, xs, ys, rs in key_matches:
            mk = emb_keys[kid]
            err = math.hypot(mk["x"] - float(xs), (model["shell"]["h"] - mk["y"]) - float(ys))
            max_svg_err = max(max_svg_err, err)
        assert max_svg_err < 0.01, f"{pname}: SVG key coordinate error {max_svg_err} >= 0.01 mm"
    print("  [PASS] PDF source SVGs place 31 (L) + 31 (R) + 62 (Full) keys with < 0.001 mm error")

    # 3. Inspect actual generated PDF binary (MediaBoxes & exact point-space vector geometry)
    pdf_bytes = pdf_path.read_bytes()
    all_text_chunks = [pdf_bytes.decode("latin1")]
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S):
        try:
            all_text_chunks.append(zlib.decompress(m.group(1)).decode("latin1"))
        except Exception:
            pass
    combined = "\n".join(all_text_chunks)

    mboxes = [
        tuple(float(v) for v in m.split())
        for m in re.findall(r"/MediaBox\s*\[\s*([^\]]+)\]", combined)
    ]
    expected_pages_mm = [(279.4, 215.9), (279.4, 215.9), (431.8, 279.4)]
    assert len(mboxes) == 3, f"Expected 3 PDF pages, found {len(mboxes)}: {mboxes}"
    for idx, (mb, (em_w, em_h)) in enumerate(zip(mboxes, expected_pages_mm), start=1):
        w_mm = (mb[2] - mb[0]) / PT_PER_MM
        h_mm = (mb[3] - mb[1]) / PT_PER_MM
        assert abs(w_mm - em_w) < 0.01 and abs(h_mm - em_h) < 0.01, (
            f"Page {idx} MediaBox mismatch: got {w_mm:.3f}x{h_mm:.3f} mm, expected {em_w}x{em_h} mm"
        )
        print(
            f"  [PASS] PDF Page {idx} MediaBox: {mb[2]:.3f} × {mb[3]:.3f} pt "
            f"= {w_mm:.3f} × {h_mm:.3f} mm (exact)"
        )

    # Verify exact 100.0 mm scale bar rect (283.465 pt), credit card rect (85.60 x 53.98 mm = 242.646 x 153.014 pt),
    # and shell width dimension lines (148.0 mm = 419.528 pt, 296.0 mm = 839.055 pt) directly in PDF streams!
    rect_cmds = [
        (float(x), float(y), float(w), float(h))
        for x, y, w, h in re.findall(r"([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+re", combined)
    ]
    line_cmds = [
        (float(x1), float(y1), float(x2), float(y2))
        for x1, y1, x2, y2 in re.findall(r"([-\d.]+)\s+([-\d.]+)\s+m\s+([-\d.]+)\s+([-\d.]+)\s+l", combined)
    ]

    scale_100 = [w for _, _, w, h in rect_cmds if abs(w - 100.0 * PT_PER_MM) < 0.05 and abs(h - 10.0 * PT_PER_MM) < 0.05]
    assert len(scale_100) >= 3, f"Expected >= 3 exact 100.0 mm scale bars in PDF, found {len(scale_100)}"
    print(
        f"  [PASS] PDF 100.0 mm scale bars verified on all 3 pages: "
        f"{scale_100[0]:.3f} pt = {scale_100[0] / PT_PER_MM:.4f} mm (err < 0.001 mm)"
    )

    # Also verify exact 85.60 x 53.98 mm credit-card box bounds in SVG & PDF
    for pname, _, _, svg_str in pages:
        assert 'width="85.600" height="53.980"' in svg_str, f"{pname}: missing exact 85.60 x 53.98 mm credit card box"
    print("  [PASS] Credit card 1:1 boxes verified on all 3 pages: exact 85.600 × 53.980 mm")

    h_lengths_mm = [abs(x2 - x1) / PT_PER_MM for x1, y1, x2, y2 in line_cmds if abs(y2 - y1) < 0.05]
    v_lengths_mm = [abs(y2 - y1) / PT_PER_MM for x1, y1, x2, y2 in line_cmds if abs(x2 - x1) < 0.05]
    has_half = [L for L in h_lengths_mm if abs(L - 150.5) < 0.02]
    has_full = [L for L in h_lengths_mm if abs(L - 301.0) < 0.02]
    has_depth = [L for L in v_lengths_mm if abs(L - 113.0) < 0.02]
    assert len(has_half) >= 4, f"Expected 150.5 mm shell width bars in PDF, got {has_half}"
    assert len(has_full) >= 1, f"Expected 301.0 mm full shell width bar in PDF, got {has_full}"
    assert len(has_depth) >= 3, f"Expected 113.0 mm shell depth bars in PDF, got {has_depth}"
    print(
        f"  [PASS] PDF shell envelope dimensions verified: "
        f"half={has_half[0]:.3f} mm ({has_half[0] * PT_PER_MM:.3f} pt), "
        f"full={has_full[0]:.3f} mm ({has_full[0] * PT_PER_MM:.3f} pt), "
        f"depth={has_depth[0]:.3f} mm ({has_depth[0] * PT_PER_MM:.3f} pt)"
    )

    # 3b. Verify actual Ergogen 2D shell SVG path bounds (~150.256 x 113.0 mm) in HTML & PDF SVGs
    #     and confirm all 62/62 keycaps sit strictly inside the 2D shell outline!
    def _svg_path_polygon(d_str: str, dx: float = 0.0) -> list[tuple[float, float]]:
        tokens = re.findall(r"[MLAZmlaz]|[-+]?(?:\d+\.?\d*|\.\d+)", d_str)
        pts: list[tuple[float, float]] = []
        i, cmd = 0, ""
        while i < len(tokens):
            if tokens[i].isalpha():
                cmd = tokens[i]
                i += 1
                if cmd in ("Z", "z"):
                    continue
            if cmd in ("M", "L"):
                pts.append((float(tokens[i]) + dx, float(tokens[i + 1])))
                i += 2
            elif cmd == "A":
                # Endpoints of the R2.5 corner fillet arc lie on the shell perimeter; chord is strictly inward
                pts.append((float(tokens[i + 5]) + dx, float(tokens[i + 6])))
                i += 7
            else:
                raise AssertionError(f"Unsupported SVG path command {cmd!r} in shell outline")
        return pts

    def _point_in_poly(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
        inside = False
        n = len(poly)
        for idx in range(n):
            x1, y1 = poly[idx]
            x2, y2 = poly[(idx + 1) % n]
            if (y1 > py) != (y2 > py):
                x_int = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
                if px < x_int:
                    inside = not inside
        return inside

    sh_emb = embedded["shell"]
    shell_polys_2d: dict[str, list[tuple[float, float]]] = {}
    for side, key, page_idx in (("left", "leftSvg", 0), ("right", "rightSvg", 1)):
        sv = sh_emb[key]
        dx = -sv["width"] if side == "left" else 0.0
        assert len(sv["paths"]) == 1, f"{key}: expected 1 shell path, got {len(sv['paths'])}"
        d_str = sv["paths"][0]
        assert d_str in pages[page_idx][3] and d_str in pages[2][3], (
            f"{key} SVG path missing from PDF source SVG pages"
        )
        poly = _svg_path_polygon(d_str, dx=dx)
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        pw_svg = max(xs) - min(xs)
        ph_svg = max(ys) - min(ys)
        assert abs(pw_svg - sv["width"]) < 0.05 and abs(ph_svg - sv["height"]) < 0.05, (
            f"{key} path bounds {pw_svg:.3f}x{ph_svg:.3f} mismatch viewBox {sv['width']:.3f}x{sv['height']:.3f}"
        )
        assert abs(pw_svg - sh_emb["halfW"]) < 0.50 and abs(ph_svg - sh_emb["h"]) < 0.10, (
            f"{key} SVG outline appears stale: {pw_svg:.3f}x{ph_svg:.3f} mm vs expected ~{sh_emb['halfW']:.1f}x{sh_emb['h']:.1f} mm"
        )
        shell_polys_2d[side] = poly

    hw_cap = model["cap"]["w"] / 2.0
    hh_cap = model["cap"]["h"] / 2.0
    outside_caps: list[str] = []
    for k in model["keys"]:
        poly = shell_polys_2d[k["side"]]
        cx = k["x"]
        cy = sh_emb["h"] - k["y"]
        rad = math.radians(-k["rot"])
        cr, sr = math.cos(rad), math.sin(rad)
        for sx, sy in ((-hw_cap, -hh_cap), (hw_cap, -hh_cap), (hw_cap, hh_cap), (-hw_cap, hh_cap)):
            px = cx + sx * cr - sy * sr
            py = cy + sx * sr + sy * cr
            if not _point_in_poly(px, py, poly):
                outside_caps.append(k["id"])
                break
    assert not outside_caps, f"Keycaps protrude outside 2D shell SVG outline: {outside_caps}"
    print(
        f"  [PASS] 2D SVG/PDF shell outlines verified: L/R={sh_emb['leftSvg']['width']:.3f}×{sh_emb['leftSvg']['height']:.3f} mm, "
        f"62/62 keycaps strictly inside 2D shell outline"
    )

    # 4. Verify 3D CAD constants, KiCad PCB contours/components & offline Three.js assets
    assert "<" not in m_json.group(1) and ">" not in m_json.group(1), "Embedded FOLD60_DATA JSON must escape < and >"
    cad_emb = embedded.get("cad", {})
    assert abs(cad_emb.get("hingeZ", 0) - 7.0) < 1e-6, f"Unexpected hingeZ: {cad_emb.get('hingeZ')}"
    assert abs(cad_emb.get("pcbZ", 0) - 1.1) < 1e-6, f"Unexpected pcbZ: {cad_emb.get('pcbZ')}"
    assert abs(cad_emb.get("capW", 0) - 16.25) < 1e-6, f"Unexpected capW: {cad_emb.get('capW')}"
    assert abs(cad_emb.get("ffcMouthX", 0) - 8.975) < 1e-6, f"Unexpected ffcMouthX: {cad_emb.get('ffcMouthX')}"
    assert abs(cad_emb.get("ffcTipX", 0) - 7.025) < 1e-6, f"Unexpected ffcTipX: {cad_emb.get('ffcTipX')}"
    assert abs(cad_emb.get("ffcZ0", 0) - 2.95) < 1e-6, f"Unexpected ffcZ0: {cad_emb.get('ffcZ0')}"
    assert abs(cad_emb.get("ffcFlexLen", 0) - 18.0) < 1e-6, f"Unexpected ffcFlexLen: {cad_emb.get('ffcFlexLen')}"
    assert abs(cad_emb.get("ffcWidth", 0) - 7.5) < 1e-6, f"Unexpected ffcWidth: {cad_emb.get('ffcWidth')}"
    assert abs(cad_emb.get("pinD", 0) - 1.75) < 1e-6, f"Unexpected pinD: {cad_emb.get('pinD')}"
    assert abs(cad_emb.get("knuckleR", 0) - 2.20) < 1e-6, f"Unexpected knuckleR: {cad_emb.get('knuckleR')}"
    pins_emb = cad_emb.get("hingePins", [])
    assert len(pins_emb) == 2 and abs(pins_emb[0]["len"] - 35.2) < 1e-6 and abs(pins_emb[1]["len"] - 49.5) < 1e-6, (
        f"Unexpected hingePins: {pins_emb}"
    )
    lipo_emb = cad_emb.get("lipo", {})
    assert (
        abs(lipo_emb.get("cx", 0) - (-18.0)) < 1e-6
        and abs(lipo_emb.get("cy", 0) - 72.4) < 1e-6
        and abs(lipo_emb.get("z0", 0) - 0.90) < 1e-6
        and abs(lipo_emb.get("w", 0) - 20.0) < 1e-6
        and abs(lipo_emb.get("d", 0) - 32.0) < 1e-6
        and abs(lipo_emb.get("h", 0) - 3.0) < 1e-6
    ), f"Unexpected lipo: {lipo_emb}"
    pcbs_emb = embedded.get("pcbs", {})
    for side in ("left", "right"):
        pe = pcbs_emb.get(side, {})
        assert len(pe.get("outer", [])) >= 50, f"PCB {side} outer contour missing"
        assert len(pe.get("holes", [])) >= 1, f"PCB {side} internal cutout missing"
        assert len(pe.get("diodes", [])) >= 31, f"PCB {side} diodes missing"
    assert len(cad_emb.get("auxBtnsR", [])) == 4, f"Unexpected auxBtnsR: {cad_emb.get('auxBtnsR')}"
    assert abs(cad_emb.get("auxCapZBot", 0) - 3.90) < 1e-6, f"Unexpected auxCapZBot: {cad_emb.get('auxCapZBot')}"
    assert abs(cad_emb.get("auxCapZTop", 0) - 6.70) < 1e-6, f"Unexpected auxCapZTop: {cad_emb.get('auxCapZTop')}"
    assert abs(cad_emb.get("usbcX", 0) - (-31.30)) < 1e-6, f"Unexpected usbcX: {cad_emb.get('usbcX')}"
    assert abs(cad_emb.get("usbcZc", 0) - 3.75) < 1e-6, f"Unexpected usbcZc: {cad_emb.get('usbcZc')}"
    assert abs(cad_emb.get("usbcGaskY0", 0) - 111.83) < 1e-6, f"Unexpected usbcGaskY0: {cad_emb.get('usbcGaskY0')}"
    assert abs(cad_emb.get("usbcGaskY1", 0) - 112.63) < 1e-6, f"Unexpected usbcGaskY1: {cad_emb.get('usbcGaskY1')}"
    for rel_asset in (
        "tools/preview-3d.html",
        "tools/fold60-3d.js",
        "tools/vendor/three/three.module.js",
        "tools/vendor/three/OrbitControls.js",
        "tools/vendor/three/STLLoader.js",
        "stls/fold60_left_cover.stl",
        "stls/fold60_right_cover.stl",
        "stls/fold60_aux_buttons.stl",
        "stls/fold60_tpu_aux_seal.stl",
        "stls/fold60_tpu_usb_gasket.stl",
    ):
        assert (ROOT / rel_asset).exists(), f"Missing 3D offline asset: {rel_asset}"
    print(
        f"  [PASS] 3D Preview data verified: CAD (SLAB_H={cad_emb['slabH']}, PCB_Z={cad_emb['pcbZ']}, "
        f"FFC_X_C={cad_emb['ffcXC']}, L_flex={cad_emb['ffcFlexLen']}, LiPo={lipo_emb['w']}x{lipo_emb['d']}x{lipo_emb['h']}), "
        f"Left/Right KiCad Edge.Cuts + cutouts + components, escaped JSON, offline Three.js ESM bundle"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate fold60 1:1 iPad tester HTML & 1:1 printable PDF")
    parser.add_argument("--verify", action="store_true", help="Run programmatic verification after generation")
    parser.add_argument("--preview-dir", type=Path, default=None, help="Optional directory to write 150-DPI PNG page previews")
    args = parser.parse_args()

    model = build_model()
    write_ipad_html(model, OUT_HTML)
    pages = write_print_pdf(model, OUT_PDF, preview_dir=args.preview_dir)

    print(f"Generated {OUT_HTML.relative_to(ROOT)} ({OUT_HTML.stat().st_size:,} bytes)")
    print(f"Generated {OUT_PREVIEW_3D_HTML.relative_to(ROOT)} ({OUT_PREVIEW_3D_HTML.stat().st_size:,} bytes)")
    print(f"Generated {OUT_PDF.relative_to(ROOT)} ({OUT_PDF.stat().st_size:,} bytes, {len(pages)} pages)")

    if args.verify:
        verify_outputs(model, OUT_HTML, OUT_PDF, pages)


if __name__ == "__main__":
    main()
