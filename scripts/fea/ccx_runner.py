"""CalculiX (ccx) input deck generator, runner, and ASCII .frd/.sta post-processor.

Supports:
  - Orthotropic FDM polymers (*ELASTIC, TYPE=ENGINEERING CONSTANTS + *ORIENTATION + *PLASTIC)
  - Hyperelastic 95A/90A/85A TPU (*HYPERELASTIC, NEO HOOKE / OGDEN)
  - Zero-tension frictional surface-to-surface contact (*CONTACT PAIR, TYPE=SURFACE TO SURFACE)
  - Zero-motion Step 1 contact initialization (eliminates ccx Step-1 overclosure bias)
  - Fail-closed solver status checking (ccx exit code + .sta per-step completion)
  - Displacement-controlled pull-off retention step (measures true peak RF_z & disengagement)
  - Finite-rotation deformation-gradient (F) mapping of FDM build layer normal into
    rotated Cauchy interlayer normal/shear stress + 3D von Mises failure criterion
  - Signed normal opening gap onto deformed master segments for PETG<->TPU peel tracking
  - Three loading modes:
      * "snap_cycle": Init -> Close -> Release equilibrium -> optional Displacement Pull-Off
      * "peel":       Init -> Pull TPU/interlock normal to layers (Z) under zero adhesion
      * "shear":      Init -> Pull TPU/interlock parallel to layers (X) under zero adhesion
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import math
import os
import re
import subprocess
import tempfile
import time
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .dfm_gate import evaluate_config_dfm_gate
from .materials import (
    ContactLaw,
    HyperelasticMaterial,
    MaterialSpec,
    OrthotropicPlasticMaterial,
    default_contact_law,
    get_material,
)
from .mesher import (
    AssemblyMesh,
    BodyMesh,
    BodySpec,
    BoundaryFace,
    ContactPairSpec,
    SpanSpringSpec,
    mesh_assembly,
    verify_zero_mesh_overlap,
)


@dataclass
class SimulationConfig:
    name: str
    bodies: List[BodySpec]
    contacts: List[ContactPairSpec]
    mode: str = "snap_cycle"  # "snap_cycle", "peel", "shear"
    thickness_y: float = 1.0  # mm extruded slice width (plane strain)
    effective_width_mm: float = 1.0  # force multiplier (e.g. latch width / thickness_y)
    # Snap-cycle displacements (mm) applied to bodies with role == "driven"
    close_dx: float = 0.0  # optional lateral approach (e.g. hinge-arc swing-in)
    close_dz: float = -2.5  # negative = downward closing stroke
    close_hold_frac: float = 0.0  # hold at bottom of stroke before release
    # Optional custom piecewise amplitude tables [(t, frac), ...] for X and Z closing paths
    close_amp_x: Optional[List[Tuple[float, float]]] = None
    close_amp_z: Optional[List[Tuple[float, float]]] = None
    run_pulloff: bool = True
    # Displacement-controlled Step 3 pull-off target uz (mm relative to t=0).
    # None -> pull smoothly back to initial open start height (uz = 0.0 mm).
    pulloff_target_uz: Optional[float] = None
    # Peel / shear loading (for interlock tests)
    test_disp_mm: float = 1.0
    # Numerical controls
    solver_type: str = "static"  # "static" (default, fast & smooth) or "dynamic"
    # Default C3D8I on flexing bodies (avoids thin-beam & near-incompressible TPU locking!)
    use_c3d8i: bool = True
    tpu_use_c3d8i: bool = True
    quasi_static_mass_scale: float = 1.0e4  # only used when solver_type == "dynamic"
    rayleigh_alpha: float = 18.0  # only used when solver_type == "dynamic"
    hht_alpha: float = -0.30
    step_time: float = 1.0
    dt_init: float = 0.04
    dt_min: float = 1e-5
    dt_max: float = 0.05
    max_inc: int = 500
    # Total stabilization stiffness across effective_width_mm (scaled down to thickness_y)
    soft_stabilize_k: float = 1.0e-3  # N/mm total across effective_width_mm
    # Prepend a zero-motion static contact initialization step (eliminates ccx Step-1 bias)
    include_init_step: bool = True
    # Verify zero initial post-mesh overlap between bodies
    check_mesh_overlap: bool = False
    # Fail-closed guard: require non-empty contacts in snap_cycle/peel/shear unless explicitly opted out
    allow_no_contacts: bool = False
    # Fail-closed pre-FEA actual-bed-orientation overhang & TPU substance DFM gate
    enforce_dfm_gate: bool = False
    # Optional out-of-plane span springs (for slotted tongues)
    span_springs: List[SpanSpringSpec] = field(default_factory=list)
    # Optional material overrides: body_name -> dict of field overrides
    material_overrides: Dict[str, Dict[str, float]] = field(default_factory=dict)
    # Reference FDM build layer normal in undeformed coordinates (default +Z)
    build_layer_normal: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    # Monitoring boxes for bulge / lid-gap reporting
    bulge_probe_body: Optional[str] = None
    bulge_probe_box: Optional[Tuple[float, float, float, float]] = None
    gap_probe_body: Optional[str] = None
    gap_probe_box: Optional[Tuple[float, float, float, float]] = None
    # Reference Z-shift that corresponds to nominal seated (dz_seated_ref = -initial_shift_z)
    seated_dz_ref: Optional[float] = None
    # Optional extra peel monitor regions: label -> (slave_body, master_body, box)
    peel_monitors: Dict[str, Tuple[str, str, Tuple[float, float, float, float]]] = field(
        default_factory=dict
    )
    default_lc: Optional[float] = None


@dataclass
class FrameData:
    step: int
    time: float
    disp: Dict[int, Tuple[float, float, float]]  # nid -> (ux, uy, uz)
    stress: Dict[int, Tuple[float, float, float, float, float, float]]  # sxx,syy,szz,sxy,syz,szx
    rf: Dict[int, Tuple[float, float, float]]  # nid -> (fx, fy, fz)
    peeq: Dict[int, float]  # nid -> equivalent plastic strain
    inc: Optional[int] = None  # CalculiX increment index within step from 1PSTEP


@dataclass
class PeelMonitorData:
    """Initial geometry for computing signed normal opening gap onto deformed master segments."""

    label: str
    # List of (slave_nid_front, initial_signed_gap_mm)
    slave_nodes: List[Tuple[int, float]]
    # Oriented front-face (y=0) master boundary edges: (n0, n1, outward_sign)
    # where outward_normal_xz = outward_sign * normalized((dz, -dx))
    master_edges: List[Tuple[int, int, float]]


@dataclass
class SimulationResult:
    name: str
    converged: bool
    runtime_s: float
    mesh: AssemblyMesh
    frames: List[FrameData]
    metrics: Dict[str, object]
    ccx_stdout_tail: str = ""
    work_dir: Optional[str] = None


def _in_box(pt: Tuple[float, float], box: Optional[Tuple[float, float, float, float]], pad: float = 1e-4) -> bool:
    if box is None:
        return True
    x, z = pt
    return (box[0] - pad) <= x <= (box[2] + pad) and (box[1] - pad) <= z <= (box[3] + pad)


def _point_to_segment_dist(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> Tuple[float, float, float]:
    """Return (dist, closest_x, closest_z) from point (px, pz) to segment [(ax, az), (bx, bz)]."""
    dx = bx - ax
    dz = bz - az
    l2 = dx * dx + dz * dz
    if l2 < 1e-16:
        return math.hypot(px - ax, pz - az), ax, az
    t = max(0.0, min(1.0, ((px - ax) * dx + (pz - az) * dz) / l2))
    qx = ax + t * dx
    qz = az + t * dz
    return math.hypot(px - qx, pz - qz), qx, qz


def _select_body_nodes(
    mesh: AssemblyMesh,
    body_name: str,
    box: Optional[Tuple[float, float, float, float]],
    on_boundary_only: bool = False,
    surface_segments: Optional[Sequence[Tuple[Tuple[float, float], Tuple[float, float], float]]] = None,
) -> List[int]:
    bm = mesh.bodies[body_name]
    if on_boundary_only or surface_segments:
        candidate_nids = sorted({n for bf in bm.boundary_faces for n in bf.nodes})
    else:
        candidate_nids = [int(n) for n in bm.node_ids]

    if surface_segments:
        out: List[int] = []
        for nid in candidate_nids:
            x, _y, z = mesh.nodes[nid]
            for (x0, z0), (x1, z1), tol in surface_segments:
                d, _, _ = _point_to_segment_dist(x, z, x0, z0, x1, z1)
                if d <= tol:
                    out.append(nid)
                    break
        return out

    out = []
    for nid in candidate_nids:
        x, _y, z = mesh.nodes[nid]
        if _in_box((x, z), box):
            out.append(nid)
    return out


def _select_contact_faces(
    bm: BodyMesh,
    box: Optional[Tuple[float, float, float, float]],
    normal_bounds: Optional[Tuple[float, float, float, float]] = None,
) -> List[BoundaryFace]:
    out: List[BoundaryFace] = []
    for f in bm.boundary_faces:
        if box is not None and not _in_box(f.midpoint, box):
            continue
        if normal_bounds is not None:
            nx, nz = f.normal
            if not (normal_bounds[0] <= nx <= normal_bounds[1] and normal_bounds[2] <= nz <= normal_bounds[3]):
                continue
        out.append(f)
    return out


def _direction_bucket(normal: Tuple[float, float]) -> int:
    """Quantize a 2D unit normal into 8 directional octants (45-deg sectors)."""
    ang = math.atan2(normal[1], normal[0])
    return int(round(ang / (math.pi / 4.0))) % 8


def _normalize_layer_normal(normal: Sequence[float]) -> Tuple[float, float, float]:
    """Validate and normalize build_layer_normal into a finite unit 3-vector."""
    if len(normal) != 3:
        raise ValueError(f"build_layer_normal must be a 3-vector, got length {len(normal)}: {normal}")
    nx, ny, nz = (float(normal[0]), float(normal[1]), float(normal[2]))
    if not (math.isfinite(nx) and math.isfinite(ny) and math.isfinite(nz)):
        raise ValueError(f"build_layer_normal contains non-finite values: {normal}")
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag < 1e-9:
        raise ValueError(f"build_layer_normal must be nonzero, got {normal}")
    return (nx / mag, ny / mag, nz / mag)


def _orientation_axes_from_normal(
    e3: Tuple[float, float, float],
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    """Build right-handed unit axes (e1, e2) whose local 3-axis (e1 x e2) equals e3.

    In CalculiX *ORIENTATION, points a = e1 and b = e2 define local axis 1 = e1,
    local axis 3 = e1 x e2 = e3 (material build-layer normal), and local axis 2 = e3 x e1 = e2.
    """
    n3 = np.array(e3, dtype=float)
    if abs(n3[2]) > 0.999999:
        e1 = (1.0, 0.0, 0.0)
        e2 = (0.0, 1.0, 0.0) if n3[2] >= 0.0 else (0.0, -1.0, 0.0)
        return e1, e2
    # Keep e2 aligned with out-of-plane +Y whenever e3 is not nearly parallel to Y
    ref = np.array([0.0, 1.0, 0.0], dtype=float) if abs(n3[1]) < 0.9 else np.array([1.0, 0.0, 0.0], dtype=float)
    a = np.cross(ref, n3)
    a /= float(np.linalg.norm(a))
    b = np.cross(n3, a)
    b /= float(np.linalg.norm(b))
    return (float(a[0]), float(a[1]), float(a[2])), (float(b[0]), float(b[1]), float(b[2]))


def validate_experiment_config(cfg: SimulationConfig) -> Tuple[float, float, float]:
    """Fail-closed validation of experiment roles, contacts, and build_layer_normal."""
    layer_normal = _normalize_layer_normal(cfg.build_layer_normal)
    if not cfg.bodies:
        raise ValueError("SimulationConfig requires at least one body.")

    # Guard: CalculiX ccx 2.23 ignores rotated orthotropic *ORIENTATION stiffness when
    # *ELASTIC, TYPE=ENGINEERING CONSTANTS is combined with *PLASTIC. Fail closed unless
    # build_layer_normal is aligned with +/-(0, 0, 1) or the material is elastic-only.
    is_z_aligned = (
        abs(layer_normal[0]) <= 1e-6
        and abs(layer_normal[1]) <= 1e-6
        and abs(abs(layer_normal[2]) - 1.0) <= 1e-6
    )
    # Validate all body materials and material_overrides up front (catches bad presets or
    # invalid hyperelastic d1 <= 0 / c10 <= 0 BEFORE Gmsh meshing or ccx deck emission).
    for b in cfg.bodies:
        mat = get_material(b.material, cfg.material_overrides.get(b.name))
        if (not is_z_aligned) and isinstance(mat, OrthotropicPlasticMaterial) and mat.has_plastic:
            raise ValueError(
                f"Body '{b.name}' uses orthotropic *PLASTIC material '{mat.name}' with non-Z "
                f"build_layer_normal={cfg.build_layer_normal}. CalculiX ccx 2.23 ignores rotated "
                "orthotropic stiffness when *PLASTIC is active; use an elastic-only material "
                "(e.g. 'PETG_ELASTIC' or enable_plasticity=False) or rotate the geometry so "
                "build_layer_normal is aligned with +/-(0, 0, 1)."
            )

    if cfg.mode in ("snap_cycle", "peel", "shear"):
        has_fixed = any(b.role == "fixed" for b in cfg.bodies)
        has_driven = any(b.role == "driven" for b in cfg.bodies)
        if not has_fixed:
            raise ValueError(
                f"Mode '{cfg.mode}' requires at least one body with role='fixed'. Failing closed."
            )
        if not has_driven:
            raise ValueError(
                f"Mode '{cfg.mode}' requires at least one body with role='driven'. Failing closed."
            )
        if not cfg.contacts and not cfg.allow_no_contacts:
            raise ValueError(
                f"Mode '{cfg.mode}' requires non-empty contacts (define ContactPairSpec entries, "
                "or pass allow_no_contacts=True / --allow-no-contacts for contact-free unit benchmarks). Failing closed."
            )
    return layer_normal


def _face_front_segment_xz(
    mesh: AssemblyMesh,
    face: BoundaryFace,
) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Extract the 2D (x, z) front-face (y ~= 0) boundary segment of a lateral BoundaryFace."""
    front = [n for n in face.nodes if abs(mesh.nodes[n][1]) < 1e-4]
    if len(front) == 2:
        p0 = mesh.nodes[front[0]]
        p1 = mesh.nodes[front[1]]
        return (p0[0], p0[2]), (p1[0], p1[2])
    # Fallback: construct segment from midpoint, normal, and edge length
    mx, mz = face.midpoint
    nx, nz = face.normal
    tx, tz = -nz, nx
    half = 0.5 * face.length
    if half < 1e-9:
        return None
    return (mx - half * tx, mz - half * tz), (mx + half * tx, mz + half * tz)


