# Changelog

本文件记录 `pcb-industrial-design` 技能包的主要变更。
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。
仓库标签格式：`vX.Y.Z`。

## [1.9.0] - 2027-01-02

### Added

- **LTspice 第三引擎（`scripts/si_ibis.py`）**：`detect_ltspice()`（显式路径 > `LTSPICE_BIN` > PATH > 用户级/系统安装目录）；
  `_ltspice_deck()` 生成与 ngspice 等价的网表（PWL 源、Rs、Cdrv、Lpkg/Rlink、`T1 n2 0 n3 0 Z0= TD=`、Rload、Cload、
  `.tran 0 tstop 0 dt`、`.options plotwinsize=0`）；`LTspice.exe -b deck.cir` 生成 `deck.raw`；
  `_parse_ltspice_raw()` 解析 UTF-16LE 头 + Binary 段（float64 时间 + float32 变量；自动兼容全 double / 全 float；拒绝 AC 复数与 ASCII raw）；
  `simulate_channel(..., engine="ltspice", ltspice_bin=None)`、`--engine ltspice`、`--ltspice-bin`；`auto` 顺序 ngspice → ltspice → internal。
- **三引擎互校（合成 IBIS 网表，OUT1）**：Vmax 3.44 / 3.47 / 3.46 V，overshoot 4.3 / 5.0 / 4.9%，t50 689.1 / 709.1 / 709.2 ps，
  rise 297.2 / 269.2 / 269.7 ps，ring 2/2/2（内置 / ngspice 47 / LTspice 26.2.1，3021 点，0.5 s）；ngspice 与 LTspice 互差 <0.2%。
- **`si_engines.py`**：`ENGINE_CATALOG` 增 `ltspice`（许可明确“免费闭源，不得再分发”）；`detect_engines()` 复用 `si_ibis.detect_ltspice()`；
  `detect` 文本摘要逐行输出引擎 可用/不可用 + 备注（JSON 仍保留 `engines` 全量）；`builtin_v18.si_ibis` 说明更新。
- **`selftest_v18.py`**：新增 `test_ltspice()` 6 项（网表生成、混合布局 raw、全 double raw、批处理瞬态与内置对照、探测/显式路径、CLI 端到端），
  合计 **54 项**；`skip()` 改为只计 SKIP 不计 PASS（此前会把 SKIP 同时计入 PASS，口径与文档不一致）。
- **文档**：`references/17` §2 增 LTspice 安装（官方 MSI 静默安装到用户目录）、命令行坑（`-Run` 对纯网表无效、`-version` 挂起、勿用 `-ascii`）、
  raw 记录布局、三引擎实测表；`references/14` 引擎矩阵与 §9 增 LTspice；`SKILL.md` 303 行、§7 第 19 个错（LTspice 非开源不得打包/三引擎一致≠签核）。

### Changed

- `metadata.version` / `si_profiles.json` `_meta.version` 升 `1.9.0`。
- `si_ibis.py` 输出增 `ltspice_available`；`detect` 同时返回 `ngspice_bin` 与 `ltspice_bin`；`_summary`/`limitations` 文案同步（封装 L 仅 ngspice/LTspice 含）。
- README 顶部改为 v1.9.0 更新段，v1.8.0 段保留为历史记录。

### Notes

- LTspice 为 Analog Devices 免费**闭源**软件（许可证禁止再分发），本包只探测并调用本机已安装副本，不打包、不反编译；CI 无 LTspice 时对应 3 项记 SKIP。
- 三引擎算的是同一份线性化等效网表，一致只证明等效电路在三个求解器里数值收敛，不证明 IBIS 行为级正确，仍不是签核。

## [1.8.0] - 2027-01-02

### Added

