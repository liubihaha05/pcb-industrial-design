# 15 · 真实叠层 ps 级电气时延 / lane-to-clock 到达时间 / 板级通道仿真

> 目录：1 为什么线长不够 · 2 公式与依据 · 3 叠层获取与归一化 · 4 实操命令 · 5 实测案例（RV1126BJ） ·
> 6 输出字段与门禁 · 7 与 HyperLynx 的对应/差距 · 8 局限 · 9 常见误区 · 10 接外部仿真结果

---

## 1. 为什么「线长 mm」不够

同一对差分线，**毫米长度相同 ≠ 到达时间相同**：

| 因素 | 影响量级（本板 1.586 mm 4 层） | 只量长度会怎样 |
|---|---|---|
| 外层微带（L1）vs 内层带状线（L16） | 6.03 vs 7.02 ps/mm（+16%） | 1.63 mm 的 L16 段 = 11.4 ps，被当成 6.8 ps |
| 1 个换层过孔 | 约 **25.7 ps/孔**（孔桶 11.1 + 焊盘电容加载 14.6） | 漏掉：MIPI D0/D2 各 2 孔 → 多 51 ps |
| P/N 过孔数不对称 | 每差 1 孔 ≈ 25.7 ps | 线长一样也超 0.075 UI |
| lane 相对 CLK 的到达时间 | D0 +56.3 ps、D2 +70.2 ps | 线长只差 0.48/2.56 mm，看不出“晚了多少 ps” |

结论：**线长差是间接量，到达时间 ps 才是接口规范的判据**。做时序签核必须先抓真实叠层，按层 εeff 与过孔模型算 ps。

---

## 2. 公式与依据

| 项 | 公式 | 依据（级） |
|---|---|---|
| 微带 εeff | Hammerstad-Jensen 1980（含 Wheeler 铜厚修正，`pcb_calc.z0_hj` 同源） | A（`08` §9-10） |
| 带状线 εeff | ≈ 介质加权 εr（非对称层按厚度加权） | A（IPC-2141A / Cohn） |
| 传输时延 | `td(ps/mm) = √εeff / c = 3.3356·√εeff` | A |
| 过孔孔桶 | `td_barrel = T·√εr/c`（T = 板厚） | A（传输线） |
| 过孔焊盘电容 | `C_via(pF) ≈ 1.41·εr·D1·T/(D2−D1)`（D1 焊盘、D2 反焊盘、T 板厚；单位 inch） | C（Johnson & Graham《High-Speed Digital Design》） |
| 过孔加载时延 | `td_load = Z0·C_via/2`（Z0 取 50 Ω） | C（一阶容性加载） |
| lane-to-clock / data-data | **≤ 0.075 UI**：1.0 Gbps=75 ps、1.5 Gbps=50 ps、2.5 Gbps=30 ps | A/C（**AMD UG863 Table 1/2**；UG583 给 ±8 ps 为 FPGA 内部 IP 起始口径，PCB 工程按 UG863 的 0.075 UI 判） |
| 对内 P/N skew | ±2 ps（MIPI）；其它接口见 `si_profiles.json` 的 `skew_intra_ps` | A/C（UG583/UG863/接口档案） |
| 差分阻抗 | microstrip `2Z0[1−0.48e^(−0.96s/h)]`；stripline `2Z0[1−0.347e^(−2.9s/b)]` | C（IPC-2141A 常见式；仅预筛） |
| 插损/回损/眼高 | `si_engines.rlgc_channel`（频变 RLGC → S21/S11 → 阶跃卷积） | C（Bogatin §10；见 14） |

> 本板实测标定：L1 6.03 ps/mm、L16 7.02 ps/mm、过孔 25.66 ps/孔 → 合成 MIPI D0/D2 得到 +56.3 / +70.2 ps，
> 与 HyperLynx 报出的 **56 / 70 ps** 吻合在 1 ps 内，说明“层时延 + 过孔加载”这一阶模型抓住了主要物理量。

---

## 3. 叠层获取与归一化（`si_timing.normalize_stackup`）

