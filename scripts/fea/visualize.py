"""Visualization and deformed-mesh export for the fold60 nonlinear FEA solver.

`matplotlib` is imported lazily inside plotting functions so non-Nix host test
environments can import `scripts.fea.*` without matplotlib installed.
Supports mode-specific layouts for `snap_cycle` AND `peel` / `shear` tests with
dynamic data-driven suptitles (never hardcoded calibration numbers).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import json
import math

import numpy as np

from .ccx_runner import FrameData, SimulationResult
from .mesher import AssemblyMesh, BodyMesh


BODY_COLORS = {
    "shell": "#64748b",
    "lid_inboard": "#e0924a",
    "lid_tongue": "#e0924a",
    "lid_inner_L2": "#d97706",
    "lid_tpu": "#0ea5e9",
    "petg_stack": "#e0924a",
    "tpu_liner": "#0ea5e9",
}


def _import_plt():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.collections import PolyCollection
        from matplotlib.colors import Normalize
        return plt, PolyCollection, Normalize
    except ImportError as exc:
        raise ImportError(
            "matplotlib is required for FEA plotting. Run inside `nix-shell scripts/fea/shell.nix`."
        ) from exc


def _deformed_2d_polys(
    mesh: AssemblyMesh,
    bm: BodyMesh,
    frame: Optional[FrameData],
    scale: float = 1.0,
) -> Tuple[List[np.ndarray], List[float]]:
    """Build 2D (x, z) polygons for front-face elements and per-element von Mises stress."""
    polys: List[np.ndarray] = []
    vals: List[float] = []

    def _node_xz(nid: int) -> Tuple[float, float]:
        x, _y, z = mesh.nodes[nid]
        if frame is not None and nid in frame.disp:
            ux, _uy, uz = frame.disp[nid]
            return (x + scale * ux, z + scale * uz)
        return (x, z)

    def _elem_vm(nids: Sequence[int]) -> float:
        if frame is None:
            return 0.0
        vms = []
        for nid in nids:
            st = frame.stress.get(nid)
            if st is None:
                continue
            sxx, syy, szz, sxy, syz, szx = st
            vm = math.sqrt(
                max(
                    0.0,
                    0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2)
                    + 3.0 * (sxy ** 2 + syz ** 2 + szx ** 2),
                )
            )
            vms.append(vm)
        return float(np.mean(vms)) if vms else 0.0

    for quad in bm.front_quads:
        polys.append(np.array([_node_xz(n) for n in quad], dtype=float))
        vals.append(_elem_vm(quad))
    for tri in bm.front_tris:
        polys.append(np.array([_node_xz(n) for n in tri], dtype=float))
        vals.append(_elem_vm(tri))
    return polys, vals


def _draw_mesh_snapshot(
    ax: Any,
    mesh: AssemblyMesh,
    frame: Optional[FrameData],
    undeformed_frame: Optional[FrameData],
    title: str,
    vm_vmax: float = 48.0,
    xlim: Optional[Tuple[float, float]] = None,
    ylim: Optional[Tuple[float, float]] = None,
    show_stress: bool = True,
    show_flush_line: bool = True,
) -> Any:
    """Render an assembly snapshot with PETG stress shading and TPU in solid cyan."""
    plt, PolyCollection, Normalize = _import_plt()

    if undeformed_frame is not None or frame is not None:
        for bname, bm in mesh.bodies.items():
            if bname == "shell":
                continue
            u_polys, _ = _deformed_2d_polys(mesh, bm, None, scale=0.0)
            if not u_polys:
                continue
            pc_u = PolyCollection(
                u_polys,
                facecolors="none",
                edgecolors="#94a3b8",
                linewidths=0.15,
                alpha=0.20,
                zorder=1,
            )
            ax.add_collection(pc_u)

    cmap = plt.get_cmap("inferno")
    norm = Normalize(vmin=0.0, vmax=vm_vmax)
    stress_mappable = None

    for bname, bm in mesh.bodies.items():
        polys, vals = _deformed_2d_polys(mesh, bm, frame, scale=1.0)
        if not polys:
            continue
        is_tpu = "TPU" in bm.material.upper()
        if is_tpu:
            pc = PolyCollection(
                polys,
                facecolors="#06b6d4",
                edgecolors="#0e7490",
                linewidths=0.35,
                alpha=0.90,
                zorder=4,
            )
            ax.add_collection(pc)
        elif bname == "shell" and not show_stress:
            pc = PolyCollection(
                polys,
                facecolors="#64748b",
                edgecolors="#334155",
                linewidths=0.25,
                alpha=0.85,
                zorder=2,
            )
            ax.add_collection(pc)
        elif show_stress and frame is not None:
            pc = PolyCollection(
                polys,
                array=np.asarray(vals, dtype=float),
                cmap=cmap,
                norm=norm,
                edgecolors="#1e293b",
                linewidths=0.18,
                alpha=0.95,
                zorder=3 if bname != "shell" else 2,
            )
            ax.add_collection(pc)
            if stress_mappable is None:
                stress_mappable = pc
        else:
            col = BODY_COLORS.get(bname, "#e0924a")
            pc = PolyCollection(
                polys,
                facecolors=col,
                edgecolors="#1e293b",
                linewidths=0.25,
                alpha=0.90,
                zorder=3,
            )
            ax.add_collection(pc)

    if xlim is None or ylim is None:
        all_pts = []
        for nid, (x, _y, z) in mesh.nodes.items():
            if frame is not None and nid in frame.disp:
                ux, _, uz = frame.disp[nid]
                all_pts.append([x + ux, z + uz])
            else:
                all_pts.append([x, z])
        pts_arr = np.array(all_pts, dtype=float)
        pad_x = max(0.35, 0.12 * (float(pts_arr[:, 0].max()) - float(pts_arr[:, 0].min())))
        pad_z = max(0.35, 0.18 * (float(pts_arr[:, 1].max()) - float(pts_arr[:, 1].min())))
        if xlim is None:
            xlim = (float(pts_arr[:, 0].min()) - pad_x, float(pts_arr[:, 0].max()) + pad_x)
        if ylim is None:
            ylim = (float(pts_arr[:, 1].min()) - pad_z, float(pts_arr[:, 1].max()) + pad_z)

    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.25, linestyle="--", linewidth=0.5)
    if show_flush_line:
        ax.axvline(0.0, color="#dc2626", linestyle=":", linewidth=0.9, alpha=0.75)
    ax.set_xlabel("X (mm)", fontsize=8.5)
    ax.set_ylabel("Build Axis Z (mm)", fontsize=8.5)
    ax.set_title(title, fontsize=10, fontweight="bold", loc="left")
    return stress_mappable


def _plot_peel_or_shear(
    result: SimulationResult,
    out_png: Path,
    title: Optional[str],
    sweep_results: Optional[List[Tuple[str, SimulationResult]]],
) -> Path:
    """Dedicated 2x2 plot layout for zero-tension PETG<->TPU peel and shear tests."""
    plt, _, _ = _import_plt()
    m = result.metrics
    mode = str(m.get("mode", "peel")).upper()
    frames = result.frames
    peak_idx = int(m.get("peak_frame_index", -1))
    end_idx = int(m.get("equilibrium_frame_index", -1))
    peak_fr = frames[peak_idx] if (0 <= peak_idx < len(frames)) else (frames[-1] if frames else None)
    end_fr = frames[end_idx] if (0 <= end_idx < len(frames)) else peak_fr

    fig = plt.figure(figsize=(16.5, 10.0), dpi=140)
    gs = fig.add_gridspec(2, 2, wspace=0.26, hspace=0.34)

    conv_tag = "CONVERGED" if result.converged else f"ABORTED (rc={m.get('returncode')})"
    sup = title or (
        f"fold60 Zero-Tension PETG<->TPU {mode} FEA — {result.name} [{conv_tag}]\n"
        f"Peak Force = {m.get('peak_test_force_N', 0):.2f} N (eff_w={m.get('effective_width_mm', 0):.2f} mm)  |  "
        f"PETG XY/Z Util = {m.get('max_petg_util_xy', 0):.2f} / {m.get('max_petg_util_z_interlayer', 0):.2f}  |  "
        f"Signed Normal Peel = {m.get('max_tpu_peel_gap_mm', 0):.3f} mm"
    )
    fig.suptitle(sup, fontsize=12.5, fontweight="bold", y=0.98)

    # Panel A: Peak load stress field
    ax_a = fig.add_subplot(gs[0, 0])
    sm = _draw_mesh_snapshot(
        ax_a,
        result.mesh,
        peak_fr,
        None,
        title=f"A. Peak {mode} Load (F = {m.get('peak_test_force_N', 0):.2f} N)",
        vm_vmax=48.0,
        show_stress=True,
        show_flush_line=False,
    )
    if sm is not None:
        cbar = fig.colorbar(sm, ax=ax_a, fraction=0.046, pad=0.03)
        cbar.set_label("PETG von Mises Stress (MPa)", fontsize=8)

    # Panel B: End-of-stroke deformed interface (distinct material colors + badge)
    ax_b = fig.add_subplot(gs[0, 1])
    _draw_mesh_snapshot(
        ax_b,
        result.mesh,
        end_fr,
        None,
        title=f"B. Final {mode} State (Signed Normal Peel = {m.get('max_tpu_peel_gap_mm', 0):.3f} mm)",
        vm_vmax=48.0,
        show_stress=False,
        show_flush_line=False,
    )
    badge_col = "#16a34a" if (result.converged and float(m.get("max_petg_util_z_interlayer", 0)) < 1.0) else "#dc2626"
    badge_txt = f"{mode}: {conv_tag} | Z-util={m.get('max_petg_util_z_interlayer', 0):.2f}"
    ax_b.text(
        0.03,
        0.04,
        badge_txt,
        transform=ax_b.transAxes,
        fontsize=9.0,
        fontweight="bold",
        color="white",
        bbox=dict(boxstyle="round,pad=0.35", facecolor=badge_col, edgecolor="none", alpha=0.92),
        zorder=10,
    )

    # Panel C: Force vs Displacement Curve (test_curve!)
    ax_c = fig.add_subplot(gs[1, 0])
    tc = m.get("test_curve", [])
    if tc:
        disps = [abs(pt["disp_mm"]) for pt in tc]
        forces = [abs(pt["force_N"]) for pt in tc]
        peels = [pt["max_peel_gap_mm"] for pt in tc]
        axis_lbl = "Peel Displacement |u_z| (mm)" if mode == "PEEL" else "Shear Displacement |u_x| (mm)"
        ax_c.plot(disps, forces, "-o", ms=3.5, lw=2.0, color="#1d4ed8", label=f"{mode} Force |F| (N)")
        ax_c.fill_between(disps, 0, forces, color="#3b82f6", alpha=0.10)
        ax_c.set_xlabel(axis_lbl, fontsize=9)
        ax_c.set_ylabel("Reaction Force (N)", fontsize=9, color="#1d4ed8")
        ax_c.grid(True, alpha=0.3)

        ax_c2 = ax_c.twinx()
        ax_c2.plot(disps, peels, "--s", ms=2.8, lw=1.6, color="#0891b2", label="Signed Normal Peel Gap (mm)")
        ax_c2.set_ylabel("Signed Normal Peel Gap (mm)", fontsize=9, color="#0891b2")
        h1, l1 = ax_c.get_legend_handles_labels()
        h2, l2 = ax_c2.get_legend_handles_labels()
        ax_c.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8.2)
        ax_c.set_title(f"C. Zero-Tension {mode} Force & Normal Opening Curve", fontsize=10, fontweight="bold", loc="left")
    else:
        ax_c.text(0.5, 0.5, "No test curve data", ha="center", va="center")

    # Panel D: Directional Utilization or Tolerance Sweep
    ax_d = fig.add_subplot(gs[1, 1])
    if sweep_results and len(sweep_results) >= 2:
        labels = [lbl for lbl, _ in sweep_results]
        x = np.arange(len(labels))
        w = 0.28
        f_pk = [float(r.metrics.get("peak_test_force_N", 0.0)) for _, r in sweep_results]
        u_z = [float(r.metrics.get("max_petg_util_z_interlayer", 0.0)) for _, r in sweep_results]
        ax_d.bar(x - 0.5 * w, f_pk, width=w, color="#2563eb", label=f"Peak {mode} Force (N)")
        ax_d.set_xticks(x)
        ax_d.set_xticklabels(labels, fontsize=8.5)
        ax_d.set_ylabel("Force (N)", fontsize=8.5, color="#2563eb")
        ax_d.set_ylim(0, max(1.0, max(f_pk, default=0.0) * 1.32))
        ax_d.grid(True, axis="y", alpha=0.3)
        ax_d2 = ax_d.twinx()
        ax_d2.bar(x + 0.5 * w, u_z, width=w, color="#dc2626", label="PETG Z-Interlayer Util")
        ax_d2.axhline(1.0, color="#dc2626", linestyle="--", lw=1.1)
        ax_d2.set_ylabel("Z-Interlayer Utilization", fontsize=8.5, color="#dc2626")
        ax_d2.set_ylim(0, max(1.35, max(u_z, default=0.0) * 1.32))
        h1, l1 = ax_d.get_legend_handles_labels()
        h2, l2 = ax_d2.get_legend_handles_labels()
        ax_d.legend(h1 + h2, l1 + l2, fontsize=8, loc="upper left")
        ax_d.set_title(f"D. {mode} Sweep Comparison", fontsize=10, fontweight="bold", loc="left")
    else:
        u_xy = float(m.get("max_petg_util_xy", 0.0))
        u_z = float(m.get("max_petg_util_z_interlayer", 0.0))
        peeq_pct = float(m.get("max_petg_peeq", 0.0)) * 100.0
        bars = ["PETG 3D vM\nUtil", "PETG Rotated\nZ-Layer Util", "Plastic PEEQ\n(% / 2%)"]
        vals = [u_xy, u_z, peeq_pct / 2.0]
        cols = ["#2563eb", "#dc2626" if u_z > 1.0 else "#16a34a", "#7c3aed"]
        ax_d.bar(bars, vals, color=cols, width=0.52)
        ax_d.axhline(1.0, color="#dc2626", linestyle="--", lw=1.3)
        for idx, v in enumerate(vals):
            ax_d.text(idx, v + 0.04, f"{v:.2f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
        ax_d.set_ylim(0, max(1.35, max(vals) * 1.25))
        ax_d.grid(True, axis="y", alpha=0.3)
        ax_d.set_title("D. Anisotropic FDM Utilization & Plasticity", fontsize=10, fontweight="bold", loc="left")

    footer = (
        f"CalculiX ccx 2.23 + Gmsh ({m.get('element_count')} elems, {m.get('node_count')} nodes, {m.get('runtime_s')} s)  |  "
        f"Status: {conv_tag}  |  Peak {mode}: {m.get('peak_test_force_N', 0):.2f} N (eff_w={m.get('effective_width_mm', 0):.2f} mm)  |  "
        f"PETG XY/Z Util: {m.get('max_petg_util_xy', 0):.2f} / {m.get('max_petg_util_z_interlayer', 0):.2f}  |  "
        f"PEEQ: {float(m.get('max_petg_peeq', 0))*100:.2f}%  |  Normal Peel: {m.get('max_tpu_peel_gap_mm', 0):.3f} mm"
    )
    fig.text(
        0.5, 0.012, footer, ha="center", va="bottom", fontsize=8.4, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#f8fafc", edgecolor="#cbd5e1"),
    )

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return out_png


def plot_calibration_figure(
    result: SimulationResult,
    out_png: Path,
    title: Optional[str] = None,
    sweep_results: Optional[List[Tuple[str, SimulationResult]]] = None,
    paper_1d_force_N: Optional[float] = None,
) -> Path:
    """Save an annotated multi-panel FEA PNG tailored to the simulation mode."""
    if result.metrics.get("mode") in ("peel", "shear"):
        return _plot_peel_or_shear(result, out_png, title, sweep_results)

    plt, _, _ = _import_plt()
    m = result.metrics
    frames = result.frames
    peak_idx = int(m.get("peak_frame_index", -1))
    eq_idx = int(m.get("equilibrium_frame_index", -1))
    peak_fr = frames[peak_idx] if (0 <= peak_idx < len(frames)) else (frames[-1] if frames else None)
    eq_fr = frames[eq_idx] if (0 <= eq_idx < len(frames)) else (frames[-1] if frames else None)

    fig = plt.figure(figsize=(18.5, 11.5), dpi=140)
    gs = fig.add_gridspec(2, 3, width_ratios=[1.15, 1.15, 1.15], height_ratios=[1.25, 1.0], wspace=0.26, hspace=0.32)

    conv_tag = "CONVERGED" if result.converged else f"UNCONVERGED (rc={m.get('returncode')})"
    snapped = m.get("snapped_cleanly")
    snap_desc = "SNAPPED FLUSH" if snapped is True else ("PARKED OUTWARD ON BUMP" if snapped is False else "INCOMPLETE")
    sup = title or (
        f"fold60 Nonlinear Anisotropic FDM FEA — {result.name} [{conv_tag}]\n"
        f"Snap-Over = {m.get('snap_over_force_N', 0):.2f} N/latch  |  Pull-Off = {m.get('retention_pulloff_force_N', 0):.2f} N/latch  |  "
        f"Eq Bulge = {m.get('equilibrium_bulge_mm', 0):+.3f} mm  |  Eq Gap = {m.get('equilibrium_lid_gap_mm', 0):+.3f} mm ({snap_desc})  |  "
        f"TPU Peel = {m.get('max_tpu_peel_gap_mm', 0):.3f} mm"
    )
    fig.suptitle(sup, fontsize=12.5, fontweight="bold", y=0.98)

    shell_bm = result.mesh.bodies.get("shell")
    if shell_bm is not None:
        spts = np.array([[result.mesh.nodes[int(n)][0], result.mesh.nodes[int(n)][2]] for n in shell_bm.node_ids])
        xlim = (float(spts[:, 0].min()) - 0.25, max(1.45, float(spts[:, 0].max()) + 1.9))
        ylim = (float(spts[:, 1].min()) - 0.25, float(spts[:, 1].max()) + 2.85)
    else:
        xlim, ylim = None, None

    # Panel A: Peak Insertion Load
    ax_a = fig.add_subplot(gs[0, 0])
    sm = _draw_mesh_snapshot(
        ax_a,
        result.mesh,
        peak_fr,
        None,
        title=f"A. Peak Insertion Deflection (rel bulge = {m.get('peak_closing_bulge_mm', 0):+.2f} mm)",
        vm_vmax=48.0,
        xlim=xlim,
        ylim=ylim,
    )
    if sm is not None:
        cbar = fig.colorbar(sm, ax=ax_a, fraction=0.046, pad=0.03)
        cbar.set_label("PETG von Mises Stress (MPa)", fontsize=8)

    # Panel B: Released Static Equilibrium
    ax_b = fig.add_subplot(gs[0, 1])
    _draw_mesh_snapshot(
        ax_b,
        result.mesh,
        eq_fr,
        None,
        title=(
            f"B. Released Equilibrium: {snap_desc}\n"
            f"(rel bulge = {m.get('equilibrium_bulge_mm', 0):+.3f} mm, lid gap = {m.get('equilibrium_lid_gap_mm', 0):+.3f} mm)"
        ),
        vm_vmax=48.0,
        xlim=xlim,
        ylim=ylim,
    )
    badge_col = "#16a34a" if (snapped is True and result.converged) else "#dc2626"
    ax_b.text(
        0.03,
        0.04,
        snap_desc if result.converged else f"{snap_desc} ({conv_tag})",
        transform=ax_b.transAxes,
        fontsize=9.2,
        fontweight="bold",
        color="white",
        bbox=dict(boxstyle="round,pad=0.35", facecolor=badge_col, edgecolor="none", alpha=0.92),
        zorder=10,
    )

    # Panel C: Zoom on PETG<->TPU Zero-Tension Interface at Peak Closing Load
    ax_c = fig.add_subplot(gs[0, 2])
    close_step_id = m.get("step_roles", {}).get("close", 1) if isinstance(m.get("step_roles"), dict) else 1
    close_end_fr = None
    for fr in frames:
        if fr.step == close_step_id:
            close_end_fr = fr
    peel_fr = close_end_fr if close_end_fr is not None else eq_fr
    if "lid_tpu" in result.mesh.bodies and peel_fr is not None:
        tpu_bm = result.mesh.bodies["lid_tpu"]
        tpts = np.array([
            [
                result.mesh.nodes[int(n)][0] + peel_fr.disp.get(int(n), (0, 0, 0))[0],
                result.mesh.nodes[int(n)][2] + peel_fr.disp.get(int(n), (0, 0, 0))[2],
            ]
            for n in tpu_bm.node_ids
        ])
        z_xlim = (float(tpts[:, 0].min()) - 0.70, float(tpts[:, 0].max()) + 0.55)
        z_ylim = (float(tpts[:, 1].min()) - 0.95, float(tpts[:, 1].max()) + 0.55)
    else:
        z_xlim, z_ylim = xlim, ylim
    _draw_mesh_snapshot(
        ax_c,
        result.mesh,
        peel_fr,
        None,
        title=(
            f"C. Zero-Tension PETG<->TPU Signed Normal Peel\n"
            f"(peak = {m.get('max_tpu_peel_gap_mm', 0):.3f} mm, eq = {m.get('equilibrium_tpu_peel_gap_mm', 0):.3f} mm)"
        ),
        vm_vmax=48.0,
        xlim=z_xlim,
        ylim=z_ylim,
        show_stress=False,
    )
    peel_map = m.get("peel_gaps_peak_mm", {})
    if isinstance(peel_map, dict) and peel_map:
        plines = ["Signed normal peel gaps (peak / eq):"]
        peel_eq = m.get("peel_gaps_equilibrium_mm", {})
        for k, v in peel_map.items():
            veq = peel_eq.get(k, 0.0) if isinstance(peel_eq, dict) else 0.0
            plines.append(f"  {k}: {v:.3f} / {veq:.3f} mm")
        ax_c.text(
            0.02,
            0.02,
            "\n".join(plines),
            transform=ax_c.transAxes,
            fontsize=7.3,
            family="monospace",
            va="bottom",
            bbox=dict(boxstyle="round,pad=0.30", facecolor="white", edgecolor="#0e7490", alpha=0.92),
            zorder=10,
        )

    # Panel D: Force vs Lid Displacement & Pull-Off / Bulge Curve
    ax_d = fig.add_subplot(gs[1, 0:2])
    close_curve = m.get("close_curve", [])
    rel_curve = m.get("release_curve", [])
    pull_curve = m.get("pulloff_curve", [])
    if close_curve:
        gaps = [pt["lid_gap_mm"] for pt in close_curve]
        forces = [pt["force_down_N"] for pt in close_curve]
        bulges = [pt["bulge_x_mm"] for pt in close_curve]
        ax_d.plot(gaps, forces, "-o", ms=3.0, lw=2.0, color="#1d4ed8", label="Closing Force (N) — 1 latch")
        ax_d.fill_between(gaps, 0, forces, color="#3b82f6", alpha=0.09)
        if pull_curve:
            pgaps = [pt["lid_gap_mm"] for pt in pull_curve]
            pforces = [pt["force_up_N"] for pt in pull_curve]
            ax_d.plot(pgaps, pforces, "-^", ms=2.8, lw=1.7, color="#7c3aed", label="Pull-Off Force (N) — disp ctrl")
        if paper_1d_force_N is not None:
            ax_d.axhline(
                paper_1d_force_N,
                color="#dc2626",
                linestyle="--",
                lw=1.5,
                label=f"Old 1D Beam Paper Prediction ({paper_1d_force_N:.1f} N/latch)",
            )
        ax_d.invert_xaxis()
        ax_d.set_xlabel("Lid Height Above Nominal Seated Position (mm)  [Closing ->]", fontsize=9)
        ax_d.set_ylabel("Force (N)", fontsize=9, color="#1d4ed8")
        ax_d.grid(True, alpha=0.3)

        ax_d2 = ax_d.twinx()
        ax_d2.plot(gaps, bulges, "--s", ms=2.5, lw=1.5, color="#ea580c", label="Relative Outward Bulge (mm)")
        if rel_curve:
            rg = [pt["lid_gap_mm"] for pt in rel_curve]
            rb = [pt["bulge_x_mm"] for pt in rel_curve]
            if len(rel_curve) >= 2:
                ax_d2.plot(rg, rb, "-", lw=2.0, color="#16a34a", label="Release Path")
            ax_d2.plot(
                rg[-1], rb[-1], "*", ms=13,
                color="#16a34a" if snapped else "#dc2626",
                label=f"Released Eq (gap={rg[-1]:.2f}, bulge={rb[-1]:.2f} mm)",
                zorder=10,
            )
        ax_d2.set_ylabel("Relative Outward Bulge (mm)", fontsize=9, color="#ea580c")

        h1, l1 = ax_d.get_legend_handles_labels()
        h2, l2 = ax_d2.get_legend_handles_labels()
        ax_d.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=7.8, framealpha=0.92)
        ax_d.set_title("D. Nonlinear Closing, Pull-Off Retention & Release Equilibrium", fontsize=10, fontweight="bold", loc="left")
    else:
        ax_d.text(0.5, 0.5, "No closing curve data", ha="center", va="center")

    # Panel E: Tolerance Sweep or Directional Utilization
    ax_e = fig.add_subplot(gs[1, 2])
    if sweep_results and len(sweep_results) >= 2:
        labels = [lbl for lbl, _ in sweep_results]
        x = np.arange(len(labels))
        w = 0.20
        f_snap = [float(r.metrics.get("snap_over_force_N", r.metrics.get("peak_insertion_force_N", 0.0))) for _, r in sweep_results]
        f_pull = [float(r.metrics.get("retention_pulloff_force_N", 0.0)) for _, r in sweep_results]
        eq_b = [float(r.metrics.get("equilibrium_bulge_mm", 0.0)) * 10.0 for _, r in sweep_results]
        peel = [float(r.metrics.get("max_tpu_peel_gap_mm", 0.0)) * 10.0 for _, r in sweep_results]
        ax_e.bar(x - 1.5 * w, f_snap, width=w, color="#2563eb", label="Snap-Over Force (N)")
        ax_e.bar(x - 0.5 * w, f_pull, width=w, color="#7c3aed", label="Pull-Off Force (N)")
        ax_e.bar(x + 0.5 * w, eq_b, width=w, color="#dc2626", label="Eq Bulge (x10 mm)")
        ax_e.bar(x + 1.5 * w, peel, width=w, color="#06b6d4", label="Max TPU Peel (x10 mm)")
        ax_e.set_xticks(x)
        ax_e.set_xticklabels(labels, fontsize=8.5)
        ax_e.set_ylabel("Force (N) / Scaled Disp (0.1 mm)", fontsize=8.5)
        ax_e.grid(True, axis="y", alpha=0.3)
        ax_e.legend(fontsize=7.4, loc="upper left")
        ax_e.set_title("E. XY Swell Tolerance Sweep Comparison", fontsize=10, fontweight="bold", loc="left")
    else:
        u_xy = float(m.get("max_petg_util_xy", 0.0))
        u_z = float(m.get("max_petg_util_z_interlayer", 0.0))
        peeq_pct = float(m.get("max_petg_peeq", 0.0)) * 100.0
        bars = ["PETG 3D vM\nUtil", "PETG Rotated\nZ-Layer Util", "Plastic PEEQ\n(% / 2%)"]
        vals = [u_xy, u_z, peeq_pct / 2.0]
        cols = ["#2563eb", "#dc2626" if u_z > 1.0 else "#ea580c", "#7c3aed"]
        ax_e.bar(bars, vals, color=cols, width=0.55)
        ax_e.axhline(1.0, color="#dc2626", linestyle="--", lw=1.3)
        for idx, v in enumerate(vals):
            ax_e.text(idx, v + 0.04, f"{v:.2f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
        ax_e.set_ylim(0, max(1.35, max(vals) * 1.25))
        ax_e.grid(True, axis="y", alpha=0.3)
        ax_e.set_title("E. Anisotropic FDM Utilization & Plasticity", fontsize=10, fontweight="bold", loc="left")

    footer = (
        f"CalculiX ccx 2.23 + Gmsh ({m.get('element_count')} elems, {m.get('node_count')} nodes, {m.get('runtime_s')} s, {conv_tag})  |  "
        f"Snap-Over: {m.get('snap_over_force_N', 0):.2f} N  |  Seat Peak: {m.get('peak_insertion_force_N', 0):.2f} N  |  "
        f"Pull-Off: {m.get('retention_pulloff_force_N', 0):.2f} N  |  "
        f"Eq Bulge: {m.get('equilibrium_bulge_mm', 0):+.3f} mm  |  Eq Gap: {m.get('equilibrium_lid_gap_mm', 0):+.3f} mm  |  "
        f"PETG XY/Z Util: {m.get('max_petg_util_xy', 0):.2f} / {m.get('max_petg_util_z_interlayer', 0):.2f}  |  "
        f"PEEQ: {float(m.get('max_petg_peeq', 0))*100:.2f}%  |  Normal Peel: {m.get('max_tpu_peel_gap_mm', 0):.3f} mm"
    )
    fig.text(
        0.5, 0.012, footer, ha="center", va="bottom", fontsize=8.3, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#f8fafc", edgecolor="#cbd5e1"),
    )

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return out_png


def export_deformed_meshes(
    result: SimulationResult,
    out_dir: Path,
    extrude_width_mm: Optional[float] = None,
) -> Dict[str, List[str]]:
    """Export undeformed, peak, and equilibrium deformed meshes as binary STLs + JSON."""
    import trimesh

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    m = result.metrics
    frames = result.frames
    peak_idx = int(m.get("peak_frame_index", -1))
    eq_idx = int(m.get("equilibrium_frame_index", -1))

    snapshots: Dict[str, Optional[FrameData]] = {
        "undeformed": None,
        "peak": frames[peak_idx] if 0 <= peak_idx < len(frames) else None,
        # Fail closed: never export invalid "equilibrium" STLs for unconverged/aborted solves!
        "equilibrium": frames[eq_idx] if (result.converged and 0 <= eq_idx < len(frames)) else None,
    }
    y_scale = (
        float(extrude_width_mm) / max(result.mesh.thickness_y, 1e-9)
        if extrude_width_mm is not None
        else 1.0
    )

    exported: Dict[str, List[str]] = {}
    json_meta: Dict[str, object] = {
        "name": result.name,
        "converged": bool(result.converged),
        "equilibrium_suppressed": not bool(result.converged),
        "snapshots": {},
    }

    for sname, fr in snapshots.items():
        if sname != "undeformed" and fr is None:
            continue
        files: List[str] = []
        for bname, bm in result.mesh.bodies.items():
            nids = sorted({int(n) for n in bm.node_ids})
            nid_to_idx = {n: i for i, n in enumerate(nids)}
            verts = []
            for n in nids:
                x, y, z = result.mesh.nodes[n]
                if fr is not None and n in fr.disp:
                    ux, uy, uz = fr.disp[n]
                    x, y, z = x + ux, y + uy, z + uz
                verts.append([x, y * y_scale, z])
            verts_arr = np.asarray(verts, dtype=np.float64)

            tris: List[Tuple[int, int, int]] = []
            for q in bm.front_quads:
                i0, i1, i2, i3 = (nid_to_idx[k] for k in q)
                tris.append((i0, i2, i1))
                tris.append((i0, i3, i2))
            for t in bm.front_tris:
                i0, i1, i2 = (nid_to_idx[k] for k in t)
                tris.append((i0, i2, i1))
            for _eid, hn in bm.hex_elems:
                top = hn[4:8] if abs(result.mesh.nodes[hn[0]][1]) < 1e-5 else hn[0:4]
                i0, i1, i2, i3 = (nid_to_idx[k] for k in top)
                tris.append((i0, i1, i2))
                tris.append((i0, i2, i3))
            for _eid, wn in bm.wedge_elems:
                top = wn[3:6] if abs(result.mesh.nodes[wn[0]][1]) < 1e-5 else wn[0:3]
                i0, i1, i2 = (nid_to_idx[k] for k in top)
                tris.append((i0, i1, i2))
            for bf in bm.boundary_faces:
                i0, i1, i2, i3 = (nid_to_idx[k] for k in bf.nodes)
                tris.append((i0, i1, i2))
                tris.append((i0, i2, i3))

            if tris:
                tm = trimesh.Trimesh(vertices=verts_arr, faces=np.asarray(tris, dtype=np.int64), process=False)
                tm.fix_normals()
                stl_path = out_dir / f"{result.name}_{sname}_{bname}.stl"
                tm.export(str(stl_path))
                files.append(str(stl_path))
        exported[sname] = files
        json_meta["snapshots"][sname] = files

    (out_dir / f"{result.name}_snapshots.json").write_text(json.dumps(json_meta, indent=2), encoding="utf-8")
    return exported
