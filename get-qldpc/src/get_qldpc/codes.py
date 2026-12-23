"""Structured QLDPC code families and code distance analysis.

Implements:
  - CSSCode container with automatic canonical logical operator extraction,
    Tanner degree profiling, and randomized information-set distance upper-bound
    estimation (Panteleev-Kalachev / Bravyi randomized window method).
  - Bivariate Bicycle (BB) / Two-Block Group Algebra codes over F_2[C_l x C_m]
    (including [[18, 4, 4]], [[36, 4, 6]], [[72, 12, 6]], [[90, 8, 10]],
    and [[144, 12, 12]] Gross code).
  - Hypergraph Product (HGP) codes from arbitrary classical LDPC parity checks.
  - Generalized Bicycle (GB) 1D circulant codes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np

from .gf2 import (
    compute_css_logicals,
    pack_bits_uint64,
    rank_gf2,
    row_hamming_weight_packed,
    rref_packed_ordered,
    unpack_bits_uint64,
)


@dataclass
class CSSCode:
    """Representation of an [[n, k, d]] CSS Quantum LDPC code."""

    name: str
    hx: np.ndarray
    hz: np.ndarray
    lx: np.ndarray = field(init=False)
    lz: np.ndarray = field(init=False)
    n: int = field(init=False)
    k: int = field(init=False)
    mx: int = field(init=False)
    mz: int = field(init=False)
    nominal_distance: int | None = None
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.hx = (np.asarray(self.hx, dtype=np.uint8) & 1).copy()
        self.hz = (np.asarray(self.hz, dtype=np.uint8) & 1).copy()
        if self.hx.ndim != 2 or self.hz.ndim != 2:
            raise ValueError("hx and hz must be 2D binary matrices.")
        if self.hx.shape[1] != self.hz.shape[1]:
            raise ValueError("hx and hz must have identical column counts.")

        self.mx, self.n = self.hx.shape
        self.mz = self.hz.shape[0]
        self.lx, self.lz = compute_css_logicals(self.hx, self.hz, reduce_weights=True)
        self.k = int(self.lx.shape[0])

    @property
    def max_check_weight(self) -> int:
        wx = int(np.max(np.sum(self.hx, axis=1))) if self.mx > 0 else 0
        wz = int(np.max(np.sum(self.hz, axis=1))) if self.mz > 0 else 0
        return max(wx, wz)

    @property
    def max_qubit_degree(self) -> int:
        dx = int(np.max(np.sum(self.hx, axis=0))) if self.n > 0 else 0
        dz = int(np.max(np.sum(self.hz, axis=0))) if self.n > 0 else 0
        return dx + dz

    def estimate_distance_upper_bound(
        self, n_trials: int = 256, seed: int = 1234
    ) -> tuple[int, int, int]:
        """Estimate CSS code distance upper bound min(d_X, d_Z) via randomized RREF kernel search.

        For each trial, applies a random column permutation to H_Z (resp. H_X), computes
        kernel basis elements of minimum weight from the free columns, and checks whether
        they act non-trivially on the dual logical operators L_Z (resp. L_X).

        Returns:
            d_est: min(d_x_ub, d_z_ub)
            d_x_ub: minimum non-trivial X-logical operator weight found
            d_z_ub: minimum non-trivial Z-logical operator weight found
        """
        if self.k == 0:
            return 0, 0, 0
        rng = np.random.default_rng(seed)
        dx = _min_nontrivial_kernel_weight(self.hz, self.lz, self.lx, n_trials, rng)
        dz = _min_nontrivial_kernel_weight(self.hx, self.lx, self.lz, n_trials, rng)
        return min(dx, dz), dx, dz

    def summary(self) -> str:
        d_str = str(self.nominal_distance) if self.nominal_distance is not None else "?"
        if self.k > 0:
            wt_str = (
                f"([{int(self.lx.sum(1).min())},{int(self.lx.sum(1).max())}] X, "
                f"[{int(self.lz.sum(1).min())},{int(self.lz.sum(1).max())}] Z)"
            )
        else:
            wt_str = "(k=0)"
        return (
            f"{self.name}: [[{self.n}, {self.k}, {d_str}]], "
            f"checks=({self.mx} X, {self.mz} Z), "
            f"max_check_wt={self.max_check_weight}, "
            f"logical_wt_range={wt_str}"
        )


def _min_nontrivial_kernel_weight(
    h_check: np.ndarray,
    dual_logicals: np.ndarray,
    seed_logicals: np.ndarray,
    n_trials: int,
    rng: np.random.Generator,
) -> int:
    """Randomized information-set search for minimal-weight vector in ker(h_check) \\ ker(dual_logicals)."""
    n = h_check.shape[1]
    best_w = int(np.min(np.sum(seed_logicals, axis=1)))
    packed_h = pack_bits_uint64(h_check)
    empty_rhs = np.zeros((h_check.shape[0], 0), dtype=np.uint64)
    dual_t = dual_logicals.astype(np.int32).T

    for _ in range(n_trials):
        perm = rng.permutation(n).astype(np.int64)
        rref_p, _, pivots, rank = rref_packed_ordered(packed_h, n, perm, empty_rhs)
        rref_u = unpack_bits_uint64(rref_p[:rank], n)
        piv_arr = pivots[:rank]
        piv_mask = np.zeros(n, dtype=np.bool_)
        piv_mask[piv_arr] = True
        free_cols = np.flatnonzero(~piv_mask)

        # Each free column f defines a sparse kernel basis vector v_f with weight 1 on free_cols
        for f in free_cols:
            vec = np.zeros(n, dtype=np.uint8)
            vec[f] = 1
            col_slice = rref_u[:, f]
            vec[piv_arr[col_slice == 1]] = 1
            w = int(np.sum(vec))
            if w < best_w:
                if np.any((vec.astype(np.int32) @ dual_t) & 1):
                    best_w = w
                    if best_w <= 2:
                        return best_w
    return best_w


def cyclic_shift_matrix(size: int, power: int = 1) -> np.ndarray:
    """Construct `size x size` cyclic permutation matrix S^power."""
    power = power % size
    mat = np.zeros((size, size), dtype=np.uint8)
    for r in range(size):
        mat[r, (r + power) % size] = 1
    return mat


def bivariate_monomial(ell: int, m: int, x_pow: int, y_pow: int) -> np.ndarray:
    """Construct x^{x_pow} y^{y_pow} = S_ell^{x_pow} \\otimes S_m^{y_pow} of size (ell*m, ell*m)."""
    sx = cyclic_shift_matrix(ell, x_pow)
    sy = cyclic_shift_matrix(m, y_pow)
    return np.kron(sx, sy).astype(np.uint8)


def build_bivariate_bicycle_code(
    ell: int,
    m: int,
    a_terms: list[tuple[int, int]],
    b_terms: list[tuple[int, int]],
    name: str | None = None,
    nominal_distance: int | None = None,
) -> CSSCode:
    """Construct a Bivariate Bicycle (BB) / 2BGA code over F_2[C_ell x C_m].

    Args:
        ell: cyclic order of x.
        m: cyclic order of y.
        a_terms: list of (x_exponent, y_exponent) monomials summing to A(x, y) mod 2.
        b_terms: list of (x_exponent, y_exponent) monomials summing to B(x, y) mod 2.
        name: optional human-readable code name.
        nominal_distance: known theoretical distance d.

    Returns:
        CSSCode with n = 2 * ell * m, H_X = [A | B], H_Z = [B^T | A^T], plus decomposed
        monomial blocks stored in `code.metadata` for algebraic CNOT scheduling.
    """
    block_size = ell * m
    a_blocks = [bivariate_monomial(ell, m, xp, yp) for xp, yp in a_terms]
    b_blocks = [bivariate_monomial(ell, m, xp, yp) for xp, yp in b_terms]

    a_mat = np.zeros((block_size, block_size), dtype=np.uint8)
    for blk in a_blocks:
        a_mat ^= blk
    b_mat = np.zeros((block_size, block_size), dtype=np.uint8)
    for blk in b_blocks:
        b_mat ^= blk

    hx = np.hstack([a_mat, b_mat])
    hz = np.hstack([b_mat.T.copy(), a_mat.T.copy()])

    code_name = name or f"BB({ell}x{m})"
    return CSSCode(
        name=code_name,
        hx=hx,
        hz=hz,
        nominal_distance=nominal_distance,
        metadata={
            "family": "bivariate_bicycle",
            "ell": ell,
            "m": m,
            "a_terms": list(a_terms),
            "b_terms": list(b_terms),
            "a_blocks": a_blocks,
            "b_blocks": b_blocks,
        },
    )


def build_hypergraph_product_code(
    h1: np.ndarray,
    h2: np.ndarray | None = None,
    name: str | None = None,
    nominal_distance: int | None = None,
) -> CSSCode:
    """Construct Tillich-Zemor Hypergraph Product (HGP) CSS code from H1 and H2.

    H_X = [H_1 \\otimes I_{n_2}  |  I_{m_1} \\otimes H_2^T]
    H_Z = [I_{n_1} \\otimes H_2  |  H_1^T \\otimes I_{m_2}]
    """
    h1_arr = np.asarray(h1, dtype=np.uint8) & 1
    h2_arr = h1_arr.copy() if h2 is None else (np.asarray(h2, dtype=np.uint8) & 1)
    m1, n1 = h1_arr.shape
    m2, n2 = h2_arr.shape

    hx_left = np.kron(h1_arr, np.eye(n2, dtype=np.uint8))
    hx_right = np.kron(np.eye(m1, dtype=np.uint8), h2_arr.T)
    hx = (np.hstack([hx_left, hx_right]) & 1).astype(np.uint8)

    hz_left = np.kron(np.eye(n1, dtype=np.uint8), h2_arr)
    hz_right = np.kron(h1_arr.T, np.eye(m2, dtype=np.uint8))
    hz = (np.hstack([hz_left, hz_right]) & 1).astype(np.uint8)

    code_name = name or f"HGP({m1}x{n1},{m2}x{n2})"
    return CSSCode(
        name=code_name,
        hx=hx,
        hz=hz,
        nominal_distance=nominal_distance,
        metadata={
            "family": "hypergraph_product",
            "m1": m1,
            "n1": n1,
            "m2": m2,
            "n2": n2,
        },
    )


def build_generalized_bicycle_code(
    ell: int,
    a_shifts: list[int],
    b_shifts: list[int],
    name: str | None = None,
    nominal_distance: int | None = None,
) -> CSSCode:
    """Construct 1D Generalized Bicycle (GB) CSS code of length n = 2 * ell."""
    return build_bivariate_bicycle_code(
        ell=ell,
        m=1,
        a_terms=[(s, 0) for s in a_shifts],
        b_terms=[(s, 0) for s in b_shifts],
        name=name or f"GB({ell})",
        nominal_distance=nominal_distance,
    )


def classical_circulant_code(length: int, shifts: list[int], trim_rows: int = 0) -> np.ndarray:
    """Construct a classical circulant parity-check matrix of shape (length - trim_rows, length)."""
    h = np.zeros((length, length), dtype=np.uint8)
    for s in shifts:
        h ^= cyclic_shift_matrix(length, s)
    if trim_rows > 0:
        return h[: length - trim_rows]
    return h


# ---------------------------------------------------------------------------
# Standard Literature Benchmark Code Presets
# ---------------------------------------------------------------------------


def preset_bb_18_4_4() -> CSSCode:
    """Compact weight-6 Bivariate Bicycle [[18, 4, 4]] code (ell=3, m=3).

    A = 1 + y + x, B = 1 + y + x^2*y (check weight 6, k=4, d=4).
    """
    return build_bivariate_bicycle_code(
        ell=3,
        m=3,
        a_terms=[(0, 0), (0, 1), (1, 0)],
        b_terms=[(0, 0), (0, 1), (2, 1)],
        name="BB-[[18,4,4]]",
        nominal_distance=4,
    )


def preset_bb_36_4_6() -> CSSCode:
    """Intermediate Bivariate Bicycle [[36, 4, 6]] code (ell=6, m=3).

    A = 1 + x + y, B = y^2 + x^2 + x^3 (check weight 6, k=4, d=6).
    """
    return build_bivariate_bicycle_code(
        ell=6,
        m=3,
        a_terms=[(0, 0), (1, 0), (0, 1)],
        b_terms=[(0, 2), (2, 0), (3, 0)],
        name="BB-[[36,4,6]]",
        nominal_distance=6,
    )


def preset_bb_72_12_6() -> CSSCode:
    """IBM Benchmark Bivariate Bicycle [[72, 12, 6]] code (Bravyi et al., Nature 2024).

    ell=6, m=6, A = x^3 + y + y^2, B = y^3 + x + x^2.
    """
    return build_bivariate_bicycle_code(
        ell=6,
        m=6,
        a_terms=[(3, 0), (0, 1), (0, 2)],
        b_terms=[(0, 3), (1, 0), (2, 0)],
        name="BB-[[72,12,6]]",
        nominal_distance=6,
    )


def preset_bb_90_8_10() -> CSSCode:
    """IBM Benchmark Bivariate Bicycle [[90, 8, 10]] code (Bravyi et al., Nature 2024).

    ell=15, m=3, A = x^9 + y + y^2, B = 1 + x^2 + x^7.
    """
    return build_bivariate_bicycle_code(
        ell=15,
        m=3,
        a_terms=[(9, 0), (0, 1), (0, 2)],
        b_terms=[(0, 0), (2, 0), (7, 0)],
        name="BB-[[90,8,10]]",
        nominal_distance=10,
    )


def preset_bb_144_12_12() -> CSSCode:
    """IBM 'Gross' Bivariate Bicycle [[144, 12, 12]] code (Bravyi et al., Nature 2024).

    ell=12, m=6, A = x^3 + y + y^2, B = y^3 + x + x^2.
    """
    return build_bivariate_bicycle_code(
        ell=12,
        m=6,
        a_terms=[(3, 0), (0, 1), (0, 2)],
        b_terms=[(0, 3), (1, 0), (2, 0)],
        name="BB-[[144,12,12]]-Gross",
        nominal_distance=12,
    )


def preset_hgp_hamming_58() -> CSSCode:
    """Hypergraph Product of standard 3x7 [7, 4, 3] Hamming parity-check matrix -> [[58, 16, 3]]."""
    h_ham = np.array(
        [
            [1, 0, 1, 0, 1, 0, 1],
            [0, 1, 1, 0, 0, 1, 1],
            [0, 0, 0, 1, 1, 1, 1],
        ],
        dtype=np.uint8,
    )
    return build_hypergraph_product_code(
        h_ham, h_ham, name="HGP-Hamming-[[58,16,3]]", nominal_distance=3
    )


def preset_hgp_simplex_98() -> CSSCode:
    """Hypergraph Product of 7x7 circulant [7, 3, 4] code (1 + x + x^3) -> [[98, 18, 4]]."""
    h_circ = classical_circulant_code(7, [0, 1, 3])
    return build_hypergraph_product_code(
        h_circ, h_circ, name="HGP-Circulant-[[98,18,4]]", nominal_distance=4
    )


AVAILABLE_PRESETS = {
    "bb_18": preset_bb_18_4_4,
    "bb_36": preset_bb_36_4_6,
    "bb_72": preset_bb_72_12_6,
    "bb_90": preset_bb_90_8_10,
    "bb_144": preset_bb_144_12_12,
    "hgp_58": preset_hgp_hamming_58,
    "hgp_98": preset_hgp_simplex_98,
}