- 来源：嘉立创 EDA Pro `eda.pcb_Layer.getStackup()` → `python scripts/lc_gateway.py stackup stackup.json`。
- 输入格式：`{"layers":[{layerId, layerName, layerType, kind, material, thickness, permittivity, lossTangent, zIndex}], "totalThickness":62.447, "unit":"mil"}`。
- 归一化规则：
  - `kind=copper` 才算铜层；`layerType=PLANE`（GND/电源平面）**不当作走线层**，只作参考面；
  - `TOP/BOTTOM` → `microstrip`：h = 朝板内方向相邻介质总厚（按厚度加权 εr、tanδ）；参考层若非 GND → 记 `ref_solid=false` + warning；
  - `SIGNAL`（内层走线）→ `stripline`：上下介质分别求厚与 εr，场解用等效半间距 `(h_up+h_down)/2`，εeff 取厚度加权；
  - 层键用 `layerId`（1/16/2…），同时建 `aliases`（`TOP LAYER`/`PWR_SIG`/`BOTTOM`）；快照里的 `layer` 数字或名字都能匹配；
  - 过孔参数：`via.er` 取信号层加权平均，`via.clearance_mil` 默认 8 mil（可在叠层 JSON 里加 `via_clearance_mil` 覆盖）；
  - 旧简化格式（`board_thickness_mm` + `signal_layers`）保持兼容并返回 `format=simple`，**不产时延**（避免把占位值当真值）。

---

## 4. 实操命令

```bash
# 0) 网关在线（面板“未连接”但桥接进程没跑时：重启 bridge.mjs / start-gateway.bat，再点“开启桥接”）
python scripts/lc_gateway.py status
# 1) 抓实时快照 + 真实叠层
python scripts/lc_gateway.py snapshot snap.json
python scripts/lc_gateway.py stackup stackup.json
# 2) ps 级到达时间 + lane skew（必做）
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --json si.json
# 3) 加通道仿真（Zdiff 估算 / 插损 / 回损 / 阶跃眼高）
python scripts/pcb_signal_check.py snap.json --stackup stackup.json --simulate --json si.json
# 4) 自测（合成板 = 本板几何，66 项）
python scripts/selftest_timing.py
```

`--stackup` 与 `--profile` / `--rise-time-ns` / `--clock-mhz` / `--s2p` / `--engine-report` 可同时用。
若接口有特殊速率（如 MIPI 1.0 Gbps）：在自定义 profile JSON 里把 `mipi_csi.bit_rate_gbps` 改 1.0，限值自动变为 75 ps。

---

## 5. 实测案例（RV1126BJ 核心板底板，2026-12-30，实时网关 + 实时叠层）

叠层（`getStackup`）：Top 1.378 mil 铜 / 8.283 mil εr4.4 / GND / 41.929 mil εr4.43 / PWR_SIG / 8.283 mil εr4.4 / Bottom 1.378 mil，
板厚 62.447 mil = 1.586 mm；过孔 D1=24 mil、clearance 8 mil 假设。

| 项 | 结果 |
|---|---|
| 层时延 | L1 Top 6.03 ps/mm（Z0≈58.0 Ω，εeff 3.26）；L16 PWR_SIG 7.02 ps/mm（εeff 4.42）；Bottom 5.99 ps/mm |
| 过孔 | 25.66 ps/孔 = 孔桶 11.11 ps（1.586 mm，εr 4.41）+ 0.58 pF 焊盘电容加载 14.55 ps |
| MIPI_CSI_RX0 | CLK 29.5 ps；**D0 +56.3 ps（❌）**、D1 +3.4 ps（✓）、**D2 +70.2 ps（❌）**、D3 0.0 ps（✓）；限 0.075 UI=50 ps @1.5 Gbps |
| D0 晚的原因 | 5.38 mm 里 1.63 mm 走 L16（+2.3 ps 相对 L1）且 2 个过孔（+51.2 ps） |
| D2 晚的原因 | 7.46 mm 里 3.51 mm 走 L16 且 2 个过孔 |
| FEPHY_RX 对内 | 电气时延差 **93.9 ps**（P 426.8 / N 333.0 ps；P 2 孔 / N 1 孔；线长差 6.56 mm）——旧线长口径只有 43.9 ps；`eth_mdi` 档案为 **C/D 级**，只记 P1 参考值，最终以 PHY 原厂指南 + TDR 为准 |
| USB2_OTG_D 对内 | 电气 22.5 ps（旧口径 12.2 ps；限 10 ps） |
| 通道仿真（8 对） | MIPI D0：Zdiff≈103.1 Ω、0.75 GHz 插损 0.04 dB、回损 29.7 dB、眼高 1.00 UI；D1 Zdiff≈83.7 Ω（P2）；FEPHY_RX Zdiff≈106.1 Ω |
| 实时 DRC | DRC 0 / UNROUTED 0（网关实测）；但 SI 时序为 P0，不能因 DRC=0 就投板 |

