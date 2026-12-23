"""Assembly fit checks on the committed STLs and KiCad boards.

Every fit is measured as the real minimum gap between meshes. A nominal pass
requires no overlap. The tolerance pass requires TOL of clearance, so a
printed part that comes out TOL fat everywhere still clears its neighbour.
"""
import os
import re
from pathlib import Path

import manifold3d
import numpy as np
import shapely
import trimesh
from shapely import affinity
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from checks import fail, ok
from checks.pcb import parse_actual_edge_cuts_poly, rrect
from board_data import (
    CAP, CAP_H, CAP_R, COVER_T, FLOOR_T, FP_3D_DIMS, FP_3D_EXTRA, MAG_POS_L, PCB_T, PG1316_ROOF_H, ROOT,
    SKIP_FP_PREFIXES, SLAB_H,
)

TOL = 0.15             # printed parts may come out this much fat on every face
OVERLAP_EPS = 1e-3     # mm^3 of mesh-faceting noise accepted as "no overlap"
SEARCH = 2.0           # min_gap search radius; reported gaps saturate here
PCB_TOP = FLOOR_T + PCB_T
TPU_BASE_Z = 5.25      # Bottom of TPU keycover outer perimeter wall
TPU_CEIL_Z = 6.36      # Underside plunger boss & trough ceiling (+0.210 mm over 6.15 mm caps)
TPU_TOP_Z = 6.86       # Exterior TPU bellows crest height (+0.280 mm / +0.140 mm per side folded clearance to SLAB_H=7.00)
TPU_DOME_H = round(TPU_TOP_Z - TPU_BASE_Z, 4)  # 1.61 mm
TPU_WAVE0_R = 4.27     # Wave-0 45-deg V-groove apex radius (3.55 + 0.5 * 1.44)
TPU_WAVE1_R = 5.71     # Wave-1 45-deg V-groove apex radius (3.55 + 1.5 * 1.44)
TPU_PERIM_APEX_IN = 0.79  # Perimeter edge-relief V-groove apex offset inward from outer wall (0.45 + 0.34)
TPU_BOSS_Z_MAX = 6.39  # Max allowed plunger boss bottom Z (nominal 6.36 mm)
TPU_BOSS_MIN_T = 0.50  # Min allowed plunger boss thickness (nominal 0.500 mm)
TPU_TROUGH_MIN_T = 0.155  # Min allowed 2x0.08 mm trough roof thickness (nominal 0.160 mm)
FOLDED_MAX = 14.0      # folded shell stack target
# 0 and 180 deg are the stops where the halves are meant to meet.
SWEEP_ANGLES = (0, 15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 177, 179, 180)
STOP_MARGIN = 15
# Filament hinge pins: (name, outer end beyond the shell, blind stop it seats on).
HINGE_PINS = (("lower", -5.0, 40.19), ("upper", 118.0, 57.81))
HINGE_PIN_D = 1.75
# Blind stops between the pin bores and the FFC chamber: (y0, y1), solid end to end.
HINGE_STOPS = ((40.22, 40.98), (57.02, 57.78))
# Parts printed together as one multi-material object, in their shared STL frame.
CO_PRINTS = (("fold60_right_cover.stl", "fold60_tpu_aux_seal.stl"),)

# Deliberate transitional fits below TOL: label -> (floor in mm, reason).
# Each still has to clear its floor, and every run prints the rationale.
KNOWN_TIGHT = {
    "lower hinge pin bore": (0.12, "deliberate zero-slop transitional fit: Ø1.75 filament in Ø2.00 teardrop bore (0.125 mm nom radial, 0.933 mm crown wall; ream if needed)"),
    "upper hinge pin bore": (0.12, "deliberate zero-slop transitional fit: Ø1.75 filament in Ø2.00 teardrop bore (0.125 mm nom radial, 0.933 mm crown wall; ream if needed)"),
}


TIGHT = {}


def load_m(fn):
    return trimesh.load(os.path.join(ROOT, "stls", fn), force="mesh")


def solid(mesh):
    return manifold3d.Manifold(manifold3d.Mesh(
        vert_properties=np.asarray(mesh.vertices, np.float32),
        tri_verts=np.asarray(mesh.faces, np.uint32)))


def rot_y(deg, cx=0.0, cz=SLAB_H):
    T1 = trimesh.transformations.translation_matrix([-cx, 0, -cz])
    R = trimesh.transformations.rotation_matrix(np.radians(deg), [0, 1, 0])
    T2 = trimesh.transformations.translation_matrix([cx, 0, cz])
    return T2 @ R @ T1


def moved(part, matrix):
    return part.transform(np.asarray(matrix[:3, :4], np.float64))


def extrude(poly, z0, height):
    parts = getattr(poly, "geoms", [poly])
    mesh = trimesh.util.concatenate([trimesh.creation.extrude_polygon(p, height=height) for p in parts])
    mesh.apply_translation([0.0, 0.0, z0])
    return solid(mesh)


def gap(a, b):
    """Real minimum clearance in mm, or minus the overlap volume in mm^3."""
    if a.is_empty() or b.is_empty():
        fail("Empty mesh in a fit check")
    overlap = (a ^ b).volume()
    if overlap > OVERLAP_EPS:
        return -overlap
    return a.min_gap(b, SEARCH)


