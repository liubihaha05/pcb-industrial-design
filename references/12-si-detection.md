# 12 · 阻抗公式与信号线稳定性检测机制（v1.4.0 升级）

> 本手册给出新增 `pcb_calc.py compare/stripline` 与 `pcb_signal_check.py` 的理论依据、适用边界、
> 与开源工具/论文的对照。核心纪律不变：**没有当场命令输出就不下结论；没有数据就写 `not_applicable`**。

---

## 1. 阻抗公式：为什么必须多模型交叉核对

| 模型 | 来源 | 精度 / 适用范围 | 本技能用法 |
|---|---|---|---|
| **Hammerstad & Jensen (1980)** | IEEE MTT-S 1980, DOI 10.1109/MWSYM.1980.1124303 | Z01 误差 0.01%(u<1) / 0.03%(u<1000)；εeff <0.2% (0.01<u<100, 1<er≤128)；含 Wheeler 铜厚修正 | `z0_hj()`，`compare` 的基准模型 |
| **Wheeler (1977) / Wadell** | Wadell《Transmission Line Design Handbook》；Ahn & Choi 2012 综述 | 相对 HJ 偏差 −0.626%～+0.367%（u=0.05–20） | `z0_wheeler()`，交叉核对 |
| **Hammerstad 双分支 (1975)** | Hammerstad 1975 / Sadiku 等教材 | ~1% 精度，不含铜厚 | `z0_microstrip()`，保留旧命令兼容 |
| **IPC-2141A 经验式** | IPC-2141A《Controlled Impedance Circuit Board and High Speed Logic Design》 | 仅 0.1<w/h<2.0；宽线处可偏低约 30%，FR-4 50 Ω 下与 HJ 相差 −4%～+7% | `z0_ipc2141()`，只作快速估算并强制范围告警 |
| **Cohn / IPC-2141A 对称带状线** | Cohn 1954, IRE Trans. MTT-2；IPC-2141A | 仅 w/(b−t)<0.35、t/b<0.25，居中；非居中需 Cohn offset 模型 | `z0_stripline()` |

**差分耦合项不是标准值**：常见有 `2·Z0·(1−0.347e^(−2.9s/h))` 与 National Semiconductor/Wadell
`2·Z0·(1−0.48e^(−0.96s/h))` 两种拟合，同一几何可相差十余欧姆（见 `compare --s`）。
**必须把所选模型、铜厚、叠层与偏差写进报告**，禁止只挑一个数字宣称“满足目标阻抗”。

**高频与工艺边界**（Altium Resources / Polar 1999 / Ahn 1998）：
- 准静态公式在 f < 4 GHz 通常可忽略色散；≥4 GHz 或毫米波需 Kirschning–Jansen/Yamashita 色散模型或 2D 场求解器（atlc / rf-tool / alterpcb / gerber2ems）。
- 阻焊、铜粗糙度、玻璃纤维编织、厚金属（t/h 偏大）会引入数欧姆级偏差；最终以板厂叠层按 IPC-TM-650 2.5.5.7（TDR）测试条实测为准。
- 成品阻抗验收看 IPC-6012 Class 1/2/3 与客户规范（常见 ±10% / ±7% / ±5% 为工程参考，非通用强制值）。

```bash
python scripts/pcb_calc.py compare 10 8.283 4.4 --t 1.378 --s 9.7 --freq 6
python scripts/pcb_calc.py stripline 6 16 3.66 --t 1.378 --target 50
```

---

## 2. 载流公式（沿用并强化标注）

- **IPC-2221C（2023-12）**：`I = k·ΔT^0.44·A^0.725`（外 k=0.048、内 k=0.024），源自 1950–60 年代 NBS/MIL-STD-275 曲线，属**过时保守初值**。
- **IPC-2152（2009）**：基于海军水面作战中心实测，考虑介质热导、邻近铜平面、板厚、缝合孔与气流，允许更窄线宽（与 2221 可差 1.5–2 倍），现行载流评价应以此为准。
- 铜厚按成品下限（1 oz 理论 35 µm，成品常 31–38 µm），持续大电流留 15–30% 余量；≥3 A 或内层主干必须查 IPC-2152 / 板厂工具 / 热仿真。

---

## 3. `pcb_signal_check.py` 几何预筛五项

