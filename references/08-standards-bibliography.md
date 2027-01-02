# 08 · 标准与文献依据（阈值逐条溯源）

> **目录**：1 依据分级 · 2 标准清单（IPC/J-STD）· 3 书籍 · 4 芯片厂应用笔记 · 5 阈值逐条溯源表 · 6 已过时/有争议的规则 · 7 怎么引用

本文件回答一个问题：**技能里的每个数字，是哪来的、有多硬、能不能当红线。**
凡是标 C/D 的数字，属于“经验目标”，报告里必须写明“经验值，无标准强制”；换板/换板厂要重新确认。

---

## 1. 依据分级

| 级 | 类型 | 例子 | 报告里的写法 |
|---|---|---|---|
| **A** | 正式标准 / 协议规范 | IPC-2221 电气间隙、IPC-7525 面积比、MIPI 100 Ω±10%、IPC-4761 VII 型 | “按 IPC-7525C” |
| **B** | 板厂工艺能力（随板厂/工艺/铜厚变） | 线宽/线距下限、丝印距开窗 0.15 mm、阻焊坝 0.10 mm、阻焊开窗 | “按 XX 板厂 1 oz 绿油工艺，需下单前核对” |
| **C** | 芯片厂应用笔记 / 器件手册 | TI 开关电源布局、ST AN2867 晶振、RV1126B 指南 MIPI 数值 | “按 ST AN2867 / RV1126B 硬件设计指南” |
| **D** | 工程经验 / 项目实测（无外部出处） | 去耦 1.5 mm、ESD 2 mm、热回路 20–30 mm²、GND 孔占比 50–75% | “经验值（D 级），供参考，非验收红线” |

> 原则：**A 级可写红线；B 级写“需板厂确认”；C 级按对应器件/协议；D 级只能当参考目标，不能写成“不合格”。**

---

## 2. 标准清单（用于 PCB 设计 / DFM / 评审）

| 标准 | 名称 / 用途 | 本技能用到的条款 |
|---|---|---|
| **IPC-2221B / 2221C** | 印制板设计通用标准（2221C 2023-12） | §6.3 电气间隙表（按电压/内层/外层是否涂覆）；载流经验公式出处（但已被 2152 细化） |
| **IPC-2152**（2009-08） | 印制板载流能力测定标准 | 取代 2221 载流图表：实测数据、内层不再简单减半、含板厚/铜厚/平面距离修正 |
| **IPC-2141A** | 高速受控阻抗电路板设计指南 | 微带/带状线阻抗；差分近似 |
| **IPC-7351B** | 表面贴装焊盘图形标准 | 阻焊开窗：SMD 推荐 0.05–0.075 mm/边，通孔 0.1 mm/边 |
| **IPC-7525C**（2021-11） | 钢网设计指南 | 面积比 > 0.66、宽厚比 > 1.5；电铸镍可低至约 0.50–0.57；阶梯钢网 keep-out |
| **IPC-6012E/F** | 刚性板鉴定与性能规范 | 环宽（Class 2 外层最小 0.05 mm，设计常用 0.15 mm）、阻焊、验收等级 |
| **IPC-4761**（2006） | 过孔保护设计指南 | I–VII 型；**VII 型 = 树脂填充+平坦化+铜帽（VIPPO/POFV）** |
| **IPC-A-610** | 电子组件可接受性 | 焊点/丝印/阻焊外观验收 |
| **J-STD-001 / J-STD-005** | 焊接要求 / 锡膏要求 | 锡膏类型、工艺（钢网章节背景） |
| **IPC-9592B** | 电源转换设备要求 | 电源板（高 di/dt 布局、安规距离） |

> 注：网上不少文章把“阻焊坝 ≥0.1 mm”写成 IPC-7525（那是钢网标准）；**阻焊坝属于板厂能力 + IPC-6012 验收范畴**，0.10/0.13 mm 的数值来自板厂工艺规格（如嘉立创），引用时写板厂，不写 IPC-7525。

