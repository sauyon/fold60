"""Parametric 4-zone staggered PETG<->TPU through-hole interlock FEA model.

Models a symmetric periodic unit cell of the 4-zone interpenetrating PETG/TPU cover
stack under STRICTLY ZERO-TENSION frictional contact (zero chemical adhesion):
  - Zone 1 (z1_t): Solid unbroken PETG cosmetic top deck
  - Zone 2 (z2_t): TPU stratum perforated by PETG pillars (d_petg) bonded to Zone 1
  - Zone 3 (z3_t): PETG stratum (bonded to Zone 2 PETG pillars) perforated by
                   staggered/offset TPU pillars (d_tpu) bonded to Zone 2 TPU
  - Zone 4 (z4_t): Continuous unbroken 95A TPU liner bonded to Zone 3 TPU pillars

H2 fix: When `pillar_shape == "circular"` (default), applies the exact 3D circular
pillar area-fraction correction f_circle = (pi/4 * d^2) / (d * pitch) = pi*d/(4*pitch)
to `effective_width_mm` so 2D plane-strain does NOT overestimate circular pillars by
3.54x (vs continuous slot ribs, which are selected with `pillar_shape="slot"`).

All stratum thicknesses (z1_t..z4_t) are freely parameterized (supporting adaptive
or fine FDM layer heights down to 0.08-0.12 mm, never hardcoding 0.20 mm).
BCs are tagged strictly on physical top/bottom boundary surfaces (mesh-independent).
"""

from __future__ import annotations

import math
from typing import List

from shapely.geometry import MultiPolygon, Polygon, box as sbox
from shapely.ops import unary_union

from .ccx_runner import SimulationConfig
from .mesher import BodySpec, ContactPairSpec, PolygonSpec


def _poly_to_specs(geom, erode: float = 0.0) -> List[PolygonSpec]:
    g = geom.buffer(-erode, join_style=2) if erode > 0.0 else geom.buffer(0)
    if g.is_empty:
        return []
    parts = list(g.geoms) if isinstance(g, MultiPolygon) else [g]
    out: List[PolygonSpec] = []
    for p in parts:
        if not isinstance(p, Polygon) or p.area < 1e-4:
            continue
        ext = [(float(x), float(z)) for x, z in list(p.exterior.coords)[:-1]]
        holes = [[(float(x), float(z)) for x, z in list(h.coords)[:-1]] for h in p.interiors]
        out.append(PolygonSpec(exterior=ext, holes=holes))
    return out


def circular_pillar_width_factor(d_pillar: float, pitch: float) -> float:
    """Exact 3D-to-2D effective-width ratio for circular pillars on a square pitch.

    A 2D plane-strain slice of thickness `pitch` gives rib area `d * pitch`, whereas
    a 3D circular pillar of diameter `d` has cross-section `pi/4 * d^2`.
    Ratio = (pi/4 * d^2) / (d * pitch) = pi * d / (4 * pitch).
    """
    return min(1.0, (math.pi * d_pillar) / (4.0 * max(pitch, 1e-6)))


