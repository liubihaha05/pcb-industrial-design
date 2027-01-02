---
name: pcb-industrial-design
description: PCB 工业级设计与评审：元器件布局、电源/差分/回流布线、线宽分级、企业级高速/普通信号线 14 类审查、真实叠层 ps 级电气时延与 lane-to-clock 到达时间（MIPI D0/D2 比 CLK 晚多少 ps）、多导体 2D 场解（有限铜厚/阻焊，差分 Zdiff/Zcommon 与多攻击线 NEXT/FEXT 叠加）、IBIS 解析+ngspice/LTspice 通道瞬态、Touchstone TDR/群时延、G3-lite 通道预仿真与误差带基准、HyperLynx/开源 SI 引擎桥接、DFM 核验与 12 项投板门禁，含按人隔离的个人习惯记忆（pcb_memory）与 pcb_calc / gerber_check / lc_gateway / pcb_audit / pcb_import / pcb_signal_check / si_timing / si_mtl / si_ibis / si_rf / si_baseline / si_engines 脚本。当用户要画板子、布局布线、问线宽/阻抗/铺铜/过孔/丝印/钢网/DFM、高速信号线/串扰/回流/端接/过孔残桩/等长/信号完整性/时序偏斜 ps/HyperLynx/SI-PI 仿真/IBIS/眼图/TDR、检查或评审板子缺陷、投板量产、改板，或提到 PCB、Gerber、DRC、嘉立创EDA/EasyEDA/KiCad/Altium/Cadence/Allegro/IPC-2581 时使用。
compatibility: Python 3.8+；gerber_check.py 需 Pillow（pip install pillow）。v1.8 可选增强（不打包、缺失自动回退）：numpy（多导体场解/S11-IFFT 加速；缺则纯 Python，场解网格≤5）、scikit-rf（Touchstone 读入互校）、ngspice 47（IBIS 桥接批处理，用 ngspice_con -b，可设 NGSPICE_BIN/SI_IBIS_WORKDIR）、LTspice 26+（免费闭源、需自行安装；本包只调用，不捆绑；可设 LTSPICE_BIN）。实时读写改板需本机 EasyEDA Pro 4.1.x 并开启 Run API Gateway 桥接（lc_gateway.py）；Altium Designer / Cadence Allegro / KiCad 通过 IPC-2581 或 CSV 经 pcb_import.py 转统一快照做审计与信号线预筛，不能直接改其工程。离线模式可做计算、记忆、导入审计、场解/IBIS/射频分析与 Gerber 核验。
license: Apache-2.0
metadata:
  version: "1.9.0"
---

# PCB 工业级设计：布局 · 布线 · DFM · 评审

把一块板子从“能点亮”做到“能量产”，靠的是**固定顺序 + 硬阈值 + 证据复验**。
本包以 RV1126BJ 核心板底板（4 层 94×63 mm，110 器件 / 83 网络 / 579 焊盘 / 1164 段走线 / 358 过孔）
从 v20 到 v40 的 20 余轮实战为**样例**：丝印压开窗 25 簇 0.733 mm² → **0 簇**；DRC 0；UNROUTED 0。

> ⚠ 文中的“本板数字”（579/447/358、127.9 Ω、10 mil…）只是**样例**，不是判据。换板：方法照搬，
> 数字全部重算（清单见 `references/07-generality.md` §7）。本技能是“决策逻辑 + 脚本 + 复验闭环”，
> 不是一键自动布线器；每次改动都走 05 的 8 步闭环。

---

## 0. 开工先读记忆 + 路由

**第 0 步（每次必做，1 条命令）**

```bash
python scripts/pcb_memory.py show      # ≤60 条个人习惯（never/must/should）+ 本项目事实
```

- 执行优先级：**A 级安全/DRC 门禁 ＞ 个人 never ＞ must ＞ should ＞ 本技能默认（D 级）**；习惯只能收紧、不能放松安全底线，冲突时停下说明。
- 收尾：用户新增/纠正的偏好 → `pcb_memory.py remember --category … --level … --rule "…" --evidence "…"`（同类自动合并计数）；交付后 `log --entry "…"`。
- 按人隔离：profile = 系统用户名（`--profile` / `PCB_PROFILE` 可切）；记忆在 `~/.pcb-industrial-design/memory/` 与 `./.pcb-memory/`，**不写技能包**（升级不丢）；`forget` 只归档不硬删；细节 `references/10-memory-protocol.md`。

### 路由：用户要什么 → 读哪份

