# 目标验收表（参赛版）

> 参赛话题：#嘉立创EDA AI生态热身赛
> 作品：`pcb-industrial-design` PCB 工业级设计评审技能包 v1.9.0（可移植 `SKILL.md` 形态，可适配包括 DSH 在内的多种 Agent）
> 赛道：AI Agent 赛道（Agent / Skill / Workflow）
> 更新：2027-01-02

## A. 立项目标 → 交付物 → 验收方式

| # | 立项目标（来自报名简述） | 交付物 | 验收命令 / 证据 | 预期结果 | 状态 |
|---|---|---|---|---|---|
| A1 | 把布局/布线/DFM/评审/改板规则固化为固定顺序、硬阈值、带依据等级（A 标准 / B 板厂 / C 应用笔记 / D 经验值）的知识库 | `SKILL.md` + `references/01~17`（17 篇，在 v1.4.0 基础上新增真实叠层时序、企业级 SI 审查、多导体 2D 场解、IBIS/Touchstone 与三引擎互校） | `python scripts/repo_check.py` | `REPO CHECK OK: 26 项检查通过`（SKILL.md 303 行 / references 17 篇 / scripts 21 个 / 扫描文本 54 个） | ✅ 已交付并自检通过 |
| A2 | 评审清单：12 项投板门禁、25+ 硬判据、DRC 查不出的 15 类可制造性/可靠性缺陷、100 分评分卡 | `references/03-review-checklist.md`、`references/04-dfm-gerber.md`、`references/06-report-templates.md` | 文档审阅 | 条款、阈值、依据等级齐全 | ✅ 文档已交付；⚠️ 555 案例只执行了 DRC/Gerber/网表项，未做 100 分完整评分卡 |
| A3 | 可运行脚本：载流/阻抗（含多模型交叉核对）/钢网计算、Gerber 独立核验、EDA 网关审计、AD/Cadence/KiCad 导入、信号线稳定性几何预筛、真实叠层 ps 级时序、多导体 2D 场解、IBIS+内置/ngspice/LTspice 三引擎瞬态、Touchstone/TDR、误差带基准、个人习惯记忆、打包与发布检查 | `scripts/*.py`（21 个） | 见 `VALIDATION.md`：`repo_check.py`（26 通过）、`selftest_gateway.py`（40）、`selftest_memory.py`（37）、`selftest_signal.py`（69）、`selftest_timing.py`（66）、`selftest_engines.py`（35）、`selftest_v18.py`（PASS 52 / FAIL 0 / SKIP 2，缺可选引擎时 SKIP）、`pcb_calc.py` 实算、`gerber_check.py` | 自检全过；数值可复算 | ✅ 实测通过 |
| A4 | 改板 8 步闭环：备份 → 干跑 → 应用 → 读回 → 重开 → DRC → Gerber → 复验 | `SKILL.md` 流程 + 真实案例 `examples/555-breath-led/` | `examples/555-breath-led/README.md`；`gerber_check_before.json` → `gerber_check_after.json`；保存-关闭-重开后 PCB DRC 0 / UNROUTED 0 | 改板后复验归零且不是缓存 | ✅ 在 555 板上真机完成（含用户授权后的原理图补件：R4/R5/R6/C4 + TLC555） |
| A5 | 能抓出 EDA DRC 查不出的缺陷（差异化核心） | `scripts/gerber_check.py` | 555 板整改前：`overlaps.丝印∩阻焊开窗(顶层)` = 2 簇 / 42 px / 0.0168 mm²，而当时 EDA DRC = 0 | 独立检出并给出坐标与面积 | ✅ 实测复现；整改后为 0 簇 |
| A6 | 跨 Agent / 宿主可移植（SKILL.md 通用，不绑定单一模型） | 根目录 `SKILL.md` + `references/` + `scripts/` + `README.md` 的宿主适配章节 | `python scripts/repo_check.py`；按 `README.md` 将本目录载入支持 `SKILL.md` 的任意 Agent | 26 项检查通过；可适配 WorkBuddy / TRAE / DSH 等客户端 | ✅ 技能包已交付；在 WorkBuddy 中实跑并通过 |
| A7 | 多模型兼容性验证记录（至少 1 家厂商，注明模型名+版本、样例、预期、命令） | `VALIDATION.md` + 本仓库证据 | 见 `VALIDATION.md` | 同一作品版本 + 同一组样例实测 | ⚠️ 已记录 **1 家厂商（DeepSeek）**；其余厂商待实测补充，不虚报 |
| A8 | GitHub 公开仓库 + 中文 README + 验收表 + ≥3 个可运行案例 + 连续真实提交 | 本公开仓库；`README.md` 顶部含话题；本文件；`examples/555-breath-led/`；`CHANGELOG.md` / git 历史 | 仓库公开可访问；案例命令见 `README.md` 与 `examples/555-breath-led/README.md` | 评委可照命令复现 | ✅ 仓库与案例已就绪；提交记录自 2026-12-25 起持续更新（截止 2027-02-12，非临近截止一次性上传） |
| A9 | 项目演示视频（真实操作，带统一话题） | 演示视频（B 站已发布）：https://www.bilibili.com/video/BV1Gh2KzuEGv/ | 发布时标题/简介完整保留 `#嘉立创EDA AI生态热身赛` | 评审期内可正常查看 | ✅ 已发布（2026-12-29，94 秒 1080p，真实录屏 + 中文字幕/转场/BGM；标题与简介含赛事话题） |

