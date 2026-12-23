"""Negative controls for the release verifier. Mutations stay in memory."""
import csv
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from copy import deepcopy
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np
import trimesh

from checks import VerificationError, assembly, firmware, pcb
from kicad_io import gerber_component_flash_bboxes, parse_kicad_pcb, parse_sexp


class ReaderTests(unittest.TestCase):
    def test_quoted_parentheses(self):
        root = parse_sexp(r'(board (label "unmatched ) \" (pad )") (at -12.4 7))')
        self.assertEqual(root.value("label"), 'unmatched ) " (pad )')
        self.assertEqual(root.child("at")[1:], ["-12.4", "7"])
        self.assertEqual(list(root.children("pad")), [])

    def test_malformed(self):
        for text in ('(pcb (pad 1)', '(pcb))', '(pcb "bad)', '(pcb) (pad)', 'junk', ''):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_sexp(text)

    def test_value_without_atom(self):
        root = parse_sexp("(board (width))")
        with self.assertRaisesRegex(ValueError, r"\(width\) in \(board"):
            root.value("width")
        self.assertEqual(root.value("missing", "x"), "x")

    def via_tenting(self, setup, via):
        text = f"(kicad_pcb (general (thickness 1.6)) (setup {setup}) (via (at 1 2) (size 0.6) (drill 0.3) (layers F.Cu B.Cu) {via}))"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "board.kicad_pcb"
            path.write_text(text, encoding="utf-8")
            return parse_kicad_pcb(path)["vias_full"][0]["tented"]

    def test_via_tenting_fallback(self):
        self.assertTrue(self.via_tenting("(tenting front back)", ""))
        self.assertFalse(self.via_tenting("(tenting)", ""))
        # A via's own tenting wins, and setup need not define one.
        self.assertFalse(self.via_tenting("(tenting front back)", "(tenting (front no) (back no))"))
        self.assertTrue(self.via_tenting("", "(tenting (front yes) (back yes))"))
        with self.assertRaisesRegex(ValueError, "Missing \\(tenting"):
            self.via_tenting("", "")


