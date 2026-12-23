# fold60 Nonlinear Anisotropic FDM FEA Snap-Fit & Interlock Solver

Real continuum finite-element + frictional contact solver harness for validating fold60 snap-fits, TPU gaskets, and co-printed PETG↔TPU mechanical interlocks before printing.

## 1. Reproducible Toolchain Setup

Zero system-wide state is modified. Everything runs headlessly via a **pinned `nixpkgs` Nix shell** (`scripts/fea/shell.nix`, pinned to rev `a349d4b3ce421fa2a68b233bf13609665ebf0884`):

- **FEA Solver:** CalculiX `ccx` 2.23 (`calculix-ccx`)
- **Mesher:** Gmsh 4.15.2 (`gmsh` + `python3Packages.gmsh`)
- **Geometry, Post-processing & Repo Checks:** Python 3 with `numpy`, `scipy`, `matplotlib`, `trimesh`, `shapely`, `manifold3d`, `rtree`, `pytest`, plus `nodejs` and `librsvg` so `bash scripts/check.sh` and `pytest tests/` both work cleanly inside `nix-shell`.

### Invocation

```bash
# Run mini-box v4 ground-truth calibration sweep (0.0, +0.10, +0.15 mm XY swell):
nix-shell scripts/fea/shell.nix --run \
  "python3 scripts/fea/snapfit_fea.py --preset minibox_v4 --xy-swell 0.0,0.10,0.15 \
    --plot /tmp/fea_minibox_v4_calibration.png --json /tmp/fea_minibox_v4_calibration.json"

# Optional: slice live mini-box v4 STLs from an explicit directory instead of built-in exact geometry:
nix-shell scripts/fea/shell.nix --run \
  "python3 scripts/fea/snapfit_fea.py --preset minibox_v4 --minibox-stl-dir /path/to/minibox_v4/out"

# Run full repo checks + live CalculiX analytical benchmark regressions:
nix-shell scripts/fea/shell.nix --run "pytest -v tests/ && bash scripts/check.sh"
```

## 2. Physics & Anisotropic FDM Material Models

No 1D Euler-Bernoulli beam shortcuts and no bonded PETG↔TPU assumptions:

| Material | Constitutive Model | Parameters | Directional Post-Processing |
|---|---|---|---|
| **FDM PETG** | `*ELASTIC, TYPE=ENGINEERING CONSTANTS` + `*ORIENTATION` (Z = build axis) + `*PLASTIC` + `*NLGEOM` | `E_xy = 2100 MPa`, `E_z = 1400 MPa`, `ν = 0.35`, `G_xy = 778 MPa`, `G_xz = 520 MPa`; plastic onset `36 → 50 MPa` | 3D deviatoric von Mises (`S_xy = 48 MPa`) + finite-rotation `F^{-T} N_0` Cauchy interlayer normal/shear (`S_z = 24 MPa`, `τ_xz = 18 MPa`) + `PEEQ` across all stages (close, release, pull-off) |
| **FDM PLA** | Orthotropic elastic-plastic (`*NLGEOM`) | `E_xy = 3250 MPa`, `E_z = 2250 MPa`, `G_xy = 1204 MPa`, `G_xz = 833 MPa` | Separate `S_xy = 55 MPa` and rotated `S_z = 28 MPa` |
| **`TPU_95A_FDM_LOW`** | `*HYPERELASTIC, NEO HOOKE` | `C10 = 1.7007 MPa`, `D1 = 0.036000 MPa⁻¹` (`E_0 = 10.0 MPa`, `ν = 0.47`) | **Lower-bound retention check** for 2–3 wall generic / HF FDM 95A TPU (Bambu TPU 95A HF TDS = `9.8 MPa XY / 7.4 MPa Z`; Overture 95A TDS = `9.7 MPa`) |
| **`TPU_95A_FDM`** | `*HYPERELASTIC, NEO HOOKE` | `C10 = 2.5510 MPa`, `D1 = 0.024000 MPa⁻¹` (`E_0 = 15.0 MPa`, `ν = 0.47`) | **Realistic dense printed FDM 95A TPU** (4–5 concentric walls / 100% infill) |
| **`TPU_95A_BULK`** | `*HYPERELASTIC, NEO HOOKE` | `C10 = 5.9524 MPa`, `D1 = 0.010286 MPa⁻¹` (`E_0 = 35.0 MPa`, `ν = 0.47`) | **Upper-bound closing-force & PETG-stress check** (molded/bulk 95A stiffness — never use alone for retention!) |
| **`TPU_95A`** *(legacy)* | `*HYPERELASTIC, NEO HOOKE` (or `TPU_95A_OGDEN`) | `C10 = 5.0 MPa`, `D1 = 0.012 MPa⁻¹` (`E_0 ≈ 29.4 MPa`, `ν ≈ 0.47`) | Legacy bulk-mid calibration preset kept for `minibox_v4` compatibility (`TPU_90A`, `TPU_85A` also available) |

