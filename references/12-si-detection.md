# 12 · 阻抗公式与信号线检测机制（v1.5.0 升级）

> 本手册给出 `pcb_calc.py compare/stripline` 与 `pcb_signal_check.py` 的公式依据、适用边界、
> 与开源工具/论文的对照。**完整 14 类企业级信号线审查判据、Bogatin 附录 A/B 落地映射、接口规范表与四道签核闸见 `13-enterprise-si-review.md`**。
> 核心纪律不变：**没有当场命令输出就不下结论；没有数据就写 `not_applicable`**。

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

## 3. `pcb_signal_check.py` 企业级审查（14 类，v1.5.0 重构）

v1.4.0 的 5 项几何预筛已升级为 **14 类企业级审查**，完整判据表、公式与出处见 `13-enterprise-si-review.md` §3–§5。
旧 JSON 键（`crosstalk_3w` / `width_discontinuity` / `diff_pair` / `return_via` / `not_applicable`）全部保留兼容。

| 类别 | 关键升级 | 依据等级与出处 |
|---|---|---|
| 时序分级 | 按 RT（或 `--clock-mhz` 推导 RT≈0.1/f）计算 BW、前沿空间延伸、无端接上限、NEXT 饱和长度、TD/RT 与损耗退化 | **A/C**：Bogatin 第三版 §8.9、附录 B.1/3/32/67–69 |
| 串扰定量 | 从单一 3W 布尔升级为按 s/W 与微带/带状线插值估算 NEXT/FEXT%（50 Ω 表 5/2/1% 与 6/2/0.5%） | **A/C**：Bogatin 附录 B.74–84、NISTIR 5015 |
| 接口档案 | `scripts/si_profiles.json` 11 个档案按网络名匹配，自动收紧 skew、回流孔距离、过孔数与残桩限值 | **A/C**：AMD UG583、TI、PCI-SIG CEM、华为、全志、瑞萨、立创 |
| 回流与跨分割 | 分割线相交判定 + 同电位缝合过孔/异电位低 ESL 电容整改建议 | **A/C**：Bogatin §7.14、附录 A.11/A.36/57、TI SPRAAR7 |
| 过孔与 stub | 回流孔距/数量、差分过孔对称性、换层超限、残桩（需叠层） | **A/C**：TI SLAAE45、Intel UG-20298、Ciccomancini Scogna & Bogatin 2010 |
| 拐角/蛇形/支线 | 90° 拐角电容 `2w fF` 与 RT 比较、锐角禁止、蛇形自耦合、T 分支桩线 <20%·RT | **A/C/D**：Bogatin §8.16、附录 A.7/21、B.51/52 |
| 板边与 EMC | 高速线距板边 ≥5W（需板框） | **A/C**：Bogatin 附录 A.81 |
| 门禁结论 | 统一 `findings`（P0/P1/P2 + 依据 + 出处 + 整改）与 `gate_decision` / `signoff_gates`；缺数据列 `not_applicable`，绝不宣称签核通过 | 借鉴 `mfgs-us/pcb-dfm`、Cadence 四道闸 |

**关于拐角**：Bogatin §8.16 指出 90° 拐角本质是额外线宽带来的容性突变（50 Ω 时 `Ccorner≈2w fF`），
仅在 `C>0.004×RT(ns) nF` 时才可能引起反射；锐角因蚀刻酸角风险在量产中绝对避免。

```bash
python scripts/pcb_signal_check.py snap.json --json si.json
python scripts/pcb_signal_check.py snap.json --profile mipi_csi --rise-time-ns 0.5 --splits splits.json
python scripts/pcb_signal_check.py snap.json --clock-mhz 100 --stackup stackup.json --outline outline.json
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
