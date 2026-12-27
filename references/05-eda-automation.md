# 05 · 让 AI 真正改对板子：自动化闭环与踩坑清单

> 适用：任何能通过 MCP / 脚本 / API / CLI 操作 PCB 工具（EasyEDA Pro、KiCad、Altium…）的智能体。
> 目标：**每一次改动都可追溯、可回滚、可复验**，并且不被工具的缓存/渲染/自动行为骗到。


> **目录**：1 标准闭环 8 步 · 2 状态模型与缓存 · 3 对象定位与匹配 · 4 坐标系换算 · 5 改板配方 · 6 EasyEDA Pro 实测要点 · 7 踩坑清单 · 8 其他 EDA 等价做法 · 9 脚本与报告规范
---

## 1. 标准闭环（8 步，缺一不可）

```
① 备份 ─── 复制工程为 backup_before_vNN.eprj2，记 size/md5
② 勘查 ─── 实时读取（getDocumentSource / getAll），先探字段，再统计；不信旧缓存/旧报告
③ 方案 ─── 写清楚要改的每个对象的：id、当前几何、目标几何、关联对象（线端点/过孔/铺铜）
④ 干跑 ─── 脚本默认 dry-run：只打印 before → after；确认命中数量 == 预期
⑤ 应用 ─── --apply 小步执行（一次只做一类改动）；每步后立刻读回（数量、坐标、hash）
⑥ 复验 ─── save → 关闭文档 → 重新打开 → rebuildAllCopperRegions → 重算飞线 → DRC → UNROUTED
⑦ 独立核验 ─ 导出 Gerber → 解压到新目录 → gerber_check.py → 记录数字
⑧ 报告 ─── 改了什么表 + 前后对比 + 遗留风险 + 备份路径；追加到当日工作日志
```
**任一步失败 → 停止 → 读错误原文 → 定位原因 → 修复走查；不要“带病继续”。**
**任何“回滚”只能从备份恢复**（不要试图“反向改回去”，几何改多了很难完全一致）。

---

## 2. 状态模型与缓存（为什么会“改了却看不到/报了假错”）

| 你做了什么 | 需要立刻做的 | 不做会怎样（本项目实例） |
|---|---|---|
| 改走线/过孔/器件位置 | save → **关闭 PCB → 重新打开** → rebuild 铺铜 → 重算飞线 → DRC | DRC 可能是旧结果；或 rebuild 后立刻 DRC 报 54 条假“No Connection”（L15 地平面连接判断未刷新），重开后 0 |
| 移动器件（焊盘变位） | 同步改**所有相连走线端点**到新焊盘中心 | 走线悬空 0.1–0.3 mm → 飞线/未连接；DRC 报 Safe Spacing |
| 改线端点后 EDA 自动拆线 | 用 `getAll()` 按几何重新查 live id；旧 id 改线会报 `isAsync` 错误 | 旧 id 改线报 `Cannot read properties of undefined (reading 'isAsync')` |
| 改封装库丝印/几何 | 编辑器源修改写回 → 关重开 PCB → 重新导出 Gerber | 头两次导出的 Gerber 仍是旧丝印，误判“库修改未生效”（实际是另一端还有残留图元） |
| 铺铜（先有铺铜后改线/改件） | rebuild 全部铜皮区域；确认无“仍无连接”报警 | 铜皮压新器件/不避让 → DRC Safe Spacing 3 条 |
| 导出 Gerber | 导出到可写目录（桌面）；检查 zip 时间；解压到**新目录** | 导出到工程内目录报 `SAVE_FAILED`；检查旧目录得到旧结果 |
| 读大对象（整板源文本） | 返回 `__largeResult` 时读 `path` 指向的文件，不要当 JSON 解析 | 误当 JSON → 解析异常/空结果 |

**三个“必须”**：改完必须**重开**；DRC 必须看**重开后**的；结论必须来自**导出 Gerber**。

---

## 3. 对象定位与匹配规范（避免改错对象）

1. **不要用 ticket/序号匹配**：封装库编辑保存后 ticket 会重编号（本项目 J1 的 ticket 33 → 146；U6 273811 → 416）。
   → 用**内容哈希**：`(layerId, type, 几何 path JSON 排序后)` 做 key，命中才改。
