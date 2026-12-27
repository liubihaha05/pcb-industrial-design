#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pcb_import.py — 把非嘉立创 EDA 的板级数据转成统一快照（纯标准库）

统一快照格式与 lc_gateway.py snapshot() 一致，可直接喂给 pcb_audit.py 与
pcb_signal_check.py：
  {"lines":[{"x1","y1","x2","y2","w","net","layer"}],   # 单位 mil
   "vias": [{"x","y","d","h","net","layer"}],
   "pads": [{"x","y","w","h","hole","net","layer"}],
   "comps":[{"id","des","layer"}]}

输入（三选一）：
  ipc2581  Altium Designer: File > Fabrication Outputs > IPC-2581（常见 .cvg）
           Cadence Allegro / OrCAD、KiCad 8+、Zuken 的 IPC-2581 XML
  csv      任意 EDA 导出的 4 个 CSV：lines/tracks、vias、pads、comps
  json     已有 JSON（字段别名自动归一，可按 --unit 换算）

用法：
  python scripts/pcb_import.py --from ipc2581 board.cvg -o snap.json [--unit mm|mil|inch]
  python scripts/pcb_import.py --from csv ./csv_dir -o snap.json [--unit mm]
  python scripts/pcb_import.py --from csv --lines a.csv --vias b.csv -o snap.json
  python scripts/pcb_import.py --from json raw.json -o snap.json [--unit mm]

说明：
  · 输出坐标与尺寸统一为 mil（pcb_audit.py / pcb_signal_check.py 的约定）。
  · CSV 列名大小写不敏感，支持常见别名；不足字段留空，绝不臆造数值。
  · IPC-2581 的弧形按起终点弦近似并在 stderr 提示；缺单位声明时按 --unit（默认 mm）。
  · 导入结果为空（4 类图元全 0）时返回 1，不静默输出空快照。