def require(label, a, b, need=TOL):
    g = gap(a, b)
    if g < 0:
        fail(f"{label}: parts overlap by {-g:.4f} mm^3")
    if g < need - 1e-4:
        floor, reason = KNOWN_TIGHT.get(label, (need, ""))
        if g < floor - 1e-4:
            fail(f"{label}: {g:.3f} mm clearance, needs {floor:.2f} mm")
        TIGHT[label] = min(g, TIGHT.get(label, g))
    return g


def seated_mesh(fn, height, z):
    """Return a trimesh copy of a part printed upside down in its installed pose."""
    mesh = load_m(fn)
    mesh.apply_translation([0, 0, -height])
    mesh.apply_transform(rot_y(-180, 0, 0))
    mesh.apply_translation([0, 0, z])
    return mesh


def seated(fn, height, z):
    """Place a part printed upside down into its installed position."""
    return solid(seated_mesh(fn, height, z))


def expected_stls():
    """Every STL the 3D preview loads."""
    with open(os.path.join(ROOT, "tools/fold60-3d.js"), encoding="utf-8") as f:
        js = f.read()
    return sorted(set(re.findall(r'"\.\./stls/([\w.-]+\.stl)"', js)))


def has_zero_area(mesh):
    return len(mesh.faces) == 0 or mesh.area_faces.min() <= 1e-12


def verify_stl_files():
    print("\n=== (d) STL meshes ===")
    names = expected_stls()
    if not names:
        fail("tools/fold60-3d.js lists no STLs")
    for name in names:
        path = os.path.join(ROOT, "stls", name)
        if not os.path.exists(path):
            fail(f"Missing STL: stls/{name}")
        raw = trimesh.load(path, force="mesh", process=False)
        if has_zero_area(raw):
            fail(f"{name} has zero-area triangles")
        mesh = trimesh.load(path, force="mesh")
        if not mesh.is_volume:
            fail(f"{name} is not a closed 2-manifold solid")
        ext = mesh.extents
        ok(f"{name:34s} closed solid, {ext[0]:6.2f} x {ext[1]:6.2f} x {ext[2]:5.2f} mm")
    for a, b in CO_PRINTS:
        require(f"{a} co-printed with {b}", solid(load_m(a)), solid(load_m(b)), need=0.0)
    ok(f"Co-printed parts do not overlap: {', '.join(' + '.join(pair) for pair in CO_PRINTS)}")


def board_outline(side, board):
    """Real Edge.Cuts outline and the NPTH holes drilled through it."""
    path = Path(ROOT) / f"ergogen/output/pcbs/fold60_{side}.kicad_pcb"
    outline = parse_actual_edge_cuts_poly(str(path))
    holes = unary_union([Point(p["ex"], p["ey"]).buffer(p["drill"] / 2.0, 64)
                         for f in board["fps"] for p in f["pads"] if p["type"] == "np_thru_hole"])
    return outline, holes


def verify_pcb(side, board, shell, cover, keycover):
    outline, holes = board_outline(side, board)
    seated = extrude(outline.difference(holes), FLOOR_T, PCB_T)
    for label, part in (("shell", shell), ("cover", cover), ("keycover", keycover)):
        require(f"{side} seated PCB vs {label}", seated, part, need=0.0)
    # Lateral clearance while it drops in: start 2*TOL above the floor it rests
    # on. Edge and stake holes are measured separately so each keeps its floor.
    edge = extrude(outline.difference(holes.buffer(1.0)), FLOOR_T + 2 * TOL, 15.0)
    rims = extrude(outline.intersection(holes.buffer(1.0)).difference(holes), FLOOR_T + 2 * TOL, 15.0)
    return min(require(f"{side} PCB edge drop-in", edge, shell), require("PCB stake holes", rims, shell))


def component_bodies(board):
    for f in board["fps"]:
        if f["name"].startswith(SKIP_FP_PREFIXES):
            continue
        if f["name"] not in FP_3D_DIMS:
            fail(f"No body envelope for {f['ref']} ({f['name']}) in FP_3D_DIMS")
        ox, oy, wx, wy, h = FP_3D_DIMS[f["name"]]
        if f["name"] == "custom:USB_C_HRO_TYPE-C-31-M-12":
            # Stadium barrel, axis along Y, on a 0.05 mm standoff.
            body = trimesh.creation.extrude_polygon(rrect(0.0, 0.0, wx, h, 1.0), height=wy)
            body.apply_transform(trimesh.transformations.rotation_matrix(np.radians(-90), [1, 0, 0]))
            body.apply_translation([f["ex"], f["ey"] - wy / 2.0, PCB_TOP + 0.05 + h / 2.0])
        else:
            body = trimesh.creation.box([wx, wy, h])
            body.apply_translation([ox, oy, 0.0])
            body.apply_transform(trimesh.transformations.rotation_matrix(np.radians(f["rot"]), [0, 0, 1]))
            body.apply_translation([f["ex"], f["ey"], PCB_TOP + h / 2.0])
        pieces = [body]
        if f["name"] in FP_3D_EXTRA:
            ex, ey, ewx, ewy, ez, eh = FP_3D_EXTRA[f["name"]]
            extra = trimesh.creation.box([ewx, ewy, eh])
            extra.apply_translation([ex, ey, 0.0])
            extra.apply_transform(trimesh.transformations.rotation_matrix(np.radians(f["rot"]), [0, 0, 1]))
            extra.apply_translation([f["ex"], f["ey"], PCB_TOP + ez + eh / 2.0])
            pieces.append(extra)
        # Each piece swept straight up: the shell must not overhang it.
        sweeps = [trimesh.convex.convex_hull(np.vstack([m.vertices, m.vertices + [0.0, 0.0, 12.0]])) for m in pieces]
        yield f["ref"], union(pieces), union(sweeps)


