# 17 · IBIS + ngspice/LTspice 瞬态 / Touchstone TDR / 误差带基准 / HyperLynx DRC Free 互校（v1.8.0 / v1.9.0）

> 脚本：`si_ibis.py`（IBIS 解析 + 等效 + 内置行波法 + ngspice 桥接）、`si_rf.py`（Touchstone → 回损/插损/群时延/TDR）、
> `si_baseline.py` + `si_golden.json`（误差带锚点）。
> 依据等级：IBIS 语法为 A；线性化等效/无损线/hann-IFFT TDR 为 **C 级数值模型（G3-lite）**；
> 过冲/振铃/VIH 阈值为工程预判（C/D）。**不替代 HyperLynx/Sigrity 签核与 G4 实测。**

---

## 1. IBIS 解析与驱动等效（`si_ibis.py`）

支持关键字（v1 常用子集，足量做戴维南等效）：

| 关键字 | 解析到 | 说明 |
|---|---|---|
| `[IBIS Ver]` `[Component]` `[Manufacturer]` | 概览 | — |
| `[Package]` R_pkg / L_pkg / C_pkg | `package{r_ohm,l_nh,c_pf}` | **C 值无后缀默认 pF**（`_pf_value`）；L 记 nH；R 记 Ω |
| `[Pin]` signal model R L C | `pins[]` | Pin 级 R/L/C 覆盖 Package 级（`driver_equiv(pin="1")`） |
| `[Model]` / `Model_type` / `[C_comp]` / `[Vinl]` / `[Vinh]` / `[Vmeas]` / `[Voltage Range]` | `models{name}` | `C_comp` 无后缀默认 pF；`v_range` 取首个值作 Vcc |
| `[Ramp]` dV/dt_r、dV/dt_f | `ramp{dvdt_r,r_time_ns,...}` | `30/0.11` → 30 V/ns、0.11 ns（取 typ 首值）；**RT = (Vcc/dVdt_r)·1000 ps** |
| `[Pullup]/[Pulldown]/[GND Clamp]/[Power Clamp]` | 两列 V–I 表 | Ron 由 `[Pulldown]`/`[Pullup]` 在 Vcc/2 取 `|V/I|`（有效 2–500 Ω，否则默认 25 Ω 并标来源） |
| `[Rising/Falling Waveform]`、`[Algorithmic Model]` | 计数 / `has_ami` | **不参与计算**，只在输出标记（避免误以为已做 V-T/AMI） |

- 去注释：每行 `|` 后截断；`[End]` 清空当前 Model；`C_comp` 多列取 typ 首值。
- `parse_ibis(path)` / CLI `parse <file.ibs> [--json]`：输出模型数、引脚数、各模型 C_comp/ramp/IV 点数/AMI 标记。
- 等效局限（`limitations` 字段固定输出）：线性化戴维南（Ron+RT）、未用 V-T 表与 C_comp 电压依赖、封装 L 仅 ngspice 含、
  未跑 IBIS-AMI。

## 2. 通道瞬态：内置行波法 vs ngspice vs LTspice

拓扑：`Vdrv(PWL 斜坡) → Rs=Ron(+R_pkg) → C_comp+C_pkg → (L_pkg) → 无损传输线 Z0/TD → RL ∥ CL`。

- **内置行波法**（纯标准库，缺 ngspice 时的默认）：离散 n_seg = max(2, ceil(16·TD/RT)) 段 Bergeron 线；
  源端/负载端电容用隐式后向欧拉（注意 `dt_s = dt·1e-12`，v1.8 修过把 ps 当 s 导致电容被放大 1e12 倍的 bug）；
  `attenuation_db` 可按每程衰减近似（仅 internal）。
- **ngspice 桥接**：写 `deck.cir`（`Vdrv PWL`、`Rs`、`Cdrv`、`Lpkg` 或 `Rlink 1e-6`、`T1 ... Z0= TD=`、`Rload`、`Cload`），
  `.control set wr_singlescale; tran dt tstop; wrdata out.txt v(n3) v(n2); quit; .endc`，`ngspice_con -b deck.cir`。
  - **安装（本机已验证）**：SourceForge `ngspice-47_64.7z`，用 py7zr 解压到 `tools/ngspice/Spice64/bin/ngspice_con.exe`
    （不进包）；或任意目录后设 `NGSPICE_BIN` / `--ngspice-bin`。**不要用交互版 `ngspice.exe --version` 探测**（会挂起）。
  - **TEMP 沙箱坑**：ngspice 需在可写目录建临时文件；`_simulate_ngspice` 会把 `TEMP/TMP` 设为本次工作目录，
    工作目录默认系统 TEMP，受限环境（沙箱/CI）请设 `SI_IBIS_WORKDIR=<工作区内目录>`。
    失败会抛 `RuntimeError` 并在自测里降级为 SKIP（不记 PASS 结论）。