- **多导体 2D 准静态场解 `scripts/si_mtl.py`**：非均匀网格有限体积 + 红黑 SOR；导体矩形有限铜厚、微带阻焊层（厚度/εr）、
  均匀介质带状线（`h_mm`=上下参考面总间距 b）；单线 `analyze_single`（Z0/εeff/td/C/L）；对称耦合对 `analyze_pair`
  （Zeven/Zodd、**Zdiff=2·Zodd**、Zcommon、εeff_even/odd、kC/kL、NEXT_sat=¼(kC+kL)、FEXT_sat=¼|kL−kC|、饱和因子 min(1,2TD/tr)）；
  多攻击线 `analyze_xtalk`（逐条弱耦合 + 线性最坏叠加，含 note 说明非功率和）；numpy 向量化（fast/auto/fine/ultra），
  **缺 numpy 自动纯 Python 回退（cells≤5 + warning）**；CLI `single/pair/xtalk`。
- **`pcb_signal_check.py --mtl`（默认关闭）**：`si_timing.channel_simulate(..., mtl=True)` 用场解给 `zdiff_field_ohm` 并保留解析对照
  （`zdiff_est_ohm/zdiff_used_ohm/zdiff_source/zcommon_field_ohm/eeff_odd_field/k_c/k_l/next_sat_pct/fext_sat_pct/td_odd_ps/mtl`），
  `DIFF_Z_DEVIATION` 用场解值；新增 `_mtl_crosstalk` → `crosstalk_mtl{status,limit_next_pct,limit_fext_pct,limit_basis,rows,victims,over_limit,skipped}`
  与 finding `XTALK_MTL`（C/D；已知 RT 且 >1.5× → P1，否则 P2；无 RT 只报饱和上限且只 P2；受害网只取非 `generic_hs` 或 `--high-speed`；
  对内互补线剔除；5% 为 D 级参考阈值，档案键 `xtalk_next_max_pct`/`xtalk_fext_max_pct` 可覆盖）。
- **IBIS 解析 + 通道瞬态 `scripts/si_ibis.py`**：解析 `[Package]/[Pin]/[Model]/C_comp/Vinl/Vinh/[Voltage Range]/[Ramp]/[Pullup]/[Pulldown]/Clamp/Waveform/AMI`
  （`C_comp/C_pkg/C_pin` 无后缀默认 pF；Pin 级覆盖 Package；Ron 由 I-V 表 Vcc/2 取 |V/I|，RT 由 [Ramp] 得）；
  `driver_equiv` / `simulate_channel`；**内置行波法**（无损线、可选 attenuation_db、隐式端电容、`dt_s=dt·1e-12` 修正）
  与 **ngspice 桥接**（`ngspice_con -b`，deck 含封装 L，TEMP/TMP 指向工作目录，`NGSPICE_BIN`/`SI_IBIS_WORKDIR` 可配）；
  指标 Vdc（=Vcc·RL/(RL+Rs) 直流基准）/overshoot/undershoot/t50/rise10-90/ring_count/meets_vinh；findings `IBIS_OVERSHOOT`(P2>20%)、
  `IBIS_RINGING`(P2 ring≥3)、`IBIS_VIH_FAIL`(P1)；`engine=auto` 有 ngspice 用 ngspice。
- **Touchstone 后处理 `scripts/si_rf.py`**：内置 v1 解析（1/2 端口，Hz–GHz，DB/MA/RI）；scikit-rf 存在时优先读并逐点互校 S11（不一致写 warnings）；
  回损/插损（目标频点 + 最差/最大）、群时延（相位解缠 −dφ21/dω）、**TDR**（S11 半汉宁窗保 DC + 共轭对称补负频 + 补零 IFFT → 阶跃 ρ（并入负时间半区基线）→ Z(t)）；
  缺 numpy 用内置基 2 FFT；CLI `detect/s2p`。
- **误差带基准 `scripts/si_baseline.py` + `scripts/si_golden.json`**：6 个锚点（HJ 零厚/35µm 微带、Cohn 零厚/35µm 带状线、带状线 FEXT=0 恒等式 ±0.05、微带 εeff,odd<even），
  允许带逐条写明、带外 `OUT_OF_BAND`（退出码 3）；本机实测 6/6 PASS，最大偏差 3.86%；`external_evidence` 只记录 HyperLynx 56/70 ps 对照与 DRC Free 互校计划，不作可复现锚点。
