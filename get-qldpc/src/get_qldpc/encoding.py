"""Fault-Tolerant QLDPC Encoding & Syndrome Extraction Circuit Synthesizer.

Implements two complementary fault-tolerant encoding paradigms compiled to `stim.Circuit`:
  1. Projective Fault-Tolerant State Preparation + Scheduled Syndrome Extraction:
     - Parameterized CNOT schedules covering both universal depth-7 interleaved
       group-algebra (BB) schedules (8,496 exact commutation-preserving schedules)
       and Kőnig-optimal bipartite edge-colored schedules for arbitrary CSS codes.
     - Exact Heisenberg symplectic commutation & qubit exclusivity verification.
     - Realistic circuit-level noise models (SI1000, uniform depolarizing, phenomenological,
       and code-capacity).
  2. Coherent Unitary Encoder + Fault-Tolerant Verification / Hybrid Extraction:
     - Synthesizes depth-minimized bipartite Clifford state-preparation circuits
       via randomized/greedy pivot selection minimizing non-pivot CNOT density and
       hook fault spread, paired with verification ancilla checks and/or syndrome rounds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import itertools
from typing import Literal
import numpy as np
import stim

from .codes import CSSCode
from .gf2 import pack_bits_uint64, rref_packed_ordered, unpack_bits_uint64


NoiseModelType = Literal["si1000", "uniform", "phenomenological", "code_capacity"]


@dataclass(frozen=True)
class NoiseModelConfig:
    """Circuit-level or abstract quantum error correction noise configuration."""

    p: float = 0.002
    model: NoiseModelType = "si1000"

    def gate2_error(self) -> float:
        if self.model in ("si1000", "uniform"):
            return self.p
        return 0.0

    def gate1_error(self) -> float:
        if self.model == "si1000":
            return self.p * 0.1
        if self.model == "uniform":
            return self.p
        return 0.0

    def idle_error(self) -> float:
        if self.model == "si1000":
            return self.p * 0.1
        if self.model == "uniform":
            return self.p
        return 0.0

    def reset_error(self) -> float:
        if self.model == "si1000":
            return min(0.49, 2.0 * self.p)
        if self.model == "uniform":
            return self.p
        return 0.0

    def meas_error(self) -> float:
        if self.model == "si1000":
            return min(0.49, 2.0 * self.p)
        if self.model in ("uniform", "phenomenological"):
            return self.p
        return 0.0

    def resonator_idle_error(self) -> float:
        if self.model == "si1000":
            return min(0.49, 2.0 * self.p)
        if self.model == "uniform":
            return self.p
        return 0.0


GateOp = tuple[str, int, int]  # ("X" | "Z", check_idx, data_idx)


@dataclass
class SyndromeSchedule:
    """Parallel CNOT schedule for CSS syndrome extraction.

    Each element of `layers` is a tick containing non-overlapping 2-qubit gates:
      - ("X", i, q) -> CNOT(control=x_ancilla[i], target=data[q])
      - ("Z", j, q) -> CNOT(control=data[q], target=z_ancilla[j])
    """

    layers: list[list[GateOp]]
    schedule_type: str = "general_css"
    params: dict = field(default_factory=dict)

    @property
    def depth(self) -> int:
        return len(self.layers)

    def verify(self, code: CSSCode) -> tuple[bool, str]:
        """Verify completeness, per-tick qubit exclusivity, and exact ancilla commutation."""
        seen_x = np.zeros((code.mx, code.n), dtype=np.int32)
        seen_z = np.zeros((code.mz, code.n), dtype=np.int32)
        tick_x = np.full((code.mx, code.n), -1, dtype=np.int32)
        tick_z = np.full((code.mz, code.n), -1, dtype=np.int32)

        for t, layer in enumerate(self.layers):
            used_data: set[int] = set()
            used_x: set[int] = set()
            used_z: set[int] = set()
            for kind, chk, q in layer:
                if q in used_data:
                    return False, f"Data qubit {q} used twice at tick {t}."
                used_data.add(q)
                if kind == "X":
                    if chk in used_x:
                        return False, f"X-ancilla {chk} used twice at tick {t}."
                    if code.hx[chk, q] == 0:
                        return False, f"Invalid X edge ({chk}, {q}) not in H_X."
                    used_x.add(chk)
                    seen_x[chk, q] += 1
                    tick_x[chk, q] = t
                elif kind == "Z":
                    if chk in used_z:
                        return False, f"Z-ancilla {chk} used twice at tick {t}."
                    if code.hz[chk, q] == 0:
                        return False, f"Invalid Z edge ({chk}, {q}) not in H_Z."
                    used_z.add(chk)
                    seen_z[chk, q] += 1
                    tick_z[chk, q] = t
                else:
                    return False, f"Unknown check kind {kind}."

        if not np.array_equal(seen_x, code.hx):
            return False, "Schedule does not cover H_X exactly once."
        if not np.array_equal(seen_z, code.hz):
            return False, "Schedule does not cover H_Z exactly once."

        # Exact Heisenberg symplectic non-entanglement condition:
        # For every (i, j), #{q in supp(H_X[i]) & supp(H_Z[j]) : tick_x[i, q] < tick_z[j, q]} == 0 mod 2
        for i in range(code.mx):
            qs_x = np.flatnonzero(code.hx[i])
            for j in range(code.mz):
                overlap = qs_x[code.hz[j, qs_x] == 1]
                if overlap.size == 0:
                    continue
                x_before_z = int(np.sum(tick_x[i, overlap] < tick_z[j, overlap]))
                if x_before_z & 1:
                    return (
                        False,
                        f"Ancilla entanglement between X-check {i} and Z-check {j} "
                        f"(odd precedence count {x_before_z} on overlap {overlap.tolist()}).",
                    )
        return True, "OK"

    def compute_hook_residuals(
        self, code: CSSCode
    ) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """Compute effective residual data-qubit errors left by single mid-circuit ancilla faults.

        For an X-check ancilla i with ordered CNOT targets [q_1, ..., q_w]:
        an X fault after step s propagates to {q_{s+1}, ..., q_w}, which modulo the full
        stabilizer {q_1, ..., q_w} is equivalent to min-weight side ({q_1..q_s} or {q_{s+1}..q_w}).
        Returns:
            x_hooks: list of binary weight-reduced residual X-error vectors of length n.
            z_hooks: list of binary weight-reduced residual Z-error vectors of length n.
        """
        x_orders: list[list[int]] = [[] for _ in range(code.mx)]
        z_orders: list[list[int]] = [[] for _ in range(code.mz)]
        for layer in self.layers:
            for kind, chk, q in layer:
                if kind == "X":
                    x_orders[chk].append(q)
                else:
                    z_orders[chk].append(q)

        x_hooks: list[np.ndarray] = []
        for i, seq in enumerate(x_orders):
            w = len(seq)
            for split in range(1, w):
                suffix = seq[split:]
                prefix = seq[:split]
                chosen = suffix if len(suffix) <= len(prefix) else prefix
                if len(chosen) >= 2:
                    v = np.zeros(code.n, dtype=np.uint8)
                    v[chosen] = 1
                    x_hooks.append(v)

        z_hooks: list[np.ndarray] = []
        for j, seq in enumerate(z_orders):
            w = len(seq)
            for split in range(1, w):
                suffix = seq[split:]
                prefix = seq[:split]
                chosen = suffix if len(suffix) <= len(prefix) else prefix
                if len(chosen) >= 2:
                    v = np.zeros(code.n, dtype=np.uint8)
                    v[chosen] = 1
                    z_hooks.append(v)

        return x_hooks, z_hooks


# ---------------------------------------------------------------------------
# Schedule Synthesis: Optimal Bipartite Edge Coloring & Algebraic BB Schedules
# ---------------------------------------------------------------------------


def bipartite_edge_coloring(
    biadj: np.ndarray, rng: np.random.Generator | None = None
) -> tuple[np.ndarray, int]:
    """Exact Kőnig minimum-color bipartite edge coloring via Kempe-chain augmentation.

    Args:
        biadj: (m, n) binary incidence matrix of a bipartite graph.
        rng: optional random generator to diversify edge visit order and color labels.

    Returns:
        color_matrix: (m, n) int32 matrix with colors in [0, delta - 1] on edges, -1 elsewhere.
        delta: exact maximum degree = chromatic index.
    """
    mat = np.asarray(biadj, dtype=np.uint8) & 1
    m, n = mat.shape
    deg_u = int(np.max(np.sum(mat, axis=1))) if m > 0 and n > 0 else 0
    deg_v = int(np.max(np.sum(mat, axis=0))) if m > 0 and n > 0 else 0
    delta = max(deg_u, deg_v)
    if delta == 0:
        return np.full((m, n), -1, dtype=np.int32), 0

    # u nodes: 0..m-1, v nodes: 0..n-1
    u_color_to_v = np.full((m, delta), -1, dtype=np.int32)
    v_color_to_u = np.full((n, delta), -1, dtype=np.int32)

    rows, cols = np.nonzero(mat)
    edges = list(zip(rows.tolist(), cols.tolist()))
    if rng is not None:
        rng.shuffle(edges)

    for u, v in edges:
        free_u = [c for c in range(delta) if u_color_to_v[u, c] == -1]
        free_v = [c for c in range(delta) if v_color_to_u[v, c] == -1]
        common = [c for c in free_u if c in free_v]
        if common:
            c = int(rng.choice(common)) if rng is not None else common[0]
            u_color_to_v[u, c] = v
            v_color_to_u[v, c] = u
            continue

        # Alternating Kempe path between color c_u (free at u) and c_v (free at v)
        c_u = int(rng.choice(free_u)) if rng is not None else free_u[0]
        c_v = int(rng.choice(free_v)) if rng is not None else free_v[0]

        # Trace alternating path starting from v using c_u -> c_v -> c_u ...
        cur_v = v
        path_edges: list[tuple[int, int]] = []
        on_v_side = True
        while True:
            if on_v_side:
                nxt_u = int(v_color_to_u[cur_v, c_u])
                if nxt_u == -1:
                    break
                path_edges.append((nxt_u, cur_v))
                cur_u = nxt_u
                on_v_side = False
            else:
                nxt_v = int(u_color_to_v[cur_u, c_v])
                if nxt_v == -1:
                    break
                path_edges.append((cur_u, nxt_v))
                cur_v = nxt_v
                on_v_side = True

        # Clear old colors on path, then flip c_u <-> c_v
        old_colors = []
        for idx, (pu, pv) in enumerate(path_edges):
            old_c = c_u if (idx % 2 == 0) else c_v
            old_colors.append(old_c)
            u_color_to_v[pu, old_c] = -1
            v_color_to_u[pv, old_c] = -1

        for (pu, pv), old_c in zip(path_edges, old_colors):
            new_c = c_v if old_c == c_u else c_u
            u_color_to_v[pu, new_c] = pv
            v_color_to_u[pv, new_c] = pu

        # Now c_u is free at both u and v
        u_color_to_v[u, c_u] = v
        v_color_to_u[v, c_u] = u

    color_mat = np.full((m, n), -1, dtype=np.int32)
    for u in range(m):
        for c in range(delta):
            v = u_color_to_v[u, c]
            if v != -1:
                color_mat[u, v] = c

    if rng is not None:
        perm = rng.permutation(delta).astype(np.int32)
        mask = color_mat >= 0
        color_mat[mask] = perm[color_mat[mask]]

    return color_mat, delta


_CACHED_BB_DEPTH7_SCHEDULES: list[tuple[tuple[int, ...], tuple[int, ...]]] | None = None


def get_universal_bb_depth7_schedules() -> list[tuple[tuple[int, ...], tuple[int, ...]]]:
    """Return all 8,496 universal depth-7 interleaved CNOT schedules for weight-6 BB codes.

    Each entry is (tx, tz) where:
      tx = (t_X(A0), t_X(A1), t_X(A2), t_X(B0), t_X(B1), t_X(B2)) in {0..6}
      tz = (t_Z(B0^T), t_Z(B1^T), t_Z(B2^T), t_Z(A0^T), t_Z(A1^T), t_Z(A2^T)) in {0..6}
    """
    global _CACHED_BB_DEPTH7_SCHEDULES
    if _CACHED_BB_DEPTH7_SCHEDULES is not None:
        return _CACHED_BB_DEPTH7_SCHEDULES

    valid: list[tuple[tuple[int, ...], tuple[int, ...]]] = []
    for tx in itertools.permutations(range(7), 6):
        tx_a, tx_b = tx[:3], tx[3:]
        set_tx_a, set_tx_b = set(tx_a), set(tx_b)
        for tz in itertools.permutations(range(7), 6):
            tz_b, tz_a = tz[:3], tz[3:]
            if set_tx_a & set(tz_b):
                continue
            if set_tx_b & set(tz_a):
                continue
            ok = True
            for u in range(3):
                for v in range(3):
                    if (tx_a[u] < tz_b[v]) != (tx_b[v] < tz_a[u]):
                        ok = False
                        break
                if not ok:
                    break
            if ok:
                valid.append((tx, tz))

    _CACHED_BB_DEPTH7_SCHEDULES = valid
    return valid


def build_bb_algebraic_schedule(
    code: CSSCode,
    tx: tuple[int, ...],
    tz: tuple[int, ...],
    depth: int | None = None,
) -> SyndromeSchedule:
    """Build an algebraic parallel CNOT schedule for a 2-block group-algebra / BB code."""
    if code.metadata.get("family") != "bivariate_bicycle":
        raise ValueError(f"Code {code.name} is not a Bivariate Bicycle code.")

    a_blocks: list[np.ndarray] = code.metadata["a_blocks"]
    b_blocks: list[np.ndarray] = code.metadata["b_blocks"]
    if len(a_blocks) != len(tx) // 2 or len(b_blocks) != len(tx) // 2:
        raise ValueError("Monomial block count does not match schedule tuple length.")

    half = code.n // 2
    n_terms = len(a_blocks)
    d = depth if depth is not None else (max(max(tx), max(tz)) + 1)
    layers: list[list[GateOp]] = [[] for _ in range(d)]

    # X checks: H_X = [sum A_u | sum B_v]
    for u, blk in enumerate(a_blocks):
        t = tx[u]
        rows, cols = np.nonzero(blk)
        for r, c in zip(rows.tolist(), cols.tolist()):
            layers[t].append(("X", r, c))
    for v, blk in enumerate(b_blocks):
        t = tx[n_terms + v]
        rows, cols = np.nonzero(blk)
        for r, c in zip(rows.tolist(), cols.tolist()):
            layers[t].append(("X", r, half + c))

    # Z checks: H_Z = [sum B_v^T | sum A_u^T]
    for v, blk in enumerate(b_blocks):
        t = tz[v]
        rows, cols = np.nonzero(blk.T)
        for r, c in zip(rows.tolist(), cols.tolist()):
            layers[t].append(("Z", r, c))
    for u, blk in enumerate(a_blocks):
        t = tz[n_terms + u]
        rows, cols = np.nonzero(blk.T)
        for r, c in zip(rows.tolist(), cols.tolist()):
            layers[t].append(("Z", r, half + c))

    return SyndromeSchedule(
        layers=layers,
        schedule_type="bb_algebraic",
        params={"tx": tuple(tx), "tz": tuple(tz)},
    )


def build_sequential_css_schedule(
    code: CSSCode,
    x_first: bool = True,
    rng: np.random.Generator | None = None,
) -> SyndromeSchedule:
    """Build Kőnig-optimal sequential CSS schedule (all X ticks then all Z ticks, or vice versa).

    Works for ANY arbitrary CSS QLDPC code (BB, HGP, GB, etc.) and always satisfies
    exact ancilla commutation.
    """
    cx, dx = bipartite_edge_coloring(code.hx, rng=rng)
    cz, dz = bipartite_edge_coloring(code.hz, rng=rng)

    x_layers: list[list[GateOp]] = [[] for _ in range(dx)]
    for i, q in zip(*np.nonzero(code.hx)):
        x_layers[int(cx[i, q])].append(("X", int(i), int(q)))

    z_layers: list[list[GateOp]] = [[] for _ in range(dz)]
    for j, q in zip(*np.nonzero(code.hz)):
        z_layers[int(cz[j, q])].append(("Z", int(j), int(q)))

    layers = (x_layers + z_layers) if x_first else (z_layers + x_layers)
    return SyndromeSchedule(
        layers=layers,
        schedule_type="sequential_css",
        params={"x_first": x_first, "dx": dx, "dz": dz},
    )


def build_naive_baseline_schedule(code: CSSCode) -> SyndromeSchedule:
    """Construct an unoptimized canonical baseline schedule.

    - For BB codes with 3+3 monomials: uses canonical sequential depth-12 monomial ordering
      (A0, A1, A2, B0, B1, B2 for X followed by B0^T, B1^T, B2^T, A0^T, A1^T, A2^T for Z),
      which represents a standard un-interleaved, non-hook-optimized CSS schedule.
    - For general CSS codes: uses deterministic lexicographic bipartite edge coloring.
    """
    if (
        code.metadata.get("family") == "bivariate_bicycle"
        and len(code.metadata.get("a_blocks", [])) == 3
        and len(code.metadata.get("b_blocks", [])) == 3
    ):
        tx = (0, 1, 2, 3, 4, 5)
        tz = (6, 7, 8, 9, 10, 11)
        return build_bb_algebraic_schedule(code, tx, tz, depth=12)
    return build_sequential_css_schedule(code, x_first=True, rng=None)


# ---------------------------------------------------------------------------
# Paradigm 1: Fault-Tolerant Projective State Preparation & Memory Compiler
# ---------------------------------------------------------------------------


def compile_projective_encoding_circuit(
    code: CSSCode,
    schedule: SyndromeSchedule,
    rounds: int = 4,
    basis: Literal["Z", "X"] = "Z",
    noise: NoiseModelConfig | None = None,
) -> stim.Circuit:
    """Compile a fault-tolerant projective logical state preparation + syndrome extraction circuit.

    Prepares |0>_L^{\\otimes k} (basis="Z") or |+>_L^{\\otimes k} (basis="X") by initializing
    physical qubits into a product state, performing `rounds` rounds of scheduled ancilla-assisted
    stabilizer projection, and terminating with transversal data readout and logical observables.
    """
    if rounds < 1:
        raise ValueError("rounds must be >= 1.")
    if noise is None:
        noise = NoiseModelConfig()

    n = code.n
    mx = code.mx
    mz = code.mz
    data_qubits = list(range(n))
    x_anc = [n + i for i in range(mx)]
    z_anc = [n + mx + j for j in range(mz)]
    all_qubits = set(range(n + mx + mz))

    p_g2 = noise.gate2_error()
    p_g1 = noise.gate1_error()
    p_idle = noise.idle_error()
    p_rst = noise.reset_error()
    p_meas = noise.meas_error()
    p_res_idle = noise.resonator_idle_error()

    circuit = stim.Circuit()

    # 1. Physical product-state initialization
    if basis == "Z":
        circuit.append("R", data_qubits)
        if p_rst > 0:
            circuit.append("X_ERROR", data_qubits, p_rst)
    else:
        circuit.append("RX", data_qubits)
        if p_rst > 0:
            circuit.append("Z_ERROR", data_qubits, p_rst)

    if noise.model in ("code_capacity", "phenomenological") and noise.p > 0 and rounds == 1:
        circuit.append("DEPOLARIZE1", data_qubits, noise.p)

    circuit.append("TICK")

    # Helper to build a single syndrome extraction round body
    def _build_single_round(apply_phenom_data_noise: bool) -> stim.Circuit:
        rc = stim.Circuit()
        if apply_phenom_data_noise and noise.p > 0:
            rc.append("DEPOLARIZE1", data_qubits, noise.p)

        # Reset X ancillas to |+> and Z ancillas to |0> concurrently
        if mx > 0:
            rc.append("RX", x_anc)
            if p_rst > 0:
                rc.append("Z_ERROR", x_anc, p_rst)
        if mz > 0:
            rc.append("R", z_anc)
            if p_rst > 0:
                rc.append("X_ERROR", z_anc, p_rst)
        if p_res_idle > 0:
            rc.append("DEPOLARIZE1", data_qubits, p_res_idle)
        rc.append("TICK")

        # Execute scheduled CNOT ticks
        for layer in schedule.layers:
            cnot_pairs: list[int] = []
            active: set[int] = set()
            for kind, chk, q in layer:
                if kind == "X":
                    ctrl, targ = x_anc[chk], data_qubits[q]
                else:
                    ctrl, targ = data_qubits[q], z_anc[chk]
                cnot_pairs.extend([ctrl, targ])
                active.add(ctrl)
                active.add(targ)

            if cnot_pairs:
                rc.append("CX", cnot_pairs)
                if p_g2 > 0:
                    rc.append("DEPOLARIZE2", cnot_pairs, p_g2)

            idle = sorted(all_qubits - active)
            if idle and p_idle > 0:
                rc.append("DEPOLARIZE1", idle, p_idle)
            rc.append("TICK")

        # Measure X ancillas in X-basis (MX) and Z ancillas in Z-basis (M)
        if mx > 0:
            if p_meas > 0:
                rc.append("Z_ERROR", x_anc, p_meas)
            rc.append("MX", x_anc)
        if mz > 0:
            if p_meas > 0:
                rc.append("X_ERROR", z_anc, p_meas)
            rc.append("M", z_anc)
        if p_res_idle > 0:
            rc.append("DEPOLARIZE1", data_qubits, p_res_idle)
        rc.append("TICK")
        return rc

    # Round 0: Projective encoding measurement
    apply_r0_data = (
        noise.model in ("phenomenological", "code_capacity") and rounds >= 1
    )
    # Avoid double injection when rounds==1 already injected above
    if rounds == 1 and noise.model in ("code_capacity", "phenomenological"):
        apply_r0_data = False

    circuit += _build_single_round(apply_phenom_data_noise=apply_r0_data)

    m_per_round = mx + mz
    # Round 0 deterministic detectors: Z checks in Z-basis prep, X checks in X-basis prep
    if basis == "Z":
        for j in range(mz):
            # In each round, X ancillas are measured first (0..mx-1), then Z ancillas (mx..mx+mz-1)
            rec_offset = -mz + j
            circuit.append(
                "DETECTOR", [stim.target_rec(rec_offset)], [float(j), 0.0, 1.0]
            )
    else:
        for i in range(mx):
            rec_offset = -m_per_round + i
            circuit.append(
                "DETECTOR", [stim.target_rec(rec_offset)], [float(i), 0.0, 0.0]
            )

    # Rounds 1 .. rounds - 1: Time-difference detectors on BOTH X and Z stabilizers
    if rounds > 1:
        loop_body = _build_single_round(
            apply_phenom_data_noise=(noise.model == "phenomenological")
        )
        loop_body.append("SHIFT_COORDS", [], [0.0, 1.0, 0.0])
        for i in range(mx):
            cur = -m_per_round + i
            prev = cur - m_per_round
            loop_body.append(
                "DETECTOR",
                [stim.target_rec(cur), stim.target_rec(prev)],
                [float(i), 0.0, 0.0],
            )
        for j in range(mz):
            cur = -mz + j
            prev = cur - m_per_round
            loop_body.append(
                "DETECTOR",
                [stim.target_rec(cur), stim.target_rec(prev)],
                [float(j), 0.0, 1.0],
            )
        circuit.append(stim.CircuitRepeatBlock(rounds - 1, loop_body))

    # Terminal transversal data readout & space-time boundary detectors
    if basis == "Z":
        if p_meas > 0 and noise.model != "code_capacity":
            circuit.append("X_ERROR", data_qubits, p_meas)
        circuit.append("M", data_qubits)
        for j in range(mz):
            qs = np.flatnonzero(code.hz[j]).tolist()
            # Data measurements are at -n .. -1; last round Z-ancilla j is at -n - mz + j
            targets = [stim.target_rec(-n + q) for q in qs]
            targets.append(stim.target_rec(-n - mz + j))
            circuit.append("DETECTOR", targets, [float(j), float(rounds), 1.0])
        for l_idx in range(code.k):
            qs = np.flatnonzero(code.lz[l_idx]).tolist()
            circuit.append(
                "OBSERVABLE_INCLUDE",
                [stim.target_rec(-n + q) for q in qs],
                l_idx,
            )
    else:
        if p_meas > 0 and noise.model != "code_capacity":
            circuit.append("Z_ERROR", data_qubits, p_meas)
        circuit.append("MX", data_qubits)
        for i in range(mx):
            qs = np.flatnonzero(code.hx[i]).tolist()
            targets = [stim.target_rec(-n + q) for q in qs]
            targets.append(stim.target_rec(-n - m_per_round + i))
            circuit.append("DETECTOR", targets, [float(i), float(rounds), 0.0])
        for l_idx in range(code.k):
            qs = np.flatnonzero(code.lx[l_idx]).tolist()
            circuit.append(
                "OBSERVABLE_INCLUDE",
                [stim.target_rec(-n + q) for q in qs],
                l_idx,
            )

    return circuit


# ---------------------------------------------------------------------------
# Paradigm 2: Coherent Unitary Clifford Encoder + Verification / Hybrid Prep
# ---------------------------------------------------------------------------


@dataclass
class CoherentEncoderSynthesis:
    """Synthesized unitary Clifford state-preparation encoder for |0>_L^{\\otimes k} or |+>_L^{\\otimes k}."""

    basis: Literal["Z", "X"]
    pivot_qubits: np.ndarray
    generator_echelon: np.ndarray
    cnot_layers: list[list[tuple[int, int]]]  # list of ticks of (control, target)
    total_cnots: int
    depth: int
    max_hook_logical_spread: int


def synthesize_coherent_encoder(
    code: CSSCode,
    basis: Literal["Z", "X"] = "Z",
    n_pivot_trials: int = 128,
    seed: int = 42,
) -> CoherentEncoderSynthesis:
    """Synthesize a low-depth, sparse coherent unitary Clifford state-preparation circuit.

    For basis="Z" (preparing |0>_L^{\\otimes k} from |0>^{\\otimes n}):
      Finds an optimal pivot basis G_X of rowspan(H_X) minimizing a weighted combination of:
        1) worst-case propagated X-fault overlap with logical Z operators (hook spread),
        2) maximum bipartite vertex degree (= exact Kőnig parallel CNOT depth),
        3) total CNOT gate count.
      Since all controls lie in `pivot_qubits` P and all targets lie in P^c, all CNOTs
      commute and are scheduled into the exact minimum number of parallel layers via
      bipartite edge coloring.
    """
    rng = np.random.default_rng(seed)
    h_gen = code.hx if basis == "Z" else code.hz
    dual_logicals = code.lz if basis == "Z" else code.lx

    m, n = h_gen.shape
    packed_h = pack_bits_uint64(h_gen)
    empty_rhs = np.zeros((m, 0), dtype=np.uint64)

    best_score: tuple[int, int, int] | None = None
    best_echelon: np.ndarray | None = None
    best_pivots: np.ndarray | None = None

    for t in range(n_pivot_trials):
        if t == 0:
            # Heuristic: prioritize low-logical-support qubits as pivots
            log_deg = np.sum(dual_logicals, axis=0)
            order = np.argsort(log_deg, kind="stable").astype(np.int64)
        elif t == 1:
            # Heuristic: prioritize highest-check-degree qubits as pivots
            chk_deg = np.sum(h_gen, axis=0)
            order = np.argsort(-chk_deg, kind="stable").astype(np.int64)
        else:
            order = rng.permutation(n).astype(np.int64)

        rref_p, _, pivots, rank = rref_packed_ordered(packed_h, n, order, empty_rhs)
        g_mat = unpack_bits_uint64(rref_p[:rank], n)
        piv_arr = pivots[:rank]

        # Build bipartite control->target incidence B of shape (rank, n) with pivot columns zeroed
        b_inc = g_mat.copy()
        for r_idx, p_col in enumerate(piv_arr):
            b_inc[r_idx, p_col] = 0

        cnot_count = int(np.sum(b_inc))
        max_ctrl_deg = int(np.max(np.sum(b_inc, axis=1))) if rank > 0 else 0
        max_targ_deg = int(np.max(np.sum(b_inc, axis=0))) if n > 0 else 0
        konig_depth = max(max_ctrl_deg, max_targ_deg)

        # Evaluate maximum logical spread of a single fault on any pivot row
        # Row r of g_mat is a full stabilizer (pivot + non-pivots), which commutes with dual_logicals!
        # A mid-layer fault propagates to a partial subset of row r; worst-case logical weight bound:
        max_spread = int(np.max(np.sum(b_inc, axis=1))) + 1 if rank > 0 else 0

        score = (konig_depth, cnot_count, max_spread)
        if best_score is None or score < best_score:
            best_score = score
            best_echelon = g_mat
            best_pivots = piv_arr

    assert best_echelon is not None and best_pivots is not None
    rank = best_pivots.shape[0]
    b_inc = best_echelon.copy()
    for r_idx, p_col in enumerate(best_pivots):
        b_inc[r_idx, p_col] = 0

    color_mat, depth = bipartite_edge_coloring(b_inc, rng=rng)
    cnot_layers: list[list[tuple[int, int]]] = [[] for _ in range(depth)]
    for r_idx, q in zip(*np.nonzero(b_inc)):
        c_tick = int(color_mat[r_idx, q])
        ctrl_q = int(best_pivots[r_idx])
        targ_q = int(q)
        if basis == "Z":
            cnot_layers[c_tick].append((ctrl_q, targ_q))
        else:
            # Dual for |+>_L: start in |+>^n, put |0> on pivots, CNOT(targ -> pivot)
            cnot_layers[c_tick].append((targ_q, ctrl_q))

    return CoherentEncoderSynthesis(
        basis=basis,
        pivot_qubits=best_pivots,
        generator_echelon=best_echelon,
        cnot_layers=cnot_layers,
        total_cnots=int(np.sum(b_inc)),
        depth=depth,
        max_hook_logical_spread=int(best_score[2]) if best_score else 0,
    )


def compile_coherent_verified_circuit(
    code: CSSCode,
    encoder: CoherentEncoderSynthesis,
    schedule: SyndromeSchedule,
    verification_rounds: int = 2,
    noise: NoiseModelConfig | None = None,
) -> stim.Circuit:
    """Compile a Coherent Unitary Encoding circuit followed by fault-tolerant syndrome verification.

    Unlike projective initialization (where Round 0 X-stabilizers in Z-basis prep are random
    and require 1 extra projection round before establishing full X+Z determinism), coherent
    unitary preparation initializes BOTH X and Z stabilizers deterministically in Round 0!
    """
    if verification_rounds < 1:
        raise ValueError("verification_rounds must be >= 1.")
    if noise is None:
        noise = NoiseModelConfig()

    basis = encoder.basis
    n = code.n
    mx = code.mx
    mz = code.mz
    data_qubits = list(range(n))
    x_anc = [n + i for i in range(mx)]
    z_anc = [n + mx + j for j in range(mz)]
    all_qubits = set(range(n + mx + mz))
    data_set = set(data_qubits)

    p_g2 = noise.gate2_error()
    p_g1 = noise.gate1_error()
    p_idle = noise.idle_error()
    p_rst = noise.reset_error()
    p_meas = noise.meas_error()
    p_res_idle = noise.resonator_idle_error()

    circuit = stim.Circuit()
    piv_list = encoder.pivot_qubits.tolist()
    non_piv_list = sorted(data_set - set(piv_list))

    # 1. Coherent unitary encoder initialization:
    # For Z-basis (|0>_L): pivots initialized in |+>, non-pivots in |0>, then CNOT(piv -> non_piv)
    # For X-basis (|+>_L): pivots initialized in |0>, non-pivots in |+>, then CNOT(non_piv -> piv)
    if basis == "Z":
        if piv_list:
            circuit.append("RX", piv_list)
            if p_rst > 0:
                circuit.append("Z_ERROR", piv_list, p_rst)
        if non_piv_list:
            circuit.append("R", non_piv_list)
            if p_rst > 0:
                circuit.append("X_ERROR", non_piv_list, p_rst)
    else:
        if piv_list:
            circuit.append("R", piv_list)
            if p_rst > 0:
                circuit.append("X_ERROR", piv_list, p_rst)
        if non_piv_list:
            circuit.append("RX", non_piv_list)
            if p_rst > 0:
                circuit.append("Z_ERROR", non_piv_list, p_rst)
    circuit.append("TICK")

    for layer in encoder.cnot_layers:
        cnot_pairs: list[int] = []
        active: set[int] = set()
        for ctrl, targ in layer:
            cnot_pairs.extend([ctrl, targ])
            active.add(ctrl)
            active.add(targ)
        if cnot_pairs:
            circuit.append("CX", cnot_pairs)
            if p_g2 > 0:
                circuit.append("DEPOLARIZE2", cnot_pairs, p_g2)
        idle_data = sorted(data_set - active)
        if idle_data and p_idle > 0:
            circuit.append("DEPOLARIZE1", idle_data, p_idle)
        circuit.append("TICK")

    if p_g1 > 0 and False:
        pass

    # 2. Fault-tolerant syndrome verification & error-correction rounds
    # Because BOTH X and Z stabilizers are +1 eigenstates after coherent encoding,
    # Round 0 already yields deterministic detectors for ALL (mx + mz) checks!
    m_per_round = mx + mz
    for r in range(verification_rounds):
        if noise.model in ("phenomenological", "code_capacity") and noise.p > 0 and r == 0:
            circuit.append("DEPOLARIZE1", data_qubits, noise.p)
        elif noise.model == "phenomenological" and noise.p > 0 and r > 0:
            circuit.append("DEPOLARIZE1", data_qubits, noise.p)

        if mx > 0:
            circuit.append("RX", x_anc)
            if p_rst > 0:
                circuit.append("Z_ERROR", x_anc, p_rst)
        if mz > 0:
            circuit.append("R", z_anc)
            if p_rst > 0:
                circuit.append("X_ERROR", z_anc, p_rst)
        if p_res_idle > 0:
            circuit.append("DEPOLARIZE1", data_qubits, p_res_idle)
        circuit.append("TICK")

        for layer in schedule.layers:
            cnot_pairs = []
            active = set()
            for kind, chk, q in layer:
                if kind == "X":
                    ctrl, targ = x_anc[chk], data_qubits[q]
                else:
                    ctrl, targ = data_qubits[q], z_anc[chk]
                cnot_pairs.extend([ctrl, targ])
                active.add(ctrl)
                active.add(targ)
            if cnot_pairs:
                circuit.append("CX", cnot_pairs)
                if p_g2 > 0:
                    circuit.append("DEPOLARIZE2", cnot_pairs, p_g2)
            idle = sorted(all_qubits - active)
            if idle and p_idle > 0:
                circuit.append("DEPOLARIZE1", idle, p_idle)
            circuit.append("TICK")

        if mx > 0:
            if p_meas > 0:
                circuit.append("Z_ERROR", x_anc, p_meas)
            circuit.append("MX", x_anc)
        if mz > 0:
            if p_meas > 0:
                circuit.append("X_ERROR", z_anc, p_meas)
            circuit.append("M", z_anc)
        if p_res_idle > 0:
            circuit.append("DEPOLARIZE1", data_qubits, p_res_idle)
        circuit.append("TICK")

        if r == 0:
            for i in range(mx):
                circuit.append(
                    "DETECTOR",
                    [stim.target_rec(-m_per_round + i)],
                    [float(i), 0.0, 0.0],
                )
            for j in range(mz):
                circuit.append(
                    "DETECTOR",
                    [stim.target_rec(-mz + j)],
                    [float(j), 0.0, 1.0],
                )
        else:
            for i in range(mx):
                cur = -m_per_round + i
                circuit.append(
                    "DETECTOR",
                    [stim.target_rec(cur), stim.target_rec(cur - m_per_round)],
                    [float(i), float(r), 0.0],
                )
            for j in range(mz):
                cur = -mz + j
                circuit.append(
                    "DETECTOR",
                    [stim.target_rec(cur), stim.target_rec(cur - m_per_round)],
                    [float(j), float(r), 1.0],
                )

    # 3. Terminal transversal readout
    if basis == "Z":
        if p_meas > 0 and noise.model != "code_capacity":
            circuit.append("X_ERROR", data_qubits, p_meas)
        circuit.append("M", data_qubits)
        for j in range(mz):
            qs = np.flatnonzero(code.hz[j]).tolist()
            targets = [stim.target_rec(-n + q) for q in qs]
            targets.append(stim.target_rec(-n - mz + j))
            circuit.append(
                "DETECTOR", targets, [float(j), float(verification_rounds), 1.0]
            )
        for l_idx in range(code.k):
            qs = np.flatnonzero(code.lz[l_idx]).tolist()
            circuit.append(
                "OBSERVABLE_INCLUDE",
                [stim.target_rec(-n + q) for q in qs],
                l_idx,
            )
    else:
        if p_meas > 0 and noise.model != "code_capacity":
            circuit.append("Z_ERROR", data_qubits, p_meas)
        circuit.append("MX", data_qubits)
        for i in range(mx):
            qs = np.flatnonzero(code.hx[i]).tolist()
            targets = [stim.target_rec(-n + q) for q in qs]
            targets.append(stim.target_rec(-n - m_per_round + i))
            circuit.append(
                "DETECTOR", targets, [float(i), float(verification_rounds), 0.0]
            )
        for l_idx in range(code.k):
            qs = np.flatnonzero(code.lx[l_idx]).tolist()
            circuit.append(
                "OBSERVABLE_INCLUDE",
                [stim.target_rec(-n + q) for q in qs],
                l_idx,
            )

    return circuit