"""
import argparse
import csv
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

TO_MIL = {"mm": 39.37007874, "mil": 1.0, "inch": 1000.0, "in": 1000.0, "cm": 393.7007874}

_XY = {"x": ("x", "posx", "pos_x", "centerx", "center_x"),
       "y": ("y", "posy", "pos_y", "centery", "center_y")}
_NET_LAYER = {"net": ("net", "net_name", "netname", "netref"),
              "layer": ("layer", "layer_ref", "layerref", "side")}
_HOLE = ("hole", "hole_size", "drill", "drill_size", "hole_diameter")
ALIASES = {
    "lines": dict(_XY, **_NET_LAYER, **{
        "x1": ("x1", "startx", "start_x", "sx"), "y1": ("y1", "starty", "start_y", "sy"),
        "x2": ("x2", "endx", "end_x", "ex"), "y2": ("y2", "endy", "end_y", "ey"),
        "w": ("w", "width", "line_width", "trace_width", "track_width", "rout_width")}),
    "vias": dict(_XY, **_NET_LAYER, **{
        "d": ("d", "outer", "diameter", "size", "pad_size"), "hole": _HOLE}),
    "pads": dict(_XY, **_NET_LAYER, **{
        "w": ("w", "width", "size_x", "pad_width"),
        "h": ("h", "height", "size_y", "pad_height"), "hole": _HOLE}),
    "comps": dict(_NET_LAYER, **{
        "id": ("id", "refdes", "ref_des", "reference", "uid"),
        "des": ("des", "designator", "refdes", "ref_des", "reference", "name")}),
}


def _utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def _num(v, default=None):
    if v is None or v == "":
        return default
    try:
        f = float(v)
        return f if f == f and abs(f) != float("inf") else default
    except (TypeError, ValueError):
        return default


def _conv(v, k):
    return None if v is None else round(v * k, 4)


def _local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _attrs(el):
    return {_local(k).lower(): v for k, v in el.attrib.items()}


def _child(el, name):
    for c in el:
        if _local(c.tag).lower() == name.lower():
            return c
    return None


def _ref_id(el, name):
    """引用 ID：兼容 <Line x lineDescRef="LD1"/> 与 <Line><LineDescRef id="LD1"/></Line>。"""
    v = _attrs(el).get(name.lower())
    if v:
        return v
    ref = _child(el, name)
    return _first_attr(ref, "id", "ref") if ref is not None else None


def _first_attr(el, *keys, default=None):
    a = _attrs(el)
    for k in keys:
        for ak, av in a.items():
            if ak.lower() == k.lower() and av not in (None, ""):
                return av
    return default


def _row_get(row, key, table="lines"):
    """按表专属别名表取 CSV / JSON 行中的值。"""
    keys = ALIASES.get(table, {}).get(key, (key,))
    low = {str(k).lower().strip().replace(" ", "_"): v for k, v in row.items()}
    for k in keys:
        if k in low and low[k] not in (None, ""):
            return low[k]
    return None


def _norm_row(row, fields, k, table):
    out = {}
    for f in fields:
        raw = _row_get(row, f, table)
        if f in ("x1", "y1", "x2", "y2", "x", "y", "w", "h", "d", "hole"):
            v = _num(raw)
            out[f] = _conv(v, k) if v is not None else None
        else:
            out[f] = str(raw).strip() if raw not in (None, "") else None
    return out


# ---------------------------------------------------------------- IPC-2581
def _parse_ipc2581(path, unit="mm"):
    """宽容解析 IPC-2581 A/B/C（Altium .cvg / Allegro / KiCad 等）。"""
    if unit.lower() not in TO_MIL:
        raise ValueError("未知单位: %s" % unit)
    k = TO_MIL[unit.lower()]
    tree = ET.parse(path)
    root = tree.getroot()
    declared = _first_attr(root, "units", "unit")
    if declared:
        du = declared.lower()
        if du in TO_MIL:
            k = TO_MIL[du]
        else:
            print("[warn] 无法识别 XML 声明单位 %r，沿用 --unit=%s" % (declared, unit), file=sys.stderr)

    # 轻量字典：LineDesc(lineWidth) 与 StandardPrimitive(Rect/Circle) 尺寸
    line_desc, prim = {}, {}
    for el in root.iter():
        tag = _local(el.tag).lower()
        a = _attrs(el)
        if tag == "linedesc" and a.get("id"):
            w = _num(a.get("linewidth") or a.get("width"))
            if w is not None:
                line_desc[a["id"]] = w  # 原始单位，后续统一乘 k
        elif tag == "standardprimitive" and a.get("id"):
            for c in el:
                ct = _local(c.tag).lower()
                ca = _attrs(c)
                if ct == "rect":
                    prim[a["id"]] = (_num(ca.get("x")), _num(ca.get("y")))
                elif ct == "circle":
                    d = _num(ca.get("diameter"))
                    prim[a["id"]] = (d, d)
                elif ct == "oval":
                    prim[a["id"]] = (_num(ca.get("width")), _num(ca.get("height")))

    # LogicalNet: (componentRef, pin) -> net
    pin_net = {}
    for el in root.iter():
        if _local(el.tag).lower() == "logicalnet":
            net = _first_attr(el, "name", "netname")
            for c in el.iter():
                if _local(c.tag).lower() == "pinref":
                    cr = _first_attr(c, "componentref", "component")
                    pn = _first_attr(c, "pin")
                    if cr and pn and net:
                        pin_net[(cr, pn)] = net

    lines, vias, pads, comps = [], [], [], []
    arc_n = 0
    # 深度优先传递 layerRef / net 上下文
    def walk(el, ctx):
        tag = _local(el.tag).lower()
        a = _attrs(el)
        c = dict(ctx)
        for key, alts in (("layer", ("layerref", "layer", "side")),
                          ("net", ("net", "netref", "netname"))):
            for alt in alts:
                if a.get(alt):
                    c[key] = a[alt]
                    break
        if tag == "component":
            ref = _first_attr(el, "refdes", "designator", "name", "id")
            loc = _child(el, "Location")
            comps.append({
                "id": ref,
                "des": ref,
                "layer": c.get("layer") or a.get("layerref") or _first_attr(el, "side"),
                "x": _conv(_num(_first_attr(loc, "x")), k) if loc is not None else None,
                "y": _conv(_num(_first_attr(loc, "y")), k) if loc is not None else None,
            })
        elif tag in ("line", "segment", "polystepsegment"):
            x1 = _num(_first_attr(el, "startx", "x1"))
            y1 = _num(_first_attr(el, "starty", "y1"))
            x2 = _num(_first_attr(el, "endx", "x2"))
            y2 = _num(_first_attr(el, "endy", "y2"))
            st, en = _child(el, "Start"), _child(el, "End")
            if st is not None:
                x1 = _num(_first_attr(st, "x")) if x1 is None else x1
                y1 = _num(_first_attr(st, "y")) if y1 is None else y1
            if en is not None:
                x2 = _num(_first_attr(en, "x")) if x2 is None else x2
                y2 = _num(_first_attr(en, "y")) if y2 is None else y2
            w = _num(_first_attr(el, "width", "linewidth"))
            if w is None and _ref_id(el, "LineDescRef"):
                w = line_desc.get(_ref_id(el, "LineDescRef"))
            if None not in (x1, y1, x2, y2) and w is not None:
                lines.append({"x1": _conv(x1, k), "y1": _conv(y1, k),
                              "x2": _conv(x2, k), "y2": _conv(y2, k),
                              "w": _conv(w, k), "net": c.get("net"), "layer": c.get("layer")})
        elif tag in ("arc", "polysteparc"):
            # 弧线按起终点弦近似：统计可用，精确弧长不保证
            nonlocal arc_n
            arc_n += 1
            x1 = _num(_first_attr(el, "startx", "x1"))
            y1 = _num(_first_attr(el, "starty", "y1"))
            x2 = _num(_first_attr(el, "endx", "x2"))
            y2 = _num(_first_attr(el, "endy", "y2"))
            w = _num(_first_attr(el, "width", "linewidth"))
            if w is None and _ref_id(el, "LineDescRef"):
                w = line_desc.get(_ref_id(el, "LineDescRef"))
            if None not in (x1, y1, x2, y2) and w is not None:
                lines.append({"x1": _conv(x1, k), "y1": _conv(y1, k),
                              "x2": _conv(x2, k), "y2": _conv(y2, k),
                              "w": _conv(w, k), "net": c.get("net"), "layer": c.get("layer")})
        elif tag in ("polyline", "polystep"):
            pts = [(x, y) for x, y in
                   ((_num(_first_attr(p, "x")), _num(_first_attr(p, "y"))) for p in el if _local(p.tag).lower() in ("point", "location"))
                   if x is not None and y is not None]
            w = _num(_first_attr(el, "width", "linewidth"))
            if w is None and _ref_id(el, "LineDescRef"):
                w = line_desc.get(_ref_id(el, "LineDescRef"))
            if w is not None:
                for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                    lines.append({"x1": _conv(x1, k), "y1": _conv(y1, k),
                                  "x2": _conv(x2, k), "y2": _conv(y2, k),
                                  "w": _conv(w, k), "net": c.get("net"), "layer": c.get("layer")})
        elif tag == "via":
            loc = _child(el, "Location")
            x = _num(_first_attr(loc if loc is not None else el, "x"))
            y = _num(_first_attr(loc if loc is not None else el, "y"))
            d = _num(_first_attr(el, "diameter", "outer", "size"))
            hole = _num(_first_attr(el, "drill", "holediameter", "hole"))
            dr = _child(el, "Drill")
            if dr is not None and hole is None:
                hole = _num(_first_attr(dr, "diameter", "drill"))
            if x is not None and y is not None:
                vias.append({"x": _conv(x, k), "y": _conv(y, k),
                             "d": _conv(d, k), "h": _conv(hole, k),
                             "net": c.get("net"), "layer": c.get("layer")})
        elif tag == "pad":
            loc = _child(el, "Location")
            x = _num(_first_attr(loc if loc is not None else el, "x"))
            y = _num(_first_attr(loc if loc is not None else el, "y"))
            w = _num(_first_attr(el, "width"))
            h = _num(_first_attr(el, "height"))
            pref = _ref_id(el, "StandardPrimitiveRef")
            if (w is None or h is None) and pref:
                pw, ph = prim.get(pref, (None, None))
                w = pw if w is None else w
                h = ph if h is None else h
            hole = _num(_first_attr(el, "hole", "drill", "holediameter"))
            dr = _child(el, "Drill")
            if dr is not None and hole is None:
                hole = _num(_first_attr(dr, "diameter", "drill"))
            net = c.get("net")
            if not net:
                pr = _child(el, "PinRef")
                if pr is not None:
                    ref = _first_attr(pr, "componentref", "component")
                    pin = _first_attr(pr, "pin")
                    net = pin_net.get((ref, pin))
            if x is not None and y is not None:
                pads.append({"x": _conv(x, k), "y": _conv(y, k),
                             "w": _conv(w, k), "h": _conv(h, k),
                             "hole": _conv(hole, k), "net": net, "layer": c.get("layer")})
        for child in el:
            walk(child, c)

    walk(root, {})
    if arc_n:
        print("[warn] %d 处弧形按起终点弦近似（线宽统计可用，弧长/精确间距会偏差）" % arc_n, file=sys.stderr)
    return {"lines": lines, "vias": vias, "pads": pads, "comps": comps}


# ---------------------------------------------------------------- CSV / JSON
def _find_csv(paths, keywords):
    for p in paths:
        low = os.path.basename(p).lower()
        if any(k in low for k in keywords):
            return p
    return None


def _read_csv(path, table, fields, k):
    if not path or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [_norm_row(r, fields, k, table) for r in csv.DictReader(f)]


def _parse_csv(source, explicit, unit="mm"):
    if unit.lower() not in TO_MIL:
        raise ValueError("未知单位: %s" % unit)
    k = TO_MIL[unit.lower()]
    ex = {key: os.path.expanduser(v) if v else None for key, v in explicit.items()}
    if os.path.isdir(source):
        all_csv = [os.path.join(source, f) for f in sorted(os.listdir(source)) if f.lower().endswith(".csv")]
    elif os.path.isfile(source):
        all_csv = [source]
    else:
        raise FileNotFoundError("CSV 路径不存在: %s" % source)
    return {
        "lines": _read_csv(ex.get("lines") or _find_csv(all_csv, ("line", "track", "segment")),
                           "lines", ("x1", "y1", "x2", "y2", "w", "net", "layer"), k),
        "vias": _read_csv(ex.get("vias") or _find_csv(all_csv, ("via",)),
                          "vias", ("x", "y", "d", "hole", "net", "layer"), k),
        "pads": _read_csv(ex.get("pads") or _find_csv(all_csv, ("pad",)),
                          "pads", ("x", "y", "w", "h", "hole", "net", "layer"), k),
        "comps": _read_csv(ex.get("comps") or _find_csv(all_csv, ("comp", "component")),
                           "comps", ("id", "des", "layer"), k),
    }


def _parse_json(path, unit="mm"):
    if unit.lower() not in TO_MIL:
        raise ValueError("未知单位: %s" % unit)
    k = TO_MIL[unit.lower()]
    raw = json.load(open(path, encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("JSON 顶层必须是对象")
    fields = {"lines": ("x1", "y1", "x2", "y2", "w", "net", "layer"),
              "vias": ("x", "y", "d", "hole", "net", "layer"),
              "pads": ("x", "y", "w", "h", "hole", "net", "layer"),
              "comps": ("id", "des", "layer")}
    out = {}
    for key, fs in fields.items():
        arr = raw.get(key) or []
        if not isinstance(arr, list):
            arr = []
        out[key] = [_norm_row(r, fs, k, key) if isinstance(r, dict) else {} for r in arr]
    return out


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="AD / Cadence / KiCad → 统一 PCB 快照")
    ap.add_argument("--from", dest="kind", required=True, choices=["ipc2581", "csv", "json"])
    ap.add_argument("source", nargs="?", help="IPC-2581 (.cvg/.xml) / CSV 目录 / JSON 文件")
    for key in ("lines", "vias", "pads", "comps"):
        ap.add_argument("--" + key, dest=key, help="显式指定该表 CSV 路径")
    ap.add_argument("--unit", default="mm", choices=list(TO_MIL), help="输入单位（输出恒为 mil）")
    ap.add_argument("-o", "--out", help="输出快照 JSON；省略则打印到 stdout")
    a = ap.parse_args()
    explicit = {key: getattr(a, key) for key in ("lines", "vias", "pads", "comps")}
    try:
        if a.kind == "ipc2581":
            if not a.source:
                raise ValueError("--from ipc2581 需要 XML 文件路径")
            snap = _parse_ipc2581(a.source, a.unit)
        elif a.kind == "csv":
            if not a.source and not any(explicit.values()):
                raise ValueError("--from csv 需要目录/文件路径或 --lines/... 显式指定")
            snap = _parse_csv(a.source or "", explicit, a.unit)
        else:
            if not a.source:
                raise ValueError("--from json 需要 JSON 文件路径")
            snap = _parse_json(a.source, a.unit)
    except Exception as e:
        print("导入失败 (%s): %s" % (a.kind, e), file=sys.stderr)
        return 1
    n = {k: len(v) for k, v in snap.items()}
    if sum(n.values()) == 0:
        print("导入为空：lines/vias/pads/comps 全 0 —— 检查导出选项与 --unit，不要把空快照当作“没问题”。",
              file=sys.stderr)
        return 1
    print("导入统计 (mil): lines=%d vias=%d pads=%d comps=%d" % (n["lines"], n["vias"], n["pads"], n["comps"]),
          file=sys.stderr)
    text = json.dumps(snap, ensure_ascii=False, indent=1)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print("snapshot ->", a.out, file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