---

## 3. 书籍（资深工程师共识的出处）

| 书 | 作者 / 版本 | 对应技能内容 |
|---|---|---|
| *PCB Currents: How They Flow, How They React* | Douglas G. Brooks, Johannes Adam，Prentice Hall 2013 | 载流/温升本质；IPC-2221 与 IPC-2152 的关系；内层并非更热 |
| *Signal and Power Integrity – Simplified*（3rd ed.） | Eric Bogatin，Prentice Hall 2018 | 传输线、阻抗、回流、串扰、90° 拐角影响很小（约 50 fF 量级）、去耦与 PDN |
| *Electromagnetic Compatibility Engineering* | Henry W. Ott，Wiley 2009 | 地平面、回流、共模辐射、连接器/电缆 EMC、去耦 |
| *High-Speed Digital Design: A Handbook of Black Magic* / *High-Speed Signal Propagation* | Howard Johnson, Martin Graham，1993 / 2003 | 差分对、端接、串扰、过孔 stub、层叠 |
| *Grounding and Shielding: Circuits and Interference*（6th ed.） | Ralph Morrison，Wiley 2016 | 接地、屏蔽、回流路径 |
| *EMC and the Printed Circuit Board* / *PCB Design Techniques for EMC Compliance* | Mark Montrose，IEEE Press / Wiley | 分区、I/O 滤波、ESD 入口、铺铜与地 |

---

## 4. 芯片厂应用笔记 / 手册（具体阈值的一手出处）

| 文档 | 给出的结论 | 用于 |
|---|---|---|
| TI **AN-1149**（SNVA021）、**AN-1229**（SNVA054）、LM53603 / LM60430 数据手册 §Layout | 输入电容紧贴 VIN/PGND；**最小化 CIN–SW–PGND 热回路面积**；VCC/BIAS 旁路电容 **≤4 mm**；AGND/PGND 分开 | Buck 布局（原文只要求“最小化面积”，无 20–30 mm² 数字） |
| ST **AN2867** | 晶振紧贴 MCU；guard ring 包地；负载电容贴近晶振引脚；走线短、下方净空 | 晶振布局（无统一“≤5 mm”数字，属应用笔记精神） |
| Intel **AN 754**（MIPI D-PHY） | 100 Ω 差分 / 50 Ω 单端；等长；无 stub；互连飞行时间 < 2 ns；不建议强耦合 | 差分/等长/阻抗 |
| Rockchip **RV1126B 硬件设计指南**（MIPI 章） | 差分 **100 Ω±10%**；对内 skew **< 6 mil（0.152 mm）**；时钟-数据 **< 12 mil（0.305 mm）**；走线 **< 6 inch**；每信号过孔 **≤4**；对间 ≥ 4W（最低 3W） | 本板 MIPI 判据 |
| 嘉立创（JLCPCB）工艺页 | 多层最小线宽/线距 0.09 mm（推荐 0.10）；丝印距开窗 ≥0.15 mm（推荐 0.25 mm）；阻焊外扩 0.05 mm/边；阻焊坝 1 oz 绿油 ≥0.10 mm、黑/白 ≥0.13 mm；阻焊开窗 1:1（LDI） | B 级：板厂能力 |

---

## 5. 阈值逐条溯源表（对应 `SKILL.md` §6 速查卡）

