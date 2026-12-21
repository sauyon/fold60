#!/usr/bin/env python3
"""Fault-injection regression tests for scripts/route_pcbs.py retry/gate logic (PR #43 R1 blocker).

Runs without KiCad/Freerouting: a stub `pcbnew` module is installed and every tool-calling helper is mocked.
Asserts that route_side() tracks DRC + the U_MCU1 <= UMCU1_BCU_SEG_MAX B.Cu segment gate strictly per attempt, fails closed
(RuntimeError, no export) when retries exhaust, applies the gate to --reuse-ses, and exports exactly the bytes
that were DRC'd.

    python3 tests/route_pcbs/test_route_retry_failclosed.py
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_stub = types.ModuleType("pcbnew")  # never touched: all pcbnew-using helpers are mocked
_stub.__spec__ = importlib.machinery.ModuleSpec("pcbnew", None)
sys.modules["pcbnew"] = _stub
_spec = importlib.util.spec_from_file_location("route_pcbs_under_test", os.path.join(ROOT, "scripts", "route_pcbs.py"))
rp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rp)
LIMIT = rp.UMCU1_BCU_SEG_MAX  # largest passing U_MCU1 B.Cu segment count
OVER = LIMIT + 1

RAW = b"(kicad_pcb unrouted)"


def _read(path):
    with open(path, "rb") as f:
        return f.read()


class Harness:
    """Scripted per-attempt outcomes. Each routing outcome is an int (unrouted count, 999 = timeout),
    the string 'noses' (Freerouting rc!=0 / missing SES -> RuntimeError), or a (drc_tuple, umcu_segs) pair
    meaning 'fully routed, then DRC/gate returns these'."""

    def __init__(self, tc, outcomes):
        self.tc = tc
        self.outcomes = list(outcomes)
        self.attempt = 0
        self.current = None
        self.exports = []
        self.drc_bytes = None
        self.pcb = None

    def install(self, pcb_path):
        self.pcb = pcb_path
        m = {
            "configure_board_and_export_dsn": lambda *a, **k: None,
            "patch_dsn_rules": lambda *a, **k: None,
            "run_freerouting": self.run_freerouting,
            "import_ses_and_add_gnd_pours": self.import_ses,
            "prune_dangling_stitch_vias_and_drc": self.drc,
            "count_umcu1_bcu_segs": self.segs,
            "export_fab_and_renders": self.export,
        }
        saved = {k: getattr(rp, k) for k in m}
        for k, v in m.items():
            setattr(rp, k, v)
        self.tc.addCleanup(lambda: [setattr(rp, k, v) for k, v in saved.items()])

    def run_freerouting(self, dsn, ses, passes):
        self.attempt += 1
        out = self.outcomes.pop(0)
        if out == "noses":
            raise RuntimeError("Freerouting failed (rc=1) or did not produce a non-empty SES")
        if isinstance(out, int):
            self.current = None
            return out
        self.current = out
        with open(ses, "w") as f:
            f.write("ses")
        return 0

    def import_ses(self, side, pcb, ses):
        with open(pcb, "wb") as f:
            f.write(RAW + b" routed attempt %d" % self.attempt)

    def drc(self, pcb, j, t):
        self.drc_bytes = _read(pcb)
        return self.current[0] + (rp._sha256_file(pcb),)

    def segs(self, pcb):
        return self.current[1]

    def export(self, side, pcb):
        self.exports.append(_read(pcb))


CLEAN = (0, 0, 0)


class RouteRetryFailClosed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.paths = [os.path.join(d, n) for n in ("b.kicad_pcb", "b.dsn", "b.ses", "drc.json", "drc.txt")]
        with open(self.paths[0], "wb") as f:
            f.write(RAW)
        self._stdout = sys.stdout
        sys.stdout = open(os.devnull, "w")
        self.addCleanup(self._restore)

    def _restore(self):
        sys.stdout.close()
        sys.stdout = self._stdout

    def run_side(self, side, outcomes, reuse=False, ses_exists=False):
        h = Harness(self, outcomes)
        h.install(self.paths[0])
        if ses_exists:
            with open(self.paths[2], "w") as f:
                f.write("ses")
            h.current = outcomes[0]
        return h, (lambda: rp.route_side(side, *self.paths, reuse_ses=reuse))

    def test_nick_clean_over_gate_then_timeouts_fails_closed(self):
        # Attempt 1: DRC 0/0/0 but one seg over the gate; attempts 2-4 time out (999). Must NOT export the restored unrouted board.
        h, go = self.run_side("left", [(CLEAN, OVER), 999, 999, 999])
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])

    def test_all_attempts_over_gate_fails_closed(self):
        h, go = self.run_side("left", [(CLEAN, OVER)] * 4)
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])

    def test_missing_ses_and_timeouts_fail_closed(self):
        h, go = self.run_side("left", ["noses", 999, 3, "noses"])
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])

    def test_stale_clean_drc_not_reused_after_dirty_attempt(self):
        h, go = self.run_side("left", [(CLEAN, OVER), ((1, 0, 0), 5), ((0, 0, 2), 5), 999])
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])

    def test_recovers_on_later_attempt_and_exports_drcd_bytes(self):
        h, go = self.run_side("left", [999, (CLEAN, OVER), (CLEAN, LIMIT)])
        self.assertEqual(go(), CLEAN)
        self.assertEqual(len(h.exports), 1)
        self.assertEqual(h.exports[0], h.drc_bytes)
        self.assertEqual(h.exports[0], RAW + b" routed attempt 3")

    def test_right_side_has_no_umcu_gate_but_still_fails_closed(self):
        h, go = self.run_side("right", [(CLEAN, 999)])
        self.assertEqual(go(), CLEAN)
        self.assertEqual(len(h.exports), 1)
        h, go = self.run_side("right", [((2, 0, 0), 0), 999])
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])

    def test_reuse_ses_applies_segment_gate(self):
        h, go = self.run_side("left", [(CLEAN, OVER)], reuse=True, ses_exists=True)
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])

    def test_reuse_ses_applies_drc_gate(self):
        h, go = self.run_side("left", [((0, 1, 0), 10)], reuse=True, ses_exists=True)
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])

    def test_reuse_ses_clean_exports(self):
        h, go = self.run_side("left", [(CLEAN, LIMIT)], reuse=True, ses_exists=True)
        self.assertEqual(go(), CLEAN)
        self.assertEqual(h.exports, [h.drc_bytes])

    def test_board_mutated_after_drc_refuses_export(self):
        h, go = self.run_side("left", [(CLEAN, LIMIT)] * 4)
        orig_segs = h.segs

        def segs_then_mutate(pcb):
            n = orig_segs(pcb)
            with open(pcb, "ab") as f:
                f.write(b" tampered")
            return n

        rp.count_umcu1_bcu_segs = segs_then_mutate
        with self.assertRaises(RuntimeError):
            go()
        self.assertEqual(h.exports, [])


class PruneDrcHashPin(unittest.TestCase):
    """Drives the real prune_dangling_stitch_vias_and_drc with a mocked kicad-cli: the SHA it returns must be
    the bytes the JSON DRC saw, and a board changed between the JSON DRC and the text DRC must fail closed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.pcb, self.j, self.t = (os.path.join(d, n) for n in ("b.kicad_pcb", "drc.json", "drc.txt"))
        with open(self.pcb, "wb") as f:
            f.write(RAW)
        saved = rp._run_kicad_drc
        self.addCleanup(lambda: setattr(rp, "_run_kicad_drc", saved))
        self._stdout = sys.stdout
        sys.stdout = open(os.devnull, "w")
        self.addCleanup(lambda: (sys.stdout.close(), setattr(sys, "stdout", self._stdout)))

    def _fake_drc(self, mutate_on_text):
        def run(cmd, out_path, env, allow_violation_rc=False):
            if "json" in cmd:
                with open(out_path, "w") as f:
                    f.write('{"violations": [], "unconnected_items": []}')
            else:
                if mutate_on_text:
                    with open(self.pcb, "ab") as f:
                        f.write(b" tampered")
                with open(out_path, "w") as f:
                    f.write("report")
        rp._run_kicad_drc = run

    def test_returns_sha_of_json_drc_bytes(self):
        self._fake_drc(mutate_on_text=False)
        res = rp.prune_dangling_stitch_vias_and_drc(self.pcb, self.j, self.t)
        self.assertEqual(res, (0, 0, 0, rp._sha256_file(self.pcb)))

    def test_board_changed_between_json_and_text_drc_fails_closed(self):
        self._fake_drc(mutate_on_text=True)
        with self.assertRaises(RuntimeError):
            rp.prune_dangling_stitch_vias_and_drc(self.pcb, self.j, self.t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