| 用户在说 | 先读 | 产出 |
|---|---|---|
| 画板子 / 重新布局 / 元器件怎么摆 | `references/01-placement.md` | 分区图 + 锚点法顺序 + 判据核对表 |
| 怎么连线 / 布线 / 线宽多宽 / 差分怎么走 | `references/02-routing.md`（+ `scripts/pcb_calc.py`） | 叠层 + 线宽分级 + 布线顺序 + 阻抗核算 |
| **独立做整块 4–6 层板**（自己定叠层/电源树/铺铜/丝印取舍/授权分级） | `references/09-mid-level-autonomy.md` | 叠层表 + 电源树 + 交板前 12 项预检 |
| 记偏好 / 换人用 / 导入导出习惯 / 为什么记这条 | `references/10-memory-protocol.md`（+ `scripts/pcb_memory.py`） | 个人画像 + 项目事实 + 评审日志 |
| 检查板子有没有缺陷 / 能不能投产 / 评审 | `references/03-review-checklist.md`（+ `scripts/gerber_check.py`） | 结论表 + 12 门禁 + 缺陷分级 |
| **企业级高速/普通信号线审查**（不止长度：RT 分级、回流、串扰定量、端接、stub、蛇形、板边、PI、四道签核闸） | `references/13-enterprise-si-review.md`（+ `scripts/pcb_signal_check.py`、`scripts/si_profiles.json`） | 14 类量化判据 + P0/P1/P2 + 依据出处 + 门禁结论 + `not_applicable` 清单 |
| **G3-lite 数值预仿真 / HyperLynx 与开源 SI 引擎桥接**（Z0 场解、插损/眼高、PDN 反谐振、残桩谐振、Touchstone） | `references/14-si-engines.md`（+ `scripts/si_engines.py`、`scripts/selftest_engines.py`） | 具体数字反馈 + 外部引擎探测 + 统一门禁合并；不伪造闭源 API、不替代 G4 实测 |
| **ps 级电气时延 / lane-to-clock 到达时间 / 真实叠层通道仿真**（MIPI D0/D2 比 CLK 晚多少 ps、对内外孔/层别差、Zdiff/插损/眼高；抓嘉立创真实叠层） | `references/15-board-timing-sim.md`（+ `scripts/si_timing.py`、`lc_gateway.py stackup`、`pcb_signal_check.py --stackup --simulate`） | 层 ps/mm + 过孔 ps + lane 到达时间表 + 通道仿真表；超限给 P0（LANE_CLK_SKEW / DIFF_SKEW 电气 ps） |
| 阻抗模型核对 / 开源工具对照 | `references/12-si-detection.md`（+ `scripts/pcb_calc.py compare`） | 多模型交叉核对 + 依据边界 |
| **多导体 2D 场解 / 有限铜厚与阻焊 / 差分对 Zdiff / 多攻击线串扰叠加 / `--mtl`** | `references/16-multiconductor-2d.md`（+ `scripts/si_mtl.py`、`pcb_signal_check.py --simulate --mtl`） | Z0/εeff/Zdiff/Zcommon + NEXT/FEXT 总表 + 误差带；不报“签核通过” |
| **IBIS 驱动 → 通道瞬态 / ngspice 桥接 / Touchstone TDR 与群时延 / 误差带基准 / DRC Free 互校** | `references/17-ibis-ngspice-skrf.md`（+ `scripts/si_ibis.py`、`si_rf.py`、`si_baseline.py`、`si_golden.json`） | 过冲/下冲/振铃/t50/Vih 判据 + TDR 峰/回损/群时延 + 锚点偏差表 + 人工互校步骤 |
| 用 Altium Designer / Cadence Allegro / KiCad 做审计 | `references/11-ad-cadence-adaptation.md`（+ `scripts/pcb_import.py`） | IPC-2581/CSV → 统一快照 → 审计 + Gerber 核验 |
| 丝印压焊盘 / 阻焊 / 钢网 / Gerber / DFM | `references/04-dfm-gerber.md` | Gerber 核验数字 + 工艺确认清单 |
| 要真的动手改（有 EDA / MCP / 脚本 / CLI） | `references/05-eda-automation.md` | 备份→干跑→应用→读回→重开→DRC→Gerber |
| 接入嘉立创真改 / 换板型（2/6/8 层、高压、FPC、大电流） | `references/07-generality.md`（+ `scripts/lc_gateway.py`、`scripts/pcb_audit.py`） | 网关自检 → probe → 审计 → 改 → 重开 → DRC |
| 要报告 / 回复格式 | `references/06-report-templates.md` | 结论先行的报告 |
| 问“这个数字哪来的 / 依据什么标准 / 有没有书” | `references/08-standards-bibliography.md` | 阈值逐条溯源 + A/B/C/D 依据等级 + 已过时规则 |

多件事同时做：**评审(03) → 需要时改(05) → 复验(03) → 交付(04+06)**。

---

## 1. 五条工程铁律（流程纪律；不是电气标准）

> 先划清性质：这五条是**变更管理与复验纪律**（防误改、防误判、防不可逆），不引用任何物理公式；
> 电气数字的依据在 §6 与 `references/08-standards-bibliography.md`（A 标准 / B 板厂能力 / C 应用笔记 / D 经验值）。
> 写报告时：**A 级可当红线；B 级写“需板厂确认”；D 级只能当参考目标，不得写成“不合格”。**

1. **不改原理图**，除非用户明确要求；连接器/座子的封装与引脚定义不动。只改布局、布线、封装库丝印、铺铜。
2. **动手前先备份**（`backup_before_vNN.eprj2`，记录字节数）；回滚只从备份恢复。
3. **无证据不下结论**：每个数字来自当场脚本/实测；未验证、需板厂确认的如实写，禁止“应该没问题”。
4. **DRC=0、UNROUTED=0 只是入场券**：EDA 的 DRC 不检查丝印∩开窗、钢网面积比、去耦距离、热回路、回流路径、串扰定量、
   过孔 stub 与差分对称——这些必须另查（04 / 13 / 14 / 15 / 16 / 17 / gerber_check / pcb_signal_check / si_timing / si_mtl / si_ibis / si_rf / si_baseline / si_engines）。
   **等长全绿 ≠ 信号完整性通过**；**线长差 mm ≠ 到达时间差 ps**（分层 εeff 与过孔每孔约 25 ps 都要算）。
   **场解/IBIS/TDR 都是模型结论**：要写清模型假设与误差带（如 si_mtl 相对闭式解最大偏差 3.86%），不得写成“实测/签核通过”。