def _segments_mating_match(
    s_seg: Tuple[Tuple[float, float], Tuple[float, float]],
    s_norm: Tuple[float, float],
    m_seg: Tuple[Tuple[float, float], Tuple[float, float]],
    m_norm: Tuple[float, float],
    mating_tol: float,
) -> Tuple[bool, float, float]:
    """Check if opposing 2D face segments overlap tangentially within normal distance `mating_tol`.

    Returns (matched, overlap_len, abs_normal_gap). Eliminates midpoint-registry drops when
    mating faces are shifted tangentially (e.g. half-element offset at 0.005 mm gap).
    """
    snx, snz = s_norm
    mnx, mnz = m_norm
    if snx * mnx + snz * mnz >= -0.5:
        return False, 0.0, 1e9

    tx, tz = -snz, snx  # unit tangent along slave face

    def _proj(pt: Tuple[float, float]) -> Tuple[float, float]:
        return pt[0] * tx + pt[1] * tz, pt[0] * snx + pt[1] * snz

    st0, sn0 = _proj(s_seg[0])
    st1, sn1 = _proj(s_seg[1])
    if st0 > st1:
        st0, sn0, st1, sn1 = st1, sn1, st0, sn0
    mt0, mn0 = _proj(m_seg[0])
    mt1, mn1 = _proj(m_seg[1])
    if mt0 > mt1:
        mt0, mn0, mt1, mn1 = mt1, mn1, mt0, mn0

    s_span = st1 - st0
    m_span = mt1 - mt0
    if s_span < 1e-9 or m_span < 1e-9:
        return False, 0.0, 1e9

    t_lo = max(st0, mt0)
    t_hi = min(st1, mt1)
    overlap = t_hi - t_lo
    if overlap <= max(1e-5, 1e-3 * min(s_span, m_span)):
        return False, 0.0, 1e9

    def _interp(t_val: float, a_t: float, a_n: float, b_t: float, b_n: float) -> float:
        frac = (t_val - a_t) / max(b_t - a_t, 1e-12)
        return a_n + frac * (b_n - a_n)

    g_lo = _interp(t_lo, mt0, mn0, mt1, mn1) - _interp(t_lo, st0, sn0, st1, sn1)
    g_hi = _interp(t_hi, mt0, mn0, mt1, mn1) - _interp(t_hi, st0, sn0, st1, sn1)
    g_mid = 0.5 * (g_lo + g_hi)
    g_min_abs = min(abs(g_lo), abs(g_hi))
    # Require master face to be in front of slave face (or within small tolerance) and within mating_tol
    back_tol = min(0.02, 0.5 * mating_tol)
    matched = (-back_tol <= g_mid <= mating_tol) and (g_min_abs <= mating_tol)
    return matched, overlap, abs(g_mid)


def _segment_to_segment_dist(
    a0: Tuple[float, float],
    a1: Tuple[float, float],
    b0: Tuple[float, float],
    b1: Tuple[float, float],
) -> float:
    d0, _, _ = _point_to_segment_dist(a0[0], a0[1], b0[0], b0[1], b1[0], b1[1])
    d1, _, _ = _point_to_segment_dist(a1[0], a1[1], b0[0], b0[1], b1[0], b1[1])
    d2, _, _ = _point_to_segment_dist(b0[0], b0[1], a0[0], a0[1], a1[0], a1[1])
    d3, _, _ = _point_to_segment_dist(b1[0], b1[1], a0[0], a0[1], a1[0], a1[1])
    return min(d0, d1, d2, d3)


def _split_mating_contact_buckets(
    mesh: AssemblyMesh,
    s_faces: Sequence[BoundaryFace],
    m_faces: Sequence[BoundaryFace],
    mating_tol: float,
) -> Tuple[List[Tuple[int, List[BoundaryFace], List[BoundaryFace]]], Dict[str, object]]:
    """Match initially-opposing faces by projected segment overlap + normal distance.

    Returns (directional_buckets, diagnostics) where diagnostics reports matched and
    unmatched slave interface areas.
    """
    diag: Dict[str, object] = {
        "total_slave_faces": len(s_faces),
        "matched_slave_faces": 0,
        "matched_master_faces": 0,
        "matched_slave_area_mm2": 0.0,
        "unmatched_slave_area_mm2": round(sum(f.length for f in s_faces) * mesh.thickness_y, 5),
        "unmatched_opposing_area_mm2": 0.0,
        "buckets": 0,
    }
    if not s_faces or not m_faces:
        return [], diag

    s_segs = [_face_front_segment_xz(mesh, f) for f in s_faces]
    m_segs = [_face_front_segment_xz(mesh, f) for f in m_faces]

    bucket_s: Dict[int, List[Tuple[int, BoundaryFace]]] = {}
    bucket_m_idx: Dict[int, set[int]] = {}
    matched_s_indices: set[int] = set()
    unmatched_opposing_len = 0.0

    for si, sf in enumerate(s_faces):
        s_seg = s_segs[si]
        if s_seg is None:
            continue
        ok_m: List[int] = []
        had_nearby_opposing = False
        for mi, mf in enumerate(m_faces):
            m_seg = m_segs[mi]
            if m_seg is None:
                continue
            matched, ov, g_abs = _segments_mating_match(s_seg, sf.normal, m_seg, mf.normal, mating_tol)
            if matched:
                ok_m.append(mi)
            elif ov > 1e-5 and g_abs <= max(0.25, 5.0 * mating_tol):
                had_nearby_opposing = True
        if not ok_m:
            if had_nearby_opposing:
                unmatched_opposing_len += sf.length
            continue
        matched_s_indices.add(si)
        b = _direction_bucket(sf.normal)
        bucket_s.setdefault(b, []).append((si, sf))
        bucket_m_idx.setdefault(b, set()).update(ok_m)

    result: List[Tuple[int, List[BoundaryFace], List[BoundaryFace]]] = []
    all_matched_m: set[int] = set()
    expand_tol = max(0.35, 4.0 * mating_tol)
    for b, si_sf_list in sorted(bucket_s.items()):
        opp_b = (b + 4) % 8
        sf_list = [sf for _, sf in si_sf_list]
        b_s_segs = [s_segs[si] for si, _ in si_sf_list if s_segs[si] is not None]
        m_sel: List[BoundaryFace] = []
        for mi, mf in enumerate(m_faces):
            if mi in bucket_m_idx[b]:
                m_sel.append(mf)
                all_matched_m.add(mi)
                continue
            mb = _direction_bucket(mf.normal)
            m_seg = m_segs[mi]
            if m_seg is not None and (mb == opp_b or (mb - opp_b) % 8 in (1, 7)):
                dmin = min(_segment_to_segment_dist(ss[0], ss[1], m_seg[0], m_seg[1]) for ss in b_s_segs)
                if dmin <= expand_tol:
                    m_sel.append(mf)
                    all_matched_m.add(mi)
        if sf_list and m_sel:
            result.append((b, sf_list, m_sel))

    total_len = sum(f.length for f in s_faces)
    matched_len = sum(s_faces[i].length for i in matched_s_indices)
    diag = {
        "total_slave_faces": len(s_faces),
        "matched_slave_faces": len(matched_s_indices),
        "matched_master_faces": len(all_matched_m),
        "matched_slave_area_mm2": round(matched_len * mesh.thickness_y, 5),
        "unmatched_slave_area_mm2": round(max(0.0, total_len - matched_len) * mesh.thickness_y, 5),
        "unmatched_opposing_area_mm2": round(unmatched_opposing_len * mesh.thickness_y, 5),
        "buckets": len(result),
    }
    return result, diag


def _write_id_list(lines: List[str], ids: Sequence[int], per_line: int = 12) -> None:
    for i in range(0, len(ids), per_line):
        lines.append(", ".join(str(int(k)) for k in ids[i : i + per_line]))


def _match_spring_node_pairs(
    mesh: AssemblyMesh,
    sp: SpanSpringSpec,
) -> List[Tuple[int, int]]:
    """Pair front/back nodes in body_a box_a with nearest nodes in body_b box_b."""
    na = _select_body_nodes(mesh, sp.body_a, sp.box_a)
    nb = _select_body_nodes(mesh, sp.body_b, sp.box_b)
    if not na or not nb:
        raise ValueError(f"SpanSpring '{sp.name}' matched empty node set: |A|={len(na)}, |B|={len(nb)}")
    pairs: List[Tuple[int, int]] = []
    for y_target in (0.0, mesh.thickness_y):
        fa = [n for n in na if abs(mesh.nodes[n][1] - y_target) < 1e-4]
        fb = [n for n in nb if abs(mesh.nodes[n][1] - y_target) < 1e-4]
        if not fa or not fb:
            continue
        fa.sort(key=lambda n: (mesh.nodes[n][2], -mesh.nodes[n][0]))
        fb.sort(key=lambda n: (mesh.nodes[n][2], mesh.nodes[n][0]))
        count = min(len(fa), len(fb), 8)
        idx_a = np.linspace(0, len(fa) - 1, count).round().astype(int)
        idx_b = np.linspace(0, len(fb) - 1, count).round().astype(int)
        for ia, ib in zip(idx_a, idx_b):
            pairs.append((fa[ia], fb[ib]))
    return pairs


