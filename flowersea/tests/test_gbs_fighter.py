# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["numpy==2.0.2"]
# ///
"""Physics and game-logic unit tests for Flowersea Gaussian & GBS fighter modules."""

from __future__ import annotations

import math
import sys
import time
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine import (
    DETECTOR_METADATA,
    QUANTUM_PRESETS,
    AdaptiveQuantumController,
    GBSFighterDevice,
    GaussianState,
    decode_click_mask,
    get_action_table,
)


class TestGaussianPhysics(unittest.TestCase):
    def test_lossy_squeezed_vacuum_matches_cv_frameworks_benchmark(self) -> None:
        """Cross-check against docs/cv-frameworks.md Section 2 (r=0.5, eta=0.8, hbar=2)."""
        r = 0.5
        eta = 0.8
        st = GaussianState(1).squeeze(0, r=r, phi=0.0).loss(0, eta=eta)
        mean_n = float(st.mean_photon_numbers()[0])
        var_x = float(st.cov[0, 0])

        expected_n = eta * math.sinh(r) ** 2
        expected_vx = 1.0 - eta + eta * math.exp(-2.0 * r)
        self.assertAlmostEqual(mean_n, expected_n, places=12)
        self.assertAlmostEqual(var_x, expected_vx, places=12)

        probs = st.threshold_probabilities()
        self.assertAlmostEqual(float(probs.sum()), 1.0, places=14)
        self.assertAlmostEqual(float(probs[0]), st.vacuum_probability([0]), places=14)

    def test_two_mode_squeezed_vacuum_via_50_50_beamsplitter(self) -> None:
        """Two orthogonal single-mode squeezed vacua on a 50:50 BS form a pure TMSV state."""
        r = 0.65
        st = GaussianState(2)
        st.squeeze(0, r=r, phi=0.0)
        st.squeeze(1, r=r, phi=math.pi)
        st.beamsplitter(0, 1, theta=math.pi / 4.0, varphi=0.0)

        probs = st.threshold_probabilities()
        self.assertAlmostEqual(float(probs[0b00]), 1.0 / (math.cosh(r) ** 2), places=13)
        self.assertAlmostEqual(float(probs[0b01]), 0.0, places=13)
        self.assertAlmostEqual(float(probs[0b10]), 0.0, places=13)
        self.assertAlmostEqual(float(probs[0b11]), math.tanh(r) ** 2, places=13)

    def test_coherent_vs_squeezed_1_to_2_detector_bunching(self) -> None:
        """1-to-2 50:50 split detector shows g^(2)=1 independence for coherent light
        and strong super-bunching (>1) for squeezed vacuum."""
        coh = GaussianState(2).displace(0, 0.4 + 0.2j).beamsplitter(0, 1, math.pi / 4.0)
        p_coh = coh.threshold_probabilities()
        p1_c = float(p_coh[0b01] + p_coh[0b11])
        p2_c = float(p_coh[0b10] + p_coh[0b11])
        p12_c = float(p_coh[0b11])
        self.assertAlmostEqual(p12_c, p1_c * p2_c, places=13)

        sq = GaussianState(2).squeeze(0, r=0.4, phi=0.0).beamsplitter(0, 1, math.pi / 4.0)
        p_sq = sq.threshold_probabilities()
        p1_s = float(p_sq[0b01] + p_sq[0b11])
        p2_s = float(p_sq[0b10] + p_sq[0b11])
        p12_s = float(p_sq[0b11])
        self.assertGreater(p12_s / (p1_s * p2_s), 4.0)


class TestGBSFighterApparatus(unittest.TestCase):
    def test_detector_mapping_matches_specification(self) -> None:
        labels_first = [DETECTOR_METADATA[k]["label"] for k in range(4)]
        labels_second = [DETECTOR_METADATA[k + 4]["label"] for k in range(4)]
        self.assertEqual(labels_first, ["前进攻击", "后退防守", "上跳", "下蹲"])
        self.assertEqual(labels_second, ["出拳", "出腿", "防守", "角色特殊技能"])

    def test_all_256_patterns_decode_cleanly(self) -> None:
        table = get_action_table()
        self.assertEqual(len(table), 256)
        self.assertEqual(table[0]["action_id"], "idle_charge")
        self.assertEqual(table[0xFF]["action_id"], "quantum_overload")
        self.assertEqual(decode_click_mask((1 << 0) | (1 << 4))["action_id"], "rush_punch")
        self.assertEqual(decode_click_mask((1 << 1) | (1 << 5))["action_id"], "fadeaway_kick")
        self.assertEqual(decode_click_mask((1 << 2) | (1 << 6))["action_id"], "aerial_guard")
        self.assertEqual(decode_click_mask((1 << 3) | (1 << 7))["action_id"], "gaussian_beam_super")
        self.assertEqual(decode_click_mask((1 << 2) | (1 << 5))["action_id"], "flying_kick")

    def test_presets_and_realtime_performance(self) -> None:
        dev = GBSFighterDevice(seed=42)
        t0 = time.perf_counter()
        for preset_id, preset in QUANTUM_PRESETS.items():
            analytics = dev.configure(preset["config"])
            self.assertAlmostEqual(
                sum(analytics["category_probs"].values()), 1.0, places=3, msg=preset_id
            )
            shot = dev.sample_action()
            self.assertIn("action_id", shot)
            self.assertEqual(len(shot["clicks"]), 8)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0 / len(QUANTUM_PRESETS)
        self.assertLess(elapsed_ms, 15.0)

        rush_stats = dev.configure(QUANTUM_PRESETS["port1_rush_bunching"]["config"])
        clicks = rush_stats["detector_click_probs"]
        self.assertGreater(clicks[0], clicks[1] * 2.5)
        self.assertGreater(clicks[4], clicks[5] * 2.5)

        berserk_stats = dev.configure(QUANTUM_PRESETS["berserk_high_squeeze"]["config"])
        self.assertGreater(berserk_stats["category_probs"]["overload"], 0.10)

    def test_adaptive_quantum_controller(self) -> None:
        dev = GBSFighterDevice(seed=7)
        ctrl = AdaptiveQuantumController(dev)
        res_far = ctrl.adapt_and_sample(
            {"adaptive": True, "distance": 340.0, "own_energy": 60.0}
        )
        self.assertEqual(res_far["tactic"], "port4_super_cannon")
        res_anti_air = ctrl.adapt_and_sample(
            {"adaptive": True, "distance": 160.0, "opponent_jumping": True}
        )
        self.assertEqual(res_anti_air["tactic"], "anti_air_entangle")


if __name__ == "__main__":
    unittest.main(verbosity=2)