- **`scripts/selftest_v18.py`（48 项）**：场解（铜厚/阻焊/带状线/恒等式/短线上限/三线叠加/纯 Python 回退/CLI）、IBIS（无后缀 pF、Pin 覆盖、两引擎、过冲/VIH finding 路径）、
  TDR 4 组 + skrf 互校 + 纯 Python FFT、误差带、`--mtl` 集成与默认兼容（CLI 端到端）；ngspice 缺失或受限时对应 2 项 SKIP（不计 PASS 结论）；纳入 `ci.yml`/`release.yml`。
- **文档**：新增 `references/16-multiconductor-2d.md`、`references/17-ibis-ngspice-skrf.md`（含 DRC Free Edition 同规则互校步骤、规则映射表、记录模板、付费试用扩锚点方法）。
- **引擎探测**：`si_engines.py` 模板加 `scikit-rf`、`hyperlynx_drc_free`；ngspice 探测复用 `si_ibis.detect_ngspice`；返回 `builtin_v18` 摘要。

### Changed

- `SKILL.md` 升级 `version: "1.8.0"`（301 行）：description/compatibility 增可选依赖与 v1.8 能力；路由表增 16/17 两行；铁律 4 增“场解/IBIS/TDR 都是模型结论，要写假设与误差带”；
  脚本段增 si_mtl/si_ibis/si_rf/si_baseline/selftest_v18 命令；速查卡增 4 行（多导体场解、串扰、IBIS、TDR）；§7 错误增 16/17/18 条；§9 增 `--mtl` 说明。
- `si_profiles.json` `_meta` 升 `1.8.0`，新增 `xtalk_defaults`（D 级 5% 参考，覆盖键 `xtalk_next_max_pct`/`xtalk_fext_max_pct`，单位说明加 `%`）。
- `si_timing.py`：新增 `_mtl_pair_params` / `mtl_pair`；`channel_simulate(..., mtl=False)`、`analyze_board(..., mtl=False)`；`summary_lines` 显示场解 Zdiff 与“（场解）/（解析）”。
- `pcb_signal_check.py` 版本说明同步；`analyze(..., mtl=False)` 末位可选参数（旧位置调用不变）；G3 owner 文案更新。
- `references/03/08/13/14/15` 各追加 v1.8.0 增补段；`README.md` 顶部改为 v1.8.0 段并同步结构树/计数/依赖/快速自检。
- `si_engines.detect` 的 HyperLynx 备注改为：未检测到目录时如实说明，不再固定写“检测到安装目录”。

### Fixed

- `si_mtl.py`：`_jacobi_eig` 对 pF 级矩阵未归一化导致耦合丢失（曾使 Zdiff=2·Z0）——按最大元素归一化后修复；`_matrix_summary` 的 `eeff` 列表覆盖单线标量字段 → 改名 `eeff_by_line`；
  `td = length·√εeff/c` 单位换算 ×1e12 → ×1e9（曾使短耦合线饱和因子恒为 1）。
- `si_ibis.py`：`[Package] C_pkg` 与 `[Pin] C_pin` 改用 `_pf_value`（无后缀按 pF）；`IBIS_OVERSHOOT` 引用的旧字段 `v_steady_v` → `v_dc_v`；
  内置行波法电容 `C/dt` 的 ps→s 换算修复；过冲/下冲/振铃基准改为直流 `v_dc`（避免欠阻尼尾部污染）。
- `si_rf.py`：TDR 的 Hann 窗改为半汉宁（`w[0]=1` 保 DC）；由复 IFFT 改共轭对称补负频；并入负时间半区基线（否则 75 Ω 失配被显示为 61 Ω）。

### Notes

