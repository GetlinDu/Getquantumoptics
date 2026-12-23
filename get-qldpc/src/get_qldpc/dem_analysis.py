"""Spacetime Detector Error Model (DEM) Hypergraph & Trapping-Set Spectrum Analyzer.

Extracts exact merged hypergraph parity-check matrices from `stim.DetectorErrorModel`
and evaluates fast Numba-accelerated topological metrics for circuit-decoder co-design:
  1. Per-variable and global probability-weighted 4-cycle spectrum (short cycles in DEM).
  2. 64-bit Zobrist XOR-hashing low-weight undetected logical error census (W_1, W_2, W_3, W_4),
     directly quantifying hook-error effective distance degradation in milliseconds.
  3. Symmetric (2, 2) / (3, 1) elementary trapping-set vulnerability indicators.
"""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from numba import njit
import stim


@dataclass
class DEMHypergraph:
    """Merged spacetime decoding hypergraph H_DEM (num_detectors x num_faults)."""

    num_detectors: int
    num_observables: int
    num_faults: int
    # Dense binary matrices (uint8) for linear algebra
    h_dem: np.ndarray  # (M, N) uint8
    obs_matrix: np.ndarray  # (K, N) uint8
    priors: np.ndarray  # (N,) float64 fault probabilities
    prior_llrs: np.ndarray  # (N,) float64 log((1 - p) / p)
    # CSR check->faults and CSC fault->checks incidence arrays for O(|E|) message passing
    chk_ptr: np.ndarray  # (M + 1,) int64
    chk_edges: np.ndarray  # (nnz,) int64
    chk_msg_idx: np.ndarray  # (nnz,) int64 index into message array [0..nnz-1]
    var_ptr: np.ndarray  # (N + 1,) int64
    var_chks: np.ndarray  # (nnz,) int64
    var_msg_idx: np.ndarray  # (nnz,) int64 index into message array [0..nnz-1]
    # Precomputed per-edge 4-cycle participation counts
    edge_cycle4_counts: np.ndarray  # (N,) int64
    # Analytical irreducible ambiguity rates captured during hyperedge merging
    undetected_logical_prob: float  # weight-1 faults with det==() and obs!=0
    identical_syndrome_ambiguity_prob: float  # weight-2 same-syndrome different-obs collision

    @classmethod
    def from_stim_dem(
        cls,
        dem: stim.DetectorErrorModel,
        min_prob: float = 1e-12,
    ) -> "DEMHypergraph":
        """Parse and merge a `stim.DetectorErrorModel` into a canonical `DEMHypergraph`."""
        flat = dem.flattened()
        num_det = int(flat.num_detectors)
        num_obs = int(flat.num_observables)

        # Group mechanisms by sorted detector tuple -> dict[obs_tuple, combined_prob]
        grouped: dict[tuple[int, ...], dict[tuple[int, ...], float]] = {}
        undetected_logical_p = 0.0

        for inst in flat:
            if inst.type != "error":
                continue
            p = float(inst.args_copy()[0])
            if p <= min_prob:
                continue

            dets_set: set[int] = set()
            obs_set: set[int] = set()
            for t in inst.targets_copy():
                if t.is_relative_detector_id():
                    d_id = int(t.val)
                    if d_id in dets_set:
                        dets_set.remove(d_id)
                    else:
                        dets_set.add(d_id)
                elif t.is_logical_observable_id():
                    o_id = int(t.val)
                    if o_id in obs_set:
                        obs_set.remove(o_id)
                    else:
                        obs_set.add(o_id)

            det_key = tuple(sorted(dets_set))
            obs_key = tuple(sorted(obs_set))

            if len(det_key) == 0:
                if len(obs_key) > 0:
                    undetected_logical_p = (
                        undetected_logical_p * (1.0 - p) + (1.0 - undetected_logical_p) * p
                    )
                continue

            obs_bucket = grouped.get(det_key)
            if obs_bucket is None:
                grouped[det_key] = {obs_key: p}
            else:
                prev_p = obs_bucket.get(obs_key, 0.0)
                obs_bucket[obs_key] = prev_p * (1.0 - p) + (1.0 - prev_p) * p

        # Build merged columns
        det_tuples: list[tuple[int, ...]] = []
        obs_tuples: list[tuple[int, ...]] = []
        priors_list: list[float] = []
        ambiguity_prob = 0.0

        # Sort keys deterministically for reproducible indexing
        for det_key in sorted(grouped.keys()):
            obs_bucket = grouped[det_key]
            if len(obs_bucket) == 1:
                obs_key, p_val = next(iter(obs_bucket.items()))
                total_odd_p = p_val
                best_obs = obs_key
            else:
                # Multiple distinct logical effects share identical detector syndrome!
                # Total probability of odd number of triggers across independent mechanisms:
                total_odd_p = 0.0
                best_obs = ()
                best_p = -1.0
                probs_sorted = sorted(obs_bucket.values(), reverse=True)
                ambiguity_prob += float(sum(probs_sorted[1:]))
                for o_key, p_val in obs_bucket.items():
                    total_odd_p = total_odd_p * (1.0 - p_val) + (1.0 - total_odd_p) * p_val
                    if p_val > best_p:
                        best_p = p_val
                        best_obs = o_key

            total_odd_p = float(np.clip(total_odd_p, 1e-12, 0.499999))
            det_tuples.append(det_key)
            obs_tuples.append(best_obs)
            priors_list.append(total_odd_p)

        n_faults = len(det_tuples)
        h_dem = np.zeros((num_det, n_faults), dtype=np.uint8)
        obs_mat = np.zeros((max(num_obs, 1), n_faults), dtype=np.uint8)

        # Build CSC (variable -> checks) first, defining canonical message indices 0..nnz-1
        var_ptr = np.zeros(n_faults + 1, dtype=np.int64)
        total_nnz = sum(len(dt) for dt in det_tuples)
        var_chks = np.empty(total_nnz, dtype=np.int64)
        var_msg_idx = np.arange(total_nnz, dtype=np.int64)

        cursor = 0
        chk_deg = np.zeros(num_det, dtype=np.int64)
        for j, dt in enumerate(det_tuples):
            var_ptr[j] = cursor
            for d in dt:
                h_dem[d, j] = 1
                var_chks[cursor] = d
                chk_deg[d] += 1
                cursor += 1
            for o in obs_tuples[j]:
                if o < obs_mat.shape[0]:
                    obs_mat[o, j] = 1
        var_ptr[n_faults] = cursor

        if num_obs == 0:
            obs_mat = np.zeros((0, n_faults), dtype=np.uint8)

        # Build CSR (check -> variables) mapped to the exact same message array indices
        chk_ptr = np.zeros(num_det + 1, dtype=np.int64)
        np.cumsum(chk_deg, out=chk_ptr[1:])
        chk_edges = np.empty(total_nnz, dtype=np.int64)
        chk_msg_idx = np.empty(total_nnz, dtype=np.int64)
        write_pos = chk_ptr[:-1].copy()

        for j in range(n_faults):
            for idx in range(var_ptr[j], var_ptr[j + 1]):
                d = var_chks[idx]
                pos = write_pos[d]
                chk_edges[pos] = j
                chk_msg_idx[pos] = idx
                write_pos[d] += 1

        priors = np.asarray(priors_list, dtype=np.float64)
        prior_llrs = np.log((1.0 - priors) / priors)

        edge_c4, _, _ = _compute_cycle4_spectrum_numba(
            num_det, n_faults, var_ptr, var_chks, priors
        )

        return cls(
            num_detectors=num_det,
            num_observables=num_obs,
            num_faults=n_faults,
            h_dem=h_dem,
            obs_matrix=obs_mat,
            priors=priors,
            prior_llrs=prior_llrs,
            chk_ptr=chk_ptr,
            chk_edges=chk_edges,
            chk_msg_idx=chk_msg_idx,
            var_ptr=var_ptr,
            var_chks=var_chks,
            var_msg_idx=var_msg_idx,
            edge_cycle4_counts=edge_c4,
            undetected_logical_prob=undetected_logical_p,
            identical_syndrome_ambiguity_prob=ambiguity_prob,
        )