- **LTspice 桥接（v1.9.0）**：同一拓扑生成 `deck.cir`（`Vdrv PWL`、`Rs`、`Cdrv`、`Lpkg`/`Rlink`、`T1 n2 0 n3 0 Z0= TD=`、`Rload`、`Cload`、
  `.tran 0 tstop 0 dt`、`.options plotwinsize=0`），`LTspice.exe -b deck.cir` 生成 `deck.raw`，内置解析器读 `V(n3)` 后走同一套 `_wave_metrics`。
  - **性质**：LTspice 是 ADI 的**免费闭源**软件（不是开源；许可证禁止再分发），本包不捆绑，只探测并调用本机已安装的副本。
  - **安装（本机已验证）**：官方 MSI `https://ltspice.analog.com/software/LTspice64.msi`（141.9 MB）静默安装 →
    `%LOCALAPPDATA%\Programs\ADI\LTspice\LTspice.exe`；`detect_ltspice` 按 显式路径 > `LTSPICE_BIN` > PATH > 用户级/系统安装目录 查找。
  - **命令行坑**：只认 `-b deck.cir`（生成 `deck.raw`）；`-Run` 对纯网表不产出 raw；**不要用 `-version` 探测（实测会挂起）**；
    不要加 `-ascii`（解析器只读 Binary 段）；首次 -b 可能慢（初始化/杀软），正常 0.5 s；超时设 180 s。
  - **raw 格式（LTspice 26.2.1 实测）**：UTF-16LE 头 + `Binary://n` 后直接二进制；记录 = `float64` 时间 + `(nvars−1)` 个 `float32`；
    解析器按文件长度自动判别并同时支持“全 float64 / 全 float32”布局；复数（AC）或 ASCII raw 报错。`No. Variables/Points` 从头部读取，不写死。
- `engine=auto`：依次 ngspice → LTspice → 内置行波法；输出 `engine/engine_requested/ngspice_available/ltspice_available`。

### 波形指标（`_wave_metrics`）

- 直流基准 `v_dc = Vcc·RL/(RL+Rs)`（不是尾部采样均值——欠阻尼尾部会被振铃污染）。
- `overshoot = (Vmax − v_dc)/v_dc`；`undershoot = (v_dc − 峰值后最低点)/v_dc`；`t50`（越过 0.5·v_dc）；`rise_10_90`；
  `ring_count`：越过 0.9·v_dc 后围绕 ±2%·v_dc 带的翻转次数；`meets_vinh = v_dc ≥ Vinh`；`v_tail` 另列供参考。

### findings 与阈值

| code | 级别 | 触发 | 含义 |
|---|---|---|---|
| `IBIS_OVERSHOOT` | P2 | overshoot > 20% | 失配/封装电感过冲，建议端接/调 Ron/减封装与负载电容 |
| `IBIS_RINGING` | P2 | ring_count ≥ 3 | 振铃明显，核对端接与阻抗匹配/缩短支线 |
| `IBIS_VIH_FAIL` | P1 | v_dc < Vinh | 直流高电平不足（分压/端接/驱动弱），detail 带 Vih 来源、Vcc、Rs、RL |

### 合成 IBIS 实测（`selftest_v18.py` 内置；OUT1: Ron 50 Ω、RT 110 ps、C_comp 2 pF、R_pkg 0.12 Ω、L_pkg 1.5 nH、C_pkg 0.4 pF）

| 工况 | 引擎 | Vdc (V) | Vmax (V) | overshoot | undershoot | t50 (ps) | rise10-90 (ps) | ring | findings |
|---|---|---|---|---|---|---|---|---|---|
| Z0=50, TD=500 ps, CL=2 pF, RL=1 MΩ | internal | 3.30 | 3.44 | 4.3% | 17.8% | 689.1 | 297.2 | 2 | — |
| 同上 | ngspice 47 | 3.30 | 3.47 | 5.0% | 16.0% | 709.1 | 269.2 | 2 | — |
| 同上 | LTspice 26.2.1 | 3.30 | 3.46 | 4.9% | 15.9% | 709.2 | 269.7 | 2（3021 点） | — |
| Z0=100 失配，CL=1 pF | internal | 3.30 | 4.65 | 40.8% | 16.0% | 671.1 | — | 2 | `IBIS_OVERSHOOT` P2 |
| RL=50 Ω 分压 | internal | 1.65 | — | — | — | — | — | — | `IBIS_VIH_FAIL` P1 |

