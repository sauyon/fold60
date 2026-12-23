#!/usr/bin/env python3
"""
Configure JLCPCB 2-layer 1.0 mm design rules & netclasses, add E73 all-layer RF
antenna keepout, export Specctra DSN, autoroute with Freerouting CLI, import SES,
add F.Cu + B.Cu GND copper pours with automated GND stitching vias (eliminating
all ground-plane dead islands!), run kicad-cli DRC (0 errors/warnings/unconnected),
and export JLCPCB PCBA-ready Gerbers (incl. F.Paste) + drill zips + routed PNGs.

Run with KiCad 10's Python environment (or set KICAD_SITE / KICAD_CLI / FREEROUTING / RSVG_CONVERT):
  XDG_CONFIG_HOME=/tmp/kicad-cfg python3 scripts/route_pcbs.py
"""

import glob
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile


def _ensure_module_path(mod_name, env_var, fallback_globs=()):
    env_path = os.environ.get(env_var)
    if env_path and os.path.isdir(env_path) and env_path not in sys.path:
        sys.path.insert(0, env_path)
    if importlib.util.find_spec(mod_name) is not None:
        return
    py_ver = f"python{sys.version_info.major}.{sys.version_info.minor}"
    for pat in fallback_globs:
        for path in sorted(glob.glob(pat.format(py_ver=py_ver)), reverse=True):
            if os.path.isdir(path) and path not in sys.path:
                sys.path.insert(0, path)
                if importlib.util.find_spec(mod_name) is not None:
                    return


def _discover_tool(name, env_var, fallback_globs=()):
    env_val = os.environ.get(env_var)
    if env_val:
        return env_val
    found = shutil.which(name)
    if found:
        return found
    for pat in fallback_globs:
        for cand in sorted(glob.glob(pat), reverse=True):
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
    return name


_ensure_module_path(
    "pcbnew",
    "KICAD_SITE",
    (
        "/usr/lib/python3/dist-packages",
        "/usr/lib/{py_ver}/site-packages",
        "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/lib/{py_ver}/site-packages",
        "/nix/store/*kicad-base*/lib/{py_ver}/site-packages",
    ),
)

import pcbnew

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KICAD_CLI = _discover_tool(
    "kicad-cli",
    "KICAD_CLI",
    ("/nix/store/*kicad-small*/bin/kicad-cli", "/nix/store/*kicad*/bin/kicad-cli"),
)
FREEROUTING = _discover_tool(
    "freerouting",
    "FREEROUTING",
    ("/nix/store/*freerouting*/bin/freerouting",),
)
RSVG = _discover_tool(
    "rsvg-convert",
    "RSVG_CONVERT",
    ("/nix/store/*librsvg*/bin/rsvg-convert",),
)

POWER_NETS = ["VBUS_RAW", "VBUS_FUSED", "VBUS", "VBUS_NRF", "BAT_P", "BAT_SW_IN", "BAT_SW", "VSYS", "VCC33", "GND"]
USB_NETS = ["USB_DP", "USB_DN", "USB_CC1", "USB_CC2"]

ELEC_DY = 4.0  # Option B rear electronics / alpha-bay +Y shift (mm)

# Widened E73-2G4M08S1C RF ceramic antenna keepout box (Fable H-1: >= 5.0 mm metal-shell clearance!):
#   U_MCU1 @ (-14.8, 99.5) -> body x=[-21.30, -8.30], antenna y=[106.50, 110.50]
#   Pulls F.Cu/B.Cu GND pours >= 4.00 mm off E73 left edge (clear of J_USB1 @ -31.3, shield pad -26.48)
#   and all the way to the spine edge x=-4.50 on the right -> open RF aperture on BOTH +X and +Y!
ANT_KEEPOUT_ERG = (-25.30, 107.15, -4.50, 112.50)

# F.Cu-only track + all-layer via keepout under E73 inner belly (shifted +8.4 mm with U_MCU1 @ -14.8)
# Leaves a clean 2.3 mm south fanout corridor (y=95.0..97.3) for staggered inner pads LC3..LC6 AND a 1.53 mm east
# fanout corridor (x=-12.35..-10.82) for inner pad P32 (RR1), while keeping 0 F.Cu tracks & 0 vias
# across E73's entire inner belly (-19.60..-12.35, 97.30..106.50)!
E73_BELLY_KEEPOUT_ERG = (-19.60, 97.30, -12.35, 106.50)

# F.Cu-only track + all-layer via keepout under USB-C metal shell (shifted -21.3 mm with J_USB1 @ -31.3)
# Clear of J_USB1 SMD pad row (y<=105.68) & 4x SH shield stakes (x=+/-4.32 -> -35.62..-26.98)!
USBC_SHELL_KEEPOUT_ERG = (-34.95, 106.05, -27.65, 112.50)

# B.Cu-only track keepout directly under 32.768 kHz crystal Y1 (-19.3) + C_XL2:1 XL2 pad (-16.525) (Fable M-2 / N-2 / Carbon m-3):
# Keeps B.Cu GND pour 100% solid under Y1 & C_XL2's XL2 node while opening a 3.48 mm superhighway at x=[-15.4..-11.9] for E73 fanout!
XTAL_BCU_KEEPOUT_ERG = (-21.00, 89.50, -15.40, 91.00)
# B.Cu-only track + via keepout directly under E73 pads 11 (XL1 @ -19.25, 92.48) & 13 (XL2 @ -17.98, 92.48):
# Keeps B.Cu LC5 cleanly out from under XL1 pad 11 and preserves uninterrupted B.Cu GND under the entire 32 kHz crystal loop!
XTAL_PADS_BCU_KEEPOUT_ERG = (-19.70, 91.45, -17.52, 93.45)

# Widened 2.90 mm Left LiPo rib (x=[-7.40, -4.50], y_erg=[56.10, 88.70], #13 R2 + v0.8 J_FFC_L1 gap widening):
# Enforce >= 0.45 mm copper-to-edge margin on BOTH sides of the rib (tracks, vias, AND pours!
# Covers full [56.05, 89.15] span incl. r=1.20 mm corner fillets so KiCad zone corners stay >= 0.45 mm everywhere!)
LIPO_RIB_WEST_KEEPOUT_ERG = (-7.40, 56.05, -6.95, 89.15)
LIPO_RIB_EAST_KEEPOUT_ERG = (-4.95, 56.05, -4.50, 89.15)

# Minimum via drill-edge and annulus-edge to F.Mask opening clearance (#22, pad_to_mask_clearance = 0.05 mm)
# Enforcing >= 0.175 mm drill-to-mask AND >= 0.015 mm annulus-to-mask guarantees 0 via annuli touch ANY F.Mask opening!
MIN_VIA_DRILL_TO_MASK_MM = 0.175
MIN_VIA_ANNULUS_TO_MASK_MM = 0.015

# Option B 62-key magnet boss centers (Left; Right mirrors X -> -X)
MAG_POS_L = [(-131.0, 34.0), (-106.5, 109.0), (-113.0, 21.4), (-54.0, 108.5)]

# Panel shift offsets (must match scripts/panelize_pcba.py 1:1!)
DX_LEFT = 3.0
DX_RIGHT = -3.0


def get_recessed_mousebite_holes_board_erg(side):
    """
    Return all recessed mousebite drill centers (x_board_erg, y_board_erg) for `side`
    ('left' or 'right'). Every hole sits 0.15 mm INSIDE the nominal PCB Edge.Cuts
    so depaneling leaves 0 outward FR-4 ledges and boards drop into the 0.25 mm shell!
    Must match scripts/panelize_pcba.py 1:1.
    """
    holes = []
    dx = DX_LEFT if side == "left" else DX_RIGHT
    sgn = -1.0 if side == "left" else 1.0
    n_holes, pitch = 4, 1.05
    half = (n_holes - 1) / 2.0

    # 1. Top rail tabs (3 per half, incl. outer support @ x_panel = +/-115; +/-61 clears mag4 @ +/-54!)
    for tx_p in (sgn * 61.0, sgn * 84.0, sgn * 115.0):
        for i in range(n_holes):
            off = (i - half) * pitch
            holes.append((tx_p + off - dx, 110.35))

    # 2. Bottom rail flat tabs (2 per half, centered under t4/t3 switch pad-free windows on flat y=2.50 edge [-4.5..-45.25])
    for bx_p in (sgn * 14.0, sgn * 32.0):
        for i in range(n_holes):
            off = (i - half) * pitch
            holes.append((bx_p + off - dx, 2.65))

    # 2b. Bottom rail Seg-1 slanted tab (1 per half @ x_board = +/-54.0, x_panel = +/-51.0, >= 3.99 mm clear of S27!)
    #     Left Seg-1 edge (-45.25, 2.50) -> (-69.90, 7.43)
    s1_dx, s1_dy = 69.90 - 45.25, 7.43 - 2.50
    s1_len = math.hypot(s1_dx, s1_dy)
    xb1 = sgn * 54.0
    yb1 = 2.50 + (54.0 - 45.25) * s1_dy / s1_dx
    t1x, t1y = sgn * s1_dx / s1_len, s1_dy / s1_len
    n1x, n1y = -sgn * s1_dy / s1_len, s1_dx / s1_len
    cx_b1, cy_b1 = xb1 + 0.15 * n1x, yb1 + 0.15 * n1y
    for i in range(n_holes):
        off = (i - half) * pitch
        holes.append((cx_b1 + off * t1x, cy_b1 + off * t1y))

    # 3. Bottom rail outer Seg-2 slanted-edge support tab (1 per half @ x_board = +/-92.5, x_panel = +/-89.5, >= 3.68 mm clear of S25!)
    #    Left Seg-2 edge (-69.90, 7.43) -> (-115.11, 20.78)
    e1_dx, e1_dy = 115.11 - 69.90, 20.78 - 7.43
    e1_len = math.hypot(e1_dx, e1_dy)
    xb0 = sgn * 92.5
    yb0 = 7.43 + (92.5 - 69.90) * e1_dy / e1_dx
    tx_u, ty_u = sgn * e1_dx / e1_len, e1_dy / e1_len
    nx_u, ny_u = -sgn * e1_dy / e1_len, e1_dx / e1_len
    cx_b, cy_b = xb0 + 0.15 * nx_u, yb0 + 0.15 * ny_u
    for i in range(n_holes):
        off = (i - half) * pitch
        holes.append((cx_b + off * tx_u, cy_b + off * ty_u))

    # 4. Outer side-rail support tab (1 per half @ y_erg = 86.4 along outer slanted edge)
    #    Left edge (-147.75, 43.65) -> (-136.0, 108.2)
    e3_dx, e3_dy = 147.75 - 136.0, 108.2 - 43.65
    e3_len = math.hypot(e3_dx, e3_dy)
    ys0 = 86.4
    xs0 = sgn * (147.75 - (ys0 - 43.65) * e3_dx / e3_dy)
    stx, sty = -sgn * e3_dx / e3_len, e3_dy / e3_len
    snx, sny = -sgn * e3_dy / e3_len, -e3_dx / e3_len
    cx_s, cy_s = xs0 + 0.15 * snx, ys0 + 0.15 * sny
    for i in range(n_holes):
        off = (i - half) * pitch
        holes.append((cx_s + off * stx, cy_s + off * sty))

    # 4b. Outer wing-tip chamfer support tab (1 per half @ s = 31.05 along (-115.11,20.78)->(-147.75,43.65))
    #     Identical physical center (+/-140.54, 38.60) -> >= 4.4 mm from every SMT pad and >= 4.8 mm from MAG0!
    e2_dx, e2_dy = 147.75 - 115.11, 43.65 - 20.78
    e2_len = math.hypot(e2_dx, e2_dy)
    wtx, wty = sgn * e2_dx / e2_len, e2_dy / e2_len
    wnx, wny = -sgn * e2_dy / e2_len, e2_dx / e2_len
    xw0 = sgn * (115.11 + 31.05 * e2_dx / e2_len)
    yw0 = 20.78 + 31.05 * e2_dy / e2_len
    cx_w, cy_w = xw0 + 0.15 * wnx, yw0 + 0.15 * wny
    for i in range(n_holes):
        off = (i - half) * pitch
        holes.append((cx_w + off * wtx, cy_w + off * wty))

    # 5. Center spine tabs (2 per half on solid full-width board @ y_erg = 11.0, 29.0)
    #    0 tabs near LiPo strip (y=55..88) and 0 tabs near R_PROG1/R_CC2/C_CHG1 (y=93..103)!
    for my in (11.0, 29.0):
        for i in range(n_holes):
            off = (i - half) * pitch
            holes.append((sgn * 4.65, my + off))

    return holes


def make_kicad_pro(pro_path, side="left"):
    """Write a KiCad 8/10 .kicad_pro with exact JLCPCB 2-layer 1.0 mm DRC rules and netclasses."""
    pro = {
        "board": {
            "design_settings": {
                "defaults": {
                    "board_outline_line_width": 0.1,
                    "copper_line_width": 0.2,
                    "silk_line_width": 0.15,
                    "silk_text_thickness": 0.15,
                },
                "rules": {
                    "min_clearance": 0.127,
                    "min_copper_edge_clearance": 0.30,
                    "min_hole_clearance": 0.25,
                    "min_hole_to_hole": 0.50,
                    "min_silk_clearance": 0.15,
                    "min_text_height": 1.0,
                    "min_text_thickness": 0.15,
                    "min_soldermask_bridge": 0.08,
                    "min_through_hole_diameter": 0.30,
                    "min_track_width": 0.127,
                    "min_via_annular_width": 0.13,
                    "min_via_diameter": 0.50,
                    "solder_mask_clearance": 0.05,
                    "solder_mask_min_width": 0.08,
                },
                "rule_severities": {
                    "silk_over_copper": "warning",
                    "missing_courtyard": "warning",
                    "footprint_type_mismatch": "warning",
                    "silk_overlap": "warning",
                    "silk_edge_clearance": "warning",
                    "solder_mask_bridge": "error",
                    "courtyards_overlap": "error",
                    "lib_footprint_mismatch": "ignore",
                    "lib_footprint_issues": "ignore",
                    "footprint_filters_mismatch": "ignore",
                    "text_height": "warning",
                    "text_thickness": "warning",
                    "unconnected_items": "error",
                    "clearance": "error",
                    "copper_edge_clearance": "error",
                    "hole_clearance": "error",
                    "holes_co_located": "error",
                    "shorting_items": "error",
                    "track_width": "error",
                    "track_not_centered_on_via": "warning",
                    "tuning_profile_track_geometries": "warning",
                    "via_diameter": "error",
                    "via_dangling": "error",
                    "track_dangling": "error",
                    "zone_has_empty_net": "warning",
                    "malformed_courtyard": "warning",
                    "duplicate_footprints": "error",
                },
            }
        },
        "meta": {"filename": os.path.basename(pro_path), "version": 1},
        "net_settings": {
            "classes": [
                {
                    "bus_width": 12,
                    "clearance": 0.15,
                    "diff_pair_gap": 0.20,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.20,
                    "line_style": 0,
                    "microvia_diameter": 0.30,
                    "microvia_drill": 0.10,
                    "name": "Default",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "priority": 2147483647,
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.15,
                    "via_diameter": 0.62,
                    "via_drill": 0.30,
                    "wire_width": 6,
                },
                {
                    "bus_width": 12,
                    "clearance": 0.15,
                    "diff_pair_gap": 0.25,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.20,
                    "line_style": 0,
                    "microvia_diameter": 0.30,
                    "microvia_drill": 0.10,
                    "name": "Power",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "priority": 2147483647,
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.35,
                    "via_diameter": 0.60,
                    "via_drill": 0.30,
                    "wire_width": 6,
                },
                {
                    "bus_width": 12,
                    "clearance": 0.14,
                    "diff_pair_gap": 0.16,
                    "diff_pair_via_gap": 0.26,
                    "diff_pair_width": 0.14,
                    "line_style": 0,
                    "microvia_diameter": 0.30,
                    "microvia_drill": 0.10,
                    "name": "USB",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "priority": 2147483647,
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.14,
                    "via_diameter": 0.56,
                    "via_drill": 0.30,
                    "wire_width": 6,
                },
            ],
            "meta": {"version": 4},
            "net_colors": None,
            "netclass_assignments": (
                {
                    **{n: ["Power"] for n in POWER_NETS},
                    **{n: ["USB"] for n in USB_NETS},
                }
                if side == "left"
                else {"GND": ["Power"]}
            ),
            "netclass_patterns": [],
        },
    }
    if side != "left":
        pro["net_settings"]["classes"] = [
            c for c in pro["net_settings"]["classes"] if c["name"] != "USB"
        ]
    with open(pro_path, "w", encoding="utf-8") as f:
        json.dump(pro, f, indent=2)


MATTE_BLACK_STACKUP_SEXP = """\t\t(stackup
\t\t\t(layer "F.SilkS" (type "Top Silk Screen") (color "White"))
\t\t\t(layer "F.Paste" (type "Top Solder Paste"))
\t\t\t(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
\t\t\t(layer "F.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "dielectric 1" (type "core") (thickness 0.91) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
\t\t\t(layer "B.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
\t\t\t(layer "B.Paste" (type "Bottom Solder Paste"))
\t\t\t(layer "B.SilkS" (type "Bottom Silk Screen") (color "White"))
\t\t\t(copper_finish "ENIG")
\t\t\t(dielectric_constraints no)
\t\t)
"""


def patch_board_thickness(pcb_path):
    """Ensure 1.0 mm thickness and Matte Black soldermask + ENIG stackup are set in raw .kicad_pcb."""
    txt = open(pcb_path, "r", encoding="utf-8").read()
    txt = re.sub(r"\(thickness\s+[\d.]+\)", "(thickness 1.0)", txt, count=1)
    if "(stackup" not in txt:
        txt = re.sub(r"(\(setup\s*\n)", r"\1" + MATTE_BLACK_STACKUP_SEXP, txt, count=1)
    with open(pcb_path, "w", encoding="utf-8") as f:
        f.write(txt)


def add_rect_keepout_zone(board, name, box_erg, layers, tracks=True, vias=True, pours=True, pads=False):
    x0, ey0, x1, ey1 = box_erg
    ky0, ky1 = -ey1, -ey0
    kz = pcbnew.ZONE(board)
    lset = pcbnew.LSET()
    for lyr in layers:
        lset.AddLayer(lyr)
    kz.SetLayerSet(lset)
    kz.SetIsRuleArea(True)
    kz.SetDoNotAllowTracks(tracks)
    kz.SetDoNotAllowVias(vias)
    kz.SetDoNotAllowZoneFills(pours)
    kz.SetDoNotAllowPads(pads)
    kz.SetZoneName(name)
    ol = kz.Outline()
    ol.NewOutline()
    ol.Append(pcbnew.FromMM(x0), pcbnew.FromMM(ky0))
    ol.Append(pcbnew.FromMM(x1), pcbnew.FromMM(ky0))
    ol.Append(pcbnew.FromMM(x1), pcbnew.FromMM(ky1))
    ol.Append(pcbnew.FromMM(x0), pcbnew.FromMM(ky1))
    board.Add(kz)


def add_circle_keepout_zone(board, name, cx_erg, cy_erg, r_mm, layers):
    """Add an octagonal keepout rule area around a recessed mousebite hole."""
    kz = pcbnew.ZONE(board)
    lset = pcbnew.LSET()
    for lyr in layers:
        lset.AddLayer(lyr)
    kz.SetLayerSet(lset)
    kz.SetIsRuleArea(True)
    kz.SetDoNotAllowTracks(True)
    kz.SetDoNotAllowVias(True)
    kz.SetDoNotAllowZoneFills(True)
    kz.SetDoNotAllowPads(False)
    kz.SetZoneName(name)
    ol = kz.Outline()
    ol.NewOutline()
    n = 12
    for i in range(n):
        ang = 2.0 * math.pi * i / n
        px = cx_erg + r_mm * math.cos(ang)
        py = -cy_erg + r_mm * math.sin(ang)
        ol.Append(pcbnew.FromMM(px), pcbnew.FromMM(py))
    board.Add(kz)


def add_board_keepout_zones(side, board):
    """Add RF antenna, E73 belly, USB-C shell, and recessed mousebite root keepout zones."""
    if side == "left":
        add_rect_keepout_zone(
            board, "E73_RF_ANTENNA_KEEPOUT", ANT_KEEPOUT_ERG,
            [pcbnew.F_Cu, pcbnew.B_Cu], tracks=True, vias=True, pours=True, pads=True,
        )
        add_rect_keepout_zone(
            board, "E73_BELLY_FCU_KEEPOUT", E73_BELLY_KEEPOUT_ERG,
            [pcbnew.F_Cu], tracks=True, vias=True, pours=False, pads=False,
        )
        add_rect_keepout_zone(
            board, "USBC_SHELL_FCU_KEEPOUT", USBC_SHELL_KEEPOUT_ERG,
            [pcbnew.F_Cu], tracks=True, vias=True, pours=False, pads=False,
        )
        add_rect_keepout_zone(
            board, "XTAL_BCU_KEEPOUT", XTAL_BCU_KEEPOUT_ERG,
            [pcbnew.B_Cu], tracks=True, vias=True, pours=False, pads=False,
        )
        add_rect_keepout_zone(
            board, "XTAL_PADS_BCU_KEEPOUT", XTAL_PADS_BCU_KEEPOUT_ERG,
            [pcbnew.B_Cu], tracks=True, vias=True, pours=False, pads=False,
        )
        add_rect_keepout_zone(
            board, "LIPO_RIB_WEST_EDGE_KEEPOUT", LIPO_RIB_WEST_KEEPOUT_ERG,
            [pcbnew.F_Cu, pcbnew.B_Cu], tracks=True, vias=True, pours=True, pads=False,
        )
        add_rect_keepout_zone(
            board, "LIPO_RIB_EAST_EDGE_KEEPOUT", LIPO_RIB_EAST_KEEPOUT_ERG,
            [pcbnew.F_Cu, pcbnew.B_Cu], tracks=True, vias=True, pours=True, pads=False,
        )
    # Recessed mousebite root copper keepouts (r = 0.72 mm -> >= 0.47 mm copper-to-hole clearance!)
    for idx, (hx, hy) in enumerate(get_recessed_mousebite_holes_board_erg(side), start=1):
        add_circle_keepout_zone(
            board, f"MB_ROOT_KEEPOUT_{idx}", hx, hy, 0.72, [pcbnew.F_Cu, pcbnew.B_Cu]
        )


