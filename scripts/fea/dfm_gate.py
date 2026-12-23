"""Fail-closed pre-FEA actual-bed-orientation overhang & TPU substance DFM gate.

Inspects 2D section polygons BEFORE launching Gmsh / CalculiX so unprintable
overhangs (such as v5b+'s 61.5 deg upside-down TPU barb overhang), floating
islands, and fragile sub-perimeter TPU slivers (< 1.8 mm structural width,
< 0.75 mm vertical crest, or < 1.0 mm knife-edge tip) fail closed immediately
without burning solver time.

Pure Python stdlib (zero Gmsh / NumPy / Shapely dependency) so non-Nix host
Python environments can always import and verify DFM rules directly.
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .materials import is_tpu_material

# Fail-closed FDM printability limits (fold60-invariants.md §2 & §4)
MAX_TPU_OVERHANG_DEG = 40.0
MAX_RIGID_OVERHANG_DEG = 45.0
MIN_TPU_STRUCTURAL_WIDTH_MM = 1.80
MIN_TPU_VERTICAL_CREST_MM = 0.75
MIN_TPU_TIP_WIDTH_MM = 1.00

BED_CONTACT_TOL_MM = 0.02
SUPPORT_PROBE_MM = 0.03
UNSUPPORTED_SPAN_TOL_MM = 0.02
MIN_SEGMENT_LEN_MM = 1e-3
OVERHANG_EPS_DEG = 1e-4

# Substance probe constants (H1):
# - END_TAPER_MAX_H_MM: brief chamfer/dome nose zone where a >=1.80 mm chunky body
#   smoothly tapers to its apex (0.50 mm covers R=1.10 semicircular domes at 0.466 mm,
#   38 deg chamfers at 0.40 mm, and 10 deg sloped tops at 0.123 mm).
# - CREST_SETBACK_MM: small inward setback from each local lateral protrusion apex
#   (0.06 mm handles 3 deg drafted and filleted chunky nubs while catching 0.28 mm barbs).
# - TIP_SETBACK_MM: 1-layer (0.20 mm) inward setback from each local distal apex
#   (passes R=1.10 domed noses and 10 deg sloped tops while catching knife-edge tips).
END_TAPER_MAX_H_MM = 0.50
CREST_SETBACK_MM = 0.06
TIP_SETBACK_MM = 0.20

VALID_PRINT_UP_DIRS = ("+Z", "-Z")
VALID_BODY_KINDS = ("auto", "snap", "latch", "catch", "membrane", "bellows", "rigid", "interlock", "general")
MEMBRANE_KINDS = ("membrane", "bellows")
SNAP_KINDS = ("snap", "latch", "catch")

Point2D = Tuple[float, float]
Ring2D = List[Point2D]


@dataclass(frozen=True)
class BedPolygon:
    """2D polygon normalized in print-bed coordinates (CCW exterior, CW holes)."""

    exterior: Ring2D
    holes: List[Ring2D] = field(default_factory=list)


@dataclass(frozen=True)
class OverhangSegment:
    """Single unsupported downward-facing boundary segment in actual print-bed orientation."""

    p0_world: Point2D
    p1_world: Point2D
    p0_bed: Point2D
    p1_bed: Point2D
    length_mm: float
    overhang_deg: float
    ring_kind: str  # "exterior" or "hole"
    supported_by: str  # "none", "build_plate", "sibling_body"


@dataclass(frozen=True)
class DfmViolation:
    """Single fail-closed DFM gate violation."""

    body: str
    code: str
    message: str
    measured: float
    limit: float
    unit: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class BodyDfmReport:
    """Structured pre-FEA DFM inspection report for a single 2D section body."""

    name: str
    material: str
    material_class: str  # "TPU" or "RIGID"
    print_up_dir: str
    dfm_body_kind: str
    passed: bool
    overhang_limit_deg: float
    hrm_override_applied: bool
    max_unsupported_overhang_deg: float
    unsupported_overhang_count: int
    worst_overhang_segment: Optional[OverhangSegment]
    substance_checked: bool
    substance_status: str
    max_width_mm: float
    core_width_p75_mm: float
    min_structural_width_mm: float
    max_height_z_mm: float
    lateral_crest_mm: Optional[float]
    effective_crest_mm: float
    tip_width_mm: float
    floating_island_count: int = 0
    violations: List[DfmViolation] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "material": self.material,
            "material_class": self.material_class,
            "print_up_dir": self.print_up_dir,
            "dfm_body_kind": self.dfm_body_kind,
            "passed": self.passed,
            "overhang_limit_deg": round(self.overhang_limit_deg, 3),
            "hrm_override_applied": self.hrm_override_applied,
            "max_unsupported_overhang_deg": round(self.max_unsupported_overhang_deg, 3),
            "unsupported_overhang_count": self.unsupported_overhang_count,
            "worst_overhang_segment": (
                {
                    "p0_world": [round(self.worst_overhang_segment.p0_world[0], 4), round(self.worst_overhang_segment.p0_world[1], 4)],
                    "p1_world": [round(self.worst_overhang_segment.p1_world[0], 4), round(self.worst_overhang_segment.p1_world[1], 4)],
                    "p0_bed": [round(self.worst_overhang_segment.p0_bed[0], 4), round(self.worst_overhang_segment.p0_bed[1], 4)],
                    "p1_bed": [round(self.worst_overhang_segment.p1_bed[0], 4), round(self.worst_overhang_segment.p1_bed[1], 4)],
                    "length_mm": round(self.worst_overhang_segment.length_mm, 4),
                    "overhang_deg": round(self.worst_overhang_segment.overhang_deg, 3),
                    "ring_kind": self.worst_overhang_segment.ring_kind,
                    "supported_by": self.worst_overhang_segment.supported_by,
                }
                if self.worst_overhang_segment is not None
                else None
            ),
            "substance_checked": self.substance_checked,
            "substance_status": self.substance_status,
            "max_width_mm": round(self.max_width_mm, 4),
            "core_width_p75_mm": round(self.core_width_p75_mm, 4),
            "min_structural_width_mm": round(self.min_structural_width_mm, 4),
            "max_height_z_mm": round(self.max_height_z_mm, 4),
            "lateral_crest_mm": round(self.lateral_crest_mm, 4) if self.lateral_crest_mm is not None else None,
            "effective_crest_mm": round(self.effective_crest_mm, 4),
            "tip_width_mm": round(self.tip_width_mm, 4),
            "floating_island_count": self.floating_island_count,
            "violations": [asdict(v) for v in self.violations],
        }


@dataclass
class DfmGateReport:
    """Aggregate pre-FEA DFM gate report across all bodies in a simulation config."""

    passed: bool
    enforced: bool
    skipped: bool
    bodies: List[BodyDfmReport]
    violations: List[DfmViolation]
    summary: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "enforced": self.enforced,
            "skipped": self.skipped,
            "violation_count": len(self.violations),
            "summary": self.summary,
            "violations": [asdict(v) for v in self.violations],
            "bodies": [b.to_dict() for b in self.bodies],
        }


def _clean_ring_pts(pts: Sequence[Point2D], tol: float = 1e-6) -> Ring2D:
    ring: Ring2D = [(float(x), float(z)) for x, z in pts]
    if len(ring) >= 2 and math.hypot(ring[0][0] - ring[-1][0], ring[0][1] - ring[-1][1]) < tol:
        ring = ring[:-1]
    out: Ring2D = []
    for p in ring:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) >= tol:
            out.append(p)
    if len(out) >= 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < tol:
        out.pop()
    return out


def _signed_area(ring: Sequence[Point2D]) -> float:
    area = 0.0
    n = len(ring)
    for i in range(n):
        x1, z1 = ring[i]
        x2, z2 = ring[(i + 1) % n]
        area += x1 * z2 - x2 * z1
    return 0.5 * area


def _normalize_print_up_dir(print_up_dir: str) -> str:
    val = str(print_up_dir).strip().upper()
    if val in ("+Z", "Z", "+"):
        return "+Z"
    if val in ("-Z", "-"):
        return "-Z"
    raise ValueError(f"print_up_dir must be '+Z' or '-Z', got '{print_up_dir}'")


def _normalize_body_kind(kind: str) -> str:
    val = str(kind).strip().lower()
    if val not in VALID_BODY_KINDS:
        raise ValueError(f"dfm_body_kind must be one of {VALID_BODY_KINDS}, got '{kind}'")
    return val


def _extract_raw_polygons(polygons: Sequence[Any]) -> List[Tuple[Ring2D, List[Ring2D]]]:
    """Accept PolygonSpec objects or dicts {'exterior': ..., 'holes': ...}."""
    out: List[Tuple[Ring2D, List[Ring2D]]] = []
    for ps in polygons:
        if isinstance(ps, dict):
            ext = _clean_ring_pts(ps["exterior"])
            holes = [_clean_ring_pts(h) for h in ps.get("holes", [])]
        else:
            ext = _clean_ring_pts(ps.exterior)
            holes = [_clean_ring_pts(h) for h in getattr(ps, "holes", [])]
        if len(ext) >= 3:
            out.append((ext, [h for h in holes if len(h) >= 3]))
    return out


def _to_bed_polygons(
    raw_polys: Sequence[Tuple[Ring2D, List[Ring2D]]],
    print_up_dir: str,
) -> List[BedPolygon]:
    """Map world (x, z) polygons into unshifted bed coordinates (x, s*z) with canonical winding."""
    s = 1.0 if print_up_dir == "+Z" else -1.0
    bed_polys: List[BedPolygon] = []
    for ext, holes in raw_polys:
        b_ext = [(x, s * z) for x, z in ext]
        if _signed_area(b_ext) < 0.0:
            b_ext = list(reversed(b_ext))
        b_holes: List[Ring2D] = []
        for h in holes:
            bh = [(x, s * z) for x, z in h]
            if _signed_area(bh) > 0.0:
                bh = list(reversed(bh))
            b_holes.append(bh)
        bed_polys.append(BedPolygon(exterior=b_ext, holes=b_holes))
    return bed_polys


def _bed_to_world_pt(pt: Point2D, print_up_dir: str) -> Point2D:
    return (pt[0], pt[1] if print_up_dir == "+Z" else -pt[1])


def _point_in_ring(x: float, z: float, ring: Sequence[Point2D]) -> bool:
    """Standard ray-casting point-in-polygon test (True inside or on boundary within 1e-7)."""
    inside = False
    n = len(ring)
    for i in range(n):
        x0, z0 = ring[i]
        x1, z1 = ring[(i + 1) % n]
        dx, dz = x1 - x0, z1 - z0
        l2 = dx * dx + dz * dz
        if l2 > 1e-18:
            t = max(0.0, min(1.0, ((x - x0) * dx + (z - z0) * dz) / l2))
            if math.hypot(x - (x0 + t * dx), z - (z0 + t * dz)) <= 1e-7:
                return True
        if (z0 > z) != (z1 > z):
            x_int = x0 + (z - z0) * (x1 - x0) / (z1 - z0)
            if x < x_int:
                inside = not inside
    return inside


def _point_in_bed_polygons(x: float, z: float, polys: Sequence[BedPolygon]) -> bool:
    for p in polys:
        if _point_in_ring(x, z, p.exterior):
            if not any(_point_in_ring(x, z, h) for h in p.holes):
                return True
    return False


def _merge_1d_intervals(intervals: Sequence[Tuple[float, float]], tol: float = 1e-7) -> List[Tuple[float, float]]:
    valid = sorted((a, b) for a, b in intervals if b - a > 1e-12)
    if not valid:
        return []
    merged: List[Tuple[float, float]] = [valid[0]]
    for a, b in valid[1:]:
        pa, pb = merged[-1]
        if a <= pb + tol:
            merged[-1] = (pa, max(pb, b))
        else:
            merged.append((a, b))
    return merged


def _horizontal_intervals(polys: Sequence[BedPolygon], z_val: float) -> List[Tuple[float, float]]:
    """Return sorted solid X intervals [(x0, x1), ...] intersecting horizontal line Z = z_val."""
    xs: List[float] = []
    for p in polys:
        rings = [p.exterior] + list(p.holes)
        for ring in rings:
            n = len(ring)
            for i in range(n):
                x0, z0 = ring[i]
                x1, z1 = ring[(i + 1) % n]
                if (z0 <= z_val < z1) or (z1 <= z_val < z0):
                    x_int = x0 + (z_val - z0) * (x1 - x0) / (z1 - z0)
                    xs.append(x_int)
    xs.sort()
    raw = [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2) if xs[i + 1] - xs[i] > 1e-9]
    return _merge_1d_intervals(raw, tol=1e-7)


def _vertical_intervals(polys: Sequence[BedPolygon], x_val: float) -> List[Tuple[float, float]]:
    """Return sorted solid Z intervals [(z0, z1), ...] intersecting vertical line X = x_val."""
    zs: List[float] = []
    for p in polys:
        rings = [p.exterior] + list(p.holes)
        for ring in rings:
            n = len(ring)
            for i in range(n):
                x0, z0 = ring[i]
                x1, z1 = ring[(i + 1) % n]
                if (x0 <= x_val < x1) or (x1 <= x_val < x0):
                    z_int = z0 + (x_val - x0) * (z1 - z0) / (x1 - x0)
                    zs.append(z_int)
    zs.sort()
    raw = [(zs[i], zs[i + 1]) for i in range(0, len(zs) - 1, 2) if zs[i + 1] - zs[i] > 1e-9]
    return _merge_1d_intervals(raw, tol=1e-7)


def _weighted_quantile(values_weights: Sequence[Tuple[float, float]], q: float) -> float:
    """Compute exact weighted quantile q in [0, 1] over piecewise-constant intervals."""
    if not values_weights:
        return 0.0
    ordered = sorted(values_weights, key=lambda vw: vw[0])
    total_w = sum(w for _, w in ordered)
    if total_w <= 0.0:
        return ordered[-1][0]
    target = q * total_w
    acc = 0.0
    for val, w in ordered:
        acc += w
        if acc >= target:
            return val
    return ordered[-1][0]


def _exact_unsupported_subsegments(
    b0: Point2D,
    b1: Point2D,
    z_plate: float,
    siblings: Sequence[BedPolygon],
) -> List[Tuple[float, float]]:
    """Return exact uncovered parameter intervals [(t0, t1), ...] in [0, 1] along b0 -> b1.

    Clips the downward-offset segment Q(t) = b0 + t*(b1 - b0) - (0, SUPPORT_PROBE_MM)
    analytically against every edge of every sibling polygon and the build-plate plane
    so narrow midspan air gaps, slots, and unsupported ends are never missed by discrete
    probe sampling. Does NOT discard short chords per-edge; contiguous unsupported runs
    are merged across shared vertices before applying `UNSUPPORTED_SPAN_TOL_MM`.
    """
    dx = b1[0] - b0[0]
    dz = b1[1] - b0[1]
    seg_len = math.hypot(dx, dz)
    if seg_len < 1e-9:
        return []

    covered: List[Tuple[float, float]] = []

    # 1. Exact build-plate support interval: z0 + t*dz <= z_plate + BED_CONTACT_TOL_MM
    z_lim = z_plate + BED_CONTACT_TOL_MM
    if abs(dz) < 1e-12:
        if b0[1] <= z_lim:
            covered.append((0.0, 1.0))
    else:
        t_cut = (z_lim - b0[1]) / dz
        if dz > 0.0:
            if t_cut > 0.0:
                covered.append((0.0, min(1.0, t_cut)))
        else:
            if t_cut < 1.0:
                covered.append((max(0.0, t_cut), 1.0))

    # 2. Exact analytical clipping of downward-offset segment Q(t) against sibling polygons
    if siblings:
        q0x, q0z = b0[0], b0[1] - SUPPORT_PROBE_MM
        l2 = dx * dx + dz * dz
        for sib in siblings:
            ts: List[float] = [0.0, 1.0]
            for ring in ([sib.exterior] + list(sib.holes)):
                n = len(ring)
                for i in range(n):
                    ax, az = ring[i]
                    cx, cz = ring[(i + 1) % n]
                    ex, ez = cx - ax, cz - az
                    denom = dx * ez - dz * ex
                    if abs(denom) > 1e-12:
                        rx, rz = ax - q0x, az - q0z
                        t = (rx * ez - rz * ex) / denom
                        u = (rx * dz - rz * dx) / denom
                        if -1e-9 <= u <= 1.0 + 1e-9 and 0.0 < t < 1.0:
                            ts.append(t)
                    else:
                        # Collinear / parallel edge: project endpoints if within boundary tolerance
                        dist_perp = abs((ax - q0x) * dz - (az - q0z) * dx) / seg_len
                        if dist_perp <= 1e-6:
                            for px, pz in ((ax, az), (cx, cz)):
                                t_proj = ((px - q0x) * dx + (pz - q0z) * dz) / l2
                                if 0.0 < t_proj < 1.0:
                                    ts.append(t_proj)
            ts.sort()
            uniq_ts: List[float] = [ts[0]]
            for tv in ts[1:]:
                if tv - uniq_ts[-1] > 1e-9:
                    uniq_ts.append(tv)
            for k in range(len(uniq_ts) - 1):
                ta, tb = uniq_ts[k], uniq_ts[k + 1]
                tm = 0.5 * (ta + tb)
                if _point_in_bed_polygons(q0x + tm * dx, q0z + tm * dz, [sib]):
                    covered.append((ta, tb))

    merged_cov = _merge_1d_intervals(covered, tol=max(1e-7, 1e-6 / seg_len))
    uncovered: List[Tuple[float, float]] = []
    cur = 0.0
    for ca, cb in merged_cov:
        if ca > cur + 1e-9:
            uncovered.append((cur, min(1.0, ca)))
        cur = max(cur, cb)
    if cur < 1.0 - 1e-9:
        uncovered.append((cur, 1.0))

    # Keep all non-degenerate uncovered spans; contiguous spans are merged before applying UNSUPPORTED_SPAN_TOL_MM.
    return [(ta, tb) for ta, tb in uncovered if (tb - ta) * seg_len > 1e-7]


def _merge_contiguous_overhang_runs(
    raw_segs: Sequence[OverhangSegment],
    up_dir: str,
    join_tol: float = 1e-5,
) -> List[OverhangSegment]:
    """Merge contiguous unsupported overhang subsegments sharing endpoints into connected runs,
    then discard only runs whose total merged length is `<= UNSUPPORTED_SPAN_TOL_MM`.

    Preserves the worst overhang angle in each merged run so finely tessellated fillets
    (e.g. $fn=128 R=0.40 mm) and subdivided edges are never erased by per-chord filtering.
    """
    if not raw_segs:
        return []
    runs: List[List[OverhangSegment]] = [[raw_segs[0]]]
    for seg in raw_segs[1:]:
        prev = runs[-1][-1]
        if math.hypot(seg.p0_bed[0] - prev.p1_bed[0], seg.p0_bed[1] - prev.p1_bed[1]) <= join_tol:
            runs[-1].append(seg)
        else:
            runs.append([seg])

    # Handle closed-ring wrap-around if last run connects back to first run
    if len(runs) > 1:
        last_end = runs[-1][-1].p1_bed
        first_start = runs[0][0].p0_bed
        if math.hypot(last_end[0] - first_start[0], last_end[1] - first_start[1]) <= join_tol:
            runs[0] = runs[-1] + runs[0]
            runs.pop()

    merged: List[OverhangSegment] = []
    for run in runs:
        run_len = sum(s.length_mm for s in run)
        if run_len <= UNSUPPORTED_SPAN_TOL_MM:
            continue
        worst = max(run, key=lambda s: (s.overhang_deg, s.length_mm))
        p0_bed = run[0].p0_bed
        p1_bed = run[-1].p1_bed
        merged.append(
            OverhangSegment(
                p0_world=_bed_to_world_pt(p0_bed, up_dir),
                p1_world=_bed_to_world_pt(p1_bed, up_dir),
                p0_bed=p0_bed,
                p1_bed=p1_bed,
                length_mm=run_len,
                overhang_deg=worst.overhang_deg,
                ring_kind=run[0].ring_kind,
                supported_by="none",
            )
        )
    return merged


def _island_rests_on(
    island: BedPolygon,
    supporters: Sequence[BedPolygon],
) -> bool:
    """Return True if the lowest boundary of `island` rests directly on any polygon in `supporters`."""
    if not supporters or not island.exterior:
        return False
    z_min_p = min(pt[1] for pt in island.exterior)
    probe_pts: List[Point2D] = []
    ring = island.exterior
    n = len(ring)
    for i in range(n):
        p0 = ring[i]
        p1 = ring[(i + 1) % n]
        if p0[1] <= z_min_p + BED_CONTACT_TOL_MM:
            probe_pts.append(p0)
        if p0[1] <= z_min_p + BED_CONTACT_TOL_MM and p1[1] <= z_min_p + BED_CONTACT_TOL_MM:
            seg_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            n_sub = max(1, min(8, int(math.ceil(seg_len / 0.5))))
            for k in range(n_sub):
                t = (k + 0.5) / n_sub
                probe_pts.append((p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1])))
    for px, pz in probe_pts:
        if _point_in_bed_polygons(px, pz - SUPPORT_PROBE_MM, supporters):
            return True
    return False


def _find_floating_islands(
    body_polys: Sequence[BedPolygon],
    z_plate: float,
    siblings: Sequence[BedPolygon],
) -> List[Tuple[int, float]]:
    """Return list of (poly_index, lift_above_plate_mm) for every ungrounded floating island.

    Uses transitive BFS grounding across the entire print plate (`siblings` + `body_polys`):
    an island is grounded iff its lowest point rests on `z_plate` OR rests directly on an
    already-grounded polygon in the same print plate.
    """
    if not body_polys:
        return []
    # Combine sibling polygons and this body's polygons into one plate island list
    all_islands: List[BedPolygon] = list(siblings) + list(body_polys)
    n_sib = len(siblings)
    n_tot = len(all_islands)

    grounded = [False] * n_tot
    queue: deque[int] = deque()
    for idx, poly in enumerate(all_islands):
        if not poly.exterior:
            continue
        z_lo = min(pt[1] for pt in poly.exterior)
        if z_lo <= z_plate + BED_CONTACT_TOL_MM:
            grounded[idx] = True
            queue.append(idx)

    while queue:
        src = queue.popleft()
        sup_poly = [all_islands[src]]
        for dst in range(n_tot):
            if grounded[dst]:
                continue
            if _island_rests_on(all_islands[dst], sup_poly):
                grounded[dst] = True
                queue.append(dst)

    floating: List[Tuple[int, float]] = []
    for local_idx, poly in enumerate(body_polys):
        if not poly.exterior:
            continue
        if not grounded[n_sib + local_idx]:
            z_lo = min(pt[1] for pt in poly.exterior)
            floating.append((local_idx, max(0.0, z_lo - z_plate)))
    return floating


def _analyze_polygon_branch_widths(
    poly: BedPolygon,
    min_width_mm: float,
) -> Tuple[float, float, List[Tuple[float, float]], Optional[Dict[str, Any]]]:
    """Analyze every solid branch interval along Z for a single connected BedPolygon.

    Returns:
      - max_width_p: widest single solid interval anywhere in `poly`
      - min_structural_width_p: minimum non-exempt branch width (or max_width_p if all valid)
      - width_samples: [(w, dz), ...] for aggregate p75 diagnostic
      - worst_violation_info: dict describing worst sustained thin tongue, pinched neck,
        parallel tine, or thin polygon (None if all structural branches >= min_width_mm)
    """
    if not poly.exterior:
        return (0.0, 0.0, [], None)

    zs_all = [pt[1] for pt in poly.exterior]
    z_min_p, z_max_p = min(zs_all), max(zs_all)
    poly_h = max(0.0, z_max_p - z_min_p)
    if poly_h < 1e-6:
        return (0.0, 0.0, [], {"reason": "degenerate_zero_height", "width_mm": 0.0})

    # Sample horizontal scanlines cleanly across all exact vertex Z intervals (no rounding drift)
    raw_zs = sorted(pt[1] for r in ([poly.exterior] + list(poly.holes)) for pt in r)
    z_events: List[float] = [raw_zs[0]]
    for zv in raw_zs[1:]:
        if zv - z_events[-1] > 1e-9:
            z_events.append(zv)
    slices: List[Tuple[float, float, float, List[Tuple[float, float]]]] = []  # (za, zb, zm, ivs)
    width_samples: List[Tuple[float, float]] = []
    max_width_p = 0.0

    for i in range(len(z_events) - 1):
        za, zb = z_events[i], z_events[i + 1]
        dz = zb - za
        if dz < 1e-9:
            continue
        n_sub = max(1, min(32, int(math.ceil(dz / 0.04))))
        sub_dz = dz / n_sub
        for k in range(n_sub):
            s0 = za + k * sub_dz
            s1 = s0 + sub_dz
            zm = 0.5 * (s0 + s1)
            ivs = _horizontal_intervals([poly], zm)
            if ivs:
                slices.append((s0, s1, zm, ivs))
                w_max_s = max(b - a for a, b in ivs)
                width_samples.append((w_max_s, sub_dz))
                if w_max_s > max_width_p:
                    max_width_p = w_max_s

    eps_z = min(1e-3, 0.005 * poly_h)
    for z_probe in (z_min_p + eps_z, z_max_p - eps_z):
        if z_min_p < z_probe < z_max_p:
            ivs = _horizontal_intervals([poly], z_probe)
            for a, b in ivs:
                if b - a > max_width_p:
                    max_width_p = b - a

    if max_width_p < min_width_mm - 1e-4:
        return (
            max_width_p,
            max_width_p,
            width_samples,
            {"reason": "thin_polygon", "width_mm": max_width_p, "span_z_mm": poly_h},
        )

    # Build connected branch graph across adjacent Z slices:
    # Two intervals (a1, b1) in slice s and (a2, b2) in slice s+1 connect if they overlap in X.
    # Node ID = (slice_idx, iv_idx)
    n_sl = len(slices)
    nodes_meta: Dict[Tuple[int, int], Tuple[float, float, float, float, float]] = {}
    # node -> (za, zb, a, b, width)
    adj_up: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    adj_dn: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}

    for si, (s0, s1, _zm, ivs) in enumerate(slices):
        for ii, (a, b) in enumerate(ivs):
            nid = (si, ii)
            nodes_meta[nid] = (s0, s1, a, b, b - a)
            adj_up[nid] = []
            adj_dn[nid] = []

    for si in range(n_sl - 1):
        ivs_lo = slices[si][3]
        ivs_hi = slices[si + 1][3]
        for i_lo, (a0, b0) in enumerate(ivs_lo):
            for i_hi, (a1, b1) in enumerate(ivs_hi):
                if min(b0, b1) > max(a0, a1) + 1e-6:
                    n_lo = (si, i_lo)
                    n_hi = (si + 1, i_hi)
                    adj_up[n_lo].append(n_hi)
                    adj_dn[n_hi].append(n_lo)

    # Partition narrow nodes (width < min_width_mm - 1e-4) into connected components
    narrow_nodes = {nid for nid, meta in nodes_meta.items() if meta[4] < min_width_mm - 1e-4}
    passing_widths = [meta[4] for nid, meta in nodes_meta.items() if nid not in narrow_nodes]
    min_passing_width_p = min(passing_widths) if passing_widths else max_width_p
    visited: set[Tuple[int, int]] = set()
    min_failing_width_p = float("inf")
    worst_info: Optional[Dict[str, Any]] = None

    # Helper to match horizontal intervals overlapping a reference X-span
    def _matching_width_at_z(z_val: float, ref_spans: Sequence[Tuple[float, float]]) -> Optional[float]:
        ivs = _horizontal_intervals([poly], z_val)
        matched = [
            b - a
            for a, b in ivs
            if any(min(b, rb) > max(a, ra) + 1e-7 for ra, rb in ref_spans)
        ]
        return max(matched) if matched else None

    for start in sorted(narrow_nodes):
        if start in visited:
            continue
        comp: List[Tuple[int, int]] = []
        q: deque[Tuple[int, int]] = deque([start])
        visited.add(start)
        while q:
            u = q.popleft()
            comp.append(u)
            for v in adj_up[u] + adj_dn[u]:
                if v in narrow_nodes and v not in visited:
                    visited.add(v)
                    q.append(v)

        comp_set = set(comp)
        z_lo = min(nodes_meta[u][0] for u in comp)
        z_hi = max(nodes_meta[u][1] for u in comp)
        span_z = z_hi - z_lo
        min_w_comp = min(nodes_meta[u][4] for u in comp)

        # Check which sides connect to wide (>= min_width_mm) solid trunk
        touches_wide_below = any(v not in comp_set for u in comp for v in adj_dn[u])
        touches_wide_above = any(v not in comp_set for u in comp for v in adj_up[u])

        # Determine if this narrow component is ONLY a brief, smooth chamfer/dome/slope end taper:
        # 1. Must NOT be a pinched neck (wide on both ends).
        # 2. Must attach to a wide trunk on one end (not narrow top-to-bottom).
        # 3. Height must be <= END_TAPER_MAX_H_MM (<= 0.50 mm).
        # 4. Must be width-continuous BOTH immediately inside the trunk-facing boundary AND
        #    across every internal Z-event step inside the narrow component (no abrupt steps!).
        exempt = False
        reason = "thin_branch"
        if touches_wide_below and touches_wide_above:
            reason = "pinched_neck"
        elif not touches_wide_below and not touches_wide_above:
            reason = "thin_polygon"
        elif span_z > END_TAPER_MAX_H_MM + 1e-4:
            reason = "thin_sustained_tongue"
        else:
            step_tol_mm = 0.05
            if touches_wide_below:
                z_trunk = z_lo
                d_in = 1.0
                boundary_nodes = [u for u in comp if any(v not in comp_set for v in adj_dn[u])]
            else:
                z_trunk = z_hi
                d_in = -1.0
                boundary_nodes = [u for u in comp if any(v not in comp_set for v in adj_up[u])]

            # Probe immediately on BOTH sides of the trunk-facing boundary z_trunk (NOT at slice
            # midpoints!) so float32 STL Z-jitter (1e-6..1e-3 mm) and gentle 1..15 deg monotonic
            # slopes/bevels show ~0.000 mm width jump (PASS), while abrupt stepped tongues/tines
            # (e.g. 4.0 -> 1.70 or 1.78 -> 1.10) show a > 0.05 mm discontinuity jump (FAIL)!
            if touches_wide_below:
                trunk_adj_nodes = [v for u in boundary_nodes for v in adj_dn[u] if v not in comp_set]
            else:
                trunk_adj_nodes = [v for u in boundary_nodes for v in adj_up[u] if v not in comp_set]
            adj_dzs = [nodes_meta[u][1] - nodes_meta[u][0] for u in boundary_nodes + trunk_adj_nodes]
            local_dz = min(adj_dzs) if adj_dzs else span_z
            eps_root = min(1e-6, 1e-3 * max(local_dz, 1e-9))
            ref_spans = [(nodes_meta[u][2], nodes_meta[u][3]) for u in boundary_nodes]
            w_narrow_side = _matching_width_at_z(z_trunk + d_in * eps_root, ref_spans)
            w_trunk_side = _matching_width_at_z(z_trunk - d_in * eps_root, ref_spans)

            abrupt_step = (
                w_narrow_side is None
                or w_trunk_side is None
                or (w_trunk_side - w_narrow_side) > step_tol_mm
            )

            # Also check width continuity across every internal Z-event strictly inside (z_lo, z_hi)
            # so an internal step (e.g. 1.78 -> 1.10 inside a 0.46 mm tongue) cannot slip through!
            if not abrupt_step:
                internal_zs = [ze for ze in z_events if z_lo + 1e-7 < ze < z_hi - 1e-7]
                for ze in internal_zs:
                    # Find component nodes immediately on the trunk-side and apex-side of ze
                    below_nodes = [u for u in comp if abs(nodes_meta[u][1] - ze) <= 1e-6]
                    above_nodes = [u for u in comp if abs(nodes_meta[u][0] - ze) <= 1e-6]
                    if d_in > 0.0:
                        trunk_nodes, apex_nodes = below_nodes, above_nodes
                    else:
                        trunk_nodes, apex_nodes = above_nodes, below_nodes
                    if not trunk_nodes or not apex_nodes:
                        continue
                    min_local = min(
                        [nodes_meta[u][1] - nodes_meta[u][0] for u in trunk_nodes + apex_nodes]
                    )
                    eps_ev = min(1e-6, 1e-3 * max(min_local, 1e-9))
                    ivs_trunk = _horizontal_intervals([poly], ze - d_in * eps_ev)
                    ivs_apex = _horizontal_intervals([poly], ze + d_in * eps_ev)
                    for an in apex_nodes:
                        ax0, ax1 = nodes_meta[an][2], nodes_meta[an][3]
                        matched_a = [
                            (a, b) for a, b in ivs_apex if min(b, ax1) > max(a, ax0) + 1e-7
                        ]
                        matched_t = [
                            (a, b) for a, b in ivs_trunk if min(b, ax1) > max(a, ax0) + 1e-7
                        ]
                        if not matched_a or not matched_t:
                            continue
                        wa = max(b - a for a, b in matched_a)
                        wt = max(b - a for a, b in matched_t)
                        if (wt - wa) > step_tol_mm:
                            abrupt_step = True
                            break
                    if abrupt_step:
                        break

            if not abrupt_step:
                exempt = True
            else:
                reason = "thin_stepped_tine_or_tongue"

        if not exempt:
            if min_w_comp < min_failing_width_p:
                min_failing_width_p = min_w_comp
                worst_info = {
                    "reason": reason,
                    "width_mm": round(min_w_comp, 4),
                    "span_z_mm": round(span_z, 4),
                    "z_bed_range": [round(z_lo, 4), round(z_hi, 4)],
                }

    min_structural_width_p = (
        min_failing_width_p if worst_info is not None else min_passing_width_p
    )
    return (max_width_p, min_structural_width_p, width_samples, worst_info)


def _simplify_collinear_ring(ring: Ring2D, cross_tol: float = 1e-5) -> Ring2D:
    """Remove strictly collinear intermediate vertices from a closed ring without changing geometry."""
    pts = list(ring)
    changed = True
    while changed and len(pts) >= 4:
        changed = False
        out: Ring2D = []
        n = len(pts)
        for i in range(n):
            p0 = pts[(i - 1) % n]
            p1 = pts[i]
            p2 = pts[(i + 1) % n]
            v1x, v1z = p1[0] - p0[0], p1[1] - p0[1]
            v2x, v2z = p2[0] - p1[0], p2[1] - p1[1]
            l1 = math.hypot(v1x, v1z)
            l2 = math.hypot(v2x, v2z)
            if l1 < 1e-9 or l2 < 1e-9:
                changed = True
                continue
            cross = abs(v1x * v2z - v1z * v2x) / (l1 * l2)
            dot = (v1x * v2x + v1z * v2z) / (l1 * l2)
            if cross <= cross_tol and dot > 0.0:
                changed = True
                continue
            out.append(p1)
        pts = out
    return pts


def _find_local_extrema_chains(
    ring: Ring2D,
    axis: int,
    maximize: bool,
    flat_tol: float = 1e-4,
) -> List[List[Point2D]]:
    """Find all contiguous local maximum (or minimum) vertex chains along `axis` (0=X, 1=Z)."""
    clean = _simplify_collinear_ring(ring)
    n = len(clean)
    if n < 3:
        return []
    sign = 1.0 if maximize else -1.0
    vals = [sign * pt[axis] for pt in clean]

    # Classify each edge direction along signed axis: +1 (increasing), -1 (decreasing), 0 (flat)
    edge_dir: List[int] = []
    for i in range(n):
        dv = vals[(i + 1) % n] - vals[i]
        if dv > flat_tol:
            edge_dir.append(1)
        elif dv < -flat_tol:
            edge_dir.append(-1)
        else:
            edge_dir.append(0)

    if all(d == 0 for d in edge_dir):
        return []

    # Find every vertex index where the chain transitions from increasing (+1) to decreasing (-1)
    # across zero or more flat (0) edges.
    chains: List[List[Point2D]] = []
    visited_starts: set[int] = set()
    for i in range(n):
        prev_e = edge_dir[(i - 1) % n]
        if prev_e != 1:
            continue
        # Walk forward across any flat edges starting at vertex i
        cur = i
        chain_pts: List[Point2D] = [clean[cur]]
        steps = 0
        while edge_dir[cur] == 0 and steps < n:
            cur = (cur + 1) % n
            chain_pts.append(clean[cur])
            steps += 1
        if edge_dir[cur] == -1 and i not in visited_starts:
            visited_starts.add(i)
            chains.append(chain_pts)
    return chains


def _measure_polygon_lateral_crests(poly: BedPolygon) -> List[float]:
    """Detect ALL elevated outward lateral protrusions (both +X and -X, on exterior AND hole rings)
    and measure their vertical crest thickness via `_vertical_intervals` at `CREST_SETBACK_MM`.
    """
    if not poly.exterior:
        return []
    xs_all = [pt[0] for pt in poly.exterior]
    zs_all = [pt[1] for pt in poly.exterior]
    x_min_p, x_max_p = min(xs_all), max(xs_all)
    z_min_p, z_max_p = min(zs_all), max(zs_all)
    poly_w = x_max_p - x_min_p
    poly_h = z_max_p - z_min_p
    if poly_w < 1e-4 or poly_h < 1e-4:
        return []

    base_lift_tol = 0.05
    setback = min(CREST_SETBACK_MM, 0.25 * poly_w)
    probe_eps = min(0.015, 0.1 * poly_w)
    crests: List[float] = []

    rings_to_scan: List[Tuple[str, Ring2D]] = [("exterior", _simplify_collinear_ring(poly.exterior))] + [
        ("hole", _simplify_collinear_ring(h)) for h in poly.holes
    ]

    for rkind, ring in rings_to_scan:
        n = len(ring)
        if n < 3:
            continue
        for maximize in (True, False):
            inward = -1.0 if maximize else 1.0
            chains = _find_local_extrema_chains(ring, axis=0, maximize=maximize, flat_tol=1e-4)
            for chain in chains:
                x_apex = max(pt[0] for pt in chain) if maximize else min(pt[0] for pt in chain)
                z_lo = min(pt[1] for pt in chain)
                z_hi = max(pt[1] for pt in chain)
                z_mid = 0.5 * (z_lo + z_hi)

                # Skip exterior corners resting on the build-plate base (not an elevated lateral barb)
                if rkind == "exterior" and z_lo <= z_min_p + base_lift_tol:
                    continue

                # Confirm convex OUTWARD protrusion into air (works identically for CCW exteriors & CW holes!)
                inside_ok = _point_in_bed_polygons(x_apex + inward * probe_eps, z_mid, [poly])
                outside_air = not _point_in_bed_polygons(x_apex - inward * probe_eps, z_mid, [poly])
                if not (inside_ok and outside_air):
                    continue

                # For a sharp single top-corner vertex at z_max_p on the exterior ring (e.g. inverted
                # 38 deg trapezoid rising continuously from the base, even with collinear or monotonic
                # ramp vertices), walk down the monotonic ramp to find its true base Z.
                if rkind == "exterior" and z_hi >= z_max_p - base_lift_tol and (z_hi - z_lo) <= 1e-3:
                    ramp_z_starts: List[float] = []
                    for idx in range(n):
                        if math.hypot(ring[idx][0] - x_apex, ring[idx][1] - z_hi) > 1e-3:
                            continue
                        for step in (-1, 1):
                            cur_i = idx
                            nxt_i = (cur_i + step) % n
                            if ring[nxt_i][1] >= ring[cur_i][1] - 1e-4:
                                continue
                            # Walk down while moving monotonically inward in X and downward in Z
                            while True:
                                dx_step = (ring[nxt_i][0] - ring[cur_i][0]) * inward
                                dz_step = ring[cur_i][1] - ring[nxt_i][1]
                                if dz_step <= 1e-4 or dx_step < -1e-4:
                                    break
                                cur_i = nxt_i
                                nxt_i = (cur_i + step) % n
                                if cur_i == idx:
                                    break
                            ramp_z_starts.append(ring[cur_i][1])
                    if not ramp_z_starts or min(ramp_z_starts) <= z_min_p + base_lift_tol:
                        continue

                # Measure vertical crest thickness via exact vertical scanline at small inward setback!
                x_probe = x_apex + inward * setback
                v_ivs = _vertical_intervals([poly], x_probe)
                if not v_ivs:
                    continue
                containing = [(a, b) for a, b in v_ivs if a - 1e-4 <= z_mid <= b + 1e-4]
                if containing:
                    crest_h = max(b - a for a, b in containing)
                else:
                    closest = min(v_ivs, key=lambda iv: min(abs(z_mid - iv[0]), abs(z_mid - iv[1])))
                    crest_h = closest[1] - closest[0]
                crests.append(crest_h)

    return crests


def _measure_polygon_distal_tips(poly: BedPolygon, z_plate: float) -> List[float]:
    """Probe EVERY local distal tip apex (+Z tips, plus elevated -Z tips off the build plate)
    at a realistic 1-layer (`TIP_SETBACK_MM = 0.20 mm`) inward setback.
    """
    if not poly.exterior:
        return []
    zs_all = [pt[1] for pt in poly.exterior]
    z_min_p, z_max_p = min(zs_all), max(zs_all)
    poly_h = z_max_p - z_min_p
    if poly_h < 1e-5:
        return [0.0]

    setback = min(TIP_SETBACK_MM, 0.45 * poly_h)
    probe_eps = min(0.015, 0.1 * poly_h)
    tip_widths: List[float] = []

    for maximize in (True, False):
        inward_z = -1.0 if maximize else 1.0
        chains = _find_local_extrema_chains(poly.exterior, axis=1, maximize=maximize, flat_tol=1e-4)
        for chain in chains:
            z_apex = max(pt[1] for pt in chain) if maximize else min(pt[1] for pt in chain)
            x_lo = min(pt[0] for pt in chain)
            x_hi = max(pt[0] for pt in chain)
            x_mid = 0.5 * (x_lo + x_hi)

            # For downward (-Z) local extrema, skip flat build-plate base contact faces!
            if not maximize and z_apex <= z_plate + BED_CONTACT_TOL_MM + 0.03:
                continue

            # Verify outward apex (solid exists on inward_z side just inside z_apex, air outside)
            z_near = z_apex + inward_z * probe_eps
            near_ivs = _horizontal_intervals([poly], z_near)
            matched_near = [iv for iv in near_ivs if iv[0] - 0.05 <= x_hi and iv[1] + 0.05 >= x_lo]
            if not matched_near:
                continue
            # Ensure air on outward side (not a concave V-valley)
            if _point_in_bed_polygons(x_mid, z_apex - inward_z * probe_eps, [poly]):
                continue

            # Measure horizontal width of the branch containing this apex at 1-layer setback
            z_probe = z_apex + inward_z * setback
            if not (z_min_p < z_probe < z_max_p):
                z_probe = z_apex + inward_z * (0.45 * poly_h)
            ivs = _horizontal_intervals([poly], z_probe)
            if not ivs:
                continue
            # Match interval overlapping [x_lo, x_hi] (or closest to x_mid)
            overlapping = [iv for iv in ivs if iv[0] - 1e-4 <= x_hi and iv[1] + 1e-4 >= x_lo]
            if overlapping:
                # If a single sharp corner (e.g. 10 deg sloped top), pick the interval touching it
                chosen = min(overlapping, key=lambda iv: abs(0.5 * (iv[0] + iv[1]) - x_mid))
            else:
                chosen = min(ivs, key=lambda iv: min(abs(x_mid - iv[0]), abs(x_mid - iv[1])))
            tip_widths.append(chosen[1] - chosen[0])

    # Fallback if ring was a pure rectangle/degenerate without strict local chains
    if not tip_widths:
        z_probe = z_max_p - setback
        ivs = _horizontal_intervals([poly], z_probe)
        if ivs:
            tip_widths.append(min(b - a for a, b in ivs))
    return tip_widths


def _measure_substance_metrics(
    bed_polys: Sequence[BedPolygon],
    z_plate: float,
    min_width_mm: float = MIN_TPU_STRUCTURAL_WIDTH_MM,
) -> Tuple[float, float, float, Optional[Dict[str, Any]], float, Optional[float], float, float]:
    """Measure substance across ALL polygons in `bed_polys`.

    Returns:
      (max_width, core_width_p75, min_structural_width, width_violation_info,
       max_height_z, lateral_crest, effective_crest, tip_width)
    """
    if not bed_polys:
        return (0.0, 0.0, 0.0, None, 0.0, None, 0.0, 0.0)

    all_samples: List[Tuple[float, float]] = []
    max_width_all = 0.0
    min_structural_width_all = float("inf")
    worst_width_info: Optional[Dict[str, Any]] = None
    min_poly_max_height = float("inf")
    lateral_crests_all: List[float] = []
    tip_widths_all: List[float] = []

    for poly in bed_polys:
        if not poly.exterior:
            continue
        mw_p, msw_p, samples_p, w_info = _analyze_polygon_branch_widths(poly, min_width_mm)
        max_width_all = max(max_width_all, mw_p)
        all_samples.extend(samples_p)
        if msw_p < min_structural_width_all:
            min_structural_width_all = msw_p
        if w_info is not None:
            if worst_width_info is None or w_info["width_mm"] < worst_width_info["width_mm"]:
                worst_width_info = w_info

        # Per-polygon vertical height H(x)
        x_events = sorted({round(pt[0], 7) for r in ([poly.exterior] + list(poly.holes)) for pt in r})
        poly_max_h = 0.0
        for i in range(len(x_events) - 1):
            xa, xb = x_events[i], x_events[i + 1]
            if xb - xa < 1e-7:
                continue
            ivs = _vertical_intervals([poly], 0.5 * (xa + xb))
            h = max((b - a for a, b in ivs), default=0.0)
            if h > poly_max_h:
                poly_max_h = h
        if poly_max_h == 0.0:
            zs = [pt[1] for pt in poly.exterior]
            poly_max_h = max(zs) - min(zs)
        if poly_max_h < min_poly_max_height:
            min_poly_max_height = poly_max_h

        lateral_crests_all.extend(_measure_polygon_lateral_crests(poly))
        tip_widths_all.extend(_measure_polygon_distal_tips(poly, z_plate))

    core_width_p75 = _weighted_quantile(all_samples, 0.75)
    if min_structural_width_all == float("inf"):
        min_structural_width_all = 0.0
    if min_poly_max_height == float("inf"):
        min_poly_max_height = 0.0
    lateral_crest = min(lateral_crests_all) if lateral_crests_all else None
    effective_crest = (
        min(min_poly_max_height, lateral_crest) if lateral_crest is not None else min_poly_max_height
    )
    tip_width = min(tip_widths_all) if tip_widths_all else 0.0

    return (
        max_width_all,
        core_width_p75,
        min_structural_width_all,
        worst_width_info,
        min_poly_max_height,
        lateral_crest,
        effective_crest,
        tip_width,
    )


def evaluate_body_dfm(
    name: str,
    material: str,
    polygons: Sequence[Any],
    print_up_dir: str = "+Z",
    dfm_body_kind: str = "auto",
    allow_hrm_overhang_deg: Optional[float] = None,
    sim_mode: str = "snap_cycle",
    sibling_bed_polygons: Optional[Sequence[BedPolygon]] = None,
    plate_z_bed_min: Optional[float] = None,
    min_tpu_width_mm: float = MIN_TPU_STRUCTURAL_WIDTH_MM,
    min_tpu_crest_mm: float = MIN_TPU_VERTICAL_CREST_MM,
    min_tpu_tip_mm: float = MIN_TPU_TIP_WIDTH_MM,
) -> BodyDfmReport:
    """Evaluate actual-bed-orientation overhangs, grounding, and TPU substance for one body."""
    up_dir = _normalize_print_up_dir(print_up_dir)
    kind = _normalize_body_kind(dfm_body_kind)
    is_tpu = is_tpu_material(material)
    mat_cls = "TPU" if is_tpu else "RIGID"

    # L1: Reject contradictory material vs dfm_body_kind metadata fail-closed!
    if is_tpu and kind == "rigid":
        raise ValueError(
            f"Contradictory DFM metadata on body '{name}': material '{material}' is TPU/hyperelastic, "
            "cannot set dfm_body_kind='rigid'."
        )
    if (not is_tpu) and kind in MEMBRANE_KINDS:
        raise ValueError(
            f"Contradictory DFM metadata on body '{name}': material '{material}' is rigid, "
            f"cannot set dfm_body_kind='{kind}'."
        )

    raw_polys = _extract_raw_polygons(polygons)
    bed_polys = _to_bed_polygons(raw_polys, up_dir)

    violations: List[DfmViolation] = []
    hrm_override_applied = False
    if is_tpu:
        overhang_limit = MAX_TPU_OVERHANG_DEG
        if allow_hrm_overhang_deg is not None:
            violations.append(
                DfmViolation(
                    body=name,
                    code="tpu_hrm_override_forbidden",
                    message=(
                        f"Body '{name}' ({material}) requested allow_hrm_overhang_deg={allow_hrm_overhang_deg:.1f} deg, "
                        f"but Height Range Modifier overhang overrides are FORBIDDEN for TPU (strict max {MAX_TPU_OVERHANG_DEG:.1f} deg)."
                    ),
                    measured=float(allow_hrm_overhang_deg),
                    limit=MAX_TPU_OVERHANG_DEG,
                    unit="deg",
                )
            )
    else:
        if allow_hrm_overhang_deg is not None:
            hrm_val = float(allow_hrm_overhang_deg)
            if not math.isfinite(hrm_val) or hrm_val <= 0.0 or hrm_val > 90.0:
                raise ValueError(
                    f"allow_hrm_overhang_deg must be in (0, 90], got {allow_hrm_overhang_deg}"
                )
            overhang_limit = hrm_val
            hrm_override_applied = hrm_val > MAX_RIGID_OVERHANG_DEG
        else:
            overhang_limit = MAX_RIGID_OVERHANG_DEG

    all_bed_zs = [pt[1] for p in bed_polys for pt in p.exterior]
    z_plate = (
        float(plate_z_bed_min)
        if plate_z_bed_min is not None
        else (min(all_bed_zs) if all_bed_zs else 0.0)
    )
    siblings = list(sibling_bed_polygons or [])

    # 1. H2: Reject any floating / ungrounded polygon island starting above the print plate
    floating_islands = _find_floating_islands(bed_polys, z_plate, siblings)
    if floating_islands:
        worst_idx, max_lift = max(floating_islands, key=lambda item: item[1])
        violations.append(
            DfmViolation(
                body=name,
                code="floating_unsupported_island",
                message=(
                    f"Body '{name}' ({material}, print_up_dir={up_dir}) has {len(floating_islands)} "
                    f"floating polygon island(s) starting {max_lift:.3f} mm above the build plate "
                    "with neither bed nor grounded sibling support."
                ),
                measured=round(max_lift, 4),
                limit=0.0,
                unit="mm",
                details={
                    "floating_island_count": len(floating_islands),
                    "worst_island_index": worst_idx,
                },
            )
        )

    # 2. H2: Exact 1D interval coverage check on every downward-facing edge in bed orientation,
    #    merging contiguous unsupported subsegments across shared vertices BEFORE applying the
    #    0.02 mm seam tolerance so finely tessellated fillets ($fn=128) are never erased!
    unsupported_overhangs: List[OverhangSegment] = []
    for p in bed_polys:
        ring_specs: List[Tuple[str, Ring2D]] = [("exterior", p.exterior)] + [
            ("hole", h) for h in p.holes
        ]
        for rkind, ring in ring_specs:
            ring_raw_segs: List[OverhangSegment] = []
            n = len(ring)
            for i in range(n):
                b0 = ring[i]
                b1 = ring[(i + 1) % n]
                dx = b1[0] - b0[0]
                dz = b1[1] - b0[1]
                seg_len = math.hypot(dx, dz)
                if seg_len < 1e-9:
                    continue
                # Outward normal for CCW exterior and CW hole: (dz/L, -dx/L)
                nx = dz / seg_len
                nz = -dx / seg_len
                if nz >= -1e-6:
                    continue

                overhang_deg = math.degrees(math.atan2(-nz, abs(nx)))
                uncovered = _exact_unsupported_subsegments(b0, b1, z_plate, siblings)
                for ta, tb in uncovered:
                    sub_b0 = (b0[0] + ta * dx, b0[1] + ta * dz)
                    sub_b1 = (b0[0] + tb * dx, b0[1] + tb * dz)
                    sub_len = (tb - ta) * seg_len
                    ring_raw_segs.append(
                        OverhangSegment(
                            p0_world=_bed_to_world_pt(sub_b0, up_dir),
                            p1_world=_bed_to_world_pt(sub_b1, up_dir),
                            p0_bed=sub_b0,
                            p1_bed=sub_b1,
                            length_mm=sub_len,
                            overhang_deg=overhang_deg,
                            ring_kind=rkind,
                            supported_by="none",
                        )
                    )
            unsupported_overhangs.extend(_merge_contiguous_overhang_runs(ring_raw_segs, up_dir))

    worst_seg = (
        max(unsupported_overhangs, key=lambda s: (s.overhang_deg, s.length_mm))
        if unsupported_overhangs
        else None
    )
    max_overhang_deg = worst_seg.overhang_deg if worst_seg is not None else 0.0
    violating_segs = [s for s in unsupported_overhangs if s.overhang_deg > overhang_limit + OVERHANG_EPS_DEG]
    if violating_segs and worst_seg is not None:
        violations.append(
            DfmViolation(
                body=name,
                code="tpu_overhang_exceeded" if is_tpu else "rigid_overhang_exceeded",
                message=(
                    f"Body '{name}' ({material}, print_up_dir={up_dir}) has unsupported "
                    f"{worst_seg.overhang_deg:.1f} deg overhang (> {overhang_limit:.1f} deg max for {mat_cls}) "
                    f"across {len(violating_segs)} unsupported span(s)."
                ),
                measured=round(worst_seg.overhang_deg, 3),
                limit=round(overhang_limit, 3),
                unit="deg",
                details={
                    "violating_segment_count": len(violating_segs),
                    "p0_world": [round(worst_seg.p0_world[0], 4), round(worst_seg.p0_world[1], 4)],
                    "p1_world": [round(worst_seg.p1_world[0], 4), round(worst_seg.p1_world[1], 4)],
                    "span_length_mm": round(worst_seg.length_mm, 4),
                    "ring_kind": worst_seg.ring_kind,
                },
            )
        )

    # 3. H1: Structural substance checks across every polygon, branch, local lateral crest & distal apex
    (
        max_width_mm,
        core_width_p75_mm,
        min_structural_width_mm,
        width_violation_info,
        max_height_z_mm,
        lateral_crest_mm,
        effective_crest_mm,
        tip_width_mm,
    ) = _measure_substance_metrics(bed_polys, z_plate=z_plate, min_width_mm=min_tpu_width_mm)

    substance_checked = False
    substance_status = "not_applicable_rigid"
    if is_tpu:
        if kind in MEMBRANE_KINDS:
            substance_status = "skipped_intentional_membrane"
        elif kind in ("interlock", "general"):
            substance_status = f"skipped_{kind}"
        elif kind in SNAP_KINDS or (kind == "auto" and sim_mode == "snap_cycle"):
            substance_checked = True
            substance_status = "passed"
            if width_violation_info is not None or min_structural_width_mm < min_tpu_width_mm - 1e-4:
                measured_w = (
                    width_violation_info["width_mm"]
                    if width_violation_info is not None
                    else min_structural_width_mm
                )
                reason = width_violation_info["reason"] if width_violation_info is not None else "thin_branch"
                substance_status = "failed"
                violations.append(
                    DfmViolation(
                        body=name,
                        code="tpu_structural_width_too_thin",
                        message=(
                            f"TPU snap body '{name}' structural width {measured_w:.3f} mm "
                            f"({reason}; max={max_width_mm:.3f} mm) "
                            f"< {min_tpu_width_mm:.2f} mm minimum structural ribbon width."
                        ),
                        measured=round(measured_w, 4),
                        limit=round(min_tpu_width_mm, 4),
                        unit="mm",
                        details=dict(width_violation_info or {}),
                    )
                )
            if effective_crest_mm < min_tpu_crest_mm - 1e-4:
                substance_status = "failed"
                crest_src = (
                    "lateral_crest"
                    if lateral_crest_mm is not None and lateral_crest_mm <= max_height_z_mm
                    else "body_height"
                )
                violations.append(
                    DfmViolation(
                        body=name,
                        code="tpu_vertical_crest_too_thin",
                        message=(
                            f"TPU snap body '{name}' vertical crest {effective_crest_mm:.3f} mm "
                            f"({crest_src}) < {min_tpu_crest_mm:.2f} mm minimum solid crest height."
                        ),
                        measured=round(effective_crest_mm, 4),
                        limit=round(min_tpu_crest_mm, 4),
                        unit="mm",
                        details={"crest_source": crest_src},
                    )
                )
            if tip_width_mm < min_tpu_tip_mm - 1e-4:
                substance_status = "failed"
                violations.append(
                    DfmViolation(
                        body=name,
                        code="tpu_knife_edge_tip",
                        message=(
                            f"TPU snap body '{name}' distal tip width {tip_width_mm:.3f} mm "
                            f"(at {TIP_SETBACK_MM:.2f} mm layer setback) "
                            f"< {min_tpu_tip_mm:.2f} mm minimum blunt nose width (knife-edge tip)."
                        ),
                        measured=round(tip_width_mm, 4),
                        limit=round(min_tpu_tip_mm, 4),
                        unit="mm",
                    )
                )
        else:
            substance_status = f"skipped_non_snap_mode_{sim_mode}"

    return BodyDfmReport(
        name=name,
        material=material,
        material_class=mat_cls,
        print_up_dir=up_dir,
        dfm_body_kind=kind,
        passed=len(violations) == 0,
        overhang_limit_deg=overhang_limit,
        hrm_override_applied=hrm_override_applied,
        max_unsupported_overhang_deg=max_overhang_deg,
        unsupported_overhang_count=len(unsupported_overhangs),
        worst_overhang_segment=worst_seg,
        substance_checked=substance_checked,
        substance_status=substance_status,
        max_width_mm=max_width_mm,
        core_width_p75_mm=core_width_p75_mm,
        min_structural_width_mm=min_structural_width_mm,
        max_height_z_mm=max_height_z_mm,
        lateral_crest_mm=lateral_crest_mm,
        effective_crest_mm=effective_crest_mm,
        tip_width_mm=tip_width_mm,
        floating_island_count=len(floating_islands),
        violations=violations,
    )


def evaluate_bodies_dfm(
    bodies: Sequence[Any],
    sim_mode: str = "snap_cycle",
    enforce: bool = True,
    skipped: bool = False,
) -> DfmGateReport:
    """Evaluate all bodies in a 2D section assembly, grouping ONLY explicit `print_group` plates.

    M1 fail-closed rule: Cross-body sibling support is granted ONLY when bodies share
    an explicit non-empty `print_group` (with consistent `print_up_dir`). Separately
    printed parts (`print_group=None`) are NEVER auto-grouped even when assembled in
    contact, preventing one part from masking an unsupported overhang on another.
    """
    parsed_meta: List[Tuple[Any, str, str, Optional[str], List[BedPolygon]]] = []
    group_up_dirs: Dict[str, str] = {}
    group_entries: Dict[str, List[Tuple[int, str, List[BedPolygon]]]] = {}

    for idx, body in enumerate(bodies):
        if isinstance(body, dict):
            bname = body["name"]
            bpolys = body["polygons"]
            up_dir = _normalize_print_up_dir(body.get("print_up_dir", "+Z"))
            raw_grp = body.get("print_group")
        else:
            bname = body.name
            bpolys = body.polygons
            up_dir = _normalize_print_up_dir(getattr(body, "print_up_dir", "+Z"))
            raw_grp = getattr(body, "print_group", None)

        pgroup = str(raw_grp).strip() if raw_grp is not None and str(raw_grp).strip() else None
        if pgroup is not None:
            if pgroup in group_up_dirs and group_up_dirs[pgroup] != up_dir:
                raise ValueError(
                    f"Contradictory print_group '{pgroup}': body '{bname}' has print_up_dir='{up_dir}', "
                    f"conflicting with '{group_up_dirs[pgroup]}'."
                )
            group_up_dirs[pgroup] = up_dir

        b_bed = _to_bed_polygons(_extract_raw_polygons(bpolys), up_dir)
        parsed_meta.append((body, bname, up_dir, pgroup, b_bed))
        if pgroup is not None:
            group_entries.setdefault(pgroup, []).append((idx, bname, b_bed))

    group_plate_z: Dict[str, float] = {}
    for pgroup, entries in group_entries.items():
        zs = [pt[1] for _, _, plist in entries for p in plist for pt in p.exterior]
        group_plate_z[pgroup] = min(zs) if zs else 0.0

    body_reports: List[BodyDfmReport] = []
    all_violations: List[DfmViolation] = []

    for idx, (body, bname, up_dir, pgroup, b_bed) in enumerate(parsed_meta):
        if isinstance(body, dict):
            bmat = body["material"]
            bpolys = body["polygons"]
            bkind = body.get("dfm_body_kind", "auto")
            bhrm = body.get("allow_hrm_overhang_deg")
        else:
            bmat = body.material
            bpolys = body.polygons
            bkind = getattr(body, "dfm_body_kind", "auto")
            bhrm = getattr(body, "allow_hrm_overhang_deg", None)

        if pgroup is not None:
            siblings = [
                poly
                for sib_idx, _sib_name, plist in group_entries[pgroup]
                if sib_idx != idx
                for poly in plist
            ]
            plate_z = group_plate_z[pgroup]
        else:
            siblings = []
            zs = [pt[1] for p in b_bed for pt in p.exterior]
            plate_z = min(zs) if zs else 0.0

        rep = evaluate_body_dfm(
            name=bname,
            material=bmat,
            polygons=bpolys,
            print_up_dir=up_dir,
            dfm_body_kind=bkind,
            allow_hrm_overhang_deg=bhrm,
            sim_mode=sim_mode,
            sibling_bed_polygons=siblings,
            plate_z_bed_min=plate_z,
        )
        body_reports.append(rep)
        all_violations.extend(rep.violations)

    passed = len(all_violations) == 0
    if skipped:
        summary = f"DFM gate skipped ({len(all_violations)} violation(s) recorded for diagnostics)."
    elif passed:
        summary = f"DFM gate PASSED across {len(body_reports)} body(s)."
    else:
        codes = ", ".join(f"{v.body}:{v.code}" for v in all_violations)
        summary = f"DFM gate FAILED ({len(all_violations)} violation(s)): {codes}"

    return DfmGateReport(
        passed=passed,
        enforced=enforce and not skipped,
        skipped=skipped,
        bodies=body_reports,
        violations=all_violations,
        summary=summary,
    )


def evaluate_config_dfm_gate(
    cfg: Any,
    enforce: bool = True,
    skipped: bool = False,
) -> DfmGateReport:
    """Evaluate the pre-FEA DFM gate on a SimulationConfig."""
    return evaluate_bodies_dfm(
        bodies=cfg.bodies,
        sim_mode=getattr(cfg, "mode", "snap_cycle"),
        enforce=enforce,
        skipped=skipped,
    )
