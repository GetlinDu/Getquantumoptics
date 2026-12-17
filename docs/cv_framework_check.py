# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "deepquantum==4.5.0", "torch==2.15.0", "numpy==2.0.2",
#   "piquasso[jax]==8.1.0", "jax==0.10.2", "pennylane==0.45.1",
# ]
# ///
"""Run with uv run --script docs/cv_framework_check.py. No hardware access."""

from math import acos, cosh, exp, factorial, sinh, sqrt, tanh

import deepquantum as dq
import jax
import numpy as np
import pennylane as qml
import piquasso as pq
import torch


def check_loss(r, eta):
    """Squeezed vacuum with power transmission eta, hbar = 2."""
    theta = acos(sqrt(eta))
    expected = [eta * sinh(r) ** 2, eta * sinh(2 * r), 1 - eta + eta * exp(-2 * r)]

    x = torch.tensor(r, dtype=torch.float64, requires_grad=True)
    circuit = dq.QumodeCircuit(1, "vac", backend="gaussian")
    circuit.s(0, r=x, theta=0.0)
    circuit.loss_t(0, inputs=torch.tensor(eta, dtype=torch.float64))
    cov, _ = circuit.to(torch.float64)()
    n = circuit.photon_number_mean_var()[0].sum()
    dq_values = [n.item(), torch.autograd.grad(n, x)[0].item(), cov[0, 0, 0].item()]

    sim = pq.GaussianSimulator(d=1, config=pq.Config(hbar=2), connector=pq.JaxConnector())

    def pq_number(x):
        with pq.Program() as program:
            pq.Q() | pq.Vacuum()
            pq.Q(0) | pq.Squeezing(r=x)
            pq.Q(0) | pq.Attenuator(theta=theta)
        state = sim.execute(program).state
        # Piquasso returns the full anticommutator covariance.
        return state.mean_photon_number(), state.xxpp_covariance_matrix[0, 0] / 2

    (mean, var_x), grad = jax.value_and_grad(pq_number, has_aux=True)(r)
    pq_values = [float(mean), float(grad), float(var_x)]

    @qml.qnode(qml.device("default.gaussian", wires=2), interface="autograd",
               diff_method="parameter-shift")
    def pl_number(x):
        qml.Squeezing(x, 0.0, wires=0)
        qml.Beamsplitter(theta, 0.0, wires=[0, 1])  # Second mode is the vacuum bath.
        return qml.expval(qml.NumberOperator(0))

    y = qml.numpy.array(r, requires_grad=True)
    pl_values = [float(pl_number(y)), float(qml.grad(pl_number)(y))]
    print("Loss: mean_n, d(mean_n)/dr, Var(x) when measured")
    for name, values in [("DeepQuantum", dq_values), ("Piquasso", pq_values), ("PennyLane", pl_values)]:
        print(name, *values)
        np.testing.assert_allclose(values, expected[:len(values)], atol=1e-10, rtol=0)


def check_kerr(r, k):
    """Compare amplitudes, including the phase exp(i k n^2) invisible to counting."""
    with pq.Program() as program:
        pq.Q() | pq.Vacuum()
        pq.Q(0) | pq.Squeezing(r=r)
        pq.Q(0) | pq.Kerr(xi=k)

    print("Kerr: cutoff, omitted probability, max amplitude difference")
    for d in (4, 8, 16, 32):
        circuit = dq.QumodeCircuit(1, "vac", backend="fock", basis=False, cutoff=d)
        circuit.s(0, r=r, theta=0.0)
        circuit.k(0, inputs=torch.tensor(k, dtype=torch.float64))
        a = circuit.to(torch.float64)().flatten().detach().numpy()
        sim = pq.PureFockSimulator(d=1, config=pq.Config(cutoff=d))
        b = sim.execute(program).state.state_vector
        ref = np.zeros(d, dtype=complex)
        for n in range(0, d, 2):
            m = n // 2
            ref[n] = (sqrt(factorial(n) / cosh(r)) * (-tanh(r) / 2) ** m
                      / factorial(m) * np.exp(1j * k * n**2))
        for ket in (a, b):
            np.testing.assert_allclose(ket, ref, atol=1e-10, rtol=0)
        print(d, 1 - np.vdot(a, a).real, np.max(np.abs(a - b)))


def check_two_modes(r):
    """Two-mode squeezed vacuum has support only on |n,n>."""
    circuit = dq.QumodeCircuit(2, "vac", backend="fock", basis=False, cutoff=8)
    circuit.s2([0, 1], r=r, theta=0.0)
    a = circuit.to(torch.float64)().flatten().detach().numpy()
    with pq.Program() as program:
        pq.Q() | pq.Vacuum()
        pq.Q(0, 1) | pq.Squeezing2(r=r, phi=0.0)

    print("Two modes: framework, cutoff, dimension, omitted probability")
    print("DeepQuantum", 8, a.size, 1 - np.vdot(a, a).real)
    np.testing.assert_equal(a.size, 8**2)
    np.testing.assert_allclose(1 - np.vdot(a, a).real, tanh(r)**16, atol=1e-12, rtol=0)
    for d in (8, 15):
        sim = pq.PureFockSimulator(d=2, config=pq.Config(cutoff=d))
        b = sim.execute(program).state.state_vector
        omitted = 1 - np.vdot(b, b).real
        print("Piquasso", d, b.size, omitted)
        np.testing.assert_equal(b.size, d * (d + 1) // 2)
        np.testing.assert_allclose(omitted, tanh(r)**(2 * ((d + 1) // 2)), atol=1e-12, rtol=0)


if __name__ == "__main__":
    jax.config.update("jax_enable_x64", True)
    check_loss(r=0.5, eta=0.8)
    check_kerr(r=0.5, k=0.2)
    check_two_modes(r=0.5)
