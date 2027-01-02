#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pcb_signal_check.py — 企业级信号线审查器（v1.5.0，纯标准库）

输入：统一快照 JSON（lc_gateway.snapshot() 或 pcb_import.py 输出，单位 mil），
      可选叠层/板框/分割线 JSON 或写在快照的 stackup / outline / splits 字段中。
输出：文本报告 + 可选 --json；无法从数据判定的项明确写 not_applicable，绝不臆造“合格”。

核心纪律（依据 Eric Bogatin《信号完整性与电源完整性分析》第三版附录 A 102 条 / 附录 B 100 条、
IPC-2221/2141A/2251、AMD UG583、TI SPRAAR7/SPRACP4A/SLAAE45、PCI-SIG CEM、JEDEC 与原厂 checklist）：
  1. 高速判据是**上升时间/前沿空间延伸**，不是时钟频率（Bogatin 8.9、附录 B.1/3/4/32）；
  2. 审查维度覆盖 14 类，不止线长：阻抗与叠层、拓扑与端接、回流与跨分割、串扰定量、
     差分对称与偏斜、过孔与 stub、拐角与容性突变、损耗与材料、蛇形自耦合、支线 stub、
     板边与 EMC、时序等长、PI 目标阻抗、四道签核闸；
  3. 每条缺陷给 P0/P1/P2、依据等级(A/B/C/D)、可追溯出处与整改动作；
  4. 缺叠层/平面/板框/上升时间/端接/BOM 时输出 not_applicable，门禁结论不会写“通过”。

用法：
  python scripts/pcb_signal_check.py snap.json --json si.json
  python scripts/pcb_signal_check.py snap.json --profile mipi_csi --rise-time-ns 0.5
  python scripts/pcb_signal_check.py snap.json --stackup stackup.json --outline outline.json
  python scripts/pcb_signal_check.py snap.json --clock-mhz 100 --gap-factor 3 --skew-mil 2
