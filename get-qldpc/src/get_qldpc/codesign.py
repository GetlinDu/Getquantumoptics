"""Two-Stage Closed-Loop Fault-Tolerant Encoding Circuit & Decoder Co-Design Optimizer.

Stage 1 (Topological & Zobrist Fault-Spectrum Circuit Optimization):
  Searches the valid commutation-preserving schedule space (universal depth-7 interleaved
  schedules for BB codes, or Kempe-augmented bipartite edge-colorings + layer permutations
  for general CSS / HGP codes, plus pivot-optimized unitary coherent encoders) using
  Simulated Annealing + Multi-Start Local Search guided by the analytical Zobrist low-weight
  logical hazard (W_1..W_4) and weighted DEM 4-cycle objective.

Stage 2 (Empirical Joint Circuit-Decoder Co-Optimization):
  Jointly selects among the top-K Pareto candidate circuits and optimizes the Cycle-Aware
  Serial Relay-LSD decoder parameters (nms_alpha, bp_damping, cycle4_damping, relay memory
  range) to simultaneously minimize Logical Error Rate (LER) and tail decoding complexity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Literal
import numpy as np
import stim

from .codes import CSSCode
from .decoder import (
    CoDesignedQLDPCDecoder,
    DecoderConfig,
    make_codesigned_relay_lsd_config,
)
from .dem_analysis import DEMHypergraph, DEMTopologicalReport, analyze_dem_topology
from .encoding import (
    CoherentEncoderSynthesis,
    GateOp,
    NoiseModelConfig,
    NoiseModelType,
    SyndromeSchedule,
    build_bb_algebraic_schedule,
    build_naive_baseline_schedule,
    build_sequential_css_schedule,
    compile_coherent_verified_circuit,
    compile_projective_encoding_circuit,
    get_universal_bb_depth7_schedules,
    synthesize_coherent_encoder,
)


@dataclass
class CoDesignConfig:
    """Configuration for the two-stage joint circuit-decoder optimization engine."""

    encoding_mode: Literal["projective", "coherent_verified"] = "projective"
    basis: Literal["Z", "X"] = "Z"
    rounds: int = 3
    noise_model: NoiseModelType = "si1000"
    reference_p: float = 0.003
    # Stage 1: Circuit schedule topological search budget
    stage1_budget: int = 64
    top_k_circuits: int = 4
    sa_initial_temp: float = 0.25
    sa_cooling: float = 0.92
    coherent_pivot_trials: int = 96
    # Stage 2: Joint circuit + decoder empirical validation & tuning
    stage2_decoder_trials: int = 8
    validation_shots: int = 1200
    # Complexity regularization weights in joint objective
    weight_non_bp_rate: float = 0.015
    weight_iter_ratio: float = 0.004
    weight_cluster_ratio: float = 0.010
    seed: int = 2026


@dataclass
class Stage1Candidate:
    """Evaluated circuit candidate from Stage 1 topological optimization."""

    schedule: SyndromeSchedule
    coherent_encoder: CoherentEncoderSynthesis | None
    topology: DEMTopologicalReport
    dem_graph: DEMHypergraph


@dataclass
class CoDesignResult:
    """Complete output artifact of the joint circuit-decoder co-design algorithm."""

    code_name: str
    encoding_mode: Literal["projective", "coherent_verified"]
    baseline_schedule: SyndromeSchedule
    baseline_topology: DEMTopologicalReport
    optimized_schedule: SyndromeSchedule
    optimized_coherent_encoder: CoherentEncoderSynthesis | None
    optimized_topology: DEMTopologicalReport
    optimized_decoder_config: DecoderConfig
    stage1_history: list[dict] = field(default_factory=list)
    stage2_history: list[dict] = field(default_factory=list)
    optimization_time_sec: float = 0.0

    def summary_dict(self) -> dict:
        b_c4 = max(self.baseline_topology.total_4cycles, 1)
        c4_red = 100.0 * (1.0 - self.optimized_topology.total_4cycles / b_c4)
        return {
            "code": self.code_name,
            "encoding_mode": self.encoding_mode,
            "baseline_depth": self.baseline_schedule.depth,
            "optimized_depth": self.optimized_schedule.depth,
            "baseline_4cycles": self.baseline_topology.total_4cycles,
            "optimized_4cycles": self.optimized_topology.total_4cycles,
            "cycle4_reduction_pct": round(c4_red, 2),
            "baseline_w3_hazards": self.baseline_topology.w3_logical_count,
            "optimized_w3_hazards": self.optimized_topology.w3_logical_count,
            "baseline_w4_hazards": self.baseline_topology.w4_logical_count,
            "optimized_w4_hazards": self.optimized_topology.w4_logical_count,
            "optimized_decoder": {
                "bp_schedule": self.optimized_decoder_config.bp_schedule,
                "nms_alpha": round(self.optimized_decoder_config.nms_alpha, 4),
                "bp_damping": round(self.optimized_decoder_config.bp_damping, 4),
                "cycle4_damping": round(self.optimized_decoder_config.cycle4_damping, 4),
                "relay_legs": self.optimized_decoder_config.relay_legs,
                "osd_order": self.optimized_decoder_config.osd_order,
            },
            "optimization_time_sec": round(self.optimization_time_sec, 2),
        }


class JointCircuitDecoderOptimizer:
    """Closed-loop co-design engine for fault-tolerant QLDPC encoding circuits & decoders."""

    def __init__(self, code: CSSCode, config: CoDesignConfig | None = None) -> None:
        self.code = code
        self.config = config or CoDesignConfig()
        self.rng = np.random.default_rng(self.config.seed)
        self.noise = NoiseModelConfig(
            p=self.config.reference_p, model=self.config.noise_model
        )

    def _compile_and_analyze(
        self,
        schedule: SyndromeSchedule,
        coherent_enc: CoherentEncoderSynthesis | None,
    ) -> tuple[stim.Circuit, DEMHypergraph, DEMTopologicalReport]:
        if self.config.encoding_mode == "coherent_verified":
            assert coherent_enc is not None
            circuit = compile_coherent_verified_circuit(
                self.code,
                coherent_enc,
                schedule,
                verification_rounds=self.config.rounds,
                noise=self.noise,
            )
            depth = coherent_enc.depth + schedule.depth
        else:
            circuit = compile_projective_encoding_circuit(
                self.code,
                schedule,
                rounds=self.config.rounds,
                basis=self.config.basis,
                noise=self.noise,
            )
            depth = schedule.depth

        dem = circuit.detector_error_model(
            decompose_errors=False, approximate_disjoint_errors=True
        )
        dem_graph = DEMHypergraph.from_stim_dem(dem)
        report = analyze_dem_topology(dem_graph, circuit_depth=depth)
        return circuit, dem_graph, report

    def _permute_general_css_layers(self, sched: SyndromeSchedule) -> SyndromeSchedule:
        """Commutation-preserving layer permutation for general sequential CSS schedules."""
        dx = int(sched.params.get("dx", len(sched.layers) // 2))
        dz = int(sched.params.get("dz", len(sched.layers) - dx))
        x_first = bool(sched.params.get("x_first", True))

        if x_first:
            x_part = list(sched.layers[:dx])
            z_part = list(sched.layers[dx:])
        else:
            z_part = list(sched.layers[:dz])
            x_part = list(sched.layers[dz:])

        # Randomly swap two X layers, two Z layers, or flip X-first / Z-first polarity
        move = int(self.rng.integers(0, 3))
        if move == 0 and len(x_part) >= 2:
            i, j = self.rng.choice(len(x_part), size=2, replace=False)
            x_part[i], x_part[j] = x_part[j], x_part[i]
        elif move == 1 and len(z_part) >= 2:
            i, j = self.rng.choice(len(z_part), size=2, replace=False)
            z_part[i], z_part[j] = z_part[j], z_part[i]
        else:
            x_first = not x_first

        new_layers: list[list[GateOp]] = (x_part + z_part) if x_first else (z_part + x_part)
        return SyndromeSchedule(
            layers=new_layers,
            schedule_type="sequential_css",
            params={"x_first": x_first, "dx": dx, "dz": dz},
        )

    def run(self) -> CoDesignResult:
        """Execute full two-stage circuit-decoder co-design optimization."""
        t_start = time.perf_counter()

        # 0. Evaluate canonical unoptimized baseline
        baseline_sched = build_naive_baseline_schedule(self.code)
        ok, msg = baseline_sched.verify(self.code)
        if not ok:
            raise RuntimeError(f"Baseline schedule verification failed: {msg}")

        base_coherent: CoherentEncoderSynthesis | None = None
        if self.config.encoding_mode == "coherent_verified":
            base_coherent = synthesize_coherent_encoder(
                self.code,
                basis=self.config.basis,
                n_pivot_trials=self.config.coherent_pivot_trials,
                seed=self.config.seed,
            )

        _, base_dem, base_topo = self._compile_and_analyze(baseline_sched, base_coherent)

        # 1. Stage 1: Surrogate-Guided Simulated Annealing + Stratified Exploration
        is_bb_3x3 = (
            self.code.metadata.get("family") == "bivariate_bicycle"
            and len(self.code.metadata.get("a_blocks", [])) == 3
            and len(self.code.metadata.get("b_blocks", [])) == 3
        )

        candidates: list[Stage1Candidate] = []
        stage1_history: list[dict] = []

        if is_bb_3x3:
            d7_pool = get_universal_bb_depth7_schedules()
            n_pool = len(d7_pool)
            # Build fast neighbor index by tx_A / tx_B Hamming proximity for local SA moves
            visited: set[int] = set()
            cur_idx = int(self.rng.integers(0, n_pool))
            cur_tx, cur_tz = d7_pool[cur_idx]
            cur_sched = build_bb_algebraic_schedule(self.code, cur_tx, cur_tz)
            cur_coh = base_coherent
            _, cur_dem, cur_topo = self._compile_and_analyze(cur_sched, cur_coh)
            visited.add(cur_idx)
            candidates.append(Stage1Candidate(cur_sched, cur_coh, cur_topo, cur_dem))

            temp = self.config.sa_initial_temp
            budget = max(self.config.stage1_budget, 4)

            for step in range(budget):
                # Hybrid local-algebraic neighbor (65%) + global stratified jump (35%)
                if step % 3 != 0:
                    # Local move: find unvisited schedule sharing >= 2 monomial tick assignments
                    prop_idx = cur_idx
                    for _ in range(40):
                        cand_i = int(self.rng.integers(0, n_pool))
                        if cand_i in visited:
                            continue
                        ctx, ctz = d7_pool[cand_i]
                        shared = sum(a == b for a, b in zip(cur_tx, ctx)) + sum(
                            a == b for a, b in zip(cur_tz, ctz)
                        )
                        if shared >= 3:
                            prop_idx = cand_i
                            break
                    if prop_idx in visited:
                        prop_idx = int(self.rng.integers(0, n_pool))
                else:
                    prop_idx = int(self.rng.integers(0, n_pool))

                visited.add(prop_idx)
                ptx, ptz = d7_pool[prop_idx]
                prop_sched = build_bb_algebraic_schedule(self.code, ptx, ptz)
                prop_coh = base_coherent
                if self.config.encoding_mode == "coherent_verified" and step % 4 == 0:
                    prop_coh = synthesize_coherent_encoder(
                        self.code,
                        basis=self.config.basis,
                        n_pivot_trials=max(24, self.config.coherent_pivot_trials // 2),
                        seed=self.config.seed + step + 1,
                    )

                _, prop_dem, prop_topo = self._compile_and_analyze(prop_sched, prop_coh)
                candidates.append(Stage1Candidate(prop_sched, prop_coh, prop_topo, prop_dem))

                delta = prop_topo.composite_surrogate_cost - cur_topo.composite_surrogate_cost
                scale = max(abs(cur_topo.composite_surrogate_cost), 1e-12)
                norm_delta = delta / scale
                if norm_delta <= 0.0 or float(self.rng.random()) < np.exp(
                    -norm_delta / max(temp, 1e-4)
                ):
                    cur_idx = prop_idx
                    cur_tx, cur_tz = ptx, ptz
                    cur_sched = prop_sched
                    cur_coh = prop_coh
                    cur_topo = prop_topo

                temp *= self.config.sa_cooling
                stage1_history.append(
                    {
                        "step": step,
                        "schedule_idx": prop_idx,
                        "depth": prop_sched.depth,
                        "total_4cycles": prop_topo.total_4cycles,
                        "w3_logical_count": prop_topo.w3_logical_count,
                        "w4_logical_count": prop_topo.w4_logical_count,
                        "surrogate_cost": prop_topo.composite_surrogate_cost,
                    }
                )
        else:
            # General CSS / HGP / GB Kempe edge-coloring + layer permutation SA
            cur_sched = build_sequential_css_schedule(
                self.code, x_first=True, rng=self.rng
            )
            cur_coh = base_coherent
            _, cur_dem, cur_topo = self._compile_and_analyze(cur_sched, cur_coh)
            candidates.append(Stage1Candidate(cur_sched, cur_coh, cur_topo, cur_dem))

            temp = self.config.sa_initial_temp
            for step in range(max(self.config.stage1_budget, 4)):
                if step % 3 == 0:
                    prop_sched = build_sequential_css_schedule(
                        self.code,
                        x_first=bool(self.rng.integers(0, 2)),
                        rng=self.rng,
                    )
                else:
                    prop_sched = self._permute_general_css_layers(cur_sched)

                ok_s, _ = prop_sched.verify(self.code)
                if not ok_s:
                    continue

                prop_coh = cur_coh
                if self.config.encoding_mode == "coherent_verified" and step % 4 == 0:
                    prop_coh = synthesize_coherent_encoder(
                        self.code,
                        basis=self.config.basis,
                        n_pivot_trials=max(24, self.config.coherent_pivot_trials // 2),
                        seed=self.config.seed + step + 1,
                    )

                _, prop_dem, prop_topo = self._compile_and_analyze(prop_sched, prop_coh)
                candidates.append(Stage1Candidate(prop_sched, prop_coh, prop_topo, prop_dem))

                delta = prop_topo.composite_surrogate_cost - cur_topo.composite_surrogate_cost
                scale = max(abs(cur_topo.composite_surrogate_cost), 1e-12)
                if delta <= 0.0 or float(self.rng.random()) < np.exp(
                    -(delta / scale) / max(temp, 1e-4)
                ):
                    cur_sched = prop_sched
                    cur_coh = prop_coh
                    cur_topo = prop_topo
                temp *= self.config.sa_cooling
                stage1_history.append(
                    {
                        "step": step,
                        "depth": prop_sched.depth,
                        "total_4cycles": prop_topo.total_4cycles,
                        "w3_logical_count": prop_topo.w3_logical_count,
                        "w4_logical_count": prop_topo.w4_logical_count,
                        "surrogate_cost": prop_topo.composite_surrogate_cost,
                    }
                )

        # Sort Stage 1 candidates by composite topological surrogate cost and pick diverse top-K
        candidates.sort(key=lambda c: c.topology.composite_surrogate_cost)
        top_candidates: list[Stage1Candidate] = []
        seen_sigs: set[tuple[int, int, int]] = set()
        for cand in candidates:
            sig = (
                cand.topology.total_4cycles,
                cand.topology.w3_logical_count,
                cand.topology.w4_logical_count,
            )
            if sig not in seen_sigs or len(top_candidates) < self.config.top_k_circuits:
                seen_sigs.add(sig)
                top_candidates.append(cand)
            if len(top_candidates) >= self.config.top_k_circuits:
                break

        # 2. Stage 2: Joint Empirical Circuit + Cycle-Aware Relay-LSD Decoder Co-Optimization
        # Structured parameter portfolio covering cycle4_damping, NMS scaling, damping, and relay memory
        decoder_grid: list[DecoderConfig] = [
            make_codesigned_relay_lsd_config(
                nms_alpha=0.80, bp_damping=0.18, cycle4_damping=0.08, relay_legs=4
            ),
            make_codesigned_relay_lsd_config(
                nms_alpha=0.85, bp_damping=0.20, cycle4_damping=0.12, relay_legs=4
            ),
            make_codesigned_relay_lsd_config(
                nms_alpha=0.76, bp_damping=0.15, cycle4_damping=0.06, relay_legs=4
            ),
            make_codesigned_relay_lsd_config(
                nms_alpha=0.88, bp_damping=0.22, cycle4_damping=0.16, relay_legs=5
            ),
        ]
        while len(decoder_grid) < self.config.stage2_decoder_trials:
            decoder_grid.append(
                make_codesigned_relay_lsd_config(
                    nms_alpha=float(self.rng.uniform(0.72, 0.92)),
                    bp_damping=float(self.rng.uniform(0.10, 0.28)),
                    cycle4_damping=float(self.rng.uniform(0.03, 0.20)),
                    relay_legs=int(self.rng.integers(3, 6)),
                )
            )
        decoder_grid = decoder_grid[: max(self.config.stage2_decoder_trials, 1)]

        best_joint_loss = float("inf")
        best_cand = top_candidates[0]
        best_dec_cfg = decoder_grid[0]
        stage2_history: list[dict] = []

        for c_rank, cand in enumerate(top_candidates):
            if self.config.encoding_mode == "coherent_verified":
                assert cand.coherent_encoder is not None
                val_circuit = compile_coherent_verified_circuit(
                    self.code,
                    cand.coherent_encoder,
                    cand.schedule,
                    verification_rounds=self.config.rounds,
                    noise=self.noise,
                )
            else:
                val_circuit = compile_projective_encoding_circuit(
                    self.code,
                    cand.schedule,
                    rounds=self.config.rounds,
                    basis=self.config.basis,
                    noise=self.noise,
                )

            # Common Random Numbers (CRN) syndrome sample for low-variance decoder comparison
            sampler = val_circuit.compile_detector_sampler(seed=self.config.seed + 500 + c_rank)
            dets_val, obs_val = sampler.sample(
                shots=self.config.validation_shots, separate_observables=True
            )
            dets_u8 = dets_val.astype(np.uint8)
            obs_u8 = obs_val.astype(np.uint8)

            # Screen top decoder configs on this candidate circuit
            n_dec_eval = len(decoder_grid) if c_rank == 0 else max(2, len(decoder_grid) // 2)
            for d_idx in range(n_dec_eval):
                d_cfg = decoder_grid[d_idx]
                dec = CoDesignedQLDPCDecoder(
                    cand.dem_graph, config=d_cfg, seed=self.config.seed + d_idx
                )
                preds, tel = dec.decode_batch(dets_u8)
                val_ler = float(np.mean(np.any(preds != obs_u8, axis=1)))
                pure_bp = tel.pure_bp_convergence_rate
                mean_it = tel.mean_iterations
                p99_clust = tel.cluster_percentiles()["p99"]

                max_possible_it = float(
                    d_cfg.bp_max_iter + d_cfg.relay_legs * d_cfg.relay_iter_per_leg
                )
                joint_loss = (
                    val_ler
                    + self.config.weight_non_bp_rate * (1.0 - pure_bp)
                    + self.config.weight_iter_ratio * (mean_it / max(max_possible_it, 1.0))
                    + self.config.weight_cluster_ratio
                    * (p99_clust / max(float(cand.dem_graph.num_faults), 1.0))
                )

                rec = {
                    "circuit_rank": c_rank,
                    "decoder_idx": d_idx,
                    "val_ler": val_ler,
                    "pure_bp_conv_rate": pure_bp,
                    "mean_iters": mean_it,
                    "p99_cluster_size": p99_clust,
                    "joint_loss": joint_loss,
                    "nms_alpha": d_cfg.nms_alpha,
                    "cycle4_damping": d_cfg.cycle4_damping,
                    "total_4cycles": cand.topology.total_4cycles,
                }
                stage2_history.append(rec)

                if joint_loss < best_joint_loss:
                    best_joint_loss = joint_loss
                    best_cand = cand
                    best_dec_cfg = d_cfg

        elapsed = time.perf_counter() - t_start
        return CoDesignResult(
            code_name=self.code.name,
            encoding_mode=self.config.encoding_mode,
            baseline_schedule=baseline_sched,
            baseline_topology=base_topo,
            optimized_schedule=best_cand.schedule,
            optimized_coherent_encoder=best_cand.coherent_encoder,
            optimized_topology=best_cand.topology,
            optimized_decoder_config=best_dec_cfg,
            stage1_history=stage1_history,
            stage2_history=stage2_history,
            optimization_time_sec=elapsed,
        )
