# pcb-industrial-design · PCB 工业级设计 / 评审技能包

> **参赛作品** `#嘉立创EDA AI生态热身赛` ｜ AI Agent 赛道（Agent Skill）
> 验收：[目标验收表 ACCEPTANCE.md](./ACCEPTANCE.md) ｜ [模型验证记录 VALIDATION.md](./VALIDATION.md) ｜ [真实案例：555 呼吸灯板（Type-C + TP4056 + TLC555）](./examples/555-breath-led/README.md)

# pcb-industrial-design · PCB 工业级设计 / 评审技能包

> 把「布局 → 布线 → DFM → 评审 → 量产终检」的固定流程、硬阈值、脚本核验与按人隔离的个人习惯记忆，
> 封装成一个可移植的 Agent Skill：适用于 WorkBuddy / TRAE / DeepSeek Harness 等支持 `SKILL.md` 的客户端。

- **来源**：4 层 RV1126BJ 核心板底板（94×63 mm，110 器件 / 83 网络 / 579 焊盘 / 1164 段走线 / 358 过孔）
  v20→v40 二十余轮“布局 → 布线 → 可制造性 → 量产终检”实战。
- **样例实测**：DRC 0 / UNROUTED 0 / 丝印∩阻焊开窗 0 簇 / 阻焊与钢网开孔 100% 对应焊盘（579/579、447/447）。
- **当前版本**：`v1.4.0`（版本记录见 [`CHANGELOG.md`](CHANGELOG.md)）。
- **许可证**：Apache-2.0（见 [`LICENSE`](LICENSE)、[`NOTICE.md`](NOTICE.md)）。
- **使用前必读**：[`DISCLAIMER.md`](DISCLAIMER.md) —— 本技能是辅助工具，不构成工程签核。

---

## 本次版本更新（v1.4.0 · 2026-12-27）

> 逐版本完整记录见 [`CHANGELOG.md`](CHANGELOG.md)。本节集中列出**本版新增**与**本机实测验证结果**。

### 新增内容

| # | 更新 | 具体文件 / 用途 |
|---|---|---|
| 1 | **Altium Designer / Cadence Allegro / KiCad 适配** | `scripts/pcb_import.py`：IPC-2581（AD 常见 `.cvg`）/ CSV / JSON → 统一快照（mil），喂给 `pcb_audit.py` 与 `pcb_signal_check.py`；`references/11-ad-cadence-adaptation.md`：导出菜单、CSV 列名、单位核对（防 39.37× 换算错）、能力边界 |
| 2 | **信号线稳定性几何预筛** | `scripts/pcb_signal_check.py`：3W 长距离并行串扰、同网同层线宽突变/阻抗不连续、差分对宽度与 skew、高速换层孔 1 mm 内 GND 回流孔；缺平面/叠层/板框输出 `not_applicable`；`references/12-si-detection.md` 给出依据 |
| 3 | **阻抗公式多模型交叉核对** | `pcb_calc.py` 新增 `compare`（HJ 1980 / Wheeler-Wadell / Hammerstad 双分支 / IPC-2141A + 两种差分耦合项，附适用范围与色散提醒）与 `stripline`（对称带状线）；旧 `zdiff` 输出保持兼容 |
| 4 | **依据与自测同步扩充** | `references/08-standards-bibliography.md` §9 增补 10 条论文/标准/开源项目依据；`scripts/selftest_signal.py`（30 项自测）；CI / Release 工作流纳入新自测 |

### 验证结果（本机 Windows，Python 3，2026-12-27 实测）

| 检查项 | 命令 | 结果 |
|---|---|---|
| 发布门禁 | `python scripts/repo_check.py` | **26 项通过**（SKILL.md 251 行、12 篇 references、12 个 scripts、无死引用/隐私残留） |
| 网关客户端自测 | `python scripts/selftest_gateway.py` | **40 passed, 0 failed** |
| 记忆系统自测 | `python scripts/selftest_memory.py` | **37 passed, 0 failed** |
| 导入 / 信号 / 阻抗自测 | `python scripts/selftest_signal.py` | **30 passed, 0 failed**（临时目录，覆盖 IPC-2581/CSV/JSON 导入、信号预筛与公式交叉核对） |
| 合成板性能 | 1164 段走线 / 358 过孔合成快照 | 信号预筛约 0.6 s 完成 |
| 打包 | `python scripts/package.py` | 生成 `dist/pcb-industrial-design-1.4.0.zip`、`.skill`、`SHA256SUMS.txt`（校验值见 `SHA256SUMS.txt`） |