def union(meshes):
    out = solid(meshes[0])
    for mesh in meshes[1:]:
        out = out + solid(mesh)
    return out


def keycaps(board):
    """Cap envelope from the switch roof (lowest pressed position) to the cap top."""
    for f in board["fps"]:
        if "CPG1316" in f["name"]:
            cap = affinity.translate(affinity.rotate(rrect(0, 0, CAP, CAP, CAP_R), f["rot"], origin=(0, 0)), f["ex"], f["ey"])
            yield f["ref"], extrude(cap, PCB_TOP + PG1316_ROOF_H, CAP_H - PG1316_ROOF_H)


def verify_half(side, board, shell, cover, keycover):
    worst = {}

    def track(key, ref, g):
        if key not in worst or g < worst[key][1]:
            worst[key] = (ref, g)

    # Parts that sit on or clamp each other: nominal only.
    for label, a, b in (("cover on shell", cover, shell), ("keycover under cover", keycover, cover),
                        ("keycover on shell", keycover, shell)):
        track(label, "", require(f"{side} {label}", a, b, need=0.0))

    track("PCB drop-in", "", verify_pcb(side, board, shell, cover, keycover))

    for ref, body, sweep in component_bodies(board):
        track("part vs cover", ref, require(f"{side} {ref} vs cover", body, cover))
        track("part vs keycover", ref, require(f"{side} {ref} vs keycover", body, keycover))
        track("part drop-in", ref, require(f"{side} {ref} drop-in past shell", sweep, shell))

    for ref, cap in keycaps(board):
        track("cap vs shell", ref, require(f"{side} {ref} cap vs shell", cap, shell))
        track("cap vs cover", ref, require(f"{side} {ref} cap vs cover", cap, cover))
        track("cap vs keycover", ref, require("keycover around cap", cap, keycover))

    ok(f"{side.capitalize()} half fits (minimum gap, needs {TOL:.2f} mm unless nominal): " + ", ".join(
        f"{k} {g:.3f}" + (f" ({ref})" if ref else "") for k, (ref, g) in worst.items()))


def verify_hinge(shells):
    radial = SEARCH
    for name, outer, stop in HINGE_PINS:
        # The pin seats against its blind stop; trim the gauge there so only
        # the radial bore clearance is measured against TOL.
        trimmed = stop - 2 * TOL if stop > outer else stop + 2 * TOL
        require(f"{name} hinge pin seated", pin(outer, stop), shells, need=0.0)
        radial = min(radial, require(f"{name} hinge pin bore", pin(outer, trimmed), shells))
    for y0, y1 in HINGE_STOPS:
        stop = pin(y0, y1)
        filled = (stop ^ shells).volume() / stop.volume()
        if filled < 0.99:
            fail(f"Hinge blind stop at y {y0:.2f}..{y1:.2f} is only {100 * filled:.1f}% solid")
    ok(f"Ø{HINGE_PIN_D:.2f} mm hinge pins seat on solid blind stops, radial bore clearance {radial:.3f} mm")


def pin(y0, y1):
    mesh = trimesh.creation.cylinder(radius=HINGE_PIN_D / 2.0, height=abs(y1 - y0), sections=96)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.radians(90), [1, 0, 0]))
    mesh.apply_translation([0.0, (y0 + y1) / 2.0, SLAB_H])
    return solid(mesh)


def verify_fold(left, right):
    report = []
    for ang in SWEEP_ANGLES:
        folded = moved(right, rot_y(-ang))
        need = TOL if STOP_MARGIN <= ang <= 180 - STOP_MARGIN else 0.0
        report.append(f"{ang}°:{require(f'fold sweep at {ang} deg', left, folded, need=need):.3f}")
    ok(f"Fold sweep, half-to-half gap in mm (needs {TOL:.2f} mm away from the 0/180° stops): " + " ".join(report))

    stack = left + moved(right, rot_y(-180))
    lo, hi = stack.bounding_box()[:3], stack.bounding_box()[3:]
    thick = hi[2] - lo[2]
    if thick > FOLDED_MAX + 1e-3:
        fail(f"Folded stack is {thick:.2f} mm thick (> {FOLDED_MAX:.1f} mm)")
    ok(f"Folded envelope {hi[0] - lo[0]:.2f} x {hi[1] - lo[1]:.2f} x {thick:.2f} mm (<= {FOLDED_MAX:.1f} mm thick)")


def verify_flat_bottom(side, mesh):
    """Shell underside must be flat on z=0 with no recessed foot wells or scribes."""
    z_min = float(mesh.bounds[0][2])
    if abs(z_min) > 1e-4:
        fail(f"{side} shell bottom z_min={z_min:.4f} mm (expected 0.0000 mm)")
    nz = mesh.face_normals[:, 2]
    zc = mesh.triangles_center[:, 2]
    pockets = (nz < -0.9) & (zc > 1e-3) & (zc < FLOOR_T - 1e-3)
    if np.any(pockets):
        area = float(mesh.area_faces[pockets].sum())
        fail(f"{side} shell has recessed underside pocket(s) between z=0 and {FLOOR_T:.2f} mm ({area:.2f} mm^2)")
    z0_mask = (nz < -0.99) & (np.abs(zc) <= 1e-3)
    z0_tris = mesh.triangles[z0_mask][:, :, :2]
    if len(z0_tris) == 0:
        fail(f"{side} shell has no flat z=0 bottom faces")
    z0_poly = unary_union([Polygon(t) for t in z0_tris]).buffer(0)
    parts = list(z0_poly.geoms) if hasattr(z0_poly, "geoms") else [z0_poly]
    main = max(parts, key=lambda g: g.area)
    outer = Polygon(main.exterior)
    inner = outer.buffer(-0.25)
    angled = (nz < -0.1) & (zc > 1e-3) & (zc < FLOOR_T - 1e-3)
    for center in mesh.triangles_center[angled]:
        if inner.contains(Point(float(center[0]), float(center[1]))):
            fail(f"{side} shell has angled underside scribe/recess at ({center[0]:.1f}, {center[1]:.1f}, {center[2]:.2f})")
    z0_area = float(mesh.area_faces[z0_mask].sum())
    ok(f"{side.capitalize()} shell bottom: flat z=0 ({z0_area:.1f} mm^2), 0 underside pockets/scribes in 0..{FLOOR_T:.2f} mm")