| 项 | 技能里的值 | 出处 | 级别 | 备注 |
|---|---|---|---|---|
| 信号线宽 | 8 mil 默认；7.5 mil 仅短段 | 板厂能力 0.09–0.10 mm + 冗余；非标准 | B/D | 默认值，不是标准；可随板厂下调 |
| 线-线 / 线-盘 / 盘-盘 | 4 / 6 / 6 mil | 项目规则；IPC-2221 §6.3 仅低压电气间隙 0.05 mm | D | 属设计规则，不是国标强制 |
| 铜-板边 | ≥0.3 mm | IPC-2221 布线边距 0.25 mm + 余量 | A/D | 0.25 是标准，0.3 是留余 |
| 过孔 | 0.30/0.61 mm，全盖油 | 常规加工能力；纵横比 ≤8:1；IPC-4761 I 型盖油 | B/A | 0.30/0.61 为常用组合 |
| 去耦 | 小封装 ≤1.5 mm、大电容 ≤5 mm、GND 孔 ≤1 mm | TI 数据手册“走线 <0.1 inch（2.54 mm）”；Bogatin / LearnEMC“**过孔位置比电容到 IC 距离更关键**” | C/D | 1.5 mm 是更严经验值；回路线比直线距离重要 |
| 晶振 | ≤5 mm、下方禁线、包地 + ≥2 地孔 | ST AN2867（紧贴、guard ring、下方净空） | C/D | 无统一 mm 标准 |
| ESD | ≤2 mm、主线之前 | TI ESD 布局指南“尽可能靠近连接器”（无具体 mm） | C/D | 2 mm 为经验目标 |
| Buck | 输入电容 ≤2 mm、热回路 ≤20–30 mm²、FB 离 SW ≥3 mm | TI AN-1149 / LM53603：最小化 CIN–SW–PGND 回路；FB 远离 SW | C/D | **20–30 mm² 是经验目标**，原文只要求最小化 |
| GND 孔占比 | 50–75% | 本项目 v28 实测（69.3%） | D | **纯项目指标，不能当验收红线**；换板按回流需求重新定 |
| 差分阻抗 | 100 Ω ±10% | MIPI D-PHY / RV1126B 指南 / Intel AN754 | A | 协议规范 |
| 对内 skew | ≤0.25 mm | RV1126B 指南 <6 mil（0.152 mm）；行业常见 ≤12 mil；本技能取 0.25 mm 偏宽 | C/D | **应按接口规范收紧到 0.15 mm**；0.25 mm 只是底线 |
| 丝印距开窗 | ≥0.15 mm（推荐 0.25） | 嘉立创丝印工艺规范（≥0.15，安全 ≥0.25） | B | 非 IPC 强制；CAM 会自动裁掉压盘丝印 |
| 阻焊开窗 | 焊盘 + 2×0.025–0.05 mm | IPC-7351B 推荐 SMD 0.05–0.075 / TH 0.1；0.025 依赖 LDI 板厂 | A/B | 0.025–0.05 属细间距收紧值，要板厂确认 |
| 阻焊坝 | ≥0.10 mm | 嘉立创 1 oz 绿油 ≥0.10、黑/白 ≥0.13；IPC-6012 验收 | B | 不是 IPC-7525 |
| 钢网面积比 / 宽厚比 | ≥0.66 / ≥1.5 | **IPC-7525C** | A | 电铸镍可到 ~0.57 |
| 拼版 | 工艺边 ≥5 mm、3 Mark、2 定位孔 | SMT 行业惯例 / JLCPCB 拼版要求 | B/C | 按贴片厂要求 |
| 盘中孔 | 同网 → VIPPO；异网禁止 | **IPC-4761 VII 型**（填孔+平坦+铜帽） | A | 下单图纸要写明 Type VII |
| 载流 | IPC-2221 公式 `I=k·ΔT^0.44·A^0.725` | 源自 1956 NBS / MIL-STD-275；**已被 IPC-2152（2009）取代/细化** | A（旧） | 见 §6；只能当保守初值 |
| 差分阻抗公式 | `Zdiff=2Z0(1−0.48e^(−0.96s/h))`（微带）/ `2Z0(1−0.347e^(−2.9s/b))`（带状线） | IPC-2141A 耦合近似；经验式 | C/D | 只做趋势核算；投板以板厂阻抗计算/测试条为准（v1.7.0 修正：原表只列了带状线指数式并误标为微带） |

---

