# 14 · SI/PI 专业引擎集成：HyperLynx 桥接、开源工具与内置 G3-lite 数值仿真

> 对应四道签核闸（见 `13-enterprise-si-review.md` §8）：
> G1 原生 DRC/UNROUTED → **G2 几何预筛（`pcb_signal_check.py`）** → **G3 场求解 / 眼图 / PDN（`si_engines.py` + 可选外部引擎）** → G4 板厂测试条 / TDR/VNA/EMC。
> 本手册回答一个非常具体的问题：**能不能把 HyperLynx 或开源 SI/PI 软件「内嵌」进 Skill，让审核更专业、反馈更具体？**

> **目录**：0 一句话结论 · 1 HyperLynx 能不能内嵌 · 2 官方自动化与数据交换路径 · 3 开源引擎矩阵 · 4 内置 G3-lite 方法与精度 · 5 命令与输出 · 6 三层组合工作流 · 7 诚实边界与常见误区 · 8 依据来源

---

## 0. 一句话结论

**不能把 HyperLynx 或重型开源求解器「塞进」Skill 包；但可以把「内置可跑的 G3-lite 数值仿真 + 外部引擎探测/报告桥接」实装进 Skill。**
- Skill 本体 42 个文件（10 根目录 + 15 `references/` + 17 `scripts/`，不含 `.github/` 与 `dist/`）、除 `gerber_check.py` 外纯标准库，不携带任何闭源二进制或第三方大型依赖；
- 若本机有 HyperLynx / openEMS / ngspice / SPIKE / PyBERT 等，按本手册导出 Touchstone 或 HTML/TXT 报告，
  `pcb_signal_check.py --s2p` / `--engine-report` 会把定量指标与证据行合并进统一 `findings` 和门禁；
- 没有外部软件时，`si_engines.py` 仍能独立给出**具体数字反馈**：2D 场解 Z0、频变插损/回损、阶跃与眼高估算、
  PDN 阻抗与反谐振峰、过孔残桩谐振频率；
- **v1.7.0 新增 `si_timing.py`**：在真实叠层（`getStackup`）上给出 ps 级逐层时延、过孔 25.7 ps 模型、
  **lane-to-clock 到达时间**（与 HyperLynx 同口径）以及对内电气偏斜，并把 `si_engines.rlgc_channel` 接成 `--simulate` 通道预仿真。
  方法、公式与 RV1126BJ 实测（D0 +56.3 ps / D2 +70.2 ps，HyperLynx 56 / 70 ps）见 `15-board-timing-sim.md`。

---

## 1. HyperLynx 能不能内嵌？

| 维度 | 事实 | 对本 Skill 的含义 |
|---|---|---|
| 软件形态 | 西门子 EDA 闭源商业软件，需许可证 | **不可打包分发**，违反许可且体积/平台不现实 |
| 自动化接口 | 官方提供 Python 自动化对象（SI/PI、HyperPI、HL DRC 2510 起原生 Python）、Batch Wizard（DDRx / SerDes Compliance）、Advanced Solvers 交互式命令行脚本环境、HLAS Job Distribution（可接 LSF / Windows HPC）、2604 Agentic Toolkit | **可作为外部引擎桥接**，但脚本/对象模型文档需向 Siemens AE 索取（Support Center 文档与安装目录 scripting documentation） |
| 无头 CLI | **未检索到公开的 HyperLynx 主程序 headless 命令行开关**（如 `hyperlynx.exe -batch ...`） | 不假设存在「一条命令跑完整板 SI」；首次接入须先与 AE 确认调用方式与许可证 |
| 网上代码示例 | CSDN 文库/问答流传的 `hlnx_api`、`hlapi.open_project(...)`、`session.create_batch_simulation()` 等**非西门子官方 API** | **严禁据此编码**，否则做出假接口 |
| 数据交换 | 原生导入 Xpedition / Altium / OrCAD / Allegro / CADSTAR；PDN 模型导出 S/Z/Y 参数；Fast 3D 可导出 RLGC 表、SPICE 子电路、IBIS；混合/全波求解器输出被动因果 S 参数（带端口元数据） | **最稳的桥接层就是 Touchstone `.s2p` 与 HTML/TXT 报告** |

