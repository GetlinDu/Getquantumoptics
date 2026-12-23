# get-qldpc · 容错 QLDPC 编码线路与低复杂度解码联合优化框架

**`get-qldpc`** 是一套面向学术算法创新（**降低逻辑错误率 LER / 消除有效码距塌缩 + 压低尾部线性代数解码复杂度**）的端到端 **量子低密度奇偶校验码（QLDPC）容错编码/测量线路综合与退化破缺消息传递解码联合优化（Circuit-Decoder Co-Design）** 算法程序。

区别于传统将“容错线路调度”与“解码器设计”割裂开的做法，`get-qldpc` 在满足严格海森堡对易不变量的并行门调度流形与相干编码主元空间中，直接以**时空检测器错误模型（Detector Error Model, DEM）超图的低阶钩子逻辑陷阱谱（Zobrist $W_1\text{–}W_4$）**和**概率加权短 4-环分布**为桥梁，与**短环感知水平分层串行 `Cycle-Relay-LSD` 解码器**进行双阶段闭环协同寻优。

<p align="center">
  <img src="results/bb_36_projective_si1000.png" alt="get-qldpc 在 BB-[[36,4,6]] 上的线路-解码联合优化实测三联图" width="960" />
</p>

---

## 目录

1. [核心架构与五大功能模块详解](#1-核心架构与五大功能模块详解)
   - [1.1 位打包 `GF(2)` 辛代数与结构化 QLDPC 码族引擎 (`gf2.py`, `codes.py`)](#11-位打包-gf2-辛代数与结构化-qldpc-码族引擎-gf2py-codespy)
   - [1.2 双模态容错编码与测量调度综合器 (`encoding.py`)](#12-双模态容错编码与测量调度综合器-encodingpy)
   - [1.3 时空 DEM 超图短环谱与 64 位 Zobrist 逻辑陷阱分析器 (`dem_analysis.py`)](#13-时空-dem-超图短环谱与-64-位-zobrist-逻辑陷阱分析器-dem_analysispy)
   - [1.4 短环感知水平分层串行 `Cycle-Relay-LSD` 解码器 (`decoder.py`)](#14-短环感知水平分层串行-cycle-relay-lsd-解码器-decoderpy)
   - [1.5 双阶段闭环联合优化与学术评测引擎 (`codesign.py`, `benchmark.py`)](#15-双阶段闭环联合优化与学术评测引擎-codesignpy-benchmarkpy)
2. [项目目录结构](#2-项目目录结构)
3. [环境安装与快速开始](#3-环境安装与快速开始)
4. [命令行（CLI）完整参数说明](#4-命令行cli完整参数说明)
5. [Python API 编程调用示例](#5-python-api-编程调用示例)
6. [实测基准数据（`BB-[[36,4,6]]`，`SI1000` 线路级噪声）](#6-实测基准数据bb-3646si1000-线路级噪声)

---

## 1. 核心架构与五大功能模块详解

### 1.1 位打包 `GF(2)` 辛代数与结构化 QLDPC 码族引擎 (`gf2.py`, `codes.py`)

- **64 位字长位打包加速（Bit-Packed `uint64` + `Numba` JIT）**：
  - 将二元矩阵按 64 列为一个机器字打包，内置 SWAR 64 位硬件级汉明重统计（`popcount_uint64`）与支持**任意列优先级排列**的有序高斯消元内核 `rref_packed_ordered`（单次消元行异或吞吐提升数十倍，同时复用于有序统计解码 OSD 与局部簇求解）。
  - 提供完备的 `GF(2)` 矩阵秩 `rank_gf2`、右零空间基 `nullspace_gf2`、满秩方阵求逆 `invert_gf2`、线性方程组求解 `solve_gf2` 与商空间基提取 `quotient_basis_gf2`。
- **规范对偶辛配对逻辑算符提取与余集减权（`compute_css_logicals`）**：
  - 对任意满足 $H_X H_Z^T = 0 \pmod 2$ 的 CSS 码，自动求解商空间 $\ker(H_Z)/\mathrm{rowspan}(H_X)$ 与 $\ker(H_X)/\mathrm{rowspan}(H_Z)$，通过辛内积矩阵 $M = \tilde{L}_X \tilde{L}_Z^T$ 的 `GF(2)` 逆变换构造严格满足 $L_X L_Z^T = I_k \pmod 2$ 的成对逻辑算符基 $(L_X, L_Z)$。
  - **随机信息集余集减权（`reduce_coset_weight_gf2`）**：在不破坏 $L_X L_Z^T = I_k \pmod 2$ 对易关系的稳定子陪集内，结合随机列主元投影与单生成元贪心下降压缩逻辑算符汉明权重，并提供随机信息集码距上界估计器 `estimate_distance_upper_bound`。
- **内置结构化 QLDPC 码族与 7 组标准预设码**：
  - 支持任意二元群代数多项式 $A(x,y), B(x,y) \in \mathbb{F}_2[C_\ell \times C_m]$ 的**二元自行车码（Bivariate Bicycle, BB）**、任意经典校验矩阵对 $(H_1, H_2)$ 的**超图乘积码（Hypergraph Product, HGP）** 以及一维循环**广义自行车码（Generalized Bicycle, GB）**。

| 预设键名 (`--code`) | 码名称 | 参数 `[[n, k, d]]` | 校验数 `(m_X, m_Z)` | 最大校验权重 | 适用场景 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `bb_18` | `BB-[[18,4,4]]` | `[[18, 4, 4]]` | `(9, 9)` | 6 | 快速单元测试、钩子错误 $W_3/W_4$ 教学演示 |
| `bb_36` | `BB-[[36,4,6]]` | `[[36, 4, 6]]` | `(18, 18)` | 6 | 中等规模完整闭环联合优化与码距恢复实验 |
| `bb_72` | `BB-[[72,12,6]]` | `[[72, 12, 6]]` | `(36, 36)` | 6 | IBM *Nature* 2024 高码率双层平面基准码 |
| `bb_90` | `BB-[[90,8,10]]` | `[[90, 8, 10]]` | `(45, 45)` | 6 | 距离 10 中大规模抗钩子错误评测基准 |
| `bb_144` | `BB-[[144,12,12]]-Gross` | `[[144, 12, 12]]` | `(72, 72)` | 6 | IBM Gross code 旗舰高码率容错存储基准 |
| `hgp_58` | `HGP-Hamming-[[58,16,3]]` | `[[58, 16, 3]]` | `(21, 21)` | 7 | 一般非循环 CSS 码边着色调度测试 |
| `hgp_98` | `HGP-Circulant-[[98,18,4]]` | `[[98, 18, 4]]` | `(49, 49)` | 6 | 循环超图乘积码渐近扩展与相干编码评测 |

---

### 1.2 双模态容错编码与测量调度综合器 (`encoding.py`)

量子纠错中的“编码”并非简单的经典生成矩阵乘法，核心难点在于**防止门故障扩散（Hook Error）**并**避免交错测量时 X/Z 辅助比特发生虚假纠缠**。本模块实现了严格的调度验证与双模态线路综合：

1. **精确海森堡辛对易验证器（`SyndromeSchedule.verify`）**：
   - 验证所有非零校验边精确覆盖一次且每个时间步（Tick）任意数据/辅助比特最多参与一个双比特门；
   - 精确检验海森堡算符传播下的**辅助比特非纠缠充要条件**：对任意校验对 $(i, j) \in [m_X] \times [m_Z]$，
     $$\#\bigl\{ q \in \mathrm{supp}(H_{X,i}) \cap \mathrm{supp}(H_{Z,j}) : t_X(i,q) < t_Z(j,q) \bigr\} \equiv 0 \pmod 2$$
     任何破坏该奇偶性的非法浅层调度（例如朴素半区交替的深度 6 调度）均会被精确拦截。
2. **调度空间生成算子**：
   - **BB 码深度 7 通用交错调度流形（`get_universal_bb_depth7_schedules`）**：精确枚举出权重-6 二元自行车码全部 **8,496 种**满足比特独占与全局对易性的深度 7 交错 CNOT 调度（相比未交错的深度 12 顺序调度削减 41.7% 门深度与空闲退相干）。
   - **一般 CSS 码 Kőnig 最优二分图边着色（`bipartite_edge_coloring`）**：基于交替 Kempe 链增广路径算法，对任意 Tanner 图实现色数严格等于最大度数 $\Delta$ 的最优并行层划分。
3. **两种容错编码线路编译范式**：
   - **范式 A —— 投影式容错态制备（`projective`）**：将物理比特初始化于乘积态 $|0\rangle^{\otimes n}$（`Z` 基底）或 $|+\rangle^{\otimes n}$（`X` 基底），经 $R$ 轮调度化辅助比特稳定子投影与时空差分检测器建立逻辑码空间，最后执行横向测量与逻辑观测量提取。
   - **范式 B —— 主元稀疏化相干幺正编码 + 容错验证（`coherent_verified`）**：利用稳定子群生成元表象自由度，通过随机/启发式列主元搜索寻找使非主元二分图度数（Kőnig 并行深度）、总 CNOT 门数与钩子扩散上界同时最小的阶梯基 $G_X$（或 $G_Z$）。由于控制集 $P$ 与目标集 $P^c$ 严格不相交，所有编码 CNOT 门彼此对易并可压缩至理论最小深度，且在第 0 轮验证测量时即可**同时激活全部 X 与 Z 稳定子的确定性检测器**。
4. **内置 4 类物理与理论噪声模型（`NoiseModelConfig`）**：

| 噪声模型 (`--noise-model`) | 双比特门 (`CX`) | 单比特/活跃空闲 | 制备/测量错误 (`R`/`M`/`RX`/`MX`) | 测量等待期数据比特空闲 |
| :--- | :---: | :---: | :---: | :---: |
| `si1000`（超导 1000ns 基准） | `DEPOLARIZE2(p)` | `DEPOLARIZE1(0.1p)` | `2p` | `DEPOLARIZE1(2p)` |
| `uniform`（均匀线路级去极化） | `DEPOLARIZE2(p)` | `DEPOLARIZE1(p)` | `p` | `DEPOLARIZE1(p)` |
| `phenomenological`（唯象时空噪声） | 无 | 每轮前注入 `p` | `p` | 无 |
| `code_capacity`（理想测量码容量） | 无 | 单次数据比特注入 `p` | 无 | 无 |

---

### 1.3 时空 DEM 超图短环谱与 64 位 Zobrist 逻辑陷阱分析器 (`dem_analysis.py`)

作为连接“量子线路”与“消息传递解码器”的理论核心，`DEMHypergraph` 将 `Stim` 导出的时空检测器错误模型精确转化为合并超图校验矩阵 $H_{\mathrm{DEM}} \in \mathbb{F}_2^{M \times N}$：

- **精确概率合并与同综合症模糊下界**：将触发完全相同检测器集合与逻辑翻转的微观门故障按独立伯努利异或 $p_1(1-p_2) + p_2(1-p_1)$ 合并；若相同检测器综合症对应不同逻辑翻转，自动按最大后验准则归类并统计**不可约同综合症模糊概率**（`w2_ambiguity_prob`）及单故障无症状逻辑翻转率（`w1_logical_prob`）。
- **`O(N w^2)` 精确概率加权 4-环谱（`_compute_cycle4_spectrum_numba`）**：在亚毫秒内统计时空二分图中的全局 4-环总数、先验概率乘积加权短环得分 $\sum p_{e_1} p_{e_2}$，并输出**每条故障超边的局部 4-环参与度向量 $c_4(e)$** 供解码器前端使用。
- **钩子增强型 64 位 Zobrist 综合症异或哈希普查（`_zobrist_low_weight_logical_census_numba`）**：为每个检测器分配 64 位随机哈希字 $Z_d$，将每条故障超边映射为 64 位综合症签名 $S(e) = \bigoplus_{d \in D(e)} Z_d$。通过对携带逻辑翻转的钩子候选超边施加优先级加权并执行排序二分查找与成对碰撞扫描，在毫秒级时间内精确找出满足 $S(e_1) \oplus S(e_2) = S(e_3)$（3 阶）或 $S(e_1) \oplus S(e_2) = S(e_3) \oplus S(e_4)$（4 阶）且净逻辑翻转非零的低权重致命故障组合 $(W_3, W_4)$，直接量化测量调度对有效线路码距的损伤。

---

### 1.4 短环感知水平分层串行 `Cycle-Relay-LSD` 解码器 (`decoder.py`)

为同时攻克 QLDPC 解码中的**对称简并震荡（Split-belief）**与全局 `OSD` 的 **`O(N^3)` 立方延迟瓶颈**，本模块实现了三级递进解码管线（并提供标准并行 `Flooding BP-OSD` 与 `Flooding BP-LSD` 基线）：

1. **短环感知边自适应归一化最小和（Cycle-Aware Scaling）**：
   直接读取 DEM 拓扑分析器输出的局部 4-环参与度 $c_4(e)$，对每条故障超边施加差异化消息增益衰减：
   $$\alpha_e = \frac{\alpha_{\mathrm{NMS}}}{1 + \beta_{C_4}\ln\bigl(1 + c_4(e)\bigr)}$$
   树状稀疏区（$c_4(e) = 0$）保持高增益快速收敛；短环密集区（$c_4(e) \gg 1$）自动压低环路正反馈增益，防止置信度爆炸与周期震荡。
2. **严格 `O(|E|)` 水平分层串行更新 + 无序记忆接力（Horizontal Check-Layered Serial Relay-BP）**：
   - 按检测器度数升序逐层扫描校验节点，在每层两趟线性扫描内立即原地刷新变量后验软信息 `posterior[j]`，运算量与并行 Flooding BP 完全相同（严格 `2 * nnz`），但在第一轮扫描即可打破对称 4-环的交换对称性；
   - 若首轮未收敛，启动多段短周期的**无序记忆接力（Disordered Memory Relay Legs）**：按节点随机抽取包含负记忆区间（如 `[-0.20, 0.65]`）的记忆混合系数重构先验锚点 $L^{\mathrm{anchor}}_j = (1 - \gamma_j) L^{\mathrm{prior}}_j + \gamma_j L^{\mathrm{post}}_j$，使发生符号震荡的陷阱变量翻转脱困，从而让 **`>95%–99%` 的样本在纯 `O(|E|)` 线性复杂度内直接收敛**。
3. **边界严格隔离的局部连通簇分治消元（Localized Cluster `OSD-CS` / LSD）**：
   - 仅对极少数接力后仍未收敛的样本，从残差未满足检测器 $s_{\mathrm{res}} = s \oplus H \hat{e}_{\mathrm{BP}}$ 出发，按 BP 后验不确定度优先吸收前沿故障变量生长不相交连通簇（当两簇共享任意边界检测器时通过并查集自动合并，确保簇外检测器奇偶绝对不变）；
   - 在每个独立小簇（通常仅数十列，而非全局数千列）上调用位打包 `OSD-CS`（以 BP 软信息排主元、以真实物理信道先验对数似然 $\sum e_j \ln\frac{1-p_j}{p_j}$ 精确评分）求局部最优解。

| 解码器配置生成函数 | 消息调度 | 短环自适应 $\beta_{C_4}$ | 无序记忆接力 | 后处理复杂度 | 适用角色 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `make_baseline_bposd_config()` | 并行 Flooding | 关闭 (`0.0`) | 关闭 (`0` 段) | 全局矩阵 `O(N^3)` | 传统高精度高延迟基准 |
| `make_baseline_bplsd_config()` | 并行 Flooding | 关闭 (`0.0`) | 关闭 (`0` 段) | 局部簇 `O(Σ \|V_c\|^3)` | 标准局部统计解码基准 |
| `make_codesigned_relay_lsd_config()` | **水平分层串行** | **开启（协同寻优）** | **开启（多段接力）** | **极低频局部微簇** | **本文联合优化主力低复杂度解码器** |

---

### 1.5 双阶段闭环联合优化与学术评测引擎 (`codesign.py`, `benchmark.py`)

- **Stage 1 —— 拓扑与逻辑陷阱代理引导的模拟退火（SA）**：
  在合法对易调度流形（及 `coherent_verified` 模式下的相干主元空间）中结合局部代数邻域移动与全局分层跳变，最小化复合代理代价（综合 $W_1\text{–}W_4$ 逻辑故障概率、加权 4-环得分与线路深度），保留拓扑多样性最优的 Top-$K$ 帕累托候选线路。
- **Stage 2 —— 公共随机数（CRN）线路-解码联合寻优**：
  在 Top-$K$ 候选线路与解码器参数组合 $(\alpha_{\mathrm{NMS}}, d_{\mathrm{BP}}, \beta_{C_4}, \text{relay\_legs})$ 上采用固定随机种子的公共综合症样本评估联合损失：
  $$\mathcal{L}_{\mathrm{joint}} = \mathrm{LER}_{\mathrm{val}} + \lambda_{\mathrm{conv}}(1 - R_{\mathrm{pure\_BP}}) + \lambda_{\mathrm{iter}}\frac{\bar{I}_{\mathrm{BP}}}{I_{\max}} + \lambda_{\mathrm{clust}}\frac{S_{p99}}{N_{\mathrm{DEM}}}$$
  同时锁定最低逻辑错误率与最低尾部解码开销的最优（线路, 解码器）配对。
- **符合顶刊审稿标准的评测体系**：
  - 自适应提前停止蒙特卡洛采样与精确 **Wilson 95% 二项置信区间**；
  - 低噪声区逆方差加权双对数回归拟合**有效纠错距离 $d_{\mathrm{eff}} = 2 \cdot \frac{d \ln \mathrm{LER}}{d \ln p}$**（直接检验是否存在 Error Floor 或码距塌缩）；
  - 完整汇报**尾部复杂度分位数**（纯 BP 收敛率、平均迭代数、局部消元簇的 `mean / p95 / p99 / max` 列数与单样本微秒延迟），自动导出 JSON、Markdown 对比表与 300 DPI 级三联学术对比图。

---

## 2. 项目目录结构

```text
get-qldpc/
├── pyproject.toml                  # 包构建元数据、依赖声明与 get-qldpc CLI 入口定义
├── README.md                       # 详细功能与数学原理说明文档
├── src/
│   └── get_qldpc/
│       ├── __init__.py             # 顶层公共 Python API 导出
│       ├── gf2.py                  # Numba uint64 位打包 GF(2) 线性代数、辛逻辑基与余集减权
│       ├── codes.py                # BB / HGP / GB 结构化 QLDPC 码族构造器与 7 组内置基准码
│       ├── encoding.py             # 海森堡对易验证、边着色/深度7调度、投影式与相干容错编码编译
│       ├── dem_analysis.py         # 时空 DEM 超图提取、加权 4-环谱与 64 位 Zobrist W3/W4 陷阱普查
│       ├── decoder.py              # 短环感知水平分层串行 Cycle-Relay-LSD 与全局 BP-OSD 解码器
│       ├── codesign.py             # 双阶段闭环线路-解码联合优化引擎 (JointCircuitDecoderOptimizer)
│       ├── benchmark.py            # 多噪声率蒙特卡洛采样、Wilson 置信区间、d_eff 拟合与三联图绘制
│       └── cli.py                  # get-qldpc 命令行工具入口
├── tests/
│   └── test_get_qldpc_suite.py     # 15 项涵盖辛代数、对易检验、无噪确定性与闭环优化的单元测试
└── results/                        # 预置实测实验报告、寻优轨迹 JSON 与三联对比图
    ├── bb_36_projective_si1000.md
    ├── bb_36_projective_si1000.json
    ├── bb_36_projective_si1000_optimization_trace.json
    └── bb_36_projective_si1000.png
```

---

## 3. 环境安装与快速开始

推荐使用 [`uv`](https://docs.astral.sh/uv/)（或标准 `pip` + Python 3.11~3.13 虚拟环境）一键安装：

```bash
cd get-qldpc

# 1. 创建 Python 3.12 虚拟环境并安装核心依赖与 pytest
uv sync --python 3.12 --extra dev

# 2. 运行全量 15 项数学不变量与端到端单元测试
uv run pytest -v

# 3. 一键运行 BB-[[36,4,6]] 投影式容错编码与解码联合优化实验
uv run get-qldpc --code bb_36 --encoding-mode projective --noise-model si1000 --rounds 3 --p-values 0.001 0.0015 0.002 0.003 --max-shots 3000 --output-dir results
```

若使用传统 `venv` + `pip`：
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
get-qldpc --help
```

---

## 4. 命令行（CLI）完整参数说明

安装后可通过 `uv run get-qldpc` 或激活环境后的 `get-qldpc` 调用完整流水线：

| 参数 | 可选值 / 类型 | 默认值 | 功能说明 |
| :--- | :--- | :---: | :--- |
| `--code` | `bb_18`, `bb_36`, `bb_72`, `bb_90`, `bb_144`, `hgp_58`, `hgp_98` | `bb_36` | 选择目标 QLDPC 预设码族 |
| `--encoding-mode` | `projective`, `coherent_verified` | `projective` | 容错态制备范式（投影式稳定子初始化 vs 主元稀疏相干幺正编码 + 验证） |
| `--basis` | `Z`, `X` | `Z` | 逻辑态制备与横向读出基底（`Z` 对应 $\|0\rangle_L^{\otimes k}$，`X` 对应 $\|+\rangle_L^{\otimes k}$） |
| `--rounds` | 正整数 | `3` | 容错综合症测量（或相干编码后的验证纠错）轮数 |
| `--noise-model` | `si1000`, `uniform`, `phenomenological`, `code_capacity` | `si1000` | 线路级或抽象物理噪声模型 |
| `--p-values` | 浮点数列表 | `0.001 0.0015 0.002 0.003 0.004` | 用于绘制 LER 曲线与拟合有效码距 $d_{\mathrm{eff}}$ 的物理门错误率网格 |
| `--stage1-budget` | 正整数 | `48` | Stage 1 拓扑短环与 Zobrist 逻辑陷阱模拟退火搜索步数 |
| `--stage2-trials` | 正整数 | `6` | Stage 2 候选解码器超参数组合评估组数 |
| `--val-shots` | 正整数 | `1000` | Stage 2 每组候选验证的公共随机数采样次数 |
| `--max-shots` | 正整数 | `4000` | 最终评测每个物理错误率点的最大蒙特卡洛采样次数 |
| `--target-errors` | 正整数 | `100` | 自适应提前停止阈值（累计采集到指定逻辑失败次数后提前完成该高噪点） |
| `--output-dir` | 路径字符串 | `results` | 实验报告（`.md` / `.json`）、寻优轨迹与对比图（`.png`）输出目录 |
| `--seed` | 整数 | `2026` | 全局确定性随机种子（保证 100% 可复现） |

### 常用实验命令配方

```bash
# 配方 A：评测 IBM BB-[[72,12,6]] 高码率码在 SI1000 线路级噪声下的联合优化增益
uv run get-qldpc --code bb_72 --encoding-mode projective --noise-model si1000 --rounds 3 --p-values 0.001 0.0015 0.002 0.003 --stage1-budget 48 --max-shots 4000 --output-dir results

# 配方 B：评测主元稀疏化相干幺正编码 + 容错验证模式 (coherent_verified)
uv run get-qldpc --code bb_36 --encoding-mode coherent_verified --basis Z --rounds 2 --p-values 0.001 0.002 0.003 --max-shots 3000 --output-dir results

# 配方 C：评测非循环超图乘积码 HGP-[[58,16,3]] 的边着色层排序与解码联合优化
uv run get-qldpc --code hgp_58 --encoding-mode projective --noise-model uniform --rounds 3 --p-values 0.001 0.002 0.003 --output-dir results
```

---

## 5. Python API 编程调用示例

除了 CLI，你也可以在自己的科研脚本中直接导入 `get_qldpc` 自定义码多项式、编译 `Stim` 容错线路或单独调用 `Cycle-Relay-LSD` 解码器：

```python
import numpy as np
from get_qldpc import (
    CoDesignConfig,
    CoDesignedQLDPCDecoder,
    DEMHypergraph,
    JointCircuitDecoderOptimizer,
    NoiseModelConfig,
    build_bivariate_bicycle_code,
    compile_projective_encoding_circuit,
)

# 1. 自定义构造任意二元自行车码（例如 [[72, 12, 6]]: l=6, m=6, A=x^3+y+y^2, B=y^3+x+x^2）
code = build_bivariate_bicycle_code(
    ell=6,
    m=6,
    a_terms=[(3, 0), (0, 1), (0, 2)],
    b_terms=[(0, 3), (1, 0), (2, 0)],
    name="Custom-BB-72",
    nominal_distance=6,
)
print(code.summary())

# 2. 运行双阶段容错编码线路 + 低复杂度解码联合优化
optimizer = JointCircuitDecoderOptimizer(
    code,
    CoDesignConfig(
        encoding_mode="projective",
        basis="Z",
        rounds=3,
        noise_model="si1000",
        reference_p=0.002,
        stage1_budget=40,
        stage2_decoder_trials=6,
        validation_shots=1000,
    ),
)
result = optimizer.run()
print("联合优化摘要:", result.summary_dict())

# 3. 使用联合优化得到的最优调度编译 Stim 量子线路并批量解码
circuit = compile_projective_encoding_circuit(
    code,
    result.optimized_schedule,
    rounds=3,
    basis="Z",
    noise=NoiseModelConfig(p=0.0015, model="si1000"),
)
dem_graph = DEMHypergraph.from_stim_dem(
    circuit.detector_error_model(decompose_errors=False, approximate_disjoint_errors=True)
)
decoder = CoDesignedQLDPCDecoder(dem_graph, config=result.optimized_decoder_config)

sampler = circuit.compile_detector_sampler(seed=42)
dets, obs = sampler.sample(shots=2000, separate_observables=True)
preds, telemetry = decoder.decode_batch(dets.astype(np.uint8))

block_ler = float(np.mean(np.any(preds != obs.astype(np.uint8), axis=1)))
print(f"Block LER = {block_ler:.4e}")
print(f"纯 O(|E|) 消息传递收敛率 = {100 * telemetry.pure_bp_convergence_rate:.2f}%")
print(f"局部消元簇尺寸分位数 = {telemetry.cluster_percentiles()}")
```

---

## 6. 实测基准数据（`BB-[[36,4,6]]`，`SI1000` 线路级噪声）

以下数据来自 [`results/bb_36_projective_si1000.md`](results/bb_36_projective_si1000.md)（3 轮投影式容错制备与测量，`SI1000` 超导线路级噪声模型）：

### 6.1 时空 DEM 拓扑与拟合有效纠错距离对比

| 评测管线 | CNOT 深度 | 合并 DEM 超边数 | 时空 DEM 4-环总数 | 概率加权 $C_4$ 得分 | 拟合有效纠错距离 $d_{\mathrm{eff}}$ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Baseline 线路 + Flooding `BP-OSD` | 12 | 3,492 | 935,262 | `8.14e-02` | **3.99**（发生码距塌缩） |
| Baseline 线路 + Flooding `BP-LSD` | 12 | 3,492 | 935,262 | `8.14e-02` | **3.88**（发生码距塌缩） |
| **联合优化线路 + `Cycle-Relay-LSD`** | **7 (-41.7%)** | **3,726** | **365,832 (-60.9%)** | **`4.58e-02`** | **6.17（恢复理论满码距 6）** |

### 6.2 低噪声区（`p = 0.001` 与 `p = 0.002`）精度与尾部复杂度对照

| 评测管线 | 物理门错误率 $p$ | 块逻辑错误率 Block LER (95% CI) | 纯 `O(\|E\|)` BP 收敛率 | 平均迭代轮数 | 99% / 最大消元矩阵列数 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Baseline + Flooding `BP-OSD` | `0.0010` | `1.93e-02` (`[1.50e-02, 2.49e-02]`) | 78.30% | 8.81 | `3492 / 3492` |
| Baseline + Flooding `BP-LSD` | `0.0010` | `2.27e-02` (`[1.79e-02, 2.86e-02]`) | 78.30% | 8.81 | `203 / 3492` |
| **Co-Designed + `Cycle-Relay-LSD`** | **`0.0010`** | **`6.67e-04`** (`[1.83e-04, 2.43e-03]`) | **98.70%** | **4.26** | **`25 / 27`** |
| Baseline + Flooding `BP-OSD` | `0.0020` | `7.90e-02` (`[6.80e-02, 9.16e-02]`) | 56.25% | 15.90 | `3492 / 3492` |
| Baseline + Flooding `BP-LSD` | `0.0020` | `8.55e-02` (`[7.40e-02, 9.86e-02]`) | 56.25% | 15.90 | `196 / 255` |
| **Co-Designed + `Cycle-Relay-LSD`** | **`0.0020`** | **`8.67e-03`** (`[5.92e-03, 1.27e-02]`) | **95.53%** | **9.45** | **`140 / 204`** |
