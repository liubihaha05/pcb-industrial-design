# README 补充段落 + VALIDATION.md 模板（参赛合规用）

> 赛事要求：GitHub 仓库的 README.md **以及** 视频的发布话题/简介，都要完整保留话题 `#嘉立创EDA AI生态热身赛`。
> 把下面「一」贴到现有 README 最顶部；「二」另存为仓库根目录 `VALIDATION.md`；「三」是 555 案例的 README 模板。

---

## 一、贴到 README.md 顶部

```markdown
> **参赛话题：#嘉立创EDA AI生态热身赛**
>
> 本仓库为「AI 驱动硬件开发工具生态热身赛」参赛作品（**AI Agent 赛道**）：
> `pcb-industrial-design` —— 面向 PCB 工业级设计与评审的 Agent 技能包（SKILL.md + 10 篇 references + 9 个脚本）。
>
> - 目标验收表：[`ACCEPTANCE.md`](ACCEPTANCE.md)
> - 多模型验证记录：[`VALIDATION.md`](VALIDATION.md)
> - 快速自检：`python scripts/repo_check.py` → `REPO CHECK OK`；`selftest_gateway.py` 40 项；`selftest_memory.py` 37 项
> - 验证案例：`examples/555-breath-led/`（Type-C + 锂电 + 555 呼吸灯板，嘉立创 EDA 4.1.x 真实工程）
```

同时把 `01_作品提交与555板指南.md` 第四节「4 个可运行测试案例」整段补进 README 的「快速自检」后面（赛事硬要求：安装步骤 + 运行命令 + 各案例预期结果）。

---

## 二、`VALIDATION.md`（模型接入验证记录模板）

规则：**同一作品版本 + 同一组测试样例**在各厂商模型上实测；每家写明模型名称及版本、测试样例、预期结果、运行命令；只计实测通过，同一家计一次。**没跑的不要填进表里。**

```markdown
# 多模型接入验证记录（VALIDATION）

- 作品版本：pcb-industrial-design v1.3.2（git commit: `<填 commit 短哈希>`）
- 测试样例：案例 1（三项自测）+ 案例 2（pcb_calc 三算）+ 案例 3（555 Gerber 核验），样例文件见 `examples/`
- 验证日期：YYYY-MM-DD
- 统一判定：模型加载 SKILL.md 后，不改脚本、按 README 命令执行；三项输出与预期完全一致记为「通过」

| 厂商 | 模型名称及版本 | 运行宿主 | 运行命令 / 样例 | 预期结果 | 实际结果 | 结论 | 证据 |
|---|---|---|---|---|---|---|---|
| DeepSeek | （按实测写，如 deepseek-chat / R1 具体版本号） | WorkBuddy | 案例 1+2+3 命令 | 40/37 项通过；1.46 A、0.62、127.9 Ω；2 簇 0.0168 mm² | （粘贴实测输出摘要） | 通过/未通过 | `evidence/model_deepseek_YYYYMMDD.txt` |
| （下一家） | | | | | | | |
```

建议的证据：每家的终端输出落盘到 `evidence/` 并随 commit 入库；截图可放 `evidence/img/`。
实测通过家数越多，兼容性加分越多；只填计划没用，表里每一行都要有可复现证据。

---

## 三、`examples/555-breath-led/README.md` 模板

```markdown
# 案例 3：555 呼吸灯板（Type-C 充电 + 锂电供电）

官方赛前练习提示词的产物，用作 `pcb-industrial-design` 的真实验证板。

## 文件
- `555_breath_led.eprj3.zip`：嘉立创 EDA 专业版 4.1.x 工程
- `gerber/`：导出的全层 Gerber（RS-274X）
- `BOM.csv` / `netlist.enet` / `board_dump.json` / `screenshots/`

## 复现
```bash
python scripts/gerber_check.py examples/555-breath-led/gerber --scale 50 --json check.json
```

## 预期输出（2026-12-25 实测）
- 板框包围盒：55.880 × 21.844 mm
- 顶层丝印∩阻焊开窗：2 簇 / 42 px / 0.0168 mm²（DRC=0 查不出的 DFM 缺陷）
- 阻焊/钢网与铜焊盘匹配：顶层 54/54、底层 11/11、钢网 25/25
- 工程数据：12 器件 / 8 网络 / 114 段走线 / 5 过孔；PCB DRC 0 违规

## 体检结论（截至 2026-12-25）
1. 阻断：TP4056 pin2 PROG 悬空（网表 net 为空）→ 无 Rprog，充电不成立 → 加 2kΩ PROG–GND
2. 阻断：Type-C CC1/CC2 未接 5.1kΩ Rd → C-to-C 供电不出 5V → 各加 5.1kΩ 到 GND
3. 高：NE555 用于 3.7V 锂电低于规格下限（约 4.5V）→ 换 TLC555/ICM7555（SOP-8 兼容）
4. 中：顶层丝印压开窗 2 簇（见上）→ 挪丝印 ≥0.2 mm 后重导，应为 0 簇
5. 建议：VBUS 加 10µF 去耦；1MΩ+2×100kΩ+10µF 为约 0.12Hz 慢闪，非渐变呼吸

> 整改前请勿在文档/视频里写「充电已验证」；整改后把新的 `gerber_check` 输出放 `evidence/` 并更新本段。
```

---

## 四、Git 首次提交命令（在解压后的 `pcb-industrial-design/` 目录执行）

```bash
cd pcb-industrial-design
git init
git config user.name "你的 GitHub 昵称"
git config user.email "你的 GitHub 邮箱"
git add -A
git commit -m "feat: initial pcb-industrial-design skill v1.3.2 (competition project start)"
# 在 GitHub 新建公开仓库 pcb-industrial-design 后：
git remote add origin https://github.com/<你的用户名>/pcb-industrial-design.git
git branch -M main
git push -u origin main
```

首次 commit 之前先完成：README 顶部话题 + `ACCEPTANCE.md` + `VALIDATION.md` + `examples/555-breath-led/` 目录，这样首个提交就是完整可复现基线；之后每改一次都单独 commit。
