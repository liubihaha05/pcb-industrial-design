# 10 · 个人习惯记忆协议（跨会话 · 按人隔离 · 可迁移）

> 一句话：**技能包只读、记忆外置、按 profile 分开记；开工读、结束写、只记可执行偏好、永远不覆盖安全门禁。**

## 目录

- [1. 为什么加这一层](#1-为什么加这一层)
- [2. 参考了哪些公开实现](#2-参考了哪些公开实现)
- [3. 存储模型](#3-存储模型)
- [4. profile 解析与隔离](#4-profile-解析与隔离)
- [5. 命令速查](#5-命令速查)
- [6. 什么时候记、记什么、不记什么](#6-什么时候记记什么不记什么)
- [7. 冲突与安全边界](#7-冲突与安全边界)
- [8. 维护：去重、上限、归档、迁移](#8-维护去重上限归档迁移)
- [9. 与 WorkBuddy 内置记忆的区别](#9-与-workbuddy-内置记忆的区别)
- [10. 示例：一个用户的画像](#10-示例一个用户的画像)
- [11. 无本地脚本执行的平台（网页版 / 纯 API）](#11-无本地脚本执行的平台网页版--纯-api)

---

## 1. 为什么加这一层

没有记忆时，每个新会话都要用户重复：**“原理图不准动”“丝印绝对不能压焊盘”“电源线不能突然变细”“必须像官方参考板”**。
本技能把这套偏好变成 **可读、可删、可迁移的本地文件**，让“越用越顺手”有真实载体，而不是靠模型猜。

- **对个人**：同一台机器上不同使用者各用各的 profile，互不污染（`alice` 的禁忌不会出现在 `bob` 的会话里）。
- **对团队**：可 `export` 一份画像给新人 `import`；项目事实（板子层数/尺寸/基准）放项目 `.pcb-memory/`，随项目走。
- **对技能包**：记忆**永远写在技能目录之外**，升级技能（覆盖 4 个安装目录）不会丢任何人的画像。

---

## 2. 参考了哪些公开实现

本协议不是自创，是对照 2025–2026 年公开的几种 Agent 记忆实现后按“PCB 技能 + 纯标准库 + 可移植”裁剪的结果：

| 来源 | 核心做法 | 本技能借鉴 |
|---|---|---|
| **OpenClaw 记忆体系**（`github.com/openclaw/openclaw` docs/concepts/memory.md） | `USER.md`（稳定偏好，写成指令，变更则取代旧条）+ `MEMORY.md`（精简长期）+ `memory/YYYY-MM-DD.md`（每日原始日志）+ 定期蒸馏 | 个人习惯按“祈使句指令”存；偏好升级用“合并/归档”而非继续追加；日志与长期分开 |
| **fockus/skill-memory-bank**（GitHub） | `.memory-bank/` 本地模式 vs `~/.<agent>/memory-bank/projects/<id>/` 全局个人模式；**个人存储不进仓库、不提交** | 双存储：个人画像放用户目录；项目事实放 `.pcb-memory/`（可提交、跨人共享） |
| **somestay07/claude-memory-skill**（GitHub） | 单文件；每次更新做去重/矛盾检测/过期扫描；质量门防膨胀 | `similar()` 去重合并计数、`doctor` 体检、`MAX_ACTIVE=80` 上限、>90 天仅命中 1 次提示归档 |
| **lirrensi/memory-bank（skillmd）** | 只追加；**不硬删，标 `status: superseded`**；标签为一等公民；`episodic/semantic/procedural` 分型 | `forget` 只把 `status` 置 `archived`，原记录留在 `habits.json`；条目带 `category` 标签 |
| **Agent Context System**（skillmd） | 常驻入口 ≤120 行；持久信息放可读文件而不是塞满系统提示 | `show` 只输出 ≤60 条精简清单；细节留 `PROFILE.md` / `project.json` |
| **Anthropic Agent Skills 渐进披露** | 启动只加载元数据与短指令，参考文件按需读 | 记忆只在开工时注入一段短清单；完整证据不自动加载 |
| **Claude Code auto memory** | `~/.claude/projects/<repo>/memory/` 每仓库一份，本机私有 | 确认“按用户/按项目分开、本机私有”是业界默认形态 |

> 这些是设计与交互层面的参考，不是代码拷贝；`pcb_memory.py` 为纯标准库自研，37 项自测见 `scripts/selftest_memory.py`。

---

## 3. 存储模型

```
用户目录（个人，跨项目，不进仓库）              项目目录（随项目走，可进 git）
~/.pcb-industrial-design/memory/               <项目>/.pcb-memory/
└─ profiles/                                   ├─ project.json    # 板子事实（只存参数，不存人）
   ├─ alice/                                   └─ review-log.md   # 评审/改板追加日志
   │  ├─ habits.json   # 机读：条目/计数/证据
   │  └─ PROFILE.md    # 人读：同内容自动生成
   ├─ bob/
   └─ carol/
```

| 文件 | 存什么 | 谁读 |
|---|---|---|
| `habits.json` | `{id, category, level, rule, count, evidence[], scope, created, last_hit, status}` | `pcb_memory.py`、注入前的 `show` |
| `PROFILE.md` | 由 habits 自动生成，人看/审阅/删条目 | 人 |
| `.pcb-memory/project.json` | 当前项目的板子参数：`board/layers/size_mm/stackup/pcb_uuid/reference/...` | 任何协作者（含不同 AI） |
| `.pcb-memory/review-log.md` | `- 日期时间 \| 一行摘要`，只追加 | 人/下一会话 |

**条目字段**：
- `level`：`never`（禁忌）> `must`（硬要求）> `should`（偏好）
- `category`：`safety / placement / routing / power / diff / pour / silkscreen / mask / process / deliverable / report / workflow / other`
- `count`：同一规则被再次强调/确认就 +1（越强调排越前）
- `status`：`active` / `archived`（归档：不再影响 show，但可追溯）

---

## 4. profile 解析与隔离

解析顺序：`--profile` > 环境变量 `PCB_PROFILE` > 系统用户名（`getpass.getuser()`，Windows 取当前账号）。
规范化：小写、去重音/全角、非法字符转 `-`。同一台机器两个系统账号 → 自动两个 profile；同一账号也可用 `PCB_PROFILE=bob` 切换。

隔离保证（自测覆盖）：
- `alice` 的 `show` 不包含 `bob` 的任何条目；
- `bob` 写同名规则是 `bob` 自己的 `h-001`；
- 技能目录内不会产生任何 `habits.json` / `.pcb-memory`（升级、重打包可安全覆盖）。

记忆根目录也可改：`--home <dir>` 或 `PCB_MEMORY_HOME=<dir>`（企业网盘/多机同步场景用）。

---

## 5. 命令速查

```bash
python scripts/pcb_memory.py init                 # 建 profile + 当前项目 .pcb-memory/
python scripts/pcb_memory.py remember \
    --category safety --level never \
    --rule "原理图绝不允许修改，尤其 FPC1 座子" \
    --evidence "2026-12-25 连续两轮强调"          # 新条 NEW / 同类 UPDATED 计数+1
python scripts/pcb_memory.py show                 # 开工读：≤60 条，含项目事实
python scripts/pcb_memory.py list [--json]
python scripts/pcb_memory.py hit --id h-002       # 某条再次被确认
python scripts/pcb_memory.py forget --id h-005    # 归档（不硬删）
python scripts/pcb_memory.py project set board=DEMO-board layers=4 size_mm=94x63
python scripts/pcb_memory.py project show
python scripts/pcb_memory.py log --entry "v40 DRC=0 UNROUTED=0 丝印∩开窗 0 簇"
python scripts/pcb_memory.py export --out habits.json
python scripts/pcb_memory.py import --in habits.json     # 合并去重，不覆盖
python scripts/pcb_memory.py profiles            # 本机有哪些人
python scripts/pcb_memory.py doctor              # 条数/重复/过期/非法值
```

自测（不需要真实 profile，不碰 EDA）：
`python scripts/selftest_memory.py` → 期望 `RESULT: 37 passed, 0 failed`。

> `--category` 只接受固定列表（safety/placement/routing/power/diff/pour/silkscreen/mask/process/deliverable/report/workflow/other），写错由参数解析直接报错（退出码 2），不会静默归到 `other`。

---

## 6. 什么时候记、记什么、不记什么

### 触发写入（满足任一）
1. **用户明确说**：“记住…”“以后都…”“我的习惯是…”“别再…”“每次都…”“按上次那样”。
2. **用户纠正同一类问题第 2 次**（例如连续两轮说丝印压盘）→ AI 应 `remember`（或询问确认后写），并把 `evidence` 记上轮次/日期。
3. **交付结束复盘**：本轮发现了新的可复用偏好（不是一次性任务）→ 写入一条；同时 `log` 一行摘要。
4. **用户要求清掉**：“忘掉昨天那条” → 先 `list` 找到 `id`，再 `forget`。

### 记什么（可执行、短、祈使句）
- 禁忌/红线：`never` —— “原理图绝不修改”“丝印压焊盘宁可去掉外层丝印”
- 硬要求：`must` —— “电源线与信号线必须分级，不得全板同宽”“必须对照官方参考板”
- 默认偏好：`should` —— “汇报先给结论表”“改完要导 Gerber 核验而不是只看 3D”
- 板级事实放 `project`，**不放 habits**：`layers=4`、`board=DEMO-board`、`reference=官方评估板`

### 不记什么
- 一次性的任务内容（“这轮修 U6 的丝印”）、进展流水（那是 `review-log.md`/工作日志）
- 密钥、令牌、密码、个人隐私
- 与技能无关的闲聊
- 你无法确定用户是否真的长期想要的（先问，再记）

### 写入纪律（防画像变垃圾场）
- 一条规则 ≤ 40 字；不写“注意质量”这种空话；必须能检查对/错。
- 已有同类 → 自动合并计数（`similar()`：规范化相同 / 包含且长度比≥0.35 / 二元组 Jaccard≥0.55）；**不重复建条**。
- 证据只留最近 3 条原话；上限 `MAX_ACTIVE=80`。

---

## 7. 冲突与安全边界

**生效优先级（从高到低）**：

```
A 级安全/标准（DRC=0、安规隔离/爬电、耐压、阻焊/开窗底线、IPC 强制项）
   > 个人 never
      > 个人 must
         > 个人 should
            > 技能默认经验值（D 级，如 1.5 mm 去耦、5 mm 晶振）
               > 模型自由发挥
```

- 用户习惯**只能收紧、不能放松** A 级底线。例：用户说“丝印不用管”，不执行 → 在回复中说明“与安全/DFM 底线冲突，仍按零重叠检查”，并把这条当作 `should`（若用户坚持且属审美项，如“位号尽量放器件中心”，才接受）。
- 发现冲突时：**停止套用、把冲突写进当轮回复**（不要让记忆静默赢），并问用户是否 `forget` 旧条。
- `pcb_memory.py` 是记事本，不执行任何策略；强制执行仍靠 SKILL §1 五条铁律与 DRC 门禁。

---

## 8. 维护：去重、上限、归档、迁移

| 动作 | 命令 | 规则 |
|---|---|---|
| 体检 | `doctor` | 活跃条数、超限、非法 level/category、近似重复、>90 天仅 1 次命中 |
| 归档 | `forget --id h-xxx` | 只改 `status=archived`，原始记录保留；**不 `rm` 记忆目录** |
| 精简 | 每 90 天或条数 >80×0.8 时 | `show` 看一遍，归档过时；`never` 一般不衰减排前面，`should` 可清理 |
| 备份/迁移 | `export --out x.json` / `import --in x.json` | 导入是**合并**：同规则计数累加、取更大 count；不删除本地已有条目 |
| 互换 | 把 `x.json` 发给同事，`import` 即可 | 个人画像属于人；`project.json` 属于项目，可直接提交 |

`habits.json` 带 `schema: 1`；未来改结构先加字段不删字段，保证旧文件可读。

---

## 9. 与 WorkBuddy 内置记忆的区别

| | `.pcb-memory/` + `~/.pcb-industrial-design/`（本技能） | `.workbuddy/memory/`（WorkBuddy 宿主） |
|---|---|---|
| 作用范围 | 所有宿主（WorkBuddy / TRAE / DSH / Cursor…） | 仅 WorkBuddy 当前项目 |
| 内容 | PCB 个人习惯 + 项目板级事实 + 评审日志 | 任意工作流日志/偏好 |
| 轨迹 | 只要这个技能被加载，命令就去读它 | 只有 WorkBuddy 自动注入 |
| 换工具 | 画像跟人走（在家目录），换宿不死 | 换到 TRAE 就没有 |

两者可同时存在，互不冲突；不要互相复制，避免一份偏好两个地方不一致。

---

## 10. 示例：一个用户的画像

`~/.pcb-industrial-design/memory/profiles/alice/PROFILE.md` 节选（示例，已脱敏；15 条活跃，可用 `show` 复现格式）：

```markdown
## 禁忌 never（5）
- h-005 [silkscreen] 丝印不得压焊盘或阻焊开窗，压了宁可去掉该器件外层丝印（×3）
- h-001 [safety] 原理图绝不允许修改，尤其摄像头 FPC 座子的原理图与引脚定义（×2）
- h-002 [process] 动手修改板子前必须先备份工程，不备份不操作（×2）
- h-003 [process] 改完必须保存→关闭→重开→重灌铺铜→重算飞线→DRC→导出 Gerber 复验，不能只看 3D 或旧结果（×2）
- h-004 [power] 电源线不得出现突然变细的瓶颈段，换层/过孔数量要够载流（×2）

## 必须 must（6）
- h-007 [workflow] 有官方参考设计就必须对照官方评估板，电源与差分优先对齐官方，不自己乱改（×3）
- h-006 [routing] 电源线与信号线必须分级定宽，禁止全板同一个宽度（×2）
- h-008 [pour] 表层底层按需铺地铜并加缝合孔，改完必须重灌铺铜（×2）
- h-009 [workflow] 必须按工业量产标准完整检查、不出错误、避免损失；达不到就如实说（×2）
- h-010 [workflow] 线宽/阻抗/载流必须用脚本实算并写出数值，禁止写没算过的“满足 100Ω”（×2）
- h-011 [workflow] 不要空烧 tokens：必须实际跑脚本/改板/复验并给结果（×2）

## 偏好 should（4）
- h-012 [placement] 布局整齐对齐、成行成列、模块化，不走线交错成乱麻（×2）
- h-013 [report] 汇报先给结论表和实测数字，未验证/需板厂确认的如实标注并写责任方（×2）
- h-014 [deliverable] 交付附完整报告与截图路径，版本号递增并写明“改前基线→改后数字”
- h-015 [deliverable] 改板交付前说明是否通过可制造性/仿真验证，不把“应该没问题”当结论
```

对应的板级事实（示例项目 `.pcb-memory/project.json`）：`board=DEMO-core`、`layers=4`、`size_mm=94x63`、`stackup=4层 1.6mm`、`reference=官方评估板`、`pcb_uuid=<your-pcb-uuid>`。

> 换一个人用：系统账号不同 → 自动是另一个空 profile，从零积累，不受 `alice` 影响。
> 换一台机器：`export`/`import` 即可带走。

---

## 11. 无本地脚本执行的平台（网页版 / 纯 API）

`pcb_memory.py` 读写的是普通 Markdown / JSON，记忆本身是文本，所以没有本地命令能力的平台也能“人工兜底”用，但**不存在自动读写**：

1. **开工注入（人做一次）**：在有 Python 的机器上运行 `python scripts/pcb_memory.py show`，把输出（≤60 条习惯 + 项目事实，约 30 行）原样贴进对话或系统提示词；模型即可按 `never > must > should` 执行。
2. **本轮更新（人做一次）**：对话结束后，让模型把本轮新偏好/纠正写成 1–3 条 `remember` 命令（`--category --level --rule --evidence`），你在有脚本的机器上执行；或留到下次在有脚本的 Agent 会话里补记。
3. **如实声明**：网页版 / 纯 API 没有跨会话自动读取和自动写入，这是平台边界，不是脚本缺陷；不要向用户承诺“记住”却没有任何文件落地。