def _local_xy_shadow(mesh, cx, cy, radius, z_min):
    """Exact XY projection of mesh triangles with z_max >= z_min overlapping the local box."""
    tris = mesh.triangles
    mask = (
        (tris[:, :, 2].max(axis=1) >= z_min)
        & (tris[:, :, 0].max(axis=1) >= cx - radius)
        & (tris[:, :, 0].min(axis=1) <= cx + radius)
        & (tris[:, :, 1].max(axis=1) >= cy - radius)
        & (tris[:, :, 1].min(axis=1) <= cy + radius)
    )
    polys = [Polygon(t) for t in tris[mask][:, :, :2]]
    polys = [p for p in polys if p.is_valid and p.area > 1e-10]
    return unary_union(polys).buffer(0) if polys else Polygon()


def verify_rear_magnet_spill_seal(side, shell_mesh, cover_mesh, keycover_mesh):
    """Verify zero top-down daylight aperture and >= 0.20 mm TPU clamping overlap at MAG(±106.5, 109.0)."""
    sign = 1.0 if side == "left" else -1.0
    mx, my = -106.5 * sign, 109.0
    patch = Point(mx, my).buffer(6.0)
    shell_env = _local_xy_shadow(shell_mesh, mx, my, 6.5, z_min=0.0).intersection(patch)
    cov_xy = _local_xy_shadow(cover_mesh, mx, my, 6.5, z_min=SLAB_H - COVER_T - 0.05).intersection(patch)
    kc_xy = _local_xy_shadow(keycover_mesh, mx, my, 6.5, z_min=2.50).intersection(patch)
    daylight = shell_env.difference(cov_xy).difference(kc_xy)
    if daylight.area > 1e-4:
        fail(f"{side} rear magnet MAG({mx:.1f}, {my:.1f}) spill-seal breach: {daylight.area:.4f} mm^2 top-down daylight aperture")
    kw_open = shell_env.difference(cov_xy)
    r_kw = Point(mx, my).distance(kw_open)
    r_kc = Point(mx, my).distance(kc_xy)
    overlap = r_kw - r_kc
    if overlap < 0.20 - 1e-4:
        fail(f"{side} rear magnet MAG({mx:.1f}, {my:.1f}) TPU clamping overlap {overlap:.3f} mm (< 0.20 mm)")
    ok(f"{side.capitalize()} rear-magnet spill seal MAG({mx:.1f}, {my:.1f}): 0.0000 mm^2 daylight, +{overlap:.3f} mm TPU clamping overlap")


def _full_xy_shadow(mesh, z_min):
    """Exact XY projection of all mesh triangles with z_max >= z_min."""
    tris = mesh.triangles
    mask = tris[:, :, 2].max(axis=1) >= z_min
    polys = [Polygon(t) for t in tris[mask][:, :, :2]]
    polys = [p for p in polys if p.is_valid and p.area > 1e-10]
    if not polys:
        return Polygon()
    try:
        return unary_union(polys).buffer(0)
    except shapely.errors.GEOSException:
        return shapely.union_all(polys, grid_size=1e-5).buffer(0)


