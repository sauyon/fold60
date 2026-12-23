#!/usr/bin/env python3
"""Reusable nonlinear anisotropic FDM FEA snap-fit & interlock CLI for fold60.

Examples:
  # 1. Ground-truth mini-box v4 calibration + XY swell tolerance sweep:
  nix-shell scripts/fea/shell.nix --run \\
    "python3 scripts/fea/snapfit_fea.py --preset minibox_v4 --xy-swell 0.0,0.10,0.15 \\
      --plot /tmp/fea_minibox_v4_calibration.png --json /tmp/fea_minibox_v4_calibration.json"

  # 2. Arbitrary 2D section JSON (e.g. item 5 all-TPU snap cover or item 7 spine lock):
  nix-shell scripts/fea/shell.nix --run \\
    "python3 scripts/fea/snapfit_fea.py --section my_latch_section.json --plot out.png --json out.json"

  # 3. Slice STLs into an editable 2D section JSON (explicit BCs & contacts required before solving):
  nix-shell scripts/fea/shell.nix --run \\
    "python3 scripts/fea/snapfit_fea.py --stl shell=s.stl,lid=l.stl,lid_tpu=t.stl \\
      --plane -121.57,64.436,-0.225,-0.974 --clip -5.2,-0.2,0.5,7.2 \\
      --slice-only-out /tmp/candidate_section.json"

  # 4. 4-zone staggered PETG<->TPU interlock peel or shear test (zero chemical adhesion):
  nix-shell scripts/fea/shell.nix --run \\
    "python3 scripts/fea/snapfit_fea.py --preset staggered_interlock --mode peel \\
      --d-petg 1.80 --d-tpu 1.80 --pitch 5.00 --z-strata 0.36,0.24,0.24,0.36 --plot peel.png"
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.fea.ccx_runner import SimulationConfig, SimulationResult, run_simulation
from scripts.fea.dfm_gate import DfmGateReport, evaluate_config_dfm_gate
from scripts.fea.interlock import build_staggered_interlock_config
from scripts.fea.materials import (
    HYPERELASTIC_CONSTITUTIVE_OVERRIDE_KEYS,
    HyperelasticMaterial,
    TPU_PETG_FRICTION_DRY,
    conservative_retention_sweep,
    get_material,
    is_tpu_material,
)
from scripts.fea.mesher import (
    BodySpec,
    ContactPairSpec,
    PolygonSpec,
    SpanSpringSpec,
    apply_xy_swell_to_polygons,
    extract_section_from_stls,
)
from scripts.fea.minibox_v4 import build_minibox_v4_config
from scripts.fea.visualize import export_deformed_meshes, plot_calibration_figure


def load_config_from_json(path: Path, xy_swell_mm: float = 0.0, mode_override: Optional[str] = None) -> SimulationConfig:
    """Load a generic 2D section SimulationConfig from a JSON file."""
    data: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    bodies: List[BodySpec] = []
    tpu_polys_all: List[PolygonSpec] = []
    for b in data["bodies"]:
        if "TPU" in str(b.get("material", "")).upper():
            for p in b["polygons"]:
                tpu_polys_all.append(
                    PolygonSpec(
                        exterior=[tuple(pt) for pt in p["exterior"]],
                        holes=[[tuple(pt) for pt in h] for h in p.get("holes", [])],
                    )
                )

    default_print_up_dir = data.get("print_up_dir", "+Z")
    for b in data["bodies"]:
        polys = [
            PolygonSpec(
                exterior=[tuple(pt) for pt in p["exterior"]],
                holes=[[tuple(pt) for pt in h] for h in p.get("holes", [])],
            )
            for p in b["polygons"]
        ]
        is_tpu_body = is_tpu_material(b["material"])
        if abs(xy_swell_mm) > 1e-6 and b.get("apply_swell", not is_tpu_body):
            swell_amt = float(b.get("swell_fraction", 0.5)) * xy_swell_mm
            polys = apply_xy_swell_to_polygons(
                polys,
                swell_mm=swell_amt,
                protect_polys=tpu_polys_all if (not is_tpu_body and b.get("role") != "fixed") else None,
            )
        segs = [
            (tuple(s[0]), tuple(s[1]), float(s[2]))
            for s in b.get("bc_surface_segments", [])
        ]
        bodies.append(
            BodySpec(
                name=b["name"],
                material=b["material"],
                polygons=polys,
                role=b.get("role", "free"),
                mesh_size=b.get("mesh_size"),
                initial_shift=tuple(b.get("initial_shift", [0.0, 0.0])),
                bc_box=tuple(b["bc_box"]) if b.get("bc_box") else None,
                bc_on_boundary_only=bool(b.get("bc_on_boundary_only", False)),
                bc_surface_segments=segs,
                contact_box=tuple(b["contact_box"]) if b.get("contact_box") else None,
                refine_boxes=[tuple(rb) for rb in b.get("refine_boxes", [])],
                hex_element_type=b.get("hex_element_type"),
                print_up_dir=str(b.get("print_up_dir", default_print_up_dir)),
                dfm_body_kind=str(b.get("dfm_body_kind", "auto")),
                allow_hrm_overhang_deg=(
                    float(b["allow_hrm_overhang_deg"])
                    if b.get("allow_hrm_overhang_deg") is not None
                    else None
                ),
                print_group=b.get("print_group"),
            )
        )

    contacts = [
        ContactPairSpec(
            slave_body=c["slave_body"],
            master_body=c["master_body"],
            mu=c.get("mu"),
            slave_box=tuple(c["slave_box"]) if c.get("slave_box") else None,
            master_box=tuple(c["master_box"]) if c.get("master_box") else None,
            contact_mode=c.get("contact_mode", "sliding"),
            mating_tol=float(c.get("mating_tol", 0.08)),
            slave_normal_bounds=tuple(c["slave_normal_bounds"]) if c.get("slave_normal_bounds") else None,
            master_normal_bounds=tuple(c["master_normal_bounds"]) if c.get("master_normal_bounds") else None,
            track_peel=bool(c.get("track_peel", False)),
            label=c.get("label", ""),
        )
        for c in data.get("contacts", [])
    ]

    span_springs = [
        SpanSpringSpec(
            name=sp.get("name", f"SP_{i}"),
            body_a=sp["body_a"],
            body_b=sp["body_b"],
            box_a=tuple(sp["box_a"]),
            box_b=tuple(sp["box_b"]),
            kx_total=float(sp.get("kx_total", 0.0)),
            kz_total=float(sp.get("kz_total", 0.0)),
        )
        for i, sp in enumerate(data.get("span_springs", []))
    ]

    peel_monitors = {
        k: (v[0], v[1], tuple(v[2]))
        for k, v in data.get("peel_monitors", {}).items()
    }

    name = data.get("name", path.stem)
    if abs(xy_swell_mm) > 1e-6:
        name = f"{name}_swell{xy_swell_mm:+.2f}"

    return SimulationConfig(
        name=name,
        bodies=bodies,
        contacts=contacts,
        mode=mode_override or data.get("mode", "snap_cycle"),
        thickness_y=float(data.get("thickness_y", 1.0)),
        effective_width_mm=float(data.get("effective_width_mm", 1.0)),
        close_dx=float(data.get("close_dx", 0.0)),
        close_dz=float(data.get("close_dz", -2.0)),
        close_hold_frac=float(data.get("close_hold_frac", 0.0)),
        close_amp_x=[tuple(p) for p in data["close_amp_x"]] if data.get("close_amp_x") else None,
        close_amp_z=[tuple(p) for p in data["close_amp_z"]] if data.get("close_amp_z") else None,
        run_pulloff=bool(data.get("run_pulloff", True)),
        pulloff_target_uz=data.get("pulloff_target_uz"),
        test_disp_mm=float(data.get("test_disp_mm", 0.25)),
        solver_type=data.get("solver_type", "static"),
        use_c3d8i=bool(data.get("use_c3d8i", True)),
        tpu_use_c3d8i=bool(data.get("tpu_use_c3d8i", True)),
        dt_init=float(data.get("dt_init", 0.03)),
        dt_max=float(data.get("dt_max", 0.04)),
        span_springs=span_springs,
        material_overrides=data.get("material_overrides", {}),
        build_layer_normal=tuple(data.get("build_layer_normal", [0.0, 0.0, 1.0])),
        bulge_probe_body=data.get("bulge_probe_body"),
        bulge_probe_box=tuple(data["bulge_probe_box"]) if data.get("bulge_probe_box") else None,
        gap_probe_body=data.get("gap_probe_body"),
        gap_probe_box=tuple(data["gap_probe_box"]) if data.get("gap_probe_box") else None,
        seated_dz_ref=data.get("seated_dz_ref"),
        peel_monitors=peel_monitors,
        default_lc=data.get("default_lc"),
        allow_no_contacts=bool(data.get("allow_no_contacts", False)),
        enforce_dfm_gate=bool(data.get("enforce_dfm_gate", False)),
    )


def _validate_tpu_material_name(name: str) -> HyperelasticMaterial:
    """Validate that `name` resolves to a known TPU/hyperelastic material preset."""
    mat = get_material(name)
    if not isinstance(mat, HyperelasticMaterial) or not is_tpu_material(name):
        raise ValueError(
            f"--tpu-material '{name}' must be a TPU/hyperelastic preset, "
            f"got rigid material '{type(mat).__name__}'."
        )
    return mat


def _parse_csv_tokens(raw: str, flag_name: str) -> List[str]:
    """Parse a comma-separated CLI list fail-closed (rejecting empty tokens like ',' or '0.25,')."""
    if raw is None or not raw.strip():
        raise ValueError(f"{flag_name} cannot be empty.")
    tokens = [tok.strip() for tok in raw.split(",")]
    if any(not tok for tok in tokens):
        raise ValueError(f"{flag_name} contains an empty token: '{raw}'")
    return tokens


def _parse_float_csv(raw: str, flag_name: str, *, allow_negative: bool = True) -> List[float]:
    tokens = _parse_csv_tokens(raw, flag_name)
    vals: List[float] = []
    for tok in tokens:
        try:
            v = float(tok)
        except ValueError as exc:
            raise ValueError(f"{flag_name} contains invalid float '{tok}'") from exc
        if not math.isfinite(v):
            raise ValueError(f"{flag_name} must be finite, got '{tok}'")
        if not allow_negative and v < 0.0:
            raise ValueError(f"{flag_name} must be >= 0.0, got '{tok}'")
        vals.append(v)
    return vals


def _format_mu_tag(mu: float) -> str:
    """Format a friction coefficient into a collision-free filesystem/workdir token (e.g. mu0p251)."""
    text = f"{mu:.6f}".rstrip("0").rstrip(".")
    if "." not in text:
        text = f"{text}.00"
    elif len(text.split(".", 1)[1]) == 1:
        text = f"{text}0"
    return "mu" + text.replace(".", "p")


def apply_tpu_sweep_overrides(
    cfg: SimulationConfig,
    tpu_material: Optional[str] = None,
    tpu_mu: Optional[float] = None,
    name_suffix: str = "",
    *,
    require_tpu_body: bool = False,
    require_tpu_contact: bool = False,
) -> SimulationConfig:
    """Return a copy of `cfg` with TPU body material and/or rigid<->TPU friction overridden.

    Fail-closed guards (H4 / M2):
      - `tpu_material` must be a valid TPU/hyperelastic preset (rejects rigid PETG/PLA).
      - `tpu_mu` must be finite and >= 0.0, scoped strictly to rigid<->TPU contact pairs.
      - Rejects conflicting constitutive `material_overrides` (`c10`, `d1`, `mu1`, `alpha1`,
        `ogden_alpha`, `model`, `e_approx`) on any swept TPU body so hardcoded overrides
        can never silently defeat `--tpu-material` or `--conservative-retention-sweep`.
      - When `require_tpu_body` / `require_tpu_contact` is True, raises ValueError if
        0 matching TPU bodies or 0 matching rigid<->TPU contact pairs exist.
    """
    if tpu_material is not None:
        _validate_tpu_material_name(tpu_material)
    if tpu_mu is not None:
        if not isinstance(tpu_mu, (int, float)) or not math.isfinite(tpu_mu) or tpu_mu < 0.0:
            raise ValueError(f"tpu_mu must be finite and >= 0.0, got {tpu_mu}")

    mat_by_body: Dict[str, str] = {}
    new_bodies: List[BodySpec] = []
    swept_tpu_bodies: List[str] = []
    for b in cfg.bodies:
        if tpu_material is not None and is_tpu_material(b.material):
            new_mat = tpu_material
            swept_tpu_bodies.append(b.name)
        else:
            new_mat = b.material
            if is_tpu_material(b.material):
                swept_tpu_bodies.append(b.name)
        mat_by_body[b.name] = new_mat
        new_bodies.append(replace(b, material=new_mat))

    if require_tpu_body and not swept_tpu_bodies:
        raise ValueError(
            f"Config '{cfg.name}' contains 0 TPU bodies to sweep "
            f"(requested tpu_material={tpu_material!r}). Failing closed."
        )

    # H4: Reject conflicting constitutive hyperelastic material_overrides on swept TPU bodies
    new_overrides = {k: dict(v) for k, v in cfg.material_overrides.items()}
    if tpu_material is not None:
        for bname in swept_tpu_bodies:
            ov = new_overrides.get(bname, {})
            conflicts = sorted(k for k in ov if k.lower() in HYPERELASTIC_CONSTITUTIVE_OVERRIDE_KEYS)
            if conflicts:
                raise ValueError(
                    f"Conflicting constitutive material_overrides {conflicts} on swept TPU body "
                    f"'{bname}' would silently defeat tpu_material='{tpu_material}'. "
                    "Remove constitutive overrides on swept TPU bodies before sweeping."
                )

    new_contacts: List[ContactPairSpec] = []
    matched_tpu_rigid_contacts = 0
    for cp in cfg.contacts:
        s_tpu = is_tpu_material(mat_by_body.get(cp.slave_body, ""))
        m_tpu = is_tpu_material(mat_by_body.get(cp.master_body, ""))
        if s_tpu != m_tpu:
            matched_tpu_rigid_contacts += 1
            if tpu_mu is not None:
                new_contacts.append(replace(cp, mu=float(tpu_mu)))
            else:
                new_contacts.append(replace(cp))
        else:
            new_contacts.append(replace(cp))

    if require_tpu_contact and matched_tpu_rigid_contacts == 0:
        raise ValueError(
            f"Config '{cfg.name}' contains 0 rigid<->TPU contact pairs to sweep "
            f"(requested tpu_mu={tpu_mu!r}). Failing closed."
        )

    new_name = f"{cfg.name}_{name_suffix}" if name_suffix else cfg.name
    return replace(
        cfg,
        name=new_name,
        bodies=new_bodies,
        contacts=new_contacts,
        material_overrides=new_overrides,
    )


def _parse_kv_paths(spec: str) -> Dict[str, Path]:
    out: Dict[str, Path] = {}
    for item in spec.split(","):
        if "=" not in item:
            raise ValueError(f"Expected key=path in --stl, got '{item}'")
        k, v = item.split("=", 1)
        out[k.strip()] = Path(v.strip())
    return out


def _dump_section_json_from_stls(
    stl_spec: str,
    plane_spec: str,
    clip_spec: str,
    out_json: Path,
) -> Path:
    """Slice arbitrary STLs on a plane and emit a clean editable 2D section JSON."""
    stl_paths = _parse_kv_paths(stl_spec)
    px, py, nx, ny = (float(x) for x in plane_spec.split(","))
    cx0, cz0, cx1, cz1 = (float(x) for x in clip_spec.split(","))
    polys_by_key = extract_section_from_stls(
        stl_paths,
        plane_origin=(px, py),
        outward_normal=(nx, ny),
        clip_box=(cx0, cz0, cx1, cz1),
    )
    bodies_json = []
    for k, plist in polys_by_key.items():
        if not plist:
            continue
        is_tpu = "tpu" in k.lower()
        is_cover = "lid" in k.lower() or "cover" in k.lower()
        role = "fixed" if "shell" in k.lower() else ("free" if is_tpu else "driven")
        bodies_json.append({
            "name": k,
            "material": "TPU_95A_FDM" if is_tpu else "PETG",
            "role": role,
            "print_up_dir": "-Z" if is_cover else "+Z",
            "dfm_body_kind": "snap" if is_tpu else "rigid",
            "print_group": "cover" if is_cover else None,
            "bc_box": None,
            "polygons": [{"exterior": p.exterior, "holes": p.holes} for p in plist],
        })
    payload = {
        "name": out_json.stem,
        "mode": "snap_cycle",
        "effective_width_mm": 10.0,
        "close_dz": -2.0,
        "bodies": bodies_json,
        "contacts": [],
        "_note": "Define explicit bc_box/bc_surface_segments and contacts before running with --section.",
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_json


def _compact_metrics(m: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in m.items() if not k.endswith("_curve")}


def _curves_for_json(m: Dict[str, Any]) -> Dict[str, Any]:
    if m.get("mode") in ("peel", "shear"):
        return {"test_curve": m.get("test_curve", [])}
    return {
        "close_curve": m.get("close_curve", []),
        "release_curve": m.get("release_curve", []),
        "pulloff_curve": m.get("pulloff_curve", []),
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="fold60 nonlinear anisotropic FDM FEA snap-fit & interlock solver")
    src_grp = ap.add_mutually_exclusive_group(required=True)
    src_grp.add_argument("--preset", choices=["minibox_v4", "staggered_interlock"], help="Built-in benchmark/calibration preset")
    src_grp.add_argument("--section", type=Path, help="Path to 2D section JSON config")
    src_grp.add_argument("--stl", type=str, help="Comma-separated key=path.stl to slice into an editable section JSON (requires --slice-only-out)")

    # STL slicing args
    ap.add_argument("--plane", type=str, default="0,0,1,0", help="Slice plane origin_x,origin_y,normal_x,normal_y")
    ap.add_argument("--clip", type=str, default="-6,-0.5,1.5,7.5", help="Clip box xmin,zmin,xmax,zmax")
    ap.add_argument("--slice-only-out", type=Path, help="Required with --stl: write extracted 2D section JSON here and exit")

    # Sweep & material parameters
    ap.add_argument("--xy-swell", type=str, default="0.0", help="Comma-separated XY swell tolerances in mm (e.g. 0.0,0.10,0.15)")
    ap.add_argument("--z-offset", type=float, default=0.0, help="Z tolerance shift in mm")
    ap.add_argument("--mode", choices=["snap_cycle", "peel", "shear"], default=None, help="Override simulation loading mode")
    ap.add_argument("--petg-material", type=str, default="PETG", help="Rigid FDM material (PETG, PLA, PETG_ELASTIC)")
    ap.add_argument(
        "--tpu-material",
        type=str,
        default=None,
        help=(
            "Comma-separated TPU material(s) (TPU_95A_FDM_LOW, TPU_95A_FDM, TPU_95A_BULK, "
            "TPU_95A, TPU_95A_OGDEN, TPU_90A, TPU_85A). Defaults to TPU_95A for presets or JSON body material for --section."
        ),
    )
    ap.add_argument(
        "--tpu-mu",
        type=str,
        default=None,
        help="Optional comma-separated rigid<->TPU Coulomb friction coefficient(s) (>= 0), e.g. 0.25,0.45",
    )
    ap.add_argument(
        "--conservative-retention-sweep",
        action="store_true",
        help=(
            "Run the conservative FDM 95A TPU retention envelope: "
            "TPU_95A_FDM_LOW (10 MPa) @ mu=0.25, TPU_95A_FDM (15 MPa) @ mu=0.25 & 0.45, "
            "and TPU_95A_BULK (35 MPa) @ mu=0.45."
        ),
    )
    ap.add_argument("--no-pulloff", action="store_true", help="Skip displacement-controlled pull-off step for faster sweeps")
    ap.add_argument("--allow-no-contacts", action="store_true", help="Explicit opt-out allowing contact-free unit benchmarks in --section mode")
    dfm_grp = ap.add_mutually_exclusive_group()
    dfm_grp.add_argument(
        "--skip-dfm-gate",
        action="store_true",
        help="Bypass fail-closed pre-FEA bed-orientation overhang & TPU substance DFM gate (diagnostics still recorded)",
    )
    dfm_grp.add_argument(
        "--enforce-dfm-gate",
        action="store_true",
        help="Enforce fail-closed pre-FEA DFM gate even on built-in presets (always enforced by default on --section)",
    )
    ap.add_argument("--mesh-lc", type=float, default=None, help="Override base mesh element size (mm)")
    ap.add_argument("--minibox-stl-dir", type=Path, default=None, help="Optional explicit path to read-only minibox_v4 STL dir (defaults to built-in exact geometry)")

    # Staggered 4-zone interlock parameters (adaptive LH aware — never hardcodes 0.20 mm!)
    ap.add_argument("--d-petg", type=float, default=1.80, help="Zone 2 PETG pillar diameter (mm)")
    ap.add_argument("--d-tpu", type=float, default=1.80, help="Zone 3 TPU pillar diameter (mm)")
    ap.add_argument("--pitch", type=float, default=5.00, help="Interlock lattice pitch (mm)")
    ap.add_argument("--z-strata", type=str, default="0.36,0.24,0.24,0.36", help="Zone 1..4 Z thicknesses (mm)")
    ap.add_argument("--pillar-shape", choices=["circular", "slot"], default="circular", help="3D circular pillar area-fraction correction vs full-width slot rib")
    ap.add_argument("--test-disp", type=float, default=0.25, help="Peel/shear test displacement (mm)")

    # Outputs
    ap.add_argument("--plot", type=Path, help="Output annotated PNG path")
    ap.add_argument("--json", type=Path, help="Output JSON summary path")
    ap.add_argument("--export-deformed", type=Path, help="Optional directory to export deformed STLs for 3D preview")
    ap.add_argument("--keep-workdir", type=Path, help="Optional directory to keep CalculiX .inp/.frd/.sta files")
    ap.add_argument("--timeout", type=int, default=300, help="Per-simulation CalculiX timeout (seconds)")

    args = ap.parse_args(argv)

    # C4 fix: Never silently run a contact-free 0 N solve from raw --stl slices!
    if args.stl:
        if not args.slice_only_out:
            print(
                "ERROR: --stl requires --slice-only-out <path.json>. "
                "Slice to JSON first, define explicit BCs & contact pairs, then solve via --section <path.json>.",
                file=sys.stderr,
            )
            return 2
        _dump_section_json_from_stls(args.stl, args.plane, args.clip, args.slice_only_out)
        print(f"Extracted 2D section JSON -> {args.slice_only_out} (define explicit BCs & contacts before solving with --section)")
        return 0

    try:
        swells = _parse_float_csv(args.xy_swell, "--xy-swell", allow_negative=True)

        # Build (tpu_material, tpu_mu, case_tag, case_role) sweep matrix
        sweep_cases: List[Tuple[Optional[str], Optional[float], str, Optional[str]]] = []
        if args.conservative_retention_sweep:
            if args.tpu_material is not None or args.tpu_mu is not None:
                raise ValueError(
                    "--conservative-retention-sweep cannot be combined with explicit --tpu-material or --tpu-mu."
                )
            for rc in conservative_retention_sweep():
                sweep_cases.append((rc.tpu_material, rc.tpu_mu, rc.label, rc.role))
        else:
            if args.tpu_material is not None:
                tpu_mats: List[Optional[str]] = _parse_csv_tokens(args.tpu_material, "--tpu-material")
                for tm in tpu_mats:
                    assert tm is not None
                    _validate_tpu_material_name(tm)
            else:
                tpu_mats = [None if args.section else "TPU_95A"]

            if args.tpu_mu is not None:
                tpu_mus: List[Optional[float]] = _parse_float_csv(
                    args.tpu_mu, "--tpu-mu", allow_negative=False
                )
            else:
                tpu_mus = [None]

            multi_case = (len(tpu_mats) * len(tpu_mus)) > 1
            for tm in tpu_mats:
                for mu in tpu_mus:
                    parts: List[str] = []
                    if multi_case and tm is not None:
                        parts.append(tm.lower())
                    if mu is not None:
                        parts.append(_format_mu_tag(mu))
                    sweep_cases.append((tm, mu, "_".join(parts), None))
    except (ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    # H3: Resolve DFM gate precedence ONCE and apply it explicitly to EVERY generated SimulationConfig
    enforce_gate = (
        False
        if args.skip_dfm_gate
        else (True if args.enforce_dfm_gate else (args.section is not None))
    )

    def _build_case_config(
        sw: float,
        tpu_mat: Optional[str],
        tpu_mu: Optional[float],
        case_tag: str,
    ) -> Tuple[SimulationConfig, str]:
        if args.preset == "minibox_v4":
            cfg_out, src = build_minibox_v4_config(
                stl_dir=args.minibox_stl_dir,
                xy_swell_mm=sw,
                z_offset_mm=args.z_offset,
                tpu_material=tpu_mat or "TPU_95A",
                petg_material=args.petg_material,
                tpu_mu=TPU_PETG_FRICTION_DRY if tpu_mu is None else tpu_mu,
                run_pulloff=not args.no_pulloff,
                mesh_lc=args.mesh_lc if args.mesh_lc is not None else 0.22,
                name_suffix=case_tag,
            )
            cfg_out = replace(cfg_out, enforce_dfm_gate=enforce_gate)
            return cfg_out, src
        if args.preset == "staggered_interlock":
            z1, z2, z3, z4 = (float(x) for x in args.z_strata.split(","))
            cfg_out = build_staggered_interlock_config(
                d_petg=args.d_petg,
                d_tpu=args.d_tpu,
                pitch=args.pitch,
                z1_t=z1,
                z2_t=z2,
                z3_t=z3,
                z4_t=z4,
                mode=args.mode or "peel",
                test_disp_mm=args.test_disp,
                xy_swell_mm=sw,
                pillar_shape=args.pillar_shape,
                petg_material=args.petg_material,
                tpu_material=tpu_mat or "TPU_95A",
                tpu_mu=TPU_PETG_FRICTION_DRY if tpu_mu is None else tpu_mu,
                mesh_lc=args.mesh_lc if args.mesh_lc is not None else 0.09,
            )
            new_name = f"{cfg_out.name}_{case_tag}" if case_tag else cfg_out.name
            cfg_out = replace(cfg_out, name=new_name, enforce_dfm_gate=enforce_gate)
            return cfg_out, f"parametric_4zone_staggered_interlock ({args.pillar_shape})"

        cfg_out = load_config_from_json(args.section, xy_swell_mm=sw, mode_override=args.mode)
        if args.no_pulloff:
            cfg_out.run_pulloff = False
        if args.allow_no_contacts:
            cfg_out.allow_no_contacts = True
        if args.mesh_lc is not None:
            cfg_out.default_lc = args.mesh_lc
        # H3: Explicitly resolve enforce_dfm_gate precedence (--skip-dfm-gate overrides JSON enforce_dfm_gate=true!)
        cfg_out.enforce_dfm_gate = enforce_gate

        need_tpu_body = bool(args.conservative_retention_sweep or args.tpu_material is not None)
        need_tpu_contact = bool(args.conservative_retention_sweep or args.tpu_mu is not None)
        if tpu_mat is not None or tpu_mu is not None or case_tag or need_tpu_body or need_tpu_contact:
            cfg_out = apply_tpu_sweep_overrides(
                cfg_out,
                tpu_material=tpu_mat,
                tpu_mu=tpu_mu,
                name_suffix=case_tag,
                require_tpu_body=need_tpu_body,
                require_tpu_contact=need_tpu_contact,
            )
        return cfg_out, str(args.section)

    # H3: Build & preflight EVERY sweep case BEFORE launching ANY Gmsh/CalculiX solve!
    planned_cases: List[Tuple[str, SimulationConfig, Optional[str]]] = []
    source_info = ""
    dfm_case_reports: List[Tuple[str, str, DfmGateReport]] = []
    try:
        for sw in swells:
            for tpu_mat, tpu_mu, case_tag, case_role in sweep_cases:
                label = f"{sw:+.2f} mm" + (f" ({case_tag})" if case_tag else "")
                cfg, source_info = _build_case_config(sw, tpu_mat, tpu_mu, case_tag)
                rep = evaluate_config_dfm_gate(
                    cfg,
                    enforce=enforce_gate,
                    skipped=args.skip_dfm_gate,
                )
                planned_cases.append((label, cfg, case_role))
                dfm_case_reports.append((label, cfg.name, rep))
    except (ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    all_dfm_passed = all(rep.passed for _, _, rep in dfm_case_reports)
    primary_dfm = dfm_case_reports[0][2]
    failing_dfm_cases = [(lbl, cname, rep) for lbl, cname, rep in dfm_case_reports if not rep.passed]
    flat_violations: List[Dict[str, Any]] = []
    for lbl, cname, rep in dfm_case_reports:
        for v in rep.violations:
            vd = {
                "case": lbl,
                "config_name": cname,
                "body": v.body,
                "code": v.code,
                "message": v.message,
                "measured": v.measured,
                "limit": v.limit,
                "unit": v.unit,
                "details": v.details,
            }
            flat_violations.append(vd)

    if args.skip_dfm_gate:
        agg_summary = (
            f"DFM gate skipped across {len(dfm_case_reports)} sweep case(s) "
            f"({len(flat_violations)} diagnostic violation(s))."
        )
    elif all_dfm_passed:
        agg_summary = (
            f"DFM gate PASSED across all {len(dfm_case_reports)} sweep case(s) "
            f"({len(primary_dfm.bodies)} body(s))."
        )
    else:
        fail_labels = ", ".join(lbl for lbl, _, _ in failing_dfm_cases)
        agg_summary = (
            f"DFM gate FAILED on {len(failing_dfm_cases)}/{len(dfm_case_reports)} sweep case(s) "
            f"[{fail_labels}] ({len(flat_violations)} violation(s))."
        )

    combined_dfm_dict: Dict[str, Any] = {
        "passed": all_dfm_passed,
        "enforced": enforce_gate and not args.skip_dfm_gate,
        "skipped": args.skip_dfm_gate,
        "case_count": len(dfm_case_reports),
        "failed_case_count": len(failing_dfm_cases),
        "violation_count": len(flat_violations),
        "summary": agg_summary,
        "violations": flat_violations,
        "bodies": primary_dfm.to_dict()["bodies"],
        "cases": [
            {"label": lbl, "config_name": cname, **rep.to_dict()}
            for lbl, cname, rep in dfm_case_reports
        ],
    }

    if enforce_gate and not all_dfm_passed:
        print(f"ERROR: {agg_summary}", file=sys.stderr)
        for lbl, _cname, rep in failing_dfm_cases:
            for v in rep.violations:
                print(f"  - [{lbl}] [{v.code}] {v.message}", file=sys.stderr)
        if args.json:
            fail_payload = {
                "source": source_info,
                "aborted_before_fea": True,
                "dfm_gate": combined_dfm_dict,
                "primary": None,
                "primary_curves": {},
                "sweep": [],
            }
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(fail_payload, indent=2), encoding="utf-8")
            print(f"Saved fail-closed DFM gate JSON -> {args.json}", file=sys.stderr)
        return 2

    results: List[Tuple[str, SimulationResult, Optional[str]]] = []

    for label, cfg, case_role in planned_cases:
        wdir = (args.keep_workdir / cfg.name) if args.keep_workdir else None
        try:
            res = run_simulation(cfg, keep_workdir=wdir, timeout_s=args.timeout)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        results.append((label, res, case_role))
        m = res.metrics
        to_tag = " [TIMED OUT]" if m.get("timed_out") else ""
        if m.get("mode") in ("peel", "shear"):
            print(
                f"[{cfg.name}]{to_tag} converged={res.converged} (rc={m.get('returncode')}, {res.runtime_s:.1f}s) | "
                f"peak_{m.get('mode')}={m.get('peak_test_force_N', 0):.3f} N (eff_w={m.get('effective_width_mm', 0):.2f} mm) | "
                f"util_XY/Z={m.get('max_petg_util_xy')}/{m.get('max_petg_util_z_interlayer')} | "
                f"peeq={float(m.get('max_petg_peeq', 0))*100:.2f}% | normal_peel={m.get('max_tpu_peel_gap_mm', 0):.3f} mm"
            )
        else:
            print(
                f"[{cfg.name}]{to_tag} converged={res.converged} (rc={m.get('returncode')}, {res.runtime_s:.1f}s) | "
                f"snap_over={m.get('snap_over_force_N')} N | peak_ins={m.get('peak_insertion_force_N')} N | "
                f"pulloff={m.get('retention_pulloff_force_N')} N (disengaged={m.get('pulloff_disengaged')}) | "
                f"eq_bulge={m.get('equilibrium_bulge_mm'):+.3f} mm | eq_gap={m.get('equilibrium_lid_gap_mm'):+.3f} mm | "
                f"snapped={m.get('snapped_cleanly')} | util_XY/Z={m.get('max_petg_util_xy')}/{m.get('max_petg_util_z_interlayer')} | "
                f"normal_peel={m.get('max_tpu_peel_gap_mm', 0):.3f} mm"
            )

    primary = results[0][1]
    plot_results = [(lbl, res) for lbl, res, _ in results]
    if args.plot:
        paper_1d = 18.9 if args.preset == "minibox_v4" else None
        # Dynamic title generated strictly from actual primary metrics (H3 fix: never hardcoded!)
        plot_calibration_figure(
            primary,
            args.plot,
            title=None,
            sweep_results=plot_results if len(plot_results) > 1 else None,
            paper_1d_force_N=paper_1d,
        )
        print(f"Saved plot -> {args.plot}")

    if args.export_deformed:
        exp = export_deformed_meshes(primary, args.export_deformed, extrude_width_mm=primary.metrics.get("effective_width_mm"))
        print(f"Exported deformed STLs -> {args.export_deformed} ({sum(len(v) for v in exp.values())} files)")

    if args.json:
        def _effective_tpu_summary(metrics: Dict[str, Any]) -> Dict[str, Any]:
            res_mats = metrics.get("resolved_materials", {}) or {}
            res_contacts = metrics.get("resolved_contacts", []) or []
            tpu_mats_out = {
                bname: info
                for bname, info in res_mats.items()
                if "c10" in info
            }
            rigid_tpu_mus = [
                {"label": c.get("label"), "mu": c.get("mu"), "interaction": c.get("interaction")}
                for c in res_contacts
                if (c.get("slave_body") in tpu_mats_out) != (c.get("master_body") in tpu_mats_out)
            ]
            return {"tpu_bodies": tpu_mats_out, "rigid_tpu_contacts": rigid_tpu_mus}

        payload = {
            "source": source_info,
            "solver_stack": "CalculiX ccx 2.23 + Gmsh 4.15.2 (plane-strain C3D8I/C3D8/C3D6, NLGEOM, orthotropic PETG/PLA + plasticity, Neo-Hookean/Ogden TPU, zero-tension frictional S2S contact)",
            "aborted_before_fea": False,
            "dfm_gate": combined_dfm_dict,
            "primary": _compact_metrics(primary.metrics),
            "primary_curves": _curves_for_json(primary.metrics),
            "sweep": [
                {
                    "label": lbl,
                    **({"sweep_role": role} if role is not None else {}),
                    "effective_tpu": _effective_tpu_summary(r.metrics),
                    "metrics": _compact_metrics(r.metrics),
                }
                for lbl, r, role in results
            ],
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Saved JSON summary -> {args.json}")

    return 0 if all(r.converged for _, r, _ in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
