"""Publication-Grade Evaluation, Effective-Distance Fitting & Plotting Engine.

Evaluates baseline vs. co-designed (circuit + decoder) pipelines across multiple
physical error rates, computing:
  - Block and per-round Logical Error Rates (LER) with exact 95% Wilson confidence intervals,
  - Low-noise power-law scaling slope t_eff = d(log LER)/d(log p) and effective distance d_eff,
  - Tail decoding complexity telemetry (pure O(|E|) BP convergence rate, mean iterations,
    mean / p95 / p99 / max localized cluster dimension, and decoding throughput),
  - Publication-quality multi-panel Matplotlib figures and structured JSON / Markdown reports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import time
from typing import Literal
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .codes import CSSCode
from .decoder import CoDesignedQLDPCDecoder, DecoderConfig
from .dem_analysis import DEMHypergraph, DEMTopologicalReport, analyze_dem_topology
from .encoding import (
    CoherentEncoderSynthesis,
    NoiseModelConfig,
    NoiseModelType,
    SyndromeSchedule,
    compile_coherent_verified_circuit,
    compile_projective_encoding_circuit,
)


@dataclass
class PointEvaluationResult:
    """Monte Carlo evaluation metrics at a single physical error rate p."""

    p: float
    shots: int
    logical_failures: int
    block_ler: float
    ler_ci95_low: float
    ler_ci95_high: float
    per_round_ler: float
    pure_bp_conv_rate: float
    leg0_conv_rate: float
    relay_conv_rate: float
    mean_bp_iters: float
    cluster_mean_size: float
    cluster_p95_size: float
    cluster_p99_size: float
    cluster_max_size: float
    dem_num_faults: int
    wall_time_sec: float
    us_per_shot: float


@dataclass
class PipelineBenchmarkReport:
    """Full curve evaluation and topological summary for one circuit + decoder pipeline."""

    label: str
    code_name: str
    encoding_mode: Literal["projective", "coherent_verified"]
    rounds: int
    noise_model: str
    schedule_depth: int
    topology_at_ref_p: DEMTopologicalReport
    points: list[PointEvaluationResult]
    fitted_power_law_slope: float | None
    fitted_effective_distance: float | None


def wilson_ci95(failures: int, shots: int) -> tuple[float, float]:
    """Compute 95% Wilson score binomial confidence interval."""
    if shots <= 0:
        return 0.0, 1.0
    z = 1.959963984540054
    phat = failures / shots
    z2_n = (z * z) / shots
    denom = 1.0 + z2_n
    center = (phat + 0.5 * z2_n) / denom
    half = (z / denom) * np.sqrt((phat * (1.0 - phat) / shots) + (z2_n / (4.0 * shots)))
    return float(max(0.0, center - half)), float(min(1.0, center + half))


def fit_effective_distance(
    points: list[PointEvaluationResult], min_failures: int = 3
) -> tuple[float | None, float | None]:
    """Fit low-noise power-law exponent LER(p) ~ A * p^{slope} via weighted log-log regression.

    For even-distance codes (e.g. BB codes), theoretical ML slope approaches d / 2,
    so d_eff = 2 * slope. Uses the lowest-noise points with >= `min_failures` events.
    """
    valid = [
        pt
        for pt in sorted(points, key=lambda x: x.p)
        if pt.logical_failures >= min_failures and 0.0 < pt.block_ler < 0.5
    ]
    if len(valid) < 2:
        return None, None

    # Use up to the 4 lowest-noise valid points to capture asymptotic sub-threshold scaling
    sub = valid[: min(len(valid), 4)]
    xs = np.log(np.array([pt.p for pt in sub], dtype=np.float64))
    ys = np.log(np.array([pt.block_ler for pt in sub], dtype=np.float64))
    # Inverse-variance weights on log(p_hat): Var(log p_hat) ~ (1 - p_hat) / failures
    weights = np.array(
        [pt.logical_failures / max(1.0 - pt.block_ler, 1e-6) for pt in sub],
        dtype=np.float64,
    )

    w_sum = float(np.sum(weights))
    x_bar = float(np.sum(weights * xs) / w_sum)
    y_bar = float(np.sum(weights * ys) / w_sum)
    denom = float(np.sum(weights * (xs - x_bar) ** 2))
    if denom <= 1e-15:
        return None, None

    slope = float(np.sum(weights * (xs - x_bar) * (ys - y_bar)) / denom)
    return slope, 2.0 * slope


def evaluate_pipeline_curve(
    label: str,
    code: CSSCode,
    schedule: SyndromeSchedule,
    decoder_config: DecoderConfig,
    p_values: list[float],
    rounds: int = 3,
    basis: Literal["Z", "X"] = "Z",
    noise_model: NoiseModelType = "si1000",
    encoding_mode: Literal["projective", "coherent_verified"] = "projective",
    coherent_encoder: CoherentEncoderSynthesis | None = None,
    max_shots: int = 5000,
    target_errors: int = 120,
    batch_size: int = 1000,
    seed: int = 2026,
) -> PipelineBenchmarkReport:
    """Run adaptive multi-rate Monte Carlo benchmark for a circuit + decoder pipeline."""
    ref_p = float(np.median(p_values))
    ref_noise = NoiseModelConfig(p=ref_p, model=noise_model)

    if encoding_mode == "coherent_verified":
        assert coherent_encoder is not None, "coherent_encoder required for coherent_verified mode"
        ref_circuit = compile_coherent_verified_circuit(
            code, coherent_encoder, schedule, verification_rounds=rounds, noise=ref_noise
        )
        total_depth = coherent_encoder.depth + schedule.depth
    else:
        ref_circuit = compile_projective_encoding_circuit(
            code, schedule, rounds=rounds, basis=basis, noise=ref_noise
        )
        total_depth = schedule.depth

    ref_dem = DEMHypergraph.from_stim_dem(
        ref_circuit.detector_error_model(
            decompose_errors=False, approximate_disjoint_errors=True
        )
    )
    topo_report = analyze_dem_topology(ref_dem, circuit_depth=total_depth)

    point_results: list[PointEvaluationResult] = []
    for idx_p, p_val in enumerate(sorted(p_values)):
        nm = NoiseModelConfig(p=float(p_val), model=noise_model)
        if encoding_mode == "coherent_verified":
            assert coherent_encoder is not None
            circuit = compile_coherent_verified_circuit(
                code, coherent_encoder, schedule, verification_rounds=rounds, noise=nm
            )
        else:
            circuit = compile_projective_encoding_circuit(
                code, schedule, rounds=rounds, basis=basis, noise=nm
            )

        dem_graph = DEMHypergraph.from_stim_dem(
            circuit.detector_error_model(
                decompose_errors=False, approximate_disjoint_errors=True
            )
        )
        decoder = CoDesignedQLDPCDecoder(
            dem_graph, config=decoder_config, seed=seed + idx_p * 37
        )
        sampler = circuit.compile_detector_sampler(seed=seed + 1000 + idx_p * 97)

        # Warm-up 2 shots to exclude any one-time JIT overhead from timing
        if idx_p == 0:
            w_d, _ = sampler.sample(shots=2, separate_observables=True)
            decoder.decode_batch(w_d.astype(np.uint8))

        shots_done = 0
        failures = 0
        leg0_conv = 0
        relay_conv = 0
        total_iters = 0
        all_cluster_sizes: list[int] = []

        t_start = time.perf_counter()
        while shots_done < max_shots:
            cur_batch = min(batch_size, max_shots - shots_done)
            dets, obs = sampler.sample(shots=cur_batch, separate_observables=True)
            preds, tel = decoder.decode_batch(dets.astype(np.uint8))

            batch_fails = int(np.sum(np.any(preds != obs.astype(np.uint8), axis=1)))
            shots_done += cur_batch
            failures += batch_fails
            leg0_conv += tel.bp_leg0_converged
            relay_conv += tel.relay_converged
            total_iters += tel.total_bp_iterations
            all_cluster_sizes.extend(tel.cluster_sizes)

            if failures >= target_errors and shots_done >= min(batch_size, max_shots):
                break

        elapsed = max(time.perf_counter() - t_start, 1e-9)
        block_ler = failures / shots_done
        ci_lo, ci_hi = wilson_ci95(failures, shots_done)
        if block_ler >= 1.0:
            per_round = 1.0
        else:
            per_round = float(1.0 - (1.0 - block_ler) ** (1.0 / max(rounds, 1)))

        if all_cluster_sizes:
            c_arr = np.asarray(all_cluster_sizes, dtype=np.float64)
            c_mean = float(np.mean(c_arr))
            c_p95 = float(np.percentile(c_arr, 95))
            c_p99 = float(np.percentile(c_arr, 99))
            c_max = float(np.max(c_arr))
        else:
            c_mean = c_p95 = c_p99 = c_max = 0.0

        point_results.append(
            PointEvaluationResult(
                p=float(p_val),
                shots=shots_done,
                logical_failures=failures,
                block_ler=float(block_ler),
                ler_ci95_low=ci_lo,
                ler_ci95_high=ci_hi,
                per_round_ler=per_round,
                pure_bp_conv_rate=float(leg0_conv + relay_conv) / shots_done,
                leg0_conv_rate=float(leg0_conv) / shots_done,
                relay_conv_rate=float(relay_conv) / shots_done,
                mean_bp_iters=float(total_iters) / shots_done,
                cluster_mean_size=c_mean,
                cluster_p95_size=c_p95,
                cluster_p99_size=c_p99,
                cluster_max_size=c_max,
                dem_num_faults=dem_graph.num_faults,
                wall_time_sec=elapsed,
                us_per_shot=(elapsed * 1e6) / shots_done,
            )
        )

    slope, d_eff = fit_effective_distance(point_results)
    return PipelineBenchmarkReport(
        label=label,
        code_name=code.name,
        encoding_mode=encoding_mode,
        rounds=rounds,
        noise_model=noise_model,
        schedule_depth=total_depth,
        topology_at_ref_p=topo_report,
        points=point_results,
        fitted_power_law_slope=slope,
        fitted_effective_distance=d_eff,
    )


def plot_codesign_comparison(
    reports: list[PipelineBenchmarkReport],
    output_path: str | Path,
    title: str | None = None,
) -> Path:
    """Render a 3-panel publication comparison figure across baseline and co-designed pipelines."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.2), dpi=160)
    colors = ["#d95f02", "#7570b3", "#1b9e77", "#e7298a"]
    markers = ["s", "^", "o", "D"]

    # Panel 1: Logical Error Rate vs Physical Error Rate (log-log)
    ax0 = axes[0]
    for idx, rep in enumerate(reports):
        c = colors[idx % len(colors)]
        mk = markers[idx % len(markers)]
        ps = [pt.p for pt in rep.points if pt.block_ler > 0]
        lers = [pt.block_ler for pt in rep.points if pt.block_ler > 0]
        yerr_lo = [pt.block_ler - pt.ler_ci95_low for pt in rep.points if pt.block_ler > 0]
        yerr_hi = [pt.ler_ci95_high - pt.block_ler for pt in rep.points if pt.block_ler > 0]

        d_tag = (
            f" ($d_{{\\mathrm{{eff}}}}\\approx {rep.fitted_effective_distance:.2f}$)"
            if rep.fitted_effective_distance is not None
            else ""
        )
        if ps:
            ax0.errorbar(
                ps,
                lers,
                yerr=[yerr_lo, yerr_hi],
                label=f"{rep.label}{d_tag}",
                color=c,
                marker=mk,
                linewidth=2.0,
                capsize=3,
            )
    ax0.set_xscale("log")
    ax0.set_yscale("log")
    ax0.set_xlabel("Physical Gate Error Rate $p$")
    ax0.set_ylabel("Block Logical Error Rate (LER)")
    ax0.set_title("(a) Fault-Tolerant Logical Error Rate")
    ax0.grid(True, which="both", linestyle="--", alpha=0.35)
    ax0.legend(fontsize=8.5, loc="best")

    # Panel 2: Pure Message-Passing Convergence Rate & Mean Iterations
    ax1 = axes[1]
    for idx, rep in enumerate(reports):
        c = colors[idx % len(colors)]
        mk = markers[idx % len(markers)]
        ps = [pt.p for pt in rep.points]
        conv_pct = [100.0 * pt.pure_bp_conv_rate for pt in rep.points]
        ax1.plot(
            ps,
            conv_pct,
            label=f"{rep.label}",
            color=c,
            marker=mk,
            linewidth=2.0,
        )
    ax1.set_xscale("log")
    ax1.set_xlabel("Physical Gate Error Rate $p$")
    ax1.set_ylabel("Pure $O(|E|)$ BP Convergence Rate (%)")
    ax1.set_title("(b) Matrix-Inversion-Free Convergence")
    ax1.set_ylim(max(0.0, ax1.get_ylim()[0] - 2.0), 100.5)
    ax1.grid(True, which="both", linestyle="--", alpha=0.35)
    ax1.legend(fontsize=8.5, loc="best")

    # Panel 3: DEM 4-Cycles & Worst-Case Linear-Algebra Dimension (Tail Complexity)
    ax2 = axes[2]
    x_pos = np.arange(len(reports))
    width = 0.36
    c4_vals = [rep.topology_at_ref_p.total_4cycles / 1000.0 for rep in reports]
    max_clust_vals = [
        max((pt.cluster_p99_size for pt in rep.points), default=0.0) for rep in reports
    ]

    bars1 = ax2.bar(
        x_pos - width / 2,
        c4_vals,
        width,
        label="DEM 4-Cycles ($\\times 10^3$)",
        color="#4e79a7",
        alpha=0.88,
    )
    ax2_twin = ax2.twinx()
    bars2 = ax2_twin.bar(
        x_pos + width / 2,
        max_clust_vals,
        width,
        label="p99 Eliminate Matrix Cols",
        color="#f28e2b",
        alpha=0.88,
    )

    short_labels = [rep.label.replace(" + ", "\n") for rep in reports]
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels(short_labels, fontsize=8.0)
    ax2.set_ylabel("Spacetime DEM 4-Cycles ($\\times 10^3$)", color="#4e79a7")
    ax2_twin.set_ylabel("p99 Gaussian Elim. Variables", color="#f28e2b")
    ax2.set_title("(c) DEM Short Cycles & Tail Complexity")
    ax2.grid(True, axis="y", linestyle="--", alpha=0.3)

    # Combined legend for bar chart
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_twin.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, fontsize=8.0, loc="upper right")

    if title:
        fig.suptitle(title, fontsize=12.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def save_benchmark_artifacts(
    reports: list[PipelineBenchmarkReport],
    output_dir: str | Path,
    stem: str = "codesign_report",
) -> tuple[Path, Path]:
    """Export JSON telemetry and formatted academic Markdown summary table."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{stem}.json"
    md_path = out_dir / f"{stem}.md"

    payload = [asdict(r) for r in reports]
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines: list[str] = []
    if reports:
        r0 = reports[0]
        lines.append(
            f"# QLDPC Circuit-Decoder Co-Design Report: `{r0.code_name}` ({r0.encoding_mode}, {r0.noise_model})"
        )
        lines.append("")
        lines.append("## 1. Spacetime DEM Topological & Fault-Tolerance Summary")
        lines.append("")
        lines.append(
            "| Pipeline | CNOT Depth | DEM Faults | DEM 4-Cycles | Weighted $C_4$ | $W_3$ Logical Hazards | $W_4$ Logical Hazards | Fitted $d_{\\text{eff}}$ |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for r in reports:
            t = r.topology_at_ref_p
            d_str = (
                f"{r.fitted_effective_distance:.2f}"
                if r.fitted_effective_distance is not None
                else "N/A"
            )
            lines.append(
                f"| {r.label} | {r.schedule_depth} | {t.num_faults} | {t.total_4cycles} | "
                f"{t.weighted_4cycle_score:.4e} | {t.w3_logical_count} ({t.w3_logical_prob:.2e}) | "
                f"{t.w4_logical_count} ({t.w4_logical_prob:.2e}) | **{d_str}** |"
            )
        lines.append("")
        lines.append("## 2. Monte Carlo Logical Error Rate & Tail Complexity Telemetry")
        lines.append("")
        lines.append(
            "| Pipeline | $p$ | Shots | Failures | Block LER (95% CI) | Pure BP Conv. | Mean Iters | p99 / Max Cluster | Latency ($\\mu$s/shot) |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for r in reports:
            for pt in r.points:
                lines.append(
                    f"| {r.label} | {pt.p:.4f} | {pt.shots} | {pt.logical_failures} | "
                    f"{pt.block_ler:.4e} ([{pt.ler_ci95_low:.2e}, {pt.ler_ci95_high:.2e}]) | "
                    f"{100.0 * pt.pure_bp_conv_rate:.2f}% | {pt.mean_bp_iters:.2f} | "
                    f"{pt.cluster_p99_size:.0f} / {pt.cluster_max_size:.0f} | {pt.us_per_shot:.1f} |"
                )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path
