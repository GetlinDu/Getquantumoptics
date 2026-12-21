<p align="center">
  <img src="docs/assets/logo.png" alt="getquantumoptics" width="880" />
</p>

# Getquantumoptics

轻量级连续变量量子光学（Continuous-Variable Quantum Optics）模拟、框架基准校验与量子交互应用实验仓库。

## 仓库目录与核心内容

- **[`docs/cv-frameworks.md`](docs/cv-frameworks.md)**：连续变量量子光学编程框架调研与本机交叉验证（涵盖 DeepQuantum、Piquasso、PennyLane、Strawberry Fields 等在有损压缩真空、Kerr 非高斯相位门与多模 Fock 截断上的数值对照，代码见 [`docs/cv_framework_check.py`](docs/cv_framework_check.py)）。
- **[`Getquantumopticslib/`](Getquantumopticslib/)**：核心 Python 量子光学模拟包模块目录。
- **[`flowersea/`](flowersea/)**：**Flowersea（量子拳皇：高斯玻色采样战纪）**——基于四模连续变量高斯玻色采样（GBS）与一分为二单光子探测器阵列的《拳皇》风格实时格斗游戏。

---

## 特色子项目：Flowersea（量子拳皇：高斯玻色采样战纪）

[`flowersea`](flowersea/README.md) 将一个 **4 输入连续变量压缩真空态 → 4 模 Clements 分束器干涉网络 → 4 组“一分为二”阈值单光子探测器（共 8 路单光子探测通道）** 的高斯玻色采样装置直接作为格斗角色的底层决策引擎：

- **四个探测端的第 1 个单光子探测器**分别控制角色身法：`前进攻击`、`后退防守`、`上跳`、`下蹲`；
- **四个探测端的第 2 个单光子探测器**分别控制角色武技：`出拳`、`出腿`、`防守`、`角色特殊技能`；
- 基于 $\hbar=2$ 高斯协方差主子式与快速莫比乌斯变换实时解析计算全部 $2^8 = 256$ 种探测事件的精确 **Torontonian 分布**（零 Fock 截断误差），将**单光子排斥、同端口双光子聚束（派生连招）、跨模量子纠缠（飞踢/升龙/当身反击）、方向相消干涉**以及高压缩下的**多光子饱和（量子过载硬直）**自然映射为街机格斗博弈机制；
- 支持 **「🎮 玩家键盘手操 vs GBS 量子人机」** 与 **「🔬 双 GBS 光路参数实时博弈」** 两种对战模式，并内置实时 Wigner 压缩椭圆、分束器网络脉冲流与单光子探测器响应可视化面板。

<p align="center">
  <img src="flowersea/assets/gameplay.png" alt="Flowersea 量子拳皇实机界面与实时 GBS 光路" width="920" />
</p>

### 快速启动 Flowersea

- **零门槛纯 HTML 即开即玩版（推荐）**：无需安装 Python 或任何依赖，直接在浏览器中双击打开 **[`flowersea/flowersea.html`](flowersea/flowersea.html)** 即可离线游玩（单文件内嵌完整 Cholesky-Torontonian 高斯玻色采样物理内核，单独分享该 `.html` 文件即可运行）。
- **Python 后端与科研校验版**：
  ```bash
  # 启动本地 Python 服务并打开浏览器 (默认 http://127.0.0.1:8765)
  uv run --script flowersea/server.py --open

  # 运行高斯光学物理基准与 256 态动作解码单元测试
  uv run --script flowersea/tests/test_gbs_fighter.py
  ```

详细物理建模、探测器映射表与玩法说明请参见 **[`flowersea/README.md`](flowersea/README.md)**。
