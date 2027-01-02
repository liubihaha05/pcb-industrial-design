# 模型验证记录（VALIDATION）

> 参赛话题：#嘉立创EDA AI生态热身赛
> 口径：同一作品版本 + 同一组测试样例；同一厂商只计一次；**只记录实际跑过的结果**，未跑的写「未验证」。

## 1. 已验证厂商

| 厂商 | 模型名称及版本 | 宿主 / 环境 | 作品版本 | 测试样例 | 运行命令 | 预期结果 | 实际结果 | 日期 / 证据 |
|---|---|---|---|---|---|---|---|---|
| DeepSeek | **DeepSeek-V4.1-Flash** | WorkBuddy（Windows，Python 3.13） | skill `v1.9.0`（2027-01-02） | 案例 1、2、6（见 `ACCEPTANCE.md` B 节） | `python scripts/repo_check.py`；`python scripts/selftest_signal.py`；`python scripts/selftest_v18.py`；`python scripts/pcb_calc.py zdiff 10 9.7 8.283 4.4`；`python scripts/gerber_check.py examples/555-breath-led/gerber --scale 50` | `REPO CHECK OK`；自测全过；数值可复算；Gerber 0 簇 | `REPO CHECK OK: 26 项检查通过 \| SKILL.md 303 行 \| references 17 篇 \| scripts 21 个 \| 扫描文本 54 个`；`SELFTEST SIGNAL: 69 passed, 0 failed`；`selftest_v18: PASS 52 / FAIL 0 / SKIP 2`（缺可选引擎时 SKIP 不计 PASS）；`Zdiff ≈ 127.9 Ω（Z0=64.7）`；顶层丝印∩阻焊开窗 `0 簇 / 0 px / 0.0000 mm²` | 2027-01-02（本版仓库实测） |
| DeepSeek | **DeepSeek-V4.1-Flash** | WorkBuddy（Windows，Python 3.11，Pillow 12.2） | skill `v1.4.0`（2026-12-27） | 案例 1、2、5（见 `ACCEPTANCE.md` B 节） | `python scripts/repo_check.py`；`python scripts/selftest_signal.py` | `REPO CHECK OK` + 新增自测全过 | `REPO CHECK OK: 26 项检查通过 \| SKILL.md 251 行 \| references 12 篇 \| scripts 12 个 \| 扫描文本 40 个`；`SELFTEST SIGNAL: 30 passed, 0 failed`；`selftest_gateway.py` 40 passed、`selftest_memory.py` 37 passed | 2026-12-27 |
| DeepSeek | **DeepSeek-V4.1-Flash** | WorkBuddy（Windows，Run API Gateway + lceda-pro CLI；Python 3.11，Pillow 12.2） | skill `v1.3.2` + 555 板 v9（2026-12-25） | 案例 1–4（见 `ACCEPTANCE.md` B 节） | `python scripts/repo_check.py` | `REPO CHECK OK` | `REPO CHECK OK: 26 项检查通过 \| SKILL.md 234 行 \| references 10 篇 \| scripts 9 个 \| 扫描文本 26 个` | 2026-12-25 |
| DeepSeek | DeepSeek-V4.1-Flash | 同上 | 同上 | 自测 2 项 | `python scripts/selftest_gateway.py`、`python scripts/selftest_memory.py` | 全部 passed | `RESULT: 40 passed, 0 failed`；`RESULT: 37 passed, 0 failed` | 2026-12-25 |
| DeepSeek | DeepSeek-V4.1-Flash | 同上 | 同上 | 计算 3 例 | `python scripts/pcb_calc.py current 20 --oz 1 --dT 10`；`... area 0.30 0.30 --t 0.12`；`... zdiff 10 9.7 8.283 4.4` | 数值实算 | `20 mil 线宽 ≈ 1.46 A（outer 1.0 oz，ΔT=10℃）`；`面积比 0.62（不足≥0.66），宽厚比 2.50（合格≥1.5）`；`Zdiff ≈ 127.9 Ω（Z0=64.7）` | 2026-12-25 |
| DeepSeek | DeepSeek-V4.1-Flash | 同上 | 555 板 v9（含整改） | 案例 3：Gerber 独立核验（整改后） | `python scripts/gerber_check.py examples/555-breath-led/gerber --scale 50 --json check.json` | 丝印重叠 0 簇 | `板框包围盒: 55.880 × 21.844 mm`；三处 `overlaps` 均 `0 簇 / 0 px`；顶层铜/阻焊匹配 62、底层 11、钢网 27；钻孔 PTH 17 + Via 6 + NPTH 2 | 2026-12-25，`examples/555-breath-led/gerber_check_after.json` |
| DeepSeek | DeepSeek-V4.1-Flash | 同上 | 555 板（整改前旧版） | 案例 3 负样本：检出 DRC 盲区 | 同上（对旧 Gerber） | 能检出真实重叠 | `丝印∩阻焊开窗(顶层): 2 簇 / 42 px / 0.0168 mm²`（同时 EDA DRC 报 0） | 2026-12-25，`examples/555-breath-led/gerber_check_before.json` |
| DeepSeek | DeepSeek-V4.1-Flash | 同上（嘉立创 EDA Pro 4.1.140 + Run API Gateway） | 555 板 v9 | 案例 4：真机改板闭环 | `lc_gateway.py status / drc / cycle` + 自动布线/铺铜 + 重新导出 Gerber | 网表等价且 DRC、Gerber 复验归零 | `gateway ONLINE, tools: 13`；保存→关闭→重开后 PCB `DRC 0 违规 / UNROUTED 0`；走线 133 段、过孔 6 个、底层 GND 铺铜；Gerber 复验 0 簇 | 2026-12-25 |

> 说明：同一厂商（DeepSeek）按规则只计一次；上表多行展示的是同一厂商在不同宿主/样例上的完整证据链，不重复计分。

## 2. 待验证厂商（未实测，不计分）

以下为计划适配的厂商，尚未在本作品上实际运行，**不写入得分记录**：

| 厂商 | 状态 |
|---|---|
| 阿里巴巴通义千问（Qwen 系列） | 未验证 |
| 月之暗面 Kimi | 未验证 |
| 智谱 GLM | 未验证 |
| 字节跳动豆包（Doubao） | 未验证 |
| 腾讯混元（Hunyuan） | 未验证 |
| OpenAI（GPT 系列） | 未验证 |
| Anthropic Claude | 未验证 |
| Google Gemini | 未验证 |
| Meta Llama | 未验证 |

后续验证方法：在目标宿主中载入本技能包根目录（`SKILL.md` + `references/` + `scripts/`），使用同一组样例（`ACCEPTANCE.md` B 节案例 1–5），把模型名称+版本、命令、实际输出、日期追加到上表第 1 节并提交 commit。

## 3. 演示视频与赛事提交

- **演示视频**：已发布到 B 站（2026-12-29）https://www.bilibili.com/video/BV1Gh2KzuEGv/ 。94 秒 1080p，基于真实录屏，含中文字幕、转场与 BGM；展示仓库结构、原理图/PCB 布局、全屏终端连续演示（repo/selftest 自测、pcb_calc 载流/钢网/阻抗计算、gerber_check 检出丝印∩阻焊开窗 2 簇/42 px/0.0168 mm² → 整改后 0 簇/0 px 的对比）与仓库验收文档。
- **赛事页提交**：已在 https://oshwhub.com/activities/ai-hardware-tool-ecosystem 的「提交作品」入口提交（2026-12-29），填写本仓库链接与该视频链接（赛道：AI Agent 赛道）。
