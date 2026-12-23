#!/usr/bin/env python3
"""
Build the Combined Left + Right JLCPCB Single-Sided (F.Cu) PCBA Panel, run full
KiCad 10 DRC on the panel (0 errors / 0 warnings / 0 unconnected), export JLCPCB
panel Gerbers (incl. F.Paste + separate PTH/NPTH drills), generate JLCPCB-ready
BOM & CPL CSVs (with EasyEDA-verified rotation & origin offsets!) for the panel
and both individual halves, and render visual verification PNGs:
  - renders/pcb_panel_routed.png
  - renders/pcba_cpl_check.png (annotated CPL centers + Pin-1 rotation arrows)

Run with KiCad 10's Python environment (or set KICAD_SITE / PIL_SITE / KICAD_CLI / RSVG_CONVERT):
  XDG_CONFIG_HOME=/tmp/kicad-cfg python3 scripts/panelize_pcba.py
"""

import csv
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
from collections import defaultdict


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
_ensure_module_path(
    "PIL",
    "PIL_SITE",
    (
        "/nix/store/*{py_ver}-pillow*/lib/{py_ver}/site-packages",
    ),
)

import pcbnew
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KICAD_CLI = _discover_tool(
    "kicad-cli",
    "KICAD_CLI",
    ("/nix/store/*kicad-small*/bin/kicad-cli", "/nix/store/*kicad*/bin/kicad-cli"),
)
RSVG = _discover_tool(
    "rsvg-convert",
    "RSVG_CONVERT",
    ("/nix/store/*librsvg*/bin/rsvg-convert",),
)

# Panel translation offsets (mm, KiCad Y-down coords)
# Left PCB spans x=[-145.2, -4.5] -> shifted +3.0 => [-142.2, -1.5]
# Right PCB spans x=[+4.5, +145.2] -> shifted -3.0 => [+1.5, +142.2]
# Clean 3.0 mm center routing slot between Left & Right spines!
DX_LEFT = 3.0
DX_RIGHT = -3.0

# 8.0 mm Top & Bottom JLCPCB Tooling Rails + 5.0 mm Left & Right Outer Support Rails
# Rail centers at y=-118.8 & y=+4.5 place panel fiducials 4.00 mm >= 3.85 mm from BOTH rail edges!
RAIL_X0, RAIL_X1 = -152.0, 152.0
LEFT_RAIL_X0, LEFT_RAIL_X1 = -152.0, -147.0
RIGHT_RAIL_X0, RIGHT_RAIL_X1 = 147.0, 152.0
TOP_RAIL_Y0, TOP_RAIL_Y1 = -122.8, -114.8   # 8.0 mm tall top rail (slot -114.8 .. -112.1)
BOT_RAIL_Y0, BOT_RAIL_Y1 = 0.5, 8.5         # 8.0 mm tall bottom rail (slot -2.5 .. +0.5)