## 6. 已过时 / 有争议的规则（必须告诉用户）

1. **IPC-2221 载流曲线不是“现在的标准”**：它来自 1956 年 NBS 数据，经 MIL-STD-275、IPC-D-275 沿用；**IPC-2152（2009）** 才是现行载流标准。对现代多层板外层，2221 偏保守（2152 同条件电流约低 25% 的说法来自 Brooks 2015 论文，但加了平面后实际又不同）；对内层，2221 的 k=0.024（直接减半）被证明没有物理依据——内层因介质导热，冷得和表层差不多甚至更好。**结论：`pcb_calc.py current/width` 仅作保守初值；≥3 A 或内层主干请查 IPC-2152 图表 / 用板厂工具 / 热仿真。**
2. **“90° 走线会辐射/腐蚀”基本是误区**：Bogatin 的测量/仿真给出 90° 拐角额外电容约几十 fF，对多数信号可忽略；45° 是工艺与习惯，不是电气硬性要求（除非极高频/高压蚀刻工艺）。
3. **“去耦电容必须 ≤1.5 mm”不是标准**：TI 数据手册要求连接走线 <0.1 inch（2.54 mm），并强调**电容地端就近打孔**；真要抠，是看回路面积，不是元件间距。
4. **“GND 过孔占比 50–75%”不是行业标准**：只是本项目统计值，换板没有普适性，不要写成评审红线。
5. **“丝印压盘就会被板厂删”**：嘉立创默认会删/裁 0.15 mm 内的丝印，所以必须设计阶段就为 0；其他板厂阈值可能不同。
6. **“钢网内缩开孔可改善面积比”**：错误——内缩让面积比更差，只能减薄钢网/电铸/阶梯（IPC-7525）。
7. **“IPC-2141 微带公式可用于任意线宽”**：错误——其声明范围仅 `0.1 < w/h < 2.0`，宽线可偏低约 30%；
   宽线/高精度应以 Hammerstad & Jensen (1980) 或 2D 场求解器为准（`pcb_calc.py compare`）。

---

## 7. 怎么引用（报告范式）

- A 级：`按 IPC-7525C 面积比 ≥0.66`；`按 IPC-2221 §6.3 电气间隙 0.05 mm`；`按 MIPI D-PHY 100 Ω±10%`。
- B 级：`按嘉立创 1 oz 绿油阻焊坝 ≥0.10 mm（下单前需按实际板厂核对）`。
- C 级：`按 TI AN-1149 最小化 CIN–SW–PGND 回路`；`按 ST AN2867 包地`。
- D 级：`经验目标（D 级，无标准强制）：去耦 ≤1.5 mm`。
- 禁止：把 D 级写成“不符合标准/不合格”；把 B 级写成“IPC 规定”；把 2221 载流当最终依据。

---

## 8. 记忆、流程与工作法的来源

本手册覆盖的是**电气/工艺阈值**。另两类内容的出处单列，避免混淆：
- **工作法与授权分级**（`09-mid-level-autonomy.md`）：来自本项目 RV1126BJ 20 余轮实战 + 数字板行业通行做法，标注 C/D 级；
  叠层模板、缝合孔间距、热回路面积为经验/D 级，不得当标准判“不合格”。
- **个人习惯记忆协议**（`10-memory-protocol.md`）：设计与交互参考 OpenClaw 记忆文档（USER/MEMORY/日志分层）、
  fockus/skill-memory-bank、somestay07/claude-memory-skill、lirrensi/memory-bank、Agent Context System 与 Anthropic Skills 渐进披露，
  非电气标准；记忆永远低于 A 级安全门禁。

---

## 9. 阻抗公式与信号线稳定性依据（v1.4.0 增补，详见 `12-si-detection.md`）