> 说明：HyperLynx 截图里的“网口 RX 两线 20.164 mm / 163 ps”来自另一版走线（现板 RX 线长差 6.56 mm → 93.9 ps）。
> 两套工具都指向同一结论：**RX 对内偏斜超限**；数值差异来自版次与模型（HyperLynx 还含焊盘/连接器/驱动封装）。

---

## 6. 输出字段与门禁（写入 `si.json`）

| 字段 | 含义 |
|---|---|
| `timing_sim.stackup_model` | 归一化后的层模型（mode/h/εr/铜厚/参考层/告警） |
| `timing_sim.layer_delays[]` | 每信号层代表线宽的 `td_ps_per_mm / z0_ohm / z0_fd_ohm / eeff` |
| `timing_sim.via_model` | `barrel_ps / c_pf / load_ps / total_ps` |
| `timing_sim.lane_groups[]` | `prefix / clock_ps / limit_ui / limit_ps / lanes[{lane, arrival_ps, delta_vs_clk_ps, intra_skew_ps, over}]` |
| `timing_sim.pairs[]` | `delay_p_ps / delay_n_ps / skew_ps(电气) / limit_ps / vias_p / vias_n` |
| `timing_sim.simulation.channels[]`（`--simulate`） | `z0_ohm / zdiff_est_ohm / insertion_loss_db / return_loss_db / eye_height_ui / findings` |
| `diff_pair.detail[]` | `skew_ps` 改为**电气时延差**；`skew_len_ps` 保留旧线长估算对照 |

新增 finding：

| code | 级别 | 触发 | 依据 |
|---|---|---|---|
| `LANE_CLK_SKEW` | P0 | `|lane − CLK| > lane_skew_ui·UI` | UG863 Table 1/2 |
| `DIFF_SKEW`（detail 变 ps） | P0（A/C 档案）/ P1（D 级档案，如 `eth_mdi`，标题写“参考值”） | 电气对内 skew > `skew_intra_ps` | 接口档案 `basis`/`sources`（不再统一硬编码 UG583） |
| `DIFF_Z_DEVIATION` | P1（>tol+10%）/ P2（不确定带） | Zdiff 估算超 `diff_z_tol_pct` | IPC-2141A 耦合式（C/D） |
| `CHANNEL_LOSS` / `CHANNEL_RETURN_LOSS` / `EYE_HEIGHT_EST_LOW` | P1 | 来自 `rlgc_channel` | Bogatin §10 |

门禁：有 P0 → `BLOCK`；只改线长不抓叠层 → `timing_sim` 不出现，旧行为不变（不得声称“时序通过”）。

---

## 7. 与 HyperLynx 的对应 / 差距（如实说）

| 能力 | HyperLynx | 本技能 G3-lite（`si_timing` + `si_engines`） |
|---|---|---|
| 逐层 εeff、ps/mm、Z0 | 2D/2.5D 场解（含阻焊/厚铜/多层） | Hammerstad-Jensen/Cohn（含铜厚）+ 2D FD 交叉核对 |
| lane-to-clock 到达时间 | 瞬态/IBIS 驱动+封装+传输线 | 线性时延求和 + 过孔一阶模型 → 本板 56.3/70.2 vs 56/70 ps |
| 过孔 | 3D 场提取 S 参数/残桩 | 孔桶 + 焊盘电容（25.7 ps/孔） |
| 眼图/抖动/串扰时域 | IBIS-AMI / 合规套件 | 线性 RLGC 阶跃卷积（无 IBIS/均衡/抖动）；NEXT/FEXT 解析表 |
| 连接器/封装/驱动延迟 | 有模型 | **不含**（需 `.s2p` / 引擎报告桥接） |
| 签核 | 可作 G3 证据 | 只能作 G2.5/G3-lite 预筛；签核仍需 G3 全波/IBIS-AMI + G4 测试条/TDR |