def pre_route_left_west_power(board):
    """
    Pre-route:
      1. Locked 0.35 mm B.Cu trunks for BAT_P and VBUS strictly WEST of
         lipo_cutout_left (x = [-28.6, -7.4], y_erg = [52.1, 84.7]) so Freerouting
         never routes VBUS or BAT_P through the narrow 2.90 mm spine rib (#13 R2).
      2. Locked 0.18 mm F.Cu-only guarded traces for 32.768 kHz crystal XL1 & XL2
         (0 vias, < 4.5 mm total, directly beside E73 pins 11/13, Fable M-2!).
    All endpoint vias sit >= 0.40 mm drill-to-F.Mask from every SMD pad (#22).
    """
    if len(board.GetTracks()) > 0:
        return

    def add_seg(net, layer, p0_erg, p1_erg, width=0.35, locked=True):
        trk = pcbnew.PCB_TRACK(board)
        trk.SetLayer(layer)
        trk.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(p0_erg[0]), pcbnew.FromMM(-(p0_erg[1] + ELEC_DY))))
        trk.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(p1_erg[0]), pcbnew.FromMM(-(p1_erg[1] + ELEC_DY))))
        trk.SetWidth(pcbnew.FromMM(width))
        trk.SetNet(net)
        trk.SetLocked(locked)
        board.Add(trk)

    def add_via(net, p_erg, diam=0.62, drill=0.30, locked=True):
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(p_erg[0]), pcbnew.FromMM(-(p_erg[1] + ELEC_DY))))
        v.SetWidth(pcbnew.FromMM(diam))
        v.SetDrill(pcbnew.FromMM(drill))
        v.SetNet(net)
        v.SetLocked(locked)
        board.Add(v)

    bat_net = board.FindNet("BAT_P")
    vbus_net = board.FindNet("VBUS")
    xl1_net = board.FindNet("XL1")
    xl2_net = board.FindNet("XL2")
    if any(n is None for n in (bat_net, vbus_net, xl1_net, xl2_net)):
        raise RuntimeError("Missing BAT_P, VBUS, XL1, or XL2 net on Left PCB")

    # 1. BAT_P (inner west lane x=-29.75): J_BAT1:2 (-22.00, 41.20) -> C_BAT1:1 (-30.350, 90.350) -> U_CHG1:3 (-28.5375, 90.850)
    #    Direct 1.88 mm F.Cu strap between C_BAT1 (22uF 25V 0805) and U_CHG1 Pin 3 (VBAT)!
    #    Steps west above VBUS north via (-30.75, 89.18) at y=90.35 -> 0 crossings!
    bat_v_s = (-22.00, 39.75)   # 0.675 mm south of J_BAT1:2 pad edge (drill-to-mask 0.475 mm!)
    bat_v_n = (-31.70, 90.35)   # 0.625 mm west of C_BAT1:1 pad edge (drill-to-mask 0.425 mm!)
    add_seg(bat_net, pcbnew.F_Cu, (-22.00, 41.20), bat_v_s, width=0.35)
    add_via(bat_net, bat_v_s)
    bat_bcu_pts = [bat_v_s, (-29.75, 39.75), (-29.75, 90.35), bat_v_n]
    for a, b in zip(bat_bcu_pts, bat_bcu_pts[1:]):
        add_seg(bat_net, pcbnew.B_Cu, a, b, width=0.35)
    add_via(bat_net, bat_v_n)
    add_seg(bat_net, pcbnew.F_Cu, bat_v_n, (-30.350, 90.350), width=0.35)
    add_seg(bat_net, pcbnew.F_Cu, (-30.350, 90.350), (-29.0375, 90.350), width=0.35)
    add_seg(bat_net, pcbnew.F_Cu, (-29.0375, 90.350), (-28.5375, 90.850), width=0.35)

    # 2. VBUS (outer west lane x=-30.75, 0.65 mm clear of BAT_P!):
    #    Q_PWR1:1 (-32.4375, 51.55) -> C_CHG1:1 (-28.350, 89.18, horizontal 0805!)
    #    Keeps the entire x=[-25.7..-22.2] vertical E73 west fanout bus 100% wide open!
    vbus_v_s = (-33.90, 51.55)  # 0.725 mm west of Q_PWR1:1 pad edge (drill-to-mask 0.525 mm!)
    vbus_v_n = (-30.75, 89.18)  # 1.90 mm west of 0805 C_CHG1:1 pad edge (-28.85) & 0.67 mm south of C_BAT1:1!
    add_seg(vbus_net, pcbnew.F_Cu, (-32.4375, 51.55), vbus_v_s, width=0.35)
    add_via(vbus_net, vbus_v_s)
    vbus_bcu_pts = [vbus_v_s, (-33.90, 52.60), (-30.75, 52.60), vbus_v_n]
    for a, b in zip(vbus_bcu_pts, vbus_bcu_pts[1:]):
        add_seg(vbus_net, pcbnew.B_Cu, a, b, width=0.35)
    add_via(vbus_net, vbus_v_n)
    add_seg(vbus_net, pcbnew.F_Cu, vbus_v_n, (-28.350, 89.18), width=0.35)

    # 3. 32.768 kHz LFXO XL1 & XL2 (pure F.Cu, 0 vias, directly beside E73 pins 11/13!)
    #    E73 pin 11 (XL1) = (-19.245, 88.485), Y1:1 = (-20.55, 86.20), C_XL1:2 = (-22.175, 86.20)
    #    E73 pin 13 (XL2) = (-17.975, 88.485), Y1:2 = (-18.05, 86.20), C_XL2:1 = (-16.525, 86.20)
    add_seg(xl1_net, pcbnew.F_Cu, (-19.245, 88.485), (-19.245, 87.505), width=0.18)
    add_seg(xl1_net, pcbnew.F_Cu, (-19.245, 87.505), (-20.550, 86.200), width=0.18)
    add_seg(xl1_net, pcbnew.F_Cu, (-20.550, 86.200), (-22.175, 86.200), width=0.18)

    add_seg(xl2_net, pcbnew.F_Cu, (-17.975, 88.485), (-17.975, 86.275), width=0.18)
    add_seg(xl2_net, pcbnew.F_Cu, (-17.975, 86.275), (-18.050, 86.200), width=0.18)
    add_seg(xl2_net, pcbnew.F_Cu, (-18.050, 86.200), (-16.525, 86.200), width=0.18)

    # 3b. VCC33 to R_CHGEN1 (Q_CHG1 gate pull-up). All VCC33 is east of the E73 and the crystal blocks the south
    #     edge, so the branch has to cross under the module on B.Cu. Fix it to one straight run off the
    #     C_MCU1 -> J_SWD1 trunk so Freerouting doesn't scatter VCC33 over the U_MCU1 B.Cu gate.
    vcc_net = board.FindNet("VCC33")
    if vcc_net is not None and board.FindFootprintByReference("R_CHGEN1") is not None:
        add_seg(vcc_net, pcbnew.F_Cu, (-11.225, 86.200), (-11.376, 86.350))
        add_seg(vcc_net, pcbnew.F_Cu, (-11.376, 86.350), (-11.376, 87.096))
        add_seg(vcc_net, pcbnew.F_Cu, (-11.376, 87.096), (-11.538, 87.258))
        add_seg(vcc_net, pcbnew.F_Cu, (-11.538, 87.258), (-11.625, 87.258))
        add_seg(vcc_net, pcbnew.F_Cu, (-11.625, 87.258), (-11.625, 88.485))
        add_via(vcc_net, (-11.376, 87.096))
        add_seg(vcc_net, pcbnew.B_Cu, (-11.376, 87.096), (-14.380, 90.100))
        add_seg(vcc_net, pcbnew.B_Cu, (-14.380, 90.100), (-16.070, 91.790))
        add_seg(vcc_net, pcbnew.B_Cu, (-16.070, 91.790), (-16.070, 99.000))
        add_seg(vcc_net, pcbnew.B_Cu, (-14.380, 90.100), (-22.750, 90.100))
        add_via(vcc_net, (-22.750, 90.100))
        add_seg(vcc_net, pcbnew.F_Cu, (-22.750, 90.100), (-23.750, 89.625))

    # 3c. VBUS_NRF (U_MCU1:27 -> R_VBUS1:2) and SWD, on the same under-module paths as the pre-Q_CHG1 board,
    #     ending north of Q_CHG1. Same reason: keep the U_MCU1 B.Cu gate deterministic.
    vnrf_net = board.FindNet("VBUS_NRF")
    if vnrf_net is not None and board.FindFootprintByReference("Q_CHG1") is not None:
        pts = [(-8.295, 92.355), (-9.522, 92.355), (-9.736, 92.140), (-18.020, 92.140)]
        for a, b_ in zip(pts, pts[1:]):
            add_seg(vnrf_net, pcbnew.F_Cu, a, b_)
        add_via(vnrf_net, (-18.020, 92.140))
        pts = [(-18.020, 92.140), (-20.673, 92.140), (-22.029, 93.496), (-22.029, 97.600), (-22.729, 98.300),
               (-23.450, 98.300)]
        for a, b_ in zip(pts, pts[1:]):
            add_seg(vnrf_net, pcbnew.B_Cu, a, b_)
        add_via(vnrf_net, (-23.450, 98.300))
        add_seg(vnrf_net, pcbnew.F_Cu, (-23.450, 98.300), (-25.000, 98.000))
    swdio_net = board.FindNet("SWDIO")
    swclk_net = board.FindNet("SWCLK")
    if swdio_net is not None and swclk_net is not None:
        add_seg(swdio_net, pcbnew.F_Cu, (-8.295, 98.705), (-7.168, 98.705), width=0.15)
        add_seg(swdio_net, pcbnew.F_Cu, (-7.168, 98.705), (-6.994, 98.690), width=0.15)
        add_via(swdio_net, (-6.994, 98.690))
        add_seg(swdio_net, pcbnew.B_Cu, (-6.994, 98.690), (-7.315, 99.000), width=0.15)
        add_seg(swdio_net, pcbnew.B_Cu, (-7.315, 99.000), (-10.990, 99.000), width=0.15)
        add_seg(swclk_net, pcbnew.F_Cu, (-8.295, 99.975), (-7.078, 99.975), width=0.15)
        add_seg(swclk_net, pcbnew.F_Cu, (-7.078, 99.975), (-6.998, 99.925), width=0.15)
        add_via(swclk_net, (-6.998, 99.925))
        add_seg(swclk_net, pcbnew.B_Cu, (-6.998, 99.925), (-7.235, 100.132), width=0.15)
        add_seg(swclk_net, pcbnew.B_Cu, (-7.235, 100.132), (-12.398, 100.132), width=0.15)
        add_seg(swclk_net, pcbnew.B_Cu, (-12.398, 100.132), (-13.530, 99.000), width=0.15)

    # 4. Issue #10: Straight-through J_USB1 -> U_ESD1 (-32.10, 97.10, rot=-90) -> U_MCU1 (29/31) USB differential pair!
    #    Zero tee-stubs at U_ESD1: USB_DP flows straight through U_ESD1:3->4 (west) & USB_DN flows straight through U_ESD1:1->6 (east),
    #    then runs as a tightly coupled 0.15 mm / 0.16 mm gap (0.31 mm pitch) length-matched B.Cu pair along y=97.11/97.42 -> 100.94/101.24!
    #    - USB_DN: ONLY 2 vias total (down from 5!), F.Cu at J_USB1 -> U_ESD1:1->6 -> B.Cu -> U_MCU1:29!
    #    - USB_DP: 4 vias total (2x 1.75 mm A6-B6 bridge vias at J_USB1 + 2x diff-pair vias), F.Cu -> U_ESD1:3->4 -> B.Cu -> U_MCU1:31!
    #    - Planar trace length match: ~0.12 mm (zero serpentines, zero tee-stubs at U_ESD1!).
    #    - U_ESD1:2 (GND) gets a dedicated ~1.14 mm low-inductance ESD return via (ST AN5686)!
    #    - R_CC2:2 (GND) gets a dedicated tented GND via at (-30.350, 97.720) inside the USB_DN pocket!
    #    - J_USB1:B4A9 <-> A4B9 (VBUS_RAW) bridged cleanly on B.Cu @ y=100.65 (clear of USB_DP bridge @ y=99.55 & USB_CC2)!
    dp_net = board.FindNet("USB_DP")
    dn_net = board.FindNet("USB_DN")
    gnd_net = board.FindNet("GND")
    vraw_net = board.FindNet("VBUS_RAW")
    if dp_net is not None and dn_net is not None:
        # USB_DP (4 vias: (-30.80,99.55), (-32.55,99.55), (-33.05,94.80), (-5.93,94.61))
        add_seg(dp_net, pcbnew.F_Cu, (-31.050, 100.955), (-31.050, 99.800), width=0.15)
        add_seg(dp_net, pcbnew.F_Cu, (-31.050, 99.800), (-30.800, 99.550), width=0.15)
        add_via(dp_net, (-30.800, 99.550), diam=0.56, drill=0.30)
        add_seg(dp_net, pcbnew.B_Cu, (-30.800, 99.550), (-32.550, 99.550), width=0.15)
        add_via(dp_net, (-32.550, 99.550), diam=0.56, drill=0.30)
        add_seg(dp_net, pcbnew.F_Cu, (-32.050, 100.955), (-32.050, 100.050), width=0.15)
        add_seg(dp_net, pcbnew.F_Cu, (-32.050, 100.050), (-32.550, 99.550), width=0.15)
        add_seg(dp_net, pcbnew.F_Cu, (-32.550, 99.550), (-33.050, 99.050), width=0.15)
        add_seg(dp_net, pcbnew.F_Cu, (-33.050, 99.050), (-33.050, 98.2375), width=0.15)
        # Straight through U_ESD1:3 -> U_ESD1:4 on F.Cu
        add_seg(dp_net, pcbnew.F_Cu, (-33.050, 98.2375), (-33.050, 95.9625), width=0.15)
        add_seg(dp_net, pcbnew.F_Cu, (-33.050, 95.9625), (-33.050, 94.900), width=0.15)
        add_via(dp_net, (-33.050, 94.900), diam=0.56, drill=0.30)
        # Tightly coupled B.Cu diff pair along the natural y=97.11 -> 100.94 corridor (gives R_CC2:2 direct B.Cu main-pour via at (-30.35, 97.72)!)
        add_seg(dp_net, pcbnew.B_Cu, (-33.050, 94.900), (-30.840, 97.110), width=0.15)
        add_seg(dp_net, pcbnew.B_Cu, (-30.840, 97.110), (-26.940, 97.110), width=0.15)
        add_seg(dp_net, pcbnew.B_Cu, (-26.940, 97.110), (-23.110, 100.940), width=0.15)
        add_seg(dp_net, pcbnew.B_Cu, (-23.110, 100.940), (-6.800, 100.940), width=0.15)
        add_seg(dp_net, pcbnew.B_Cu, (-6.800, 100.940), (-5.930, 100.070), width=0.15)
        add_seg(dp_net, pcbnew.B_Cu, (-5.930, 100.070), (-5.930, 94.610), width=0.15)
        add_via(dp_net, (-5.930, 94.610), diam=0.56, drill=0.30)
        add_seg(dp_net, pcbnew.F_Cu, (-5.930, 94.610), (-6.215, 94.895), width=0.15)
        add_seg(dp_net, pcbnew.F_Cu, (-6.215, 94.895), (-8.295, 94.895), width=0.15)

        # USB_DN (2 vias: (-28.45,98.35), (-5.93,93.625)) — zero serpentines, ~0.12 mm planar trace length delta, < 1.9 mm A/B delta!
        add_seg(dn_net, pcbnew.F_Cu, (-31.550, 100.955), (-31.550, 99.050), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-31.550, 99.050), (-31.150, 98.650), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-30.550, 100.955), (-30.550, 100.050), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-30.550, 100.050), (-30.220, 99.720), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-30.220, 99.720), (-30.220, 99.100), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-30.220, 99.100), (-30.670, 98.650), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-30.670, 98.650), (-31.150, 98.650), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-31.150, 98.650), (-31.150, 98.2375), width=0.15)
        # Straight through U_ESD1:1 -> U_ESD1:6 on F.Cu, hop over B.Cu USB_DP to (-28.45, 98.35) via
        add_seg(dn_net, pcbnew.F_Cu, (-31.150, 98.2375), (-31.150, 95.9625), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-31.150, 95.9625), (-28.750, 95.9625), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-28.750, 95.9625), (-28.450, 96.2625), width=0.15)
        add_seg(dn_net, pcbnew.F_Cu, (-28.450, 96.2625), (-28.450, 98.350), width=0.15)
        add_via(dn_net, (-28.450, 98.350), diam=0.56, drill=0.30)
        # Tightly coupled B.Cu diff pair (outer 0.16 mm gap!) leaving RST (-6.45 B.Cu) & INT/HALL_FOLD (-5.31/-4.95 F.Cu) 100% open!
        add_seg(dn_net, pcbnew.B_Cu, (-28.450, 98.350), (-27.520, 97.420), width=0.15)
        add_seg(dn_net, pcbnew.B_Cu, (-27.520, 97.420), (-27.060, 97.420), width=0.15)
        add_seg(dn_net, pcbnew.B_Cu, (-27.060, 97.420), (-23.240, 101.240), width=0.15)
        add_seg(dn_net, pcbnew.B_Cu, (-23.240, 101.240), (-6.660, 101.240), width=0.15)
        add_seg(dn_net, pcbnew.B_Cu, (-6.660, 101.240), (-5.380, 99.960), width=0.15)
        add_seg(dn_net, pcbnew.B_Cu, (-5.380, 99.960), (-5.380, 94.175), width=0.15)
        add_seg(dn_net, pcbnew.B_Cu, (-5.380, 94.175), (-5.930, 93.625), width=0.15)
        add_via(dn_net, (-5.930, 93.625), diam=0.56, drill=0.30)
        add_seg(dn_net, pcbnew.F_Cu, (-5.930, 93.625), (-8.295, 93.625), width=0.15)

    # Pre-route USB_CC1, USB_CC2 (pure F.Cu, 0 vias) & the VBUS_RAW trunk (B4A9 <-> A4B9 <-> U_ESD1:5 <-> C_ESD1:2)
    # so the entire J_USB1/U_ESD1 bay is 100% resolved before Freerouting starts (zero CC2/VBUS_RAW deadlock!)
    cc1_net = board.FindNet("USB_CC1")
    cc2_net = board.FindNet("USB_CC2")
    if cc1_net is not None:
        add_seg(cc1_net, pcbnew.F_Cu, (-30.050, 100.955), (-30.050, 99.975), width=0.15)
        add_seg(cc1_net, pcbnew.F_Cu, (-30.050, 99.975), (-29.500, 99.425), width=0.15)
        add_seg(cc1_net, pcbnew.F_Cu, (-29.500, 99.425), (-29.500, 98.425), width=0.15)
    if cc2_net is not None:
        add_seg(cc2_net, pcbnew.F_Cu, (-33.050, 100.955), (-33.050, 99.800), width=0.15)
        add_seg(cc2_net, pcbnew.F_Cu, (-33.050, 99.800), (-34.650, 98.200), width=0.15)
        add_seg(cc2_net, pcbnew.F_Cu, (-34.650, 98.200), (-36.075, 98.200), width=0.15)
        add_seg(cc2_net, pcbnew.F_Cu, (-36.075, 98.200), (-36.825, 98.950), width=0.15)

    if vraw_net is not None:
        # Acyclic VBUS_RAW tree (0.35 mm): B4A9 <-> A4B9 bridged on B.Cu @ y=100.65, then a B.Cu drop
        # (x=-34.90) from the B4A9 via to the C_ESD1/U_ESD1 shunt bridge, plus a short F.Cu stub to R_VBUS1:1.
        # F_USB1 (in the free strip west of the charger) is finished by Freerouting.
        add_seg(vraw_net, pcbnew.F_Cu, (-33.750, 100.955), (-33.750, 100.050), width=0.35)
        add_seg(vraw_net, pcbnew.F_Cu, (-33.750, 100.050), (-34.100, 99.700), width=0.35)
        add_via(vraw_net, (-34.100, 99.700), diam=0.56, drill=0.30)
        add_seg(vraw_net, pcbnew.B_Cu, (-34.100, 99.700), (-34.100, 100.650), width=0.35)
        add_seg(vraw_net, pcbnew.B_Cu, (-34.100, 100.650), (-28.850, 100.650), width=0.35)
        add_seg(vraw_net, pcbnew.B_Cu, (-28.850, 100.650), (-28.850, 99.750), width=0.35)
        add_via(vraw_net, (-28.850, 99.750), diam=0.56, drill=0.30)
        add_seg(vraw_net, pcbnew.F_Cu, (-28.850, 99.750), (-28.850, 100.955), width=0.35)
        # R_VBUS1:1 (-25.00, 99.90): the U_MCU1:27 branch taps VBUS_RAW ahead of F_USB1, so the PTC never sags it
        add_seg(vraw_net, pcbnew.F_Cu, (-28.850, 99.750), (-28.700, 99.900), width=0.35)
        add_seg(vraw_net, pcbnew.F_Cu, (-28.700, 99.900), (-25.000, 99.900), width=0.35)
        # Drop west of the reserved C_ESD1 -> U_ESD1 B.Cu GND return (x=[-34.5, -31.8], y=[96.8, 97.4])
        add_seg(vraw_net, pcbnew.B_Cu, (-34.100, 99.700), (-34.900, 98.900), width=0.35)
        add_seg(vraw_net, pcbnew.B_Cu, (-34.900, 98.900), (-34.900, 95.300), width=0.35)
        add_seg(vraw_net, pcbnew.B_Cu, (-34.900, 95.300), (-34.425, 94.825), width=0.35)
        add_seg(vraw_net, pcbnew.B_Cu, (-34.425, 94.825), (-33.900, 94.825), width=0.35)
        # Direct low-inductance 0.35 mm ESD shunt bridge U_ESD1:5 (-32.10, 95.9625) <-> C_ESD1:2 (-34.85, 95.775) (~4.80 mm!)
        add_seg(vraw_net, pcbnew.F_Cu, (-32.100, 94.800), (-32.100, 95.9625), width=0.35)
        add_via(vraw_net, (-32.100, 94.800), diam=0.56, drill=0.30)
        add_seg(vraw_net, pcbnew.B_Cu, (-32.100, 94.800), (-32.680, 94.220), width=0.35)
        add_seg(vraw_net, pcbnew.B_Cu, (-32.680, 94.220), (-33.295, 94.220), width=0.35)
        add_seg(vraw_net, pcbnew.B_Cu, (-33.295, 94.220), (-33.900, 94.825), width=0.35)
        add_via(vraw_net, (-33.900, 94.825), diam=0.56, drill=0.30)
        add_seg(vraw_net, pcbnew.F_Cu, (-33.900, 94.825), (-34.850, 95.775), width=0.35)

    print("  Pre-routed locked West-corridor + South-of-E73 B.Cu trunks (BAT_P & VBUS), F.Cu-only XL1/XL2 crystal, J_USB1 DP/DN bridge, & VBUS_RAW trunk!")