5. **只信“重开 + 重灌 + 重新导出 Gerber”**：不信 EDA 缓存、3D 渲染、上一次的报告。

---

## 2. 布局：怎么摆元器件（完整版 `references/01-placement.md`）

- **输入先齐**：网表 + 机械图（板框/安装孔/接口/按键/灯/限高）+ 叠层 + 工艺能力 + 参考设计（有就对齐）。
- **9 类分区**：核心/SoM · 电源入口与保护 · 一级变换(Buck) · 二级(LDO) · 时钟/复位 · 高速接口 · 低速/调试/测试点 · 模拟/音频 · 结构件。
  方位：**电流一边进一边出；高速线短而直；弱信号远离噪声；接口贴边朝外**。
- **锚点法 8 步**：
  ① 锁“不能动”的（连接器/按键/LED/测试点）→ ② 放核心（线最多，高速引脚朝接口）→
  ③ 电源顺电流一条线（输入电容贴 VIN/GND、电感贴 SW）→ ④ 高速口 + ESD 链（座子→ESD→共模/串阻→主控）→
  ⑤ 晶振/复位/去耦贴脚 → ⑥ 其余小件正交成行 → ⑦ 丝印最后放 → ⑧ 打分固化（HPWL + 热回路 + 去耦最大距离；新方案改善 ≥10% 才换）。
- **硬判据**（01 §4）：晶振 ≤5 mm、下方 3 mm 禁走线；Buck 输入电容 ≤2 mm、热回路 ≤20–30 mm²、FB 离 SW ≥3 mm；
  去耦 ≤1.5 mm（大电容 ≤5 mm）、**先过电容再进脚**；ESD ≤2 mm 且在主线之前；测试点 ≥0.8 mm 不开钢网；
  晶振/模拟包地；螺丝头净空 +1 mm、板边 0.5 mm。
- **丝印红线**：距阻焊开窗 ≥0.15 mm、**重叠必须为 0**；字高 0.6–1.0 mm、线宽 ≥0.10 mm；位号不重复不压盘；底层镜像或删除。
- **压开窗两类根因**：封装库丝印过大 → 改封装库（改完必须关重开再导 Gerber）；器件太近 → 移器件 0.1–0.3 mm
  并同步改线、重灌铺铜。查法只信 `gerber_check.py`，不信 3D 视图。
- **中级独立交付**（叠层决策、电源树、差分/铺铜、丝印冲突取舍、交板前 12 项预检、L1/L2/L3 授权）：`references/09-mid-level-autonomy.md`。

---

## 3. 布线：怎么连线（完整版 `references/02-routing.md`）

**先三定**：定叠层（4 层 = Top–GND–PWR–Bottom，高速线正下方是完整地）、
定规则（线-线 4 mil、线-盘 6、盘-盘 6、孔-铜 11.8 mil、过孔 0.30/0.61 mm 全盖油）、
定**线宽分级**：

| 网络 | 1 oz 外层线宽 | 载流（ΔT10℃，`pcb_calc.py`） |
|---|---|---|
| 主输入干路 | 40 mil | 2.42 A |
| 系统 5V / 3V3 | 32 / 24 mil | 2.06 / 1.67 A |
| USB Vbus / 1V8 / 分支 | 20 / 16 / 12–16 mil | 1.46 / 1.25 A |
| 差分对 | 按阻抗固定（本板 10 mil） | — |
| 单端信号 | 8 mil | 0.75 A |
| 焊盘出线短段 | 7.5–10 mil，≤3×线宽 | 0.72 A（全板最细 7.5 mil 仅 5 段） |

**布序 10 步**：电源骨架 → 差分对（同层同宽等距、45° 成对、≤2 次换层且成对换、换层孔 1 mm 内配 GND 回流孔、
不跨分割、对内 skew ≤0.25 mm）→ 时钟/复位（≤5 mm、包地）→ 总线（平行等距）→ 普通信号（45°、正交、3W、换层 ≤2）→
查漏补缺（飞线归零、清 stub）→ 铺铜（内层整层 GND；Top/Bottom 内缩 0.3–0.5 mm；去孤岛；重建铺铜）→
地完整（GND 过孔 50–75%；信号换层孔 1 mm 内有 GND 孔；板边 3–5 mm 缝合）→
过孔统一（≥95%，全盖油；盘内同网才可 VIPPO，异网禁止）→ 保存/关重开/重灌/DRC/Gerber 核验。

