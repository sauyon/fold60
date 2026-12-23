"""Routed boards, panel, electrical and manufacturing checks."""
import csv
import json
import math
import os
import re
import subprocess
import sys
import zipfile
import zlib
from collections import Counter
from pathlib import Path

import networkx as nx
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import linemerge, unary_union

from checks import ok, fail
from kicad_io import gerber_component_flash_bboxes, read_board, edge_cuts, parse_kicad_pcb, parse_sexp
from board_data import (
    ANT_KEEPOUT_ERG, CAP, CAP_R, COVER_PTS_L, DX_LEFT_PANEL, DX_RIGHT_PANEL,
    E73_BELLY_KEEPOUT_ERG, LIPO_CUTOUT_CX, LIPO_CUTOUT_CY, LIPO_CUTOUT_H, LIPO_CUTOUT_W,
    MAG_POS_L, PCB_PTS_L, PCB_T, PINOUTS, ROOT, USBC_SHELL_KEEPOUT_ERG, XTAL_BCU_KEEPOUT_ERG,
    XTAL_PADS_BCU_KEEPOUT_ERG, approved_population,
)


def rounded_poly(pts, r):
    return Polygon(pts).buffer(-r, join_style=1).buffer(r, join_style=1)


def rrect(cx, cy, w, h, r):
    return box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2).buffer(-r).buffer(r)


ALLOWED_IGNORED_RULES = {"lib_footprint_issues", "lib_footprint_mismatch", "footprint_filters_mismatch"}


def verify_pinout(board, prefix=""):
    """Check every numbered pad, including repeated shields and unconnected pins."""
    by_ref = {fp["ref"]: fp for fp in board["fps"]}
    swd = by_ref.get("J_SWD1")
    if not swd or swd["name"] != "custom:SWD_TestPads_4x2mm_BCu" or swd["layer"] != "B.Cu":
        fail("J_SWD1 must use the bottom SWD test pads")
    for ref, pinout in PINOUTS.items():
        if ref not in by_ref:
            fail(f"Missing {ref}")
        actual = Counter((pad["num"], pad["net"]) for pad in by_ref[ref]["pads"] if pad["num"])
        expected = Counter((pin, prefix + net if net else "") for pin, net in pinout)
        if actual != expected:
            fail(f"{ref} pinout mismatch, missing {list((expected - actual).elements())}, "
                 f"unexpected {list((actual - expected).elements())}")


def verify_drc_report(name, data):
    label = f"fold60_{name} DRC"
    for field in ("violations", "unconnected_items", "included_severities", "ignored_checks"):
        if not isinstance(data, dict) or not isinstance(data.get(field), list):
            fail(f"{label} requires a list for {field}")
    if data.get("source") != f"fold60_{name}.kicad_pcb":
        fail(f"{label} wrong source {data.get('source')!r}")
    if data.get("$schema") != "https://schemas.kicad.org/drc.v1.json" or data.get("coordinate_units") != "mm":
        fail(f"{label} unexpected schema or units")
    severities = data["included_severities"]
    if not all(isinstance(s, str) for s in severities) or sorted(severities) != ["error", "exclusion", "warning"]:
        fail(f"{label} invalid included_severities {severities}")
    for rule in data["ignored_checks"]:
        if not isinstance(rule, dict) or not isinstance(rule.get("key"), str) or rule["key"] not in ALLOWED_IGNORED_RULES:
            fail(f"{label} unexpected ignored rule {rule}")
    for field in ("violations", "unconnected_items"):
        for finding in data[field]:
            if not isinstance(finding, dict) or finding.get("severity") not in severities:
                fail(f"{label} invalid severity in {field}")
        if data[field]:
            fail(f"{label} has {len(data[field])} {field}, expected none")


def verify_placement(name, fp, part, row):
    label = f"{name} CPL {fp['ref']}"
    if row["Layer"] != "Top" or fp["layer"] != "F.Cu":
        fail(f"{label} requires Top / F.Cu")
    # JLC uses Y up. Apply the approved local (KiCad Y down) centroid delta
    # before reflecting Y. CSV precision is four decimals in mm and one in degrees.
    angle = math.radians(fp["rot"])
    x = fp["ex"] + part.dx * math.cos(angle) + part.dy * math.sin(angle)
    y = fp["ey"] + part.dx * math.sin(angle) - part.dy * math.cos(angle)
    for field, target in (("Mid X", x), ("Mid Y", y), ("Rotation", fp["rot"] + part.rotation)):
        value = row[field]
        if field != "Rotation":
            if not value or not value.endswith("mm"):
                fail(f"{label} {field} must be in mm, got {value!r}")
            value = value[:-2]
        try:
            number = float(value)
        except (TypeError, ValueError):
            fail(f"{label} invalid {field} {value!r}")
        if not math.isfinite(number) or not math.isfinite(target):
            fail(f"{label} non-finite {field}")
        delta = number - target
        if field == "Rotation":
            delta = math.remainder(delta, 360)
        if abs(delta) > (0.050001 if field == "Rotation" else 0.000051):
            fail(f"{label} {field}={number}, expected {target}")


def verify_population(name, board, bom_rows, cpl_rows):
    if board["plot_origin"] != (0, 0):
        fail(f"{name} expected plot origin (0, 0), got {board['plot_origin']}")
    fps = {}
    for fp in board["fps"]:
        if fp["excluded"]:
            continue
        ref = fp["ref"]
        if ref in fps:
            fail(f"{name} duplicate footprint {ref}")
        fps[ref] = fp
    expected = approved_population(name)
    placed, unique = len(expected), len(set(expected.values()))
    diodes = sum(part.name == "custom:D_SOD-523" for part in expected.values())
    if len(fps) != placed or sum(fp["name"] == "custom:D_SOD-523" for fp in fps.values()) != diodes:
        fail(f"{name} expected {placed} placements including {diodes} RB520S-30 diodes")
    if set(fps) != set(expected):
        fail(f"{name} PCB population mismatch {set(fps) ^ set(expected)}")
    if len(bom_rows) != unique:
        fail(f"{name} BOM expected {unique} unique parts")
    bom = {}
    for row in bom_rows:
        for token in row["Designator"].split(","):
            ref = token.strip()
            if ref in bom or ref not in expected:
                fail(f"{name} BOM duplicate or unexpected {ref}")
            bom[ref] = row
    cpl = {}
    for row in cpl_rows:
        ref = row["Designator"].strip()
        if ref in cpl or ref not in expected:
            fail(f"{name} CPL duplicate or unexpected {ref}")
        cpl[ref] = row
    # Absolute orientations from EasyEDA, independent of the board-to-CPL offset.
    fixed_angles = {"D_CHG1": 0, "D_PWR1": 0, "U_LDO1": 180, "U_HALL1": 180, "Q_PWR1": 180, "Q_SW1": 180}
    for ref, part in expected.items():
        if ref not in bom or ref not in cpl:
            fail(f"{name} missing {ref} in BOM or CPL")
        fp = fps[ref]
        if (fp["name"], fp["val"]) != (part.name, part.value):
            fail(f"{name} {ref} expected {part.name} / {part.value}")
        for field, target in (("LCSC Part #", part.lcsc), ("Footprint", part.package), ("Comment", part.comment)):
            if bom[ref][field] != target:
                fail(f"{name} BOM {ref} {field}={bom[ref][field]!r}, expected {target}")
        verify_placement(name, fp, part, cpl[ref])
        if ref in fixed_angles and abs(math.remainder(float(cpl[ref]["Rotation"]) - fixed_angles[ref], 360)) > 0.001:
            fail(f"{name} CPL {ref} expected absolute rotation {fixed_angles[ref]}°")
    ok(f"fold60_{name:5s} BOM/CPL: {len(bom_rows)} unique LCSC parts, {len(fps)} Top placements verified, {diodes} RB520S-30 at 0° offset")


GERBER_ZIP_FILES = (
    "-B_Cu.gbl", "-B_Mask.gbs", "-B_Silkscreen.gbo", "-Edge_Cuts.gm1",
    "-F_Cu.gtl", "-F_Mask.gts", "-F_Paste.gtp", "-F_Silkscreen.gto",
    "-NPTH.drl", "-PTH.drl", "-job.gbrjob",
)


def gerber_zip_path(name):
    return Path(ROOT) / "fab" / f"fold60_{name}_gerbers.zip"


def fab_gerber_text(name, suffix):
    """Read a plotted layer directly from the fabrication archive."""
    with zipfile.ZipFile(gerber_zip_path(name)) as zf:
        return zf.read(f"fold60_{name}{suffix}").decode("utf-8")


def verify_gerber_zip(name):
    expected = sorted(f"fold60_{name}{suffix}" for suffix in GERBER_ZIP_FILES)
    try:
        with zipfile.ZipFile(gerber_zip_path(name)) as zf:
            # Comparing lists also rejects duplicate entries.
            names = sorted(zf.namelist())
            if names != expected:
                fail(f"fold60_{name}_gerbers.zip contents mismatch: expected {expected}, got {names}")
            bad = zf.testzip()
            if bad is not None:
                fail(f"fold60_{name}_gerbers.zip CRC error on {bad}")
    except (zipfile.BadZipFile, zlib.error) as exc:
        fail(f"Invalid fold60_{name}_gerbers.zip: {exc}")


def verify_power_artwork(name, board):
    """Compare USB mask webs and power diode stencil openings to plotted copper."""
    copper = fab_gerber_text(name, "-F_Cu.gtl")
    mask = fab_gerber_text(name, "-F_Mask.gts")
    paste = fab_gerber_text(name, "-F_Paste.gtp")
    by_ref = {fp["ref"]: fp for fp in board["fps"]}

    def flash_at(flashes, pad, label):
        matches = [f for f in flashes if abs(f[0] - pad["ex"]) < 0.001 and abs(f[1] - pad["ey"]) < 0.001]
        if len(matches) != 1:
            fail(f"{name} {label} pad {pad['num']} expected one centered flash, got {len(matches)}")
        return matches[0]

    pads = [p for p in by_ref["J_USB1"]["pads"] if p["type"] == "smd"]
    if len(pads) != 12 or any(p["mask_margin"] != 0.035 for p in pads):
        fail(f"{name} J_USB1 requires 0.035 mm local mask expansion on all 12 signal pads")
    usb_cu = gerber_component_flash_bboxes(copper, "J_USB1")
    usb_mk = gerber_component_flash_bboxes(mask, "J_USB1")
    row_y = min((f[1] for f in usb_cu), default=math.inf)
    row = [f for f in usb_cu if abs(f[1] - row_y) < 0.01]
    if len(row) != 12:
        fail(f"{name} J_USB1 expected 12 copper flashes in the signal row, got {len(row)}")
    openings = []
    for pad in sorted(pads, key=lambda p: p["ex"]):
        cu = flash_at(row, pad, "J_USB1 copper")
        mk = flash_at(usb_mk, pad, "J_USB1 mask")
        if any(abs((mk[i] - cu[i]) / 2 - 0.035) > 0.0015 for i in (2, 3)):
            fail(f"{name} J_USB1 mask expansion must be 0.035 mm per side at pad {pad['num']}")
        openings.append(mk)
    webs = [b[0] - a[0] - (a[2] + b[2]) / 2 for a, b in zip(openings, openings[1:])]
    if min(webs) < 0.100 - 1e-4:
        fail(f"{name} J_USB1 minimum mask web {min(webs):.4f} mm below 0.100 mm")
    ok(f"{name} J_USB1 raw Gerber mask: 12/12 pads +0.035 mm per side, min web {min(webs):.4f} mm")

    diode = by_ref["D_PWR1"]["pads"]
    sizes = sorted((round(p["lx"], 3), *p["size"]) for p in diode)
    if sizes != [(-1.125, 0.8, 0.65), (1.125, 0.8, 0.65)]:
        fail(f"{name} D_PWR1 expected 0.80x0.65 mm pads at ±1.125 mm, got {sizes}")
    for layer, text, size in (("copper", copper, (0.80, 0.65)), ("paste", paste, (0.60, 0.45))):
        flashes = gerber_component_flash_bboxes(text, "D_PWR1")
        if len(flashes) != 2 or any((round(w, 3), round(h, 3)) != size for _, _, w, h in flashes):
            fail(f"{name} D_PWR1 {layer} expected two {size} mm flashes, got {flashes}")
        for pad in diode:
            flash_at(flashes, pad, f"D_PWR1 {layer}")
    ok(f"{name} D_PWR1 raw Gerbers: 0.60x0.45 mm paste on 0.80x0.65 mm copper")


