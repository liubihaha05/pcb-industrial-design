#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pcb_signal_check.py — 信号线稳定性几何预筛（纯标准库）

输入：统一快照 JSON（lc_gateway.snapshot() 或 pcb_import.py 输出，单位 mil）。
输出：文本报告 + 可选 --json；不能从快照判定的项明确写 not_applicable，绝不臆造“合格”。

检测项（均为几何启发式预筛，不替代 2D/3D 场求解与 TDR 实测）：
  1. 长距离并行串扰候选（3W 经验规则，D 级；理论见 NISTIR 5015）
  2. 同网同层走线宽度突变 → 阻抗不连续候选（Bogatin 2011，A/C 级原则）
  3. 差分对宽度/长度一致性（skew 阈值按接口规范输入，默认 6 mil≈0.152 mm 为 MIPI 示例）
  4. 高速网换层过孔附近的 GND 回流孔（1 mm 内，D 级经验；Ciccomancini Scogna & Bogatin 2010）
  5. 跨分割 / 过孔 stub / 板边间距：缺平面/叠层/板框数据时输出 not_applicable

用法：
  python scripts/pcb_signal_check.py snap.json --json si.json
  python scripts/pcb_signal_check.py snap.json --min-parallel-mm 5 --skew-mil 6 --high-speed "MIPI,USB"