def _build_peel_monitor(
    mesh: AssemblyMesh,
    s_faces: Sequence[BoundaryFace],
    m_faces: Sequence[BoundaryFace],
    label: str,
    max_init_dist: float = 0.06,
) -> Optional[PeelMonitorData]:
    """Build signed-normal peel monitor from initially touching front-face slave nodes & master edges."""
    if not s_faces or not m_faces:
        return None
    # Extract oriented front-face (y~=0) master edges (n0, n1, outward_sign)
    master_edges: List[Tuple[int, int, float]] = []
    for mf in m_faces:
        f_front = [n for n in mf.nodes if abs(mesh.nodes[n][1]) < 1e-4]
        if len(f_front) != 2:
            continue
        n0, n1 = f_front[0], f_front[1]
        x0, _, z0 = mesh.nodes[n0]
        x1, _, z1 = mesh.nodes[n1]
        dx, dz = x1 - x0, z1 - z0
        elen = math.hypot(dx, dz)
        if elen < 1e-12:
            continue
        # Candidate normal (dz, -dx) / elen; choose sign matching verified outward mf.normal
        cand = (dz / elen, -dx / elen)
        dot = cand[0] * mf.normal[0] + cand[1] * mf.normal[1]
        sign = 1.0 if dot >= 0.0 else -1.0
        master_edges.append((n0, n1, sign))

    if not master_edges:
        return None

    # Find slave front nodes initially adjacent to a master edge with opposing face normal
    slave_nodes_init: List[Tuple[int, float]] = []
    seen_s: set[int] = set()
    for sf in s_faces:
        for na in sf.nodes:
            if na in seen_s or abs(mesh.nodes[na][1]) >= 1e-4:
                continue
            xa, _, za = mesh.nodes[na]
            best_d = 1e9
            best_gn = 0.0
            for n0, n1, sign in master_edges:
                x0, _, z0 = mesh.nodes[n0]
                x1, _, z1 = mesh.nodes[n1]
                d, qx, qz = _point_to_segment_dist(xa, za, x0, z0, x1, z1)
                if d < best_d:
                    dx, dz = x1 - x0, z1 - z0
                    elen = math.hypot(dx, dz)
                    nx = sign * dz / elen
                    nz = sign * (-dx) / elen
                    # Only match faces with opposing normal (slave faces master)
                    if nx * sf.normal[0] + nz * sf.normal[1] < -0.3:
                        best_d = d
                        best_gn = (xa - qx) * nx + (za - qz) * nz
            if best_d <= max_init_dist:
                seen_s.add(na)
                slave_nodes_init.append((na, best_gn))

    if not slave_nodes_init:
        return None
    return PeelMonitorData(label=label, slave_nodes=slave_nodes_init, master_edges=master_edges)