**载流与阻抗必须脚本实算**：10 mil→0.89 A、20→1.46、32→2.06、40→2.42 A（`current`）；内层 0.5 oz 约 1/4。
⚠ **载流公式是 IPC-2221（源自 1956 NBS 曲线），现行标准是 IPC-2152（2009）**：2221 只作保守初值，≥3 A 或内层主干要按 IPC-2152 / 板厂工具 / 热仿真复核（见 08 §6）。
本板 MIPI 实算 `w=10, s=9.7, h=8.283, εr=4.4 → 127.9 Ω`（目标 100 Ω）；到 100 Ω 需 w≈15.65 mil，
但 0.5 mm 间距 FPC 放不下 → 报告写“实算 127.9 Ω，受叠层与座子间距硬约束，短线 <12 mm 可用；严格 100 Ω 需改叠层/选型”，
**禁止写“满足 100 Ω”**。

---

## 4. 评审：怎么判断别人的板子有没有缺陷（完整版 `references/03-review-checklist.md`）

**流程**：摸清对象 → DRC/UNROUTED（重开后）→ Gerber 独立几何核验 → 12 项门禁 + 25 条判据 → P0/P1/P2 分级 → 评分与报告。
**三态结论**：`PASS` / `PASS with notes（有遗留，标责任方）` / `FAIL（有 P0）`。

- **12 项门禁**：① 叠层与完整参考面 ② 过孔统一率 ≥95% ③ 全盖油/TP 不开钢网/孔到铜 ④ 阻抗按叠层实算
  ⑤ 差分规则（等宽等距等长、少换层）⑥ 无跨分割 + 换层回流孔 ⑦ 去耦贴脚 ⑧ ESD/晶振 ⑨ 电源完整性
  ⑩ 地完整与缝合 ⑪ DFM（丝印∩开窗=0、开窗/钢网一致、阻焊坝 ≥0.10 mm、面积比 ≥0.66）⑫ 测试性/交付（TP、位号、拼版 Mark、Gerber 齐全、有备份）。
- **DRC 查不出的 15 类**（03 §2）：丝印压开窗、钢网面积比、阻焊坝、盘中孔、无回流孔、死铜、跨分割、差分失配、
  线宽瓶颈、去耦/ESD/热回路距离、晶振下方走线、极性/位号、测试点、拼版 Mark 等。
- **分级**：**P0** 会短路/开路/烧件/装不上/贴不成 → 必须改；**P1** 电性能/可靠性（载流过细、无回流、跨分割、
  去耦远、瓶颈、面积比不足未说明）→ 应改；**P2** 可制造/可维护（Mark、工艺边、测试点、位号、料号）→ 记录。
- **评分 100**：连通与规则 20 + 叠层/地 15 + 电源 15 + 信号 15 + 去耦 10 + DFM 15 + 可测/交付 10；
  ≥90 绿、75–89 黄、60–74 橙、<60 红；**有 P0 直接红**。
- 缺陷写到“位号/板坐标 + 现象 + 根因 + 修法 + 等级”；不能判定的写“需板厂确认”。

---

## 5. 脚本（必须真跑，不许口算）