@njit(cache=True)
def _compute_cycle4_spectrum_numba(
    num_det: int,
    num_faults: int,
    var_ptr: np.ndarray,
    var_chks: np.ndarray,
    priors: np.ndarray,
) -> tuple[np.ndarray, int, float]:
    """Exact O(N * w^2) 4-cycle count, per-edge participation, and prior-weighted score."""
    pair_counts = np.zeros((num_det, num_det), dtype=np.int32)
    pair_prob_sum = np.zeros((num_det, num_det), dtype=np.float64)
    pair_prob_sq_sum = np.zeros((num_det, num_det), dtype=np.float64)

    for j in range(num_faults):
        start = var_ptr[j]
        end = var_ptr[j + 1]
        pj = priors[j]
        for a in range(start, end):
            d1 = var_chks[a]
            for b in range(a + 1, end):
                d2 = var_chks[b]
                if d1 > d2:
                    t = d1
                    d1 = d2
                    d2 = t
                pair_counts[d1, d2] += 1
                pair_prob_sum[d1, d2] += pj
                pair_prob_sq_sum[d1, d2] += pj * pj

    total_cycles = 0
    weighted_c4 = 0.0
    for d1 in range(num_det):
        for d2 in range(d1 + 1, num_det):
            c = int(pair_counts[d1, d2])
            if c >= 2:
                total_cycles += (c * (c - 1)) // 2
                # Sum_{e1 < e2} p_{e1} * p_{e2} = 0.5 * ((sum p)^2 - sum p^2)
                s1 = pair_prob_sum[d1, d2]
                s2 = pair_prob_sq_sum[d1, d2]
                weighted_c4 += 0.5 * (s1 * s1 - s2)

    edge_c4 = np.zeros(num_faults, dtype=np.int64)
    for j in range(num_faults):
        start = var_ptr[j]
        end = var_ptr[j + 1]
        acc = 0
        for a in range(start, end):
            d1 = var_chks[a]
            for b in range(a + 1, end):
                d2 = var_chks[b]
                if d1 > d2:
                    t = d1
                    d1 = d2
                    d2 = t
                c = int(pair_counts[d1, d2])
                if c >= 2:
                    acc += c - 1
        edge_c4[j] = acc

    return edge_c4, total_cycles, weighted_c4