def build_ccx_deck(
    cfg: SimulationConfig,
    mesh: AssemblyMesh,
) -> Tuple[str, Dict[str, List[int]], Dict[str, MaterialSpec], List[PeelMonitorData], Dict[str, int], List[Dict[str, object]]]:
    """Generate a complete CalculiX .inp deck and return metadata for post-processing.

    Fails closed (raises ValueError) on invalid build_layer_normal, missing fixed/driven
    roles, missing contacts (unless allow_no_contacts=True), empty BC node sets, or any
    ContactPairSpec producing 0 matched contact surfaces/buckets.
    """
    layer_normal = validate_experiment_config(cfg)
    lines: List[str] = [
        "*HEADING",
        f"fold60 nonlinear FDM FEA: {cfg.name}",
    ]

    # 1. Nodes
    lines.append("*NODE, NSET=NALL")
    for nid in sorted(mesh.nodes):
        x, y, z = mesh.nodes[nid]
        lines.append(f"{nid}, {x:.6f}, {y:.6f}, {z:.6f}")

    # 2. Elements per body (default C3D8I on flexing bodies to prevent locking!)
    max_eid = 0
    for bname, bm in mesh.bodies.items():
        is_hyper = "TPU" in bm.material.upper()
        if bm.hex_element_type is not None:
            hex_type = bm.hex_element_type
        elif bm.role == "fixed":
            hex_type = "C3D8"
        elif is_hyper:
            hex_type = "C3D8I" if cfg.tpu_use_c3d8i else "C3D8"
        else:
            hex_type = "C3D8I" if cfg.use_c3d8i else "C3D8"

        if bm.hex_elems:
            lines.append(f"*ELEMENT, TYPE={hex_type}, ELSET=E_{bname}_HEX")
            for eid, n in bm.hex_elems:
                max_eid = max(max_eid, eid)
                lines.append(f"{eid}, " + ", ".join(str(k) for k in n))
        if bm.wedge_elems:
            lines.append(f"*ELEMENT, TYPE=C3D6, ELSET=E_{bname}_WEDGE")
            for eid, n in bm.wedge_elems:
                max_eid = max(max_eid, eid)
                lines.append(f"{eid}, " + ", ".join(str(k) for k in n))
        elsets = []
        if bm.hex_elems:
            elsets.append(f"E_{bname}_HEX")
        if bm.wedge_elems:
            elsets.append(f"E_{bname}_WEDGE")
        lines.append(f"*ELSET, ELSET=E_{bname}")
        lines.append(", ".join(elsets))

    # 3. Optional out-of-plane span coupling springs (SPRING2)
    spring_eid = max_eid + 1
    for idx, sp in enumerate(cfg.span_springs):
        pairs = _match_spring_node_pairs(mesh, sp)
        n_pairs = len(pairs)
        if sp.kx_total > 0.0:
            sname = f"SPX_{idx}"
            lines.append(f"*ELEMENT, TYPE=SPRING2, ELSET={sname}")
            for na, nb in pairs:
                lines.append(f"{spring_eid}, {na}, {nb}")
                spring_eid += 1
            lines.append(f"*SPRING, ELSET={sname}")
            lines.append("1, 1")
            lines.append(f"{sp.kx_total / n_pairs:.6f}")
        if sp.kz_total > 0.0:
            sname = f"SPZ_{idx}"
            lines.append(f"*ELEMENT, TYPE=SPRING2, ELSET={sname}")
            for na, nb in pairs:
                lines.append(f"{spring_eid}, {na}, {nb}")
                spring_eid += 1
            lines.append(f"*SPRING, ELSET={sname}")
            lines.append("3, 3")
            lines.append(f"{sp.kz_total / n_pairs:.6f}")

    # 4. Node sets (fail closed if any fixed or driven body has empty grip set!)
    node_sets: Dict[str, List[int]] = {}
    lines.append("*NSET, NSET=N_PLANE_STRAIN")
    ps_nodes = sorted(set(mesh.y0_nodes + mesh.y1_nodes))
    _write_id_list(lines, ps_nodes)
    node_sets["N_PLANE_STRAIN"] = ps_nodes

    fixed_nodes: List[int] = []
    driven_nodes: List[int] = []
    body_spec_map = {b.name: b for b in cfg.bodies}
    for bname, bm in mesh.bodies.items():
        bspec = body_spec_map[bname]
        lines.append(f"*NSET, NSET=N_{bname}")
        _write_id_list(lines, [int(k) for k in bm.node_ids])
        node_sets[f"N_{bname}"] = [int(k) for k in bm.node_ids]
        if bspec.role in ("fixed", "driven"):
            sel = _select_body_nodes(
                mesh,
                bname,
                bspec.bc_box,
                on_boundary_only=bspec.bc_on_boundary_only,
                surface_segments=bspec.bc_surface_segments or None,
            )
            if not sel:
                raise ValueError(
                    f"Body '{bname}' (role='{bspec.role}') selected 0 BC nodes "
                    f"(bc_box={bspec.bc_box}, on_boundary_only={bspec.bc_on_boundary_only})."
                )
            if bspec.role == "fixed":
                fixed_nodes.extend(sel)
            else:
                driven_nodes.extend(sel)

    fixed_nodes = sorted(set(fixed_nodes))
    driven_nodes = sorted(set(driven_nodes))
    node_sets["N_FIXED"] = fixed_nodes
    node_sets["N_DRIVEN"] = driven_nodes

    if fixed_nodes:
        lines.append("*NSET, NSET=N_FIXED")
        _write_id_list(lines, fixed_nodes)
    if driven_nodes:
        lines.append("*NSET, NSET=N_DRIVEN")
        _write_id_list(lines, driven_nodes)

    # 4b. Whisper-soft stabilization springs scaled by thickness_y / effective_width_mm
    # so total stabilization stiffness stays <= soft_stabilize_k even on 200+ mm covers!
    slice_scale = cfg.thickness_y / max(cfg.effective_width_mm, 1e-6)
    if cfg.solver_type == "static" and cfg.soft_stabilize_k > 0.0:
        free_bodies = [b.name for b in cfg.bodies if b.role == "free" and b.name in mesh.bodies]
        anchor_nids = driven_nodes[:2] if len(driven_nodes) >= 2 else fixed_nodes[:2]
        k_free_each = (cfg.soft_stabilize_k * slice_scale) / max(2 * len(free_bodies), 1)
        if free_bodies and len(anchor_nids) >= 2:
            sp_x_lines: List[str] = []
            sp_z_lines: List[str] = []
            for fb in free_bodies:
                f_nids = [int(k) for k in mesh.bodies[fb].node_ids[:2]]
                if len(f_nids) >= 2:
                    for a_n, f_n in zip(anchor_nids, f_nids):
                        sp_x_lines.append(f"{spring_eid}, {a_n}, {f_n}")
                        spring_eid += 1
                        sp_z_lines.append(f"{spring_eid}, {a_n}, {f_n}")
                        spring_eid += 1
            if sp_x_lines:
                lines.append("*ELEMENT, TYPE=SPRING2, ELSET=STAB_FREE_X")
                lines.extend(sp_x_lines)
                lines.extend(["*SPRING, ELSET=STAB_FREE_X", "1, 1", f"{k_free_each:.6e}"])
                lines.append("*ELEMENT, TYPE=SPRING2, ELSET=STAB_FREE_Z")
                lines.extend(sp_z_lines)
                lines.extend(["*SPRING, ELSET=STAB_FREE_Z", "3, 3", f"{k_free_each:.6e}"])
        if cfg.mode == "snap_cycle" and len(driven_nodes) >= 2:
            # Tiny world-Z spring (total 0.1 * soft_stabilize_k across effective width)
            k_rel_each = (0.1 * cfg.soft_stabilize_k * slice_scale) / 2.0
            lines.append("*ELEMENT, TYPE=SPRING1, ELSET=STAB_REL_Z")
            lines.append(f"{spring_eid}, {driven_nodes[0]}")
            spring_eid += 1
            lines.append(f"{spring_eid}, {driven_nodes[1]}")
            spring_eid += 1
            lines.extend(["*SPRING, ELSET=STAB_REL_Z", "3", f"{k_rel_each:.6e}"])

    # 5. Orientation & Materials (align *ORIENTATION local 3-axis with build_layer_normal!)
    ori_e1, ori_e2 = _orientation_axes_from_normal(layer_normal)
    lines.append("*ORIENTATION, NAME=FDM_BUILD_Z")
    lines.append(
        f"{ori_e1[0]:.8f}, {ori_e1[1]:.8f}, {ori_e1[2]:.8f}, "
        f"{ori_e2[0]:.8f}, {ori_e2[1]:.8f}, {ori_e2[2]:.8f}"
    )

    mat_by_body: Dict[str, MaterialSpec] = {}
    emitted_mats: Dict[str, MaterialSpec] = {}
    for bname, bm in mesh.bodies.items():
        ov = dict(cfg.material_overrides.get(bname, {}))
        base_mat = get_material(bm.material, ov)
        m_data = base_mat.__dict__.copy()
        if cfg.solver_type == "dynamic":
            m_data["density"] = base_mat.density * cfg.quasi_static_mass_scale
        mat_key = f"{base_mat.name}_{bname}" if ov else base_mat.name
        m_data["name"] = mat_key
        scaled_mat = type(base_mat)(**m_data)
        mat_by_body[bname] = scaled_mat
        if mat_key not in emitted_mats:
            emitted_mats[mat_key] = scaled_mat
            lines.extend(scaled_mat.ccx_cards())
            if cfg.solver_type == "dynamic" and cfg.rayleigh_alpha > 0.0:
                lines.append(f"*DAMPING, ALPHA={cfg.rayleigh_alpha:.4f}")

        if isinstance(scaled_mat, OrthotropicPlasticMaterial):
            lines.append(f"*SOLID SECTION, ELSET=E_{bname}, MATERIAL={mat_key}, ORIENTATION=FDM_BUILD_Z")
        else:
            lines.append(f"*SOLID SECTION, ELSET=E_{bname}, MATERIAL={mat_key}")

    # 6. Contact Surfaces & Zero-Tension Frictional Contact Pairs (FAIL CLOSED on 0 matched!)
    emitted_laws: Dict[str, ContactLaw] = {}
    peel_monitors: List[PeelMonitorData] = []
    contact_diagnostics: List[Dict[str, object]] = []

    for cidx, cp in enumerate(cfg.contacts):
        if cp.slave_body not in mesh.bodies or cp.master_body not in mesh.bodies:
            raise ValueError(f"ContactPair '{cp.label or cidx}' references unknown body ({cp.slave_body}, {cp.master_body}).")
        s_body = mesh.bodies[cp.slave_body]
        m_body = mesh.bodies[cp.master_body]
        s_box = cp.slave_box if cp.slave_box is not None else body_spec_map[cp.slave_body].contact_box
        m_box = cp.master_box if cp.master_box is not None else body_spec_map[cp.master_body].contact_box
        s_faces = _select_contact_faces(s_body, s_box, cp.slave_normal_bounds)
        m_faces = _select_contact_faces(m_body, m_box, cp.master_normal_bounds)
        if not s_faces or not m_faces:
            raise ValueError(
                f"ContactPair '{cp.label or cidx}' ({cp.slave_body} vs {cp.master_body}) matched "
                f"0 faces (|slave|={len(s_faces)}, |master|={len(m_faces)}). Failing closed."
            )

        law = default_contact_law(s_body.material, m_body.material, mu_override=cp.mu)
        if law.name not in emitted_laws:
            emitted_laws[law.name] = law
            lines.extend(law.ccx_cards())

        cp_label = cp.label or f"{cp.slave_body}_vs_{cp.master_body}"
        if cp.contact_mode == "mating":
            buckets, m_diag = _split_mating_contact_buckets(mesh, s_faces, m_faces, cp.mating_tol)
            if not buckets:
                raise ValueError(
                    f"Mating ContactPair '{cp_label}' ({cp.slave_body} vs {cp.master_body}) "
                    f"yielded 0 opposing-normal buckets within mating_tol={cp.mating_tol} mm. Failing closed."
                )
            contact_diagnostics.append({
                "label": cp_label,
                "slave_body": cp.slave_body,
                "master_body": cp.master_body,
                "interaction": law.name,
                "mu": round(law.mu, 6),
                "mode": "mating",
                **m_diag,
            })
            for b_id, sf_b, mf_b in buckets:
                s_name = f"SURF_S_{cidx}_B{b_id}"
                m_name = f"SURF_M_{cidx}_B{b_id}"
                lines.append(f"*SURFACE, NAME={s_name}, TYPE=ELEMENT")
                for f in sf_b:
                    lines.append(f"{f.elem_id}, {f.face_label}")
                lines.append(f"*SURFACE, NAME={m_name}, TYPE=ELEMENT")
                for f in mf_b:
                    lines.append(f"{f.elem_id}, {f.face_label}")
                lines.append(f"*CONTACT PAIR, INTERACTION={law.name}, TYPE=SURFACE TO SURFACE")
                lines.append(f"{s_name}, {m_name}")
        else:
            contact_diagnostics.append({
                "label": cp_label,
                "slave_body": cp.slave_body,
                "master_body": cp.master_body,
                "interaction": law.name,
                "mu": round(law.mu, 6),
                "mode": "sliding",
                "total_slave_faces": len(s_faces),
                "matched_slave_faces": len(s_faces),
                "matched_master_faces": len(m_faces),
                "matched_slave_area_mm2": round(sum(f.length for f in s_faces) * mesh.thickness_y, 5),
                "unmatched_slave_area_mm2": 0.0,
                "unmatched_opposing_area_mm2": 0.0,
                "buckets": 1,
            })
            s_name = f"SURF_S_{cidx}_{cp.slave_body}"
            m_name = f"SURF_M_{cidx}_{cp.master_body}"
            lines.append(f"*SURFACE, NAME={s_name}, TYPE=ELEMENT")
            for f in s_faces:
                lines.append(f"{f.elem_id}, {f.face_label}")
            lines.append(f"*SURFACE, NAME={m_name}, TYPE=ELEMENT")
            for f in m_faces:
                lines.append(f"{f.elem_id}, {f.face_label}")
            lines.append(f"*CONTACT PAIR, INTERACTION={law.name}, TYPE=SURFACE TO SURFACE")
            lines.append(f"{s_name}, {m_name}")

        if cp.track_peel:
            if cp.contact_mode == "mating":
                for _b_id, sf_b, mf_b in buckets:
                    pm = _build_peel_monitor(mesh, sf_b, mf_b, cp_label, max_init_dist=max(0.06, cp.mating_tol))
                    if pm is not None:
                        peel_monitors.append(pm)
            else:
                pm = _build_peel_monitor(mesh, s_faces, m_faces, cp_label, max_init_dist=max(0.06, cp.mating_tol))
                if pm is not None:
                    peel_monitors.append(pm)

    for mlbl, (ba, bb, mbox) in cfg.peel_monitors.items():
        if ba in mesh.bodies and bb in mesh.bodies:
            fa = _select_contact_faces(mesh.bodies[ba], mbox)
            fb = _select_contact_faces(mesh.bodies[bb], mbox)
            m_buckets, _ = _split_mating_contact_buckets(mesh, fa, fb, mating_tol=0.06)
            for _b_id, sf_b, mf_b in m_buckets:
                pm = _build_peel_monitor(mesh, sf_b, mf_b, mlbl, max_init_dist=0.06)
                if pm is not None:
                    peel_monitors.append(pm)

    # 7. Controls & Steps
    # C2 fix: Drop the 4th field (q_u) so CalculiX computes adaptive time avg. force q_tilde!
    step_cmd = "*STATIC" if cfg.solver_type == "static" else f"*DYNAMIC, ALPHA={cfg.hht_alpha:.2f}"
    controls_block = (
        [
            "*CONTROLS, PARAMETERS=TIME INCREMENTATION",
            "12, 16, 9, 16, 10, 4, , 10",
            "*CONTROLS, PARAMETERS=FIELD, FIELD=DISPLACEMENT",
            "0.01, 0.02, 0.05",
        ]
        if cfg.solver_type == "static"
        else []
    )

    step_roles: Dict[str, int] = {}
    cur_step_num = 0

    # C4 fix: Prepend zero-motion contact initialization step so ccx's Step-1
    # gencontelem_f2f initial overclosure correction never biases physical loading steps!
    # Use step_cmd (*DYNAMIC when solver_type=="dynamic") so CalculiX initializes
    # nonlinear internal energy in Step 1 and never aborts on Step 2!
    if cfg.include_init_step and cfg.contacts:
        cur_step_num += 1
        step_roles["init"] = cur_step_num
        lines.extend([
            "*STEP, NLGEOM, INC=50",
            step_cmd,
            "1.0, 1.0, 1.0e-4, 1.0",
            *controls_block,
            "*BOUNDARY",
            "N_PLANE_STRAIN, 2, 2, 0.0",
        ])
        if fixed_nodes:
            lines.append("N_FIXED, 1, 3, 0.0")
        if driven_nodes:
            lines.append("N_DRIVEN, 1, 1, 0.0")
            lines.append("N_DRIVEN, 3, 3, 0.0")
        lines.extend([
            "*NODE FILE",
            "U, S, RF, PEEQ",
            "*END STEP",
        ])

    if cfg.mode == "snap_cycle":
        hold_t = max(0.0, min(0.25, cfg.close_hold_frac)) * cfg.step_time
        ramp_t = cfg.step_time - hold_t
        lines.append("*AMPLITUDE, NAME=AMP_CLOSE_Z")
        if cfg.close_amp_z:
            pts_z = [f"{t:.5f}, {v:.6f}" for t, v in cfg.close_amp_z]
            for i in range(0, len(pts_z), 4):
                lines.append(", ".join(pts_z[i : i + 4]))
        elif cfg.solver_type == "static":
            if hold_t > 1e-6:
                lines.append(f"0.0, 0.0, {ramp_t:.5f}, 1.0, {cfg.step_time:.5f}, 1.0")
            else:
                lines.append(f"0.0, 0.0, {cfg.step_time:.5f}, 1.0")
        else:
            amp_pts: List[str] = []
            for k in range(21):
                s = k / 20.0
                t_val = s * ramp_t
                v = 3.0 * s * s - 2.0 * s * s * s
                amp_pts.append(f"{t_val:.5f}, {v:.6f}")
            if hold_t > 1e-6:
                amp_pts.append(f"{cfg.step_time:.5f}, 1.000000")
            for i in range(0, len(amp_pts), 4):
                lines.append(", ".join(amp_pts[i : i + 4]))

        if abs(cfg.close_dx) > 1e-9:
            lines.append("*AMPLITUDE, NAME=AMP_CLOSE_X")
            if cfg.close_amp_x:
                pts_x = [f"{t:.5f}, {v:.6f}" for t, v in cfg.close_amp_x]
                for i in range(0, len(pts_x), 4):
                    lines.append(", ".join(pts_x[i : i + 4]))
            else:
                lines.append(f"0.0, 0.0, {ramp_t:.5f}, 1.0, {cfg.step_time:.5f}, 1.0")

        # Closing step
        cur_step_num += 1
        step_roles["close"] = cur_step_num
        lines.extend([
            f"*STEP, NLGEOM, INC={cfg.max_inc}",
            step_cmd,
            f"{cfg.dt_init:.5f}, {cfg.step_time:.4f}, {cfg.dt_min:.6f}, {cfg.dt_max:.5f}",
            *controls_block,
            "*BOUNDARY, OP=NEW",
            "N_PLANE_STRAIN, 2, 2, 0.0",
        ])
        if fixed_nodes:
            lines.append("N_FIXED, 1, 3, 0.0")
        if driven_nodes:
            if abs(cfg.close_dx) > 1e-9:
                lines.append("*BOUNDARY, AMPLITUDE=AMP_CLOSE_X")
                lines.append(f"N_DRIVEN, 1, 1, {cfg.close_dx:.6f}")
                lines.append("*BOUNDARY, AMPLITUDE=AMP_CLOSE_Z")
                lines.append(f"N_DRIVEN, 3, 3, {cfg.close_dz:.6f}")
            else:
                lines.append("N_DRIVEN, 1, 1, 0.0")
                lines.append("*BOUNDARY, AMPLITUDE=AMP_CLOSE_Z")
                lines.append(f"N_DRIVEN, 3, 3, {cfg.close_dz:.6f}")
        lines.extend([
            "*NODE FILE",
            "U, S, RF, PEEQ",
            "*END STEP",
        ])

        # Release step (free Z on driven lid -> true static equilibrium!)
        # In *STATIC, removing DOF 3 via *BOUNDARY, OP=NEW applies the full release at the first
        # increment; solving directly to step_time avoids CalculiX's default linear extrapolation
        # predictor overshooting on subsequent constant-load increments.
        cur_step_num += 1
        step_roles["release"] = cur_step_num
        rel_time_card = (
            f"{cfg.dt_init:.5f}, {cfg.step_time:.4f}, {cfg.dt_min:.6f}, {max(cfg.dt_max, 0.10):.5f}"
            if cfg.solver_type == "dynamic"
            else f"{cfg.step_time:.4f}, {cfg.step_time:.4f}, {cfg.dt_min:.6f}, {cfg.step_time:.4f}"
        )
        lines.extend([
            f"*STEP, NLGEOM, INC={cfg.max_inc}",
            step_cmd,
            rel_time_card,
            *controls_block,
            "*BOUNDARY, OP=NEW",
            "N_PLANE_STRAIN, 2, 2, 0.0",
        ])
        if fixed_nodes:
            lines.append("N_FIXED, 1, 3, 0.0")
        if driven_nodes:
            lines.append(f"N_DRIVEN, 1, 1, {cfg.close_dx:.6f}")
        lines.extend([
            "*NODE FILE",
            "U, S, RF, PEEQ",
            "*END STEP",
        ])

        # C1 fix: Displacement-controlled Pull-Off step (no *CLOAD limit-point blowup!)
        # *BOUNDARY without AMPLITUDE smoothly ramps DOF 3 from exact released Step-2 uz_eq
        # up to pull_uz (default 0.0 = fully open starting pose) measuring true peak RF_z!
        if cfg.run_pulloff and driven_nodes:
            cur_step_num += 1
            step_roles["pulloff"] = cur_step_num
            pull_uz = 0.0 if cfg.pulloff_target_uz is None else float(cfg.pulloff_target_uz)
            lines.extend([
                f"*STEP, NLGEOM, INC={cfg.max_inc}",
                step_cmd,
                f"{cfg.dt_init:.5f}, {cfg.step_time:.4f}, {cfg.dt_min:.6f}, {cfg.dt_max:.5f}",
                *controls_block,
                "*BOUNDARY",
                f"N_DRIVEN, 3, 3, {pull_uz:.6f}",
                "*NODE FILE",
                "U, S, RF, PEEQ",
                "*END STEP",
            ])

    elif cfg.mode in ("peel", "shear"):
        dof = 3 if cfg.mode == "peel" else 1
        other_dof = 1 if dof == 3 else 3
        cur_step_num += 1
        step_roles["test"] = cur_step_num
        lines.extend([
            "*AMPLITUDE, NAME=AMP_TEST",
            f"0.0, 0.0, {cfg.step_time:.4f}, 1.0",
            f"*STEP, NLGEOM, INC={cfg.max_inc}",
            step_cmd,
            f"{cfg.dt_init:.5f}, {cfg.step_time:.4f}, {cfg.dt_min:.6f}, {cfg.dt_max:.5f}",
            *controls_block,
            "*BOUNDARY, OP=NEW",
            "N_PLANE_STRAIN, 2, 2, 0.0",
        ])
        if fixed_nodes:
            lines.append("N_FIXED, 1, 3, 0.0")
        if driven_nodes:
            lines.append(f"N_DRIVEN, {other_dof}, {other_dof}, 0.0")
            lines.append("*BOUNDARY, AMPLITUDE=AMP_TEST")
            lines.append(f"N_DRIVEN, {dof}, {dof}, {cfg.test_disp_mm:.6f}")
        lines.extend([
            "*NODE FILE",
            "U, S, RF, PEEQ",
            "*END STEP",
        ])
    else:
        raise ValueError(f"Unsupported simulation mode: {cfg.mode}")

    return "\n".join(lines) + "\n", node_sets, mat_by_body, peel_monitors, step_roles, contact_diagnostics