```bash
# 载流 / 线宽 / 阻抗 / 钢网
python scripts/pcb_calc.py width 1.5 --oz 1 --dT 10
python scripts/pcb_calc.py current 40 --oz 1 --dT 20
python scripts/pcb_calc.py zdiff 10 9.7 8.283 4.4
python scripts/pcb_calc.py zdiff_solve 100 9.7 8.283 4.4
python scripts/pcb_calc.py compare 10 8.283 4.4 --t 1.378 --s 9.7   # HJ1980/Wheeler/IPC-2141 交叉核对
python scripts/pcb_calc.py stripline 6 16 3.66 --t 1.378 --target 50 # 对称带状线
python scripts/pcb_calc.py area 0.30 0.30 --t 0.12
# Gerber 独立核验（需 Pillow；EasyEDA/KiCad/Altium/Allegro 导出均可）
python scripts/gerber_check.py <gerber目录> --scale 50 --json check.json
# 嘉立创 EDA 网关（需 EasyEDA Pro 在线 + 已开启桥接）
python scripts/lc_gateway.py status | probe | snapshot | drc
python scripts/pcb_audit.py [snap.json] --json audit.json   # 线宽/瓶颈/过孔统一率/盘中孔/GND 占比
# 企业级信号线审查（14 类、按上升时间分级、接口档案、P0/P1/P2 门禁）
python scripts/pcb_signal_check.py [snap.json] --json si.json
python scripts/pcb_signal_check.py snap.json --profile mipi_csi --rise-time-ns 0.5 \
  --stackup stackup.json --outline outline.json --splits splits.json --json si.json
python scripts/pcb_signal_check.py snap.json --clock-mhz 100   # 无 RT 时按 RT≈0.1/fclock 推导
python scripts/pcb_signal_check.py snap.json --profile mipi_csi --s2p channel.s2p \
  --engine-report hl_report.html --json si.json               # G3-lite / 外部引擎桥接合并
# G3-lite 内置数值预仿真（纯标准库；无外部软件也能给具体数字）
python scripts/si_engines.py detect                           # 只读探测 HyperLynx / 开源引擎
python scripts/si_engines.py channel --w-mm 0.254 --h-mm 0.2103 --er 4.4 --length-mm 100 \
  --rt-ns 0.1 --bit-rate-gbps 10 --target-z0 50               # 2D 场解 Z0 + 插损/回损/眼高
python scripts/si_engines.py pdn --caps caps.json --delta-v 0.05 --delta-i 2.0
python scripts/si_engines.py via --stub-mm 1.2 --rt-ns 0.1 --bit-rate-gbps 10
python scripts/si_engines.py touchstone channel.s2p --bit-rate-gbps 10 --max-loss-db 2.2
python scripts/si_engines.py bridge hl_report.html --engine hyperlynx
python scripts/selftest_engines.py                            # 数值引擎与桥接自测 35 项（临时目录）
# 真实叠层 ps 级时延 + 通道仿真（先抓叠层；再 --stackup --simulate）
python scripts/lc_gateway.py stackup stackup.json            # EDA getStackup → 层厚/εr/铜厚/参考层（mil）
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --json si.json
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --mtl --json si.json  # v1.8 场解 Zdiff+多攻击线串扰
python scripts/selftest_timing.py                             # 叠层归一化/过孔/lane 到达时间/通道自测 66 项（临时目录）
# v1.8 多导体 2D 场解 / IBIS+ngspice / Touchstone TDR / 误差带基准
python scripts/si_mtl.py single --w-mm 0.254 --h-mm 0.2103 --er 4.4 --t-mm 0.035 --mask-mm 0.02
python scripts/si_mtl.py pair --w-mm 0.254 --gap-mm 0.254 --h-mm 0.2103 --er 4.4 --length-mm 50 --rt-ps 100
python scripts/si_mtl.py xtalk --widths 0.254,0.254,0.254 --gaps 0.254,0.254 --victim 1 --h-mm 0.2103 --er 4.4 --length-mm 50 --rt-ps 100
python scripts/si_ibis.py detect | parse drv.ibs | sim drv.ibs --z0 50 --td-ps 500 --c-load-pf 2 --engine auto
python scripts/si_ibis.py sim drv.ibs --z0 50 --td-ps 500 --c-load-pf 2 --engine ltspice   # v1.9 第三引擎（-b 批处理 + raw 解析）
python scripts/si_rf.py detect | s2p channel.s2p --bit-rate-gbps 5 --json rf.json
python scripts/si_baseline.py check                          # 误差带基准：闭式解/恒等式锚点 6 个
python scripts/selftest_v18.py                               # v1.8+ 新增模块自测 54 项（ngspice/LTspice 缺失时对应项 SKIP）
python scripts/lc_gateway.py cycle <pcb_uuid>               # 保存→关闭→重开（之后 DRC 才可信）
python scripts/lc_gateway.py gerber <zip> <解压目录>
python scripts/selftest_gateway.py                          # 假网关 40 项自测（不需 EDA；含失败返回、离线 CLI 与输入校验）
# AD / Cadence / KiCad：IPC-2581（AD 常见 .cvg）或 CSV → 统一快照
python scripts/pcb_import.py --from ipc2581 <board.cvg> -o snap.json --unit mm
python scripts/pcb_import.py --from csv ./csv_dir -o snap.json --unit mm
python scripts/selftest_signal.py                           # 导入+企业级信号审查+阻抗公式自测 69 项（临时目录）
# 个人习惯记忆（纯标准库，按人隔离）：开工读 show；结束 remember / log
python scripts/pcb_memory.py show | remember --category routing --level never --rule "…" --evidence "…"
python scripts/pcb_memory.py project set board=… layers=4 | log --entry "…" | doctor | export/import
python scripts/selftest_memory.py                           # 记忆系统 37 项自测（临时目录，不碰真实画像）
```

判读：**丝印∩开窗必须 0 簇**；`仅铜 flash` 差 = 盖油过孔数；**阻焊开窗**“多出 / 过小（比焊盘小 >0.012 mm）/ 超大（比焊盘大 >0.40 mm）”必须为 0；**钢网开孔**只判“多出（不在任何焊盘内/越出焊盘）”和“过大（比焊盘大 >0.05 mm）”，**1:1、内缩、散热盘网格/分割开孔（整孔落在焊盘 bbox 内，计入“焊盘内分割”）均属正常，不判缺陷**；钻孔统计与设计一致。
**v40 实测基线（样例）**：GTO∩GTS 0；GTP 447/447；GTS 579/579；钻孔 PTH 390（器件孔 32 + 过孔 358）/ NPTH 20。

---

## 6. 硬阈值速查卡（带依据等级：A 标准 / B 板厂能力 / C 应用笔记 / D 经验值）

> 逐条出处、书籍与“哪些已过时”见 `references/08-standards-bibliography.md` §5–6。