def verify_alpha_thumb_divider(side, shell_mesh, cover_mesh, keycover_mesh, min_divider_w=3.00):
    """Verify the Option B wrap-around top cover splits Alpha and Thumb into two fully framed wells
    separated by a solid rigid divider bar (>= 3.00 mm; ~3.12 mm nominal / ~7 PETG perimeters),
    with a monolithic TPU keycover sealing both wells with 0.0000 mm^2 top-down daylight aperture.
    """
    n_comp = len(keycover_mesh.split(only_watertight=False))
    if n_comp != 1:
        fail(f"{side} TPU keycover must be monolithic (1 body), found {n_comp} disconnected parts")
    shell_xy = _full_xy_shadow(shell_mesh, z_min=0.0)
    shell_parts = list(shell_xy.geoms) if hasattr(shell_xy, "geoms") else [shell_xy]
    shell_outer = Polygon(max(shell_parts, key=lambda g: g.area).exterior)
    cov_xy = _full_xy_shadow(cover_mesh, z_min=SLAB_H - COVER_T - 0.05)
    kc_xy = _full_xy_shadow(keycover_mesh, z_min=2.50)

    openings_geom = shell_outer.buffer(-2.5).difference(cov_xy)
    opening_parts = list(openings_geom.geoms) if hasattr(openings_geom, "geoms") else [openings_geom]
    wells = sorted([p for p in opening_parts if p.area > 500.0], key=lambda p: p.centroid.y)
    if len(wells) != 2:
        fail(
            f"{side} top cover expected 2 framed keywell openings (Alpha + Thumb) separated by a solid divider bar, "
            f"found {len(wells)} opening(s) > 500 mm^2"
        )
    thumb_well, alpha_well = wells
    div_w = alpha_well.distance(thumb_well)
    if div_w < min_divider_w - 1e-4:
        fail(f"{side} alpha-thumb cover divider width {div_w:.3f} mm < {min_divider_w:.2f} mm")

    # Zero top-down daylight aperture across Alpha well, Thumb well, and >= 0.20 mm TPU clamping skirt under the cover!
    cov_parts = list(cov_xy.geoms) if hasattr(cov_xy, "geoms") else [cov_xy]
    cov_outer = Polygon(max(cov_parts, key=lambda g: g.area).exterior)
    daylight = alpha_well.union(thumb_well).difference(kc_xy)
    if daylight.area > 1e-4:
        fail(f"{side} two-well TPU keycover daylight aperture breach: {daylight.area:.4f} mm^2")
    clamp_gap = alpha_well.union(thumb_well).buffer(0.20).intersection(cov_outer).difference(kc_xy)
    if clamp_gap.area > 1e-4:
        fail(f"{side} two-well TPU keycover < 0.20 mm clamping overlap breach: {clamp_gap.area:.4f} mm^2")
    ok(
        f"{side.capitalize()} two-well cover divider: 2 framed wells (Alpha {alpha_well.area:.0f} mm^2, "
        f"Thumb {thumb_well.area:.0f} mm^2), solid divider={div_w:.3f} mm (>= {min_divider_w:.2f} mm), "
        f"monolithic TPU keycover, 0.0000 mm^2 daylight, >= 0.20 mm clamping overlap"
    )


