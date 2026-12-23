"""Tests for the lean visual-only 3D Mechanism Inspector."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Preview3dInspectorTests(unittest.TestCase):
    def test_preview_redirect_preserves_query_params(self):
        html = (ROOT / "tools" / "preview-3d.html").read_text(encoding="utf-8")
        self.assertIn("URLSearchParams(window.location.search)", html)
        self.assertIn('params.set("view", "3d")', html)

    def test_ipad_tester_contains_only_visual_mechanism_inspector(self):
        html = (ROOT / "tools" / "ipad-tester.html").read_text(encoding="utf-8")
        for token in (
            'id="mechanismInspectorDrawer"',
            'data-cam="coverSeam"',
            'data-cam="spineLock"',
            'id="btnSliceFlip"',
            'data-ghost="leftShell"',
            'data-ghost="rightShell"',
            'data-ghost="topCover"',
            'data-ghost="keycover"',
            'id="coverLiftSlider"',
            'id="spineLatchSlider"',
        ):
            self.assertIn(token, html, f"Missing visual inspector control {token!r}")

        # Verify browser-side tolerance/collision/URL-override bloat stays removed
        for removed in (
            'data-tol-preset=',
            'data-roi=',
            'id="stlOverrideDrawer"',
            'id="analysisBadge"',
            'stl_override',
        ):
            self.assertNotIn(removed, html, f"Removed feature {removed!r} unexpectedly present in HTML")

    def test_fold60_3d_visual_inspector_invariants(self):
        js = (ROOT / "tools" / "fold60-3d.js").read_text(encoding="utf-8")
        # Syntax check
        subprocess.run(["node", "--check", "tools/fold60-3d.js"], cwd=str(ROOT), check=True, timeout=30)

        # Spine latch folds rigidly with Left half
        self.assertIn("shellL: mkGrp(this.leftInner)", js)
        self.assertIn("spineLatch: mkGrp(this.leftInner)", js)
        self.assertNotIn("spineLatch: mkGrp(this.assemblyRoot)", js)

        # Translucent TPU keycovers omit opaque BackSide cutMat
        self.assertIn("cutMat: null", js)
        self.assertIn("cm.visible = sliceOn && !isGhosted", js)

        # Zero browser-side collision/tolerance/URL-override engine symbols
        for removed in (
            "TOLERANCE_PRESETS",
            "analyzeMeshPairClearance",
            "validateStlOverrideUrl",
            "loadStlOverride",
            "splitPositionsAtZ",
        ):
            self.assertNotIn(removed, js, f"Removed symbol {removed!r} unexpectedly present in fold60-3d.js")

    def test_visual_inspector_controls_in_node(self):
        script = r"""
import * as THREE from "./tools/vendor/three/three.module.js";
import { Fold60Preview3D, solveFfcCurve } from "./tools/fold60-3d.js";

const v = Object.create(Fold60Preview3D.prototype);
v.state = {
  sliceAxis: "off",
  ghost: { leftShell: false, rightShell: false, topCover: false, keycover: false },
  xray: false,
  visibility: { keycovers: true },
  coverLiftMm: 0,
  spineLatchPct: 100,
};
v.matLeftShell = new THREE.MeshStandardMaterial();
v.matRightShell = new THREE.MeshStandardMaterial();
v.matLeftCover = new THREE.MeshStandardMaterial();
v.matRightCover = new THREE.MeshStandardMaterial();
v.matAuxBtn = new THREE.MeshStandardMaterial();
v.matKeycover = new THREE.MeshStandardMaterial({ transparent: true, opacity: 0.5 });
const covCut = { userData: { ghostKey: "topCover" }, visible: false };
const shCut = { userData: { ghostKey: "leftShell" }, visible: false };
v.sectionCutMeshes = [covCut, shCut];
v._requestRender = () => {};
v._applyFoldAndExplode = () => {};

// Ghost + section cut visibility sync
v.state.sliceAxis = "y";
v._syncSectionCutVisibility();
const sliceOnCovCut = covCut.visible;
const sliceOnKcSide = v.matKeycover.side === THREE.DoubleSide;

v.setPartGhost("topCover", true);
const ghostCovCut = covCut.visible;
const ghostShCut = shCut.visible;
const ghostCovOpacity = v.matLeftCover.opacity;

v.setPartGhost("topCover", false);
const unghostCovCut = covCut.visible;

v.state.sliceAxis = "off";
v._syncSectionCutVisibility();
const sliceOffKcSide = v.matKeycover.side === THREE.FrontSide;

// Mechanism slider clamping
v.setCoverLift(22);
const liftMax = v.state.coverLiftMm;
v.setCoverLift(-5);
const liftMin = v.state.coverLiftMm;
v.setSpineLatchTravel(140);
const latchMax = v.state.spineLatchPct;
v.setSpineLatchTravel(-10);
const latchMin = v.state.spineLatchPct;

// FFC curve solver sanity
const cad = { slabH: 7.0, ffcTipX: 7.5, ffcZ0: 2.3, ffcFlexLen: 18.0 };
const ffc0 = solveFfcCurve(0, cad);
const ffc180 = solveFfcCurve(180, cad);

console.log(JSON.stringify({
  sliceOnCovCut, sliceOnKcSide, ghostCovCut, ghostShCut, ghostCovOpacity,
  unghostCovCut, sliceOffKcSide, liftMax, liftMin, latchMax, latchMin,
  ffc0Len: Number(ffc0.len.toFixed(2)),
  ffc180Len: Number(ffc180.len.toFixed(2)),
}));
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        data = json.loads(proc.stdout)
        self.assertTrue(data["sliceOnCovCut"])
        self.assertTrue(data["sliceOnKcSide"])
        self.assertFalse(data["ghostCovCut"])
        self.assertTrue(data["ghostShCut"])
        self.assertLess(data["ghostCovOpacity"], 0.3)
        self.assertTrue(data["unghostCovCut"])
        self.assertTrue(data["sliceOffKcSide"])
        self.assertEqual(data["liftMax"], 15.0)
        self.assertEqual(data["liftMin"], 0.0)
        self.assertEqual(data["latchMax"], 100)
        self.assertEqual(data["latchMin"], 0)
        self.assertAlmostEqual(data["ffc0Len"], 18.0, delta=0.2)
        self.assertAlmostEqual(data["ffc180Len"], 18.0, delta=0.2)


if __name__ == "__main__":
    unittest.main()