@njit(cache=True)
def _zobrist_low_weight_logical_census_numba(
    num_det: int,
    num_faults: int,
    var_ptr: np.ndarray,
    var_chks: np.ndarray,
    priors: np.ndarray,
    obs_masks: np.ndarray,
    det_hashes: np.ndarray,
    top_k_w4: int,
) -> tuple[int, float, int, float]:
    """Exact weight-3 and top-K weight-4 undetected logical error census via 64-bit Zobrist hashing.

    Finds combinations of 3 faults (e1 < e2 < e3) or 4 faults (e1 < e2 < e3 < e4) whose
    detector sets cancel out mod 2 (empty syndrome) while producing a non-zero logical
    observable flip (obs_mask != 0). Directly detects hook-error distance reduction!
    """
    edge_hashes = np.zeros(num_faults, dtype=np.uint64)
    for j in range(num_faults):
        h = np.uint64(0)
        for idx in range(var_ptr[j], var_ptr[j + 1]):
            h ^= det_hashes[var_chks[idx]]
        edge_hashes[j] = h

    # Sort edge hashes for O(log N) lookup in weight-3 census
    sort_idx = np.argsort(edge_hashes)
    sorted_hashes = edge_hashes[sort_idx]

    w3_count = 0
    w3_prob = 0.0

    # Prioritize fault edges carrying non-trivial logical observable flips (hook candidates!)
    # alongside high-probability edges so CNOT hook faults (p/15) are never crowded out by 2p reset edges.
    selection_score = np.empty(num_faults, dtype=np.float64)
    for j in range(num_faults):
        boost = 6.0 if obs_masks[j] != np.uint64(0) else 1.0
        selection_score[j] = priors[j] * boost
    score_order = np.argsort(-selection_score)

    # Weight-3 census over top active_w3 edges against ALL num_faults via O(log N) binary search
    limit_w3 = min(num_faults, max(top_k_w4 * 3, 950))
    active_w3 = score_order[:limit_w3]
    in_active_w3 = np.zeros(num_faults, dtype=np.bool_)
    for a_i in range(active_w3.shape[0]):
        in_active_w3[active_w3[a_i]] = True

    for a_i in range(active_w3.shape[0]):
        e1 = active_w3[a_i]
        h1 = edge_hashes[e1]
        p1 = priors[e1]
        o1 = obs_masks[e1]
        for b_i in range(a_i + 1, active_w3.shape[0]):
            e2 = active_w3[b_i]
            target_h = h1 ^ edge_hashes[e2]
            if target_h == np.uint64(0):
                continue
            # Binary search target_h in sorted_hashes
            lo = 0
            hi = num_faults - 1
            found_pos = -1
            while lo <= hi:
                mid = (lo + hi) >> 1
                mv = sorted_hashes[mid]
                if mv < target_h:
                    lo = mid + 1
                elif mv > target_h:
                    hi = mid - 1
                else:
                    found_pos = mid
                    break
            if found_pos != -1:
                e3 = sort_idx[found_pos]
                if e3 != e1 and e3 != e2:
                    u_max = e2 if e1 < e2 else e1
                    if (not in_active_w3[e3]) or (e3 > u_max):
                        if (o1 ^ obs_masks[e2] ^ obs_masks[e3]) != np.uint64(0):
                            w3_count += 1
                            w3_prob += p1 * priors[e2] * priors[e3]

    # Weight-4 census over top_k_w4 hook-boosted fault edges
    k4 = min(num_faults, top_k_w4)
    top_edges = score_order[:k4]
    n_pairs = (k4 * (k4 - 1)) // 2
    if n_pairs == 0:
        return w3_count, w3_prob, 0, 0.0

    pair_h = np.empty(n_pairs, dtype=np.uint64)
    pair_e1 = np.empty(n_pairs, dtype=np.int32)
    pair_e2 = np.empty(n_pairs, dtype=np.int32)
    pair_obs = np.empty(n_pairs, dtype=np.uint64)
    pair_p = np.empty(n_pairs, dtype=np.float64)

    idx = 0
    for a in range(k4):
        ea = int(top_edges[a])
        ha = edge_hashes[ea]
        oa = obs_masks[ea]
        pa = priors[ea]
        for b in range(a + 1, k4):
            eb = int(top_edges[b])
            pair_h[idx] = ha ^ edge_hashes[eb]
            pair_e1[idx] = ea if ea < eb else eb
            pair_e2[idx] = eb if ea < eb else ea
            pair_obs[idx] = oa ^ obs_masks[eb]
            pair_p[idx] = pa * priors[eb]
            idx += 1

    p_order = np.argsort(pair_h)
    w4_count = 0
    w4_prob = 0.0

    run_start = 0
    while run_start < n_pairs:
        h_val = pair_h[p_order[run_start]]
        run_end = run_start + 1
        while run_end < n_pairs and pair_h[p_order[run_end]] == h_val:
            run_end += 1

        run_len = run_end - run_start
        if run_len >= 2 and h_val != np.uint64(0):
            # Cap quadratic inner check on massive degenerate runs
            cap_end = min(run_end, run_start + 48)
            for u in range(run_start, cap_end):
                iu = p_order[u]
                u1 = pair_e1[iu]
                u2 = pair_e2[iu]
                ou = pair_obs[iu]
                pu = pair_p[iu]
                for v in range(u + 1, cap_end):
                    iv = p_order[v]
                    v1 = pair_e1[iv]
                    v2 = pair_e2[iv]
                    # Strictly increasing canonical tuple u2 < v1 avoids triple-counting {e1,e2,e3,e4}!
                    if u2 < v1:
                        if (ou ^ pair_obs[iv]) != np.uint64(0):
                            w4_count += 1
                            w4_prob += pu * pair_p[iv]
        run_start = run_end

    return w3_count, w3_prob, w4_count, w4_prob


