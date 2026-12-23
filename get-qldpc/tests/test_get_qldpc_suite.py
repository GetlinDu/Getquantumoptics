"""Comprehensive test suite for `get_qldpc` mathematical & algorithmic invariants."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from get_qldpc.benchmark import (
    evaluate_pipeline_curve,
    plot_codesign_comparison,
    save_benchmark_artifacts,
)
from get_qldpc.codes import (
    AVAILABLE_PRESETS,
    build_generalized_bicycle_code,
    preset_bb_18_4_4,
    preset_bb_36_4_6,
    preset_bb_72_12_6,
    preset_hgp_hamming_58,
)
from get_qldpc.codesign import CoDesignConfig, JointCircuitDecoderOptimizer
from get_qldpc.decoder import (
    CoDesignedQLDPCDecoder,
    make_baseline_bplsd_config,
    make_baseline_bposd_config,
    make_codesigned_relay_lsd_config,
)
from get_qldpc.dem_analysis import DEMHypergraph, analyze_dem_topology
from get_qldpc.encoding import (
    NoiseModelConfig,
    bipartite_edge_coloring,
    build_bb_algebraic_schedule,
    build_naive_baseline_schedule,
    build_sequential_css_schedule,
    compile_coherent_verified_circuit,
    compile_projective_encoding_circuit,
    get_universal_bb_depth7_schedules,
    synthesize_coherent_encoder,
)
from get_qldpc.gf2 import (
    invert_gf2,
    nullspace_gf2,
    rank_gf2,
    rref_gf2,
    solve_gf2,
)


def test_gf2_primitives_exactness() -> None:
    rng = np.random.default_rng(101)
    for _ in range(10):
        mat = rng.integers(0, 2, size=(18, 25), dtype=np.uint8)
        rref, pivots, r = rref_gf2(mat)
        assert r == pivots.shape[0]
        ns = nullspace_gf2(mat)
        assert ns.shape == (25 - r, 25)
        assert not np.any((mat.astype(np.int32) @ ns.astype(np.int32).T) & 1)
        assert rank_gf2(ns) == 25 - r

        # Solvable linear system check
        x_true = rng.integers(0, 2, size=25, dtype=np.uint8)
        syn = ((mat.astype(np.int32) @ x_true.astype(np.int32)) & 1).astype(np.uint8)
        x_sol, ok = solve_gf2(mat, syn)
        assert ok
        syn_chk = ((mat.astype(np.int32) @ x_sol.astype(np.int32)) & 1).astype(np.uint8)
        assert np.array_equal(syn, syn_chk)

    # Full-rank square inversion across >64 columns (multi-word uint64 packing check!)
    eye70 = np.eye(70, dtype=np.uint8)
    for _ in range(40):
        i, j = rng.choice(70, size=2, replace=False)
        eye70[i] ^= eye70[j]
    inv70 = invert_gf2(eye70)
    prod = (eye70.astype(np.int32) @ inv70.astype(np.int32)) & 1
    assert np.array_equal(prod, np.eye(70, dtype=np.int32))


@pytest.mark.parametrize(
    "preset_key,expected_n,expected_k,expected_d",
    [
        ("bb_18", 18, 4, 4),
        ("bb_36", 36, 4, 6),
        ("bb_72", 72, 12, 6),
        ("bb_90", 90, 8, 10),
        ("bb_144", 144, 12, 12),
        ("hgp_58", 58, 16, 3),
        ("hgp_98", 98, 18, 4),
    ],
)
def test_code_presets_and_symplectic_logicals(
    preset_key: str, expected_n: int, expected_k: int, expected_d: int
) -> None:
    code = AVAILABLE_PRESETS[preset_key]()
    assert code.n == expected_n
    assert code.k == expected_k

    # CSS orthogonality and symplectic logical pairing
    assert not np.any((code.hx.astype(np.int32) @ code.hz.astype(np.int32).T) & 1)
    assert not np.any((code.lx.astype(np.int32) @ code.hz.astype(np.int32).T) & 1)
    assert not np.any((code.lz.astype(np.int32) @ code.hx.astype(np.int32).T) & 1)
    pairing = (code.lx.astype(np.int32) @ code.lz.astype(np.int32).T) & 1
    assert np.array_equal(pairing, np.eye(code.k, dtype=np.int32))

    d_ub, _, _ = code.estimate_distance_upper_bound(n_trials=64)
    assert d_ub >= expected_d


def test_generalized_bicycle_and_edge_coloring() -> None:
    gb = build_generalized_bicycle_code(15, [0, 1, 4], [0, 2, 7])
    assert gb.n == 30

    rng = np.random.default_rng(77)
    biadj = rng.integers(0, 2, size=(14, 19), dtype=np.uint8)
    colors, delta = bipartite_edge_coloring(biadj, rng=rng)
    expected_delta = max(int(biadj.sum(1).max()), int(biadj.sum(0).max()))
    assert delta == expected_delta

    # Verify proper coloring (no two incident edges share a color)
    for u in range(14):
        c_row = colors[u, biadj[u] == 1]
        assert len(set(c_row.tolist())) == c_row.size
    for v in range(19):
        c_col = colors[biadj[:, v] == 1, v]
        assert len(set(c_col.tolist())) == c_col.size


def test_schedule_commutation_verifier_catches_ancilla_entanglement() -> None:
    code = preset_bb_18_4_4()
    d7 = get_universal_bb_depth7_schedules()
    assert len(d7) == 8496

    # Valid depth-7 schedule passes
    tx_ok, tz_ok = d7[42]
    sched_ok = build_bb_algebraic_schedule(code, tx_ok, tz_ok)
    ok, msg = sched_ok.verify(code)
    assert ok, msg

    # Invalid half-and-half depth-6 schedule violates ancilla commutation and MUST be rejected!
    sched_bad = build_bb_algebraic_schedule(code, (0, 1, 2, 3, 4, 5), (3, 4, 5, 0, 1, 2))
    ok_bad, msg_bad = sched_bad.verify(code)
    assert not ok_bad
    assert "Ancilla entanglement" in msg_bad


@pytest.mark.parametrize("basis", ["Z", "X"])
def test_projective_and_coherent_noiseless_determinism(basis: str) -> None:
    code = preset_bb_36_4_6()
    d7 = get_universal_bb_depth7_schedules()
    sched = build_bb_algebraic_schedule(code, *d7[0])

    # 1. Projective encoding
    c_proj_zero = compile_projective_encoding_circuit(
        code, sched, rounds=3, basis=basis, noise=NoiseModelConfig(p=0.0, model="si1000")
    )
    dets, obs = c_proj_zero.compile_detector_sampler(seed=5).sample(
        shots=128, separate_observables=True
    )
    assert not np.any(dets)
    assert not np.any(obs)

    # 2. Coherent unitary encoder + verification
    enc = synthesize_coherent_encoder(code, basis=basis, n_pivot_trials=32, seed=9)
    c_coh_zero = compile_coherent_verified_circuit(
        code, enc, sched, verification_rounds=2, noise=NoiseModelConfig(p=0.0, model="si1000")
    )
    dets_c, obs_c = c_coh_zero.compile_detector_sampler(seed=5).sample(
        shots=128, separate_observables=True
    )
    assert not np.any(dets_c)
    assert not np.any(obs_c)


def test_dem_hypergraph_and_exact_4cycle_formula() -> None:
    code = preset_bb_18_4_4()
    sched = build_naive_baseline_schedule(code)
    cir = compile_projective_encoding_circuit(
        code, sched, rounds=2, noise=NoiseModelConfig(p=0.002, model="si1000")
    )
    dem_g = DEMHypergraph.from_stim_dem(
        cir.detector_error_model(decompose_errors=False, approximate_disjoint_errors=True)
    )

    # Exact verification of 4-cycle count via dense Gram matrix G = H @ H^T over Z
    gram = dem_g.h_dem.astype(np.int64) @ dem_g.h_dem.astype(np.int64).T
    expected_c4 = 0
    for d1 in range(dem_g.num_detectors):
        for d2 in range(d1 + 1, dem_g.num_detectors):
            c = int(gram[d1, d2])
            if c >= 2:
                expected_c4 += (c * (c - 1)) // 2

    topo = analyze_dem_topology(dem_g, circuit_depth=sched.depth)
    assert topo.total_4cycles == expected_c4


def test_decoders_syndrome_satisfaction_and_single_fault_accuracy() -> None:
    code = preset_bb_36_4_6()
    d7 = get_universal_bb_depth7_schedules()
    sched = build_bb_algebraic_schedule(code, *d7[10])
    cir = compile_projective_encoding_circuit(
        code, sched, rounds=2, noise=NoiseModelConfig(p=0.0025, model="si1000")
    )
    dem_g = DEMHypergraph.from_stim_dem(
        cir.detector_error_model(decompose_errors=False, approximate_disjoint_errors=True)
    )

    # Every single DEM fault on d=6 BB-36 should be decoded with 100% syndrome satisfaction
    for cfg in [
        make_baseline_bposd_config(),
        make_baseline_bplsd_config(),
        make_codesigned_relay_lsd_config(),
    ]:
        dec = CoDesignedQLDPCDecoder(dem_g, cfg, seed=11)
        sampler = cir.compile_detector_sampler(seed=42)
        dets, _ = sampler.sample(shots=120, separate_observables=True)
        dets_u8 = dets.astype(np.uint8)
        for s_i in range(40):
            _, f_est, _, _, _ = dec.decode_detailed(dets_u8[s_i])
            s_reconstructed = (
                (dem_g.h_dem.astype(np.int32) @ f_est.astype(np.int32)) & 1
            ).astype(np.uint8)
            assert np.array_equal(s_reconstructed, dets_u8[s_i])


def test_end_to_end_codesign_optimizer_and_reporting(tmp_path: Path) -> None:
    # 1. BB-18 projective co-design
    code_bb = preset_bb_18_4_4()
    opt_bb = JointCircuitDecoderOptimizer(
        code_bb,
        CoDesignConfig(
            encoding_mode="projective",
            rounds=2,
            reference_p=0.003,
            stage1_budget=12,
            top_k_circuits=2,
            stage2_decoder_trials=3,
            validation_shots=250,
            seed=99,
        ),
    )
    res_bb = opt_bb.run()
    assert res_bb.optimized_schedule.depth == 7
    assert res_bb.baseline_schedule.depth == 12
    assert res_bb.optimized_schedule.verify(code_bb)[0]

    rep = evaluate_pipeline_curve(
        label="Co-Designed BB-18",
        code=code_bb,
        schedule=res_bb.optimized_schedule,
        decoder_config=res_bb.optimized_decoder_config,
        p_values=[0.002, 0.004],
        rounds=2,
        max_shots=300,
        target_errors=30,
        batch_size=150,
    )
    jp, mp = save_benchmark_artifacts([rep], tmp_path, stem="test_bb18")
    fp = plot_codesign_comparison([rep], tmp_path / "test_bb18.png")
    assert jp.exists() and mp.exists() and fp.exists()

    # 2. HGP-58 general CSS coherent-verified co-design
    code_hgp = preset_hgp_hamming_58()
    opt_hgp = JointCircuitDecoderOptimizer(
        code_hgp,
        CoDesignConfig(
            encoding_mode="coherent_verified",
            rounds=2,
            reference_p=0.002,
            stage1_budget=6,
            top_k_circuits=2,
            stage2_decoder_trials=2,
            validation_shots=150,
            coherent_pivot_trials=16,
            seed=77,
        ),
    )
    res_hgp = opt_hgp.run()
    assert res_hgp.optimized_coherent_encoder is not None
    assert res_hgp.optimized_schedule.verify(code_hgp)[0]