因此本 Skill 对 HyperLynx 的定位是：**G3/G4 签核级外部引擎，通过 `detect` 探测 + `bridge` 解析报告 + `--s2p` 合并指标**，
而不是声称「已内置 HyperLynx」或伪造其 API。

---

## 2. 官方自动化与数据交换路径（实操）

### 2.1 探测本机是否具备条件

```bash
python scripts/si_engines.py detect
```

只读检查 `HYPERLYNX_ROOT` / `MENTOR_HOME` / `SIEMENS_EDA_HOME` 与常见安装目录，并列出 8 类引擎的许可、
自动化方式、资格边界。**检测到安装目录 ≠ 脚本已配置 ≠ 许可证可用**；输出明确标注需先 `probe`。

### 2.2 推荐的 HyperLynx → Skill 交接格式（由易到难）

1. **Touchstone `.s2p`（首选）**：从 HyperLynx BoardSim / Advanced Solvers 导出通道或过孔/连接器 S 参数，
   再执行：
   ```bash
   python scripts/si_engines.py touchstone channel.s2p --bit-rate-gbps 10 --max-loss-db 2.2
   python scripts/pcb_signal_check.py snap.json --profile mipi_csi --s2p channel.s2p --json si.json
   ```
   得到奈奎斯特插损、回损、群时延与线性眼高估算，并和 G2 几何发现合并到同一门禁。
2. **HTML/TXT 报告桥接**：HyperLynx Batch Wizard / DDRx / SerDes Compliance 输出报告后：
   ```bash
   python scripts/si_engines.py bridge hl_report.html --engine hyperlynx
   python scripts/pcb_signal_check.py snap.json --engine-report hl_report.html --json si.json
   ```
   提取 `Z0`、`Insertion Loss`、`NEXT/FEXT`、`Eye Height/Width`、`IR Drop`、`PDN Impedance`、`Violations` 及证据行。
   **不认识的格式输出 `not_applicable`，绝不判 PASS**；所有桥接结果标 `bridge_parsed_requires_engineer_review`。
3. **Python 自动化对象（进阶）**：向 Siemens AE 获取 `HyperLynx SI/PI Scripting - Tips and Tricks`、
   `HyperLynx Advanced Solvers Scripting Guide`、`Task Automation Using Scripts in SI/PI` 与演示脚本；
   由用户自己的脚本跑完仿真并导出上述 `.s2p` / HTML 后再接入本 Skill。

### 2.3 另一条现实路径：HyperLynx 格式 → 开源求解器

Altium Designer、Expedition、PADS、Eagle 等可导出 **HyperLynx `.hyp` 格式**，
openEMS 官方 `hyp2mat` 教程可直接导入该格式做 FDTD 与 S 参数计算。适合对关键结构（过孔过渡、跨分割、电容扇出）
做 3D 结构验证，不需要 HyperLynx 求解器本身。

---

## 3. 开源 SI/PI 引擎矩阵与取舍

| 引擎 | 许可 | 能力 | 自动化 | 成熟度 / 风险 |
|---|---|---|---|---|
| **openEMS** | GPL | FDTD 3D EM；布局后 SI/RF/EMI、过孔与过渡 S 参数 | Python/Octave 脚本 + `hyp2mat` | 成熟，但需手动建模与网格划分，算得慢 |
| **ngspice** | 开源 SPICE | 模拟/混合信号、传输线、Touchstone 计算 | 纯命令行网表，CI 友好 | 成熟；**不支持基于 S 参数的瞬态仿真** |
| **LTspice**（免费闭源，非开源） | ADI 免费 SPICE | 板级/电路级瞬态，IBIS 等效网表复核 | Windows，`-b` 批处理；本包只调用本机安装（`si_ibis.py --engine ltspice`） | 免费但闭源、不得再分发；无头批处理能跑但首次初始化慢；**不等于 IBIS 行为级** |
| **SignalIntegrity** | 开源 | 少数可做「S 参数 → 瞬态/眼图」的开源 Python 包 | Python API / GUI | 可用但小众；理论见《S-Parameters for Signal Integrity》 |
| **PyBERT / PyIBIS-AMI / PyChOpMarg** | 开源 | 串行链路 BER/眼图/浴盆/抖动、CTLE/DFE/FFE、COM、IBIS-AMI DLL 调试 | Python 包（依赖 NumPy/SciPy/scikit-rf） | 活跃；作者明确称 PyBERT 是**学习/预研工具**、固定三段式通道架构，级联需外部完成，不等同 ADS/HyperLynx |
| **SPIKE** | Apache-2.0 | KiCad/ODB++ 导入；PI（IR drop/PDN）、SI（S/TDR/串扰）、热、EM/RF、Gmsh+Elmer FEM | headless CLI + MCP | **0.5.7 为实验预览，`production_qualified: false`**；非线性 IBIS-AMI 与协议合规不在范围 |
| **PCBPhys** | GPL-3.0 | EasyEDA Pro / KiCad / 显式几何 → SI/PI/回流/稳态热，输出 abstain 判定 | Python API + JSONL | v0.7.0，C++17 后端，单板例程约 85 ms；早期项目 |
| **kisi** | GPL-3.0 | KiCad 板阻抗（闭式 + 2D 场解）、损耗/偏斜/串扰、过孔、IR drop、PDN | Node CLI + KiCad 插件 | 0.3.2 早期版，作者测试范围主要 Windows |
| **OpenSIPI** | 开源 | S 参数/DCR 提取流程编排（解析、脚本生成、作业监控、后处理） | Python 包 | **只是编排框架，后端求解器仍需商业许可证** |