## B. 案例清单（≥3 个可运行测试案例）

| 案例 | 内容 | 运行命令（在仓库根目录） | 预期结果 |
|---|---|---|---|
| 案例 1 | 技能包发布门禁 + 网关/记忆/导入信号自测 | 在仓库根目录运行 `python scripts/repo_check.py`、`python scripts/selftest_gateway.py`、`python scripts/selftest_memory.py`、`python scripts/selftest_signal.py` | `REPO CHECK OK: 26 项检查通过`（SKILL.md 303 行 / references 17 篇 / scripts 21 个）；`40 passed`；`37 passed`；`69 passed` |
| 案例 2 | 载流 / 钢网面积比 / 差分阻抗与多模型交叉核对实算 | `python scripts/pcb_calc.py current 20 --oz 1 --dT 10`；`... area 0.30 0.30 --t 0.12`；`... zdiff 10 9.7 8.283 4.4`；`... compare 10 9.7 4.4 --s 8.283`；`... stripline --help` | 20 mil ≈ 1.46 A；面积比 0.62 不足（建议 t≤0.11 mm）；Zdiff ≈ 127.9 Ω（Z0=64.7）；HJ1980 / Wheeler-Wadell / Hammerstad / IPC-2141A 多模型并列输出 |
| 案例 3 | 555 呼吸灯板 Gerber 独立几何核验（含整改前后对比） | `python scripts/gerber_check.py examples/555-breath-led/gerber --scale 50 --json check.json` | 板框 55.880 × 21.844 mm；三处丝印重叠均为 0 簇 / 0 px |
| 案例 4 | 真机 EDA 网关只读核验（需在 EDA Pro 顶部手动开启 Run API Gateway） | `python scripts/lc_gateway.py status` / `drc` | `gateway ONLINE, tools: 13`；PCB 页 `TOTAL 0` |
| 案例 5 | v1.4.0 新增：IPC-2581/CSV/JSON 统一快照导入 + 信号线稳定性几何预筛 | `python scripts/selftest_signal.py`（69 项合成样例自测）；`python scripts/pcb_import.py --help`；`python scripts/pcb_signal_check.py --help` | `SELFTEST SIGNAL: 69 passed, 0 failed`；3W 串扰 / 线宽突变 / 差分 skew / 回流孔预筛与多模型阻抗核对均可复算 |
| 案例 6 | v1.7–v1.9 新增：真实叠层 ps 级时序、多导体 2D 场解、IBIS 三引擎瞬态与误差带基准 | `python scripts/selftest_timing.py`；`python scripts/selftest_engines.py`；`python scripts/selftest_v18.py`；`python scripts/si_baseline.py check`；`python scripts/si_engines.py detect` | `66 passed` / `35 passed` / `PASS 52 / FAIL 0 / SKIP 2`（缺 ngspice/LTspice 时 SKIP，不计 PASS）；误差带 6/6 PASS、最大偏差 3.86%；只读探测本机已安装引擎，缺项自动回退 |

## C. 已知边界（如实声明）

1. 555 板的功能整改（R4/R5/R6/C4 与更换 TLC555）是按用户明确授权改原理图完成的，全部器件取自 EDA 内置立创商城库；技能全局规则默认仍不自动改原理图。
2. 555 板 LED 为约 8.3 s 周期慢闪，不是平滑呼吸渐变。
3. 本技能包为跨 Agent 可移植的 `SKILL.md` 形态，可适配包括 DSH 在内的多种 Agent；不同宿主的脚本路径与工具注册方式以各宿主约定为准。
4. 技能中 D 级经验阈值不构成“不符合标准”的结论，也不能替代板厂工艺签核、SI/EMC/安规认证。
5. v1.4.0 的 IPC-2581 导入与信号线稳定性预筛已用合成样例自测（69/69）及 1164 段合成板性能验证（约 0.6 s），但真机 Altium Designer / Cadence 导出与在线闭环尚未实测；首次使用须按 `references/11` §4 核对单位与图元数量，且 AD/Cadence 只做审计核验、不提供直接改板接口。v1.7–v1.9 新增的 2D 场解、IBIS 三引擎瞬态与 Touchstone/TDR 属 G3-lite 预判，不是 G3 全波 3D 场求解 / IBIS-AMI 合规眼图，也不是 G4 板厂测试条与 TDR/VNA/EMC 实测；LTspice 为 Analog Devices 免费闭源软件，本仓库仅探测并调用本机已安装副本，不打包、不反编译。
6. 演示视频已于 2026-12-29 发布到 B 站（BV1Gh2KzuEGv），参赛作品表单已同步提交（见 A9 与 `VALIDATION.md` 第 3 节）；后续版本更新将同步更新本表与视频说明。
