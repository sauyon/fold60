#!/usr/bin/env python3
"""Verify the checked-in Fold60 release without regenerating manufacturing files."""
import argparse
from pathlib import Path

from board_data import ROOT
from checks import assembly, firmware, pcb
from kicad_io import parse_kicad_pcb


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    left, right = pcb.verify_electrical_and_bipartite()
    panel = parse_kicad_pcb(Path(ROOT) / "fab/fold60_panel.kicad_pcb")
    firmware.verify_zmk()
    firmware.verify_gpio_vs_board()
    pcb.verify_pcb_geometry(left, right, panel)
    pcb.verify_drc_and_fab(left, right, panel)
    pcb.verify_route_retry_failclosed()
    assembly.verify_assembly(left, right)
    print("\nAll required Fold60 design checks passed.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        raise SystemExit(f"[FAIL] {exc}") from exc
