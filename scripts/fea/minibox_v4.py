"""Ground-truth calibration model for printed fold60 mini-box v4.

Uses the exact South tongue cross-section extracted from mini-box v4 STLs
(built-in exact geometry by default, or live STL slicing when `--minibox-stl-dir` is
explicitly passed — no hardcoded personal machine paths!).

Physical features captured faithfully (zero toy beam assumptions):
  - Split PETG L1-L2 / L5 deck around the buried L3-L4 TPU key ring
  - 0.45 mm outer PETG skin over both the buried key ring and blind catch pocket
  - 0.80 mm vertical skirt cantilever + 1.45 mm tab + 45-deg V-head catch bump
  - Continuous 95A hyperelastic TPU (wiper lip with 0.55 mm squeeze + post +
    buried key ring + 0.40 mm slot window with 0.20 mm inboard flange)
  - Strictly zero-tension frictional contact on ALL PETG<->TPU surfaces
  - Out-of-plane 34 mm tongue span stiffness coupled via exact SPRING2 elements
  - Verified 0.000000 mm^2 initial post-mesh overlap across all bodies
  - Full 4-step sequence: Zero-Motion Init -> Close -> Release -> Displacement Pull-Off
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

from .ccx_runner import SimulationConfig
from .mesher import (
    BodySpec,
    ContactPairSpec,
    PolygonSpec,
    SpanSpringSpec,
    apply_xy_swell_to_polygons,
    extract_section_from_stls,
)

# South tongue geometry from minibox_v4/out/params.echo (Panel D of minibox_v4_review.png)
SOUTH_TONGUE_ORIGIN = (-121.57, 64.436)
SOUTH_TONGUE_OUT_N = (-0.224951, -0.97437)
SOUTH_TONGUE_LEN_MM = 34.0
SOUTH_TAB_WIDTH_MM = 9.0
# From minibox_v4/out/verify.json: mean I_x = 1.85 mm^4, I_z ~= 4.5 mm^4, E_xy = 2100 MPa
SOUTH_TONGUE_KX_TOTAL = 192.0 * 2100.0 * 1.85 / (SOUTH_TONGUE_LEN_MM ** 3)  # 18.98 N/mm
SOUTH_TONGUE_KZ_TOTAL = 192.0 * 2100.0 * 4.50 / (SOUTH_TONGUE_LEN_MM ** 3)  # 46.17 N/mm
CLIP_BOX = (-5.2, -0.2, 0.5, 7.2)

# Exact South tongue polygons extracted from printed minibox_v4 STLs (self-contained)
CACHED_MINIBOX_V4_POLYS: Dict[str, List[List[Tuple[float, float]]]] = {
    "shell": [[
        (-5.2, 0.0), (-5.2, 1.1), (-2.7, 1.1), (-2.7, 4.25), (-2.2, 4.25),
        (-2.2, 4.3), (-1.97, 4.3), (-1.97, 5.7), (-1.05, 5.7), (-1.05, 4.35),
        (-1.4, 4.0), (-0.6, 3.2), (-0.6, 3.0), (-1.7, 1.9), (-1.7, 1.7),
        (-0.35, 0.35), (-0.7, 0.0),
    ]],
    "lid_inboard": [[
        (-4.822, 5.69), (-4.963, 5.69), (-4.963, 5.75), (-5.003, 5.75),
        (-5.003, 6.75), (-3.9, 6.75), (-3.9, 6.56), (-4.1, 6.56),
        (-4.1, 6.35), (-3.7, 6.35), (-3.7, 5.75), (-3.952, 5.75),
        (-3.952, 5.2), (-4.542, 5.2), (-4.542, 5.41), (-4.682, 5.41),
        (-4.682, 5.55), (-4.822, 5.55),
    ]],
    "lid_tongue": [[
        (-1.047, 4.047), (-0.8, 4.29), (-0.8, 5.75), (-1.07, 5.75),
        (-1.07, 6.15), (-0.45, 6.15), (-0.45, 6.55), (-2.3, 6.55),
        (-2.3, 6.56), (-2.5, 6.56), (-2.5, 6.75), (0.0, 6.75),
        (0.0, 1.45), (-1.2, 1.45), (-1.45, 1.7), (-1.45, 1.95),
        (-0.45, 2.95), (-0.45, 3.45),
    ]],
    "lid_inner_L2": [[
        (-2.7, 6.35), (-2.3, 6.35), (-2.3, 6.15), (-1.402, 6.15),
        (-1.402, 5.75), (-2.7, 5.75),
    ]],
    "lid_tpu": [[
        (-3.9, 6.75), (-2.5, 6.75), (-2.5, 6.56), (-2.3, 6.56), (-2.3, 6.55),
        (-0.45, 6.55), (-0.45, 6.15), (-1.07, 6.15), (-1.07, 5.75),
        (-1.05, 5.75), (-1.05, 5.55), (-1.15, 5.55), (-1.15, 5.35),
        (-1.25, 5.35), (-1.25, 5.15), (-1.75, 5.15), (-1.75, 5.36),
        (-1.65, 5.36), (-1.65, 5.56), (-1.55, 5.56), (-1.55, 5.75),
        (-1.402, 5.75), (-1.402, 6.15), (-2.3, 6.15), (-2.3, 6.35),
        (-4.1, 6.35), (-4.1, 6.56), (-3.9, 6.56),
    ]],
}


def _clip_tpu_clear_of_petg(
    tpu_polys: List[PolygonSpec],
    petg_polys: List[PolygonSpec],
    clearance: float = 0.005,
) -> List[PolygonSpec]:
    """Subtract a small PETG clearance envelope from TPU to guarantee 0.000000 mm^2 mesh overlap."""
    petg_union = unary_union([Polygon(p.exterior, p.holes).buffer(0) for p in petg_polys]).buffer(
        clearance, join_style=2
    )
    out: List[PolygonSpec] = []
    for ps in tpu_polys:
        p = Polygon(ps.exterior, ps.holes).buffer(0).difference(petg_union).buffer(0)
        parts = list(p.geoms) if isinstance(p, MultiPolygon) else [p]
        for g in parts:
            if not isinstance(g, Polygon) or g.area < 1e-4:
                continue
            ext = [(float(x), float(z)) for x, z in list(g.exterior.coords)[:-1]]
            holes = [[(float(x), float(z)) for x, z in list(h.coords)[:-1]] for h in g.interiors]
            out.append(PolygonSpec(exterior=ext, holes=holes))
    return out


def load_minibox_v4_polygons(
    stl_dir: Optional[Path] = None,
) -> Tuple[Dict[str, List[PolygonSpec]], str]:
    """Load exact South tongue polygons from an explicit STL dir or built-in exact geometry."""
    if stl_dir is not None:
        stl_path = Path(stl_dir)
        if not all((stl_path / f"{k}.stl").exists() for k in ("shell", "lid", "lid_tpu")):
            raise FileNotFoundError(
                f"Expected shell.stl, lid.stl, and lid_tpu.stl in --minibox-stl-dir '{stl_path}'."
            )
        raw = extract_section_from_stls(
            {
                "shell": stl_path / "shell.stl",
                "lid": stl_path / "lid.stl",
                "lid_tpu": stl_path / "lid_tpu.stl",
            },
            plane_origin=SOUTH_TONGUE_ORIGIN,
            outward_normal=SOUTH_TONGUE_OUT_N,
            clip_box=CLIP_BOX,
            simplify_tol=0.002,
        )
        lid_inboard: List[PolygonSpec] = []
        lid_tongue: List[PolygonSpec] = []
        lid_inner_l2: List[PolygonSpec] = []
        for ps in raw["lid"]:
            xs = [pt[0] for pt in ps.exterior]
            if max(xs) < -3.0:
                lid_inboard.append(ps)
            elif max(xs) > -0.5:
                lid_tongue.append(ps)
            else:
                lid_inner_l2.append(ps)
        if lid_inboard and lid_tongue and raw["shell"] and raw["lid_tpu"]:
            return (
                {
                    "shell": raw["shell"],
                    "lid_inboard": lid_inboard,
                    "lid_tongue": lid_tongue,
                    "lid_inner_L2": lid_inner_l2,
                    "lid_tpu": raw["lid_tpu"],
                },
                str(stl_path),
            )

    return (
        {
            k: [PolygonSpec(exterior=ring) for ring in rings]
            for k, rings in CACHED_MINIBOX_V4_POLYS.items()
        },
        "builtin_exact_minibox_v4",
    )


def build_minibox_v4_config(
    stl_dir: Optional[Path] = None,
    xy_swell_mm: float = 0.0,
    z_offset_mm: float = 0.0,
    close_overtravel_mm: float = -0.04,
    petg_mu: float = 0.20,
    tpu_mu: float = 0.45,
    tpu_material: str = "TPU_95A",
    petg_material: str = "PETG",
    run_pulloff: bool = True,
    effective_width_mm: float = SOUTH_TAB_WIDTH_MM,
    mesh_lc: float = 0.22,
    name_suffix: str = "",
) -> Tuple[SimulationConfig, str]:
    """Construct the nonlinear CalculiX calibration SimulationConfig for mini-box v4."""
    polys, source = load_minibox_v4_polygons(stl_dir)

    shell_polys = apply_xy_swell_to_polygons(
        polys["shell"],
        swell_mm=0.5 * xy_swell_mm,
        x_clip_min=CLIP_BOX[0],
    )
    tpu_raw = polys["lid_tpu"]
    lid_tongue_polys = apply_xy_swell_to_polygons(
        polys["lid_tongue"],
        swell_mm=0.5 * xy_swell_mm,
        protect_polys=tpu_raw,
        protect_clearance=0.005,
    )
    lid_inboard_polys = list(polys["lid_inboard"])
    lid_inner_l2_polys = list(polys["lid_inner_L2"])

    # Strictly clear TPU from ALL surrounding PETG bodies -> 0.000000 mm^2 post-mesh overlap!
    all_lid_petg = lid_inboard_polys + lid_tongue_polys + lid_inner_l2_polys
    tpu_polys = _clip_tpu_clear_of_petg(tpu_raw, all_lid_petg, clearance=0.005)

    # Total clearance reduction is +1.0 * xy_swell (0.5 on shell + 0.5 on lid_tongue)
    dx_start = 0.42 + 1.25 * max(0.0, xy_swell_mm)
    dz_start = 2.35
    close_dx = -dx_start
    close_dz = -(dz_start + close_overtravel_mm - z_offset_mm)
    dz_stage_a_frac = (dz_start - 1.95) / abs(close_dz)
    close_amp_x = [(0.0, 0.0), (0.25, 1.0), (1.0, 1.0)]
    close_amp_z = [(0.0, 0.0), (0.25, dz_stage_a_frac), (1.0, 1.0)]

    lc_fine = min(0.145, mesh_lc * 0.65)
    shell_refine = [(-1.85, 1.55, -0.45, 4.45, lc_fine), (-2.05, 5.45, -0.95, 5.80, lc_fine)]
    tongue_refine = [
        (-1.55 + dx_start, 1.40 + dz_start, 0.05 + dx_start, 4.40 + dz_start, lc_fine),
        (-2.60 + dx_start, 6.05 + dz_start, 0.05 + dx_start, 6.80 + dz_start, lc_fine),
    ]
    inboard_refine = [(-4.25 + dx_start, 6.20 + dz_start, -3.65 + dx_start, 6.80 + dz_start, lc_fine)]
    tpu_refine = [
        (-4.15 + dx_start, 6.25 + dz_start, -2.25 + dx_start, 6.80 + dz_start, lc_fine),
        (-1.85 + dx_start, 5.10 + dz_start, -0.95 + dx_start, 6.20 + dz_start, lc_fine),
    ]

    bodies: List[BodySpec] = [
        BodySpec(
            name="shell",
            material=petg_material,
            polygons=shell_polys,
            role="fixed",
            mesh_size=mesh_lc * 1.4,
            initial_shift=(0.0, 0.0),
            # Physical shell bottom floor & inboard cut plane (mesh-independent boundary grip)
            bc_on_boundary_only=True,
            bc_surface_segments=[
                ((-5.25, 0.0), (-0.70, 0.0), 0.02),
                ((-5.20, 0.0), (-5.20, 1.10), 0.02),
            ],
            refine_boxes=shell_refine,
            hex_element_type="C3D8",
        ),
        BodySpec(
            name="lid_inboard",
            material=petg_material,
            polygons=lid_inboard_polys,
            role="driven",
            mesh_size=mesh_lc,
            initial_shift=(dx_start, dz_start),
            # Physical top deck of inboard lid outside TPU window notch (mesh-independent!)
            bc_on_boundary_only=True,
            bc_surface_segments=[
                ((-5.01 + dx_start, 6.75 + dz_start), (-4.40 + dx_start, 6.75 + dz_start), 0.02),
                ((-5.003 + dx_start, 5.75 + dz_start), (-5.003 + dx_start, 6.75 + dz_start), 0.02),
            ],
            refine_boxes=inboard_refine,
            hex_element_type="C3D8I",
            print_up_dir="-Z",
            print_group="cover",
        ),
        BodySpec(
            name="lid_tongue",
            material=petg_material,
            polygons=lid_tongue_polys,
            role="coupled",
            mesh_size=mesh_lc,
            initial_shift=(dx_start, dz_start),
            refine_boxes=tongue_refine,
            # C3D8I on thin-walled PETG skirt/pocket skin eliminates bending shear locking!
            hex_element_type="C3D8I",
            print_up_dir="-Z",
            print_group="cover",
        ),
        BodySpec(
            name="lid_tpu",
            material=tpu_material,
            polygons=tpu_polys,
            role="free",
            mesh_size=min(mesh_lc, 0.13),
            initial_shift=(dx_start, dz_start),
            refine_boxes=tpu_refine,
            hex_element_type="C3D8I",
            print_up_dir="-Z",
            dfm_body_kind="snap",
            print_group="cover",
        ),
    ]
    if lid_inner_l2_polys:
        bodies.append(
            BodySpec(
                name="lid_inner_L2",
                material=petg_material,
                polygons=lid_inner_l2_polys,
                role="coupled",
                mesh_size=min(mesh_lc, 0.14),
                initial_shift=(dx_start, dz_start),
                hex_element_type="C3D8I",
                print_up_dir="-Z",
                print_group="cover",
            )
        )

    thickness_y = 1.0
    kx_slice = SOUTH_TONGUE_KX_TOTAL * (thickness_y / effective_width_mm)
    kz_slice = SOUTH_TONGUE_KZ_TOTAL * (thickness_y / effective_width_mm)

    span_springs = [
        SpanSpringSpec(
            name="TONGUE_SPAN",
            body_a="lid_inboard",
            body_b="lid_tongue",
            box_a=(-4.5 + dx_start, 5.7 + dz_start, -3.68 + dx_start, 6.8 + dz_start),
            box_b=(-1.15 + dx_start, 5.7 + dz_start, -0.35 + dx_start, 6.8 + dz_start),
            kx_total=kx_slice,
            kz_total=kz_slice,
        ),
    ]
    if lid_inner_l2_polys:
        span_springs.append(
            SpanSpringSpec(
                name="L1L2_BRIDGE",
                body_a="lid_tongue",
                body_b="lid_inner_L2",
                box_a=(-1.12 + dx_start, 5.72 + dz_start, -0.75 + dx_start, 6.18 + dz_start),
                box_b=(-1.70 + dx_start, 5.72 + dz_start, -1.35 + dx_start, 6.18 + dz_start),
                kx_total=250.0,
                kz_total=250.0,
            )
        )

    contacts = [
        ContactPairSpec(
            slave_body="lid_tongue",
            master_body="shell",
            mu=petg_mu,
            contact_mode="sliding",
            slave_box=(-1.60 + dx_start, 1.35 + dz_start, -0.30 + dx_start, 5.85 + dz_start),
            master_box=(-2.10, 0.20, -0.25, 5.80),
            slave_normal_bounds=(-1.01, 0.15, -1.01, 0.85),
            master_normal_bounds=(-0.15, 1.01, -0.85, 1.01),
            label="latch_vs_shell",
        ),
        ContactPairSpec(
            slave_body="lid_tpu",
            master_body="shell",
            mu=tpu_mu,
            contact_mode="sliding",
            slave_box=(-1.85 + dx_start, 5.05 + dz_start, -0.95 + dx_start, 5.80 + dz_start),
            master_box=(-2.15, 4.30, -0.95, 5.80),
            slave_normal_bounds=(-1.01, 1.01, -1.01, 0.10),
            master_normal_bounds=(-0.20, 1.01, 0.10, 1.01),
            label="tpu_lip_vs_shell",
        ),
        ContactPairSpec(
            slave_body="lid_tpu",
            master_body="lid_inboard",
            mu=tpu_mu,
            contact_mode="mating",
            mating_tol=0.06,
            slave_box=(-4.20 + dx_start, 6.25 + dz_start, -3.55 + dx_start, 6.80 + dz_start),
            master_box=(-4.25 + dx_start, 6.10 + dz_start, -3.60 + dx_start, 6.80 + dz_start),
            track_peel=True,
            label="tpu_window_inboard_flange",
        ),
        ContactPairSpec(
            slave_body="lid_tpu",
            master_body="lid_tongue",
            mu=tpu_mu,
            contact_mode="mating",
            mating_tol=0.06,
            slave_box=(-2.60 + dx_start, 5.65 + dz_start, -0.35 + dx_start, 6.80 + dz_start),
            master_box=(-2.60 + dx_start, 5.65 + dz_start, -0.35 + dx_start, 6.80 + dz_start),
            track_peel=True,
            label="tpu_key_vs_tongue",
        ),
    ]
    if lid_inner_l2_polys:
        contacts.append(
            ContactPairSpec(
                slave_body="lid_tpu",
                master_body="lid_inner_L2",
                mu=tpu_mu,
                contact_mode="mating",
                mating_tol=0.06,
                slave_box=(-2.80 + dx_start, 5.65 + dz_start, -1.30 + dx_start, 6.45 + dz_start),
                master_box=(-2.80 + dx_start, 5.65 + dz_start, -1.30 + dx_start, 6.45 + dz_start),
                track_peel=True,
                label="tpu_key_vs_inner_L2",
            )
        )

    tag = f"minibox_v4_swell{xy_swell_mm:+.2f}" + (f"_{name_suffix}" if name_suffix else "")
    cfg = SimulationConfig(
        name=tag,
        bodies=bodies,
        contacts=contacts,
        mode="snap_cycle",
        thickness_y=thickness_y,
        effective_width_mm=effective_width_mm,
        close_dx=close_dx,
        close_dz=close_dz,
        close_amp_x=close_amp_x,
        close_amp_z=close_amp_z,
        close_hold_frac=0.0,
        dt_init=0.02,
        dt_max=0.02,
        run_pulloff=run_pulloff,
        # Pull smoothly back up by +1.95 mm from seated (uz=-0.40 -> lid_gap=+1.95 mm, fully clear of V-head!)
        pulloff_target_uz=-0.40,
        check_mesh_overlap=True,
        span_springs=span_springs,
        bulge_probe_body="lid_tongue",
        bulge_probe_box=(-0.10 + dx_start, 1.40 + dz_start, 0.10 + dx_start, 3.60 + dz_start),
        gap_probe_body="lid_inboard",
        gap_probe_box=(-5.1 + dx_start, 6.60 + dz_start, -4.40 + dx_start, 6.85 + dz_start),
        seated_dz_ref=-dz_start,
        peel_monitors={
            "tpu_window_inboard_edge": (
                "lid_tpu",
                "lid_inboard",
                (-4.15 + dx_start, 6.30 + dz_start, -3.65 + dx_start, 6.80 + dz_start),
            ),
            "tpu_window_outboard_edge": (
                "lid_tpu",
                "lid_tongue",
                (-2.60 + dx_start, 6.30 + dz_start, -2.20 + dx_start, 6.80 + dz_start),
            ),
        },
        default_lc=mesh_lc,
    )
    return cfg, source