def parse_sta_accepted_increments(sta_path: Path) -> Dict[int, Dict[int, Tuple[float, float]]]:
    """Parse CalculiX .sta status file returning step_id -> {inc_id: (tot_time, step_time)}.

    Unconverged attempts (marked with 'U' in ATT column) are strictly ignored.
    """
    accepted: Dict[int, Dict[int, Tuple[float, float]]] = {}
    if not sta_path.exists():
        return accepted
    for line in sta_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) < 7:
            continue
        if not parts[0].isdigit() or not parts[1].isdigit():
            continue
        att = parts[2]
        if "U" in att.upper():
            continue
        try:
            step_id = int(parts[0])
            inc_id = int(parts[1])
            tot_time = float(parts[4])
            step_time = float(parts[5])
        except ValueError:
            continue
        if not (math.isfinite(tot_time) and math.isfinite(step_time)):
            continue
        accepted.setdefault(step_id, {})[inc_id] = (tot_time, step_time)
    return accepted


def parse_sta_completion(sta_path: Path) -> Dict[int, float]:
    """Parse CalculiX .sta status file returning step_id -> max converged step_time.

    Unconverged attempts (marked with 'U' in ATT column) are strictly ignored.
    """
    accepted = parse_sta_accepted_increments(sta_path)
    return {
        sid: max(st for _tt, st in incs.values())
        for sid, incs in accepted.items()
        if incs
    }


def _frame_is_finite(fr: FrameData) -> bool:
    """Verify all parsed numerical values in a FrameData snapshot are finite."""
    if not math.isfinite(fr.time):
        return False
    for vals in fr.disp.values():
        if not all(math.isfinite(v) for v in vals):
            return False
    for vals in fr.rf.values():
        if not all(math.isfinite(v) for v in vals):
            return False
    for vals in fr.stress.values():
        if not all(math.isfinite(v) for v in vals):
            return False
    for val in fr.peeq.values():
        if not math.isfinite(val):
            return False
    return True


def filter_accepted_frames(
    raw_frames: Sequence[FrameData],
    accepted_sta: Dict[int, Dict[int, Tuple[float, float]]],
) -> Tuple[List[FrameData], int]:
    """Filter parsed .frd frames strictly to converged (step, inc) .sta records with finite data.

    Prevents a diverged final .frd frame written on rc=201 abort (even after tiny dt
    cutbacks like 1.2e-5) from leaking huge non-physical displacements/peel gaps into
    metrics or exported STLs.
    """
    kept: List[FrameData] = []
    rejected = 0
    used_keys: set[Tuple[int, int]] = set()
    for fr in raw_frames:
        step_incs = accepted_sta.get(fr.step)
        if not step_incs or not _frame_is_finite(fr):
            rejected += 1
            continue
        if fr.inc is not None:
            if fr.inc not in step_incs or (fr.step, fr.inc) in used_keys:
                rejected += 1
                continue
            tt, _st = step_incs[fr.inc]
            if abs(fr.time - tt) <= max(1e-5, 1e-5 * abs(tt)):
                kept.append(fr)
                used_keys.add((fr.step, fr.inc))
            else:
                rejected += 1
        else:
            # Fallback when inc is unavailable: match an unused accepted total time tightly
            matched_inc = None
            for inc_id, (tt, _st) in step_incs.items():
                if (fr.step, inc_id) not in used_keys and abs(fr.time - tt) <= max(1e-5, 1e-5 * abs(tt)):
                    matched_inc = inc_id
                    break
            if matched_inc is not None:
                kept.append(fr)
                used_keys.add((fr.step, matched_inc))
            else:
                rejected += 1
    return kept, rejected


def validate_frd_completeness(
    step_frames: Dict[int, List[FrameData]],
    step_roles: Dict[str, int],
    mesh: AssemblyMesh,
    driven_nids: Sequence[int],
    fixed_nids: Sequence[int],
    accepted_sta: Optional[Dict[int, Dict[int, Tuple[float, float]]]] = None,
    raw_frames: Optional[Sequence[FrameData]] = None,
) -> Tuple[bool, List[str]]:
    """Verify required finite DISP, FORC, and STRESS blocks exist for every scheduled step.

    When `accepted_sta` is provided, also requires every scheduled step's final accepted
    `.sta` `(step, inc)` to be present and finite in the surviving `.frd` frames, and flags
    any accepted `.sta` increment that `filter_accepted_frames()` dropped as non-finite.
    """
    errors: List[str] = []
    n_nodes = len(mesh.nodes)
    req_rf_nodes = set(driven_nids) | set(fixed_nids)

    if accepted_sta is not None and raw_frames is not None:
        for fr in raw_frames:
            step_incs = accepted_sta.get(fr.step)
            if not step_incs or _frame_is_finite(fr):
                continue
            matched_acc = False
            if fr.inc is not None and fr.inc in step_incs:
                tt, _st = step_incs[fr.inc]
                matched_acc = math.isfinite(fr.time) and abs(fr.time - tt) <= max(1e-5, 1e-5 * abs(tt))
            elif math.isfinite(fr.time):
                matched_acc = any(
                    abs(fr.time - tt) <= max(1e-5, 1e-5 * abs(tt))
                    for tt, _st in step_incs.values()
                )
            if matched_acc:
                errors.append(
                    f"Step {fr.step} inc={fr.inc} t={fr.time:.4f} matched an accepted .sta increment "
                    "but contained non-finite .frd values."
                )

    for role_name, sid in step_roles.items():
        s_list = step_frames.get(sid, [])
        if not s_list:
            errors.append(f"Step {sid} ({role_name}) has 0 accepted .frd frames.")
            continue
        if accepted_sta is not None:
            step_incs = accepted_sta.get(sid)
            if not step_incs:
                errors.append(f"Step {sid} ({role_name}) has 0 accepted .sta increments.")
                continue
            final_inc = max(step_incs.keys())
            final_tt, _final_st = step_incs[final_inc]
            has_final = any(
                (fr.inc == final_inc and abs(fr.time - final_tt) <= max(1e-5, 1e-5 * abs(final_tt)))
                or (fr.inc is None and abs(fr.time - final_tt) <= max(1e-5, 1e-5 * abs(final_tt)))
                for fr in s_list
            )
            if not has_final:
                errors.append(
                    f"Step {sid} ({role_name}) missing final accepted .sta increment "
                    f"inc={final_inc} (t={final_tt:.4f}) in surviving .frd frames."
                )
                continue
        for fr in s_list:
            if not _frame_is_finite(fr):
                errors.append(f"Step {sid} ({role_name}) t={fr.time:.4f} contains non-finite values.")
                break
            if len(fr.disp) < n_nodes:
                errors.append(
                    f"Step {sid} ({role_name}) t={fr.time:.4f} missing DISP block ({len(fr.disp)}/{n_nodes} nodes)."
                )
                break
            if len(fr.stress) < n_nodes:
                errors.append(
                    f"Step {sid} ({role_name}) t={fr.time:.4f} missing STRESS block ({len(fr.stress)}/{n_nodes} nodes)."
                )
                break
            if not fr.rf or (req_rf_nodes and not req_rf_nodes.issubset(fr.rf.keys())):
                errors.append(
                    f"Step {sid} ({role_name}) t={fr.time:.4f} missing FORC block for BC nodes ({len(fr.rf)} nodes)."
                )
                break
    return len(errors) == 0, errors