"""
import argparse
import json
import math
import os
import sys
from collections import Counter, defaultdict

MM2MIL = 39.37007874
HS_HINTS = ("MIPI", "CSI", "DSI", "USB", "HDMI", "ETH", "RGMII", "LVDS", "PCIE", "DDR", "SDIO", "CLK")


def _utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def _num(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _seg(l):
    return (_num(l.get("x1")), _num(l.get("y1")), _num(l.get("x2")), _num(l.get("y2")),
            _num(l.get("w")))


def _seg_len(x1, y1, x2, y2):
    return math.hypot(x2 - x1, y2 - y1)


def _point_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    ll = dx * dx + dy * dy
    if ll <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / ll))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _angle_bucket(x1, y1, x2, y2, deg=5.0):
    n = int(round(180.0 / deg))
    a = math.atan2(y2 - y1, x2 - x1) % math.pi
    return int(round(a / math.radians(deg))) % n


def _parallel_gap(l1, l2, tol_deg=5.0):
    """近似平行线段的最小边到边间距与重叠长度；非平行返回 None。"""
    x1, y1, x2, y2, w1 = l1
    a1, b1, a2, b2, w2 = l2
    ll1 = _seg_len(x1, y1, x2, y2)
    ll2 = _seg_len(a1, b1, a2, b2)
    if ll1 < 1e-9 or ll2 < 1e-9:
        return None
    u1 = ((x2 - x1) / ll1, (y2 - y1) / ll1)
    u2 = ((a2 - a1) / ll2, (b2 - b1) / ll2)
    dot = abs(u1[0] * u2[0] + u1[1] * u2[1])
    if dot < math.cos(math.radians(tol_deg)):
        return None
    # 将 l2 两端投影到 l1 方向求重叠区间
    p1 = ((a1 - x1) * u1[0] + (b1 - y1) * u1[1])
    p2 = ((a2 - x1) * u1[0] + (b2 - y1) * u1[1])
    lo = max(0.0, min(p1, p2))
    hi = min(ll1, max(p1, p2))
    overlap = hi - lo
    if overlap <= 0:
        return None
    # 在重叠段上取 9 个采样点，求到 l2 的最短距离
    gap = float("inf")
    for i in range(9):
        t = lo + overlap * i / 8.0
        px, py = x1 + u1[0] * t, y1 + u1[1] * t
        gap = min(gap, _point_seg_dist(px, py, a1, b1, a2, b2))
    edge_gap = gap - (w1 + w2) / 2.0
    return edge_gap, overlap


def _crosstalk(lines, factor, min_parallel_mil):
    """空间网格 + 方向分桶，避免 O(n²)；返回 (总命中数, 最严重若干条)。"""
    by_layer = defaultdict(list)
    for i, l in enumerate(lines):
        by_layer[str(l.get("layer") or "?")].append(i)
    hits = []
    cell = 100.0  # mil 网格
    for layer, idxs in by_layer.items():
        grid = defaultdict(list)
        buckets = defaultdict(list)
        for i in idxs:
            x1, y1, x2, y2, w = _seg(lines[i])
            if w <= 0 or _seg_len(x1, y1, x2, y2) < 1.0:
                continue
            buckets[_angle_bucket(x1, y1, x2, y2)].append(i)
            x0, xx = (min(x1, x2) - cell, max(x1, x2) + cell)
            y0, yy = (min(y1, y2) - cell, max(y1, y2) + cell)
            for gx in range(int(math.floor(x0 / cell)), int(math.floor(xx / cell)) + 1):
                for gy in range(int(math.floor(y0 / cell)), int(math.floor(yy / cell)) + 1):
                    grid[(gx, gy)].append(i)
        seen = set()
        for i in idxs:
            x1, y1, x2, y2, w1 = _seg(lines[i])
            if w1 <= 0 or _seg_len(x1, y1, x2, y2) < 1.0:
                continue
            n1 = str(lines[i].get("net") or "")
            if not n1:
                continue
            bi = _angle_bucket(x1, y1, x2, y2)
            cand = set()
            for b in (bi - 1, bi, bi + 1):
                cand.update(buckets[b % 36])
            x0, xx = (min(x1, x2) - cell, max(x1, x2) + cell)
            y0, yy = (min(y1, y2) - cell, max(y1, y2) + cell)
            for gx in range(int(math.floor(x0 / cell)), int(math.floor(xx / cell)) + 1):
                for gy in range(int(math.floor(y0 / cell)), int(math.floor(yy / cell)) + 1):
                    cand.update(grid.get((gx, gy), ()))
            for j in cand:
                if j <= i or (i, j) in seen:
                    continue
                seen.add((i, j))
                n2 = str(lines[j].get("net") or "")
                if not n2 or n1 == n2:
                    continue
                r = _parallel_gap((x1, y1, x2, y2, w1), _seg(lines[j]))
                if r is None:
                    continue
                gap, overlap = r
                limit = factor * max(w1, _num(lines[j].get("w")))
                if gap < limit and overlap >= min_parallel_mil:
                    hits.append({
                        "net_a": n1, "net_b": n2, "layer": layer,
                        "gap_mil": round(gap, 1), "gap_mm": round(gap * MM2MIL ** -1, 3),
                        "limit_mil": round(limit, 1), "parallel_mm": round(overlap * MM2MIL ** -1, 2),
                        "x": round(x1, 1), "y": round(y1, 1),
                    })
    hits.sort(key=lambda d: (-d["parallel_mm"], d["gap_mil"]))
    return len(hits), hits[:20]


def _width_steps(lines, ratio=1.5):
    """同网同层端点相接的相邻线段宽度突变。"""
    by_net_layer = defaultdict(list)
    for i, l in enumerate(lines):
        w = _num(l.get("w"))
        if w <= 0:
            continue
        by_net_layer[(str(l.get("net") or "?"), str(l.get("layer") or "?"))].append(i)
    hits = []
    for (net, layer), idxs in by_net_layer.items():
        ends = defaultdict(list)
        for i in idxs:
            x1, y1, x2, y2, _ = _seg(lines[i])
            ends[(round(x1, 1), round(y1, 1))].append(i)
            ends[(round(x2, 1), round(y2, 1))].append(i)
        seen = set()
        for pair in ends.values():
            if len(pair) < 2:
                continue
            for a_idx in range(len(pair)):
                for b_idx in range(a_idx + 1, len(pair)):
                    i, j = sorted((pair[a_idx], pair[b_idx]))
                    if (i, j) in seen:
                        continue
                    seen.add((i, j))
                    w1, w2 = _num(lines[i].get("w")), _num(lines[j].get("w"))
                    lo, hi = min(w1, w2), max(w1, w2)
                    if lo <= 0 or hi / lo < ratio:
                        continue
                    x1, y1, x2, y2, _ = _seg(lines[i])
                    narrow_len = _seg_len(x1, y1, x2, y2) if w1 == lo else _seg_len(
                        *(_seg(lines[j])[:4]))
                    if narrow_len <= 3.0 * lo:  # 短出线颈缩不算长距离阻抗突变
                        continue
                    hits.append({"net": net, "layer": layer, "w_narrow": round(lo, 1),
                                 "w_wide": round(hi, 1), "ratio": round(hi / lo, 2),
                                 "narrow_len_mm": round(narrow_len * MM2MIL ** -1, 2),
                                 "x": round(x1, 1), "y": round(y1, 1)})
    hits.sort(key=lambda d: -d["ratio"])
    return len(hits), hits[:15]


def _diff_pairs(lines, skew_mil):
    """按常见命名规则识别差分对并核对宽度/长度一致性。"""
    groups = defaultdict(lambda: {"P": [], "N": []})
    for l in lines:
        net = str(l.get("net") or "")
        if not net:
            continue
        up = net.upper()
        side = None
        base = up
        for pos, neg in (("_P", "_N"), ("_DP", "_DN"), ("+", "-"), ("_POS", "_NEG"), ("_P", "_M")):
            if up.endswith(pos):
                side, base = "P", up[:-len(pos)]
                break
            if up.endswith(neg):
                side, base = "N", up[:-len(neg)]
                break
        if side:
            groups[base][side].append(l)
    out = []
    for base, pair in sorted(groups.items()):
        p, n = pair["P"], pair["N"]
        if not p or not n:
            continue
        lp = sum(_seg_len(*_seg(l)[:4]) for l in p)
        ln = sum(_seg_len(*_seg(l)[:4]) for l in n)
        wp = Counter(round(_num(l.get("w")), 1) for l in p)
        wn = Counter(round(_num(l.get("w")), 1) for l in n)
        skew = abs(lp - ln)
        out.append({
            "pair": base, "len_p_mm": round(lp * MM2MIL ** -1, 2), "len_n_mm": round(ln * MM2MIL ** -1, 2),
            "skew_mil": round(skew, 1), "skew_mm": round(skew * MM2MIL ** -1, 3),
            "skew_over": skew > skew_mil,
            "width_p_mil": wp.most_common(1)[0][0] if wp else None,
            "width_n_mil": wn.most_common(1)[0][0] if wn else None,
            "width_mismatch": bool(wp and wn and wp.most_common(1)[0][0] != wn.most_common(1)[0][0]),
        })
    return out


def analyze(snap, factor=3.0, min_parallel_mm=5.0, skew_mil=6.0, high_speed=None):
    lines = snap.get("lines") or []
    vias = snap.get("vias") or []
    out = {
        "input_counts": {"lines": len(lines), "vias": len(vias),
                         "pads": len(snap.get("pads") or []), "comps": len(snap.get("comps") or [])},
        "basis": "几何启发式预筛；依据等级 A 标准 / C 应用笔记 / D 经验值，详见 references/12-si-detection.md",
        "not_applicable": [],
    }
    hs = [s.upper() for s in (high_speed or list(HS_HINTS))]
    is_hs = lambda net: any(h in str(net or "").upper() for h in hs)

    # 1. 串扰
    c_n, c_worst = _crosstalk(lines, factor, min_parallel_mm * MM2MIL)
    out["crosstalk_3w"] = {
        "basis": "D 级 3W 经验规则（中心距≥3W）；物理依据 NISTIR 5015 / Hall 耦合线理论",
        "rule": "同层异网近平行、边到边间距 < %.1f×max(w1,w2) 且重叠长度 ≥ %g mm" % (factor, min_parallel_mm),
        "count": c_n, "worst": c_worst,
    }

    # 2. 线宽突变 / 阻抗不连续
    s_n, s_worst = _width_steps(lines)
    out["width_discontinuity"] = {
        "basis": "A/C 级原则：Bogatin 2011 均匀传输线与“不连续尽可能短”",
        "rule": "同网同层端点相接、宽度比 ≥1.5 且窄段长 >3×窄宽",
        "count": s_n, "worst": s_worst,
    }

    # 3. 差分对
    pairs = _diff_pairs(lines, skew_mil)
    out["diff_pair"] = {
        "basis": "接口规范（如 MIPI 对内 skew <0.152 mm）；skew 阈值由 --skew-mil 指定，默认 6 mil 仅为示例",
        "skew_limit_mil": skew_mil, "pairs_found": len(pairs),
        "skew_over_count": sum(1 for p in pairs if p["skew_over"]),
        "width_mismatch_count": sum(1 for p in pairs if p["width_mismatch"]),
        "detail": pairs[:20],
    }

    # 4. 高速网换层过孔附近 GND 回流孔
    gnd_vias = [(float(_num(v.get("x"))), float(_num(v.get("y"))))
                for v in vias if str(v.get("net") or "").upper().startswith("GND")]
    hs_vias = [v for v in vias if is_hs(v.get("net"))]
    ref_miss = []
    if hs_vias:
        if not gnd_vias:
            out["not_applicable"].append("return_via: 快照中没有 GND 网络过孔，无法判定换层回流孔（不臆造为通过）")
        else:
            for v in hs_vias:
                vx, vy = _num(v.get("x")), _num(v.get("y"))
                dmin = min(math.hypot(vx - gx, vy - gy) for gx, gy in gnd_vias)
                if dmin > 39.37:  # 1 mm
                    ref_miss.append({"net": v.get("net"), "x": round(vx, 1), "y": round(vy, 1),
                                     "nearest_gnd_mm": round(dmin * MM2MIL ** -1, 2)})
            ref_miss.sort(key=lambda d: -d["nearest_gnd_mm"])
    out["return_via"] = {
        "basis": "D 级经验（换层孔 1 mm 内配 GND 回流孔）；Ciccomancini Scogna & Bogatin 2010 证明回流不连续影响显著",
        "high_speed_vias": len(hs_vias), "gnd_vias": len(gnd_vias),
        "missing_1mm_count": len(ref_miss), "worst": ref_miss[:15],
        "note": "有 GND 过孔记录时才判定；跨分割仍需参考平面多边形，见 not_applicable",
    }

    # 5. 数据不足的项：诚实标注，绝不假装通过
    if not snap.get("planes") and not snap.get("zones"):
        out["not_applicable"].append("plane_split: 快照无参考平面/铜皮多边形，无法判定信号跨分割")
    if not snap.get("stackup") and not snap.get("outline"):
        out["not_applicable"].append("via_stub / edge_clearance: 快照无叠层、背钻与板框数据，无法判定残桩与板边间距")
    return out


def _summary(m):
    L = []
    L.append('输入: 线段 %d | 过孔 %d | 焊盘 %d | 器件 %d（单位 mil）' % (
        m["input_counts"]["lines"], m["input_counts"]["vias"],
        m["input_counts"]["pads"], m["input_counts"]["comps"]))
    c = m["crosstalk_3w"]
    L.append('[D级] 3W 长距离并行串扰候选: %d 处（%s）' % (c["count"], c["rule"]))
    for h in c["worst"][:6]:
        L.append('   %s ↔ %s L%s gap=%.2fmm(<%.2f) 并行 %.2fmm @(%.0f,%.0f)' % (
            h["net_a"], h["net_b"], h["layer"], h["gap_mm"], h["limit_mil"] * MM2MIL ** -1,
            h["parallel_mm"], h["x"], h["y"]))
    w = m["width_discontinuity"]
    L.append('[A/C级] 线宽突变/阻抗不连续候选: %d 处（%s）' % (w["count"], w["rule"]))
    for h in w["worst"][:5]:
        L.append('   %s L%s %.1f→%.1f mil (%.2f×) 窄段 %.2fmm @(%.0f,%.0f)' % (
            h["net"], h["layer"], h["w_wide"], h["w_narrow"], h["ratio"],
            h["narrow_len_mm"], h["x"], h["y"]))
    d = m["diff_pair"]
    L.append('[接口] 差分对: 识别 %d 对，skew 超 %g mil 有 %d 对，宽度不等 %d 对' % (
        d["pairs_found"], d["skew_limit_mil"], d["skew_over_count"], d["width_mismatch_count"]))
    for p in d["detail"][:8]:
        if p["skew_over"] or p["width_mismatch"]:
            L.append('   %s skew=%.3fmm w=%s/%s mil' % (
                p["pair"], p["skew_mm"], p["width_p_mil"], p["width_n_mil"]))
    r = m["return_via"]
    L.append('[D级] 高速网过孔 %d 个 / GND 过孔 %d 个；1mm 内无 GND 回流孔: %d 个' % (
        r["high_speed_vias"], r["gnd_vias"], r["missing_1mm_count"]))
    for h in r["worst"][:5]:
        L.append('   %s @(%.0f,%.0f) 最近 GND %.2fmm' % (h["net"], h["x"], h["y"], h["nearest_gnd_mm"]))
    for n in m["not_applicable"]:
        L.append('[not_applicable] ' + n)
    L.append('提示：以上为几何预筛，不是场求解或 TDR 结论；依据等级与公式见 references/12-si-detection.md')
    return '\n'.join(L)


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="PCB 信号线稳定性几何预筛")
    ap.add_argument("snapshot", nargs="?", help="统一快照 JSON；省略则现场读嘉立创网关")
    ap.add_argument("--json", dest="out", help="指标写入 json")
    ap.add_argument("--gap-factor", type=float, default=3.0, help="3W 串扰系数，默认 3.0")
    ap.add_argument("--min-parallel-mm", type=float, default=5.0, help="并行长度下限 mm，默认 5")
    ap.add_argument("--skew-mil", type=float, default=6.0, help="差分对内 skew 上限 mil，默认 6（MIPI 示例）")
    ap.add_argument("--high-speed", default=None, help="高速网络名关键字（逗号分隔），覆盖默认列表")
    a = ap.parse_args()
    if a.gap_factor <= 0 or a.min_parallel_mm < 0 or a.skew_mil <= 0:
        print('参数错误：--gap-factor/--skew-mil 必须 >0，--min-parallel-mm >=0', file=sys.stderr)
        return 2
    if a.snapshot:
        try:
            snap = json.load(open(a.snapshot, encoding="utf-8"))
        except Exception as e:
            print('读取快照失败:', a.snapshot, '->', e, file=sys.stderr)
            return 1
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lc_gateway
        ok, info = lc_gateway.online()
        if not ok:
            print('gateway OFFLINE:', info, file=sys.stderr)
            return 1
        try:
            snap = lc_gateway.snapshot()
        except Exception as e:
            print('读取 PCB 快照失败:', e, file=sys.stderr)
            return 1
    if not isinstance(snap, dict) or not any(k in snap for k in ("lines", "vias", "pads", "comps")):
        print('快照格式不符：缺 lines/vias/pads/comps —— 先用 pcb_import.py 或 lc_gateway.py snapshot 生成',
              file=sys.stderr)
        return 1
    if not any(snap.get(k) for k in ("lines", "vias", "pads", "comps")):
        print('快照为空：不要把空快照当成“板子没问题”', file=sys.stderr)
        return 1
    hs = [s.strip() for s in a.high_speed.split(",") if s.strip()] if a.high_speed else None
    m = analyze(snap, a.gap_factor, a.min_parallel_mm, a.skew_mil, hs)
    print(_summary(m))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        print('metrics ->', a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