"""
import argparse
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

import si_timing

MM2MIL = 39.37007874
MIL2MM = 1.0 / MM2MIL
PS_PER_MM = 6.6933           # FR4 ~170 ps/in = 6.693 ps/mm（Bogatin 附录 B.31）
PS_PER_MIL = PS_PER_MM / MM2MIL  # = 0.170 ps/mil
FR4_V_MM_PER_NS = 152.4      # Bogatin 附录 B.30/32：6 in/ns
SIGNAL_HINTS = ("MIPI", "CSI", "DSI", "USB", "HDMI", "ETH", "RGMII", "LVDS", "PCIE",
                "DDR", "SDIO", "CLK", "SGMII", "EDP", "CAM", "LCD", "SATA", "DP_")
PROFILES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "si_profiles.json")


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
    p1 = (a1 - x1) * u1[0] + (b1 - y1) * u1[1]
    p2 = (a2 - x1) * u1[0] + (b2 - y1) * u1[1]
    lo = max(0.0, min(p1, p2))
    hi = min(ll1, max(p1, p2))
    overlap = hi - lo
    if overlap <= 0:
        return None
    gap = float("inf")
    for i in range(9):
        t = lo + overlap * i / 8.0
        px, py = x1 + u1[0] * t, y1 + u1[1] * t
        gap = min(gap, _point_seg_dist(px, py, a1, b1, a2, b2))
    return gap - (w1 + w2) / 2.0, overlap


def _crosstalk(lines, factor, min_parallel_mil):
    """空间网格 + 方向分桶，避免 O(n²)；返回 (总命中数, 最严重若干条)。"""
    by_layer = defaultdict(list)
    for i, l in enumerate(lines):
        by_layer[str(l.get("layer") or "?")].append(i)
    hits = []
    cell = 100.0
    for layer, idxs in by_layer.items():
        grid = defaultdict(list)
        buckets = defaultdict(list)
        for i in idxs:
            x1, y1, x2, y2, w = _seg(lines[i])
            if w <= 0 or _seg_len(x1, y1, x2, y2) < 1.0:
                continue
            buckets[_angle_bucket(x1, y1, x2, y2)].append(i)
            x0, xx = min(x1, x2) - cell, max(x1, x2) + cell
            y0, yy = min(y1, y2) - cell, max(y1, y2) + cell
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
            x0, xx = min(x1, x2) - cell, max(x1, x2) + cell
            y0, yy = min(y1, y2) - cell, max(y1, y2) + cell
            for gx in range(int(math.floor(x0 / cell)), int(math.floor(xx / cell)) + 1):
                for gy in range(int(math.floor(y0 / cell)), int(math.floor(yy / cell)) + 1):
                    cand.update(grid.get((gx, gy), ()))
            b1 = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            for j in cand:
                if j <= i or (i, j) in seen:
                    continue
                seen.add((i, j))
                n2 = str(lines[j].get("net") or "")
                if not n2 or n1 == n2:
                    continue
                a1, b1y, a2, b2y, w2 = _seg(lines[j])
                bbox = (min(a1, a2), min(b1y, b2y), max(a1, a2), max(b1y, b2y))
                lim = factor * max(w1, w2) + (w1 + w2) / 2.0
                dx = max(0.0, b1[0] - bbox[2], bbox[0] - b1[2])
                dy = max(0.0, b1[1] - bbox[3], bbox[1] - b1[3])
                if math.hypot(dx, dy) > lim:
                    continue
                r = _parallel_gap((x1, y1, x2, y2, w1), _seg(lines[j]))
                if r is None:
                    continue
                gap, overlap = r
                limit = factor * max(w1, _num(lines[j].get("w")))
                if gap < limit and overlap >= min_parallel_mil:
                    hits.append({
                        "net_a": n1, "net_b": n2, "layer": layer,
                        "gap_mil": round(gap, 1), "gap_mm": round(gap * MIL2MM, 3),
                        "limit_mil": round(limit, 1), "parallel_mm": round(overlap * MIL2MM, 2),
                        "w_a": round(w1, 2), "w_b": round(_num(lines[j].get("w")), 2),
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
                    narrow_len = _seg_len(x1, y1, x2, y2) if w1 == lo else _seg_len(*_seg(lines[j])[:4])
                    if narrow_len <= 3.0 * lo:
                        continue
                    hits.append({"net": net, "layer": layer, "w_narrow": round(lo, 1),
                                 "w_wide": round(hi, 1), "ratio": round(hi / lo, 2),
                                 "narrow_len_mm": round(narrow_len * MIL2MM, 2),
                                 "x": round(x1, 1), "y": round(y1, 1)})
    hits.sort(key=lambda d: -d["ratio"])
    return len(hits), hits[:15]


DIFF_SUFFIXES = (("_P", "_N"), ("_DP", "_DN"), ("+", "-"), ("_POS", "_NEG"), ("_P", "_M"))


def _diff_base(net):
    up = str(net or "").upper()
    for pos, neg in DIFF_SUFFIXES:
        if up.endswith(pos):
            return "P", up[:-len(pos)]
        if up.endswith(neg):
            return "N", up[:-len(neg)]
    return None, up


def _diff_pairs(lines, skew_mil):
    """按常见命名规则识别差分对并核对宽度/长度一致性（保留 v1.4.0 接口）。"""
    groups = defaultdict(lambda: {"P": [], "N": []})
    for l in lines:
        side, base = _diff_base(l.get("net"))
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
            "pair": base, "len_p_mm": round(lp * MIL2MM, 2), "len_n_mm": round(ln * MIL2MM, 2),
            "skew_mil": round(skew, 1), "skew_mm": round(skew * MIL2MM, 3),
            "skew_ps": round(skew * PS_PER_MIL, 1),
            "skew_over": skew > skew_mil,
            "width_p_mil": wp.most_common(1)[0][0] if wp else None,
            "width_n_mil": wn.most_common(1)[0][0] if wn else None,
            "width_mismatch": bool(wp and wn and wp.most_common(1)[0][0] != wn.most_common(1)[0][0]),
            "layers_p": sorted(set(str(l.get("layer") or "?") for l in p)),
            "layers_n": sorted(set(str(l.get("layer") or "?") for l in n)),
        })
    return out


# ---------------------------------------------------------------- 企业级规则库

def load_profiles(path=None):
    p = path or PROFILES_FILE
    data = json.load(open(p, encoding="utf-8"))
    return data.get("profiles", {}), data.get("net_rules", [])


def infer_profile(net, net_rules, default="generic_hs"):
    up = str(net or "").upper()
    for r in net_rules:
        try:
            if re.search(r.get("match", ""), up):
                return r.get("profile", default)
        except re.error:
            continue
    return default


def _finding(severity, code, title, basis, source, detail, action):
    return {"severity": severity, "code": code, "title": title, "basis": basis,
            "source": source, "detail": detail, "action": action}


def timing_budget(rt_ns=None, clock_mhz=None, length_mm=None):
    """Bogatin 第三版 8.9 / 附录 B.1/3/4/32/67/68/69 时序与传输线判据。"""
    if rt_ns is None and clock_mhz:
        rt_ns = 100.0 / float(clock_mhz)   # B.1：上升边 ≈ 时钟周期 10% = 0.1/fclock(MHz) 秒 = 100/fclock(MHz) ns
    if rt_ns is None or rt_ns <= 0:
        return {"status": "not_applicable",
                "reason": "未提供上升时间 RT 或时钟频率；无法判定传输线/端接/饱和长度（不臆造）"}
    bw_mhz = 350.0 / rt_ns                 # B.3
    front_mm = FR4_V_MM_PER_NS * rt_ns     # B.32
    no_term_mm = 25.4 * rt_ns              # 8.13 式：Len_max(in) ≈ RT(ns)
    sat_len_mm = 0.5 * front_mm            # 10.20 第 6 条：耦合长度 = 前沿空间延伸一半时 NEXT 饱和
    out = {
        "status": "ok", "rise_time_ns": round(rt_ns, 4),
        "bandwidth_mhz": round(bw_mhz, 1),
        "front_space_mm": round(front_mm, 2),
        "max_unterminated_mm": round(no_term_mm, 2),
        "next_saturation_mm": round(sat_len_mm, 2),
        "basis": "A/C：Bogatin 第三版 §8.9、附录 B.1/3/32、§10.20",
    }
    if length_mm and length_mm > 0:
        td_ps = length_mm * PS_PER_MM
        len_in = length_mm / 25.4
        out["example_length_mm"] = round(length_mm, 2)
        out["td_ps"] = round(td_ps, 1)
        out["td_over_rt"] = round(td_ps / (rt_ns * 1000.0), 3)
        out["need_termination"] = td_ps / (rt_ns * 1000.0) > 0.20
        out["fr4_bandwidth_ghz"] = round(30.0 / len_in, 2) if len_in > 0 else None
        out["fr4_min_rt_ps"] = round(10.0 * len_in, 1) if len_in > 0 else None
        out["loss_degradation_significant"] = len_in > 50.0 * rt_ns
    return out


def estimate_crosstalk(s_over_w, layer_kind, td_ps, rt_ps):
    """按 Bogatin 附录 B.74-84 的 50Ω 微带/带状线 NEXT/FEXT 表插值（单攻击线估计）。"""
    s = max(0.2, float(s_over_w))
    next_table = [(1, 5.0), (2, 2.0), (3, 1.0)] if layer_kind == "microstrip" else [(1, 6.0), (2, 2.0), (3, 0.5)]
    fext_k = [(1, 4.0), (2, 2.0), (3, 1.5)] if layer_kind == "microstrip" else None
    def _interp(table, x):
        if x <= 1:
            return min(20.0, table[0][1] * (1.0 / x) ** 1.5)
        if x >= 3:
            return table[-1][1] * (3.0 / x) ** 1.5
        for (x1, y1), (x2, y2) in zip(table, table[1:]):
            if x1 <= x <= x2:
                return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
        return table[-1][1]
    nxt = _interp(next_table, s)
    fext = 0.0 if fext_k is None else _interp(fext_k, s) * (td_ps / max(rt_ps, 1e-6))
    return round(nxt, 2), round(fext, 2)


def _layer_kind(layer, stackup):
    """由叠层或层名推断微带/带状线；无法确定返回 None。"""
    if stackup and isinstance(stackup, dict):
        m = stackup.get("layer_types") or {}
        if str(layer) in m:
            v = str(m[str(layer)]).lower()
            return "stripline" if "strip" in v else "microstrip"
    u = str(layer or "").upper()
    if any(k in u for k in ("TOP", "BOTTOM", "L1", "F_CU", "B_CU", "OUTER")):
        return "microstrip"
    if re.search(r"^IN[1-9]|^L[2-9]$|^MID", u):
        return "stripline"
    return None


# ------------------------------------------------------------------ 多导体 2D 场解串扰（v1.8，需 --mtl 显式启用）
XTALK_NEXT_LIMIT_PCT = 5.0   # D 级参考阈值：通用 5% 噪声预算经验值；档案可用 xtalk_next_max_pct 覆盖
XTALK_FEXT_LIMIT_PCT = 5.0


def _rt_for_net(net, rt_ps_cli, profiles, net_profile):
    """上升时间来源：命令行/时钟 > 接口档案 bit_rate 的 0.35 UI 假设；均无返回 (None, None)。"""
    if rt_ps_cli:
        return rt_ps_cli, "命令行 RT / 时钟估算"
    pr = profiles.get(net_profile.get(net, ""), {}) if isinstance(profiles, dict) else {}
    br = _num(pr.get("bit_rate_gbps"), 0.0)
    if br > 0:
        return 350.0 / br, "假设 tr=0.35 UI @ %.2f Gbps（接口档案无上升时间，仅作预筛）" % br
    return None, None


def _mtl_crosstalk(c_worst, hs_nets, rt_ps_cli, stk_model, profiles, net_profile, quality="fast"):
    """对近平行候选（同层异网）逐对跑 si_mtl 耦合对场解，按 victim 最坏线性叠加 NEXT/FEXT。

    局限：弱耦合饱和式（NEXT_sat=¼(kC+kL)，FEXT_sat=¼|kL−kC|）乘饱和因子 min(1, 2TD/tr)；
    未计反射、损耗、多线同时激励的再耦合、阻焊层；总和为线性最坏叠加，不是功率和。
    """
    base = {
        "status": "not_applicable", "reason": "未启用多导体场解（加 --mtl 并同时提供 --stackup）",
        "limit_next_pct": XTALK_NEXT_LIMIT_PCT, "limit_fext_pct": XTALK_FEXT_LIMIT_PCT,
        "limit_basis": "D 级参考阈值（通用 5% 噪声预算经验值；接口档案 xtalk_next_max_pct / xtalk_fext_max_pct 可覆盖）",
        "rows": [], "victims": {}, "over_limit": 0, "skipped": [], "findings": [],
    }
    if not stk_model or stk_model.get("format") != "eda_stackup":
        base["reason"] = "缺少可识别叠层（get_stackup JSON），多导体场解无法确定 h/εr/铜厚"
        return base
    try:
        import si_mtl
    except Exception as e:
        base["reason"] = "si_mtl.py 不可用: %s" % e
        return base
    rows, skipped = [], []
    for h in c_worst or []:
        sa, ba = _diff_base(h.get("net_a"))
        sb, bb = _diff_base(h.get("net_b"))
        if sa and sb and ba == bb:
            # 同一差分对的 P/N 互补线属对内耦合（已计入 Zdiff / εeff,odd），不算对外串扰
            skipped.append({"net_a": h.get("net_a"), "net_b": h.get("net_b"), "layer": h.get("layer"),
                            "reason": "同一差分对的互补线（对内耦合）"})
            continue
        lm = si_timing.get_layer_model(stk_model, h.get("layer"))
        if not lm:
            skipped.append({"net_a": h.get("net_a"), "net_b": h.get("net_b"), "layer": h.get("layer"),
                            "reason": "层不在叠层信号层模型中"})
            continue
        rt_ps, rt_src = _rt_for_net(h.get("net_a"), rt_ps_cli, profiles, net_profile)
        if rt_ps is None:
            rt_ps, rt_src = _rt_for_net(h.get("net_b"), rt_ps_cli, profiles, net_profile)
        w_mil = max(_num(h.get("w_a"), 0.0), _num(h.get("w_b"), 0.0))
        try:
            p = si_timing._mtl_pair_params(lm, w_mil, h.get("gap_mil"))
            res = si_mtl.analyze_pair(p["w_mm"], p["gap_mm"], p["h_mm"], p["er"], p["t_mm"],
                                      mode=p["mode"], length_mm=h.get("parallel_mm"),
                                      rt_ps=rt_ps, quality=quality)
        except Exception as e:
            skipped.append({"net_a": h.get("net_a"), "net_b": h.get("net_b"), "layer": h.get("layer"),
                            "reason": "场解失败: %s" % str(e)[:60]})
            continue
        row = {
            "net_a": h.get("net_a"), "net_b": h.get("net_b"), "layer": h.get("layer"),
            "mode": p["mode"], "w_mm": round(p["w_mm"], 3), "gap_mm": round(h.get("gap_mm") or 0.0, 3),
            "gap_mil": h.get("gap_mil"), "parallel_mm": h.get("parallel_mm"),
            "er": round(p["er"], 2), "h_mm": round(p["h_mm"], 3), "t_mm": round(p["t_mm"], 3),
            "k_c": res.get("k_c"), "k_l": res.get("k_l"),
            "next_sat_pct": res.get("next_sat_pct"), "fext_sat_pct": res.get("fext_sat_pct"),
            "next_pct": res.get("next_pct"), "fext_pct": res.get("fext_pct"),
            "td_odd_ps": res.get("td_odd_ps"), "sat_factor": res.get("sat_factor"),
            "rt_ps": None if rt_ps is None else round(rt_ps, 1), "rt_source": rt_src,
            "saturated_assumed": res.get("next_pct") is None,
            "high_speed": (h.get("net_a") in hs_nets or h.get("net_b") in hs_nets),
            "grid": res.get("grid"), "backend": res.get("backend"),
            "converged": res.get("converged"),
        }
        rows.append(row)
    if not rows:
        base.update({"reason": "无可用场解结果（候选线所在层均不在叠层模型中或场解失败）",
                     "skipped": skipped[:20]})
        return base

    # 按 victim 汇总：一条候选线对 (A,B) 对 A 与 B 都贡献一个方向的 NEXT/FEXT（对称场解）
    victims = {}
    for r in rows:
        for v, a in ((r["net_a"], r["net_b"]), (r["net_b"], r["net_a"])):
            if v not in hs_nets:
                continue
            d = victims.setdefault(v, {"net": v, "profile": net_profile.get(v), "aggressors": [],
                                       "next_total_pct": 0.0, "fext_total_pct": 0.0,
                                       "saturated_assumed": False})
            nxt = r["next_pct"] if r["next_pct"] is not None else r["next_sat_pct"]
            fxt = r["fext_pct"] if r["fext_pct"] is not None else r["fext_sat_pct"]
            d["next_total_pct"] += nxt or 0.0
            d["fext_total_pct"] += fxt or 0.0
            d["saturated_assumed"] = d["saturated_assumed"] or bool(r["saturated_assumed"])
            d["aggressors"].append({"net": a, "layer": r["layer"], "gap_mm": r["gap_mm"],
                                    "parallel_mm": r["parallel_mm"],
                                    "next_pct": nxt, "fext_pct": fxt})
    findings = []
    over = 0
    for v, d in sorted(victims.items(), key=lambda kv: -kv[1]["next_total_pct"]):
        d["next_total_pct"] = round(d["next_total_pct"], 2)
        d["fext_total_pct"] = round(d["fext_total_pct"], 2)
        d["aggressors"].sort(key=lambda a: -(a["next_pct"] or 0.0))
        pr = profiles.get(d.get("profile") or "", {}) if isinstance(profiles, dict) else {}
        lim_n = _num(pr.get("xtalk_next_max_pct"), XTALK_NEXT_LIMIT_PCT)
        lim_f = _num(pr.get("xtalk_fext_max_pct"), XTALK_FEXT_LIMIT_PCT)
        d["limit_next_pct"] = lim_n
        d["limit_fext_pct"] = lim_f
        if d["next_total_pct"] > lim_n or d["fext_total_pct"] > lim_f:
            over += 1
            ratio = max(d["next_total_pct"] / max(lim_n, 1e-9), d["fext_total_pct"] / max(lim_f, 1e-9))
            # 无上升时间时只有饱和上限（且按 0.35UI 假设的网已被排除在饱和之外）→ 只作 P2 提示；
            # 已知 RT 且超限 >1.5× 才升 P1（D 级参考阈值，不能当标准强制）
            sev = "P1" if (ratio > 1.5 and not d["saturated_assumed"]) else "P2"
            worst = d["aggressors"][0]
            sat_txt = "（无上升时间，取饱和上限，仅 P2 提示）" if d["saturated_assumed"] else ""
            findings.append(_finding(
                sev, "XTALK_MTL", "多导体场解串扰超参考阈值（弱耦合线性叠加）", "C/D",
                "si_mtl.py 2D 准静态场解；Bogatin 第三版 §11/附录 B.74-84；限值 %s" % (
                    "接口档案" if (pr.get("xtalk_next_max_pct") or pr.get("xtalk_fext_max_pct")) else "D 级 5% 参考"),
                "victim %s：%d 条并行攻击线，NEXT 最坏叠加 %.1f%%（单条最大 %s%% @ %s 间距 %.2f mm 并行 %.1f mm），"
                "FEXT 最坏叠加 %.1f%%；参考限 NEXT %.1f%% / FEXT %.1f%%%s" % (
                    v, len(d["aggressors"]), d["next_total_pct"],
                    ("%.1f" % worst["next_pct"]) if worst["next_pct"] is not None else "n/a",
                    worst["layer"], worst["gap_mm"] or 0.0, worst["parallel_mm"] or 0.0,
                    d["fext_total_pct"], lim_n, lim_f, sat_txt),
                "拉开间距（≥3W，关键 ≥5W）、改内层带状线（FEXT≈0）、缩短并行长度、加地线隔离；以 G3 场求解/实测复核"))
    base.update({"status": "ok", "rows": rows[:20], "n_rows": len(rows), "victims": victims,
                 "over_limit": over, "findings": findings, "skipped": skipped[:20],
                 "quality": quality,
                 "note": "弱耦合场解×饱和因子；总和为线性最坏叠加（非功率和），未计反射/损耗/强耦合/阻焊；"
                         "P2=超限 ≤1.5×，P1=超限 >1.5×"})
    return base


def _segments_by_net_layer(lines):
    g = defaultdict(list)
    for i, l in enumerate(lines):
        if _num(l.get("w")) > 0:
            g[(str(l.get("net") or ""), str(l.get("layer") or "?"))].append(i)
    return g


def _endpoint_map(idxs, lines):
    ends = defaultdict(list)
    for i in idxs:
        x1, y1, x2, y2, _ = _seg(lines[i])
        ends[(round(x1, 1), round(y1, 1))].append(i)
        ends[(round(x2, 1), round(y2, 1))].append(i)
    return ends


def detect_corners(lines, rt_ns=None, hs_nets=None):
    """拐角容性突变（Bogatin §8.16 / 附录 B.51/52）：Ccorner ≈ 2*w(mil) fF @50Ω。"""
    hs_nets = hs_nets or set()
    groups = _segments_by_net_layer(lines)
    right = []
    acute = []
    for key, idxs in groups.items():
        ends = _endpoint_map(idxs, lines)
        seen = set()
        for pt, pair in ends.items():
            if len(pair) < 2:
                continue
            for a in range(len(pair)):
                for b in range(a + 1, len(pair)):
                    i, j = sorted((pair[a], pair[b]))
                    if (i, j) in seen:
                        continue
                    seen.add((i, j))
                    x1, y1, x2, y2, w1 = _seg(lines[i])
                    a1, b1, a2, b2, w2 = _seg(lines[j])
                    # 从公共端点 pt 指向各自另一端的方向向量：θ≈180° 直行，θ≈90° 直角，θ<45° 锐角
                    p1 = (round(x1, 1), round(y1, 1))
                    p2 = (round(a1, 1), round(b1, 1))
                    v1 = (x2 - x1, y2 - y1) if p1 == pt else (x1 - x2, y1 - y2)
                    v2 = (a2 - a1, b2 - b1) if p2 == pt else (a1 - a2, b1 - b2)
                    l1, l2 = math.hypot(*v1), math.hypot(*v2)
                    if l1 < 1e-6 or l2 < 1e-6:
                        continue
                    dot = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
                    ang = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
                    if ang > 170:
                        continue
                    cap_ff = 2.0 * max(w1, w2)     # B.52
                    allowed_ff = 4.0 * rt_ns * 1000.0 if rt_ns else None  # B.51: C(nF)<0.004*RT(ns)
                    rec = {"net": key[0], "layer": key[1], "angle_deg": round(ang, 1),
                           "corner_cap_ff": round(cap_ff, 1),
                           "allowed_cap_ff": round(allowed_ff, 1) if allowed_ff else None,
                           "x": round(pt[0], 1), "y": round(pt[1], 1),
                           "high_speed": key[0] in hs_nets}
                    if ang < 45:
                        acute.append(rec)
                    elif 75 <= ang <= 105:
                        right.append(rec)
    return {"right_angle_count": len(right), "acute_count": len(acute),
            "worst": (acute + right)[:12]}


def detect_serpentine(lines, factor=3.0):
    """同网同层折返平行段自耦合（蛇形绕线间距 <3W、重叠 ≥3×线宽）。"""
    groups = _segments_by_net_layer(lines)
    hits = []
    for (net, layer), idxs in groups.items():
        if len(idxs) < 2:
            continue
        ends = _endpoint_map(idxs, lines)
        for i in idxs:
            x1, y1, x2, y2, w1 = _seg(lines[i])
            if w1 <= 0 or _seg_len(x1, y1, x2, y2) < 3 * w1:
                continue
            # 只查同一网络内、近似反向平行的段对（蛇形 U 形折返）
            for j in idxs:
                if j <= i:
                    continue
                a1, b1, a2, b2, w2 = _seg(lines[j])
                if w2 <= 0:
                    continue
                l1, l2 = _seg_len(x1, y1, x2, y2), _seg_len(a1, b1, a2, b2)
                if l1 < 1e-6 or l2 < 1e-6:
                    continue
                dot = ((x2 - x1) * (a2 - a1) + (y2 - y1) * (b2 - b1)) / (l1 * l2)
                if dot > -math.cos(math.radians(8.0)):
                    continue
                r = _parallel_gap((x1, y1, x2, y2, w1), (a1, b1, a2, b2, w2), tol_deg=8.0)
                if r is None:
                    continue
                gap, overlap = r
                if gap < factor * max(w1, w2) and overlap >= 3.0 * max(w1, w2):
                    hits.append({"net": net, "layer": layer, "gap_mm": round(gap * MIL2MM, 3),
                                 "limit_mm": round(factor * max(w1, w2) * MIL2MM, 3),
                                 "parallel_mm": round(overlap * MIL2MM, 2),
                                 "x": round(x1, 1), "y": round(y1, 1)})
    # 去重（同一对只记一次）
    uniq, seen = [], set()
    for h in hits:
        k = (h["net"], h["layer"], h["gap_mm"], h["parallel_mm"])
        if k not in seen:
            seen.add(k)
            uniq.append(h)
    uniq.sort(key=lambda d: (d["gap_mm"], -d["parallel_mm"]))
    return len(uniq), uniq[:12]


def detect_branch_stubs(lines, rt_ns=None):
    """同网同层支线/T 分支 stub（Bogatin 附录 A.7：桩线时延 < 最快信号上升边 20%）。"""
    groups = _segments_by_net_layer(lines)
    hits = []
    for (net, layer), idxs in groups.items():
        if len(idxs) < 3:
            continue
        ends = _endpoint_map(idxs, lines)
        for pt, pair in ends.items():
            if len(pair) < 3:
                continue
            # 从该分叉点出发，统计每条“支路”的累计长度（只走一次，不再过其他分叉）
            branches = []
            for start in pair:
                x1, y1, x2, y2, w = _seg(lines[start])
                other = (round(x2, 1), round(y2, 1)) if (round(x1, 1), round(y1, 1)) == pt else (round(x1, 1), round(y1, 1))
                length = _seg_len(x1, y1, x2, y2)
                cur, prev, guard = other, start, 0
                while len(ends.get(cur, [])) == 2 and guard < 200:
                    nxt = [k for k in ends[cur] if k != prev]
                    if not nxt:
                        break
                    k = nxt[0]
                    a1, b1, a2, b2, _ = _seg(lines[k])
                    length += _seg_len(a1, b1, a2, b2)
                    nxt_pt = (round(a2, 1), round(b2, 1)) if (round(a1, 1), round(b1, 1)) == cur else (round(a1, 1), round(b1, 1))
                    prev, cur, guard = k, nxt_pt, guard + 1
                branches.append(length)
            branches.sort(reverse=True)
            if len(branches) >= 3:
                # 取最短的两条作为可能的短桩；长干线不作为桩
                stub = branches[-1]
                limit_mm = 0.2 * FR4_V_MM_PER_NS * rt_ns if rt_ns else None
                if stub * MIL2MM > 1.0 and (limit_mm is None or stub * MIL2MM > limit_mm):
                    hits.append({"net": net, "layer": layer, "stub_mm": round(stub * MIL2MM, 2),
                                 "limit_mm": round(limit_mm, 2) if limit_mm else None,
                                 "x": round(pt[0], 1), "y": round(pt[1], 1)})
    hits.sort(key=lambda d: -d["stub_mm"])
    return len(hits), hits[:12]


def _segments_intersect(a, b):
    """两线段是否相交（含端点接触），用于跨分割判定。"""
    def _cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    x1, y1, x2, y2 = a
    x3, y3, x4, y4 = b
    d1, d2 = _cross((x3, y3), (x4, y4), (x1, y1)), _cross((x3, y3), (x4, y4), (x2, y2))
    d3, d4 = _cross((x1, y1), (x2, y2), (x3, y3)), _cross((x1, y1), (x2, y2), (x4, y4))
    return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0))


def detect_plane_split(lines, splits, hs_nets):
    """高速信号线段与参考平面分割线相交 → 回流路径断裂（Bogatin 附录 A.11/A.36）。

    分割线通常在参考平面层（如 L2）而信号在表层（TOP），故默认做跨层保守投影检查，
    并在结果中返回 split_layer 供人工核对参考关系；若某分割线标注 same_layer_only=true 才限同层。
    """
    if not splits:
        return None
    segs = []
    for s in splits:
        if isinstance(s, dict):
            segs.append((_num(s.get("x1")), _num(s.get("y1")), _num(s.get("x2")), _num(s.get("y2")),
                         str(s.get("layer") or ""), bool(s.get("same_layer_only"))))
        elif isinstance(s, (list, tuple)) and len(s) >= 4:
            segs.append((_num(s[0]), _num(s[1]), _num(s[2]), _num(s[3]), "", False))
    hits = []
    for l in lines:
        net = str(l.get("net") or "")
        if net not in hs_nets:
            continue
        x1, y1, x2, y2, w = _seg(l)
        layer = str(l.get("layer") or "")
        for sx1, sy1, sx2, sy2, sl, only_same in segs:
            if only_same and sl and layer and sl != layer:
                continue
            if _segments_intersect((x1, y1, x2, y2), (sx1, sy1, sx2, sy2)):
                hits.append({"net": net, "layer": layer, "split_layer": sl,
                             "x": round(x1, 1), "y": round(y1, 1),
                             "note": "跨层投影判定，需核对实际参考层映射" if sl and sl != layer else "同层分割"})
                break
    return len(hits), hits[:15]


def detect_edge_clearance(lines, outline, hs_nets):
    """走线距板边 ≥5W（Bogatin 附录 A.81）；缺板框多边形时返回 None。"""
    if not outline:
        return None
    pts = []
    if isinstance(outline, dict):
        if all(k in outline for k in ("xmin", "ymin", "xmax", "ymax")):
            a, b, c, d = (_num(outline[k]) for k in ("xmin", "ymin", "xmax", "ymax"))
            pts = [(a, b), (c, b), (c, d), (a, d)]
    elif isinstance(outline, (list, tuple)):
        for p in outline:
            if isinstance(p, dict) and "x" in p and "y" in p:
                pts.append((_num(p["x"]), _num(p["y"])))
            elif isinstance(p, (list, tuple)) and len(p) >= 2:
                pts.append((_num(p[0]), _num(p[1])))
    if len(pts) < 3:
        return None
    edges = list(zip(pts, pts[1:] + pts[:1]))
    hits = []
    for l in lines:
        net = str(l.get("net") or "")
        if net not in hs_nets:
            continue
        x1, y1, x2, y2, w = _seg(l)
        if w <= 0:
            continue
        d = min(_point_seg_dist(x1, y1, *e[0], *e[1]) for e in edges)
        d = min(d, min(_point_seg_dist(x2, y2, *e[0], *e[1]) for e in edges))
        limit = 5.0 * w
        if d < limit:
            hits.append({"net": net, "layer": l.get("layer"), "edge_mm": round(d * MIL2MM, 2),
                         "limit_mm": round(limit * MIL2MM, 2), "x": round(x1, 1), "y": round(y1, 1)})
    hits.sort(key=lambda d: d["edge_mm"])
    return len(hits), hits[:15]


def via_enterprise(vias, hs_nets, profile, stackup):
    """过孔企业级检查：数量、差分对称性、回流孔、残桩 stub。"""
    gnd_vias = [(float(_num(v.get("x"))), float(_num(v.get("y"))))
                for v in vias if str(v.get("net") or "").upper().startswith("GND")]
    hs_vias = [v for v in vias if str(v.get("net") or "") in hs_nets]
    rv_max = _num((profile or {}).get("return_via_max_mil"), 39.37)
    rv_count = int((profile or {}).get("return_via_min_count") or 1)
    via_max = (profile or {}).get("via_max")
    miss = []
    for v in hs_vias:
        vx, vy = _num(v.get("x")), _num(v.get("y"))
        near = [math.hypot(vx - gx, vy - gy) for gx, gy in gnd_vias]
        n_ok = sum(1 for d in near if d <= rv_max)
        dmin = min(near) if near else float("inf")
        if n_ok < rv_count:
            miss.append({"net": v.get("net"), "x": round(vx, 1), "y": round(vy, 1),
                         "nearest_gnd_mm": None if not near else round(dmin * MIL2MM, 2),
                         "required_count": rv_count, "found_count": n_ok,
                         "limit_mm": round(rv_max * MIL2MM, 2)})
    miss.sort(key=lambda d: d.get("nearest_gnd_mm") or 999)
    # 差分对过孔数对称性
    vp = Counter()
    for v in vias:
        side, base = _diff_base(v.get("net"))
        if side:
            vp[(base, side)] += 1
    pbase = set(b for b, s in vp if s == "P")
    asym = [{"pair": b, "p_vias": vp[(b, "P")], "n_vias": vp[(b, "N")]}
            for b in sorted(pbase) if vp[(b, "P")] != vp.get((b, "N"), 0)]
    # stub：需 stackup 提供 board_thickness_mm 与信号层位置
    stub_hits = []
    stub_status = "not_applicable"
    if isinstance(stackup, dict) and stackup.get("board_thickness_mm"):
        thick_mm = _num(stackup.get("board_thickness_mm"))
        layers = stackup.get("signal_layers") or {}
        stub_limit = _num((profile or {}).get("stub_max_mil"), 15)
        stub_status = "ok"
        for v in hs_vias:
            net = str(v.get("net") or "")
            lay = layers.get(net) or v.get("layer")
            if lay is None:
                continue
            try:
                pos = float(lay)
            except (TypeError, ValueError):
                continue
            remaining = thick_mm - pos
            if remaining > 0 and remaining / MIL2MM > stub_limit:
                stub_hits.append({"net": net, "stub_mm": round(remaining, 2),
                                  "limit_mm": round(stub_limit * MIL2MM, 2),
                                  "x": round(_num(v.get("x")), 1), "y": round(_num(v.get("y")), 1)})
    return {
        "high_speed_vias": len(hs_vias), "gnd_vias": len(gnd_vias),
        "return_via_max_mm": round(rv_max * MIL2MM, 2), "return_via_min_count": rv_count,
        "missing_return_count": len(miss), "worst": miss[:15],
        "via_max": via_max, "over_via_limit": bool(via_max and len(hs_vias) > via_max),
        "diff_via_asymmetry": asym,
        "stub_status": stub_status, "stub_hits": stub_hits[:12],
        "note": "有 GND 过孔记录时才判定回流孔；跨分割仍需参考平面多边形，见 not_applicable",
    }


def analyze(snap, factor=3.0, min_parallel_mm=5.0, skew_mil=6.0, high_speed=None,
            profile=None, rt_ns=None, clock_mhz=None, stackup=None, outline=None, splits=None,
            s2p_files=None, engine_reports=None, simulate=False, mtl=False):
    lines = snap.get("lines") or []
    vias = snap.get("vias") or []
    out = {
        "input_counts": {"lines": len(lines), "vias": len(vias),
                         "pads": len(snap.get("pads") or []), "comps": len(snap.get("comps") or [])},
        "basis": "企业级审查：Bogatin 第三版附录 A/B + 接口标准/原厂指南；依据等级 A/B/C/D，见 references/13-enterprise-si-review.md",
        "not_applicable": [], "findings": [],
    }
    profiles, rules = load_profiles()
    forced_profile = None
    if profile:
        if profile in profiles:
            forced_profile = profile
        elif os.path.isfile(profile):
            forced_profile = "custom"
            custom = json.load(open(profile, encoding="utf-8"))
            profiles[forced_profile] = custom
        else:
            raise ValueError("未知接口档案: %s" % profile)
    stackup = stackup if stackup is not None else snap.get("stackup")
    outline = outline if outline is not None else snap.get("outline")
    splits = splits if splits is not None else (snap.get("splits") or snap.get("plane_splits"))
    stk_model = None
    if stackup:
        try:
            stk_model = si_timing.normalize_stackup(stackup)
        except Exception:
            stk_model = None

    hs_custom = [s.upper() for s in (high_speed or [])]
    hs_nets = set()
    net_profile = {}
    for l in lines:
        net = str(l.get("net") or "")
        if not net:
            continue
        up = net.upper()
        p = forced_profile or infer_profile(net, rules)
        net_profile[net] = p
        if forced_profile or hs_custom or any(h in up for h in SIGNAL_HINTS) or p != "generic_hs":
            hs_nets.add(net)
    for v in vias:
        net = str(v.get("net") or "")
        if net in net_profile or any(h in net.upper() for h in SIGNAL_HINTS):
            hs_nets.add(net)
    out["signal_classification"] = {
        "high_speed_nets": len(hs_nets), "all_nets": len(set(net_profile)),
        "profile_counts": dict(Counter(net_profile.values())),
        "basis": "高速判据按上升时间/前沿空间延伸，名称推断仅作入口；最终须以 --rise-time-ns/--clock-mhz 定量分类",
    }
    has_rt_ref = not (rt_ns is None and clock_mhz is None)
    tb = timing_budget(rt_ns, clock_mhz, max((_seg_len(*_seg(l)[:4]) * MIL2MM for l in lines), default=None))
    out["timing_budget"] = tb
    rt_ps = _num(tb.get("rise_time_ns")) * 1000.0 if tb.get("status") == "ok" else None

    # 1. 3W 串扰（保留旧键）
    c_n, c_worst = _crosstalk(lines, factor, min_parallel_mm * MM2MIL)
    out["crosstalk_3w"] = {
        "basis": "D 级 3W 经验规则；A/C 级定量见 Bogatin 附录 B.74-84",
        "rule": "同层异网近平行、边到边间距 < %.1f×max(w1,w2) 且重叠长度 ≥ %g mm" % (factor, min_parallel_mm),
        "count": c_n, "worst": c_worst,
    }
    # 1b. 定量串扰（Bogatin NEXT/FEXT 表）
    quant = []
    for h in c_worst:
        w = max(h["w_a"], h["w_b"])
        if w <= 0:
            continue
        s = (h["gap_mil"] + w) / w      # 中心距 / 线宽 ≈ (边间距 + 线宽)/线宽
        lk = _layer_kind(h["layer"], stackup)
        td_ps = h["parallel_mm"] * PS_PER_MM
        nxt, fext = estimate_crosstalk(s, lk or "microstrip", td_ps, rt_ps or td_ps)
        quant.append({"net_a": h["net_a"], "net_b": h["net_b"], "layer": h["layer"],
                      "s_over_w": round(s, 2), "layer_kind": lk or "unknown",
                      "next_pct_est": nxt, "fext_pct_est": fext,
                      "high_speed": (h["net_a"] in hs_nets or h["net_b"] in hs_nets)})
    out["crosstalk_quant"] = {
        "basis": "A/C：Bogatin 第三版附录 B.74-84（50Ω 微带/带状线 NEXT/FEXT 表插值，单攻击线估计）",
        "limit_next_pct": 5.0,
        "worst": quant[:10],
        "over_5pct": sum(1 for q in quant if q["next_pct_est"] > 5.0 or q["fext_pct_est"] > 5.0),
        "note": "层类型未知时按微带保守估计；带状线 FEXT 趋零；实际总线需按相邻攻击线叠加并做场求解",
    }
    if quant and any(q["layer_kind"] == "unknown" for q in quant):
        out["not_applicable"].append("crosstalk_layer_kind: 部分层名无法判定微带/带状线，按微带保守估计，需叠层数据复核")
    # 1c. 多导体 2D 场解串扰（v1.8，需 --mtl 显式启用；默认保持旧行为）
    # 受害网只取"真高速"：接口档案非 generic_hs 或 --high-speed 显式匹配（不能用上方含过孔网的 hs_nets，
    # 那会把 UART/I2C/电源网都算作高速语义，造成无意义的串扰告警）
    if mtl:
        xtalk_hs = {n for n, p in net_profile.items() if p != "generic_hs"}
        if hs_custom:
            xtalk_hs |= {n for n in net_profile if any(h in n.upper() for h in hs_custom)}
        if forced_profile:
            xtalk_hs = set(net_profile.keys())
        ctm = _mtl_crosstalk(c_worst, xtalk_hs, rt_ps, stk_model, profiles, net_profile)
        if ctm.get("status") != "ok":
            out["not_applicable"].append("crosstalk_mtl: " + str(ctm.get("reason", "无可用结果")))
    else:
        ctm = {"status": "not_applicable", "reason": "未启用 --mtl（多导体 2D 场解串扰需显式开启，默认行为不变）"}
    out["crosstalk_mtl"] = ctm

    # 2. 线宽突变 / 阻抗不连续
    s_n, s_worst = _width_steps(lines)
    out["width_discontinuity"] = {
        "basis": "A/C 级原则：Bogatin 第三版 §8.8/§8.16、附录 A.12/13（保持瞬时阻抗不变、非均匀区尽量短）",
        "rule": "同网同层端点相接、宽度比 ≥1.5 且窄段长 >3×窄宽",
        "count": s_n, "worst": s_worst,
    }

    # 3. 差分对（保留旧键并按 profile 加强）
    effective_skew = skew_mil
    if forced_profile and forced_profile in profiles and profiles[forced_profile].get("skew_intra_mil"):
        effective_skew = min(skew_mil, float(profiles[forced_profile]["skew_intra_mil"]))
    pairs = _diff_pairs(lines, effective_skew)
    for p in pairs:
        pkey = net_profile.get(p["pair"] + "_P") or net_profile.get(p["pair"] + "+") or forced_profile
        pr = profiles.get(pkey, {})
        lim_mil = _num(pr.get("skew_intra_mil"), effective_skew)
        lim_ps = _num(pr.get("skew_intra_ps"), 0)
        p["profile"] = pkey
        p["limit_mil"] = lim_mil
        p["limit_ps"] = lim_ps or None
        p["skew_over"] = p["skew_mil"] > lim_mil or (lim_ps > 0 and p["skew_ps"] > lim_ps)
        max_len = pr.get("max_len_mm")
        p["max_len_mm"] = max_len
        p["length_over"] = bool(max_len and max(p["len_p_mm"], p["len_n_mm"]) > max_len)
    out["diff_pair"] = {
        "basis": "A/C 级接口规范（UG583 / 华为 Atlas / 全志 / PCI-SIG CEM 等），默认 skew 仅示例",
        "skew_limit_mil": effective_skew, "pairs_found": len(pairs),
        "skew_over_count": sum(1 for p in pairs if p["skew_over"]),
        "width_mismatch_count": sum(1 for p in pairs if p["width_mismatch"]),
        "length_over_count": sum(1 for p in pairs if p["length_over"]),
        "detail": pairs[:20],
    }

    # 3b. 真实叠层电气时延（ps 级）：逐层场解 εeff + 过孔时延 → lane-to-clock / 对内偏斜
    tsim = None
    if stk_model and stk_model.get("format") == "eda_stackup":
        tsim = si_timing.analyze_board(snap, stk_model, profiles, net_profile,
                                       simulate=simulate, rt_ns=rt_ns, clock_mhz=clock_mhz, mtl=mtl)
        out["timing_sim"] = tsim
        pmap = {p["pair"]: p for p in pairs}
        for tp in tsim.get("pairs", []):
            p = pmap.get(tp["pair"])
            if not p:
                continue
            p["skew_len_ps"] = p["skew_ps"]          # v1.5/v1.6 的线长×6.693 估算，保留对照
            p["delay_p_ps"] = tp["delay_p_ps"]
            p["delay_n_ps"] = tp["delay_n_ps"]
            p["skew_ps"] = tp["skew_ps"]             # 电气时延差（含分层 + 过孔）
            if tp.get("limit_ps") is not None:
                p["limit_ps"] = tp["limit_ps"]
                p["skew_over"] = tp["over"]
        out["diff_pair"]["skew_over_count"] = sum(1 for p in pairs if p["skew_over"])
        out["diff_pair"]["skew_ps_source"] = "电气时延（叠层 εeff 场解 + 过孔模型）；skew_len_ps 为旧线长估算"
    if not has_rt_ref:
        if tsim and tsim.get("status") == "ok":
            out["not_applicable"].append(
                "timing_classification: 未提供 RT/时钟频率，TD>20%·RT 端接判据未做；已按接口档案 bit_rate 计算 lane-to-clock 到达时间（timing_sim）")
        else:
            out["not_applicable"].append(
                "timing_classification: 未提供上升时间 RT 或时钟频率，无法按 TD>20%·RT 判定是否必须传输线/端接")

    # 4. 高速网换层过孔与回流孔（保留旧键）
    pr_main = profiles.get(forced_profile or "", {})
    vr = via_enterprise(vias, hs_nets, pr_main, stackup)
    out["return_via"] = {
        "basis": "A/C：Bogatin 第三版 §7.14、附录 A.10/A.57；TI SPRACP4A；Ciccomancini Scogna & Bogatin 2010",
        "high_speed_vias": vr["high_speed_vias"], "gnd_vias": vr["gnd_vias"],
        "missing_1mm_count": vr["missing_return_count"], "worst": vr["worst"],
        "note": vr["note"],
    }
    out["via_enterprise"] = vr

    # 5. 新增企业级几何检测
    out["corners"] = detect_corners(lines, rt_ns, hs_nets)
    ser_n, ser_worst = detect_serpentine(lines, 3.0)
    out["serpentine"] = {"basis": "C/D：Bogatin 附录 A.21；蛇形段间距 ≥3W（≥10Gbps 建议 5W）",
                         "count": ser_n, "worst": ser_worst}
    br_n, br_worst = detect_branch_stubs(lines, rt_ns)
    out["branch_stub"] = {"basis": "A/C：Bogatin 附录 A.7（桩线时延 < 最快上升边 20%）",
                          "count": br_n, "worst": br_worst}
    ps = detect_plane_split(lines, splits, hs_nets)
    out["plane_split"] = ({"basis": "A/C：Bogatin 附录 A.11/A.36、TI SPRAAR7（禁止跨参考平面分割）",
                           "count": ps[0], "worst": ps[1]} if ps is not None
                          else {"status": "not_applicable", "reason": "快照无参考平面分割线/铜皮多边形"})
    ec = detect_edge_clearance(lines, outline, hs_nets)
    out["edge_clearance"] = ({"basis": "A/C：Bogatin 附录 A.81（所有走线距板边 ≥5W）",
                              "count": ec[0], "worst": ec[1]} if ec is not None
                             else {"status": "not_applicable", "reason": "快照无板框多边形"})

    # 6. 明确 not_applicable（缺数据绝不臆造）
    if not snap.get("planes") and not snap.get("zones") and not splits:
        out["not_applicable"].append("plane_split: 快照无参考平面/铜皮多边形，无法判定信号跨分割（不臆造为通过）")
    if not stackup:
        out["not_applicable"].append("via_stub / impedance_stackup: 快照无叠层、铜厚、介质与背钻数据，无法判定残桩与受控阻抗")
    if not outline:
        out["not_applicable"].append("edge_clearance: 快照无板框数据，无法判定板边间距")
    out["not_applicable"].append("termination_topology: 快照无原理图/端接电阻与驱动器内阻，无法判定源端串联/多点总线端接是否合规")
    out["not_applicable"].append("ac_coupling_cap: 快照无 AC 耦合电容位置/容值，无法判定 TX 端对齐与 176-265 nF 等协议要求")
    out["not_applicable"].append("pdn_target_impedance: 快照无电流瞬态 ΔI 与纹波容限 ΔV，无法计算 Ztarget=ΔV/ΔI（Bogatin §13.4）")
    out["not_applicable"].append("fiber_weave / material_loss: 快照无板材 Dk/Df 与玻纤编织方向，无法判定损耗预算与 10°-35° 斜走")
    out["not_applicable"].append("si_pi_signoff: 几何预筛不替代 2D/3D 场求解、IBIS-AMI 眼图、TDR/VNA 实测与 EMC 认证")

    # 7. 统一缺陷清单（P0/P1/P2）+ 门禁结论
    F = out["findings"]
    if ps is not None and ps[0]:
        F.append(_finding("P0", "PLANE_SPLIT", "高速信号跨参考平面分割", "A/C",
                          "Bogatin 附录 A.11/A.36；TI SPRAAR7 §2.4",
                          "%d 段高速线跨分割" % ps[0], "绕行避开分割；或同电位平面就近加缝合过孔/异电位加低 ESL 缝合电容"))
    if vr["missing_return_count"]:
        F.append(_finding("P0", "RETURN_VIA", "高速换层孔缺少就近回流孔", "A/C",
                          "Bogatin §7.14、附录 A.57；TI SPRACP4A",
                          "%d 个高速过孔在 %.2f mm 内不足 %d 个 GND 孔" % (
                              vr["missing_return_count"], vr["return_via_max_mm"], vr["return_via_min_count"]),
                          "同电位参考面在信号过孔旁加对称 GND 缝合孔；异电位面加低 ESL 去耦电容"))
    if vr["diff_via_asymmetry"]:
        F.append(_finding("P0", "DIFF_VIA_ASYM", "差分对 P/N 过孔数不对称", "A/C",
                          "Bogatin 附录 A.19/A.25；TI SPRAAR7 §3.3",
                          "%d 对不对称" % len(vr["diff_via_asymmetry"]),
                          "P/N 过孔数量相等且镜像对称，换层次数相同"))
    if vr["over_via_limit"]:
        F.append(_finding("P0", "VIA_COUNT", "高速链路换层过孔超限", "C",
                          "华为 Atlas HDMI/CSI 指南；全志 A733 PCB CheckLists #5/#6",
                          "%d 个 > 档案上限 %s" % (vr["high_speed_vias"], vr["via_max"]),
                          "减少换层、优先同层布通；确需换层按原厂指南并仿真"))
    if vr["stub_hits"]:
        F.append(_finding("P0", "VIA_STUB", "高速过孔残桩超协议限值", "C",
                          "TI SLAAE45；PCI-SIG CEM 5.0；Intel UG-20298",
                          "%d 个残桩超限（最严重 %.2f mm）" % (
                              len(vr["stub_hits"]), max(h["stub_mm"] for h in vr["stub_hits"])),
                          "背钻/盲埋孔/短线层过渡，控制残桩至协议限值内"))
    for p in pairs:
        if p["skew_over"]:
            pr = profiles.get(p.get("profile") or "", {}) if isinstance(profiles, dict) else {}
            pbasis = str(pr.get("basis") or "A/C")
            psrc = pr.get("sources") or []
            psrc_txt = "；".join(str(x).split("（")[0].strip() for x in psrc[:2]) or "接口档案 si_profiles.json"
            soft = "D" in pbasis.upper()
            if "delay_p_ps" in p:
                det = "%s 电气时延差 %.1f ps（P %.1f / N %.1f ps；线长差 %.1f mil；%s %.1f ps）" % (
                    p["pair"], p["skew_ps"], p["delay_p_ps"], p["delay_n_ps"], p["skew_mil"],
                    ("参考值" if soft else "限"), p["limit_ps"])
                if soft:
                    det += "（档案 basis=%s，工程预筛值，非标准强制）" % pbasis
            else:
                det = "%s skew=%.1f mil (%.1f ps) > %.1f mil" % (
                    p["pair"], p["skew_mil"], p["skew_ps"], p["limit_mil"])
            F.append(_finding("P1" if soft else "P0", "DIFF_SKEW",
                              "差分对内 skew 超接口参考值（D 级，需原厂/实测确认）" if soft else "差分对内 skew 超接口限值",
                              pbasis, psrc_txt, det,
                              "在失配端附近补等长；优先共面蛇形，段间距 ≥3W；换层不对称时先补过孔/层别"
                              + ("；D 级参考值以 PHY 原厂指南与 TDR 实测为准" if soft else "")))
        if p["width_mismatch"]:
            F.append(_finding("P1", "DIFF_WIDTH", "差分对 P/N 线宽不等", "A/C",
                              "Bogatin 附录 A.19/A.20；TI SPRAAR7 §3.3",
                              "%s P=%s / N=%s mil" % (p["pair"], p["width_p_mil"], p["width_n_mil"]),
                              "调整线宽保持 Zdiff 恒定，间距变化处同步调整线宽"))
        if p["length_over"]:
            F.append(_finding("P0", "DIFF_MAX_LEN", "差分对走线超接口推荐长度", "C",
                              "华为 Atlas HDMI/CSI；立创 RK3566 MIPI 指南",
                              "%s 长 %.1f mm > %.1f mm" % (p["pair"], max(p["len_p_mm"], p["len_n_mm"]), p["max_len_mm"]),
                              "缩短走线/改低损耗板材/加均衡，或降速并做通道仿真"))
    if out["crosstalk_quant"]["over_5pct"]:
        F.append(_finding("P0", "XTALK_5PCT", "近平行串扰估算超过 5% 噪声预算", "A/C",
                          "Bogatin 第三版附录 B.84（50Ω 总线 NEXT<5% 需 s>2W）",
                          "%d 处估算 NEXT/FEXT >5%%" % out["crosstalk_quant"]["over_5pct"],
                          "拉开间距至 ≥3W（关键 ≥5W）、改带状线、缩短耦合长度或加防护布线"))
    if out["crosstalk_mtl"].get("status") == "ok":
        F.extend(out["crosstalk_mtl"].get("findings") or [])
    if s_n:
        F.append(_finding("P1", "IMPEDANCE_STEP", "线宽突变导致阻抗不连续", "A/C",
                          "Bogatin 附录 A.12/A.13、§8.16；附录 B.49（突变长度 <前沿空间延伸）",
                          "%d 处宽度比 ≥1.5 且窄段 >3×窄宽" % s_n,
                          "保持全程同宽；非均匀区尽量短并做补偿，必要时 TDR 验证"))
    if br_n:
        F.append(_finding("P1", "BRANCH_STUB", "存在长支线/T 分支桩线", "A/C",
                          "Bogatin 附录 A.7（桩线时延 <上升边 20%）",
                          "%d 处分支桩线需核对" % br_n,
                          "改 Fly-by 或点对点拓扑；端接电阻靠近封装焊盘"))
    if ser_n:
        F.append(_finding("P1", "SERPENTINE_COUPLING", "蛇形等长段自耦合", "C/D",
                          "Bogatin 附录 A.21；TI SPRAAR7 §2.3；Altium 蛇形间距 ≥3W",
                          "%d 处折返段间距 <3W" % ser_n,
                          "蛇形段间距 ≥3W（≥10Gbps 建议 5W），振幅逐步递增，靠近失配端补偿"))
    if out["corners"]["acute_count"]:
        F.append(_finding("P0", "ACUTE_CORNER", "锐角走线（蚀刻酸角 + 阻抗突变）", "B/D",
                          "IPC-2221；瑞萨 RZ/G2L 指南（禁止 >45° 外角）",
                          "%d 处锐角" % out["corners"]["acute_count"],
                          "改为 45° 或圆弧；锐角在蚀刻中易过度腐蚀，量产风险高"))
    if rt_ps and any(h["corner_cap_ff"] > (0.004 * rt_ps) for h in out["corners"]["worst"] if h["high_speed"]):
        F.append(_finding("P1", "CORNER_CAP", "高速拐角容性突变相对上升边不可忽略", "A/C",
                          "Bogatin §8.16、附录 B.51/52（Ccorner≈2w fF；<0.004×RT(ns) nF）",
                          "存在 90° 拐角电容超出 RT 允许值",
                          "改用圆弧/切角保持线宽恒定，或缩短拐角密集区"))
    if ec is not None and ec[0]:
        F.append(_finding("P0", "EDGE_CLEARANCE", "高速走线距板边 <5W", "A/C",
                          "Bogatin 附录 A.81（EMI 最小化）",
                          "%d 段距板边不足（最近 %.2f mm）" % (ec[0], ec[1][0]["edge_mm"]),
                          "走线内缩 ≥5W；并结合电源平面内缩 20H 与边缘缝合孔"))
    # 可选 G3-lite / 外部引擎桥接（si_engines.py）；仅当显式传入文件时执行，不改旧行为
    if s2p_files or engine_reports:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import si_engines
        bridge = {"touchstone": [], "engine_reports": [], "findings": []}
        loss_budget = None
        if forced_profile and isinstance(profiles.get(forced_profile), dict):
            loss_budget = profiles[forced_profile].get("loss_max_db", profiles[forced_profile].get("board_loss_db"))
        for sp in (s2p_files or []):
            r, fs = si_engines.analyze_touchstone(
                sp, rt_ns=rt_ns, bit_rate_gbps=None, max_loss_db=loss_budget, net=None)
            bridge["touchstone"].append(r)
            bridge["findings"].extend(fs)
        for rp in (engine_reports or []):
            r, fs = si_engines.bridge_engine_report(rp)
            bridge["engine_reports"].append(r)
            bridge["findings"].extend(fs)
        for f in bridge["findings"]:
            F.append(_finding(f["severity"], f["code"], "外部引擎/G3-lite 桥接", f["basis"],
                              f["source"], f["detail"], f["action"]))
        out["engine_bridge"] = bridge
        out["not_applicable"].append(
            "桥接指标仅为 G3 前定量反馈，不替代场求解/IBIS-AMI 与 G4 测试条/TDR 实测")
    # 真实叠层时序/通道仿真发现（LANE_CLK_SKEW / PAIR_DELAY_SKEW / DIFF_Z_DEVIATION / CHANNEL_* / EYE_*）
    if tsim:
        F.extend(tsim.get("findings") or [])
    p0 = sum(1 for f in F if f["severity"] == "P0")
    p1 = sum(1 for f in F if f["severity"] == "P1")
    out["gate_decision"] = {
        "status": "BLOCK" if p0 else ("CONDITIONAL" if p1 else "PASS_WITH_GAPS"),
        "p0": p0, "p1": p1, "p2": sum(1 for f in F if f["severity"] == "P2"),
        "not_applicable_count": len(out["not_applicable"]),
        "meaning": "P0 必须整改后复验；P1 需仿真/原厂确认；即便无缺陷，not_applicable 项未闭环也不得宣称企业级签核通过",
    }
    out["signoff_gates"] = [
        {"gate": "G1 原生 DRC / UNROUTED", "owner": "EDA", "covered_by_script": False},
        {"gate": "G2 几何规则与协议约束预筛", "owner": "pcb_signal_check.py", "covered_by_script": True},
        {"gate": "G3 2D/3D 场求解 + IBIS-AMI 眼图/抖动 + PDN 阻抗",
         "owner": "SI/PI 工程师；内置 si_timing.py（叠层时延/到达时间）、si_mtl.py（--mtl：多导体 2D 准静态场解 Zdiff/串扰）、"
                  "si_ibis.py（IBIS 线性化等效 + ngspice 瞬态桥接）、si_rf.py（Touchstone TDR/群时延）、"
                  "si_engines.py（G3-lite 通道/外部报告桥接）",
         "covered_by_script": False},
        {"gate": "G4 板厂叠层/阻抗测试条 + TDR/VNA 实测", "owner": "板厂 / 实验室", "covered_by_script": False},
    ]
    return out


def _summary(m):
    L = []
    L.append('输入: 线段 %d | 过孔 %d | 焊盘 %d | 器件 %d（单位 mil）' % (
        m["input_counts"]["lines"], m["input_counts"]["vias"],
        m["input_counts"]["pads"], m["input_counts"]["comps"]))
    sc = m["signal_classification"]
    L.append('[分级] 高速网 %d / 总网 %d；档案分布 %s' % (
        sc["high_speed_nets"], sc["all_nets"], sc["profile_counts"]))
    tb = m["timing_budget"]
    if tb.get("status") == "ok":
        L.append('[时序] RT=%.3f ns / BW≈%.0f MHz / 前沿空间=%.1f mm / 无端接上限=%.1f mm / NEXT饱和长度=%.1f mm / TD/RT=%.2f%s' % (
            tb["rise_time_ns"], tb["bandwidth_mhz"], tb["front_space_mm"],
            tb["max_unterminated_mm"], tb["next_saturation_mm"], tb.get("td_over_rt", 0),
            '（需端接）' if tb.get("need_termination") else ''))
        if tb.get("loss_degradation_significant"):
            L.append('[损耗] FR4 长度 >50×RT：介质损耗引起的上升边退化不可忽略（Bogatin 附录 B.69）')
    else:
        L.append('[时序] not_applicable: ' + tb["reason"])
    c = m["crosstalk_3w"]
    L.append('[串扰] 3W 候选 %d 处；Bogatin NEXT/FEXT 估算 >5%%: %d 处' % (
        c["count"], m["crosstalk_quant"]["over_5pct"]))
    for q in m["crosstalk_quant"]["worst"][:5]:
        L.append('   %s ↔ %s L%s s/W=%.2f (%s) NEXT≈%.1f%% FEXT≈%.1f%%' % (
            q["net_a"], q["net_b"], q["layer"], q["s_over_w"], q["layer_kind"],
            q["next_pct_est"], q["fext_pct_est"]))
    cm = m.get("crosstalk_mtl") or {}
    if cm.get("status") == "ok":
        L.append('[串扰·场解] 候选 %d 对 → 高速受害网 %d 个；超参考阈值 %d 个（NEXT 限 %.1f%% / FEXT 限 %.1f%%；弱耦合线性叠加）' % (
            cm.get("n_rows", 0), len(cm.get("victims") or {}), cm.get("over_limit", 0),
            cm.get("limit_next_pct", 5.0), cm.get("limit_fext_pct", 5.0)))
        for v, d in sorted((cm.get("victims") or {}).items(), key=lambda kv: -kv[1]["next_total_pct"])[:5]:
            L.append('   %s(%s): NEXT总≈%.1f%% / FEXT总≈%.1f%% ← %d 条攻击线（最近 %.2f mm，最大并行 %.1f mm）%s' % (
                v, d.get("profile"), d["next_total_pct"], d["fext_total_pct"], len(d["aggressors"]),
                min((a["gap_mm"] or 0.0) for a in d["aggressors"]),
                max((a["parallel_mm"] or 0.0) for a in d["aggressors"]),
                "（无 RT，取饱和上限）" if d.get("saturated_assumed") else ""))
    elif cm.get("reason") and "未启用" not in str(cm.get("reason")):
        L.append('[串扰·场解] not_applicable: %s' % cm.get("reason"))
    w = m["width_discontinuity"]
    L.append('[阻抗连续] 线宽突变 %d 处（最严重 %.2f×）' % (
        w["count"], w["worst"][0]["ratio"] if w["worst"] else 0))
    d = m["diff_pair"]
    L.append('[差分] 识别 %d 对；skew 超限 %d 对；宽度不等 %d 对；长度超限 %d 对' % (
        d["pairs_found"], d["skew_over_count"], d["width_mismatch_count"], d["length_over_count"]))
    for p in d["detail"][:8]:
        if p["skew_over"] or p["width_mismatch"] or p["length_over"]:
            if "delay_p_ps" in p:
                L.append('   %s(%s) 电气 skew=%.1f ps（P %.1f / N %.1f ps，线长差 %.1f mil，限 %.1f ps）w=%s/%s mil' % (
                    p["pair"], p.get("profile"), p["skew_ps"], p["delay_p_ps"], p["delay_n_ps"],
                    p["skew_mil"], p["limit_ps"], p["width_p_mil"], p["width_n_mil"]))
            else:
                L.append('   %s(%s) skew=%.1f mil / %.1f ps (限 %.1f) w=%s/%s mil' % (
                    p["pair"], p.get("profile"), p["skew_mil"], p["skew_ps"], p["limit_mil"],
                    p["width_p_mil"], p["width_n_mil"]))
    if m.get("timing_sim") and m["timing_sim"].get("status") == "ok":
        L.extend(si_timing.summary_lines(m["timing_sim"]))
    vr = m["via_enterprise"]
    L.append('[过孔] 高速过孔 %d / GND %d；回流孔不达标 %d；差分过孔不对称 %d 对；stub 判定 %s' % (
        vr["high_speed_vias"], vr["gnd_vias"], vr["missing_return_count"],
        len(vr["diff_via_asymmetry"]), vr["stub_status"]))
    L.append('[拐角/蛇形/支线] 90° %d 处、锐角 %d 处；蛇形自耦合 %d 处；长支线 %d 处' % (
        m["corners"]["right_angle_count"], m["corners"]["acute_count"],
        m["serpentine"]["count"], m["branch_stub"]["count"]))
    ps = m["plane_split"]
    L.append('[跨分割] ' + ('%d 处' % ps["count"] if ps.get("status") != "not_applicable" else 'not_applicable'))
    ec = m["edge_clearance"]
    L.append('[板边] ' + ('%d 处 <5W' % ec["count"] if ec.get("status") != "not_applicable" else 'not_applicable'))
    if m.get("engine_bridge"):
        eb = m["engine_bridge"]
        L.append('[引擎桥接] Touchstone %d 份、外部报告 %d 份，桥接发现 %d 条' % (
            len(eb["touchstone"]), len(eb["engine_reports"]), len(eb["findings"])))
        for r in eb["touchstone"]:
            L.append('   %s: 插损@Nyquist %.2f dB / 回损 %.2f dB / 眼高估算 %.2f UI' % (
                r["source_file"], r["insertion_loss_db_at_nyquist"], r["return_loss_db"], r["eye_height_est"]))
        for r in eb["engine_reports"]:
            L.append('   %s (%s): 识别 %d 项指标，状态 %s' % (
                r["source_file"], r["engine"], len(r["metrics"]), r["status"]))
    gd = m["gate_decision"]
    L.append('=== 门禁结论: %s (P0=%d, P1=%d, not_applicable=%d) ===' % (
        gd["status"], gd["p0"], gd["p1"], gd["not_applicable_count"]))
    for f in m["findings"]:
        L.append('  [%s/%s] %s: %s | 依据 %s | 整改: %s' % (
            f["severity"], f["basis"], f["code"], f["detail"], f["source"], f["action"]))
    for n in m["not_applicable"]:
        L.append('[not_applicable] ' + n)
    L.append('提示：几何预筛不是场求解/TDR/眼图结论；四道签核闸见 signoff_gates，依据见 references/13-enterprise-si-review.md')
    return '\n'.join(L)


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="企业级信号线审查器")
    ap.add_argument("snapshot", nargs="?", help="统一快照 JSON；省略则现场读嘉立创网关")
    ap.add_argument("--json", dest="out", help="指标写入 json")
    ap.add_argument("--gap-factor", type=float, default=3.0, help="3W 串扰系数，默认 3.0")
    ap.add_argument("--min-parallel-mm", type=float, default=5.0, help="并行长度下限 mm，默认 5")
    ap.add_argument("--skew-mil", type=float, default=6.0, help="差分对内 skew 兜底上限 mil，默认 6")
    ap.add_argument("--high-speed", default=None, help="高速网络名关键字（逗号分隔），扩展默认列表")
    ap.add_argument("--profile", default=None, help="接口档案名（si_profiles.json）或自定义 JSON 文件")
    ap.add_argument("--rise-time-ns", type=float, default=None, help="信号上升时间 RT（ns），用于定量端接/串扰/损耗判据")
    ap.add_argument("--clock-mhz", type=float, default=None, help="时钟频率（MHz）；未提供 RT 时按 RT≈0.1/fclock 估算")
    ap.add_argument("--stackup", default=None,
                    help="叠层 JSON：嘉立创 EDA getStackup 原始 JSON（lc_gateway.py stackup 导出）或简化叠层")
    ap.add_argument("--simulate", action="store_true",
                    help="有真实叠层时额外跑 G3-lite 通道仿真（Zdiff 估算 / 插损 / 回损 / 阶跃眼高）")
    ap.add_argument("--mtl", action="store_true",
                    help="启用多导体 2D 场解（si_mtl.py）：--simulate 的 Zdiff 改用有限铜厚场解，"
                         "并对近平行候选线做多攻击线 NEXT/FEXT 定量（较慢，约每对 0.1–0.5 s）")
    ap.add_argument("--outline", default=None, help="板框多边形 JSON")
    ap.add_argument("--splits", default=None, help="参考平面分割线 JSON")
    ap.add_argument("--s2p", action="append", default=[], help="外部 S 参数 Touchstone (.s2p)，可重复；经 si_engines 桥接为 G3-lite 指标")
    ap.add_argument("--engine-report", action="append", default=[],
                    help="外部引擎（HyperLynx 等）导出 HTML/TXT 报告，可重复；仅提取数值与证据行，需人工复核")
    a = ap.parse_args()
    if a.gap_factor <= 0 or a.min_parallel_mm < 0 or a.skew_mil <= 0:
        print('参数错误：--gap-factor/--skew-mil 必须 >0，--min-parallel-mm >=0', file=sys.stderr)
        return 2
    if a.rise_time_ns is not None and a.rise_time_ns <= 0:
        print('参数错误：--rise-time-ns 必须 >0', file=sys.stderr)
        return 2
    if a.clock_mhz is not None and a.clock_mhz <= 0:
        print('参数错误：--clock-mhz 必须 >0', file=sys.stderr)
        return 2
    try:
        def _load_json(p):
            return json.load(open(p, encoding="utf-8")) if p else None
        if a.snapshot:
            snap = _load_json(a.snapshot)
        else:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import lc_gateway
            ok, info = lc_gateway.online()
            if not ok:
                print('gateway OFFLINE:', info, file=sys.stderr)
                return 1
            snap = lc_gateway.snapshot()
        if not isinstance(snap, dict) or not any(k in snap for k in ("lines", "vias", "pads", "comps")):
            print('快照格式不符：缺 lines/vias/pads/comps —— 先用 pcb_import.py 或 lc_gateway.py snapshot 生成',
                  file=sys.stderr)
            return 1
        if not any(snap.get(k) for k in ("lines", "vias", "pads", "comps")):
            print('快照为空：不要把空快照当成“板子没问题”', file=sys.stderr)
            return 1
        hs = [s.strip() for s in a.high_speed.split(",") if s.strip()] if a.high_speed else None
        m = analyze(snap, a.gap_factor, a.min_parallel_mm, a.skew_mil, hs,
                    a.profile, a.rise_time_ns, a.clock_mhz,
                    _load_json(a.stackup), _load_json(a.outline), _load_json(a.splits),
                    a.s2p, a.engine_report, a.simulate, a.mtl)
    except json.JSONDecodeError as e:
        print('快照 JSON 解析失败:', e, file=sys.stderr)
        return 1
    except OSError as e:
        print('文件读取失败:', e, file=sys.stderr)
        return 1
    except ValueError as e:
        print('参数错误:', e, file=sys.stderr)
        return 2
    print(_summary(m))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        print('metrics ->', a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