2. 走线/过孔：用 `primitiveId`（稳定），但**自动拆线/合并后 id 会变** → 改线前用“起终点坐标（±0.01mil）”在 `getAll()` 里查 live 对象。
3. 器件：用位号（Designator）定位；实例 id 可变但位号不变。
4. 批量改动：**先 dry-run 打印命中/未命中**，要求“命中数 == 预期”，否则中止。
5. 删除前先数、删后数：删除 N 条线，检查总数减少 N（或按预期拆分变化），并检查是否有同网重复段残留。
6. 读回校验：写回封装库后重新 `getDocumentSource`，检查新坐标字符串存在 + 长度合理；写 PCB 后读源或读对象几何检查。

---

## 4. 坐标系与换算（错一个符号全盘皆输）

| 系统 | 约定 | 换算 |
|---|---|---|
| EDA 内部（EasyEDA Pro 本项目） | 单位 mil；**y 向上**（与屏幕/数学一致） | 板 mm：`mmx=(x−OX)/MM`，`mmy=(OY−y)/MM`（**y 向下**） |
| 板坐标（本手册/评审用） | mm，原点=板框左上角，**y 向下**（顶视图） | 与 EDA：`mmy=(topY−y)/MM` |
| Gerber 坐标（导出） | mm，**y 向上**，原点与 EDA 画布相关 | 到板坐标（原点左上，y 向下）：`bx = X − outline.minX`，`by = outline.maxY − Y` |
| 栅格渲染像素 | px = (坐标 − 视窗原点) × scale；图像 y 向下 | 板 mm = `px/scale + 视窗原点`（不要 +1/−1 混用：`render` 内是 `(x−x0)*scale`，读像素时 `x0 + px/scale`） |
| mil ↔ mm | 1 mil = 0.0254 mm；1 mm = 39.3701 mil | — |

**血的教训（本项目）**：U7 旁是 U6 四角定位柱孔，板坐标 y 向下时，**向下移（板 y 增大 = EDA y 减小）** 才能离开柱孔开窗；当时写成“上移”越移越近。改方向前先在纸上画“板坐标 + 焊盘/开窗的 bbox”，算清楚再动。

**通用做法**：写一个 `bmm(X,Y)` 函数 + 打印原/新版 bbox，用两个已知点验证（如板框左上/右下），再批量换算。

---

## 5. 常见改板配方（可直接复用）

### 5.1 移动一个器件 + 重接走线
```
1) 记录旧位置、旧角度、每个焊盘旧中心（padCenter + 角度旋转）
2) 计算每个 pad 的新中心
3) modify(component.id, {x:newX, y:newY, ...只改位置，保持角度})
4) 对每条“端点落在旧焊盘中心”的走线：把该端点改成新中心
   - 若线被自动拆分：重新 getAll，按“另一端坐标不变、旧端点匹配”找新 id
5) 检查有没有产生孤立小段（悬空 stub）→ 删除
6) rebuild 铺铜 → 检查 DRC → 保存 → 重开 → DRC
```
- 端点匹配容差：0.05 mil（0.001 mm）；「旧中心」要从几何实测，不要抄上次代码里的数。
- 多条线都接到同一焊盘时，每一条都要改（本项目 U7 改了 4 条 + 删 1 段悬空短线）。

### 5.2 改走线宽度（按网络分级）
- 按 `net` 分组 → 统计当前宽度直方图 → 与“线宽分级表”比对 → 只改需要改的。
- 注意：**差分对、时钟先不动**；先改主干，再改分支；改完看有没有新 DRC（加宽会撞邻近）。
- 降宽要有依据（过孔/安装孔避让），并在报告列出“降宽段位置 + 长度”。

### 5.3 封装库丝印修正（避免压开窗）
```
1) openInEditor(uuid, LIB) → waitForDocumentReady → getDocumentSource()（注意首次可能返回别的封装，
   要轮询到源前 ~600 字符包含目标 uuid；项目用 open_and_read 轮询 8 次）
2) 按 (layerId=3, type, path) 内容匹配待改行（不是 ticket）
3) 生成新 src：POLY 路径改点、FILL 路径改点、整行删除
4) updateDocumentSource(uuid, LIB, newSrc) → 读回：hasUuid && 包含新坐标
5) 关重开 PCB → DRC → 导出 Gerber → gerber_check（丝印∩开窗）
```
- 改库影响所有实例，**先评估同封装其他实例**是否会因此缺丝印/错位。
- 库源里 FILL 的 path 是 `[[...]]` 嵌套多边形，POLY 是扁平 `[...]`；坐标顺序很关键（本项目 SOD-123 FILL 30 的顶点顺序与假定不同，第一次改错）。
- 只修某实例 → 在 PCB 实例层删该丝印（若支持），否则移器件。