### 本版未验证 / 边界

- **真机 Altium Designer / Cadence 导出与嘉立创在线闭环（probe → cycle → drc → gerber）尚未实测**；首次使用须按 `11` §4 核对单位与图元数量，连接板厂后先 `probe` 核对字段名。
- AD / Cadence 只做**审计与核验**，不提供直接改板接口；实时改板仍仅限嘉立创 EDA Pro 网关。
- `pcb_signal_check.py` 是几何启发式预筛，不替代 2D/3D 场求解、TDR 与 EMC 认证；GitHub Actions 三平台矩阵需首次 push 后到 Actions 页面确认。

---

## 1. 它能做什么

| 能力 | 说明 |
|---|---|
| 布局逻辑 | 9 类分区、锚点法 8 步、20+ 硬判据、HPWL 评分、丝印规则、模块摆法模板（`references/01`） |
| 布线逻辑 | 叠层三定、线宽分级表、10 步布线顺序、差分/阻抗实算、电源/地/铺铜/过孔规范（`references/02`） |
| 缺陷评审 | 6 步评审、DRC 查不出的 15 类缺陷、12 项门禁、25 条判据、P0/P1/P2 与 100 分评分卡（`references/03`） |
| DFM / Gerber | 交付物清单、`gerber_check.py` 独立几何核验、阻焊/丝印/钢网/钻孔/拼版规则（`references/04`） |
| EDA 自动化 | 嘉立创 EDA Pro `Run API Gateway` 客户端与 8 步改板闭环（`references/05`） |
| AD / Cadence / KiCad 适配 | IPC-2581（AD 常见 `.cvg`）或 CSV 经 `pcb_import.py` 转统一快照，复用审计与 Gerber 核验（`references/11`） |
| 信号线稳定性与阻抗核对 | 3W 串扰、线宽突变、差分 skew、回流孔几何预筛；HJ1980 / Wheeler / IPC-2141 / 带状线多模型交叉核对（`references/12` + `pcb_signal_check.py`） |
| 报告模板 | 评审 / 修改 / 量产终检 / 一页式回复模板（`references/06`） |
| 通用化边界 | 2/4/6/8 层模板、铜厚换算、高压安规边界、换板必重算 8 项（`references/07`、`09`） |
| 依据分级 | 每条阈值标注 A 标准 / B 板厂 / C 应用笔记 / D 经验值，并列出已过时规则（`references/08`） |
| 独立工作法 | 叠层决策树、电源树与热回路、差分细则、铺铜缝合、丝印冲突消解、瓶颈专检、黄金样本法（`references/09`） |
| 个人习惯记忆 | 按 `profile` 隔离记录反复强调的禁忌/硬要求/偏好，越用越顺手（`references/10` + `pcb_memory.py`） |
| 可执行脚本 | 载流/阻抗/钢网计算、Gerber 几何核验、网关客户端、实时指标分析、记忆系统、自测与发布门禁 |

不是一键自动布线器：布局/布线是「规则 + 配方 + 迭代复验」，脚本负责计算、读写、核验与门禁。

---

## 2. 包内结构

