# 连续变量量子光学编程框架调研

2026-12-16 · 面向算法实现与模拟器开发 · Python 为主

**选型建议**　已有 PyTorch 训练代码、要做时域复用或猫态 / GKP 态实验，优先试 DeepQuantum。需要在电路中途测量并根据结果继续操作，或希望用 JAX 求导，优先试 Piquasso。复现 Xanadu 教程时建议单独保留 Strawberry Fields 环境。若研究目标是腔内哈密顿量、驱动和耗散随时间的演化，优先考虑 QuTiP 或 Dynamiqs。

本文把以玻色模式（qumode）为基本单元、能够表达压缩与正交分量读出的框架列为主线。核对依据为官方发行包、仓库、文档和下文的本机算例。**发行版、开发分支与归档代码分开评估**。本机验证覆盖四个框架的少模 CPU 计算，不包含 GPU 跑分、真机任务或全面功能测试。

## 1. 核心项目与维护情况

以下六个项目的官方仓库均标注 Apache-2.0。版本号链接指向发行页，项目名链接指向源码仓库。归档日期取自 GitHub 仓库页。

| 项目 | PyPI 稳定版及发布日期 | 适合借鉴的设计 | 截至调研日的判断 |
| --- | --- | --- | --- |
| [DeepQuantum](https://github.com/TuringQ/deepquantum) | [4.5.0](https://pypi.org/project/deepquantum/4.5.0/) · 2026-04-24 | 用 PyTorch 模块封装光路、梯度、批处理及延迟环 | 主线仍在扩展光子模块。稳定版有 Gaussian、Fock、Bosonic |
| [Piquasso](https://github.com/Budapest-Quantum-Computing-Group/piquasso) | [8.1.0](https://pypi.org/project/piquasso/8.1.0/) · 2026-11-23 | 线路、模拟器和数值计算库分离，支持条件测量 | 近期更新直接涉及 CV 前馈和零差测量 |
| [PennyLane Classic](https://github.com/PennyLaneAI/pennylane/tree/v0.45.1) | [0.45.1](https://pypi.org/project/pennylane/0.45.1/) · 2026-06-26 | 用 QNode 把高斯电路写成可求导的函数 | 本次跑通内置 `default.gaussian`。跨大版本和插件需要单独核对 |
| [Strawberry Fields](https://github.com/XanaduAI/strawberryfields) | [0.23.0](https://pypi.org/project/StrawberryFields/0.23.0/) · 2022-06-01 | `Program` 与 `Engine`，Gaussian / Fock / Bosonic / TensorFlow 后端 | 2026-01-16 归档。适合复现已有论文、对照历史结果 |
| [Mr Mustard](https://github.com/XanaduAI/MrMustard) | [0.7.3](https://pypi.org/project/mrmustard/0.7.3/) · 2024-03-28 | 将态、门、通道、测量统一表示，组合和转换 Bargmann、相空间与 Fock 表示 | 2026-07-29 归档。注意 [1.0.0a1](https://pypi.org/project/mrmustard/1.0.0a1/) 是预发布版，归档主线示例与稳定版接口有差异 |
| [The Walrus](https://github.com/XanaduAI/thewalrus) | [0.22.0](https://pypi.org/project/thewalrus/0.22.0/) · 2025-05-16 | Hafnian、Torontonian、高斯玻色采样（GBS）概率等数值算法 | 2026-08-26 归档。适合作为小规模数值对照 |

### 选 DeepQuantum 还是 Piquasso

先看算法在测量后还要做什么。以双模压缩光为例，下列三种任务需要不同的接口。

- **只取末端光子数分布**时，高斯后端可直接从均值和协方差出发计算探测概率，无须保存计数后的量子态。
- **探测到一个光子后，继续操作另一模**时，需要保留条件态和该结果的概率。理想双模压缩真空中光子成对产生，测到一边为 1，另一边就是非高斯单光子态。此时可选支持光子数后选择的 Fock 实现。
- **根据零差读数调整后续位移**时，需要把实数读数传给下一道门。若其余操作保持高斯性，就可以在高斯表示内更新条件态。

[Piquasso 动态电路示例](https://piquasso.readthedocs.io/en/stable/instructions/index.html)展示了中途测量和条件执行。[Strawberry Fields 后端说明](https://strawberryfields.readthedocs.io/en/stable/introduction/circuits.html)也明确区分了末端光子计数与线路内部非高斯操作。下表中 $m$ 为模式数，$c$ 为截断参数。

| 要做的工作 | DeepQuantum 4.5.0 | Piquasso 8.1.0 |
| --- | --- | --- |
| 组织和训练光路 | `QumodeCircuit` 中依次添加门，PyTorch 自动微分 | `Program` 声明线路，`Simulator.execute` 执行，`JaxConnector` 提供 JAX 求导 |
| 压缩、干涉、损耗和检测 | Gaussian 传播均值和协方差，可取光子数矩或做零差、光子计数 | `GaussianSimulator` 支持衰减通道、零差、外差、光子数和阈值探测 |
| Kerr、交叉 Kerr、三次相位 | 用 Fock 张量路径，显式设 `basis=False` 和截断 | `PureFockSimulator` 和混态 `FockSimulator` 均列出这些门 |
| 非高斯输入和后选择 | Bosonic 用高斯函数的线性组合表达猫态和 GKP 态。指定结果的光子数投影与通用光子数采样需分开看 | 可在截断 Fock 空间构造叠加态，纯态后端提供光子数后选择 |
| 连续读出与反馈 | `QumodeCircuitTDM` 可描述时域复用（TDM）和延迟环，适合按时间步跟踪读出 | 纯态 Fock 支持中途零差、返回条件态、按模式设置相位并前馈。混态 Fock 的支持表未列出零差 |
| 比较计算规模 | 稠密纯态张量按每模截断，维度为 $c^m$ | 纯态 Fock 按总光子数截断，维度为 $\binom{m+c-1}{c-1}$ |

DeepQuantum 的依据见[中文光子教程](https://dqapi.turingq.com/tutorials/photonic_basics.html)、[电路接口](https://dqapi.turingq.com/_modules/deepquantum/photonic/circuit.html)、[时域复用实现](https://dqapi.turingq.com/_modules/deepquantum/photonic/tdm.html)和[团队论文](https://arxiv.org/abs/2512.18995)。4.5.0 对 Bosonic 后端的[通用 Fock 概率](https://github.com/TuringQ/deepquantum/blob/v4.5.0/src/deepquantum/photonic/circuit.py#L531)和[采样](https://github.com/TuringQ/deepquantum/blob/v4.5.0/src/deepquantum/photonic/circuit.py#L1220)有显式限制。

Piquasso 的依据见[高斯模拟器](https://piquasso.readthedocs.io/en/stable/simulators/gaussian.html)、[两种 Fock 模拟器支持表](https://piquasso.readthedocs.io/en/stable/simulators/fock.html)、[数值计算接口](https://piquasso.readthedocs.io/en/stable/advanced/connectors.html)和[团队论文](https://arxiv.org/abs/2403.04006)。可微范围取决于具体模拟器和操作。下面的实验对解析期望值求导，未验证离散采样路径的梯度。

### 三项会影响开发决策的变化

1. **DeepQuantum 的主线领先于安装包。** [4.5.0 发行记录](https://github.com/TuringQ/deepquantum/releases/tag/v4.5.0)包含 Fock Wigner 函数和 Hafnian 高阶梯度修复。2026 年 11 月，主线又加入 [Bargmann 后端与后选择](https://github.com/TuringQ/deepquantum/commit/b8e0e2893a6b5e9e424f42936bccd534262cdd9a)、[条件 TDM 与光参量放大器建模](https://github.com/TuringQ/deepquantum/commit/c0b00a67dd6bc46024fc1c211d2d84bf0369ed66)，并[修复透射率为 0 或 1 时的梯度](https://github.com/TuringQ/deepquantum/commit/4e06397bb2ecc7c31b9b721249234d2c86cd0b4c)。需要这些功能时应记录具体提交号。
2. **Piquasso 复现实验要记录版本。** [8.1.0 更新说明](https://github.com/Budapest-Quantum-Computing-Group/piquasso/releases/tag/v8.1.0)说明高斯后端改为解析的理想零差测量，修复旧实现采样方差为正确值两倍的问题，每个被测模式返回一个实数。下文的协方差定义差异是另一件事。
3. **Xanadu 的老教程要区分本地模拟、插件和云服务。** [Strawberry Fields 本地后端](https://strawberryfields.readthedocs.io/en/stable/introduction/circuits.html)仍可在固定依赖下使用。[官方云客户端](https://github.com/XanaduAI/xanadu-cloud-client)已明确原 Quantum Cloud 不再提供服务。[PennyLane-SF](https://github.com/PennyLaneAI/pennylane-sf) 仅支持 `0.19 ≤ PennyLane < 0.30`。[Classic 0.45.1](https://github.com/PennyLaneAI/pennylane/blob/v0.45.1/pyproject.toml#L165-L174) 自带高斯设备，2026-12-14 发布的 [pennylane2 2.0.0b1](https://pypi.org/project/pennylane2/2.0.0b1/) 的[内置设备表](https://github.com/PennyLaneAI/pennylane/blob/v2.0.0b1/pyproject.toml#L163-L168)中未列出该设备。

## 2. 三组本机交叉验证

环境为 Windows x64、Python 3.12.13、CPU、双精度。前三个框架使用 [cv_framework_check.py](./cv_framework_check.py) 中指定的版本。进入仓库根目录后运行 `uv run --script docs/cv_framework_check.py`。脚本在独立环境中执行并做数值断言，首次运行需要下载依赖。Strawberry Fields 在另一套环境中运行，代码见文末。

### 有损压缩真空的光子数和梯度

真空经过单模压缩 $r=0.5$，再通过功率透射率 $\eta=0.8$ 的纯损耗通道。取 $\hbar=2$，真空正交分量方差为 1。解析结果是 $\langle n\rangle=\eta\sinh^2 r$、$\partial_r\langle n\rangle=\eta\sinh(2r)$、$V_x=1-\eta+\eta e^{-2r}$。

| 实现 | 平均光子数 | 对压缩参数的导数 | 换算后的位置正交分量方差 |
| --- | ---: | ---: | ---: |
| 解析解 | 0.217232254 | 0.940160955 | 0.494303553 |
| DeepQuantum · PyTorch 自动微分 | 0.217232254 | 0.940160955 | 0.494303553 |
| Piquasso · JAX 自动微分 | 0.217232254 | 0.940160955 | 0.494303553 |
| PennyLane · 参数移位法 | 0.217232254 | 0.940160955 | 未测 |
| Strawberry Fields · Gaussian | 0.217232254 | 未测 | 0.494303553 |

**损耗参数。** DeepQuantum 的 `loss_t` 和 Strawberry Fields 的 `LossChannel` 接收功率透射率。Piquasso 的 [Attenuator](https://piquasso.readthedocs.io/en/stable/instructions/channels.html) 接收角度 $\theta=\arccos\sqrt{\eta}$。PennyLane 用同一角度将信号与辅助真空模式在分束器上混合，只读信号模式。

**协方差定义。** [Piquasso](https://piquasso.readthedocs.io/en/stable/states/gaussian.html) 的 `xxpp_covariance_matrix` 采用完整反对易子定义。本例原始首元素为 0.988607106，除以 2 后与 DeepQuantum 和 Strawberry Fields 返回的 0.494303553 一致。该换算只针对这里的协方差矩阵。跨库传递多模状态还需统一 `xxpp` 与 `xpxp` 的排列。

### 压缩之后加 Kerr 门

对无损压缩真空施加 $K=\exp(i\,0.2\,\hat n^2)$。Kerr 门在光子数基上只改相位，单看光子数分布无法确认门是否生效。脚本按压缩真空的解析展开逐项检查**复振幅**。在单模截断为 4、8、16、32 时，DeepQuantum 和 Piquasso 的最大振幅差约为 $6.21\times10^{-17}$，两者均通过 $10^{-10}$ 的解析值绝对误差检查。

在三个 Fock 实现中，二光子振幅均约为 $-0.214390015-0.220744226i$。截断从 4 提到 16 时，未归一化向量的缺失概率由 $1.85\times10^{-2}$ 降到 $9.44\times10^{-7}$。Strawberry Fields 检查了该振幅与各截断下的缺失概率。

### 相同的 cutoff 覆盖哪些基态

对 $r=0.5$ 的双模压缩真空，只有 $\lvert n,n\rangle$ 有非零振幅。下表比较截断前后缺失的概率 $1-\lVert\psi_{\rm cut}\rVert^2$。没有对截断后的态重新归一化。

| 后端 | cutoff | 向量维数 | 保留的光子对数 | 缺失概率 |
| --- | ---: | ---: | ---: | ---: |
| DeepQuantum 稠密 Fock | 8 | 64 | 0 至 7 | 0.00000432547 |
| Piquasso PureFock | 8 | 36 | 0 至 3 | 0.00207977687 |
| Piquasso PureFock | 15 | 120 | 0 至 7 | 0.00000432547 |

[DeepQuantum 稠密 Fock](https://dqapi.turingq.com/tutorials/photonic_basics.html) 要求每个模式的光子数小于 $c$，[Piquasso PureFock](https://piquasso.readthedocs.io/en/stable/states/fock.html) 要求所有模式光子数之和小于 $c$。本例可利用光子成对出现的性质对齐。其他态没有通用的固定换算比例。做性能评测时，先设可接受的观测量误差和缺失概率，再分别增加截断到收敛，最后比较内存和时间。

## 3. 按任务补充的开源工具

| 任务 | 候选与边界 |
| --- | --- |
| 高斯光路加光子数分辨探测，条件制备非高斯态 | [BosonicLCG](https://github.com/qpit/BosonicLCG) 扩展了 Strawberry Fields 的 Bosonic 思路，把非高斯态和测量算符写成多元高斯函数的线性组合 |
| 连续变量光量子神经网络 | [QuaNNTO](https://github.com/bsc-quantic/QuaNNTO) 对高斯变换与有限次加减光子的电路求解析矩，并用 JAX 求导。免去 Fock 截断的优势限于它支持的矩计算 |
| 玻色编码、猫码、GKP 码 | [CVsim.jl](https://github.com/irojkov-ph/CVsim.jl) 在位置或动量网格上表示波函数。若只需 Julia 中的高斯态和辛变换，可用 [Gabs.jl](https://github.com/QuantumSavory/Gabs.jl) |
| 同一算法包含 qubit 与 qumode | [HybridLane](https://github.com/pnnl/hybridlane) 给 PennyLane 提供混合线路与 JAX 模拟，另有 [Bosonic Qiskit](https://github.com/C2QA/bosonic-qiskit) 可用于 Qiskit 工作流 |
| 腔量子光学、耗散、连续时间最优控制 | [QuTiP](https://github.com/qutip/qutip) 和 [QuantumOptics.jl](https://github.com/qojulia/QuantumOptics.jl) 适合开放系统动力学。[Dynamiqs](https://github.com/dynamiqs/dynamiqs) 提供 JAX 可微的薛定谔方程、Lindblad 和随机主方程求解器 |
| 国内综合 SDK 和其他实现架构 | [百度 QCompute](https://github.com/baidu/QCompute/blob/master/README_CN.md) 提供本地高斯与 Fock 模拟示例。[PQCF](https://github.com/quanterall/pqcf) 用 Erlang/OTP 调度和 Rust 数值内核实现光子模拟，可参考计算任务与内核的分工 |
| 单光子干涉、线性光学与光子机器学习 | [Perceval](https://github.com/Quandela/Perceval) 以离散变量光子电路为主，[MerLin](https://github.com/merlinquantum/merlin) 连接单光子模型与 PyTorch。适合作为相邻方向参考 |

**硬件范围。** 上述本地模拟能力不能推导出可提交任意 CV 真机任务。专做 GBS 时可另查[九章 SDK](https://github.com/JiuZhangLiangZi/jiuzhang-sdk)，它区分本地采样与持凭证的云任务。仓库显示 MIT，[PyPI 发行页](https://pypi.org/project/jiuzhang-sdk/) 标为 Proprietary，两处信息不一致，因此单独列为硬件线索。没有向任何云平台提交实验。

## 4. 对 Getquantumoptics 的开发建议

当前仓库的 [setup.py](../setup.py) 固定了 NumPy 2.0.2。下面的建议假定目标是开发一个小型 Python 量子光学模拟器。若目标只是尽快研究算法，可直接在 DeepQuantum 或 Piquasso 上编程。

1. **先约定高斯态的数据格式。** 统一 $\hbar=2$、真空协方差为单位阵、`xxpp` 排列和功率透射率。先实现真空、压缩、分束器、纯损耗及均值和方差读出，用第一个算例验收，并用双模压缩检查跨模关联。
2. **再做一个能体现测量价值的算法。** 推荐有限压缩的连续变量量子隐形传态。它能同时检验双模纠缠、分束器相位、零差条件态和经典前馈。以单位增益下相干态输入的输出均值、附加噪声随压缩的变化为验收指标。
3. **根据真实算法需要扩展非高斯能力。** 要做 Kerr 或三次相位门就增加小规模 Fock 参考实现并报告截断误差。若重点是光子计数预示制态，则优先比较 BosonicLCG 和 Bargmann 路线，记录后选择成功概率与条件态保真度。

脚本保留 NumPy 2.0.2，采用 JAX 0.10.2 和 PyTorch 2.15.0，已在独立环境验证。另一套 NumPy 2.5.5、JAX 0.12.1 的组合也通过了有损高斯和单模 Kerr 测试。依赖解析显示 JAX 0.12.1 要求 NumPy 至少为 2.2，与仓库当前固定值冲突。无需为运行本次调研脚本修改项目依赖。

## 附录 · 单独复现 Strawberry Fields

将下方代码保存为 `sf_check.py`，运行 `uv run --script sf_check.py`。这是本次验证可用的一组依赖。导入时会看到 `pkg_resources` 弃用警告。全程使用本地模拟器。

```python
# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "strawberryfields==0.23.0", "thewalrus==0.21.0", "numpy==1.26.4",
#   "scipy==1.13.1", "pydantic==1.10.27", "setuptools==80.10.2",
# ]
# ///
import numpy as np
import strawberryfields as sf
from strawberryfields import ops

p = sf.Program(1)
with p.context as q:
    ops.Sgate(0.5) | q[0]
    ops.LossChannel(0.8) | q[0]
state = sf.Engine("gaussian").run(p).state
print(state.mean_photon(0)[0], state.cov()[0, 0])

for d in (4, 8, 16, 32):
    p = sf.Program(1)
    with p.context as q:
        ops.Sgate(0.5) | q[0]
        ops.Kgate(0.2) | q[0]
    ket = sf.Engine("fock", backend_options={"cutoff_dim": d}).run(p).state.ket()
    print(d, 1 - np.vdot(ket, ket).real, ket[2])
```