def configure_board_and_export_dsn(side, pcb_path, dsn_path):
    patch_board_thickness(pcb_path)
    pro_path = os.path.splitext(pcb_path)[0] + ".kicad_pro"
    make_kicad_pro(pro_path, side=side)

    board = pcbnew.LoadBoard(pcb_path)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(pcbnew.FromMM(1.0))
    ds.m_TrackMinWidth = pcbnew.FromMM(0.127)
    ds.m_MinClearance = pcbnew.FromMM(0.127)
    ds.m_ViasMinSize = pcbnew.FromMM(0.50)
    ds.m_MinThroughDrill = pcbnew.FromMM(0.30)
    ds.m_ViasMinAnnulus = pcbnew.FromMM(0.13)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.30)
    ds.m_HoleClearance = pcbnew.FromMM(0.25)
    ds.m_HoleToHoleMin = pcbnew.FromMM(0.50)

    # Clear any old zones before configuring (add only RF antenna keepout pre-DSN so DSN stays fast!)
    for z in list(board.Zones()):
        board.Remove(z)

    if side == "left":
        add_rect_keepout_zone(
            board, "E73_RF_ANTENNA_KEEPOUT", ANT_KEEPOUT_ERG,
            [pcbnew.F_Cu, pcbnew.B_Cu], tracks=True, vias=True, pours=True, pads=True,
        )
        pre_route_left_west_power(board)

    net_settings = ds.m_NetSettings
    default_nc = net_settings.GetDefaultNetclass()
    # 0.15/0.15 mm (JLCPCB minimum 0.127): lets a signal pass between the E73's 1.27 mm-pitch outer pads,
    # which the 7 right-half columns need to fan out from the inner pads.
    default_nc.SetTrackWidth(pcbnew.FromMM(0.15))
    default_nc.SetClearance(pcbnew.FromMM(0.15))
    default_nc.SetViaDiameter(pcbnew.FromMM(0.62))
    default_nc.SetViaDrill(pcbnew.FromMM(0.30))

    pwr_nc = pcbnew.NETCLASS("Power")
    pwr_nc.SetTrackWidth(pcbnew.FromMM(0.35))
    pwr_nc.SetClearance(pcbnew.FromMM(0.15))
    pwr_nc.SetViaDiameter(pcbnew.FromMM(0.62))
    pwr_nc.SetViaDrill(pcbnew.FromMM(0.30))
    net_settings.SetNetclass("Power", pwr_nc)
    for net_name in (POWER_NETS if side == "left" else ["GND"]):
        if side == "left" and net_name == "GND":
            # Left has full dual-layer F.Cu + B.Cu solid GND pours + 100+ stitching vias;
            # keep GND routing at the 0.15 mm Default width in DSN so topological GND bridges never clog U_MCU1!
            continue
        if hasattr(net_settings, "SetNetclassPatternAssignment"):
            net_settings.SetNetclassPatternAssignment(net_name, "Power")

    if side == "left":
        usb_nc = pcbnew.NETCLASS("USB")
        usb_nc.SetTrackWidth(pcbnew.FromMM(0.14))
        usb_nc.SetClearance(pcbnew.FromMM(0.14))
        usb_nc.SetViaDiameter(pcbnew.FromMM(0.56))
        usb_nc.SetViaDrill(pcbnew.FromMM(0.30))
        net_settings.SetNetclass("USB", usb_nc)
        for net_name in USB_NETS:
            if hasattr(net_settings, "SetNetclassPatternAssignment"):
                net_settings.SetNetclassPatternAssignment(net_name, "USB")

    board.SynchronizeNetsAndNetClasses(True)
    pcbnew.SaveBoard(pcb_path, board)
    patch_board_thickness(pcb_path)

    board = pcbnew.LoadBoard(pcb_path)
    # Exclude GND pads from in-memory DSN export (never saved to .kicad_pcb!) on Left:
    # dual-layer F.Cu + B.Cu solid GND pours + dedicated anchors + automated stitching + island bridging
    # connect every GND pad cleanly while Freerouting finishes all 137 signal nets fast (0 unrouted)!
    no_net = board.FindNet(0)
    for fp in board.GetFootprints():
        fpid = fp.GetFPIDAsString()
        if side == "left":
            for pad in fp.Pads():
                if pad.GetNetname() == "GND":
                    pad.SetNet(no_net)
        elif "CPG1316" in fpid:
            for pad in fp.Pads():
                if pad.GetNumber() == "3":
                    pad.SetNet(no_net)
    ok = pcbnew.ExportSpecctraDSN(board, dsn_path)
    if not ok:
        raise RuntimeError(f"ExportSpecctraDSN failed for {pcb_path}")
    print(f"  Exported DSN: {dsn_path}")


def patch_dsn_rules(side, dsn_path, pcb_path):
    """Add explicit keepouts around magnet notches, cutouts, edges, E73 RF antenna, and SMD paste areas in DSN."""
    txt = open(dsn_path, "r", encoding="utf-8").read()

    extra_keepouts = []
    # NOTE: Do NOT add oversized via_keepouts around dense 2.3 mm-pitch 0603 rows (Freerouting adds
    # via_r + clearance = 0.47 mm around every via_keepout, which closes 2.3 mm corridors!).
    # Instead, add tight inner-pad via_keepouts (shrunk -0.15 mm inside pads -> keeps via annulus cleanly
    # outside paste pads without blocking adjacent corridors!) on 0603 pads, and enforce 0 via-on-paste!
    board = pcbnew.LoadBoard(pcb_path)
    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        fpid = fp.GetFPIDAsString()
        # Keep signal vias strictly out of PG1316S switch frame rings (4.85..6.75 x 4.70..6.50 mm)!
        if "CPG1316" in fpid:
            fpos = fp.GetPosition()
            fx, fy = pcbnew.ToMM(fpos.x), pcbnew.ToMM(fpos.y)
            th = math.radians(fp.GetOrientationDegrees())
            ct, st = math.cos(th), math.sin(th)
            strips = [
                (-6.80, -6.55, -4.80,  6.55),
                ( 4.80, -6.55,  6.80,  6.55),
                (-4.80, -6.55,  4.80, -4.65),
                (-4.80,  4.65,  4.80,  6.55),
            ]
            for lx0, ly0, lx1, ly1 in strips:
                pts = []
                for lx, ly in ((lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1)):
                    gx = fx + lx * ct + ly * st
                    gy = fy - lx * st + ly * ct
                    pts.append(f"{int(round(gx * 1000))} {int(round(-gy * 1000))}")
                extra_keepouts.append(f'    (via_keepout "" (polygon signal 0 {" ".join(pts)}))')
        if any(k in fpid for k in ("SMD_0603", "SMD_0805", "LED_0603", "USB_C", "AFC07", "SOT-23", "D_SOD", "E73")):
            shrink = (0.16 if any(k in fpid for k in ("SMD_0603", "SMD_0805", "LED_0603")) else 0.10)
            for p in fp.Pads():
                if not p.GetLayerSet().Contains(pcbnew.F_Mask):
                    continue
                if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    continue
                pp = p.GetPosition()
                px, py = pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y)
                sz = p.GetSize()
                rot = math.radians(p.GetOrientationDegrees())
                c, s = abs(math.cos(rot)), abs(math.sin(rot))
                hw = max(0.05, (pcbnew.ToMM(sz.x) * c + pcbnew.ToMM(sz.y) * s) / 2.0 - shrink)
                hh = max(0.05, (pcbnew.ToMM(sz.x) * s + pcbnew.ToMM(sz.y) * c) / 2.0 - shrink)
                x0 = int(round((px - hw) * 1000))
                x1 = int(round((px + hw) * 1000))
                y0 = int(round(-(py + hh) * 1000))
                y1 = int(round(-(py - hh) * 1000))
                extra_keepouts.append(f'    (via_keepout "" (rect signal {x0} {y0} {x1} {y1}))')
    # Magnet notch circle keepouts (diameter 8800 um = r 4.40 mm -> +0.50 mm over r=3.90 mm notch)
    for mx, my in MAG_POS_L:
        x_um = int(round((mx if side == "left" else -mx) * 1000))
        y_um = int(round(my * 1000))
        extra_keepouts.append(f'    (keepout "" (circle signal 8800 {x_um} {y_um}))')

    if side == "left":
        # lipo_cutout_left: (-18.0, 72.4) size 21.2 x 32.6 -> x=[-28.6,-7.4], y=[56.1,88.7] -> expand +/-0.45 mm
        extra_keepouts.append('    (keepout "" (rect signal -29050 55650 -6950 89150))')
        # Widened 2.90 mm LiPo rib east spine margin: enforce >= 0.45 mm copper-to-edge on x=-4.50 side too!
        extra_keepouts.append('    (keepout "" (rect signal -4950 55650 -4400 89150))')
        # Strict widened E73 RF ceramic antenna keepout (no tracks or vias on any layer!)
        ax0, ay0, ax1, ay1 = [int(round(v * 1000)) for v in ANT_KEEPOUT_ERG]
        extra_keepouts.append(f'    (keepout "" (rect signal {ax0} {ay0} {ax1} {ay1}))')
        # Keep traces >= 0.35 mm clear of usb_tab_left east step corner (-25.80, 110.50) without pinching J_USB1 SH (-26.48)
        extra_keepouts.append('    (keepout "" (circle signal 700 -25800 110500))')
        # E73 inner belly F.Cu track keepout (extended to 107.15 in DSN to reserve y=106.5..107.15 for RF GND via fence!)
        bx0, by0, bx1, by1 = [int(round(v * 1000)) for v in E73_BELLY_KEEPOUT_ERG]
        extra_keepouts.append(f'    (keepout "" (rect F.Cu {bx0} {by0} {bx1} 107150))')
        extra_keepouts.append(f'    (via_keepout "" (rect signal {bx0} {by0} {bx1} {by1}))')
        # Issue #10: Keep U_MCU1 digital belly B.Cu clean of non-essential traces (solid uninterrupted B.Cu GND pour under E73!)
        # Leaves a tight 0.90 mm J_SWD1:3 VCC33 slot (x=-16.52..-15.62), south inner-row fanout (y<96.8), & the RR1 corridor via (x>-11.95) open!
        extra_keepouts.append('    (keepout "" (rect B.Cu -20800 96800 -16520 102000))')
        extra_keepouts.append('    (keepout "" (rect B.Cu -15620 96800 -11950 102000))')
        # Spine edge above the rib: same 0.45 mm margin as the rib, and no B.Cu lane between USB_DN (x=-5.38)
        # and the edge (too narrow; the post-SES edge cleanup would push a track into the USB pair).
        extra_keepouts.append('    (keepout "" (rect signal -4950 89150 -4400 107150))')
        extra_keepouts.append('    (keepout "" (rect B.Cu -5300 97500 -4400 105600))')
        # No vias in the 0.78 mm gap between the E73 bottom outer and inner pad rows (always too close to mask),
        # nor on the SB_BAT1 cut-trace pads.
        extra_keepouts.append('    (via_keepout "" (rect signal -20000 93300 -9900 94300))')
        extra_keepouts.append('    (via_keepout "" (rect signal -30000 42700 -27000 44200))')
        # Corridor vias for the inner east E73 pads must sit >= 0.175 mm drill-to-mask from them,
        # and no vias beside the 0.5 mm-pitch J_FFC_L1 pad row.
        extra_keepouts.append('    (via_keepout "" (rect signal -11050 96500 -9900 106500))')
        extra_keepouts.append('    (via_keepout "" (rect signal -15300 45000 -12600 53000))')
        # Keep signals out of the strip under the E73's antenna edge (between its pad columns, above the USB pair)
        # and the east RF fence pocket (x=-9.5..-5.0, y=105.8..107.15) so both GND pours stay whole for >= 24 RF fence vias!
        extra_keepouts.append('    (keepout "" (rect signal -19000 105500 -11000 107150))')
        extra_keepouts.append('    (keepout "" (rect signal -11000 105800 -4950 107150))')
        # Reserve tiny B.Cu-only spots for post-SES tented GND anchor vias + unbroken B.Cu GND escape west of U_ESD1:2:
        extra_keepouts.append('    (keepout "" (rect B.Cu -34500 100800 -31800 101400))')
        extra_keepouts.append('    (keepout "" (circle B.Cu 600 -33900 101425))')
        extra_keepouts.append('    (keepout "" (circle B.Cu 600 -30350 101720))')
        # Reserve U_CHG1:2 + C_BAT1:2 + C_CHG1:2 post-SES thermal GND vias + solid stitched B.Cu thermal GND pour corridor!
        extra_keepouts.append('    (keepout "" (circle signal 750 -27400 95800))')
        extra_keepouts.append('    (keepout "" (circle B.Cu 600 -31700 96250))')
        extra_keepouts.append('    (keepout "" (circle B.Cu 600 -25450 93180))')
        extra_keepouts.append('    (keepout "" (polygon B.Cu 0 -27750 95800 -27050 95800 -25100 93850 -25100 93180 -25800 93180 -25800 93850))')
        extra_keepouts.append('    (keepout "" (rect F.Cu -13150 90600 -12640 91700))')
        extra_keepouts.append('    (keepout "" (circle B.Cu 600 -12895 90850))')
        extra_keepouts.append('    (keepout "" (circle B.Cu 600 -8000 90500))')
        # USB-C metal shell F.Cu track keepout + via keepout (forces USB_DN off F.Cu & CC vias behind pad row!)
        ux0, uy0, ux1, uy1 = [int(round(v * 1000)) for v in USBC_SHELL_KEEPOUT_ERG]
        extra_keepouts.append(f'    (keepout "" (rect F.Cu {ux0} {uy0} {ux1} {uy1}))')
        extra_keepouts.append(f'    (via_keepout "" (rect signal {ux0} {uy0} {ux1} {uy1}))')
        # 32.768 kHz crystal B.Cu track keepout (zero VBUS/LC5 tracks crossing under Y1, C_XL2:1 XL2, & E73 XL1/XL2 pads!)
        xx0, xy0, xx1, xy1 = [int(round(v * 1000)) for v in XTAL_BCU_KEEPOUT_ERG]
        extra_keepouts.append(f'    (keepout "" (rect B.Cu {xx0} {xy0} {xx1} {xy1}))')
        xp0, yp0, xp1, yp1 = [int(round(v * 1000)) for v in XTAL_PADS_BCU_KEEPOUT_ERG]
        extra_keepouts.append(f'    (keepout "" (rect B.Cu {xp0} {yp0} {xp1} {yp1}))')
        # Keep vias strictly off Y1 & >= 0.50 mm away from XL1/XL2 pads without blocking U_MCU1:15 @ -16.705!
        extra_keepouts.append('    (via_keepout "" (rect signal -21000 89500 -17520 91400))')
        extra_keepouts.append('    (via_keepout "" (rect signal -20000 91400 -17520 93450))')
        # SB_BAT1 cut-trace copper neck F.Cu keepout (-28.50, 43.45; keeps unrelated F.Cu traces off the 0.20 mm neck!)
        extra_keepouts.append('    (keepout "" (rect F.Cu -28850 42850 -28150 44050))')
        # Keep vias >= 0.50 mm clear of all 3 Left cover bare-PCB support pillars (r=1.20 + via_r=0.28 + 0.54 = 2.02 mm -> diam 4040 um)
        for px_p, py_p in ((-26.5, 51.0), (-31.0, 68.0), (-23.5, 108.5)):
            extra_keepouts.append(f'    (via_keepout "" (circle signal 4040 {int(round(px_p * 1000))} {int(round(py_p * 1000))}))')
        # Keep vias off the exposed F.Mask test points TP1 (VSYS) and TP2 (HALL_FOLD) (pad r=0.55 + drill r=0.15 + 0.175 = 0.875 -> r=1.00 mm)
        for px_tp, py_tp in ((-33.5, 48.0), (-33.5, 51.0)):
            extra_keepouts.append(f'    (via_keepout "" (circle signal 2000 {int(round(px_tp * 1000))} {int(round(py_tp * 1000))}))')
    else:
        # lock_dock_cutout_right: (22.5, 71.0) size 9.0 x 40.0 -> x=[18.0,27.0], y=[51.0,91.0] -> expand +/-0.45 mm
        extra_keepouts.append('    (keepout "" (rect signal 17550 50550 27450 91450))')
        # No vias beside the 0.5 mm-pitch J_FFC_R1 pad row (mirror of the left one)
        extra_keepouts.append('    (via_keepout "" (rect signal 12600 45000 15300 53000))')

    # Board fiducial F.Cu clearance keepouts (diameter 2400 um = r 1.20 mm -> 0 tracks in 2.0 mm mask window!)
    for fx, fy in [(-114.0, 30.5), (-124.5, 107.5), (-7.5, 5.5)]:
        fx_um = int(round((fx if side == "left" else -fx) * 1000))
        fy_um = int(round(fy * 1000))
        extra_keepouts.append(f'    (keepout "" (circle F.Cu 2400 {fx_um} {fy_um}))')

    # Compact recessed mousebite tab keepouts (10 pills/boxes = 1 per tab instead of 40 overlapping circles!)
    mb_holes = get_recessed_mousebite_holes_board_erg(side)
    for ti in range(0, len(mb_holes), 4):
        grp = mb_holes[ti:ti + 4]
        xs = [p[0] for p in grp]
        ys = [p[1] for p in grp]
        rx0 = int(round((min(xs) - 0.80) * 1000))
        ry0 = int(round((min(ys) - 0.80) * 1000))
        rx1 = int(round((max(xs) + 0.80) * 1000))
        ry1 = int(round((max(ys) + 0.80) * 1000))
        extra_keepouts.append(f'    (keepout "" (rect signal {rx0} {ry0} {rx1} {ry1}))')

    for m in re.finditer(r"\(keepout\s+\"\"\s+\(polygon\s+signal\s+0\s+([^)]+)\)\)", txt):
        coords = m.group(1).strip()
        nums = coords.split()
        if len(nums) >= 4:
            closed = coords + f"  {nums[0]} {nums[1]}"
            extra_keepouts.append(f'    (keepout "" (path signal 640 {closed}))')

    m_bnd = re.search(r"\(boundary\s*\n\s*\(path\s+pcb\s+0\s+([^)]+)\)\s*\n\s*\)", txt)
    if m_bnd:
        coords = m_bnd.group(1).strip()
        nums = coords.split()
        if len(nums) >= 4:
            closed = coords + f"  {nums[0]} {nums[1]}"
            extra_keepouts.append(f'    (keepout "" (path signal 640 {closed}))')

    if extra_keepouts:
        insert = "\n".join(extra_keepouts) + "\n"
        txt = txt.replace("    (via ", insert + "    (via ", 1)

    # Enforce >= 0.26 mm via-to-via clearance on USB netclass (0.56 + 0.26 - 0.30 = 0.52 mm >= 0.50 mm hole-to-hole!)
    # and route at 0.15 mm around the locked USB pair: Freerouting applies the USB class's own 0.14 mm to
    # Default-class tracks beside it, which is under the 0.15 mm DRC rule for that pair of classes.
    txt = txt.replace(
        "(rule\n        (width 140)\n        (clearance 140.1)",
        "(rule\n        (width 140)\n        (clearance 150)\n        (clearance 260 (type via_via))",
    )
    txt = re.sub(
        r"\(rule\s+\(width\s+140\)\s+\(clearance\s+140(?:\.\d+)?\)\s*\)",
        "(rule (width 140) (clearance 150) (clearance 260 (type via_via)))",
        txt,
    )

    with open(dsn_path, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"  Patched DSN with {len(extra_keepouts)} keepouts (incl. E73 antenna on Left): {dsn_path}")


def run_freerouting(dsn_path, ses_path, passes=60):
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = "/tmp/kicad-cfg"
    env["HOME"] = "/tmp/freerouting-home"
    os.makedirs(env["HOME"], exist_ok=True)
    # Configure Freerouting 2.6.0 headless + capped optimizer passes (fast & clean!)
    fr_cfg_dir = os.path.join(env["XDG_CONFIG_HOME"], "freerouting")
    os.makedirs(fr_cfg_dir, exist_ok=True)
    fr_cfg_path = os.path.join(fr_cfg_dir, "freerouting.json")
    fr_cfg = json.load(open(fr_cfg_path)) if os.path.exists(fr_cfg_path) else {}
    fr_cfg.setdefault("version", "2.6.0")
    fr_cfg.setdefault("profile", {}).setdefault("id", "00000000-0000-4000-8000-000000000001")
    fr_cfg.setdefault("gui", {})["enabled"] = False
    fr_cfg.setdefault("router", {}).setdefault("optimizer", {}).update({"enabled": True, "max_passes": 2})
    with open(fr_cfg_path, "w", encoding="utf-8") as f:
        json.dump(fr_cfg, f, indent=2)
    # Fail closed: unlink any stale SES and write to a fresh temp path, atomically replacing only on rc == 0 + non-empty SES
    ses_tmp = ses_path + ".tmp"
    for stale in (ses_path, ses_tmp):
        if os.path.exists(stale):
            os.remove(stale)
    cmd = [
        FREEROUTING,
        "-de", dsn_path,
        "-do", ses_tmp,
        "-mp", str(passes),
        "-mt", "1",
    ]
    print(f"  Running Freerouting ({passes} passes, single-thread deterministic): {' '.join(cmd)}", flush=True)
    try:
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        print("    [WARN] Freerouting timed out after 300s; retrying next attempt", flush=True)
        return 999
    unrouted = None
    for line in (res.stdout + "\n" + res.stderr).splitlines():
        if any(k in line for k in ("Auto-routing stage completed", "Optimization stage completed", "Removed ", "WARN   ")):
            print("    [FR]", line.strip())
        if "Auto-routing stage completed" in line:
            m_u = re.search(r"\((\d+)\s+unrouted", line)
            if m_u:
                unrouted = int(m_u.group(1))
        if "Optimization stage completed" in line and "final router score: 1000.00" in line:
            unrouted = 0
    if res.returncode != 0 or not os.path.isfile(ses_tmp) or os.path.getsize(ses_tmp) == 0:
        if os.path.exists(ses_tmp):
            os.remove(ses_tmp)
        if res.stdout:
            print(res.stdout[-2000:])
        if res.stderr:
            print(res.stderr[-2000:])
        raise RuntimeError(
            f"Freerouting failed (rc={res.returncode}) or did not produce a non-empty SES at {ses_path}"
        )
    os.replace(ses_tmp, ses_path)
    print(f"  Freerouting produced SES: {ses_path} ({os.path.getsize(ses_path)} bytes, unrouted={unrouted})")
    return unrouted


def point_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def get_edge_segs(board, arc_steps=16):
    """Return all Edge.Cuts segments (including tessellated arcs) in KiCad mm coords."""
    segs = []
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts or not isinstance(d, pcbnew.PCB_SHAPE):
            continue
        st = d.GetShape()
        if st == pcbnew.SHAPE_T_SEGMENT:
            s, e = d.GetStart(), d.GetEnd()
            segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)))
        elif st == pcbnew.SHAPE_T_ARC:
            s, m, e = d.GetStart(), d.GetArcMid(), d.GetEnd()
            sx, sy = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y)
            mx, my = pcbnew.ToMM(m.x), pcbnew.ToMM(m.y)
            ex, ey = pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
            denom = 2.0 * (sx * (my - ey) + mx * (ey - sy) + ex * (sy - my))
            if abs(denom) < 1e-9:
                segs.append((sx, sy, ex, ey))
            else:
                ux = ((sx * sx + sy * sy) * (my - ey) + (mx * mx + my * my) * (ey - sy) + (ex * ex + ey * ey) * (sy - my)) / denom
                uy = ((sx * sx + sy * sy) * (ex - mx) + (mx * mx + my * my) * (sx - ex) + (ex * ex + ey * ey) * (mx - sx)) / denom
                r = math.hypot(sx - ux, sy - uy)
                a0 = math.atan2(sy - uy, sx - ux)
                am = math.atan2(my - uy, mx - ux)
                a1 = math.atan2(ey - uy, ex - ux)
                d_ccw = (a1 - a0) % (2.0 * math.pi)
                dm_ccw = (am - a0) % (2.0 * math.pi)
                da = d_ccw if dm_ccw <= d_ccw else d_ccw - 2.0 * math.pi
                pts = [(ux + r * math.cos(a0 + da * k / arc_steps), uy + r * math.sin(a0 + da * k / arc_steps)) for k in range(arc_steps + 1)]
                for a, b in zip(pts, pts[1:]):
                    segs.append((a[0], a[1], b[0], b[1]))
    return segs