```
pcb-industrial-design/                 # 仓库根（zip 根目录直接是 SKILL.md）
├── SKILL.md                           # 入口：frontmatter + 路由 + 工程铁律 + 核心逻辑 + 阈值速查 + EDA 接入
├── README.md                          # 本说明
├── LICENSE                            # Apache License 2.0 全文
├── NOTICE.md                          # 致谢、第三方名称与标准引用说明
├── DISCLAIMER.md                      # 免责声明与责任限制
├── CHANGELOG.md                       # 版本记录（Keep a Changelog）
├── CONTRIBUTING.md                    # 贡献指南与依据要求
├── SECURITY.md                        # 漏洞报告与本地使用安全
├── requirements.txt                   # 仅 gerber_check.py 需要 Pillow
├── .gitignore                         # 排除记忆文件、EDA 工程、Gerber、缓存与产物
├── references/                        # 12 篇按需加载（每篇 >100 行均含目录）
│   ├── 01-placement.md                # 摆放：分区、锚点法、硬判据、HPWL、丝印、模块模板
│   ├── 02-routing.md                  # 连线：叠层、线宽分级、布线顺序、差分/阻抗、电源/地/过孔
│   ├── 03-review-checklist.md         # 评审：6 步、15 类隐藏缺陷、12 门禁、25 判据、评分
│   ├── 04-dfm-gerber.md               # DFM：交付清单、Gerber 判读、阻焊/丝印/钢网/钻孔/拼版
│   ├── 05-eda-automation.md           # 自动化：8 步闭环、缓存模型、坐标换算、7 个改板配方、踩坑
│   ├── 06-report-templates.md         # 报告模板与写作纪律
│   ├── 07-generality.md               # 通用化：能力圈、开工 10 问、2/4/6/8 层、高压边界、换板重算
│   ├── 08-standards-bibliography.md   # 标准与文献依据：A/B/C/D 分级、出处清单、阈值溯源、过时规则
│   ├── 09-mid-level-autonomy.md       # 中级独立工作法：叠层决策、电源树、差分、铺铜、冲突消解、授权分级
│   ├── 10-memory-protocol.md          # 记忆协议：存储模型、profile 隔离、命令、优先级、迁移、无工具兜底
│   ├── 11-ad-cadence-adaptation.md    # AD / Cadence / KiCad：IPC-2581/CSV 导入、单位核对、能力边界
│   └── 12-si-detection.md             # 阻抗公式与信号线稳定性检测依据、开源工具对照
├── scripts/                           # 12 个可执行脚本（除 gerber_check.py 外纯标准库）
│   ├── pcb_calc.py                    # 载流（IPC-2221 保守初值，现行 IPC-2152 需复核）、微带/带状线/差分阻抗、钢网面积比
│   ├── gerber_check.py                # Gerber 独立几何核验（需 Pillow）：丝印∩开窗、开窗/钢网匹配、钻孔统计
│   ├── lc_gateway.py                  # 嘉立创 EDA Pro 网关客户端：status/probe/snapshot/drc/cycle/gerber/js
│   ├── pcb_audit.py                   # 实时指标：线宽直方图、瓶颈段、过孔统一率/GND 占比、盘中孔候选
│   ├── pcb_import.py                  # IPC-2581 / CSV / JSON → 统一快照（AD、Cadence、KiCad 适配）
│   ├── pcb_signal_check.py            # 信号线稳定性几何预筛：3W 串扰、线宽突变、差分 skew、回流孔
│   ├── pcb_memory.py                  # 个人习惯记忆（纯标准库），按 profile 隔离
│   ├── selftest_gateway.py            # 网关客户端自测（假网关 40 项，不需 EDA）
│   ├── selftest_memory.py             # 记忆系统自测（临时目录 37 项）
│   ├── selftest_signal.py             # 导入 / 信号预筛 / 阻抗公式自测（临时目录 30 项）
│   ├── repo_check.py                  # 发布门禁：frontmatter、行数、死引用、隐私与产物残留
│   └── package.py                     # 可复现打包：dist/*.zip、*.skill、SHA256SUMS.txt
└── .github/                           # GitHub 协作配置（不进入技能 zip）
    ├── workflows/ci.yml               # Windows / Linux / macOS × Python 3.10 / 3.12 矩阵
    ├── workflows/release.yml          # 推送 v* tag 时校验、打包并创建 GitHub Release
    ├── ISSUE_TEMPLATE/bug_report.yml
    ├── ISSUE_TEMPLATE/feature_request.yml
    └── PULL_REQUEST_TEMPLATE.md
```