三引擎趋势一致：ngspice 与 LTspice 互差 <0.2%（Vmax 3.47 vs 3.46 V、t50 709.1 vs 709.2 ps、rise 269.2 vs 269.7 ps），
internal 的 Vmax 低约 0.02 V、t50 早约 20 ps（不含封装 L + 数值耗散）。**三引擎算的是同一份线性化等效网表**，
一致只说明等效电路在三个求解器里数值收敛，不证明 IBIS 行为级正确；**只能在报告写“G3-lite 预判”**。

## 3. Touchstone → 回损/插损/群时延/TDR（`si_rf.py`）

- 读文件：内置解析（v1，1/2 端口，`# Hz|kHz|MHz|GHz S DB|MA|RI R z0`）；装有 **scikit-rf**（本机 2.3.0，`pip install --user scikit-rf`）
  时优先用 `rf.Network` 并**与内置解析逐点互校**（S11 幅度差 >1e-4 或点数不一致 → `warnings`，不静默）。
- 指标：`insertion_loss_db`（目标频点；无 bit_rate 时用最高频）、`return_loss_db`（目标点）与 `return_loss_worst_db`（带内最差）、
  `group_delay_ps = −dφ21/dω`（相位解缠，目标点 + 带内中位/最小/最大）、`insertion_loss_max_db`；`--bit-rate-gbps` 取 Nyquist=f/2。
- **TDR（由 S11，单端口径）**：
  1. 频域乘**半汉宁窗**（`w[0]=1` 保住 DC；剪掉高端截断振铃），共轭对称补负频（否则实部幅度折半）；
  2. 补零到 2 的幂做 IFFT → 实冲激 `h`；阶跃反射 `ρ[k] = 负时间半区基线 + Σ_{i≤k} h[i]`
     （零相位/电阻失配响应有一半能量落在周期延拓的 t<0 半区，不并入会把 75 Ω 显示成 61 Ω——v1.8 调试要点）；
  3. `Z(t) = Z0·(1+ρ)/(1−ρ)`，限幅 ±0.999；`t_step = 1/(N·Δf)`，输出 `z_max/z_min/t_at_*/z_tail_mean`（窗口默认 [3·dt, 0.5·T]）。
  - 频段不含 DC 时用首点实部外推并写 warning；仅适用于 S11（差分 TDR 需 Sdd11）；结果受带宽与窗宽影响，
    界面定位以实测 TDR 为准。
- 内置合成验证：时延线（250 ps）→ 群时延 250.0 ps、IL≈0、RL 60 dB；75 Ω 失配 → RL 13.98 dB、TDR 尾部 75.00 Ω；
  并联 0.5 pF → TDR 先下陷 45.10 Ω 再回到 50.00 Ω；直通 → 50.00 Ω 平直。numpy 缺失时用内置基 2 FFT（与 numpy 差 1.6e-14）。

## 4. 误差带基准（`si_baseline.py` / `si_golden.json`）

```bash
python scripts/si_baseline.py check           # 6 锚点：PASS 6，最大偏差 3.86%
python scripts/si_baseline.py list            # 只看锚点与来源
```

- 锚点结构：`{id, kind(single|pair|pair_identity), inputs, metric, reference 或 reference_gt, band_pct 或 abs_tol, ref_source, ref_grade, note}`。
- 规则：`dev% = (value−ref)/ref×100` 落在 `band_pct` 内才 PASS；恒等式用 `abs_tol`；带外输出 `OUT_OF_BAND` 且退出码 3。
- 当前 6 锚点与允许带：零厚微带 [−8,+4]%、35µm 微带 [−4,+10]%、35µm 带状线 [−6,+8]%、零厚带状线 [−8,+6]%、
  带状线 FEXT=0（±0.05）、微带 εeff,odd−εeff,even>0。**闭式解是 C 级参照，不代表场解是 A 级签核。**
- 扩展方法：有 HyperLynx/Sigrity 输出后，把「网名/叠层/线宽间距 → 工具输出 Z0/Zdiff/TDR 峰」作为新锚点写入
  （`ref_source` 写软件版本/求解器/报告文件名，`ref_grade` 写 C），并把允许带收紧到 ±3–5%；本包不内置任何未实际跑出的锚点。

## 5. HyperLynx DRC Free Edition 同规则互校（本机未安装；步骤供用户执行，脚本不伪造其输出）