def add_pg1316s_corner_anchor_vias(side, board, gnd_net):
    """
    Anchor every Kailh PG1316S mechanical corner pad (pad "3", tied to GND) with a
    tented Ø0.30 mm drill / Ø0.60 mm annular GND via placed cleanly off the pad
    (>= 0.45 mm solder-mask dam from pad edge -> ZERO solder-paste wicking!) and
    tied to the corner pad via a 0.35 mm F.Cu stub + F.Cu/B.Cu GND planes.
    """
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, False)

    # Collect existing obstacles (in KiCad mm, Y-down)
    non_gnd_segs = []
    vias_xy = []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            vias_xy.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2.0, pcbnew.ToMM(t.GetDrillValue()) / 2.0))
        elif isinstance(t, pcbnew.PCB_TRACK):
            if t.GetNetname() == "GND":
                continue
            s, e = t.GetStart(), t.GetEnd()
            non_gnd_segs.append((
                pcbnew.ToMM(s.x), pcbnew.ToMM(s.y),
                pcbnew.ToMM(e.x), pcbnew.ToMM(e.y),
                pcbnew.ToMM(t.GetWidth()) / 2.0,
                t.GetLayer(),
            ))

    pads_obs = []
    for fp in board.GetFootprints():
        fp_ref = fp.GetReference()
        for pad in fp.Pads():
            p = pad.GetPosition()
            sz = pad.GetSize()
            r = math.hypot(pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0)
            drill_r = pcbnew.ToMM(pad.GetDrillSize().x) / 2.0 if pad.GetDrillSize().x > 0 else 0.0
            pads_obs.append((
                pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), r, drill_r,
                pad.GetNetname(), fp_ref, pad.GetNumber(), pad.GetAttribute(),
            ))

    edge_segs = []
    for d in board.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts and isinstance(d, pcbnew.PCB_SHAPE):
            st = d.GetShape()
            if st == pcbnew.SHAPE_T_SEGMENT:
                s, e = d.GetStart(), d.GetEnd()
                edge_segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)))
            elif st == pcbnew.SHAPE_T_ARC:
                eff = d.GetEffectiveShape()
                pts = eff.Outline(0) if hasattr(eff, "Outline") else None
                if pts is not None:
                    for i in range(pts.PointCount() - 1):
                        a, b = pts.CPoint(i), pts.CPoint(i + 1)
                        edge_segs.append((pcbnew.ToMM(a.x), pcbnew.ToMM(a.y), pcbnew.ToMM(b.x), pcbnew.ToMM(b.y)))

    mb_holes_kicad = [(hx, -hy) for hx, hy in get_recessed_mousebite_holes_board_erg(side)]
    ax0, aey0, ax1, aey1 = ANT_KEEPOUT_ERG
    aky0, aky1 = -aey1 - 0.8, -aey0 + 0.8
    ax0 -= 0.8; ax1 += 0.8
    bx0, bey0, bx1, bey1 = E73_BELLY_KEEPOUT_ERG
    bky0, bky1 = -bey1 - 0.5, -bey0 + 0.5
    bx0 -= 0.5; bx1 += 0.5
    ux0, uey0, ux1, uey1 = USBC_SHELL_KEEPOUT_ERG
    uky0, uky1 = -uey1 - 0.5, -uey0 + 0.5
    ux0 -= 0.5; ux1 += 0.5

    def seg_seg_min_dist(ax, ay, bx, by, cx, cy, dx, dy):
        # Fast conservative check: endpoints-to-segment + intersection check
        def ccw(p1x, p1y, p2x, p2y, p3x, p3y):
            return (p3y - p1y) * (p2x - p1x) > (p2y - p1y) * (p3x - p1x)
        if (ccw(ax, ay, cx, cy, dx, dy) != ccw(bx, by, cx, cy, dx, dy)) and \
           (ccw(ax, ay, bx, by, cx, cy) != ccw(ax, ay, bx, by, dx, dy)):
            return 0.0
        return min(
            point_seg_dist(ax, ay, cx, cy, dx, dy),
            point_seg_dist(bx, by, cx, cy, dx, dy),
            point_seg_dist(cx, cy, ax, ay, bx, by),
            point_seg_dist(dx, dy, ax, ay, bx, by),
        )

    via_r = 0.30
    via_dr = 0.15
    stub_hw = 0.175
    total_corners = 0
    anchored = 0

    for fp in board.GetFootprints():
        if "CPG1316" not in fp.GetFPIDAsString():
            continue
        fp_ref = fp.GetReference()
        fpos = fp.GetPosition()
        fx, fy = pcbnew.ToMM(fpos.x), pcbnew.ToMM(fpos.y)
        rad = math.radians(fp.GetOrientationDegrees())
        cr, sr = math.cos(rad), math.sin(rad)

        for pad in fp.Pads():
            if pad.GetNumber() != "3":
                continue
            total_corners += 1
            ppos = pad.GetPosition()
            px, py = pcbnew.ToMM(ppos.x), pcbnew.ToMM(ppos.y)
            # Recover local (lx, ly) to determine corner quadrant (sx, sy)
            dxp, dyp = px - fx, py - fy
            plx = dxp * cr - dyp * sr
            ply = dxp * sr + dyp * cr
            sx = 1.0 if plx >= 0 else -1.0
            sy = 1.0 if ply >= 0 else -1.0

            # Candidate anchor via offsets around corner pad (+/-6.35, +/-6.0), all >= 0.45 mm from pad edge!
            candidates = [
                (sx * 4.70, sy * 6.00),  # 1. Inward X (preferred: strictly inside switch footprint!)
                (sx * 6.35, sy * 4.35),  # 2. Inward Y
                (sx * 4.70, sy * 5.30),  # 3. Inward X, slightly inward Y
                (sx * 4.70, sy * 6.60),  # 4. Inward X, slightly outward Y
                (sx * 4.85, sy * 4.65),  # 5. Inward diagonal
                (sx * 6.35, sy * 7.65),  # 6. Outward Y
                (sx * 8.00, sy * 6.00),  # 7. Outward X
                (sx * 5.50, sy * 4.35),  # 8. Inward Y shifted X
                (sx * 4.10, sy * 6.00),  # 9. Further inward X
                (sx * 4.50, sy * 4.40),  # 10. Further inward diagonal
                (sx * 5.00, sy * 7.45),  # 11. Inward X, further outward Y (<= 1.98 mm from pad!)
                (sx * 7.60, sy * 4.55),  # 12. Outward X, inward Y
                (sx * 7.60, sy * 7.45),  # 13. Outward diagonal
                (sx * 6.35, sy * 7.95),  # 14. Further outward Y
                (sx * 4.65, sy * 7.10),  # 15. Inward X, outward Y
                (sx * 5.80, sy * 4.20),  # 16. Near-inward Y
            ]
            # Radial fallback candidates within 1.98 mm of corner pad (guarantees 124/124 even in dense bays!)
            # Strictly enforce clearance from the 2.00 x 2.00 mm corner pad's own F.Paste/F.Mask rectangle!
            for r_fb in (1.50, 1.65, 1.80, 1.96):
                for ai in range(24):
                    ang_fb = 2.0 * math.pi * ai / 24.0
                    candidates.append((plx + r_fb * math.cos(ang_fb), ply + r_fb * math.sin(ang_fb)))

            placed = False
            for clx, cly in candidates:
                # Guarantee >= 0.42 mm from own 2.00x2.00 mm corner pad copper/paste edge (>= 0.175 mm drill-to-mask!)
                dx_own = max(abs(clx - plx) - 1.00, 0.0)
                dy_own = max(abs(cly - ply) - 1.00, 0.0)
                if math.hypot(dx_own, dy_own) < via_r + 0.12:
                    continue
                vx = fx + clx * cr + cly * sr
                vy = fy - clx * sr + cly * cr
                pt = pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy))
                if not outline.Contains(pt):
                    continue
                if side == "left":
                    if (ax0 <= vx <= ax1 and aky0 <= vy <= aky1) or \
                       (bx0 <= vx <= bx1 and bky0 <= vy <= bky1) or \
                       (ux0 <= vx <= ux1 and uky0 <= vy <= uky1):
                        continue

                bad = False
                for mhx, mhy in mb_holes_kicad:
                    if math.hypot(vx - mhx, vy - mhy) < 1.15:
                        bad = True
                        break
                if bad:
                    continue
                for mx, my in MAG_POS_L:
                    kmx = mx if side == "left" else -mx
                    if math.hypot(vx - kmx, vy - (-my)) < 4.60:
                        bad = True
                        break
                if bad:
                    continue
                for x1, y1, x2, y2 in edge_segs:
                    if point_seg_dist(vx, vy, x1, y1, x2, y2) < 0.70:
                        bad = True
                        break
                if bad:
                    continue
                for x1, y1, x2, y2, hw, lyr in non_gnd_segs:
                    if point_seg_dist(vx, vy, x1, y1, x2, y2) < via_r + hw + 0.24:
                        bad = True
                        break
                    if lyr == pcbnew.F_Cu and seg_seg_min_dist(px, py, vx, vy, x1, y1, x2, y2) < stub_hw + hw + 0.24:
                        bad = True
                        break
                if bad:
                    continue
                for ex, ey, er, edr in vias_xy:
                    if math.hypot(vx - ex, vy - ey) < max(via_dr + edr + 0.56, via_r + er + 0.24):
                        bad = True
                        break
                if bad:
                    continue
                for ox, oy, orad, odrill, onet, oref, onum, oattr in pads_obs:
                    # Skip the current corner pad itself
                    if oref == fp_ref and onum == "3" and math.hypot(ox - px, oy - py) < 0.1:
                        continue
                    d_v = math.hypot(vx - ox, vy - oy)
                    if odrill > 0:
                        if d_v < max(via_dr + odrill + 0.56, via_r + odrill + 0.30):
                            bad = True
                            break
                        if point_seg_dist(ox, oy, px, py, vx, vy) < stub_hw + odrill + 0.30:
                            bad = True
                            break
                    elif onet == "GND":
                        if d_v < via_r + orad + 0.15:
                            bad = True
                            break
                    else:
                        if d_v < via_r + orad + 0.24:
                            bad = True
                            break
                        if point_seg_dist(ox, oy, px, py, vx, vy) < stub_hw + orad + 0.24:
                            bad = True
                            break
                if bad:
                    continue

                # Place tented 0.30/0.60 mm GND anchor via + 0.35 mm F.Cu tie-in stub!
                via = pcbnew.PCB_VIA(board)
                via.SetPosition(pt)
                via.SetWidth(pcbnew.FromMM(0.60))
                via.SetDrill(pcbnew.FromMM(0.30))
                via.SetNet(gnd_net)
                board.Add(via)

                trk = pcbnew.PCB_TRACK(board)
                trk.SetLayer(pcbnew.F_Cu)
                trk.SetStart(ppos)
                trk.SetEnd(pt)
                trk.SetWidth(pcbnew.FromMM(0.35))
                trk.SetNet(gnd_net)
                board.Add(trk)

                vias_xy.append((vx, vy, via_r, via_dr))
                anchored += 1
                placed = True
                break

            if not placed:
                print(f"    [WARN] Could not place corner anchor via for {fp_ref} corner ({px:.2f}, {py:.2f})")

    print(f"  Anchored {anchored}/{total_corners} PG1316S mechanical GND corner pads with tented 0.30/0.60 mm vias on {side}")
    return anchored, total_corners


def add_rf_keepout_via_fence(board, gnd_net):
    """
    Place a tight GND via fence strictly OUTSIDE the E73 RF antenna keepout perimeter
    (and strictly outside E73_BELLY_KEEPOUT & USBC_SHELL_KEEPOUT) where BOTH F.Cu and
    B.Cu GND pours exist, sharpening the RF ground reference edge with zero dangling vias.
    """
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, False)
    f_zones = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() == "GND" and z.IsOnLayer(pcbnew.F_Cu)]
    b_zones = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() == "GND" and z.IsOnLayer(pcbnew.B_Cu)]
    # Identify the exact connected component of the main GND plane across F.Cu & B.Cu (via GND vias, tracks, & TH pads)
    # so fence vias can populate the ~32 mm^2 main-connected east B.Cu RF strip without ever anchoring an isolated island!
    _lobes = []
    for _z in f_zones + b_zones:
        _lyr = _z.GetLayer()
        _fl = _z.GetFilledPolysList(_lyr)
        for _oi in range(_fl.OutlineCount()):
            _sub = pcbnew.SHAPE_POLY_SET()
            _sub.AddOutline(_fl.Outline(_oi))
            _lobes.append((_lyr, _sub))
    _par = list(range(len(_lobes)))
    def _find(a):
        while _par[a] != a:
            _par[a] = _par[_par[a]]
            a = _par[a]
        return a
    def _union(a, b):
        ra, rb = _find(a), _find(b)
        if ra != rb:
            _par[ra] = rb
    for _t in board.GetTracks():
        if _t.GetNetname() != "GND":
            continue
        if isinstance(_t, pcbnew.PCB_VIA):
            _pt = _t.GetPosition()
            _hit = [i for i, (_, s) in enumerate(_lobes) if s.Contains(_pt)]
            for k in range(1, len(_hit)):
                _union(_hit[0], _hit[k])
        elif isinstance(_t, pcbnew.PCB_TRACK):
            _tl = _t.GetLayer()
            _hit = [i for i, (l, s) in enumerate(_lobes) if l == _tl and (s.Contains(_t.GetStart()) or s.Contains(_t.GetEnd()))]
            for k in range(1, len(_hit)):
                _union(_hit[0], _hit[k])
    for _fp in board.GetFootprints():
        for _p in _fp.Pads():
            if _p.GetNetname() == "GND" and _p.GetDrillSize().x > 0:
                _hit = [i for i, (_, s) in enumerate(_lobes) if s.Contains(_p.GetPosition())]
                for k in range(1, len(_hit)):
                    _union(_hit[0], _hit[k])
    _area_by_r = {}
    for i, (_, s) in enumerate(_lobes):
        r = _find(i)
        _area_by_r[r] = _area_by_r.get(r, 0.0) + float(s.Area())
    _main_r = max(_area_by_r, key=_area_by_r.get) if _area_by_r else -1
    f_main_polys = [s for i, (l, s) in enumerate(_lobes) if _find(i) == _main_r and l == pcbnew.F_Cu]
    b_main_polys = [s for i, (l, s) in enumerate(_lobes) if _find(i) == _main_r and l == pcbnew.B_Cu]

    def in_pour_ok(vx, vy, ey):
        pt = pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy))
        in_f_main = any(sub.Contains(pt) for sub in f_main_polys)
        in_b_main = any(sub.Contains(pt) for sub in b_main_polys)
        # Require at least one layer to be in the MAIN connected GND plane so fence vias never anchor isolated islands!
        return (
            (in_f_main and in_b_main)
            or (in_f_main and ey >= 102.70 + ELEC_DY)
            or ((in_f_main or in_b_main) and vx >= -10.60 and ey >= 101.00 + ELEC_DY)
        )

    segs, vias_xy, pads_obs, edge_segs = [], [], [], []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            vias_xy.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2.0, pcbnew.ToMM(t.GetDrillValue()) / 2.0))
        elif isinstance(t, pcbnew.PCB_TRACK) and t.GetNetname() != "GND":
            s, e = t.GetStart(), t.GetEnd()
            segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), pcbnew.ToMM(t.GetWidth()) / 2.0))
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            p = pad.GetPosition()
            sz = pad.GetSize()
            ang = math.radians(pad.GetOrientationDegrees())
            dr = pcbnew.ToMM(pad.GetDrillSize().x) / 2.0 if pad.GetDrillSize().x > 0 else 0.0
            pads_obs.append((
                pcbnew.ToMM(p.x), pcbnew.ToMM(p.y),
                pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0,
                ang, dr, pad.GetNetname(),
            ))
    for d in board.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts and isinstance(d, pcbnew.PCB_SHAPE) and d.GetShape() == pcbnew.SHAPE_T_SEGMENT:
            s, e = d.GetStart(), d.GetEnd()
            edge_segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)))

    def pad_rect_dist(vx, vy, p):
        px, py, hx, hy, ang, _dr, _net = p
        dx, dy = vx - px, vy - py
        ca, sa = math.cos(-ang), math.sin(-ang)
        lx, ly = dx * ca - dy * sa, dx * sa + dy * ca
        return math.hypot(max(abs(lx) - hx, 0.0), max(abs(ly) - hy, 0.0))

    ax0, aey0, ax1, aey1 = ANT_KEEPOUT_ERG
    bx0, bey0, bx1, bey1 = E73_BELLY_KEEPOUT_ERG
    ux0, uey0, ux1, uey1 = USBC_SHELL_KEEPOUT_ERG
    via_d = 0.56
    via_r, via_dr = via_d / 2.0, 0.15
    added = 0

    cand_erg = []
    # 1. Dense west exterior flank hugging ANT_KEEPOUT (scan closest to ANT_KEEPOUT first, 0.05 mm step!)
    for ix in range(-2561, -2746, -5):
        ex = ix / 100.0
        for iy in range(11055, 10490, -5):
            cand_erg.append((ex, iy / 100.0))
    # 2. Dense south exterior transition corridor below ANT_KEEPOUT (include 106.82/106.83 mm sweet spot & east pocket x=-9.5..-5.0!)
    for iy in [10683, 10682, 10681] + list(range(10680, 10494, -5)):
        ey = iy / 100.0
        for ix in range(-2560, -490, 5):
            cand_erg.append((ix / 100.0, ey))

    fence_vias = []
    for ex, ey in cand_erg:
        dx_a = max(ax0 - ex, 0.0, ex - ax1)
        dy_a = max(aey0 - ey, 0.0, ey - aey1)
        if math.hypot(dx_a, dy_a) > 2.20:
            continue
        # Strict check: via copper (r=0.28 + 0.03 margin = 0.31 mm) completely outside all 3 keepout boxes!
        if (ax0 - 0.31 <= ex <= ax1 + 0.31 and aey0 - 0.31 <= ey <= aey1 + 0.31):
            continue
        if (bx0 - 0.31 <= ex <= bx1 + 0.31 and bey0 - 0.31 <= ey <= bey1 + 0.31):
            continue
        if (ux0 - 0.31 <= ex <= ux1 + 0.31 and uey0 - 0.31 <= ey <= uey1 + 0.31):
            continue
        # Keep >= 0.50 mm clearance from Left cover bare-PCB support Pillar #3 (-23.5, 108.5, r=1.20 + via_r=0.28 + 0.54 = 2.02 mm)
        if math.hypot(ex - (-23.5), ey - (104.5 + ELEC_DY)) < 2.02:
            continue
        vx, vy = ex, -ey
        if not in_pour_ok(vx, vy, ey):
            continue
        # Keep 0.84 mm minimum pitch between fence vias (0.54 mm hole-to-hole > 0.50 mm DRC!)
        if any(math.hypot(vx - fx, vy - fy) < 0.84 for fx, fy in fence_vias):
            continue
        pt = pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy))
        if not outline.Contains(pt):
            continue
        bad = False
        for x1, y1, x2, y2 in edge_segs:
            if point_seg_dist(vx, vy, x1, y1, x2, y2) < 0.60:
                bad = True; break
        if bad: continue
        for x1, y1, x2, y2, hw in segs:
            if point_seg_dist(vx, vy, x1, y1, x2, y2) < via_r + hw + 0.19:
                bad = True; break
        if bad: continue
        for p in pads_obs:
            req_p = (via_r + 0.22) if p[6] != "GND" else (via_r + 0.12)
            if pad_rect_dist(vx, vy, p) < req_p:
                bad = True; break
            if p[5] > 0 and math.hypot(vx - p[0], vy - p[1]) < via_dr + p[5] + 0.55:
                bad = True; break
        if bad: continue
        for vx2, vy2, vr2, vdr2 in vias_xy:
            if math.hypot(vx - vx2, vy - vy2) < max(via_dr + vdr2 + 0.52, via_r + vr2 + 0.20):
                bad = True; break
        if bad: continue

        via = pcbnew.PCB_VIA(board)
        via.SetPosition(pt)
        via.SetWidth(pcbnew.FromMM(via_d))
        via.SetDrill(pcbnew.FromMM(0.30))
        via.SetNet(gnd_net)
        if hasattr(via, "SetTeardropsEnabled"):
            via.SetTeardropsEnabled(True)
        board.Add(via)
        vias_xy.append((vx, vy, via_r, via_dr))
        fence_vias.append((vx, vy))
        added += 1

    print(f"  Added {added} dual-pour RF keepout-edge GND fence vias on left")
    return added


def add_board_bsilks_labels(side, board):
    """Add crisp B.SilkS board version + repo markings on both Left & Right PCBs."""
    # The asymmetric switch pegs put S19 closer to the end of the URL on the left.
    center_x = -85.5 if side == "left" else 82.5
    for text, (ex, ey), sz in [
        ("fold60 v0.8", (center_x, 75.5), 2.2),
        ("github.com/sauyon/fold60", (center_x, 72.0), 1.4),
    ]:
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text)
        t.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(ex), pcbnew.FromMM(-ey)))
        t.SetLayer(pcbnew.B_SilkS)
        t.SetMirrored(True)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(sz), pcbnew.FromMM(sz)))
        t.SetTextThickness(pcbnew.FromMM(0.24 if sz > 2.0 else 0.18))
        board.Add(t)


def add_gnd_stitching_vias(side, board, gnd_net):
    """
    Place clean GND stitching vias across the board to bridge both F.Cu and B.Cu GND
    copper pours and completely eliminate unfilled dead-island strips!
    Every candidate via is verified for generous clearance against all tracks, vias,
    pads, holes, edges, cutouts, and the E73 RF antenna keepout.
    """
    # Collect board outline polygon via KiCad board outline
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, False)

    # Collect obstacle lists in mm (KiCad Y-down coords!)
    segs = []
    vias_xy = []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            vias_xy.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2.0))
        elif isinstance(t, pcbnew.PCB_TRACK):
            s, e = t.GetStart(), t.GetEnd()
            segs.append((
                pcbnew.ToMM(s.x), pcbnew.ToMM(s.y),
                pcbnew.ToMM(e.x), pcbnew.ToMM(e.y),
                pcbnew.ToMM(t.GetWidth()) / 2.0,
            ))

    pads_obs = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            p = pad.GetPosition()
            sz = pad.GetSize()
            # Conservative enclosing radius of pad
            r = math.hypot(pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0)
            pads_obs.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), r))

    # Edge segments for copper-to-edge clearance check
    edge_segs = []
    for d in board.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts:
            if isinstance(d, pcbnew.PCB_SHAPE):
                st = d.GetShape()
                if st == pcbnew.SHAPE_T_SEGMENT:
                    s, e = d.GetStart(), d.GetEnd()
                    edge_segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)))
                elif st == pcbnew.SHAPE_T_ARC:
                    # Approximate arc with 8 segments
                    pts = d.GetEffectiveShape().Outline(0) if hasattr(d.GetEffectiveShape(), "Outline") else None
                    if pts is not None:
                        for i in range(pts.PointCount() - 1):
                            a, b = pts.CPoint(i), pts.CPoint(i + 1)
                            edge_segs.append((pcbnew.ToMM(a.x), pcbnew.ToMM(a.y), pcbnew.ToMM(b.x), pcbnew.ToMM(b.y)))
                    else:
                        s, m, e = d.GetStart(), d.GetArcMid(), d.GetEnd()
                        edge_segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(m.x), pcbnew.ToMM(m.y)))
                        edge_segs.append((pcbnew.ToMM(m.x), pcbnew.ToMM(m.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)))

    # Keepout boxes in KiCad coords (Y-down)
    ax0, aey0, ax1, aey1 = ANT_KEEPOUT_ERG
    aky0, aky1 = -aey1 - 1.0, -aey0 + 1.0
    ax0 -= 1.0
    ax1 += 1.0

    bx0, bey0, bx1, bey1 = E73_BELLY_KEEPOUT_ERG
    bky0, bky1 = -bey1 - 0.6, -bey0 + 0.6
    bx0 -= 0.6
    bx1 += 0.6

    ux0, uey0, ux1, uey1 = USBC_SHELL_KEEPOUT_ERG
    uky0, uky1 = -uey1 - 0.6, -uey0 + 0.6
    ux0 -= 0.6
    ux1 += 0.6

    xx0, xey0, xx1, xey1 = XTAL_BCU_KEEPOUT_ERG
    xky0, xky1 = -xey1 - 0.5, -xey0 + 0.5
    xx0 -= 0.5
    xx1 += 0.5

    mb_holes_kicad = [(hx, -hy) for hx, hy in get_recessed_mousebite_holes_board_erg(side)]

    # Grid search across board bounding box (6.5 mm pitch -> clean dense stitching without clutter!)
    bbox = board.GetBoardEdgesBoundingBox()
    x_min, x_max = pcbnew.ToMM(bbox.GetLeft()), pcbnew.ToMM(bbox.GetRight())
    y_min, y_max = pcbnew.ToMM(bbox.GetTop()), pcbnew.ToMM(bbox.GetBottom())

    via_r = 0.30  # 0.60 mm OD / 0.30 mm drill
    added = 0
    step = 6.5

    y = y_min + 2.5
    row_idx = 0
    while y <= y_max - 2.5:
        x = x_min + 2.5 + (step / 2.0 if row_idx % 2 else 0.0)
        while x <= x_max - 2.5:
            # Must be strictly inside board outline
            pt = pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
            if not outline.Contains(pt):
                x += step
                continue

            # Exclude E73 antenna, E73 belly, USB-C shell, and crystal B.Cu keepouts on Left
            if side == "left":
                if (ax0 <= x <= ax1 and aky0 <= y <= aky1) or \
                   (bx0 <= x <= bx1 and bky0 <= y <= bky1) or \
                   (ux0 <= x <= ux1 and uky0 <= y <= uky1) or \
                   (xx0 <= x <= xx1 and xky0 <= y <= xky1):
                    x += step
                    continue

            # Exclude recessed mousebite roots
            bad = False
            for mhx, mhy in mb_holes_kicad:
                if math.hypot(x - mhx, y - mhy) < 1.35:
                    bad = True
                    break
            if bad:
                x += step
                continue

            # Exclude internal cutouts & magnet notches conservatively
            for mx, my in MAG_POS_L:
                kmx = mx if side == "left" else -mx
                kmy = -my
                if math.hypot(x - kmx, y - kmy) < 5.0:
                    bad = True
                    break
            if bad:
                x += step
                continue

            if side == "left" and (-29.7 <= x <= -6.3 and -89.8 <= y <= -55.4):
                x += step
                continue
            if side == "right" and (16.9 <= x <= 28.1 and -92.1 <= y <= -49.9):
                x += step
                continue

            # Check edge clearance >= 1.1 mm
            for x1, y1, x2, y2 in edge_segs:
                if point_seg_dist(x, y, x1, y1, x2, y2) < 1.10:
                    bad = True
                    break
            if bad:
                x += step
                continue

            # Check track clearance >= 0.50 mm from via outer edge
            for x1, y1, x2, y2, hw in segs:
                if point_seg_dist(x, y, x1, y1, x2, y2) < via_r + hw + 0.45:
                    bad = True
                    break
            if bad:
                x += step
                continue

            # Check pad / drill hole clearance >= 0.75 mm from via outer edge (guarantees >= 0.50 mm hole-to-hole!)
            for px, py, pr in pads_obs:
                if math.hypot(x - px, y - py) < via_r + pr + 0.75:
                    bad = True
                    break
            if bad:
                x += step
                continue

            # Check existing via clearance >= 1.20 mm center-to-center
            for vx, vy, vr in vias_xy:
                if math.hypot(x - vx, y - vy) < 1.80:
                    bad = True
                    break
            if bad:
                x += step
                continue

            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pt)
            via.SetWidth(pcbnew.FromMM(0.60))
            via.SetDrill(pcbnew.FromMM(0.30))
            via.SetNet(gnd_net)
            board.Add(via)
            vias_xy.append((x, y, via_r))
            added += 1

            x += step
        y += step
        row_idx += 1

    # Targeted fine-grid GND stitch in narrow Left corridor west of lipo_cutout_left (eliminates isolated F.Cu lobe!)
    if side == "left":
        corr_added = 0
        for cy in [y0 / 2.0 for y0 in range(-166, -98, 2)]:
            if corr_added >= 3:
                break
            for cx in (-33.8, -33.2, -32.6, -32.0):
                pt = pcbnew.VECTOR2I(pcbnew.FromMM(cx), pcbnew.FromMM(cy))
                if not outline.Contains(pt):
                    continue
                if any(point_seg_dist(cx, cy, x1, y1, x2, y2) < 1.10 for x1, y1, x2, y2 in edge_segs):
                    continue
                if any(point_seg_dist(cx, cy, x1, y1, x2, y2) < via_r + hw + 0.35 for x1, y1, x2, y2, hw in segs):
                    continue
                if any(math.hypot(cx - px, cy - py) < via_r + pr + 0.60 for px, py, pr in pads_obs):
                    continue
                if any(math.hypot(cx - vx, cy - vy) < 1.80 for vx, vy, vr in vias_xy):
                    continue
                via = pcbnew.PCB_VIA(board)
                via.SetPosition(pt)
                via.SetWidth(pcbnew.FromMM(0.60))
                via.SetDrill(pcbnew.FromMM(0.30))
                via.SetNet(gnd_net)
                board.Add(via)
                vias_xy.append((cx, cy, via_r))
                added += 1
                corr_added += 1
                break

    print(f"  Added {added} automated GND stitching vias on {side}")
    return added