def build_staggered_interlock_config(
    d_petg: float = 1.80,
    d_tpu: float = 1.80,
    pitch: float = 5.00,
    z1_t: float = 0.36,
    z2_t: float = 0.24,
    z3_t: float = 0.24,
    z4_t: float = 0.36,
    n_cells: int = 1,
    mode: str = "peel",  # "peel" (-Z tension) or "shear" (+X pull)
    test_disp_mm: float = 0.25,
    xy_swell_mm: float = 0.0,
    pillar_shape: str = "circular",  # "circular" (3D area-corrected) or "slot" (full extrusion)
    petg_material: str = "PETG",
    tpu_material: str = "TPU_95A",
    tpu_mu: float = 0.45,
    mesh_lc: float = 0.09,
    cell_depth_mm: float | None = None,
) -> SimulationConfig:
    """Build a zero-tension PETG<->TPU peel or shear FEA config for a 4-zone staggered stack.

    Coordinate convention (assembled orientation, top face at z = z_total):
      - Zone 4 (continuous TPU liner): z = 0 .. z4_t
      - Zone 3 (PETG sheet + TPU pillars): z = z4_t .. z4_t + z3_t
      - Zone 2 (TPU sheet + PETG pillars): z = z4_t + z3_t .. z4_t + z3_t + z2_t
      - Zone 1 (solid PETG top deck): z = z4_t + z3_t + z2_t .. z_total
    """
    if pillar_shape not in ("circular", "slot"):
        raise ValueError(f"pillar_shape must be 'circular' or 'slot', got '{pillar_shape}'")

    # Apply FDM XY swell: PETG pillars swell (+xy_swell_mm), PETG holes shrink -> TPU pillars narrow
    d_petg_eff = max(0.40, min(pitch - 0.60, d_petg + xy_swell_mm))
    d_tpu_eff = max(0.40, min(pitch - 0.60, d_tpu - xy_swell_mm))

    z0 = 0.0
    z4 = z0 + z4_t
    z3 = z4 + z3_t
    z2 = z3 + z2_t
    z1 = z2 + z1_t
    w_tot = n_cells * pitch

    petg_parts = [sbox(0.0, z2, w_tot, z1)]  # Zone 1
    tpu_parts = [sbox(0.0, z0, w_tot, z4)]   # Zone 4

    z3_petg = sbox(0.0, z4, w_tot, z3)
    z2_tpu = sbox(0.0, z3, w_tot, z2)

    # Symmetric periodic unit cell:
    #   - Lattice A PETG pillars centered at x = 0, pitch, ..., n_cells*pitch (always connected!)
    #   - Offset Lattice B TPU pillars centered at x = (c + 0.5) * pitch
    for c in range(n_cells + 1):
        xc_petg = c * pitch
        x0_p = max(0.0, xc_petg - 0.5 * d_petg_eff)
        x1_p = min(w_tot, xc_petg + 0.5 * d_petg_eff)
        if x1_p > x0_p + 1e-4:
            petg_pillar = sbox(x0_p, z3, x1_p, z2)
            petg_parts.append(petg_pillar)
            z2_tpu = z2_tpu.difference(petg_pillar)

    for c in range(n_cells):
        xc_tpu = (c + 0.5) * pitch
        tpu_pillar = sbox(xc_tpu - 0.5 * d_tpu_eff, z4, xc_tpu + 0.5 * d_tpu_eff, z3)
        tpu_parts.append(tpu_pillar)
        z3_petg = z3_petg.difference(tpu_pillar)

    petg_parts.append(z3_petg)
    tpu_parts.append(z2_tpu)

    petg_geom = unary_union(petg_parts).buffer(0)
    # Strictly subtract a 4 um PETG envelope from TPU -> guaranteed 0.000000 mm^2 post-mesh overlap!
    tpu_geom = unary_union(tpu_parts).difference(petg_geom.buffer(0.004, join_style=2)).buffer(0)

    petg_polys = _poly_to_specs(petg_geom, erode=0.0)
    tpu_polys = _poly_to_specs(tpu_geom, erode=0.0)

    # Adaptive mesh size respects thin strata (down to 0.08-0.12 mm adaptive LH!)
    lc_adapt = min(mesh_lc, max(0.04, min(z2_t, z3_t) / 3.0))

    # Effective 3D depth for circular vs slot pillars (H2 fix: eliminates 3.54x circular overestimate!)
    base_depth = pitch if cell_depth_mm is None else float(cell_depth_mm)
    if pillar_shape == "circular":
        d_ref = 0.5 * (d_petg_eff + d_tpu_eff)
        eff_width = base_depth * circular_pillar_width_factor(d_ref, pitch)
    else:
        eff_width = base_depth

    signed_disp = -abs(test_disp_mm) if mode == "peel" else abs(test_disp_mm)
    # Tag BCs strictly on physical exterior top/bottom surfaces (mesh-size independent!)
    bodies = [
        BodySpec(
            name="petg_stack",
            material=petg_material,
            polygons=petg_polys,
            role="fixed",
            mesh_size=lc_adapt,
            bc_on_boundary_only=True,
            bc_surface_segments=[((0.0, z1), (w_tot, z1), 1e-3)],
            hex_element_type="C3D8I",
        ),
        BodySpec(
            name="tpu_liner",
            material=tpu_material,
            polygons=tpu_polys,
            role="driven",
            mesh_size=lc_adapt,
            bc_on_boundary_only=True,
            bc_surface_segments=[((0.0, z0), (w_tot, z0), 1e-3)],
            hex_element_type="C3D8I",
        ),
    ]
    contacts = [
        ContactPairSpec(
            slave_body="tpu_liner",
            master_body="petg_stack",
            mu=tpu_mu,
            contact_mode="mating",
            mating_tol=0.05,
            track_peel=True,
            label="staggered_petg_tpu_interface",
        )
    ]

    sw_tag = f"_sw{xy_swell_mm:+.2f}" if abs(xy_swell_mm) > 1e-6 else ""
    return SimulationConfig(
        name=f"staggered_interlock_{mode}_{pillar_shape}_dp{d_petg_eff:.2f}_dt{d_tpu_eff:.2f}_p{pitch:.2f}_z{z2_t:.2f}{sw_tag}",
        bodies=bodies,
        contacts=contacts,
        mode=mode,
        thickness_y=1.0,
        effective_width_mm=round(eff_width, 4),
        test_disp_mm=signed_disp,
        dt_init=0.04,
        dt_max=0.05,
        use_c3d8i=True,
        tpu_use_c3d8i=True,
        check_mesh_overlap=True,
        default_lc=lc_adapt,
    )