### 5.4 重灌铺铜 / 修“假 DRC”
- 改器件/走线/板框后必做：`rebuildAllCopperRegions`（或 EDA 的“重建全部铺铜区域”）。
- rebuild 后不要马上信 DRC：save → close → reopen → 重算飞线 → DRC。
- 若 rebuild 后 DRC 出现大量“No Connection”集中在内层地平面：说明连接判断没刷新，**重开即可**（本项目 54 条假告警 → 重开 0）。

### 5.5 添加/修改缝合孔
- 批量创建过孔（0.3/0.61，GND 网络，盖油）→ 检查与最近走线/焊盘/异网铜的间距（规则 0.25 mm）→ 撞了就把孔移 0.1–0.2 mm 或跳过。
- 加完必须 rebuild（新增孔会影响铺铜避让）→ 保存重开 → DRC。
- 目标指标：GND 孔占比 50–75%、回流孔 1.0 mm 内、板边缝合 ≤5 mm。

### 5.6 删旧线/重布（MIPI 这类）
1) 备份 → 2) 列出要删的网络的全部走线/过孔（数量、id）→ 3) 删除并数数 → 4) 按“成对平行、等距、少换层”新布 → 5) 用几何脚本检查新线间距（对线、对孔、对焊盘）→ 6) DRC/重开 → 7) 长度报表（每对 P/N 长度、skew、过孔数）。

### 5.7 让“数值结论”可复现
- 每次检查输出一个 JSON（Gerber 目录、scale、各计数、位置列表），报告里的每个数字注明来源脚本与命令。
- 同一结论两次计算要一致；**发现前后不一致 → 以最新一次脚本输出为准，并更正报告**（本项目 Zdiff 127.9Ω vs 曾写 100Ω 的教训）。

---

## 6. EasyEDA Pro 4.1.128 实测要点（网关 / MCP 方式）

### 6.0 开启桥接（用户在 EDA 里点一次，之后脚本才能连）

1. 打开 **嘉立创 EDA 专业版**，顶部菜单点 **`Run API Gateway`** → **`开启桥接...`**
   （同下拉里的 `设置...` 可看端口/令牌；一般用默认即可）。
2. 成功后本机出现 `%LOCALAPPDATA%\easyeda-gateway\endpoint.json` 与 `tokens.json`
   （Windows；其他系统见 `lc_gateway.py` 的 `_home()` 候选路径）。**Token 不写进任何报告/仓库。**
3. 在 EDA 里打开目标工程，并停在 **PCB 页面**（脚本的 `js` 在“当前活动文档”执行）。
4. 自检：`python scripts/lc_gateway.py status` → `gateway ONLINE, tools: N` + 当前文档；
   然后 `probe` 看字段。显示 `OFFLINE` = 桥接没开/刚关掉，让用户按第 1 步重开，**不要硬调**。
   CLI 所有需要网关的子命令（`probe/tools/drc/cycle/snapshot/gerber/...`）先做一次快速连通探测：
   离线时只打印 `gateway OFFLINE: ...` + 提示并返回退出码 1，不抛 traceback；`pcb_audit.py` 无快照且离线同样退出码 1。
5. 自动识别 DRC：`python scripts/lc_gateway.py drc` 调 `eda_check run_drc target=pcb` 与
   `get_unrouted target=pcb`，打印 `DRC TOTAL` 与 `UNROUTED`。**改完必须先 `cycle <uuid>`（保存→关→重开）
   再 `drc`**；`eda.pcb_Drc.checkDetailed` 可能给旧结果。
   失败语义：`drc()` 失败返回 `{'total': -1, 'violations': [], 'raw': ...}`；`unrouted()` 失败返回 `(-1, [])`（明细永远是列表）；
   CLI 在 `DRC TOTAL -1` 或 `UNROUTED -1` 时返回退出码 1，调用方/`&&` 链不会误判成功。
   `pcb_audit.py` 对缺少 `lines/vias/pads/comps` 的 JSON 或四项全空的快照返回退出码 1（不再静默报告“0 线段/0 过孔”）；所有脚本把 stdout/stderr 重配为 UTF-8，管道捕获不乱码。