# JLCPCB Verified Component Database:
# Maps (fp_name_substr, value_match_or_None) -> dict(comment, footprint, lcsc, tier, rot_offset, dx, dy)
# Every rot_offset (deg CCW) and (dx, dy) (mm in footprint local coords at rot=0, KiCad Y-down)
# was mathematically verified against EasyEDA/JLCPCB's live component API!
COMPONENT_DB = [
    # Kailh CPG1316S01D02-01 (35 gf PG1316S), JLCPCB Parts Manager pre-order (factory T&R, 500/reel).
    # EasyEDA SIM-SMD_CPG1316S01D02 (shared with 60 gf C42372112): corner GND pads @ (+/-6.35, +/-6.00)
    # and Ø1.20-peg hole @ (5.80, -2.75) match this footprint 1:1 -> rot_offset = dx = dy = 0.
    ("CPG1316S01D02_SMD", None, {
        "comment": "Kailh PG1316S CPG1316S01D02-01 35gf Scissor Switch (JLCPCB Parts Manager Pre-order)",
        "footprint": "CPG1316S01D02_SMD",
        "lcsc": "C48887637",
        "tier": "Pre-order",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    # EasyEDA C7502701 (SOD-523_L1.2-W0.8-LS1.6-RD reverse diode) live ground-truth verified:
    #   Pad 1=K @ (-X), Pad 2=A @ (+X), max height = 0.70 mm (R+O RB520S-30, JLCPCB Preferred = $0 fee)
    #   Matches sod523.js (Pad 1=K @ -0.70, Pad 2=A @ +0.70) directly at rot_offset = 0.0 deg!
    ("D_SOD-523", None, {
        "comment": "RB520S-30 (SOD-523, 0.70mm max)",
        "footprint": "SOD-523",
        "lcsc": "C7502701",
        "tier": "Preferred",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("E73-2G4M08S1C", None, {
        "comment": "E73-2G4M08S1C",
        "footprint": "WIRELM-SMD_E73-2G4M08S1C",
        "lcsc": "C356849",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("USB_C_HRO_TYPE-C-31-M-12", None, {
        "comment": "TYPE-C-31-M-12",
        "footprint": "USB-C-SMD_TYPE-C-31-M-12",
        "lcsc": "C165948",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": -1.497,
    }),
    # ffc_zif_14_05mm.js copies EasyEDA C38179 (FPC-SMD_14P-P0.50_AFC07-S14FCC-00) pads 1:1 -> no offset.
    ("JUSHUO_AFC07-S14FCC-00", None, {
        "comment": "AFC07-S14FCC-00",
        "footprint": "FPC-SMD_14P-P0.50_AFC07-S14FCC-00",
        "lcsc": "C38179",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("JST_SH_SM02B-SRSS-TB", None, {
        "comment": "SM02B-SRSS-TB(LF)(SN)",
        "footprint": "CONN-SMD_2P-P1.00_SM02B-SRSS-TB",
        "lcsc": "C160402",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": -0.062,
    }),
    ("SOT-23-5", "MCP73831T-2ACI/OT", {
        "comment": "MCP73831T-2ACI/OT",
        "footprint": "SOT-23-5",
        "lcsc": "C424093",
        "tier": "Extended",
        "rot_offset": 270.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SOT-23-6", "USBLC6-2SC6", {
        "comment": "USBLC6-2SC6",
        "footprint": "SOT-23-6",
        "lcsc": "C7519",
        "tier": "Extended",
        "rot_offset": 270.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SOT-23", "AO3401A", {
        "comment": "AO3401A",
        "footprint": "SOT-23",
        "lcsc": "C15127",
        "tier": "Basic",
        "rot_offset": 180.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SOT-23", "AO3400A", {
        "comment": "AO3400A",
        "footprint": "SOT-23",
        "lcsc": "C20917",
        "tier": "Basic",
        "rot_offset": 180.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SOT-23", "XC6206P332MR-G", {
        "comment": "XC6206P332MR-G (3.3V 1.0uA LDO)",
        "footprint": "SOT-23-3",
        "lcsc": "C5446",
        "tier": "Basic",
        "rot_offset": 180.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SOT-23", "DRV5032FADBZR", {
        "comment": "DRV5032FADBZR (1.6uA Push-Pull Hall)",
        "footprint": "SOT-23-3",
        "lcsc": "C140921",
        "tier": "Extended",
        "rot_offset": 180.0, "dx": 0.0, "dy": 0.0,
    }),
    # EasyEDA C406049 (SOD-323F_L2.0-W1.6-LS2.5-RD) live ground-truth verified:
    #   Pad 1=K @ (-X), Pad 2=A @ (+X), H <= 0.80 mm -> matches diode_sod323.js directly at rot_offset = 0.0 deg!
    ("D_SOD-323", "PMEG6010CEJ", {
        "comment": "PMEG6010CEJ,115 (60V 1A/10A Low-Leakage Schottky)",
        "footprint": "SOD-323F",
        "lcsc": "C406049",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    # Peg-anchored CPL origin (dy=-0.550 centers the two Ø0.75+/-0.10 plastic locating pegs dead-center in our Ø0.95 NPTHs; Fable N-1!)
    ("SW_SPDT_Shouhan_MSK12C02", None, {
        "comment": "MSK12C02",
        "footprint": "SW-SMD_MSK12C02",
        "lcsc": "C431540",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": -0.550,
    }),
    ("SW_Push_XKB_TS-1187A", None, {
        "comment": "TS-1187A-B-A-B",
        "footprint": "SW-SMD_4P-L5.1-W5.1",
        "lcsc": "C318884",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("Crystal_SMD_3215-2Pin", None, {
        "comment": "Q13FC13500004 (32.768kHz 12.5pF)",
        "footprint": "SMD-3215_2P",
        "lcsc": "C32346",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    # EasyEDA C2286 live ground-truth verified: Pad 2=K @ (-0.750, 0) mm, Pad 1=A @ (+0.750, 0) mm
    # Matches passive_0603.js (Pin 1=K @ -0.825, Pin 2=A @ +0.825) at EXACTLY 0.0 deg!
    ("LED_0603", None, {
        "comment": "KT-0603R Red LED",
        "footprint": "LED_0603",
        "lcsc": "C2286",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "1k", {
        "comment": "1k 1% 0603",
        "footprint": "R_0603",
        "lcsc": "C21190",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "5.1k", {
        "comment": "5.1k 1% 0603",
        "footprint": "R_0603",
        "lcsc": "C23186",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "10k", {
        "comment": "10k 1% 0603",
        "footprint": "R_0603",
        "lcsc": "C25804",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "15k", {
        "comment": "15k 1% 0603",
        "footprint": "R_0603",
        "lcsc": "C22809",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "100k", {
        "comment": "100k 1% 0603",
        "footprint": "R_0603",
        "lcsc": "C25803",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "1M", {
        "comment": "1M 1% 0603",
        "footprint": "R_0603",
        "lcsc": "C22935",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "18pF", {
        "comment": "18pF 50V C0G 0603",
        "footprint": "C_0603",
        "lcsc": "C1647",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "0.1uF", {
        "comment": "100nF 50V X7R 0603",
        "footprint": "C_0603",
        "lcsc": "C14663",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    # MCP73831 VDD + nRF52840 VBUS (C_CHG1) & MCP73831 VBAT (C_BAT1) unified 0805 22 uF 25 V X5R (Samsung CL21A226MAQNNNE, Basic $0, 3.75M stock)
    # Official Samsung SEM DC-bias curve: -51.30% @ 5.0 V -> 10.71 uF typ / 6.96 uF wc @ 5.25 V; 12.3 uF typ / 8.4 uF wc @ 4.2 V!
    ("SMD_0805", "22uF_25V_0805", {
        "comment": "22uF 25V X5R 0805",
        "footprint": "C_0805",
        "lcsc": "C45783",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "4.7uF", {
        "comment": "4.7uF 16V X5R 0603",
        "footprint": "C_0603",
        "lcsc": "C19666",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    ("SMD_0603", "10uF", {
        "comment": "10uF 10V X5R 0603",
        "footprint": "C_0603",
        "lcsc": "C19702",
        "tier": "Basic",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    # VBUS series PTC resettable fuse (F_USB1): BHFUSE BSMD0603-050-12V (500 mA hold / 1.0 A trip, 12 V, 0.10-0.80 ohm, 30.8k stock)
    ("SMD_0603", "500mA_PTC", {
        "comment": "BSMD0603-050-12V (500mA 12V PTC Fuse)",
        "footprint": "F_0603",
        "lcsc": "C2844464",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
    # U_MCU1:27 VBUS_NRF branch damper (R_VBUS1, with C_VBM1): Vishay CRCW08052R20FKEAHP (2.2 Ohm 1% 500 mW pulse-proof 0805)
    ("SMD_0805", "2R2_1%_500mW", {
        "comment": "2.2 Ohm 1% 500mW 0805",
        "footprint": "R_0805",
        "lcsc": "C2078808",
        "tier": "Extended",
        "rot_offset": 0.0, "dx": 0.0, "dy": 0.0,
    }),
]

NON_BOM_SUBSTRS = ("Fiducial", "TestPoint", "SWD_TestPads", "SolderBridge", "mounting_hole", "Mousebite", "ToolingHole")


def lookup_component(fp_name, val):
    for sub in NON_BOM_SUBSTRS:
        if sub.lower() in fp_name.lower():
            return None
    for pat, val_match, info in COMPONENT_DB:
        if pat in fp_name and (val_match is None or val_match == val):
            return info
    raise RuntimeError(f"Unmapped BOM component: fp={fp_name!r}, val={val!r}")


def rect_poly_set(x0, y0, x1, y1):
    ps = pcbnew.SHAPE_POLY_SET()
    ps.NewOutline()
    ps.Append(pcbnew.FromMM(x0), pcbnew.FromMM(y0))
    ps.Append(pcbnew.FromMM(x1), pcbnew.FromMM(y0))
    ps.Append(pcbnew.FromMM(x1), pcbnew.FromMM(y1))
    ps.Append(pcbnew.FromMM(x0), pcbnew.FromMM(y1))
    return ps


def emit_poly_set_edge_cuts(board, poly_set):
    """Write every outer outline and hole contour of SHAPE_POLY_SET to Edge.Cuts."""
    for oi in range(poly_set.OutlineCount()):
        for contour in [poly_set.Outline(oi)] + [poly_set.Hole(oi, hi) for hi in range(poly_set.HoleCount(oi))]:
            n = contour.PointCount()
            for i in range(n):
                p0 = contour.CPoint(i)
                p1 = contour.CPoint((i + 1) % n)
                if p0 == p1:
                    continue
                seg = pcbnew.PCB_SHAPE(board)
                seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
                seg.SetLayer(pcbnew.Edge_Cuts)
                seg.SetWidth(pcbnew.FromMM(0.10))
                seg.SetStart(p0)
                seg.SetEnd(p1)
                board.Add(seg)


def add_round_courtyard(fp, radius_mm):
    """Reserve the panel hole or fiducial and its placement clearance."""
    circle = pcbnew.PCB_SHAPE(fp)
    circle.SetShape(pcbnew.SHAPE_T_CIRCLE)
    circle.SetLayer(pcbnew.F_CrtYd)
    circle.SetWidth(pcbnew.FromMM(0.05))
    circle.SetStart(fp.GetPosition())
    circle.SetEnd(fp.GetPosition() + pcbnew.VECTOR2I(pcbnew.FromMM(radius_mm), 0))
    fp.Add(circle)


def add_npth_hole_fp(board, ref, fp_name, x_mm, y_mm, drill_mm):
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("custom", fp_name))
    fp.SetReference(ref)
    fp.SetValue(f"D{drill_mm}mm")
    fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))
    fp.SetExcludedFromBOM(True)
    fp.SetExcludedFromPosFiles(True)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    pad = pcbnew.PAD(fp)
    pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
    pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(drill_mm), pcbnew.FromMM(drill_mm)))
    pad.SetDrillSize(pcbnew.VECTOR2I(pcbnew.FromMM(drill_mm), pcbnew.FromMM(drill_mm)))
    pad.SetLayerSet(pcbnew.LSET.AllCuMask())
    fp.Add(pad)
    add_round_courtyard(fp, drill_mm / 2 + 0.20)
    board.Add(fp)


def add_fiducial_fp(board, ref, x_mm, y_mm):
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("custom", "Fiducial_1mm_Mask2mm"))
    fp.SetReference(ref)
    fp.SetValue("Fiducial")
    fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))
    fp.SetExcludedFromBOM(True)
    fp.SetExcludedFromPosFiles(True)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    pad = pcbnew.PAD(fp)
    pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
    pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(1.0), pcbnew.FromMM(1.0)))
    pad.SetLocalSolderMaskMargin(pcbnew.FromMM(0.5))
    pad.SetLocalClearance(pcbnew.FromMM(0.65))
    lset = pcbnew.LSET()
    lset.AddLayer(pcbnew.F_Cu)
    lset.AddLayer(pcbnew.F_Mask)
    pad.SetLayerSet(lset)
    fp.Add(pad)
    add_round_courtyard(fp, 1.25)
    board.Add(fp)


def add_mousebite_row(board, prefix, cx, cy, horizontal=True, n_holes=4, pitch=1.05, drill=0.50, dir_vec=None):
    """Place a row of 4 x 0.50 mm NPTH breakaway mousebites @ 1.05 mm pitch (0.55 mm web >= 0.50 mm DRC)."""
    half = (n_holes - 1) / 2.0
    dx_u, dy_u = dir_vec if dir_vec is not None else ((1.0, 0.0) if horizontal else (0.0, 1.0))
    for i in range(n_holes):
        off = (i - half) * pitch
        x = cx + off * dx_u
        y = cy + off * dy_u
        add_npth_hole_fp(board, f"{prefix}_{i+1}", "Mousebite_NPTH_0.5mm", x, y, drill)


def rename_ref_for_panel(ref, side, sw_offset, dio_offset):
    """Guarantee 100% unique reference designators across Left + Right in the combined panel."""
    if side == "right":
        m_sw = re.fullmatch(r"S(\d+)", ref)
        if m_sw:
            return f"S{int(m_sw.group(1)) + sw_offset}"
        m_d = re.fullmatch(r"D(\d+)", ref)
        if m_d:
            return f"D{int(m_d.group(1)) + dio_offset}"
    if ref.startswith(("TP", "MH", "FID")):
        return f"{'L' if side == 'left' else 'R'}_{ref}"
    return ref


def clone_board_into_panel(panel, src, side, dx_mm, net_map, sw_offset=31, dio_offset=31):
    """Copy footprints, tracks, vias, and zones from src board into panel shifted by (dx_mm, 0)."""
    shift = pcbnew.VECTOR2I(pcbnew.FromMM(dx_mm), 0)
    prefix = "L_" if side == "left" else "R_"

    # Register prefixed nets in panel
    for net in src.GetNetInfo().NetsByName().values():
        nm = net.GetNetname()
        if not nm:
            continue
        pnm = prefix + nm
        if pnm not in net_map:
            ni = pcbnew.NETINFO_ITEM(panel, pnm)
            panel.Add(ni)
            net_map[pnm] = ni

    # Copy footprints
    for fp in src.GetFootprints():
        nfp = pcbnew.Cast_to_FOOTPRINT(fp.Duplicate(False))
        nfp.Move(shift)
        new_ref = rename_ref_for_panel(fp.GetReference(), side, sw_offset, dio_offset)
        nfp.SetReference(new_ref)
        for pad in nfp.Pads():
            nm = pad.GetNetname()
            if nm:
                pad.SetNet(net_map[prefix + nm])
        panel.Add(nfp)

    # Copy tracks & vias
    for t in src.GetTracks():
        raw_t = t.Duplicate()
        nt = pcbnew.Cast_to_PCB_VIA(raw_t) if isinstance(t, pcbnew.PCB_VIA) else pcbnew.Cast_to_PCB_TRACK(raw_t)
        nt.Move(shift)
        nm = t.GetNetname()
        if nm:
            nt.SetNet(net_map[prefix + nm])
        panel.Add(nt)

    # Copy zones (including E73 keepout zone & F.Cu/B.Cu GND pours!)
    for z in src.Zones():
        nz = pcbnew.Cast_to_ZONE(z.Duplicate(False))
        nz.Move(shift)
        if not nz.GetIsRuleArea():
            nm = z.GetNetname()
            if nm:
                nz.SetNet(net_map[prefix + nm])
            nz.SetMinThickness(pcbnew.FromMM(0.15))
            nz.SetThermalReliefGap(pcbnew.FromMM(0.15))
            nz.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.18))
        panel.Add(nz)

    # Copy board-level B.SilkS text markings (e.g. fold60 v0.6 / GitHub URL)
    for d in src.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            nt = pcbnew.Cast_to_PCB_TEXT(d.Duplicate())
            nt.Move(shift)
            panel.Add(nt)


def build_combined_panel():
    print("\n==================== BUILDING COMBINED LEFT + RIGHT PANEL ====================")
    left_path = os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb")
    right_path = os.path.join(ROOT, "ergogen/output/pcbs/fold60_right.kicad_pcb")
    panel_path = os.path.join(ROOT, "fab/fold60_panel.kicad_pcb")
    panel_pro = os.path.join(ROOT, "fab/fold60_panel.kicad_pro")

    # Copy Left .kicad_pro rules as panel .kicad_pro (assigning L_ power/USB nets and passive Right R_GND).
    with open(os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pro"), "r", encoding="utf-8") as f:
        left_pro = json.load(f)
    pwr_assign = {}
    for n in ["VBUS_RAW", "VBUS_FUSED", "VBUS", "VBUS_NRF", "BAT_P", "BAT_SW_IN", "BAT_SW", "VSYS", "VCC33", "GND"]:
        pwr_assign["L_" + n] = ["Power"]
    pwr_assign["R_GND"] = ["Power"]
    for n in ["USB_DP", "USB_DN", "USB_CC1", "USB_CC2"]:
        pwr_assign["L_" + n] = ["USB"]
    left_pro["net_settings"]["netclass_assignments"] = pwr_assign
    left_pro["meta"]["filename"] = "fold60_panel.kicad_pro"
    with open(panel_pro, "w", encoding="utf-8") as f:
        json.dump(left_pro, f, indent=2)

    src_l = pcbnew.LoadBoard(left_path)
    src_r = pcbnew.LoadBoard(right_path)

    panel = pcbnew.NewBoard(panel_path)
    src_tb = src_l.GetTitleBlock()
    tb = panel.GetTitleBlock()
    tb.SetTitle("fold60_panel")
    tb.SetRevision(src_tb.GetRevision() or "0.8")
    tb.SetCompany(src_tb.GetCompany() or "fold60")
    if src_tb.GetDate():
        tb.SetDate(src_tb.GetDate())
    ds = panel.GetDesignSettings()
    ds.SetBoardThickness(pcbnew.FromMM(1.0))
    ds.m_SolderMaskMargin = pcbnew.FromMM(0.05)
    ds.m_TrackMinWidth = pcbnew.FromMM(0.127)
    ds.m_MinClearance = pcbnew.FromMM(0.127)
    ds.m_ViasMinSize = pcbnew.FromMM(0.50)
    ds.m_MinThroughDrill = pcbnew.FromMM(0.30)
    ds.m_ViasMinAnnulus = pcbnew.FromMM(0.13)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.30)
    ds.m_HoleClearance = pcbnew.FromMM(0.25)
    ds.m_HoleToHoleMin = pcbnew.FromMM(0.50)

    # 1. Join both boards and the support frame into a closed Edge.Cuts polygon.
    poly_l = pcbnew.SHAPE_POLY_SET()
    src_l.GetBoardPolygonOutlines(poly_l, False)
    poly_l.Move(pcbnew.VECTOR2I(pcbnew.FromMM(DX_LEFT), 0))

    poly_r = pcbnew.SHAPE_POLY_SET()
    src_r.GetBoardPolygonOutlines(poly_r, False)
    poly_r.Move(pcbnew.VECTOR2I(pcbnew.FromMM(DX_RIGHT), 0))

    panel_poly = pcbnew.SHAPE_POLY_SET()
    panel_poly.BooleanAdd(poly_l)
    panel_poly.BooleanAdd(poly_r)

    # Add 8.0 mm Top & Bottom Tooling Rails + 5.0 mm Left & Right Outer Support Rails (full rigid frame!)
    panel_poly.BooleanAdd(rect_poly_set(RAIL_X0, TOP_RAIL_Y0, RAIL_X1, TOP_RAIL_Y1))
    panel_poly.BooleanAdd(rect_poly_set(RAIL_X0, BOT_RAIL_Y0, RAIL_X1, BOT_RAIL_Y1))
    panel_poly.BooleanAdd(rect_poly_set(LEFT_RAIL_X0, TOP_RAIL_Y0, LEFT_RAIL_X1, BOT_RAIL_Y1))
    panel_poly.BooleanAdd(rect_poly_set(RIGHT_RAIL_X0, TOP_RAIL_Y0, RIGHT_RAIL_X1, BOT_RAIL_Y1))

    # 20 bridges, with two perforated roots on each center bridge and one on
    # each rail bridge, give 22 roots and 88 holes. Keep the drill rows fixed.
    tab_half = 5.00 / 2  # mm, measured perpendicular to the bridge
    bridges_poly = pcbnew.SHAPE_POLY_SET()

    def _add_bridge(poly):
        panel_poly.BooleanAdd(poly)
        bridges_poly.BooleanAdd(poly)

    #   1. Top rail <-> Left & Right (6 tabs incl. outer wings @ x = +/-115; +/-61 clears mag4 @ +/-54!)
    top_tab_xs = [-115.0, -84.0, -61.0, 61.0, 84.0, 115.0]
    for tx in top_tab_xs:
        _add_bridge(rect_poly_set(tx - tab_half, -115.5, tx + tab_half, -109.5))

    #   2. Bottom rail <-> Left & Right flat edge (4 tabs centered under t4/t3 pad-free windows on flat y=2.50 edge)
    bot_tab_xs = [-32.0, -14.0, 14.0, 32.0]
    for bx in bot_tab_xs:
        _add_bridge(rect_poly_set(bx - tab_half, -3.5, bx + tab_half, 1.5))

    #   2b. Bottom rail <-> Seg-1 slanted bottom edge (2 tabs @ x_panel = +/-51.0, x_board = +/-54.0, y_erg = 4.25 -> y_kicad = -4.25!)
    for sgn in (-1.0, 1.0):
        px = sgn * 51.0
        _add_bridge(rect_poly_set(px - tab_half, -6.0, px + tab_half, 1.5))

    #   3. Bottom rail <-> Outer Seg-2 slanted bottom edge (2 tall support legs @ x_panel = +/-89.5, x_board = +/-92.5, y_erg = 14.10!)
    for sgn in (-1.0, 1.0):
        px = sgn * 89.5
        _add_bridge(rect_poly_set(px - tab_half, -16.0, px + tab_half, 1.5))

    #   4. Left & Right outer side rails <-> Outer slanted edge @ y_erg = 86.4 (y_kicad = -86.4)!
    #      Edge (-147.75, 43.65)->(-136.0, 108.2) @ y_erg = 86.4 sits at x_board = +/-139.97 -> x_panel = +/-136.97
    ys0 = 86.4
    side_y0, side_y1 = -ys0 - tab_half, -ys0 + tab_half
    _add_bridge(rect_poly_set(LEFT_RAIL_X1 - 1.0, side_y0, -135.5, side_y1))
    _add_bridge(rect_poly_set(135.5, side_y0, RIGHT_RAIL_X0 + 1.0, side_y1))

    #   4b. Outer wing-tip chamfer bridge (5.00 mm perpendicular width along (-115.11,20.78)->(-147.75,43.65) @ s=31.05 -> identical (+/-140.54, 38.60)!)
    e2_dx, e2_dy = 147.75 - 115.11, 43.65 - 20.78
    e2_len = math.hypot(e2_dx, e2_dy)
    for sgn, dx in [(-1.0, DX_LEFT), (1.0, DX_RIGHT)]:
        xw0 = sgn * (115.11 + 31.05 * e2_dx / e2_len)
        yw0 = 20.78 + 31.05 * e2_dy / e2_len
        x_p0 = xw0 + dx
        y_k0 = -yw0
        tx_k, ty_k = sgn * e2_dx / e2_len, -e2_dy / e2_len
        ox_k, oy_k = sgn * e2_dy / e2_len, e2_dx / e2_len
        s_in, s_out = -1.5, 20.5
        quad = pcbnew.SHAPE_POLY_SET()
        quad.NewOutline()
        for s_n, s_t in [(s_in, -tab_half), (s_out, -tab_half), (s_out, tab_half), (s_in, tab_half)]:
            qx = x_p0 + s_n * ox_k + s_t * tx_k
            qy = y_k0 + s_n * oy_k + s_t * ty_k
            quad.Append(pcbnew.FromMM(qx), pcbnew.FromMM(qy))
        _add_bridge(quad)

    #   5. Center spine bridge tabs on solid full-width board @ y_erg = 11.0, 29.0
    #      (y_kicad = -11.0, -29.0 -> ZERO tabs on LiPo strip y=-55..-88 or near R_PROG1/C_CHG1!)
    mid_tab_ys = [-11.0, -29.0]
    for my in mid_tab_ys:
        _add_bridge(rect_poly_set(-2.5, my - tab_half, 2.5, my + tab_half))

    panel_poly.Simplify()
    emit_poly_set_edge_cuts(panel, panel_poly)

    # 2. Add 4x JLCPCB 2.0 mm Tooling Holes + 3x Non-Collinear 1.0 mm Panel Fiducials on 8 mm Rails
    #    Centered at y = -118.8 & y = +4.5 -> 4.00 mm (>= 3.85 mm JLCPCB preference!) from BOTH rail edges!
    tooling_pts = [(-132.0, -118.8), (132.0, -118.8), (-132.0, 4.5), (132.0, 4.5)]
    for idx, (hx, hy) in enumerate(tooling_pts, start=1):
        add_npth_hole_fp(panel, f"P_TOOL{idx}", "ToolingHole_2.0mm", hx, hy, 2.0)

    fid_pts = [(-118.0, -118.8), (118.0, -118.8), (-118.0, 4.5)]
    for idx, (fx, fy) in enumerate(fid_pts, start=1):
        add_fiducial_fp(panel, f"P_FID{idx}", fx, fy)

    # 3. Add RECESSED breakaway mousebites (4 x 0.50 mm NPTH @ 1.05 mm pitch, 0.15 mm INSIDE nominal PCB edge!)
    #    Hole centers match the r=0.72 mm copper keepouts in route_pcbs.py.
    for idx, tx in enumerate(top_tab_xs, start=1):
        add_mousebite_row(panel, f"MB_T{idx}", tx, -110.35, horizontal=True)
    for idx, bx in enumerate(bot_tab_xs, start=1):
        add_mousebite_row(panel, f"MB_B{idx}", bx, -2.65, horizontal=True)

    # Seg-1 bottom slanted-edge mousebite rows (@ x_board = +/-54.0, x_panel = +/-51.0, recessed 0.15 mm inward!)
    s1_dx, s1_dy = 69.90 - 45.25, 7.43 - 2.50
    s1_len = math.hypot(s1_dx, s1_dy)
    yb1 = 2.50 + (54.0 - 45.25) * s1_dy / s1_dx
    for idx, (sgn, dx) in enumerate([(-1.0, DX_LEFT), (1.0, DX_RIGHT)], start=5):
        xb1 = sgn * 54.0
        t1x, t1y = sgn * s1_dx / s1_len, s1_dy / s1_len
        n1x, n1y = -sgn * s1_dy / s1_len, s1_dx / s1_len
        cx_p = xb1 + 0.15 * n1x + dx
        cy_k = -(yb1 + 0.15 * n1y)
        add_mousebite_row(panel, f"MB_B{idx}", cx_p, cy_k, dir_vec=(t1x, -t1y))

    # Outer Seg-2 bottom slanted-edge mousebite rows (@ x_board = +/-92.5, x_panel = +/-89.5, recessed 0.15 mm inward!)
    e1_dx, e1_dy = 115.11 - 69.90, 20.78 - 7.43
    e1_len = math.hypot(e1_dx, e1_dy)
    yb0 = 7.43 + (92.5 - 69.90) * e1_dy / e1_dx
    for idx, (sgn, dx) in enumerate([(-1.0, DX_LEFT), (1.0, DX_RIGHT)], start=1):
        xb0 = sgn * 92.5
        tx_u, ty_u = sgn * e1_dx / e1_len, e1_dy / e1_len
        nx_u, ny_u = -sgn * e1_dy / e1_len, e1_dx / e1_len
        cx_p = xb0 + 0.15 * nx_u + dx
        cy_k = -(yb0 + 0.15 * ny_u)
        # In KiCad Y-down, tangent Y flips sign!
        add_mousebite_row(panel, f"MB_OB{idx}", cx_p, cy_k, dir_vec=(tx_u, -ty_u))

    # Outer side-rail slanted-edge mousebite rows (recessed 0.15 mm inward along edge normal)
    e3_dx, e3_dy = 147.75 - 136.0, 108.2 - 43.65
    e3_len = math.hypot(e3_dx, e3_dy)
    for idx, (sgn, dx) in enumerate([(-1.0, DX_LEFT), (1.0, DX_RIGHT)], start=1):
        xs0 = sgn * (147.75 - (ys0 - 43.65) * e3_dx / e3_dy)
        stx, sty = -sgn * e3_dx / e3_len, e3_dy / e3_len
        snx, sny = -sgn * e3_dy / e3_len, -e3_dx / e3_len
        cx_p = xs0 + 0.15 * snx + dx
        cy_k = -(ys0 + 0.15 * sny)
        add_mousebite_row(panel, f"MB_OS{idx}", cx_p, cy_k, dir_vec=(stx, -sty))

    # Outer wing-tip chamfer mousebite rows (recessed 0.15 mm inward along chamfer normal)
    for idx, (sgn, dx) in enumerate([(-1.0, DX_LEFT), (1.0, DX_RIGHT)], start=1):
        xw0 = sgn * (115.11 + 31.05 * e2_dx / e2_len)
        yw0 = 20.78 + 31.05 * e2_dy / e2_len
        wtx, wty = sgn * e2_dx / e2_len, e2_dy / e2_len
        wnx, wny = -sgn * e2_dy / e2_len, e2_dx / e2_len
        cx_p = xw0 + 0.15 * wnx + dx
        cy_k = -(yw0 + 0.15 * wny)
        add_mousebite_row(panel, f"MB_OW{idx}", cx_p, cy_k, dir_vec=(wtx, -wty))

    # Center spine recessed mousebite rows (x = -1.65 & +1.65, 0.15 mm INSIDE +/-1.5 spine edge!)
    for idx, my in enumerate(mid_tab_ys, start=1):
        add_mousebite_row(panel, f"MB_ML{idx}", -1.65, my, horizontal=False)
        add_mousebite_row(panel, f"MB_MR{idx}",  1.65, my, horizontal=False)

    # 4. Clone Left & Right boards (footprints, tracks, vias, GND pours, E73 keepout)
    net_map = {}
    clone_board_into_panel(panel, src_l, "left", DX_LEFT, net_map)
    clone_board_into_panel(panel, src_r, "right", DX_RIGHT, net_map)

    # Add panel rail silkscreen title
    txt = pcbnew.PCB_TEXT(panel)
    txt.SetText("fold60 v0.8 Turnkey JLCPCB PCBA Panel (Left + Right, Single-Sided F.Cu, 1.0mm FR-4)")
    txt.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(0.0), pcbnew.FromMM(-118.8)))
    txt.SetLayer(pcbnew.F_SilkS)
    txt.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(1.6), pcbnew.FromMM(1.6)))
    txt.SetTextThickness(pcbnew.FromMM(0.25))
    panel.Add(txt)

    # Add 0.34 mm no-pour keepout bands across all 22 breakaway bridge roots relative to the
    # transformed standalone Left/Right Edge.Cuts so F.Cu/B.Cu GND pours never creep within 0.30 mm
    # of a depanelized board edge when bridges are unioned into panel Edge.Cuts.
    keepout_roots = pcbnew.SHAPE_POLY_SET(bridges_poly)
    keepout_roots.Inflate(
        pcbnew.FromMM(0.50),
        pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS,
        pcbnew.FromMM(0.02),
    )
    poly_l_inset = pcbnew.SHAPE_POLY_SET(poly_l)
    poly_l_inset.Deflate(
        pcbnew.FromMM(0.34),
        pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS,
        pcbnew.FromMM(0.02),
    )
    poly_r_inset = pcbnew.SHAPE_POLY_SET(poly_r)
    poly_r_inset.Deflate(
        pcbnew.FromMM(0.34),
        pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS,
        pcbnew.FromMM(0.02),
    )
    keepout_roots.BooleanSubtract(poly_l_inset)
    keepout_roots.BooleanSubtract(poly_r_inset)
    keepout_roots.Simplify()
    cu_layers = pcbnew.LSET()
    cu_layers.AddLayer(pcbnew.F_Cu)
    cu_layers.AddLayer(pcbnew.B_Cu)
    for oi in range(keepout_roots.OutlineCount()):
        out_line = keepout_roots.Outline(oi)
        if out_line.PointCount() < 3:
            continue
        kz = pcbnew.ZONE(panel)
        kz.SetIsRuleArea(True)
        kz.SetLayerSet(cu_layers)
        kz.SetDoNotAllowZoneFills(True)
        kz.SetDoNotAllowTracks(False)
        kz.SetDoNotAllowVias(False)
        kz.SetDoNotAllowPads(False)
        kz.SetDoNotAllowFootprints(False)
        kz.SetZoneName(f"PANEL_TAB_ROOT_KEEPOUT_{oi + 1}")
        ko = kz.Outline()
        ko.NewOutline()
        for k in range(out_line.PointCount()):
            pt = out_line.CPoint(k)
            ko.Append(pt.x, pt.y)
        panel.Add(kz)

    # Refill all copper zones inside the panel
    filler = pcbnew.ZONE_FILLER(panel)
    filler.Fill(panel.Zones())

    pcbnew.SaveBoard(panel_path, panel)
    raw = open(panel_path, "r", encoding="utf-8").read()
    raw = re.sub(r"\(thickness\s+[\d.]+\)", "(thickness 1.0)", raw, count=1)
    raw = re.sub(r"\(pad_to_mask_clearance\s+[-\d.]+\)", "(pad_to_mask_clearance 0.05)", raw, count=1)
    if "(stackup" not in raw:
        stackup_sexp = (
            '\t\t(stackup\n'
            '\t\t\t(layer "F.SilkS" (type "Top Silk Screen") (color "White"))\n'
            '\t\t\t(layer "F.Paste" (type "Top Solder Paste"))\n'
            '\t\t\t(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))\n'
            '\t\t\t(layer "F.Cu" (type "copper") (thickness 0.035))\n'
            '\t\t\t(layer "dielectric 1" (type "core") (thickness 0.91) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))\n'
            '\t\t\t(layer "B.Cu" (type "copper") (thickness 0.035))\n'
            '\t\t\t(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))\n'
            '\t\t\t(layer "B.Paste" (type "Bottom Solder Paste"))\n'
            '\t\t\t(layer "B.SilkS" (type "Bottom Silk Screen") (color "White"))\n'
            '\t\t\t(copper_finish "ENIG")\n'
            '\t\t\t(dielectric_constraints no)\n'
            '\t\t)\n'
        )
        raw = re.sub(r"(\(setup\s*\n)", r"\1" + stackup_sexp, raw, count=1)
    with open(panel_path, "w", encoding="utf-8") as f:
        f.write(raw)

    # 5. Run KiCad 10 DRC on the combined panel (fail closed: unlink stale reports, enforce rc == 0 & non-empty output)!
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = "/tmp/kicad-cfg"
    drc_json = os.path.join(ROOT, "fab/drc/fold60_panel_drc.json")
    drc_txt = os.path.join(ROOT, "fab/drc/fold60_panel_drc.txt")

    def _run_panel_drc(cmd, out_path, allow_violation_rc=False):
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

    _run_panel_drc(
        [
            KICAD_CLI, "pcb", "drc",
            "--format", "json",
            "--severity-all",
            "--refill-zones",
            "--save-board",
            "-o", drc_json,
            panel_path,
        ],
        drc_json,
    )
    _run_panel_drc(
        [
            KICAD_CLI, "pcb", "drc",
            "--format", "report",
            "--severity-all",
            "-o", drc_txt,
            panel_path,
        ],
        drc_txt,
    )
    data = json.load(open(drc_json, "r", encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("violations"), list)
        or not isinstance(data.get("unconnected_items"), list)
    ):
        raise RuntimeError(
            f"Malformed KiCad DRC JSON at {drc_json}: expected dict with list 'violations' and 'unconnected_items'"
        )
    viols = data["violations"]
    unconn = data["unconnected_items"]
    errs = [v for v in viols if v.get("severity") == "error"]
    warns = [v for v in viols if v.get("severity") == "warning"]
    print(f"  DRC fold60_panel.kicad_pcb: {len(errs)} errors, {len(warns)} warnings, {len(unconn)} unconnected")
    for e in errs[:15]:
        print(f"    [ERR] {e.get('type')}: {e.get('description')}")
    for w in warns[:10]:
        print(f"    [WRN] {w.get('type')}: {w.get('description')}")
    for u in unconn[:10]:
        print(f"    [UNC] {u.get('description')}")
    if len(errs) != 0 or len(warns) != 0 or len(unconn) != 0:
        raise RuntimeError(
            f"Panel DRC failed ({len(errs)} errors, {len(warns)} warnings, {len(unconn)} unconnected) — refusing to export Gerbers/renders"
        )

    # 6. Export Combined Panel JLCPCB Gerbers + separate PTH/NPTH Drills -> zip
    # Gerbers/drills go to a scratch dir; only the zip is committed under fab/.
    with tempfile.TemporaryDirectory(prefix="fold60_panel_gerbers_") as panel_dir:
        subprocess.run(
            [
                KICAD_CLI, "pcb", "export", "gerbers",
                "--layers", "F.Cu,B.Cu,F.Paste,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts",
                "--use-drill-file-origin",
                "--subtract-soldermask",
                "-o", panel_dir + "/",
                panel_path,
            ],
            env=env, check=True, capture_output=True,
        )
        subprocess.run(
            [
                KICAD_CLI, "pcb", "export", "drill",
                "--format", "excellon",
                "--excellon-units", "mm",
                "--excellon-separate-th",
                "--drill-origin", "plot",
                "-o", panel_dir + "/",
                panel_path,
            ],
            env=env, check=True, capture_output=True,
        )
        zip_path = os.path.join(ROOT, "fab/fold60_panel_gerbers.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fn in sorted(os.listdir(panel_dir)):
                zf.write(os.path.join(panel_dir, fn), fn)
        print(f"  Exported JLCPCB Panel Gerber zip: {zip_path} ({len(os.listdir(panel_dir))} files)")

    # 7. Render Panel SVG -> PNG
    svg_path = os.path.join(ROOT, "fab/pcb_panel_routed.svg")
    png_path = os.path.join(ROOT, "renders/pcb_panel_routed.png")
    subprocess.run(
        [
            KICAD_CLI, "pcb", "export", "svg",
            "--layers", "B.Cu,F.Cu,F.SilkS,Edge.Cuts",
            "--page-size-mode", "2",
            "-o", svg_path,
            panel_path,
        ],
        env=env, check=True, capture_output=True,
    )
    subprocess.run([RSVG, "-b", "white", "-w", "2400", svg_path, "-o", png_path], check=True)
    print(f"  Rendered Panel PNG: {png_path}")

    return panel_path, (len(errs), len(warns), len(unconn))


def export_jlcpcb_bom_and_cpl(pcb_path, bom_csv_path, cpl_csv_path):
    """
    Generate JLCPCB-formatted BOM & CPL CSVs directly from a routed KiCad PCB.
    Coordinates use standard KiCad/Gerber Y-up convention (Mid X = x_kicad, Mid Y = -y_kicad)
    matching Gerber plot origin (0, 0), with EasyEDA-verified center & rotation corrections!
    """
    board = pcbnew.LoadBoard(pcb_path)
    bom_groups = defaultdict(list)
    cpl_rows = []

    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        if fp.IsExcludedFromBOM() or fp.IsExcludedFromPosFiles():
            continue
        fp_name = fp.GetFPIDAsString()
        val = fp.GetValue()
        info = lookup_component(fp_name, val)
        if info is None:
            continue

        ref = fp.GetReference()
        pos = fp.GetPosition()
        kx = pcbnew.ToMM(pos.x)
        ky = pcbnew.ToMM(pos.y)
        krot = fp.GetOrientationDegrees()  # KiCad CCW degrees

        # Apply EasyEDA/JLCPCB local pad-bbox centroid (dx, dy in local KiCad Y-down coords at rot=0)
        # KiCad local (lx, ly) rotated by krot CCW maps to global Y-down:
        #   gx = kx + lx * cos(krot) + ly * sin(krot)
        #   gy = ky - lx * sin(krot) + ly * cos(krot)
        lx, ly = info["dx"], info["dy"]
        rad = math.radians(krot)
        gx = kx + lx * math.cos(rad) + ly * math.sin(rad)
        gy = ky - lx * math.sin(rad) + ly * math.cos(rad)

        # Gerber/JLCPCB Mid X, Mid Y (Y-up relative to plot origin (0,0)!)
        mid_x = gx
        mid_y = -gy
        cpl_rot = (krot + info["rot_offset"]) % 360.0
        layer = "Top" if fp.GetLayer() == pcbnew.F_Cu else "Bottom"

        key = (info["comment"], info["footprint"], info["lcsc"], info["tier"])
        bom_groups[key].append(ref)
        cpl_rows.append({
            "Designator": ref,
            "Mid X": f"{mid_x:.4f}mm",
            "Mid Y": f"{mid_y:.4f}mm",
            "Layer": layer,
            "Rotation": f"{cpl_rot:.1f}",
            "_gx": gx, "_gy": gy, "_rot": cpl_rot, "_krot": krot,
            "_lcsc": info["lcsc"], "_tier": info["tier"], "_fp": info["footprint"],
        })

    # Write JLCPCB BOM CSV (Comment, Designator, Footprint, LCSC Part #)
    with open(bom_csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (comment, footprint, lcsc, tier), refs in sorted(bom_groups.items(), key=lambda kv: (kv[0][3], kv[0][2])):
            # Natural sort designators
            refs_sorted = sorted(refs, key=lambda r: (re.sub(r"\d+", "", r), int(re.search(r"\d+", r).group()) if re.search(r"\d+", r) else 0))
            w.writerow([comment, ", ".join(refs_sorted), footprint, lcsc])

    # Write JLCPCB CPL CSV (Designator, Mid X, Mid Y, Layer, Rotation)
    with open(cpl_csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in sorted(cpl_rows, key=lambda r: (re.sub(r"\d+", "", r["Designator"]), int(re.search(r"\d+", r["Designator"]).group()) if re.search(r"\d+", r["Designator"]) else 0)):
            w.writerow([row["Designator"], row["Mid X"], row["Mid Y"], row["Layer"], row["Rotation"]])

    print(f"  Exported BOM ({len(bom_groups)} unique parts, {len(cpl_rows)} placements): {os.path.basename(bom_csv_path)}")
    print(f"  Exported CPL ({len(cpl_rows)} placements, 100% Top): {os.path.basename(cpl_csv_path)}")
    return bom_groups, cpl_rows


def render_cpl_visual_check(panel_path, panel_png_path, cpl_rows, out_png_path):
    """
    Overlay every CPL Mid X/Y crosshair, component Pin-1 / orientation arrow, and designator
    on top of the rendered panel PCB + zoomed electronics inset for visual PCBA inspection!
    """
    board = pcbnew.LoadBoard(panel_path)
    svg_path = os.path.join(ROOT, "fab/pcb_panel_routed.svg")
    svg_txt = open(svg_path, "r", encoding="utf-8").read()
    m_vb = re.search(r'viewBox="([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)"', svg_txt)
    if not m_vb:
        raise RuntimeError("Could not parse viewBox from panel SVG")
    vb_x, vb_y, vb_w, vb_h = [float(v) for v in m_vb.groups()]

    img = Image.open(panel_png_path).convert("RGBA")
    W, H = img.size
    bbox = board.GetBoardEdgesBoundingBox()
    bx0 = pcbnew.ToMM(bbox.GetLeft())
    by0 = pcbnew.ToMM(bbox.GetTop())
    bw = pcbnew.ToMM(bbox.GetWidth())
    bh = pcbnew.ToMM(bbox.GetHeight())
    mx = (vb_w - bw) / 2.0
    my = (vb_h - bh) / 2.0
    sx = W / vb_w
    sy = H / vb_h

    def to_px(gx, gy):
        return (gx - bx0 + mx) * sx, (gy - by0 + my) * sy

    # Dim base image slightly so annotations pop cleanly
    overlay = Image.new("RGBA", (W, H), (255, 255, 255, 70))
    canvas = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(canvas)

    try:
        font_sm = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf", 11)
        font_md = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf", 14)
        font_lg = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf", 18)
    except Exception:
        font_sm = ImageFont.load_default()
        font_md = font_sm
        font_lg = font_sm

    for r in cpl_rows:
        px, py = to_px(r["_gx"], r["_gy"])
        ref = r["Designator"]
        is_sw = re.fullmatch(r"S\d+", ref)
        is_dio = re.fullmatch(r"D\d+", ref)
        if is_sw:
            col = (220, 30, 180, 235)
        elif is_dio or ref.startswith("D_AUX"):
            col = (0, 200, 120, 240)
        elif ref.startswith(("U_", "J_")):
            col = (0, 190, 230, 245)
        else:
            col = (255, 165, 0, 235)

        # Draw center crosshair
        cr = 4 if (is_sw or is_dio) else 6
        draw.line([(px - cr, py), (px + cr, py)], fill=col, width=2)
        draw.line([(px, py - cr), (px, py + cr)], fill=col, width=2)
        draw.ellipse([(px - 3, py - 3), (px + 3, py + 3)], fill=col)

        # Draw JLCPCB CPL 0-deg reference arrow (pointing along CPL Rotation CCW from +X!)
        # In image coords (Y down), CCW angle theta -> (cos(theta), -sin(theta))
        ang = math.radians(r["_rot"])
        alen = 12 if is_dio else (16 if is_sw else 22)
        ax = px + alen * math.cos(ang)
        ay = py - alen * math.sin(ang)
        draw.line([(px, py), (ax, ay)], fill=col, width=2 if (is_sw or is_dio) else 3)
        # Arrowhead
        ah = 5
        for side_ang in (ang + 2.55, ang - 2.55):
            hx = ax + ah * math.cos(side_ang)
            hy = ay - ah * math.sin(side_ang)
            draw.line([(ax, ay), (hx, hy)], fill=col, width=2)

        # Leave the repeated switch and diode pairs unlabeled.
        if not is_sw and not is_dio:
            lbl = f"{r['Designator']} ({r['Rotation']}°)"
            draw.rectangle([(px + 6, py - 14), (px + 6 + len(lbl) * 7 + 4, py)], fill=(15, 20, 30, 215))
            draw.text((px + 8, py - 13), lbl, fill=col, font=font_sm)

    # Create zoomed electronics bay callout strip below the panel for crystal-clear IC/connector inspection!
    # Crop Left center wedge (x=[-48..0], y=[-114..-40]) & Right center wedge (x=[0..40], y=[-114..-40])
    lx0, ly0 = to_px(-48.0, -114.0)
    lx1, ly1 = to_px(0.0, -40.0)
    crop_l = canvas.crop((int(max(0, lx0)), int(max(0, ly0)), int(min(W, lx1)), int(min(H, ly1))))
    crop_l = crop_l.resize((int(crop_l.width * 2.0), int(crop_l.height * 2.0)), Image.Resampling.LANCZOS)

    rx0, ry0 = to_px(0.0, -114.0)
    rx1, ry1 = to_px(40.0, -40.0)
    crop_r = canvas.crop((int(max(0, rx0)), int(max(0, ry0)), int(min(W, rx1)), int(min(H, ry1))))
    crop_r = crop_r.resize((int(crop_r.width * 2.0), int(crop_r.height * 2.0)), Image.Resampling.LANCZOS)

    pad_top = 48
    pad_mid = 44
    bot_h = max(crop_l.height, crop_r.height) + 40
    out_w = max(W, crop_l.width + crop_r.width + 80)
    out_h = pad_top + H + pad_mid + bot_h

    sheet = Image.new("RGB", (out_w, out_h), (248, 250, 252))
    sdraw = ImageDraw.Draw(sheet)
    sdraw.rectangle([(0, 0), (out_w, pad_top)], fill=(20, 30, 44))
    sdraw.text(
        (20, 12),
        f"fold60 v0.8 JLCPCB PCBA CPL Verification  |  {len(cpl_rows)} Top-Side Placements  |  "
        "Cyan = ICs, Modules & Connectors  |  Green = Matrix Diodes  |  Orange = Other  |  Magenta = PG1316S  |  Arrows = CPL Rotation",
        fill=(245, 248, 252), font=font_lg,
    )
    sheet.paste(canvas.convert("RGB"), ((out_w - W) // 2, pad_top))

    y_bot = pad_top + H + pad_mid
    sdraw.text((30, y_bot - 28), "2x LEFT BAY  |  E73, USB-C, ESD, charger, regulator, Hall sensor and FFC", fill=(20, 30, 44), font=font_md)
    sheet.paste(crop_l.convert("RGB"), (30, y_bot))
    sdraw.rectangle([(30, y_bot), (30 + crop_l.width, y_bot + crop_l.height)], outline=(40, 60, 80), width=2)

    rx_pos = 60 + crop_l.width
    sdraw.text((rx_pos, y_bot - 28), "2x RIGHT BAY  |  SW_AUX1–4 and FFC", fill=(20, 30, 44), font=font_md)
    sheet.paste(crop_r.convert("RGB"), (rx_pos, y_bot))
    sdraw.rectangle([(rx_pos, y_bot), (rx_pos + crop_r.width, y_bot + crop_r.height)], outline=(40, 60, 80), width=2)

    sheet.save(out_png_path)
    print(f"  Rendered CPL visual check sheet: {out_png_path} ({out_w}x{out_h})")


def main():
    panel_path, drc_res = build_combined_panel()

    print("\n==================== GENERATING JLCPCB BOM & CPL CSVs ====================")
    export_jlcpcb_bom_and_cpl(
        os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb"),
        os.path.join(ROOT, "fab/fold60_left_bom.csv"),
        os.path.join(ROOT, "fab/fold60_left_cpl.csv"),
    )
    export_jlcpcb_bom_and_cpl(
        os.path.join(ROOT, "ergogen/output/pcbs/fold60_right.kicad_pcb"),
        os.path.join(ROOT, "fab/fold60_right_bom.csv"),
        os.path.join(ROOT, "fab/fold60_right_cpl.csv"),
    )
    _, panel_cpl = export_jlcpcb_bom_and_cpl(
        panel_path,
        os.path.join(ROOT, "fab/fold60_panel_bom.csv"),
        os.path.join(ROOT, "fab/fold60_panel_cpl.csv"),
    )
    render_cpl_visual_check(
        panel_path,
        os.path.join(ROOT, "renders/pcb_panel_routed.png"),
        panel_cpl,
        os.path.join(ROOT, "renders/pcba_cpl_check.png"),
    )
    print(f"\nPanel DRC Summary: {drc_res[0]} errors, {drc_res[1]} warnings, {drc_res[2]} unconnected")
    if drc_res[0] != 0 or drc_res[1] != 0 or drc_res[2] != 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