- 本机 Windows / Python 3.13.14 实测（2027-01-02）：`selftest_v18` **48/48**；回归 `selftest_signal` 69/69、`selftest_engines` 35/35、`selftest_timing` 66/66、`selftest_memory` 37/37。
- 实时板（`--stackup --simulate`）默认参数与 v1.7 逐字段一致：门禁 `BLOCK (P0=5, P1=4, not_applicable=9)`；`--mtl` 下 D0 Zdiff 99.0 Ω（解析 103.1）、D1 83.1 Ω（P1）、FEPHY_RX 94.8 Ω（解析 106.1）、
  串扰 13 对候选 / 5 个真高速受害网、NEXT 最坏 0.95%、无新增告警，门禁不变，耗时约 1.4 s。
- 可选依赖未打包：本机 numpy 2.5.5、scikit-rf 2.3.0（`pip --user`）、ngspice 47（解压于工作区 `tools/ngspice`，不进 git/zip）；**HyperLynx DRC Free Edition 未安装**，互校步骤见 `references/17` §5，包内不伪造其输出。

## [1.7.0] - 2026-12-30

### Added

- **真实叠层 ps 级电气时延**：`scripts/si_timing.py`（纯标准库）——叠层归一化 `normalize_stackup`（铜层/平面/微带/带状线/参考面/告警）、
  逐层 `layer_transmission`（Hammerstad-Jensen 含铜厚 + 2D 场解交叉核对，`td(ps/mm)=3.3356·√εeff`）、
  过孔模型 `via_delay_ps`（孔桶 + 焊盘电容加载，`C_via=1.41·εr·D1·T/(D2−D1)`，本板 25.66 ps/孔）、
  逐网汇总 `net_timing`、`lane_skew_report`（按 `CLK` / `D\d+` 成组，lane 相对 CLK 的 Δps 与 `≤0.075 UI` 判据）、
  `channel_simulate`（Zdiff 估算、奈奎斯特插损/回损、阶跃眼高）、`analyze_board` 与 `summary_lines`。
- **`si_timing.py` 接入主审查器**：`pcb_signal_check.py` 新增 `--simulate`；`--stackup` 支持嘉立创 `getStackup` 原始 JSON；
  差分对 `detail[].skew_ps` 改为**电气时延差**（保留 `skew_len_ps` 旧线长口径），新增 `timing_sim` 输出段与
  `LANE_CLK_SKEW`（P0）、`DIFF_SKEW` 按接口档案 basis 定级（A/C → P0；D 级 → P1 并标“参考值”）、`DIFF_Z_DEVIATION`（P1/P2 不确定带）、`CHANNEL_LOSS` / `CHANNEL_RETURN_LOSS` / `EYE_HEIGHT_EST_LOW`（P1）。
- **实时抓叠层**：`lc_gateway.py stackup [out.json]` 调 `getStackup` 输出 `stackup.json`（13 层对象 / 总厚 / 单位）。
- **接口档案扩充**：`si_profiles.json` 各档案补 `bit_rate_gbps`；`mipi_csi` / `mipi_dsi` 增 `lane_skew_ui: 0.075`（AMD UG863）；
  新增 `eth_mdi` 档案（D 级，对内 50 ps）与 `FEPHY_RX/TX` 网络规则；共 12 个档案。
- **`references/15-board-timing-sim.md`**（10 节）：为什么线长不够、公式与依据、叠层归一化规则、实操命令、
  RV1126BJ 实测案例、输出字段与门禁、与 HyperLynx 对应/差距、局限、常见误区、接外部仿真结果。
- **`scripts/selftest_timing.py`**（66 项自测，临时目录；合成板几何照搬本板），纳入 CI / Release 工作流。

### Changed

- `SKILL.md` 升级 `version: "1.7.0"`：description 增 ps 级时延 / lane-to-clock / 通道仿真与 `si_timing` 触发词，路由表、
  铁律 4、脚本命令、速查卡、§7 错误 #15（只用线长 mm 判等长）与 §9 桥接重启说明同步；标题条数修正为 15。
- `references/13`（§3 第 5/12 行、§6 MIPI + `eth_mdi`、§9 实测摘录、§11 命令与 `timing_sim` 字段）、
  `references/14`（§0 文件数 + `si_timing` 定位、§4 方法表、§5 命令、§6 工作流）、
  `references/03`（Step 4 命令、§2 第 9 项、§3 门禁 5、§4 判据 19）、`references/08`（§5 差分公式修正、§11 v1.7.0 依据表）同步。