6. 没开桥接也能验证“脚本本身没坏”：`python scripts/selftest_gateway.py` 起本地假网关跑通
   status/probe/drc/cycle/snapshot/gerber 与 pcb_audit（40 项，含失败返回、离线 CLI 返回码与输入校验）。它只证明协议层与指标计算正确，
   **不等于真机验证**——第一次连上真 EDA 后必须跑 `probe` 核对该版本字段名。

> 角色分工：`开启桥接` 是用户手动动作，不能由脚本代点；脚本只读桥接写出的配置并调用它。
> 另：EDA 内置 `eda.pcb_Document.autoRouting()/autoLayout()/startAutoRouting()/getAutoJobStatus()/getAutoJobLog()`
> 为 beta 自动布线/布局——可试，但**质量不保证**，不替代 02 的分级/差分/回流规则；用它前先备份、用完照 03 复验。

| 目的 | 调用/要点 |
|---|---|
| 通用调用 | 网关 `tools/call` 名 `eda_project` / `eda_pcb` / `eda_lib` / `eda_dmt` 等 + 脚本通道（`js` 执行一段 async 代码 return 结果） |
| 读取文档源 | `await eda.sys_FileManager.getDocumentSource()`（需先确保目标文档为活动/打开）；返回可能是大结果对象（读 `path` 文件） |
| 保存 | `eda_project` `save_document uuid=<pcb uuid>` → 返回 `saved:true, target:pcb` |
| 打开/关闭 | 打开页面后拿 `tabId`（如 `<uuid>@...`）；关闭用 `eda.dmt_EditorControl.closeDocument(tabId)`；`getSplitScreenTree()` 可能返回非数组，别依赖 |
| 改器件 | `eda.pcb_PrimitiveComponent.modify(id, {x, y})`（先用 get 看字段名） |
| 改走线 | `eda.pcb_PrimitiveLine.modify(id, {startX,startY,endX,endY})`；id 失效时 getAll 重查 |
| 过孔 | `eda.pcb_PrimitiveVia.create/modify/remove` 类（先探测存在的方法名） |
| 重灌铺铜 | `eda.pcb_PrimitivePour` / `rebuildAllCopperRegions` 相关（项目中 `ops.rebuild()`） |
| DRC / 未布线 | `ops.check()`/`drc()`/`unrouted()`（具体方法见 ops.py；结果要求 DRC TOTAL 与 UNROUTED 两个数字） |
| 封装库编辑 | `eda.lib_Footprint.openInEditor(uuid, LIB)` → `dmt_EditorControl.waitForDocumentReady(tab)` → `sys_FileManager.getDocumentSource()` → 改 → `eda.lib_Footprint.updateDocumentSource(uuid, LIB, src)`；`LIB=573c0104…`（库 uuid，owner 为当前用户） |
| 封装库读取（只读） | `eda.lib_Footprint.getDocumentSource(uuid, LIB)` 可读回已写入的库源（用于校验）；但**写回必须走编辑器源**（直接对只读源写回返回 false） |
| 导出 Gerber | `eda_export` `export_gerber` 带 `path`（写到桌面可写目录），`overwrite:true`；导出后在桌面拿 zip |
| 项目文件 | `.eprj2` 是 LCEDA 自己的格式（SQLite，非 zip）；**库/封装不一定在工程文件内**，复制工程不等于复制库；备份要连工程 +（如可能）库导出 |

> 不同版本 API 名可能变化：**动笔前先 `list/get` 探一遍方法名与返回结构**（本项目多个报错就是这样解决的：`getSplitScreenTree` 非数组、`getGeometry` 返回 undefined、`save_document uuid=<封装>` 报 `DOCUMENT_NOT_FOUND`）。

---

## 7. 踩坑清单（本项目真实发生，按“症状 → 原因 → 处理”）

