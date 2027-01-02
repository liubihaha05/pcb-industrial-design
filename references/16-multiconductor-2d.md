# 16 · 多导体 2D 准静态场解（si_mtl.py）：铜厚 / 阻焊 / 差分对 / 多攻击线串扰

> 适用：v1.8.0。脚本：`scripts/si_mtl.py`；误差带：`scripts/si_baseline.py` + `scripts/si_golden.json`；
> 审查器接入：`pcb_signal_check.py --stackup ... --simulate --mtl`。
> 依据等级：求解方法是 **C 级（数值模型）**；恒等式/闭式对照是 A/C 级参照；任何输出都**不是**签核或实测。

---

## 1. 它解决什么、不解决什么

| 能 | 不能 |
|---|---|
| 有限铜厚（矩形导体）微带/带状线的 Z0、εeff、C、L、td | 全波 3D（过孔、拐角、跨分割、连接器、辐射） |
| 对称差分对：Zeven/Zodd、**Zdiff=2·Zodd**、Zcommon=Zeven/2、εeff,even/odd、kC/kL | 非对称/多段耦合、蛇形自耦合的完整 3D 效应 |
| 阻焊层（微带，可给厚度+εr）对 Z0/εeff 的影响 | 玻纤编织、各向异性 Dk、频变色散、导体粗糙度 |
| 多攻击线 NEXT/FEXT（逐条弱耦合解 + 最坏线性叠加） | 多线同时激励的再耦合、强耦合/码型相关、反射与损耗 |
| 与 Hammerstad-Jensen / Cohn 闭式解的误差带 | 替代板厂阻抗计算器、TDR 测试条或 SI 签核 |

> 源几何：`si_mtl.py` 用非均匀网格（导体边界精确落点、1.45 比例拉伸到远场
> `max(5h, 1 mm)`），有限体积面权重建模介电常数；红黑 SOR 迭代（tol 1e-6~6e-7）。
> numpy 存在时向量化（`auto` 每维 8 格，`fine` 12，`ultra` 18）；缺 numpy 自动回退纯 Python，
> 强制 `cells≤5` 并写 warning「结果精度略降」。`backend` 字段会如实记录。

## 2. 公式与实现口径（可复核）

- 电荷/能量：`C_ii = 2·(½ ε0 Σ w(ΔV_i)²)`，`C_ij = ε0 Σ w ΔV_i·ΔV_j`；分别在真实介质 `ε(y)` 与真空 `ε=1` 下求解，
  得 `C`（pF/m）与 `C0`。
- 单位长电感与特征导纳矩阵：`L = μ0·ε0·C0⁻¹`；`Zc = L^½ (L^½ C L^½)^(-½) L^½`（矩阵特征分解用 Jacobi，
  **先按最大元素归一化**，否则 pF 级矩阵会误判收敛——v1.8 开发时踩过的坑）。
- 单线：`Z0 = 1/(C0·√(C·C0))`；`εeff = C/C0`；`td = √εeff / c`（ps/mm 数值 = √εeff/0.29979·… 由脚本给出）。
- 耦合对（对称）：`Zeven = Z11+Z12`，`Zodd = Z11−Z12`，`Zdiff = 2·Zodd`，`Zcommon = Zeven/2`；
  `εeff,even = (C11+C12)/(C0_11+C0_12)`，`εeff,odd = (C11−C12)/(C0_11−C0_12)`；
  `kC = |C12|/√(C11C22)`，`kL = |L12|/√(L11L22)`。
- 串扰（弱耦合饱和式，与 Samtec/NovaSolver/COMSOL 等公开推文一致，亦见 Bogatin 第三版 §11 / 附录 B.74-84）：
  `NEXT_sat = ¼(kC + kL)`，`FEXT_sat = ¼|kL − kC|`；短耦合线饱和因子 `fac = min(1, 2·TD/tr)`；
  实际 `NEXT = NEXT_sat·fac`，`FEXT = FEXT_sat·fac`。`Kf = ½(kC−kL)` 另作 `fext_kf_pct` 输出。
- 均匀介质带状线恒等式：`kC = kL ⇒ FEXT_sat = 0`（自检点，实测 0.0000%）。
- **多攻击线**：`analyze_xtalk(widths, gaps, victim)` 对每条攻击线取上述单条饱和式，再
  `next_total = Σ next_sat·fac`。这是**线性最坏叠加（上界）**，不是功率和、也不含多线再耦合；
  输出字段 `note` 固定写明这一点。

