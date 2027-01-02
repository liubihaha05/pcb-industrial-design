# pcb-industrial-design · PCB 工业级设计 / 评审技能包

> **参赛作品** `#嘉立创EDA AI生态热身赛` ｜ AI Agent 赛道（Agent Skill）｜ 当前作品版本 `v1.9.0`
> 验收：[目标验收表 ACCEPTANCE.md](./ACCEPTANCE.md) ｜ [模型验证记录 VALIDATION.md](./VALIDATION.md) ｜ [真实案例：555 呼吸灯板（Type-C + TP4056 + TLC555）](./examples/555-breath-led/README.md) ｜ [演示视频（B站）](https://www.bilibili.com/video/BV1Gh2KzuEGv/)
>
> **三个可直接复现的测试案例**（安装步骤见[第 3 节](#3-安装)，完整命令与预期结果见[第 5 节](#5-快速自检)）：
> 1. `python scripts/repo_check.py` → `REPO CHECK OK: 26 项检查通过`（SKILL.md 303 行 / references 17 篇 / scripts 21 个）；`python scripts/selftest_signal.py` → `69 passed, 0 failed`。
> 2. `python scripts/pcb_calc.py zdiff 10 9.7 8.283 4.4` → `Zdiff ≈ 127.9 Ω（Z0=64.7）`；`python scripts/si_baseline.py check` → 6/6 PASS，最大偏差 3.86%。
> 3. `python scripts/gerber_check.py examples/555-breath-led/gerber --scale 50` → 丝印∩阻焊开窗(顶层) `0 簇 / 0 px / 0.0000 mm²`。

> 把「布局 → 布线 → DFM → 评审 → 量产终检」的固定流程、硬阈值、脚本核验与按人隔离的个人习惯记忆，
> 封装成一个可移植的 Agent Skill：适用于 WorkBuddy / TRAE / DeepSeek Harness 等支持 `SKILL.md` 的客户端。

- **来源**：4 层 RV1126BJ 核心板底板（94×63 mm，110 器件 / 83 网络 / 579 焊盘 / 1164 段走线 / 358 过孔）
  v20→v40 二十余轮“布局 → 布线 → 可制造性 → 量产终检”实战。
- **样例实测**：DRC 0 / UNROUTED 0 / 丝印∩阻焊开窗 0 簇 / 阻焊与钢网开孔 100% 对应焊盘（579/579、447/447）。
- **当前版本**：`v1.9.0`（版本记录见 [`CHANGELOG.md`](CHANGELOG.md)）。
- **许可证**：Apache-2.0（见 [`LICENSE`](LICENSE)、[`NOTICE.md`](NOTICE.md)）。
- **使用前必读**：[`DISCLAIMER.md`](DISCLAIMER.md) —— 本技能是辅助工具，不构成工程签核。

---

## 本次版本更新（v1.9.0 · 2027-01-02）· LTspice 第三引擎 + 三引擎互校

> **先纠正一个说法**：LTspice 是 Analog Devices 的**免费闭源**软件（许可证禁止再分发），不是开源。本版只做「探测本机已安装副本 + `-b` 批处理调用 + raw 解析」，不打包、不反编译；未安装时自动回退（ngspice → 内置行波法）。

### 新增内容

| # | 更新 | 具体文件 / 用途 |
|---|---|---|
| 1 | **LTspice 桥接引擎** | `scripts/si_ibis.py`：`detect_ltspice()`（显式路径 > `LTSPICE_BIN` > PATH > 用户级/系统安装目录）；`_ltspice_deck()` 生成与 ngspice 等价的网表（PWL 源、Rs、Cdrv、Lpkg、`T1 ... Z0= TD=`、RL/CL、`.tran 0 tstop 0 dt`、`.options plotwinsize=0`）；`LTspice.exe -b deck.cir` → `deck.raw`；`_parse_ltspice_raw()` 读 UTF-16LE 头 + Binary 段（实测 float64 时间 + float32 变量，兼容全 double / 全 float）；CLI 增 `--engine ltspice`、`--ltspice-bin`；`auto` 顺序 ngspice → ltspice → internal |
| 2 | **三引擎互校（同一合成 IBIS 网表）** | 内置行波法 / ngspice 47 / LTspice 26.2.1：Vmax **3.44 / 3.47 / 3.46 V**，overshoot **4.3 / 5.0 / 4.9%**，t50 **689.1 / 709.1 / 709.2 ps**，rise 297.2 / 269.2 / 269.7 ps，ring 2/2/2（LTspice 3021 点，0.5 s）。ngspice 与 LTspice 互差 <0.2%，internal 偏低来自不含封装 L + 数值耗散 |
| 3 | **引擎探测** | `scripts/si_engines.py`：新增 `ltspice` 条目（许可标注“免费闭源，不得再分发”）；`detect` 文本摘要逐行列出每个引擎 可用/不可用 + 备注（此前只在 JSON 里），`builtin_v18.si_ibis` 说明更新 |
| 4 | **文档 / 自测** | `references/17` 增 LTspice 安装、命令行坑（`-Run` 无效、`-version` 挂起、勿用 `-ascii`）、raw 格式与三引擎表；`references/14` 引擎矩阵增 LTspice；`selftest_v18.py` 增 6 项（网表、两种 raw 布局、批处理、探测、CLI）共 **54 项**；`SKILL.md` 303 行、19 个错；`si_profiles.json` `_meta` 升 1.9.0 |

### 验证结果（本机 Windows，Python 3.13，2027-01-02 实测）

| 检查项 | 命令 | 结果 |
|---|---|---|
| v1.8+ 自测 | `python scripts/selftest_v18.py` | **PASS 54 / FAIL 0 / SKIP 0** |
| LTspice 单跑 | `python scripts/si_ibis.py sim test.ibs --z0 50 --td-ps 500 --c-load-pf 2 --engine ltspice` | 0.5 s；Vdc 3.30 V、Vmax 3.46 V、过冲 4.9%、t50 709.2 ps、rise 269.7 ps、3021 点 |
| 引擎探测 | `python scripts/si_engines.py detect` | ngspice / ltspice / scikit-rf 可用；HyperLynx、DRC Free 未检测到（只读） |
| 既有回归 | `selftest_signal` / `timing` / `engines` / `memory` / `gateway` | 69 / 66 / 35 / 37 / 40 全通过 |
| 环境 | LTspice 26.2.1（用户级安装 `%LOCALAPPDATA%\Programs\ADI\LTspice\`，未入包）/ ngspice 47（工作区 `tools/`）/ numpy 2.5.5 / scikit-rf 2.3.0 | 均可选，缺失自动回退 |

### 本版未验证 / 边界

- **LTspice 是第三个求解器，不是更强的模型**：三引擎算的是同一份线性化戴维南等效网表，一致只证明等效电路在三个求解器里数值收敛；不改变 IBIS 无 V-T 表/非线性 C/AMI 的局限，**不是签核**。
- **LTspice 不进包、不进 git**：MIT/BSD 开源依赖可随包引用，但 LTspice 安装包许可证禁止再分发；CI（无 LTspice）里对应 3 项记 SKIP。
- raw 解析只支持 Binary 段 + real 瞬态；`-ascii` 与 AC（复数）不支持；首次 `-b` 可能因初始化/杀软变慢（超时 180 s）。
- 其余边界同 v1.8.0（见下）。

---

## v1.8.0 更新（2027-01-02）· 多导体 2D 场解 + IBIS/ngspice + Touchstone TDR + 误差带基准

> 逐版本完整记录见 [`CHANGELOG.md`](CHANGELOG.md)（v1.7.0 的叠层 ps 级时序/lane-to-clock/通道预仿真记录在其 `[1.7.0]` 段）。
> 本版回应「用开源方案缩小与 HyperLynx/Sigrity 的差距」：不加闭源软件、不打包二进制，按需可选依赖，全部可回退。

### 新增内容

| # | 更新 | 具体文件 / 用途 |
|---|---|---|
| 1 | **多导体 2D 准静态场解** | 新增 `scripts/si_mtl.py`：非均匀网格有限体积 + 红黑 SOR，导体矩形有限铜厚、阻焊层（微带）、均匀介质带状线；单线 Z0/εeff/td/C/L；**对称差分对 Zeven/Zodd/Zdiff=2Zodd/Zcommon/εeff_even/odd/kC/kL**；多攻击线 `xtalk`（逐条弱耦合 + 最坏线性叠加）；numpy 向量化（auto/fine/ultra），**缺 numpy 自动纯 Python 回退（cells≤5 + warning）** |
| 2 | **多导体/串扰接入审查器（`--mtl`，默认关闭）** | `pcb_signal_check.py --stackup ... --simulate --mtl`：差分 Zdiff 改用场解（保留解析值对照，finding 同时写出两者）；近平行候选按**真高速受害网**汇总多攻击线 NEXT/FEXT，输出 `crosstalk_mtl{victims,rows,over_limit}` 与新 finding `XTALK_MTL`（已知 RT 且 >1.5× 才 P1，饱和上限只 P2；对内互补线剔除）；阈值 5% 为 **D 级参考**，档案可用 `xtalk_next_max_pct/xtalk_fext_max_pct` 覆盖 |
| 3 | **IBIS 解析 + 驱动等效 + 通道瞬态** | 新增 `scripts/si_ibis.py`：解析 `[Package]/[Pin]/[Model]/C_comp/Vinl/Vinh/[Voltage Range]/[Ramp]/[Pullup]/[Pulldown]/Clamp/Waveform/AMI`（`C_comp/C_pkg/C_pin` 无后缀默认 pF）；Ron 由 I-V 表 Vcc/2 取 U/I，RT 由 `[Ramp]` 得，Pin 级覆盖 Package；**内置行波法**（无损线、可选衰减、隐式端电容）与 **ngspice 桥接**（`ngspice_con -b`，含封装 L）；指标 Vdc/过冲/下冲/t50/10–90%/振铃/是否达 Vih；finding `IBIS_OVERSHOOT`(P2>20%)、`IBIS_RINGING`(P2≥3 次)、`IBIS_VIH_FAIL`(P1) |
| 4 | **Touchstone → 回损/插损/群时延/TDR** | 新增 `scripts/si_rf.py`：内置 v1 解析（1/2 端口，Hz–GHz，DB/MA/RI）；装有 scikit-rf 时优先读取并**与内置解析逐点互校**（不一致写 warnings）；群时延 `−dφ21/dω`；**TDR 由 S11 半汉宁窗+补零 IFFT→阶跃反射→Z(t)**（保 DC、共轭对称补负频、负时间半区基线并入）；缺 numpy 用内置基 2 FFT |
| 5 | **误差带基准** | 新增 `scripts/si_baseline.py` + `scripts/si_golden.json`：6 个闭式解/恒等式锚点（HJ 零厚/35µm、Cohn 零厚/35µm、带状线 FEXT=0、微带 εeff,odd<even），允许带逐条写明；实测 **6/6 PASS，最大偏差 3.86%**；外部证据（HyperLynx 56/70 ps 对照、DRC Free 互校）只作记录、不作可复现锚点 |
| 6 | **HyperLynx DRC Free Edition 同规则互校步骤** | `references/17` §5：获取/安装/导出/规则映射表/记录模板/付费试用扩锚点方法；**本机未安装，包内不伪造其输出**，`si_engines.detect` 只做只读探测 |
| 7 | **引擎探测与档案** | `si_engines.py`：模板增 `scikit-rf`、`hyperlynx_drc_free`；ngspice 探测复用 `si_ibis.detect_ngspice`（含工作区 tools）；`builtin_v18` 列出四个新模块；`si_profiles.json` `_meta` 升 1.8.0 并写 `xtalk_defaults`（D 级 5% 参考、覆盖键） |
| 8 | **文档 / 自测 / CI** | 新增 `references/16-multiconductor-2d.md`、`references/17-ibis-ngspice-skrf.md`；`scripts/selftest_v18.py`（**48 项**，ngspice 缺失/受限时 SKIP 不计 PASS）；`SKILL.md` 升 1.8.0（301 行）；CI/Release 加入 `selftest_v18.py` |

### 验证结果（本机 Windows，Python 3.13，2027-01-02 实测）

| 检查项 | 命令 | 结果 |
|---|---|---|
| 发布门禁 | `python scripts/repo_check.py` | **26 项通过**（SKILL.md 301 行，references 17 篇，scripts 21 个 `.py` + 2 个 json；无死引用/隐私残留） |
| v1.8 新模块自测 | `python scripts/selftest_v18.py` | **48 passed, 0 failed**（场解含纯 Python 回退、IBIS 两引擎、TDR 4 组、误差带、`--mtl` 集成与默认兼容） |
| 既有回归 | `selftest_timing` / `selftest_signal` / `selftest_engines` / `selftest_memory` | **66 / 69 / 35 / 37 全通过**；`selftest_gateway` 40 项在 v1.7 已通过（本版未改网关） |
| 真机实时板（默认） | `pcb_signal_check.py live_snapshot --stackup ... --simulate --json` | 与 v1.7 **逐字段一致**：门禁 `BLOCK(P0=5,P1=4)`，`timing_sim` 8 对通道数值不变（默认旧行为零回归） |
| 真机实时板（`--mtl`） | 同上加 `--mtl` | 1.4 s 完成：MIPI D0 Zdiff 场解 **99.0 Ω**（解析 103.1）；D1 **83.1 Ω** 仍 P1；FEPHY_RX 场解 **94.8 Ω**（解析 106.1，结论由 +6.1% 翻为 −5.2%）；串扰 13 对候选 / 5 个真高速受害网，NEXT 最坏 0.95%，**无新增告警**，门禁不变 |
| 合成板 `--mtl` | `selftest_v18.py [E]` | D0_N 受 1 条攻击线 NEXT 6.9%（P2）；D1_P 受 2 条叠加 8.86% > 单条 6.93%（P1）；对内互补线已剔除；CLI 端到端通过 |
| 误差带 | `si_baseline.py check` | 6/6 PASS：零厚微带 −3.66%、35µm 微带 +3.86%、带状线 +1.49%/+2.40%、带状线 FEXT=0.0000%、εeff,odd<even |
| 环境 | Python 3.13.14 / numpy 2.5.5 / scikit-rf 2.3.0 / ngspice 47（工作区 `tools/`，未入包） | 均可选；缺失时按上表回退 |

### 本版未验证 / 边界

- **仍不是 HyperLynx/Sigrity 签核替代**：si_mtl 是 2D 准静态（无 3D/过孔/色散/玻纤/侧蚀），si_ibis 是线性化戴维南等效 + 无损线（非 IBIS 行为级、无 AMI/V-T 表），si_rf 的 TDR 来自 S11 加窗 IFFT；三者都是 **G3-lite 预判**，报告必须带模型假设与误差带（见 `references/16`/`17`）。
- **HyperLynx DRC Free Edition 未在本机安装/互校**：下载需 Siemens 账号；文档给出步骤、规则映射与记录模板，结果需用户回填，包内无其输出。
- **可选依赖未打包**：numpy/scikit-rf 为用户级 pip 安装，ngspice 47 解压在工作区 `tools/`（不进 zip、不进 git）；CI 仅保证“缺失时可回退路径”通过，未在 CI 安装 ngspice 实测桥接（Windows 本机已实测，受限沙箱下自测会 SKIP）。
- **叠层建模限制**：阻焊厚度在嘉立创 getStackup 中为 0 → 审查器默认不建模阻焊；带状线按均匀介质（上下介质加权 εr）处理；参考层非 GND 仅告警。
- 其他：DRC Free 的规则数量/许可条款以其官方页面为准；串扰 5% 是 D 级参考阈值，不是标准强制值。

---

## 1. 它能做什么

| 能力 | 说明 |
|---|---|
| 布局逻辑 | 9 类分区、锚点法 8 步、20+ 硬判据、HPWL 评分、丝印规则、模块摆法模板（`references/01`） |
| 布线逻辑 | 叠层三定、线宽分级表、10 步布线顺序、差分/阻抗实算、电源/地/铺铜/过孔规范（`references/02`） |
| 缺陷评审 | 6 步评审、DRC 查不出的 15 类缺陷、12 项门禁、25 条判据、P0/P1/P2 与 100 分评分卡（`references/03`） |
| DFM / Gerber | 交付物清单、`gerber_check.py` 独立几何核验、阻焊/丝印/钢网/钻孔/拼版规则（`references/04`） |
| EDA 自动化 | 嘉立创 EDA Pro `Run API Gateway` 客户端与 8 步改板闭环（`references/05`） |
| AD / Cadence / KiCad 适配 | IPC-2581（AD 常见 `.cvg`）或 CSV 经 `pcb_import.py` 转统一快照，复用审计与 Gerber 核验（`references/11`） |
| 企业级高速 / 普通信号线审查 | 14 类 SI/PI 维度：RT 判高速、串扰定量、跨分割/回流、端接拓扑、过孔 stub、拐角电容、蛇形、板边、差分偏斜、接口档案与四道签核闸（`references/13` + `pcb_signal_check.py` + `si_profiles.json`） |
| 真实叠层 ps 级时序（v1.7.0） | 实时抓 `getStackup` → 逐层 `td(ps/mm)`（εeff 场解 + 铜厚修正）→ 过孔孔桶+焊盘电容（25.7 ps/孔）→ **lane-to-clock 到达时间（Δps vs 0.075 UI）**、对内电气偏斜、通道 Zdiff/插损/回损/眼高预仿真（`references/15` + `si_timing.py` + `pcb_signal_check.py --stackup --simulate` + `lc_gateway.py stackup`） |
| G3-lite 数值预仿真与专业引擎桥接 | 内置 2D 场解 Z0、频变插损/回损/眼高估算、PDN 反谐振、过孔残桩谐振；HyperLynx / 开源引擎探测与 Touchstone/报告桥接（`references/14` + `si_engines.py`） |
| 多导体 2D 场解与串扰（v1.8.0） | 有限铜厚/阻焊的 2D 准静态场解：单线/差分对（Zdiff/Zcommon/εeff/odd/even/kC/kL）/多攻击线 NEXT+FEXT；`pcb_signal_check.py --mtl` 用场解 Zdiff 并出 `XTALK_MTL`；numpy 可选、纯 Python 回退（`references/16` + `si_mtl.py`） |
| LTspice 第三引擎（v1.9.0） | `si_ibis.py --engine ltspice`：探测本机 LTspice（免费闭源、不打包）→ `-b` 批处理生成 `.raw` → 内置 raw 解析 → 同一套过冲/t50/振铃/VIH 指标；与内置行波法、ngspice 三引擎互校（`references/17` §2） |
| IBIS / ngspice / TDR / 误差带（v1.8.0） | IBIS 解析→戴维南等效→内置行波法或 ngspice 瞬态（过冲/下冲/t50/振铃/VIH）；Touchstone 回损/插损/群时延/TDR（scikit-rf 可选）；误差带基准 6 锚点最大 3.86%（`references/17` + `si_ibis.py` + `si_rf.py` + `si_baseline.py`） |
| 阻抗核对 | HJ1980 / Wheeler-Wadell / Hammerstad / IPC-2141 / 带状线多模型交叉核对（`references/12` + `pcb_calc.py`） |
| 报告模板 | 评审 / 修改 / 量产终检 / 一页式回复模板（`references/06`） |
| 通用化边界 | 2/4/6/8 层模板、铜厚换算、高压安规边界、换板必重算 8 项（`references/07`、`09`） |
| 依据分级 | 每条阈值标注 A 标准 / B 板厂 / C 应用笔记 / D 经验值，并列出已过时规则（`references/08`） |
| 独立工作法 | 叠层决策树、电源树与热回路、差分细则、铺铜缝合、丝印冲突消解、瓶颈专检、黄金样本法（`references/09`） |
| 个人习惯记忆 | 按 `profile` 隔离记录反复强调的禁忌/硬要求/偏好，越用越顺手（`references/10` + `pcb_memory.py`） |
| 可执行脚本 | 载流/阻抗/钢网计算、Gerber 几何核验、网关客户端、实时指标分析、记忆系统、自测与发布门禁 |

不是一键自动布线器：布局/布线是「规则 + 配方 + 迭代复验」，脚本负责计算、读写、核验与门禁。

---

## 2. 包内结构

```
pcb-industrial-design/                 # 仓库根（zip 根目录直接是 SKILL.md）
├── SKILL.md                           # 入口：frontmatter + 路由 + 工程铁律 + 核心逻辑 + 阈值速查 + EDA 接入
├── README.md                          # 本说明
├── LICENSE                            # Apache License 2.0 全文
├── NOTICE.md                          # 致谢、第三方名称与标准引用说明
├── DISCLAIMER.md                      # 免责声明与责任限制
├── CHANGELOG.md                       # 版本记录（Keep a Changelog）
├── CONTRIBUTING.md                    # 贡献指南与依据要求
├── SECURITY.md                        # 漏洞报告与本地使用安全
├── requirements.txt                   # 仅 gerber_check.py 需要 Pillow
├── .gitignore                         # 排除记忆文件、EDA 工程、Gerber、缓存与产物
├── references/                        # 17 篇按需加载（每篇 >100 行均含目录）
│   ├── 01-placement.md                # 摆放：分区、锚点法、硬判据、HPWL、丝印、模块模板
│   ├── 02-routing.md                  # 连线：叠层、线宽分级、布线顺序、差分/阻抗、电源/地/过孔
│   ├── 03-review-checklist.md         # 评审：6 步、15 类隐藏缺陷、12 门禁、25 判据、评分
│   ├── 04-dfm-gerber.md               # DFM：交付清单、Gerber 判读、阻焊/丝印/钢网/钻孔/拼版
│   ├── 05-eda-automation.md           # 自动化：8 步闭环、缓存模型、坐标换算、7 个改板配方、踩坑
│   ├── 06-report-templates.md         # 报告模板与写作纪律
│   ├── 07-generality.md               # 通用化：能力圈、开工 10 问、2/4/6/8 层、高压边界、换板重算
│   ├── 08-standards-bibliography.md   # 标准与文献依据：A/B/C/D 分级、出处清单、阈值溯源、过时规则
│   ├── 09-mid-level-autonomy.md       # 中级独立工作法：叠层决策、电源树、差分、铺铜、冲突消解、授权分级
│   ├── 10-memory-protocol.md          # 记忆协议：存储模型、profile 隔离、命令、优先级、迁移、无工具兜底
│   ├── 11-ad-cadence-adaptation.md    # AD / Cadence / KiCad：IPC-2581/CSV 导入、单位核对、能力边界
│   ├── 12-si-detection.md             # 阻抗公式与信号线检测依据、开源工具对照
│   ├── 13-enterprise-si-review.md     # 企业级高速/普通信号线 14 类审查、Bogatin 附录映射、四道签核闸
│   ├── 14-si-engines.md               # HyperLynx/开源引擎桥接、内置 G3-lite 数值方法与精度实证
│   ├── 15-board-timing-sim.md         # 真实叠层 ps 级时延、过孔模型、lane-to-clock（0.075 UI）、通道仿真与 HyperLynx 对照
│   ├── 16-multiconductor-2d.md        # v1.8.0：多导体 2D 场解（铜厚/阻焊/差分对/多攻击线串扰）、误差带、--mtl 集成规则
│   └── 17-ibis-ngspice-skrf.md        # v1.8/v1.9：IBIS 等效+ngspice/LTspice 桥接、Touchstone TDR/群时延、误差带基准、DRC Free 互校步骤
├── scripts/                           # 21 个可执行脚本 + 2 个数据 json（除 gerber_check.py 外纯标准库；v1.8/v1.9 可选 numpy/skrf/ngspice/LTspice）
│   ├── pcb_calc.py                    # 载流（IPC-2221 保守初值，现行 IPC-2152 需复核）、微带/带状线/差分阻抗、钢网面积比
│   ├── gerber_check.py                # Gerber 独立几何核验（需 Pillow）：丝印∩开窗、开窗/钢网匹配、钻孔统计
│   ├── lc_gateway.py                  # 嘉立创 EDA Pro 网关客户端：status/probe/snapshot/stackup/drc/cycle/gerber/js
│   ├── pcb_audit.py                   # 实时指标：线宽直方图、瓶颈段、过孔统一率/GND 占比、盘中孔候选
│   ├── pcb_import.py                  # IPC-2581 / CSV / JSON → 统一快照（AD、Cadence、KiCad 适配）
│   ├── pcb_signal_check.py            # 企业级 14 类审查 + ps 级时序/lane skew + --simulate 通道预仿真 + 门禁裁决
│   ├── si_timing.py                   # v1.7.0：叠层归一化、逐层 ps/mm、过孔电容加载、lane-to-clock、Zdiff 估算（v1.8 可调场解）
│   ├── si_mtl.py                      # v1.8.0：多导体 2D 准静态场解（铜厚/阻焊/带状线、Zdiff/Zcommon、多攻击线 NEXT/FEXT）
│   ├── si_ibis.py                     # v1.8.0/v1.9.0：IBIS 解析 + 驱动等效 + 内置行波法 / ngspice / LTspice 通道瞬态
│   ├── si_rf.py                       # v1.8.0：Touchstone 回损/插损/群时延/TDR（scikit-rf 可选，内置解析+FFT 回退）
│   ├── si_baseline.py                 # v1.8.0：误差带基准检查（读 si_golden.json 闭式/恒等式锚点）
│   ├── si_golden.json                 # v1.8.0：6 个误差带锚点 + 外部证据记录
│   ├── si_profiles.json               # 12 个接口档案（MIPI/USB/PCIe/HDMI/DDR/LVDS/ETH/通用）+ 速率/lane skew + 串扰默认阈值
│   ├── si_engines.py                  # 内置 G3-lite 数值预仿真（2D 场解/RLGC/PDN/残桩）+ 外部引擎探测与桥接（v1.8 加 skrf/DRC Free 探测）
│   ├── pcb_memory.py                  # 个人习惯记忆（纯标准库），按 profile 隔离
│   ├── selftest_gateway.py            # 网关客户端自测（假网关 40 项，不需 EDA）
│   ├── selftest_memory.py             # 记忆系统自测（临时目录 37 项）
│   ├── selftest_signal.py             # 导入 / 企业级信号审查 / 阻抗公式自测（临时目录 69 项）
│   ├── selftest_engines.py            # G3-lite 数值引擎与引擎桥接自测（临时目录 35 项）
│   ├── selftest_timing.py             # v1.7.0：真实叠层时序 / lane skew / 通道仿真自测（临时目录 66 项）
│   ├── selftest_v18.py                # v1.8.0/v1.9.0：多导体场解 / IBIS+ngspice+LTspice / TDR / 误差带 / --mtl 集成自测（54 项）
│   ├── repo_check.py                  # 发布门禁：frontmatter、行数、死引用、隐私与产物残留
│   └── package.py                     # 可复现打包：dist/*.zip、*.skill、SHA256SUMS.txt
└── .github/                           # GitHub 协作配置（不进入技能 zip）
    ├── workflows/ci.yml               # Windows / Linux / macOS × Python 3.8 / 3.12 矩阵
    ├── workflows/release.yml          # 推送 v* tag 时校验、打包并创建 GitHub Release
    ├── ISSUE_TEMPLATE/bug_report.yml
    ├── ISSUE_TEMPLATE/feature_request.yml
    └── PULL_REQUEST_TEMPLATE.md
```

技能包共 **50 个文件**（10 根目录 + 17 `references/` + 23 `scripts/`，其中 21 个 `.py` + 2 个 json）；加上 `.github/` 5 个仓库协作文件共 55 个。

---

## 3. 安装

### TRAE（Work / IDE / CLI）

- **全局**：把 `pcb-industrial-design/` 整个复制到
  - Windows：`%USERPROFILE%\.trae-cn\skills\pcb-industrial-design\`（TRAE CN）或 `%USERPROFILE%\.trae\skills\`（TRAE 国际版 / CLI）
  - macOS / Linux：`~/.trae-cn/skills/` 或 `~/.trae/skills/`
- **项目级**：`<项目>/.trae/skills/pcb-industrial-design/` 或 `<项目>/.agents/skills/pcb-industrial-design/`
- **上传**：在 TRAE 中上传 Release 的 `pcb-industrial-design-<版本>.zip`（或 `.skill`）。
- **触发**：自动匹配描述，或输入 `/pcb-industrial-design 帮我评审这块板子`。

### WorkBuddy

复制到 `~/.workbuddy/skills/pcb-industrial-design/`（Windows：`%USERPROFILE%\.workbuddy\skills\`），新会话自动发现。

### DeepSeek

- **DeepSeek Harness（dsh 桌面版 / CLI，原生支持 Skills）**：
  - Windows：`%USERPROFILE%\.dsh\skills\pcb-industrial-design\`
  - macOS / Linux：`~/.dsh/skills/pcb-industrial-design/`
  - 项目级：`<项目>/.dsh/skills/` 或 `<项目>/.agents/skills/`
  - 新会话输入 `/pcb-industrial-design ...`，或由模型按 `description` 自动加载。
- **TRAE 中选用 DeepSeek 模型**：Skills 属于客户端能力，按 TRAE 一节安装即可，换模型不影响。
- **DeepSeek 网页版 / App / 纯 API（无技能系统、无本地脚本）**：
  - 上传或粘贴 `SKILL.md` 与 `references/` 内容；脚本不能执行，可按手册公式手算；
  - 记忆兜底：手工粘贴 `python scripts/pcb_memory.py show` 的输出作为约束（无本地脚本时不会自动读写，见 `10-memory-protocol.md` §11）。

### 验证安装

新会话中问「按 pcb-industrial-design 检查这块板子」，或显式调用 `/pcb-industrial-design`；
也可在有 Python 的终端运行 `python scripts/repo_check.py` 确认包完整。

> **目录名要求**：手动复制时目标文件夹必须叫 `pcb-industrial-design`（与 `SKILL.md` 的 `name` 一致，
> 也是 Agent Skills 规范）；解压 zip 时请解压出同名文件夹，不要直接散放到 `skills/` 根目录。
> 通过客户端上传 zip / `.skill` 时由客户端落盘，不受此限。

---

## 4. 依赖与 EDA 接入

- `pcb_calc.py` / `lc_gateway.py` / `pcb_audit.py` / `pcb_import.py` / `pcb_signal_check.py` / `pcb_memory.py` / `selftest_*.py` / `repo_check.py` / `package.py`：
  **Python 3.8+，纯标准库**。
- `gerber_check.py`：Python 3.8+ 与 Pillow（`pip install pillow`）。
- **v1.8/v1.9 可选增强（不打包、缺失自动回退）**：`numpy`（`pip install --user numpy`：多导体场解向量化 → auto/fine/ultra 网格；缺则纯 Python SOR cells≤5 + warning；si_rf 的 FFT 也用它，缺则内置基 2 FFT）；
  `scikit-rf`（`pip install --user scikit-rf`：Touchstone 读入并与内置解析互校；缺则内置 v1 解析）；`ngspice` 47（[SourceForge](https://sourceforge.net/projects/ngspice/files/) `ngspice-47_64.7z` 解压到任意目录，设 `NGSPICE_BIN` 指向 `ngspice_con.exe`；桥接时批处理 `-b`；受限环境设 `SI_IBIS_WORKDIR` 指向可写工作目录；缺则用内置行波法）；
  `LTspice` 26+（[ADI 官方下载](https://www.analog.com/en/resources/design-tools-and-calculators/ltspice-simulator.html) `LTspice64.msi` 用户级静默安装，约 142 MB；**免费闭源，许可证禁止再分发，本包不捆绑**；设 `LTSPICE_BIN` 或自动探测 `%LOCALAPPDATA%\Programs\ADI\LTspice\LTspice.exe`、`Program Files\ADI\LTspice\`、`Program Files\LTC\LTspiceXVII\XVIIx64.exe`；缺则跳过，不影响其它引擎）。
  HyperLynx DRC Free Edition 需 Siemens 账号自行下载，互校步骤见 `references/17` §5（包内不含其二进制或输出）。
- **嘉立创 EDA 实时接入（可选）**：
  1. 打开工程 PCB 页；
  2. 顶部菜单 **`Run API Gateway` → `开启桥接...`**（这是嘉立创要求用户手动完成的一次授权，脚本无法也不应绕过）；
  3. `python scripts/lc_gateway.py status` 显示 `gateway ONLINE` 后，再运行 `probe`、`snapshot`、`stackup`、`pcb_audit.py`、`drc`；
  4. 桥接未开时脚本只输出 `gateway OFFLINE` + 提示并以退出码 1 结束（无 traceback，不改工程）；`drc` 查询失败显示 `DRC TOTAL -1` / `UNROUTED -1` 且退出码 1。
- Gerber 需为 RS-274X（EasyEDA Pro / KiCad / Altium / Allegro 导出均可），按扩展名命名
  （`.GTL/.GBL/.G1/.G2/.GTS/.GBS/.GTP/.GTO/.GBO/.GKO/.DRL`）。
- **Altium Designer / Cadence Allegro / KiCad（审计与核验，不直接改工程）**：
  1. 从 EDA 导出 IPC-2581（AD：`File > Fabrication Outputs > IPC-2581`，常见 `.cvg`）或 4 类 CSV；
  2. `python scripts/pcb_import.py --from ipc2581 <board.cvg> -o snap.json --unit mm`；
  3. `python scripts/pcb_audit.py snap.json` + `python scripts/pcb_signal_check.py snap.json` + `gerber_check.py <gerber目录>`；
  4. 首次使用必须核对单位与图元数量（见 `references/11-ad-cadence-adaptation.md` §4），缺数据的判据输出 `not_applicable`；
     信号线审查请按 `references/13-enterprise-si-review.md` §11 补全 `--profile` / `--rise-time-ns` / `--stackup` / `--outline` / `--splits`；
     ps 级时延需要真实叠层（`getStackup` 原始 JSON），AD/Cadence 导出不含该格式时 `timing_sim` 不出现（见 `15` §3）。

> **实测状态**：离线脚本、假网关自测、IPC-2581/CSV/JSON 导入与信号预筛自测已在 Windows 实测；
> **嘉立创真机实测（2026-12-30）**：`status`（13 工具）、`snapshot`（1164 线/358 孔/579 盘/110 器件）、
> `stackup`（13 层/62.447 mil）、`drc`（TOTAL 0 / UNROUTED 0）已在 RV1126BJ 核心板工程跑通；
> **`cycle` / `gerber` / `js` 改板动作与 AD/Cadence 真机导出尚未由作者实测**，首次连接后请先 `probe` / 单位核对。
> 其他平台由 CI 运行自测，但未做真机 EDA 验证。

---

## 5. 快速自检

```bash
python -m pip install pillow

python scripts/repo_check.py
#   → REPO CHECK OK: ... 项检查通过

python scripts/selftest_gateway.py
#   → RESULT: 40 passed, 0 failed（假网关，协议/鉴权/DRC/cycle/snapshot/gerber/离线退出码/输入校验）

python scripts/selftest_memory.py
#   → RESULT: 37 passed, 0 failed（临时目录：去重合并/隔离/归档/导入导出/上限保护/参数校验）

python scripts/selftest_signal.py
#   → RESULT: 69 passed, 0 failed（临时目录：IPC-2581/CSV/JSON 导入、Bogatin 时序/串扰公式、14 类审查、阻抗交叉核对）

python scripts/pcb_signal_check.py snap.json \
  --profile mipi_csi --rise-time-ns 0.5 \
  --stackup stackup.json --outline outline.json --splits splits.json --json si.json
#   → 14 类企业级审查 + findings(P0/P1/P2) + gate_decision + signoff_gates + not_applicable

python scripts/selftest_engines.py
#   → RESULT: 35 passed, 0 failed（2D 场解/RLGC/PDN/残桩/Touchstone/报告桥接与门禁合并）

python scripts/si_engines.py channel --w-mm 0.254 --h-mm 0.2103 --er 4.4 \
  --length-mm 100 --rt-ns 0.1 --bit-rate-gbps 10 --target-z0 50
#   → 2D 场解 Z0 + 插损/回损/群时延/阶跃与眼高估算 + 具体 P0/P1 整改建议

python scripts/pcb_signal_check.py snap.json --profile mipi_csi \
  --s2p channel.s2p --engine-report hl_report.html --json si.json
#   → 合并 Touchstone / HyperLynx 报告定量指标与发现到统一门禁

python scripts/lc_gateway.py stackup stackup.json
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --json si.json
#   → timing_sim：逐层 ps/mm、过孔 ps、lane 相对 CLK 的 Δps、对内电气偏斜、通道 Zdiff/插损/回损/眼高

python scripts/selftest_timing.py
#   → RESULT: 66 passed, 0 failed（真实叠层归一化/层时延/过孔分解/lane-to-clock/Zdiff 不确定带/通道仿真）

python scripts/selftest_v18.py
#   → PASS 54 / FAIL 0 / SKIP 0（多导体场解含纯 Python 回退、IBIS 解析/三引擎、TDR 4 组、误差带 6 锚点、--mtl 集成与默认兼容；ngspice/LTspice 缺失时对应项记 SKIP、不计 PASS）

python scripts/si_baseline.py check
#   → 锚点 6 个：PASS 6，最大偏差 3.86%（闭式/恒等式误差带）

python scripts/si_mtl.py pair --w-mm 0.254 --gap-mm 0.254 --h-mm 0.2103 --er 4.4 --length-mm 50 --rt-ps 100
#   → Zdiff≈101.56 Ω Zcommon≈34.27 Ω εeff_odd/even 2.733/3.421 NEXT/FEXT 7.42%/2.74%

python scripts/si_ibis.py sim drv.ibs --z0 50 --td-ps 500 --c-load-pf 2 --engine auto
#   → 等效参数 + 过冲/下冲/t50/振铃 + findings（engine=internal / ngspice / ltspice；auto：ngspice→ltspice→internal）

python scripts/si_ibis.py sim drv.ibs --z0 50 --td-ps 500 --c-load-pf 2 --engine ltspice
#   → 同一网表走 LTspice -b 批处理 + raw 解析（实测 0.5 s，Vmax 3.46 V / t50 709.2 ps，与 ngspice 互差 <0.2%）

python scripts/si_rf.py s2p channel.s2p --bit-rate-gbps 5
#   → IL/RL/群时延 + TDR 峰/谷/尾部阻抗

python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --mtl --json si.json
#   → 场解 Zdiff + 多攻击线串扰 victims/XTALK_MTL（默认不带 --mtl 时行为与 v1.7 完全一致）

python scripts/pcb_calc.py zdiff 10 9.7 8.283 4.4
#   → Zdiff ≈ 127.9 Ω（Z0=64.7）

python scripts/pcb_calc.py compare 10 8.283 4.4 --t 1.378 --s 9.7
#   → HJ1980 / Wheeler / Hammerstad 双分支 / IPC-2141A 四种模型交叉核对

python scripts/gerber_check.py <gerber目录> --scale 50 --json check.json
#   → 丝印∩阻焊开窗(顶层): 0 簇 / 0 px / 0.0000 mm²
#     顶层铜 vs 阻焊: 铜flash 937 / 对方flash 579 / 匹配 579 / ... / 仅铜flash 358

python scripts/package.py
#   → 生成 dist/pcb-industrial-design-<版本>.zip、.skill、SHA256SUMS.txt
```

---

## 6. 个人习惯记忆

- **做什么**：记录使用者反复强调/纠正的 PCB 习惯，下次会话开工自动读回（`pcb_memory.py show`）。
- **在哪**：个人画像 `~/.pcb-industrial-design/memory/profiles/<用户名>/`（`habits.json` + `PROFILE.md`）；
  项目事实 `<项目>/.pcb-memory/project.json`；评审日志 `<项目>/.pcb-memory/review-log.md`。
  **绝不写进技能目录**，升级/覆盖安装不会丢任何人的画像。
- **怎么用**：

  ```bash
  python scripts/pcb_memory.py show                 # 开工必读（≤60 条精简清单）
  python scripts/pcb_memory.py remember --category safety --level never \
      --rule "原理图绝不修改" --evidence "用户原话或日期"
  python scripts/pcb_memory.py project set board=DEMO-board layers=4
  python scripts/pcb_memory.py log --entry "v40 DRC=0 UNROUTED=0 丝印∩开窗 0 簇"
  python scripts/pcb_memory.py export --out habits.json    # 换机/分享
  ```

- **优先级**：安全规则 / DRC 门禁 ＞ 个人 `never` ＞ `must` ＞ `should` ＞ 技能默认经验值（D 级）；
  习惯只能收紧、不能放松安全底线，冲突必须停下说明。
- **隔离**：不同系统账号 = 不同 profile（也可 `--profile alice` / `PCB_PROFILE=alice` 切换）；
  记忆根目录可用 `--home <dir>` 或 `PCB_MEMORY_HOME` 指定。
- **维护**：同类规则自动合并计数；`forget` 只标 `archived`（不硬删）；活跃上限 80 条；`doctor` 体检。
- **自动写入依赖模型执行协议**，脚本无法强制模型在每轮结束时调用 `remember`；网页版/纯 API 无本地脚本，只能人工兜底。

---

## 7. 发布与版本

- **版本号**：SemVer，写在 `SKILL.md` frontmatter 的 `metadata.version` 与 `CHANGELOG.md`。
- **本地打包**：`python scripts/package.py` → `dist/pcb-industrial-design-<版本>.zip`、`.skill`、`SHA256SUMS.txt`
  （打包前自动跑 `repo_check.py`；时间戳使用 `SOURCE_DATE_EPOCH`，默认 2026-01-01，输出可复现）。
- **CI**：`.github/workflows/ci.yml` 在 push / PR 时跑
  `repo_check` + `selftest_gateway` + `selftest_memory` + `selftest_signal` + 打包冒烟，矩阵为 Ubuntu / Windows / macOS × Python 3.8 / 3.12。
- **GitHub Release**：推送 `vX.Y.Z` 标签触发 `release.yml`，校验后把 zip、`.skill`、`SHA256SUMS.txt` 附到 Release。
  上传前请同步更新 `CHANGELOG.md` 与版本号。
- **仓库名**：建议就叫 `pcb-industrial-design`。`repo_check.py` 校验 frontmatter `name` 与仓库目录名一致；
  若仓库必须用其他名字，请在 `ci.yml` / `release.yml` 里先放到 `pcb-industrial-design/` 子目录再运行检查。
- **CI 实测状态**：工作流文件已按 GitHub Actions 语法配置，本地等价命令（三平台矩阵之外）已全部跑通；
  首次 push 后请到 Actions 页面确认三个系统 × 两个 Python 版本的实际结果。

---

## 8. 依据与使用边界

- 每条阈值按 A/B/C/D 分级并登记出处：`references/08-standards-bibliography.md`。
- 文中“本板数字”（579/447/358、127.9 Ω、10 mil 等）是作者项目的实测样例，**换板必须重算**，不能当判定标准。
- 不是一键自动布线器；`lc_gateway.py` 虽可改板，但每一步要 dry-run / 读回 / 重开 / DRC / Gerber 复验。
- 高压、安规、射频、柔性、铝基、大电流板请按 `07-generality.md` 改造并请专业工程师复核；
  默认不覆盖安规认证、SI/PI 场求解与热仿真。
- 载流与阻抗公式为工程近似（HJ 1980 / Wheeler / IPC-2141 / Cohn 各有适用范围），最终以板厂按实际层压与 TDR 测试条复核为准；报告须如实注明所选模型、依据与未验证项。
- `pcb_signal_check.py` 属四道签核闸的 **G2（几何 + 公式预筛）**；`si_engines.py` 提供 **G3-lite**（2D 场解、线性 S21 阶跃/眼高、PDN 与残桩数值预仿真）及外部引擎桥接，两者都**不是** G3 全波 3D 场求解 / IBIS-AMI 合规眼图，也**不是** G4 板厂测试条与 TDR/VNA/EMC 实测；高速由上升时间而非时钟频率判定，缺 RT/叠层/平面/板框数据时输出 `not_applicable`，未闭环不得宣称企业级签核通过（详见 `references/13-enterprise-si-review.md` 与 `14-si-engines.md`）。

---

## 9. 许可证、致谢与协作

- **许可证**：Apache License 2.0，见 [`LICENSE`](LICENSE)。
- **致谢与第三方名称**：见 [`NOTICE.md`](NOTICE.md)（记忆协议参考了 OpenClaw、fockus/skill-memory-bank、
  somestay07/claude-memory-skill、lirrensi/memory-bank 等公开项目的设计思路，未复制代码）。
- **贡献**：见 [`CONTRIBUTING.md`](CONTRIBUTING.md)；提交前请跑本页第 5 节的全部检查。
- **安全**：见 [`SECURITY.md`](SECURITY.md)；漏洞请走私密渠道，勿在公开 Issue 贴 token / 工程 / 个人信息。
- **免责声明**：见 [`DISCLAIMER.md`](DISCLAIMER.md)。使用本技能包即表示知悉：不构成工程签核，
  不对投板结果、良率或商业损失承担责任。