| 主题 | 文献 / 标准 | 依据等级 | 关键结论 |
|---|---|---|---|
| 微带高精度闭式 | E. Hammerstad, Ø. Jensen, "Accurate Models for Microstrip Computer-Aided Design", IEEE MTT-S 1980, DOI 10.1109/MWSYM.1980.1124303 | A | Z01 误差 0.01%(u<1)/0.03%(u<1000)，εeff <0.2%；含 Wheeler 铜厚修正 |
| 微带公式综述 | B.-C. Ahn, M. Choi, "Towards Simple and Accurate Microstrip Line Formulas", 2012 | A | Wheeler(1977) 相对 HJ 偏差 −0.626%～+0.367% |
| 厚导体影响 | B.-C. Ahn, "Accuracy of Formulas for the Characteristic Impedance and Static Effective Permittivity of Open Microstrip Lines with Thick Metallization", 1998 | A | 厚金属下 Wheeler/HJ/Bahl-Garg 差异显著，t/h 大时须核对 |
| IPC 与 Wadell 对照 | A. J. Burkhardt, C. S. Gregg, J. A. Staniforth, "Calculation of PCB Track Impedance", Polar Instruments 1999 | A | IPC-2141 属简化经验式；Wadell 基于 Wheeler 更精确 |
| 对称带状线 | S. B. Cohn, "Characteristic Impedance of the Shielded-Strip Transmission Line", IRE Trans. MTT-2, 1954；IPC-2141A | A | 居中近似仅 w/(b−t)<0.35；偏置需 offset 模型 |
| 微带串扰 | NISTIR 5015, "Crosstalk Between Microstrip Transmission Lines"（Hill, Cavcey, Johnk） | A | 弱耦合近端/远端串扰理论，50 MHz–5 GHz 实测吻合；3W 为 D 级经验 |
| 回流不连续 | A. Ciccomancini Scogna, E. Bogatin, IEEE ISEMC 2010, DOI 10.1109/ISEMC.2010.5711237 | A | 回流不连续显著影响单端地弹；差分可大幅降低；接地过孔主要降共模噪声 |
| 互连均匀性 | E. Bogatin, "Essential Principles of Signal Integrity", IEEE Microwave Magazine 2011, DOI 10.1109/MMM.2011.941411 | A/C | 均匀传输线 + 短不连续；过孔呈容性，stub 时延 ≤20% 上升时间 |
| 阻抗测试 | IPC-TM-650 2.5.5.7（TDR 法）；IPC-6012（Class 1/2/3 验收） | A | 最终阻抗以板厂叠层与测试条实测为准 |
| 载流现行标准 | IPC-2152（2009）；IPC-2221C（2023-12） | A | 2152 取代 2221 用于载流-温升评价 |

---

## 10. 企业级信号线审查依据（v1.5.0 增补，详见 `13-enterprise-si-review.md`）