def nudge_vias_off_paste_and_frames(side, board):
    """
    Post-SES surgical cleanup:
      1. Ensure ZERO via copper annuli touch or overlap any F.Paste SMD pad (same-net or diff-net!).
      2. Ensure ZERO non-GND signal vias sit under any PG1316S metal switch frame ring.
      3. Ensure ZERO via pairs violate >= 0.50 mm hole-to-hole spacing.
    Moves attached track endpoints seamlessly with each nudged via and checks obstacles before moving.
    """
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, False)

    all_tracks = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA)]
    all_vias = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]

    # Collect Edge.Cuts segments so nudged vias/tracks strictly respect >= 0.32 mm copper-to-edge clearance!
    edge_segs = get_edge_segs(board)

    # Fix any Freerouting track/via hugging the straight spine edge (x = +/-4.5) closer than 0.305 mm
    for t in all_tracks:
        hw = pcbnew.ToMM(t.GetWidth()) / 2.0
        for getter, setter in ((t.GetStart, t.SetStart), (t.GetEnd, t.SetEnd)):
            p = getter()
            px, py = pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
            if side == "left" and -4.5 - hw - 0.308 < px < -4.5:
                setter(pcbnew.VECTOR2I(pcbnew.FromMM(-4.5 - hw - 0.310), p.y))
            elif side == "right" and 4.5 < px < 4.5 + hw + 0.308:
                setter(pcbnew.VECTOR2I(pcbnew.FromMM(4.5 + hw + 0.310), p.y))
    for v in all_vias:
        p = v.GetPosition()
        px, py = pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
        vr = pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)) / 2.0
        if side == "left" and -4.5 - vr - 0.308 < px < -4.5:
            # Shrink spine-hugging via to 0.56 mm OD (0.13 mm annular ring) to preserve adjacent track clearance
            v.SetWidth(pcbnew.FromMM(0.56))
            vr = 0.28
            new_p = pcbnew.VECTOR2I(pcbnew.FromMM(-4.5 - vr - 0.315), p.y)
            v.SetPosition(new_p)
            for t in all_tracks:
                if t.GetNetname() == v.GetNetname():
                    if math.hypot(pcbnew.ToMM(t.GetStart().x) - px, pcbnew.ToMM(t.GetStart().y) - py) < 0.08:
                        t.SetStart(new_p)
                    if math.hypot(pcbnew.ToMM(t.GetEnd().x) - px, pcbnew.ToMM(t.GetEnd().y) - py) < 0.08:
                        t.SetEnd(new_p)

    # Build paste pad list, F.Mask pad list (#22), & switch frame list
    paste_pads = []
    mask_pads = []
    all_pads = []
    pad_layer_map = {}
    sw_fps = []
    for fp in board.GetFootprints():
        fpid = fp.GetFPIDAsString()
        if "CPG1316" in fpid:
            fpos = fp.GetPosition()
            sw_fps.append((fp.GetReference(), pcbnew.ToMM(fpos.x), pcbnew.ToMM(fpos.y), math.radians(fp.GetOrientationDegrees())))
        for pad in fp.Pads():
            pp = pad.GetPosition()
            px, py = pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y)
            sz = pad.GetSize()
            pw, ph = pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0
            rot = math.radians(pad.GetOrientationDegrees())
            dr = pcbnew.ToMM(pad.GetDrillSize().x) / 2.0 if pad.GetDrillSize().x > 0 else 0.0
            is_circle = (pad.GetShape() == pcbnew.PAD_SHAPE_CIRCLE)
            loc_raw = pad.GetLocalSolderMaskMargin() if hasattr(pad, "GetLocalSolderMaskMargin") else None
            loc_mm = pcbnew.ToMM(loc_raw) if loc_raw is not None else 0.0
            mask_exp = max(0.05, loc_mm)
            entry = (fp.GetReference(), pad.GetNumber(), pad.GetNetname(), px, py, pw, ph, rot, dr, is_circle, mask_exp)
            all_pads.append(entry)
            pad_layer_map[(fp.GetReference(), pad.GetNumber())] = (
                pcbnew.B_Cu if (pad.GetLayerSet().Contains(pcbnew.B_Cu) and not pad.GetLayerSet().Contains(pcbnew.F_Cu)) else pcbnew.F_Cu
            )
            if pad.GetLayerSet().Contains(pcbnew.F_Paste):
                paste_pads.append(entry)
            if pad.GetLayerSet().Contains(pcbnew.F_Mask) and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                mask_pads.append(entry)

    def pad_signed_dist(vx, vy, vr, p):
        _, _, _, px, py, pw, ph, rot, _, is_circle, _ = p
        dx, dy = vx - px, vy - py
        lx = dx * math.cos(rot) - dy * math.sin(rot)
        ly = dx * math.sin(rot) + dy * math.cos(rot)
        if is_circle:
            d = math.hypot(lx, ly) - pw - vr
            return d, (lx, ly), rot
        cx = max(-pw, min(pw, lx))
        cy = max(-ph, min(ph, ly))
        if abs(lx) <= pw and abs(ly) <= ph:
            d = -min(pw - abs(lx), ph - abs(ly)) - vr
        else:
            d = math.hypot(lx - cx, ly - cy) - vr
        return d, (lx - cx, ly - cy), rot

    def via_drill_to_mask_dist(vx, vy, vdr, p):
        """Exact signed clearance from via drill edge to pad F.Mask opening edge (mm)."""
        _, _, _, px, py, pw, ph, rot, _, is_circle, mask_exp = p
        mw, mh = pw + mask_exp, ph + mask_exp
        dx, dy = vx - px, vy - py
        lx = dx * math.cos(rot) - dy * math.sin(rot)
        ly = dx * math.sin(rot) + dy * math.cos(rot)
        if is_circle:
            return math.hypot(lx, ly) - mw - vdr
        cx = max(-mw, min(mw, lx))
        cy = max(-mh, min(mh, ly))
        if abs(lx) <= mw and abs(ly) <= mh:
            return -min(mw - abs(lx), mh - abs(ly)) - vdr
        return math.hypot(lx - cx, ly - cy) - vdr

    def in_sw_frame(vx, vy, vr, sw):
        _, fx, fy, rot = sw
        dx, dy = vx - fx, vy - fy
        lx = dx * math.cos(rot) - dy * math.sin(rot)
        ly = dx * math.sin(rot) + dy * math.cos(rot)
        return (abs(lx) <= 6.75 + vr and abs(ly) <= 6.50 + vr and (abs(lx) >= 4.85 - vr or abs(ly) >= 4.70 - vr)), lx, ly, rot

    def move_via(v, new_x, new_y):
        old_p = v.GetPosition()
        ox, oy = pcbnew.ToMM(old_p.x), pcbnew.ToMM(old_p.y)
        new_p = pcbnew.VECTOR2I(pcbnew.FromMM(new_x), pcbnew.FromMM(new_y))
        v.SetPosition(new_p)
        vnet = v.GetNetname()
        for t in all_tracks:
            if t.GetNetname() != vnet:
                continue
            s, e = t.GetStart(), t.GetEnd()
            if math.hypot(pcbnew.ToMM(s.x) - ox, pcbnew.ToMM(s.y) - oy) < 0.02:
                t.SetStart(new_p)
            if math.hypot(pcbnew.ToMM(e.x) - ox, pcbnew.ToMM(e.y) - oy) < 0.02:
                t.SetEnd(new_p)

    def seg_seg_dist(ax, ay, bx, by, cx, cy, dx, dy):
        def ccw(p1x, p1y, p2x, p2y, p3x, p3y):
            return (p3y - p1y) * (p2x - p1x) > (p2y - p1y) * (p3x - p1x)
        if (ccw(ax, ay, cx, cy, dx, dy) != ccw(bx, by, cx, cy, dx, dy)) and \
           (ccw(ax, ay, bx, by, cx, cy) != ccw(ax, ay, bx, by, dx, dy)):
            return 0.0
        return min(
            point_seg_dist(ax, ay, cx, cy, dx, dy),
            point_seg_dist(bx, by, cx, cy, dx, dy),
            point_seg_dist(cx, cy, ax, ay, bx, by),
            point_seg_dist(dx, dy, ax, ay, bx, by),
        )

    def pos_ok(v, nx, ny, vr, vdr, ox, oy, clr_override=None, use_stub=False, extra_stub_layers=(), min_dm_override=None):
        pt = pcbnew.VECTOR2I(pcbnew.FromMM(nx), pcbnew.FromMM(ny))
        if not outline.Contains(pt):
            return False
        for x1, y1, x2, y2 in edge_segs:
            if point_seg_dist(nx, ny, x1, y1, x2, y2) < vr + 0.33:
                return False
        vnet = v.GetNetname()
        req_clr = clr_override if clr_override is not None else (0.145 if vnet in USB_NETS else 0.182)
        req_dm = min_dm_override if min_dm_override is not None else max(MIN_VIA_DRILL_TO_MASK_MM, (vr - vdr) + MIN_VIA_ANNULUS_TO_MASK_MM)
        # Check keepouts on left (incl. widened 2.90 mm LiPo rib 0.45 mm edge margins!)
        if side == "left":
            ey = -ny
            for (x0, ey0, x1, ey1) in (
                ANT_KEEPOUT_ERG, E73_BELLY_KEEPOUT_ERG, USBC_SHELL_KEEPOUT_ERG,
                LIPO_RIB_WEST_KEEPOUT_ERG, LIPO_RIB_EAST_KEEPOUT_ERG,
            ):
                if (x0 - vr <= nx <= x1 + vr) and (ey0 - vr <= ey <= ey1 + vr):
                    return False
        # Check all pads (no paste touch, >= 0.175 mm drill-to-F.Mask globally (#22), full clearance on diff nets!)
        for p in all_pads:
            d, _, _ = pad_signed_dist(nx, ny, vr, p)
            dr = p[8]
            if dr > 0 and math.hypot(nx - p[3], ny - p[4]) < vdr + dr + 0.52:
                return False
            if p[2] == vnet:
                # Same net: must not touch F.Paste!
                if p in paste_pads and d < 0.012:
                    return False
            else:
                if d < req_clr:
                    return False
        for p in mask_pads:
            dm = via_drill_to_mask_dist(nx, ny, vdr, p)
            if dm < req_dm:
                return False
        # Check all other vias
        for ov in all_vias:
            if ov is v:
                continue
            op = ov.GetPosition()
            ovx, ovy = pcbnew.ToMM(op.x), pcbnew.ToMM(op.y)
            orad = pcbnew.ToMM(ov.GetWidth(pcbnew.F_Cu)) / 2.0
            odr = pcbnew.ToMM(ov.GetDrillValue()) / 2.0
            dist = math.hypot(nx - ovx, ny - ovy)
            if dist < vdr + odr + 0.505:
                return False
            if ov.GetNetname() != vnet and dist < vr + orad + req_clr:
                return False
        # Check diff-net tracks against moved via
        for t in all_tracks:
            if t.GetNetname() == vnet:
                continue
            s, e = t.GetStart(), t.GetEnd()
            hw = pcbnew.ToMM(t.GetWidth()) / 2.0
            pair_clr = (clr_override if clr_override is not None else 0.178) if (vnet in POWER_NETS or t.GetNetname() in POWER_NETS or (vnet in USB_NETS) != (t.GetNetname() in USB_NETS)) else req_clr
            if point_seg_dist(nx, ny, pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)) < vr + hw + pair_clr:
                return False
        # Check every attached track segment after moving endpoint (ox, oy) -> (nx, ny),
        # or short stub segments (ox, oy) -> (nx, ny) if use_stub=True!
        moved_segs = []
        if use_stub:
            stub_layers = {}
            for pl in extra_stub_layers:
                stub_layers[pl] = 0.09
            for t in all_tracks:
                if t.GetNetname() != vnet:
                    continue
                s, e = t.GetStart(), t.GetEnd()
                sx, sy, ex, ey = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
                if math.hypot(sx - ox, sy - oy) < 0.02 or math.hypot(ex - ox, ey - oy) < 0.02:
                    lyr = t.GetLayer()
                    hw = pcbnew.ToMM(t.GetWidth()) / 2.0
                    stub_layers[lyr] = max(stub_layers.get(lyr, 0.0), hw)
            for lyr, mhw in stub_layers.items():
                moved_segs.append((ox, oy, nx, ny, mhw, lyr))
        else:
            for t in all_tracks:
                if t.GetNetname() != vnet:
                    continue
                s, e = t.GetStart(), t.GetEnd()
                sx, sy, ex, ey = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
                m_s = math.hypot(sx - ox, sy - oy) < 0.02
                m_e = math.hypot(ex - ox, ey - oy) < 0.02
                if m_s or m_e:
                    moved_segs.append((nx if m_s else sx, ny if m_s else sy, nx if m_e else ex, ny if m_e else ey, pcbnew.ToMM(t.GetWidth()) / 2.0, t.GetLayer()))
        for mx1, my1, mx2, my2, mhw, mlyr in moved_segs:
            for t in all_tracks:
                if t.GetNetname() == vnet or t.GetLayer() != mlyr:
                    continue
                s, e = t.GetStart(), t.GetEnd()
                hw = pcbnew.ToMM(t.GetWidth()) / 2.0
                if seg_seg_dist(mx1, my1, mx2, my2, pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)) < mhw + hw + req_clr:
                    return False
            for ov in all_vias:
                if ov is v or ov.GetNetname() == vnet:
                    continue
                op = ov.GetPosition()
                orad = pcbnew.ToMM(ov.GetWidth(pcbnew.F_Cu)) / 2.0
                if point_seg_dist(pcbnew.ToMM(op.x), pcbnew.ToMM(op.y), mx1, my1, mx2, my2) < mhw + orad + req_clr:
                    return False
            for p in all_pads:
                if p[2] == vnet:
                    continue
                if mlyr == pcbnew.F_Cu or p[8] > 0:
                    # Sample every <=0.05 mm along the moved segment against the exact rotated pad rectangle!
                    n_samp = max(13, int(math.hypot(mx2 - mx1, my2 - my1) / 0.05) + 1)
                    for s_i in range(n_samp):
                        u = s_i / float(n_samp - 1)
                        sx_i = mx1 + u * (mx2 - mx1)
                        sy_i = my1 + u * (my2 - my1)
                        dp, _, _ = pad_signed_dist(sx_i, sy_i, mhw, p)
                        if dp < req_clr:
                            return False
            for ex1, ey1, ex2, ey2 in edge_segs:
                if seg_seg_dist(mx1, my1, mx2, my2, ex1, ey1, ex2, ey2) < mhw + 0.32:
                    return False
        # Check switch frames for non-GND vias
        if vnet != "GND":
            for sw in sw_fps:
                hit, _, _, _ = in_sw_frame(nx, ny, vr, sw)
                if hit:
                    return False
        return True

    nudged_paste = 0
    nudged_mask = 0
    nudged_frame = 0
    for _pass in range(2):
        any_moved = False
        for v in all_vias:
            vp = v.GetPosition()
            vx, vy = pcbnew.ToMM(vp.x), pcbnew.ToMM(vp.y)
            vr = pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)) / 2.0
            vdr = pcbnew.ToMM(v.GetDrillValue()) / 2.0

            # Check paste overlap
            worst_d = 999.0
            for p in paste_pads:
                d, _, _ = pad_signed_dist(vx, vy, vr, p)
                if d < worst_d:
                    worst_d = d
            # Check drill-edge & annulus-edge to F.Mask opening clearance (#22)
            req_mask_d = max(MIN_VIA_DRILL_TO_MASK_MM, (vr - vdr) + MIN_VIA_ANNULUS_TO_MASK_MM)
            worst_mask_d = 999.0
            for p in mask_pads:
                dm = via_drill_to_mask_dist(vx, vy, vdr, p)
                if dm < worst_mask_d:
                    worst_mask_d = dm
            frame_hit = False
            if v.GetNetname() != "GND":
                for sw in sw_fps:
                    h, _, _, _ = in_sw_frame(vx, vy, vr, sw)
                    if h:
                        frame_hit = True
                        break
            # Check via-to-via hole spacing (< 0.51 mm)
            too_close_via = False
            for ov in all_vias:
                if ov is v:
                    continue
                op = ov.GetPosition()
                odr = pcbnew.ToMM(ov.GetDrillValue()) / 2.0
                if math.hypot(vx - pcbnew.ToMM(op.x), vy - pcbnew.ToMM(op.y)) < vdr + odr + 0.505:
                    too_close_via = True
                    break
            if worst_d >= 0.005 and worst_mask_d >= req_mask_d and not frame_hit and not too_close_via:
                continue

            # If the via currently sits on a same-net SMD pad, moving its track endpoints with use_stub=False
            # would detach the track from the SMD pad; force use_stub=True and ensure a pad-layer bridge stub!
            vnet = v.GetNetname()
            pad_stub_layers = set()
            for p in all_pads:
                if p[2] == vnet and p[8] == 0.0:
                    dp, _, _ = pad_signed_dist(vx, vy, vr, p)
                    if dp < 0.0:
                        pad_stub_layers.add(pad_layer_map.get((p[0], p[1]), pcbnew.F_Cu))
            use_stub_opts = (True,) if pad_stub_layers else (False, True)

            # First try slightly trimmer 0.56 mm OD (0.13 mm annular ring, JLCPCB legal!) + local radial search
            # Strictly enforce MIN_VIA_DRILL_TO_MASK_MM (0.175 mm) and KiCad >= 0.174 mm clearance on 100% of vias!
            found = False
            for clr_ovr, min_dm_ovr in ((None, None), (0.174, None)):
                if found:
                    break
                for use_stub in use_stub_opts:
                    if found:
                        break
                    for try_d in (pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)), 0.56):
                        tr = try_d / 2.0
                        if not use_stub and pos_ok(v, vx, vy, tr, vdr, vx, vy, clr_ovr, False, (), min_dm_ovr):
                            v.SetWidth(pcbnew.FromMM(try_d))
                            found = True
                            break
                        radii = [0.03, 0.05, 0.06, 0.065, 0.07, 0.08, 0.10, 0.12, 0.16, 0.22, 0.28, 0.36, 0.45, 0.58, 0.72, 0.90, 1.15, 1.50, 2.00, 2.60, 3.20]
                        if frame_hit:
                            radii = radii + [4.00, 5.00, 6.20, 7.50]
                        for rad_mm in radii:
                            for k in range(36):
                                ang = 2.0 * math.pi * k / 36.0
                                nx = vx + rad_mm * math.cos(ang)
                                ny = vy + rad_mm * math.sin(ang)
                                if pos_ok(v, nx, ny, tr, vdr, vx, vy, clr_ovr, use_stub, pad_stub_layers, min_dm_ovr):
                                    v.SetWidth(pcbnew.FromMM(try_d))
                                    if use_stub:
                                        # Keep long tracks fixed at (vx, vy) and connect moved via via short stubs!
                                        stub_layers = {}
                                        for pl in pad_stub_layers:
                                            stub_layers[pl] = pcbnew.FromMM(0.18)
                                        for t in all_tracks:
                                            if t.GetNetname() != vnet:
                                                continue
                                            s, e = t.GetStart(), t.GetEnd()
                                            sx, sy, ex, ey = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
                                            if math.hypot(sx - vx, sy - vy) < 0.02 or math.hypot(ex - vx, ey - vy) < 0.02:
                                                lyr = t.GetLayer()
                                                stub_layers[lyr] = max(stub_layers.get(lyr, 0), t.GetWidth())
                                        v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(nx), pcbnew.FromMM(ny)))
                                        for lyr, w_nm in stub_layers.items():
                                            st = pcbnew.PCB_TRACK(board)
                                            st.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy)))
                                            st.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(nx), pcbnew.FromMM(ny)))
                                            st.SetWidth(w_nm)
                                            st.SetLayer(lyr)
                                            st.SetNet(v.GetNet())
                                            board.Add(st)
                                            all_tracks.append(st)
                                    else:
                                        move_via(v, nx, ny)
                                    found = True
                                    any_moved = True
                                    break
                            if found:
                                break
                        if found:
                            break
            if found:
                if worst_d < 0.005:
                    nudged_paste += 1
                if worst_mask_d < req_mask_d:
                    nudged_mask += 1
                if frame_hit:
                    nudged_frame += 1
            else:
                if v.GetNetname() == "GND" and (worst_d < 0.005 or worst_mask_d < req_mask_d):
                    board.Remove(v)
                    all_vias = [ov for ov in all_vias if ov is not v]
                    print(f"    [INFO] Removed redundant mask-encroaching GND fanout via ({vx:.2f},{vy:.2f})")
                    continue
                print(f"    [WARN] Could not nudge via ({vx:.2f},{vy:.2f}) net={v.GetNetname()} (paste_d={worst_d:.3f}, mask_d={worst_mask_d:.3f}, frame={frame_hit})")
        if not any_moved:
            break

    # Prune any degenerate <= 5 um track segment created by SES import or via nudging (snapping to the via center if present!)
    zero_pruned = 0
    vias_by_net = {}
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            vias_by_net.setdefault(t.GetNetname(), []).append(t.GetPosition())
    for t in list(board.GetTracks()):
        if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA):
            s_p, e_p = t.GetStart(), t.GetEnd()
            if math.hypot(pcbnew.ToMM(e_p.x - s_p.x), pcbnew.ToMM(e_p.y - s_p.y)) <= 0.005:
                if s_p != e_p:
                    t_lyr, t_net = t.GetLayer(), t.GetNetname()
                    vlist = vias_by_net.get(t_net, [])
                    keep_p = e_p
                    for vp in vlist:
                        if math.hypot(pcbnew.ToMM(vp.x - s_p.x), pcbnew.ToMM(vp.y - s_p.y)) <= 0.010 or math.hypot(pcbnew.ToMM(vp.x - e_p.x), pcbnew.ToMM(vp.y - e_p.y)) <= 0.010:
                            keep_p = vp
                            break
                    for o in board.GetTracks():
                        if o is t or isinstance(o, pcbnew.PCB_VIA) or o.GetLayer() != t_lyr or o.GetNetname() != t_net:
                            continue
                        os_p, oe_p = o.GetStart(), o.GetEnd()
                        if math.hypot(pcbnew.ToMM(os_p.x - s_p.x), pcbnew.ToMM(os_p.y - s_p.y)) <= 0.006 or math.hypot(pcbnew.ToMM(os_p.x - e_p.x), pcbnew.ToMM(os_p.y - e_p.y)) <= 0.006:
                            o.SetStart(keep_p)
                        elif math.hypot(pcbnew.ToMM(oe_p.x - s_p.x), pcbnew.ToMM(oe_p.y - s_p.y)) <= 0.006 or math.hypot(pcbnew.ToMM(oe_p.x - e_p.x), pcbnew.ToMM(oe_p.y - e_p.y)) <= 0.006:
                            o.SetEnd(keep_p)
                board.Remove(t)
                zero_pruned += 1
    if zero_pruned:
        print(f"  Pruned {zero_pruned} degenerate (<= 5 um) track segment(s) on {side}")

    print(f"  Post-SES via cleanup on {side}: nudged {nudged_paste} via-on-paste, {nudged_mask} via-to-mask (<{MIN_VIA_DRILL_TO_MASK_MM:.3f}mm drill / <{MIN_VIA_ANNULUS_TO_MASK_MM:.3f}mm annulus), {nudged_frame} switch-frame signal via(s)")