def _is_pulloff_disengaged(
    pulloff_curve: Sequence[Dict[str, float]],
    pulloff_force_N: float,
    pulloff_step_done: bool,
    converged: bool,
) -> bool:
    """Verify genuine pull-off disengagement: positive upward stroke + post-peak force drop.

    Gates the small-force tolerance strictly on unlatched pads (`peak < 0.05 N`) so a
    weak increasing-resistance stop (e.g. 0 -> 0.235 N on final frame) or reversed pull
    can never falsely report `pulloff_disengaged=True`.
    """
    if not (converged and pulloff_step_done and pulloff_curve):
        return False
    final_pt = pulloff_curve[-1]
    # Require positive upward disengagement stroke (> 0.05 mm)
    if float(final_pt.get("lift_mm", 0.0)) <= 0.05:
        return False
    f_end = float(final_pt.get("force_up_N", 0.0))
    if pulloff_force_N < 0.05:
        # Unlatched pad (~0 N resistance throughout positive pull stroke)
        return f_end <= 0.05
    # Latched joint: peak must occur strictly before final frame AND force must drop <= 15% of peak
    forces = [float(pt.get("force_up_N", 0.0)) for pt in pulloff_curve]
    peak_idx = int(np.argmax(forces))
    if peak_idx >= len(forces) - 1:
        return False
    return f_end <= 0.15 * pulloff_force_N


def parse_frd(frd_path: Path) -> List[FrameData]:
    """Parse CalculiX ASCII .frd output into per-increment FrameData snapshots.

    Uses `1PSTEP` records for exact CalculiX step IDs (not `100CL` increment codes).
    """
    frames: List[FrameData] = []
    if not frd_path.exists():
        return frames

    cur_step = 1
    cur_inc: Optional[int] = None
    cur_time = 0.0
    cur_frame: Optional[FrameData] = None
    active_block: Optional[str] = None

    def _get_or_make_frame(step: int, inc: Optional[int], t: float) -> FrameData:
        if (
            frames
            and frames[-1].step == step
            and frames[-1].inc == inc
            and abs(frames[-1].time - t) < 1e-9
        ):
            return frames[-1]
        fr = FrameData(step=step, time=t, disp={}, stress={}, rf={}, peeq={}, inc=inc)
        frames.append(fr)
        return fr

    with frd_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("    1PSTEP"):
                # Format: "    1PSTEP  <block_seq>  <inc_in_step>  <step_id>"
                parts = line.split()
                if len(parts) >= 4 and parts[3].isdigit():
                    cur_step = int(parts[3])
                    cur_inc = int(parts[2]) if parts[2].isdigit() else None
            elif line.startswith("  100CL"):
                try:
                    cur_time = float(line[12:24].strip())
                except ValueError:
                    parts = line.split()
                    cur_time = float(parts[2]) if len(parts) > 2 else 0.0
                cur_frame = _get_or_make_frame(cur_step, cur_inc, cur_time)
                active_block = None
            elif line.startswith(" -4  "):
                bname = line[5:13].strip()
                active_block = bname
            elif line.startswith(" -3"):
                active_block = None
            elif line.startswith(" -1") and cur_frame is not None and active_block is not None:
                nid = int(line[3:13])
                vals = []
                pos = 13
                while pos + 12 <= len(line):
                    chunk = line[pos : pos + 12].strip()
                    if chunk:
                        try:
                            vals.append(float(chunk))
                        except ValueError:
                            break
                    pos += 12
                if active_block == "DISP" and len(vals) >= 3:
                    cur_frame.disp[nid] = (vals[0], vals[1], vals[2])
                elif active_block == "FORC" and len(vals) >= 3:
                    cur_frame.rf[nid] = (vals[0], vals[1], vals[2])
                elif active_block == "STRESS" and len(vals) >= 6:
                    cur_frame.stress[nid] = (
                        vals[0],
                        vals[1],
                        vals[2],
                        vals[3],
                        vals[4],
                        vals[5],
                    )
                elif active_block in ("PE", "PEEQ") and len(vals) >= 1:
                    cur_frame.peeq[nid] = vals[0]

    return frames


