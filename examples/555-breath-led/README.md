# 案例：555 呼吸灯练习板（Type-C 锂电充电 + TLC555）

> 本目录是 [`pcb-industrial-design`](../../skill/pcb-industrial-design/) 技能在真实嘉立创 EDA Pro 工程上的验证案例，用于展示「检查 → 发现问题 → 整改 → 复验」的完整闭环。
> 赛事话题：#嘉立创EDA AI生态热身赛

## 1. 它是什么、不是什么

- **是**：赛事官方「报名前必做」练习提示词（“做一块锂电池供电的 555 呼吸灯板，要能 Type-C 充电”）做出来的真实工程，以及用本技能审查、整改、复验的全部证据。
- **不是**：本仓库的独立参赛作品。本仓库参赛作品是 `pcb-industrial-design` 技能包（可移植 `SKILL.md` 形态），555 板只是技能验证样本与演示素材。

## 2. 电路与工程参数

| 项 | 值 |
|---|---|
| 功能 | Type-C 5V 输入 → TP4056 线性充电（3.7V 锂电）→ SW1 切换 → TLC555 无稳态多谐振荡 → R3 限流驱动 D1 红色 LED |
| 板框 | 2 层板，55.880 × 21.844 mm |
| 器件 | 16 个（BOM 14 行）：J1、U1、U2、SW1、BT1、D1、R1–R6、C1–C4 |
| 网络 | 13 个：VBUS、VBAT、VCC_3V7、GND、TCV、DISCH、CONT、OUT_LED、LED_A、PROG、CC1、CC2；另有正常未用脚（J1 DP/DN/SBU/EP、SW1 3/4/5、U2 STDBY/CHRG） |
| 布线 | 133 段走线、6 个过孔、底层 GND 整板铺铜、双面丝印 |
| 原理图 DRC | **0 error / 2 warn**（ATTRMATCHCODE 1、CHECKFLOATPIN 1；均为提示级） |
| PCB DRC | **0 违规 / 0 未布线**（保存 → 关闭 → 重开后复测） |
| Gerber 核验 | 丝印∩阻焊开窗 顶/底层 = **0 簇 / 0 px**；丝印∩钢网 顶层 = 0 簇；板框 55.880 × 21.844 mm |

> 设计计算：R1=1 MΩ、R2=100 kΩ、C2=10 µF → 理论 t_high≈7.6 s、t_low≈0.7 s，周期≈8.3 s（约 0.12 Hz）。所以实物是**慢闪**而不是平滑渐变“呼吸”；这一点如实写在「已知限制」里。

## 3. 审查发现与整改（真实记录）

使用技能自带 `gerber_check.py` 与网表/原理图审查，在旧版工程上发现 DRC 查不出的问题：

| # | 问题（旧版证据） | 后果 | 整改（全部取自 EDA 内置立创商城器件库） |
|---|---|---|---|
| 1 | `gerber_check`：顶层丝印∩阻焊开窗 **2 簇 / 42 px / 0.0168 mm²**（EDA DRC 却为 0） | 板厂可能截断丝印或污染焊盘 | 移动 BT1 位号等丝印，重新导出 Gerber 后复验归零 |
| 2 | U2 TP4056 pin2 PROG 悬空（网表 net 为空） | 无 Rprog，充电电流未设定，不能正常充电 | 加 **R4 2 kΩ 0603**（UNI-ROYAL `0603WAF2001T5E`，立创 **C22975**）PROG→GND，I_bat≈1200/2k≈0.6 A |
| 3 | J1 CC1(A5)/CC2(B5) 无下拉 | C-to-C 充电头/电脑口不输出 5V | 加 **R5、R6 5.1 kΩ 0603**（`0603WAF5101T5E`，立创 **C23186**）分别到 GND |
| 4 | U1 原 NE555 最低约 4.5 V，3.7 V 锂电低于规格下限 | LED 偏暗/不亮 | 换 **TI TLC555CDR**（SOIC-8，2 V~15 V，立创 **C6986**），重接 8 脚并保持原布局 |
| 5 | VBUS 无本地去耦 | 热插拔/充电稳定性差 | 加 **C4 10 µF 0603**（SAMSUNG，立创 **C15415**，与 C2 同料号）VBUS→GND |
| 6 | 原理图多处同点叠放 4 个电源符号 / 10~18 个重复标签 | 字符重影、无法阅读 | 去重：65 个电源符号 → 20 个，60 个网络标签 → 8 个信号标签；逐脚比对网表 13 网络完全一致 |

立创商城料号可在 [BOM.csv](./BOM.csv) 逐行核对（含 Manufacturer Part / Supplier Part / 库存 / 单价）。

## 4. 复验数据（2026-12-25）

**网表连通（netlist.enet）**