- `README.md` 顶部集中更新段改为 v1.7.0，结构与计数同步为 42 文件（15 references + 17 scripts）、`selftest_timing` 加入快速自检；
  `ci.yml` / `release.yml` 加入时序自测步骤。

### Notes

- 本机 Windows / Python 3 实测（2026-12-30）：`repo_check` 通过、`selftest_timing` **66/66**、`selftest_signal` 69/69、
  `selftest_engines` 35/35、`selftest_gateway` 40/40、`selftest_memory` 37/37。
- 嘉立创真机：网关 ONLINE（13 工具），工程 `RV1126BJ核心板` 实时快照 1164 线 / 358 孔 / 579 盘 / 110 器件，
  `getStackup` 13 层 62.447 mil = 1.586 mm，实时 DRC TOTAL 0 / UNROUTED 0。
- 真实板输出：层时延 L1 6.03 / L16 7.02 ps/mm、过孔 25.66 ps/孔；MIPI_CSI_RX0 CLK 29.5 ps →
  **D0 +56.3 ps、D2 +70.2 ps**（限 0.075 UI = 50 ps @1.5 Gbps，与 HyperLynx 56 / 70 ps 吻合）、D1 +3.4 ps、D3 0.0 ps；
  FEPHY_RX 对内电气偏斜 **93.9 ps**（旧线长口径 43.9 ps；eth_mdi 档案为 D 级参考值，按纪律只记 P1 并标注依据，不冒充 A 级红线）；通道 8 对 Zdiff/插损/回损/眼高（D1 83.7 Ω 记 P2）；
  门禁 **BLOCK（P0=5, P1=4, not_applicable=9）**。
- **边界**：真机 HyperLynx 未由本技能调用；G3-lite 不含 3D 过孔/连接器/封装、IBIS-AMI/均衡/抖动、阻焊/玻纤；Zdiff 为耦合近似
  （±10% 不确定带只记 P2）；G4 测试条/TDR/VNA 未做；GitHub Actions 未实跑。

## [1.6.0] - 2026-12-30

### Added

- **内置 G3-lite 数值预仿真引擎**：`scripts/si_engines.py`（纯标准库）实装 2D 准静态有限差分场解 Z0/εeff/C/L、
  频变 RLGC（集肤 + 介质损耗）→ S21 插损/回损/群时延/阶跃与眼高估算、PDN 阻抗谱与反谐振峰、
  过孔残桩 1/4 波谐振与 `20%×RT` 时延判据；无第三方依赖、无外部软件即可给出具体数字反馈。
- **外部 SI/PI 引擎探测与桥接**：`si_engines.py detect` 只读探测 HyperLynx、openEMS、ngspice、SignalIntegrity、
  PyBERT、SPIKE、PCBPhys、kisi（含许可与资格边界）；`touchstone` 解析 `.s2p`（MA/DB/RI）、
  `bridge` 提取 HyperLynx HTML/TXT 定量指标与证据行；未识别输出 `not_applicable`，绝不判 PASS。
- **与 14 类审查统一门禁合并**：`pcb_signal_check.py` 新增 `--s2p` / `--engine-report`，把桥接指标与发现合并进
  `findings` 和 `gate_decision`，并按接口档案带入损耗预算。
- **`references/14-si-engines.md`**（8 节）：HyperLynx 官方自动化边界、开源引擎能力与许可/成熟度矩阵、
  内置方法精度实证、三层组合工作流、诚实边界与依据来源。
- **`scripts/selftest_engines.py`**（35 项自测，临时目录），纳入 CI / Release 工作流。

### Changed

- `SKILL.md` 升级 `version: "1.6.0"`，同步 description、路由表、铁律 4、命令清单、阈值速查卡与 §7 错误 #14
  （标题实际条数同步修正为 14）；`README.md` 顶部新增 v1.6.0 更新与实测表；CI / Release 加入新自测。