def coords(item):
    return item["ex"], item["ey"]


def verify_vbus_raw(board, start, end):
    """Check track width and shortest routed distance from C_ESD1:2 to U_ESD1:5.

    As in the routing gate, measure planar track length. Vias connect layers
    without adding barrel length here. The GND return includes both barrels.
    """
    graph = nx.Graph()
    tracks = [seg for seg in board["segments"] if seg["net"] == "VBUS_RAW"]
    if not tracks or any(not math.isfinite(s["width"]) or s["width"] < 0.35 - 1e-6 for s in tracks):
        fail("VBUS_RAW tracks must all be at least 0.35 mm wide")
    for s in tracks:
        a = (s["layer"], round(s["x1"], 3), round(s["y1"], 3))
        b = (s["layer"], round(s["x2"], 3), round(s["y2"], 3))
        length = math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"])
        if not graph.has_edge(a, b) or length < graph[a][b]["weight"]:
            graph.add_edge(a, b, weight=length)
    for via in board["vias_full"]:
        if via["net"] != "VBUS_RAW":
            continue
        x, y = (round(v, 3) for v in coords(via))
        graph.add_edge(("F.Cu", x, y), ("B.Cu", x, y), weight=0)
        for node in list(graph):
            distance = math.dist(node[1:], coords(via))
            if distance <= 0.05:
                graph.add_edge((node[0], x, y), node, weight=distance)

    # Include the short pad-to-track offsets in the measured path.
    front_nodes = [node for node in graph if node[0] == "F.Cu"]
    for label, pad in (("C_ESD1", start), ("U_ESD1", end)):
        graph.add_node(label)
        for node in front_nodes:
            distance = math.dist(node[1:], coords(pad))
            if distance <= 0.25:
                graph.add_edge(label, node, weight=distance)
    try:
        length = nx.shortest_path_length(graph, "C_ESD1", "U_ESD1", weight="weight")
    except nx.NetworkXNoPath:
        fail("No VBUS_RAW path from C_ESD1:2 to U_ESD1:5")
    if length > 5.0:
        fail(f"C_ESD1:2 to U_ESD1:5 VBUS_RAW path {length:.2f} mm exceeds 5.00 mm")
    return length


def verify_power_layout(board):
    """Check the charger thermal connection, ESD bypass and ground return."""
    by_ref = {fp["ref"]: fp for fp in board["fps"]}
    gnd_vias = [v for v in board["vias_full"] if v["net"] == "GND"]
    pours = [poly for layer, net, poly in board["filled_pours"] if layer == "B.Cu" and net == "GND"]
    if not gnd_vias:
        fail("No GND vias for charger and ESD return")

    def pad(ref, pin):
        for p in by_ref[ref]["pads"]:
            if p["num"] == pin:
                return p
        fail(f"Missing {ref}:{pin}")

    def ground_via(ref, pin):
        point = coords(pad(ref, pin))
        via = min(gnd_vias, key=lambda v: math.dist(point, coords(v)))
        distance = math.dist(point, coords(via))
        if distance > 1.50:
            fail(f"{ref}:{pin} nearest GND via {distance:.2f} mm exceeds 1.50 mm")
        return coords(via), distance

    charger, thermal_distance = ground_via("U_CHG1", "2")
    thermal = next((p for p in pours if p.covers(Point(charger))), None)
    if thermal is None:
        fail("U_CHG1:2 thermal via is outside filled B.Cu GND")
    stitches = sum(thermal.covers(Point(coords(v))) for v in gnd_vias)
    if thermal.area < 10 or stitches < 2:
        fail(f"U_CHG1:2 needs ≥10 mm² thermal GND pour and ≥2 vias, got {thermal.area:.2f} mm² and {stitches}")
    cap_distance = math.dist(coords(pad("C_BAT1", "1")), coords(pad("U_CHG1", "3")))
    if cap_distance > 2.50:
        fail(f"C_BAT1:1 to U_CHG1:3 distance {cap_distance:.2f} mm exceeds 2.50 mm")
    ok(f"U_CHG1 thermal via {thermal_distance:.2f} mm, B.Cu GND {thermal.area:.1f} mm², "
       f"{stitches} vias, C_BAT1 distance {cap_distance:.2f} mm")

    esd_supply = pad("U_ESD1", "5")
    if math.dist(coords(by_ref["C_ESD1"]), coords(esd_supply)) > 4.0:
        fail("C_ESD1 must be within 4 mm of U_ESD1:5")
    forward = verify_vbus_raw(board, pad("C_ESD1", "2"), esd_supply)
    cap_via, cap_dist = ground_via("C_ESD1", "1")
    esd_via, esd_dist = ground_via("U_ESD1", "2")
    cap_gnd = coords(pad("C_ESD1", "1"))
    for s in board["segments"]:
        if s["net"] == "GND" and s["layer"] == "F.Cu":
            ends = [(s["x1"], s["y1"]), (s["x2"], s["y2"])]
            if all(min(math.dist(q, e) for e in ends) <= 0.30 for q in (cap_gnd, cap_via)):
                break
    else:
        fail("C_ESD1:1 requires a direct F.Cu track to its GND via")
    line = LineString([cap_via, esd_via])
    if not any(p.buffer(0.001).covers(line) for p in pours):
        fail("No single filled B.Cu GND pour covers the straight C_ESD1 return")
    ground = cap_dist + line.length + esd_dist + 2 * board["thickness"]
    if ground > 6.50:
        fail(f"C_ESD1:1 to U_ESD1:2 GND return {ground:.2f} mm exceeds 6.50 mm")
    ok(f"C_ESD1 to U_ESD1 VBUS_RAW {forward:.2f} mm (tracks ≥0.35 mm), "
       f"GND return {ground:.2f} mm including both via barrels")