### Conservative TPU Retention Envelope (`--conservative-retention-sweep`)

Real FDM-printed 95A TPU is `2.3–3.5×` softer than bulk `35 MPa` datasheet values, and hand oils/dust reduce dry TPU–PETG friction (`μ = 0.45`) toward `μ = 0.25`. Use `--conservative-retention-sweep` (or `materials.conservative_retention_sweep()`) so snap-fit retention gates never pass purely on bulk `35 MPa` + `μ = 0.45` friction-cone cliffs:

| Sweep Case | TPU Preset | `E_0` | TPU–PETG `μ` | Verification Role |
|---|---|---|---|---|
| `fdm_low_mu0.25` | `TPU_95A_FDM_LOW` | `10.0 MPa` | `0.25` | Lower-bound retention check (generic/HF 95A + contaminated surface) |
| `fdm_nom_mu0.25` | `TPU_95A_FDM` | `15.0 MPa` | `0.25` | Dense FDM retention check under conservative friction |
| `fdm_nom_mu0.45` | `TPU_95A_FDM` | `15.0 MPa` | `0.45` | Dense FDM dry-friction reference |
| `bulk_upper_mu0.45` | `TPU_95A_BULK` | `35.0 MPa` | `0.45` | Upper-bound closing force & PETG stress check |

### Pre-FEA Actual-Bed-Orientation Overhang & TPU Substance Gate (`scripts/fea/dfm_gate.py`)

Before launching Gmsh or CalculiX on any `--section` candidate (or when `SimulationConfig.enforce_dfm_gate=True` / `--enforce-dfm-gate`), the fail-closed DFM gate inspects every 2D section polygon in its **actual print-bed orientation** (`print_up_dir`: `"+Z"` right-side-up for shells vs `"-Z"` upside-down for covers):

- **Unsupported overhang & floating-island check** (exact 1D segment clipping against the build plate `z_bed == z_plate` and explicit `print_group` co-printed siblings, plus BFS grounding to reject any floating island):
  - **Explicit `print_group` required for sibling support:** Separately printed parts (`print_group=None`) are never auto-grouped even when assembled in contact.
  - **TPU (`<= 40.0°` strict):** Fails closed on any unsupported TPU overhang `> 40.0°` (immediately catches `v5b+`-style `61.5°` upside-down TPU barb overhangs). Height Range Modifier overrides (`allow_hrm_overhang_deg`) are **forbidden** on TPU.
  - **Rigid PETG/PLA (`<= 45.0°` default):** Fails closed above `45.0°` unless an explicit verified `allow_hrm_overhang_deg` override is specified on that rigid body.
- **Compliant TPU snap/catch substance check** (enforced on TPU snap/latch bodies across every connected polygon and branch, cleanly opted out for intentional thin membranes via `"dfm_body_kind": "membrane"` / `"bellows"`; contradictory `"rigid"` on TPU is rejected):
  - Minimum structural ribbon width: `>= 1.80 mm` across every polygon, hanging tongue, interior neck, and parallel tine (exempting only brief `<= 0.50 mm` smooth end chamfers/domes tapering from a `>= 1.80 mm` trunk).
  - Minimum solid vertical crest: `>= 0.75 mm` across overall body height and every elevated outward lateral protrusion (including inboard barbs behind wider decks, probed via vertical scanline at `0.06 mm` inward setback so drafted/filleted chunky nubs pass cleanly while `0.28 mm` slivers fail).
  - Minimum distal blunt nose width: `>= 1.00 mm` at `0.20 mm` (1-layer) inward setback from every local distal apex (passes domed/sloped chunky noses while catching knife-edge tips in both `+Z` and `-Z`).
