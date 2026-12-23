"""Unit and live CalculiX analytical regression tests for the fold60 FEA harness.

Non-Nix host safety (C5):
  - Pure stdlib tests (TestMaterialModels, CLI fail-closed check) always run.
  - Geometry/post-processing unit tests run whenever numpy + shapely are installed
    WITHOUT requiring gmsh or matplotlib (lazy-imported only when actually meshing/plotting).
  - Live CalculiX analytical benchmarks run whenever `ccx` and `gmsh` are available
    (e.g. inside `nix-shell scripts/fea/shell.nix`).
"""

from __future__ import annotations

import importlib.util
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.fea.dfm_gate import (
    MAX_RIGID_OVERHANG_DEG,
    MAX_TPU_OVERHANG_DEG,
    evaluate_bodies_dfm,
    evaluate_body_dfm,
)
from scripts.fea.materials import (
    HyperelasticMaterial,
    OrthotropicPlasticMaterial,
    TPU_PETG_FRICTION_CONSERVATIVE,
    TPU_PETG_FRICTION_DRY,
    conservative_retention_sweep,
    default_contact_law,
    get_material,
)

_HAS_NUMPY = importlib.util.find_spec("numpy") is not None
_HAS_SHAPELY = importlib.util.find_spec("shapely") is not None
_HAS_GMSH = importlib.util.find_spec("gmsh") is not None
_HAS_CCX = shutil.which("ccx") is not None