- `PROG` = R4.1 + U2.2；`CC1` = J1.A5 + R5.1；`CC2` = J1.B5 + R6.1
- `VBUS` = C4.2 + J1.A4B9/B4A9 + U2.4(VCC) + U2.8(CE)
- `TCV` = C2.2 + R2.2 + U1.2(TRIG) + U1.6(THRES)；`DISCH` = R1.2 + R2.1 + U1.7；`CONT` = C1.2 + U1.5
- `OUT_LED` = U1.3 + R3.1；`LED_A` = R3.2 + D1.1；`VCC_3V7` = R1.1 + SW1.2 + U1.4 + U1.8
- `VBAT` = BT1.1 + C3.1 + SW1.1 + U2.5；`GND` 含 C4.1、R4.2、R5.2、R6.2、U1.1、U2.1/3/9 等

**Gerber 独立核验（`gerber_check.py --scale 50`）**

| 指标 | 整改前 | 整改后 |
|---|---|---|
| 丝印∩阻焊开窗（顶层） | 2 簇 / 42 px / 0.0168 mm² | **0 簇 / 0 px / 0 mm²** |
| 丝印∩阻焊开窗（底层） | 0 | **0** |
| 丝印∩钢网（顶层） | 0 | **0** |
| 顶层铜 vs 阻焊 | 62 匹配 | 62 匹配（另 6 个铜 flash 为过孔） |
| 底层铜 vs 阻焊 | 11 匹配 | 11 匹配（另 6 个为过孔） |
| 顶层铜 vs 钢网 | 25 匹配 | 27 匹配 |
| 钻孔 | — | PTH 17（0.305×6 过孔、0.7×4、0.9×2、1.2×3、1.6×2）；NPTH 2 |

整改前/后完整 JSON：[gerber_check_before.json](./gerber_check_before.json)、[gerber_check_after.json](./gerber_check_after.json)。整改前/后的 Gerber 也都保留在仓库：`gerber_before_fix/`（旧版 v7，丝印压开窗 2 簇）与 `gerber/`（定稿版），可分别重跑 `gerber_check.py` 复现 2 簇 → 0 簇。
PCB DRC 与 Gerber 复验前执行过「保存 → 关闭 → 重开」cycle，确认结果不是缓存。

**注**：`gerber_check.py` 按 50 px/mm 栅格逐像素比对，判定只看输出数字，不要只看退出码（检出缺陷时退出码仍可能为 0）。

## 5. 复现步骤

```bash
# 1) 只看 Gerber 几何核验（需 Pillow）——同一命令跑整改前 / 整改后
python scripts/gerber_check.py examples/555-breath-led/gerber_before_fix --scale 50 --json check_before.json
# 预期（旧版 v7）：顶层 丝印∩阻焊开窗 clusters 2 / total_px 42 / total_mm2 0.0168；底层 0；丝印∩钢网 0
python scripts/gerber_check.py examples/555-breath-led/gerber --scale 50 --json check_after.json
# 预期（定稿版）：board 55.880 × 21.844 mm；三处 overlaps 均为 clusters 0 / total_px 0

# 2) 在 EDA Pro 4.1.140 中打开工程包（解压 555_Breath_V3_project.zip）
#    原理图页运行 DRC → 0 error / 2 warn；PCB 页 DRC → 0 违规
#    或开启顶部 Run API Gateway 后：
python scripts/lc_gateway.py status      # gateway ONLINE, tools: 13
python scripts/lc_gateway.py drc         # TOTAL 0
```

## 6. 已知限制

- LED 是约 8.3 秒周期的慢闪，不是平滑“呼吸”渐变；如要真呼吸效果需加 RC 滤波或 PWM/双 555 电路。
- 技能文档里的 12 项投板门禁中，本案例完整执行的是 **DRC 0 / UNROUTED 0 / Gerber 几何核验 / 网表逐脚比对 / 重开复验**；GND 缝合孔占比、功率线 20 mil 等其余门禁项未逐条量化评估，不宣称“全部门禁通过”。
- 本板为 2 层低速电源+振荡电路，不含高速差分/阻抗控制场景；阻抗计算示例见 `scripts/pcb_calc.py zdiff`。
- 两级经验阈值不能替代板厂工艺签核与安规/EMC 认证。

## 7. 目录

```
examples/555-breath-led/
├── README.md                      # 本文件
├── 555_Breath_V3_project.zip      # 嘉立创 EDA Pro 4.1.140 工程（含原理图/PCB/网表/BOM/Gerber）
├── BOM.csv                        # 14 行 BOM（含立创料号、库存、单价）
├── netlist.enet                   # 导出网表（含每脚 net）
├── gerber/                        # 解压后的全层 Gerber + 钻孔 + 坐标文件
├── gerber_check_before.json       # 整改前核验（2 簇 42 px）
├── gerber_check_after.json        # 整改后核验（0 簇）
└── screenshots/
    ├── schematic.png              # 去重后的原理图全图
    └── pcb.png                    # 布线+铺铜后的 2D PCB
```