- **Fail-closed CLI preflight & sweep guarantees:** Every case in the `(xy_swell × tpu_material × tpu_mu)` sweep matrix is preflighted before launching Gmsh or CalculiX. Violations abort with exit code `2` and write a structured `dfm_gate` report into `--json`. `--tpu-mu` applies strictly to rigid↔TPU contacts, `--conservative-retention-sweep` fails closed if 0 TPU bodies/contacts exist or if conflicting constitutive `material_overrides` (`c10`/`d1`/etc.) exist on swept TPU bodies, and resolved `C10`/`D1`/`E`/`mu` values are recorded in each JSON sweep row. Pass `--skip-dfm-gate` only when intentionally benchmarking synthetic/legacy fixtures.

### Key Solver & Discretization Guarantees

- **Incompatible-Mode `C3D8I` Default:** Flexing polymer cantilevers and TPU bodies default to `C3D8I` incompatible-mode hex elements to eliminate linear `C3D8` shear/volumetric locking, with mesh-independent physical surface BC tagging (`bc_on_boundary_only` / `bc_surface_segments`).
- **Adaptive Convergence Controls:** `*CONTROLS, PARAMETERS=FIELD, FIELD=DISPLACEMENT` uses 3 fields (`0.01, 0.02, 0.05`) so CalculiX computes adaptive time-averaged force `q_tilde` (never hardcoding a relaxed `q_u`).
- **Aligned Anisotropic Orientation:** `build_layer_normal` is validated as a nonzero finite vector, normalized, and used to align both CalculiX's `*ORIENTATION` local 3-axis and finite-rotation `F^{-T} N_0` Cauchy interlayer stress post-processing.
- **Fail-Closed Verification:** Every run validates required experiment roles (`fixed` + `driven`) and non-empty `contacts` (unless `--allow-no-contacts` is explicitly passed for contact-free unit benchmarks), verifies `ccx` exit status (`returncode == 0`), `.sta` per-step completion (ignoring `U` attempts), strict `(step, inc)` `.frd` frame filtering against accepted `.sta` records, and complete finite `DISP`/`FORC`/`STRESS` blocks before setting `converged=True`. Unconverged solves suppress equilibrium STL exports and aggregate pass verdicts.
- **Zero-Tension PETG↔TPU Contact (Zero Chemical Adhesion):** Every PETG and TPU body is meshed independently (zero shared nodes, zero `*TIE`), paired via projected 2D segment-overlap + normal-distance directional buckets (robust to half-element mesh offsets) with compression-only `*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR` (`σ_∞ = 1e-4 MPa`) and Coulomb `*FRICTION` (`μ = 0.45` TPU–PETG, `μ = 0.20` PETG–PETG). Peel gaps are measured as signed normal opening onto deformed oriented master boundary segments (0.000 mm under pure compression or tangential shear).

### Full 4-Step Snap-Through & Displacement Pull-Off Cycle (`--mode snap_cycle`)

1. **Step 1 (Zero-Motion Contact Init):** Zero-motion step establishing contact geometry without initial-overclosure bias (automatically matches `*STATIC` or `*DYNAMIC` so implicit dynamic decks initialize energy cleanly).
2. **Step 2 (Closing Stroke):** Drives the lid downward across the catch ramp and gasket squeeze, recording `F_z(dz)` and instantaneous relative outward bulge `u_x(dz) - mean(u_x_driven(t))` (`0.000 mm` in free air before contact).
3. **Step 3 (Release to Static Equilibrium):** Releases vertical `DOF 3` and solves static equilibrium (`RF_z = 0`) in a single relaxation step, reporting `equilibrium_bulge_mm`, `equilibrium_lid_gap_mm`, and `snapped_cleanly`.
4. **Step 4 (Displacement-Controlled Pull-Off):** Ramps `DOF 3` upward via `*BOUNDARY` from the exact settled Step 3 `uz_eq` through bump disengagement, measuring true peak upward `RF_z` (`retention_pulloff_force_N`), `pulloff_disengaged` (requiring positive upward stroke + genuine post-peak drop, or `< 0.05 N` on an unlatched pad), and pull-off stage peak stresses.

### Ground-Truth Calibration: Built-In `minibox_v4` Preset