| # | 症状 | 原因 | 处理 |
|---|---|---|---|
| 1 | 改封装库 dry-run 命中 0 条 | 按 ticket 匹配；保存后 ticket 重编号 | 改按 `(layer,type,path)` 匹配 |
| 2 | 写回库后 Gerber 没变 | 改完没重开 PCB / 导出的是旧目录 / 另有残留图元 | 关重开 + 导出新 zip + 解压新目录；逐条定位残留 |
| 3 | 直接写 `lib_Footprint.getDocumentSource` 返回 false | 该源是只读派生 | 用 `openInEditor` 的编辑器源 |
| 4 | `getDocumentSource` 首次拿到别的封装 | 编辑器异步打开 | 轮询到源含目标 uuid（≤8 次） |
| 5 | 移动器件后 DRC 3 条 Safe Spacing | 新位置压到 GND 铺铜 | rebuild 铺铜 → 保存重开 → DRC=0 |
| 6 | rebuild 后 DRC 54 条 No Connection（内层地） | 连接判断缓存未刷新 | 保存→关→重开→重算→DRC=0 |
| 7 | 改线报 `isAsync` undefined | 该 id 已被自动拆线替换 | getAll 按几何找 live id |
| 8 | 删了旧线还有一条旧走线报间距 | 旧网络铜缓存/残留对象 | 全量搜该坐标区间对象，删除 |
| 9 | 移件后走线“看似连着”实际悬空 | 没改线端点 | 端点改到新焊盘中心；查飞线/DRC |
| 10 | 改完方向越改越压 | y 轴方向搞反（板 y 向下 vs EDA y 向上） | 先画 bbox 验算符号 |
| 11 | 导出 Gerber 报 `SAVE_FAILED` | 输出路径在工程受限目录 | 写桌面/用户可写目录 |
| 12 | 结果对象不是预期 JSON | 大结果转存文件（`__largeResult` + path） | 读文件 |
| 13 | DRC 数字每次不一样 | 改完未重开 / 未重灌 | 固定流程：保存→关→开→重建→重算→DRC |
| 14 | FILL 改错导致图形乱 | FILL 是嵌套多边形、顶点顺序与假设不同 | 打印原 path 的每个点核对，再改 |
| 15 | 报告数字前后矛盾（Zdiff 100 vs 128） | 引用了旧结论/没复算 | 全部数字用脚本重算，更新报告 |
| 16 | 命令被沙箱误杀（含 `ls` 等） | 环境安全策略 | 用单命令 / `--json` 落盘 / 换更简单命令；失败不要硬重试等价命令 |
| 17 | 器件焊接/丝印重复改两次 | 实例层 + 封装库层同时改 | 二选一：影响多实例改库，单实例改件/删段 |
| 18 | 有丝印“看不见但检查报重叠” | 3D 视图不显示底层/细线 | 只信 Gerber 栅格检查 |

---

## 8. 非 EasyEDA 工具（KiCad / Altium / 立创手动）时的等价做法

| 闭环步骤 | KiCad | Altium | 纯手动（GUI） |
|---|---|---|---|
| 备份 | 复制工程目录 | 复制 PrjPCB | 另存 vNN |
| 读取/统计 | `kicad-cli` / `.kicad_pcb` s-expr 解析 | 导出 IPC-2581/ODB++ 或脚本 | 报告面板 |
| DRC/未布 | `kicad-cli pcb drc` + `--unconnected` | Design → Rules Check → 记录 | Tools→DRC |
| 改板 | Python（`kipy`/s-expr 编辑）或 GUI | 脚本/GUI | 手动 |
| Gerber | `kicad-cli pcb export gerbers` + drill | Gerber 输出 | 导出 |
| 独立核验 | 同一 `gerber_check.py` | 同一个 | 同一个 |
| 铺铜重灌 | `B` 键 / 重新填充 | Repour | 重新铺铜 |
| 关键纪律 | 同左：改完关重开 DRC；看 Gerber | 同 | 同 |

---

## 9. 脚本与报告产出规范

- 脚本放 `analysis/route_tools/`（或 `scripts/`），命名 `vNN_动作.py`；每个版本一个号。
- 每个版本产出：`vNN_*.json`（实测数据）、`vNN_gerber/`（解压目录）、`PCB2_vNN_*报告.md`。
- 报告里必须能复现：**命令 + 输入 + 输出数字**；基线数字（改动前）与结果数字（改动后）。
- 工作日志：当日 `.workbuddy/memory/YYYY-MM-DD.md` 追加“改了什么 + 教训 + 文件路径”；长期记忆写 `MEMORY.md` 只放稳定规则/约定。