## 3. 叠层参数怎么映射（与 si_timing.normalize_stackup 对接）

| 场解模式 | si_mtl 入参 | 来自叠层模型 `signal_layers[key]` |
|---|---|---|
| microstrip | `h_mm` = `h_down_mm`（=h_mm） | `er`、`cu_mm`（外层铜厚，如 1.378 mil=0.035 mm） |
| stripline | `h_mm` = `h_up_mm + h_down_mm`（=总间距 b） | `er` = 上下介质按厚度加权平均；`cu_mm` |

- 叠层 JSON 中阻焊层厚度为 0 时 **不建模阻焊**，审查器字段 `zdiff_source` 写明「有限铜厚，阻焊未建模」。
  单独评估阻焊影响请直接调 `si_mtl.py ... --mask-mm 0.02 --mask-er 3.3`（实测 Z0 由 60.22→57.32 Ω，−4.8%）。
- 内层参考层不是 GND（如 PWR_SIG / 走线层）时，`normalize_stackup` 会写 warning 并置 `ref_solid=false`：
  场解仍按理想导体平面计算，结论需按铜皮实际形状复核（不臆造“通过”）。

## 4. 实测数值（v1.8.0，本机 numpy 2.5.5）

| 工况 | 档位/后端 | Z0 (Ω) | εeff | 备注 |
|---|---|---|---|---|
| 微带 w=0.254 h=0.2103 εr=4.4 t=0（零厚） | auto/numpy | 62.32 | 3.288 | HJ 闭式 64.69 → −3.66% |
| 同上 t=0.035 mm | auto/numpy | 60.22 | 3.132 | HJ（Wheeler 修正）57.98 → +3.86% |
| 同上 t=0.035 mm | fine | 60.75 | 3.126 | fine−auto = 0.88% |
| 同上 t=0.035 mm | ultra | 61.04 | 3.125 | 网格收敛趋势合理 |
| 同上 + 阻焊 20µm εr=3.3 | auto | 57.32 | 3.473 | 阻焊拉低 Z0、抬高 εeff |
| 同上 fast / pure 回退 | fast/pure | 59.44 | 3.119 | 与 numpy fast 一致（0.00%） |
| 带状线 w=0.2 b=0.4 εr=4.4 t=0.035 | auto | 39.50 | 4.400 | Cohn 38.92 → +1.49% |
| 带状线 t=0 | auto | 45.64 | — | Cohn 44.57 → +2.40% |
| 微带耦合对 w=0.254 gap=0.254 h=0.2103 | auto | Zdiff=101.56 Zcommon=34.27 Zeven=68.54 Zodd=50.78 εeff 3.421/2.733 kC=0.0936 kL=0.2032 | — | NEXT_sat 7.42% FEXT_sat 2.74%（50 mm/RT 100 ps，td_odd 275.7 ps） |
| 同上 + 阻焊 20µm | auto | Zdiff=94.89 Zcommon=33.03 εeff_odd=3.157 | — | NEXT_sat 8.19% FEXT_sat 1.91% |
| 带状线耦合对 w=0.2 gap=0.2 b=0.4 | auto | Zdiff=71.55 Zcommon=21.41 kC=kL=0.0898 | — | NEXT_sat 4.49%，**FEXT_sat 0.0000%** |
| 三线微带（w 0.254, gap 0.254,  victim=1, 50 mm, RT 100 ps, mask 0.02） | auto | εeff_victim=3.289 | — | 每侧 NEXT 8.06% → 总 **16.12%**；FEXT 总 3.83%；grid 99×20 |

耗时：单次求解约 0.05–0.5 s（numpy auto/fine）；纯 Python fast 约 0.2 s/次。

## 5. 审查器接入（`--mtl`，默认关闭、旧行为不变）

```bash
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --mtl --json si.json
```

1. **差分 Zdiff**：`si_timing.channel_simulate(..., mtl=True)` 对每对用 `_parallel_gap_mil` 得 gap，
   调 `si_mtl.analyze_pair`（`fast` 档），result 字段：
   `zdiff_field_ohm`（场解）、`zdiff_est_ohm`（解析式对照）、`zdiff_used_ohm`、`zdiff_source`、
   `zcommon_field_ohm`、`eeff_odd_field`、`k_c/k_l/next_sat_pct/fext_sat_pct/td_odd_ps`、`mtl{grid,backend,converged}`。
   `DIFF_Z_DEVIATION` 用 `zdiff_used` 判公差（档案 `diff_z` × `diff_z_tol_pct`），detail 同时写出两种模型值。