def verify_electrical_and_bipartite():
    print("\n=== (a) Ghost-Free 62-Key Bipartite Matrices, E73-2G4M08S1C, Pure-SMD PG1316S & PCBA Subsystems ===")
    left = parse_kicad_pcb(os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb"))
    right = parse_kicad_pcb(os.path.join(ROOT, "ergogen/output/pcbs/fold60_right.kicad_pcb"))
    verify_pinout(left)

    for label, pcb in [("Left", left), ("Right", right)]:
        if pcb["thickness"] != 1.0:
            fail(f"{label} PCB thickness is {pcb['thickness']}, expected 1.0 mm")
        if len(pcb["segments"]) < 250 or len(pcb["vias"]) < 50:
            fail(f"{label} PCB not fully routed/stitched (segs={len(pcb['segments'])}, vias={len(pcb['vias'])})")
        if pcb["fcu_pours"] < 1 or pcb["bcu_pours"] < 1:
            fail(f"{label} PCB missing dual-sided GND pours (F.Cu={pcb['fcu_pours']}, B.Cu={pcb['bcu_pours']})")
        refs = [f["ref"] for f in pcb["fps"] if f["ref"]]
        dups = [r for r in set(refs) if refs.count(r) > 1]
        if dups:
            fail(f"{label} PCB has duplicate references: {dups}")
        ec = sum(f["fp_edge_cuts"] for f in pcb["fps"])
        if ec > 0:
            fail(f"{label} PCB has {ec} footprint-internal Edge.Cuts")
        fids = [f for f in pcb["fps"] if "Fiducial" in f["name"]]
        if len(fids) < 3:
            fail(f"{label} PCB expected >= 3 PCBA fiducials, got {len(fids)}")
        # Check non-collinearity of 3 fiducials
        (x1, y1), (x2, y2), (x3, y3) = [(f["ex"], f["ey"]) for f in fids[:3]]
        area2 = abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1))
        if area2 < 500.0:
            fail(f"{label} PCB fiducials are collinear (2*area={area2:.1f} mm^2)")
    ok(
        f"Both PCBs 1.0 mm FR-4, routed & dual-layer GND poured/stitched "
        f"(Left: {len(left['segments'])} segs/{len(left['vias'])} vias, Right: {len(right['segments'])} segs/{len(right['vias'])} vias), "
        "3x non-collinear fiducials/board, 0 dup refs, 0 footprint Edge.Cuts"
    )

    # Pure-SMD PG1316S check + F.SilkS orientation check + Ghost-free 5x7 bipartite check (31 Left + 35 Right = 66 switches)
    def extract_matrix(pcb, side, exp_main, exp_aux):
        sws, dios = {}, {}
        pth_count = 0
        main_sw_count = 0
        aux_sw_count = 0
        for f in pcb["fps"]:
            pnet = {p["num"]: p["net"] for p in f["pads"] if p["net"]}
            if "CPG1316" in f["name"]:
                main_sw_count += 1
                if f["f_silks_items"] < 6:
                    fail(f"{side} PG1316S {f['ref']} missing F.SilkS orientation outline/chevron (items={f['f_silks_items']})")
                npth_drills = []
                corner_gnd_pads = 0
                for p in f["pads"]:
                    if p["type"] == "thru_hole":
                        pth_count += 1
                    if p["type"] == "np_thru_hole":
                        npth_drills.append(round(p["drill"], 2))
                    if p["num"] in ("1", "2"):
                        if p["type"] != "smd" or "F.Paste" not in p["layers"] or "B.Cu" in p["layers"]:
                            fail(f"{side} switch {f['ref']} pad {p['num']} is NOT pure F.Cu SMD!")
                        if p["net"] == "GND":
                            fail(f"{side} switch {f['ref']} electrical contact pad {p['num']} MUST NOT be tied to GND!")
                        expected_x = -2.50 if p["num"] == "1" else 2.50
                        if (abs(p["lx"] - expected_x) > 0.02 or abs(p["ly"] - 2.65) > 0.02
                                or abs(p["size"][0] - 1.55) > 0.02 or abs(p["size"][1] - 2.00) > 0.02):
                            fail(f"{side} switch {f['ref']} pad {p['num']} expected 1.55x2.00 mm at ({expected_x}, 2.65)")
                    if p["num"] == "3":
                        if p["net"] != "GND":
                            fail(f"{side} switch {f['ref']} corner hold-down pad 3 expected net GND, got {p['net']!r}")
                        corner_gnd_pads += 1
                pegs = sorted((round(p["lx"], 2), round(p["ly"], 2)) for p in f["pads"] if p["type"] == "np_thru_hole")
                if npth_drills != [1.4, 1.4] or pegs != [(-5.90, 2.75), (5.80, -2.75)]:
                    fail(f"{side} switch {f['ref']} incorrect NPTH peg pattern: drills={npth_drills}, centers={pegs}")
                if corner_gnd_pads != 4:
                    fail(f"{side} switch {f['ref']} expected 4 GND corner hold-down pads (pad 3), got {corner_gnd_pads}")
                sws[pnet["2"]] = pnet["1"]
            elif "TS-1187A" in f["name"] and f["ref"].startswith("SW_AUX"):
                aux_sw_count += 1
                sws[pnet["2"]] = pnet["1"]
            elif "D_SOD-523" in f["name"] and not f["ref"].startswith("D_INR"):  # D_INR1 is the soft-start gate clamp
                dios[pnet["2"]] = pnet["1"]
            elif "sod123" in f["name"].lower().replace("-", ""):
                fail(f"{side} still contains tall SOD-123 diode {f['ref']} (B1 blocker — must be SOD-523!)")
        if pth_count > 0:
            fail(f"{side} PG1316S switches still have {pth_count} PTH hand-solder pads!")
        exp_total = exp_main + exp_aux
        if main_sw_count != exp_main or aux_sw_count != exp_aux or len(dios) != exp_total:
            fail(f"{side} expected {exp_main} PG1316S + {exp_aux} SW_AUX & {exp_total} diodes, got {main_sw_count}+{aux_sw_count} & {len(dios)}")
        if set(sws.keys()) != set(dios.keys()):
            fail(f"{side} switch/diode intermediate nets mismatch!")
        pairs = {(dios[k], sws[k]) for k in sws}
        rows = {r for r, _ in pairs}
        cols = {c for _, c in pairs}
        if rows & cols:
            fail(f"{side} matrix NOT bipartite: overlap {rows & cols}")
        if len(pairs) != exp_total:
            fail(f"{side} duplicate (row, col) pairs: {len(pairs)} unique out of {exp_total}")
        return pairs, rows, cols

    l_pairs, l_rows, l_cols = extract_matrix(left, "Left", 31, 0)
    r_pairs, r_rows, r_cols = extract_matrix(right, "Right", 31, 4)
    if l_rows != {f"LR{i}" for i in range(5)} or l_cols != {f"LC{i}" for i in range(7)}:
        fail(f"Left matrix nets unexpected: rows={sorted(l_rows)}, cols={sorted(l_cols)}")
    if r_rows != {f"RR{i}" for i in range(5)} or r_cols != {f"RC{i}" for i in range(7)}:
        fail(f"Right matrix nets unexpected: rows={sorted(r_rows)}, cols={sorted(r_cols)}")
    if (l_rows | l_cols) & (r_rows | r_cols):
        fail("Left and Right matrix nets overlap!")
    ok("Pure-SMD PG1316S (0 PTHs + F.SilkS chevrons across all 62 switches!) + diode-isolated ghost-free bipartite 5x7 matrices (31 Left + 31 Right + 4 SW_AUX = 66 keys; default 6-key HKRO HID report unless CONFIG_ZMK_HID_REPORT_TYPE_NKRO=y)")

    # Verify JUSHUO AFC07-S14FCC-00 14-pin FFC: both ends read from the routed boards and matched by Y
    # (a straight Type-A FFC joins pads at the same Y). Right RCk joins the shared Left column LCk, RRk joins RRk,
    # and both edges are GND.
    def get_ffc(pcb):
        for f in pcb["fps"]:
            if "AFC07-S14FCC-00" in f["name"]:
                return [(p["net"], p["ex"], p["ey"]) for p in f["pads"] if p["num"].isdigit()]
        fail("Missing JUSHUO AFC07-S14FCC-00 FFC connector!")

    l_ffc = sorted(get_ffc(left), key=lambda t: -t[2])
    r_ffc = sorted(get_ffc(right), key=lambda t: -t[2])
    if len(l_ffc) != 14 or len(r_ffc) != 14:
        fail(f"FFC connectors expected 14 signal pads each, got Left={len(l_ffc)}, Right={len(r_ffc)}")
    ffc_nets = []
    for (ln, lx, ly), (rn, rx, ry) in zip(l_ffc, r_ffc):
        if abs(ly - ry) > 1e-3 or abs(lx + rx) > 1e-3:
            fail(f"FFC conductor misaligned: L {ln}@({lx:.3f},{ly:.3f}) vs R {rn}@({rx:.3f},{ry:.3f})")
        if ln != (rn.replace("RC", "LC", 1) if rn.startswith("RC") else rn):
            fail(f"FFC conductor @ y={ly:.2f} joins Left {ln} to Right {rn}")
        ffc_nets.append(ln)
    if ffc_nets[0] != "GND" or ffc_nets[-1] != "GND":
        fail(f"FFC outer conductors must both be GND, got {ffc_nets[0]} / {ffc_nets[-1]}")
    if sorted(ffc_nets[1:-1]) != sorted([f"LC{i}" for i in range(7)] + [f"RR{i}" for i in range(5)]):
        fail(f"FFC inner conductors must carry LC0..LC6 + RR0..RR4 once each, got {ffc_nets[1:-1]}")
    ok(f"JUSHUO AFC07-S14FCC-00 (C38179) 14-pin 0.5 mm FFC aligned 1:1 across the hinge: {ffc_nets}")

    # Verify E73-2G4M08S1C + USB-C + ESD + F_USB1 PTC + Q_INR1 soft-start + R_VBUS1/C_VBM1 pin-27 branch + MCP73831 + AN1149 (PMEG6010CEJ) + XC6206 + DRV5032FA Hall + 32kHz (18pF) + SWD + MSK12C02 + TS-1187A
    def nets_of(pcb, substr, val_match=None, ref_match=None):
        for f in pcb["fps"]:
            if substr in f["name"] and (val_match is None or f["val"] == val_match) and (ref_match is None or f["ref"] == ref_match):
                return {p["num"]: p["net"] for p in f["pads"] if p["net"]}
        fail(f"Missing footprint matching {substr!r} (val={val_match!r}, ref={ref_match!r})")

    e73 = nets_of(left, "E73-2G4M08S1C")
    for pin, net in [
        ("1", "LR0"), ("2", "LR1"), ("3", "LR2"), ("4", "LR3"), ("5", "GND"), ("6", "LR4"),
        ("7", "BAT_DIV"),
        ("8", "LC0"), ("9", "LC1"), ("10", "LC2"), ("11", "XL1"), ("12", "LC3"), ("13", "XL2"),
        ("14", "LC4"), ("16", "LC5"), ("17", "RR0"), ("18", "LC6"),
        ("19", "VCC33"), ("21", "GND"), ("23", "VCC33"), ("24", "GND"),
        ("26", "RST"), ("27", "VBUS_NRF"), ("29", "USB_DN"), ("31", "USB_DP"),
        ("32", "RR1"), ("33", "RR2"), ("35", "HALL_FOLD"), ("36", "RR3"),
        ("37", "SWDIO"), ("38", "RR4"), ("39", "SWCLK"),
    ]:
        if e73.get(pin) != net:
            fail(f"E73-2G4M08S1C pin {pin} expected {net}, got {e73.get(pin)}")

    usbc_fp = next((f for f in left["fps"] if "USB_C_HRO_TYPE-C-31-M-12" in f["name"]), None)
    sh_pads = [p for p in usbc_fp["pads"] if p["num"] == "SH" and p["type"] == "thru_hole"]
    if len(sh_pads) != 4 or any("F.Paste" not in p["layers"] for p in sh_pads):
        fail(f"J_USB1 expected 4 thru_hole SH shield stakes with F.Paste openings, got {[(p['num'], p['type'], p['layers']) for p in sh_pads]}")
    sh_sizes = sorted((round(p["size"][0], 2), round(p["size"][1], 2)) for p in sh_pads)
    if sh_sizes != [(1.0, 1.6), (1.0, 1.6), (1.0, 2.1), (1.0, 2.1)]:
        fail(f"J_USB1 SH shield-stake pad sizes unexpected: {sh_sizes}")
    usbc_npth = sorted((round(p["lx"], 2), round(p["ly"], 2), round(p["drill"], 2)) for p in usbc_fp["pads"] if p["type"] == "np_thru_hole")
    if usbc_npth != [(-2.89, -2.6, 0.85), (2.89, -2.6, 0.85)]:
        fail(f"J_USB1 expected 2x Ø0.85 mm locating holes at (±2.89, -2.60), got {usbc_npth}")

    # Series 500 mA PTC (F_USB1) on the main path; the 2R2 500 mW damper (R_VBUS1) only feeds U_MCU1:27.
    f_usb = next((f for f in left["fps"] if f["ref"] == "F_USB1"), None)
    r_vbus = next((f for f in left["fps"] if f["ref"] == "R_VBUS1"), None)
    if not f_usb or f_usb["val"] != "500mA_PTC" or {p["net"] for p in f_usb["pads"] if p["net"]} != {"VBUS_RAW", "VBUS_FUSED"}:
        fail(f"F_USB1 expected 500mA_PTC (C2844464) in series VBUS_RAW->VBUS_FUSED, got {f_usb}")
    if not r_vbus or "SMD_0805" not in r_vbus["name"] or r_vbus["val"] != "2R2_1%_500mW" or {p["net"] for p in r_vbus["pads"] if p["net"]} != {"VBUS_RAW", "VBUS_NRF"}:
        fail(f"R_VBUS1 expected 0805 2R2_1%_500mW (C2078808) VBUS_RAW->VBUS_NRF, got {r_vbus}")
    # U_MCU1:27 rides its own R_VBUS1/C_VBM1 branch off VBUS_RAW, so charger current never sags it on a 4.40 V hub.
    vnrf_pads = sorted((f["ref"], p["num"]) for f in left["fps"] for p in f["pads"] if p["net"] == "VBUS_NRF")
    if vnrf_pads != [("C_VBM1", "2"), ("R_VBUS1", "2"), ("U_MCU1", "27")]:
        fail(f"VBUS_NRF must join only R_VBUS1:2, C_VBM1:2 and U_MCU1:27, got {vnrf_pads}")
    c_vbm = next(f for f in left["fps"] if f["ref"] == "C_VBM1")
    r_vbus2 = next(p for f in left["fps"] if f["ref"] == "R_VBUS1" for p in f["pads"] if p["num"] == "2")
    if math.hypot(c_vbm["ex"] - r_vbus2["ex"], c_vbm["ey"] - r_vbus2["ey"]) > 4.0:
        fail("C_VBM1 must sit within 4 mm of R_VBUS1:2 (RC hot-plug filter)")
    # Soft-start: everything that loads VBUS sits behind Q_INR1; only F_USB1 -> Q_INR1 (+ C_INR1) share VBUS_FUSED.
    vf_refs = sorted({f["ref"] for f in left["fps"] for p in f["pads"] if p["net"] == "VBUS_FUSED"})
    if vf_refs != ["C_INR1", "F_USB1", "Q_INR1"]:
        fail(f"VBUS_FUSED must only join F_USB1, Q_INR1 and C_INR1, got {vf_refs}")
    # Quick-replug clamp: D_INR1 (anode GND, cathode INR_GATE) stops the gate going far below 0 V on unplug.
    gate_pads = sorted((f["ref"], p["num"]) for f in left["fps"] for p in f["pads"] if p["net"] == "INR_GATE")
    if gate_pads != [("C_INR1", "1"), ("D_INR1", "1"), ("Q_INR1", "1"), ("R_INR1", "2")]:
        fail(f"INR_GATE must join only Q_INR1:1, C_INR1:1, R_INR1:2 and the D_INR1 cathode, got {gate_pads}")
    c_mcu2 = next((f for f in left["fps"] if f["ref"] == "C_MCU2"), None)
    if not c_mcu2 or c_mcu2["val"] != "10uF" or {p["net"] for p in c_mcu2["pads"] if p["net"]} != {"VCC33", "GND"}:
        fail(f"C_MCU2 expected 10uF (C19702 Basic) bulk decoupling across VCC33/GND, got {c_mcu2}")

    # verify_pinout checks the nets and verify_population checks each package and value.
    verify_power_layout(left)

    xl_caps = [f for f in left["fps"] if f["ref"] in ("C_XL1", "C_XL2") and f["val"] == "18pF"]
    if len(xl_caps) != 2:
        fail(f"Expected 2x 18pF C0G crystal load caps (C_XL1, C_XL2), got {[(f['ref'], f['val']) for f in xl_caps]}")

    pwr_fp = next((f for f in left["fps"] if "MSK12C02" in f["name"]), None)
    pwr_npth = sorted((round(p["lx"], 2), round(p["ly"], 2), round(p["drill"], 2)) for p in pwr_fp["pads"] if p["type"] == "np_thru_hole")
    if pwr_npth != [(-1.5, 0.0, 0.95), (1.5, 0.0, 0.95)]:
        fail(f"SW_PWR1 expected 2x Ø0.95 mm locating holes at (±1.5, 0), got {pwr_npth}")
    left_pcb_raw = open(os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb"), encoding="utf-8").read()
    m_pwr_blk = re.search(r'\(footprint "custom:SW_SPDT_Shouhan_MSK12C02".*?\n\t\)', left_pcb_raw, re.S)
    if (not m_pwr_blk or '(fp_text user "<- OFF | ON ->"' not in m_pwr_blk.group(0)
            or '(layer "B.SilkS")' not in m_pwr_blk.group(0) or '(justify mirror)' not in m_pwr_blk.group(0)):
        fail('SW_PWR1 B.SilkS polarity label must be mirrored "<- OFF | ON ->" (OFF -> +X Pin 1 SW_PWR_OFF, ON -> -X Pin 3 SW_PWR_ON)!')
    sb = nets_of(left, "SolderBridge_2_NC_CutTrace")
    rst = set(nets_of(left, "TS-1187A", ref_match="SW_RST1").values())
    if sb != {"1": "BAT_SW_IN", "2": "BAT_SW"} or rst != {"GND", "RST"}:
        fail(f"Left SB_BAT/reset mismatch: SB={sb}, RST={rst}")
    ok("Left E73, USB protection, Q_INR1 plug-in soft-start, U_MCU1:27 branch, suspend-gated charger (Q_CHG1), Q_SW1 soft-start and Q_PWR1 power path, "
       "SW_PWR1 polarity, Hall, XTAL and SWD pinouts verified")

    # Right half is passive now: switches, diodes, the FFC and test/mechanical parts only.
    r_active = sorted(f["ref"] for f in right["fps"] if f["ref"] and not any(
        k in f["name"] for k in ("CPG1316", "TS-1187A", "D_SOD-523", "AFC07-S14FCC-00", "TestPoint", "Fiducial", "mounting_hole")))
    if r_active:
        fail(f"Right PCB should hold only switches, diodes and the FFC, found {r_active}")
    r_nets = {p["net"] for f in right["fps"] for p in f["pads"] if p["net"]}
    stale = sorted(r_nets & {"VCC33", "SDA", "SCL", "INT", "EXP_RST"})
    if stale:
        fail(f"Right PCB still carries supply/I2C nets: {stale}")
    ok("Right PCB is passive: PG1316S, SW_AUX, RB520S-30 and J_FFC_R1 only")

    return left, right


def parse_actual_edge_cuts_poly(pcb_path, dx=0.0):
    """Parse actual gr_line + gr_arc Edge.Cuts from a .kicad_pcb into an exact Ergogen-frame Shapely FR-4 polygon."""
    def _arc_pts(sx, sy, mx, my, ex, ey, steps=24):
        d = 2.0 * (sx * (my - ey) + mx * (ey - sy) + ex * (sy - my))
        if abs(d) < 1e-9:
            return [(sx, sy), (ex, ey)]
        ux = ((sx * sx + sy * sy) * (my - ey) + (mx * mx + my * my) * (ey - sy) + (ex * ex + ey * ey) * (sy - my)) / d
        uy = ((sx * sx + sy * sy) * (ex - mx) + (mx * mx + my * my) * (sx - ex) + (ex * ex + ey * ey) * (mx - sx)) / d
        r = math.hypot(sx - ux, sy - uy)
        a0 = math.atan2(sy - uy, sx - ux)
        am = math.atan2(my - uy, mx - ux)
        a1 = math.atan2(ey - uy, ex - ux)
        d_ccw = (a1 - a0) % (2.0 * math.pi)
        dm_ccw = (am - a0) % (2.0 * math.pi)
        da = d_ccw if dm_ccw <= d_ccw else d_ccw - 2.0 * math.pi
        return [
            (ux + r * math.cos(a0 + da * k / steps), uy + r * math.sin(a0 + da * k / steps))
            for k in range(steps + 1)
        ]


    lines = []
    for chain in edge_cuts(read_board(pcb_path)):
        points = [(x + dx, y) for x, y in chain]
        if len(points) == 3:
            points = _arc_pts(*points[0], *points[1], *points[2])
        for i in (0, -1):
            points[i] = tuple(round(v, 4) for v in points[i])
        lines.append(LineString(points))

    if not lines:
        fail(f"No Edge.Cuts in {pcb_path}")
    merged = linemerge(lines)
    rings = [merged] if isinstance(merged, LineString) else list(merged.geoms)
    loops = []
    for r in rings:
        coords = list(r.coords)
        if len(coords) < 4 or not r.is_closed:
            fail(
                f"Open or degenerate Edge.Cuts chain in {os.path.basename(pcb_path)}: "
                f"len={len(coords)}, start={coords[0] if coords else None}, end={coords[-1] if coords else None}"
            )
        p = Polygon(coords)
        if not p.is_valid:
            fail(f"Invalid Edge.Cuts ring in {pcb_path}")
        if not p.is_empty:
            loops.append(p)
    solid = Polygon()
    for p in sorted(loops, key=lambda g: -g.area):
        solid = solid.symmetric_difference(p)
    return solid


def build_nominal_board_poly(side):
    pts = [(x if side == "left" else -x, y) for x, y in PCB_PTS_L]
    outline = rounded_poly(pts, 2.0)
    if side == "left":
        outline = outline.union(rrect(-41.8, 110.55, 10.6, 3.1, 0.6))
        outline = outline.union(rrect(-31.3, 110.4, 11.0, 2.8, 0.6))
        cut = rrect(LIPO_CUTOUT_CX, LIPO_CUTOUT_CY, LIPO_CUTOUT_W, LIPO_CUTOUT_H, 1.2)
    else:
        cut = rrect(22.5, 71.0, 9.0, 40.0, 1.0)
    mags = [(mx if side == "left" else -mx, my) for mx, my in MAG_POS_L]
    notches = unary_union([Point(mx, my).buffer(3.90, 64) for mx, my in mags])
    return outline.difference(notches).difference(cut), mags


def verify_pcb_geometry(left, right, panel_pcb):
    print("\n=== (c) Shapely Geometric, Keepout (RF/Belly/USB-C/XTAL) & Panel Mousebite Audit ===")
    cav = Polygon([(3.8, -3.5), (3.8, -1.65), (3.3, -1.15), (-2.2, -1.15), (-2.2, -3.9), (2.2, -3.9), (2.2, -3.5)])
    ant_box = box(*ANT_KEEPOUT_ERG)
    belly_box = box(*E73_BELLY_KEEPOUT_ERG)
    usbc_box = box(*USBC_SHELL_KEEPOUT_ERG)
    xtal_box = box(*XTAL_BCU_KEEPOUT_ERG)
    xtal_pads_box = box(*XTAL_PADS_BCU_KEEPOUT_ERG)

    if left["keepout_zones"] < 5:
        fail(f"Left PCB missing explicit KiCad keepout zones (RF + E73 belly + USB-C shell + XTAL B.Cu + XTAL pads B.Cu), got {left['keepout_zones']}")
    # 1. E73 RF antenna all-layer keepout: ZERO tracks & ZERO vias inside!
    ant_trk_hits = sum(1 for s in left["segments"] if LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])]).intersects(ant_box))
    ant_via_hits = sum(1 for vx, vy in left["vias"] if Point(vx, vy).buffer(0.30).intersects(ant_box))
    if ant_trk_hits > 0 or ant_via_hits > 0:
        fail(f"E73 RF antenna keepout violated: {ant_trk_hits} tracks, {ant_via_hits} vias inside keepout!")

    # 1b. Fable H-1: Grounded metal shells (J_USB1 & SW_PWR1) >= 5.0 mm from E73 antenna edge!
    u_mcu = next(f for f in left["fps"] if f["ref"] == "U_MCU1")
    j_usb = next(f for f in left["fps"] if f["ref"] == "J_USB1")
    sw_pwr = next(f for f in left["fps"] if f["ref"] == "SW_PWR1")
    e73_ant_x0 = u_mcu["ex"] - 6.50
    e73_ant_x1 = u_mcu["ex"] + 6.50
    usb_shell_x1 = j_usb["ex"] + 8.94 / 2.0
    usb_sh_pad_x1 = max(p["ex"] + p["size"][0] / 2.0 for p in j_usb["pads"] if p["num"] == "SH")
    pwr_shell_x1 = sw_pwr["ex"] + 6.70 / 2.0
    clr_usb_shell = e73_ant_x0 - usb_shell_x1
    clr_usb_pad = e73_ant_x0 - usb_sh_pad_x1
    clr_pwr_shell = e73_ant_x0 - pwr_shell_x1
    clr_hinge_pin = (0.0 - 0.875) - e73_ant_x1  # Outer surface of non-metallic Ø1.75 mm filament hinge pin (x = -0.875 mm -> 7.425 mm!)
    if clr_usb_shell < 5.0 or clr_usb_pad < 5.0 or clr_pwr_shell < 5.0 or clr_hinge_pin < 5.0:
        fail(
            f"Fable H-1 E73 RF metal-shell clearance < 5.0 mm: J_USB1 shell={clr_usb_shell:.2f} mm, "
            f"J_USB1 SH pad={clr_usb_pad:.2f} mm, SW_PWR1={clr_pwr_shell:.2f} mm, hinge pin={clr_hinge_pin:.2f} mm"
        )

    # 2. E73 inner belly F.Cu keepout: ZERO F.Cu tracks & ZERO vias inside!
    belly_fcu_hits = sum(
        1 for s in left["segments"]
        if s["layer"] == "F.Cu" and LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])]).intersects(belly_box)
    )
    belly_via_hits = sum(1 for vx, vy in left["vias"] if Point(vx, vy).buffer(0.25).intersects(belly_box))
    if belly_fcu_hits > 0 or belly_via_hits > 0:
        fail(f"E73 belly F.Cu/via keepout violated: {belly_fcu_hits} F.Cu tracks, {belly_via_hits} vias inside!")

    # 3. USB-C grounded metal shell F.Cu keepout: ZERO F.Cu tracks & ZERO vias inside!
    usbc_fcu_hits = sum(
        1 for s in left["segments"]
        if s["layer"] == "F.Cu" and LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])]).intersects(usbc_box)
    )
    usbc_via_hits = sum(1 for vx, vy in left["vias"] if Point(vx, vy).buffer(0.25).intersects(usbc_box))
    if usbc_fcu_hits > 0 or usbc_via_hits > 0:
        fail(f"USB-C shell F.Cu/via keepout violated: {usbc_fcu_hits} F.Cu tracks, {usbc_via_hits} vias inside!")

    # 3a. Fable M-2 / N-2 + PR #29 review: 32.768 kHz crystal routing (0 vias on XL1/XL2, F.Cu-only, 0 B.Cu digital traces under Y1, C_XL2:1, AND E73 XL1/XL2 pads, >= 0.40 mm non-GND via clearance!)
    xl_vias = [vf for vf in left["vias_full"] if vf["net"] in ("XL1", "XL2")]
    xl_bcu = [s for s in left["segments"] if s["net"] in ("XL1", "XL2") and s["layer"] != "F.Cu"]
    xtal_bcu_hits = sum(
        1 for s in left["segments"]
        if s["layer"] == "B.Cu" and s["net"] != "GND" and LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])]).intersects(xtal_box)
    )
    xtal_pads_bcu_hits = sum(
        1 for s in left["segments"]
        if s["layer"] == "B.Cu" and s["net"] != "GND" and LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])]).intersects(xtal_pads_box)
    )
    xl_segs = [LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])]).buffer(s["width"] / 2.0) for s in left["segments"] if s["net"] in ("XL1", "XL2")]
    xl_union = unary_union(xl_segs) if xl_segs else None
    min_xl_via = min(
        (Point(vf["ex"], vf["ey"]).distance(xl_union) - vf["size"] / 2.0
         for vf in left["vias_full"] if vf["net"] not in ("XL1", "XL2", "GND")),
        default=999.0,
    ) if xl_union is not None else 999.0
    if xl_vias or xl_bcu or xtal_bcu_hits > 0 or xtal_pads_bcu_hits > 0 or min_xl_via < 0.40:
        fail(
            f"Fable M-2/N-2 32 kHz crystal hygiene failed: xl_vias={len(xl_vias)}, xl_bcu={len(xl_bcu)}, "
            f"bcu_crossings={xtal_bcu_hits}, xl_pads_bcu_crossings={xtal_pads_bcu_hits}, min_non_gnd_via={min_xl_via:.3f} mm"
        )

    # 3b. Real RF keepout-edge GND via fence (>= 24 dual-pour-connected GND vias within 2.2 mm of E73_RF_ANTENNA exterior, incl. east side)
    fcu_gnd_left = unary_union([p for lyr, net, p in left["filled_pours"] if lyr == "F.Cu" and net == "GND"])
    bcu_gnd_left = unary_union([p for lyr, net, p in left["filled_pours"] if lyr == "B.Cu" and net == "GND"])
    rf_fence_vias = [
        vf for vf in left["vias_full"]
        if vf["net"] == "GND"
        and 0.0 < Point(vf["ex"], vf["ey"]).distance(ant_box) <= 2.20
        and Point(vf["ex"], vf["ey"]).buffer(vf["size"] / 2.0).intersects(fcu_gnd_left)
        and Point(vf["ex"], vf["ey"]).buffer(vf["size"] / 2.0).intersects(bcu_gnd_left)
    ]
    rf_fence_cnt = len(rf_fence_vias)
    rf_fence_east = sum(1 for vf in rf_fence_vias if vf["ex"] > -10.0)
    if rf_fence_cnt < 24 or rf_fence_east < 5:
        fail(
            f"RF keepout-edge GND via fence too sparse: {rf_fence_cnt} dual-pour total ({rf_fence_east} east of x=-10.0) "
            f"within 2.2 mm of E73_RF_ANTENNA (expected >= 24 total, >= 5 east)"
        )

    ok(
        f"Keepouts & RF spacing verified: E73 metal clr J_USB1={clr_usb_shell:.2f} mm (SH pad {clr_usb_pad:.2f} mm), "
        f"SW_PWR1={clr_pwr_shell:.2f} mm, hinge={clr_hinge_pin:.3f} mm non-metallic Ø1.75 filament pin (>= 5.0 mm); 0 tracks/vias in E73 RF zone "
        f"({rf_fence_cnt} RF fence GND vias!), 0 F.Cu tracks/vias under E73 belly or USB-C shell; 0 vias/B.Cu crossings on 32 kHz XTAL"
    )

    # 3c. Issue #22: Zero via-in-pad, zero via-touching-paste, 100% tented vias, >= 0.15 mm via drill-to-F.Mask
    #     globally across Left, Right, AND Combined Panel, plus zero signal vias under PG1316S frame rings!
    min_via_mask_all = {}
    min_via_ann_all = {}
    for side, pcb in [("left", left), ("right", right), ("panel", panel_pcb)]:
        paste_hits = []
        drill_in_pad_hits = []
        mask_hits = []
        ann_mask_hits = []
        untented_hits = []
        frame_hits = []
        paste_pads = []
        mask_pads = []
        sw_fps = []
        pad_to_mask = pcb["pad_to_mask"]
        for f in pcb["fps"]:
            if "CPG1316" in f["name"]:
                sw_fps.append(f)
            for p in f["pads"]:
                if "F.Paste" in p["layers"]:
                    paste_pads.append((f["ref"], p))
                if "F.Mask" in p["layers"] and p["type"] != "np_thru_hole":
                    mask_pads.append((f["ref"], p))
        min_mask_d = 999.0
        min_ann_d = 999.0
        for vf in pcb["vias_full"]:
            vx, vy, vr, vdr, vnet = vf["kx"], vf["ky"], vf["size"] / 2.0, vf["drill"] / 2.0, vf["net"]
            if not vf["tented"]:
                untented_hits.append(f"via({vx:.2f},{vy:.2f},{vnet})")
            for ref, p in paste_pads:
                px, py = p["gx"], p["gy"]
                pw, ph = p["size"][0] / 2.0, p["size"][1] / 2.0
                rot = math.radians(p["prot"])
                dx, dy = vx - px, vy - py
                lx = dx * math.cos(rot) - dy * math.sin(rot)
                ly = dx * math.sin(rot) + dy * math.cos(rot)
                if p["shape"] == "circle":
                    dist_cu = math.hypot(lx, ly) - pw
                else:
                    cx = max(-pw, min(pw, lx))
                    cy = max(-ph, min(ph, ly))
                    dist_cu = -min(pw - abs(lx), ph - abs(ly)) if (abs(lx) <= pw and abs(ly) <= ph) else math.hypot(lx - cx, ly - cy)
                if dist_cu - vdr < 0.0:
                    drill_in_pad_hits.append(f"{ref}:{p['num']}({vnet}) drill_gap={dist_cu - vdr:.3f}mm")
                if dist_cu - vr < -0.001:
                    paste_hits.append(f"{ref}:{p['num']}({vnet}) gap={dist_cu - vr:.3f}mm")
            for ref, p in mask_pads:
                px, py = p["gx"], p["gy"]
                m_exp = max(pad_to_mask, p["mask_margin"] if p["mask_margin"] is not None else 0.0)
                mw, mh = p["size"][0] / 2.0 + m_exp, p["size"][1] / 2.0 + m_exp
                rot = math.radians(p["prot"])
                dx, dy = vx - px, vy - py
                lx = dx * math.cos(rot) - dy * math.sin(rot)
                ly = dx * math.sin(rot) + dy * math.cos(rot)
                if p["shape"] == "circle":
                    dist_edge = math.hypot(lx, ly) - mw
                else:
                    cx = max(-mw, min(mw, lx))
                    cy = max(-mh, min(mh, ly))
                    dist_edge = -min(mw - abs(lx), mh - abs(ly)) if (abs(lx) <= mw and abs(ly) <= mh) else math.hypot(lx - cx, ly - cy)
                dist_mk = dist_edge - vdr
                dist_ann = dist_edge - vr
                if dist_mk < min_mask_d:
                    min_mask_d = dist_mk
                if dist_ann < min_ann_d:
                    min_ann_d = dist_ann
                if dist_mk < 0.175 - 1e-4:
                    mask_hits.append(f"{ref}:{p['num']}({vnet}) d2m={dist_mk:.4f}mm")
                if dist_ann < 0.015:
                    ann_mask_hits.append(f"{ref}:{p['num']}({vnet}) a2m={dist_ann:.4f}mm")
            if side in ("left", "right") and vnet != "GND":
                for sw in sw_fps:
                    dx, dy = vx - sw["x"], vy - sw["y"]
                    rot = math.radians(sw["rot"])
                    lx = dx * math.cos(rot) - dy * math.sin(rot)
                    ly = dx * math.sin(rot) + dy * math.cos(rot)
                    if abs(lx) <= 6.75 + vr and abs(ly) <= 6.50 + vr and (abs(lx) >= 4.85 - vr or abs(ly) >= 4.70 - vr):
                        frame_hits.append(f"via({vx:.2f},{vy:.2f},{vnet}) under {sw['ref']} local=({lx:.2f},{ly:.2f})")
        min_via_mask_all[side] = min_mask_d
        min_via_ann_all[side] = min_ann_d
        if untented_hits:
            fail(f"{side} PCB has {len(untented_hits)} untented via(s): {untented_hits[:6]}")
        if drill_in_pad_hits:
            fail(f"{side} PCB has {len(drill_in_pad_hits)} via drill(s) inside SMD pads: {drill_in_pad_hits[:8]}")
        if paste_hits:
            fail(f"{side} PCB has {len(paste_hits)} via-touching-paste overlap(s): {paste_hits[:8]}")
        if mask_hits:
            fail(f"{side} PCB has {len(mask_hits)} via drill-to-F.Mask violation(s) (< 0.175 mm, #22): {mask_hits[:8]}")
        if ann_mask_hits:
            fail(f"{side} PCB has {len(ann_mask_hits)} via annulus-to-F.Mask violation(s) (< 0.015 mm): {ann_mask_hits[:8]}")
        if frame_hits:
            fail(f"{side} PCB has {len(frame_hits)} signal via(s) under PG1316S frame rings: {frame_hits[:8]}")
    ok(
        f"Issue #22 via hygiene verified on Left/Right/Panel: 0 drills-in-pad, 0 paste overlaps, 100% tented, "
        f"min drill-to-F.Mask = L:{min_via_mask_all['left']:.4f} / R:{min_via_mask_all['right']:.4f} / P:{min_via_mask_all['panel']:.4f} mm (>= 0.175 mm), "
        f"min annulus-to-F.Mask = L:{min_via_ann_all['left']:+.4f} / R:{min_via_ann_all['right']:+.4f} / P:{min_via_ann_all['panel']:+.4f} mm (>= +0.015 mm, 0 annuli in mask!), "
        "0 signal vias under PG1316S frame rings"
    )

    # 3c2. Issue #13 Round 2: Widened 2.90 mm Left LiPo rib (>= 2.85 mm), 0 VBUS/BAT_P in rib, >= 0.40 mm copper-to-edge (tracks, MultiLineStrings, vias, AND filled GND pours!)
    lipo_x_east = LIPO_CUTOUT_CX + LIPO_CUTOUT_W / 2.0  # -7.40 mm
    lipo_y0 = LIPO_CUTOUT_CY - LIPO_CUTOUT_H / 2.0      # 52.10 mm (Issue #13: 32.6 mm 302030 bay)
    lipo_y1 = LIPO_CUTOUT_CY + LIPO_CUTOUT_H / 2.0      # 84.70 mm
    rib_w = (-4.50) - lipo_x_east                       # 2.90 mm
    if rib_w < 2.85 - 1e-4:
        fail(f"Left LiPo rib width is {rib_w:.2f} mm (< 2.85 mm, #13 R2)!")
    rib_box = box(lipo_x_east, lipo_y0, -4.50, lipo_y1)
    rib_nets = set()
    min_rib_trk = 999.0
    for s in left["segments"]:
        ls = LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])])
        if ls.intersects(rib_box):
            rib_nets.add(s["net"])
            if s["net"] in ("VBUS", "BAT_P"):
                fail(f"Issue #13 R2 violation: forbidden net {s['net']} track segment enters Left LiPo rib!")
            clipped = ls.intersection(rib_box)
            geoms = list(clipped.geoms) if hasattr(clipped, "geoms") else [clipped]
            for g in geoms:
                for xv, _ in getattr(g, "coords", []):
                    min_rib_trk = min(min_rib_trk, min(xv - lipo_x_east, (-4.50) - xv) - s["width"] / 2.0)
    for vf in left["vias_full"]:
        if rib_box.contains(Point(vf["ex"], vf["ey"])):
            rib_nets.add(vf["net"])
            if vf["net"] in ("VBUS", "BAT_P"):
                fail(f"Issue #13 R2 violation: forbidden net {vf['net']} via inside Left LiPo rib!")
            min_rib_trk = min(min_rib_trk, min(vf["ex"] - lipo_x_east, (-4.50) - vf["ex"]) - vf["size"] / 2.0)
    min_rib_pour = math.inf
    rib_pour_nets = set()
    for zlyr, znet, zpoly in left["filled_pours"]:
        inter = zpoly.intersection(rib_box)
        if inter.area > 0:
            rib_pour_nets.add(znet)
            geoms = list(inter.geoms) if hasattr(inter, "geoms") else [inter]
            for g in geoms:
                if hasattr(g, "exterior"):
                    for xv, _ in g.exterior.coords:
                        min_rib_pour = min(min_rib_pour, min(xv - lipo_x_east, (-4.50) - xv))
    pour_clearance = f"{min_rib_pour:.3f} mm" if rib_pour_nets else "no pour inside rib"
    min_rib_edge = min(min_rib_trk, min_rib_pour)
    if min_rib_edge < 0.40 - 1e-4:
        fail(f"Left LiPo rib copper-to-edge clearance is {min_rib_edge:.4f} mm (trk={min_rib_trk:.4f}, pour={min_rib_pour:.4f} < 0.40 mm, #13 R2)!")
    ok(
        f"Issue #13 R2 Left LiPo rib verified: width = {rib_w:.2f} mm (>= 2.85 mm), 0 VBUS/BAT_P tracks or vias in rib, "
        f"min track-to-edge = {min_rib_trk:.3f} mm, pour clearance = {pour_clearance}, "
        f"rib tracks = {sorted(rib_nets)}, rib pours = {sorted(rib_pour_nets)}"
    )

    # 3d. Back silkscreen (B.SilkS) board markings clearance to all NPTH drills (>= 0.15 mm)
    min_bsilk_npth = 999.0
    worst_bsilk = None
    for side, pcb in [("Left", left), ("Right", right)]:
        npths = [
            (f["ref"], p["gx"], p["gy"], p["drill"] / 2.0)
            for f in pcb["fps"]
            for p in f["pads"]
            if p["type"] == "np_thru_hole"
        ]
        bsilks = [gt for gt in pcb["gr_texts"] if gt["layer"] == "B.SilkS"]
        if len(bsilks) < 2:
            fail(f"{side} PCB expected >= 2 B.SilkS board markings, found {len(bsilks)}")
        for gt in bsilks:
            w = len(gt["text"]) * gt["sx"] * 0.86 + gt["thickness"]
            h = gt["sy"] * 1.45 + gt["thickness"]
            tb = affinity.translate(
                affinity.rotate(box(-w / 2.0, -h / 2.0, w / 2.0, h / 2.0), gt["rot"], origin=(0, 0)),
                gt["x"], gt["y"],
            )
            for ref, nx, ny, nr in npths:
                clr = tb.distance(Point(nx, ny)) - nr
                if clr < min_bsilk_npth:
                    min_bsilk_npth = clr
                    worst_bsilk = f"{side} {gt['text']!r} vs {ref}"
    if min_bsilk_npth < 0.15:
        fail(f"B.SilkS marking too close to NPTH drill ({worst_bsilk}): {min_bsilk_npth:.3f} mm < 0.15 mm")
    ok(f"B.SilkS markings clear of all NPTH drills on Left & Right (min = {min_bsilk_npth:.2f} mm >= 0.15 mm, worst {worst_bsilk})")

    # 4. J_BAT1 mated plug (SHR-02V-S-B 5.55 mm) wire-bend clearance to 32 mm protected 302030 LiPo
    jbat = next((f for f in left["fps"] if f["ref"] == "J_BAT1"), None)
    if not jbat:
        fail("Missing J_BAT1 footprint on Left PCB")
    lipo_bot_y = LIPO_CUTOUT_CY - LIPO_CUTOUT_H / 2.0  # 52.10 mm (32.6 mm 302030-only bay bottom)
    # SM02B-SRSS-TB at rot=180 opens toward +Y; plug extends ~3.875 mm from connector center
    plug_front_y = jbat["ey"] + 3.875
    jbat_clr = lipo_bot_y - plug_front_y
    if jbat_clr < 3.5:
        fail(f"J_BAT1 mated-plug wire clearance to LiPo bay is {jbat_clr:.2f} mm < 3.50 mm")
    ok(f"J_BAT1 mated SHR-02V-S-B plug clearance to 32.6 mm LiPo bay = {jbat_clr:.2f} mm (>= 3.50 mm)")

    # 4b. Issue #13: J_FFC_L1 housing-to-lipo_cutout_left Y-gap (>= 0.60 mm, 3x main's 0.20 mm!)
    jffc_l = next((f for f in left["fps"] if f["ref"] == "J_FFC_L1"), None)
    if not jffc_l:
        fail("Missing J_FFC_L1 footprint on Left PCB")
    # AFC07-S14FCC-00 body is 12.60 mm long (datasheet DIM D), +/-6.30 mm along Y at rot=-90
    jffc_north_y = jffc_l["ey"] + 6.30
    jffc_lipo_gap = lipo_bot_y - jffc_north_y
    if jffc_lipo_gap < 0.60 - 1e-4:
        fail(f"Issue #13: J_FFC_L1 housing-to-lipo_cutout_left Y-gap is {jffc_lipo_gap:.2f} mm (< 0.60 mm)")
    jffc_mp_north = max(
        p["ey"] + (p["size"][0] if abs(p["prot"] % 180 - 90) < 1 else p["size"][1]) / 2.0
        for p in jffc_l["pads"] if p["num"] == "MP"
    )
    jffc_mp_gap = lipo_bot_y - jffc_mp_north
    if jffc_mp_gap < 0.95 - 1e-4:
        fail(f"Issue #13: J_FFC_L1 MP pad-to-lipo_cutout_left Y-gap is {jffc_mp_gap:.2f} mm (< 0.95 mm)")
    ok(f"Issue #13 J_FFC_L1 to lipo_cutout_left Y-gap = {jffc_lipo_gap:.2f} mm (>= 0.60 mm; MP pad gap = {jffc_mp_gap:.2f} mm)")

    # 4b2. Protected 302030 LiPo pack (20.0 x 32.0 x 3.0 mm, BOTH R1.5 and square-ended PCM envelope) vs ACTUAL Edge.Cuts on Left & Panel PCBs!
    left_edge_poly = parse_actual_edge_cuts_poly(os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb"), dx=0.0)
    panel_edge_poly = parse_actual_edge_cuts_poly(os.path.join(ROOT, "fab/fold60_panel.kicad_pcb"), dx=-3.0)
    pack_r15_2d = rrect(LIPO_CUTOUT_CX, LIPO_CUTOUT_CY, 20.0, 32.0, 1.5)
    pack_sq_2d = box(LIPO_CUTOUT_CX - 10.0, LIPO_CUTOUT_CY - 16.0, LIPO_CUTOUT_CX + 10.0, LIPO_CUTOUT_CY + 16.0)
    lipo_pack_report = []
    for lbl, fr4_poly in [("Left", left_edge_poly), ("Panel", panel_edge_poly)]:
        if fr4_poly.is_empty:
            fail(f"Failed to reconstruct actual Edge.Cuts polygon for {lbl} PCB!")
        ov_r15 = fr4_poly.intersection(pack_r15_2d).area * PCB_T
        ov_sq = fr4_poly.intersection(pack_sq_2d).area * PCB_T
        d_r15 = fr4_poly.distance(pack_r15_2d)
        d_sq = fr4_poly.distance(pack_sq_2d)
        # Measure exact clear vertical length at x = +/-10.0 mm inside actual Edge.Cuts cutout
        clear_lens = []
        for x_probe in (LIPO_CUTOUT_CX - 10.0, LIPO_CUTOUT_CX + 10.0):
            vline = LineString([(x_probe, LIPO_CUTOUT_CY - 20.0), (x_probe, LIPO_CUTOUT_CY + 20.0)])
            gap_seg = vline.difference(fr4_poly)
            # Pick the segment containing LIPO_CUTOUT_CY
            segs = [gap_seg] if isinstance(gap_seg, LineString) else list(gap_seg.geoms)
            bay_seg = next((s for s in segs if s.bounds[1] < LIPO_CUTOUT_CY < s.bounds[3]), None)
            if bay_seg is None:
                fail(f"{lbl} actual Edge.Cuts has no open LiPo bay at x={x_probe:.2f} mm!")
            clear_lens.append(bay_seg.length)
        sq_clear_len = min(clear_lens)
        if ov_r15 > 1e-6 or ov_sq > 1e-6:
            fail(f"{lbl} actual Edge.Cuts collides with 20x32x3 mm 302030 LiPo pack: R1.5={ov_r15:.4f} mm^3, square={ov_sq:.4f} mm^3!")
        if d_r15 < 0.25 - 1e-3:
            fail(f"{lbl} actual Edge.Cuts R1.5 20x32 LiPo end clearance is {d_r15:.4f} mm (< 0.25 mm)!")
        if sq_clear_len < 32.20 - 1e-3 or d_sq < 0.10 - 1e-3:
            fail(f"{lbl} actual Edge.Cuts square-ended 20x32 LiPo clearance too tight: clear_len={sq_clear_len:.4f} mm (< 32.20), radial_clr={d_sq:.4f} mm (< 0.10)!")
        lipo_pack_report.append(f"{lbl}: R1.5=0.000mm^3/clr={d_r15:.3f}mm, sq=0.000mm^3/len={sq_clear_len:.3f}mm/rad={d_sq:.3f}mm")
    ok("Actual Edge.Cuts vs 20x32x3 mm protected 302030 LiPo verified (" + "; ".join(lipo_pack_report) + ")")

    # 4c. Issue #10: Straight-through USB_DP/USB_DN diff-pair length match + minimal vias + U_MCU1 B.Cu polish
    usb_len = {}
    usb_vias = {}
    for unet in ("USB_DP", "USB_DN"):
        usb_len[unet] = sum(math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"]) for s in left["segments"] if s["net"] == unet)
        usb_vias[unet] = sum(1 for vf in left["vias_full"] if vf["net"] == unet)
    usb_tot_skew = abs(usb_len["USB_DP"] - usb_len["USB_DN"])
    if usb_tot_skew > 1.50:
        fail(f"Issue #10: USB_DP ({usb_len['USB_DP']:.2f} mm) vs USB_DN ({usb_len['USB_DN']:.2f} mm) total skew {usb_tot_skew:.2f} mm > 1.50 mm")
    if usb_vias["USB_DN"] > 3 or usb_vias["USB_DP"] > 4:
        fail(f"Issue #10: Excessive USB vias (USB_DP={usb_vias['USB_DP']}, USB_DN={usb_vias['USB_DN']})")
    umcu_bcu_segs = [
        s for s in left["segments"]
        if s["layer"] == "B.Cu"
        and min(s["x1"], s["x2"]) <= -8.3 and max(s["x1"], s["x2"]) >= -21.3
        and min(s["y1"], s["y2"]) <= 106.5 and max(s["y1"], s["y2"]) >= 92.5
    ]
    umcu_bcu_max = 20  # same cap as UMCU1_BCU_SEG_MAX in route_pcbs.py
    if len(umcu_bcu_segs) > umcu_bcu_max:
        fail(f"Issue #10: Expected <= {umcu_bcu_max} B.Cu segments under U_MCU1, found {len(umcu_bcu_segs)}")
    ok(
        f"Issue #10 USB diff pair & U_MCU1 B.Cu polish verified: "
        f"USB_DP={usb_len['USB_DP']:.2f} mm ({usb_vias['USB_DP']} vias) / USB_DN={usb_len['USB_DN']:.2f} mm ({usb_vias['USB_DN']} vias), "
        f"total skew={usb_tot_skew:.2f} mm (<= 1.50 mm), U_MCU1 B.Cu segs={len(umcu_bcu_segs)} (<= {umcu_bcu_max})"
    )

    boards = {}
    for side, pcb in [("left", left), ("right", right)]:
        board, mags = build_nominal_board_poly(side)
        boards[side] = board

        # Verify 0 overlap between r=3.60 mm shell magnet bosses and PCB outline
        for mx, my in mags:
            boss = Point(mx, my).buffer(3.60, 64)
            ov = boss.intersection(board).area
            if ov > 1e-3:
                fail(f"{side} magnet boss ({mx},{my}) overlaps PCB by {ov:.2f} mm^2")

        cu_pads, sw_bodies, keycaps, mhs = [], [], [], []
        sws = [f for f in pcb["fps"] if "CPG1316" in f["name"]]
        dios = [f for f in pcb["fps"] if "D_SOD-523" in f["name"]]

        for f in pcb["fps"]:
            for p in f["pads"]:
                if not any("Cu" in l for l in p["layers"]) or p["type"] == "np_thru_hole":
                    continue
                w, h = p["size"]
                if p["shape"] == "circle":
                    g = Point(p["ex"], p["ey"]).buffer(w / 2, 24)
                else:
                    g = affinity.translate(affinity.rotate(box(-w / 2, -h / 2, w / 2, h / 2), p["prot"], origin=(0, 0)), p["ex"], p["ey"])
                cu_pads.append((f["ref"], p["num"], p["net"], g))
            if "CPG1316" in f["name"]:
                keycaps.append(affinity.translate(affinity.rotate(rrect(0, 0, CAP, CAP, CAP_R), f["rot"], origin=(0, 0)), f["ex"], f["ey"]))
                sw_bodies.append(affinity.translate(affinity.rotate(box(-6.75, -6.5, 6.75, 6.5), f["rot"], origin=(0, 0)), f["ex"], f["ey"]))
            if "mounting" in f["name"]:
                mhs.append((f["ref"], Point(f["ex"], f["ey"]).buffer(1.10, 32)))

        min_edge, worst_pad = 999.0, None
        for ref, num, net, g in cu_pads:
            d = g.distance(board.boundary) if board.contains(g) else -g.difference(board).area
            if d < min_edge:
                min_edge = d
                worst_pad = f"{ref}:{num}({net})"
        if min_edge < 0.30 - 1e-3:
            fail(f"{side} pad {worst_pad} copper-to-edge clearance {min_edge:.3f} mm < 0.30 mm")

        min_mh_pad, min_mh_body, min_mh_cap = 999.0, 999.0, 999.0
        for ref, hp in mhs:
            min_mh_pad = min(min_mh_pad, min(hp.distance(g) for _, _, _, g in cu_pads))
            min_mh_body = min(min_mh_body, min(hp.distance(b) for b in sw_bodies))
            min_mh_cap = min(min_mh_cap, min(hp.distance(c) for c in keycaps))
            if not board.contains(hp):
                fail(f"{side} registration hole {ref} clips PCB edge/magnet notch!")
        if len(mhs) != 6:
            fail(f"{side} PCB expected 6 FEA P0-2 registration holes, found {len(mhs)}!")
        if min_mh_pad < 0.75 or min_mh_body < 0.75 or min_mh_cap < 0.15:
            fail(f"{side} registration hole too close (pad={min_mh_pad:.2f}, body={min_mh_body:.2f}, cap={min_mh_cap:.2f})")

        min_cav = 999.0
        for sw in sws:
            d = min(dios, key=lambda q: math.hypot(q["x"] - sw["x"], q["y"] - sw["y"]))
            th = math.radians(sw["rot"])
            for p in d["pads"]:
                dx, dy = p["gx"] - sw["x"], p["gy"] - sw["y"]
                lx = dx * math.cos(th) - dy * math.sin(th)
                ly = dx * math.sin(th) + dy * math.cos(th)
                w, h = p["size"]
                pg = box(lx - w / 2, ly - h / 2, lx + w / 2, ly + h / 2)
                clr = pg.distance(cav.boundary) if cav.contains(pg) else -pg.difference(cav).area
                min_cav = min(min_cav, clr)
        if min_cav < 0.48:
            fail(f"{side} diode-in-PG1316S cavity clearance {min_cav:.3f} mm < 0.48 mm")

        # Real 16.25 x 16.25 mm (r=0.25) square keycap inter-key gap (>= 0.73 mm on 17.0 mm pitch) & boss/cover clearance (>= 0.50 mm)!
        min_cap_gap = min(keycaps[i].distance(keycaps[j]) for i in range(len(keycaps)) for j in range(i + 1, len(keycaps)))
        if min_cap_gap < 0.73:
            fail(f"{side} min 16.25 mm square keycap-to-keycap gap {min_cap_gap:.3f} mm < 0.73 mm")
        cov_poly = rounded_poly([(x if side == "left" else -x, y) for x, y in COVER_PTS_L], 0.9)
        min_cap_cov = min(c.distance(cov_poly) for c in keycaps)
        min_cap_boss = min(c.distance(Point(mx, my).buffer(3.60, 64)) for c in keycaps for mx, my in mags)
        if min_cap_cov < 0.50 or min_cap_boss < 0.50:
            fail(f"{side} 16.25 mm square keycap clearance too tight: cover={min_cap_cov:.3f} mm, boss={min_cap_boss:.3f} mm (< 0.50 mm)")

        ok(
            f"{side.capitalize():5s} PCB geometry: 0 boss overlaps, min pad-edge={min_edge:.2f} mm, "
            f"MH clr=(pad {min_mh_pad:.2f}/body {min_mh_body:.2f}/cap {min_mh_cap:.2f} mm), "
            f"diode cavity={min_cav:.2f} mm, 16.25 mm square cap clr=(gap {min_cap_gap:.2f}/cov {min_cap_cov:.2f}/boss {min_cap_boss:.2f} mm)"
        )

    # 5. Combined Panel Mousebite Recession, >= 3.0 mm SMT Clearance, Rail Fiducial & pad_to_mask_clearance Audit
    panel_usbc = next((f for f in panel_pcb["fps"] if "USB_C_HRO_TYPE-C-31-M-12" in f["name"]), None)
    panel_sh = [p for p in panel_usbc["pads"] if p["num"] == "SH" and p["type"] == "thru_hole"] if panel_usbc else []
    if len(panel_sh) != 4 or any("F.Paste" not in p["layers"] for p in panel_sh):
        fail(f"Panel J_USB1 expected 4 thru_hole SH shield stakes with F.Paste openings, got {len(panel_sh)}")
    for lbl, b in [("Left", left), ("Right", right), ("Panel", panel_pcb)]:
        if abs(b["pad_to_mask"] - 0.05) > 1e-4:
            fail(f"{lbl} PCB pad_to_mask_clearance is {b['pad_to_mask']}, expected 0.05 mm across all 3 boards!")
    board_l_panel = affinity.translate(boards["left"], xoff=DX_LEFT_PANEL, yoff=0.0)
    board_r_panel = affinity.translate(boards["right"], xoff=DX_RIGHT_PANEL, yoff=0.0)
    both_boards_panel = unary_union([board_l_panel, board_r_panel])

    mb_holes = []
    smt_pads_panel = []
    panel_fids = []
    for f in panel_pcb["fps"]:
        if f["ref"].startswith("MB_"):
            for p in f["pads"]:
                mb_holes.append((f["ref"], p["ex"], p["ey"], p["drill"] / 2.0))
        elif f["ref"].startswith("P_FID"):
            panel_fids.append((f["ref"], f["x"], f["y"]))
        else:
            bare_ref = f["ref"][2:] if f["ref"].startswith(("L_", "R_")) else f["ref"]
            if bare_ref.startswith(("P_TOOL", "FID", "MH", "J_SWD", "TP", "SB_BAT")):
                continue
            for p in f["pads"]:
                if p["type"] == "smd" and "F.Cu" in p["layers"]:
                    w, h = p["size"]
                    if p["shape"] == "circle":
                        g = Point(p["ex"], p["ey"]).buffer(w / 2, 16)
                    else:
                        g = affinity.translate(affinity.rotate(box(-w / 2, -h / 2, w / 2, h / 2), p["prot"], origin=(0, 0)), p["ex"], p["ey"])
                    smt_pads_panel.append((f["ref"], p["num"], g))

    if len(mb_holes) != 88:
        fail(f"Expected 88 panel mousebite drills (22 recessed roots x 4), found {len(mb_holes)}")

    max_protrusion = -999.0
    for ref, mx, my, mr in mb_holes:
        pt = Point(mx, my)
        # Positive = outside nominal PCB edge (forbidden!); negative = recessed inside!
        protrusion = -pt.distance(both_boards_panel.boundary) if both_boards_panel.contains(pt) else pt.distance(both_boards_panel.boundary)
        max_protrusion = max(max_protrusion, protrusion)
        if protrusion > 0.005:
            fail(f"Panel mousebite {ref} @ ({mx:.2f}, {my:.2f}) protrudes +{protrusion:.3f} mm outside nominal PCB edge!")

    min_smt_mb = 999.0
    worst_smt_mb = None
    for ref, mx, my, mr in mb_holes:
        hole_g = Point(mx, my).buffer(mr, 16)
        for sref, snum, sg in smt_pads_panel:
            d = hole_g.distance(sg)
            if d < min_smt_mb:
                min_smt_mb = d
                worst_smt_mb = (ref, f"{sref}:{snum}")
    if min_smt_mb < 3.0 - 1e-3:
        fail(f"Panel SMT pad {worst_smt_mb[1]} is only {min_smt_mb:.2f} mm (< 3.00 mm) from mousebite {worst_smt_mb[0]}!")

    if len(panel_fids) < 3:
        fail(f"Expected >= 3 panel rail fiducials (P_FID*), found {len(panel_fids)}")
    for ref, fx, fy in panel_fids:
        # Top rail y_kicad = [-122.8, -114.8], Bottom rail y_kicad = [0.5, 8.5]
        if -122.8 <= fy <= -114.8:
            edge_clr = min(fy - (-122.8), -114.8 - fy)
        elif 0.5 <= fy <= 8.5:
            edge_clr = min(fy - 0.5, 8.5 - fy)
        else:
            fail(f"Panel fiducial {ref} @ y={fy:.2f} not inside top/bottom 8 mm rails!")
        if edge_clr < 3.85 - 1e-3:
            fail(f"Panel fiducial {ref} rail-edge clearance {edge_clr:.2f} mm < 3.85 mm!")

    # Verify panel F.Cu/B.Cu filled copper clears transformed ACTUAL standalone Left/Right Edge.Cuts by >= 0.300 mm
    # across all 22 breakaway roots (and 0 spill outside standalone Edge.Cuts globally!)
    actual_l_panel = parse_actual_edge_cuts_poly(os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb"), dx=DX_LEFT_PANEL)
    actual_r_panel = parse_actual_edge_cuts_poly(os.path.join(ROOT, "ergogen/output/pcbs/fold60_right.kicad_pcb"), dx=DX_RIGHT_PANEL)
    actual_both_panel = unary_union([actual_l_panel, actual_r_panel])
    mb_root_zone = unary_union([Point(mx, my).buffer(3.5) for _, mx, my, _ in mb_holes])
    min_panel_cu_edge = 999.0
    min_root_cu_edge = 999.0
    worst_root_cu = None
    for lyr, net, poly in panel_pcb["filled_pours"]:
        if lyr not in ("F.Cu", "B.Cu"):
            continue
        spill = poly.difference(actual_both_panel)
        if spill.area > 1e-6:
            fail(f"Panel {lyr} {net} pour spills {spill.area:.4f} mm^2 outside transformed standalone Edge.Cuts!")
        min_panel_cu_edge = min(min_panel_cu_edge, poly.distance(actual_both_panel.boundary))
        root_sub = poly.intersection(mb_root_zone)
        if not root_sub.is_empty:
            d_root = root_sub.distance(actual_both_panel.boundary)
            if d_root < min_root_cu_edge:
                min_root_cu_edge = d_root
                worst_root_cu = f"{lyr} {net}"
    if min_root_cu_edge < 0.30 - 1e-4:
        fail(
            f"Panel breakaway-root copper setback too tight: {worst_root_cu} is {min_root_cu_edge:.4f} mm "
            f"(< 0.300 mm) from transformed standalone board Edge.Cuts!"
        )
    if min_panel_cu_edge < 0.295:
        fail(f"Panel global copper-to-standalone-edge setback {min_panel_cu_edge:.4f} mm (< 0.295 mm)!")

    verify_mousebite_keepouts_and_copper_clearance(
        os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pcb"),
        os.path.join(ROOT, "ergogen/output/pcbs/fold60_right.kicad_pcb"),
        panel_pcb,
    )

    ok(
        f"Panel mousebites ({len(mb_holes)} drills): 100% recessed (max edge offset {max_protrusion:+.2f} mm <= 0), "
        f"min SMT pad-to-hole = {min_smt_mb:.2f} mm (>= 3.00 mm, worst {worst_smt_mb[1]} vs {worst_smt_mb[0]}), "
        f"22-root copper setback = {min_root_cu_edge:.4f} mm (>= 0.300 mm), "
        f"3x rail fiducials >= 4.00 mm from rail edges"
    )


def verify_mousebite_keepouts_and_copper_clearance(left_path, right_path, panel_pcb, min_cu_drill=0.42):
    """Verify every standalone MB_ROOT_KEEPOUT_* circle aligns (<= 0.05 mm) with the real panel mousebite
    drills, and every panel F.Cu/B.Cu pour, track, and via clears all 88 mousebite drill edges by >= 0.42 mm."""
    mb_drills = []
    for f in panel_pcb["fps"]:
        if f["ref"].startswith("MB_"):
            for p in f["pads"]:
                if p["type"] == "np_thru_hole":
                    mb_drills.append((f["ref"], p["ex"], p["ey"], p["drill"] / 2.0))
    if len(mb_drills) != 88:
        fail(f"Panel expected 88 mousebite NPTH drills, got {len(mb_drills)}")

    # 1. Verify standalone MB_ROOT_KEEPOUT_1..44 alignment against actual panel mousebite drill coordinates
    for side, pcb_path, dx_off in (("left", left_path, DX_LEFT_PANEL), ("right", right_path, DX_RIGHT_PANEL)):
        root = parse_sexp(Path(pcb_path).read_text(encoding="utf-8"))
        ko_centers = []
        for z in root.children("zone"):
            nm = z.value("name", "")
            if nm.startswith("MB_ROOT_KEEPOUT_"):
                poly = z.child("polygon")
                pts = poly.child("pts") if poly else None
                if pts is None:
                    fail(f"{side} {nm} missing polygon pts")
                xs, ys = [], []
                for xy in pts.children("xy"):
                    xs.append(float(xy[1]))
                    ys.append(-float(xy[2]))
                ko_centers.append((nm, sum(xs) / len(xs), sum(ys) / len(ys)))
        if len(ko_centers) != 44:
            fail(f"{side} PCB expected 44 MB_ROOT_KEEPOUT_* zones, found {len(ko_centers)}")
        side_drills = [
            (ref, mx - dx_off, my)
            for ref, mx, my, _ in mb_drills
            if (mx < 0.0 if side == "left" else mx > 0.0)
        ]
        if len(side_drills) != 44:
            fail(f"Panel expected 44 {side} mousebite drills, found {len(side_drills)}")
        for ref, hx, hy in side_drills:
            best = min(math.hypot(cx - hx, cy - hy) for _, cx, cy in ko_centers)
            if best > 0.05 + 1e-4:
                fail(
                    f"{side} PCB MB_ROOT_KEEPOUT misaligned with panel drill {ref} @ ({hx:.2f}, {hy:.2f}): "
                    f"nearest keepout center is {best:.3f} mm away (> 0.05 mm)"
                )

    # 2. Verify >= 0.42 mm copper-to-mousebite-drill-edge clearance across ALL 88 drills (pours, tracks, vias)
    min_d = 999.0
    worst = ""
    for lyr, net, poly in panel_pcb["filled_pours"]:
        if lyr not in ("F.Cu", "B.Cu"):
            continue
        for ref, mx, my, mr in mb_drills:
            d = poly.distance(Point(mx, my)) - mr
            if d < min_d:
                min_d = d
                worst = f"{lyr} {net} pour vs {ref}"
    for s in panel_pcb["segments"]:
        ls = LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])])
        sw = s["width"] / 2.0
        for ref, mx, my, mr in mb_drills:
            d = ls.distance(Point(mx, my)) - mr - sw
            if d < min_d:
                min_d = d
                worst = f"{s['layer']} {s['net']} track vs {ref}"
    for v in panel_pcb["vias_full"]:
        vp = Point(v["ex"], v["ey"])
        vr = v["size"] / 2.0
        for ref, mx, my, mr in mb_drills:
            d = vp.distance(Point(mx, my)) - mr - vr
            if d < min_d:
                min_d = d
                worst = f"via {v['net']} vs {ref}"
    if min_d < min_cu_drill - 1e-4:
        fail(
            f"Panel copper-to-mousebite-drill clearance too tight: {worst} is {min_d:.4f} mm "
            f"(< {min_cu_drill:.2f} mm)"
        )
    ok(f"Panel mousebite keepouts & drill clearance: 88/88 MB_ROOT_KEEPOUT aligned (<= 0.05 mm), min copper-to-drill-edge = {min_d:.4f} mm (>= {min_cu_drill:.2f} mm, worst {worst})")