技能包共 34 个文件；加上 `.github/` 5 个仓库协作文件共 39 个。

---

## 3. 安装

### TRAE（Work / IDE / CLI）

- **全局**：把 `pcb-industrial-design/` 整个复制到
  - Windows：`%USERPROFILE%\.trae-cn\skills\pcb-industrial-design\`（TRAE CN）或 `%USERPROFILE%\.trae\skills\`（TRAE 国际版 / CLI）
  - macOS / Linux：`~/.trae-cn/skills/` 或 `~/.trae/skills/`
- **项目级**：`<项目>/.trae/skills/pcb-industrial-design/` 或 `<项目>/.agents/skills/pcb-industrial-design/`
- **上传**：在 TRAE 中上传 Release 的 `pcb-industrial-design-<版本>.zip`（或 `.skill`）。
- **触发**：自动匹配描述，或输入 `/pcb-industrial-design 帮我评审这块板子`。

### WorkBuddy

复制到 `~/.workbuddy/skills/pcb-industrial-design/`（Windows：`%USERPROFILE%\.workbuddy\skills\`），新会话自动发现。

### DeepSeek

- **DeepSeek Harness（dsh 桌面版 / CLI，原生支持 Skills）**：
  - Windows：`%USERPROFILE%\.dsh\skills\pcb-industrial-design\`
  - macOS / Linux：`~/.dsh/skills/pcb-industrial-design/`
  - 项目级：`<项目>/.dsh/skills/` 或 `<项目>/.agents/skills/`
  - 新会话输入 `/pcb-industrial-design ...`，或由模型按 `description` 自动加载。
- **TRAE 中选用 DeepSeek 模型**：Skills 属于客户端能力，按 TRAE 一节安装即可，换模型不影响。
- **DeepSeek 网页版 / App / 纯 API（无技能系统、无本地脚本）**：
  - 上传或粘贴 `SKILL.md` 与 `references/` 内容；脚本不能执行，可按手册公式手算；
  - 记忆兜底：手工粘贴 `python scripts/pcb_memory.py show` 的输出作为约束（无本地脚本时不会自动读写，见 `10-memory-protocol.md` §11）。

### 验证安装

新会话中问「按 pcb-industrial-design 检查这块板子」，或显式调用 `/pcb-industrial-design`；
也可在有 Python 的终端运行 `python scripts/repo_check.py` 确认包完整。

> **目录名要求**：手动复制时目标文件夹必须叫 `pcb-industrial-design`（与 `SKILL.md` 的 `name` 一致，
> 也是 Agent Skills 规范）；解压 zip 时请解压出同名文件夹，不要直接散放到 `skills/` 根目录。
> 通过客户端上传 zip / `.skill` 时由客户端落盘，不受此限。

---

## 4. 依赖与 EDA 接入

- `pcb_calc.py` / `lc_gateway.py` / `pcb_audit.py` / `pcb_import.py` / `pcb_signal_check.py` / `pcb_memory.py` / `selftest_*.py` / `repo_check.py` / `package.py`：
  **Python 3.8+，纯标准库**。
- `gerber_check.py`：Python 3.8+ 与 Pillow（`pip install pillow`）。
- **嘉立创 EDA 实时接入（可选）**：
  1. 打开工程 PCB 页；
  2. 顶部菜单 **`Run API Gateway` → `开启桥接...`**（这是嘉立创要求用户手动完成的一次授权，脚本无法也不应绕过）；
  3. `python scripts/lc_gateway.py status` 显示 `gateway ONLINE` 后，再运行 `probe`、`snapshot`、`pcb_audit.py`、`drc`；
  4. 桥接未开时脚本只输出 `gateway OFFLINE` + 提示并以退出码 1 结束（无 traceback，不改工程）；`drc` 查询失败显示 `DRC TOTAL -1` / `UNROUTED -1` 且退出码 1。
- Gerber 需为 RS-274X（EasyEDA Pro / KiCad / Altium / Allegro 导出均可），按扩展名命名
  （`.GTL/.GBL/.G1/.G2/.GTS/.GBS/.GTP/.GTO/.GBO/.GKO/.DRL`）。
- **Altium Designer / Cadence Allegro / KiCad（审计与核验，不直接改工程）**：
  1. 从 EDA 导出 IPC-2581（AD：`File > Fabrication Outputs > IPC-2581`，常见 `.cvg`）或 4 类 CSV；
  2. `python scripts/pcb_import.py --from ipc2581 <board.cvg> -o snap.json --unit mm`；
  3. `python scripts/pcb_audit.py snap.json` + `python scripts/pcb_signal_check.py snap.json` + `gerber_check.py <gerber目录>`；
  4. 首次使用必须核对单位与图元数量（见 `references/11-ad-cadence-adaptation.md` §4），缺数据的判据输出 `not_applicable`。

> **实测状态**：离线脚本、假网关自测、IPC-2581/CSV/JSON 导入与信号预筛自测已在 Windows 实测；
> **真机嘉立创在线闭环（probe → cycle → drc → gerber）与 AD/Cadence 真机导出尚未由作者在公开环境实测**，
> 首次连接后请先 `probe` / 单位核对。其他平台由 CI 运行自测，但未做真机 EDA 验证。

---

## 5. 快速自检

```bash
python -m pip install pillow