### Notes

- 本机 Windows / Python 3 实测：`repo_check` 26 项通过、`selftest_engines` 35/35、`selftest_signal` 69/69、
  `selftest_gateway` 40/40、`selftest_memory` 37/37；场解 Z0 对 Hammerstad 偏差 2.9%、对 Cohn 2.7%；
  PDN 单电容解析核对 <0.05%；桥接合并后门禁可升级为 `BLOCK`。
- **HyperLynx 与开源求解器均不打包进 Skill**；真机引擎未实跑，桥接用合成 Touchstone/报告自测。
  内置 G3-lite 不替代全波 3D 场求解、IBIS-AMI 合规眼图与 G4 板厂测试条/TDR/VNA/EMC。

## [1.5.0] - 2026-12-30

### Added

- **企业级高速 / 普通信号线 14 类审查器**：`scripts/pcb_signal_check.py` 从 v1.4.0 的 5 项几何预筛重构为
  14 类 SI/PI 维度（阻抗与叠层、拓扑与端接、回流与跨分割、串扰定量、差分对称与偏斜、过孔与残桩、
  拐角与容性突变、损耗与材料、蛇形等长、支线 stub、板边与 EMC、时序与等长分组、电源完整性 PI、
  四道签核闸与证据链），保留 v1.4.0 旧 JSON 键兼容。
- **上升时间定量判据（Bogatin 第三版）**：`RT ≈ 0.1/fclk`、`BW = 0.35/RT`、FR-4 前沿空间延伸
  `L_front = RT×152.4 mm`、无端接近似 `Len_max ≈ 25.4×RT mm`、`TD > 20%×RT` 需端接、
  NEXT 饱和长度 `0.5×L_front`；50 Ω 微带/带状线 NEXT/FEXT 表；90° 拐角 `Ccorner ≈ 2w fF`
  与 `C < 0.004×RT ns`；桩线时延 `< 20%×RT`；板边 ≥5W；PDN 目标阻抗。
- **`scripts/si_profiles.json`**：11 个接口规范档案（`mipi_csi`、`mipi_dsi`、`usb2`、`usb3`、
  `pcie_g4`、`pcie_g5`、`hdmi`、`ddr4`、`ddr5`、`lvds`、`generic_hs`）与网络名正则匹配；
  控制器原厂 Design Guide 优先。
- **四道签核闸与门禁裁决**：G1 原生 DRC/UNROUTED → G2 几何与协议预筛 → G3 2D/3D 场求解 +
  IBIS-AMI 眼图/抖动 + PDN 阻抗 → G4 板厂叠层/阻抗测试条 + TDR/VNA 实测；输出
  `BLOCK` / `CONDITIONAL` / `PASS_WITH_GAPS` 与 `not_applicable` 清单。
- **`references/13-enterprise-si-review.md`**：11 节企业级审查总手册，含 Bogatin 附录 A 102 条 /
  附录 B 100 条到本技能的落地映射、普通低速信号审查规则、标准/原厂指南/论坛/视频/开源调研摘录、
  常见误区与实操命令。
- `scripts/selftest_signal.py` 从 30 项扩充到 **69 项**（新增 Bogatin 时序与串扰表、接口档案、
  14 类判据、CLI 参数、错误码与几何样例）。

### Changed

- `SKILL.md` frontmatter 升级 `version: "1.5.0"`，同步 `description`、`compatibility`、路由表、
  铁律 4、脚本命令、阈值速查卡与 §7 错误 #13（只用差分等长代替高速审查）。
- `references/02-routing.md` §3.4、`references/03-review-checklist.md` §3 第 5/6 项与 Step 3/4、
  §4 信号判据、`references/08-standards-bibliography.md` §10、`references/12-si-detection.md`
  全面对接企业级 14 类审查与四道闸。
- `README.md` 顶部新增 v1.5.0 集中更新段与实测验证表；`.github/workflows/ci.yml` 自测标签更新为 69 checks。

### Notes