| 项 | 阈值 | 依据（级） |
|---|---|---|
| 线宽 | 信号 8 mil；7.5 mil 仅出线短段；电源按 02 §1.3 / `pcb_calc.py width` | 默认值（B/D）；载流为 IPC-2221 保守初值（A 旧） |
| 间距 | 线-线 4 mil、线-盘 6 mil、盘-盘 6 mil、孔-铜 11.8 mil、铜-板边 ≥0.3 mm | 项目规则（D）；板边 0.25 mm 源自 IPC-2221（A） |
| 过孔 | 0.30/0.61 mm 统一 ≥95%；全盖油；盘内同网→VIPPO（IPC-4761 VII），异网禁止 | 常规能力（B）+ IPC-4761（A） |
| 去耦 | 小封装 ≤1.5 mm；大电容 ≤5 mm；GND 孔 ≤1 mm；先过电容再进脚 | TI 数据手册 <0.1 inch（C）；1.5 mm 为收紧经验（D）；**回路/过孔位置比距离关键** |
| 晶振 | ≤5 mm；下方/3 mm 内禁走线；包地 + ≥2 地孔 | ST AN2867（C/D，无统一 mm 数） |
| ESD | 焊盘 ≤2 mm；主线之前；无 stub；地孔 ≤1 mm | 应用笔记精神（C）；2 mm 为经验（D） |
| Buck | 输入电容 ≤2 mm；热回路 ≤20–30 mm²；FB 远离 SW ≥3 mm；电感离晶振 ≥3–5 mm | TI AN-1149“最小化热回路”（C）；面积数值为经验（D） |
| 地 | GND 孔占比 50–75%；换层孔 1 mm 内 GND 孔；地焊盘 1.5 mm 内孔；板边缝合 ≤5 mm | **本项目实测指标（D），非行业标准**；其他为 Ott/工程实践（D） |
| 差分 | 对内 skew 按接口档案（MIPI/USB2/HDMI **2 mil**、PCIe 2.5–5 mil、USB3 ≤5 mil）；0.25 mm 只是底线；换层 ≤2–4 且成对；不跨分割；对间 ≥3W–5W | 接口档案 `scripts/si_profiles.json`（A/C）；详见 13 §6 |
| 丝印 | 距开窗 ≥0.15 mm（推荐 0.25）；字高 0.6–1.0 mm；线宽 ≥0.10 mm；∩开窗 = 0 | 板厂工艺规范（B），非 IPC 强制 |
| 阻焊 | 开窗 = 焊盘 + 2×0.025–0.05 mm；坝 ≥0.10 mm（黑/白 ≥0.13）；过孔全盖油 | IPC-7351（A，推荐 0.05–0.075）+ LDI 板厂（B）；坝为板厂（B） |
| 钢网 | 面积比 ≥0.66、宽厚比 ≥1.5（电铸镍可 ~0.57）；不足只减薄/电铸/改 1:1，内缩更差；TP 不开钢网 | **IPC-7525C（A）** |
| 拼版 | 工艺边 ≥5 mm；Mark 3 个（Φ1.0 铜 + 1.5 开窗）；定位孔 2 个 | 贴片厂惯例（B/C） |
| 企业级信号审查 | **按 RT 而非时钟判高速**：TD<20%·RT 免端接；无端接上限≈25.4×RT(ns) mm；NEXT<5% 需 s>2W（微带 3W≈1%）；回流孔按档案 ≤0.5–1 mm（MIPI ≤30 mil）；stub ≤15/10/8 mil；走线距板边 ≥5W；拐角 C≈2w fF 与 RT 比较；锐角禁止 | Bogatin 第三版 §8.9/8.16/7.14、附录 A 102 条 / B 100 条；AMD UG583、TI SPRAAR7/SLAAE45、PCI-SIG CEM、华为/全志/瑞萨指南（A/C/D），详见 13 |
| 电气时延与 lane skew | 层时延 = √εeff/c（微带/带状线按叠层实算，本板 6.03/7.02 ps/mm）；过孔 = 孔桶 + 焊盘电容加载（1.59 mm 板约 25.7 ps/孔）；MIPI lane-to-clock / data-data ≤0.075 UI（1.5 Gbps=50 ps、1.0=75、2.5=30 ps）；对内 P/N ±2 ps | AMD UG863 Table 1/2（A/C）；Johnson & Graham 过孔电容（C）；Hammerstad-Jensen / Cohn（A）；见 15 |
| 阻抗模型 | 微带以 HJ 1980 为基准，IPC-2141 仅 0.1<w/h<2.0；差分两种耦合式须写明选择；2D 场解零厚度偏差约 3% | Hammerstad–Jensen 1980 / Ahn 2012 / IPC-2141A（A），见 12、14 §4、15 §3 |
| G3-lite 与外部引擎 | Z0 2D 场解、频变插损/回损/眼高估算、PDN 目标阻抗 `Ztarget=ΔV/ΔI` 与反谐振、残桩 `f_res=c/(4L√εr)`；HyperLynx / 开源引擎只做 Touchstone/报告桥接，不声称内置 | Bogatin §8/§10/§11；Siemens 官方自动化文档；SI/PI 开源项目 README（A/C），见 14 |
| 多导体 2D 场解（v1.8） | 有限铜厚/阻焊/多层介质的 2D 准静态场解：微带 Zdiff≈100Ω 示例 101.6Ω（bare, auto）、加 20µm 阻焊 94.9Ω；带状线 εeff=εr 且 FEXT_sat=0（恒等式）；相对 HJ/Cohn 闭式最大偏差 3.86%；场解为 C 级参照模型，不是签核 | Hammerstad-Jensen 1980 / Cohn 1956（C）；Bogatin 第三版 §11、附录 B.74-84；恒等式 A/C；见 16 |
| 多攻击线串扰（v1.8，`--mtl`） | NEXT_sat=¼(kC+kL)、FEXT_sat=¼\|kL−kC\|，短线上乘 fac=min(1, 2TD/tr)；多攻击线为弱耦合线性最坏叠加（非功率和）；5% 为 D 级参考阈值，无 RT 时只取饱和上限且只 P2 | Bogatin §11/附录 B.84（D 参考）；接口档案 `xtalk_next_max_pct` 可覆盖；见 16 |
| IBIS 等效 + ngspice/LTspice（v1.8/v1.9） | Ron 由 [Pulldown]/[Pullup] 在 Vcc/2 取 \|V/I\|；RT 由 [Ramp] dV/dt；C_comp/C_pkg/Pin C 无后缀默认 pF；过冲>20% P2、振铃≥3 次 P2、直流高电平<Vih P1；三引擎同网表对照：Vmax 3.44/3.47/3.46 V、t50 689.1/709.1/709.2 ps（内置/ngspice/LTspice）；线性化等效非逐点非线性，未跑 IBIS-AMI；LTspice 免费但闭源（不是开源），只调用本机安装 | IBIS 规范（A）；Bogatin §10–11；见 17 |
| Touchstone/TDR（v1.8） | 群时延 = −dφ21/dω；TDR 由 S11 半汉宁窗 + 补零 IFFT → 阶跃 ρ → Z(t)=Z0(1+ρ)/(1−ρ)；仅 S11 单端口径，界面定位需实测 TDR | Bogatin §8/§11；scikit-rf 文档（C）；见 17 |
| 判定 | DRC=0、UNROUTED=0、∩开窗=0、开窗/钢网全匹配、信号审查 P0=0 且 P1 有处置；仿真/实测四道闸闭环 | 流程（本技能）；`not_applicable` 未闭环不得宣称企业级签核通过，见 13 §8 |

