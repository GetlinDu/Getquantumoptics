# QLDPC Circuit-Decoder Co-Design Report: `BB-[[36,4,6]]` (projective, si1000)

## 1. Spacetime DEM Topological & Fault-Tolerance Summary

| Pipeline | CNOT Depth | DEM Faults | DEM 4-Cycles | Weighted $C_4$ | $W_3$ Logical Hazards | $W_4$ Logical Hazards | Fitted $d_{\text{eff}}$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline Circuit + Flooding BP-OSD | 12 | 3492 | 935262 | 8.1386e-02 | 0 (0.00e+00) | 0 (0.00e+00) | **3.99** |
| Baseline Circuit + Flooding BP-LSD | 12 | 3492 | 935262 | 8.1386e-02 | 0 (0.00e+00) | 0 (0.00e+00) | **3.88** |
| Co-Designed Circuit + Cycle-Relay-LSD | 7 | 3726 | 365832 | 4.5785e-02 | 0 (0.00e+00) | 0 (0.00e+00) | **6.17** |

## 2. Monte Carlo Logical Error Rate & Tail Complexity Telemetry

| Pipeline | $p$ | Shots | Failures | Block LER (95% CI) | Pure BP Conv. | Mean Iters | p99 / Max Cluster | Latency ($\mu$s/shot) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline Circuit + Flooding BP-OSD | 0.0010 | 3000 | 58 | 1.9333e-02 ([1.50e-02, 2.49e-02]) | 78.30% | 8.81 | 3492 / 3492 | 1220.0 |
| Baseline Circuit + Flooding BP-OSD | 0.0015 | 3000 | 135 | 4.5000e-02 ([3.81e-02, 5.30e-02]) | 67.00% | 12.44 | 3492 / 3492 | 1675.6 |
| Baseline Circuit + Flooding BP-OSD | 0.0020 | 2000 | 158 | 7.9000e-02 ([6.80e-02, 9.16e-02]) | 56.25% | 15.90 | 3492 / 3492 | 2115.8 |
| Baseline Circuit + Flooding BP-OSD | 0.0030 | 1000 | 176 | 1.7600e-01 ([1.54e-01, 2.01e-01]) | 35.80% | 21.48 | 3492 / 3492 | 2766.1 |
| Baseline Circuit + Flooding BP-LSD | 0.0010 | 3000 | 68 | 2.2667e-02 ([1.79e-02, 2.86e-02]) | 78.30% | 8.81 | 203 / 3492 | 1408.1 |
| Baseline Circuit + Flooding BP-LSD | 0.0015 | 2000 | 96 | 4.8000e-02 ([3.95e-02, 5.83e-02]) | 66.20% | 12.67 | 183 / 275 | 2082.0 |
| Baseline Circuit + Flooding BP-LSD | 0.0020 | 2000 | 171 | 8.5500e-02 ([7.40e-02, 9.86e-02]) | 56.25% | 15.90 | 196 / 255 | 2820.1 |
| Baseline Circuit + Flooding BP-LSD | 0.0030 | 1000 | 188 | 1.8800e-01 ([1.65e-01, 2.13e-01]) | 35.80% | 21.48 | 225 / 264 | 8693.7 |
| Co-Designed Circuit + Cycle-Relay-LSD | 0.0010 | 3000 | 2 | 6.6667e-04 ([1.83e-04, 2.43e-03]) | 98.70% | 4.26 | 25 / 27 | 880.5 |
| Co-Designed Circuit + Cycle-Relay-LSD | 0.0015 | 3000 | 11 | 3.6667e-03 ([2.05e-03, 6.55e-03]) | 96.83% | 7.24 | 82 / 100 | 1530.0 |
| Co-Designed Circuit + Cycle-Relay-LSD | 0.0020 | 3000 | 26 | 8.6667e-03 ([5.92e-03, 1.27e-02]) | 95.53% | 9.45 | 140 / 204 | 1892.2 |
| Co-Designed Circuit + Cycle-Relay-LSD | 0.0030 | 3000 | 92 | 3.0667e-02 ([2.51e-02, 3.75e-02]) | 87.10% | 18.36 | 169 / 221 | 2480.9 |