*Provenance: pinned `scripts/fea/shell.nix` (`nixpkgs` rev `a349d4b3ce421fa2a68b233bf13609665ebf0884`, CalculiX `ccx 2.23`, Gmsh `4.15.2`, `OMP_NUM_THREADS=4`), built-in exact South tongue geometry (`CACHED_MINIBOX_V4_POLYS`, `stl_dir=None`), `rc = 0` and `pulloff_disengaged = True` across all 3 cases:*

| XY Swell | Snap-Over Force | Seat Peak (w/ TPU) | Disp. Pull-Off | Eq. Rel. Bulge | Eq. Lid Gap | Snapped Flush? | PETG 3D vM / Rotated Z-Util | Signed Normal TPU Peel |
|---|---|---|---|---|---|---|---|---|
| **+0.00 mm** | `3.66 N/latch` | `16.87 N` | `1.42 N/latch` | `+0.423 mm` | `+0.559 mm` | **NO (parked on bump)** | `0.520 / 0.731` | `0.443 mm` |
| **+0.10 mm** | `4.83 N/latch` | `17.03 N` | `2.10 N/latch` | `+0.541 mm` | `+0.560 mm` | **NO (parked on bump)** | `0.587 / 0.752` | `0.411 mm` |
| **+0.15 mm** | `4.48 N/latch` | `17.20 N` | `2.98 N/latch` | `+0.579 mm` | `+0.546 mm` | **NO (parked on bump)** | `0.847 / 0.856` | `0.365 mm` |

## 3. CLI Usage for New Candidate Designs

### Arbitrary 2D Section JSON (with Pre-FEA DFM Gate & Conservative Retention Sweep)

```bash
# Runs fail-closed bed-orientation overhang & TPU substance gate BEFORE launching ccx,
# then sweeps E = 10/15/35 MPa x mu = 0.25/0.45 across XY swell tolerances:
nix-shell scripts/fea/shell.nix --run \
  "python3 scripts/fea/snapfit_fea.py --section candidate_section.json \
    --conservative-retention-sweep --xy-swell 0.0,0.10 \
    --plot /tmp/candidate.png --json /tmp/candidate.json \
    --export-deformed /tmp/candidate_deformed_stls"

# Or explicit custom TPU stiffness & friction sweep:
nix-shell scripts/fea/shell.nix --run \
  "python3 scripts/fea/snapfit_fea.py --section candidate_section.json \
    --tpu-material TPU_95A_FDM_LOW,TPU_95A_FDM,TPU_95A_BULK --tpu-mu 0.25,0.45 \
    --json /tmp/candidate_sweep.json"
```

### Direct STL Slicing (Fail-Closed: Requires `--slice-only-out`)

```bash
nix-shell scripts/fea/shell.nix --run \
  "python3 scripts/fea/snapfit_fea.py \
    --stl shell=candidate_shell.stl,lid=candidate_cover_petg.stl,lid_tpu=candidate_cover_tpu.stl \
    --plane -121.57,64.436,-0.225,-0.974 --clip -5.2,-0.2,0.5,7.2 \
    --slice-only-out /tmp/candidate_section.json"
```

### 4-Zone Staggered PETG↔TPU Interlock Peel / Shear (Adaptive LH + Circular Area-Fraction)

```bash
nix-shell scripts/fea/shell.nix --run \
  "python3 scripts/fea/snapfit_fea.py --preset staggered_interlock --mode peel \
    --pillar-shape circular --d-petg 1.80 --d-tpu 1.80 --pitch 5.00 --z-strata 0.36,0.24,0.24,0.36 \
    --xy-swell 0.0,0.10 --plot /tmp/interlock_peel.png --json /tmp/interlock_peel.json"
```

`--pillar-shape circular` (default) applies the exact 3D circular pillar area-fraction factor `π·d / (4·pitch)` (`eff_w = 1.41 mm` at `d=1.80, pitch=5.00`) so 2D plane-strain does not overestimate circular pillars by `3.54×` (`--pillar-shape slot` models continuous extruded ribs).

Deformed snapshots exported with `--export-deformed <dir>` write binary STLs (`undeformed`, `peak`, `equilibrium`) loadable directly by Three.js `STLLoader` in `tools/preview-3d.html`.