python scripts/repo_check.py
#   → REPO CHECK OK: ... 项检查通过

python scripts/selftest_gateway.py
#   → RESULT: 40 passed, 0 failed（假网关，协议/鉴权/DRC/cycle/snapshot/gerber/离线退出码/输入校验）

python scripts/selftest_memory.py
#   → RESULT: 37 passed, 0 failed（临时目录：去重合并/隔离/归档/导入导出/上限保护/参数校验）

python scripts/selftest_signal.py
#   → RESULT: 30 passed, 0 failed（临时目录：IPC-2581/CSV/JSON 导入、信号预筛、阻抗公式交叉核对）

python scripts/pcb_calc.py zdiff 10 9.7 8.283 4.4
#   → Zdiff ≈ 127.9 Ω（Z0=64.7）

python scripts/pcb_calc.py compare 10 8.283 4.4 --t 1.378 --s 9.7
#   → HJ1980 / Wheeler / Hammerstad 双分支 / IPC-2141A 四种模型交叉核对

python scripts/gerber_check.py <gerber目录> --scale 50 --json check.json
#   → 丝印∩阻焊开窗(顶层): 0 簇 / 0 px / 0.0000 mm²
#     顶层铜 vs 阻焊: 铜flash 937 / 对方flash 579 / 匹配 579 / ... / 仅铜flash 358