def verify_keycover_bellows(side, board, keycover_mesh):
    """Verify 2-wave 45-deg circular bellows, central plunger bosses, perimeter relief wave,
    unbroken >= 0.155 mm roof across all azimuths, zero degenerates, and folded Z <= 6.86 mm."""
    try:
        import rtree  # noqa: F401
    except ImportError as exc:
        raise ImportError(
            "verify_keycover_bellows requires 'rtree' for trimesh raycasting; "
            "install with: python3 -m pip install rtree"
        ) from exc

    degen = int((keycover_mesh.area_faces < 1e-10).sum())
    if degen > 0:
        fail(f"{side} TPU keycover has {degen} degenerate triangle(s)")
    z_max = float(keycover_mesh.bounds[1][2])
    if z_max > TPU_TOP_Z + 1e-3:
        fail(f"{side} TPU keycover top z={z_max:.4f} mm exceeds {TPU_TOP_Z:.2f} mm folded envelope")
    if z_max < TPU_TOP_Z - 0.02:
        fail(f"{side} TPU keycover top z={z_max:.4f} mm is recessed below expected {TPU_TOP_Z:.2f} mm bed-flat crests")

    # Multi-azimuth vertical raycasts over all 31 keys per half:
    #   - center (r=0): central plunger boss bottom <= 6.39 mm & thickness >= 0.50 mm
    #   - Wave 0 (r=4.27 mm) and Wave 1 (r=5.71 mm) at 72 uniform azimuths (5-deg spacing):
    #     0 pinholes, V-groove apex <= TPU_TOP_Z - 0.28 mm, trough roof >= 0.155 mm
    #   - Perimeter edge-relief wave (A1, 0.79 mm inward from outer top wall, 0.5 mm spacing):
    #     0 pinholes, V-groove apex <= TPU_TOP_Z - 0.28 mm, trough roof >= 0.155 mm
    key_fps = [f for f in board["fps"] if "CPG1316" in f["name"]]
    azimuths = np.linspace(0.0, 2.0 * np.pi, 72, endpoint=False)
    n_az = len(azimuths)
    rays_per_key = 1 + 2 * n_az

    origins = []
    for f in key_fps:
        cx, cy = float(f["ex"]), float(f["ey"])
        origins.append([cx, cy, 8.0])
        for r_wave in (TPU_WAVE0_R, TPU_WAVE1_R):
            for ang in azimuths:
                origins.append([cx + r_wave * float(np.cos(ang)), cy + r_wave * float(np.sin(ang)), 8.0])

    # Sample perimeter edge-relief wave apex along outer keywell loops at z_world = TPU_TOP_Z - 0.02 mm.
    perim_pts = []
    sec = keycover_mesh.section(plane_origin=[0.0, 0.0, TPU_TOP_Z - 0.02], plane_normal=[0.0, 0.0, 1.0])
    if sec is not None:
        p2d, to3d = sec.to_2D()
        mat = [to3d[0, 0], to3d[0, 1], to3d[1, 0], to3d[1, 1], to3d[0, 3], to3d[1, 3]]
        outer_shells = []
        for p in p2d.polygons_full:
            ext_poly = Polygon(affinity.affine_transform(p, mat).exterior).buffer(0)
            if ext_poly.area > 500.0:
                outer_shells.append(ext_poly)
        if outer_shells:
            outer_u = unary_union(outer_shells).buffer(0)
            inset = outer_u.buffer(-TPU_PERIM_APEX_IN)
            inset_polys = list(inset.geoms) if hasattr(inset, "geoms") else ([inset] if not inset.is_empty else [])
            for poly in inset_polys:
                ring = poly.exterior
                n_samp = max(120, int(np.ceil(ring.length / 0.5)))
                for s in np.linspace(0.0, ring.length, n_samp, endpoint=False):
                    pt = ring.interpolate(float(s))
                    perim_pts.append((float(pt.x), float(pt.y)))
    perim_start = len(origins)
    for px, py in perim_pts:
        origins.append([px, py, 8.0])

    origins = np.asarray(origins, dtype=float)
    dirs = np.tile(np.array([0.0, 0.0, -1.0]), (len(origins), 1))
    locs, idx_ray, _ = keycover_mesh.ray.intersects_location(origins, dirs)
    by_ray = {}
    for loc, r in zip(locs, idx_ray):
        by_ray.setdefault(int(r), []).append(float(loc[2]))

    min_t = 1e9
    max_groove_top = 0.0
    max_boss_bot = 0.0
    min_boss_t = 1e9
    for i, f in enumerate(key_fps):
        base = i * rays_per_key
        c_zs = sorted(by_ray.get(base, []))
        if len(c_zs) < 2:
            fail(f"{side} {f['ref']} key center has daylight pinhole (ray hits={len(c_zs)})")
        boss_bot = c_zs[0]
        boss_t = c_zs[-1] - c_zs[0]
        if boss_bot > TPU_BOSS_Z_MAX + 1e-3:
            fail(
                f"{side} {f['ref']} missing/recessed central plunger boss: "
                f"bottom z={boss_bot:.3f} mm (> {TPU_BOSS_Z_MAX:.2f} mm)"
            )
        if boss_t < TPU_BOSS_MIN_T - 1e-3:
            fail(
                f"{side} {f['ref']} central plunger boss too thin: "
                f"{boss_t:.3f} mm (< {TPU_BOSS_MIN_T:.2f} mm)"
            )
        max_boss_bot = max(max_boss_bot, boss_bot)
        min_boss_t = min(min_boss_t, boss_t)

        for w_idx, w_name in enumerate(("Wave0", "Wave1")):
            for a_idx in range(n_az):
                g_zs = sorted(by_ray.get(base + 1 + w_idx * n_az + a_idx, []))
                if len(g_zs) < 2:
                    fail(f"{side} {f['ref']} {w_name} bellows groove has daylight pinhole (ray hits={len(g_zs)})")
                g_thick = g_zs[-1] - g_zs[0]
                if g_thick < TPU_TROUGH_MIN_T - 1e-4:
                    fail(
                        f"{side} {f['ref']} {w_name} bellows trough roof too thin: "
                        f"{g_thick:.3f} mm (< {TPU_TROUGH_MIN_T:.3f} mm)"
                    )
                min_t = min(min_t, g_thick)
                max_groove_top = max(max_groove_top, g_zs[-1])

    if max_groove_top > TPU_TOP_Z - 0.28:
        fail(
            f"{side} TPU keycover missing circular bellows V-grooves "
            f"(groove top z={max_groove_top:.3f} mm, expected <= {TPU_TOP_Z - 0.28:.2f} mm)"
        )

    min_perim_t = 1e9
    max_perim_top = 0.0
    if len(perim_pts) < 40:
        fail(f"{side} TPU keycover perimeter edge-relief wave probe found only {len(perim_pts)} points")
    for k, (px, py) in enumerate(perim_pts):
        p_zs = sorted(by_ray.get(perim_start + k, []))
        if len(p_zs) < 2:
            fail(f"{side} perimeter edge-relief wave pinhole at ({px:.2f}, {py:.2f})")
        p_thick = p_zs[-1] - p_zs[0]
        if p_thick < TPU_TROUGH_MIN_T - 1e-4:
            fail(
                f"{side} perimeter edge-relief trough roof too thin at ({px:.2f}, {py:.2f}): "
                f"{p_thick:.3f} mm (< {TPU_TROUGH_MIN_T:.3f} mm)"
            )
        min_perim_t = min(min_perim_t, p_thick)
        max_perim_top = max(max_perim_top, p_zs[-1])
    if max_perim_top > TPU_TOP_Z - 0.28:
        fail(
            f"{side} TPU keycover missing perimeter edge-relief V-groove "
            f"(perimeter groove top z={max_perim_top:.3f} mm, expected <= {TPU_TOP_Z - 0.28:.2f} mm)"
        )

    ok(
        f"{side.capitalize()} TPU keycover bellows: {len(key_fps)} keys unbroken (0 pinholes), "
        f"z_max={z_max:.3f} mm (<= {TPU_TOP_Z:.2f}), boss z<={max_boss_bot:.3f} mm (t>={min_boss_t:.3f} mm), "
        f"W0/W1 groove z<={max_groove_top:.3f} mm (t>={min_t:.3f} mm), "
        f"perim wave ({len(perim_pts)} pts) t>={min_perim_t:.3f} mm, 0 degenerates"
    )