| 主题 | 文献 / 标准 / 原厂文档 | 依据等级 | 关键结论 |
|---|---|---|---|
| SI/PI 总纲与 102 条设计规则 | Eric Bogatin《信号完整性与电源完整性分析》第三版（电子工业出版社，原书 521 页），§7.13/7.14、§8.9/8.16、§10.8/10.19、§11.18/11.19、§13.3/13.4，附录 A（102 条）与附录 B（100 条经验法则） | A/C | RT 定高速；TD>20%·RT 要端接；返回路径 ≥3W；NEXT<5% 需 s>2W；拐角电容 `2w fF`；Ztarget=ΔV/ΔI |
| 高速串行与叠层 | Intel UG-20298《Agilex 7 High-Speed Serial Interface SI Design Guidelines》(2023.06)；AN 528 玻纤效应 | C | 先定协议 IL 预算再选板材叠层；预留制造/PVT 余量；stub <30 mil；10°–35° 斜走或紧编织布 |
| MIPI D-PHY 与差分 | AMD UG583《UltraScale PCB Design》Table 1 & Trace Characteristic Impedance | C | 95±10 Ω、≤10 inch、P/N ±2 ps、对间 5W/6W、>4 inch 需 CTLE；W/S 0.4–0.8、Zdiff=2·Z0O |
| 高速接口通用布局 | TI SPRAAR7《High-Speed Interface Layout Guidelines》、SPRACP4A、SPRAD66A、SLAAE45 | C | 5W 对间、时钟隔离 50 mil、换层回流孔 200 mil 内、stub <15 mil；LPDDR4 禁止跨分割、必须仿真才支持 |
| 协议规范 | PCI-SIG CEM 3.0/4.0/5.0、Base 6.0；JEDEC JESD79-4/5、JESD209-5、JESD305-R8-RCA；USB-IF；IEEE 802.3 | A | PCIe 16/32 GT/s 72.5–97.5 Ω、对内 ≤2.5/5 mil、AC 176–265 nF；DDR5 tDS/tDH ±12 ps；112G/224G 用 COM |
| 国产 SoC 原厂 Checklist | 华为 Atlas 200I A2 硬件指南（USB2/MIPI/HDMI）、全志 A733/F102 PCB CheckLists、瑞萨 RZ/G2L PCB Guidelines、立创泰山派 RK3566 手册 | C | USB2 90±10% ≤7 inch；MIPI 100±10%、对内 2 mil、伴随地孔 ≤30 mil；HDMI <2.5 inch、ESD ≤500 mil；45° 拐角 |
| DRC 与 SI 的边界 | Cadence 官方博客《为什么基于规则的 SI 检查会漏掉 EMC 问题》与 PCB Design Review Checklist | C | DRC 只验几何；规则 + 频域 + 时域 + PI 四类并用；至少一层完整地平面、阻抗网络叠层规则 |
| 论坛与公开课程 | pcbbar、EEVblog、Electronics Stack Exchange、凡亿/猎板/PCBHunt；网易公开课《SI 进阶：高速 PCB 设计》、凡亿与 Altium 直播回放 | D | 回流断点证据链、过孔回流本质、AC 耦合靠近 TX；视频仅作学习路径，量化值回归原厂 |

> **来源治理**：D 级论坛/经验值只作预筛起点，不得升格为“不符合标准”；数值冲突（如 MIPI 95 Ω vs 100 Ω、
> DDR5 68 Ω vs 85 Ω）以控制器原厂 Design Guide + 具体叠层为准。

---

## 11. ps 级电气时延与通道预仿真依据（v1.7.0 增补，详见 `15-board-timing-sim.md`）

| 主题 | 文献 / 标准 / 原厂文档 | 依据等级 | 关键结论 |
|---|---|---|---|
| MIPI lane-to-clock / data-data | **AMD UG863**《Zynq UltraScale+ MPSoC PCB Design Guidelines》Table 1/2；AMD UG583《UltraScale PCB Design》 | A/C | D-PHY lane 相对时钟 **≤0.075 UI**（1.0 Gbps=75 ps、1.5 Gbps=50 ps、2.5 Gbps=30 ps）；UG583 的 ±8 ps 是 FPGA 内部 IP 起始口径，不是 PCB 判据 |
| 过孔焊盘电容 | H. Johnson, M. Graham《High-Speed Digital Design: A Handbook of Black Magic》(1993) §过孔模型 | C | `C_via(pF) ≈ 1.41·εr·D1·T/(D2−D1)`（D1 焊盘、D2 反焊盘、T 板厚，单位 inch）；过孔呈容性，加载时延 `Z0·C/2` |
| 传输时延 | 传输线理论 `td = √εeff/c`；Bogatin 第三版附录 B.31 | A | `td(ps/mm)=3.3356·√εeff`；FR4 微带 ≈6.0–6.7 ps/mm、带状线 ≈6.9–7.1 ps/mm，取决于 εr 与 εeff |
| 微带 εeff / Z0 | Hammerstad & Jensen (1980)，见 §9 | A | 含 Wheeler 铜厚修正；`pcb_calc.z0_hj` 同源，`si_timing.layer_transmission` 复合并用 2D FD 交叉核对 |
| 带状线 εeff | Cohn (1954) / IPC-2141A，见 §9 | A | 非对称叠层按上下介质厚度加权 εr；场解等效半间距 `(h_up+h_down)/2` |
| 耦合差分阻抗 | IPC-2141A 耦合微带/带状线闭式：微带 `Zdiff=2Z0[1−0.48e^(−0.96s/h)]`；带状线 `Zdiff=2Z0[1−0.347e^(−2.9s/b)]` | C/D | **仅预筛**；不带宽/厚/阻焊修正，偏差落 ±10% 不确定带记 P2，超带记 P1，投板以板厂 2D 场求解 + 阻抗测试条为准 |
| 通道插损/回损/眼高 | 频变 RLGC → S21/S11 的 Hermitian 延拓 + IFFT 阶跃响应（`si_engines.rlgc_channel`） | C | 50 Ω 参考、线性无源；不含 IBIS/AMI 与均衡；仅作 G3-lite 预筛，见 14 §4 |
| 实测对账 | RV1126BJ 核心板底板（2026-12-30，实时 `getStackup` + HyperLynx 对照） | D | MIPI D0 +56.3 ps / D2 +70.2 ps vs HyperLynx 56 / 70 ps（差 <1 ps）；层时延 6.03 / 7.02 ps/mm；过孔 25.66 ps/孔（孔桶 11.11 + 0.58 pF 加载 14.55） |