python scripts/package.py
#   → 生成 dist/pcb-industrial-design-<版本>.zip、.skill、SHA256SUMS.txt
```

---

## 6. 个人习惯记忆

- **做什么**：记录使用者反复强调/纠正的 PCB 习惯，下次会话开工自动读回（`pcb_memory.py show`）。
- **在哪**：个人画像 `~/.pcb-industrial-design/memory/profiles/<用户名>/`（`habits.json` + `PROFILE.md`）；
  项目事实 `<项目>/.pcb-memory/project.json`；评审日志 `<项目>/.pcb-memory/review-log.md`。
  **绝不写进技能目录**，升级/覆盖安装不会丢任何人的画像。
- **怎么用**：

  ```bash
  python scripts/pcb_memory.py show                 # 开工必读（≤60 条精简清单）
  python scripts/pcb_memory.py remember --category safety --level never \
      --rule "原理图绝不修改" --evidence "用户原话或日期"
  python scripts/pcb_memory.py project set board=DEMO-board layers=4
  python scripts/pcb_memory.py log --entry "v40 DRC=0 UNROUTED=0 丝印∩开窗 0 簇"
  python scripts/pcb_memory.py export --out habits.json    # 换机/分享
  ```

- **优先级**：安全规则 / DRC 门禁 ＞ 个人 `never` ＞ `must` ＞ `should` ＞ 技能默认经验值（D 级）；
  习惯只能收紧、不能放松安全底线，冲突必须停下说明。
- **隔离**：不同系统账号 = 不同 profile（也可 `--profile alice` / `PCB_PROFILE=alice` 切换）；
  记忆根目录可用 `--home <dir>` 或 `PCB_MEMORY_HOME` 指定。
- **维护**：同类规则自动合并计数；`forget` 只标 `archived`（不硬删）；活跃上限 80 条；`doctor` 体检。
- **自动写入依赖模型执行协议**，脚本无法强制模型在每轮结束时调用 `remember`；网页版/纯 API 无本地脚本，只能人工兜底。

---

## 7. 发布与版本

- **版本号**：SemVer，写在 `SKILL.md` frontmatter 的 `metadata.version` 与 `CHANGELOG.md`。
- **本地打包**：`python scripts/package.py` → `dist/pcb-industrial-design-<版本>.zip`、`.skill`、`SHA256SUMS.txt`
  （打包前自动跑 `repo_check.py`；时间戳使用 `SOURCE_DATE_EPOCH`，默认 2026-01-01，输出可复现）。
- **CI**：`.github/workflows/ci.yml` 在 push / PR 时跑
  `repo_check` + `selftest_gateway` + `selftest_memory` + `selftest_signal` + 打包冒烟，矩阵为 Ubuntu / Windows / macOS × Python 3.8 / 3.12。
- **GitHub Release**：推送 `vX.Y.Z` 标签触发 `release.yml`，校验后把 zip、`.skill`、`SHA256SUMS.txt` 附到 Release。
  上传前请同步更新 `CHANGELOG.md` 与版本号。
- **仓库名**：建议就叫 `pcb-industrial-design`。`repo_check.py` 校验 frontmatter `name` 与仓库目录名一致；
  若仓库必须用其他名字，请在 `ci.yml` / `release.yml` 里先放到 `pcb-industrial-design/` 子目录再运行检查。
- **CI 实测状态**：工作流文件已按 GitHub Actions 语法配置，本地等价命令（三平台矩阵之外）已全部跑通；
  首次 push 后请到 Actions 页面确认三个系统 × 两个 Python 版本的实际结果。

---

## 8. 依据与使用边界

- 每条阈值按 A/B/C/D 分级并登记出处：`references/08-standards-bibliography.md`。
- 文中“本板数字”（579/447/358、127.9 Ω、10 mil 等）是作者项目的实测样例，**换板必须重算**，不能当判定标准。
- 不是一键自动布线器；`lc_gateway.py` 虽可改板，但每一步要 dry-run / 读回 / 重开 / DRC / Gerber 复验。
- 高压、安规、射频、柔性、铝基、大电流板请按 `07-generality.md` 改造并请专业工程师复核；
  默认不覆盖安规认证、SI/PI 场求解与热仿真。
- 载流与阻抗公式为工程近似（HJ 1980 / Wheeler / IPC-2141 / Cohn 各有适用范围），最终以板厂按实际层压与 TDR 测试条复核为准；报告须如实注明所选模型、依据与未验证项。
- `pcb_signal_check.py` 是几何启发式预筛（3W 串扰、线宽突变、差分 skew、回流孔），**不是** 2D/3D 场求解、TDR 或 EMC 认证；缺平面/叠层/板框数据输出 `not_applicable`。

---

## 9. 许可证、致谢与协作

- **许可证**：Apache License 2.0，见 [`LICENSE`](LICENSE)。
- **致谢与第三方名称**：见 [`NOTICE.md`](NOTICE.md)（记忆协议参考了 OpenClaw、fockus/skill-memory-bank、
  somestay07/claude-memory-skill、lirrensi/memory-bank 等公开项目的设计思路，未复制代码）。
- **贡献**：见 [`CONTRIBUTING.md`](CONTRIBUTING.md)；提交前请跑本页第 5 节的全部检查。
- **安全**：见 [`SECURITY.md`](SECURITY.md)；漏洞请走私密渠道，勿在公开 Issue 贴 token / 工程 / 个人信息。
- **免责声明**：见 [`DISCLAIMER.md`](DISCLAIMER.md)。使用本技能包即表示知悉：不构成工程签核，
  不对投板结果、良率或商业损失承担责任。
