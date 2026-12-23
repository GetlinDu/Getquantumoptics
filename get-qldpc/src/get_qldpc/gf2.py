"""High-performance bit-packed GF(2) linear algebra and symplectic CSS utilities.

Provides Numba-accelerated uint64 bit-packed Gaussian elimination, nullspace,
linear system solving, canonical dual-paired CSS logical operator extraction,
and randomized information-set coset weight reduction.
"""

from __future__ import annotations

import numpy as np
from numba import njit


@njit(cache=True)
def pack_bits_uint64(mat: np.ndarray) -> np.ndarray:
    """Pack a (rows, cols) uint8 binary matrix into (rows, n_words) uint64."""
    rows, cols = mat.shape
    n_words = (cols + 63) >> 6
    packed = np.zeros((rows, n_words), dtype=np.uint64)
    for r in range(rows):
        for c in range(cols):
            if mat[r, c] & 1:
                packed[r, c >> 6] |= np.uint64(1) << np.uint64(c & 63)
    return packed


@njit(cache=True)
def unpack_bits_uint64(packed: np.ndarray, cols: int) -> np.ndarray:
    """Unpack a (rows, n_words) uint64 matrix into (rows, cols) uint8."""
    rows = packed.shape[0]
    out = np.zeros((rows, cols), dtype=np.uint8)
    for r in range(rows):
        for c in range(cols):
            if (packed[r, c >> 6] >> np.uint64(c & 63)) & np.uint64(1):
                out[r, c] = 1
    return out


@njit(cache=True)
def popcount_uint64(x: np.uint64) -> int:
    """64-bit Hamming weight (SWAR popcount)."""
    x = x - ((x >> np.uint64(1)) & np.uint64(0x5555555555555555))
    x = (x & np.uint64(0x3333333333333333)) + (
        (x >> np.uint64(2)) & np.uint64(0x3333333333333333)
    )
    x = (x + (x >> np.uint64(4))) & np.uint64(0x0F0F0F0F0F0F0F0F)
    return int((x * np.uint64(0x0101010101010101)) >> np.uint64(56))


@njit(cache=True)
def row_hamming_weight_packed(row: np.ndarray) -> int:
    """Compute Hamming weight of a single bit-packed uint64 row."""
    w = 0
    for i in range(row.shape[0]):
        w += popcount_uint64(row[i])
    return w