def verify_front_thumb_retention(side, shell_mesh, cover_mesh, keycover_mesh):
    """Verify Option C hardened front thumb TPU retention densely (<= 0.5 mm step across ALL 3 front segments, t0..t4):
    - Continuous 45-deg front shell locking groove (>= 0.50 mm deep, >= 1.00 mm outer PETG wall behind).
    - Continuous solid captive TPU front retention bead (>= 0.75 mm neck incl. S28 corner, >= 1.35 mm solid core,
      >= 0.45 mm positive undercut, <= 40.0 deg inverted flare slope, zero missing bead chunks).
    - Option C overlapping rigid PETG cover corner clamping baffles at both t0-West and t4-East dip ramps (z <= 5.20 mm).
    - Zero vertical ramp-foot spill-seal daylight slits at both t0-West (-99.94, 15.456) and t4-East (-9.40, 1.69).
    """
    sgn = 1.0 if side == "left" else -1.0
    l1 = float(np.hypot(24.65, 4.93))
    n1 = (-4.93 / l1, -24.65 / l1)
    l2 = float(np.hypot(45.21, 13.35))
    n2 = (-13.35 / l2, -45.21 / l2)

    # Dense <= 0.50 mm sampling across all 3 active front engagement segments (flat t4..t3, Seg1 t2, Seg2 t1..t0)
    stations = []
    for x in np.linspace(-44.5, -10.5, 69):
        stations.append((f"flat({x:.1f})", (float(x), 2.50 + 3.50), (0.0, -1.0)))
    for u in np.linspace(2.0, 23.0, 43):
        px = -45.25 - float(u) * (24.65 / l1)
        py = 2.50 + float(u) * (4.93 / l1)
        stations.append((f"seg1({u:.1f})", (px - 3.50 * n1[0], py - 3.50 * n1[1]), n1))
    for u in np.linspace(2.0, 29.0, 55):
        px = -69.90 - float(u) * (45.21 / l2)
        py = 7.43 + float(u) * (13.35 / l2)
        stations.append((f"seg2({u:.1f})", (px - 3.50 * n2[0], py - 3.50 * n2[1]), n2))

    # Batch-cast horizontal rays at all 167 stations x Z levels in one vectorized call per mesh!
    def batch_spans(mesh, z_levels):
        origins = []
        dirs = []
        for _, (ox_l, oy), (nx_l, ny) in stations:
            ox, nx = ox_l * sgn, nx_l * sgn
            for z in z_levels:
                origins.append([ox, oy, z])
                dirs.append([nx, ny, 0.0])
        origins = np.asarray(origins, dtype=float)
        dirs = np.asarray(dirs, dtype=float)
        locs, idx_ray, _ = mesh.ray.intersects_location(origins, dirs)
        by_ray = {}
        for loc, r in zip(locs, idx_ray):
            d = float(np.dot(loc[:2] - origins[r, :2], dirs[r, :2]))
            if d > 0.0:
                by_ray.setdefault(int(r), []).append(d)
        nz = len(z_levels)
        out = []
        for si in range(len(stations)):
            row = []
            for zi in range(nz):
                ds = sorted(by_ray.get(si * nz + zi, []))
                row.append([(ds[i], ds[i + 1]) for i in range(0, len(ds) - 1, 2)])
            out.append(row)
        return out

    sh_rows = batch_spans(shell_mesh, (4.65, 3.45))
    kc_rows = batch_spans(keycover_mesh, (4.65, 3.45, 4.46, 3.82))

    min_grv = 999.0
    min_outer = 999.0
    min_neck = 999.0
    min_core = 999.0
    min_undercut = 999.0
    max_slope_deg = 0.0

    for si, (lbl, _, _) in enumerate(stations):
        sh_lip, sh_grv = sh_rows[si]
        if not sh_lip or not sh_grv:
            fail(f"{side} front thumb {lbl}: missing shell front wall at z=4.65 or z=3.45")
        s_lip_in, s_lip_out = sh_lip[-1]
        s_grv_in, s_grv_out = sh_grv[-1]
        grv_depth = s_grv_in - s_lip_in
        outer_wall = s_grv_out - s_grv_in
        if grv_depth < 0.50 - 1e-3:
            fail(f"{side} front thumb {lbl}: shell front locking groove depth {grv_depth:.3f} mm (< 0.50 mm)")
        if outer_wall < 1.00 - 1e-3:
            fail(f"{side} front thumb {lbl}: shell outer PETG wall behind groove {outer_wall:.3f} mm (< 1.00 mm)")

        kc_465, kc_345, kc_446, kc_382 = kc_rows[si]
        kc_neck = [sp for sp in kc_465 if sp[1] < s_lip_out]
        kc_bead = [sp for sp in kc_345 if sp[1] < s_grv_out]
        if not kc_neck or not kc_bead:
            fail(f"{side} front thumb {lbl}: missing captive TPU front retention bead at z=4.65 or z=3.45")
        k_neck_t = kc_neck[-1][1] - kc_neck[-1][0]
        k_bead_in, k_bead_out = kc_bead[-1]
        k_core_t = k_bead_out - k_bead_in
        undercut = k_bead_out - s_lip_in
        if k_neck_t < 0.75 - 1e-3:
            fail(f"{side} front thumb {lbl}: TPU front retention neck thickness {k_neck_t:.3f} mm (< 0.75 mm)")
        if k_core_t < 1.35 - 1e-3:
            fail(f"{side} front thumb {lbl}: TPU front retention bead core thickness {k_core_t:.3f} mm (< 1.35 mm)")
        if undercut < 0.45 - 1e-3:
            fail(f"{side} front thumb {lbl}: TPU front bead positive undercut {undercut:.3f} mm (< 0.45 mm)")
        if s_grv_in - k_bead_out < 0.03:
            fail(f"{side} front thumb {lbl}: TPU front bead interferes with shell groove backwall (gap={s_grv_in - k_bead_out:.3f} mm)")

        kc_r446 = [sp for sp in kc_446 if sp[1] < s_grv_out]
        kc_r382 = [sp for sp in kc_382 if sp[1] < s_grv_out]
        if not kc_r446 or not kc_r382:
            fail(f"{side} front thumb {lbl}: missing TPU flare ramp at z=4.46 or z=3.82")
        slope_deg = float(np.degrees(np.arctan2(kc_r382[-1][1] - kc_r446[-1][1], 4.46 - 3.82)))
        if slope_deg > 40.0 + 0.05:
            fail(f"{side} front thumb {lbl}: TPU inverted flare slope {slope_deg:.2f} deg (> 40.0 deg)")

        min_grv = min(min_grv, grv_depth)
        min_outer = min(min_outer, outer_wall)
        min_neck = min(min_neck, k_neck_t)
        min_core = min(min_core, k_core_t)
        min_undercut = min(min_undercut, undercut)
        max_slope_deg = max(max_slope_deg, slope_deg)

    # Verify Option C overlapping rigid PETG cover corner clamping baffles at both t0-West and t4-East dip ramps.
    brow_z = {}
    for blbl, bx_l, by in (("t0-West", -102.1, 20.2), ("t4-East", -6.8, 5.0)):
        orig = np.array([[bx_l * sgn, by, 7.5]], dtype=float)
        dvec = np.array([[0.0, 0.0, -1.0]], dtype=float)
        locs, _, _ = cover_mesh.ray.intersects_location(orig, dvec)
        if len(locs) < 2:
            fail(f"{side} Option C {blbl} cover corner baffle missing at ({bx_l * sgn:.1f}, {by:.1f})")
        z_bot = float(min(loc[2] for loc in locs))
        if z_bot > 5.20 + 1e-3:
            fail(f"{side} Option C {blbl} cover corner baffle too shallow: z_bot={z_bot:.3f} mm (> 5.20 mm)")
        brow_z[blbl] = z_bot

    # Verify zero vertical ramp-foot spill-seal daylight slits at BOTH t0-West and t4-East transitions!
    for rlbl, rx_l, ry in (("t0-West", -99.94, 15.456), ("t4-East", -9.40, 1.69)):
        rx = rx_l * sgn
        xs = np.linspace(rx - 2.0, rx + 2.0, 81)
        ys = np.linspace(ry - 2.0, ry + 2.0, 81)
        gx, gy = np.meshgrid(xs, ys)
        pts = np.column_stack([gx.ravel(), gy.ravel(), np.full(gx.size, 8.0)])
        dirs = np.tile(np.array([0.0, 0.0, -1.0]), (len(pts), 1))

        def _top_z(mesh):
            locs, ridx, _ = mesh.ray.intersects_location(pts, dirs)
            tz = np.full(len(pts), -1.0)
            for loc, r in zip(locs, ridx):
                if loc[2] > tz[r]:
                    tz[r] = float(loc[2])
            return tz

        z_sh = _top_z(shell_mesh)
        z_cov = _top_z(cover_mesh)
        z_kc = _top_z(keycover_mesh)
        slits = (z_cov < 0.0) & (z_kc < 0.0) & (z_sh >= 0.0) & (z_sh < 4.60)
        if np.any(slits):
            n_slit = int(slits.sum())
            sp = pts[slits]
            fail(
                f"{side} ramp-foot spill-seal daylight slit at {rlbl} ({rx:.2f}, {ry:.2f}): "
                f"{n_slit} uncovered interior tray ray(s) across x=[{sp[:,0].min():.2f},{sp[:,0].max():.2f}], "
                f"y=[{sp[:,1].min():.2f},{sp[:,1].max():.2f}]"
            )

    ok(
        f"{side.capitalize()} Option C front thumb retention ({len(stations)} dense pts, t0..t4): groove>={min_grv:.3f} mm "
        f"(outer wall>={min_outer:.3f} mm), TPU neck>={min_neck:.3f} mm, bead core>={min_core:.3f} mm, "
        f"undercut>={min_undercut:.3f} mm, flare<={max_slope_deg:.2f} deg, cover corner brows "
        f"t0-West z={brow_z['t0-West']:.2f} / t4-East z={brow_z['t4-East']:.2f} mm, 0 ramp-foot daylight slits"
    )


