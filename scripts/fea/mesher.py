"""Gmsh 2D-to-3D plane-strain mesher, STL slicer, and horizontal-only tolerance offsets.

Generates 1-element-thick extruded 3D plane-strain meshes (C3D8I/C3D8 hexes + C3D6 wedges)
with guaranteed positive element Jacobians and verified outward-pointing contact faces.
Different bodies are meshed independently (zero shared nodes) so all PETG<->PETG and
PETG<->TPU interfaces use pure compression-only frictional contact.

`gmsh` is imported lazily inside `mesh_assembly()` so non-Nix host test runners
can import and test geometry/material modules without Gmsh installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import math

import numpy as np
from shapely.geometry import MultiPolygon, Polygon, box as sbox
from shapely.ops import unary_union


@dataclass
class PolygonSpec:
    exterior: List[Tuple[float, float]]
    holes: List[List[Tuple[float, float]]] = field(default_factory=list)


@dataclass
class BodySpec:
    name: str
    material: str
    polygons: List[PolygonSpec]
    role: str = "free"  # "fixed", "driven", "coupled", "free"
    mesh_size: Optional[float] = None  # auto-sized from feature thickness if None
    initial_shift: Tuple[float, float] = (0.0, 0.0)  # (dx, dz) before contact
    bc_box: Optional[Tuple[float, float, float, float]] = None  # (xmin, zmin, xmax, zmax)
    # If True, bc_box selects ONLY exterior boundary nodes (mesh-size independent grip!)
    bc_on_boundary_only: bool = False
    # Optional explicit physical boundary segments: ((x0, z0), (x1, z1), tol) in shifted coords
    bc_surface_segments: List[Tuple[Tuple[float, float], Tuple[float, float], float]] = field(
        default_factory=list
    )
    # Optional contact surface bounding box filter (if None, entire exterior boundary)
    contact_box: Optional[Tuple[float, float, float, float]] = None
    # Optional local mesh refinement boxes: list of (xmin, zmin, xmax, zmax, lc_fine)
    refine_boxes: List[Tuple[float, float, float, float, float]] = field(default_factory=list)
    # Optional per-body element override: "C3D8I", "C3D8", or None (use solver default)
    hex_element_type: Optional[str] = None
    # Pre-FEA actual-bed-orientation DFM gate metadata
    print_up_dir: str = "+Z"  # "+Z" (right-side-up) or "-Z" (upside-down, e.g. fold60 cover)
    dfm_body_kind: str = "auto"  # "auto", "snap", "membrane", "rigid", "interlock", "general"
    allow_hrm_overhang_deg: Optional[float] = None  # rigid PETG/PLA only (NEVER allowed for TPU!)
    print_group: Optional[str] = None  # optional explicit co-printed plate group name


@dataclass
class ContactPairSpec:
    slave_body: str
    master_body: str
    mu: Optional[float] = None  # None -> default from materials.default_contact_law
    slave_box: Optional[Tuple[float, float, float, float]] = None
    master_box: Optional[Tuple[float, float, float, float]] = None
    # "sliding": large-sliding snap contact (uses normal filters if provided)
    # "mating":  co-printed / initially touching zero-tension interface (auto-pairs
    #            only opposing-normal faces in directional buckets to avoid thin-wall back-face bleed)
    contact_mode: str = "sliding"
    mating_tol: float = 0.08
    # Optional outward normal bounds (min_nx, max_nx, min_nz, max_nz)
    slave_normal_bounds: Optional[Tuple[float, float, float, float]] = None
    master_normal_bounds: Optional[Tuple[float, float, float, float]] = None
    track_peel: bool = False  # Track signed normal opening gap across initially touching faces
    label: str = ""


@dataclass
class SpanSpringSpec:
    """Out-of-plane 3D beam compliance coupling a slotted tongue body to the driven lid.

    Used when a 2D cross-section cuts through a finite-length slotted tongue (like
    mini-box v4's 34 mm tongue) whose ends are rigidly attached to the main lid deck
    out of plane. For continuous perimeter lips, no span springs are needed.
    """

    body_a: str  # typically driven inboard lid body
    body_b: str  # typically slotted tongue body
    box_a: Tuple[float, float, float, float]
    box_b: Tuple[float, float, float, float]
    kx_total: float  # N/mm per slice thickness
    kz_total: float  # N/mm per slice thickness
    name: str = "SPAN_SPRING"


@dataclass
class BoundaryFace:
    elem_id: int
    face_label: str  # "S3", "S4", "S5", "S6"
    nodes: Tuple[int, int, int, int]
    midpoint: Tuple[float, float]  # (x, z)
    normal: Tuple[float, float]  # outward unit (nx, nz)
    length: float  # edge length in XZ plane


@dataclass
class BodyMesh:
    name: str
    material: str
    role: str
    node_ids: np.ndarray  # global 1-based node IDs belonging to this body
    hex_elems: List[Tuple[int, Tuple[int, ...]]]  # (eid, 8 node IDs)
    wedge_elems: List[Tuple[int, Tuple[int, ...]]]  # (eid, 6 node IDs)
    boundary_faces: List[BoundaryFace]
    # 2D triangles/quads on the front face (y=0) for fast visualization & overlap checks
    front_quads: List[Tuple[int, int, int, int]]
    front_tris: List[Tuple[int, int, int]]
    initial_shift: Tuple[float, float] = (0.0, 0.0)
    hex_element_type: Optional[str] = None


@dataclass
class AssemblyMesh:
    nodes: Dict[int, Tuple[float, float, float]]  # nid -> (x, y, z)
    bodies: Dict[str, BodyMesh]
    thickness_y: float
    y0_nodes: List[int]
    y1_nodes: List[int]


def _clean_ring(pts: Sequence[Tuple[float, float]], tol: float = 0.001) -> List[Tuple[float, float]]:
    """Remove duplicate and strictly collinear vertices from a closed ring."""
    ring = [(float(x), float(z)) for x, z in pts]
    if len(ring) >= 2 and math.hypot(ring[0][0] - ring[-1][0], ring[0][1] - ring[-1][1]) < tol:
        ring = ring[:-1]
    dedup: List[Tuple[float, float]] = []
    for p in ring:
        if not dedup or math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) >= tol:
            dedup.append(p)
    if len(dedup) >= 2 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) < tol:
        dedup.pop()
    out: List[Tuple[float, float]] = []
    n = len(dedup)
    for i in range(n):
        p0 = dedup[(i - 1) % n]
        p1 = dedup[i]
        p2 = dedup[(i + 1) % n]
        v1 = (p1[0] - p0[0], p1[1] - p0[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*v1)
        l2 = math.hypot(*v2)
        if l1 < tol or l2 < tol:
            continue
        cross = abs(v1[0] * v2[1] - v1[1] * v2[0]) / (l1 * l2)
        dot = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
        if cross < 1e-4 and dot > 0.0:
            continue
        out.append(p1)
    return out


def _signed_area(pts: Sequence[Tuple[float, float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return 0.5 * a


def _estimate_min_feature(polys: List[PolygonSpec]) -> float:
    """Estimate minimum edge length / thickness to size adaptive meshes cleanly."""
    min_dim = 1.0
    for ps in polys:
        p = Polygon(ps.exterior, ps.holes).buffer(0)
        if p.is_empty or p.area <= 0:
            continue
        if p.length > 0:
            min_dim = min(min_dim, max(0.08, 2.0 * p.area / p.length))
        xs = [pt[0] for pt in ps.exterior]
        zs = [pt[1] for pt in ps.exterior]
        min_dim = min(min_dim, max(0.08, min(max(xs) - min(xs), max(zs) - min(zs))))
    return min_dim


def _orient_hex(nids: Tuple[int, ...], coords: Dict[int, Tuple[float, float, float]]) -> Tuple[int, ...]:
    """Guarantee positive Jacobian for CalculiX C3D8/C3D8I (1-4 bottom, 5-8 top)."""
    p0 = np.array(coords[nids[0]])
    p1 = np.array(coords[nids[1]])
    p2 = np.array(coords[nids[2]])
    p4 = np.array(coords[nids[4]])
    det = float(np.dot(np.cross(p1 - p0, p2 - p0), p4 - p0))
    if det < 0.0:
        return (nids[4], nids[5], nids[6], nids[7], nids[0], nids[1], nids[2], nids[3])
    return nids


def _orient_wedge(nids: Tuple[int, ...], coords: Dict[int, Tuple[float, float, float]]) -> Tuple[int, ...]:
    """Guarantee positive Jacobian for CalculiX C3D6 (1-3 bottom, 4-6 top)."""
    p0 = np.array(coords[nids[0]])
    p1 = np.array(coords[nids[1]])
    p2 = np.array(coords[nids[2]])
    p3 = np.array(coords[nids[3]])
    det = float(np.dot(np.cross(p1 - p0, p2 - p0), p3 - p0))
    if det < 0.0:
        return (nids[3], nids[4], nids[5], nids[0], nids[1], nids[2])
    return nids


def _extract_lateral_boundary_faces(
    hex_elems: List[Tuple[int, Tuple[int, ...]]],
    wedge_elems: List[Tuple[int, Tuple[int, ...]]],
    coords: Dict[int, Tuple[float, float, float]],
) -> List[BoundaryFace]:
    """Find all exterior lateral faces (in XZ perimeter) with verified outward normals."""
    face_map: Dict[frozenset[int], List[Tuple[int, str, Tuple[int, int, int, int], np.ndarray]]] = {}

    for eid, n in hex_elems:
        c = np.mean([coords[k] for k in n], axis=0)
        sides = (
            ("S3", (n[0], n[1], n[5], n[4])),
            ("S4", (n[1], n[2], n[6], n[5])),
            ("S5", (n[2], n[3], n[7], n[6])),
            ("S6", (n[3], n[0], n[4], n[7])),
        )
        for flab, fnodes in sides:
            key = frozenset(fnodes)
            face_map.setdefault(key, []).append((eid, flab, fnodes, c))

    for eid, n in wedge_elems:
        c = np.mean([coords[k] for k in n], axis=0)
        sides = (
            ("S3", (n[0], n[1], n[4], n[3])),
            ("S4", (n[1], n[2], n[5], n[4])),
            ("S5", (n[2], n[0], n[3], n[5])),
        )
        for flab, fnodes in sides:
            key = frozenset(fnodes)
            face_map.setdefault(key, []).append((eid, flab, fnodes, c))

    bfaces: List[BoundaryFace] = []
    for entries in face_map.values():
        if len(entries) != 1:
            continue
        eid, flab, fnodes, elem_c = entries[0]
        pts = np.array([coords[k] for k in fnodes])
        mid3 = pts.mean(axis=0)
        e_xz = pts[1] - pts[0]
        e_y = pts[3] - pts[0]
        n3 = np.cross(e_xz, e_y)
        n_xz = np.array([n3[0], n3[2]], dtype=float)
        nlen = float(np.linalg.norm(n_xz))
        if nlen < 1e-12:
            continue
        n_xz /= nlen
        out_vec = np.array([mid3[0] - elem_c[0], mid3[2] - elem_c[2]], dtype=float)
        if float(np.dot(n_xz, out_vec)) < 0.0:
            n_xz = -n_xz
        edge_len = float(math.hypot(e_xz[0], e_xz[2]))
        bfaces.append(
            BoundaryFace(
                elem_id=eid,
                face_label=flab,
                nodes=fnodes,
                midpoint=(float(mid3[0]), float(mid3[2])),
                normal=(float(n_xz[0]), float(n_xz[1])),
                length=edge_len,
            )
        )
    return bfaces


def mesh_assembly(
    bodies: Sequence[BodySpec],
    thickness_y: float = 1.0,
    default_lc: Optional[float] = None,
    recombine_quads: bool = True,
) -> AssemblyMesh:
    """Mesh all bodies independently in Gmsh as 1-layer extruded 3D plane-strain slices."""
    try:
        import gmsh
    except ImportError as exc:
        raise ImportError(
            "Gmsh Python bindings are required for FEA meshing. "
            "Run inside `nix-shell scripts/fea/shell.nix`."
        ) from exc

    global_nodes: Dict[int, Tuple[float, float, float]] = {}
    body_meshes: Dict[str, BodyMesh] = {}
    y0_nodes: List[int] = []
    y1_nodes: List[int] = []

    next_nid = 1
    next_eid = 1

    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("Mesh.RecombinationAlgorithm", 1)  # Blossom: robust quads + fallback tris
        gmsh.option.setNumber("Mesh.Algorithm", 6)  # Frontal-Delaunay for clean quads
        gmsh.option.setNumber("Mesh.CharacteristicLengthMin", 0.005)

        for body in bodies:
            gmsh.model.add(f"body_{body.name}")
            dx, dz = body.initial_shift

            min_feat = _estimate_min_feature(body.polygons)
            if body.mesh_size is not None:
                lc_base = float(body.mesh_size)
            elif default_lc is not None:
                lc_base = float(default_lc)
            else:
                lc_base = max(0.05, min(0.18, min_feat / 2.8))

            surf_tags: List[int] = []
            for pspec in body.polygons:
                ext_pts = _clean_ring(pspec.exterior, tol=0.001)
                if len(ext_pts) < 3:
                    continue
                if _signed_area(ext_pts) < 0.0:
                    ext_pts = list(reversed(ext_pts))

                def _add_loop(ring_pts: List[Tuple[float, float]]) -> int:
                    pt_tags = []
                    for rx, rz in ring_pts:
                        x, z = rx + dx, rz + dz
                        lc_pt = lc_base
                        for bx0, bz0, bx1, bz1, lc_f in body.refine_boxes:
                            if bx0 <= x <= bx1 and bz0 <= z <= bz1:
                                lc_pt = min(lc_pt, lc_f)
                        pt_tags.append(gmsh.model.geo.addPoint(x, 0.0, z, lc_pt))
                    lines = [
                        gmsh.model.geo.addLine(pt_tags[i], pt_tags[(i + 1) % len(pt_tags)])
                        for i in range(len(pt_tags))
                    ]
                    return gmsh.model.geo.addCurveLoop(lines)

                loops = [_add_loop(ext_pts)]
                for hole in pspec.holes:
                    h_pts = _clean_ring(hole, tol=0.001)
                    if len(h_pts) >= 3:
                        if _signed_area(h_pts) > 0.0:
                            h_pts = list(reversed(h_pts))
                        loops.append(_add_loop(h_pts))

                s = gmsh.model.geo.addPlaneSurface(loops)
                if recombine_quads:
                    gmsh.model.geo.mesh.setRecombine(2, s)
                surf_tags.append(s)

            if not surf_tags:
                raise ValueError(f"Body '{body.name}' produced no valid 2D surfaces.")

            gmsh.model.geo.synchronize()
            if body.refine_boxes:
                f_ids = []
                for bx0, bz0, bx1, bz1, lc_f in body.refine_boxes:
                    fid = gmsh.model.mesh.field.add("Box")
                    gmsh.model.mesh.field.setNumber(fid, "VIn", lc_f)
                    gmsh.model.mesh.field.setNumber(fid, "VOut", lc_base)
                    gmsh.model.mesh.field.setNumber(fid, "XMin", bx0)
                    gmsh.model.mesh.field.setNumber(fid, "XMax", bx1)
                    gmsh.model.mesh.field.setNumber(fid, "YMin", -1.0)
                    gmsh.model.mesh.field.setNumber(fid, "YMax", thickness_y + 1.0)
                    gmsh.model.mesh.field.setNumber(fid, "ZMin", bz0)
                    gmsh.model.mesh.field.setNumber(fid, "ZMax", bz1)
                    gmsh.model.mesh.field.setNumber(fid, "Thickness", max(0.3, 2.0 * lc_base))
                    f_ids.append(fid)
                min_f = gmsh.model.mesh.field.add("Min")
                gmsh.model.mesh.field.setNumbers(min_f, "FieldsList", f_ids)
                gmsh.model.mesh.field.setAsBackgroundMesh(min_f)

            gmsh.model.geo.extrude(
                [(2, s) for s in surf_tags],
                0.0,
                thickness_y,
                0.0,
                numElements=[1],
                recombine=True,
            )
            gmsh.model.geo.synchronize()
            gmsh.model.mesh.generate(3)

            raw_ntags, raw_coords, _ = gmsh.model.mesh.getNodes()
            local_to_global: Dict[int, int] = {}
            body_nids: List[int] = []
            for idx, ltag in enumerate(raw_ntags):
                gid = next_nid
                next_nid += 1
                x = float(raw_coords[3 * idx])
                y = float(raw_coords[3 * idx + 1])
                z = float(raw_coords[3 * idx + 2])
                global_nodes[gid] = (x, y, z)
                local_to_global[int(ltag)] = gid
                body_nids.append(gid)
                if abs(y) < 1e-6:
                    y0_nodes.append(gid)
                elif abs(y - thickness_y) < 1e-6:
                    y1_nodes.append(gid)

            hex_elems: List[Tuple[int, Tuple[int, ...]]] = []
            wedge_elems: List[Tuple[int, Tuple[int, ...]]] = []
            front_quads: List[Tuple[int, int, int, int]] = []
            front_tris: List[Tuple[int, int, int]] = []

            etypes, _, enode_lists = gmsh.model.mesh.getElements(3)
            for etype, enodes in zip(etypes, enode_lists):
                if etype == 5:
                    arr = np.asarray(enodes, dtype=np.int64).reshape(-1, 8)
                    for row in arr:
                        gn = tuple(local_to_global[int(k)] for k in row)
                        gn = _orient_hex(gn, global_nodes)
                        hex_elems.append((next_eid, gn))
                        next_eid += 1
                        if abs(global_nodes[gn[0]][1]) < 1e-5:
                            front_quads.append((gn[0], gn[1], gn[2], gn[3]))
                        else:
                            front_quads.append((gn[4], gn[5], gn[6], gn[7]))
                elif etype == 6:
                    arr = np.asarray(enodes, dtype=np.int64).reshape(-1, 6)
                    for row in arr:
                        gn = tuple(local_to_global[int(k)] for k in row)
                        gn = _orient_wedge(gn, global_nodes)
                        wedge_elems.append((next_eid, gn))
                        next_eid += 1
                        if abs(global_nodes[gn[0]][1]) < 1e-5:
                            front_tris.append((gn[0], gn[1], gn[2]))
                        else:
                            front_tris.append((gn[3], gn[4], gn[5]))
                else:
                    raise RuntimeError(f"Unexpected 3D Gmsh element type {etype} in body '{body.name}'.")

            bfaces = _extract_lateral_boundary_faces(hex_elems, wedge_elems, global_nodes)
            body_meshes[body.name] = BodyMesh(
                name=body.name,
                material=body.material,
                role=body.role,
                node_ids=np.asarray(body_nids, dtype=np.int64),
                hex_elems=hex_elems,
                wedge_elems=wedge_elems,
                boundary_faces=bfaces,
                front_quads=front_quads,
                front_tris=front_tris,
                initial_shift=body.initial_shift,
                hex_element_type=body.hex_element_type,
            )
    finally:
        gmsh.finalize()

    return AssemblyMesh(
        nodes=global_nodes,
        bodies=body_meshes,
        thickness_y=thickness_y,
        y0_nodes=y0_nodes,
        y1_nodes=y1_nodes,
    )


def verify_zero_mesh_overlap(
    mesh: AssemblyMesh,
    tol_area_mm2: float = 1e-5,
) -> Dict[str, float]:
    """Compute pairwise 2D front-face meshed overlap area (mm^2) across all bodies.

    Returns a dict of `bodyA_vs_bodyB -> overlap_mm2` for every pair exceeding `tol_area_mm2`.
    """
    body_unions: Dict[str, Polygon | MultiPolygon] = {}
    for bname, bm in mesh.bodies.items():
        elem_polys = []
        for q in bm.front_quads:
            pts = [(mesh.nodes[n][0], mesh.nodes[n][2]) for n in q]
            elem_polys.append(Polygon(pts).buffer(0))
        for t in bm.front_tris:
            pts = [(mesh.nodes[n][0], mesh.nodes[n][2]) for n in t]
            elem_polys.append(Polygon(pts).buffer(0))
        body_unions[bname] = unary_union(elem_polys).buffer(0) if elem_polys else Polygon()

    overlaps: Dict[str, float] = {}
    names = sorted(body_unions)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            inter = body_unions[a].intersection(body_unions[b])
            if not inter.is_empty and inter.area > tol_area_mm2:
                overlaps[f"{a}_vs_{b}"] = round(float(inter.area), 6)
    return overlaps


def extract_section_from_stls(
    stl_paths: Dict[str, str | Path],
    plane_origin: Sequence[float],
    outward_normal: Sequence[float],
    clip_box: Tuple[float, float, float, float],
    simplify_tol: float = 0.002,
    min_area: float = 1e-3,
) -> Dict[str, List[PolygonSpec]]:
    """Slice 3D STL meshes on a vertical plane spanned by outward_normal and +Z.

    Returns a mapping body_key -> list of cleaned PolygonSpec in local (x_outward, z) mm.
    """
    import trimesh

    n = np.array([float(outward_normal[0]), float(outward_normal[1]), 0.0], dtype=float)
    n /= np.linalg.norm(n)
    t = np.array([-n[1], n[0], 0.0], dtype=float)
    p0 = np.array([float(plane_origin[0]), float(plane_origin[1]), 0.0], dtype=float)
    T = np.eye(4)
    T[:3, :3] = np.array([n, [0.0, 0.0, 1.0], t])
    T[:3, 3] = -T[:3, :3] @ p0

    clip = sbox(*clip_box)
    result: Dict[str, List[PolygonSpec]] = {}
    for key, path in stl_paths.items():
        mesh = trimesh.load(str(path))
        sec = mesh.section(plane_origin=p0, plane_normal=t)
        if sec is None:
            result[key] = []
            continue
        p2, _ = sec.to_2D(to_2D=T)
        out_polys: List[PolygonSpec] = []
        for raw_poly in p2.polygons_full:
            clipped = raw_poly.buffer(0).intersection(clip)
            if clipped.is_empty:
                continue
            geoms = list(clipped.geoms) if isinstance(clipped, MultiPolygon) else [clipped]
            for g in geoms:
                if not isinstance(g, Polygon) or g.area < min_area:
                    continue
                gs = g.simplify(simplify_tol, preserve_topology=True)
                if not isinstance(gs, Polygon) or gs.area < min_area:
                    continue
                ext = _clean_ring(list(gs.exterior.coords), tol=0.001)
                holes = [_clean_ring(list(h.coords), tol=0.001) for h in gs.interiors]
                holes = [h for h in holes if len(h) >= 3]
                if len(ext) >= 3:
                    out_polys.append(PolygonSpec(exterior=ext, holes=holes))
        result[key] = out_polys
    return result


def _horizontal_minkowski_dilate(geom: Polygon | MultiPolygon, r: float) -> Polygon | MultiPolygon:
    """Exact continuous horizontal-only Minkowski sum: geom (+) [-r, +r] x {0}.

    Preserves all Z heights to machine precision and never shatters thin ribs even when
    r exceeds the rib thickness!
    """
    if r <= 0.0 or geom.is_empty:
        return geom
    parts = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
    swept = [geom]
    for p in parts:
        if not isinstance(p, Polygon) or p.is_empty:
            continue
        rings = [list(p.exterior.coords)] + [list(h.coords) for h in p.interiors]
        for ring in rings:
            for i in range(len(ring) - 1):
                x0, z0 = ring[i]
                x1, z1 = ring[i + 1]
                if abs(z1 - z0) < 1e-9:
                    continue
                # Continuous horizontal sweep of edge segment [(x0,z0), (x1,z1)] by [-r, +r]
                quad = Polygon([
                    (x0 - r, z0),
                    (x0 + r, z0),
                    (x1 + r, z1),
                    (x1 - r, z1),
                ]).buffer(0)
                if not quad.is_empty and quad.area > 0.0:
                    swept.append(quad)
    return unary_union(swept).buffer(0)


def _horizontal_minkowski_erode(geom: Polygon | MultiPolygon, r: float) -> Polygon | MultiPolygon:
    """Exact continuous horizontal-only Minkowski erosion: geom (-) [-r, +r] x {0}.

    Uses duality A (-) B = A \\ ((Box \\ A) (+) B), shrinking ONLY horizontal widths
    while preserving every vertical Z height identically.
    """
    if r <= 0.0 or geom.is_empty:
        return geom
    xmin, zmin, xmax, zmax = geom.bounds
    pad_x = 2.0 * r + 1.0
    pad_z = 1.0
    env = sbox(xmin - pad_x, zmin - pad_z, xmax + pad_x, zmax + pad_z)
    comp = env.difference(geom).buffer(0)
    comp_dil = _horizontal_minkowski_dilate(comp, r)
    return geom.difference(comp_dil).buffer(0)


def apply_xy_swell_to_polygons(
    polys: Sequence[PolygonSpec],
    swell_mm: float,
    x_clip_min: Optional[float] = None,
    protect_polys: Optional[Sequence[PolygonSpec]] = None,
    protect_clearance: float = 0.004,
) -> List[PolygonSpec]:
    """Apply exact horizontal-only FDM XY swell (+) or shrink (-) to 2D polygons.

    Preserves all Z layer heights identically for both positive and negative swell,
    and never shatters thin ribs even when |swell_mm| exceeds rib width.
    Optionally subtracts `protect_polys` (e.g., co-printed TPU cavities) so swelling
    PETG never creates artificial initial interpenetration inside co-printed pockets.
    """
    if abs(swell_mm) < 1e-6:
        return list(polys)

    protect_union = None
    if protect_polys:
        p_shapes = [Polygon(p.exterior, p.holes).buffer(0) for p in protect_polys]
        if p_shapes:
            protect_union = unary_union(p_shapes).buffer(protect_clearance, join_style=2)

    # Union same-body polygons before horizontal Minkowski swell so close sub-polygons
    # (gap < 2 * swell) merge cleanly and never create internal self-overlaps!
    raw_parts = [Polygon(ps.exterior, ps.holes).buffer(0) for ps in polys]
    raw_parts = [p for p in raw_parts if not p.is_empty and p.area >= 1e-6]
    if not raw_parts:
        return []
    combined = unary_union(raw_parts).buffer(0)
    if swell_mm > 0.0:
        modified = _horizontal_minkowski_dilate(combined, swell_mm)
    else:
        modified = _horizontal_minkowski_erode(combined, -swell_mm)
    if x_clip_min is not None and not modified.is_empty:
        b = modified.bounds
        modified = modified.intersection(sbox(x_clip_min, b[1] - 1.0, b[2] + 1.0, b[3] + 1.0)).buffer(0)
    if protect_union is not None and not protect_union.is_empty and not modified.is_empty:
        modified = modified.difference(protect_union).buffer(0)

    out: List[PolygonSpec] = []
    geoms = list(modified.geoms) if isinstance(modified, MultiPolygon) else [modified]
    for g in geoms:
        if not isinstance(g, Polygon) or g.area < 1e-4:
            continue
        gs = g.simplify(0.001, preserve_topology=True)
        if not isinstance(gs, Polygon) or gs.area < 1e-4:
            continue
        ext = _clean_ring(list(gs.exterior.coords), tol=0.001)
        holes = [_clean_ring(list(h.coords), tol=0.001) for h in gs.interiors]
        if len(ext) >= 3:
            out.append(PolygonSpec(exterior=ext, holes=[h for h in holes if len(h) >= 3]))
    return out