@njit(cache=True)
def rref_packed_ordered(
    packed: np.ndarray,
    n_cols: int,
    col_order: np.ndarray,
    rhs: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """In-place style RREF over GF(2) on bit-packed rows following `col_order`.

    Args:
        packed: (rows, n_words) uint64 matrix (copied internally).
        n_cols: number of active columns.
        col_order: permutation of [0, ..., n_cols - 1] specifying pivot search priority.
        rhs: (rows, rhs_words) uint64 right-hand side matrix transformed alongside `packed`
            (pass shape (rows, 0) if unused).

    Returns:
        rref_mat: reduced (rows, n_words) uint64 matrix.
        rref_rhs: transformed (rows, rhs_words) uint64 matrix.
        pivot_cols: int64 array of length `rank` giving the original column index of each pivot.
        rank: integer rank over GF(2).
    """
    rows, n_words = packed.shape
    rhs_words = rhs.shape[1]
    work = packed.copy()
    work_rhs = rhs.copy()
    pivot_cols = np.empty(min(rows, n_cols), dtype=np.int64)
    rank = 0

    for idx in range(col_order.shape[0]):
        c = col_order[idx]
        word_idx = c >> 6
        bit_mask = np.uint64(1) << np.uint64(c & 63)

        piv_row = -1
        for r in range(rank, rows):
            if work[r, word_idx] & bit_mask:
                piv_row = r
                break

        if piv_row == -1:
            continue

        if piv_row != rank:
            for w in range(n_words):
                tmp = work[rank, w]
                work[rank, w] = work[piv_row, w]
                work[piv_row, w] = tmp
            for w in range(rhs_words):
                tmp_r = work_rhs[rank, w]
                work_rhs[rank, w] = work_rhs[piv_row, w]
                work_rhs[piv_row, w] = tmp_r

        for r in range(rows):
            if r != rank and (work[r, word_idx] & bit_mask):
                for w in range(n_words):
                    work[r, w] ^= work[rank, w]
                for w in range(rhs_words):
                    work_rhs[r, w] ^= work_rhs[rank, w]

        pivot_cols[rank] = c
        rank += 1
        if rank == rows:
            break

    return work, work_rhs, pivot_cols[:rank], rank


def rref_gf2(
    mat: np.ndarray, col_order: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray, int]:
    """Compute Reduced Row Echelon Form of a binary matrix over GF(2).

    Returns:
        rref: (rows, cols) uint8 RREF matrix.
        pivot_cols: 1D int64 array of pivot column indices.
        rank: matrix rank over GF(2).
    """
    arr = np.asarray(mat, dtype=np.uint8) & 1
    rows, cols = arr.shape
    if rows == 0 or cols == 0:
        return arr.copy(), np.empty(0, dtype=np.int64), 0
    if col_order is None:
        order = np.arange(cols, dtype=np.int64)
    else:
        order = np.asarray(col_order, dtype=np.int64)
    packed = pack_bits_uint64(arr)
    empty_rhs = np.zeros((rows, 0), dtype=np.uint64)
    work, _, pivots, rank = rref_packed_ordered(packed, cols, order, empty_rhs)
    return unpack_bits_uint64(work, cols), pivots, int(rank)


def rank_gf2(mat: np.ndarray) -> int:
    """Compute GF(2) rank of a binary matrix."""
    arr = np.asarray(mat, dtype=np.uint8) & 1
    rows, cols = arr.shape
    if rows == 0 or cols == 0:
        return 0
    packed = pack_bits_uint64(arr)
    order = np.arange(cols, dtype=np.int64)
    empty_rhs = np.zeros((rows, 0), dtype=np.uint64)
    _, _, _, rank = rref_packed_ordered(packed, cols, order, empty_rhs)
    return int(rank)


def nullspace_gf2(mat: np.ndarray) -> np.ndarray:
    """Compute a basis for the right nullspace {v : mat @ v = 0 mod 2}.

    Returns:
        basis: (nullity, cols) uint8 matrix whose rows span ker(mat).
    """
    arr = np.asarray(mat, dtype=np.uint8) & 1
    rows, cols = arr.shape
    if cols == 0:
        return np.zeros((0, 0), dtype=np.uint8)
    if rows == 0:
        return np.eye(cols, dtype=np.uint8)

    rref, pivots, rank = rref_gf2(arr)
    piv_set = set(pivots.tolist())
    free_cols = [c for c in range(cols) if c not in piv_set]
    basis = np.zeros((len(free_cols), cols), dtype=np.uint8)

    for idx, f_col in enumerate(free_cols):
        basis[idx, f_col] = 1
        for r in range(rank):
            if rref[r, f_col]:
                basis[idx, pivots[r]] = 1
    return basis


def invert_gf2(mat: np.ndarray) -> np.ndarray:
    """Invert a full-rank square binary matrix over GF(2)."""
    arr = np.asarray(mat, dtype=np.uint8) & 1
    n, m = arr.shape
    if n != m:
        raise ValueError(f"Matrix must be square, got {arr.shape}.")
    if n == 0:
        return np.zeros((0, 0), dtype=np.uint8)
    packed_a = pack_bits_uint64(arr)
    packed_eye = pack_bits_uint64(np.eye(n, dtype=np.uint8))
    order = np.arange(n, dtype=np.int64)
    _, inv_packed, _, rank = rref_packed_ordered(packed_a, n, order, packed_eye)
    if rank < n:
        raise ValueError(f"Matrix is singular over GF(2): rank {rank} < {n}.")
    return unpack_bits_uint64(inv_packed, n)


def solve_gf2(mat: np.ndarray, syndrome: np.ndarray) -> tuple[np.ndarray, bool]:
    """Solve mat @ x = syndrome (mod 2) for a 1D binary syndrome vector.

    Returns:
        solution: 1D uint8 vector of length mat.shape[1].
        is_valid: True iff syndrome lies in the column space of mat.
    """
    arr = np.asarray(mat, dtype=np.uint8) & 1
    s = (np.asarray(syndrome, dtype=np.uint8) & 1).reshape(-1, 1)
    rows, cols = arr.shape
    if s.shape[0] != rows:
        raise ValueError(f"Syndrome length {s.shape[0]} != matrix rows {rows}.")
    packed_a = pack_bits_uint64(arr)
    packed_s = pack_bits_uint64(s)
    order = np.arange(cols, dtype=np.int64)
    _, rhs_out, pivots, rank = rref_packed_ordered(packed_a, cols, order, packed_s)
    s_reduced = unpack_bits_uint64(rhs_out, 1)[:, 0]

    if np.any(s_reduced[rank:]):
        return np.zeros(cols, dtype=np.uint8), False

    sol = np.zeros(cols, dtype=np.uint8)
    for r in range(rank):
        sol[pivots[r]] = s_reduced[r]
    return sol, True


def quotient_basis_gf2(subspace: np.ndarray, mod_space: np.ndarray) -> np.ndarray:
    """Extract a basis for rowspan(subspace) / rowspan(mod_space) over GF(2).

    Assumes rowspan(mod_space) is contained in (or projected against) subspace.
    Returns rows from `subspace` that are linearly independent modulo `mod_space`.
    """
    sub = np.asarray(subspace, dtype=np.uint8) & 1
    mod = np.asarray(mod_space, dtype=np.uint8) & 1
    n_cols = sub.shape[1]

    rref_mod, piv_mod, rank_mod = rref_gf2(mod)
    basis_rows = rref_mod[:rank_mod].copy()
    pivots = list(piv_mod.tolist())

    selected = []
    for row in sub:
        rem = row.copy()
        for idx, p in enumerate(pivots):
            if rem[p]:
                rem ^= basis_rows[idx]
        nz = np.flatnonzero(rem)
        if nz.size > 0:
            new_piv = int(nz[0])
            for r_idx in range(basis_rows.shape[0]):
                if basis_rows[r_idx, new_piv]:
                    basis_rows[r_idx] ^= rem
            basis_rows = np.vstack([basis_rows, rem[None, :]]) if basis_rows.size else rem[None, :]
            pivots.append(new_piv)
            selected.append(row.copy())

    if not selected:
        return np.zeros((0, n_cols), dtype=np.uint8)
    return np.asarray(selected, dtype=np.uint8)


def reduce_coset_weight_gf2(
    vec: np.ndarray,
    stabilizer_generators: np.ndarray,
    n_trials: int = 48,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Minimize Hamming weight of `vec + s` for `s in rowspan(stabilizer_generators)`.

    Combines randomized information-set RREF projections (which force zeros onto
    random column subsets of size rank(S)) with iterative 1- and 2-generator local search.
    """
    if rng is None:
        rng = np.random.default_rng(42)

    best = (np.asarray(vec, dtype=np.uint8) & 1).copy()
    stabs = np.asarray(stabilizer_generators, dtype=np.uint8) & 1
    m, n = stabs.shape
    if m == 0 or n == 0:
        return best

    best_w = int(np.sum(best))
    packed_stabs = pack_bits_uint64(stabs)
    empty_rhs = np.zeros((m, 0), dtype=np.uint64)

    for t in range(n_trials):
        if t == 0:
            # Bias first trial to zero out currently active support of best
            ones = np.flatnonzero(best)
            zeros = np.flatnonzero(best == 0)
            rng.shuffle(ones)
            rng.shuffle(zeros)
            order = np.concatenate([ones, zeros]).astype(np.int64)
        else:
            # Mildly bias active columns earlier so pivots absorb vector weight
            ones = np.flatnonzero(best)
            zeros = np.flatnonzero(best == 0)
            perm = rng.permutation(n).astype(np.int64)
            if t % 2 == 1 and ones.size > 0:
                rng.shuffle(ones)
                rng.shuffle(zeros)
                order = np.concatenate([ones, zeros]).astype(np.int64)
            else:
                order = perm

        rref_packed, _, pivots, rank = rref_packed_ordered(
            packed_stabs, n, order, empty_rhs
        )
        cand_packed = pack_bits_uint64(best[None, :])[0]
        for r in range(rank):
            p = pivots[r]
            if (cand_packed[p >> 6] >> np.uint64(p & 63)) & np.uint64(1):
                cand_packed ^= rref_packed[r]
        w = row_hamming_weight_packed(cand_packed)
        if w < best_w:
            best_w = w
            best = unpack_bits_uint64(cand_packed[None, :], n)[0]

    # Greedy single-generator local descent over raw (sparse) stabilizer generators
    improved = True
    while improved:
        improved = False
        for r in range(m):
            cand = best ^ stabs[r]
            w = int(np.sum(cand))
            if w < best_w:
                best = cand
                best_w = w
                improved = True

    return best


def compute_css_logicals(
    hx: np.ndarray,
    hz: np.ndarray,
    reduce_weights: bool = True,
    n_reduction_trials: int = 48,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute canonical symplectically paired logical operators (L_X, L_Z) for a CSS code.

    Satisfies:
      - H_X @ H_Z.T = 0 (mod 2)
      - L_X @ H_Z.T = 0 (mod 2) and L_Z @ H_X.T = 0 (mod 2)
      - L_X @ L_Z.T = I_k (mod 2)

    Args:
        hx: (m_x, n) X-check parity matrix.
        hz: (m_z, n) Z-check parity matrix.
        reduce_weights: whether to minimize operator weights within stabilizer cosets
            (strictly preserves L_X @ L_Z.T = I_k).

    Returns:
        lx: (k, n) uint8 logical X basis.
        lz: (k, n) uint8 logical Z basis.
    """
    hx_arr = np.asarray(hx, dtype=np.uint8) & 1
    hz_arr = np.asarray(hz, dtype=np.uint8) & 1
    if hx_arr.shape[1] != hz_arr.shape[1]:
        raise ValueError("H_X and H_Z must have the same number of physical qubits n.")

    comm = (hx_arr.astype(np.int32) @ hz_arr.astype(np.int32).T) & 1
    if np.any(comm):
        raise ValueError("Invalid CSS code: H_X @ H_Z.T != 0 (mod 2).")

    ker_hz = nullspace_gf2(hz_arr)
    lx_raw = quotient_basis_gf2(ker_hz, hx_arr)

    ker_hx = nullspace_gf2(hx_arr)
    lz_raw = quotient_basis_gf2(ker_hx, hz_arr)

    k = lx_raw.shape[0]
    if lz_raw.shape[0] != k:
        raise RuntimeError(
            f"Dimension mismatch between X and Z quotients: {k} vs {lz_raw.shape[0]}."
        )
    if k == 0:
        n = hx_arr.shape[1]
        return np.zeros((0, n), dtype=np.uint8), np.zeros((0, n), dtype=np.uint8)

    # Symplectic pairing matrix M = L_X @ L_Z^T (mod 2)
    pairing = (lx_raw.astype(np.int32) @ lz_raw.astype(np.int32).T) & 1
    pairing_inv = invert_gf2(pairing.astype(np.uint8))
    # Set L_Z = (M^{-1})^T @ L_Z_raw so L_X @ L_Z^T = M @ M^{-1} = I_k
    lz = ((pairing_inv.T.astype(np.int32) @ lz_raw.astype(np.int32)) & 1).astype(np.uint8)
    lx = lx_raw.copy()

    if reduce_weights:
        rng = np.random.default_rng(seed)
        for i in range(k):
            lx[i] = reduce_coset_weight_gf2(lx[i], hx_arr, n_trials=n_reduction_trials, rng=rng)
            lz[i] = reduce_coset_weight_gf2(lz[i], hz_arr, n_trials=n_reduction_trials, rng=rng)

    check_id = (lx.astype(np.int32) @ lz.astype(np.int32).T) & 1
    if not np.array_equal(check_id, np.eye(k, dtype=np.int32)):
        raise RuntimeError("Symplectic pairing verification L_X @ L_Z^T == I_k failed.")

    return lx, lz