---

## 7. AI 最容易犯的 19 个错

1. 电源线和信号线同宽（或全板一个宽度）→ 必须分级。
2. 报告写“满足 100 Ω”但没算/实算 127.9 Ω → 只写脚本输出，偏差说明约束。
3. 说“丝印检查过没问题”但只看 3D 渲染 → 必须 `gerber_check` 栅格。
4. 改完就 DRC → 必须保存→关→重开→重建铺铜→重算飞线→DRC。
5. 按 ticket/序号找对象 → 保存后重编号；按内容/几何匹配。
6. 移了器件不改相连走线端点 → 悬空；改完必须查飞线/DRC。
7. y 轴方向搞反（板 y 向下 vs EDA y 向上）→ 先画 bbox 验符号。
8. 为降 HPWL 把已验证的布局拆散 → 风险大于收益，不拆。
9. 把“未验证/需板厂确认”写成“通过” → 报告失真；要写责任方。
10. 擅自改原理图/座子定义 → 红线；只能改布局/布线/封装库丝印/铺铜。
11. 把经验值（D 级）写成“不符合标准” → 报告要带依据等级（08）；把 IPC-2221 载流公式当现行标准 → 现行是 IPC-2152，2221 只作保守初值。
12. 不读、不写个人记忆 → 每次会话重复问用户同一条偏好；或反过来让个人习惯压过安全底线（`pcb_memory.py show` 第 0 步必做，优先级 A 级 > never > must > should > D 级）。
13. **只用“差分等长”代替高速审查** → 漏掉回流断裂、跨分割、串扰定量、端接拓扑、过孔 stub、蛇形自耦合、板边与 PDN；必须用 13 的 14 类判据与四道签核闸。
14. **声称“内嵌了 HyperLynx”或按网上伪 API 写调用，或把未识别的外部报告当成 PASS** → HyperLynx 闭源需许可且无公开 headless 全板 CLI；开源工具亦不可整包塞入（依赖/许可/成熟度）。正确做法是按 14 用 `si_engines.py` 做内置 G3-lite 数值预仿真，并通过 Touchstone / 报告桥接合并外部引擎结果，未识别输出 `not_applicable`。
15. **只用线长 mm 判等长/偏斜，不看电气时延 ps** → 同长度不同层、多 1 个过孔就晚约 25 ps；必须 `lc_gateway.py stackup` 抓真实叠层后 `pcb_signal_check.py --stackup --simulate`，输出 lane-to-clock 到达时间表（如 MIPI D0/D2 相对 CLK）与对内电气 skew；无叠层不得写“时序通过”。
16. **拿零厚度单线模型算差分阻抗/串扰**，或把弱耦合场解的串扰线性叠加说成“功率和/PASS” → 差分对必须成对求解（Zdiff=2·Zodd）；串扰必须按受害线汇总攻击线并写明弱耦合、饱和因子、5% 是 D 级参考；无上升时间只报饱和上限且只 P2；对内互补线不计对外串扰（`--mtl` 已处理）。见 16。
17. **把 IBIS 线性化等效或 TDR 曲线当成签核/实测**，或声称“已内嵌 HyperLynx/Sigrity 全部功能” → si_ibis 只做 Thevenin 等效 + 无损线（ngspice 版含封装 L），不过冲/振铃/VIH 只是 G3-lite 预判；si_rf 的 TDR 来自 S11 加窗 IFFT，受带宽/窗口影响；误差带只校准模型偏差（si_baseline 6 锚点最大 3.86%）。见 17。
18. **把可选依赖当作必装、或把未装工具的结果编出来** → numpy/scikit-rf/ngspice/LTspice 都是可选：缺 numpy 走纯 Python（场解网格≤5），缺 skrf 走内置 Touchstone 解析与纯 Python FFT，缺 ngspice/LTspice 用内置行波法并如实标 engine；HyperLynx DRC Free Edition 需用户自行安装后按 17 步骤互校，脚本只列步骤不伪造输出。
19. **把 LTspice 当开源软件去打包/反编译，或把三引擎一致说成签核通过** → LTspice 是 ADI 的免费闭源软件（许可证禁止再分发），只能调用用户本机已安装的副本（`LTspice.exe -b`），不得塞进 zip；三个引擎算的是同一份线性化等效网表，结果一致只证明“等效电路在三个求解器里一致”，不证明 IBIS 行为级正确，更不能替代 HyperLynx/Sigrity 签核。