---

## 8. 局限（写报告必须带上）

- 微带/带状线为 2D 准静态；不含阻焊、侧蚀、玻纤编织、色散；Zdiff 为耦合近似，仅预筛（落在 +10% 不确定带按 P2）；
- 过孔为“孔桶 + 焊盘电容”一阶模型，未做 3D 提取，残桩需 `si_engines.py via --stub-mm` 另算；
- 参考层非 GND 平面（本板 PWR_SIG/Bottom）会在 `warnings` 标出，但回流连续性仍需平面多边形与 3D 场求解；
- 通道眼高为线性无源结果，不含驱动器内阻/IBIS/均衡/抖动；仅短链（<10 mm）时可参考；
- 叠层 `lossTangent=0` 时 tanδ 取 0.02 估计（会在通道说明里标注“不含板材 Df 实测”）；
- 真机 HyperLynx/openEMS 未实跑：`.s2p`/报告桥接用合成数据自测（见 14）。

---

## 9. 常见误区

1. **拿线长差 × 6.69 ps/mm 当电气 skew** → 同长度不同层、过孔数不同都会错（本板 FEPHY_RX 43.9 → 93.9 ps）。
2. **只看 lane 对内 P/N 相等，不看 lane 相对 CLK** → MIPI D0/D2 对内 skew <1 ps，却比 CLK 晚 56/70 ps。
3. **以为 20 mil≈130 ps 是普适常数** → 只有 FR4 内层 7.0 ps/mm；外层微带约 6.0 ps/mm，还要加过孔。
4. **拿 MIPI 的 ±8 ps（UG583）当 PCB 判据** → FPGA 内部 IP 起始口径；PCB 按 UG863 的 0.075 UI（1.5 Gbps=50 ps）。
5. **用 `board_thickness_mm` 占位值当真实叠层** → 归一化会拒识（simple → not_applicable），必须 `lc_gateway.py stackup` 抓真叠层。
6. **不填 `bit_rate_gbps` 就下结论** → 限值随速率变化（1.0/1.5/2.5 Gbps → 75/50/30 ps），未知速率只给 Δps 不判超限。

---

## 10. 接外部仿真结果（HyperLynx / SIwave / ADS）

- 已有 `.s2p` → `pcb_signal_check.py snap.json --s2p board.s2p --profile mipi_csi --json si.json`（插损/回损/群时延/眼高估算，见 14 §5）；
- 已有 HyperLynx 报告 → `--engine-report hl.html`（只提取数值与证据行，不认识的输出 `not_applicable`，见 14 §6）；
- HyperLynx 报出的 lane 到达时间表（D0/D2 vs CLK）可直接与 `timing_sim.lane_groups` 逐项对照；差异 >10 ps 时优先核对：层叠参数（εr/铜厚/阻焊）、过孔模型（是否含 pad/stub）、是否含连接器/封装。
- 本技能**不伪造** HyperLynx 自动化 API：闭源无公开 headless 全板 CLI，真实对接走 Touchstone/报告桥接（见 14 §2）。

---

## 11. v1.8.0 增补：`--simulate --mtl`

- `pcb_signal_check.py --stackup stackup.json --simulate --mtl`：差分 Zdiff 改由 `si_mtl.analyze_pair` 场解（finite 铜厚，阻焊默认未建模）给出 `zdiff_field_ohm`，解析估算保留为 `zdiff_est_ohm`；`DIFF_Z_DEVIATION` 用场解值判定。
- 映射：微带 `h=h_mm`、带状线 `b=h_up_mm+h_down_mm`、`er` 取叠层归一化值、`t=cu_mm`；参考层非 GND 仍只告警。
- 实测（本板）：D0 103.1→99.0 Ω、D1 83.7→83.1 Ω（仍 P1）、FEPHY_RX 106.1→94.8 Ω（由 +6.1% 变 −5.2%）；门禁与默认参数完全一致（`--mtl` 不改变结论时为无新增告警）。
- 场解精度与串扰叠加规则见 `16-multiconductor-2d.md`；IBIS/TDR 见 `17-ibis-ngspice-skrf.md`。
