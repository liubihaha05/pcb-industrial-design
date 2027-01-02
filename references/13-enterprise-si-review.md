# 13 · 企业级信号线审查机制（v1.5.0；v1.7.0 增补 ps 级真实叠层时延）

> 本手册把「只看差分长度/阻抗」的初级审查升级为**企业级信号线审查**：以信号上升时间定量分级，
> 以 Bogatin 第三版（附录 A 102 条设计规则、附录 B 100 条经验法则）为物理基础，
> 叠加 IPC / JEDEC / PCI-SIG / USB-IF 与 AMD、TI、Intel、华为、全志、瑞萨、立创等原厂指南，
> 并明确每项的依据等级（A 标准 / B 板厂 / C 原厂应用笔记 / D 经验）、脚本可判性与必须仿真签核的边界。
>
> **核心纪律**：没有当场命令输出就不下结论；缺数据写 `not_applicable`，绝不臆造“合格”；
> DRC=0 且等长全绿不等于信号完整性通过（Cadence 官方评审观点、pcbbar 论坛实证案例）。

---

## 目录

1. [为什么只查长度不严谨](#1-为什么只查长度不严谨)
2. [高速判据：看上升时间，不看时钟频率](#2-高速判据看上升时间不看时钟频率)
3. [14 类审查维度与量化判据](#3-14-类审查维度与量化判据)
4. [Bogatin 附录 A 102 条 → 本技能落地映射](#4-bogatin-附录-a-102-条--本技能落地映射)
5. [Bogatin 附录 B 经验公式 → 脚本实装清单](#5-bogatin-附录-b-经验公式--脚本实装清单)
6. [接口专项规范表（含来源冲突处理）](#6-接口专项规范表含来源冲突处理)
7. [普通（低速）信号线审查规则](#7-普通低速信号线审查规则)
8. [企业级四道签核闸与证据链](#8-企业级四道签核闸与证据链)
9. [论坛 / 视频 / 开源生态调研摘录](#9-论坛--视频--开源生态调研摘录)
10. [常见误区与纠错](#10-常见误区与纠错)
11. [脚本实操：输入、命令与判读](#11-脚本实操输入命令与判读)

---

## 1. 为什么只查长度不严谨

| 失效机理 | 为什么等长也救不了 | 权威出处 |
|---|---|---|
| 回流路径断裂 | 高速电流沿信号正下方参考面返回；跨分割/换层无回流孔使环路电感骤增、阻抗突变、共模转换、EMI 上升，长度完全相等仍会塌眼图 | Bogatin 第三版 §7.13/7.14、附录 A.11/A.36；TI SPRAAR7 §2.4；pcbbar 论坛《高速接口走线都等长了，为什么眼图还是会塌？》 |
| 串扰超限 | 等长常把线挤在一起；50 Ω 微带间距 = 线宽时 NEXT≈5%、FEXT≈4%×TD/RT，远超噪声预算 | Bogatin 附录 B.74–84；NISTIR 5015 |
| 阻抗不连续 | 线宽突变、过孔捕获焊盘/反焊盘、连接器焊盘、AC 耦合电容、直角拐角都会反射；DRC 只验几何间距 | Bogatin §8.8/8.16/附录 A.12/16；Cadence《为什么基于规则的 SI 检查会漏掉 EMC 问题》 |
| 过孔残桩 | 通孔未用段形成 stub，在四分之一波长处谐振；25 Gbps 以上常需控制到 8 mil 内 | TI SLAAE45；Intel UG-20298；EEVblog 论坛实测讨论 |
| 介质与玻纤效应 | 玻纤 (εr≈6) 与环氧 (εr≈3) 导致同长度不同延时；板材 Df 决定长通道衰减与上升边退化 | TI SPRAAR7 §2.1；Bogatin 附录 B.64–69 |
| 拓扑与端接 | 点到点未端接、T 分支长桩、Fly-by 端接位置错误，反射与振铃由 TD/RT 决定 | Bogatin §8.9/8.10、附录 A.5–8；TI SPRAD66A |
| 电源完整性 | 假定理想 PDN 会漏掉 SSN、地弹与轨道塌陷；纹波吃掉的时序裕量不体现在长度表 | Bogatin §13.3/13.4；Cadence SI/PI 协同分析 |

**结论**：企业级审查至少是「几何规则 + 频域 S 参数 + 时域眼图/抖动 + PDN 阻抗」四道闸并用；
本技能脚本负责**第一道闸的量化预筛与证据组织**，不冒充场求解与实测签核。

---

## 2. 高速判据：看上升时间，不看时钟频率

Bogatin 第三版 §8.9、附录 B.1/3/4/30/32/67–69 与 IPC-2251 的共同结论：**“高速”由边沿速度和电气长度定义，不是时钟频率**。

| 量 | 公式（FR-4，v≈6 in/ns≈152.4 mm/ns） | 出处 |
|---|---|---|
| 未知上升边时的估算 | `RT ≈ 0.1 / fclk`；即 `RT(ns) ≈ 100 / fclk(MHz)` | 附录 B.1 |
| 信号带宽 | `BW = 0.35 / RT`；未知 RT 时 `BW ≈ 5 × fclk` | 附录 B.3/4 |
| 前沿空间延伸 | `L_front = RT × 152.4 mm` | 附录 B.32 |
| 传播时延 | `TD ≈ 6.693 ps/mm`（≈170 ps/in） | 附录 B.31 |
| 无端接最大长度 | `TD < 20%·RT` 可忽略振铃；`Len_max(in) ≈ RT(ns)` → `Len_max(mm) ≈ 25.4 × RT(ns)` | §8.9 式 8.13、附录 B.47 |
| 近端串扰饱和长度 | `L_sat = 0.5 × L_front`；超过饱和长度再缩短耦合线**不降低 NEXT** | §10.20 第 6 条、附录 B.72 |
| FR4 互连带宽上限 | `BW ≈ 30 GHz / Len(in)`；最短可传上升边 `RT_min ≈ 10 ps/in × Len(in)` | 附录 B.67/68 |
| 损耗退化显著条件 | `Len(in) > 50 × RT(ns)`；此时必须计入有损线效应 | 附录 B.69 |

**算例**：100 MHz 时钟、RT=1 ns → BW=350 MHz、前沿=152.4 mm、无端接上限=25.4 mm、NEXT 饱和长度=76.2 mm。
若 RT=500 ps（某些 MCU/FPGA 默认驱动强度），无端接上限骤降到 12.7 mm——**同一块板，慢驱动安全、快驱动就必须端接**。

`pcb_signal_check.py --rise-time-ns 0.5` 或 `--clock-mhz 100` 会自动输出上述时序预算并据此判定端接需求。

---

## 3. 14 类审查维度与量化判据

脚本输出 `findings` 统一为 `P0`（必须整改，BLOCK）/ `P1`（需仿真或原厂确认，CONDITIONAL）/ `P2`（建议优化）；
每条带 `basis`（A/B/C/D）、`source`（可追溯出处）与 `action`（整改动作）。

| # | 维度 | 量化判据（默认/档案） | 等级 | 出处 | 脚本可判 |
|---|---|---|---|---|---|
| 1 | 阻抗与叠层 | 单端 50 Ω / 差分按接口；公差常规 ±10%，高速串行 ±7%~±5%；2D 场求解器 + 板厂叠层确认，阻焊/铜厚计入 | A/C | IPC-2141A、Bogatin 附录 A.4、AMD UG583、Intel UG-20298 | 部分（需叠层） |
| 2 | 拓扑与端接 | 点到点源端串联端接 `Rsrc+Rout=Z0`；端接电阻靠近封装焊盘；多点总线所有节点端接；`TD>20%·RT` 必须端接；桩线时延 <20%·RT | A/C | Bogatin §8.9/8.10、附录 A.5–8、A.14/15 | 部分（缺原理图/BOM 时 not_applicable） |
| 3 | 回流与跨分割 | 每个信号下方连续参考面且宽度 ≥3W；禁止跨分割；同电位平面换层在信号过孔旁加缝合过孔；异电位平面加低 ESL 缝合电容（100 pF–1 nF）；高速优先 GND 参考 | A/C | Bogatin §7.14、附录 A.2/3/10/11/36/55/57；TI SPRAAR7/SPRACP4A | 有分割线时 P0；缺平面数据 not_applicable |
| 4 | 串扰定量 | 50 Ω 总线 NEXT<5% 需 s>2W；微带 s=W/2W/3W → NEXT 5%/2%/1%，FEXT 4%/2%/1.5%×TD/RT；带状线 6%/2%/0.5%、FEXT≈0；敏感线 5W，射频 10W | A/C | Bogatin 附录 B.74–89、§10.19；IPC 3W；TI SPRAAR7 5W | ✅ 按层类型与 s/W 插值 |
| 5 | 差分对称与偏斜 | 对内按接口 skew（MIPI/USB/HDMI/PCIe 见 §6）；等距 > 等长；P/N 同宽同层同过孔数；间距变化处调线宽保 Zdiff；不在差分对内走线；**MIPI 等源同步 lane 还须 lane-to-clock ≤0.075 UI（v1.7.0：按真实叠层 εeff 与过孔 ps 算，见 15）** | A/C | AMD UG583 Table 1、AMD UG863 Table 1/2、TI SPRAAR7 §3.3、Bogatin 附录 A.18–25 | ✅ 对内 ps；lane-to-clock（需真实叠层） |
| 6 | 过孔与残桩 | 高速换层过孔 ≤2–4（按接口）；残桩 ≤15 mil（通用/TI）、≤10 mil（PCIe Gen5）、≤8 mil（DDR5）；旁配 1–2 个 GND 回流孔（0.5–1 mm，MIPI ≤30 mil）；捕获焊盘小、反焊盘大、反焊盘不交叠 | A/C | TI SLAAE45、Intel UG-20298、华为 Atlas、Bogatin 附录 A.16/31/54 | ✅（回流孔/数量/对称）；stub 需叠层 |
| 7 | 拐角与容性突变 | 锐角绝对禁止；90° 拐角电容 `Ccorner≈2×w(mil) fF`（50 Ω），可接受条件 `C<0.004×RT(ns) nF`；非均匀区长度 < 前沿空间延伸；>3 GHz 用圆弧 R≥3W | A/C/D | Bogatin §8.16、附录 B.49/51/52；瑞萨 RZ/G2L | ✅ 按 RT 定量分级 |
| 8 | 损耗与材料 | 铜损 `≈36/(w·Z0) dB/in`；FR4 介质损 `≈0.1 dB/in @1 GHz` 线性增长；8 mil 线在 1 GHz 铜损≈介质损；≥10 Gbps 弱耦合更宽线损低 30%；FR4 Df≈0.02、低损耗 <0.005 | A/C | Bogatin 附录 B.62–69、§11.19；Intel UG-20298 | not_applicable（需叠层与 Df） |
| 9 | 蛇形等长 | 段间距 ≥3W（≥10 Gbps 5W 或 3W+2H）；振幅逐步递增；靠失配端补偿；优先共面蛇形；按**电时延**而非几何长度（微带/带状线速度不同） | C/D | Bogatin 附录 A.21、TI SPRAAR7 §2.3、Altium 等长指南、pcbbar 论坛 | ✅ 自耦合检出 |
| 10 | 支线 stub | 桩线时延 <20%·RT；DDR Fly-by/T 分支按原厂端接；残留分支全部清除 | A/C | Bogatin 附录 A.7、全志 PCB CheckLists 基本要求 #5 | ✅ 分支几何检出 |
| 11 | 板边与 EMC | 所有走线距板边 ≥5W；电源平面内缩 20H 并边缘缝合孔；高速器件远离 I/O；ESD/TVS 距接口 ≤500 mil；外部电缆加共模扼流 | A/C | Bogatin 附录 A.81/83/87/93–96、全志 A733 #33、EEVblog EMI 讨论 | ✅ 板边；ESD 需器件位置 |
| 12 | 时序与等长分组 | 按协议分组（DDR 字节内 DQ-DQS、CA 组；并行总线同组同层）；等长是**到达时间**匹配，需计入层速差（外层≈6.0 vs 内层≈7.0 ps/mm）与过孔（≈25.7 ps/孔）；lane-to-clock ≤0.075 UI；≥10 Gbps 玻纤斜走 10°–35° | A/C | JEDEC JESD79-5、TI SPRAAR7 §2.1、AMD UG863、Bogatin 附录 B.95–100 | 部分（差分对 ps 可判；lane 组需真实叠层；总线组需规则表） |
| 13 | 电源完整性 PI | `Ztarget = ΔV_allow / ΔI_transient`；纹波常 ≤5%（高速 ≤3%）；全频段 DC–带宽低于 Ztarget；去耦距电源引脚 1–2 mm、低 ESL（SMT 回路约 2 nH）；平面对 `33 pH×h(mil)/sq`；FDTIM 抑制并联谐振 | A/C | Bogatin §13.3/13.4/13.14/13.15/13.22、附录 A.58–79、B.24/25；JESD305-R8-RCA | not_applicable（需 ΔI/ΔV） |
| 14 | 签核与实测 | 四道闸：原生 DRC → 规则预筛 → 2D/3D 场求解 + IBIS-AMI 眼图/抖动 + PDN 阻抗 → 板厂阻抗测试条 + TDR/VNA 实测 | A/C | Cadence 评审清单、Intel UG-20298、Bogatin §1.13/12/13 | 仅输出 signoff_gates 清单 |

> **严格性说明**：`--profile` 可指定 `si_profiles.json` 中 12 个档案（11 个接口 + `generic_hs`）或自定义 JSON；
> 未知网络落入 `generic_hs` 并提示补全协议，绝不默认“通过”。
>
> **v1.7.0 补充**：差分对 skew 不再只看线长 mm——`--stackup` 传入真实叠层后，`diff_pair.detail[].skew_ps`
> 改为**电气时延差**（逐层 εeff + 过孔 25.7 ps 模型），并新增 `timing_sim.lane_groups` 的 lane-to-clock 到达时间；
> 判定口径、公式与 RV1126BJ 实测见 `15-board-timing-sim.md`。

---

## 4. Bogatin 附录 A 102 条 → 本技能落地映射

以下为与审查直接相关的关键条款（完整 102 条见用户提供的《信号完整性与电源完整性分析》第三版附录 A，p.656–662）：

**单线网失真最小化（策略：瞬时阻抗恒定）**
- 规则 0：采用所能容许的最长上升边（降边沿是最省成本的 SI 手段）。
- 规则 1/2/4：可控阻抗走线；优先低电压平面作返回平面；用 2D 场求解器并计入阻焊与铜厚。
- 规则 5/6/7/8：点到点源端串联端接；多点总线端接所有节点；桩线时延 <20%·RT；端接电阻靠近封装焊盘。
- 规则 9/14/15：10 fF 电容不影响时不必纠结拐角；RT<1 ns 禁用轴向引脚电阻器；RT<150 ps 需集成/嵌入式端接。
- 规则 10/11/12/13：返回路径宽度 ≥3W；宁可绕行也不跨返回路径突变；避免电气性能变化的走线、非均匀区尽量短。
- 规则 16/31：过孔呈容性，减小捕获焊盘、增大反焊盘；损耗敏感时把信号过孔设计成 50 Ω。
- 规则 27/28/29/32：损耗重要时用尽量宽的线（不小于 5 mil）、弱耦合差分、短线、低 Df 叠层。

**串扰最小化（策略：降低互容与互感）**
- 规则 34：微带/带状线相邻线间距至少 2W（50 Ω 时 NEXT<5%）；关键 3W/5W。
- 规则 36：**若必须跨返回路径间隙，只能用差分对；绝不能让邻近单端信号跨越间隙。**
- 规则 39/40：FEXT 严重且耦合长时用带状线；耦合长度超过饱和长度后缩短长度不改善 NEXT。
- 规则 43/45：隔离度 >−60 dB 用带防护布线的带状线；防护线须沿线过孔短接返回路径。
- 规则 54/55/57：检查反焊盘不交叠；换参考面时用低回路电感电容；同电位平面间就近打缝合过孔。

**轨道塌陷与 EMI 最小化**
- 规则 58/59/72/75/78：电源/地平面紧耦合；去耦焊盘到过孔短而宽；小封装去耦；用频域目标阻抗法（FDTIM）。
- 规则 81：所有走线距板边 ≥5W。规则 87：电源平面内缩、地平面边缘缝合过孔。
- 规则 92/93/94：减少差分不对称；差分连接器/电缆加共模扼流。
- 规则 102：**导致产品交货推迟就是最昂贵的规则**——规则要定量评估收益与代价，不盲目堆砌。

---

## 5. Bogatin 附录 B 经验公式 → 脚本实装清单

| 法则编号 | 内容 | 脚本位置 |
|---|---|---|
| B.1 / B.3 / B.4 | RT≈0.1/fclk；BW=0.35/RT；BW≈5×fclk | `timing_budget()` |
| B.30 / B.31 / B.32 | v≈6 in/ns；TD≈170 ps/in；前沿空间延伸=RT×6 in/ns | `FR4_V_MM_PER_NS`, `PS_PER_MM` |
| B.49 / B.51 / B.52 | 非均匀区长度 <RT 空间延伸；突变 C<0.004×RT(ns) nF；50Ω 拐角≈2w fF | `detect_corners()` |
| B.62–B.69 | 铜损/介质损/FR4 带宽与最短上升边/损耗显著判据 | `timing_budget()` 损耗提示 |
| B.72 / B.74–B.84 | NEXT 饱和长度；微带/带状线 NEXT/FEXT 表；50Ω 总线 NEXT<5% 需 s>2W | `estimate_crosstalk()` |
| B.85–B.87 | 2W 间距时 100% 串扰来自相邻两条线；1W 时 95% 来自每边各两条 | 审查解读 |
| B.88 / B.89 | 防护布线使微带串扰减约 50%、带状线降至 10% | 整改建议 |
| B.93 / B.95 | 无耦合时 Zdiff=2×Z0；紧耦合差分对受单端攻击线共模串扰多 30% | 差分权衡 |

---

## 6. 接口专项规范表（含来源冲突处理）

> 数值来自 `scripts/si_profiles.json`，脚本自动按网络名匹配；**冲突时以控制器原厂 Design Guide + 板厂叠层为准**。

| 接口档案 | 阻抗 | 对内 skew | 长度/过孔 | 回流孔/残桩 | 主要来源 |
|---|---|---|---|---|---|
| `mipi_csi` / `mipi_dsi` | 100±10%（UG583 95±10%） | **对内 2 mil / ±2 ps**；**lane-to-clock ≤0.075 UI**（1.0 Gbps=75 ps、1.5 Gbps=50 ps、2.5 Gbps=30 ps；全志放宽 对内 <10 mil） | ≤6–10 inch；过孔 ≤2–4 | GND 孔 ≤30 mil；stub ≤15 mil | AMD UG583、**AMD UG863 Table 1/2**、华为 Atlas、全志 A733、立创 RK3566 |
| `usb2` | 90±10% | 2 mil（全志 <50 mil） | <6000 mil / <7 inch；过孔 ≤2 | 换层加回流地孔 | 瑞萨 RZ/G2L、华为 Atlas、全志 F102 |
| `usb3` | 90±10% | ≤5–10 mil | 换层 ≤2 | 对间 5W、时钟隔离 ≥50 mil；AC 靠 TX | USB-IF、TI SPRAAR7、Altium/Lee Ritchey |
| `pcie_g4` / `pcie_g5` | 目标 85 Ω；CEM 16/32 GT/s 绝对范围 72.5–97.5 Ω | 扩卡 ≤2.5 mil / 主板 ≤5 mil | 无统一长度，受损耗预算约束 | stub ≤15 mil（Gen5 ≤10 mil，须背钻）；AC 176–265 nF @TX | PCI-SIG CEM 4.0/5.0、TI SLAAE45、Intel UG-20298 |
| `hdmi` | 100±10% | 2 mil；对间 skew ≤25 mil | FR4 <2.5 inch；过孔 ≤2 | 换层加回流地孔；ESD ≤500 mil | 华为 Atlas HDMI 指南、TI SPRAAR7 |
| `ddr4` | 50 Ω±10% 单端 | DQS ≤4 mil；DQ 组 ±3 mm | 按 Fly-by/T 拓扑 | 紧邻完整 VSS 面；禁跨分割 | JEDEC JESD79-4、TI SPRAD66A |
| `ddr5` | DQ/CA 40–45 Ω；DQS/CLK 75–85 Ω（DIMM 样板 68±5%） | DQ-DQS ≤5 mil；CA ±15 ps | 按控制器指南 | stub ≤5–8 mil；VDDQ−VDD≤66 mV | JEDEC JESD79-5 / JESD209-5 / JESD305-R8-RCA |
| `lvds` | 100±10% | 2 mil（全志 1080P <10 mil） | 按原厂 | 连续地参考 | 全志 F102/A733、TI SPRAAR7 |
| `eth_mdi` | 100±10% | ≤50 ps（对内电气；**D 级**，非 IEEE 强制） | 无统一长度，按 PHY 手册 | 变压器区禁跨分割 | PHY 手册 / 经验（D 级） |

**来源冲突示例**：MIPI D-PHY 的 AMD UG583 给 95±10%、≤10 inch、P/N ±2 ps、对间 5W/6W；
华为/立创给 100±10%、≤6 inch、对内 2 mil、对间 skew ≤30/36 mil。脚本默认取严值，并注明须以本项目控制器手册覆盖。
**MIPI ±8 ps 的来历**：UG583 的 ±8 ps 是 FPGA 内部 D-PHY IP 的起始口径；PCB 侧 lane-to-clock / data-data 用 **UG863 的 0.075 UI**（按速率换算 ps），脚本对 `mipi_*` 档案启用 `lane_skew_ui: 0.075`。

---

## 7. 普通（低速）信号线审查规则

低速不等于可以随意拉线：跨分割与回流问题在任何速率下都会影响 EMC，且时钟与开关节点耦合会破坏模拟精度。

| 项 | 规则 | 出处 |
|---|---|---|
| 间距 | 一般 3W；≥500 MHz 建议 5W；敏感模拟 10W；不同电压按 IPC-2221 表 6-1 间距 | IPC-2221、凡亿/论坛汇总 |
| 参考面 | 信号下方尽量连续参考面；两层板避免 Bottom 走线把 GND 切碎；回流孔不可缺 | 全志 PCB CheckLists 基本要求 #4、Bogatin 附录 A.10 |
| 拐角 | 禁止锐角（酸角风险），高速用 45°/圆弧，低速也优先 135° | IPC-2221、瑞萨指南、pcbHunt 工艺案例 |
| 时钟/周期信号 | 与高速差分对间距 ≥3S（无包地）或 ≥50 mil；同组数据参考时钟等长（DVP CSI 500 mil、SDIO 300 mil、SPI Flash 300 mil） | 瑞萨 RZ/G2L、全志 A733 #17/#20/#21/#32 |
| 串阻/端接位置 | eMMC CLK 串阻靠近主控（≤300 mil）；DVP PCLK 对地电容靠近 SoC、串阻靠近模组；时钟线不要为等长走蛇形 | 全志 A733 #18/#29/#32 |
| 反馈/采样 | DC-DC FB 远离电感、LX、大电流跳变区，不与开关节点平行，必要时出 pin 后尽快下孔换层 | 全志 A733 #9 |
| ESD/保护 | TVS/ESD 靠近接口（≤500 mil），回流路径短，并与接口参考面连续 | 全志 A733 #33、Bogatin 附录 A.46 |
| 未用引脚 | 空引脚接返回地，不悬空 | Bogatin 附录 A.52、高频 PCB 设计要点 |

---

## 8. 企业级四道签核闸与证据链

| 闸 | 检查内容 | 通过证据 | 责任方 |
|---|---|---|---|
| G1 原生 DRC / UNROUTED | 线宽/间距/孔径/短路/开路/未布线 | DRC=0、UNROUTED=0 的报告 | EDA 工程师 |
| G2 规则与协议约束预筛 | 本手册 14 类 + `pcb_signal_check.py` + `gerber_check.py` + `pcb_audit.py` | JSON 指标、`gate_decision`、P0 清零、P1 有处置结论 | Layout / AI 辅助 |
| G3 仿真签核 | 2D/3D 场求解 S 参数（SDD21/SDD11/SCD21）、IBIS-AMI 眼图与抖动、PDN 全频阻抗、SSN/地弹；**G3-lite 预仿真**：`si_engines.py` 的 2D 场解 Z0、频变 RLGC/阶跃眼高、PDN 反谐振、残桩谐振；HyperLynx / 开源引擎经 `.s2p` 与报告桥接合并 | 仿真报告 + 通道裕量 + 频域目标阻抗曲线；G3-lite 仅作预筛与具体数字反馈，**不是**合规签核 | SI/PI 工程师（详见 `14-si-engines.md`） |
| G4 板厂与实测 | 叠层/阻抗测试条（IPC-TM-650 2.5.5.7）、TDR、VNA、眼图与误码、EMC 预扫 | 板厂阻抗报告 + 实测波形/照片 | 板厂 / 实验室 |

**证据链顺序**（pcbbar 论坛方法）：最终 Gerber 逐段标参考面 → 列出所有换层过孔、连接器、AC 耦合电容、BGA breakout 等“通道事件点” → TDR/S 参数把异常定位到具体事件点 → 改动后确认 TDR/混模 S 参数/眼图同步改善，才算闭环。

**报告必须如实写明**：接口与速率、上升时间 RT、叠层与 Dk/Df、所选阻抗模型与公差、通道损耗预算分配（整通道 ≠ 裸板）、`not_applicable` 清单、未验证项与剩余裕量。

---

## 9. 论坛 / 视频 / 开源生态调研摘录

**工程论坛（经验与现象，量化值须回归原厂）**
- pcbbar《高速接口走线都等长了，为什么眼图还是会塌？》：等长只解决传播时差；四类回流断点（跨分割、换层无回流孔、连接器/AC 电容/焊盘、地平面被过孔阵列切碎）；先建立证据链再改线。
- EEVblog《High frequency signal passing through PCB via》：过孔电感常被夸大，真正问题是回流换层；同电位用 GND 缝合孔、异电位用旁路电容；残桩谐振与拐角容性；500 MHz 下 30 mil stub 实测回损 20 dB。
- EEVblog《Length matching + impedance matching》：AC 耦合靠近 TX；微带/带状线传播速度不同使等长≠等时延；过孔长度也计入相位匹配。
- **本板实测（2026-12-30，实时网关 + 实时叠层 + HyperLynx 对照）**：MIPI_CSI_RX0 的 D0/D2 相对 CLK 分别晚 **+56.3 / +70.2 ps**（HyperLynx 报 56 / 70 ps）——两者对内 P/N skew 均 <1 ps，但过孔数 2 与内层走线段导致相对时钟超 0.075 UI（50 ps）；FEPHY_RX 对内 P/N 电气时延差 **93.9 ps**（P 2 孔 / N 1 孔），线长口径仅 43.9 ps。说明“只看对内等长”和“只看 mm”都会漏。详见 `15-board-timing-sim.md`。
- Electronics Stack Exchange：同电位平面用就近缝合过孔，异电位用 100–1000 pF 低 ESL 电容；10 层叠层让信号换层保持同一参考面。
- 凡亿/猎板/PCBHunt 中文工程文章：3W/5W、20H、蛇形 4W、过孔残桩 <15 mil、差分过孔 0.5 mm 内 ≥2 地孔、板厂工程审核重点。

**公开视频课程（用于建立团队统一认知，量化值仍以标准/原厂为准）**
- 网易公开课《SI 进阶：高速 PCB 设计》（34 节）：板材 → 走线规划 → Fanout → 过孔（stub、回流 GND 孔、过孔阻抗、非功能焊盘）→ 走线 → 平面（PDN 阻抗、谐振、EMI），每节带 Sigrity/ADS/SIwave/HFSS 仿真实验。
- 凡亿教育《高速 PCB 设计入门到进阶》、Allegro RK3576/RK3588 六层板直播：叠层、NetClass、阻抗线宽、等长、差分、换层回流地孔、LPDDR4 等长。
- Altium 中国 B 站直播回放：RK3588/RK3576/Hi3516 6–8 层板规则设置、DDR 电容分配与等长、HDMI 布线。

**开源工具生态**
- DFM：`mfgs-us/pcb-dfm`（65 项规则、缺数据 `not_applicable`）、`gerbv`、`pcb-cam`、`moonbit-gerberkit`。
- 阻抗与场求解：`ErikBuer/rf-tool`、`wcalc`、`atlc`、`alterpcb-tlinesim`、`kisi`、`gerber2ems` + `openEMS`、`WayriCAD`。
- 设计规则自动化：`kicad-cli`、`2AMLogic/kicad-tools`、`Huaqiu-Electronics/kicad-hqdfm-plugin`。

---

## 10. 常见误区与纠错

1. **“90° 拐角一定致命”**：Bogatin §8.16 实测表明 90° 拐角本质是额外铜宽带来的容性突变（50 Ω 时 `Ccorner≈2w fF`）；10 mil 线仅 20 fF，RT=1 ns 时完全可忽略，RT≈5 ps 才需圆弧。**应按 RT 定量判断，而不是一刀切**。但锐角因蚀刻酸角风险在量产中应绝对避免。
2. **“等长 = 等时延”**：微带与带状线速度不同（约 170 ps/in vs 176 ps/in），玻璃纤维编织造成 εr 局部差异；≥10 Gbps 按电时延约束并斜走 10°–35° 或选紧编织布（2116/7628）。
3. **“差分越近越好”**：紧耦合利于密度与跨间隙稳健，但同阻抗下需更窄线，>10 Gbps 损耗比松耦合高约 30%（Bogatin §11.19）；成本驱动选紧耦合，损耗驱动选松耦合。
4. **“PCIe Gen5 有 36 dB 就可以走 36 dB 的线”**：36 dB 是整通道预算，扣除封装、连接器、扩展卡后主板仅约 16 dB。
5. **“3W 就安全”**：3W 对应 NEXT≈1%（微带），但 FEXT 随 TD/RT 增长；带状线 FEXT≈0，微带长耦合仍可能超标，需按 §3 第 4 项定量核算。
6. **“AGND/DGND 割开就干净”**：用摆放与电流环路分区优先，随意整板割地会把回流路径切断；必须跨区时给受控桥与缝合过孔。
7. **“照搬芯片原厂参考叠层”**：原厂叠层绑定特定板材与压合结构，换板材/板厚阻抗会大幅偏移；先与板厂确认叠层再算线宽。
8. **“DRC=0 且未布线=0 就能投板”**：只是 G1 入场券；G2–G4 未闭环不得签发企业级结论。

---

## 11. 脚本实操：输入、命令与判读

```bash
# 1) 基础预筛（自动按网络名匹配接口档案）
python scripts/pcb_signal_check.py snap.json --json si.json

# 2) 企业级：指定接口档案与上升时间，附叠层/板框/分割线
python scripts/pcb_signal_check.py snap.json \
  --profile mipi_csi --rise-time-ns 0.5 \
  --stackup stackup.json --outline outline.json --splits splits.json \
  --json si.json

# 3) 只知时钟频率时按 RT≈0.1/fclock 推导
python scripts/pcb_signal_check.py snap.json --clock-mhz 100

# 4) 自定义接口档案（JSON 结构同 scripts/si_profiles.json 的单个 profile 对象）
python scripts/pcb_signal_check.py snap.json --profile my_interface.json

# 5) v1.7.0：真实叠层 → ps 级到达时间 / lane-to-clock / 通道预仿真（详见 15）
python scripts/lc_gateway.py stackup stackup.json
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --json si.json
```

**v1.7.0 输出（`si.json` 新增字段）**：
- `timing_sim.stackup_model` / `layer_delays[]` / `via_model`：归一化叠层、各层 ps/mm、过孔 ps 分解；
- `timing_sim.lane_groups[]`：每个 MIPI/LVDS 组的 CLK 到达时间、各 lane 相对 CLK 的 Δps 与超限标志（限值 = `lane_skew_ui × UI`）；
- `timing_sim.pairs[]`：每对差分线的 P/N 电气时延与过孔数；
- `timing_sim.simulation.channels[]`（`--simulate`）：Zdiff 估算、奈奎斯特插损/回损、阶跃眼高；
- 新增 finding：`LANE_CLK_SKEW`（P0）、`DIFF_SKEW`（detail 变 ps）、`DIFF_Z_DEVIATION`（P1/P2，不确定带）、`CHANNEL_*`/`EYE_*`（P1）。

**输入文件补充**：v1.7.0 的 `--stackup` 直接接嘉立创 `getStackup` 原始 JSON（`{"layers":[...],"unit":"mil","totalThickness":...}`）；
旧简化格式仍兼容但只作参考面/阻抗计算，**不产 ps 时延**（`timing_sim` 不出现，报告不得写“时序通过”）。

**可选输入文件字段（与快照 JSON 合并，也可直接写在快照内）**：
- `stackup`：`{"board_thickness_mm": 1.6, "signal_layers": {"NET": 0.2}, "layer_types": {"TOP": "microstrip", "L2": "stripline"}}`
- `outline`：板框多边形 `[{"x": 0, "y": 0}, ...]` 或 `{"xmin":..., "ymin":..., "xmax":..., "ymax":...}`
- `splits`：参考平面分割线 `[{"x1":..., "y1":..., "x2":..., "y2":..., "layer": "L2"}]`；默认跨层保守投影，可设 `same_layer_only: true` 限同层

**判读**：
- `gate_decision.status = BLOCK`（有 P0）→ 必须整改后复验；
- `CONDITIONAL`（有 P1）→ 需仿真或原厂指南确认；
- `PASS_WITH_GAPS`（无 P0/P1）→ **仍不等于企业级通过**，必须把 `not_applicable` 项通过 G3/G4 闭环。

---

## v1.8.0 增补：多导体 2D 场解与 `--mtl`

- 新增 `scripts/si_mtl.py`（铜厚/阻焊/差分对/多攻击线串扰）与 `pcb_signal_check.py --mtl`（**默认关闭，旧行为不变**）：
  - `timing_sim.simulation.channels[]` 增加 `zdiff_field_ohm` / `zdiff_used_ohm` / `zdiff_source` / `zcommon_field_ohm` / `eeff_odd_field` / `k_c` / `k_l` / `next_sat_pct` / `fext_sat_pct` / `mtl{grid,backend,converged}`；
    `DIFF_Z_DEVIATION` 用场解值判公差，detail 同时列解析对照。
  - 新输出 `crosstalk_mtl{status,limit_next_pct,limit_fext_pct,limit_basis,rows,victims,over_limit,skipped}` 与 finding `XTALK_MTL`（basis C/D；弱耦合线性叠加；已知 RT 且 >1.5× → P1，否则 P2；无 RT 只报饱和上限且只 P2；对内互补线不计对外串扰；受害网只取非 `generic_hs` 或 `--high-speed` 指定）。
  - 阈值 5% 是 **D 级参考**（`si_profiles.json _meta.xtalk_defaults`；档案键 `xtalk_next_max_pct` / `xtalk_fext_max_pct` 可覆盖），不得写成标准强制。
- 详见 `16-multiconductor-2d.md`；误差带见 `si_baseline.py` / `si_golden.json`。