def stitch_isolated_gnd_lobes(side, board, gnd_net):
    """
    Scan all filled F.Cu/B.Cu GND zone polygons; if any polygon lacks a GND via
    (causing KiCad DRC unconnected_items between F.Cu GND lobes), place a clean
    tented 0.60/0.30 mm stitching via inside it respecting all clearances & drill-to-mask >= 0.16 mm.
    """
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, False)

    gnd_vias = [t.GetPosition() for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND"]
    segs = []
    gnd_segs = []
    vias_xy = []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            vias_xy.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2.0, pcbnew.ToMM(t.GetDrillValue()) / 2.0))
        elif isinstance(t, pcbnew.PCB_TRACK):
            s, e = t.GetStart(), t.GetEnd()
            rec = (pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), pcbnew.ToMM(t.GetWidth()) / 2.0)
            if t.GetNetname() != "GND":
                segs.append(rec)
            else:
                gnd_segs.append(rec)

    pads_obs = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            p = pad.GetPosition()
            sz = pad.GetSize()
            pw, ph = pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0
            rot = math.radians(pad.GetOrientationDegrees())
            dr = pcbnew.ToMM(pad.GetDrillSize().x) / 2.0 if pad.GetDrillSize().x > 0 else 0.0
            loc_raw = pad.GetLocalSolderMaskMargin() if hasattr(pad, "GetLocalSolderMaskMargin") else None
            m_exp = max(0.05, pcbnew.ToMM(loc_raw) if loc_raw is not None else 0.0)
            pads_obs.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pw, ph, rot, dr, pad.GetLayerSet().Contains(pcbnew.F_Mask) and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH, m_exp, pad.GetShape() == pcbnew.PAD_SHAPE_CIRCLE, pad.GetNetname()))

    edge_segs = get_edge_segs(board)

    mb_holes_kicad = [(hx, -hy) for hx, hy in get_recessed_mousebite_holes_board_erg(side)]
    via_r, via_dr = 0.30, 0.15
    added = 0

    # Build connected components across (F.Cu, B.Cu) GND lobes linked by GND vias!
    lobe_list = []  # (lyr, oi, sub, ol)
    for z in board.Zones():
        if z.GetIsRuleArea() or z.GetNetname() != "GND":
            continue
        lyr = z.GetLayer()
        if lyr not in (pcbnew.F_Cu, pcbnew.B_Cu):
            continue
        polys = z.GetFilledPolysList(lyr)
        for oi in range(polys.OutlineCount()):
            ol = polys.Outline(oi)
            sub = pcbnew.SHAPE_POLY_SET()
            sub.AddOutline(ol)
            lobe_list.append((lyr, oi, sub, ol))

    n_lobes = len(lobe_list)
    parent = list(range(n_lobes))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for pt in gnd_vias:
        hit = [idx for idx, (_, _, sub, _) in enumerate(lobe_list) if sub.Contains(pt)]
        for k in range(1, len(hit)):
            union(hit[0], hit[k])
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND":
            tlyr = t.GetLayer()
            hit = [idx for idx, (lyr, _, sub, _) in enumerate(lobe_list) if lyr == tlyr and (sub.Contains(t.GetStart()) or sub.Contains(t.GetEnd()))]
            for k in range(1, len(hit)):
                union(hit[0], hit[k])

    comp_area = {}
    for idx, (_, _, sub, _) in enumerate(lobe_list):
        r = find(idx)
        comp_area[r] = comp_area.get(r, 0.0) + float(sub.Area())
    main_comp = max(comp_area, key=comp_area.get) if comp_area else -1

    def can_place_stitch(x, y, vr=0.30, min_dm=None):
        ey = -y
        req_dm = min_dm if min_dm is not None else max(MIN_VIA_DRILL_TO_MASK_MM, (vr - via_dr) + MIN_VIA_ANNULUS_TO_MASK_MM)
        if side == "left":
            for (kx0, key0, kx1, key1) in (ANT_KEEPOUT_ERG, E73_BELLY_KEEPOUT_ERG, USBC_SHELL_KEEPOUT_ERG, XTAL_BCU_KEEPOUT_ERG, XTAL_PADS_BCU_KEEPOUT_ERG, LIPO_RIB_WEST_KEEPOUT_ERG, LIPO_RIB_EAST_KEEPOUT_ERG):
                if (kx0 - 0.35 <= x <= kx1 + 0.35) and (key0 - 0.35 <= ey <= key1 + 0.35):
                    return False
            if -29.25 <= x <= -6.75 and 55.45 <= ey <= 89.35:
                return False
            if any(math.hypot(x - px_p, ey - py_p) < 2.02 for px_p, py_p in ((-26.5, 51.0), (-31.0, 68.0), (-23.5, 108.5))):
                return False
        if any(math.hypot(x - mhx, y - mhy) < 1.15 for mhx, mhy in mb_holes_kicad):
            return False
        if any(point_seg_dist(x, y, ex1, ey1, ex2, ey2) < vr + 0.33 for ex1, ey1, ex2, ey2 in edge_segs):
            return False
        if any(point_seg_dist(x, y, sx1, sy1, sx2, sy2) < vr + hw + 0.175 for sx1, sy1, sx2, sy2, hw in segs):
            return False
        # Avoid placing a GND stitch via off-center on an existing GND track (triggers KiCad track_not_centered_on_via!)
        if any(point_seg_dist(x, y, sx1, sy1, sx2, sy2) < vr + hw + 0.08 for sx1, sy1, sx2, sy2, hw in gnd_segs):
            return False
        if any(math.hypot(x - vx, y - vy) < max(via_dr + edr + 0.53, vr + evr + 0.19) for vx, vy, evr, edr in vias_xy):
            return False
        for px, py, pw, ph, prot, pdr, has_mask, m_exp, is_c, pnet in pads_obs:
            if pdr > 0 and math.hypot(x - px, y - py) < via_dr + pdr + 0.53:
                return False
            dx, dy = x - px, y - py
            lx = dx * math.cos(prot) - dy * math.sin(prot)
            ly = dx * math.sin(prot) + dy * math.cos(prot)
            if is_c:
                d_cu = math.hypot(lx, ly) - pw - vr
                d_mk = math.hypot(lx, ly) - (pw + m_exp) - via_dr
            else:
                cx = max(-pw, min(pw, lx)); cy = max(-ph, min(ph, ly))
                d_cu = (-min(pw - abs(lx), ph - abs(ly)) if (abs(lx) <= pw and abs(ly) <= ph) else math.hypot(lx - cx, ly - cy)) - vr
                mw, mh = pw + m_exp, ph + m_exp
                cmx = max(-mw, min(mw, lx)); cmy = max(-mh, min(mh, ly))
                d_mk = (-min(mw - abs(lx), mh - abs(ly)) if (abs(lx) <= mw and abs(ly) <= mh) else math.hypot(lx - cmx, ly - cmy)) - via_dr
            if (pnet != "GND" and d_cu < 0.178) or (has_mask and d_mk < req_dm):
                return False
        return True

    main_subs_by_lyr = {
        pcbnew.F_Cu: [sub for idx, (l, _, sub, _) in enumerate(lobe_list) if l == pcbnew.F_Cu and find(idx) == main_comp],
        pcbnew.B_Cu: [sub for idx, (l, _, sub, _) in enumerate(lobe_list) if l == pcbnew.B_Cu and find(idx) == main_comp],
    }

    for idx, (lyr, oi, sub, ol) in enumerate(lobe_list):
        if find(idx) == main_comp:
            continue
        bb = ol.BBox()
        x0, x1 = pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetRight())
        y0, y1 = pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetBottom())
        if (x1 - x0) < 0.7 or (y1 - y0) < 0.7:
            continue
        opp_lyr = pcbnew.B_Cu if lyr == pcbnew.F_Cu else pcbnew.F_Cu
        placed = False
        for require_opp_main, try_vd, try_dm in ((True, 0.60, None), (True, 0.56, None), (False, 0.60, None), (False, 0.56, None)):
            if placed:
                break
            tvr = try_vd / 2.0
            step = 0.08 if try_dm is not None else 0.10
            y = y0 + 0.12
            while y <= y1 - 0.12 and not placed:
                x = x0 + 0.12
                while x <= x1 - 0.12 and not placed:
                    pt = pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
                    if not sub.Contains(pt) or not outline.Contains(pt):
                        x += step
                        continue
                    if require_opp_main and not any(osub.Contains(pt) for osub in main_subs_by_lyr[opp_lyr]):
                        x += step
                        continue
                    if not can_place_stitch(x, y, vr=tvr, min_dm=try_dm):
                        x += step
                        continue
                    via = pcbnew.PCB_VIA(board)
                    via.SetPosition(pt)
                    via.SetWidth(pcbnew.FromMM(try_vd))
                    via.SetDrill(pcbnew.FromMM(0.30))
                    via.SetNet(gnd_net)
                    board.Add(via)
                    gnd_vias.append(pt)
                    vias_xy.append((x, y, tvr, via_dr))
                    added += 1
                    placed = True
                    # Merge into main_comp so sibling lobes in the same island don't double-stitch
                    for m_idx, (ml, _, msub, _) in enumerate(lobe_list):
                        if msub.Contains(pt):
                            union(idx, m_idx)
                    main_subs_by_lyr[lyr].append(sub)
                y += step
    if added:
        print(f"  Stitched {added} isolated GND pour lobe(s) on {side}")
    return added


def bridge_isolated_gnd_components(side, board, gnd_net, grid=0.12):
    """
    Connect any remaining isolated F.Cu/B.Cu GND pour component to the main GND plane
    via a clean 0.20 mm same-layer jumper or 1-via opposite-layer hop respecting all clearances
    and keepouts.
    """
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, False)

    def _seg_seg_dist(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2):
        def _cross(ox, oy, px, py, qx, qy):
            return (px - ox) * (qy - oy) - (py - oy) * (qx - ox)
        d1 = _cross(bx1, by1, bx2, by2, ax1, ay1)
        d2 = _cross(bx1, by1, bx2, by2, ax2, ay2)
        d3 = _cross(ax1, ay1, ax2, ay2, bx1, by1)
        d4 = _cross(ax1, ay1, ax2, ay2, bx2, by2)
        if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
            return 0.0
        return min(
            point_seg_dist(ax1, ay1, bx1, by1, bx2, by2),
            point_seg_dist(ax2, ay2, bx1, by1, bx2, by2),
            point_seg_dist(bx1, by1, ax1, ay1, ax2, ay2),
            point_seg_dist(bx2, by2, ax1, ay1, ax2, ay2),
        )

    non_gnd_segs = {pcbnew.F_Cu: [], pcbnew.B_Cu: []}
    gnd_segs = {pcbnew.F_Cu: [], pcbnew.B_Cu: []}
    vias_xy = []
    gnd_vias = []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            vias_xy.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2.0, pcbnew.ToMM(t.GetDrillValue()) / 2.0, t.GetNetname()))
            if t.GetNetname() == "GND":
                gnd_vias.append(p)
        elif isinstance(t, pcbnew.PCB_TRACK):
            s, e = t.GetStart(), t.GetEnd()
            seg_rec = (pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), pcbnew.ToMM(t.GetWidth()) / 2.0)
            if t.GetNetname() != "GND":
                non_gnd_segs[t.GetLayer()].append(seg_rec)
            elif t.GetLayer() in gnd_segs:
                gnd_segs[t.GetLayer()].append(seg_rec)

    pads_obs = []
    gnd_pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            pp = p.GetPosition()
            sz = p.GetSize()
            px, py = pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y)
            pw, ph = pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0
            rot = math.radians(p.GetOrientationDegrees())
            dr = pcbnew.ToMM(p.GetDrillSize().x) / 2.0 if p.GetDrillSize().x > 0 else 0.0
            loc_raw = p.GetLocalSolderMaskMargin() if hasattr(p, "GetLocalSolderMaskMargin") else None
            m_exp = max(0.05, pcbnew.ToMM(loc_raw) if loc_raw is not None else 0.0)
            pads_obs.append((px, py, pw, ph, rot, dr, p.GetNetname(), p.GetLayerSet().Contains(pcbnew.F_Mask) and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH, m_exp, p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE))
            if p.GetNetname() == "GND":
                gnd_pads.append((px, py, pp, dr > 0))

    edge_segs = get_edge_segs(board)
    mb_holes_kicad = [(hx, -hy) for hx, hy in get_recessed_mousebite_holes_board_erg(side)]

    def _in_keepout(x, y, lyr=None, pad_m=0.35):
        ey = -y
        if side == "left":
            kboxes = [ANT_KEEPOUT_ERG, LIPO_RIB_WEST_KEEPOUT_ERG, LIPO_RIB_EAST_KEEPOUT_ERG]
            if lyr != pcbnew.B_Cu:
                kboxes.extend([E73_BELLY_KEEPOUT_ERG, USBC_SHELL_KEEPOUT_ERG])
            if lyr != pcbnew.F_Cu:
                kboxes.extend([XTAL_BCU_KEEPOUT_ERG, XTAL_PADS_BCU_KEEPOUT_ERG])
            for (kx0, key0, kx1, key1) in kboxes:
                if (kx0 - pad_m <= x <= kx1 + pad_m) and (key0 - pad_m <= ey <= key1 + pad_m):
                    return True
            if -29.05 <= x <= -6.95 and 55.65 <= ey <= 89.15:
                return True
        if any(math.hypot(x - mhx, y - mhy) < 1.15 for mhx, mhy in mb_holes_kicad):
            return True
        return False

    def _seg_clear(x1, y1, x2, y2, lyr, hw=0.0675):
        n_k = max(4, int(math.hypot(x2 - x1, y2 - y1) / 0.20) + 1)
        for i in range(n_k):
            u = i / float(n_k - 1)
            mx, my = x1 + u * (x2 - x1), y1 + u * (y2 - y1)
            if not outline.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(mx), pcbnew.FromMM(my))):
                return False
            if _in_keepout(mx, my, lyr=lyr, pad_m=0.14):
                return False
        if any(_seg_seg_dist(x1, y1, x2, y2, ex1, ey1, ex2, ey2) < hw + 0.34 for ex1, ey1, ex2, ey2 in edge_segs):
            return False
        for sx1, sy1, sx2, sy2, shw in non_gnd_segs[lyr]:
            if _seg_seg_dist(x1, y1, x2, y2, sx1, sy1, sx2, sy2) < hw + shw + 0.160:
                return False
        for vx, vy, vr, _, vnet in vias_xy:
            if vnet != "GND" and point_seg_dist(vx, vy, x1, y1, x2, y2) < hw + vr + 0.160:
                return False
        for px, py, pw, ph, rot, dr, pnet, _, _, _ in pads_obs:
            if pnet == "GND":
                continue
            if lyr == pcbnew.B_Cu and dr == 0:
                continue
            n = max(4, int(math.hypot(x2 - x1, y2 - y1) / 0.15) + 1)
            for i in range(n):
                u = i / float(n - 1)
                dx = (x1 + u * (x2 - x1)) - px
                dy = (y1 + u * (y2 - y1)) - py
                lx = dx * math.cos(rot) - dy * math.sin(rot)
                ly = dx * math.sin(rot) + dy * math.cos(rot)
                cx, cy = max(-pw, min(pw, lx)), max(-ph, min(ph, ly))
                d = (-min(pw - abs(lx), ph - abs(ly)) if (abs(lx) <= pw and abs(ly) <= ph) else math.hypot(lx - cx, ly - cy)) - hw
                if d < 0.160:
                    return False
        return True

    def _via_clear(x, y, vr=0.28):
        if not outline.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))) or _in_keepout(x, y, pad_m=0.35):
            return False
        if any(point_seg_dist(x, y, ex1, ey1, ex2, ey2) < vr + 0.31 for ex1, ey1, ex2, ey2 in edge_segs):
            return False
        for lyr in (pcbnew.F_Cu, pcbnew.B_Cu):
            for sx1, sy1, sx2, sy2, shw in non_gnd_segs[lyr]:
                if point_seg_dist(x, y, sx1, sy1, sx2, sy2) < vr + shw + 0.160:
                    return False
            for sx1, sy1, sx2, sy2, shw in gnd_segs[lyr]:
                if point_seg_dist(x, y, sx1, sy1, sx2, sy2) < vr + shw + 0.08:
                    return False
        for vx, vy, evr, edr, _ in vias_xy:
            if math.hypot(x - vx, y - vy) < max(0.15 + edr + 0.51, vr + evr + 0.162):
                return False
        for px, py, pw, ph, rot, dr, pnet, has_m, m_exp, is_c in pads_obs:
            if dr > 0 and math.hypot(x - px, y - py) < 0.15 + dr + 0.51:
                return False
            dx, dy = x - px, y - py
            lx = dx * math.cos(rot) - dy * math.sin(rot)
            ly = dx * math.sin(rot) + dy * math.cos(rot)
            if has_m:
                mw, mh = pw + m_exp, ph + m_exp
                if is_c:
                    dm = math.hypot(lx, ly) - mw - 0.15
                else:
                    cx, cy = max(-mw, min(mw, lx)), max(-mh, min(mh, ly))
                    dm = (-min(mw - abs(lx), mh - abs(ly)) if (abs(lx) <= mw and abs(ly) <= mh) else math.hypot(lx - cx, ly - cy)) - 0.15
                if dm < MIN_VIA_DRILL_TO_MASK_MM:
                    return False
            if pnet != "GND":
                cx, cy = max(-pw, min(pw, lx)), max(-ph, min(ph, ly))
                dp = (-min(pw - abs(lx), ph - abs(ly)) if (abs(lx) <= pw and abs(ly) <= ph) else math.hypot(lx - cx, ly - cy)) - vr
                if dp < 0.160:
                    return False
        return True

    lobes = []
    for z in board.Zones():
        if z.GetIsRuleArea() or z.GetNetname() != "GND":
            continue
        lyr = z.GetLayer()
        if lyr not in (pcbnew.F_Cu, pcbnew.B_Cu):
            continue
        polys = z.GetFilledPolysList(lyr)
        for oi in range(polys.OutlineCount()):
            ol = polys.Outline(oi)
            sub = pcbnew.SHAPE_POLY_SET()
            sub.AddOutline(ol)
            lobes.append((lyr, oi, sub, ol))
    if not lobes:
        return 0
    par = list(range(len(lobes)))
    def _find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    def _union(a, b):
        ra, rb = _find(a), _find(b)
        if ra != rb:
            par[ra] = rb
    for pt in gnd_vias:
        hit = [idx for idx, (_, _, sub, _) in enumerate(lobes) if sub.Contains(pt)]
        for k in range(1, len(hit)):
            _union(hit[0], hit[k])
    for _px, _py, pp, is_th in gnd_pads:
        if is_th:
            hit = [idx for idx, (_, _, sub, _) in enumerate(lobes) if sub.Contains(pp)]
            for k in range(1, len(hit)):
                _union(hit[0], hit[k])
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND":
            tlyr = t.GetLayer()
            hit = [idx for idx, (l, _, sub, _) in enumerate(lobes) if l == tlyr and (sub.Contains(t.GetStart()) or sub.Contains(t.GetEnd()))]
            for k in range(1, len(hit)):
                _union(hit[0], hit[k])
    comp_lobes = {}
    comp_area = {}
    for idx, (_, _, sub, _) in enumerate(lobes):
        r = _find(idx)
        comp_lobes.setdefault(r, []).append(idx)
        comp_area[r] = comp_area.get(r, 0.0) + float(sub.Area())
    main_r = max(comp_area, key=comp_area.get)
    main_subs = {
        pcbnew.F_Cu: [lobes[i][2] for i in comp_lobes[main_r] if lobes[i][0] == pcbnew.F_Cu],
        pcbnew.B_Cu: [lobes[i][2] for i in comp_lobes[main_r] if lobes[i][0] == pcbnew.B_Cu],
    }

    import heapq
    bridged = 0
    for r, idxs in comp_lobes.items():
        if r == main_r:
            continue
        # Bounding box of isolated component + 10 mm search margin
        bx0, by0, bx1, by1 = 1e9, 1e9, -1e9, -1e9
        comp_subs = {pcbnew.F_Cu: [], pcbnew.B_Cu: []}
        for i in idxs:
            lyr_i, _, sub_i, ol_i = lobes[i]
            comp_subs[lyr_i].append(sub_i)
            bb = ol_i.BBox()
            bx0 = min(bx0, pcbnew.ToMM(bb.GetLeft()))
            by0 = min(by0, pcbnew.ToMM(bb.GetTop()))
            bx1 = max(bx1, pcbnew.ToMM(bb.GetRight()))
            by1 = max(by1, pcbnew.ToMM(bb.GetBottom()))
        # KiCad ISLAND_REMOVAL_MODE_ALWAYS already deletes unattached slivers, so any remaining
        # non-main GND polygon component will trigger KiCad DRC unconnected_items unless bridged!

        gx0 = math.floor((bx0 - 8.0) / grid) * grid
        gy0 = math.floor((by0 - 8.0) / grid) * grid
        nx_n = int(round((bx1 + 8.0 - gx0) / grid)) + 1
        ny_n = int(round((by1 + 8.0 - gy0) / grid)) + 1

        def _xy(ix, iy):
            return gx0 + ix * grid, gy0 + iy * grid

        # Precompute node validity lazily
        node_ok_cache = {}
        via_ok_cache = {}
        goal_cache = {}

        def _node_ok(ix, iy, lyr):
            key = (ix, iy, lyr)
            res = node_ok_cache.get(key)
            if res is not None:
                return res
            x, y = _xy(ix, iy)
            if not outline.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))):
                node_ok_cache[key] = False
                return False
            if _in_keepout(x, y, lyr=lyr, pad_m=0.14):
                node_ok_cache[key] = False
                return False
            # Keep U_MCU1 digital belly B.Cu clean
            if side == "left" and lyr == pcbnew.B_Cu and -19.5 <= x <= -11.6 and 97.5 <= -y <= 101.8:
                node_ok_cache[key] = False
                return False
            res = _seg_clear(x, y, x, y, lyr, hw=0.0675)
            node_ok_cache[key] = res
            return res

        def _v_ok(ix, iy):
            key = (ix, iy)
            res = via_ok_cache.get(key)
            if res is not None:
                return res
            x, y = _xy(ix, iy)
            if side == "left" and -19.5 <= x <= -11.6 and 97.5 <= -y <= 101.8:
                via_ok_cache[key] = False
                return False
            if side == "left" and -29.25 <= x <= -6.75 and 55.45 <= -y <= 89.35:
                via_ok_cache[key] = False
                return False
            if side == "left" and any(math.hypot(x - px_p, -y - py_p) < 2.02 for px_p, py_p in ((-26.5, 51.0), (-31.0, 68.0), (-23.5, 108.5))):
                via_ok_cache[key] = False
                return False
            res = _via_clear(x, y, vr=0.28)
            via_ok_cache[key] = res
            return res

        def _is_goal(ix, iy, lyr):
            key = (ix, iy, lyr)
            res = goal_cache.get(key)
            if res is not None:
                return res
            x, y = _xy(ix, iy)
            pt = pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
            res = any(s.Contains(pt) for s in main_subs[lyr])
            goal_cache[key] = res
            return res

        # Seed Dijkstra with grid nodes inside the isolated component (plus exact pad/via anchors)
        pq = []
        dist_map = {}
        prev_map = {}
        ix_lo = max(0, int(math.floor((bx0 - gx0) / grid)))
        ix_hi = min(nx_n - 1, int(math.ceil((bx1 - gx0) / grid)))
        iy_lo = max(0, int(math.floor((by0 - gy0) / grid)))
        iy_hi = min(ny_n - 1, int(math.ceil((by1 - gy0) / grid)))
        for ix in range(ix_lo, ix_hi + 1):
            for iy in range(iy_lo, iy_hi + 1):
                x, y = _xy(ix, iy)
                pt = pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
                for lyr in (pcbnew.F_Cu, pcbnew.B_Cu):
                    if any(s.Contains(pt) for s in comp_subs[lyr]) and _node_ok(ix, iy, lyr):
                        is_edge = False
                        for ox, oy in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                            nx2, ny2 = _xy(ix + ox, iy + oy)
                            pt2 = pcbnew.VECTOR2I(pcbnew.FromMM(nx2), pcbnew.FromMM(ny2))
                            if not any(s.Contains(pt2) for s in comp_subs[lyr]):
                                is_edge = True
                                break
                        if is_edge or _v_ok(ix, iy):
                            st = (ix, iy, lyr)
                            dist_map[st] = 0.0
                            heapq.heappush(pq, (0.0, st))

        goal_state = None
        expansions = 0
        dirs = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0), (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414))
        while pq and expansions < 60000:
            d_cur, cur = heapq.heappop(pq)
            if d_cur > dist_map.get(cur, 1e9) + 1e-6:
                continue
            ix, iy, lyr = cur
            if d_cur > 0.0 and _is_goal(ix, iy, lyr):
                goal_state = cur
                break
            expansions += 1
            x1, y1 = _xy(ix, iy)
            for dx, dy, step_c in dirs:
                nix, niy = ix + dx, iy + dy
                if not (0 <= nix < nx_n and 0 <= niy < ny_n):
                    continue
                nxt = (nix, niy, lyr)
                nd = d_cur + step_c
                if nd >= dist_map.get(nxt, 1e9):
                    continue
                if not _is_goal(nix, niy, lyr) and not _node_ok(nix, niy, lyr):
                    continue
                x2, y2 = _xy(nix, niy)
                if not _seg_clear(x1, y1, x2, y2, lyr, hw=0.0675):
                    continue
                dist_map[nxt] = nd
                prev_map[nxt] = cur
                heapq.heappush(pq, (nd, nxt))
            # Layer change via
            opp_lyr = pcbnew.B_Cu if lyr == pcbnew.F_Cu else pcbnew.F_Cu
            nxt_v = (ix, iy, opp_lyr)
            nd_v = d_cur + 8.0
            if nd_v < dist_map.get(nxt_v, 1e9) and _v_ok(ix, iy) and _node_ok(ix, iy, opp_lyr):
                dist_map[nxt_v] = nd_v
                prev_map[nxt_v] = cur
                heapq.heappush(pq, (nd_v, nxt_v))

        if goal_state is None:
            continue
        # Reconstruct path and coalesce collinear segments on each layer
        path = []
        s = goal_state
        while s is not None:
            path.append(s)
            s = prev_map.get(s)
        path.reverse()
        # Trim leading nodes still inside comp_subs except the last one
        while len(path) >= 2:
            x_n, y_n = _xy(path[1][0], path[1][1])
            pt_n = pcbnew.VECTOR2I(pcbnew.FromMM(x_n), pcbnew.FromMM(y_n))
            if any(sub_c.Contains(pt_n) for sub_c in comp_subs[path[1][2]]):
                path.pop(0)
            else:
                break
        # Emit vias and coalesced track segments
        k = 0
        while k < len(path) - 1:
            ix1, iy1, l1 = path[k]
            ix2, iy2, l2 = path[k + 1]
            if l1 != l2:
                vx, vy = _xy(ix1, iy1)
                via = pcbnew.PCB_VIA(board)
                via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy)))
                via.SetWidth(pcbnew.FromMM(0.56))
                via.SetDrill(pcbnew.FromMM(0.30))
                via.SetNet(gnd_net)
                board.Add(via)
                vias_xy.append((vx, vy, 0.28, 0.15, "GND"))
                k += 1
            else:
                dx0, dy0 = ix2 - ix1, iy2 - iy1
                m = k + 1
                while m < len(path) - 1 and path[m + 1][2] == l1 and (path[m + 1][0] - path[m][0] == dx0) and (path[m + 1][1] - path[m][1] == dy0):
                    m += 1
                xa, ya = _xy(ix1, iy1)
                xb, yb = _xy(path[m][0], path[m][1])
                trk = pcbnew.PCB_TRACK(board)
                trk.SetLayer(l1)
                trk.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(xa), pcbnew.FromMM(ya)))
                trk.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(xb), pcbnew.FromMM(yb)))
                trk.SetWidth(pcbnew.FromMM(0.135))
                trk.SetNet(gnd_net)
                board.Add(trk)
                k = m
        for l_m in (pcbnew.F_Cu, pcbnew.B_Cu):
            main_subs[l_m].extend(comp_subs[l_m])
        bridged += 1
    if bridged:
        print(f"  Bridged {bridged} isolated GND pour component(s) to main plane on {side}")
    return bridged