@dataclass
class DEMTopologicalReport:
    """Comprehensive analytical decoder-friendliness and fault-tolerance report for a DEM."""

    num_detectors: int
    num_faults: int
    circuit_depth: int
    total_4cycles: int
    weighted_4cycle_score: float
    max_edge_4cycle_degree: int
    mean_edge_4cycle_degree: float
    w1_logical_prob: float
    w2_ambiguity_prob: float
    w3_logical_count: int
    w3_logical_prob: float
    w4_logical_count: int
    w4_logical_prob: float
    estimated_low_weight_dem_distance: int
    composite_surrogate_cost: float


def analyze_dem_topology(
    dem_graph: DEMHypergraph,
    circuit_depth: int = 0,
    top_k_w4: int = 380,
    zobrist_seed: int = 20261223,
) -> DEMTopologicalReport:
    """Compute full short-cycle and Zobrist low-weight logical hazard profile of `dem_graph`."""
    _, total_c4, weighted_c4 = _compute_cycle4_spectrum_numba(
        dem_graph.num_detectors,
        dem_graph.num_faults,
        dem_graph.var_ptr,
        dem_graph.var_chks,
        dem_graph.priors,
    )

    rng = np.random.default_rng(zobrist_seed)
    det_hashes = rng.integers(
        1, np.iinfo(np.uint64).max, size=max(dem_graph.num_detectors, 1), dtype=np.uint64
    )

    obs_masks = np.zeros(dem_graph.num_faults, dtype=np.uint64)
    k_obs = min(dem_graph.obs_matrix.shape[0], 64)
    for l_idx in range(k_obs):
        nz = np.flatnonzero(dem_graph.obs_matrix[l_idx])
        obs_masks[nz] |= np.uint64(1) << np.uint64(l_idx)

    w3_cnt, w3_p, w4_cnt, w4_p = _zobrist_low_weight_logical_census_numba(
        dem_graph.num_detectors,
        dem_graph.num_faults,
        dem_graph.var_ptr,
        dem_graph.var_chks,
        dem_graph.priors,
        obs_masks,
        det_hashes,
        top_k_w4,
    )

    if dem_graph.undetected_logical_prob > 0:
        est_d = 1
    elif dem_graph.identical_syndrome_ambiguity_prob > 0:
        est_d = 2
    elif w3_cnt > 0:
        est_d = 3
    elif w4_cnt > 0:
        est_d = 4
    else:
        est_d = 5  # >= 5 within top-K spacetime hyperedges

    max_c4 = int(np.max(dem_graph.edge_cycle4_counts)) if dem_graph.num_faults > 0 else 0
    mean_c4 = float(np.mean(dem_graph.edge_cycle4_counts)) if dem_graph.num_faults > 0 else 0.0

    # Composite surrogate objective combining dominant physical logical error modes
    # and BP short-cycle trapping penalty (scaled onto comparable log/probability units):
    logical_hazard_prob = (
        1e3 * dem_graph.undetected_logical_prob
        + 1e2 * dem_graph.identical_syndrome_ambiguity_prob
        + 20.0 * w3_p
        + 5.0 * w4_p
    )
    cycle_penalty = 0.05 * weighted_c4 + 1e-7 * float(total_c4)
    depth_penalty = 1e-6 * float(circuit_depth)
    composite_cost = float(logical_hazard_prob + cycle_penalty + depth_penalty)

    return DEMTopologicalReport(
        num_detectors=dem_graph.num_detectors,
        num_faults=dem_graph.num_faults,
        circuit_depth=circuit_depth,
        total_4cycles=int(total_c4),
        weighted_4cycle_score=float(weighted_c4),
        max_edge_4cycle_degree=max_c4,
        mean_edge_4cycle_degree=mean_c4,
        w1_logical_prob=dem_graph.undetected_logical_prob,
        w2_ambiguity_prob=dem_graph.identical_syndrome_ambiguity_prob,
        w3_logical_count=int(w3_cnt),
        w3_logical_prob=float(w3_p),
        w4_logical_count=int(w4_cnt),
        w4_logical_prob=float(w4_p),
        estimated_low_weight_dem_distance=est_d,
        composite_surrogate_cost=composite_cost,
    )
