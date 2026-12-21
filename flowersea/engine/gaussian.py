"""Continuous-variable Gaussian quantum optics simulator.

Conventions (following docs/cv-frameworks.md):
- hbar = 2.0, so [x_j, p_k] = 2i * delta_{jk}, a_j = (x_j + i * p_j) / 2.
- Quadrature ordering: xxpp, R = (x_0, ..., x_{N-1}, p_0, ..., p_{N-1})^T.
- Vacuum state: mean mu = 0, covariance Sigma = I_{2N}.
- Pure loss channel parameter eta in [0, 1] is power transmittance.
- Exact threshold single-photon detection probabilities (Torontonian distribution)
  computed analytically via batched principal submatrix determinants and
  Fast Moebius Transform (inclusion-exclusion over vacuum projections).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Iterable, Optional, Sequence

import numpy as np


HBAR: float = 2.0


@lru_cache(maxsize=12)
def _precompute_subset_batches(num_modes: int) -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    """Precompute bitmasks and xxpp index arrays grouped by subset size k = 1..num_modes."""
    if num_modes > 16:
        raise ValueError("Exact 2^N threshold table supports at most 16 modes.")
    total = 1 << num_modes
    by_size: list[list[tuple[int, list[int]]]] = [[] for _ in range(num_modes + 1)]
    for mask in range(1, total):
        modes = [j for j in range(num_modes) if (mask >> j) & 1]
        quad_idx = modes + [j + num_modes for j in modes]
        by_size[len(modes)].append((mask, quad_idx))

    batches: list[tuple[np.ndarray, np.ndarray]] = []
    for k in range(1, num_modes + 1):
        masks = np.array([item[0] for item in by_size[k]], dtype=np.int64)
        idx = np.array([item[1] for item in by_size[k]], dtype=np.int64)
        batches.append((masks, idx))
    return tuple(batches)


class GaussianState:
    """N-mode Gaussian quantum state in xxpp ordering with hbar = 2."""

    def __init__(
        self,
        num_modes: int,
        mean: Optional[np.ndarray] = None,
        cov: Optional[np.ndarray] = None,
    ) -> None:
        if num_modes < 1:
            raise ValueError("num_modes must be >= 1")
        self.num_modes = int(num_modes)
        dim = 2 * self.num_modes
        self.mean = (
            np.zeros(dim, dtype=np.float64)
            if mean is None
            else np.asarray(mean, dtype=np.float64).reshape(dim).copy()
        )
        self.cov = (
            np.eye(dim, dtype=np.float64)
            if cov is None
            else np.asarray(cov, dtype=np.float64).reshape(dim, dim).copy()
        )

    def copy(self) -> "GaussianState":
        return GaussianState(self.num_modes, self.mean, self.cov)

    def _check_mode(self, mode: int) -> int:
        m = int(mode)
        if not (0 <= m < self.num_modes):
            raise IndexError(f"Mode {m} out of range [0, {self.num_modes})")
        return m

    def apply_symplectic(
        self, S: np.ndarray, displacement: Optional[np.ndarray] = None
    ) -> "GaussianState":
        """Apply R -> S R + d to the Gaussian state."""
        self.mean = S @ self.mean
        if displacement is not None:
            self.mean = self.mean + displacement
        self.cov = S @ self.cov @ S.T
        # Symmetrize to suppress floating-point drift
        self.cov = 0.5 * (self.cov + self.cov.T)
        return self

    def displace(self, mode: int, alpha: complex) -> "GaussianState":
        """Apply D(alpha) = exp(alpha * a^dagger - alpha^* * a). In hbar=2, dx=2 Re(a), dp=2 Im(a)."""
        m = self._check_mode(mode)
        alpha_c = complex(alpha)
        self.mean[m] += 2.0 * alpha_c.real
        self.mean[m + self.num_modes] += 2.0 * alpha_c.imag
        return self

    def squeeze(self, mode: int, r: float, phi: float = 0.0) -> "GaussianState":
        """Apply single-mode squeezing S(r * exp(i * phi)).

        At phi = 0: Var(x) = exp(-2r), Var(p) = exp(+2r), matching DeepQuantum / SF / Piquasso.
        """
        m = self._check_mode(mode)
        r_f = float(r)
        if r_f == 0.0:
            return self
        phi_f = float(phi)
        ch = np.cosh(r_f)
        sh = np.sinh(r_f)
        c_phi = np.cos(phi_f)
        s_phi = np.sin(phi_f)

        m_xx = ch - c_phi * sh
        m_xp = -s_phi * sh
        m_pp = ch + c_phi * sh

        ix = m
        ip = m + self.num_modes

        # Apply 2x2 transformation directly to affected rows and columns
        mx, mp = self.mean[ix], self.mean[ip]
        self.mean[ix] = m_xx * mx + m_xp * mp
        self.mean[ip] = m_xp * mx + m_pp * mp

        row_x = self.cov[ix, :].copy()
        row_p = self.cov[ip, :].copy()
        self.cov[ix, :] = m_xx * row_x + m_xp * row_p
        self.cov[ip, :] = m_xp * row_x + m_pp * row_p

        col_x = self.cov[:, ix].copy()
        col_p = self.cov[:, ip].copy()
        self.cov[:, ix] = m_xx * col_x + m_xp * col_p
        self.cov[:, ip] = m_xp * col_x + m_pp * col_p
        return self

    def phase_shift(self, mode: int, phi: float) -> "GaussianState":
        """Apply rotation R(phi) = exp(i * phi * n), mapping a -> exp(i * phi) * a."""
        m = self._check_mode(mode)
        phi_f = float(phi)
        if phi_f == 0.0:
            return self
        c = np.cos(phi_f)
        s = np.sin(phi_f)
        ix = m
        ip = m + self.num_modes

        mx, mp = self.mean[ix], self.mean[ip]
        self.mean[ix] = c * mx - s * mp
        self.mean[ip] = s * mx + c * mp

        row_x = self.cov[ix, :].copy()
        row_p = self.cov[ip, :].copy()
        self.cov[ix, :] = c * row_x - s * row_p
        self.cov[ip, :] = s * row_x + c * row_p

        col_x = self.cov[:, ix].copy()
        col_p = self.cov[:, ip].copy()
        self.cov[:, ix] = c * col_x - s * col_p
        self.cov[:, ip] = s * col_x + c * col_p
        return self

    def beamsplitter(
        self, mode_a: int, mode_b: int, theta: float, varphi: float = 0.0
    ) -> "GaussianState":
        """Apply two-mode beam splitter BS(theta, varphi):

        [a']   [ cos(theta)             -exp(-i*varphi)*sin(theta) ] [a]
        [b'] = [ exp(i*varphi)*sin(theta)  cos(theta)              ] [b]
        """
        ma = self._check_mode(mode_a)
        mb = self._check_mode(mode_b)
        if ma == mb:
            raise ValueError("Beam splitter requires two distinct modes")
        th = float(theta)
        vp = float(varphi)
        ct = np.cos(th)
        st = np.sin(th)
        cv = np.cos(vp)
        sv = np.sin(vp)

        # U_2 = [[ct, -(cv - i*sv)*st], [(cv + i*sv)*st, ct]]
        # Re(U_2) = [[ct, -cv*st], [cv*st, ct]]
        # Im(U_2) = [[0,   sv*st], [sv*st, 0 ]]
        idx = [ma, mb, ma + self.num_modes, mb + self.num_modes]
        B = np.array(
            [
                [ct, -cv * st, 0.0, -sv * st],
                [cv * st, ct, -sv * st, 0.0],
                [0.0, sv * st, ct, -cv * st],
                [sv * st, 0.0, cv * st, ct],
            ],
            dtype=np.float64,
        )

        self.mean[idx] = B @ self.mean[idx]
        self.cov[idx, :] = B @ self.cov[idx, :]
        self.cov[:, idx] = self.cov[:, idx] @ B.T
        return self

    def two_mode_squeeze(
        self, mode_a: int, mode_b: int, r: float, phi: float = 0.0
    ) -> "GaussianState":
        """Apply two-mode squeezing S_2(r * exp(i * phi)) = exp(r*(e^{-i*phi} a b - e^{i*phi} a^dag b^dag))."""
        ma = self._check_mode(mode_a)
        mb = self._check_mode(mode_b)
        if ma == mb:
            raise ValueError("Two-mode squeezing requires two distinct modes")
        ch = np.cosh(float(r))
        sh = np.sinh(float(r))
        cp = np.cos(float(phi))
        sp = np.sin(float(phi))
        # a' = a cosh r - e^{i phi} b^dag sinh r
        # b' = b cosh r - e^{i phi} a^dag sinh r
        idx = [ma, mb, ma + self.num_modes, mb + self.num_modes]
        M = np.array(
            [
                [ch, -cp * sh, 0.0, -sp * sh],
                [-cp * sh, ch, -sp * sh, 0.0],
                [0.0, -sp * sh, ch, cp * sh],
                [-sp * sh, 0.0, cp * sh, ch],
            ],
            dtype=np.float64,
        )
        self.mean[idx] = M @ self.mean[idx]
        self.cov[idx, :] = M @ self.cov[idx, :]
        self.cov[:, idx] = self.cov[:, idx] @ M.T
        return self

    def interferometer(
        self, unitary: np.ndarray, modes: Optional[Sequence[int]] = None
    ) -> "GaussianState":
        """Apply an M x M passive unitary transformation U to selected modes."""
        U = np.asarray(unitary, dtype=np.complex128)
        if U.ndim != 2 or U.shape[0] != U.shape[1]:
            raise ValueError("unitary must be a square complex matrix")
        m_count = U.shape[0]
        target_modes = (
            list(range(m_count)) if modes is None else [self._check_mode(m) for m in modes]
        )
        if len(target_modes) != m_count:
            raise ValueError("Length of modes must match unitary dimension")

        X = U.real
        Y = U.imag
        O_sub = np.block([[X, -Y], [Y, X]])
        idx = target_modes + [m + self.num_modes for m in target_modes]

        self.mean[idx] = O_sub @ self.mean[idx]
        self.cov[idx, :] = O_sub @ self.cov[idx, :]
        self.cov[:, idx] = self.cov[:, idx] @ O_sub.T
        self.cov = 0.5 * (self.cov + self.cov.T)
        return self

    def loss(self, mode: int, eta: float) -> "GaussianState":
        """Apply pure loss channel with power transmittance eta in [0, 1]."""
        m = self._check_mode(mode)
        eta_f = float(eta)
        if not (0.0 <= eta_f <= 1.0):
            raise ValueError(f"Transmittance eta must be in [0, 1], got {eta_f}")
        if eta_f == 1.0:
            return self
        s = np.sqrt(eta_f)
        ix = m
        ip = m + self.num_modes
        self.mean[ix] *= s
        self.mean[ip] *= s

        self.cov[ix, :] *= s
        self.cov[ip, :] *= s
        self.cov[:, ix] *= s
        self.cov[:, ip] *= s
        self.cov[ix, ix] += 1.0 - eta_f
        self.cov[ip, ip] += 1.0 - eta_f
        return self

    def uniform_loss(self, eta: float, modes: Optional[Iterable[int]] = None) -> "GaussianState":
        target = range(self.num_modes) if modes is None else modes
        for m in target:
            self.loss(m, eta)
        return self

    def mean_photon_numbers(self) -> np.ndarray:
        """Return <n_j> for each mode j in [0, N)."""
        n = self.num_modes
        vx = np.diag(self.cov)[:n]
        vp = np.diag(self.cov)[n:]
        mx2 = self.mean[:n] ** 2
        mp2 = self.mean[n:] ** 2
        return 0.25 * (vx + vp + mx2 + mp2 - 2.0)

    def photon_number_variances(self) -> np.ndarray:
        """Return Var(n_j) for each mode j of a Gaussian state."""
        n = self.num_modes
        vars_out = np.zeros(n, dtype=np.float64)
        for j in range(n):
            idx = [j, j + n]
            V = self.cov[np.ix_(idx, idx)]
            mu = self.mean[idx]
            # For hbar=2 Gaussian state:
            # Var(n) = (Tr(V^2) - 2)/8 + 0.25 * mu^T V mu
            vars_out[j] = (np.trace(V @ V) - 2.0) / 8.0 + 0.25 * float(mu @ V @ mu)
        return np.maximum(vars_out, 0.0)

    def vacuum_probability(self, modes: Optional[Sequence[int]] = None) -> float:
        """Exact probability P(n_j = 0 for all j in modes)."""
        target = (
            list(range(self.num_modes))
            if modes is None
            else [self._check_mode(m) for m in modes]
        )
        if not target:
            return 1.0
        k = len(target)
        idx = target + [m + self.num_modes for m in target]
        sub_cov = self.cov[np.ix_(idx, idx)]
        A = 0.5 * (sub_cov + np.eye(2 * k, dtype=np.float64))
        _, logdet = np.linalg.slogdet(A)
        log_p = -0.5 * float(logdet)
        sub_mu = self.mean[idx]
        if np.any(sub_mu):
            # -0.5 * mu^T (Sigma + I)^{-1} mu = -0.25 * mu^T A^{-1} mu
            sol = np.linalg.solve(A, sub_mu)
            log_p -= 0.25 * float(sub_mu @ sol)
        return float(np.exp(log_p))

    def threshold_probabilities(self) -> np.ndarray:
        """Compute exact threshold click probabilities P(c) for all 2^N click patterns.

        Returns an array `probs` of length 2^N indexed by `click_mask`, where
        bit j of `click_mask` ((click_mask >> j) & 1) is 1 iff detector j clicked (n_j >= 1).
        """
        n = self.num_modes
        total = 1 << n
        vac_probs = np.empty(total, dtype=np.float64)
        vac_probs[0] = 1.0

        has_displacement = bool(np.any(self.mean))
        sigma_plus_i_half = 0.5 * (self.cov + np.eye(2 * n, dtype=np.float64))

        for masks, idx in _precompute_subset_batches(n):
            # Shape: (batch, 2k, 2k)
            sub_A = sigma_plus_i_half[idx[:, :, None], idx[:, None, :]]
            _, logdets = np.linalg.slogdet(sub_A)
            log_p = -0.5 * logdets
            if has_displacement:
                sub_mu = self.mean[idx]  # (batch, 2k)
                sol = np.linalg.solve(sub_A, sub_mu[..., None]).squeeze(-1)
                log_p = log_p - 0.25 * np.sum(sub_mu * sol, axis=-1)
            vac_probs[masks] = np.exp(log_p)

        # Fast Moebius Transform (superset inclusion-exclusion):
        # After loop, zero_indexed[zero_mask] = P(zeros at zero_mask, clicks elsewhere)
        zero_indexed = vac_probs.copy()
        for bit in range(n):
            step = 1 << bit
            # Vectorized butterfly across all masks with `bit` == 0
            reshaped = zero_indexed.reshape(-1, 2 * step)
            reshaped[:, :step] -= reshaped[:, step:]

        # Map zero_mask -> click_mask = ((1 << n) - 1) ^ zero_mask ( simply reverse order! )
        probs = zero_indexed[::-1].copy()
        probs = np.maximum(probs, 0.0)
        s = float(probs.sum())
        if s > 0.0:
            probs /= s
        return probs

    def sample_threshold(
        self,
        num_samples: int = 1,
        rng: Optional[np.random.Generator] = None,
        probs: Optional[np.ndarray] = None,
    ) -> np.ndarray:
        """Draw threshold detector click samples of shape (num_samples, num_modes) in {0, 1}."""
        p = self.threshold_probabilities() if probs is None else probs
        gen = np.random.default_rng() if rng is None else rng
        masks = gen.choice(len(p), size=int(num_samples), p=p)
        bits = ((masks[:, None] >> np.arange(self.num_modes)) & 1).astype(np.int8)
        return bits