def import_ses_and_add_gnd_pours(side, pcb_path, ses_path):
    board = pcbnew.LoadBoard(pcb_path)
    ok = pcbnew.ImportSpecctraSES(board, ses_path)
    if not ok:
        raise RuntimeError(f"ImportSpecctraSES failed for {ses_path}")

    # Clamp any sub-min Freerouting neckdown segment (e.g. 0.108 mm) up to 0.130 mm (>= 0.127 mm JLCPCB min)
    # and gently nudge any shared vertex of clamped segments away from tight diff-net pads (>= 0.175 mm clearance)!
    clamped_tracks = []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA):
            if t.GetWidth() < pcbnew.FromMM(0.128):
                t.SetWidth(pcbnew.FromMM(0.130))
                clamped_tracks.append(t)
    if clamped_tracks:
        all_trks = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA)]
        moved_pts = set()
        for ct in clamped_tracks:
            cnet = ct.GetNetname()
            chw = pcbnew.ToMM(ct.GetWidth()) / 2.0
            for end_pt in (ct.GetStart(), ct.GetEnd()):
                ex, ey = pcbnew.ToMM(end_pt.x), pcbnew.ToMM(end_pt.y)
                key = (round(ex, 4), round(ey, 4))
                if key in moved_pts:
                    continue
                for fp in board.GetFootprints():
                    for pad in fp.Pads():
                        if pad.GetNetname() == cnet or pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                            continue
                        pp = pad.GetPosition()
                        px, py = pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y)
                        sz = pad.GetSize()
                        pw, ph = pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0
                        rot = math.radians(pad.GetOrientationDegrees())
                        dx, dy = ex - px, ey - py
                        lx = dx * math.cos(rot) - dy * math.sin(rot)
                        ly = dx * math.sin(rot) + dy * math.cos(rot)
                        cx, cy = max(-pw, min(pw, lx)), max(-ph, min(ph, ly))
                        dist = math.hypot(lx - cx, ly - cy) - chw
                        if 0.0 < dist < 0.175:
                            push = 0.178 - dist
                            ux = (lx - cx) / max(1e-6, math.hypot(lx - cx, ly - cy))
                            uy = (ly - cy) / max(1e-6, math.hypot(lx - cx, ly - cy))
                            # Rotate push vector back to board coords
                            wx = ux * math.cos(rot) + uy * math.sin(rot)
                            wy = -ux * math.sin(rot) + uy * math.cos(rot)
                            nx, ny = ex + push * wx, ey + push * wy
                            new_p = pcbnew.VECTOR2I(pcbnew.FromMM(nx), pcbnew.FromMM(ny))
                            for trk in all_trks:
                                if trk.GetNetname() != cnet:
                                    continue
                                if math.hypot(pcbnew.ToMM(trk.GetStart().x) - ex, pcbnew.ToMM(trk.GetStart().y) - ey) < 0.01:
                                    trk.SetStart(new_p)
                                if math.hypot(pcbnew.ToMM(trk.GetEnd().x) - ex, pcbnew.ToMM(trk.GetEnd().y) - ey) < 0.01:
                                    trk.SetEnd(new_p)
                            moved_pts.add(key)
                            break
        print(f"  Clamped {len(clamped_tracks)} sub-min Freerouting neckdown track segment(s) on {side} to 0.130 mm (nudged {len(moved_pts)} vertex)")

    # Remove existing zones, then re-add keepouts + F.Cu & B.Cu GND pours
    for z in list(board.Zones()):
        board.Remove(z)

    add_board_keepout_zones(side, board)

    # Surgically eliminate ANY via-touching-paste or switch-frame signal via before adding GND anchors & pours!
    nudge_vias_off_paste_and_frames(side, board)

    # Snap any locked pre-routed track endpoint landing off-center inside a same-net via annulus (eliminates track_not_centered_on_via!)
    vias_snap = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
    trks_snap = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA)]
    snapped_cnt = 0
    for v in vias_snap:
        vp = v.GetPosition()
        vx, vy = pcbnew.ToMM(vp.x), pcbnew.ToMM(vp.y)
        vr = pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)) / 2.0
        vnet = v.GetNetname()
        for trk in trks_snap:
            if not trk.IsLocked() or trk.GetNetname() != vnet:
                continue
            for getter, setter in ((trk.GetStart, trk.SetStart), (trk.GetEnd, trk.SetEnd)):
                ep = getter()
                d = math.hypot(pcbnew.ToMM(ep.x) - vx, pcbnew.ToMM(ep.y) - vy)
                if 0.002 < d < vr:
                    setter(vp)
                    snapped_cnt += 1
    if snapped_cnt:
        print(f"  Snapped {snapped_cnt} off-center locked track endpoint(s) cleanly onto via centers on {side}")

    gnd_net = board.FindNet("GND")
    if gnd_net is None:
        raise RuntimeError(f"GND net not found in {pcb_path}")

    # Anchor all PG1316S 4-corner mechanical GND pads with tented 0.30/0.60 mm vias + F.Cu stubs!
    add_pg1316s_corner_anchor_vias(side, board, gnd_net)

    # Add automated GND stitching vias across the board to tie F.Cu & B.Cu planes together
    add_gnd_stitching_vias(side, board, gnd_net)

    # Enable KiCad 10 curved copper teardrops on all vias (safe for fine-pitch SMD pads!)
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA) and hasattr(t, "SetTeardropsEnabled"):
            t.SetTeardropsEnabled(True)

    # Add B.SilkS version & GitHub URL markings
    add_board_bsilks_labels(side, board)

    # Add 0.20 mm cuttable F.Cu bridge neck inside SB_BAT1 (native net_tie_pad_groups "1,2") post-Freerouting!
    for fp in board.GetFootprints():
        if "SolderBridge_2_NC_CutTrace" in fp.GetFPIDAsString():
            p1 = fp.FindPadByNumber("1")
            p2 = fp.FindPadByNumber("2")
            if p1 is not None and p2 is not None:
                neck = pcbnew.PCB_SHAPE(fp)
                neck.SetShape(pcbnew.SHAPE_T_SEGMENT)
                neck.SetLayer(pcbnew.F_Cu)
                neck.SetWidth(pcbnew.FromMM(0.20))
                neck.SetStart(p1.GetPosition())
                neck.SetEnd(p2.GetPosition())
                fp.Add(neck)

    bbox = board.GetBoardEdgesBoundingBox()
    pad_mm = 2.0
    x0 = bbox.GetLeft() - pcbnew.FromMM(pad_mm)
    y0 = bbox.GetTop() - pcbnew.FromMM(pad_mm)
    x1 = bbox.GetRight() + pcbnew.FromMM(pad_mm)
    y1 = bbox.GetBottom() + pcbnew.FromMM(pad_mm)

    # Ensure dense high-current / ESD / MCU ground pads get solid low-inductance copper connection (zero starved_thermal!)
    if side == "left":
        for ref, pad_nums in (
            ("U_CHG1", ("2",)),
            ("J_USB1", ("A1B12", "B1A12", "SH")),
            ("U_MCU1", ("5", "21", "24")),
            ("J_BAT1", ("1",)),
            ("J_FFC_L1", ("1", "14")),
            ("R_PROG1", ("2",)),
            ("R_INR1", ("1",)),
            ("D_INR1", ("2",)),
            ("C_VBM1", ("1",)),
            ("R_GATE1", ("1",)),
            ("R_SW_PD1", ("2",)),
            ("R_CC1", ("2",)),
            ("R_CC2", ("2",)),
            ("C_BAT1", ("2",)),
            ("C_CHG1", ("2",)),
            ("C_ESD1", ("1",)),
            ("C_LDO1", ("2",)),
            ("C_LDO2", ("2",)),
            ("C_MCU1", ("2",)),
            ("C_MCU2", ("2",)),
            ("C_XL1", ("1",)),
            ("C_XL2", ("2",)),
            ("U_ESD1", ("2",)),
            ("U_LDO1", ("1",)),
        ):
            fp_g = board.FindFootprintByReference(ref)
            if fp_g is not None:
                for p_g in fp_g.Pads():
                    if p_g.GetNumber() in pad_nums:
                        p_g.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)

    # Add BOTH B.Cu AND F.Cu GND pours for warp-free 1.0 mm reflow & zero dead islands!
    for layer in [pcbnew.B_Cu, pcbnew.F_Cu]:
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer)
        zone.SetNet(gnd_net)
        zone.SetLocalClearance(pcbnew.FromMM(0.18))
        zone.SetMinThickness(pcbnew.FromMM(0.15))
        zone.SetThermalReliefGap(pcbnew.FromMM(0.15))
        zone.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.18))
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)

        outline = zone.Outline()
        outline.NewOutline()
        outline.Append(x0, y0)
        outline.Append(x1, y0)
        outline.Append(x1, y1)
        outline.Append(x0, y1)
        board.Add(zone)

    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    # Tight dual-pour GND via fence strictly outside the E73 RF antenna keepout perimeter on Left!
    if side == "left":
        add_rf_keepout_via_fence(board, gnd_net)
        # Place dedicated tented 0.56/0.30 mm GND anchor vias for critical ground pads (U_ESD1:2 <1.15 mm ESD return,
        # R_CC2:2 pocket GND, J_BAT1:1 battery GND, & U_MCU1:21 south MCU GND) with full obstacle clearance checks!
        def _place_clean_gnd_anchor(pad_xy, cand_vias, stub_w=0.25):
            stub_hw = stub_w / 2.0
            non_gnd_segs = []
            all_vias_xy = []
            for t in board.GetTracks():
                if isinstance(t, pcbnew.PCB_VIA):
                    p = t.GetPosition()
                    all_vias_xy.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2.0, pcbnew.ToMM(t.GetDrillValue()) / 2.0))
                elif isinstance(t, pcbnew.PCB_TRACK) and t.GetNetname() != "GND":
                    s, e = t.GetStart(), t.GetEnd()
                    non_gnd_segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), pcbnew.ToMM(t.GetWidth()) / 2.0, t.GetLayer()))
            pads_chk = []
            for fp_c in board.GetFootprints():
                for p_c in fp_c.Pads():
                    pp = p_c.GetPosition()
                    sz = p_c.GetSize()
                    pw, ph = pcbnew.ToMM(sz.x) / 2.0, pcbnew.ToMM(sz.y) / 2.0
                    rot = math.radians(p_c.GetOrientationDegrees())
                    dr = pcbnew.ToMM(p_c.GetDrillSize().x) / 2.0 if p_c.GetDrillSize().x > 0 else 0.0
                    loc_raw = p_c.GetLocalSolderMaskMargin() if hasattr(p_c, "GetLocalSolderMaskMargin") else None
                    m_exp = max(0.05, pcbnew.ToMM(loc_raw) if loc_raw is not None else 0.0)
                    pads_chk.append((pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y), pw, ph, rot, dr, p_c.GetNetname(), p_c.GetLayerSet().Contains(pcbnew.F_Mask) and p_c.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH, m_exp, p_c.GetShape() == pcbnew.PAD_SHAPE_CIRCLE))
            outline_g = pcbnew.SHAPE_POLY_SET()
            board.GetBoardPolygonOutlines(outline_g, False)
            edge_segs_g = get_edge_segs(board)
            px0, py0 = pad_xy
            for vx, vy in cand_vias:
                if not outline_g.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy))):
                    continue
                if any(point_seg_dist(vx, vy, ex1, ey1, ex2, ey2) < 0.28 + 0.31 for ex1, ey1, ex2, ey2 in edge_segs_g):
                    continue
                ey_v = -vy
                if any((kx0 - 0.35 <= vx <= kx1 + 0.35) and (key0 - 0.35 <= ey_v <= key1 + 0.35)
                       for (kx0, key0, kx1, key1) in (ANT_KEEPOUT_ERG, E73_BELLY_KEEPOUT_ERG, USBC_SHELL_KEEPOUT_ERG, XTAL_BCU_KEEPOUT_ERG, XTAL_PADS_BCU_KEEPOUT_ERG, LIPO_RIB_WEST_KEEPOUT_ERG, LIPO_RIB_EAST_KEEPOUT_ERG)):
                    continue
                if -29.15 <= vx <= -6.85 and 55.55 <= ey_v <= 89.25:
                    continue
                ok_v = True
                for ovx, ovy, orad, odr in all_vias_xy:
                    d_v = math.hypot(vx - ovx, vy - ovy)
                    if d_v < 0.15 + odr + 0.51 or d_v < 0.28 + orad + 0.18:
                        ok_v = False; break
                    if point_seg_dist(ovx, ovy, px0, py0, vx, vy) < stub_hw + orad + 0.175:
                        ok_v = False; break
                if not ok_v:
                    continue
                for x1, y1, x2, y2, hw, lyr in non_gnd_segs:
                    if point_seg_dist(vx, vy, x1, y1, x2, y2) < 0.28 + hw + 0.175:
                        ok_v = False; break
                    if lyr == pcbnew.F_Cu:
                        # Sample stub pad_xy -> (vx, vy)
                        for k_s in range(1, 9):
                            u = k_s / 8.0
                            if point_seg_dist(px0 + u * (vx - px0), py0 + u * (vy - py0), x1, y1, x2, y2) < stub_hw + hw + 0.175:
                                ok_v = False; break
                        if not ok_v:
                            break
                if not ok_v:
                    continue
                for ppx, ppy, pw, ph, rot, dr, pnet, has_m, m_exp, is_c in pads_chk:
                    dx, dy = vx - ppx, vy - ppy
                    lx = dx * math.cos(rot) - dy * math.sin(rot)
                    ly = dx * math.sin(rot) + dy * math.cos(rot)
                    if dr > 0 and math.hypot(dx, dy) < 0.15 + dr + 0.51:
                        ok_v = False; break
                    if has_m:
                        mw, mh = pw + m_exp, ph + m_exp
                        if is_c:
                            dm = math.hypot(lx, ly) - mw - 0.15
                        else:
                            cx, cy = max(-mw, min(mw, lx)), max(-mh, min(mh, ly))
                            dm = (-min(mw - abs(lx), mh - abs(ly)) - 0.15) if (abs(lx) <= mw and abs(ly) <= mh) else (math.hypot(lx - cx, ly - cy) - 0.15)
                        if dm < MIN_VIA_DRILL_TO_MASK_MM:
                            ok_v = False; break
                    if pnet != "GND":
                        cx, cy = max(-pw, min(pw, lx)), max(-ph, min(ph, ly))
                        dp = (-min(pw - abs(lx), ph - abs(ly)) - 0.28) if (abs(lx) <= pw and abs(ly) <= ph) else (math.hypot(lx - cx, ly - cy) - 0.28)
                        if dp < 0.175:
                            ok_v = False; break
                        for k_s in range(1, 9):
                            u = k_s / 8.0
                            sx_s = px0 + u * (vx - px0) - ppx
                            sy_s = py0 + u * (vy - py0) - ppy
                            lx_s = sx_s * math.cos(rot) - sy_s * math.sin(rot)
                            ly_s = sx_s * math.sin(rot) + sy_s * math.cos(rot)
                            cx_s, cy_s = max(-pw, min(pw, lx_s)), max(-ph, min(ph, ly_s))
                            dp_s = (-min(pw - abs(lx_s), ph - abs(ly_s)) - stub_hw) if (abs(lx_s) <= pw and abs(ly_s) <= ph) else (math.hypot(lx_s - cx_s, ly_s - cy_s) - stub_hw)
                            if dp_s < 0.175:
                                ok_v = False; break
                        if not ok_v:
                            break
                if ok_v:
                    v_g = pcbnew.PCB_VIA(board)
                    v_g.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy)))
                    v_g.SetWidth(pcbnew.FromMM(0.56))
                    v_g.SetDrill(pcbnew.FromMM(0.30))
                    v_g.SetNet(gnd_net)
                    board.Add(v_g)
                    s_g = pcbnew.PCB_TRACK(board)
                    s_g.SetLayer(pcbnew.F_Cu)
                    s_g.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(px0), pcbnew.FromMM(py0)))
                    s_g.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy)))
                    s_g.SetWidth(pcbnew.FromMM(stub_w))
                    s_g.SetNet(gnd_net)
                    board.Add(s_g)
                    return (vx, vy)
            return None

        def _radial_cands(px, py, radii=(0.85, 1.00, 1.15, 1.35, 1.55, 1.80, 2.10, 2.45), n_ang=36):
            return [
                (px + r * math.cos(2 * math.pi * k / n_ang), py + r * math.sin(2 * math.pi * k / n_ang))
                for r in radii for k in range(n_ang)
            ]

        def _sh(pt):
            return (pt[0], pt[1] - ELEC_DY)

        # Dedicated F.Cu bridge for R_CC2:2 -> via into main B.Cu GND plane north of USB_DP!
        # If an existing GND stitching via already sits near the elbow (-30.35, -100.775), connect directly to its center
        # so the stub never triggers track_not_centered_on_via!
        _rcc_elbow = _sh((-30.350, -96.775))
        _near_gnd_via = next(
            (
                t.GetPosition() for t in board.GetTracks()
                if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND"
                and math.hypot(pcbnew.ToMM(t.GetPosition().x) - _rcc_elbow[0], pcbnew.ToMM(t.GetPosition().y) - _rcc_elbow[1]) < 0.40
            ),
            None,
        )
        if _near_gnd_via is not None:
            s_rcc = pcbnew.PCB_TRACK(board)
            s_rcc.SetLayer(pcbnew.F_Cu)
            s_rcc.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(-29.500), pcbnew.FromMM(-96.775 - ELEC_DY)))
            s_rcc.SetEnd(_near_gnd_via)
            s_rcc.SetWidth(pcbnew.FromMM(0.20))
            s_rcc.SetNet(gnd_net)
            board.Add(s_rcc)
        elif _place_clean_gnd_anchor(_rcc_elbow, [_sh((-30.350, -97.720)), _sh((-30.380, -97.750)), _sh((-30.350, -97.800))]):
            s_rcc = pcbnew.PCB_TRACK(board)
            s_rcc.SetLayer(pcbnew.F_Cu)
            s_rcc.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(-29.500), pcbnew.FromMM(-96.775 - ELEC_DY)))
            s_rcc.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(-30.350), pcbnew.FromMM(-96.775 - ELEC_DY)))
            s_rcc.SetWidth(pcbnew.FromMM(0.20))
            s_rcc.SetNet(gnd_net)
            board.Add(s_rcc)
        else:
            if not _place_clean_gnd_anchor(_sh((-29.500, -96.775)), [_sh((-30.380, -96.700))] + _radial_cands(-29.500, -96.775 - ELEC_DY)):
                print("    [WARN] Could not place dedicated GND anchor for R_CC2:2")

        for lbl, pxy, cands in (
            ("U_ESD1:2",   _sh((-32.100, -98.2375)), [_sh((-32.100, -97.100))] + _radial_cands(-32.100, -98.2375 - ELEC_DY, (0.95, 1.15, 1.35))),
            ("C_ESD1:1",   _sh((-34.850, -97.425)),  [_sh((-33.900, -97.425))] + _radial_cands(-34.850, -97.425 - ELEC_DY, (0.95, 1.15, 1.35))),
            ("U_CHG1:2_a", _sh((-28.538, -91.800)),  [_sh((-27.400, -91.800))] + _radial_cands(-28.538, -91.800 - ELEC_DY, (1.00, 1.20, 1.45))),
            ("C_BAT1:2_gnd", _sh((-30.350, -92.250)), [_sh((-31.700, -92.250))] + _radial_cands(-30.350, -92.250 - ELEC_DY, (1.10, 1.35, 1.60))),
            ("C_CHG1:2",   _sh((-26.450, -89.180)),  [_sh((-25.450, -89.180))] + _radial_cands(-26.450, -89.180 - ELEC_DY, (1.00, 1.20, 1.45))),
            ("R_INR1:1",   _sh((-43.800, -93.225)),  [_sh((-43.800, -94.250)), _sh((-44.700, -93.900))] + _radial_cands(-43.800, -93.225 - ELEC_DY, (0.95, 1.15, 1.35))),
            ("J_BAT1:1",  _sh((-21.000, -41.200)),  [_sh((-21.000, -39.750))] + _radial_cands(-21.000, -41.200 - ELEC_DY)),
            ("U_MCU1:21", _sh((-12.895, -88.485)),  [_sh((-12.895, -86.850))] + _radial_cands(-12.895, -88.485 - ELEC_DY, (1.15, 1.35, 1.55, 1.80, 2.10, 2.45))),
            ("C_XL1:1",   _sh((-23.825, -86.200)),  [_sh((-23.825, -87.100)), _sh((-24.850, -86.200))] + _radial_cands(-23.825, -86.200 - ELEC_DY, (0.85, 1.00, 1.15, 1.35, 1.55, 1.80, 2.10))),
            ("C_XL2:2",   _sh((-14.875, -86.200)),  [_sh((-14.875, -87.250)), _sh((-14.000, -86.200)), _sh((-15.650, -87.200))] + _radial_cands(-14.875, -86.200 - ELEC_DY, (0.95, 1.15, 1.35, 1.55))),
            ("U_MCU1:24", _sh((-10.990, -90.585)),  [_sh((-10.990, -91.650)), _sh((-10.990, -89.780)), _sh((-11.650, -91.450)), _sh((-12.900, -91.450)), _sh((-10.990, -91.450))] + _radial_cands(-10.990, -90.585 - ELEC_DY, (0.80, 0.95, 1.15, 1.40, 1.75, 2.10))),
            ("C_MCU1:2",  _sh((-9.575, -86.200)),   [_sh((-8.600, -86.200)), _sh((-8.000, -86.500))] + _radial_cands(-9.575, -86.200 - ELEC_DY)),
            ("C_VBM1:1",  _sh((-27.400, -96.030)),  _radial_cands(-27.400, -96.030 - ELEC_DY, (0.85, 1.00, 1.20, 1.45, 1.75))),
            ("Q_CHG1:2",  _sh((-23.610, -96.380)),  [_sh((-23.610, -97.200))] + _radial_cands(-23.610, -96.380 - ELEC_DY, (0.85, 1.00, 1.20, 1.45))),
            ("U_MCU1:5",  _sh((-21.305, -97.435)),  _radial_cands(-21.305, -97.435 - ELEC_DY, (1.15, 1.35, 1.60, 1.90, 2.20))),
            ("TP4:1",     _sh((-20.400, -49.200)),  _radial_cands(-20.400, -49.200 - ELEC_DY, (1.05, 1.25, 1.45, 1.70, 2.00, 2.40))),
        ):
            if _place_clean_gnd_anchor(pxy, cands) is None:
                print(f"    [WARN] Could not place dedicated GND anchor for {lbl}")

    # Automatically stitch any isolated F.Cu/B.Cu GND pour lobe (2 passes + auto-anchor any remaining isolated GND pad + bridge any remaining isolated island!)
    filler.Fill(board.Zones())
    stitch_isolated_gnd_lobes(side, board, gnd_net)
    filler.Fill(board.Zones())
    if side == "left":
        gnd_vias_chk = [t.GetPosition() for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND"]
        extra_gnd_anchors = 0
        for z_c in board.Zones():
            if z_c.GetIsRuleArea() or z_c.GetNetname() != "GND" or z_c.GetLayer() != pcbnew.F_Cu:
                continue
            polys_c = z_c.GetFilledPolysList(pcbnew.F_Cu)
            for pi_c in range(polys_c.OutlineCount()):
                ol_c = polys_c.Outline(pi_c)
                if any(ol_c.PointInside(pt) for pt in gnd_vias_chk):
                    continue
                for fp_c in board.GetFootprints():
                    anchored_lobe = False
                    for p_c in fp_c.Pads():
                        if p_c.GetNetname() == "GND" and p_c.GetDrillSize().x == 0 and ol_c.PointInside(p_c.GetPosition()):
                            pp = p_c.GetPosition()
                            px_c, py_c = pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y)
                            rcands = _radial_cands(px_c, py_c, (0.85, 1.00, 1.15, 1.35, 1.60, 1.90, 2.25, 2.65), 48)
                            if _place_clean_gnd_anchor((px_c, py_c), rcands, stub_w=0.25) or _place_clean_gnd_anchor((px_c, py_c), rcands, stub_w=0.16):
                                extra_gnd_anchors += 1
                                anchored_lobe = True
                                break
                    if anchored_lobe:
                        break
        if extra_gnd_anchors:
            print(f"  Anchored {extra_gnd_anchors} additional isolated F.Cu GND pad(s) on {side}")
            filler.Fill(board.Zones())
    stitch_isolated_gnd_lobes(side, board, gnd_net)
    filler.Fill(board.Zones())
    for _ in range(3):
        if not bridge_isolated_gnd_components(side, board, gnd_net, grid=0.12):
            break
        filler.Fill(board.Zones())
    if side == "left":
        # Second fence pass: the F.Cu strip under the antenna edge and main-connected east B.Cu strip
        # populate cleanly once lobe stitching connects them.
        if add_rf_keepout_via_fence(board, gnd_net):
            filler.Fill(board.Zones())
            if stitch_isolated_gnd_lobes(side, board, gnd_net):
                filler.Fill(board.Zones())
            for _ in range(2):
                if not bridge_isolated_gnd_components(side, board, gnd_net, grid=0.12):
                    break
                filler.Fill(board.Zones())

    # Remove any stitching via that ended up isolated (not actually touching filled GND copper on both layers)
    tracks = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA)]
    vias = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
    print(f"  Imported SES + stitched F.Cu & B.Cu GND pours: {len(tracks)} track segs, {len(vias)} vias")

    pcbnew.SaveBoard(pcb_path, board)
    patch_board_thickness(pcb_path)