- 本机 Windows / Python 3 实测：`repo_check` 通过、`selftest_gateway` 40/40、`selftest_memory` 37/37、
  `selftest_signal` 69/69；企业级 MIPI 样例检出 `PLANE_SPLIT`/`RETURN_VIA`/`VIA_STUB`/`DIFF_SKEW`/
  `IMPEDANCE_STEP`/`CORNER_CAP`/`EDGE_CLEARANCE`，门禁 `BLOCK`（P0=4、P1=2、not_applicable=5）；
  1164 段合成板约 1.78 s。
- 未验证项同 v1.4.0：真机 AD/Cadence 导出、真机嘉立创在线闭环、GitHub Actions 三平台矩阵；
  且 G2 预筛不替代 G3 场求解 / IBIS-AMI / PDN 仿真与 G4 测试条 / TDR/VNA/EMC 实测。

## [1.4.0] - 2026-12-27

### Added

- **Altium Designer / Cadence Allegro / KiCad 适配**：`scripts/pcb_import.py` 支持 IPC-2581（AD 常见 `.cvg`）、
  CSV、JSON → 统一快照，直接对接 `pcb_audit.py` 与 `pcb_signal_check.py`；新增
  `references/11-ad-cadence-adaptation.md`（导出菜单、字段映射、单位核对与能力边界）。
- **信号线稳定性几何预筛**：`scripts/pcb_signal_check.py` 检测 3W 长距离并行串扰、线宽突变/阻抗不连续、
  差分对宽度与 skew、高速换层过孔 1 mm 内 GND 回流孔；缺平面/叠层/板框时明确输出 `not_applicable`。
- **阻抗公式交叉核对**：`pcb_calc.py` 新增 `compare`（HJ 1980 / Wheeler-Wadell / Hammerstad 双分支 /
  IPC-2141A 与两种差分耦合项）与 `stripline`（对称带状线）子命令，附适用范围与色散提醒。
- `references/12-si-detection.md`：阻抗公式、串扰、回流不连续、阻抗不连续的论文/标准依据与 GitHub 开源项目对照；
  `references/08-standards-bibliography.md` §9 增补 10 条依据。
- `scripts/selftest_signal.py`（30 项自测，临时目录），并加入 CI / Release 工作流。

### Changed

- `SKILL.md` frontmatter 更新 `description`、`compatibility` 与 `version: "1.4.0"`；路由表、脚本清单、
  阈值速查卡与 §9 接入说明同步更新。
- `README.md` 与 `.github/workflows/ci.yml` / `release.yml` 同步新功能与自测。

### Notes

- IPC-2581 导入与信号预筛已用合成样例自测（30/30）及 1164 段合成板性能验证（0.58 s）；
  **真机 Altium Designer / Cadence 导出未在公开环境实测**，首次使用须按 `11` §4 核对单位与图元数量。
- 本版本不提供 AD/Cadence 的直接改板接口；实时改板仍仅限嘉立创 EDA Pro 网关。

## [1.3.2] - 2026-12-25

### Added

- GitHub 发布标准文件：`LICENSE`（Apache-2.0）、`NOTICE.md`、`DISCLAIMER.md`、`CONTRIBUTING.md`、`SECURITY.md`、`CHANGELOG.md`。
- GitHub 协作与自动化：`.gitignore`、`.github/workflows/ci.yml`（Windows/Linux/macOS × Python 3.8/3.12 矩阵）、
  `.github/workflows/release.yml`（tag 打包 + 生成 Release 附件）、Issue/PR 模板。
- `requirements.txt`（仅 `gerber_check.py` 需要 Pillow）。
- `scripts/repo_check.py`：发布门禁（Agent Skills frontmatter、行数上限、引用完整性、隐私/产物残留检查）。
- `scripts/package.py`：可复现打包（`dist/*.zip`、`*.skill`、`SHA256SUMS.txt`）。
- `SKILL.md` frontmatter 增加 `license: Apache-2.0`。

### Changed