**关键判断**：没有任何单一开源工具能替代 HyperLynx 的 DDRx / SerDes 协议合规向导与 JEDEC 时序模型。
开源最合理的用法是放在**快速筛查与局部 3D 结构验证**，签核级结论仍需商业求解器 + G4 实测。
许可方面：GPL-3.0（PCBPhys、kisi）若静态链接进商业产品有传染性风险；Apache-2.0（SPIKE）更宽松，但成熟度不足。

---

## 4. 内置 G3-lite 数值方法与精度实证

`scripts/si_engines.py` 不依赖任何第三方库，提供可在无外部软件时直接运行的定量预仿真：

| 方法 | 物理模型 | 自测实证（2026-12-30） |
|---|---|---|
| `field_solve_z0` | 2D 准静态有限差分 + SOR 解拉普拉斯方程，含介质界面，能量法求 C、C_air → `Z0=1/(c√(C_air·C))`、`εeff=C/C_air` | 微带 10 mil / h=8.283 mil / er=4.4：场解 **62.79 Ω** vs Hammerstad **64.69 Ω**（偏差 **2.9%**）；对称带状线 **38.24 Ω** vs Cohn **39.29 Ω**（**2.7%**）；`L·C = εeff/c²` 误差 <1e-6 |
| `rlgc_channel` | 频变 `R(f)=R_dc+2Rs/w`（含粗糙度系数）、`G=ωC tanδ`、复数 `γ` 与 `Zc`；S21 做 Hermitian 延拓 + IFFT 得阶跃响应，按 50% 时刻对齐 UI 估眼高 | 100 mm 10 Gbps 线：群时延 549.28 ps ≈ 静态时延 549.34 ps；插损 2.53 dB@5 GHz；线长加倍插损增大、眼高由 0.710 → 0.558 UI |
| `pdn_profile` | VRM（R+L）+ 平面电容 + N 组电容并联 RLC（含 ESR/ESL/count），扫频求 `Z(f)` 与 `Ztarget=ΔV/ΔI`、反谐振峰 | 单 10 µF 电容 1 MHz：`|Z|=0.01592 Ω` 与解析 `1/(2πfC)` 完全一致；10 µF×2 + 0.1 µF×4 在 ΔV=0.05 V/ΔI=2 A 下检出 0.105 Ω > 0.025 Ω 目标 |
| `via_stub` | 开路 1/4 波谐振 `f_res = c/(4·L·√εr)`；Bogatin 桩线时延 `< 20% RT`；接口档案残桩上限 | 1.2 mm / er=4.4 → 29.78 GHz；2.0 mm + RT=50 ps → 26.8% RT 触发 P1 |
| `si_timing`（v1.7.0，`si_timing.py`） | 叠层归一化 → 逐层 εeff/Z0（Hammerstad-Jensen + 2D FD 核对）→ `td=3.3356·√εeff` ps/mm；过孔 = 孔桶 + 焊盘电容加载；lane 组按 CLK/D\d+ 求相对到达时间 | 本板 L1 6.03 / L16 7.02 ps/mm、过孔 25.66 ps；MIPI D0 **+56.3 ps**、D2 **+70.2 ps**（HyperLynx 56 / 70 ps）；FEPHY_RX 对内 93.9 ps；`selftest_timing.py` 66/66 |