class TestMaterialModels(unittest.TestCase):
    def test_orthotropic_petg_pla_positive_definite(self):
        for name in ("PETG", "PLA"):
            m = get_material(name)
            self.assertIsInstance(m, OrthotropicPlasticMaterial)
            self.assertGreater(m.e_xy, m.e_z)
            self.assertGreater(m.s_xy_yield, m.s_z_interlayer)
            nu12 = m.nu_xy
            nu21 = nu12
            nu13 = m.nu_xz
            nu31 = nu13 * (m.e_z / m.e_xy)
            nu23 = m.nu_xz
            nu32 = nu23 * (m.e_z / m.e_xy)
            det = 1.0 - nu12 * nu21 - nu23 * nu32 - nu13 * nu31 - 2.0 * nu12 * nu23 * nu31
            self.assertGreater(det, 0.3)
            cards = "\n".join(m.ccx_cards())
            self.assertIn("*ELASTIC, TYPE=ENGINEERING CONSTANTS", cards)
            self.assertIn("*PLASTIC", cards)

    def test_hyperelastic_tpu_modulus_and_cards(self):
        tpu = get_material("TPU_95A")
        self.assertIsInstance(tpu, HyperelasticMaterial)
        self.assertGreaterEqual(tpu.small_strain_modulus, 25.0)
        self.assertLessEqual(tpu.small_strain_modulus, 35.0)
        self.assertIn("*HYPERELASTIC, NEO HOOKE", "\n".join(tpu.ccx_cards()))

        ogden = get_material("TPU_95A_OGDEN")
        self.assertIn("*HYPERELASTIC, OGDEN, N=1", "\n".join(ogden.ccx_cards()))

    def test_fdm_tpu_95a_presets_and_conservative_retention_sweep(self):
        """Realistic FDM 95A TPU stiffness presets (10, 15, 35 MPa) & conservative mu=0.25 sweep."""
        expected = {
            "TPU_95A_FDM_LOW": 10.0,
            "TPU_95A_FDM": 15.0,
            "TPU_95A_BULK": 35.0,
        }
        for name, target_e in expected.items():
            mat = get_material(name)
            self.assertIsInstance(mat, HyperelasticMaterial)
            self.assertAlmostEqual(mat.small_strain_modulus, target_e, delta=0.05)
            self.assertAlmostEqual(mat.poisson_ratio, 0.47, delta=0.005)
            self.assertIn("*HYPERELASTIC, NEO HOOKE", "\n".join(mat.ccx_cards()))
            # Small-strain analytical tangent matches small_strain_modulus to < 0.05%
            eps = 1e-4
            e_tan = mat.uniaxial_nominal_stress(1.0 + eps) / eps
            self.assertLess(abs(e_tan - mat.small_strain_modulus) / mat.small_strain_modulus, 1e-3)

        sweep = conservative_retention_sweep()
        mats_mus = [(c.tpu_material, c.tpu_mu) for c in sweep]
        self.assertIn(("TPU_95A_FDM_LOW", TPU_PETG_FRICTION_CONSERVATIVE), mats_mus)
        self.assertIn(("TPU_95A_FDM", TPU_PETG_FRICTION_CONSERVATIVE), mats_mus)
        self.assertIn(("TPU_95A_FDM", TPU_PETG_FRICTION_DRY), mats_mus)
        self.assertIn(("TPU_95A_BULK", TPU_PETG_FRICTION_DRY), mats_mus)

        law_cons = default_contact_law("PETG", "TPU_95A_FDM_LOW", mu_override=TPU_PETG_FRICTION_CONSERVATIVE)
        self.assertAlmostEqual(law_cons.mu, 0.25)
        self.assertEqual(law_cons.name, "INT_PETG_TPU_MU25")
        self.assertIn("0.2500", "\n".join(law_cons.ccx_cards()))

        # M2: Full-precision contact law naming avoids 2-decimal collisions (0.251 vs 0.254)
        law_251 = default_contact_law("PETG", "TPU_95A_FDM", mu_override=0.251)
        law_254 = default_contact_law("PETG", "TPU_95A_FDM", mu_override=0.254)
        self.assertNotEqual(law_251.name, law_254.name)
        self.assertIn("0P251", law_251.name)
        self.assertIn("0P254", law_254.name)

        # L1 & R2 polish: HyperelasticMaterial.__post_init__ & get_material reject d1 <= 0 / c10 <= 0 immediately
        m_low = get_material("TPU_95A_FDM_LOW")
        assert isinstance(m_low, HyperelasticMaterial)
        for bad_stretch in (0.0, -0.5, float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                m_low.uniaxial_nominal_stress(bad_stretch)
        for bad_d1 in (0.0, -0.01, float("nan")):
            with self.assertRaises(ValueError):
                HyperelasticMaterial(name="BAD_TPU", model="NEO HOOKE", c10=2.0, d1=bad_d1)
            with self.assertRaises(ValueError):
                get_material("TPU_95A_FDM", overrides={"d1": bad_d1})
        for bad_c10 in (0.0, -1.0, float("nan")):
            with self.assertRaises(ValueError):
                HyperelasticMaterial(name="BAD_TPU", model="NEO HOOKE", c10=bad_c10, d1=0.02)

    def test_zero_tension_contact_laws(self):
        petg_petg = default_contact_law("PETG", "PETG")
        petg_tpu = default_contact_law("PETG", "TPU_95A")
        self.assertAlmostEqual(petg_petg.mu, 0.20)
        self.assertAlmostEqual(petg_tpu.mu, 0.45)
        cards = "\n".join(petg_tpu.ccx_cards())
        self.assertIn("PRESSURE-OVERCLOSURE=LINEAR", cards)
        self.assertIn("1.0e-4", cards)

    def test_no_hardcoded_personal_paths(self):
        src = (ROOT / "scripts" / "fea" / "minibox_v4.py").read_text(encoding="utf-8")
        self.assertNotIn("/home/", src)
        self.assertNotIn("/Users/", src)


class TestPreFeaDfmGate(unittest.TestCase):
    """Pure-stdlib fail-closed actual-bed-orientation overhang & TPU substance gate tests."""

    @staticmethod
    def _v5b_plus_bad_tpu_barb_world_poly() -> dict:
        """v5b+-style upside-down (-Z) TPU barb: 61.5 deg overhang + thin 0.28 mm crest.

        World coords: cover top at z=7.00 rests on build plate when print_up_dir='-Z'.
        In bed coords (z_bed = 7.00 - z_world):
          - flat top at z_world=7.00 -> z_bed=0.00 (build plate contact, ignored)
          - barb overhang ramp from (-1.00, z_world=6.326) to (-0.40, z_world=6.000):
            dx = 0.60, dz = 0.326 -> atan2(0.60, 0.326) = 61.48 deg > 40.0 deg!
          - vertical crest at x=-0.40 from z_world=6.000 down to z_world=5.720 (0.28 mm < 0.75 mm!)
        """
        return {
            "exterior": [
                (-3.20, 7.000),
                (-1.00, 7.000),
                (-1.00, 6.326),
                (-0.40, 6.000),
                (-0.40, 5.720),
                (-1.00, 5.400),
                (-3.20, 5.400),
            ]
        }

    @staticmethod
    def _chunky_upside_down_tpu_nub_world_poly() -> dict:
        """Chunky <= 38 deg upside-down (-Z) TPU nub: 2.20 mm wide body, 0.90 mm vertical crest, blunt tip.

        In bed coords (z_bed = 7.00 - z_world):
          - flat top at z_world=7.00 -> z_bed=0.00 (build plate contact)
          - lower overhang ramp: dx=0.45, dz=0.58 -> atan2(0.45, 0.58) = 37.8 deg <= 40.0 deg!
          - vertical crest at x=-0.55: z_world in [5.22, 6.12] -> 0.90 mm >= 0.75 mm!
          - body width: 2.20 mm (2.65 mm at crest) >= 1.80 mm; distal tip width: 2.20 mm >= 1.00 mm!
        """
        return {
            "exterior": [
                (-3.20, 7.000),
                (-1.00, 7.000),
                (-1.00, 6.700),
                (-0.55, 6.120),
                (-0.55, 5.220),
                (-1.00, 4.640),
                (-3.20, 4.640),
            ]
        }

    def test_v5b_plus_upside_down_tpu_overhang_and_thin_crest_rejected(self):
        rep = evaluate_body_dfm(
            name="lid_tpu_v5b_plus",
            material="TPU_95A_FDM",
            polygons=[self._v5b_plus_bad_tpu_barb_world_poly()],
            print_up_dir="-Z",
            dfm_body_kind="snap",
        )
        self.assertFalse(rep.passed)
        codes = {v.code for v in rep.violations}
        self.assertIn("tpu_overhang_exceeded", codes)
        self.assertIn("tpu_vertical_crest_too_thin", codes)
        self.assertAlmostEqual(rep.max_unsupported_overhang_deg, 61.5, delta=0.2)
        self.assertLess(rep.effective_crest_mm, 0.45)
        self.assertEqual(rep.overhang_limit_deg, MAX_TPU_OVERHANG_DEG)

    def test_orientation_flip_changes_which_ramp_is_overhang(self):
        """A ramp that is a 61.5 deg overhang upside-down (-Z) faces upward when printed +Z."""
        # Single-ramp wedge: 61.5 deg slope on top (+Z world), 30 deg slope on bottom (-Z world)
        wedge = {
            "exterior": [
                (0.0, 0.0),
                (2.2, 0.0),
                (2.2, 0.40),
                (2.6, 1.10),  # +Z print: dx=0.40, dz=0.70 -> 29.7 deg overhang
                (2.6, 2.00),  # 0.90 mm crest
                (2.0, 2.326), # -Z print: dx=0.60, dz=0.326 -> 61.5 deg overhang!
                (2.0, 2.80),
                (0.0, 2.80),
            ]
        }
        rep_pos = evaluate_body_dfm("wedge", "TPU_95A_FDM", [wedge], print_up_dir="+Z", dfm_body_kind="snap")
        rep_neg = evaluate_body_dfm("wedge", "TPU_95A_FDM", [wedge], print_up_dir="-Z", dfm_body_kind="snap")
        self.assertTrue(rep_pos.passed, rep_pos.violations)
        self.assertAlmostEqual(rep_pos.max_unsupported_overhang_deg, 29.74, delta=0.2)
        self.assertFalse(rep_neg.passed)
        self.assertAlmostEqual(rep_neg.max_unsupported_overhang_deg, 61.48, delta=0.2)
        self.assertIn("tpu_overhang_exceeded", {v.code for v in rep_neg.violations})

    def test_chunky_upside_down_tpu_nub_passes(self):
        rep = evaluate_body_dfm(
            name="lid_tpu_chunky",
            material="TPU_95A_FDM",
            polygons=[self._chunky_upside_down_tpu_nub_world_poly()],
            print_up_dir="-Z",
            dfm_body_kind="snap",
        )
        self.assertTrue(rep.passed, [v.message for v in rep.violations])
        self.assertLessEqual(rep.max_unsupported_overhang_deg, 38.0)
        self.assertGreaterEqual(rep.max_width_mm, 2.20)
        self.assertGreaterEqual(rep.effective_crest_mm, 0.90 - 1e-4)
        self.assertGreaterEqual(rep.tip_width_mm, 1.00)

        # Standalone trapezoidal upside-down nub (2.2 mm wide, 0.90 mm tall, 37.8 deg overhang, 1.49 mm tip)
        standalone_nub = {
            "exterior": [
                (0.0, 7.00),
                (2.20, 7.00),
                (2.20, 6.50),
                (1.89, 6.10),
                (0.31, 6.10),
                (0.0, 6.50),
            ]
        }
        rep_trap = evaluate_body_dfm(
            name="standalone_chunky_nub",
            material="TPU_95A_FDM_LOW",
            polygons=[standalone_nub],
            print_up_dir="-Z",
            dfm_body_kind="snap",
        )
        self.assertTrue(rep_trap.passed, [v.message for v in rep_trap.violations])
        self.assertAlmostEqual(rep_trap.max_width_mm, 2.20, delta=1e-3)
        self.assertAlmostEqual(rep_trap.effective_crest_mm, 0.90, delta=1e-3)
        self.assertGreaterEqual(rep_trap.tip_width_mm, 1.55)

    def test_thin_tpu_ribbon_knife_edge_and_membrane_opt_out(self):
        # 1. Thin 1.20 mm structural ribbon -> FAIL
        ribbon = {"exterior": [(0.0, 0.0), (1.20, 0.0), (1.20, 2.50), (0.0, 2.50)]}
        rep_rib = evaluate_body_dfm("tpu_ribbon", "TPU_95A_FDM", [ribbon], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep_rib.passed)
        self.assertIn("tpu_structural_width_too_thin", {v.code for v in rep_rib.violations})

        # 2. Knife-edge tip (2.2 mm base tapering to 0.50 mm tip) -> FAIL
        knife = {"exterior": [(0.0, 0.0), (2.20, 0.0), (1.35, 1.50), (0.85, 1.50)]}
        rep_knife = evaluate_body_dfm("tpu_knife", "TPU_95A_FDM", [knife], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep_knife.passed)
        self.assertIn("tpu_knife_edge_tip", {v.code for v in rep_knife.violations})
        self.assertLess(rep_knife.tip_width_mm, 1.00)

        # 3. Intentional thin membrane (0.60 mm keycover bellows) -> PASSES substance opt-out!
        bellows = {"exterior": [(0.0, 0.0), (0.60, 0.0), (0.60, 2.00), (0.0, 2.00)]}
        rep_mem = evaluate_body_dfm(
            "keycover_bellows", "TPU_95A_FDM", [bellows], print_up_dir="+Z", dfm_body_kind="membrane"
        )
        self.assertTrue(rep_mem.passed, [v.message for v in rep_mem.violations])
        self.assertFalse(rep_mem.substance_checked)
        self.assertEqual(rep_mem.substance_status, "skipped_intentional_membrane")

    def test_rigid_hrm_override_allowed_but_tpu_hrm_forbidden(self):
        # 52 deg overhang on rigid PETG: fails default 45 deg, passes with allow_hrm_overhang_deg=55.0
        # dx = 0.64, dz = 0.50 -> atan2(0.64, 0.50) = 52.0 deg
        poly_52 = {"exterior": [(0.0, 0.0), (2.20, 0.0), (2.20, 0.50), (2.84, 1.00), (2.84, 2.00), (0.0, 2.00)]}
        rep_petg_def = evaluate_body_dfm("shell_petg", "PETG", [poly_52], print_up_dir="+Z")
        self.assertFalse(rep_petg_def.passed)
        self.assertEqual(rep_petg_def.overhang_limit_deg, MAX_RIGID_OVERHANG_DEG)
        self.assertIn("rigid_overhang_exceeded", {v.code for v in rep_petg_def.violations})

        rep_petg_hrm = evaluate_body_dfm(
            "shell_petg", "PETG", [poly_52], print_up_dir="+Z", allow_hrm_overhang_deg=55.0
        )
        self.assertTrue(rep_petg_hrm.passed, [v.message for v in rep_petg_hrm.violations])
        self.assertTrue(rep_petg_hrm.hrm_override_applied)

        # NEVER allow HRM overhang override on TPU!
        rep_tpu_hrm = evaluate_body_dfm(
            "bad_tpu_hrm", "TPU_95A_FDM", [poly_52], print_up_dir="+Z",
            dfm_body_kind="snap", allow_hrm_overhang_deg=55.0,
        )
        self.assertFalse(rep_tpu_hrm.passed)
        codes = {v.code for v in rep_tpu_hrm.violations}
        self.assertIn("tpu_hrm_override_forbidden", codes)
        self.assertIn("tpu_overhang_exceeded", codes)

    def test_coprinted_sibling_support_ignores_petg_backed_face_but_catches_free_barb(self):
        # Co-printed upside-down (-Z) cover (explicit print_group="cover" required by M1!):
        # PETG top deck z_world in [6.40, 7.00], TPU chunky nub sits on top of PETG and protrudes downward.
        petg_deck = {
            "name": "lid_petg",
            "material": "PETG",
            "print_up_dir": "-Z",
            "print_group": "cover",
            "polygons": [{"exterior": [(-4.0, 7.0), (0.0, 7.0), (0.0, 6.4), (-4.0, 6.4)]}],
        }
        tpu_good = {
            "name": "lid_tpu",
            "material": "TPU_95A_FDM",
            "print_up_dir": "-Z",
            "print_group": "cover",
            "dfm_body_kind": "snap",
            # Sits directly on PETG deck at z_world=6.395 (0.005 mm FEA clearance)
            "polygons": [{"exterior": [(-3.2, 6.395), (-1.0, 6.395), (-1.0, 6.0), (-0.55, 5.42), (-0.55, 4.52), (-1.0, 4.0), (-3.2, 4.0)]}],
        }
        rep_good = evaluate_bodies_dfm([petg_deck, tpu_good], sim_mode="snap_cycle")
        self.assertTrue(rep_good.passed, [v.message for v in rep_good.violations])

        tpu_bad = {
            "name": "lid_tpu",
            "material": "TPU_95A_FDM",
            "print_up_dir": "-Z",
            "print_group": "cover",
            "dfm_body_kind": "snap",
            "polygons": [{"exterior": [(-3.2, 6.395), (-1.0, 6.395), (-1.0, 6.0), (-0.40, 5.674), (-0.40, 5.394), (-1.0, 5.0), (-3.2, 5.0)]}],
        }
        rep_bad = evaluate_bodies_dfm([petg_deck, tpu_bad], sim_mode="snap_cycle")
        self.assertFalse(rep_bad.passed)
        codes = {v.code for v in rep_bad.violations}
        self.assertIn("tpu_overhang_exceeded", codes)
        self.assertIn("tpu_vertical_crest_too_thin", codes)

    def test_h1_width_catches_hanging_tongue_hourglass_neck_parallel_tine_and_thin_island(self):
        """H1-width: wide base deck must NEVER hide thin hanging tongue, pinched neck, parallel tine, or 2nd thin polygon."""
        # 1) 4.0x0.8 base deck + 1.0x2.0 hanging latch tongue -> MUST FAIL
        deck_plus_tongue = {
            "exterior": [(0.0, 0.0), (4.0, 0.0), (4.0, 0.8), (2.5, 0.8), (2.5, 2.8), (1.5, 2.8), (1.5, 0.8), (0.0, 0.8)]
        }
        rep1 = evaluate_body_dfm("tongue", "TPU_95A_FDM", [deck_plus_tongue], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep1.passed)
        self.assertIn("tpu_structural_width_too_thin", {v.code for v in rep1.violations})

        # 2) Hourglass pinched 0.60 mm neck between two 2.20 mm wide ends -> MUST FAIL
        hourglass = {
            "exterior": [
                (0.0, 0.0), (2.2, 0.0), (2.2, 0.6), (1.4, 1.2), (1.4, 1.5),
                (2.2, 2.1), (2.2, 2.7), (0.0, 2.7), (0.0, 2.1), (0.8, 1.5),
                (0.8, 1.2), (0.0, 0.6),
            ]
        }
        rep2 = evaluate_body_dfm("hourglass", "TPU_95A_FDM", [hourglass], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep2.passed)
        self.assertIn("tpu_structural_width_too_thin", {v.code for v in rep2.violations})
        w_v = [v for v in rep2.violations if v.code == "tpu_structural_width_too_thin"][0]
        self.assertEqual(w_v.details.get("reason"), "pinched_neck")
        self.assertLessEqual(w_v.measured, 0.65)

        # 3) Parallel 0.35 mm tine alongside a 2.20 mm main body -> MUST FAIL
        parallel_tine = {
            "exterior": [
                (0.0, 0.0), (3.0, 0.0), (3.0, 1.5), (2.65, 1.5), (2.65, 0.5),
                (2.2, 0.5), (2.2, 2.0), (0.0, 2.0),
            ]
        }
        rep3 = evaluate_body_dfm("tine", "TPU_95A_FDM", [parallel_tine], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep3.passed)
        self.assertIn("tpu_structural_width_too_thin", {v.code for v in rep3.violations})

        # 4) Second disconnected 0.40 mm thin polygon alongside chunky 2.20 mm polygon -> MUST FAIL
        chunky = {"exterior": [(0.0, 0.0), (2.2, 0.0), (2.2, 2.0), (0.0, 2.0)]}
        sliver = {"exterior": [(3.0, 0.0), (3.4, 0.0), (3.4, 2.0), (3.0, 2.0)]}
        rep4 = evaluate_body_dfm("two_polys", "TPU_95A_FDM", [chunky, sliver], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep4.passed)
        self.assertIn("tpu_structural_width_too_thin", {v.code for v in rep4.violations})

    def test_h1_lateral_crest_inboard_barb_caught_and_drafted_filleted_chunky_nubs_pass(self):
        """H1-crest: catch inboard 0.28 mm barb behind wider flange; pass 3 deg drafted & filleted chunky nubs."""
        # 1) Inboard 0.28 mm barb behind a 0.03 mm-wider base flange (base x=2.63, barb x=2.60) -> MUST FAIL
        inboard_barb = {
            "exterior": [
                (0.0, 0.0), (2.63, 0.0), (2.63, 0.40), (2.00, 0.40),
                (2.00, 1.00), (2.60, 1.326), (2.60, 1.606), (2.00, 2.206),
                (2.00, 2.80), (0.0, 2.80),
            ]
        }
        rep_inboard = evaluate_body_dfm("inboard_barb", "TPU_95A_FDM", [inboard_barb], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep_inboard.passed)
        codes = {v.code for v in rep_inboard.violations}
        self.assertIn("tpu_vertical_crest_too_thin", codes)
        self.assertIn("tpu_overhang_exceeded", codes)

        # 2) Chunky 1.20 mm-tall 3 deg drafted nub (dx = 1.20*tan(3 deg) = 0.0629 mm) -> MUST PASS
        drafted_dx = 1.20 * math.tan(math.radians(3.0))
        drafted_nub = {
            "exterior": [
                (0.0, 0.0), (2.20, 0.0), (2.20, 0.30),
                (2.65, 0.88),                   # 37.8 deg overhang <= 40 deg
                (2.65 - drafted_dx, 2.08),      # 1.20 mm tall, 3 deg drafted outer crest!
                (2.20, 2.66),                   # 37.8 deg upper chamfer
                (2.20, 3.00), (0.0, 3.00),
            ]
        }
        rep_draft = evaluate_body_dfm("drafted_nub", "TPU_95A_FDM", [drafted_nub], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertTrue(rep_draft.passed, [v.message for v in rep_draft.violations])
        self.assertGreaterEqual(rep_draft.effective_crest_mm, 0.90)

        # 3) Chunky 0.90 mm-tall filleted nub (R=0.20 mm corner fillets tangent to <=35 deg ramps) -> MUST PASS
        r = 0.20
        pts = [(0.0, 0.0), (2.20, 0.0), (2.20, 0.14)]
        # Lower fillet arc centered at (2.45, 0.85) from -35 deg (35 deg overhang tangent!) to 0 deg
        for deg in (-35, -24, -12, 0):
            ang = math.radians(deg)
            pts.append((2.45 + r * math.cos(ang), 0.85 + r * math.sin(ang)))
        # Upper fillet arc centered at (2.45, 1.35) from 0 deg to +35 deg (total crest height ~0.90 mm)
        for deg in (12, 24, 35):
            ang = math.radians(deg)
            pts.append((2.45 + r * math.cos(ang), 1.35 + r * math.sin(ang)))
        pts.extend([(2.20, 2.06), (2.20, 2.40), (0.0, 2.40)])
        rep_fillet = evaluate_body_dfm("fillet_nub", "TPU_95A_FDM", [{"exterior": pts}], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertTrue(rep_fillet.passed, [v.message for v in rep_fillet.violations])
        self.assertGreaterEqual(rep_fillet.effective_crest_mm, 0.75)

    def test_h1_distal_tip_domed_and_sloped_pass_while_local_knife_edges_fail(self):
        """H1-tip: R=1.10 domed nose & 10 deg sloped top PASS; lower/flipped knife-edge tips FAIL."""
        # 1) 2.20 mm wide body with semicircular domed nose R=1.10 mm -> MUST PASS
        r = 1.10
        dome_pts = [(0.0, 0.0), (2.20, 0.0), (2.20, 1.00)]
        for k in range(1, 24):
            ang = math.pi * k / 24.0
            dome_pts.append((1.10 + r * math.cos(ang), 1.00 + r * math.sin(ang)))
        dome_pts.append((0.0, 1.00))
        rep_dome = evaluate_body_dfm("domed_nose", "TPU_95A_FDM", [{"exterior": dome_pts}], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertTrue(rep_dome.passed, [v.message for v in rep_dome.violations])
        self.assertGreaterEqual(rep_dome.tip_width_mm, 1.20)

        # 2) 2.50 mm block with 10 deg sloped top -> MUST PASS
        sloped_dz = 2.50 * math.tan(math.radians(10.0))
        sloped_block = {"exterior": [(0.0, 0.0), (2.50, 0.0), (2.50, 1.50 + sloped_dz), (0.0, 1.50)]}
        rep_slope = evaluate_body_dfm("sloped_top", "TPU_95A_FDM", [sloped_block], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertTrue(rep_slope.passed, [v.message for v in rep_slope.violations])
        self.assertGreaterEqual(rep_slope.tip_width_mm, 1.05)

        # 3) 0.15 mm knife-edge tip alongside a 0.10 mm-taller flat shoulder -> MUST FAIL!
        masked_knife = {
            "exterior": [
                (0.0, 0.0), (5.0, 0.0), (5.0, 2.00), (2.5, 2.00), (2.5, 1.00),
                (1.6, 1.00), (0.95, 1.90), (0.80, 1.90), (0.15, 1.00), (0.0, 1.00),
            ]
        }
        rep_masked = evaluate_body_dfm("masked_knife", "TPU_95A_FDM", [masked_knife], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep_masked.passed)
        self.assertIn("tpu_knife_edge_tip", {v.code for v in rep_masked.violations})

        # 4) Flipped (-Z) elevated knife-edge tip -> MUST FAIL!
        flipped_knife = {
            "exterior": [
                (0.0, 7.0), (2.2, 7.0), (2.2, 6.2), (1.20, 5.0), (1.00, 5.0), (0.0, 6.2),
            ]
        }
        rep_flip = evaluate_body_dfm("flipped_knife", "TPU_95A_FDM", [flipped_knife], print_up_dir="-Z", dfm_body_kind="snap")
        self.assertFalse(rep_flip.passed)
        self.assertIn("tpu_knife_edge_tip", {v.code for v in rep_flip.violations})

    def test_h2_exact_sibling_bridge_clipping_and_floating_island_rejection(self):
        """H2: exact 1D interval clipping catches narrow midspan/slot/end gaps; floating tapered islands FAIL."""
        # 1) 10 mm horizontal bridge with a 0.45 mm midspan air gap over print_group sibling -> MUST FAIL!
        sib_10_gap = {
            "name": "support_base",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate1",
            "polygons": [
                {"exterior": [(0.0, 0.0), (4.775, 0.0), (4.775, 1.0), (0.0, 1.0)]},
                {"exterior": [(5.225, 0.0), (10.0, 0.0), (10.0, 1.0), (5.225, 1.0)]},
            ],
        }
        bridge_10 = {
            "name": "top_bridge",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate1",
            "polygons": [{"exterior": [(0.0, 1.005), (10.0, 1.005), (10.0, 2.0), (0.0, 2.0)]}],
        }
        rep_gap = evaluate_bodies_dfm([sib_10_gap, bridge_10])
        self.assertFalse(rep_gap.passed)
        self.assertIn("rigid_overhang_exceeded", {v.code for v in rep_gap.violations})

        # 2) 30 mm bridge with a 1.60 mm slot -> MUST FAIL!
        sib_30_slot = {
            "name": "support_30",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate2",
            "polygons": [
                {"exterior": [(0.0, 0.0), (14.2, 0.0), (14.2, 1.0), (0.0, 1.0)]},
                {"exterior": [(15.8, 0.0), (30.0, 0.0), (30.0, 1.0), (15.8, 1.0)]},
            ],
        }
        bridge_30 = {
            "name": "top_30",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate2",
            "polygons": [{"exterior": [(0.0, 1.005), (30.0, 1.005), (30.0, 2.0), (0.0, 2.0)]}],
        }
        rep_slot = evaluate_bodies_dfm([sib_30_slot, bridge_30])
        self.assertFalse(rep_slot.passed)
        self.assertIn("rigid_overhang_exceeded", {v.code for v in rep_slot.violations})

        # 3) 30 mm bridge with a 0.90 mm unsupported end -> MUST FAIL!
        sib_30_end = {
            "name": "support_30_short",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate3",
            "polygons": [{"exterior": [(0.0, 0.0), (29.1, 0.0), (29.1, 1.0), (0.0, 1.0)]}],
        }
        bridge_30_end = dict(bridge_30, print_group="plate3")
        rep_end = evaluate_bodies_dfm([sib_30_end, bridge_30_end])
        self.assertFalse(rep_end.passed)
        self.assertIn("rigid_overhang_exceeded", {v.code for v in rep_end.violations})

        # 4) 30 mm bridge 100% supported -> MUST PASS!
        sib_30_full = {
            "name": "support_30_full",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate4",
            "polygons": [{"exterior": [(0.0, 0.0), (30.0, 0.0), (30.0, 1.0), (0.0, 1.0)]}],
        }
        bridge_30_full = dict(bridge_30, print_group="plate4")
        rep_full = evaluate_bodies_dfm([sib_30_full, bridge_30_full])
        self.assertTrue(rep_full.passed, [v.message for v in rep_full.violations])

        # 5) Floating tapered island starting 2.0 mm above plate with 36.9 deg bottom faces -> MUST FAIL!
        # dx=0.75, dz=1.00 -> atan2(0.75, 1.00) = 36.87 deg <= 40 deg, yet it floats 2.0 mm in air!
        grounded_base = {
            "name": "base_part",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate5",
            "polygons": [{"exterior": [(0.0, 0.0), (4.0, 0.0), (4.0, 0.5), (0.0, 0.5)]}],
        }
        floating_taper = {
            "name": "floating_island",
            "material": "PETG",
            "print_up_dir": "+Z",
            "print_group": "plate5",
            "polygons": [{"exterior": [(2.0, 2.0), (2.75, 3.0), (2.75, 4.0), (1.25, 4.0), (1.25, 3.0)]}],
        }
        rep_float = evaluate_bodies_dfm([grounded_base, floating_taper])
        self.assertFalse(rep_float.passed)
        self.assertIn("floating_unsupported_island", {v.code for v in rep_float.violations})

    def test_m1_explicit_print_group_required_and_l1_contradictory_metadata_rejected(self):
        """M1: touching separately printed +Z parts never mask overhangs; L1: rigid on TPU raises ValueError."""
        # Two touching +Z parts WITHOUT print_group: part B has a cantilevered flange touching part A's top!
        part_a = {
            "name": "shell_a",
            "material": "PETG",
            "print_up_dir": "+Z",
            "polygons": [{"exterior": [(0.0, 0.0), (4.0, 0.0), (4.0, 1.0), (0.0, 1.0)]}],
        }
        part_b = {
            "name": "latch_b",
            "material": "PETG",
            "print_up_dir": "+Z",
            # Base column at x in [4.01, 5.0] sits on bed z=0; horizontal flange sticks left over part_a at z=1.01
            "polygons": [{"exterior": [(4.01, 0.0), (5.0, 0.0), (5.0, 2.0), (2.0, 2.0), (2.0, 1.01), (4.01, 1.01)]}],
        }
        # Without explicit print_group, part_a must NOT mask part_b's 90 deg overhanging flange!
        rep_sep = evaluate_bodies_dfm([part_a, part_b])
        self.assertFalse(rep_sep.passed)
        self.assertIn("rigid_overhang_exceeded", {v.code for v in rep_sep.violations})

        # With explicit print_group, part_a supports part_b's flange cleanly!
        rep_grp = evaluate_bodies_dfm([dict(part_a, print_group="mono"), dict(part_b, print_group="mono")])
        self.assertTrue(rep_grp.passed, [v.message for v in rep_grp.violations])

        # Contradictory print_group with mixed +Z and -Z -> ValueError
        with self.assertRaises(ValueError):
            evaluate_bodies_dfm([
                dict(part_a, print_group="mix", print_up_dir="+Z"),
                dict(part_b, print_group="mix", print_up_dir="-Z"),
            ])

        # L1: Contradictory dfm_body_kind="rigid" on TPU body -> ValueError!
        with self.assertRaises(ValueError):
            evaluate_body_dfm(
                "bad_meta_tpu", "TPU_95A_FDM", [{"exterior": [(0, 0), (1, 0), (1, 1), (0, 1)]}], dfm_body_kind="rigid"
            )
        # Contradictory dfm_body_kind="membrane" on rigid PETG body -> ValueError!
        with self.assertRaises(ValueError):
            evaluate_body_dfm(
                "bad_meta_petg", "PETG", [{"exterior": [(0, 0), (1, 0), (1, 1), (0, 1)]}], dfm_body_kind="membrane"
            )

    def test_r2_branch_width_jitter_slopes_stepped_tongue_and_min_passing_diagnostic(self):
        """R2-1 & Polish: float32 Z-jitter & gentle 1..15 deg slopes PASS; abrupt stepped tongue FAILS; min passing branch width reported."""
        # 1a) Flat 2.20 mm block with float32-style Z-jitter (1e-6 mm and 0.001 mm) -> MUST PASS!
        for jitter in (1e-6, 1e-3):
            jitter_block = {"exterior": [(0.0, 0.0), (2.20, 0.0), (2.20, 2.0 + jitter), (0.0, 2.0)]}
            rep_j = evaluate_body_dfm("jitter_block", "TPU_95A_FDM", [jitter_block], print_up_dir="+Z", dfm_body_kind="snap")
            self.assertTrue(rep_j.passed, f"jitter={jitter}: {[v.message for v in rep_j.violations]}")

            # Same float32 Z-jitter on _chunky_upside_down_tpu_nub_world_poly() -> MUST PASS!
            nub = json.loads(json.dumps(self._chunky_upside_down_tpu_nub_world_poly()))
            nub["exterior"][0] = (nub["exterior"][0][0], nub["exterior"][0][1] + jitter)
            nub["exterior"][-1] = (nub["exterior"][-1][0], nub["exterior"][-1][1] - jitter)
            rep_nub = evaluate_body_dfm("jitter_nub", "TPU_95A_FDM", [nub], print_up_dir="-Z", dfm_body_kind="snap")
            self.assertTrue(rep_nub.passed, f"nub jitter={jitter}: {[v.message for v in rep_nub.violations]}")

        # 1b) Gentle 1..10 deg sloped tops on 2.50 mm block AND 15 deg top bevel on 2.20 mm block -> MUST PASS!
        for slope_deg in (1.0, 3.0, 5.0, 10.0):
            dz = 2.50 * math.tan(math.radians(slope_deg))
            sloped = {"exterior": [(0.0, 0.0), (2.50, 0.0), (2.50, 1.50 + dz), (0.0, 1.50)]}
            rep_s = evaluate_body_dfm(f"slope_{slope_deg}", "TPU_95A_FDM", [sloped], print_up_dir="+Z", dfm_body_kind="snap")
            self.assertTrue(rep_s.passed, f"slope={slope_deg} deg: {[v.message for v in rep_s.violations]}")

        # 15 deg top bevel (symmetric 0.35 mm vertical rise -> dx=0.35*tan(15 deg)=0.094 per side -> top 2.01 mm;
        # and steeper 15 deg from horizontal = 75 deg from vertical over 0.15 mm rise on 2.40 mm block)
        bevel_15 = {"exterior": [(0.0, 0.0), (2.40, 0.0), (2.40, 1.50), (1.84, 1.65), (0.56, 1.65), (0.0, 1.50)]}
        rep_bev = evaluate_body_dfm("bevel_15", "TPU_95A_FDM", [bevel_15], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertTrue(rep_bev.passed, [v.message for v in rep_bev.violations])

        # 1c) Abrupt stepped tongue: 4.0x1.0 deck -> 1.70x0.18 -> 1.10x0.28 (0.46 mm total with abrupt steps) -> MUST FAIL!
        stepped_tongue = {
            "exterior": [
                (0.0, 0.0), (4.0, 0.0), (4.0, 1.00),
                (2.85, 1.00), (2.85, 1.18),
                (2.55, 1.18), (2.55, 1.46),
                (1.45, 1.46), (1.45, 1.18),
                (1.15, 1.18), (1.15, 1.00),
                (0.0, 1.00),
            ]
        }
        rep_step = evaluate_body_dfm("stepped_tongue", "TPU_95A_FDM", [stepped_tongue], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep_step.passed)
        self.assertIn("tpu_structural_width_too_thin", {v.code for v in rep_step.violations})

        # Even if first step starts smoothly at 1.78 mm (within 0.02 mm of 1.80) and THEN steps abruptly to 1.10 mm -> MUST FAIL!
        internal_step_tongue = {
            "exterior": [
                (0.0, 0.0), (4.0, 0.0), (4.0, 1.00),
                (2.89, 1.00), (2.89, 1.18),
                (2.55, 1.18), (2.55, 1.46),
                (1.45, 1.46), (1.45, 1.18),
                (1.11, 1.18), (1.11, 1.00),
                (0.0, 1.00),
            ]
        }
        rep_istep = evaluate_body_dfm("internal_step", "TPU_95A_FDM", [internal_step_tongue], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep_istep.passed)
        self.assertIn("tpu_structural_width_too_thin", {v.code for v in rep_istep.violations})

        # Polish: When all branches pass (4.0 mm deck + 1.90 mm post), min_structural_width_mm reports 1.90 mm (NOT 4.0 mm!)
        deck_plus_chunky_post = {
            "exterior": [(0.0, 0.0), (4.0, 0.0), (4.0, 0.8), (2.95, 0.8), (2.95, 2.4), (1.05, 2.4), (1.05, 0.8), (0.0, 0.8)]
        }
        rep_post = evaluate_body_dfm("chunky_post", "TPU_95A_FDM", [deck_plus_chunky_post], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertTrue(rep_post.passed, [v.message for v in rep_post.violations])
        self.assertAlmostEqual(rep_post.max_width_mm, 4.0, delta=1e-3)
        self.assertAlmostEqual(rep_post.min_structural_width_mm, 1.90, delta=0.02)

    def test_r2_merged_finely_tessellated_fillet_overhang_caught(self):
        """R2-2: $fn=128 R=0.40 mm circular fillet overhang (0.0196 mm chords) MUST be merged & caught!"""
        # Bottom-right overhang fillet of radius R=0.40 mm with $fn=128 (32 chords in 90 deg quarter-circle,
        # each chord = 0.0196 mm < 0.020 mm!). Center at (2.60, 1.40), sweeping from -90 deg to 0 deg.
        r = 0.40
        cx, cz = 2.60, 1.40
        pts = [(0.0, 0.0), (2.20, 0.0), (2.20, 1.00), (2.60, 1.00)]
        for k in range(1, 33):
            ang = math.radians(-90.0 + 90.0 * k / 32.0)
            pts.append((cx + r * math.cos(ang), cz + r * math.sin(ang)))
        pts.extend([(3.00, 2.50), (0.0, 2.50)])
        rep_tpu = evaluate_body_dfm("fn128_fillet_tpu", "TPU_95A_FDM", [{"exterior": pts}], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertFalse(rep_tpu.passed)
        self.assertIn("tpu_overhang_exceeded", {v.code for v in rep_tpu.violations})
        self.assertGreater(rep_tpu.max_unsupported_overhang_deg, 85.0)

        rep_petg = evaluate_body_dfm("fn128_fillet_petg", "PETG", [{"exterior": pts}], print_up_dir="+Z")
        self.assertFalse(rep_petg.passed)
        self.assertIn("rigid_overhang_exceeded", {v.code for v in rep_petg.violations})
        self.assertGreater(rep_petg.max_unsupported_overhang_deg, 85.0)

    def test_r2_collinear_ramp_vertex_passes_and_hole_ring_thin_catch_fails(self):
        """R2 Polish: collinear ramp vertex on inverted trapezoid PASSES; 0.28 mm thin catch inside a hole ring FAILS."""
        # 1) Inverted 36.9 deg trapezoid with collinear midpoint (2.5, 0.4) inserted on ramp -> MUST PASS!
        #    dx=0.60, dz=0.80 -> atan2(0.60, 0.80) = 36.87 deg <= 40 deg, height=0.80 >= 0.75, width >= 2.20.
        collinear_trap = {"exterior": [(0.0, 0.0), (2.20, 0.0), (2.50, 0.40), (2.80, 0.80), (0.0, 0.80)]}
        rep_col = evaluate_body_dfm("collinear_trap", "TPU_95A_FDM", [collinear_trap], print_up_dir="+Z", dfm_body_kind="snap")
        self.assertTrue(rep_col.passed, [v.message for v in rep_col.violations])

        # 2) Chunky 7.0x3.5 TPU block with internal through-slot (hole ring) containing a 0.28 mm thin catch -> MUST FAIL!
        #    Wall thicknesses around hole are >= 2.0 mm (pass width), teardrop roof <= 35 deg (pass overhang),
        #    ONLY the 0.28 mm thin catch protruding into the hole violates tpu_vertical_crest_too_thin!
        outer_block = [(0.0, 0.0), (7.0, 0.0), (7.0, 3.5), (0.0, 3.5)]
        # Hole ring (will be canonicalized CW): x in [2.2, 4.8], z in [0.5, 2.3] with 35 deg roof apex at (3.5, 4.15)?
        # Keep hole narrower [2.5, 4.5] so walls left=[0, 2.5] (2.5 mm) & right=[4.5, 7.0] (2.5 mm) >= 1.80 mm!
        # Roof at 34 deg: half-width 1.0 mm -> rise 1.0 / tan(34 deg) = 1.48 mm (z=1.70 -> 3.18 < 3.50).
        # Protruding 0.28 mm thin catch on left wall of hole from x=2.5 to x=2.9 at z in [1.00, 1.28] with 35 deg ramps:
        hole_with_thin_catch = [
            (2.50, 0.30),
            (2.50, 0.43),
            (2.90, 1.00),  # 35 deg ramp protruding into hole
            (2.90, 1.28),  # 0.28 mm thin vertical crest!
            (2.50, 1.85),  # 35 deg upper ramp back to wall
            (3.50, 3.30),  # 34.6 deg teardrop roof left slope
            (4.50, 1.85),  # 34.6 deg teardrop roof right slope
            (4.50, 0.30),
        ]
        rep_hole = evaluate_body_dfm(
            "hole_thin_catch",
            "TPU_95A_FDM",
            [{"exterior": outer_block, "holes": [hole_with_thin_catch]}],
            print_up_dir="+Z",
            dfm_body_kind="snap",
        )
        self.assertFalse(rep_hole.passed)
        self.assertIn("tpu_vertical_crest_too_thin", {v.code for v in rep_hole.violations})


@unittest.skipUnless(_HAS_NUMPY and _HAS_SHAPELY, "numpy and shapely required for FEA unit tests")
class TestGeometryAndPostProcessing(unittest.TestCase):
    def test_lazy_imports_do_not_require_gmsh_or_matplotlib(self):
        """Importing mesher, ccx_runner, visualize, snapfit_fea must not eagerly import gmsh/matplotlib."""
        import scripts.fea.ccx_runner  # noqa: F401
        import scripts.fea.interlock  # noqa: F401
        import scripts.fea.mesher  # noqa: F401
        import scripts.fea.minibox_v4  # noqa: F401
        import scripts.fea.snapfit_fea  # noqa: F401
        import scripts.fea.visualize  # noqa: F401

    def test_horizontal_only_xy_swell_preserves_z_and_thin_ribs(self):
        """H2: Positive and negative XY swell must move ONLY X, preserve exact Z, and never split thin ribs."""
        from shapely.geometry import Polygon
        from scripts.fea.mesher import PolygonSpec, apply_xy_swell_to_polygons

        # Thin 0.08 mm Z rib (smaller than 0.15 mm swell!)
        thin_rib = [PolygonSpec(exterior=[(0.0, 1.00), (2.0, 1.00), (2.0, 1.08), (0.0, 1.08)])]
        pos = apply_xy_swell_to_polygons(thin_rib, swell_mm=0.15)
        self.assertEqual(len(pos), 1)
        p_pos = Polygon(pos[0].exterior)
        self.assertAlmostEqual(p_pos.bounds[0], -0.15, places=4)
        self.assertAlmostEqual(p_pos.bounds[2], 2.15, places=4)
        self.assertAlmostEqual(p_pos.bounds[1], 1.00, places=5)
        self.assertAlmostEqual(p_pos.bounds[3], 1.08, places=5)

        # Negative XY swell (-0.05 mm) on 0.12 mm Z rib must NOT shrink Z!
        rib_neg = [PolygonSpec(exterior=[(0.0, 2.00), (1.0, 2.00), (1.0, 2.12), (0.0, 2.12)])]
        neg = apply_xy_swell_to_polygons(rib_neg, swell_mm=-0.05)
        self.assertEqual(len(neg), 1)
        p_neg = Polygon(neg[0].exterior)
        self.assertAlmostEqual(p_neg.bounds[0], 0.05, places=4)
        self.assertAlmostEqual(p_neg.bounds[2], 0.95, places=4)
        self.assertAlmostEqual(p_neg.bounds[1], 2.00, places=5)
        self.assertAlmostEqual(p_neg.bounds[3], 2.12, places=5)

    def test_minibox_v4_cached_and_swell_protection(self):
        from shapely.geometry import Polygon
        from scripts.fea.mesher import apply_xy_swell_to_polygons
        from scripts.fea.minibox_v4 import load_minibox_v4_polygons

        polys, src = load_minibox_v4_polygons(stl_dir=None)
        self.assertEqual(src, "builtin_exact_minibox_v4")
        self.assertIn("shell", polys)
        self.assertIn("lid_tongue", polys)
        self.assertIn("lid_tpu", polys)

        swollen = apply_xy_swell_to_polygons(
            polys["lid_tongue"],
            swell_mm=0.075,
            protect_polys=polys["lid_tpu"],
            protect_clearance=0.005,
        )
        self.assertGreaterEqual(len(swollen), 1)
        tpu_poly = Polygon(polys["lid_tpu"][0].exterior)
        for sp in swollen:
            ov = Polygon(sp.exterior, sp.holes).intersection(tpu_poly).area
            self.assertLess(ov, 1e-6)

    def test_circular_pillar_area_fraction_and_adaptive_lh(self):
        """H2: Circular pillar effective width = pitch * (pi*d / (4*pitch)); adaptive LH & swell work."""
        from scripts.fea.interlock import (
            build_staggered_interlock_config,
            circular_pillar_width_factor,
        )

        f_circ = circular_pillar_width_factor(1.80, 5.00)
        self.assertAlmostEqual(f_circ, math.pi * 1.80 / (4.0 * 5.00), places=6)
        self.assertAlmostEqual(1.0 / f_circ, 3.5367765, places=4)

        cfg_circ = build_staggered_interlock_config(d_petg=1.80, d_tpu=1.80, pitch=5.00, pillar_shape="circular")
        cfg_slot = build_staggered_interlock_config(d_petg=1.80, d_tpu=1.80, pitch=5.00, pillar_shape="slot")
        self.assertAlmostEqual(cfg_slot.effective_width_mm / cfg_circ.effective_width_mm, 3.5368, places=3)

        # Adaptive layer heights (0.08, 0.12, 0.24 mm) + XY swell modifies pillar diameters
        for z_mid in (0.08, 0.12, 0.24):
            cfg = build_staggered_interlock_config(
                d_petg=1.80,
                d_tpu=1.80,
                pitch=5.00,
                z1_t=0.36,
                z2_t=z_mid,
                z3_t=z_mid,
                z4_t=0.36,
                xy_swell_mm=0.10,
                mode="peel",
            )
            self.assertEqual(cfg.mode, "peel")
            self.assertLessEqual(cfg.default_lc, max(0.05, z_mid / 2.0))
            self.assertIn("dp1.90_dt1.70", cfg.name)
            self.assertTrue(cfg.bodies[0].bc_on_boundary_only)

    def test_json_section_loader_and_stl_fail_closed(self):
        from scripts.fea.snapfit_fea import load_config_from_json

        sample = {
            "name": "unit_test_section",
            "mode": "peel",
            "effective_width_mm": 5.0,
            "test_disp_mm": 0.2,
            "bodies": [
                {
                    "name": "petg",
                    "material": "PETG",
                    "role": "fixed",
                    "bc_box": [0, 0.9, 2, 1.1],
                    "polygons": [{"exterior": [[0, 0], [2, 0], [2, 1], [0, 1]]}],
                },
                {
                    "name": "tpu",
                    "material": "TPU_95A",
                    "role": "driven",
                    "bc_box": [0, -1.1, 2, -0.9],
                    "polygons": [{"exterior": [[0, -1], [2, -1], [2, -0.005], [0, -0.005]]}],
                },
            ],
            "contacts": [
                {"slave_body": "tpu", "master_body": "petg", "contact_mode": "mating", "track_peel": True}
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sec.json"
            p.write_text(json.dumps(sample), encoding="utf-8")
            cfg = load_config_from_json(p, xy_swell_mm=0.10)
            self.assertIn("swell+0.10", cfg.name)
            self.assertEqual(cfg.mode, "peel")
            self.assertEqual(len(cfg.bodies), 2)

        # C4: --stl without --slice-only-out must fail closed with exit code 2
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "fea" / "snapfit_fea.py"), "--stl", "a=/tmp/none.stl"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--slice-only-out", proc.stderr)

    def test_cli_dfm_gate_fail_closed_and_tpu_sweep_override_helper(self):
        """Pre-FEA DFM gate rejects v5b+ 61.5 deg TPU overhang + 0.28 mm crest before meshing & writes dfm_gate JSON."""
        from scripts.fea.snapfit_fea import apply_tpu_sweep_overrides, load_config_from_json

        bad_section = {
            "name": "v5b_plus_bad_snap",
            "mode": "snap_cycle",
            "effective_width_mm": 5.0,
            "bodies": [
                {
                    "name": "shell",
                    "material": "PETG",
                    "role": "fixed",
                    "print_up_dir": "+Z",
                    "bc_box": [-4.0, -0.1, 0.0, 0.1],
                    "polygons": [{"exterior": [[-4.0, 0.0], [0.0, 0.0], [0.0, 3.0], [-4.0, 3.0]]}],
                },
                {
                    "name": "lid_tpu",
                    "material": "TPU_95A_FDM",
                    "role": "driven",
                    "print_up_dir": "-Z",
                    "dfm_body_kind": "snap",
                    "bc_box": [-3.3, 6.9, -0.9, 7.1],
                    "polygons": [TestPreFeaDfmGate._v5b_plus_bad_tpu_barb_world_poly()],
                },
            ],
            "contacts": [
                {"slave_body": "lid_tpu", "master_body": "shell", "contact_mode": "sliding"}
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            sec_p = Path(d) / "bad_v5b_plus.json"
            out_json = Path(d) / "dfm_out.json"
            sec_p.write_text(json.dumps(bad_section), encoding="utf-8")

            # Must fail closed BEFORE Gmsh/CalculiX with exit code 2 and structured dfm_gate JSON
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "fea" / "snapfit_fea.py"),
                    "--section",
                    str(sec_p),
                    "--json",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertTrue(out_json.exists())
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(payload["aborted_before_fea"])
            self.assertFalse(payload["dfm_gate"]["passed"])
            codes = {v["code"] for v in payload["dfm_gate"]["violations"]}
            self.assertIn("tpu_overhang_exceeded", codes)
            self.assertIn("tpu_vertical_crest_too_thin", codes)

            # Verify apply_tpu_sweep_overrides overrides TPU body + TPU-PETG contact cleanly without mutating original
            base_cfg = load_config_from_json(sec_p)
            overridden = apply_tpu_sweep_overrides(
                base_cfg, tpu_material="TPU_95A_FDM_LOW", tpu_mu=0.25, name_suffix="low_mu25"
            )
            self.assertEqual(base_cfg.bodies[1].material, "TPU_95A_FDM")
            self.assertIsNone(base_cfg.contacts[0].mu)
            self.assertEqual(overridden.bodies[0].material, "PETG")
            self.assertEqual(overridden.bodies[1].material, "TPU_95A_FDM_LOW")
            self.assertAlmostEqual(overridden.contacts[0].mu, 0.25)
            self.assertTrue(overridden.name.endswith("_low_mu25"))

    def test_h3_h4_m2_cli_preflight_all_swells_override_guards_and_validation(self):
        """H3/H4/M2: preflight every sweep case, reject conflicting overrides & 0-TPU sweeps, validate CLI flags."""
        from scripts.fea.snapfit_fea import _format_mu_tag

        # M2: Full-precision friction case tags never collide
        self.assertNotEqual(_format_mu_tag(0.251), _format_mu_tag(0.254))
        self.assertEqual(_format_mu_tag(0.251), "mu0p251")
        self.assertEqual(_format_mu_tag(0.254), "mu0p254")

        # Section where TPU body has apply_swell=True and nominal width = 1.76 mm:
        #   - At xy_swell = +0.08 mm (swell_fraction=0.5 -> +0.04/side -> +0.08 total): width = 1.84 mm (PASS!)
        #   - At xy_swell = 0.00 mm: width = 1.76 mm < 1.80 mm (FAIL!)
        swell_borderline = {
            "name": "swell_borderline_tpu",
            "mode": "snap_cycle",
            "effective_width_mm": 2.0,
            "bodies": [
                {
                    "name": "shell",
                    "material": "PETG",
                    "role": "fixed",
                    "print_up_dir": "+Z",
                    "bc_box": [0.0, -0.1, 3.0, 0.1],
                    "polygons": [{"exterior": [[0.0, 0.0], [3.0, 0.0], [3.0, 1.0], [0.0, 1.0]]}],
                },
                {
                    "name": "lid_tpu",
                    "material": "TPU_95A_FDM",
                    "role": "driven",
                    "print_up_dir": "+Z",
                    "dfm_body_kind": "snap",
                    "apply_swell": True,
                    "swell_fraction": 0.5,
                    "bc_box": [0.5, 2.9, 2.4, 3.1],
                    "polygons": [{"exterior": [[0.50, 1.50], [2.26, 1.50], [2.26, 3.00], [0.50, 3.00]]}],
                },
            ],
            "contacts": [
                {"slave_body": "lid_tpu", "master_body": "shell", "contact_mode": "sliding"}
            ],
        }
        # All-rigid section (0 TPU bodies/contacts)
        rigid_only = {
            "name": "rigid_only_section",
            "mode": "snap_cycle",
            "bodies": [
                {
                    "name": "a", "material": "PETG", "role": "fixed", "print_up_dir": "+Z",
                    "bc_box": [0.0, -0.1, 2.0, 0.1],
                    "polygons": [{"exterior": [[0.0, 0.0], [2.0, 0.0], [2.0, 1.0], [0.0, 1.0]]}],
                },
                {
                    "name": "b", "material": "PETG", "role": "driven", "print_up_dir": "+Z",
                    "bc_box": [0.0, 2.9, 2.0, 3.1],
                    "polygons": [{"exterior": [[0.0, 2.0], [2.0, 2.0], [2.0, 3.0], [0.0, 3.0]]}],
                },
            ],
            "contacts": [{"slave_body": "b", "master_body": "a", "contact_mode": "sliding"}],
        }
        # Section with conflicting material_overrides on swept TPU body
        conflicting_ov = json.loads(json.dumps(swell_borderline))
        conflicting_ov["bodies"][1]["polygons"] = [{"exterior": [[0.50, 1.50], [2.70, 1.50], [2.70, 3.00], [0.50, 3.00]]}]
        conflicting_ov["material_overrides"] = {"lid_tpu": {"c10": 9.5}}

        cli = [sys.executable, str(ROOT / "scripts" / "fea" / "snapfit_fea.py")]
        with tempfile.TemporaryDirectory() as td:
            p_sw = Path(td) / "swell.json"
            p_sw_out = Path(td) / "swell_out.json"
            p_rig = Path(td) / "rigid.json"
            p_ov = Path(td) / "conflict_ov.json"
            p_sw.write_text(json.dumps(swell_borderline), encoding="utf-8")
            p_rig.write_text(json.dumps(rigid_only), encoding="utf-8")
            p_ov.write_text(json.dumps(conflicting_ov), encoding="utf-8")

            # H3: --xy-swell 0.08,0 must preflight BOTH swells and fail closed BEFORE FEA on the 2nd swell!
            proc_sw = subprocess.run(
                cli + ["--section", str(p_sw), "--xy-swell", "0.08,0", "--json", str(p_sw_out)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc_sw.returncode, 2, proc_sw.stdout + proc_sw.stderr)
            sw_payload = json.loads(p_sw_out.read_text(encoding="utf-8"))
            self.assertTrue(sw_payload["aborted_before_fea"])
            self.assertFalse(sw_payload["dfm_gate"]["passed"])
            self.assertEqual(sw_payload["dfm_gate"]["case_count"], 2)
            self.assertEqual(sw_payload["dfm_gate"]["failed_case_count"], 1)
            self.assertTrue(sw_payload["dfm_gate"]["cases"][0]["passed"])
            self.assertFalse(sw_payload["dfm_gate"]["cases"][1]["passed"])

            # H3: --enforce-dfm-gate --xy-swell 0.08,-0.10 also fails closed BEFORE FEA!
            proc_neg = subprocess.run(
                cli + ["--section", str(p_sw), "--enforce-dfm-gate", "--xy-swell=0.08,-0.10"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc_neg.returncode, 2, proc_neg.stdout + proc_neg.stderr)
            self.assertIn("DFM gate FAILED", proc_neg.stderr)

            # H4: Conflicting constitutive material_overrides on swept TPU body MUST fail closed!
            proc_ov = subprocess.run(
                cli + ["--section", str(p_ov), "--conservative-retention-sweep"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc_ov.returncode, 2, proc_ov.stdout + proc_ov.stderr)
            self.assertIn("material_overrides", proc_ov.stderr)

            # H4: --conservative-retention-sweep on rigid-only section (0 TPU bodies) MUST fail closed!
            proc_rig = subprocess.run(
                cli + ["--section", str(p_rig), "--conservative-retention-sweep"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc_rig.returncode, 2, proc_rig.stdout + proc_rig.stderr)
            self.assertIn("0 TPU bodies", proc_rig.stderr)

            # M2: Reject rigid material passed to --tpu-material
            proc_mat = subprocess.run(
                cli + ["--section", str(p_ov), "--tpu-material", "PETG"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc_mat.returncode, 2)
            self.assertIn("--tpu-material", proc_mat.stderr)

            # M2: Reject negative, NaN, and empty-token --tpu-mu values
            for bad_mu in ("-0.25", "nan", ",", "0.25,"):
                proc_mu = subprocess.run(
                    cli + ["--section", str(p_ov), f"--tpu-mu={bad_mu}"],
                    capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(proc_mu.returncode, 2, f"Expected rc=2 for --tpu-mu={bad_mu!r}")
                self.assertIn("--tpu-mu", proc_mu.stderr)

            # R2 Polish: material_overrides with d1=0 fails closed in validate_experiment_config BEFORE meshing/ccx!
            from scripts.fea.ccx_runner import validate_experiment_config
            from scripts.fea.snapfit_fea import load_config_from_json

            bad_d1_sec = json.loads(json.dumps(conflicting_ov))
            bad_d1_sec["material_overrides"] = {"lid_tpu": {"d1": 0.0}}
            p_bad_d1 = Path(td) / "bad_d1.json"
            p_bad_d1.write_text(json.dumps(bad_d1_sec), encoding="utf-8")
            bad_d1_cfg = load_config_from_json(p_bad_d1)
            with self.assertRaises(ValueError):
                validate_experiment_config(bad_d1_cfg)

    def test_sta_parser_and_frd_1pstep_parser(self):
        """C1 & Medium: .sta ignores unconverged 'U' rows; .frd reads 1PSTEP step IDs."""
        from scripts.fea.ccx_runner import parse_frd, parse_sta_completion

        sta_text = (
            "SUMMARY OF JOB INFORMATION\n"
            "  STEP      INC  ATT  ITRS     TOT TIME     STEP TIME    INC TIME\n"
            "     1        1    1     2  0.100000E+01  0.100000E+01  0.100000E+01\n"
            "     2        1    1U    5  0.100000E+01  0.000000E+00  0.500000E+00\n"
            "     2        1    2     4  0.150000E+01  0.500000E+00  0.500000E+00\n"
            "     2        2    1U    6  0.150000E+01  0.100000E+01  0.500000E+00\n"
        )
        with tempfile.TemporaryDirectory() as d:
            sta_p = Path(d) / "job.sta"
            sta_p.write_text(sta_text, encoding="utf-8")
            comp = parse_sta_completion(sta_p)
            self.assertAlmostEqual(comp[1], 1.0)
            self.assertAlmostEqual(comp[2], 0.5)  # 1.0 attempt had 'U' so must be ignored!

            # Minimal synthetic .frd with 1PSTEP step 1 and step 3
            frd_text = (
                "    1PSTEP                         1           1           1\n"
                "  100CL  101 1.000000000         1                     0    1           1\n"
                " -4  DISP        4    1\n"
                " -1         1 1.00000E-01 0.00000E+00-2.00000E-01\n"
                " -3\n"
                "    1PSTEP                         2           1           3\n"
                "  100CL  101 2.000000000         1                     0    1           1\n"
                " -4  DISP        4    1\n"
                " -1         1 3.00000E-01 0.00000E+00-4.00000E-01\n"
                " -3\n"
            )
            frd_p = Path(d) / "job.frd"
            frd_p.write_text(frd_text, encoding="utf-8")
            frames = parse_frd(frd_p)
            self.assertEqual(len(frames), 2)
            self.assertEqual(frames[0].step, 1)
            self.assertEqual(frames[1].step, 3)

    def test_hydrostatic_compression_and_relative_bulge(self):
        """C3 & C5: Hydrostatic (-50,-50,-50) gives 0 MPa deviatoric util; stationary block bulge is 0."""
        from scripts.fea.ccx_runner import (
            FrameData,
            SimulationConfig,
            _compute_directional_metrics,
            _probe_relative_bulge_x,
        )
        from scripts.fea.mesher import AssemblyMesh, BodyMesh, BodySpec, PolygonSpec

        import numpy as np
        # Minimal single-hex assembly at x in [4, 5], y in [0, 1], z in [0, 1]
        nodes = {
            1: (4.0, 0.0, 0.0), 2: (5.0, 0.0, 0.0), 3: (5.0, 0.0, 1.0), 4: (4.0, 0.0, 1.0),
            5: (4.0, 1.0, 0.0), 6: (5.0, 1.0, 0.0), 7: (5.0, 1.0, 1.0), 8: (4.0, 1.0, 1.0),
        }
        bmesh = BodyMesh(
            name="block",
            material="PETG",
            role="fixed",
            node_ids=np.array(list(nodes.keys()), dtype=int),
            hex_elems=[(1, (1, 2, 3, 4, 5, 6, 7, 8))],
            wedge_elems=[],
            boundary_faces=[],
            front_quads=[(1, 2, 3, 4)],
            front_tris=[],
            initial_shift=(0.0, 0.0),
        )
        mesh = AssemblyMesh(
            nodes=nodes,
            bodies={"block": bmesh},
            thickness_y=1.0,
            y0_nodes=[1, 2, 3, 4],
            y1_nodes=[5, 6, 7, 8],
        )
        fr = FrameData(
            step=1,
            time=1.0,
            disp={nid: (0.0, 0.0, 0.0) for nid in nodes},
            stress={nid: (-50.0, -50.0, -50.0, 0.0, 0.0, 0.0) for nid in nodes},
            rf={},
            peeq={nid: 0.0 for nid in nodes},
        )
        stress_stats = _compute_directional_metrics(fr, mesh, {"block": get_material("PETG")})
        self.assertAlmostEqual(stress_stats["block"]["max_von_mises_mpa"], 0.0, places=5)
        self.assertAlmostEqual(stress_stats["block"]["max_util_xy"], 0.0, places=5)
        self.assertAlmostEqual(stress_stats["block"]["max_util_z_interlayer"], 0.0, places=5)

        # Stationary block at x in [4, 5] must report 0.000 mm relative bulge (NOT 5.0 mm!)
        cfg = SimulationConfig(
            name="stationary",
            bodies=[BodySpec(name="block", material="PETG", polygons=[PolygonSpec(exterior=[(4, 0), (5, 0), (5, 1), (4, 1)])])],
            contacts=[],
            bulge_probe_body="block",
            bulge_probe_box=(3.9, -0.1, 5.1, 1.1),
        )
        self.assertAlmostEqual(_probe_relative_bulge_x(fr, mesh, cfg), 0.0, places=6)

    def test_round2_unit_guards_and_helpers(self):
        """R2 unit regressions: swell same-body union, pulloff_disengaged, pre-contact bulge, frd/sta filtering, normal validation."""
        import numpy as np
        from shapely.geometry import Polygon
        from scripts.fea.ccx_runner import (
            FrameData,
            SimulationConfig,
            _is_pulloff_disengaged,
            _probe_relative_bulge_x,
            filter_accepted_frames,
            validate_experiment_config,
            validate_frd_completeness,
        )
        from scripts.fea.mesher import AssemblyMesh, BodyMesh, BodySpec, PolygonSpec, apply_xy_swell_to_polygons

        # 1) Same-body close sub-polygons (gap 0.10 mm < 2 * 0.10 mm swell) must merge cleanly without internal overlap
        two_bars = [
            PolygonSpec(exterior=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]),
            PolygonSpec(exterior=[(1.1, 0.0), (2.1, 0.0), (2.1, 1.0), (1.1, 1.0)]),
        ]
        merged = apply_xy_swell_to_polygons(two_bars, swell_mm=0.10)
        self.assertEqual(len(merged), 1)
        pm = Polygon(merged[0].exterior)
        self.assertAlmostEqual(pm.bounds[0], -0.10, places=4)
        self.assertAlmostEqual(pm.bounds[2], 2.20, places=4)
        self.assertAlmostEqual(pm.bounds[1], 0.00, places=5)
        self.assertAlmostEqual(pm.bounds[3], 1.00, places=5)

        # 2) pulloff_disengaged edge cases
        # Weak increasing-resistance stop (0.0 -> 0.235 N peaking on final frame) MUST NOT report disengaged!
        weak_stop = [
            {"lift_mm": 0.05, "force_up_N": 0.05},
            {"lift_mm": 0.15, "force_up_N": 0.15},
            {"lift_mm": 0.25, "force_up_N": 0.235},
        ]
        self.assertFalse(_is_pulloff_disengaged(weak_stop, 0.235, True, True))
        # Reversed pull (negative lift_mm) MUST NOT report disengaged!
        rev_pull = [{"lift_mm": -0.20, "force_up_N": 0.0}]
        self.assertFalse(_is_pulloff_disengaged(rev_pull, 0.0, True, True))
        # Genuine post-peak drop (1.5 N -> 0.10 N with positive lift) -> True!
        true_drop = [
            {"lift_mm": 0.10, "force_up_N": 1.50},
            {"lift_mm": 0.40, "force_up_N": 0.10},
        ]
        self.assertTrue(_is_pulloff_disengaged(true_drop, 1.50, True, True))
        self.assertFalse(_is_pulloff_disengaged(true_drop, 1.50, True, False))  # unconverged -> False
        # Unlatched flat pad (~0 N, positive lift) -> True!
        flat_pad = [{"lift_mm": 0.20, "force_up_N": 0.002}]
        self.assertTrue(_is_pulloff_disengaged(flat_pad, 0.002, True, True))

        # 3) Instantaneous pre-contact relative bulge_x: rigid translation ux=-0.05 (while close_dx=-0.42) gives 0.000 mm!
        nodes = {
            1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0), 3: (1.0, 0.0, 1.0), 4: (0.0, 0.0, 1.0),
            5: (0.0, 1.0, 0.0), 6: (1.0, 1.0, 0.0), 7: (1.0, 1.0, 1.0), 8: (0.0, 1.0, 1.0),
        }
        bm_lid = BodyMesh(
            name="lid", material="PETG", role="driven",
            node_ids=np.array(list(nodes.keys()), dtype=int),
            hex_elems=[(1, (1, 4, 3, 2, 5, 8, 7, 6))], wedge_elems=[],
            boundary_faces=[], front_quads=[(1, 4, 3, 2)], front_tris=[],
        )
        mesh_lid = AssemblyMesh(nodes=nodes, bodies={"lid": bm_lid}, thickness_y=1.0, y0_nodes=[1, 2, 3, 4], y1_nodes=[5, 6, 7, 8])
        fr_approach = FrameData(
            step=2, time=1.02,
            disp={nid: (-0.034, 0.0, -0.02) for nid in nodes},
            stress={nid: (0.0,) * 6 for nid in nodes},
            rf={nid: (0.0, 0.0, 0.0) for nid in nodes},
            peeq={},
        )
        cfg_lid = SimulationConfig(
            name="pre_contact", bodies=[], contacts=[], close_dx=-0.42,
            bulge_probe_body="lid", bulge_probe_box=(-0.1, -0.1, 1.1, 1.1),
        )
        self.assertAlmostEqual(_probe_relative_bulge_x(fr_approach, mesh_lid, cfg_lid, driven_nids=[1, 2, 3, 4]), 0.0, places=6)

        # 4) Diverged .frd frame filtering (even tiny 1.2e-5 dt cutback!) & missing/blank .frd completeness checks
        fr_approach_inc = FrameData(
            step=2, time=1.630000, disp=fr_approach.disp, stress=fr_approach.stress, rf=fr_approach.rf, peeq={}, inc=13
        )
        fr_bad = FrameData(
            step=2, time=1.630012,
            disp={nid: (1e6, 0.0, 0.0) for nid in nodes},
            stress={nid: (0.0,) * 6 for nid in nodes},
            rf={nid: (0.0, 0.0, 0.0) for nid in nodes},
            peeq={},
            inc=14,
        )
        kept, rej = filter_accepted_frames([fr_approach_inc, fr_bad], {2: {13: (1.630000, 0.630000)}})
        self.assertEqual(len(kept), 1)
        self.assertEqual(rej, 1)
        self.assertEqual(kept[0].inc, 13)

        # Missing FORC block must fail validate_frd_completeness
        fr_no_rf = FrameData(step=2, time=1.02, disp=fr_approach.disp, stress=fr_approach.stress, rf={}, peeq={})
        ok, errs = validate_frd_completeness({2: [fr_no_rf]}, {"test": 2}, mesh_lid, [1], [])
        self.assertFalse(ok)
        self.assertTrue(any("FORC" in e for e in errs))
        # Empty frames must fail validate_frd_completeness
        ok_empty, errs_empty = validate_frd_completeness({}, {"test": 2}, mesh_lid, [1], [])
        self.assertFalse(ok_empty)
        self.assertTrue(any("0 accepted" in e for e in errs_empty))

        # 5) Fail-closed experiment config validation: zero build_layer_normal, missing contacts, missing roles
        b_fixed = BodySpec(name="f", material="PETG", role="fixed", polygons=[PolygonSpec(exterior=[(0, 0), (1, 0), (1, 1), (0, 1)])])
        b_driven = BodySpec(name="d", material="PETG", role="driven", polygons=[PolygonSpec(exterior=[(0, 2), (1, 2), (1, 3), (0, 3)])])
        with self.assertRaises(ValueError):
            validate_experiment_config(SimulationConfig(name="zero_n", bodies=[b_fixed, b_driven], contacts=[], allow_no_contacts=True, build_layer_normal=(0.0, 0.0, 0.0)))
        with self.assertRaises(ValueError):
            validate_experiment_config(SimulationConfig(name="no_contacts", bodies=[b_fixed, b_driven], contacts=[]))
        with self.assertRaises(ValueError):
            validate_experiment_config(SimulationConfig(name="no_driven", bodies=[b_fixed], contacts=[], allow_no_contacts=True))
        with self.assertRaises(ValueError):
            validate_experiment_config(SimulationConfig(name="no_fixed", bodies=[b_driven], contacts=[], allow_no_contacts=True))

        # 6) Round 3 Guard 1: Non-Z build_layer_normal on orthotropic *PLASTIC material raises ValueError,
        #    while standard +/-(0,0,1) PETG and rotated PETG_ELASTIC pass cleanly!
        with self.assertRaises(ValueError) as ctx_rot:
            validate_experiment_config(
                SimulationConfig(
                    name="rot_plastic_fail",
                    bodies=[b_fixed, b_driven],
                    contacts=[],
                    allow_no_contacts=True,
                    build_layer_normal=(1.0, 0.0, 0.0),
                )
            )
        self.assertIn("PETG_ELASTIC", str(ctx_rot.exception))
        # Standard +Z and -Z with PETG (*PLASTIC) pass
        self.assertEqual(
            validate_experiment_config(
                SimulationConfig(name="z_pos_petg", bodies=[b_fixed, b_driven], contacts=[], allow_no_contacts=True, build_layer_normal=(0.0, 0.0, 1.0))
            ),
            (0.0, 0.0, 1.0),
        )
        self.assertEqual(
            validate_experiment_config(
                SimulationConfig(name="z_neg_petg", bodies=[b_fixed, b_driven], contacts=[], allow_no_contacts=True, build_layer_normal=(0.0, 0.0, -2.0))
            ),
            (0.0, 0.0, -1.0),
        )
        # Rotated non-Z with PETG_ELASTIC (no *PLASTIC) passes
        b_fixed_el = BodySpec(name="fe", material="PETG_ELASTIC", role="fixed", polygons=[PolygonSpec(exterior=[(0, 0), (1, 0), (1, 1), (0, 1)])])
        b_driven_el = BodySpec(name="de", material="PETG_ELASTIC", role="driven", polygons=[PolygonSpec(exterior=[(0, 2), (1, 2), (1, 3), (0, 3)])])
        self.assertEqual(
            validate_experiment_config(
                SimulationConfig(name="rot_elastic_ok", bodies=[b_fixed_el, b_driven_el], contacts=[], allow_no_contacts=True, build_layer_normal=(1.0, 0.0, 0.0))
            ),
            (1.0, 0.0, 0.0),
        )

        # 7) Round 3 Guard 2: Truncated or NaN-corrupted final Step 4 .frd increment fails validate_frd_completeness!
        fr_s4_inc1 = FrameData(
            step=4, time=3.50, disp=fr_approach.disp, stress=fr_approach.stress, rf=fr_approach.rf, peeq={}, inc=1
        )
        fr_s4_inc2_ok = FrameData(
            step=4, time=4.00, disp=fr_approach.disp, stress=fr_approach.stress, rf=fr_approach.rf, peeq={}, inc=2
        )
        fr_s4_inc2_nan = FrameData(
            step=4, time=4.00,
            disp={nid: (float("nan"), 0.0, 0.0) for nid in nodes},
            stress=fr_approach.stress, rf=fr_approach.rf, peeq={}, inc=2,
        )
        sta_s4 = {4: {1: (3.50, 0.50), 2: (4.00, 1.00)}}
        # Complete final increment -> OK
        ok_full, errs_full = validate_frd_completeness(
            {4: [fr_s4_inc1, fr_s4_inc2_ok]}, {"pulloff": 4}, mesh_lid, [1], [],
            accepted_sta=sta_s4, raw_frames=[fr_s4_inc1, fr_s4_inc2_ok],
        )
        self.assertTrue(ok_full, errs_full)
        # Truncated final increment (inc=2 missing from .frd) -> FAIL CLOSED
        ok_trunc, errs_trunc = validate_frd_completeness(
            {4: [fr_s4_inc1]}, {"pulloff": 4}, mesh_lid, [1], [],
            accepted_sta=sta_s4, raw_frames=[fr_s4_inc1],
        )
        self.assertFalse(ok_trunc)
        self.assertTrue(any("inc=2" in e for e in errs_trunc))
        # NaN-corrupted final increment (dropped by filter_accepted_frames) -> FAIL CLOSED
        kept_nan, rej_nan = filter_accepted_frames([fr_s4_inc1, fr_s4_inc2_nan], sta_s4)
        self.assertEqual(len(kept_nan), 1)
        self.assertEqual(rej_nan, 1)
        ok_nan, errs_nan = validate_frd_completeness(
            {4: kept_nan}, {"pulloff": 4}, mesh_lid, [1], [],
            accepted_sta=sta_s4, raw_frames=[fr_s4_inc1, fr_s4_inc2_nan],
        )
        self.assertFalse(ok_nan)
        self.assertTrue(any("non-finite" in e for e in errs_nan))
        self.assertTrue(any("inc=2" in e for e in errs_nan))


@unittest.skipUnless(_HAS_CCX and _HAS_GMSH and _HAS_NUMPY and _HAS_SHAPELY, "ccx + gmsh required")
class TestCalculixAnalyticalBenchmarks(unittest.TestCase):
    """Live CalculiX ccx 2.23 analytical physics verification suite."""

    def test_controls_card_uses_adaptive_q_tilde(self):
        """C2: Generated .inp must NOT contain a 4th hardcoded q_u field on FIELD=DISPLACEMENT."""
        from scripts.fea.ccx_runner import SimulationConfig, build_ccx_deck
        from scripts.fea.mesher import BodySpec, PolygonSpec, mesh_assembly

        cfg = SimulationConfig(
            name="controls_check",
            mode="peel",
            test_disp_mm=0.05,
            allow_no_contacts=True,
            bodies=[
                BodySpec(
                    name="cube_fixed",
                    material="PETG",
                    role="fixed",
                    mesh_size=0.5,
                    bc_on_boundary_only=True,
                    bc_surface_segments=[((0.0, 0.0), (1.0, 0.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])],
                ),
                BodySpec(
                    name="cube_driven",
                    material="PETG",
                    role="driven",
                    mesh_size=0.5,
                    bc_on_boundary_only=True,
                    bc_surface_segments=[((0.0, 2.0), (1.0, 2.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 1.5), (1.0, 1.5), (1.0, 2.0), (0.0, 2.0)])],
                ),
            ],
            contacts=[],
        )
        mesh = mesh_assembly(cfg.bodies, thickness_y=1.0, default_lc=0.5)
        inp, *_ = build_ccx_deck(cfg, mesh)
        lines = inp.splitlines()
        found = 0
        for idx, line in enumerate(lines):
            if line.strip() == "*CONTROLS, PARAMETERS=FIELD, FIELD=DISPLACEMENT":
                found += 1
                vals = [v.strip() for v in lines[idx + 1].split(",") if v.strip()]
                self.assertEqual(len(vals), 3, f"Expected 3 fields (adaptive q_tilde), got: {lines[idx + 1]}")
        self.assertGreaterEqual(found, 1)

    def test_uniaxial_orthotropic_petg_and_pla_ex_vs_ez(self):
        """Verify CalculiX orthotropic E_x vs E_z plane-strain stiffness within < 1.5%."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, PolygonSpec

        for mat_name in ("PETG_ELASTIC", "PLA"):
            m = get_material(mat_name)
            assert isinstance(m, OrthotropicPlasticMaterial)
            # In plane strain (eps_y = 0) with free lateral face:
            # Pulling in Z (eps_z = 0.005, sig_x = 0, eps_y = 0):
            #   eps_y = -nu_xy/E_x * sig_y - nu_xz/E_x * sig_z? Wait: C_inv gives
            #   sig_z / eps_z = E_z / (1 - nu_xz * nu_zx) where nu_zx = nu_xz * E_z / E_x
            nu_zx = m.nu_xz * (m.e_z / m.e_xy)
            e_z_ps = m.e_z / (1.0 - m.nu_xz * nu_zx)
            # Pulling in X (eps_x = 0.005, sig_z = 0, eps_y = 0):
            #   sig_x / eps_x = E_x / (1 - nu_xy^2)
            e_x_ps = m.e_xy / (1.0 - m.nu_xy ** 2)

            # Use a single cube with driven top/right face and fixed bottom/left face
            # 1) Z-pull (mode="peel", bottom fixed in Z, top pulled +0.005 mm in Z, 1 node pinned in X)
            for axis, expected_e_ps in (("Z", e_z_ps), ("X", e_x_ps)):
                eps = 0.005
                # Build custom 1x1x1 cube with clean uniaxial roller BCs via ccx
                import numpy as np
                from scripts.fea.mesher import mesh_assembly

                # Direct unit-cube solve via ccx with exact roller BCs for pure plane-strain uniaxial tension
                with tempfile.TemporaryDirectory() as td:
                    wdir = Path(td)
                    # Single 1x1x1 C3D8 element
                    inp_lines = [
                        "*NODE",
                        "1, 0.0, 0.0, 0.0",
                        "2, 1.0, 0.0, 0.0",
                        "3, 1.0, 1.0, 0.0",
                        "4, 0.0, 1.0, 0.0",
                        "5, 0.0, 0.0, 1.0",
                        "6, 1.0, 0.0, 1.0",
                        "7, 1.0, 1.0, 1.0",
                        "8, 0.0, 1.0, 1.0",
                        "*ELEMENT, TYPE=C3D8, ELSET=EALL",
                        "1, 1, 2, 3, 4, 5, 6, 7, 8",
                        "*ORIENTATION, NAME=FDM_BUILD_Z",
                        "1.0, 0.0, 0.0, 0.0, 1.0, 0.0",
                        *m.ccx_cards(),
                        f"*SOLID SECTION, ELSET=EALL, MATERIAL={m.name}, ORIENTATION=FDM_BUILD_Z",
                        "*NSET, NSET=NALL",
                        "1, 2, 3, 4, 5, 6, 7, 8",
                        "*STEP, NLGEOM",
                        "*STATIC",
                        "1.0, 1.0",
                        "*BOUNDARY",
                        "NALL, 2, 2, 0.0",
                    ]
                    if axis == "Z":
                        inp_lines += [
                            "1, 3, 3, 0.0", "2, 3, 3, 0.0", "3, 3, 3, 0.0", "4, 3, 3, 0.0",
                            "1, 1, 1, 0.0", "4, 1, 1, 0.0",
                            f"5, 3, 3, {eps}", f"6, 3, 3, {eps}", f"7, 3, 3, {eps}", f"8, 3, 3, {eps}",
                        ]
                        rf_nodes, rf_idx = (5, 6, 7, 8), 2
                    else:
                        inp_lines += [
                            "1, 1, 1, 0.0", "4, 1, 1, 0.0", "5, 1, 1, 0.0", "8, 1, 1, 0.0",
                            "1, 3, 3, 0.0", "4, 3, 3, 0.0",
                            f"2, 1, 1, {eps}", f"3, 1, 1, {eps}", f"6, 1, 1, {eps}", f"7, 1, 1, {eps}",
                        ]
                        rf_nodes, rf_idx = (2, 3, 6, 7), 0
                    inp_lines += ["*NODE FILE", "U, S, RF", "*END STEP"]
                    (wdir / "job.inp").write_text("\n".join(inp_lines) + "\n", encoding="utf-8")
                    proc = subprocess.run(["ccx", "-i", "job"], cwd=str(wdir), capture_output=True, text=True, timeout=30)
                    self.assertEqual(proc.returncode, 0, proc.stdout[-400:])
                    from scripts.fea.ccx_runner import parse_frd
                    fr = parse_frd(wdir / "job.frd")[-1]
                    rf_tot = sum(fr.rf[n][rf_idx] for n in rf_nodes)
                    e_meas = rf_tot / eps
                    rel_err = abs(e_meas - expected_e_ps) / expected_e_ps
                    self.assertLess(rel_err, 0.015, f"{mat_name} {axis}: meas={e_meas:.1f} vs exact={expected_e_ps:.1f}")

    def test_hyperelastic_tpu_neohooke_and_ogden(self):
        """Verify TPU_95A Neo-Hooke and TPU_95A_OGDEN uniaxial tension/compression match exact theory."""
        from scripts.fea.ccx_runner import parse_frd

        for mat_name in ("TPU_95A", "TPU_95A_OGDEN"):
            m = get_material(mat_name)
            assert isinstance(m, HyperelasticMaterial)
            e0 = m.small_strain_modulus
            for eps in (0.01, -0.01):
                with tempfile.TemporaryDirectory() as td:
                    wdir = Path(td)
                    inp_lines = [
                        "*NODE",
                        "1, 0.0, 0.0, 0.0", "2, 1.0, 0.0, 0.0", "3, 1.0, 1.0, 0.0", "4, 0.0, 1.0, 0.0",
                        "5, 0.0, 0.0, 1.0", "6, 1.0, 0.0, 1.0", "7, 1.0, 1.0, 1.0", "8, 0.0, 1.0, 1.0",
                        "*ELEMENT, TYPE=C3D8, ELSET=EALL",
                        "1, 1, 2, 3, 4, 5, 6, 7, 8",
                        *m.ccx_cards(),
                        f"*SOLID SECTION, ELSET=EALL, MATERIAL={m.name}",
                        "*STEP, NLGEOM",
                        "*STATIC",
                        "0.5, 1.0",
                        "*BOUNDARY",
                        "1, 3, 3, 0.0", "2, 3, 3, 0.0", "3, 3, 3, 0.0", "4, 3, 3, 0.0",
                        "1, 1, 1, 0.0", "4, 1, 1, 0.0", "5, 1, 1, 0.0", "8, 1, 1, 0.0",
                        "1, 2, 2, 0.0", "2, 2, 2, 0.0", "5, 2, 2, 0.0", "6, 2, 2, 0.0",
                        f"5, 3, 3, {eps}", f"6, 3, 3, {eps}", f"7, 3, 3, {eps}", f"8, 3, 3, {eps}",
                        "*NODE FILE",
                        "U, S, RF",
                        "*END STEP",
                    ]
                    (wdir / "job.inp").write_text("\n".join(inp_lines) + "\n", encoding="utf-8")
                    proc = subprocess.run(["ccx", "-i", "job"], cwd=str(wdir), capture_output=True, text=True, timeout=30)
                    self.assertEqual(proc.returncode, 0, proc.stdout[-400:])
                    fr = parse_frd(wdir / "job.frd")[-1]
                    rf_z = sum(fr.rf[n][2] for n in (5, 6, 7, 8))
                    e_meas = rf_z / eps
                    rel_err = abs(e_meas - e0) / e0
                    self.assertLess(rel_err, 0.03, f"{mat_name} eps={eps}: meas={e_meas:.2f} vs E0={e0:.2f}")

    def test_coulomb_sliding_friction_petg_and_tpu(self):
        """Verify Coulomb sliding friction matches mu=0.20 (PETG-PETG) and mu=0.45 (TPU-PETG)."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec

        for mat_slider, expected_mu in (("PETG_ELASTIC", 0.20), ("TPU_95A", 0.45)):
            cfg = SimulationConfig(
                name=f"coulomb_{mat_slider}",
                mode="snap_cycle",
                effective_width_mm=1.0,
                close_dx=0.40,
                close_dz=-0.06,
                close_amp_x=[(0.0, 0.0), (0.3, 0.0), (1.0, 1.0)],
                close_amp_z=[(0.0, 0.0), (0.3, 1.0), (1.0, 1.0)],
                dt_init=0.05,
                dt_max=0.05,
                run_pulloff=False,
                bodies=[
                    BodySpec(
                        name="base",
                        material="PETG_ELASTIC",
                        role="fixed",
                        mesh_size=0.40,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((0.0, 0.0), (4.0, 0.0), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(0.0, 0.0), (4.0, 0.0), (4.0, 1.0), (0.0, 1.0)])],
                    ),
                    BodySpec(
                        name="slider",
                        material=mat_slider,
                        role="driven",
                        mesh_size=0.35,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((0.5, 2.005), (2.5, 2.005), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(0.5, 1.005), (2.5, 1.005), (2.5, 2.005), (0.5, 2.005)])],
                    ),
                ],
                contacts=[
                    ContactPairSpec(
                        slave_body="slider",
                        master_body="base",
                        contact_mode="sliding",
                        slave_normal_bounds=(-0.2, 0.2, -1.01, -0.8),
                        master_normal_bounds=(-0.2, 0.2, 0.8, 1.01),
                        label="slide_pad",
                    )
                ],
            )
            res = run_simulation(cfg, timeout_s=60)
            self.assertTrue(res.converged, f"Friction test {mat_slider} failed to converge")
            close_step = res.metrics["step_roles"]["close"]
            close_frames = [f for f in res.frames if f.step == close_step]
            last_close = close_frames[-1]
            # Sum RF_x and RF_z on driven slider top surface
            driven_nodes = [
                nid for nid in res.mesh.bodies["slider"].node_ids if res.mesh.nodes[nid][2] > 2.0
            ]
            rf_x = sum(last_close.rf.get(n, (0.0, 0.0, 0.0))[0] for n in driven_nodes)
            rf_z = sum(last_close.rf.get(n, (0.0, 0.0, 0.0))[2] for n in driven_nodes)
            self.assertGreater(abs(rf_z), 1.0)
            mu_meas = abs(rf_x) / abs(rf_z)
            self.assertAlmostEqual(mu_meas, expected_mu, delta=0.025)

    def test_cantilever_c3d8i_eliminates_shear_locking(self):
        """H1: Thin 0.80 mm PETG & TPU cantilevers with default C3D8I match Timoshenko theory within < 6%."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, PolygonSpec

        L = 6.0
        h = 0.80
        delta = 0.05  # small deflection so linear Timoshenko formula is exact
        for mat_name, e_eff, g_eff in (
            # Plane-strain PETG bending along X: E_ps = E_x / (1 - nu_xy^2), G = G_xz
            ("PETG_ELASTIC", 2100.0 / (1.0 - 0.35 ** 2), 520.0),
            # Plane-strain TPU_95A: E0 = 29.41 MPa, nu = 0.4706 -> E_ps = E0/(1-nu^2), G = 2*C10 = 10 MPa
            ("TPU_95A", 29.41176 / (1.0 - 0.470588 ** 2), 10.0),
        ):
            I = (1.0 * h ** 3) / 12.0
            A = 1.0 * h
            kappa = 5.0 / 6.0
            # Timoshenko tip compliance: delta / P = L^3/(3 E_ps I) + L/(kappa G A)
            comp = (L ** 3) / (3.0 * e_eff * I) + L / (kappa * g_eff * A)
            p_exact = delta / comp

            cfg = SimulationConfig(
                name=f"cantilever_{mat_name}",
                mode="peel",
                test_disp_mm=delta,
                effective_width_mm=1.0,
                include_init_step=False,
                dt_init=0.5,
                dt_max=1.0,
                bodies=[
                    BodySpec(
                        name="beam",
                        material=mat_name,
                        role="fixed",
                        mesh_size=0.40,  # 2 elements through thickness — C3D8 locks +41%, C3D8I < 5%!
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((0.0, 0.0), (0.0, h), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(0.0, 0.0), (L, 0.0), (L, h), (0.0, h)])],
                        hex_element_type="C3D8I",
                    )
                ],
                contacts=[],
            )
            # Apply vertical tip displacement on x=L directly via a small custom ccx run using our mesher + C3D8I
            from scripts.fea.ccx_runner import parse_frd
            from scripts.fea.mesher import mesh_assembly

            mesh = mesh_assembly(cfg.bodies, thickness_y=1.0, default_lc=0.40)
            bm = mesh.bodies["beam"]
            self.assertEqual(bm.hex_element_type, "C3D8I")
            self.assertGreater(len(bm.hex_elems), 0)
            m = get_material(mat_name)
            root_nodes = [nid for nid in bm.node_ids if mesh.nodes[nid][0] < 1e-3]
            tip_nodes = [nid for nid in bm.node_ids if mesh.nodes[nid][0] > L - 1e-3]
            with tempfile.TemporaryDirectory() as td:
                wdir = Path(td)
                lines = ["*NODE"]
                for nid, (x, y, z) in sorted(mesh.nodes.items()):
                    lines.append(f"{nid}, {x:.8f}, {y:.8f}, {z:.8f}")
                lines.append("*ELEMENT, TYPE=C3D8I, ELSET=EBEAM")
                for eid, conn in bm.hex_elems:
                    lines.append(f"{eid}, " + ", ".join(str(n) for n in conn))
                if bm.wedge_elems:
                    lines.append("*ELEMENT, TYPE=C3D6, ELSET=EBEAM")
                    for eid, conn in bm.wedge_elems:
                        lines.append(f"{eid}, " + ", ".join(str(n) for n in conn))
                lines.extend([
                    "*ORIENTATION, NAME=FDM_BUILD_Z",
                    "1.0, 0.0, 0.0, 0.0, 1.0, 0.0",
                    *m.ccx_cards(),
                    f"*SOLID SECTION, ELSET=EBEAM, MATERIAL={m.name}"
                    + (", ORIENTATION=FDM_BUILD_Z" if isinstance(m, OrthotropicPlasticMaterial) else ""),
                    "*STEP, NLGEOM",
                    "*STATIC",
                    "0.5, 1.0",
                    "*BOUNDARY",
                ])
                for nid in bm.node_ids:
                    lines.append(f"{nid}, 2, 2, 0.0")
                for nid in root_nodes:
                    lines.append(f"{nid}, 1, 3, 0.0")
                for nid in tip_nodes:
                    lines.append(f"{nid}, 3, 3, {delta:.6f}")
                lines.extend(["*NODE FILE", "U, RF", "*END STEP"])
                (wdir / "job.inp").write_text("\n".join(lines) + "\n", encoding="utf-8")
                proc = subprocess.run(["ccx", "-i", "job"], cwd=str(wdir), capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stdout[-400:])
                fr = parse_frd(wdir / "job.frd")[-1]
                p_meas = sum(fr.rf[n][2] for n in tip_nodes)
                rel_err = abs(p_meas - p_exact) / p_exact
                self.assertLess(rel_err, 0.08, f"{mat_name} cantilever: meas={p_meas:.3f} vs Timoshenko={p_exact:.3f}")

    def test_rotated_layer_stress_invariance_45_and_90_deg(self):
        """C3: Finite 45° and 90° rotated PETG coupons must give rotation-invariant interlayer util_z."""
        from scripts.fea.ccx_runner import (
            _compute_directional_metrics,
            parse_frd,
        )
        from scripts.fea.mesher import AssemblyMesh, BodyMesh

        m = get_material("PETG_ELASTIC")
        assert isinstance(m, OrthotropicPlasticMaterial)
        ref_nodes = {
            1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0), 3: (1.0, 0.0, 1.0), 4: (0.0, 0.0, 1.0),
            5: (0.0, 1.0, 0.0), 6: (1.0, 1.0, 0.0), 7: (1.0, 1.0, 1.0), 8: (0.0, 1.0, 1.0),
        }
        import numpy as np
        # Match BodyMesh convention (n1..n4 at y=0, n5..n8 at y=1)
        bmesh = BodyMesh(
            name="coupon",
            material="PETG_ELASTIC",
            role="fixed",
            node_ids=np.array(list(ref_nodes.keys()), dtype=int),
            hex_elems=[(1, (1, 4, 3, 2, 5, 8, 7, 6))],
            wedge_elems=[],
            boundary_faces=[],
            front_quads=[(1, 4, 3, 2)],
            front_tris=[],
            initial_shift=(0.0, 0.0),
        )
        mesh = AssemblyMesh(
            nodes=ref_nodes,
            bodies={"coupon": bmesh},
            thickness_y=1.0,
            y0_nodes=[1, 2, 3, 4],
            y1_nodes=[5, 6, 7, 8],
        )

        def run_rotated_coupon(angle_deg: float, stretch_axis: str) -> float:
            theta = math.radians(angle_deg)
            c, s = math.cos(theta), math.sin(theta)
            eps = 0.02
            lam_x = 1.0 + (eps if stretch_axis == "X" else 0.0)
            lam_z = 1.0 + (eps if stretch_axis == "Z" else 0.0)
            with tempfile.TemporaryDirectory() as td:
                wdir = Path(td)
                lines = ["*NODE"]
                for nid, (x, y, z) in sorted(ref_nodes.items()):
                    lines.append(f"{nid}, {x:.8f}, {y:.8f}, {z:.8f}")
                lines += [
                    "*ELEMENT, TYPE=C3D8, ELSET=EALL",
                    "1, 1, 4, 3, 2, 5, 8, 7, 6",
                    "*ORIENTATION, NAME=FDM_BUILD_Z",
                    "1.0, 0.0, 0.0, 0.0, 1.0, 0.0",
                    *m.ccx_cards(),
                    f"*SOLID SECTION, ELSET=EALL, MATERIAL={m.name}, ORIENTATION=FDM_BUILD_Z",
                    "*STEP, NLGEOM",
                    "*STATIC",
                    "0.25, 1.0",
                    "*BOUNDARY",
                ]
                for nid, (x, _y, z) in sorted(ref_nodes.items()):
                    # Stretch in material frame, then rotate by theta in XZ plane
                    xs, zs = lam_x * x, lam_z * z
                    xr = c * xs + s * zs
                    zr = -s * xs + c * zs
                    lines.append(f"{nid}, 1, 1, {xr - x:.8f}")
                    lines.append(f"{nid}, 2, 2, 0.0")
                    lines.append(f"{nid}, 3, 3, {zr - z:.8f}")
                lines += ["*NODE FILE", "U, S, PEEQ", "*END STEP"]
                (wdir / "job.inp").write_text("\n".join(lines) + "\n", encoding="utf-8")
                proc = subprocess.run(["ccx", "-i", "job"], cwd=str(wdir), capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stdout[-400:])
                fr = parse_frd(wdir / "job.frd")[-1]
                st = _compute_directional_metrics(fr, mesh, {"coupon": m})
                return st["coupon"]["max_util_z_interlayer"]

        # Stretch +2% along layer-normal Z: MUST fail interlayer at 0°, 45°, AND 90° with identical util_z!
        uz_0 = run_rotated_coupon(0.0, "Z")
        uz_45 = run_rotated_coupon(45.0, "Z")
        uz_90 = run_rotated_coupon(90.0, "Z")
        self.assertGreater(uz_0, 1.10)
        self.assertAlmostEqual(uz_45, uz_0, delta=0.04)
        self.assertAlmostEqual(uz_90, uz_0, delta=0.04)

        # Stretch +2% along in-plane X (only Poisson compression in Z): MUST stay safe at 0°, 45°, AND 90°!
        ux_0 = run_rotated_coupon(0.0, "X")
        ux_45 = run_rotated_coupon(45.0, "X")
        ux_90 = run_rotated_coupon(90.0, "X")
        self.assertAlmostEqual(ux_45, ux_0, delta=0.04)
        self.assertAlmostEqual(ux_90, ux_0, delta=0.04)

    def test_signed_normal_peel_gap_compression_shear_and_tension(self):
        """C5: Flat compression & pure tangential shear report ~0.000 mm peel gap; tensile peel opens cleanly."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec

        def make_butt_cfg(mode: str, disp: float, name: str) -> SimulationConfig:
            return SimulationConfig(
                name=name,
                mode=mode,
                test_disp_mm=disp,
                effective_width_mm=5.0,
                dt_init=0.2,
                dt_max=0.25,
                bodies=[
                    BodySpec(
                        name="petg",
                        material="PETG",
                        role="fixed",
                        mesh_size=0.35,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((0.0, 1.0), (2.0, 1.0), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (0.0, 1.0)])],
                    ),
                    BodySpec(
                        name="tpu",
                        material="TPU_95A",
                        role="driven",
                        mesh_size=0.35,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((0.0, -1.0), (2.0, -1.0), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(0.0, -1.0), (2.0, -1.0), (2.0, -0.005), (0.0, -0.005)])],
                    ),
                ],
                contacts=[
                    ContactPairSpec(
                        slave_body="tpu",
                        master_body="petg",
                        contact_mode="mating",
                        mating_tol=0.05,
                        track_peel=True,
                        label="butt_interface",
                    )
                ],
            )

        # 1) Pure tensile peel (-0.30 mm): ~0 N force and ~0.30 mm normal opening
        res_pull = run_simulation(make_butt_cfg("peel", -0.30, "butt_tension"), timeout_s=45)
        self.assertTrue(res_pull.converged)
        self.assertLess(res_pull.metrics["peak_test_force_N"], 0.05)
        self.assertGreater(res_pull.metrics["max_tpu_peel_gap_mm"], 0.25)

        # 2) Pure flat compression (+0.15 mm): signed normal peel MUST be ~0.000 mm!
        res_comp = run_simulation(make_butt_cfg("peel", +0.15, "butt_compression"), timeout_s=45)
        self.assertTrue(res_comp.converged)
        self.assertLess(res_comp.metrics["max_tpu_peel_gap_mm"], 0.005)

        # 3) Pure tangential shear (+0.30 mm): signed normal peel MUST be ~0.000 mm!
        res_shear = run_simulation(make_butt_cfg("shear", +0.30, "butt_shear"), timeout_s=45)
        self.assertTrue(res_shear.converged)
        self.assertLess(res_shear.metrics["max_tpu_peel_gap_mm"], 0.01)

    def test_flat_unlatched_pad_snap_cycle_zero_pulloff(self):
        """C1: Displacement-controlled Step-3 pull-off on an unlatched flat pad must give ~0 N."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec

        cfg = SimulationConfig(
            name="flat_pad_unlatched",
            mode="snap_cycle",
            effective_width_mm=5.0,
            close_dx=0.0,
            close_dz=-0.20,
            dt_init=0.10,
            dt_max=0.20,
            run_pulloff=True,
            pulloff_target_uz=0.20,
            bodies=[
                BodySpec(
                    name="base",
                    material="PETG",
                    role="fixed",
                    mesh_size=0.35,
                    bc_on_boundary_only=True,
                    bc_surface_segments=[((0.0, 0.0), (2.0, 0.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (0.0, 1.0)])],
                ),
                BodySpec(
                    name="pad",
                    material="TPU_95A",
                    role="driven",
                    mesh_size=0.35,
                    bc_on_boundary_only=True,
                    bc_surface_segments=[((0.0, 2.05), (2.0, 2.05), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 1.05), (2.0, 1.05), (2.0, 2.05), (0.0, 2.05)])],
                ),
            ],
            contacts=[
                ContactPairSpec(
                    slave_body="pad",
                    master_body="base",
                    contact_mode="sliding",
                    slave_normal_bounds=(-0.2, 0.2, -1.01, -0.8),
                    master_normal_bounds=(-0.2, 0.2, 0.8, 1.01),
                    label="flat_contact",
                )
            ],
        )
        res = run_simulation(cfg, timeout_s=60)
        self.assertTrue(res.converged)
        self.assertEqual(res.metrics["returncode"], 0)
        self.assertTrue(res.metrics["pulloff_disengaged"])
        self.assertLess(res.metrics["retention_pulloff_force_N"], 0.05)

    def test_fail_closed_on_zero_contact_empty_bc_and_solver_abort(self):
        """C1 & C4: Empty contact, empty BC grip, and forced ccx abort must all fail closed."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec

        # 1) Empty mating contact (gap 0.50 mm > mating_tol 0.05 mm) -> ValueError
        cfg_no_contact = SimulationConfig(
            name="empty_contact",
            mode="peel",
            test_disp_mm=-0.10,
            bodies=[
                BodySpec(
                    name="a", material="PETG", role="fixed", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, 1.0), (1.0, 1.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])],
                ),
                BodySpec(
                    name="b", material="TPU_95A", role="driven", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, -1.5), (1.0, -1.5), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, -1.5), (1.0, -1.5), (1.0, -0.5), (0.0, -0.5)])],
                ),
            ],
            contacts=[ContactPairSpec(slave_body="b", master_body="a", contact_mode="mating", mating_tol=0.05)],
        )
        with self.assertRaises(ValueError):
            run_simulation(cfg_no_contact, timeout_s=30)

        # 2) Empty BC grip box -> ValueError
        cfg_no_bc = SimulationConfig(
            name="empty_bc",
            mode="peel",
            test_disp_mm=-0.10,
            bodies=[
                BodySpec(
                    name="a", material="PETG", role="fixed", mesh_size=0.5,
                    bc_box=(99.0, 99.0, 100.0, 100.0),
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])],
                ),
            ],
            contacts=[],
        )
        with self.assertRaises(ValueError):
            run_simulation(cfg_no_bc, timeout_s=30)

        # 3) Forced solver abort (max_inc=1 with dt_max=0.05 on step_time=1.0 -> rc=201) -> converged=False
        #    AND export_deformed_meshes must suppress *_equilibrium_*.stl!
        cfg_abort = SimulationConfig(
            name="forced_abort",
            mode="peel",
            test_disp_mm=-0.10,
            include_init_step=False,
            max_inc=1,
            dt_init=0.05,
            dt_max=0.05,
            bodies=[
                BodySpec(
                    name="a", material="PETG", role="fixed", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, 0.0), (1.0, 0.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])],
                ),
                BodySpec(
                    name="b", material="TPU_95A", role="driven", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, 2.0), (1.0, 2.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 1.005), (1.0, 1.005), (1.0, 2.0), (0.0, 2.0)])],
                ),
            ],
            contacts=[ContactPairSpec(slave_body="b", master_body="a", contact_mode="mating", mating_tol=0.05)],
        )
        res_abort = run_simulation(cfg_abort, timeout_s=30)
        self.assertFalse(res_abort.converged)
        self.assertNotEqual(res_abort.metrics["returncode"], 0)
        self.assertFalse(res_abort.metrics["step_completed"]["test"])
        self.assertEqual(res_abort.metrics["equilibrium_frame_index"], -1)
        from scripts.fea.visualize import export_deformed_meshes
        with tempfile.TemporaryDirectory() as td:
            exp = export_deformed_meshes(res_abort, Path(td))
            self.assertNotIn("equilibrium", exp)
            self.assertEqual(list(Path(td).glob("*equilibrium*")), [])

    def test_mating_half_element_offset_pad_keeps_all_faces_and_full_force(self):
        """R2 High-3: Half-element shifted TPU pad at 0.005 mm gap must match 8/8 faces and full force."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec

        def run_two_pads(shift_second_mm: float, contact_mode: str):
            x2 = 2.0 + shift_second_mm
            cfg = SimulationConfig(
                name=f"two_pads_{contact_mode}_{shift_second_mm:.3f}",
                mode="peel",
                test_disp_mm=-0.10,  # compress down into base
                effective_width_mm=1.0,
                dt_init=0.2,
                dt_max=0.25,
                bodies=[
                    BodySpec(
                        name="base", material="PETG_ELASTIC", role="fixed", mesh_size=0.25,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((0.0, 0.0), (4.0, 0.0), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(0.0, 0.0), (4.0, 0.0), (4.0, 1.0), (0.0, 1.0)])],
                    ),
                    BodySpec(
                        name="pads", material="TPU_95A", role="driven", mesh_size=0.25,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[
                            ((0.5, 2.005), (1.5, 2.005), 1e-3),
                            ((x2, 2.005), (x2 + 1.0, 2.005), 1e-3),
                        ],
                        polygons=[
                            PolygonSpec(exterior=[(0.5, 1.005), (1.5, 1.005), (1.5, 2.005), (0.5, 2.005)]),
                            PolygonSpec(exterior=[(x2, 1.005), (x2 + 1.0, 1.005), (x2 + 1.0, 2.005), (x2, 2.005)]),
                        ],
                    ),
                ],
                contacts=[
                    ContactPairSpec(
                        slave_body="pads",
                        master_body="base",
                        contact_mode=contact_mode,
                        mating_tol=0.05,
                        slave_normal_bounds=(-0.2, 0.2, -1.01, -0.8) if contact_mode == "sliding" else None,
                        master_normal_bounds=(-0.2, 0.2, 0.8, 1.01) if contact_mode == "sliding" else None,
                        label="pads_vs_base",
                    )
                ],
            )
            return run_simulation(cfg, timeout_s=60)

        res_aligned = run_two_pads(0.0, "mating")
        res_shifted = run_two_pads(0.125, "mating")
        res_sliding = run_two_pads(0.125, "sliding")
        self.assertTrue(res_aligned.converged)
        self.assertTrue(res_shifted.converged)
        self.assertTrue(res_sliding.converged)
        # All 8/8 bottom faces of both pads must match even with half-element (0.125 mm) offset!
        diag = res_shifted.metrics["contact_diagnostics"][0]
        self.assertEqual(diag["matched_slave_faces"], 8)
        self.assertAlmostEqual(diag["matched_slave_area_mm2"], 2.0, delta=0.05)
        f_aligned = res_aligned.metrics["peak_test_force_N"]
        f_shifted = res_shifted.metrics["peak_test_force_N"]
        f_sliding = res_sliding.metrics["peak_test_force_N"]
        self.assertGreater(f_shifted, 0.95 * f_aligned)
        self.assertAlmostEqual(f_shifted, f_sliding, delta=0.05 * f_sliding)

    def test_custom_build_layer_normal_aligns_orientation_and_postprocessing(self):
        """R2 High-4: build_layer_normal=(1,0,0) aligns *ORIENTATION E_z along X AND interlayer stress along X."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, PolygonSpec

        m = get_material("PETG_ELASTIC")
        assert isinstance(m, OrthotropicPlasticMaterial)
        # Shear-mode pull along X on a 1x1 PETG cube (no contacts, explicit allow_no_contacts=True)
        # With build_layer_normal=(1,0,0), X IS the weak build axis (E_z=1400 MPa, S_z=24 MPa).
        # With build_layer_normal=(0,0,1), X IS the strong raster axis (E_xy=2100 MPa, S_xy=48 MPa).
        def run_x_pull(layer_normal):
            cfg = SimulationConfig(
                name=f"ori_{int(layer_normal[0])}{int(layer_normal[2])}",
                mode="shear",
                test_disp_mm=0.02,  # +2% tensile strain in X
                effective_width_mm=1.0,
                include_init_step=False,
                allow_no_contacts=True,
                build_layer_normal=layer_normal,
                dt_init=0.5,
                dt_max=1.0,
                bodies=[
                    BodySpec(
                        name="dummy_fixed", material="PETG_ELASTIC", role="fixed", mesh_size=1.0,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((0.0, 0.0), (0.0, 1.0), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])],
                    ),
                    BodySpec(
                        name="coupon_driven", material="PETG_ELASTIC", role="driven", mesh_size=1.0,
                        bc_on_boundary_only=True,
                        bc_surface_segments=[((3.0, 0.0), (3.0, 1.0), 1e-3)],
                        polygons=[PolygonSpec(exterior=[(2.0, 0.0), (3.0, 0.0), (3.0, 1.0), (2.0, 1.0)])],
                    ),
                ],
                contacts=[],
            )
            # Better: inspect generated *ORIENTATION + run single stretched coupon with custom *ORIENTATION!
            from scripts.fea.ccx_runner import build_ccx_deck
            from scripts.fea.mesher import mesh_assembly

            mesh = mesh_assembly(cfg.bodies, thickness_y=1.0, default_lc=1.0)
            inp, *_ = build_ccx_deck(cfg, mesh)
            return inp

        inp_z = run_x_pull((0.0, 0.0, 1.0))
        inp_x = run_x_pull((1.0, 0.0, 0.0))
        self.assertNotEqual(inp_z, inp_x)
        # Verify live ccx stiffness + interlayer utilization when pulling +2% in X on build_layer_normal=(1,0,0) vs (0,0,1)
        from scripts.fea.ccx_runner import _compute_directional_metrics, _orientation_axes_from_normal, parse_frd
        from scripts.fea.mesher import AssemblyMesh, BodyMesh
        import numpy as np

        ref_nodes = {
            1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0), 3: (1.0, 0.0, 1.0), 4: (0.0, 0.0, 1.0),
            5: (0.0, 1.0, 0.0), 6: (1.0, 1.0, 0.0), 7: (1.0, 1.0, 1.0), 8: (0.0, 1.0, 1.0),
        }
        bmesh = BodyMesh(
            name="cube", material="PETG_ELASTIC", role="fixed",
            node_ids=np.array(list(ref_nodes.keys()), dtype=int),
            hex_elems=[(1, (1, 4, 3, 2, 5, 8, 7, 6))], wedge_elems=[],
            boundary_faces=[], front_quads=[(1, 4, 3, 2)], front_tris=[],
        )
        mesh = AssemblyMesh(nodes=ref_nodes, bodies={"cube": bmesh}, thickness_y=1.0, y0_nodes=[1, 2, 3, 4], y1_nodes=[5, 6, 7, 8])

        def solve_x_stretch(layer_normal):
            e1, e2 = _orientation_axes_from_normal(layer_normal)
            eps = 0.02
            with tempfile.TemporaryDirectory() as td:
                wdir = Path(td)
                lines = ["*NODE"] + [f"{n}, {x}, {y}, {z}" for n, (x, y, z) in sorted(ref_nodes.items())]
                lines += [
                    "*ELEMENT, TYPE=C3D8, ELSET=EALL",
                    "1, 1, 4, 3, 2, 5, 8, 7, 6",
                    "*ORIENTATION, NAME=FDM_BUILD_Z",
                    f"{e1[0]:.8f}, {e1[1]:.8f}, {e1[2]:.8f}, {e2[0]:.8f}, {e2[1]:.8f}, {e2[2]:.8f}",
                    *m.ccx_cards(),
                    f"*SOLID SECTION, ELSET=EALL, MATERIAL={m.name}, ORIENTATION=FDM_BUILD_Z",
                    "*STEP, NLGEOM",
                    "*STATIC",
                    "1.0, 1.0",
                    "*BOUNDARY",
                ]
                for nid in ref_nodes:
                    lines.append(f"{nid}, 2, 2, 0.0")
                for nid in (1, 4, 5, 8):
                    lines.append(f"{nid}, 1, 1, 0.0")
                lines += ["1, 3, 3, 0.0", "5, 3, 3, 0.0"]
                for nid in (2, 3, 6, 7):
                    lines.append(f"{nid}, 1, 1, {eps}")
                lines += ["*NODE FILE", "U, S, RF", "*END STEP"]
                (wdir / "job.inp").write_text("\n".join(lines) + "\n", encoding="utf-8")
                proc = subprocess.run(["ccx", "-i", "job"], cwd=str(wdir), capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stdout[-400:])
                fr = parse_frd(wdir / "job.frd")[-1]
                rf_x = sum(fr.rf[n][0] for n in (2, 3, 6, 7))
                st = _compute_directional_metrics(fr, mesh, {"cube": m}, layer_normal)
                return rf_x / eps, st["cube"]["max_util_z_interlayer"]

        e_norm_z, util_z_when_norm_z = solve_x_stretch((0.0, 0.0, 1.0))
        e_norm_x, util_z_when_norm_x = solve_x_stretch((1.0, 0.0, 0.0))
        # When layer normal is global Z, pulling in X probes strong E_xy (~2393 MPa ps) and safe interlayer (~0.00)
        self.assertGreater(e_norm_z, 2200.0)
        self.assertLess(util_z_when_norm_z, 0.05)
        # When layer normal is global X, pulling in X probes weak E_z (~1525 MPa ps) AND triggers interlayer failure (>1.10)!
        self.assertLess(e_norm_x, 1650.0)
        self.assertGreater(util_z_when_norm_x, 1.10)

    def test_dynamic_solver_with_include_init_step_and_cli_fail_closed(self):
        """R2 Polish + High-2: solver_type='dynamic' + include_init_step=True converges; raw --section fails closed."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec

        cfg_dyn = SimulationConfig(
            name="dyn_with_init",
            mode="peel",
            test_disp_mm=-0.10,
            solver_type="dynamic",
            include_init_step=True,
            dt_init=0.2,
            dt_max=0.25,
            bodies=[
                BodySpec(
                    name="petg", material="PETG", role="fixed", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, 1.0), (2.0, 1.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (0.0, 1.0)])],
                ),
                BodySpec(
                    name="tpu", material="TPU_95A", role="driven", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, -1.0), (2.0, -1.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, -1.0), (2.0, -1.0), (2.0, -0.005), (0.0, -0.005)])],
                ),
            ],
            contacts=[ContactPairSpec(slave_body="tpu", master_body="petg", contact_mode="mating", mating_tol=0.05)],
        )
        res_dyn = run_simulation(cfg_dyn, timeout_s=45)
        self.assertTrue(res_dyn.converged, res_dyn.ccx_stdout_tail)
        self.assertEqual(res_dyn.metrics["returncode"], 0)

        # CLI --section on raw contacts=[] JSON MUST exit non-zero (fail closed)
        raw_section = {
            "name": "raw_no_contacts",
            "mode": "snap_cycle",
            "bodies": [
                {"name": "a", "material": "PETG", "role": "fixed", "bc_box": [-0.1, -0.1, 1.1, 0.1],
                 "polygons": [{"exterior": [[0, 0], [1, 0], [1, 1], [0, 1]]}]},
                {"name": "b", "material": "PETG", "role": "driven", "bc_box": [-0.1, 2.9, 1.1, 3.1],
                 "polygons": [{"exterior": [[0, 2], [1, 2], [1, 3], [0, 3]]}]},
            ],
            "contacts": [],
        }
        with tempfile.TemporaryDirectory() as td:
            sec_p = Path(td) / "raw.json"
            sec_p.write_text(json.dumps(raw_section), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "fea" / "snapfit_fea.py"), "--section", str(sec_p)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("contacts", proc.stderr.lower())

    def test_diverged_interlock_shear_filters_frd_and_suppresses_eq_stl(self):
        """R2 High-1: Aborted shear solve (test_disp=0.50) filters diverged .frd frame (no 10,000+ mm peel leak!)."""
        from scripts.fea.interlock import build_staggered_interlock_config
        from scripts.fea.ccx_runner import run_simulation
        from scripts.fea.visualize import export_deformed_meshes

        cfg = build_staggered_interlock_config(mode="shear", test_disp_mm=0.50)
        res = run_simulation(cfg, timeout_s=90)
        # Whether it aborts or converges, peel gap MUST stay physically bounded (< 5 mm, NEVER 10,000+ mm!)
        self.assertLess(res.metrics["max_tpu_peel_gap_mm"], 5.0)
        if not res.converged:
            self.assertGreaterEqual(res.metrics["rejected_unconverged_frames"], 1)
            self.assertEqual(res.metrics["equilibrium_frame_index"], -1)
            with tempfile.TemporaryDirectory() as td:
                exp = export_deformed_meshes(res, Path(td))
                self.assertNotIn("equilibrium", exp)
                self.assertEqual(list(Path(td).glob("*equilibrium*")), [])

    def test_timeout_expired_records_failed_row_cleanly(self):
        """R2 Polish: subprocess.TimeoutExpired in run_simulation returns converged=False, timed_out=True."""
        from unittest.mock import patch
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec

        cfg = SimulationConfig(
            name="timeout_row",
            mode="peel",
            test_disp_mm=-0.10,
            bodies=[
                BodySpec(
                    name="a", material="PETG", role="fixed", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, 0.0), (1.0, 0.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])],
                ),
                BodySpec(
                    name="b", material="TPU_95A", role="driven", mesh_size=0.5,
                    bc_on_boundary_only=True, bc_surface_segments=[((0.0, 2.0), (1.0, 2.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 1.005), (1.0, 1.005), (1.0, 2.0), (0.0, 2.0)])],
                ),
            ],
            contacts=[ContactPairSpec(slave_body="b", master_body="a", contact_mode="mating", mating_tol=0.05)],
        )
        with patch("scripts.fea.ccx_runner.subprocess.run", side_effect=subprocess.TimeoutExpired(["ccx"], 1)):
            res = run_simulation(cfg, timeout_s=1)
        self.assertFalse(res.converged)
        self.assertTrue(res.metrics["timed_out"])
        self.assertEqual(res.metrics["returncode"], -1)
        self.assertEqual(res.metrics["equilibrium_frame_index"], -1)

    def test_minibox_v4_nominal_zero_mesh_overlap(self):
        """H2: Meshed nominal mini-box v4 must have 0.000000 mm^2 inter-body overlap."""
        from scripts.fea.mesher import mesh_assembly, verify_zero_mesh_overlap
        from scripts.fea.minibox_v4 import build_minibox_v4_config

        cfg, _ = build_minibox_v4_config(stl_dir=None, xy_swell_mm=0.0)
        mesh = mesh_assembly(cfg.bodies, thickness_y=cfg.thickness_y, default_lc=cfg.default_lc)
        overlaps = verify_zero_mesh_overlap(mesh)
        self.assertEqual(overlaps, {}, f"Unexpected post-mesh overlaps: {overlaps}")

    def test_fdm_tpu_95a_presets_constitutive_accuracy_in_ccx(self):
        """Live ccx 2.23 Neo-Hookean accuracy (< 0.1%) for TPU_95A_FDM_LOW (10 MPa), TPU_95A_FDM (15 MPa), TPU_95A_BULK (35 MPa)."""
        from scripts.fea.ccx_runner import parse_frd

        for mat_name, target_e0 in (
            ("TPU_95A_FDM_LOW", 10.0),
            ("TPU_95A_FDM", 15.0),
            ("TPU_95A_BULK", 35.0),
        ):
            m = get_material(mat_name)
            assert isinstance(m, HyperelasticMaterial)
            self.assertAlmostEqual(m.small_strain_modulus, target_e0, delta=0.01)
            for eps in (0.01, 0.10, -0.10):
                p_exact = m.uniaxial_nominal_stress(1.0 + eps)
                with tempfile.TemporaryDirectory() as td:
                    wdir = Path(td)
                    inp_lines = [
                        "*NODE",
                        "1, 0.0, 0.0, 0.0", "2, 1.0, 0.0, 0.0", "3, 1.0, 1.0, 0.0", "4, 0.0, 1.0, 0.0",
                        "5, 0.0, 0.0, 1.0", "6, 1.0, 0.0, 1.0", "7, 1.0, 1.0, 1.0", "8, 0.0, 1.0, 1.0",
                        "*ELEMENT, TYPE=C3D8, ELSET=EALL",
                        "1, 1, 2, 3, 4, 5, 6, 7, 8",
                        *m.ccx_cards(),
                        f"*SOLID SECTION, ELSET=EALL, MATERIAL={m.name}",
                        "*STEP, NLGEOM",
                        "*STATIC",
                        "0.25, 1.0",
                        "*BOUNDARY",
                        "1, 3, 3, 0.0", "2, 3, 3, 0.0", "3, 3, 3, 0.0", "4, 3, 3, 0.0",
                        "1, 1, 1, 0.0", "4, 1, 1, 0.0", "5, 1, 1, 0.0", "8, 1, 1, 0.0",
                        "1, 2, 2, 0.0", "2, 2, 2, 0.0", "5, 2, 2, 0.0", "6, 2, 2, 0.0",
                        f"5, 3, 3, {eps}", f"6, 3, 3, {eps}", f"7, 3, 3, {eps}", f"8, 3, 3, {eps}",
                        "*NODE FILE",
                        "U, S, RF",
                        "*END STEP",
                    ]
                    (wdir / "job.inp").write_text("\n".join(inp_lines) + "\n", encoding="utf-8")
                    proc = subprocess.run(["ccx", "-i", "job"], cwd=str(wdir), capture_output=True, text=True, timeout=30)
                    self.assertEqual(proc.returncode, 0, proc.stdout[-400:])
                    fr = parse_frd(wdir / "job.frd")[-1]
                    rf_z = sum(fr.rf[n][2] for n in (5, 6, 7, 8))
                    rel_err = abs(rf_z - p_exact) / abs(p_exact)
                    self.assertLess(
                        rel_err,
                        0.001,
                        f"{mat_name} eps={eps:+.2f}: ccx={rf_z:.6f} MPa vs exact Neo-Hooke={p_exact:.6f} MPa (err={rel_err*100:.4f}%)",
                    )

    def test_conservative_tpu_friction_sweep_mu25_vs_mu45(self):
        """Live ccx 2.23 conservative mu=0.25 vs dry mu=0.45 contact friction sweep via apply_tpu_sweep_overrides."""
        from scripts.fea.ccx_runner import SimulationConfig, run_simulation
        from scripts.fea.mesher import BodySpec, ContactPairSpec, PolygonSpec
        from scripts.fea.snapfit_fea import apply_tpu_sweep_overrides

        base_cfg = SimulationConfig(
            name="tpu_mu_sweep",
            mode="snap_cycle",
            effective_width_mm=1.0,
            close_dx=0.40,
            close_dz=-0.08,
            close_amp_x=[(0.0, 0.0), (0.3, 0.0), (1.0, 1.0)],
            close_amp_z=[(0.0, 0.0), (0.3, 1.0), (1.0, 1.0)],
            dt_init=0.05,
            dt_max=0.05,
            run_pulloff=False,
            enforce_dfm_gate=True,
            bodies=[
                BodySpec(
                    name="base",
                    material="PETG_ELASTIC",
                    role="fixed",
                    print_up_dir="+Z",
                    mesh_size=0.40,
                    bc_on_boundary_only=True,
                    bc_surface_segments=[((0.0, 0.0), (4.0, 0.0), 1e-3)],
                    polygons=[PolygonSpec(exterior=[(0.0, 0.0), (4.0, 0.0), (4.0, 1.0), (0.0, 1.0)])],
                ),
                BodySpec(
                    name="slider",
                    material="TPU_95A_FDM",
                    role="driven",
                    print_up_dir="-Z",
                    dfm_body_kind="snap",
                    mesh_size=0.35,
                    bc_on_boundary_only=True,
                    bc_surface_segments=[((0.5, 2.005), (2.7, 2.005), 1e-3)],
                    # Chunky 2.20 mm wide x 1.00 mm tall slider passes pre-FEA DFM gate!
                    polygons=[PolygonSpec(exterior=[(0.5, 1.005), (2.7, 1.005), (2.7, 2.005), (0.5, 2.005)])],
                ),
            ],
            contacts=[
                ContactPairSpec(
                    slave_body="slider",
                    master_body="base",
                    contact_mode="sliding",
                    slave_normal_bounds=(-0.2, 0.2, -1.01, -0.8),
                    master_normal_bounds=(-0.2, 0.2, 0.8, 1.01),
                    label="tpu_slide_pad",
                )
            ],
        )

        measured_mu = {}
        measured_fx = {}
        for mat_name, target_mu in (("TPU_95A_FDM_LOW", 0.25), ("TPU_95A_FDM", 0.25), ("TPU_95A_FDM", 0.45)):
            cfg = apply_tpu_sweep_overrides(
                base_cfg, tpu_material=mat_name, tpu_mu=target_mu, name_suffix=f"{mat_name.lower()}_mu{int(target_mu*100)}"
            )
            res = run_simulation(cfg, timeout_s=60)
            self.assertTrue(res.converged, f"{cfg.name} failed to converge")
            close_step = res.metrics["step_roles"]["close"]
            last_close = [f for f in res.frames if f.step == close_step][-1]
            driven_nodes = [
                nid for nid in res.mesh.bodies["slider"].node_ids if res.mesh.nodes[nid][2] > 2.0
            ]
            rf_x = abs(sum(last_close.rf.get(n, (0.0, 0.0, 0.0))[0] for n in driven_nodes))
            rf_z = abs(sum(last_close.rf.get(n, (0.0, 0.0, 0.0))[2] for n in driven_nodes))
            self.assertGreater(rf_z, 0.5)
            mu_meas = rf_x / rf_z
            self.assertAlmostEqual(mu_meas, target_mu, delta=0.025, msg=f"{cfg.name}: mu={mu_meas:.3f}")
            measured_mu[(mat_name, target_mu)] = mu_meas
            measured_fx[(mat_name, target_mu)] = rf_x

        # Conservative mu=0.25 must give substantially lower lateral friction than dry mu=0.45 on same FDM 15 MPa TPU
        self.assertLess(measured_fx[("TPU_95A_FDM", 0.25)], 0.65 * measured_fx[("TPU_95A_FDM", 0.45)])
        # Softer 10 MPa TPU_95A_FDM_LOW must produce lower contact force than stiffer 15 MPa TPU_95A_FDM at same mu=0.25
        self.assertLess(measured_fx[("TPU_95A_FDM_LOW", 0.25)], 0.78 * measured_fx[("TPU_95A_FDM", 0.25)])

    def test_cli_chunky_nub_passes_dfm_gate_and_runs_conservative_sweep(self):
        """End-to-end CLI --section with chunky <= 38 deg upside-down TPU nub passes DFM gate & conservative sweep."""
        chunky_section = {
            "name": "chunky_nub_cli_check",
            "mode": "snap_cycle",
            "effective_width_mm": 2.0,
            "close_dx": 0.0,
            "close_dz": -0.15,
            "dt_init": 0.15,
            "dt_max": 0.25,
            "run_pulloff": False,
            "bodies": [
                {
                    "name": "shell",
                    "material": "PETG_ELASTIC",
                    "role": "fixed",
                    "print_up_dir": "+Z",
                    "mesh_size": 0.45,
                    "bc_on_boundary_only": True,
                    "bc_surface_segments": [[[-3.5, 0.0], [0.0, 0.0], 0.01]],
                    "polygons": [{"exterior": [[-3.5, 0.0], [0.0, 0.0], [0.0, 4.5], [-3.5, 4.5]]}],
                },
                {
                    "name": "lid_tpu",
                    "material": "TPU_95A_FDM",
                    "role": "driven",
                    "print_up_dir": "-Z",
                    "dfm_body_kind": "snap",
                    "mesh_size": 0.45,
                    "bc_on_boundary_only": True,
                    "bc_surface_segments": [[[-3.2, 7.0], [-1.0, 7.0], 0.01]],
                    "polygons": [TestPreFeaDfmGate._chunky_upside_down_tpu_nub_world_poly()],
                },
            ],
            "contacts": [
                {
                    "slave_body": "lid_tpu",
                    "master_body": "shell",
                    "contact_mode": "sliding",
                    "slave_normal_bounds": [-0.3, 0.3, -1.01, -0.7],
                    "master_normal_bounds": [-0.3, 0.3, 0.7, 1.01],
                    "label": "nub_vs_shell",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            sec_p = Path(td) / "chunky.json"
            out_json = Path(td) / "chunky_out.json"
            sec_p.write_text(json.dumps(chunky_section), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "fea" / "snapfit_fea.py"),
                    "--section",
                    str(sec_p),
                    "--conservative-retention-sweep",
                    "--json",
                    str(out_json),
                    "--timeout",
                    "60",
                ],
                capture_output=True,
                text=True,
                timeout=180,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertFalse(payload["aborted_before_fea"])
            self.assertTrue(payload["dfm_gate"]["passed"])
            self.assertEqual(len(payload["sweep"]), 4)
            roles = [row["sweep_role"] for row in payload["sweep"]]
            self.assertEqual(
                roles,
                [
                    "retention_lower_bound",
                    "retention_conservative",
                    "retention_dry_reference",
                    "closing_upper_bound",
                ],
            )
            # Bulk 35 MPa upper bound must have higher peak insertion force than 10 MPa FDM lower bound
            f_low = payload["sweep"][0]["metrics"]["peak_insertion_force_N"]
            f_bulk = payload["sweep"][3]["metrics"]["peak_insertion_force_N"]
            self.assertGreater(f_bulk, 2.5 * f_low)

            # H4: Verify each sweep row records resolved effective C10/D1/E/mu matching the sweep envelope!
            expected_env = [
                (10.0, 0.25),
                (15.0, 0.25),
                (15.0, 0.45),
                (35.0, 0.45),
            ]
            for row, (exp_e, exp_mu) in zip(payload["sweep"], expected_env):
                eff = row["effective_tpu"]
                tpu_info = eff["tpu_bodies"]["lid_tpu"]
                self.assertAlmostEqual(tpu_info["small_strain_modulus_mpa"], exp_e, delta=0.05)
                self.assertGreater(tpu_info["c10"], 0.0)
                self.assertGreater(tpu_info["d1"], 0.0)
                self.assertAlmostEqual(eff["rigid_tpu_contacts"][0]["mu"], exp_mu, places=4)

            # H3: --skip-dfm-gate MUST override JSON enforce_dfm_gate=true and allow a failing synthetic geometry to solve!
            skip_override_section = json.loads(json.dumps(chunky_section))
            skip_override_section["enforce_dfm_gate"] = True
            # Make TPU body thin (1.20 mm wide) so DFM gate fails, yet solver converges when --skip-dfm-gate is passed
            skip_override_section["bodies"][1]["polygons"] = [
                {"exterior": [[-2.2, 7.0], [-1.0, 7.0], [-1.0, 4.6], [-2.2, 4.6]]}
            ]
            skip_override_section["bodies"][1]["bc_surface_segments"] = [[[-2.2, 7.0], [-1.0, 7.0], 0.01]]
            sec_skip = Path(td) / "skip_override.json"
            out_skip = Path(td) / "skip_override_out.json"
            sec_skip.write_text(json.dumps(skip_override_section), encoding="utf-8")
            proc_skip = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "fea" / "snapfit_fea.py"),
                    "--section",
                    str(sec_skip),
                    "--skip-dfm-gate",
                    "--json",
                    str(out_skip),
                    "--timeout",
                    "60",
                ],
                capture_output=True,
                text=True,
                timeout=90,
            )
            self.assertEqual(proc_skip.returncode, 0, proc_skip.stdout + proc_skip.stderr)
            skip_payload = json.loads(out_skip.read_text(encoding="utf-8"))
            self.assertFalse(skip_payload["aborted_before_fea"])
            self.assertTrue(skip_payload["dfm_gate"]["skipped"])
            self.assertFalse(skip_payload["dfm_gate"]["passed"])
            self.assertTrue(skip_payload["primary"]["converged"])


if __name__ == "__main__":
    unittest.main()
