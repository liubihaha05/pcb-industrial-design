#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""si_timing.py — 板级电气时延提取与 G3-lite 通道仿真（v1.7.0，纯标准库）

把「线长 mm」升级成「皮秒级到达时间」：
  EDA 叠层 JSON（lc_gateway.py stackup 导出）→ 每层模式/介质厚/εr/铜厚
  → 逐层 εeff、Z0、ps/mm → 逐段累加 + 过孔时延（孔桶 + 焊盘电容加载）
  → 源同步总线（MIPI CSI/DSI 等）lane-to-clock 到达时间差（ps）
  → 差分对内电气偏斜（ps）
  → 可选通道仿真（--simulate）：频变 RLGC / 插损 / 回损 / 阶跃眼高估算 / Zdiff。

依据：
  - 微带 εeff / Z0：Hammerstad-Jensen 1980（含 Wheeler 铜厚修正，pcb_calc.z0_hj）；
    并与 2D 准静态场解（si_engines.field_solve_z0）交叉核对
  - 带状线：Cohn / IPC-2141A 近似（pcb_calc.z0_stripline），εeff≈εr
  - 过孔时延 = 孔桶传输时延 + 焊盘电容加载 Z0·C/2；
    C_via(pF) ≈ 1.41·εr·D1·T/(D2−D1)（Johnson & Graham, High-Speed Digital Design）
  - MIPI D-PHY lane-to-clock / data-to-data skew ≤ 0.075 UI（AMD UG863 Table 1/2，
    1.5 Gbps 对应 ±50 ps；1.0 Gbps ±75 ps；2.5 Gbps ±30 ps）；对内 P/N ±2 ps（UG583/UG863）
  - 通道损耗/眼高：si_engines.rlgc_channel（Bogatin 第三版 §10）

局限（如实声明，不臆造 PASS）：
  - 2D 准静态场解 + 一阶过孔模型：不含 3D 过孔/连接器/封装/驱动 IBIS/均衡/阻焊/玻纤；
  - 无叠层、无过孔直径或无法识别层时输出 not_applicable / warnings；
  - 最终以 G3 全波/IBIS-AMI 仿真与 G4 板厂测试条 + TDR/VNA 实测为准。