def _compute_rotated_layer_normals(
    frame: FrameData,
    mesh: AssemblyMesh,
    bm: BodyMesh,
    ref_normal: Tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> Dict[int, np.ndarray]:
    """Compute deformed FDM build-layer unit normal at every node via Nanson's formula.

    For each 2D front element (quad or tri) in plane strain (u_y = 0), computes the
    exact finite deformation gradient F = dx/dX in (X, Z), maps the reference layer
    normal N0 via n = normalize(F^{-T} N0), and accumulates onto the element's nodes.
    """
    n0_3 = np.array(ref_normal, dtype=float)
    n0_3 /= max(float(np.linalg.norm(n0_3)), 1e-12)
    n0_xz = np.array([n0_3[0], n0_3[2]], dtype=float)

    accum: Dict[int, np.ndarray] = {}

    def _add_node(nid: int, vec: np.ndarray) -> None:
        if nid in accum:
            accum[nid] = accum[nid] + vec
        else:
            accum[nid] = vec.copy()

    def _map_f2d(f2: np.ndarray) -> np.ndarray:
        det = float(f2[0, 0] * f2[1, 1] - f2[0, 1] * f2[1, 0])
        if abs(det) < 1e-12:
            return n0_3.copy()
        # F^{-T} for 2x2 matrix [[a,b],[c,d]] is (1/det) * [[d,-c],[-b,a]]
        finv_t = np.array([[f2[1, 1], -f2[1, 0]], [-f2[0, 1], f2[0, 0]]], dtype=float) / det
        n_xz = finv_t @ n0_xz
        vec = np.array([n_xz[0], n0_3[1], n_xz[1]], dtype=float)
        nlen = float(np.linalg.norm(vec))
        return vec / nlen if nlen > 1e-12 else n0_3.copy()

    # Hex elements: compute center bilinear F_xz from front ring (nodes 0..3 or 4..7)
    for _eid, gn in bm.hex_elems:
        if abs(mesh.nodes[gn[0]][1]) < 1e-5:
            q_front, q_back = gn[0:4], gn[4:8]
        else:
            q_front, q_back = gn[4:8], gn[0:4]
        X = np.array([[mesh.nodes[n][0], mesh.nodes[n][2]] for n in q_front], dtype=float)
        x = np.array([
            [
                mesh.nodes[n][0] + frame.disp.get(n, (0.0, 0.0, 0.0))[0],
                mesh.nodes[n][2] + frame.disp.get(n, (0.0, 0.0, 0.0))[2],
            ]
            for n in q_front
        ], dtype=float)
        # Bilinear shape-function derivatives at element center (xi=0, eta=0):
        # dN/dxi = [-1/4, +1/4, +1/4, -1/4], dN/deta = [-1/4, -1/4, +1/4, +1/4]
        dN = np.array([[-0.25, 0.25, 0.25, -0.25], [-0.25, -0.25, 0.25, 0.25]], dtype=float)
        J0 = (dN @ X).T  # 2x2: dX/dxi
        Jd = (dN @ x).T  # 2x2: dx/dxi
        det0 = float(J0[0, 0] * J0[1, 1] - J0[0, 1] * J0[1, 0])
        if abs(det0) > 1e-12:
            f2 = Jd @ np.linalg.inv(J0)
            n_def = _map_f2d(f2)
        else:
            n_def = n0_3.copy()
        for n in q_front + q_back:
            _add_node(n, n_def)

    # Wedge elements: exact constant-strain triangle F_xz
    for _eid, gn in bm.wedge_elems:
        if abs(mesh.nodes[gn[0]][1]) < 1e-5:
            t_front, t_back = gn[0:3], gn[3:6]
        else:
            t_front, t_back = gn[3:6], gn[0:3]
        X = np.array([[mesh.nodes[n][0], mesh.nodes[n][2]] for n in t_front], dtype=float)
        x = np.array([
            [
                mesh.nodes[n][0] + frame.disp.get(n, (0.0, 0.0, 0.0))[0],
                mesh.nodes[n][2] + frame.disp.get(n, (0.0, 0.0, 0.0))[2],
            ]
            for n in t_front
        ], dtype=float)
        J0 = np.column_stack([X[1] - X[0], X[2] - X[0]])
        Jd = np.column_stack([x[1] - x[0], x[2] - x[0]])
        det0 = float(J0[0, 0] * J0[1, 1] - J0[0, 1] * J0[1, 0])
        if abs(det0) > 1e-12:
            f2 = Jd @ np.linalg.inv(J0)
            n_def = _map_f2d(f2)
        else:
            n_def = n0_3.copy()
        for n in t_front + t_back:
            _add_node(n, n_def)

    normals: Dict[int, np.ndarray] = {}
    for nid, v in accum.items():
        nlen = float(np.linalg.norm(v))
        normals[nid] = v / nlen if nlen > 1e-12 else n0_3.copy()
    return normals


def _compute_directional_metrics(
    frame: FrameData,
    mesh: AssemblyMesh,
    mat_by_body: Dict[str, MaterialSpec],
    build_layer_normal: Tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> Dict[str, Dict[str, float]]:
    """Compute finite-rotation interlayer (Z-material) and 3D von Mises (XY) utilizations.

    C3 fixes:
      1. Resolves global Cauchy stress onto the true deformed material layer normal
         n_layer = normalize(F^{-T} N_0) so 45-deg / 90-deg rotations remain invariant.
      2. Uses full 3D deviatoric von Mises stress for util_xy (hydrostatic compression
         (-50, -50, -50 MPa) yields 0.0 MPa / 0.000 util_xy).
    """
    out: Dict[str, Dict[str, float]] = {}
    default_n = np.array(build_layer_normal, dtype=float)
    default_n /= max(float(np.linalg.norm(default_n)), 1e-12)

    for bname, bm in mesh.bodies.items():
        mat = mat_by_body[bname]
        rot_normals = (
            _compute_rotated_layer_normals(frame, mesh, bm, build_layer_normal)
            if isinstance(mat, OrthotropicPlasticMaterial)
            else {}
        )

        max_vm = 0.0
        max_sz_tens = 0.0
        max_sz_abs = 0.0
        max_tau_layer = 0.0
        max_peeq = 0.0
        max_util_xy = 0.0
        max_util_z = 0.0

        for nid in bm.node_ids:
            nid_i = int(nid)
            pe = frame.peeq.get(nid_i, 0.0)
            if pe > max_peeq:
                max_peeq = pe
            st = frame.stress.get(nid_i)
            if st is None:
                continue
            sxx, syy, szz, sxy, syz, szx = st
            # True 3D deviatoric von Mises stress (0.0 under pure hydrostatic compression!)
            vm = math.sqrt(
                max(
                    0.0,
                    0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2)
                    + 3.0 * (sxy ** 2 + syz ** 2 + szx ** 2),
                )
            )
            if vm > max_vm:
                max_vm = vm

            if isinstance(mat, OrthotropicPlasticMaterial):
                n_vec = rot_normals.get(nid_i, default_n)
                # Cauchy traction vector on the true rotated interlayer plane: T = sigma * n
                tx = sxx * n_vec[0] + sxy * n_vec[1] + szx * n_vec[2]
                ty = sxy * n_vec[0] + syy * n_vec[1] + syz * n_vec[2]
                tz = szx * n_vec[0] + syz * n_vec[1] + szz * n_vec[2]
                sigma_n = tx * n_vec[0] + ty * n_vec[1] + tz * n_vec[2]
                # Interlaminar shear traction vector: tau = T - sigma_n * n
                shx = tx - sigma_n * n_vec[0]
                shy = ty - sigma_n * n_vec[1]
                shz = tz - sigma_n * n_vec[2]
                tau_inter = math.sqrt(shx * shx + shy * shy + shz * shz)

                if sigma_n > max_sz_tens:
                    max_sz_tens = sigma_n
                if abs(sigma_n) > max_sz_abs:
                    max_sz_abs = abs(sigma_n)
                if tau_inter > max_tau_layer:
                    max_tau_layer = tau_inter

                u_xy = vm / mat.s_xy_yield
                u_z = math.hypot(max(0.0, sigma_n) / mat.s_z_interlayer, tau_inter / mat.tau_xz_interlayer)
                if u_xy > max_util_xy:
                    max_util_xy = u_xy
                if u_z > max_util_z:
                    max_util_z = u_z
            else:
                if szz > max_sz_tens:
                    max_sz_tens = szz
                if abs(szz) > max_sz_abs:
                    max_sz_abs = abs(szz)
                tau_xz = math.hypot(szx, syz)
                if tau_xz > max_tau_layer:
                    max_tau_layer = tau_xz
                u_tpu = vm / mat.s_tensile_limit
                if u_tpu > max_util_xy:
                    max_util_xy = u_tpu
                if u_tpu > max_util_z:
                    max_util_z = u_tpu

        out[bname] = {
            "material": mat.name,
            "max_von_mises_mpa": round(max_vm, 2),
            "max_sigma_xy_eq_mpa": round(max_vm, 2),
            "max_sigma_z_tensile_mpa": round(max_sz_tens, 2),
            "max_sigma_z_abs_mpa": round(max_sz_abs, 2),
            "max_tau_xz_mpa": round(max_tau_layer, 2),
            "max_util_xy": round(max_util_xy, 3),
            "max_util_z_interlayer": round(max_util_z, 3),
            "max_peeq": round(max_peeq, 5),
        }
    return out


def _compute_peel_gaps(
    frame: FrameData,
    mesh: AssemblyMesh,
    peel_monitors: Sequence[PeelMonitorData],
) -> Dict[str, float]:
    """Compute max signed normal opening gap (mm) onto deformed master boundary segments.

    C5 fix: Pure flat compression (with Poisson bulge) and pure tangential shear slip
    report ~0.000 mm peel gap; only true normal opening separation produces >0 mm.
    """
    gaps: Dict[str, float] = {}
    for pm in peel_monitors:
        # Build deformed master segments + deformed outward unit normals once per monitor
        def_segs: List[Tuple[float, float, float, float, float, float]] = []
        for n0, n1, sign in pm.master_edges:
            x0, _, z0 = mesh.nodes[n0]
            x1, _, z1 = mesh.nodes[n1]
            d0 = frame.disp.get(n0, (0.0, 0.0, 0.0))
            d1 = frame.disp.get(n1, (0.0, 0.0, 0.0))
            ax, az = x0 + d0[0], z0 + d0[2]
            bx, bz = x1 + d1[0], z1 + d1[2]
            dx, dz = bx - ax, bz - az
            elen = math.hypot(dx, dz)
            if elen < 1e-12:
                continue
            nx = sign * dz / elen
            nz = sign * (-dx) / elen
            def_segs.append((ax, az, bx, bz, nx, nz))

        max_gap = gaps.get(pm.label, 0.0)
        for na, g0 in pm.slave_nodes:
            xa, _, za = mesh.nodes[na]
            da = frame.disp.get(na, (0.0, 0.0, 0.0))
            px, pz = xa + da[0], za + da[2]
            best_d = 1e9
            best_gn = 0.0
            for ax, az, bx, bz, nx, nz in def_segs:
                d, qx, qz = _point_to_segment_dist(px, pz, ax, az, bx, bz)
                if d < best_d:
                    best_d = d
                    best_gn = (px - qx) * nx + (pz - qz) * nz
            opening = max(0.0, best_gn - max(0.0, g0))
            if opening > max_gap:
                max_gap = opening
        gaps[pm.label] = max_gap
    return {k: round(v, 4) for k, v in gaps.items()}


def _probe_mean_disp(
    frame: FrameData,
    mesh: AssemblyMesh,
    body_name: Optional[str],
    box: Optional[Tuple[float, float, float, float]],
    dof: int,
) -> float:
    if not body_name or body_name not in mesh.bodies:
        return 0.0
    nids = _select_body_nodes(mesh, body_name, box)
    if not nids:
        return 0.0
    vals = [frame.disp.get(n, (0.0, 0.0, 0.0))[dof] for n in nids]
    return float(np.mean(vals))


def _probe_relative_bulge_x(
    frame: FrameData,
    mesh: AssemblyMesh,
    cfg: SimulationConfig,
    driven_nids: Optional[Sequence[int]] = None,
) -> float:
    """Measure outward X bulge relative to instantaneous driven-lid X (or fixed body X).

    For non-fixed lid bodies, subtracts the instantaneous mean u_x of `N_DRIVEN` at the
    current frame so free-air lateral approach (`close_dx != 0`) before contact reports
    `0.0000 mm` bulge instead of a false `|close_dx|` offset, while equaling `u_x - close_dx`
    at seated peak and released equilibrium.
    """
    bname = cfg.bulge_probe_body
    if not bname or bname not in mesh.bodies:
        return 0.0
    nids = _select_body_nodes(mesh, bname, cfg.bulge_probe_box)
    if not nids:
        return 0.0
    bm = mesh.bodies[bname]
    if bm.role == "fixed":
        ref_ux = 0.0
    elif driven_nids:
        ref_ux = float(np.mean([frame.disp.get(n, (0.0, 0.0, 0.0))[0] for n in driven_nids]))
    else:
        ref_ux = 0.0
    vals = [frame.disp.get(n, (0.0, 0.0, 0.0))[0] - ref_ux for n in nids]
    return float(max(vals))


def _merge_worst_dir(
    dst: Dict[str, Dict[str, float]],
    src: Dict[str, Dict[str, float]],
) -> None:
    for bname, vals in src.items():
        if bname not in dst:
            dst[bname] = dict(vals)
        else:
            for k, v in vals.items():
                if isinstance(v, (int, float)) and v > dst[bname][k]:
                    dst[bname][k] = v


def run_simulation(
    cfg: SimulationConfig,
    keep_workdir: Optional[Path] = None,
    timeout_s: int = 180,
) -> SimulationResult:
    """Mesh, generate CalculiX .inp, execute ccx, and extract fail-closed engineering metrics."""
    t0 = time.perf_counter()
    if cfg.enforce_dfm_gate:
        dfm_report = evaluate_config_dfm_gate(cfg, enforce=True, skipped=False)
        if not dfm_report.passed:
            details = "; ".join(v.message for v in dfm_report.violations)
            raise ValueError(f"Pre-FEA DFM gate failed: {details}")
    layer_normal = validate_experiment_config(cfg)
    mesh = mesh_assembly(
        cfg.bodies,
        thickness_y=cfg.thickness_y,
        default_lc=cfg.default_lc,
        recombine_quads=True,
    )
    mesh_overlaps = verify_zero_mesh_overlap(mesh) if cfg.check_mesh_overlap else {}
    if cfg.check_mesh_overlap and mesh_overlaps:
        raise ValueError(f"Initial post-mesh body overlap detected: {mesh_overlaps}")

    inp_text, node_sets, mat_by_body, peel_monitors, step_roles, contact_diagnostics = build_ccx_deck(cfg, mesh)

    if keep_workdir is not None:
        wdir = Path(keep_workdir).resolve()
        wdir.mkdir(parents=True, exist_ok=True)
        temp_ctx = None
    else:
        temp_ctx = tempfile.TemporaryDirectory(prefix="fold60_fea_")
        wdir = Path(temp_ctx.name)

    try:
        (wdir / "job.inp").write_text(inp_text, encoding="utf-8")

        env = os.environ.copy()
        env.setdefault("OMP_NUM_THREADS", "4")
        timed_out = False
        try:
            # Pass relative job name '-i job' with cwd=wdir so relative --keep-workdir works!
            proc = subprocess.run(
                ["ccx", "-i", "job"],
                cwd=str(wdir),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            returncode = proc.returncode
            stdout_all = proc.stdout + "\n" + proc.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            returncode = -1
            out_s = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err_s = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            stdout_all = f"{out_s}\n{err_s}\nTIMEOUT after {timeout_s}s"

        tail = "\n".join(stdout_all.splitlines()[-40:])
        raw_frames = parse_frd(wdir / "job.frd")
        accepted_sta = parse_sta_accepted_increments(wdir / "job.sta")
        sta_completed = {
            sid: max(st for _tt, st in incs.values())
            for sid, incs in accepted_sta.items()
            if incs
        }
        # High-1 fix: Strictly filter .frd frames to converged .sta increments with finite data!
        frames, rejected_frames = filter_accepted_frames(raw_frames, accepted_sta)

        step_frames: Dict[int, List[FrameData]] = {}
        for fr in frames:
            step_frames.setdefault(fr.step, []).append(fr)

        # Fail-closed convergence verification:
        # Requires ccx returncode == 0, not timed_out, every scheduled step >= 0.999 * step_time
        # in .sta, AND complete finite DISP/FORC/STRESS .frd blocks for every scheduled step!
        step_completion_status: Dict[str, bool] = {}
        for role_name, sid in step_roles.items():
            t_req = 1.0 if role_name == "init" else cfg.step_time
            t_done = sta_completed.get(sid, -1.0)
            step_completion_status[role_name] = bool(t_done >= 0.999 * t_req)

        driven_nids = node_sets.get("N_DRIVEN", [])
        fixed_nids = node_sets.get("N_FIXED", [])
        frd_complete, frd_errors = validate_frd_completeness(
            step_frames,
            step_roles,
            mesh,
            driven_nids,
            fixed_nids,
            accepted_sta=accepted_sta,
            raw_frames=raw_frames,
        )

        converged = (
            (not timed_out)
            and (returncode == 0)
            and bool(step_roles)
            and all(step_completion_status.values())
            and frd_complete
        )

        f_scale = cfg.effective_width_mm / max(cfg.thickness_y, 1e-9)

        seated_ref = cfg.seated_dz_ref
        if seated_ref is None:
            for b in cfg.bodies:
                if b.role == "driven":
                    seated_ref = -b.initial_shift[1]
                    break
            if seated_ref is None:
                seated_ref = cfg.close_dz

        close_frames = step_frames.get(step_roles.get("close", -1), [])
        release_frames = step_frames.get(step_roles.get("release", -1), [])
        pulloff_frames = step_frames.get(step_roles.get("pulloff", -1), [])
        test_frames = step_frames.get(step_roles.get("test", -1), [])

        close_curve: List[Dict[str, float]] = []
        release_curve: List[Dict[str, float]] = []
        pulloff_curve: List[Dict[str, float]] = []
        test_curve: List[Dict[str, float]] = []

        t_init_offset = 1.0 if "init" in step_roles else 0.0

        for fr in close_frames:
            rf_z_driven = sum(fr.rf.get(n, (0.0, 0.0, 0.0))[2] for n in driven_nids)
            rf_z_fixed = sum(fr.rf.get(n, (0.0, 0.0, 0.0))[2] for n in fixed_nids)
            f_down = -rf_z_driven * f_scale
            uz_driven = (
                float(np.mean([fr.disp.get(n, (0.0, 0.0, 0.0))[2] for n in driven_nids]))
                if driven_nids
                else 0.0
            )
            dz_above_seated = uz_driven - seated_ref
            bulge_x = _probe_relative_bulge_x(fr, mesh, cfg, driven_nids)
            close_curve.append({
                "time": round(max(0.0, fr.time - t_init_offset), 4),
                "uz_mm": round(uz_driven, 4),
                "lid_gap_mm": round(dz_above_seated, 4),
                "force_down_N": round(f_down, 3),
                "force_shell_reaction_N": round(rf_z_fixed * f_scale, 3),
                "bulge_x_mm": round(bulge_x, 4),
            })

        for fr in release_frames:
            uz_driven = (
                float(np.mean([fr.disp.get(n, (0.0, 0.0, 0.0))[2] for n in driven_nids]))
                if driven_nids
                else 0.0
            )
            dz_above_seated = uz_driven - seated_ref
            bulge_x = _probe_relative_bulge_x(fr, mesh, cfg, driven_nids)
            release_curve.append({
                "time": round(max(0.0, fr.time - t_init_offset - cfg.step_time), 4),
                "uz_mm": round(uz_driven, 4),
                "lid_gap_mm": round(dz_above_seated, 4),
                "bulge_x_mm": round(bulge_x, 4),
            })

        # Displacement-controlled Step 3 pull-off curve: measure true upward RF_z on N_DRIVEN!
        eq_uz = release_curve[-1]["uz_mm"] if release_curve else (close_curve[-1]["uz_mm"] if close_curve else 0.0)
        for fr in pulloff_frames:
            # Upward pull force applied TO driven lid by user = +sum(RF_z on N_DRIVEN) * f_scale
            rf_z_driven = sum(fr.rf.get(n, (0.0, 0.0, 0.0))[2] for n in driven_nids)
            f_up = rf_z_driven * f_scale
            uz_driven = (
                float(np.mean([fr.disp.get(n, (0.0, 0.0, 0.0))[2] for n in driven_nids]))
                if driven_nids
                else 0.0
            )
            lift_mm = uz_driven - eq_uz
            bulge_x = _probe_relative_bulge_x(fr, mesh, cfg, driven_nids)
            pulloff_curve.append({
                "time": round(max(0.0, fr.time - t_init_offset - 2.0 * cfg.step_time), 4),
                "force_up_N": round(f_up, 3),
                "lift_mm": round(lift_mm, 4),
                "lid_gap_mm": round(uz_driven - seated_ref, 4),
                "bulge_x_mm": round(bulge_x, 4),
            })

        pulloff_force_N = max((pt["force_up_N"] for pt in pulloff_curve), default=0.0)
        pulloff_force_N = max(0.0, pulloff_force_N)
        pulloff_disengaged = _is_pulloff_disengaged(
            pulloff_curve,
            pulloff_force_N,
            step_completion_status.get("pulloff", False),
            converged,
        )

        # Peel / shear mode curve
        peak_test_force_N = 0.0
        if cfg.mode in ("peel", "shear"):
            dof = 2 if cfg.mode == "peel" else 0
            for fr in test_frames:
                rf_d = sum(fr.rf.get(n, (0.0, 0.0, 0.0))[dof] for n in driven_nids) * f_scale
                u_d = (
                    float(np.mean([fr.disp.get(n, (0.0, 0.0, 0.0))[dof] for n in driven_nids]))
                    if driven_nids
                    else 0.0
                )
                pg = _compute_peel_gaps(fr, mesh, peel_monitors)
                test_curve.append({
                    "time": round(max(0.0, fr.time - t_init_offset), 4),
                    "disp_mm": round(u_d, 4),
                    "force_N": round(rf_d, 3),
                    "max_peel_gap_mm": round(max(pg.values(), default=0.0), 4),
                })
            peak_test_force_N = max((abs(pt["force_N"]) for pt in test_curve), default=0.0)

        peak_insert_N = max((pt["force_down_N"] for pt in close_curve), default=0.0)
        snap_over_pts = [pt for pt in close_curve if pt["lid_gap_mm"] > 0.60]
        snap_over_force_N = max((pt["force_down_N"] for pt in snap_over_pts), default=peak_insert_N)
        peak_bulge_close_mm = max((pt["bulge_x_mm"] for pt in close_curve), default=0.0)
        peak_bulge_idx = (
            int(np.argmax([pt["bulge_x_mm"] for pt in close_curve])) if close_curve else -1
        )

        if cfg.mode == "snap_cycle":
            eq_frame = release_frames[-1] if (converged and release_frames) else None
            peak_frame = close_frames[peak_bulge_idx] if (close_frames and peak_bulge_idx >= 0) else eq_frame
        else:
            peak_t_idx = int(np.argmax([abs(pt["force_N"]) for pt in test_curve])) if test_curve else -1
            peak_frame = test_frames[peak_t_idx] if (test_frames and peak_t_idx >= 0) else (test_frames[-1] if test_frames else None)
            eq_frame = test_frames[-1] if (converged and test_frames) else None

        # Per-stage directional stresses & peel gaps (C3 fix: includes Step 3 pull-off!)
        stage_frame_map = {
            "close": close_frames,
            "release": release_frames,
            "pulloff": pulloff_frames,
            "test": test_frames,
        }
        directional_by_stage: Dict[str, Dict[str, Dict[str, float]]] = {}
        worst_dir_all: Dict[str, Dict[str, float]] = {}
        worst_peel: Dict[str, float] = {}

        for stage_name, s_list in stage_frame_map.items():
            if not s_list:
                continue
            st_worst: Dict[str, Dict[str, float]] = {}
            for fr in s_list:
                dm = _compute_directional_metrics(fr, mesh, mat_by_body, layer_normal)
                _merge_worst_dir(st_worst, dm)
                _merge_worst_dir(worst_dir_all, dm)
                # Track closing/release/test peel gaps (avoid counting intentional full-opening pulloff as seated peel)
                if stage_name != "pulloff":
                    pg = _compute_peel_gaps(fr, mesh, peel_monitors)
                    for k, v in pg.items():
                        if v > worst_peel.get(k, 0.0):
                            worst_peel[k] = v
            directional_by_stage[stage_name] = st_worst

        eq_dir = (
            _compute_directional_metrics(eq_frame, mesh, mat_by_body, layer_normal)
            if eq_frame
            else {}
        )
        eq_peel = _compute_peel_gaps(eq_frame, mesh, peel_monitors) if eq_frame else {}

        # Equilibrium bulge & lid gap (only meaningful for converged snap_cycle)
        eq_bulge_mm = release_curve[-1]["bulge_x_mm"] if release_curve else 0.0
        eq_lid_gap_mm = release_curve[-1]["lid_gap_mm"] if release_curve else 0.0
        if cfg.mode == "snap_cycle" and cfg.gap_probe_body and eq_frame is not None:
            gap_uz = _probe_mean_disp(eq_frame, mesh, cfg.gap_probe_body, cfg.gap_probe_box, 2)
            eq_lid_gap_mm = gap_uz - seated_ref

        # Fail closed: never emit a pass verdict when converged=False!
        snapped_cleanly = (
            bool(abs(eq_bulge_mm) < 0.20 and abs(eq_lid_gap_mm) < 0.30)
            if (cfg.mode == "snap_cycle" and converged and step_completion_status.get("release", False))
            else None
        )

        rigid_bodies = [
            b for b, m in mat_by_body.items() if isinstance(m, OrthotropicPlasticMaterial)
        ]
        max_petg_util_xy = max((worst_dir_all[b]["max_util_xy"] for b in rigid_bodies if b in worst_dir_all), default=0.0)
        max_petg_util_z = max(
            (worst_dir_all[b]["max_util_z_interlayer"] for b in rigid_bodies if b in worst_dir_all),
            default=0.0,
        )
        max_petg_peeq = max((worst_dir_all[b]["max_peeq"] for b in rigid_bodies if b in worst_dir_all), default=0.0)
        max_petg_vm = max((worst_dir_all[b]["max_von_mises_mpa"] for b in rigid_bodies if b in worst_dir_all), default=0.0)

        resolved_materials: Dict[str, Dict[str, object]] = {}
        for bname, mat in mat_by_body.items():
            if isinstance(mat, HyperelasticMaterial):
                resolved_materials[bname] = {
                    "material": mat.name,
                    "model": mat.model,
                    "c10": round(mat.c10, 6),
                    "d1": round(mat.d1, 6),
                    "small_strain_modulus_mpa": round(mat.small_strain_modulus, 4),
                    "poisson_ratio": round(mat.poisson_ratio, 5),
                }
            else:
                resolved_materials[bname] = {
                    "material": mat.name,
                    "e_xy": round(mat.e_xy, 3),
                    "e_z": round(mat.e_z, 3),
                }
        resolved_contacts = [
            {
                "label": d.get("label"),
                "slave_body": d.get("slave_body"),
                "master_body": d.get("master_body"),
                "interaction": d.get("interaction"),
                "mu": d.get("mu"),
            }
            for d in contact_diagnostics
        ]

        metrics: Dict[str, object] = {
            "name": cfg.name,
            "mode": cfg.mode,
            "converged": converged,
            "returncode": returncode,
            "timed_out": timed_out,
            "step_roles": step_roles,
            "step_completed": step_completion_status,
            "sta_step_times": {str(k): round(v, 5) for k, v in sta_completed.items()},
            "rejected_unconverged_frames": rejected_frames,
            "frd_validation_errors": frd_errors,
            "contact_diagnostics": contact_diagnostics,
            "resolved_materials": resolved_materials,
            "resolved_contacts": resolved_contacts,
            "build_layer_normal": [round(v, 6) for v in layer_normal],
            "runtime_s": round(time.perf_counter() - t0, 2),
            "node_count": len(mesh.nodes),
            "element_count": sum(len(b.hex_elems) + len(b.wedge_elems) for b in mesh.bodies.values()),
            "step_frame_counts": {str(k): len(v) for k, v in step_frames.items()},
            "effective_width_mm": cfg.effective_width_mm,
            "max_petg_von_mises_mpa": round(max_petg_vm, 2),
            "max_petg_util_xy": round(max_petg_util_xy, 3),
            "max_petg_util_z_interlayer": round(max_petg_util_z, 3),
            "max_petg_peeq": round(max_petg_peeq, 5),
            "max_tpu_peel_gap_mm": round(max(worst_peel.values(), default=0.0), 4),
            "equilibrium_tpu_peel_gap_mm": round(max(eq_peel.values(), default=0.0), 4),
            "peel_gaps_peak_mm": worst_peel,
            "peel_gaps_equilibrium_mm": eq_peel,
            "directional_peak_by_body": worst_dir_all,
            "directional_by_stage": directional_by_stage,
            "directional_equilibrium_by_body": eq_dir,
            "peak_frame_index": (
                frames.index(peak_frame) if (peak_frame is not None and peak_frame in frames) else -1
            ),
            "equilibrium_frame_index": (
                frames.index(eq_frame) if (converged and eq_frame is not None and eq_frame in frames) else -1
            ),
        }

        if cfg.mode == "snap_cycle":
            metrics.update({
                "snap_over_force_N": round(snap_over_force_N, 3),
                "peak_insertion_force_N": round(peak_insert_N, 3),
                "retention_pulloff_force_N": round(pulloff_force_N, 3),
                "pulloff_disengaged": pulloff_disengaged,
                "peak_closing_bulge_mm": round(peak_bulge_close_mm, 4),
                "equilibrium_bulge_mm": round(eq_bulge_mm, 4),
                "equilibrium_lid_gap_mm": round(eq_lid_gap_mm, 4),
                "snapped_cleanly": snapped_cleanly,
                "close_curve": close_curve,
                "release_curve": release_curve,
                "pulloff_curve": pulloff_curve,
            })
        else:
            metrics.update({
                "peak_test_force_N": round(peak_test_force_N, 3),
                "test_curve": test_curve,
            })

        return SimulationResult(
            name=cfg.name,
            converged=converged,
            runtime_s=round(time.perf_counter() - t0, 2),
            mesh=mesh,
            frames=frames,
            metrics=metrics,
            ccx_stdout_tail=tail,
            work_dir=str(wdir) if keep_workdir is not None else None,
        )
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()
