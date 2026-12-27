# ACCEPTANCE.md（目标验收表）· 可直接放进技能包仓库根目录

> 作品：PCB 工业级设计评审技能包（`pcb-industrial-design` v1.3.2 立项基准，**当前交付 v1.4.0**，见仓库根目录 `ACCEPTANCE.md`）　赛道：AI Agent 赛道
> 用法：把本文件另存为技能包根目录的 `ACCEPTANCE.md`，随每次 commit 更新「状态 / 证据」列。
> 状态取值：`已具备` / `部分具备` / `待补`；**未实测的一律写「待补」，不写「通过」**。

## 一、立项目标 → 验收项对照

| 编号 | 立项目标（报名简述承诺） | 可量化验收标准 | 验证命令 / 方法 | 当前状态（2026-12-25） | 证据 / 备注 |
|---|---|---|---|---|---|
| A1 | 固定流程：布局→布线→DFM→评审→改板 | `SKILL.md` 路由完整；10 篇 references、9 个脚本齐全；`repo_check.py` 通过 | `python scripts/repo_check.py` | 已具备 | 目录名须为 `pcb-industrial-design` 时 `REPO CHECK OK` |
| A2 | 先算后判：载流 / 阻抗 / 钢网面积比 | 三条命令输出与手册一致 | `pcb_calc.py current 20 --oz 1 --dT 10` → 1.46 A；`area 0.30 0.30 --t 0.12` → 0.62（不足 0.66）；`zdiff 10 9.7 8.283 4.4` → 127.9 Ω | 已具备 | 2026-12-25 本机复跑 |
| A3 | Gerber 独立几何核验（DRC 查不出的缺陷） | 真机 Gerber 上检出丝印∩开窗 / 钢网 / 阻焊 / 钻孔指标 | `gerber_check.py examples/555-breath-led/gerber --scale 50 --json check.json` | 已具备 | 555 板实测：55.880×21.844 mm；丝印∩开窗 2 簇 42 px 0.0168 mm²；阻焊/钢网匹配 54/54、11/11、25/25 |
| A4 | 嘉立创 EDA 实时读取与改板闭环 | `gateway ONLINE` → `probe` → `snapshot` → `drc` → 改 → `cycle` → `drc` → Gerber 重验，全程留日志 | `lc_gateway.py status/probe/snapshot/drc/cycle/gerber` + `pcb_audit.py` | **待补** | 当前本机 `gateway OFFLINE`（需在 EDA 顶部手动点「Run API Gateway → 开启桥接」）；此前用 `lceda-pro` CLI 独立验证过工程导出与 DRC 只读检查，但 `lc_gateway.py` 真机闭环尚未实测 |
| A5 | 个人习惯记忆按人隔离 | 自测 37 项全过；`show/remember/forget/export/import` 可用 | `python scripts/selftest_memory.py` → 37 passed | 已具备 | 纯标准库；不写进技能目录 |
| A6 | 跨 Agent / 多模型通用 | 同一作品版本 + 同一组样例，≥1 家模型实测；记录模型名+版本、命令、预期、实际 | 见 `VALIDATION.md` | **待补** | AI Agent 赛道硬要求「至少验证一家厂商」；当前尚无实测记录 |
| A7 | ≥3 个可运行测试案例 | 每个案例含安装步骤、运行命令、预期结果 | 案例 1：`repo_check` + `selftest_gateway` 40 + `selftest_memory` 37；案例 2：`pcb_calc` 三算；案例 3：555 板 `gerber_check`；案例 4：真机 `lc_gateway`（待补） | 已具备（案例 1–3） | 案例 1–3 已实跑；案例 4 随 A4 一起补 |
| A8 | 真实案例可复现 | ① RV1126BJ 底板 v20→v40 基线；② 555 呼吸灯板 | 555：打包 `examples/555-breath-led/`；RV1126BJ：按手册样例说明 | 部分具备 | 555 板已入本机、未入仓；且查出 4 项待整改（PROG 悬空 / CC 无 Rd / NE555 3.7V / 丝印压开窗 2 簇） |
| A9 | 开源合规、可复现安装 | Apache-2.0、NOTICE、DISCLAIMER、requirements.txt 齐全；`package.py` 可复现打包 | `python scripts/package.py` | 已具备（未打包发布） | 仓库尚未建立；`.gitignore` 已排除记忆文件与产物 |
| A10 | 演示视频与话题 | 视频含使用场景、操作演示、条件变化或异常处理、完成情况；仓库 README 与视频简介含 `#嘉立创EDA AI生态热身赛` | 录屏 90–120 秒；人工核对 | **待补** | 视频脚本见 `01_作品提交与555板指南.md` 第二节 |
| A11 | 真实连续提交记录 | GitHub 公开仓库，自报名起持续 commit | `git log` | **待补** | zip 无 `.git`；建议今天首个 commit，之后按功能小步提交 |

## 二、已知限制（随 README / 视频如实说明）

- 本技能不是一键自动布线器；布局/布线为「规则 + 配方 + 迭代复验」，改板须走 8 步闭环。
- 载流公式为 IPC-2221 保守初值（现行标准 IPC-2152），≥3 A 或内层主干需按 IPC-2152 / 板厂工具 / 热仿真复核；阻抗为工程近似，最终以板厂叠层复核为准。
- 不覆盖安规认证、SI/PI 场求解与热仿真；高压、射频、柔性、铝基、大电流板需按 `07-generality.md` 改造并请专业工程师复核。
- `lc_gateway.py` 真机闭环与多模型验证在提交前补实测；未跑通前不得在文档/视频中宣称「已验证」。

## 三、版本与证据更新方式

每次版本变更（`SKILL.md` 的 `metadata.version` + `CHANGELOG.md`）同步更新本表状态与证据路径；
测试输出放 `evidence/`（如 `evidence/2026-12-25_gerber_check_555.json`、`evidence/2026-12-25_selftests.txt`）。