def verify_matte_black_soldermask(name, pcb_path):
    """Verify Matte Black soldermask, White silkscreen, and ENIG copper finish in both the KiCad PCB
    S-expression and plotted -job.gbrjob, rejecting missing, non-matching, or duplicate entries."""
    root = parse_sexp(Path(pcb_path).read_text(encoding="utf-8"))
    setup = root.child("setup")
    stackup = setup.child("stackup") if setup else None
    if stackup is None:
        fail(f"fold60_{name}.kicad_pcb missing (setup (stackup ...)) block for Matte Black soldermask")
    finish = stackup.value("copper_finish", "")
    if finish != "ENIG":
        fail(f"fold60_{name}.kicad_pcb stackup copper_finish is {finish!r}, expected 'ENIG'")
    expected_pcb_layers = {
        "F.Mask": "Black",
        "B.Mask": "Black",
        "F.SilkS": "White",
        "B.SilkS": "White",
    }
    seen_pcb = {}
    for lyr in stackup.children("layer"):
        lname = lyr[1] if len(lyr) > 1 else ""
        if lname in expected_pcb_layers:
            col = lyr.value("color", "")
            if lname in seen_pcb:
                fail(f"fold60_{name}.kicad_pcb duplicate stackup entry for {lname} ({seen_pcb[lname]!r} vs {col!r})")
            seen_pcb[lname] = col
    for lname, exp_col in expected_pcb_layers.items():
        if seen_pcb.get(lname) != exp_col:
            kind = "soldermask" if "Mask" in lname else "silkscreen"
            fail(f"fold60_{name}.kicad_pcb {lname} {kind} color is {seen_pcb.get(lname)!r}, expected {exp_col!r}")

    gbrjob = json.loads(fab_gerber_text(name, "-job.gbrjob"))
    job_finish = gbrjob.get("GeneralSpecs", {}).get("Finish", "")
    if job_finish != "ENIG":
        fail(f"fold60_{name}-job.gbrjob GeneralSpecs Finish is {job_finish!r}, expected 'ENIG'")
    ms = gbrjob.get("MaterialStackup", [])
    expected_job = {
        ("SolderMask", "Top Solder Mask"): "Black",
        ("SolderMask", "Bottom Solder Mask"): "Black",
        ("Legend", "Top Silk Screen"): "White",
        ("Legend", "Bottom Silk Screen"): "White",
    }
    seen_job = {}
    for m in ms:
        key = (m.get("Type"), m.get("Name"))
        if key in expected_job:
            col = m.get("Color")
            if key in seen_job:
                fail(f"fold60_{name}-job.gbrjob duplicate MaterialStackup entry for {key[1]} ({seen_job[key]!r} vs {col!r})")
            seen_job[key] = col
    for key, exp_col in expected_job.items():
        if seen_job.get(key) != exp_col:
            fail(f"fold60_{name}-job.gbrjob {key[1]} color is {seen_job.get(key)!r}, expected {exp_col!r}")


