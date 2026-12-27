# 11 · Altium Designer / Cadence 适配（IPC-2581 / CSV → 统一快照）

> 本技能的**方法层（01–04、06–10）与软件无关**；嘉立创专用的是 `lc_gateway.py` 的实时读写桥接。
> 在 AD / Cadence 上，用 `pcb_import.py` 把原生导出转成与 `lc_gateway.snapshot()` 同结构的统一快照，
> 就能跑同一套 `pcb_audit.py` / `pcb_signal_check.py` / `gerber_check.py` / `pcb_calc.py`。
>
> **诚实声明**：`pcb_import.py` 已用合成 IPC-2581 / CSV / JSON 样例自测；**未在真机 Altium Designer、
> Cadence Allegro/OrCAD 上实测**。首次使用请按 §4 做单位与几何核对，不要直接采信结果。

---

## 1. 三步闭环（AD / Cadence 通用）

```bash
# ① 从 EDA 导出 IPC-2581（AD 常见扩展名 .cvg；Allegro/KiCad 为 .xml / .cvg）
#    AD: File > Fabrication Outputs > IPC-2581（需 IPC2581 扩展，默认随 AD 安装）
#    Allegro/OrCAD: File > Export > IPC-2581（不同版本菜单名略有差异）
#    同时导出 RS-274X Gerber + 钻孔，供 gerber_check.py 独立核验

# ② 转成统一快照（mil）
python scripts/pcb_import.py --from ipc2581 <board.cvg> -o snap.json --unit mm

# ③ 同一套审计 + 信号稳定性筛查 + Gerber 核验
python scripts/pcb_audit.py snap.json --json audit.json
python scripts/pcb_signal_check.py snap.json --json si.json
python scripts/gerber_check.py <gerber目录> --scale 50 --json check.json
python scripts/pcb_calc.py compare 10 8.283 4.4 --t 1.378   # 阻抗公式交叉核对
```

若软件不支持 IPC-2581，或导出后几何字段缺失，用 §2 的 CSV 通道兜底。

---

## 2. CSV 兜底格式（列名大小写不敏感，支持常见别名）

把 4 个表放到同一目录，或逐个用 `--lines/--vias/--pads/--comps` 指定：

| 文件 | 必需列 | 可选列 | 单位 |
|---|---|---|---|
| `lines.csv`（也认 `tracks/segments`） | `x1,y1,x2,y2,width` | `net,layer` | 由 `--unit` 指定，输出恒为 mil |
| `vias.csv` | `x,y,outer,drill` | `net,layer` | 同上 |
| `pads.csv` | `x,y,width,height` | `hole,net,layer`（`hole=0` 视为 SMD） | 同上 |
| `comps.csv`（也认 `components`） | `designator` | `layer` | 同上 |

```bash
python scripts/pcb_import.py --from csv ./export_csv -o snap.json --unit mm
python scripts/pcb_import.py --from csv --lines L.csv --vias V.csv --pads P.csv -o snap.json --unit mil
```

JSON 通道（`--from json raw.json`）接受同结构对象并自动归一别名，适合自写 AD Script / Allegro SKILL 导出。

---

## 3. IPC-2581 解析范围与已知限制

| 解析项 | 实现方式 | 限制 |
|---|---|---|
| 走线 | `<LayerFeature>/<Set>/<Line>/<Segment>/<Polyline>`、`lineDescRef` 查 `<DictionaryLineDesc>` | `<Arc>` 按起终点弦近似（线宽统计可用，弧长/精确间距失真）；警告写入 stderr |
| 过孔 | `<Via>` 的 `<Location>`、`<Drill diameter>`、外径属性 | 无外径时 `d=None`，`pcb_audit.py` 跳过该孔统计（不猜 0） |
| 焊盘 | `<Pad>` 的 `<Location>`、`<StandardPrimitiveRef>` 查 `<DictionaryStandard>`（Rect/Circle/Oval） | 异形/自定义 padstack 尺寸可能缺；`hole=None` 时不误判为 SMD |
| 网络 | `<Set net>`、`<LogicalNet>` + `<PinRef>` 反查 | 网络缺失记 `None`（报告中为 `?`），不会臆造网络名 |
| 器件 | `<Component refDes>` + `<Location>` | 位号前缀（如 `CMP:U1`）按导出原样保留 |
| 单位 | XML 声明优先，否则 `--unit`（默认 mm） | IPC-2581 A/B/C 单位由导出设置决定，未写入根属性时必须人工核对 |

---

## 4. 首次使用必做核对（防止单位/坐标错 39.37 倍）

1. `python scripts/pcb_audit.py snap.json` 看 `线宽 min` 与实际设计是否一致（例如应为 8 mil 而不是 0.2 mil 或 315 mil）。
2. 核对 `过孔` 的孔径/外径（常见 0.30 / 0.61 mm = 11.8 / 24 mil）。
3. 核对 `图元` 数量级与 EDA 报告面板一致；若 `lines=0` 或 `vias=0`，检查 `Set net` 导出选项与 `--unit`，**不要把空快照当成“板子没问题”**（脚本会直接 rc=1）。
4. 若 y 轴镜像（AD 与嘉立创 y 方向可能相反）：单段长度/线宽/间距不受影响；涉及坐标对照时先取板框 bbox 验符号。
5. 叠层、阻抗、跨分割、stub 长度等需要叠层/平面数据的判据，快照未携带时输出 `not_applicable`，须配合板厂叠层表与 `pcb_calc.py` 手工核对。

---

## 5. 与开源工具的互补定位（调研结论，2026-12）

| 工具 | 定位 | 与本技能关系 |
|---|---|---|
| `gerbv` / `pcb-cam` / `moonbit-gerberkit` | Gerber/Excellon 解析与查看、基础 DFM | 可做交叉复核；本技能 `gerber_check.py` 侧重丝印∩阻焊开窗、钢网/阻焊匹配 |
| `mfgs-us/pcb-dfm` | schema 驱动 Gerber DFM（65 项规则，缺叠层时诚实 `not_applicable`） | 思路已采纳：本技能对无叠层/平面数据的 SI 项同样给 `not_applicable`，不臆造 |
| `kicad-cli` / `kicad-tools` | KiCad 原生 DRC + 厂商规则 | 三道闸（native DRC → 厂商规则 → 板厂 DFM）不可互相替代 |
| `kisi` / `gerber2ems` / `WayriCAD` | 2D/3D 场求解、S 参数、眼图、PDN | 本技能的 `pcb_signal_check.py` 是**几何启发式预筛**，高精度 SI 应交给这类场求解器 |
| `atlc` / `rf-tool` / `wcalc` | 传输线场解与高精度公式 | 本技能 `pcb_calc.py compare` 给多模型交叉核对与适用范围告警，必要时用场解器兜底 |

> 原则：**native DRC ≠ 板厂 DFM ≠ SI 仿真**。本技能覆盖的是“评审决策 + 几何预筛 + 复验纪律”，
> 不宣称替代场求解、EMC/安规认证或板厂 CAM 审核。详见 `references/12-si-detection.md`。