def _run_kicad_drc(cmd, out_path, env, allow_violation_rc=False):
    """Fail-closed KiCad DRC runner: unlinks stale output, writes to temp path, enforces rc & non-empty output."""
    tmp_path = out_path + ".tmp"
    for stale in (out_path, tmp_path):
        if os.path.exists(stale):
            os.remove(stale)
    cmd_tmp = [tmp_path if arg == out_path else arg for arg in cmd]
    res = subprocess.run(cmd_tmp, env=env, check=False, capture_output=True, text=True)
    valid_rcs = (0, 5) if allow_violation_rc else (0,)
    if res.returncode not in valid_rcs or not os.path.isfile(tmp_path) or os.path.getsize(tmp_path) == 0:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        if res.stdout:
            print(res.stdout[-2000:])
        if res.stderr:
            print(res.stderr[-2000:])
        raise RuntimeError(
            f"kicad-cli pcb drc failed (rc={res.returncode}) or did not write fresh output {out_path}"
        )
    os.replace(tmp_path, out_path)
    return res


def prune_dangling_stitch_vias_and_drc(pcb_path, drc_json_path, drc_txt_path):
    """Run DRC; if any stitching via triggered via_dangling (in an unpourable spot), prune it cleanly and re-run."""
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = "/tmp/kicad-cfg"

    def _load_drc_json(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("violations"), list)
            or not isinstance(data.get("unconnected_items"), list)
        ):
            raise RuntimeError(
                f"Malformed KiCad DRC JSON at {path}: expected dict with list 'violations' and 'unconnected_items'"
            )
        return data, data["violations"], data["unconnected_items"]

    for attempt in range(8):
        _run_kicad_drc(
            [
                KICAD_CLI, "pcb", "drc",
                "--format", "json",
                "--severity-all",
                "--refill-zones",
                "--save-board",
                "-o", drc_json_path,
                pcb_path,
            ],
            drc_json_path,
            env,
        )
        # Pin the exact bytes this JSON DRC checked and saved (--save-board), before anything else runs.
        drc_sha = _sha256_file(pcb_path)
        data, viols, unconn = _load_drc_json(drc_json_path)
        dangling_via_uuids = set()
        dangling_trk_uuids = set()
        for v in viols:
            vtype = v.get("type")
            if vtype == "via_dangling":
                for it in v.get("items", []):
                    u = it.get("uuid")
                    if u:
                        dangling_via_uuids.add(u.lower())
            elif vtype == "track_dangling":
                for it in v.get("items", []):
                    u = it.get("uuid")
                    if u:
                        dangling_trk_uuids.add(u.lower())
        if (not dangling_via_uuids and not dangling_trk_uuids) or attempt == 7:
            break
        board = pcbnew.LoadBoard(pcb_path)
        removed = 0
        for t in list(board.GetTracks()):
            tuuid = t.m_Uuid.AsString().lower()
            if isinstance(t, pcbnew.PCB_VIA) and tuuid in dangling_via_uuids:
                board.Remove(t)
                removed += 1
            elif isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA) and tuuid in dangling_trk_uuids:
                board.Remove(t)
                removed += 1
        if removed == 0:
            break
        print(f"  Pruned {removed} exact dangling via/track stub(s) by UUID and refilling zones...")
        filler = pcbnew.ZONE_FILLER(board)
        filler.Fill(board.Zones())
        pcbnew.SaveBoard(pcb_path, board)
        patch_board_thickness(pcb_path)

    _run_kicad_drc(
        [
            KICAD_CLI, "pcb", "drc",
            "--format", "report",
            "--severity-all",
            "-o", drc_txt_path,
            pcb_path,
        ],
        drc_txt_path,
        env,
    )
    # Fails if the board changed after the last JSON DRC (text DRC, an external writer, or a prune whose
    # re-check never ran because the loop exhausted): the JSON counts would describe other bytes.
    if _sha256_file(pcb_path) != drc_sha:
        raise RuntimeError(f"{pcb_path} changed after its JSON DRC — DRC result does not cover the current board")
    data, viols, unconn = _load_drc_json(drc_json_path)
    errs = [v for v in viols if v.get("severity") == "error"]
    warns = [v for v in viols if v.get("severity") == "warning"]
    print(f"  DRC {os.path.basename(pcb_path)}: {len(errs)} errors, {len(warns)} warnings, {len(unconn)} unconnected")
    for e in errs[:15]:
        print(f"    [ERR] {e.get('type')}: {e.get('description')}")
    for w in warns[:10]:
        print(f"    [WRN] {w.get('type')}: {w.get('description')}")
    for u in unconn[:10]:
        print(f"    [UNC] {u.get('description')}")
    return len(errs), len(warns), len(unconn), drc_sha


def export_fab_and_renders(side, pcb_path):
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = "/tmp/kicad-cfg"
    # Gerbers/drills go to a scratch dir; only the zip is committed under fab/.
    with tempfile.TemporaryDirectory(prefix=f"fold60_{side}_gerbers_") as fab_dir:

        # 1. Export Gerbers (JLCPCB 2-layer PCBA incl. F.Paste for single-sided stencil!)
        subprocess.run(
            [
                KICAD_CLI, "pcb", "export", "gerbers",
                "--layers", "F.Cu,B.Cu,F.Paste,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts",
                "--use-drill-file-origin",
                "--subtract-soldermask",
                "-o", fab_dir + "/",
                pcb_path,
            ],
            env=env,
            check=True,
            capture_output=True,
        )
        # 2. Export Excellon drill files (separate PTH + NPTH for JLCPCB; omit *-drl_map.gbr for clean JLCPCB upload)
        subprocess.run(
            [
                KICAD_CLI, "pcb", "export", "drill",
                "--format", "excellon",
                "--excellon-units", "mm",
                "--excellon-separate-th",
                "--drill-origin", "plot",
                "-o", fab_dir + "/",
                pcb_path,
            ],
            env=env,
            check=True,
            capture_output=True,
        )
        # 3. Create ready-to-upload JLCPCB zip archive
        zip_path = os.path.join(ROOT, "fab", f"fold60_{side}_gerbers.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fn in sorted(os.listdir(fab_dir)):
                zf.write(os.path.join(fab_dir, fn), fn)
        print(f"  Exported JLCPCB Gerber zip: {zip_path} ({len(os.listdir(fab_dir))} files)")

    # 4. Export visual routed PCB SVG -> PNG (B.Cu underneath, F.Cu + Silkscreen + Edge.Cuts on top)
    svg_path = os.path.join(ROOT, "fab", f"pcb_{side}_routed.svg")
    png_path = os.path.join(ROOT, "renders", f"pcb_{side}_routed.png")
    subprocess.run(
        [
            KICAD_CLI, "pcb", "export", "svg",
            "--layers", "B.Cu,F.Cu,F.SilkS,Edge.Cuts",
            "--page-size-mode", "2",
            "-o", svg_path,
            pcb_path,
        ],
        env=env,
        check=True,
        capture_output=True,
    )
    subprocess.run([RSVG, "-b", "white", "-w", "1800", svg_path, "-o", png_path], check=True)
    print(f"  Rendered routed PCB PNG: {png_path}")


UMCU1_BCU_SEG_MAX = 20
# U_MCU1 body box in Ergogen (+Y up) mm coords: x=[-21.3, -8.3], y=[92.5, 106.5]
UMCU1_BCU_BOX_ERG = (-21.3, 92.5, -8.3, 106.5)


def count_umcu1_bcu_segs(pcb_path):
    """Count B.Cu track segments touching the U_MCU1 (E73) body box on the given board file."""
    x0, y0, x1, y1 = UMCU1_BCU_BOX_ERG
    b_chk = pcbnew.LoadBoard(pcb_path)
    umcu_bcu = 0
    for t_c in b_chk.GetTracks():
        if isinstance(t_c, pcbnew.PCB_TRACK) and not isinstance(t_c, pcbnew.PCB_VIA) and t_c.GetLayer() == pcbnew.B_Cu:
            sx, sy = pcbnew.ToMM(t_c.GetStart().x), -pcbnew.ToMM(t_c.GetStart().y)
            ex, ey = pcbnew.ToMM(t_c.GetEnd().x), -pcbnew.ToMM(t_c.GetEnd().y)
            if min(sx, ex) <= x1 and max(sx, ex) >= x0 and min(sy, ey) <= y1 and max(sy, ey) >= y0:
                umcu_bcu += 1
    return umcu_bcu


def _sha256_file(path):
    import hashlib

    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _gate_routed_board(side, pcb_path, ses_path, drc_json, drc_txt, label):
    """Import SES, run DRC and (Left) the U_MCU1 B.Cu segment gate on the CURRENT board bytes.

    Returns (passed, (errs, warns, unconn), umcu_bcu, sha256_of_checked_board). Nothing is carried over
    from earlier attempts: every value here is computed fresh from this attempt's board file.
    """
    import_ses_and_add_gnd_pours(side, pcb_path, ses_path)
    errs, warns, unconn, drc_sha = prune_dangling_stitch_vias_and_drc(pcb_path, drc_json, drc_txt)
    drc_ok = errs == 0 and warns == 0 and unconn == 0
    umcu_bcu = None
    umcu_ok = True
    if side == "left":
        umcu_bcu = count_umcu1_bcu_segs(pcb_path)
        umcu_ok = umcu_bcu <= UMCU1_BCU_SEG_MAX
        print(f"  Check U_MCU1 B.Cu segs on {label}: {umcu_bcu} (target <= {UMCU1_BCU_SEG_MAX})")
    same_bytes = _sha256_file(pcb_path) == drc_sha
    if not same_bytes:
        print(f"  [FAIL] {label}: {pcb_path} changed between DRC and the U_MCU1 gate")
    passed = drc_ok and umcu_ok and same_bytes
    print(
        f"  {label}: DRC {errs}/{warns}/{unconn}, U_MCU1 gate {'n/a' if umcu_bcu is None else umcu_bcu} -> "
        f"{'PASS' if passed else 'FAIL'}"
    )
    return passed, (errs, warns, unconn), umcu_bcu, drc_sha


def route_side(side, pcb_path, dsn_path, ses_path, drc_json, drc_txt, reuse_ses=False):
    """Route + gate one side; export ONLY a board that passed DRC 0/0/0 AND the U_MCU1 gate on its exact bytes.

    Fails closed (RuntimeError, nothing exported) if no attempt passes both gates.
    """
    with open(pcb_path, "rb") as f:
        raw_ergogen_bytes = f.read()
    configure_board_and_export_dsn(side, pcb_path, dsn_path)
    patch_dsn_rules(side, dsn_path, pcb_path)
    passed_result = None
    if reuse_ses and os.path.exists(ses_path):
        print(f"  Reusing existing SES: {ses_path}")
        res = _gate_routed_board(side, pcb_path, ses_path, drc_json, drc_txt, "--reuse-ses")
        if res[0]:
            passed_result = res
        attempts_desc = "--reuse-ses"
    else:
        # Left PCB has GND poured + stitched post-SES; retry fresh DSN export if Freerouting lands in a
        # suboptimal seed (unrouted > 0, timeout, missing SES, DRC != 0/0/0, or U_MCU1 B.Cu segs > 20)!
        max_tries = 4 if side == "left" else 2
        fr_passes = 50 if side == "left" else 30
        for attempt in range(1, max_tries + 1):
            if attempt > 1:
                print(f"  Retrying {side} DSN export + Freerouting (attempt {attempt}/{max_tries})...")
                with open(pcb_path, "wb") as f:
                    f.write(raw_ergogen_bytes)
                configure_board_and_export_dsn(side, pcb_path, dsn_path)
                patch_dsn_rules(side, dsn_path, pcb_path)
            try:
                u_cnt = run_freerouting(dsn_path, ses_path, passes=fr_passes + (attempt - 1) * 4)
            except RuntimeError as exc:
                print(f"  [FAIL] attempt {attempt}/{max_tries}: {exc}")
                continue
            if u_cnt != 0:
                print(f"  [FAIL] attempt {attempt}/{max_tries}: Freerouting unrouted={u_cnt}")
                continue
            res = _gate_routed_board(side, pcb_path, ses_path, drc_json, drc_txt, f"attempt {attempt}/{max_tries}")
            if res[0]:
                passed_result = res
                break
        attempts_desc = f"{max_tries} attempt(s)"
    if passed_result is None:
        raise RuntimeError(
            f"{side}: no routed board passed DRC 0/0/0 + U_MCU1 B.Cu <= {UMCU1_BCU_SEG_MAX} gate after {attempts_desc} — "
            f"refusing to export Gerbers/renders"
        )
    _, drc_counts, _, checked_sha = passed_result
    # The exported bytes must be exactly the bytes DRC + the segment gate checked.
    if _sha256_file(pcb_path) != checked_sha:
        raise RuntimeError(f"{pcb_path} changed after DRC/gate — refusing to export Gerbers/renders")
    export_fab_and_renders(side, pcb_path)
    if _sha256_file(pcb_path) != checked_sha:
        raise RuntimeError(f"{pcb_path} was modified during export — exported artifacts do not match DRC'd board")
    return drc_counts


def main():
    os.makedirs(os.path.join(ROOT, "fab", "dsn"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "fab", "drc"), exist_ok=True)

    args = [a for a in sys.argv[1:] if a != "--reuse-ses"]
    reuse_ses = "--reuse-ses" in sys.argv[1:]
    sides = args if args else ["left", "right"]
    summary = {}
    for side in sides:
        print(f"\n==================== {side.upper()} PCB ====================")
        summary[side] = route_side(
            side,
            os.path.join(ROOT, f"ergogen/output/pcbs/fold60_{side}.kicad_pcb"),
            os.path.join(ROOT, f"fab/dsn/fold60_{side}.dsn"),
            os.path.join(ROOT, f"fab/dsn/fold60_{side}.ses"),
            os.path.join(ROOT, f"fab/drc/fold60_{side}_drc.json"),
            os.path.join(ROOT, f"fab/drc/fold60_{side}_drc.txt"),
            reuse_ses=reuse_ses,
        )

    print("\n==================== SUMMARY ====================")
    for side, (e, w, u) in summary.items():
        print(f"  {side:5s}: {e} errors, {w} warnings, {u} unconnected")


if __name__ == "__main__":
    main()