**模型限制（必须随报告写明）**：2D 场解为零厚度导体准静态模型，忽略铜厚、阻焊、玻纤编织与高频色散；
阶跃/眼高为线性 S21 卷积估算，**不含 IBIS/AMI 非线性驱动、均衡与抖动**，不是合规眼图；
PDN 模型不含封装电感与芯片片内电容，需与芯片 PDN 指南合并评估。

---

## 5. 命令与具体反馈示例

```bash
# 1) 2D 场解 + 频变通道（给具体数字与整改建议）
python scripts/si_engines.py channel --w-mm 0.254 --h-mm 0.2103 --er 4.4 \
  --length-mm 100 --rt-ns 0.1 --bit-rate-gbps 10 --target-z0 50 --max-loss-db 2.0

# 2) PDN 阻抗谱与反谐振
python scripts/si_engines.py pdn --caps caps.json --delta-v 0.05 --delta-i 2.0

# 3) 过孔残桩谐振
python scripts/si_engines.py via --stub-mm 1.2 --rt-ns 0.1 --bit-rate-gbps 10 --max-stub-mm 0.381

# 4) Touchstone / 外部报告桥接并合并进 14 类审查
python scripts/si_engines.py touchstone channel.s2p --bit-rate-gbps 10 --max-loss-db 2.2
python scripts/pcb_signal_check.py snap.json --profile mipi_csi --rise-time-ns 0.5 \
  --s2p channel.s2p --engine-report hl_report.html --json si.json

# 5) 引擎自测（35 项，临时目录）
python scripts/selftest_engines.py

# 6) v1.7.0：真实叠层 → ps 级时延 / lane-to-clock / 通道预仿真（66 项自测）
python scripts/lc_gateway.py stackup stackup.json
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --json si.json
python scripts/selftest_timing.py
```

真实样例输出（`channel`，节选）：
```
[field]   z0_ohm=62.79  eeff=2.712  td_ps_per_mm=5.493
[channel] td_ps=549.34  group_delay_ps=549.28  insertion_loss_db_at_nyquist=2.53
          return_loss_db=13.30  step_10_90_ps=47.62  overshoot_pct=5.33  eye_height_est=0.710
  [P1/Bogatin §6] FIELD_Z0_DEVIATION: 2D 场解 Z0=62.79 Ω，相对目标 50.0 Ω 偏差 25.6%（>10%）
          | 整改: 按场解调线宽/介质厚，或交板厂叠层复核
```

---

## 6. 三层组合工作流（推荐）

1. **G2 几何预筛（必做）**：`pcb_signal_check.py --profile <接口> --rise-time-ns <RT> --stackup --outline --splits`
   → 先抓跨分割、回流孔、stub、串扰定量、拐角、板边、蛇形等具体坐标与整改动作。
2. **G3-lite 定量预仿真（无外部软件也能做）**：`si_engines.py channel / pdn / via` 与 `si_timing.py`（经 `--stackup --simulate`）
   → 回答「Z0 到底多少、插损多少 dB、PDN 在哪一频率反谐振超标、残桩谐振是否落在奈奎斯特附近、**lane 比时钟晚多少 ps**」。
3. **G3 专业引擎 / G4 实测（有条件必做）**：
   - 商业：HyperLynx SI/PI（BoardSim/LineSim + DDRx/SerDes Batch Wizard + Advanced Solvers / HyperPI）导出 `.s2p` / HTML 后桥接；
   - 开源：openEMS（3D 结构）+ ngspice / SignalIntegrity / PyBERT（通道时域）+ kisi / PCBPhys（板级快速 PI/SI）；
   - 板厂/实验室：叠层与阻抗测试条、TDR/VNA、眼图与 EMC 实测。
   把 `not_applicable` 与桥接未闭环项逐条落到责任人与验证手段，才允许给出企业级签核结论。

---

## 7. 诚实边界与常见误区