| 检测项 | 判据（默认） | 依据等级与出处 | 边界 |
|---|---|---|---|
| 长距离并行串扰 | 同层异网近平行（夹角 ≤5°）、边到边间距 < 3×max(w1,w2)、重叠 ≥5 mm | **D 级** 3W 经验规则；理论 NISTIR 5015（Hill/Cavcey/Johnk，50 MHz–5 GHz 实测验证）、Hall–Heck 耦合线理论 | 微带 FEXT 显著，带状线 FEXT 趋零；3W 只筛风险，不作“合格/不合格” |
| 线宽突变 / 阻抗不连续 | 同网同层端点相接、宽度比 ≥1.5 且窄段长 >3×窄宽 | **A/C 级** 原则：Bogatin 2011《Essential Principles of Signal Integrity》“所有互连尽量均匀、不连续尽可能短” | 不计算反射系数或 TDR，需场求解/仿真 |
| 差分对宽度/长度一致性 | 命名 `_P/_N`、`_DP/_DN`、`+/-`、`_POS/_NEG` 自动配对；skew 默认 6 mil（0.152 mm） | **接口规范** 示例：MIPI 对内 skew <0.152 mm（RV1126B 指南）；其他接口按协议改 `--skew-mil` | 仅按线段总长估算，不含蛇形绕线实际延迟、过孔与介质差异 |
| 高速网换层回流孔 | 高速网过孔 1 mm 内是否有 GND 过孔 | **D 级** 经验；Ciccomancini Scogna & Bogatin, IEEE ISEMC 2010（DOI 10.1109/ISEMC.2010.5711237）实测+3D 全波：回流不连续显著影响单端地弹，差分可大幅降低，接地过孔主要降共模噪声 | 只查“有没有 GND 孔”，不重建参考平面电流；无 GND 孔记录时输出 `not_applicable` |
| 跨分割 / 过孔 stub / 板边间距 | 需要平面多边形、叠层/背钻、板框 | 缺数据直接 `not_applicable` | 借鉴 `mfgs-us/pcb-dfm`：缺叠层/阻抗/背钻时诚实标注，不臆造 |

**关于 stub 与过孔**：Bogatin 指出过孔呈容性，减小捕获焊盘、增大反焊盘可降低不连续；stub 时延宜控制在上升时间 20% 以内，
背钻残桩常见经验底线 ≤0.25 mm（12 mil，属板厂/行业经验，非唯一标准条文）。本脚本不臆断残桩长度。

```bash
python scripts/pcb_signal_check.py snap.json --json si.json
python scripts/pcb_signal_check.py snap.json --gap-factor 3 --min-parallel-mm 5 --skew-mil 6 --high-speed "MIPI,USB"
```

---

## 4. GitHub 开源生态对照（2026-12 调研快照）

| 类别 | 代表项目 | 可借鉴点 / 与本技能关系 |
|---|---|---|
| Gerber DFM | `mfgs-us/pcb-dfm`（65 项规则、JSON schema）、`gerbv`、`tinuslin/pcb-cam`、`Mgk789a/moonbit-gerberkit` | 采纳“缺数据 → `not_applicable`”与三道闸（native DRC → 厂商规则 → 板厂 DFM）；`gerber_check.py` 专注丝印∩阻焊开窗/钢网匹配 |
| 设计规则 / 自动化 | `kicad-cli`、`2AMLogic/kicad-tools`、`Huaqiu-Electronics/kicad-hqdfm-plugin`、`v0id-byte/lceda-pcb-automation` | 厂商能力 profile 与 CI 化核验思路 |
| 阻抗计算 | `ErikBuer/rf-tool`（HJ + 色散）、`dmcmahill/wcalc`、`atlc/atlc2`、`williamyang98/impedance_lab`、`MaartenBaert/alterpcb-tlinesim` | 多模型交叉核对与 2D 场求解兜底 |
| SI/PI/场求解 | `riehlies/kisi`、`antmicro/gerber2ems` + `openEMS`、`wayri/WayriCAD`、`PCBPhys`、`PySI` | 本脚本是**几何预筛**，高精度 SI 应交给这些工具 |
| AI Agent 技能 | `SPREsxm/claude-pcb-designer`（MIT，含计算器与发板包审计） | 同类“证据优先 + 可复算脚本 + 渐进加载”设计，可作为互补参考 |

---

## 5. 能力边界（必须写进交付报告）

1. 本技能**不替代** 2D/3D 场求解、TDR/VNA 实测、EMC/安规认证、热仿真与板厂 CAM 审核。
2. 3W、1 mm 回流孔、20–30 mm² 热回路等 D 级经验值**只能作参考目标**，换板换工艺不保证成立；冲突时 A 级标准与板厂能力（B）优先。
3. 使用 `pcb_import.py` 导入 AD/Cadence 数据时，先在真机核对单位与图元数量（见 `references/11-ad-cadence-adaptation.md` §4）。
