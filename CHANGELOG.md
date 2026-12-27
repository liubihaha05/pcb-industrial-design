# Changelog

本文件记录 `pcb-industrial-design` 技能包的主要变更。
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。
仓库标签格式：`vX.Y.Z`。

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