- **误区 1**：「内嵌 HyperLynx = 一键自动出签核报告」。事实：需要许可证、建模/端口/叠层设置、IBIS/AMI 模型和工程师判读；本 Skill 只做桥接与统一门禁。
- **误区 2**：「开源工具全免费且等价」。事实：GPL 传染性、实验性预览（SPIKE `production_qualified=false`）、缺少协议合规模板与 JEDEC 时序模型；PyBERT 作者自己定位为学习/预研工具。
- **误区 3**：「线性眼高估算 = IBIS-AMI 眼图」。事实：本内置估算无驱动/接收非线性、无均衡、无抖动分解，只用于排序与发现明显风险。
- **误区 4**：「桥接报告没报错 = PASS」。事实：未识别的报告输出 `not_applicable`；已识别的也标 `bridge_parsed_requires_engineer_review`，必须人工复核证据行。
- **纪律**：任何结论都要带「命令 + 实测数字 + 来源文件 + 依据等级 + 未验证项」；不能凭单个模型下量产结论。

---

## 8. 依据来源

- Siemens 官网 HyperLynx Hybrid Solver / Full-Wave Solver / Quasi-Static Solver 页面（Scripting & Automation、Python 自动化与交互式命令行脚本环境、S 参数/RLGC/SPICE/IBIS 导出）；
- Siemens Support Center KB000179212（HyperPI 与 Python 自动化对象）、KB000157811（自动化脚本文档获取途径、DSE 集成）；
- Siemens What's new in HyperLynx 2510（HL DRC 原生 Python 脚本、Batch Creepage Wizard）与 2604 发布信息（DDRx Batch Wizard 并行、Agentic Toolkit）；
- openEMS 官方 wiki `Tutorial: Importing with hyp2mat` 与 `Transient Analysis via SignalIntegrity`；
- ngspice 官网、SignalIntegrity / PyBERT / PyIBIS-AMI / PyChOpMarg / SPIKE / PCBPhys / kisi / OpenSIPI 各自 GitHub 仓库与 README；
- Altium OnTrack Podcast（Zach Peterson 与 David Banas 谈 PyBERT / PyIBIS-AMI / PyChOpMarg 定位）；
- Bogatin《信号完整性与电源完整性分析（第三版）》附录 B 与 §8/§10/§11；Hammerstad & Jensen (1980)、Cohn 对称带状线公式。

---

## 9. v1.8.0 增补：新内置模块与探测项

| 模块 | 定位 | 与 G3/G4 闸门关系 |
|---|---|---|
| `si_mtl.py` | 多导体 2D 准静态场解：有限铜厚/阻焊/带状线、差分对 Zdiff/Zcommon、多攻击线 NEXT/FEXT 叠加 | G3-lite（2D 预判）；3D/全波与实测仍走 G3 全波/G4 |
| `si_ibis.py` | IBIS v1 子集解析 + 线性化戴维南等效 + 内置行波法瞬态 / ngspice 桥接（`ngspice_con -b`） | G3-lite 电路级；非 IBIS 行为级/AMI，非签核 |
| `si_rf.py` | Touchstone 回损/插损/群时延/TDR（scikit-rf 可选，内置解析 + 纯 Python FFT 回退） | S 参数后处理；TDR 非实测 |
| `si_baseline.py` | 误差带基准：`si_golden.json` 6 锚点（闭式解/恒等式），最大偏差 3.86% | 校准模型偏差，不产生 PASS 签核 |
| `si_engines.detect` | 新增 `scikit-rf`、`hyperlynx_drc_free` 条目与 `builtin_v18` 摘要；ngspice 探测复用 `si_ibis.detect_ngspice`（含工作区 `tools/ngspice`） | 只读探测；DRC Free 互校步骤见 17 §5，包内不伪造其输出 |
| `ltspice`（v1.9.0） | 新增 `ltspice` 引擎条目；探测复用 `si_ibis.detect_ltspice()`；`si_ibis.py` 支持 `--engine ltspice`（批处理 + raw 解析），与 internal/ngspice 三引擎互校 | 只读探测；免费闭源不打包，缺则回退；文本摘要按引擎逐行列出可用/不可用 |

可选依赖策略不变：numpy / scikit-rf / ngspice / LTspice 不打包，缺失自动回退并在输出/warnings 标注；详见 `17-ibis-ngspice-skrf.md`。