- **获取**：Siemens 官网搜索 “HyperLynx DRC Free Edition Download”，填表注册后下载；免费版含 2D 场解与若干 DRC 规则，
  有交互界面/批处理入口，但**没有公开的 headless 全板 CLI 自动化文档**（本包 `si_engines.detect` 只做只读探测：
  `HYPERLYNX_DRC_ROOT` 或 `C:/Program Files/Siemens EDA` 等目录里出现 DRC 子目录才记 available，否则写“未检测到”）。
- **导出**：同一块板（EasyEDA 导出的 ODB++/IPC-2581 或 Gerber+叠层）在 DRC Free 中新建规则工程 → 运行 →
  导出违例报告（HTML/CSV/TXT）与叠层阻抗/场解数值。
- **同规则映射表（逐项比对，结果记入项目评审文件）**：

| 本包检查（等级） | DRC Free 对应规则/输出 | 比对方式 | 不一致时怎么判 |
|---|---|---|---|
| `RETURN_VIA`（A/C，回流孔 ≤0.5–1 mm / MIPI ≤30 mil） | “HS traces over gap in return path”/回流路径类 | 同一高速过孔，本包报“缺回流孔”数 vs DRC 违规数 | 本包基于坐标计数、DRC 基于网表/铜皮；以 DRC 原因为准并复核快照 |
| `DIFF_VIA_ASYM` / `DIFF_SKEW`（A/C） | “differential pair phase matching / length matching” | 差分对 P/N 过孔数、长度差、相位 | DRC 用传输时延/长度；本包 `--stackup` 给 ps 级，用 `timing_sim.pairs` 对照 |
| `DIFF_Z_DEVIATION`（C/D） | “Net impedance by tolerance”/叠层阻抗表 | 本包 `zdiff_field_ohm`（`--mtl`）vs DRC 阻抗 | 差值 > 5% 记入误差带；网格/阻焊建模差异要在报告写明 |
| `EDGE_CLEARANCE`（A/C，距板边 ≥5W） | 板边/铜边间距规则 | 段数 vs 违规线段 | 阈值不同先对齐 5W 口径 |
| `XTALK_5PCT` / `XTALK_MTL`（D 参考） | 串扰/间距规则（若版中有） | 候选对、NEXT 量级 | 阈值口径不同不做“谁对谁错”，只记录数值与模型差异 |
| `ACUTE_CORNER` / `IMPEDANCE_STEP`（A/C、A/C） | 蚀刻/线宽突变规则（若有） | 命中数 | 以 EDA 原生 DRC 为准时注明 |

- **记录模板**：

```
板名/版本 | 快照文件名 | 叠层文件名 | 本包命令（--stackup --simulate --mtl）| 日期
规则项 | 本包结论(数值/级别) | DRC Free 结论(违规数/截图) | 一致? | 处置(整改/改快照/记误差带)
```

- **付费试用基准**：Siemens 代理商（如 Sintecs）提供 30 天试用，可跑 LineSim/BoardSim 的 2D/3D 场解与 IBIS 眼图；
  若拿到输出，按 §4 扩展 `si_golden.json` 锚点（20–50 个网），把误差带从“闭式对照”升级为“闭式 + 商业工具对照”。
  **在此之前，本包任何输出都不得写成“与 HyperLynx 一致/通过签核”。**

## 6. 可选依赖与回退汇总

| 依赖 | 用途 | 缺失时行为 |
|---|---|---|
| Python 3.8+ 标准库 | 全部功能的保底路径 | 必装 |
| numpy | si_mtl 向量化（auto/fine/ultra）、si_rf 的 FFT | si_mtl 纯 Python SOR（cells≤5 + warning）；si_rf 内置基 2 FFT |
| scikit-rf | Touchstone 读取与互校 | 内置 v1 解析（1/2 端口） |
| ngspice 47 | IBIS 桥接的 SPICE 瞬态（auto 首选） | 依次尝试 LTspice，再退内置行波法（无损线，无封装 L） |
| LTspice 26+ | IBIS 桥接的第二 SPICE 引擎（三引擎互校） | 不参与其它功能；缺则用 ngspice 或内置行波法 |
| HyperLynx DRC Free / 商业版 | 同规则互校/基准导出 | 仅列步骤，不伪造输出 |

安装（用户级，不改包内文件）：`pip install --user numpy scikit-rf`；ngspice 解压后设 `NGSPICE_BIN`；
CI/受限环境设 `SI_IBIS_WORKDIR`。自测：`python scripts/selftest_v18.py`（54 项；ngspice/LTspice 缺失时对应项 SKIP，不计 PASS）。