2. **多攻击线串扰**：从 `crosstalk_3w` 的候选（同层异网近平行、gap < 3W、并行 ≥ 5 mm 的 top 20）
   逐对跑耦合对场解；按 victim 汇总：
   - 受害网只取**真高速**：接口档案 ≠ `generic_hs`，或被 `--high-speed` 显式匹配，或 `--profile` 强制；
     **不用**含过孔网的 `hs_nets`（否则 UART/I2C/电源网都被当高速，产生噪声告警）。
   - **同一差分对的 P/N 互补线不计对外串扰**（对内耦合已计入 Zdiff），进 `skipped` 并写明原因。
   - 上升时间来源：`--rise-time-ns`/`--clock-mhz` > 接口档案 `bit_rate_gbps` 的 **0.35 UI 假设**（detail 标“假设”）；
     都没有时只给饱和上限，`saturated_assumed=true`，**只报 P2**。
   - 阈值：`NEXT 5% / FEXT 5%`（D 级参考阈值，见 `si_profiles.json _meta.xtalk_defaults`；
     接口档案可用 `xtalk_next_max_pct` / `xtalk_fext_max_pct` 覆盖）。超限且已知 RT 且 >1.5× → P1，否则 P2；
     finding code `XTALK_MTL`，basis `C/D`。
3. `si_mtl` 不可用或叠层缺层：输出 `crosstalk_mtl.status=not_applicable` + 原因，并写入 `not_applicable` 清单。
4. 与 G2 的 `XTALK_5PCT`（Bogatin 表插值，P0）并存：后者是入口预筛，前者是 `--mtl` 时的场解定量，二者不互相替代。

实时板 v1.8.0 实测（live_snapshot_20261230，8 对通道、13 对串扰候选）：`--mtl` 全流程约 1.4 s；
MIPI_CSI_RX0_D0 Zdiff 场解 99.0 Ω（解析 103.1 Ω），D1 83.1 Ω（解析 83.7 Ω，gap 4.7 mil → 仍 P1 −16.9%）；
FEPHY_RX 场解 94.8 Ω（解析 106.1 Ω：带状线解析式偏差 −10.7%，场解把结论从 +6.1% 拉回 −5.2%）；
高速受害网 5 个（USB2/FEPHY），NEXT 最坏 0.95%，无新增告警，门禁保持 `BLOCK (P0=5, P1=4)`。

## 6. 误差带基准（`si_baseline.py` / `si_golden.json`）

- 锚点 6 个：零厚微带（HJ 64.69）、35µm 微带（HJ 57.98）、35µm 带状线（Cohn 38.92）、零厚带状线（Cohn 44.57）、
  带状线 FEXT=0 恒等式（±0.05）、微带 εeff,odd<εeff,even 物理约束。
- 实测 6/6 PASS，**最大绝对偏差 3.86%**；`ms_cu35_hj` 允许带 [−4%, +10%]（正偏是已知系统带），
  `ms_zero_t_hj` 允许带 [−8%, +4%]——带外一律 `OUT_OF_BAND`，不写成“通过”。
- 外部佐证（不可复现，仅记录于 `external_evidence`）：用户板 MIPI_CSI_RX0 lane-to-clock 的 HyperLynx 反馈
  D0≈+56 ps、D2≈+70 ps，本包 v1.7 实测 +56.28 / +70.20 ps；该快照不在包内，不作自动化锚点。

## 7. 禁止话术与边界

- ❌“场解 101.6 Ω，所以满足 100 Ω±10% 并可以投板” → ✅“场解 101.6 Ω（auto，无阻焊）；对照闭式/恒等式误差带
  ±3.86%；加 20µm 阻焊后 94.9 Ω；需板厂阻抗计算器与测试条确认”。
- ❌“串扰 16.12% 超了标准” → ✅“弱耦合场解、线性最坏叠加 16.12%（50 mm、假设 tr=0.35 UI），5% 为 D 级参考阈值；
  建议拉开间距/改带状线/缩短并行，并以全波或实测复核”。
- 缺 `--stackup`、缺层、未给 RT 时，结论必须是 `not_applicable` 或「饱和上限/仅 P2」，不得补默认值后当结论。
- 真正签核仍走 G3（全波/IBIS-AMI/PDN）与 G4（测试条/TDR/VNA），见 `13-enterprise-si-review.md §8`。