def read_csv(name, kind):
    with (ROOT / f"fab/fold60_{name}_{kind}.csv").open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def gerber_zip(members):
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for member in members:
            archive.writestr(member, b"test plot")
    return stream.getvalue()


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.boards = {}
        cls.reports = {}
        for name in ("left", "right", "panel"):
            folder = "fab" if name == "panel" else "ergogen/output/pcbs"
            cls.boards[name] = parse_kicad_pcb(ROOT / folder / f"fold60_{name}.kicad_pcb")
            report = ROOT / f"fab/drc/fold60_{name}_drc.json"
            cls.reports[name] = json.loads(report.read_text(encoding="utf-8"))

    def test_baseline(self):
        pcb.verify_pinout(self.boards["left"])
        pcb.verify_pinout(self.boards["panel"], "L_")
        for name, board in self.boards.items():
            pcb.verify_drc_report(name, self.reports[name])
            pcb.verify_gerber_zip(name)
            pcb.verify_population(name, board, read_csv(name, "bom"), read_csv(name, "cpl"))

    def test_reversed_battery(self):
        board = {"fps": deepcopy(self.boards["left"]["fps"])}
        battery = next(fp for fp in board["fps"] if fp["ref"] == "J_BAT1")
        pads = {pad["num"]: pad for pad in battery["pads"]}
        pads["1"]["net"], pads["2"]["net"] = pads["2"]["net"], pads["1"]["net"]
        with self.assertRaisesRegex(VerificationError, "J_BAT1 pinout"):
            pcb.verify_pinout(board)

    def test_reversed_soft_start(self):
        board = {"fps": deepcopy(self.boards["left"]["fps"])}
        switch = next(fp for fp in board["fps"] if fp["ref"] == "Q_SW1")
        pads = {pad["num"]: pad for pad in switch["pads"]}
        pads["2"]["net"], pads["3"]["net"] = pads["3"]["net"], pads["2"]["net"]
        with self.assertRaisesRegex(VerificationError, "Q_SW1 pinout"):
            pcb.verify_pinout(board)

    def test_esd_route(self):
        left = self.boards["left"]
        segments = deepcopy(left["segments"])
        next(s for s in segments if s["net"] == "VBUS_RAW")["width"] = 0.30
        with self.assertRaisesRegex(VerificationError, "VBUS_RAW tracks"):
            pcb.verify_power_layout({**left, "segments": segments})
        segments = [s for s in left["segments"] if s["net"] != "GND"]
        with self.assertRaisesRegex(VerificationError, "direct F.Cu track"):
            pcb.verify_power_layout({**left, "segments": segments})

    def test_gerber_zip_members(self):
        with zipfile.ZipFile(pcb.gerber_zip_path("panel")) as archive:
            names = archive.namelist()
        for members in (names[1:], names + ["fold60_panel-drl_map.gbr"], ["wrong.gtl", *names[1:]]):
            with self.subTest(members=members), patch.object(pcb, "gerber_zip_path", return_value=BytesIO(gerber_zip(members))):
                with self.assertRaisesRegex(VerificationError, "contents mismatch"):
                    pcb.verify_gerber_zip("panel")

    def test_gerber_zip_crc(self):
        with zipfile.ZipFile(pcb.gerber_zip_path("right")) as archive:
            data = gerber_zip(archive.namelist())
        # Change a stored byte without updating the member CRC.
        damaged = data.replace(b"test plot", b"test blot", 1)
        with patch.object(pcb, "gerber_zip_path", return_value=BytesIO(damaged)):
            with self.assertRaisesRegex(VerificationError, "CRC error"):
                pcb.verify_gerber_zip("right")

    def test_oversize_gerber_openings(self):
        for suffix, ref in (("-F_Mask.gts", "J_USB1"), ("-F_Paste.gtp", "D_PWR1")):
            target = pcb.fab_gerber_text("left", suffix)

            def enlarge(text, component):
                flashes = gerber_component_flash_bboxes(text, component)
                if text == target and component == ref:
                    return [(x, y, w + 0.1, h) for x, y, w, h in flashes]
                return flashes

            with self.subTest(ref=ref), patch.object(pcb, "gerber_component_flash_bboxes", enlarge):
                with self.assertRaisesRegex(VerificationError, ref):
                    pcb.verify_power_artwork("left", self.boards["left"])

    def test_obsolete_diode_rotation(self):
        cpl = read_csv("panel", "cpl")
        next(row for row in cpl if row["Designator"] == "D_AUX1")["Rotation"] = "180"
        with self.assertRaisesRegex(VerificationError, "CPL D_AUX1 Rotation"):
            pcb.verify_population("panel", self.boards["panel"], read_csv("panel", "bom"), cpl)

    def test_empty_drc(self):
        with self.assertRaisesRegex(VerificationError, "violations"):
            pcb.verify_drc_report("panel", {})

    def test_drc_schema(self):
        for key, value in (("unconnected_items", {}), ("source", "other.kicad_pcb"),
                           ("included_severities", ["error"]), ("ignored_checks", [{"key": "clearance"}]),
                           ("violations", [{"severity": "unknown"}])):
            with self.subTest(key=key), self.assertRaises(VerificationError):
                pcb.verify_drc_report("panel", {**self.reports["panel"], key: value})

    def test_panel_placement(self):
        for field, value in (("Mid X", "999mm"), ("Mid X", "999"), ("Mid Y", "nanmm"),
                             ("Rotation", "inf"), ("Rotation", "88"), ("Layer", "Bottom")):
            cpl = read_csv("panel", "cpl")
            switch = next(row for row in cpl if row["Designator"] == "S1")
            switch[field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(VerificationError, "CPL S1"):
                pcb.verify_population("panel", self.boards["panel"], read_csv("panel", "bom"), cpl)

    def test_equivalent_rotation(self):
        cpl = read_csv("right", "cpl")
        cpl[0]["Rotation"] = str(float(cpl[0]["Rotation"]) - 360)
        pcb.verify_population("right", self.boards["right"], read_csv("right", "bom"), cpl)

    def test_wrong_switch_part(self):
        for name, board in self.boards.items():
            bom = read_csv(name, "bom")
            switch = next(row for row in bom if row["LCSC Part #"] == "C48887637")
            switch["LCSC Part #"] = "C1234"
            with self.subTest(name=name), self.assertRaisesRegex(VerificationError, f"{name} BOM S1 .*C1234"):
                pcb.verify_population(name, board, bom, read_csv(name, "cpl"))

    def test_duplicate_designator(self):
        bom = read_csv("right", "bom")
        bom[0]["Designator"] += ", " + bom[0]["Designator"]
        with self.assertRaisesRegex(VerificationError, "duplicate"):
            pcb.verify_population("right", self.boards["right"], bom, read_csv("right", "cpl"))

    def test_matte_black_soldermask_catches_green(self):
        for name in ("left", "right", "panel"):
            pcb_path = ROOT / ("fab" if name == "panel" else "ergogen/output/pcbs") / f"fold60_{name}.kicad_pcb"
            pcb.verify_matte_black_soldermask(name, pcb_path)

        left_path = ROOT / "ergogen/output/pcbs/fold60_left.kicad_pcb"
        base_txt = left_path.read_text(encoding="utf-8")
        # 1. Mutating F.Mask color from Black to Green in the KiCad PCB must fail.
        with tempfile.TemporaryDirectory() as td:
            mut = Path(td) / "fold60_left.kicad_pcb"
            mut.write_text(base_txt.replace('(color "Black")', '(color "Green")', 1), encoding="utf-8")
            with self.assertRaisesRegex(VerificationError, "F\\.Mask soldermask color"):
                pcb.verify_matte_black_soldermask("left", mut)

            # 2. Mutating F.SilkS from White to Black must fail.
            mut.write_text(base_txt.replace('(color "White")', '(color "Black")', 1), encoding="utf-8")
            with self.assertRaisesRegex(VerificationError, "silkscreen color"):
                pcb.verify_matte_black_soldermask("left", mut)

            # 3. Mutating copper_finish from ENIG to HASL must fail.
            mut.write_text(base_txt.replace('(copper_finish "ENIG")', '(copper_finish "HASL")', 1), encoding="utf-8")
            with self.assertRaisesRegex(VerificationError, "copper_finish"):
                pcb.verify_matte_black_soldermask("left", mut)

            # 4. Duplicate conflicting F.Mask entry in stackup must fail.
            dup_txt = base_txt.replace(
                '(layer "F.Mask"',
                '(layer "F.Mask" (type "Top Solder Mask") (color "Green"))\n\t\t(layer "F.Mask"',
                1,
            )
            self.assertNotEqual(dup_txt, base_txt)
            mut.write_text(dup_txt, encoding="utf-8")
            with self.assertRaisesRegex(VerificationError, "duplicate stackup entry for F\\.Mask"):
                pcb.verify_matte_black_soldermask("left", mut)

        # 5. Mutating Top Solder Mask, Silk Screen, Finish, or duplicate mask in -job.gbrjob must fail.
        orig_gbrjob = pcb.fab_gerber_text("left", "-job.gbrjob")
        for old, new, rx in (
            ('"Color": "Black"', '"Color": "Green"', "Top Solder Mask color"),
            ('"Color": "White"', '"Color": "Black"', "Top Silk Screen color"),
            ('"Finish": "ENIG"', '"Finish": "HASL"', "GeneralSpecs Finish"),
        ):
            with self.subTest(old=old), patch.object(pcb, "fab_gerber_text", return_value=orig_gbrjob.replace(old, new, 1)):
                with self.assertRaisesRegex(VerificationError, rx):
                    pcb.verify_matte_black_soldermask("left", left_path)
        dup_job = json.loads(orig_gbrjob)
        dup_job["MaterialStackup"].append({"Type": "SolderMask", "Name": "Top Solder Mask", "Color": "Green"})
        with patch.object(pcb, "fab_gerber_text", return_value=json.dumps(dup_job)):
            with self.assertRaisesRegex(VerificationError, "duplicate MaterialStackup entry"):
                pcb.verify_matte_black_soldermask("left", left_path)

    def test_mousebite_keepout_and_copper_clearance_catches_drift(self):
        from shapely.geometry import Point

        left_path = ROOT / "ergogen/output/pcbs/fold60_left.kicad_pcb"
        right_path = ROOT / "ergogen/output/pcbs/fold60_right.kicad_pcb"
        pcb.verify_mousebite_keepouts_and_copper_clearance(left_path, right_path, self.boards["panel"])

        # 1. Deleting/renaming one MB_ROOT_KEEPOUT zone on Left must fail.
        base_txt = left_path.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            mut = Path(td) / "fold60_left.kicad_pcb"
            mut.write_text(base_txt.replace('"MB_ROOT_KEEPOUT_21"', '"STALE_KO_21"', 1), encoding="utf-8")
            with self.assertRaisesRegex(VerificationError, "expected 44 MB_ROOT_KEEPOUT"):
                pcb.verify_mousebite_keepouts_and_copper_clearance(mut, right_path, self.boards["panel"])

        # 2. Copper pour encroaching to 0.25 mm from a panel mousebite drill must fail (>= 0.42 mm floor).
        mb_fp = next(f for f in self.boards["panel"]["fps"] if f["ref"].startswith("MB_B5"))
        pad0 = next(p for p in mb_fp["pads"] if p["type"] == "np_thru_hole")
        bad_panel = dict(self.boards["panel"])
        bad_panel["filled_pours"] = list(self.boards["panel"]["filled_pours"]) + [
            ("B.Cu", "L_GND", Point(pad0["ex"] + 0.55, pad0["ey"]).buffer(0.05))
        ]
        with self.assertRaisesRegex(VerificationError, "copper-to-mousebite-drill clearance"):
            pcb.verify_mousebite_keepouts_and_copper_clearance(left_path, right_path, bad_panel)


class AssemblyTests(unittest.TestCase):
    def test_tolerance_pass(self):
        def cube(x):
            return assembly.solid(trimesh.creation.box([1, 1, 1]).apply_translation([x, 0, 0]))

        self.assertAlmostEqual(assembly.require("test fit", cube(0), cube(1.2)), 0.2, places=4)
        with self.assertRaisesRegex(VerificationError, "needs 0.15"):
            assembly.require("test fit", cube(0), cube(1.1))
        with self.assertRaisesRegex(VerificationError, "overlap"):
            assembly.require("test fit", cube(0), cube(0.9), need=0.0)

    def test_known_tight_floor(self):
        def cube(x):
            return assembly.solid(trimesh.creation.box([1, 1, 1]).apply_translation([x, 0, 0]))

        # Fixed fits must no longer be waived in KNOWN_TIGHT.
        for label in ("left PCB edge drop-in", "PCB stake holes", "keycover around cap"):
            self.assertNotIn(label, assembly.KNOWN_TIGHT)
            with self.assertRaisesRegex(VerificationError, "needs 0.15"):
                assembly.require(label, cube(0), cube(1.13))

        # Deliberate zero-slop hinge bores remain enforced at their 0.12 mm floor.
        for label in ("lower hinge pin bore", "upper hinge pin bore"):
            assembly.require(label, cube(0), cube(1.13))
            with self.assertRaisesRegex(VerificationError, "needs 0.12"):
                assembly.require(label, cube(0), cube(1.05))
        with self.assertRaisesRegex(VerificationError, "Empty mesh"):
            assembly.gap(cube(0), cube(0) - cube(0))

    def test_keycover_clears_caps_depressed_and_offset(self):
        for side in ("left", "right"):
            board = parse_kicad_pcb(ROOT / f"ergogen/output/pcbs/fold60_{side}.kicad_pcb")
            keycover = assembly.seated(f"fold60_tpu_keycover_{side}.stl", assembly.TPU_DOME_H, assembly.TPU_BASE_Z)
            for dz in (0.0, -1.80):
                for dx, dy in ((0.0, 0.0), (0.15, 0.0), (-0.15, 0.0), (0.0, 0.15), (0.0, -0.15)):
                    shift = trimesh.transformations.translation_matrix([dx, dy, dz])
                    for ref, cap in assembly.keycaps(board):
                        g = assembly.gap(assembly.moved(cap, shift), keycover)
                        self.assertGreaterEqual(g, 0.05 if (dx or dy) else 0.20,
                                                f"{side} {ref} at ({dx},{dy},{dz}): gap={g:.4f} mm")

    def test_keycover_bellows_catches_flat_sheet_and_overheight(self):
        def to_trimesh(m):
            out = m.to_mesh()
            return trimesh.Trimesh(vertices=out.vert_properties[:, :3], faces=out.tri_verts, process=True)

        board = parse_kicad_pcb(ROOT / "ergogen/output/pcbs/fold60_left.kicad_pcb")
        kc = assembly.seated_mesh("fold60_tpu_keycover_left.stl", assembly.TPU_DOME_H, assembly.TPU_BASE_Z)
        assembly.verify_keycover_bellows("left", board, kc)

        # 1. Filling the bed-side bellows grooves back into a flat sheet must be caught.
        slab = trimesh.creation.box([160.0, 120.0, 0.50]).apply_translation([-80.0, 56.0, assembly.TPU_TOP_Z - 0.25])
        with self.assertRaisesRegex(VerificationError, "missing circular bellows"):
            assembly.verify_keycover_bellows("left", board, slab)

        # 2. Raising the cover above z = 6.86 mm (breaching folded clearance) must be caught.
        raised = kc.copy()
        raised.apply_translation([0.0, 0.0, 0.05])
        with self.assertRaisesRegex(VerificationError, "folded envelope"):
            assembly.verify_keycover_bellows("left", board, raised)

        # 3. Deleting a key's underside central plunger boss (leaving a 0.54 mm air gap) must be caught.
        key0 = next(f for f in board["fps"] if "CPG1316" in f["name"])
        cx, cy = float(key0["ex"]), float(key0["ey"])
        boss_cut = trimesh.creation.cylinder(radius=3.6, height=0.50, sections=32)
        boss_cut.apply_translation([cx, cy, assembly.TPU_CEIL_Z + 0.09])  # trims boss bottom up to z=6.70 mm
        no_boss = to_trimesh(assembly.solid(kc) - assembly.solid(boss_cut))
        with self.assertRaisesRegex(VerificationError, "plunger boss"):
            assembly.verify_keycover_bellows("left", board, no_boss)

        # 4. Thinning a bellows trough to 0.060 mm at arbitrary off-spoke azimuths (11.25, 20, 77 deg)
        #    on Wave 0 & Wave 1 must be caught by uniform 5-deg azimuth sampling.
        for deg in (11.25, 20.0, 77.0):
            ang = np.deg2rad(deg)
            for wave_r in (assembly.TPU_WAVE0_R, assembly.TPU_WAVE1_R):
                px = cx + wave_r * float(np.cos(ang))
                py = cy + wave_r * float(np.sin(ang))
                # Cut from below up to z = TPU_CEIL_Z + 0.10 mm (leaving 0.060 mm roof at z=6.46..6.52 mm).
                thin_cut = trimesh.creation.cylinder(radius=0.35, height=0.40, sections=24)
                thin_cut.apply_translation([px, py, assembly.TPU_CEIL_Z - 0.10])
                thinned = to_trimesh(assembly.solid(kc) - assembly.solid(thin_cut))
                with self.subTest(deg=deg, wave_r=wave_r), self.assertRaisesRegex(VerificationError, "trough roof too thin"):
                    assembly.verify_keycover_bellows("left", board, thinned)

        # 5. Localized thinning along the perimeter edge-relief wave (e.g. (-146.75, 46.29)) must be caught.
        perim_cut = trimesh.creation.cylinder(radius=0.45, height=0.40, sections=24)
        perim_cut.apply_translation([-146.75, 46.29, assembly.TPU_CEIL_Z - 0.10])
        perim_thinned = to_trimesh(assembly.solid(kc) - assembly.solid(perim_cut))
        with self.assertRaisesRegex(VerificationError, "perimeter edge-relief trough roof too thin"):
            assembly.verify_keycover_bellows("left", board, perim_thinned)

    def test_rear_magnet_spill_seal_catches_daylight(self):
        def to_trimesh(m):
            out = m.to_mesh()
            return trimesh.Trimesh(vertices=out.vert_properties[:, :3], faces=out.tri_verts, process=True)

        for side in ("left", "right"):
            sign = 1.0 if side == "left" else -1.0
            sh = assembly.load_m(f"fold60_{side}_shell.stl")
            cov = assembly.seated_mesh(f"fold60_{side}_cover.stl", assembly.COVER_T - 0.25, assembly.SLAB_H - assembly.COVER_T)
            kc = assembly.seated_mesh(f"fold60_tpu_keycover_{side}.stl", assembly.TPU_DOME_H, assembly.TPU_BASE_Z)
            assembly.verify_rear_magnet_spill_seal(side, sh, cov, kc)

            # Re-introducing the old r=3.75 mm magnet cutout breaches the cover opening at r=3.69 mm.
            breach = trimesh.creation.cylinder(radius=3.75, height=10.0, sections=48)
            breach.apply_translation([-106.5 * sign, 109.0, 5.0])
            breached_kc = to_trimesh(assembly.solid(kc) - assembly.solid(breach))
            with self.subTest(side=side), self.assertRaisesRegex(VerificationError, "spill-seal breach"):
                assembly.verify_rear_magnet_spill_seal(side, sh, cov, breached_kc)

    def test_alpha_thumb_divider_catches_breach(self):
        def to_trimesh(m):
            out = m.to_mesh()
            return trimesh.Trimesh(vertices=out.vert_properties[:, :3], faces=out.tri_verts, process=True)

        for side in ("left", "right"):
            sign = 1.0 if side == "left" else -1.0
            sh = assembly.load_m(f"fold60_{side}_shell.stl")
            cov = assembly.seated_mesh(f"fold60_{side}_cover.stl", assembly.COVER_T - 0.25, assembly.SLAB_H - assembly.COVER_T)
            kc = assembly.seated_mesh(f"fold60_tpu_keycover_{side}.stl", assembly.TPU_DOME_H, assembly.TPU_BASE_Z)
            assembly.verify_alpha_thumb_divider(side, sh, cov, kc)

            # Cutting a bridge gap through the alpha-thumb divider bar merges the two wells into one.
            cut = trimesh.creation.box([8.0, 8.0, 10.0]).apply_translation([-48.0 * sign, 23.45, 5.0])
            breached_cov = to_trimesh(assembly.solid(cov) - assembly.solid(cut))
            with self.subTest(side=side, mode="divider"), self.assertRaisesRegex(VerificationError, "expected 2 framed keywell openings"):
                assembly.verify_alpha_thumb_divider(side, sh, breached_cov, kc)

            # Piercing the TPU keycover inside the alpha well must fail the daylight aperture check.
            hole = trimesh.creation.cylinder(radius=2.0, height=10.0, sections=32)
            hole.apply_translation([-80.0 * sign, 70.0, 5.0])
            breached_kc = to_trimesh(assembly.solid(kc) - assembly.solid(hole))
            with self.subTest(side=side, mode="daylight"), self.assertRaisesRegex(VerificationError, "daylight aperture breach"):
                assembly.verify_alpha_thumb_divider(side, sh, cov, breached_kc)

    def test_front_thumb_retention_catches_regressions(self):
        def to_trimesh(m):
            out = m.to_mesh()
            return trimesh.Trimesh(vertices=out.vert_properties[:, :3], faces=out.tri_verts, process=True)

        for side in ("left", "right"):
            sgn = 1.0 if side == "left" else -1.0
            sh = assembly.load_m(f"fold60_{side}_shell.stl")
            cov = assembly.seated_mesh(f"fold60_{side}_cover.stl", assembly.COVER_T - 0.25, assembly.SLAB_H - assembly.COVER_T)
            kc = assembly.seated_mesh(f"fold60_tpu_keycover_{side}.stl", assembly.TPU_DOME_H, assembly.TPU_BASE_Z)
            assembly.verify_front_thumb_retention(side, sh, cov, kc)

            # 1. Filling the t0 front shell locking groove must be caught.
            ang_seg2 = float(np.arctan2(13.5, -45.7)) * sgn
            plug = trimesh.creation.box([3.0, 1.5, 1.2])
            plug.apply_transform(trimesh.transformations.rotation_matrix(ang_seg2, [0, 0, 1]))
            plug.apply_translation([-94.35 * sgn, 13.35, 3.45])
            filled_sh = to_trimesh(assembly.solid(sh) + assembly.solid(plug))
            with self.subTest(side=side, mode="filled_groove"), self.assertRaisesRegex(VerificationError, "groove depth"):
                assembly.verify_front_thumb_retention(side, filled_sh, cov, kc)

            # 2. Local thinning of the TPU neck right at the tilted S28 corner (|X|=27.5) must be caught by dense sampling.
            thin = trimesh.creation.box([2.0, 0.30, 1.5]).apply_translation([-27.5 * sgn, 2.35, 4.65])
            thinned_kc = to_trimesh(assembly.solid(kc) - assembly.solid(thin))
            with self.subTest(side=side, mode="s28_neck_thin"), self.assertRaisesRegex(VerificationError, "neck thickness"):
                assembly.verify_front_thumb_retention(side, sh, cov, thinned_kc)

            # 3. Missing mid-span bead chunk (between discrete key centers) must be caught by dense sampling.
            chunk = trimesh.creation.box([3.0, 4.0, 2.0]).apply_translation([-26.0 * sgn, 1.5, 3.45])
            chunked_kc = to_trimesh(assembly.solid(kc) - assembly.solid(chunk))
            with self.subTest(side=side, mode="missing_chunk"), self.assertRaisesRegex(VerificationError, "missing captive TPU|bead core|undercut"):
                assembly.verify_front_thumb_retention(side, sh, cov, chunked_kc)

            # 4. Removing the Option C t0-West rigid cover corner brow must be caught.
            brow_cut = trimesh.creation.box([10.0, 10.0, 1.0]).apply_translation([-102.1 * sgn, 20.2, 5.15])
            trimmed_cov = to_trimesh(assembly.solid(cov) - assembly.solid(brow_cut))
            with self.subTest(side=side, mode="missing_brow"), self.assertRaisesRegex(VerificationError, "corner baffle"):
                assembly.verify_front_thumb_retention(side, sh, trimmed_cov, kc)

            # 5. Opening a vertical daylight slit at the t4-East ramp foot (-9.40, 1.69) must be caught.
            slit_cut = trimesh.creation.box([1.2, 0.6, 8.0]).apply_translation([-9.40 * sgn, 1.69, 4.0])
            slit_kc = to_trimesh(assembly.solid(kc) - assembly.solid(slit_cut))
            slit_cov = to_trimesh(assembly.solid(cov) - assembly.solid(slit_cut))
            with self.subTest(side=side, mode="ramp_foot_slit"), self.assertRaisesRegex(VerificationError, "ramp-foot spill-seal daylight slit"):
                assembly.verify_front_thumb_retention(side, sh, slit_cov, slit_kc)

    def test_seated_pcb_floor_boss(self):
        board = parse_kicad_pcb(ROOT / "ergogen/output/pcbs/fold60_left.kicad_pcb")
        shell = assembly.solid(assembly.load_m("fold60_left_shell.stl"))
        spot = assembly.board_outline("left", board)[0].representative_point()
        boss = trimesh.creation.box([1, 1, 0.1]).apply_translation([spot.x, spot.y, 1.15])
        shell = shell + assembly.solid(boss)
        with self.assertRaisesRegex(VerificationError, "seated PCB vs shell"):
            assembly.verify_pcb("left", board, shell, shell, shell)

    def test_drilled_hinge_stop(self):
        shells = (assembly.solid(assembly.load_m("fold60_left_shell.stl"))
                  + assembly.solid(assembly.load_m("fold60_right_shell.stl")))
        # A Ø1.9 mm passage straight through the lower blind stop.
        drill = trimesh.creation.cylinder(radius=0.95, height=5.0, sections=48)
        drill.apply_transform(trimesh.transformations.rotation_matrix(1.5707963, [1, 0, 0]))
        drill.apply_translation([0.0, 41.5, assembly.SLAB_H])
        with self.assertRaisesRegex(VerificationError, "blind stop"):
            assembly.verify_hinge(shells - assembly.solid(drill))

    def test_slider_knob_envelope(self):
        board = parse_kicad_pcb(ROOT / "ergogen/output/pcbs/fold60_left.kicad_pcb")
        body = next(body for ref, body, _ in assembly.component_bodies(board) if ref == "SW_PWR1")
        self.assertGreater(body.bounding_box()[4], 113.0)

    def test_stl_manifest_and_faces(self):
        stls = assembly.expected_stls()
        self.assertEqual(len(stls), 12)
        self.assertNotIn("fold60_lap_lock.stl", stls)
        self.assertIn("fold60_tpu_gasket_left.stl", stls)
        with patch.object(assembly, "expected_stls", return_value=["missing.stl"]):
            with self.assertRaisesRegex(VerificationError, "Missing STL"):
                assembly.verify_stl_files()
        flat = trimesh.Trimesh([[0, 0, 0], [1, 0, 0], [2, 0, 0]], [[0, 1, 2]], process=False)
        self.assertTrue(assembly.has_zero_area(flat))

    def test_co_print_overlap(self):
        cover = assembly.solid(assembly.load_m("fold60_right_cover.stl"))
        seal = assembly.load_m("fold60_tpu_aux_seal.stl").apply_translation([0, 0, 0.01])
        with self.assertRaisesRegex(VerificationError, "overlap"):
            assembly.require("co-print", cover, assembly.solid(seal), need=0.0)

    def test_fold_sweep_catches_tight_knuckles(self):
        # Closing the 0.25 mm knuckle gap to 0.05 mm must fail the tolerance pass.
        left = assembly.solid(assembly.load_m("fold60_left_shell.stl"))
        right = assembly.solid(assembly.load_m("fold60_right_shell.stl"))
        with self.assertRaisesRegex(VerificationError, "fold sweep"):
            assembly.verify_fold(assembly.moved(left, trimesh.transformations.translation_matrix([0, 0.2, 0])), right)

    def test_flat_bottom_catches_recess_and_scribe(self):
        from shapely.geometry import Polygon

        left_mesh = assembly.load_m("fold60_left_shell.stl")
        right_mesh = assembly.load_m("fold60_right_shell.stl")
        assembly.verify_flat_bottom("left", left_mesh)
        assembly.verify_flat_bottom("right", right_mesh)

        def to_trimesh(m):
            out = m.to_mesh()
            return trimesh.Trimesh(vertices=out.vert_properties[:, :3], faces=out.tri_verts, process=True)

        # 0.45 mm flat rubber-foot well cut into the underside must fail.
        well = trimesh.creation.box([10.0, 3.2, 0.55]).apply_translation([-77.0, 105.85, 0.45 - 0.55 / 2.0])
        with_well = to_trimesh(assembly.solid(left_mesh) - assembly.solid(well))
        with self.assertRaisesRegex(VerificationError, "recessed underside pocket"):
            assembly.verify_flat_bottom("left", with_well)

        # 0.20 mm deep x 8 mm V-groove scribe inside the outer half of a former rear rubber well
        # (outside the PCB footprint) and at the former right stow-dock location (22.5, 71.0)
        # must fail on Left and Right shells (100% underside coverage, zero dock exclusion).
        tri = Polygon([(-0.3, -0.1), (0.3, -0.1), (0.0, 0.20)])
        for side, mesh, (cx, cy) in (
            ("left", left_mesh, (-94.0, 111.15)),
            ("right", right_mesh, (60.0, 111.15)),
            ("right", right_mesh, (22.5, 71.0)),
        ):
            vgroove = trimesh.creation.extrude_polygon(tri, height=8.0)
            vgroove.apply_transform(trimesh.transformations.rotation_matrix(1.5707963, [1, 0, 0]))
            vgroove.apply_transform(trimesh.transformations.rotation_matrix(1.5707963, [0, 0, 1]))
            vgroove.apply_translation([cx - 4.0, cy, 0.0])
            with_scribe = to_trimesh(assembly.solid(mesh) - assembly.solid(vgroove))
            with self.subTest(side=side, cx=cx, cy=cy), self.assertRaisesRegex(VerificationError, "angled underside scribe"):
                assembly.verify_flat_bottom(side, with_scribe)


class FirmwareTests(unittest.TestCase):
    def _mutate(self, suffix, old, new):
        real_read = firmware._read

        def patched(path):
            text = real_read(path)
            if str(path).replace("\\", "/").endswith(suffix):
                self.assertIn(old, text)
                return text.replace(old, new, 1)
            return text

        return patch.object(firmware, "_read", side_effect=patched)

    def test_commented_out_charge_code(self):
        old = "bool suspended = zmk_usb_get_status() == USB_DC_SUSPEND && zmk_usb_is_hid_ready();"
        with self._mutate("usb_suspend_charge.c", old, "// " + old), redirect_stdout(StringIO()):
            with self.assertRaisesRegex(VerificationError, "usb_suspend_charge.c"):
                firmware.verify_zmk()

    def test_commented_out_cmake_entry(self):
        old = "zephyr_library_sources_ifdef(CONFIG_ZMK_USB usb_suspend_charge.c)"
        with self._mutate("CMakeLists.txt", old, "# " + old), redirect_stdout(StringIO()):
            with self.assertRaisesRegex(VerificationError, "CMakeLists.txt"):
                firmware.verify_zmk()

    def test_inverted_usb_suspend_predicate(self):
        with self._mutate("usb_suspend_charge.c", "== USB_DC_SUSPEND", "!= USB_DC_SUSPEND"), redirect_stdout(StringIO()):
            with self.assertRaisesRegex(VerificationError, "USB_DC_SUSPEND"):
                firmware.verify_zmk()

    def test_combined_chg_en_gpio_flags(self):
        with self._mutate("fold60_e73.dts", "GPIO_ACTIVE_HIGH", "(GPIO_ACTIVE_HIGH | GPIO_ACTIVE_LOW)"), redirect_stdout(StringIO()):
            with self.assertRaisesRegex(VerificationError, "GPIO_ACTIVE_HIGH"):
                firmware.verify_gpio_vs_board()


if __name__ == "__main__":
    unittest.main()