- 脱敏公开文档中的个人路径、示例用户名与项目 UUID；示例画像改为通用 `alice` / `DEMO-*`。
- README 重构为公开发布版：补充目录、安装、验证、许可证、致谢、贡献、安全与版本记录章节；
  移除仅存在于作者本机工作区和私有工程的文件引用。

### Fixed

- 无功能代码改动（仅新增发布脚本）。

## [1.3.1] - 2026-12-25

### Fixed

- `pcb_audit.py`：面对缺少 `lines/vias/pads/comps` 或四项全空的快照，不再静默输出“0 线段 / 0 过孔”并以 0 退出；
  现在给出“快照格式不符 / 快照为空”提示并返回退出码 1。
- `pcb_memory.py`：`--category` 只接受固定取值列表，非法值由参数解析直接报错（退出码 2），不再静默归类为 `other`。
- 全部脚本在管道/被其他 Agent 捕获时强制以 UTF-8 输出，避免非中文 locale 下乱码。

### Added

- `references/10-memory-protocol.md` §11：无本地脚本执行能力的平台（网页版/纯 API）的记忆兜底流程与边界声明。
- 自测扩展：`selftest_gateway.py` 40 项、`selftest_memory.py` 37 项。

## [1.3.0] - 2026-12-25

### Added

- `references/09-mid-level-autonomy.md`：中级 Layout 独立工作法（叠层决策、电源树与热回路、差分细则、铺铜缝合、
  丝印/阻焊冲突消解、瓶颈专检、黄金样本法、L1/L2/L3 授权、交板前 12 项预检）。
- `references/10-memory-protocol.md`：按人隔离的个人习惯记忆协议。
- `scripts/pcb_memory.py`：个人习惯记忆（`show/remember/hit/forget/project/log/export/import/doctor/profiles`，纯标准库）。
- `scripts/selftest_memory.py`：记忆系统自测（临时目录，不触碰真实画像）。
- `SKILL.md` §0 新增“第 0 步读记忆”，§7 新增第 12 条。

## [1.2.1] - 2026-12-25

### Fixed

- `gerber_check.py`：钢网层（GTP）改用独立判据——只判“多出/过大”；1:1、内缩与网格/分割开孔按正常处理，
  不再误报。阻焊层（GTS/GBS）保留“多出/过小/超大”判据。
- `lc_gateway.py`：离线时各子命令优雅输出 `gateway OFFLINE` 并返回退出码 1，不再抛 traceback；
  `unrouted()` 失败返回 `(-1, [])`，`drc` 失败返回 `total=-1`。
- `SKILL.md` §7 标题条目数由 10 更正为 11。

### Added

- `lc_gateway.online()` 探测器；`pcb_audit.py` 离线/错误输入退出码 1。
- `selftest_gateway.py` 扩展至 37 项（失败返回、离线 CLI、输入校验）。

## [1.2.0] - 2026-12-25

### Added

- `references/08-standards-bibliography.md`：A/B/C/D 依据分级、标准/书籍/应用笔记清单、阈值逐条溯源、
  6 条已过时或有争议规则。
- `SKILL.md` §6 阈值表增加“依据（级）”列；§7 增加第 11 条“不得把经验值写成标准”。

### Changed

- §1 “五条工程铁律”明确为流程纪律而非电气标准；IPC-2221 载流公式标注为保守初值（现行 IPC-2152）。
- 修正钢网面积比建议、阻抗数值与交叉引用。

## [1.1.0] - 2026-12-25

### Changed

- 按 Agent Skills 规范收紧 frontmatter（`name` / `description` ≤1024 字符 / `compatibility` / `metadata`）。
- 补齐 `references/07-generality.md` 与 `scripts/lc_gateway.py`（嘉立创 EDA Pro Run API Gateway 客户端）、
  `scripts/pcb_audit.py`、`scripts/selftest_gateway.py`。

## [1.0.0] - 2026-12-25

### Added

- 首次整理：`SKILL.md` + `references/01`–`06` + `scripts/pcb_calc.py`、`gerber_check.py`。
- 来源：4 层 RV1126BJ 核心板底板 v20→v40 的布局、布线、DFM 与量产终检流程。