---

## 12. 多导体场解 / IBIS / TDR 依据（v1.8.0 增补，详见 `16`、`17`）

| 主题 | 文献 / 标准 / 工具 | 依据等级 | 关键结论与边界 |
|---|---|---|---|
| 微带/带状线闭式 | Hammerstad & Jensen (1980)；Cohn (1954) / IPC-2141A；本包 `pcb_calc.z0_hj` / `z0_stripline` | C | 误差带基准参照；v1.8 场解相对闭式最大偏差 3.86%（零厚 −3.66%、35µm +3.86%、带状线 +1.49%/+2.40%） |
| 多导体 2D 场解 | 准静态有限体积/有限差分、能量法求 C 矩阵、L=μ0ε0·C0⁻¹ | C（数值模型） | 不含 3D/过孔/色散/玻纤/侧蚀；有限铜厚、阻焊（微带）、均匀介质带状线可建模 |
| 耦合与串扰 | Bogatin 第三版 §11、附录 B.74–84；Samtec / NovaSolver / COMSOL 公开技术文（Kb=¼(Cm/C+Lm/L)、Kf=½(Cm/C−Lm/L)） | A/C（恒等式）、D（5% 参考阈值） | 带状线均匀介质 kC=kL ⇒ FEXT=0；多攻击线线性叠加为上界而非功率和；5% 不是标准强制值 |
| IBIS 等效 | IBIS 规范（Syntax/Units）；Ron 由 I-V 表 Vcc/2 估算；RT 由 [Ramp] | A（语法）/ C（等效） | 线性戴维南等效 + 无损线；未用 V-T 表/C_comp 电压依赖/AMI；过冲 20%、振铃 3 次、Vih 判据为工程预判 |
| SPICE 瞬态 | ngspice 47（SourceForge 发布包，GPL 类许可，不打包） | C（工具） | 批处理 `ngspice_con -b`；受限环境需 `SI_IBIS_WORKDIR` 可写目录 |
| Touchstone / TDR | Touchstone v1 规范；scikit-rf（BSD-3，可选）；加窗 IFFT 阶跃响应 | A（格式）/ C（TDR 数值） | TDR 由 S11 半汉宁窗 + 补零 IFFT；受带宽与窗宽影响，非实测 TDR |
| HyperLynx DRC Free Edition | Siemens 官网免费版（需账号）；试用经代理商 | C | 仅做同规则人工互校；本包不内置其输出，互校步骤见 17 §5 |