"""
import math
import re
from collections import defaultdict

import pcb_calc
import si_engines as eng

MIL2MM = 0.0254
PS_PER_MM_C = 1e9 / 299792458.0   # 3.33564 ps/mm（真空中 1 mm 的时延）
DIFF_SUFFIXES = (("_P", "_N"), ("_DP", "_DN"), ("+", "-"), ("_POS", "_NEG"), ("_P", "_M"))
_T_CACHE = {}


# ------------------------------------------------------------------ 基础工具
def _num(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _layer_key(v):
    if v is None:
        return ""
    try:
        f = float(v)
        if abs(f - round(f)) < 1e-9:
            return str(int(round(f)))
        return str(f)
    except (TypeError, ValueError):
        return str(v).strip()


def split_side(net):
    """按常见差分后缀拆 P/N（与 pcb_signal_check._diff_base 一致）。"""
    up = str(net or "").upper()
    for pos, neg in DIFF_SUFFIXES:
        if up.endswith(pos):
            return "P", up[:-len(pos)]
        if up.endswith(neg):
            return "N", up[:-len(neg)]
    return None, up


def _finding(sev, code, title, basis, source, detail, action):
    return {"severity": sev, "code": code, "title": title, "basis": basis,
            "source": source, "detail": detail, "action": action}


# ------------------------------------------------------------------ 叠层归一化
def normalize_stackup(raw):
    """把嘉立创 EDA getStackup JSON 或简化叠层转成内部统一模型。

    返回 None 表示无法识别（调用方应保持 v1.5 旧行为，不臆造时延）。
    内部结构：
      format="eda_stackup"
      signal_layers = {"1": {layer,name,layer_type,mode,h_mm,h_up_mm,h_down_mm,er,tan_delta,cu_mm,refs,ref_solid}}
      layer_types = {"1":"microstrip",...}
      aliases = {"TOP LAYER":"1", ...}
      board_thickness_mm, via={er, clearance_mil}, warnings
    """
    if not isinstance(raw, dict):
        return None
    if raw.get("_normalized") and raw.get("format") == "eda_stackup":
        return raw
    layers = raw.get("layers")
    if not isinstance(layers, list) or not layers:
        if raw.get("layer_types") or raw.get("signal_layers"):
            out = dict(raw)
            out["_normalized"] = True
            out.setdefault("format", "simple")
            return out
        return None

    unit = str(raw.get("unit") or "mil").lower()
    k = 0.0254 if "mil" in unit else (0.001 if ("um" in unit or "µm" in unit) else 1.0)
    seq = sorted(layers, key=lambda x: _num(x.get("zIndex"), 0))

    cus = []
    segs = []          # segs[i] = 第 i 与第 i+1 个铜层之间的介质列表
    pending = []
    for e in seq:
        kind = str(e.get("kind") or "").lower()
        ltype = str(e.get("layerType") or "").upper()
        is_cu = kind == "copper" or ltype in ("TOP", "BOTTOM", "SIGNAL", "PLANE", "INNER", "MID")
        if is_cu:
            if cus:
                segs.append(pending)
            cus.append(e)
            pending = []
        else:
            th = _num(e.get("thickness"), 0.0) * k
            if th > 0:
                pending.append({"th_mm": th,
                                "er": _num(e.get("permittivity"), 0.0) or 4.4,
                                "tand": _num(e.get("lossTangent"), 0.0) or 0.02,
                                "name": e.get("layerName") or e.get("material") or ""})
    if not cus:
        return None

    def _diel(parts):
        tot = sum(p["th_mm"] for p in parts)
        if tot <= 0:
            return 0.0, 4.4, 0.02
        er = sum(p["th_mm"] * p["er"] for p in parts) / tot
        td = sum(p["th_mm"] * p["tand"] for p in parts) / tot
        return tot, er, td

    models, aliases, warnings = {}, {}, []
    plane_names = ("GND", "AGND", "DGND", "VSS", "GROUND", "0V", "GND_")
    for i, cu in enumerate(cus):
        ltype = str(cu.get("layerType") or "").upper()
        if ltype == "PLANE":
            continue
        key = _layer_key(cu.get("layerId"))
        name = str(cu.get("layerName") or key)
        cu_mm = _num(cu.get("thickness"), 0.0) * k
        above = segs[i - 1] if i - 1 >= 0 and i - 1 < len(segs) else []
        below = segs[i] if i < len(segs) else []
        up_name = str(name).upper()
        is_top = ltype == "TOP" or up_name.startswith("TOP")
        is_bot = ltype == "BOTTOM" or up_name.startswith("BOTTOM")
        if is_top or is_bot:
            parts = below if is_top else above
            j = (i + 1) if is_top else (i - 1)
            ref = cus[j] if 0 <= j < len(cus) else None
            h, er, tand = _diel(parts)
            mode = "microstrip"
            refs = [ref.get("layerName") if ref else None]
            h_up = h_down = h
        else:
            h1, er1, t1 = _diel(above)
            h2, er2, t2 = _diel(below)
            ht = h1 + h2
            h = ht / 2.0                       # 场解器用半间距（对称等效）
            er = ((h1 * er1 + h2 * er2) / ht) if ht > 0 else 4.4
            tand = ((h1 * t1 + h2 * t2) / ht) if ht > 0 else 0.02
            mode = "stripline"
            refs = [cus[i - 1].get("layerName") if i - 1 >= 0 else None,
                    cus[i + 1].get("layerName") if i + 1 < len(cus) else None]
            h_up, h_down = h1, h2
        ref_solid = True
        for rn in refs:
            rn_up = str(rn or "").upper()
            if not any(t in rn_up for t in plane_names):
                ref_solid = False
        if not ref_solid and refs:
            warnings.append("层 %s(%s) 的参考层 %s 不是 GND 平面：回流路径需按铜皮实际形状复核" % (
                key, name, "/".join(str(r) for r in refs if r)))
        models[key] = {
            "layer": key, "name": name, "layer_type": ltype, "mode": mode,
            "h_mm": round(max(h, 1e-4), 4),
            "h_up_mm": round(max(h_up, 1e-4), 4), "h_down_mm": round(max(h_down, 1e-4), 4),
            "er": round(er, 3), "tan_delta": round(tand, 4), "cu_mm": round(cu_mm, 4),
            "refs": [r for r in refs if r], "ref_solid": ref_solid,
        }
        for a in (key, name, str(name).replace(" Layer", ""), ltype if ltype not in ("SIGNAL",) else ""):
            if a:
                aliases[str(a).strip().upper()] = key
    if not models:
        return None

    total_mm = _num(raw.get("totalThickness"), 0.0) * k
    if total_mm <= 0:
        total_mm = sum(_num(c.get("thickness"), 0.0) * k for c in cus)
    er_via = sum(m["er"] for m in models.values()) / len(models)
    return {
        "_normalized": True, "format": "eda_stackup",
        "signal_layers": models,
        "layer_types": {k2: m["mode"] for k2, m in models.items()},
        "aliases": aliases, "warnings": warnings,
        "board_thickness_mm": round(total_mm, 3),
        "via": {"er": round(er_via, 3),
                "clearance_mil": _num(raw.get("via_clearance_mil"), 8.0)},
        "unit": unit,
    }


def get_layer_model(stackup, layer):
    if not isinstance(stackup, dict) or stackup.get("format") != "eda_stackup":
        return None
    sl = stackup.get("signal_layers") or {}
    k = _layer_key(layer)
    if k in sl:
        return sl[k]
    k2 = (stackup.get("aliases") or {}).get(str(layer or "").strip().upper())
    if k2 and k2 in sl:
        return sl[k2]
    return None


# ------------------------------------------------------------------ 单位长度模型
def _eff_width_mm(w_mm, t_mm, h_mm, mode):
    """铜厚等效加宽：微带用 Wheeler 修正；带状线用 0.5·t 近似。"""
    if t_mm <= 0:
        return w_mm
    if mode == "microstrip":
        t = min(t_mm, 0.5 * h_mm)
        return w_mm + (t / math.pi) * (1.0 + math.log(4.0 * math.e * h_mm / t))
    return w_mm + 0.5 * t_mm


def layer_transmission(model, w_mil, use_fd=True):
    """给定叠层模型与线宽，返回 εeff、时延 ps/mm、Z0（HJ/Cohn 含铜厚）与 2D 场解交叉核对值。"""
    if not model:
        return None
    w_mil = _num(w_mil, 10.0)
    key = (model.get("layer"), round(w_mil, 2), model.get("mode"), model.get("h_mm"),
           model.get("er"), model.get("cu_mm"))
    if key in _T_CACHE:
        return _T_CACHE[key]
    w_mm = max(w_mil, 1.0) * MIL2MM
    h = max(_num(model.get("h_mm"), 0.2), 0.02)
    er = max(_num(model.get("er"), 4.4), 1.0)
    t = max(_num(model.get("cu_mm"), 0.035), 0.0)
    mode = model.get("mode") or "microstrip"
    w_eff = _eff_width_mm(w_mm, t, h, mode)
    if mode == "microstrip":
        z0 = pcb_calc.z0_hj(w_mm, h, t, er)
        u = w_eff / h
        if u <= 1.0:
            eeff = ((er + 1.0) / 2.0 + (er - 1.0) / 2.0 *
                    ((1.0 + 12.0 / u) ** -0.5 + 0.04 * (1.0 - u) ** 2))
        else:
            eeff = (er + 1.0) / 2.0 + (er - 1.0) / 2.0 * (1.0 + 12.0 / u) ** -0.5
        b = 2.0 * h
        z0_fd = None
        if use_fd:
            try:
                fd = eng.field_solve_z0(w_eff, h, er, "microstrip",
                                        grid_mm=max(0.03, min(h, w_eff) / 5.0))
                z0_fd = round(fd["z0_ohm"], 2)
            except Exception:
                z0_fd = None
        model_name = "Hammerstad-Jensen 1980（Wheeler 铜厚修正）+ 2D FD 交叉核对"
    else:
        b = max(2.0 * h, 1e-3)
        z0 = pcb_calc.z0_stripline(w_mm, b, t, er)
        eeff = er
        z0_fd = None
        if use_fd:
            try:
                fd = eng.field_solve_z0(w_eff, h, er, "stripline",
                                        grid_mm=max(0.03, min(h, w_eff) / 5.0))
                z0_fd = round(fd["z0_ohm"], 2)
            except Exception:
                z0_fd = None
        model_name = "Cohn / IPC-2141A 带状线（非对称层取等效半间距）+ 2D FD 交叉核对"
    td = math.sqrt(max(eeff, 1.0)) * PS_PER_MM_C
    out = {
        "layer": model.get("layer"), "name": model.get("name"), "mode": mode,
        "w_mil": round(w_mil, 2), "w_eff_mil": round(w_eff / MIL2MM, 2),
        "h_mm": round(h, 3), "er": round(er, 3), "cu_mm": round(t, 3),
        "eeff": round(eeff, 3), "td_ps_per_mm": round(td, 3),
        "z0_ohm": round(z0, 2), "z0_fd_ohm": z0_fd,
        "z0_fd_delta_pct": (round((z0_fd - z0) / z0 * 100.0, 1) if z0_fd else None),
        "b_mm": round(b, 3), "model": model_name,
    }
    _T_CACHE[key] = out
    return out


def via_parameters(stackup):
    vcfg = (stackup or {}).get("via") or {}
    return {"er": _num(vcfg.get("er"), 4.4), "clearance_mil": _num(vcfg.get("clearance_mil"), 8.0),
            "board_thickness_mm": _num((stackup or {}).get("board_thickness_mm"), 1.6)}


def via_capacitance_pf(d_pad_mil, clearance_mil, thickness_mm, er):
    """Johnson & Graham 过孔焊盘电容：C(pF)=1.41·εr·D1·T/(D2−D1)，D1/D2/T 用 inch。"""
    d1 = max(_num(d_pad_mil, 24.0), 1.0) * 1e-3
    d2 = d1 + 2.0 * max(_num(clearance_mil, 8.0), 0.1) * 1e-3
    t_in = max(_num(thickness_mm, 1.6), 0.1) / 25.4
    return 1.41 * max(_num(er, 4.4), 1.0) * d1 * t_in / max(d2 - d1, 1e-6)


def via_delay_ps(via, stackup):
    """过孔时延 = 孔桶传输时延 + 焊盘电容加载 Z0·C/2（Z0 取 50 Ω）。"""
    p = via_parameters(stackup)
    er = p["er"]
    T_mm = p["board_thickness_mm"]
    d_pad = _num((via or {}).get("d"), 24.0) or 24.0
    barrel_ps = T_mm * math.sqrt(er) * PS_PER_MM_C
    c_pf = via_capacitance_pf(d_pad, p["clearance_mil"], T_mm, er)
    load_ps = 50.0 * c_pf / 2.0
    return {
        "barrel_mm": round(T_mm, 3), "er": er, "d_pad_mil": round(d_pad, 1),
        "clearance_mil": p["clearance_mil"],
        "barrel_ps": round(barrel_ps, 2), "c_pf": round(c_pf, 3),
        "load_ps": round(load_ps, 2), "total_ps": round(barrel_ps + load_ps, 2),
        "model": "孔桶传输时延 T·√εr/c + 焊盘电容加载 Z0·C/2（Johnson & Graham）",
    }


# ------------------------------------------------------------------ 逐网时延
def net_timing(lines, vias, stackup):
    """逐网电气时延：Σ(分层线段长度×层 ps/mm) + 过孔数×孔时延。单位 mm/ps。"""
    by_net = defaultdict(list)
    for l in lines or []:
        by_net[str(l.get("net") or "")].append(l)
    vias_by_net = defaultdict(list)
    for v in vias or []:
        vias_by_net[str(v.get("net") or "")].append(v)
    via_total = via_delay_ps(vias[0] if vias else None, stackup)["total_ps"] if vias else 0.0
    out = {}
    for net, ls in by_net.items():
        if not net:
            continue
        layers = {}
        total_len = total_delay = unknown = z0_acc = ee_acc = 0.0
        for l in ls:
            seg = math.hypot(_num(l.get("x2")) - _num(l.get("x1")),
                             _num(l.get("y2")) - _num(l.get("y1"))) * MIL2MM
            if seg <= 0:
                continue
            lay = _layer_key(l.get("layer"))
            w = _num(l.get("w"), 10.0)
            total_len += seg
            m = get_layer_model(stackup, l.get("layer"))
            tr = layer_transmission(m, w, use_fd=False) if m else None
            if tr is None:
                td, z0, eeff, mode = 6.693, None, 4.0, "unknown"
                unknown += seg
            else:
                td, z0, eeff, mode = tr["td_ps_per_mm"], tr["z0_ohm"], tr["eeff"], tr["mode"]
            d = seg * td
            total_delay += d
            e = layers.setdefault(lay, {"layer": lay, "name": (m or {}).get("name"), "mode": mode,
                                        "len_mm": 0.0, "delay_ps": 0.0, "w_mil": w,
                                        "td_ps_per_mm": td, "z0_ohm": z0})
            e["len_mm"] += seg
            e["delay_ps"] += d
            if z0:
                z0_acc += z0 * seg
            if eeff:
                ee_acc += eeff * seg
        vs = vias_by_net.get(net, [])
        vd = len(vs) * via_total
        out[net] = {
            "len_mm": round(total_len, 3),
            "delay_ps": round(total_delay + vd, 2),
            "trace_delay_ps": round(total_delay, 2),
            "via_count": len(vs), "via_delay_ps": round(vd, 2),
            "via_each_ps": round(vd / len(vs), 2) if vs else 0.0,
            "unknown_layer_mm": round(unknown, 2),
            "z0_avg": round(z0_acc / total_len, 2) if total_len > 0 and z0_acc > 0 else None,
            "eeff_avg": round(ee_acc / total_len, 3) if total_len > 0 and ee_acc > 0 else None,
            "length_only_ps": round(total_len * 6.6933, 2),
            "by_layer": [dict(v, len_mm=round(v["len_mm"], 3), delay_ps=round(v["delay_ps"], 2))
                         for v in sorted(layers.values(), key=lambda x: -x["delay_ps"])],
        }
    return out


# ------------------------------------------------------------------ 对间几何
def _parallel_gap_mil(p_lines, n_lines, tol_deg=6.0):
    """估算差分对边到边最小间距（mil）：同层近平行且投影重叠的线对。"""
    best = None
    for a in p_lines:
        ax1, ay1, ax2, ay2 = (_num(a.get("x1")), _num(a.get("y1")),
                              _num(a.get("x2")), _num(a.get("y2")))
        la = math.hypot(ax2 - ax1, ay2 - ay1)
        if la <= 0:
            continue
        wa = _num(a.get("w"), 10.0)
        for b in n_lines:
            if _layer_key(a.get("layer")) != _layer_key(b.get("layer")):
                continue
            bx1, by1, bx2, by2 = (_num(b.get("x1")), _num(b.get("y1")),
                                  _num(b.get("x2")), _num(b.get("y2")))
            lb = math.hypot(bx2 - bx1, by2 - by1)
            if lb <= 0:
                continue
            cosang = abs((ax2 - ax1) * (bx2 - bx1) + (ay2 - ay1) * (by2 - by1)) / (la * lb)
            cosang = min(1.0, cosang)
            if math.degrees(math.acos(cosang)) > tol_deg:
                continue
            # b 的中点到 a 所在直线的距离
            amx, amy = (ax1 + ax2) / 2.0, (ay1 + ay2) / 2.0
            bmx, bmy = (bx1 + bx2) / 2.0, (by1 + by2) / 2.0
            d = abs((ax2 - ax1) * (ay1 - bmy) - (ax1 - bmx) * (ay2 - ay1)) / la
            gap = d - (wa + _num(b.get("w"), 10.0)) / 2.0
            # 沿 a 方向投影需有重叠
            ux, uy = (ax2 - ax1) / la, (ay2 - ay1) / la
            ta1, ta2 = 0.0, la
            tb1 = (bx1 - ax1) * ux + (by1 - ay1) * uy
            tb2 = (bx2 - ax1) * ux + (by2 - ay1) * uy
            if max(min(ta1, ta2), min(tb1, tb2)) > min(max(ta1, ta2), max(tb1, tb2)):
                continue
            if gap > 0.2 and (best is None or gap < best):
                best = gap
    return best


def _zdiff_estimate(z0, gap_mil, model):
    """由单端 Z0 与边到边间距估算差分阻抗。

    microstrip（IPC-2141A 常见式）：Zdiff ≈ 2·Z0·[1 − 0.48·exp(−0.96·s/h)]
    stripline：Zdiff ≈ 2·Z0·[1 − 0.347·exp(−2.9·s/b)]，b 为两参考面间距（=2·h_mm）
    仅为耦合近似，不含阻焊/侧蚀；用于预筛，签核以场求解/TDR 为准。
    """
    if not z0 or gap_mil is None or not model:
        return None
    h_mm = max(_num(model.get("h_mm"), 0.2), 0.02)
    mode = model.get("mode") or "microstrip"
    if mode == "stripline":
        s_b = max(gap_mil, 0.1) / (2.0 * h_mm / MIL2MM)
        return 2.0 * z0 * (1.0 - 0.347 * math.exp(-2.9 * s_b))
    s_h = max(gap_mil, 0.1) / (h_mm / MIL2MM)
    return 2.0 * z0 * (1.0 - 0.48 * math.exp(-0.96 * s_h))


# ------------------------------------------------------------------ 时序报告
def lane_skew_report(nets, net_profile, profiles):
    """从逐网时延得到：差分对电气偏斜 + 源同步总线 lane-to-clock 到达时间表。"""
    pn = defaultdict(dict)
    for net in nets:
        side, base = split_side(net)
        if side:
            pn[base][side] = net

    pairs = []
    for base, d in sorted(pn.items()):
        if "P" not in d or "N" not in d:
            continue
        pn_p, pn_n = nets[d["P"]], nets[d["N"]]
        prof_key = net_profile.get(d["P"], net_profile.get(d["N"], "generic_hs"))
        pr = (profiles or {}).get(prof_key, {})
        lim_ps = _num(pr.get("skew_intra_ps"), 0.0) or None
        skew = abs(pn_p["delay_ps"] - pn_n["delay_ps"])
        pairs.append({
            "pair": base, "profile": prof_key, "p_net": d["P"], "n_net": d["N"],
            "delay_p_ps": pn_p["delay_ps"], "delay_n_ps": pn_n["delay_ps"],
            "skew_ps": round(skew, 2), "limit_ps": round(lim_ps, 2) if lim_ps else None,
            "over": bool(lim_ps and skew > lim_ps),
            "len_skew_mm": round(abs(pn_p["len_mm"] - pn_n["len_mm"]), 3),
            "vias_p": pn_p["via_count"], "vias_n": pn_n["via_count"],
            "p": pn_p, "n": pn_n,
        })

    lane_re = re.compile(r"^(?P<prefix>.*?)(?P<lane>(?:CLK|D)\d*)$")
    by_prefix = defaultdict(dict)
    for base in pn:
        m = lane_re.match(base)
        if m:
            by_prefix[m.group("prefix")][m.group("lane")] = base

    groups = []
    for prefix, lanes in sorted(by_prefix.items()):
        clk_names = sorted(k for k in lanes if k.startswith("CLK"))
        data_names = sorted((k for k in lanes if re.match(r"^D\d+$", k)), key=lambda x: int(x[1:]))
        if not clk_names or not data_names:
            continue
        d0 = lanes[data_names[0]]
        prof_key = net_profile.get(d0 + "_P", net_profile.get(d0 + "_N", "generic_hs"))
        pr = (profiles or {}).get(prof_key, {})
        enabled = bool(pr.get("lane_skew_ui") or pr.get("lane_skew_ps")
                       or re.search(r"MIPI|CSI|DSI|LVDS|CAM|EDP", prefix.upper()))
        if not enabled:
            continue
        clk_base = lanes[clk_names[0]]
        clk_vals = [nets[x]["delay_ps"] for x in (pn[clk_base].get("P"), pn[clk_base].get("N")) if x]
        if not clk_vals:
            continue
        clk_ps = sum(clk_vals) / len(clk_vals)
        bitrate = _num(pr.get("bit_rate_gbps"), 0.0) or None
        lim_ps = _num(pr.get("lane_skew_ps"), 0.0)
        if not lim_ps and pr.get("lane_skew_ui") and bitrate:
            lim_ps = pr["lane_skew_ui"] * 1000.0 / bitrate       # UI(ps)=1000/bitrate(Gbps)
        if not lim_ps:
            lim_ps = None
        rows = []
        for dl in data_names:
            base = lanes[dl]
            p_net = pn[base].get("P")
            n_net = pn[base].get("N")
            vals = [nets[x]["delay_ps"] for x in (p_net, n_net) if x]
            if not vals:
                continue
            t_lane = sum(vals) / len(vals)
            delta = t_lane - clk_ps
            intra = abs(nets[p_net]["delay_ps"] - nets[n_net]["delay_ps"]) if (p_net and n_net) else None
            # 线长（mm）
            lens = [nets[x]["len_mm"] for x in (p_net, n_net) if x]
            vias = [nets[x]["via_count"] for x in (p_net, n_net) if x]
            rows.append({
                "lane": dl, "net_p": p_net, "net_n": n_net,
                "arrival_ps": round(t_lane, 2), "delta_vs_clk_ps": round(delta, 2),
                "intra_skew_ps": None if intra is None else round(intra, 2),
                "over": bool(lim_ps and abs(delta) > lim_ps),
                "len_mm": round(sum(lens) / len(lens), 2) if lens else None,
                "vias": vias[0] if vias else None,
                "haircut_mm": round((t_lane - clk_ps) / 6.6933, 2),
            })
        groups.append({
            "prefix": prefix, "profile": prof_key, "clock": clk_base,
            "clock_ps": round(clk_ps, 2), "bit_rate_gbps": bitrate,
            "limit_ui": pr.get("lane_skew_ui"), "limit_ps": round(lim_ps, 2) if lim_ps else None,
            "lanes": rows,
            "max_abs_delta_ps": round(max((abs(r["delta_vs_clk_ps"]) for r in rows), default=0.0), 2),
            "over_count": sum(1 for r in rows if r["over"]),
        })
    return {"pairs": pairs, "lane_groups": groups}


# ------------------------------------------------------------------ 通道仿真
_TITLES = {
    "FIELD_Z0_DEVIATION": "场解 Z0 偏离目标阻抗",
    "CHANNEL_LOSS": "通道插损超接口预算",
    "CHANNEL_RETURN_LOSS": "回波损耗不足（阻抗不连续）",
    "EYE_HEIGHT_EST_LOW": "眼高估算不足",
}


def _conv_finding(f, net=None, pair=None):
    return _finding(f.get("severity", "P1"), f.get("code", "SI_ENGINE"),
                    _TITLES.get(f.get("code"), f.get("code", "SI_ENGINE")),
                    "C/D", f.get("source", "si_engines.rlgc_channel"),
                    (("[%s] " % (pair or net)) if (pair or net) else "") + str(f.get("detail", "")),
                    f.get("action", "按通道仿真结果调整叠层/线宽/走线"))


def _mtl_pair_params(lm, w_mil, gap_mil):
    """叠层层模型 + 线宽/间距 → si_mtl.analyze_pair 入参（微带用 h_down 全介质厚；带状线用上下半间距之和 b）。"""
    w_mm = max(_num(w_mil, 10.0), 1.0) * MIL2MM
    gap_mm = max(_num(gap_mil, 0.5), 0.05) * MIL2MM
    er = max(_num(lm.get("er"), 4.4), 1.0)
    t_mm = max(_num(lm.get("cu_mm"), 0.035), 0.0)
    mode = lm.get("mode") or "microstrip"
    if mode == "stripline":
        b = _num(lm.get("h_up_mm"), 0.0) + _num(lm.get("h_down_mm"), 0.0)
        if b <= 0:
            b = 2.0 * _num(lm.get("h_mm"), 0.2)
        return {"w_mm": w_mm, "gap_mm": gap_mm, "h_mm": b, "er": er, "t_mm": t_mm, "mode": "stripline"}
    return {"w_mm": w_mm, "gap_mm": gap_mm, "h_mm": max(_num(lm.get("h_mm"), 0.2), 0.02),
            "er": er, "t_mm": t_mm, "mode": "microstrip"}


def mtl_pair(lam_model, w_mil, gap_mil, length_mm=None, rt_ps=None, quality="fast", backend="auto"):
    """多导体 2D 场解耦合对（si_mtl.analyze_pair）。失败返回 None（调用方回退解析式并记录）。"""
    if not lam_model or gap_mil is None:
        return None
    try:
        import si_mtl
        p = _mtl_pair_params(lam_model, w_mil, gap_mil)
        res = si_mtl.analyze_pair(p["w_mm"], p["gap_mm"], p["h_mm"], p["er"], p["t_mm"],
                                  mode=p["mode"], length_mm=length_mm, rt_ps=rt_ps,
                                  quality=quality, backend=backend)
        res["_inputs"] = p
        return res
    except Exception:
        return None


def channel_simulate(snap, stackup, nets, pairs, profiles, net_profile, rt_ns=None, mtl=False):
    """对每个已配对的接口跑 G3-lite 通道仿真：Zdiff 估算、插损、回损、阶跃眼高。"""
    lines_by_net = defaultdict(list)
    for l in snap.get("lines") or []:
        lines_by_net[str(l.get("net") or "")].append(l)
    rows, findings, skipped = [], [], []
    for row in pairs:
        pr = (profiles or {}).get(row.get("profile"), {})
        bitrate = _num(pr.get("bit_rate_gbps"), 0.0) or None
        if not bitrate and not rt_ns:
            skipped.append({"pair": row["pair"], "reason": "接口档案无 bit_rate_gbps 且未给 --rise-time-ns"})
            continue
        pn = row.get("p") or {}
        if not pn.get("len_mm") or not pn.get("z0_avg") or not pn.get("eeff_avg"):
            skipped.append({"pair": row["pair"], "reason": "该网无可用叠层/几何数据"})
            continue
        dom = (pn.get("by_layer") or [{}])[0]
        lay_key = dom.get("layer")
        lm = get_layer_model(stackup, lay_key) or {}
        w_mil = _num(dom.get("w_mil"), 10.0)
        t_mm = max(_num(lm.get("cu_mm"), 0.035), 0.005)
        tand = _num(lm.get("tan_delta"), 0.02)
        mode = lm.get("mode") or "microstrip"
        z0 = pn["z0_avg"]
        eeff = pn["eeff_avg"]
        length = pn["len_mm"]
        target_diff = _num(pr.get("diff_z"), 0.0) or None
        tol = _num(pr.get("diff_z_tol_pct"), 10.0)
        gap = _parallel_gap_mil(lines_by_net.get(row["p_net"], []), lines_by_net.get(row["n_net"], []))
        zdiff = _zdiff_estimate(z0, gap, lm)
        zdiff_field = None
        mtl_res = None
        if mtl and gap is not None:
            mtl_res = mtl_pair(lm, w_mil, gap, length_mm=length,
                               rt_ps=(rt_ns * 1000.0) if rt_ns else None, quality="fast")
            if mtl_res:
                zdiff_field = mtl_res.get("zdiff_ohm")
        zdiff_used = zdiff_field if zdiff_field is not None else zdiff
        entry = {
            "pair": row["pair"], "profile": row["profile"], "bit_rate_gbps": bitrate,
            "mode": mode, "length_mm": round(length, 2), "w_mil": round(w_mil, 1),
            "z0_ohm": round(z0, 2), "eeff": round(eeff, 3),
            "gap_mil": None if gap is None else round(gap, 1),
            "zdiff_est_ohm": None if zdiff is None else round(zdiff, 1),
            "zdiff_field_ohm": None if zdiff_field is None else round(zdiff_field, 1),
            "zdiff_used_ohm": None if zdiff_used is None else round(zdiff_used, 1),
            "zdiff_source": ("2D 场解（si_mtl：有限铜厚，阻焊未建模）" if zdiff_field is not None
                             else "解析式估算（exp 耦合式；不含阻焊/侧蚀）"),
            "target_diff_z": target_diff, "tol_pct": tol,
            "findings": [],
        }
        if mtl_res:
            entry.update({
                "zcommon_field_ohm": mtl_res.get("zcommon_ohm"),
                "eeff_odd_field": mtl_res.get("eeff_odd"),
                "k_c": mtl_res.get("k_c"), "k_l": mtl_res.get("k_l"),
                "next_sat_pct": mtl_res.get("next_sat_pct"),
                "fext_sat_pct": mtl_res.get("fext_sat_pct"),
                "td_odd_ps": mtl_res.get("td_odd_ps"),
                "mtl": {"quality": "fast", "grid": mtl_res.get("grid"),
                        "backend": mtl_res.get("backend"), "converged": mtl_res.get("converged"),
                        "warnings": mtl_res.get("warnings") or []},
            })
        if zdiff_used is not None and target_diff:
            dev = (zdiff_used - target_diff) / target_diff * 100.0
            entry["zdiff_dev_pct"] = round(dev, 1)
            if abs(dev) > tol:
                sev = "P1" if abs(dev) > tol + 10.0 else "P2"
                both = ("；解析式估算 %.1f Ω" % zdiff) if (zdiff_field is not None and zdiff is not None) else ""
                f = _finding(
                    sev, "DIFF_Z_DEVIATION", "差分阻抗估算超控制公差", "C/D",
                    ("si_mtl.py 多导体 2D 准静态场解 + Bogatin 附录 B" if zdiff_field is not None
                     else "Hammerstad-Jensen/Cohn + exp 耦合式；Bogatin 附录 B"),
                    "%s Zdiff≈%.1f Ω（%s%s），相对目标 %.0f Ω 偏差 %+.1f%%（公差 ±%.0f%%）；gap %.1f mil，w=%.1f mil%s" % (
                        row["pair"], zdiff_used, entry["zdiff_source"], both, target_diff, dev, tol,
                        gap or 0.0, w_mil,
                        "；落在 +10% 模型不确定带内，按 P2 提示，需板厂阻抗计算器/TDR 复核"
                        if sev == "P2" else "；模型不含阻焊/侧蚀，需板厂阻抗计算器或测试条确认"),
                    "按叠层重新解线宽/间距（或用板厂阻抗计算器复核）；交板厂加阻抗测试条")
                entry["findings"].append(f)
                if sev == "P1":
                    findings.append(f)
        elif target_diff:
            skipped.append({"pair": row["pair"], "reason": "无法从几何估算对间距，跳过 Zdiff 判定"})

        max_loss = pr.get("loss_max_db", pr.get("board_loss_db"))
        out, fnds = eng.rlgc_channel(
            z0_dc=z0, eeff=eeff, length_mm=length, w_mm=w_mil * MIL2MM, t_mm=t_mm,
            tan_delta=tand, rt_ns=rt_ns, bit_rate_gbps=bitrate,
            target_z0=None, max_loss_db=max_loss, mode=mode)
        entry.update({
            "td_ps": round(out["td_ps"], 1),
            "group_delay_ps": round(out["group_delay_ps"], 1),
            "nyquist_ghz": round(out["nyquist_ghz"], 3),
            "insertion_loss_db": round(out["insertion_loss_db_at_nyquist"], 2),
            "return_loss_db": round(out["return_loss_db"], 2),
            "step_10_90_ps": round(out["step_10_90_ps"], 1),
            "eye_height_ui": round(out["eye_height_est"], 3),
            "eye_open_pct": round(out["eye_open_pct"], 1),
            "max_loss_db": max_loss,
            "method": out["method"],
            "note": "线性 RLGC 一阶模型；不含过孔/连接器/封装/IBIS/均衡，眼高仅为预筛",
        })
        for f in fnds:
            cf = _conv_finding(f, pair=row["pair"])
            entry["findings"].append(cf)
            findings.append(cf)
        rows.append(entry)
    p2 = sum(1 for c in rows for f in c.get("findings", []) if f.get("severity") == "P2")
    return {"status": "ok" if rows else "not_applicable", "channels": rows,
            "skipped": skipped, "findings": findings, "p2_count": p2,
            "note": "G3-lite：线性通道预仿真；签核仍需 G3 全波/IBIS-AMI 与 G4 测试条/TDR/VNA"}


# ------------------------------------------------------------------ 总入口
def analyze_board(snap, stackup, profiles=None, net_profile=None, simulate=False,
                  rt_ns=None, clock_mhz=None, mtl=False):
    """分析整板电气时延与（可选）通道；返回可并入 pcb_signal_check 结果的 dict。"""
    stk = normalize_stackup(stackup)
    if stk is None or stk.get("format") != "eda_stackup":
        return {"status": "not_applicable",
                "reason": "未提供可识别的叠层（需 EDA getStackup JSON：layers[] 含 kind/thickness/permittivity/layerType）"}
    lines = snap.get("lines") or []
    vias = snap.get("vias") or []
    nets = net_timing(lines, vias, stk)
    rep = lane_skew_report(nets, net_profile or {}, profiles or {})
    out = {
        "status": "ok",
        "stackup_model": {
            "board_thickness_mm": stk.get("board_thickness_mm"),
            "layers": stk.get("signal_layers"),
            "warnings": stk.get("warnings") or [],
        },
        "via_model": via_delay_ps(vias[0] if vias else {}, stk),
        "layer_delays": [], "lane_groups": rep["lane_groups"], "pairs": rep["pairs"],
        "nets": {}, "findings": [], "simulation": None,
        "method": "逐段 Σ 长度×层时延 + 过孔时延；层时延由叠层 εr/h/铜厚经 Hammerstad-Jensen/Cohn 计算，2D FD 交叉核对",
    }
    # 每层代表宽度（HS 线宽出现最多者）的传输参数
    seen = set()
    wcnt = defaultdict(lambda: defaultdict(int))
    for l in lines:
        m = get_layer_model(stk, l.get("layer"))
        if m:
            wcnt[m["layer"]][round(_num(l.get("w"), 10.0), 1)] += 1
    for key, model in sorted(stk.get("signal_layers", {}).items(), key=lambda kv: _num(kv[0], 999)):
        if key in seen:
            continue
        seen.add(key)
        w = max(wcnt.get(key, {10.0: 1}).items(), key=lambda kv: kv[1])[0] if wcnt.get(key) else 10.0
        tr = layer_transmission(model, w)
        if tr:
            out["layer_delays"].append(tr)
    # 输出高速相关网的到达时间表（所有 P/N 及 lane 网，限 40 条避免 JSON 臃肿）
    interesting = set()
    for pr in rep["pairs"]:
        interesting.add(pr["p_net"]); interesting.add(pr["n_net"])
    for g in rep["lane_groups"]:
        for r in g["lanes"]:
            if r.get("net_p"): interesting.add(r["net_p"])
            if r.get("net_n"): interesting.add(r["net_n"])
        for x in (g["clock"] + "_P", g["clock"] + "_N"):
            if x in nets: interesting.add(x)
    for n in sorted(interesting)[:40]:
        out["nets"][n] = nets[n]
    # 发现：lane-to-clock 超限
    for g in rep["lane_groups"]:
        over = [r for r in g["lanes"] if r["over"]]
        if not over:
            continue
        lim_txt = ("%.0f ps = %.3f UI @ %.2f Gbps" % (g["limit_ps"], g["limit_ui"], g["bit_rate_gbps"])
                   if g.get("limit_ps") is not None and g.get("limit_ui") and g.get("bit_rate_gbps")
                   else ("%.0f ps" % g["limit_ps"] if g.get("limit_ps") is not None else "未配置"))
        fast = [r for r in g["lanes"] if not r["over"] and r["delta_vs_clk_ps"] <= 0]
        parts = "、".join("%s 晚 %.1f ps" % (r["lane"], r["delta_vs_clk_ps"]) for r in over)
        out["findings"].append(_finding(
            "P0", "LANE_CLK_SKEW", "MIPI/源同步 lane 相对时钟到达时间超限", "A/C",
            "AMD UG863 Table 1/2（lane-to-clock ≤0.075 UI）；UG583（P/N ±2 ps）；叠层场解 + 过孔时延",
            "%s: %s（限 %s）；CLK=%.1f ps，%s 通过" % (
                g["prefix"].rstrip("_"), parts, lim_txt, g["clock_ps"],
                "、".join("%s %+.1f ps" % (r["lane"], r["delta_vs_clk_ps"]) for r in fast) or "其余 lane"),
            "缩短超限 lane 的慢路径：优先减少换层过孔（每孔约 %.1f ps）与内层段（约 %.1f ps/mm）；"
            "或在不破坏阻抗前提下补偿 CLK；改后以 --simulate 复验并做 G3 仿真" % (
                out["via_model"]["total_ps"], max((x["td_ps_per_mm"] for x in out["layer_delays"]), default=6.99))))
    # 对内电气偏斜超限由 pcb_signal_check 的 DIFF_SKEW 统一出（数据见 out["pairs"]），避免重复 finding
    if simulate:
        sim = channel_simulate(snap, stk, nets, rep["pairs"], profiles or {}, net_profile or {},
                               rt_ns=rt_ns, mtl=mtl)
        out["simulation"] = sim
        out["findings"].extend(sim["findings"])
    return out


def summary_lines(tsim):
    """供 pcb_signal_check._summary 输出的文本行。"""
    L = []
    if not tsim or tsim.get("status") != "ok":
        return L
    L.append("[时序仿真·真实叠层] 板厚 %.3f mm；层时延（代表线宽）：%s" % (
        tsim["stackup_model"]["board_thickness_mm"],
        " | ".join("%s(%s,%s) %.2f ps/mm Z0≈%.1fΩ εeff=%.2f" % (
            x["layer"], x["name"], "微带" if x["mode"] == "microstrip" else "带状",
            x["td_ps_per_mm"], x["z0_ohm"], x["eeff"]) for x in tsim["layer_delays"])))
    vm = tsim["via_model"]
    L.append("  过孔: %.2f ps/孔 = 孔桶 %.2f ps (%.2f mm, εr=%.2f) + 焊盘电容 %.2f pF 加载 %.2f ps" % (
        vm["total_ps"], vm["barrel_ps"], vm["barrel_mm"], vm["er"], vm["c_pf"], vm["load_ps"]))
    for g in tsim.get("lane_groups", []):
        lim = g.get("limit_ps")
        L.append("  %s (%.2f Gbps, 限 %s UI = %s ps): CLK %.1f ps → %s" % (
            g["prefix"].rstrip("_"), g.get("bit_rate_gbps") or 0, g.get("limit_ui") or "-",
            ("%.0f" % lim) if lim else "-", g["clock_ps"],
            " | ".join("%s %+.1f ps%s" % (r["lane"], r["delta_vs_clk_ps"], " ❌" if r["over"] else " ✓")
                       for r in g["lanes"])))
        for r in g["lanes"]:
            if r["over"]:
                L.append("     ↳ %s 相对 CLK 晚 %.1f ps（≈ 等效 %.2f mm；过孔 %s 个、线长 %.2f mm）" % (
                    r["lane"], r["delta_vs_clk_ps"], abs(r["haircut_mm"]),
                    r.get("vias"), r.get("len_mm") or 0))
    for pr in tsim.get("pairs", []):
        if pr["over"]:
            L.append("  对内电气偏斜: %s %.1f ps（P %.1f / N %.1f ps，限 %.1f ps）❌ 换算旧口径≈%.1f ps" % (
                pr["pair"], pr["skew_ps"], pr["delay_p_ps"], pr["delay_n_ps"], pr["limit_ps"],
                abs(pr["p"].get("length_only_ps", 0) - pr["n"].get("length_only_ps", 0))))
    sim = tsim.get("simulation")
    if sim and sim.get("channels"):
        L.append("  通道仿真 G3-lite（%d 对）:" % len(sim["channels"]))
        for c in sim["channels"][:8]:
            L.append("    %s %.2f Gbps: Z0=%.1fΩ Zdiff≈%s 插损@%.2fGHz=%.2f dB 回损=%.1f dB 眼高≈%.2f UI" % (
                c["pair"], c.get("bit_rate_gbps") or 0, c["z0_ohm"],
                ("%.1f%s" % (c["zdiff_used_ohm"], "（场解）" if c.get("zdiff_field_ohm") is not None
                              else "（解析）")) if c.get("zdiff_used_ohm") is not None
                else (("%.1f" % c["zdiff_est_ohm"]) if c.get("zdiff_est_ohm") is not None else "n/a"),
                c["nyquist_ghz"], c["insertion_loss_db"], c["return_loss_db"], c["eye_height_ui"]))
        if sim.get("p2_count"):
            L.append("    另有 %d 项 P2 阻抗估算落在模型不确定带（见 JSON simulation.channels[].findings），需板厂阻抗计算器/TDR 复核" % sim["p2_count"])
    return L