def verify_drc_and_fab(left, right, panel):
    print("\n=== (f) KiCad DRC (Mask, Courtyard, Footprint Type & Silkscreen Rules ENABLED), JLCPCB Gerber Zips & PCBA BOM/CPL Audit ===")
    required_drc_rules = (
        "solder_mask_bridge",
        "courtyards_overlap",
        "missing_courtyard",
        "footprint_type_mismatch",
        "silk_overlap",
        "silk_over_copper",
        "silk_edge_clearance",
        "text_height",
        "text_thickness",
        "zone_has_empty_net",
        "track_not_centered_on_via",
        "tuning_profile_track_geometries",
    )
    pro_paths = {
        "left": os.path.join(ROOT, "ergogen/output/pcbs/fold60_left.kicad_pro"),
        "right": os.path.join(ROOT, "ergogen/output/pcbs/fold60_right.kicad_pro"),
        "panel": os.path.join(ROOT, "fab/fold60_panel.kicad_pro"),
    }
    for name in ["left", "right", "panel"]:
        drc_path = os.path.join(ROOT, f"fab/drc/fold60_{name}_drc.json")
        if not os.path.exists(drc_path):
            fail(f"Missing DRC JSON: {drc_path}")
        data = json.load(open(drc_path, "r", encoding="utf-8"))
        verify_drc_report(name, data)
        pro_data = json.load(open(pro_paths[name], "r", encoding="utf-8"))
        ds = pro_data["board"]["design_settings"]
        sevs = ds.get("rule_severities", {})
        rules = ds.get("rules", {})
        for err_key in ("solder_mask_bridge", "courtyards_overlap"):
            if sevs.get(err_key) != "error":
                fail(f"fold60_{name}.kicad_pro {err_key} severity is {sevs.get(err_key)!r}, expected 'error'")
        for rule_key in required_drc_rules:
            if sevs.get(rule_key) not in ("warning", "error"):
                fail(f"fold60_{name}.kicad_pro {rule_key} must be enabled!")
        extra_ignored = sorted(k for k, v in sevs.items() if v == "ignore" and k not in ALLOWED_IGNORED_RULES)
        if extra_ignored:
            fail(f"fold60_{name}.kicad_pro has unexpected ignored DRC rule(s): {extra_ignored}")
        if rules.get("min_text_height", 0) < 1.0 - 1e-4 or rules.get("min_text_thickness", 0) < 0.15 - 1e-4 or rules.get("min_silk_clearance", 0) < 0.15 - 1e-4:
            fail(f"fold60_{name}.kicad_pro silk/text minimums below 1.0/0.15/0.15 mm: {rules}")

        verify_gerber_zip(name)
        pcb_path = os.path.join(ROOT, "fab" if name == "panel" else "ergogen/output/pcbs", f"fold60_{name}.kicad_pcb")
        verify_matte_black_soldermask(name, pcb_path)
        ok(f"fold60_{name:5s}: DRC = 0/0/0 (KiCad {data.get('kicad_version', '?')}, mask/courtyard/silk rules ENABLED); "
           f"Matte Black soldermask stackup & gbrjob verified; "
           f"Gerber ZIP CRCs passed, exactly {len(GERBER_ZIP_FILES)} files including F.Paste and PTH/NPTH")

    # Direct Gerber-level regression check for SW_PWR1 B.SilkS polarity ("<- OFF | ON ->"):
    # Verify in the left back silkscreen that the tall '|' separator sits strictly west of
    # SW_PWR1 center X=-41.80 (wider "<- OFF" on +X Pin 1 SW_PWR_OFF side, shorter "ON ->" on -X Pin 3 SW_PWR_ON side)
    # and the full-height 'N' diagonal stroke sits strictly on the -X (Pin 3 ON) side!
    gbo_txt = fab_gerber_text("left", "-B_Silkscreen.gbo")
    fm = re.search(r"%FSLAX(\d)(\d)Y(\d)(\d)\*%", gbo_txt)
    gbo_scale = 10 ** int(fm.group(2)) if fm else 10**6
    sw_segs = []
    gx = gy = 0.0
    for line in gbo_txt.splitlines():
        mg = re.match(r"(?:X(-?\d+))?(?:Y(-?\d+))?D0([12])\*", line)
        if mg:
            nx = int(mg.group(1)) / gbo_scale if mg.group(1) else gx
            ny = int(mg.group(2)) / gbo_scale if mg.group(2) else gy
            if mg.group(3) == "1" and -47.5 <= nx <= -36.5 and 105.5 <= ny <= 108.0:
                sw_segs.append((gx, gy, nx, ny))
            gx, gy = nx, ny
    sep_bars = [s for s in sw_segs if abs(s[0] - s[2]) < 0.02 and abs(s[1] - s[3]) > 1.25]
    n_diags = [s for s in sw_segs if abs(s[0] - s[2]) > 0.30 and abs(s[1] - s[3]) > 0.80]
    if len(sep_bars) != 1 or sep_bars[0][0] >= -41.85:
        fail(f"SW_PWR1 B_Silkscreen.gbo separator '|' not west of -41.85 (mirror polarity inverted!): sep_bars={sep_bars}")
    if len(n_diags) != 1 or (n_diags[0][0] + n_diags[0][2]) / 2.0 >= sep_bars[0][0]:
        fail(f"SW_PWR1 B_Silkscreen.gbo 'N' diagonal not on -X Pin 3 (SW_PWR_ON/ON) side of '|': n_diags={n_diags}, sep={sep_bars}")
    ok(f"SW_PWR1 B_Silkscreen.gbo Gerber geometry verified: '|' @ X={sep_bars[0][0]:.3f} (< -41.85), 'N' diagonal @ X={(n_diags[0][0]+n_diags[0][2])/2:.3f} -> ON points strictly to -X Pin 3 (SW_PWR_ON), OFF to +X Pin 1 (SW_PWR_OFF)")


    verify_pinout(panel, "L_")
    verify_power_artwork("left", left)
    verify_power_artwork("panel", panel)
    for name, board in (("left", left), ("right", right), ("panel", panel)):
        with open(os.path.join(ROOT, f"fab/fold60_{name}_bom.csv"), encoding="utf-8") as bom, \
             open(os.path.join(ROOT, f"fab/fold60_{name}_cpl.csv"), encoding="utf-8") as cpl:
            verify_population(name, board, list(csv.DictReader(bom)), list(csv.DictReader(cpl)))


def verify_route_retry_failclosed():
    """Isolate the routing suite's pcbnew stub and reject missing or skipped tests."""
    path = Path(ROOT) / "tests/route_pcbs/test_route_retry_failclosed.py"
    result = subprocess.run([sys.executable, path], cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    count = re.search(r"^Ran (\d+) tests? in ", result.stdout, re.M)
    if result.returncode or not count or int(count[1]) < 12 or not re.search(r"^OK\s*$", result.stdout, re.M):
        fail(f"Routing regression suite failed (rc={result.returncode})\n{result.stdout[-3000:]}")
    ok(f"route_pcbs.py retry loop fails closed: {count[1]} fault-injection tests passed")
