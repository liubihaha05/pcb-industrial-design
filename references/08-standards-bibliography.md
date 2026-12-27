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
| 差分阻抗公式 | `Zdiff=2Z0(1−0.347e^(−2.9s/h))` | 经验近似（耦合微带） | D | 只做趋势核算；投板以板厂阻抗计算/测试条为准 |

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
