"""Anisotropic FDM polymer and hyperelastic TPU material models for CalculiX.

Coordinate convention in 2D plane-strain sections (extruded along Y):
  - Axis 1 (X): radial / in-plane print raster direction
  - Axis 2 (Y): along-edge / in-plane print raster direction (plane strain)
  - Axis 3 (Z): vertical FDM build direction (interlayer stacking normal)

All units follow the consistent mm-N-MPa-tonne-s system:
  - Length: mm
  - Force: N
  - Stress / Modulus: MPa (N/mm^2)
  - Mass density: tonne/mm^3 (1.25 g/cm^3 = 1.25e-9 tonne/mm^3)
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Tuple


# Calibrated zero-tension Coulomb friction baselines (no chemical adhesion assumed).
# Dry TPU<->PETG (mu=0.45) is the upper-bound closing-force / dry reference.
# Conservative TPU<->PETG (mu=0.25) models hand oils, dust, moisture, or smooth
# layer contact so snap-fit retention gates never pass purely on a mu=0.45 cliff.
PETG_PETG_FRICTION = 0.20
TPU_PETG_FRICTION_DRY = 0.45
TPU_PETG_FRICTION_CONSERVATIVE = 0.25
TPU_TPU_FRICTION_DRY = 0.60


@dataclass(frozen=True)
class OrthotropicPlasticMaterial:
    """Transversely isotropic / orthotropic FDM polymer with yield plasticity."""

    name: str
    e_xy: float  # MPa (in-plane raster modulus, E1 = E2)
    e_z: float  # MPa (build-axis interlayer modulus, E3)
    nu_xy: float  # in-plane Poisson ratio (nu12)
    nu_xz: float  # out-of-plane Poisson ratio (nu13 = nu23)
    g_xy: float  # MPa (in-plane shear modulus, G12)
    g_xz: float  # MPa (interlaminar shear modulus, G13 = G23)
    s_xy_yield: float  # MPa (in-plane yield strength)
    s_z_interlayer: float  # MPa (Z-axis interlayer bond strength)
    tau_xz_interlayer: float  # MPa (interlaminar shear strength)
    density: float = 1.27e-9  # tonne/mm^3
    plastic_curve: Tuple[Tuple[float, float], ...] = ()  # (stress_MPa, peeq)
    # Effective constitutive yield scale (isotropic J2 plastic cap in ccx).
    # Directional XY and Z interlayer utilizations are always post-processed separately.
    enable_plasticity: bool = True

    def ccx_cards(self) -> List[str]:
        lines = [
            f"*MATERIAL, NAME={self.name}",
            "*DENSITY",
            f"{self.density:.4e}",
            "*ELASTIC, TYPE=ENGINEERING CONSTANTS",
            f"{self.e_xy:.2f}, {self.e_xy:.2f}, {self.e_z:.2f}, "
            f"{self.nu_xy:.4f}, {self.nu_xz:.4f}, {self.nu_xz:.4f}, "
            f"{self.g_xy:.2f}, {self.g_xz:.2f}",
            f"{self.g_xz:.2f}",
        ]
        if self.enable_plasticity and self.plastic_curve:
            lines.append("*PLASTIC")
            for stress, peeq in self.plastic_curve:
                lines.append(f"{stress:.3f}, {peeq:.5f}")
        return lines

    @property
    def has_plastic(self) -> bool:
        return bool(self.enable_plasticity and self.plastic_curve)

    @property
    def stiffness_scale(self) -> float:
        return 0.5 * (self.e_xy + self.e_z)


@dataclass(frozen=True)
class HyperelasticMaterial:
    """Hyperelastic TPU elastomer model (Neo-Hookean or 1-term Ogden)."""

    name: str
    model: str  # "NEO HOOKE" or "OGDEN"
    c10: float  # MPa (= mu / 2 for Neo-Hooke; small-strain E0 ~= 6 * C10)
    d1: float  # 1/MPa (= 2 / K, compressibility)
    ogden_alpha: float = 2.0  # exponent for 1-term Ogden (alpha=2 reduces to Neo-Hooke)
    s_tensile_limit: float = 28.0  # MPa tear/ultimate reference for utilization
    strain_limit: float = 1.00  # >100% elastic elongation for 95A TPU
    density: float = 1.21e-9  # tonne/mm^3

    def __post_init__(self) -> None:
        if not isinstance(self.c10, (int, float)) or not math.isfinite(self.c10) or self.c10 <= 0.0:
            raise ValueError(f"HyperelasticMaterial '{self.name}' requires finite c10 > 0, got {self.c10}")
        if not isinstance(self.d1, (int, float)) or not math.isfinite(self.d1) or self.d1 <= 0.0:
            raise ValueError(f"HyperelasticMaterial '{self.name}' requires finite d1 > 0, got {self.d1}")

    def ccx_cards(self) -> List[str]:
        lines = [
            f"*MATERIAL, NAME={self.name}",
            "*DENSITY",
            f"{self.density:.4e}",
        ]
        if self.model.upper() == "OGDEN":
            mu1 = 2.0 * self.c10
            lines.append("*HYPERELASTIC, OGDEN, N=1")
            lines.append(f"{mu1:.4f}, {self.ogden_alpha:.4f}, {self.d1:.6f}")
        else:
            lines.append("*HYPERELASTIC, NEO HOOKE")
            lines.append(f"{self.c10:.4f}, {self.d1:.6f}")
        return lines

    @property
    def small_strain_modulus(self) -> float:
        if not math.isfinite(self.c10) or self.c10 <= 0.0:
            raise ValueError(f"Hyperelastic c10 must be finite and > 0, got {self.c10}")
        if not math.isfinite(self.d1) or self.d1 <= 0.0:
            raise ValueError(f"Hyperelastic d1 must be finite and > 0, got {self.d1}")
        mu = 2.0 * self.c10
        k = 2.0 / self.d1
        return 9.0 * k * mu / (3.0 * k + mu)

    @property
    def poisson_ratio(self) -> float:
        if not math.isfinite(self.c10) or self.c10 <= 0.0:
            raise ValueError(f"Hyperelastic c10 must be finite and > 0, got {self.c10}")
        if not math.isfinite(self.d1) or self.d1 <= 0.0:
            raise ValueError(f"Hyperelastic d1 must be finite and > 0, got {self.d1}")
        mu = 2.0 * self.c10
        k = 2.0 / self.d1
        return (3.0 * k - 2.0 * mu) / (2.0 * (3.0 * k + mu))

    @property
    def stiffness_scale(self) -> float:
        return self.small_strain_modulus

    def uniaxial_nominal_stress(self, stretch: float) -> float:
        """Exact analytical uniaxial nominal stress P_33 (MPa) for compressible Neo-Hooke.

        Matches CalculiX/Abaqus `*HYPERELASTIC, NEO HOOKE`:
            W = C10 * (I1_bar - 3) + (1 / D1) * (J - 1)^2
        with axial stretch `stretch = 1 + eps` and traction-free lateral faces.
        """
        if self.model.upper() != "NEO HOOKE":
            raise NotImplementedError(
                f"Analytical uniaxial stress is implemented for NEO HOOKE, got '{self.model}'."
            )
        if not isinstance(stretch, (int, float)) or not math.isfinite(stretch) or stretch <= 0.0:
            raise ValueError(f"Uniaxial stretch must be finite and > 0, got {stretch}")
        if not math.isfinite(self.c10) or self.c10 <= 0.0:
            raise ValueError(f"Hyperelastic c10 must be finite and > 0, got {self.c10}")
        if not math.isfinite(self.d1) or self.d1 <= 0.0:
            raise ValueError(f"Hyperelastic d1 must be finite and > 0, got {self.d1}")

        lam = float(stretch)
        c10 = self.c10
        d1 = self.d1

        def lateral_residual(lam_t: float) -> float:
            j = lam * lam_t * lam_t
            return (2.0 * c10 / 3.0) * (j ** (-5.0 / 3.0)) * (lam_t * lam_t - lam * lam) + (2.0 / d1) * (j - 1.0)

        # Bracket lateral stretch around incompressible guess lam^(-0.5)
        guess = lam ** (-0.5)
        lo = max(1e-6, min(guess, 1.0) * 0.25)
        hi = max(guess, 1.0) * 2.5
        while lateral_residual(lo) > 0.0:
            lo *= 0.5
        while lateral_residual(hi) < 0.0:
            hi *= 1.5
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if lateral_residual(mid) < 0.0:
                lo = mid
            else:
                hi = mid
        lam_t = 0.5 * (lo + hi)
        j = lam * lam_t * lam_t
        return (2.0 * c10 / lam) * (j ** (-2.0 / 3.0)) * (lam * lam - lam_t * lam_t)


MaterialSpec = OrthotropicPlasticMaterial | HyperelasticMaterial


@dataclass(frozen=True)
class ContactLaw:
    """Zero-tension frictional surface interaction (no chemical adhesion)."""

    name: str
    mu: float  # Coulomb friction coefficient
    normal_stiffness: float  # MPa/mm linear pressure-overclosure penalty
    stick_slope: float  # MPa/mm tangential stick stiffness

    def ccx_cards(self) -> List[str]:
        lines = [
            f"*SURFACE INTERACTION, NAME={self.name}",
            "*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR",
            # K_n (MPa/mm), sigma_inf (negligible 1e-4 MPa -> strictly zero tensile adhesion), c0 (mm)
            f"{self.normal_stiffness:.1f}, 1.0e-4, 1.0e-4",
        ]
        if self.mu > 0.0:
            lines.append("*FRICTION")
            lines.append(f"{self.mu:.4f}, {self.stick_slope:.1f}")
        return lines


# Default calibrated FDM material library
MATERIALS: Dict[str, MaterialSpec] = {
    # FDM PETG (e.g. Prusament/Bambu PETG, 0.4 mm nozzle, 0.12-0.20 mm layers)
    # E_xy = 2100 MPa, E_z = 1400 MPa; S_xy_yield = 48 MPa, S_z_interlayer = 24 MPa.
    # Plastic onset set at 36 MPa (reflecting real FDM stress-whitening/crazing in thin
    # walls & Z-bending) with mild hardening to 48 MPa at 5% plastic strain.
    "PETG": OrthotropicPlasticMaterial(
        name="PETG",
        e_xy=2100.0,
        e_z=1400.0,
        nu_xy=0.35,
        nu_xz=0.35,
        g_xy=778.0,
        g_xz=520.0,
        s_xy_yield=48.0,
        s_z_interlayer=24.0,
        tau_xz_interlayer=18.0,
        density=1.27e-9,
        plastic_curve=(
            (36.0, 0.0000),
            (44.0, 0.0150),
            (48.0, 0.0500),
            (50.0, 0.1500),
        ),
        enable_plasticity=True,
    ),
    # Elastic-only PETG variant for reference / rigid shell comparison
    "PETG_ELASTIC": OrthotropicPlasticMaterial(
        name="PETG_ELASTIC",
        e_xy=2100.0,
        e_z=1400.0,
        nu_xy=0.35,
        nu_xz=0.35,
        g_xy=778.0,
        g_xz=520.0,
        s_xy_yield=48.0,
        s_z_interlayer=24.0,
        tau_xz_interlayer=18.0,
        density=1.27e-9,
        plastic_curve=(),
        enable_plasticity=False,
    ),
    # FDM PLA (stiffer, higher XY yield, brittle interlayer)
    "PLA": OrthotropicPlasticMaterial(
        name="PLA",
        e_xy=3250.0,
        e_z=2250.0,
        nu_xy=0.35,
        nu_xz=0.35,
        g_xy=1204.0,
        g_xz=833.0,
        s_xy_yield=55.0,
        s_z_interlayer=28.0,
        tau_xz_interlayer=21.0,
        density=1.24e-9,
        plastic_curve=(
            (48.0, 0.0000),
            (55.0, 0.0100),
            (56.0, 0.0500),
        ),
        enable_plasticity=True,
    ),
    # Realistic FDM-printed Shore 95A TPU (lower-bound retention check, E_0 = 10.0 MPa, nu = 0.47).
    # Backed by primary vendor TDS for 2-3 wall generic / high-flow FDM 95A TPU:
    #   - Bambu Lab TPU 95A HF TDS: 9.8 MPa (XY), 7.4 MPa (Z)
    #   - Overture TPU 95A TDS:     9.7 MPa
    "TPU_95A_FDM_LOW": HyperelasticMaterial(
        name="TPU_95A_FDM_LOW",
        model="NEO HOOKE",
        c10=1.7007,
        d1=0.036000,
        s_tensile_limit=24.0,
        strain_limit=1.00,
        density=1.21e-9,
    ),
    # Realistic dense FDM-printed Shore 95A TPU (4-5 concentric walls / 100% infill, E_0 = 15.0 MPa, nu = 0.47).
    "TPU_95A_FDM": HyperelasticMaterial(
        name="TPU_95A_FDM",
        model="NEO HOOKE",
        c10=2.5510,
        d1=0.024000,
        s_tensile_limit=26.0,
        strain_limit=1.00,
        density=1.21e-9,
    ),
    # Bulk / molded upper-bound Shore 95A TPU (E_0 = 35.0 MPa, nu = 0.47).
    # Use for upper-bound closing-force & PETG stress checks — NEVER as the sole retention check!
    "TPU_95A_BULK": HyperelasticMaterial(
        name="TPU_95A_BULK",
        model="NEO HOOKE",
        c10=5.9524,
        d1=0.010286,
        s_tensile_limit=28.0,
        strain_limit=1.00,
        density=1.21e-9,
    ),
    # Legacy / bulk-mid Shore 95A TPU calibration preset (E_0 ~= 29.4 MPa, nu ~= 0.47).
    # Kept intact for ground-truth minibox_v4 calibration compatibility; new snap-fit
    # retention gates should sweep TPU_95A_FDM_LOW (10 MPa), TPU_95A_FDM (15 MPa),
    # and TPU_95A_BULK (35 MPa) via `conservative_retention_sweep()`.
    "TPU_95A": HyperelasticMaterial(
        name="TPU_95A",
        model="NEO HOOKE",
        c10=5.0,
        d1=0.012,
        s_tensile_limit=28.0,
        strain_limit=1.00,
        density=1.21e-9,
    ),
    # Shore 95A TPU Ogden variant (mild strain stiffening at large compression/stretch)
    "TPU_95A_OGDEN": HyperelasticMaterial(
        name="TPU_95A_OGDEN",
        model="OGDEN",
        c10=5.0,
        d1=0.012,
        ogden_alpha=2.4,
        s_tensile_limit=28.0,
        strain_limit=1.00,
        density=1.21e-9,
    ),
    # Softer Shore 90A TPU (~18 MPa small-strain modulus)
    "TPU_90A": HyperelasticMaterial(
        name="TPU_90A",
        model="NEO HOOKE",
        c10=3.1,
        d1=0.018,
        s_tensile_limit=24.0,
        strain_limit=1.20,
        density=1.20e-9,
    ),
    # Softer Shore 85A TPU (~12 MPa small-strain modulus)
    "TPU_85A": HyperelasticMaterial(
        name="TPU_85A",
        model="NEO HOOKE",
        c10=2.0,
        d1=0.025,
        s_tensile_limit=20.0,
        strain_limit=1.50,
        density=1.19e-9,
    ),
}


def get_material(name: str, overrides: Optional[Dict[str, float]] = None) -> MaterialSpec:
    """Look up a material by name and apply optional numeric overrides."""
    key = name.upper()
    if key not in MATERIALS:
        raise KeyError(f"Unknown material '{name}'. Available: {sorted(MATERIALS)}")
    mat = MATERIALS[key]
    if not overrides:
        return mat
    data = mat.__dict__.copy()
    for k, v in overrides.items():
        if k in data:
            data[k] = v
    return type(mat)(**data)


HYPERELASTIC_CONSTITUTIVE_OVERRIDE_KEYS = frozenset({
    "c10",
    "d1",
    "mu1",
    "alpha1",
    "ogden_alpha",
    "model",
    "e_approx",
})


def is_tpu_material(name: str) -> bool:
    """Return True if the material name represents a compliant TPU elastomer."""
    return "TPU" in str(name).upper()


@dataclass(frozen=True)
class RetentionSweepCase:
    """Single (TPU stiffness, TPU-PETG friction) case in a conservative retention sweep."""

    label: str
    tpu_material: str
    tpu_mu: float
    role: str  # "retention_lower_bound", "retention_conservative", "retention_dry_reference", "closing_upper_bound"
    description: str


def conservative_retention_sweep(
    include_dry_reference: bool = True,
    include_upper_bound: bool = True,
) -> List[RetentionSweepCase]:
    """Return the standard FDM 95A TPU stiffness + friction verification envelope.

    Prevents snap-fit gates from passing solely on bulk 35 MPa + dry mu=0.45
    friction-cone cliffs by always verifying retention at realistic FDM printed
    moduli (10 MPa & 15 MPa) under conservative mu=0.25 friction, alongside dry
    mu=0.45 and upper-bound 35 MPa closing-force / PETG-stress checks.
    """
    cases: List[RetentionSweepCase] = [
        RetentionSweepCase(
            label="fdm_low_mu0.25",
            tpu_material="TPU_95A_FDM_LOW",
            tpu_mu=TPU_PETG_FRICTION_CONSERVATIVE,
            role="retention_lower_bound",
            description="Lower-bound FDM 95A TPU (10 MPa, Bambu HF/Overture TDS) + conservative mu=0.25",
        ),
        RetentionSweepCase(
            label="fdm_nom_mu0.25",
            tpu_material="TPU_95A_FDM",
            tpu_mu=TPU_PETG_FRICTION_CONSERVATIVE,
            role="retention_conservative",
            description="Dense FDM 95A TPU (15 MPa) + conservative mu=0.25 retention check",
        ),
    ]
    if include_dry_reference:
        cases.append(
            RetentionSweepCase(
                label="fdm_nom_mu0.45",
                tpu_material="TPU_95A_FDM",
                tpu_mu=TPU_PETG_FRICTION_DRY,
                role="retention_dry_reference",
                description="Dense FDM 95A TPU (15 MPa) + dry mu=0.45 reference",
            )
        )
    if include_upper_bound:
        cases.append(
            RetentionSweepCase(
                label="bulk_upper_mu0.45",
                tpu_material="TPU_95A_BULK",
                tpu_mu=TPU_PETG_FRICTION_DRY,
                role="closing_upper_bound",
                description="Bulk upper-bound 95A TPU (35 MPa) + dry mu=0.45 closing-force & PETG stress check",
            )
        )
    return cases


def default_contact_law(mat_a: str, mat_b: str, mu_override: Optional[float] = None) -> ContactLaw:
    """Return zero-tension frictional contact law for a material pair.

    PETG<->TPU interfaces ALWAYS use zero tensile adhesion (compression-only
    linear penalty + Coulomb friction) so only mechanical interlock geometry holds TPU.
    """
    is_tpu_a = is_tpu_material(mat_a)
    is_tpu_b = is_tpu_material(mat_b)
    if is_tpu_a and is_tpu_b:
        mu = TPU_TPU_FRICTION_DRY if mu_override is None else mu_override
        k_n = 150.0
        stick = 40.0
        cname = "INT_TPU_TPU"
    elif is_tpu_a or is_tpu_b:
        mu = TPU_PETG_FRICTION_DRY if mu_override is None else mu_override
        k_n = 250.0
        stick = 60.0
        cname = "INT_PETG_TPU"
    else:
        mu = PETG_PETG_FRICTION if mu_override is None else mu_override
        k_n = 2500.0
        stick = 600.0
        cname = "INT_PETG_PETG"
    if mu_override is not None:
        if not math.isfinite(mu) or mu < 0.0:
            raise ValueError(f"Contact friction mu must be finite and >= 0, got {mu_override}")
        mu_pct = mu * 100.0
        if abs(mu_pct - round(mu_pct)) < 1e-6:
            cname = f"{cname}_MU{int(round(mu_pct)):02d}"
        else:
            mu_token = f"{mu:.6f}".rstrip("0").rstrip(".").replace(".", "P")
            cname = f"{cname}_MU{mu_token}"
    return ContactLaw(name=cname, mu=mu, normal_stiffness=k_n, stick_slope=stick)