def verify_assembly(left_pcb, right_pcb):
    verify_stl_files()
    print(f"\n=== (e) Assembly fits on real meshes (tolerance pass {TOL:.2f} mm) ===")
    halves = {}
    for side, board in (("left", left_pcb), ("right", right_pcb)):
        shell_mesh = load_m(f"fold60_{side}_shell.stl")
        verify_flat_bottom(side, shell_mesh)
        cover_mesh = seated_mesh(f"fold60_{side}_cover.stl", COVER_T - 0.25, SLAB_H - COVER_T)
        keycover_mesh = seated_mesh(f"fold60_tpu_keycover_{side}.stl", TPU_DOME_H, TPU_BASE_Z)
        verify_keycover_bellows(side, board, keycover_mesh)
        verify_front_thumb_retention(side, shell_mesh, cover_mesh, keycover_mesh)
        verify_rear_magnet_spill_seal(side, shell_mesh, cover_mesh, keycover_mesh)
        verify_alpha_thumb_divider(side, shell_mesh, cover_mesh, keycover_mesh)
        shell = solid(shell_mesh)
        cover = solid(cover_mesh)
        keycover = solid(keycover_mesh)
        verify_half(side, board, shell, cover, keycover)
        halves[side] = (shell, shell + cover + keycover)
    verify_hinge(halves["left"][0] + halves["right"][0])
    verify_fold(halves["left"][1], halves["right"][1])
    for label, g in TIGHT.items():
        floor, reason = KNOWN_TIGHT[label]
        print(f"  [TIGHT] {label}: {g:.3f} mm, floor {floor:.2f} mm: {reason}")