---

## 8. 交付格式（默认）

- 对话回复：**先结论表**（PASS/FAIL + 关键数字）→ 改了/发现了什么（≤5 行）→ 待确认（带责任方）→ 文件路径；控制在 50 行内。
- 文件：报告 `.md` 放项目内（如 `analysis/route_tools/PCB2_vNN_*报告.md`），Gerber zip 放桌面/交付目录，脚本放 `scripts/`。
- 每个版本号递增，报告写清“改动前基线 → 改动后数字”；写明“未改原理图”。
- 长任务结束追加工作日志（`.workbuddy/memory/YYYY-MM-DD.md`），只记“改了什么 + 教训 + 文件路径”。
- 交付后写记忆：新偏好 → `pcb_memory.py remember`；本轮摘要 → `pcb_memory.py log`；换人/换机 → `export` / `import`。

---

## 9. 接入真改（嘉立创网关）/ AD·Cadence 审计导入

**前提**：嘉立创 EDA 专业版顶部菜单 **`Run API Gateway` → `开启桥接...`**（用户手动点一次；`设置...` 可看端口/令牌），
打开工程并停在 PCB 页；`python scripts/lc_gateway.py status` 应显示 `gateway ONLINE`。
若显示 `OFFLINE`：让用户重开桥接（配置在 `%LOCALAPPDATA%/easyeda-gateway/`），不要硬调。
**离线自证**：`python scripts/selftest_gateway.py`（本地假网关 40 项），确认“脚本本身没坏”；它**不能**代替真 EDA 验证——
真机首次连上先跑 `probe` 核对字段名。
**自动识别 DRC**：`python scripts/lc_gateway.py drc`（`eda_check run_drc` + `get_unrouted`），只在 `cycle`（保存→关→重开）之后采信。
**板级 SI（ps 级）**：`lc_gateway.py snapshot snap.json` + `lc_gateway.py stackup stackup.json` → `pcb_signal_check.py snap.json --stackup stackup.json --simulate --json si.json`（lane 到达时间/对内电气偏斜/通道预仿真）；加 `--mtl` 改用多导体 2D 场解 Zdiff 并对近平行候选线做多攻击线 NEXT/FEXT 定量（约 1–2 s/板）。
若面板显示“未连接”但桥接程序没在跑：重启本机桥接服务（如 `node ~/.workbuddy/easyeda-gateway/bridge.mjs` 或同目录 `start-gateway.bat`），再在 EDA 面板点一次“开启桥接”；`status` 显示 `gateway ONLINE` 才继续。

```
① python scripts/lc_gateway.py probe                # 版本字段核对（换过 EDA 版本必做）
② python scripts/pcb_audit.py --json audit_vN.json  # 改前基线：线宽/瓶颈/过孔/盘中孔
③ 备份工程：cp <工程.eprj2> backup_before_vNN.eprj2（记录字节数）
④ 按 05 §5 配方写 vNN_xxx.py（默认 dry-run，打印命中数；--apply 才写）
⑤ python scripts/lc_gateway.py cycle <pcb_uuid>     # 保存→关闭→重开（等加载）
⑥ python scripts/lc_gateway.py drc                  # 必须 TOTAL 0 / UNROUTED 0（重开后）
⑦ python scripts/lc_gateway.py gerber <桌面>/vNN_gerber.zip <解压目录>
   python scripts/gerber_check.py <解压目录> --scale 50 --json vNN_check.json
```

**能 / 不能（必须如实告诉用户）**：
- 能：读全板对象、量指标、移器件+改线端、改线宽、改封装库丝印、重灌铺铜、保存重开 DRC、导 Gerber 核验（经 `lc_gateway.py` / `eda.*`）。
- 不能：一键自动布线到“老师傅水平”（需按 01/02 迭代复验）；不能替代 SI/EMC/安规认证；无网关时不能改工程。
- 换板型、叠层、铜厚、电压等级先读 `references/07-generality.md`，不照抄本板数字。

**Altium Designer / Cadence Allegro｜KiCad（审计与核验，不直接改工程）**：
从 EDA 导出 IPC-2581（AD：`File > Fabrication Outputs > IPC-2581`，常见 `.cvg`）或 4 类 CSV，
用 `pcb_import.py --from ipc2581 <file> -o snap.json --unit mm` 转统一快照，再跑
`pcb_audit.py` + `pcb_signal_check.py` + `gerber_check.py`。首次必核单位与图元数量（11 §4）；
缺叠层/平面/板框的判据输出 `not_applicable`，不臆造。详见 `references/11-ad-cadence-adaptation.md`。
