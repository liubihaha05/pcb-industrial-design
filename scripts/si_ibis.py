#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""si_ibis.py — IBIS 解析 + 驱动等效 + 通道瞬态（内置引擎 / ngspice / LTspice 桥接）（v1.9.0）

做什么：
  1. parse_ibis：解析 .ibs（[Pin]/[Model]/[Pullup]/[Pulldown]/[Clamp]/[Ramp]/C_comp/封装 RLC/AMI 标记）；
  2. driver_equiv：把选定模型折算为戴维南等效（Vcc、Ron 由 I-V 表在 Vcc/2 处求斜率/V÷I，上升时间由
     [Ramp] dV/dt 得 RT = Vcc/(dV/dt)，输出 C_comp 与封装 RLC）；
  3. simulate_channel：
       - 内置引擎（纯标准库）：线性斜坡源 + Ron+封装 R + C_comp/封装 C + 无损传输线（TD/Z0）+ 负载 RL||CL 的
         行波法（Bergeron）瞬态，可带每程衰减 dB；
       - ngspice 桥接：生成等价 SPICE 网表（PWL 斜坡 + Rs + C + Lpkg + T 线与 R/C 负载），子进程批处理跑
         ngspice_con，读 wrdata 波形并计算同一组指标；
       - LTspice 桥接：等价的 LTspice 网表（PWL 源 + T 无损线），`LTspice.exe -b deck.cir` 生成 deck.raw，
         内置 raw 解析器读 V(n3) 波形并计算同一组指标（LTspice 免费但闭源，只调用本机安装，不随包分发）；
  4. 输出：overshoot%、t50 延迟、10–90% 上升时间、振铃次数、稳态高电平、Vih 判定、是否超阈值。

诚实边界（务必保留）：
  - 这是「IBIS 信息的线性化戴维南等效 + 无损线瞬态」，不是 HyperLynx/IBIS 行为级（非线性的 I-V 逐点求解、
    C_comp 电压依赖、[Rising/Falling Waveform] V-T 表、IBIS-AMI 均衡）都没做；
  - [Algorithmic Model] 仅标记 has_ami=True，不能执行 AMI；
  - 因此输出用于「驱动/端接/过冲/反射的快速预判」，不能当合规眼图或签核依据。
"""
import argparse
import copy
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

try:
    from si_engines import finding as _finding
except Exception:  # pragma: no cover
    def _finding(severity, code, detail, source, action, basis="G3-lite", net=None, metrics=None):
        return {"severity": severity, "code": code, "detail": detail, "source": source,
                "action": action, "basis": basis, "net": net, "metrics": metrics or {}}


def _utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass


# ===================================================================== 单位与工具
_ENG = {"": 1.0, "t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3,
        "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
_NUM_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)([a-z]*)$", re.IGNORECASE)


def eng_value(tok):
    """IBIS 工程记数：100m / 1.2n / 2p / 1meg / 3.3 / 1.5e-9。失败返回 None。"""
    if tok is None:
        return None
    m = _NUM_RE.match(str(tok).strip())
    if not m:
        return None
    mult = _ENG.get(m.group(2).lower())
    if mult is None:
        return None
    return float(m.group(1)) * mult


def _first_value(tokens, idx=0):
    vals = []
    for t in tokens:
        v = eng_value(t)
        if v is not None:
            vals.append(v)
    return vals[idx] if len(vals) > idx else None


def _pf_value(tok):
    """IBIS 中 C_comp/C_pkg 等数值默认单位就是 pF：'2' 或 '2p' 都记 2 pF；'2n' 记 2000 pF。"""
    m = _NUM_RE.match(str(tok).strip())
    if not m:
        return None
    suf = m.group(2).lower()
    v = float(m.group(1))
    if suf in ("", "p"):
        return v
    mult = _ENG.get(suf)
    return v * mult * 1e12 if mult is not None else None


def detect_ngspice(explicit=None):
    """查找 ngspice 可执行（显式路径 > NGSPICE_BIN > PATH > 工作区 tools/ngspice）。"""
    cands = []
    if explicit:
        cands.append(explicit)
    env = os.environ.get("NGSPICE_BIN")
    if env:
        cands.append(env)
    for name in ("ngspice_con", "ngspice_con.exe", "ngspice", "ngspice.exe"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    here = os.path.dirname(os.path.abspath(__file__))
    cands.append(os.path.normpath(os.path.join(here, "..", "..", "..", "tools", "ngspice",
                                               "Spice64", "bin", "ngspice_con.exe")))
    cands += [r"C:\tools\ngspice\Spice64\bin\ngspice_con.exe", "/usr/bin/ngspice", "/usr/local/bin/ngspice"]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def detect_ltspice(explicit=None):
    """查找 LTspice 可执行（显式路径 > LTSPICE_BIN > PATH > 用户级安装目录 > 系统安装目录）。
    注意：LTspice 是 ADI 的免费闭源软件（不是开源），本包只探测并调用本机已安装的副本，不捆绑分发。"""
    cands = []
    if explicit:
        cands.append(explicit)
    env = os.environ.get("LTSPICE_BIN")
    if env:
        cands.append(env)
    for name in ("LTspice", "LTspice.exe", "LTspiceXVII", "LTspiceXVII.exe", "XVIIx64.exe", "LTspice64.exe"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    local = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    cands += [
        os.path.join(local, "Programs", "ADI", "LTspice", "LTspice.exe"),
        os.path.join(local, "Programs", "ADI", "LTspice", "LTspiceXVII.exe"),
        os.path.join(local, "Programs", "LTspice", "LTspice.exe"),
        os.path.join(local, "Programs", "LTC", "LTspiceXVII", "XVIIx64.exe"),
        r"C:\Program Files\ADI\LTspice\LTspice.exe",
        r"C:\Program Files\LTC\LTspiceXVII\XVIIx64.exe",
        r"C:\Program Files (x86)\LTC\LTspiceXVII\XVIIx64.exe",
        "/Applications/LTspice.app/Contents/MacOS/LTspice",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


# ===================================================================== IBIS 解析
def parse_ibis(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        ib = parse_ibis_text(f.read())
    ib["source_file"] = os.path.basename(path)
    return ib


def _new_model(name):
    return {
        "name": name, "model_type": None, "c_comp_pf": None,
        "vinl": None, "vinh": None, "vmeas": None, "v_range": None,
        "ramp": {"dvdt_r": None, "dvdt_f": None, "r_time_ns": None, "f_time_ns": None},
        "pullup": [], "pulldown": [], "power_clamp": [], "gnd_clamp": [],
        "has_ami": False, "waveform_tables": 0,
    }


def parse_ibis_text(text):
    lines = []
    for raw in text.splitlines():
        line = raw.split("|", 1)[0].strip()
        if line:
            lines.append(line)
    ib = {"ibis_version": None, "component": None, "manufacturer": None,
          "package": {"r_ohm": 0.0, "l_nh": 0.0, "c_pf": 0.0},
          "pins": [], "models": {}, "warnings": []}
    kw = None
    model = None
    for line in lines:
        if line.startswith("[") and "]" in line:
            end = line.index("]")
            kw = line[1:end].strip().lower()
            rest = line[end + 1:].strip()
            if kw == "ibis ver":
                ib["ibis_version"] = rest
            elif kw == "component":
                ib["component"] = rest
            elif kw == "manufacturer":
                ib["manufacturer"] = rest
            elif kw == "model":
                model = _new_model(rest)
                ib["models"][rest] = model
            elif kw == "end":
                kw = None
                model = None
            elif kw == "algorithmic model" and model is not None:
                model["has_ami"] = True
            continue
        if kw is None:
            continue
        toks = line.split()
        key = toks[0].lower()
        if kw == "package":
            v = _first_value(toks[1:])
            if v is not None:
                if key == "r_pkg":
                    ib["package"]["r_ohm"] = v
                elif key == "l_pkg":
                    ib["package"]["l_nh"] = v * 1e9
                elif key == "c_pkg":
                    v = _pf_value(toks[1]) if len(toks) > 1 else None
                    if v is not None:
                        ib["package"]["c_pf"] = v
        elif kw == "pin":
            if len(toks) >= 3:
                r = eng_value(toks[3]) if len(toks) > 3 else 0.0
                l = eng_value(toks[4]) if len(toks) > 4 else None
                c = _pf_value(toks[5]) if len(toks) > 5 else None
                ib["pins"].append({
                    "pin": toks[0], "signal": toks[1], "model": toks[2],
                    "r_ohm": r if r is not None else 0.0,
                    "l_nh": (l * 1e9) if l is not None else None,
                    "c_pf": c,
                })
        elif kw == "voltage range" and model is not None:
            vals = [eng_value(t) for t in toks]
            vals = [x for x in vals if x is not None]
            if vals:
                model["v_range"] = vals[:3]
        elif model is not None:
            if key == "model_type":
                model["model_type"] = toks[1].lower() if len(toks) > 1 else None
            elif key == "c_comp":
                v = _pf_value(toks[1]) if len(toks) > 1 else None
                if v is not None:
                    model["c_comp_pf"] = v
            elif key in ("vinl", "vinh", "vmeas"):
                v = _first_value(toks[1:])
                if v is not None:
                    model[key] = v
            elif kw == "ramp":
                if key in ("dv/dt_r", "dv/dt_f") and len(toks) > 1:
                    first = toks[1]
                    if "/" in first:
                        a, b = first.split("/", 1)
                        dvdt = eng_value(a)
                        tm = eng_value(b)
                    else:
                        dvdt, tm = eng_value(first), None
                    if key == "dv/dt_r":
                        model["ramp"]["dvdt_r"] = dvdt
                        model["ramp"]["r_time_ns"] = tm
                    else:
                        model["ramp"]["dvdt_f"] = dvdt
                        model["ramp"]["f_time_ns"] = tm
            elif kw in ("pullup", "pulldown", "power clamp", "gnd clamp"):
                if len(toks) >= 2:
                    v, i = eng_value(toks[0]), eng_value(toks[1])
                    if v is not None and i is not None:
                        model[{"power clamp": "power_clamp", "gnd clamp": "gnd_clamp"}.get(kw, kw)].append([v, i])
            elif kw in ("rising waveform", "falling waveform"):
                if eng_value(toks[0]) is not None and len(toks) >= 2:
                    model["waveform_tables"] += 1
            # 其余（model spec、temperature range、test data 等）忽略
    if not ib["models"]:
        raise ValueError("IBIS 未解析到 [Model] 段")
    return ib


def _get_model(ib, name=None):
    models = ib["models"]
    if name:
        if name in models:
            return models[name]
        for k, m in models.items():
            if k.upper() == str(name).upper():
                return m
        raise KeyError("未找到模型 %s" % name)
    # 自动挑选：优先 output/io/3-state 且有驱动数据
    best = None
    for m in models.values():
        mt = (m.get("model_type") or "").lower()
        if mt in ("output", "io", "3-state", "3_state"):
            if m["pullup"] or m["pulldown"] or m["ramp"]["dvdt_r"] is not None:
                return m
            best = best or m
    if best:
        return best
    for m in models.values():
        if m["pullup"] or m["pulldown"] or m["ramp"]["dvdt_r"] is not None:
            return m
    return next(iter(models.values()))


def _ron_from_table(table, v_at, vcc):
    """在 I-V 表中取最接近 v_at 的点估计电阻：R = |v / i|。"""
    best = None
    for v, i in table:
        if abs(i) < 1e-9:
            continue
        d = abs(v - v_at)
        if best is None or d < best[0]:
            best = (d, abs(v / i))
    return best[1] if best else None


def driver_equiv(ib, model_name=None, pin=None, vcc=None):
    """IBIS 模型 → 戴维南等效参数（Ron、RT、C_comp、封装 RLC、Vcc 与判决阈值）。"""
    pin_rec = None
    if pin:
        for p in ib.get("pins", []):
            if p["pin"] == str(pin) or p["signal"] == str(pin):
                pin_rec = p
                break
        if pin_rec is not None and model_name is None:
            model_name = pin_rec["model"]
    model = _get_model(ib, model_name)
    vcc = float(vcc) if vcc else None
    if vcc is None and model.get("v_range"):
        vcc = float(model["v_range"][0])
    if vcc is None:
        vcc = 3.3
    ron = None
    ron_src = "default"
    if model["pulldown"]:
        r = _ron_from_table(model["pulldown"], 0.5 * vcc, vcc)
        if r is not None and 2.0 <= r <= 500.0:
            ron, ron_src = r, "pulldown@Vcc/2"
    if ron is None and model["pullup"]:
        r = _ron_from_table(model["pullup"], 0.5 * vcc, vcc)
        if r is not None and 2.0 <= r <= 500.0:
            ron, ron_src = r, "pullup@Vcc/2"
    if ron is None:
        ron, ron_src = 25.0, "default(25Ω；I-V 表缺失或无效)"
    rt_ps = None
    rt_src = "default"
    ramp = model.get("ramp") or {}
    if ramp.get("dvdt_r"):
        rt_ps = vcc / abs(ramp["dvdt_r"]) * 1000.0
        rt_src = "Ramp dV/dt_r"
    elif ramp.get("r_time_ns"):
        rt_ps = ramp["r_time_ns"] * 1000.0
        rt_src = "Ramp t_r"
    elif ramp.get("dvdt_f"):
        rt_ps = vcc / abs(ramp["dvdt_f"]) * 1000.0
        rt_src = "Ramp dV/dt_f(降级)"
    if rt_ps is None or rt_ps <= 0:
        rt_ps, rt_src = 200.0, "default(200 ps；Ramp 缺失)"
    r_pkg = ib["package"].get("r_ohm", 0.0) or 0.0
    l_pkg = ib["package"].get("l_nh", 0.0) or 0.0
    c_pkg = ib["package"].get("c_pf", 0.0) or 0.0
    if pin_rec:
        r_pkg = pin_rec.get("r_ohm") or r_pkg
        if pin_rec.get("l_nh") is not None:
            l_pkg = pin_rec["l_nh"]
        if pin_rec.get("c_pf") is not None:
            c_pkg = pin_rec["c_pf"]
    c_comp = model.get("c_comp_pf")
    c_comp = 0.0 if c_comp is None else float(c_comp)
    vinl = model.get("vinl")
    vinh = model.get("vinh")
    vinl_src = "Model Vinl"
    vinh_src = "Model Vinh"
    if vinl is None:
        vinl, vinl_src = 0.3 * vcc, "default 0.3*Vcc"
    if vinh is None:
        vinh, vinh_src = 0.7 * vcc, "default 0.7*Vcc"
    return {
        "model": model["name"], "model_type": model.get("model_type"),
        "pin": pin_rec["pin"] if pin_rec else None, "vcc": vcc,
        "v_low": 0.0, "v_high": vcc,
        "ron_ohm": round(ron, 2), "ron_source": ron_src,
        "rt_ps": round(rt_ps, 1), "rt_source": rt_src,
        "c_comp_pf": c_comp, "r_pkg_ohm": r_pkg, "l_pkg_nh": l_pkg, "c_pkg_pf": c_pkg,
        "vinl": vinl, "vinh": vinh, "vinl_source": vinl_src, "vinh_source": vinh_src,
        "has_ami": bool(model.get("has_ami")), "waveform_tables": model.get("waveform_tables", 0),
        "model_notes": [],
    }


# ===================================================================== 波形指标
def _wave_metrics(t_ps, v, eq, v_dc=None):
    """波形指标。过冲/阈值以直流稳态 v_dc = Vcc·RL/(RL+Rs) 为基准（避免欠阻尼时尾部均值受振铃影响）。"""
    n = len(v)
    if n < 5:
        raise ValueError("波形样本过少")
    tail = v[max(0, int(n * 0.9)):]
    v_tail = sum(tail) / len(tail)
    v_dc = v_dc if (v_dc and v_dc > 0) else v_tail
    v_max, v_min = max(v), min(v)
    overshoot = max(0.0, (v_max - v_dc) / max(v_dc, 1e-9) * 100.0)

    def _cross(level):
        for k in range(1, n):
            if v[k - 1] < level <= v[k]:
                dv = v[k] - v[k - 1]
                frac = (level - v[k - 1]) / dv if dv > 1e-15 else 0.0
                return t_ps[k - 1] + frac * (t_ps[k] - t_ps[k - 1])
        return None

    t50 = _cross(0.5 * v_dc)
    t10 = _cross(0.1 * v_dc)
    t90 = _cross(0.9 * v_dc)
    rise_ps = (t90 - t10) if (t10 is not None and t90 is not None and t90 > t10) else None
    # 过冲后回落的最低点 → 下冲（相对直流稳态）
    k_pk = max(range(n), key=lambda k: v[k])
    post_min = min(v[k_pk:]) if k_pk < n - 1 else v_min
    undershoot = max(0.0, (v_dc - post_min) / max(v_dc, 1e-9) * 100.0)
    # 振铃：越过 t90 后，围绕 ±2%·v_dc 带的翻转次数
    ring = 0
    k0 = next((k for k in range(n) if v[k] >= 0.9 * v_dc), n)
    side = 0
    band = 0.02 * v_dc
    for k in range(k0, n):
        if v[k] > v_dc + band:
            if side == -1:
                ring += 1
            side = 1
        elif v[k] < v_dc - band:
            if side == 1:
                ring += 1
            side = -1
    return {
        "v_dc_v": round(v_dc, 3), "v_tail_v": round(v_tail, 3),
        "v_max_v": round(v_max, 3), "v_min_v": round(v_min, 3),
        "overshoot_pct": round(overshoot, 1), "undershoot_pct": round(undershoot, 1),
        "t50_ps": round(t50, 1) if t50 is not None else None,
        "rise_10_90_ps": round(rise_ps, 1) if rise_ps is not None else None,
        "ring_count": ring,
        "meets_vinh": (v_dc >= eq["vinh"]),
        "meets_vinl_low": (v_min <= eq["vinl"] + 0.1 * (eq["vinh"] - eq["vinl"])),
    }


# ===================================================================== 内置瞬态（行波法）
def _simulate_internal(eq, z0, td_ps, r_load_ohm, c_load_pf, attenuation_db=0.0, t_stop_ps=None):
    vcc = eq["vcc"]
    rt = eq["rt_ps"]
    rs = eq["ron_ohm"] + eq.get("r_pkg_ohm", 0.0)
    cs = (eq.get("c_comp_pf", 0.0) + eq.get("c_pkg_pf", 0.0)) * 1e-12
    cl = max(0.0, c_load_pf) * 1e-12
    rl = max(1e-3, r_load_ohm)
    n_seg = max(2, int(math.ceil(max(8.0, 16.0 * td_ps / max(rt, 1.0)))))
    dt = td_ps / n_seg
    if t_stop_ps is None:
        t_stop_ps = 3.0 * td_ps + max(6.0 * rt, 50.0)
    steps = int(math.ceil(t_stop_ps / dt)) + 1
    k_att = 10.0 ** (-max(0.0, attenuation_db) / 20.0)
    buf_to_load = [0.0] * n_seg
    buf_to_src = [0.0] * n_seg
    v_src = 0.0
    v_load = 0.0
    t_arr, vl_arr, vs_arr = [], [], []
    dt_s = dt * 1e-12  # 内部方程用秒；dt_ps 只用于时间轴
    # 源端隐式系数：C dV/dt + V(1/Rs+1/Z0) = Vs/Rs + 2a/Z0
    g_s = 1.0 / rs + 1.0 / z0 + cs / dt_s
    g_l = (1.0 / z0 + 1.0 / rl + cl / dt_s)
    for n in range(steps):
        t = n * dt
        k = n % n_seg
        a_src = buf_to_src[k]
        a_load = buf_to_load[k] * k_att
        vs_now = vcc * min(1.0, t / rt) if rt > 0 else vcc
        rhs_s = vs_now / rs + 2.0 * a_src / z0 + (cs / dt_s) * v_src
        v_src = rhs_s / g_s
        b_src = v_src - a_src
        rhs_l = 2.0 * a_load / z0 + (cl / dt_s) * v_load
        v_load = rhs_l / g_l if g_l > 0 else 0.0
        b_load = v_load - a_load
        buf_to_load[k] = b_src
        buf_to_src[k] = b_load * k_att
        t_arr.append(t)
        vl_arr.append(v_load)
        vs_arr.append(v_src)
    v_dc = vcc * rl / (rl + rs)
    m = _wave_metrics(t_arr, vl_arr, eq, v_dc)
    m.update({"engine": "internal", "steps": steps, "dt_ps": round(dt, 2)})
    return m, (t_arr, vl_arr)


# ===================================================================== ngspice 桥接
def _ngspice_deck(eq, z0, td_ps, r_load_ohm, c_load_pf, t_stop_ps, dt_ps):
    vcc = eq["vcc"]
    rt = eq["rt_ps"]
    rs = eq["ron_ohm"] + eq.get("r_pkg_ohm", 0.0)
    cs_pf = eq.get("c_comp_pf", 0.0) + eq.get("c_pkg_pf", 0.0)
    l_nh = eq.get("l_pkg_nh", 0.0)
    n1, n2, n3 = "n1", "n2", "n3"
    lines = ["* si_ibis generated deck: IBIS-equivalent Thevenin + lossless T-line",
             "Vcc_src vcc 0 DC %.6g" % vcc,
             "Vdrv vin 0 PWL(0 0 %.6gn %.6g %.6gn %.6g)" % (
                 rt / 1000.0, vcc, max(t_stop_ps, rt) / 1000.0, vcc),
             "Rs vin %s %.6g" % (n1, rs),
             "Cdrv %s 0 %.6gp" % (n1, max(cs_pf, 1e-4)),
             ("Lpkg %s %s %.6gn" % (n1, n2, l_nh)) if l_nh > 0 else ("Rlink %s %s 1e-6" % (n1, n2)),
             "T1 %s 0 %s 0 Z0=%.6g TD=%.9gn" % (n2, n3, z0, td_ps / 1000.0),
             "Rload %s 0 %.6g" % (n3, max(r_load_ohm, 1e-3)),
             ("Cload %s 0 %.6gp" % (n3, c_load_pf)) if c_load_pf > 0 else "",
             ".control",
             "set wr_singlescale",
             "tran %.6gn %.6gn" % (dt_ps / 1000.0, t_stop_ps / 1000.0),
             "wrdata out.txt v(%s) v(%s)" % (n3, n2),
             "quit",
             ".endc",
             ".end"]
    return "\n".join([ln for ln in lines if ln]) + "\n"


def _simulate_ngspice(ngspice_bin, eq, z0, td_ps, r_load_ohm, c_load_pf, t_stop_ps, dt_ps, workdir=None):
    base = workdir or os.environ.get("SI_IBIS_WORKDIR") or None
    wd = tempfile.mkdtemp(prefix="si_ibis_", dir=base)
    cir = os.path.join(wd, "deck.cir")
    with open(cir, "w", encoding="utf-8") as f:
        f.write(_ngspice_deck(eq, z0, td_ps, r_load_ohm, c_load_pf, t_stop_ps, dt_ps))
    env = dict(os.environ)
    env["TEMP"] = wd
    env["TMP"] = wd
    try:
        r = subprocess.run([ngspice_bin, "-b", cir], cwd=wd, env=env,
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise RuntimeError("ngspice 超时（>120s）")
    out = os.path.join(wd, "out.txt")
    if r.returncode != 0 or not os.path.isfile(out):
        tail = ((r.stdout or "") + "\n" + (r.stderr or ""))[-400:]
        raise RuntimeError("ngspice 运行失败 rc=%s: %s" % (r.returncode, tail.strip()))
    t_ps, v = [], []
    with open(out, encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.split()
            if len(parts) < 2:
                continue
            try:
                t_ps.append(float(parts[0]) * 1e12)
                v.append(float(parts[1]))
            except ValueError:
                continue
    if len(v) < 5:
        raise RuntimeError("ngspice wrdata 输出为空或格式异常")
    rs = eq["ron_ohm"] + eq.get("r_pkg_ohm", 0.0)
    v_dc = eq["vcc"] * max(r_load_ohm, 1e-3) / (max(r_load_ohm, 1e-3) + rs)
    m = _wave_metrics(t_ps, v, eq, v_dc)
    m.update({"engine": "ngspice", "ngspice_bin": ngspice_bin, "points": len(v),
              "workdir": wd})
    return m, (t_ps, v)


# ===================================================================== LTspice 桥接
def _ltspice_deck(eq, z0, td_ps, r_load_ohm, c_load_pf, t_stop_ps, dt_ps):
    """生成 LTspice 批处理网表（-b）：与 ngspice deck 等价的 PWL 源 + Rs + C + Lpkg + T 线 + RL/CL。"""
    vcc = eq["vcc"]
    rt = eq["rt_ps"]
    rs = eq["ron_ohm"] + eq.get("r_pkg_ohm", 0.0)
    cs_pf = eq.get("c_comp_pf", 0.0) + eq.get("c_pkg_pf", 0.0)
    l_nh = eq.get("l_pkg_nh", 0.0)
    t_stop_ns = max(t_stop_ps, rt) / 1000.0
    lines = [
        "* si_ibis generated deck (LTspice): IBIS-equivalent Thevenin + lossless T-line",
        "Vcc_src vcc 0 DC %.6g" % vcc,
        "Vdrv vin 0 PWL(0 0 %.6gn %.6g %.6gn %.6g)" % (rt / 1000.0, vcc, t_stop_ns, vcc),
        "Rs vin n1 %.6g" % rs,
        "Cdrv n1 0 %.6gp" % max(cs_pf, 1e-4),
        ("Lpkg n1 n2 %.6gn" % l_nh) if l_nh > 0 else "Rlink n1 n2 1e-6",
        "T1 n2 0 n3 0 Z0=%.6g TD=%.9gn" % (z0, td_ps / 1000.0),
        "Rload n3 0 %.6g" % max(r_load_ohm, 1e-3),
        ("Cload n3 0 %.6gp" % c_load_pf) if c_load_pf > 0 else "",
        ".tran 0 %.9gn 0 %.9gn" % (t_stop_ps / 1000.0, dt_ps / 1000.0),
        ".options plotwinsize=0",
        ".end",
    ]
    return "\n".join([ln for ln in lines if ln]) + "\n"


def _parse_ltspice_raw(path):
    """读 LTspice real 瞬态 .raw（UTF-16LE 或 ASCII 头 + Binary 段）。

    记录布局按文件长度自动判别：时间 float64 + 其余 float32（LTspice 26 实测）/ 全部 float64 / 全部 float32。
    返回 (t_ps, {小写变量名: [值...]})；ASCII .raw 或复数（AC）不支持。
    """
    with open(path, "rb") as f:
        raw = f.read()
    found = None
    for enc in ("utf-16-le", "ascii"):
        m = "Binary:".encode(enc)
        i = raw.find(m)
        if i >= 0:
            hdr = raw[:i].decode(enc, errors="replace")
            j = i + len(m)
            if enc == "utf-16-le":
                if raw[j:j + 4] == b"\r\x00\n\x00":
                    j += 4
                elif raw[j:j + 2] == b"\n\x00":
                    j += 2
            else:
                while j < len(raw) and raw[j] in (10, 13):
                    j += 1
            found = (hdr, raw[j:])
            break
    if found is None:
        raise RuntimeError("LTspice raw 不是受支持的 Binary 格式（ASCII .raw 请去掉 -ascii 重跑）")
    hdr, data = found
    nvars = npoints = None
    flags = ""
    names = []
    in_vars = False
    for ln in hdr.splitlines():
        s = ln.strip("\x00\r\n \t")
        low = s.lower()
        if low.startswith("flags:"):
            flags = s.split(":", 1)[1].strip().lower()
        elif low.startswith("no. variables:"):
            nvars = int(s.split(":", 1)[1].strip())
        elif low.startswith("no. points:"):
            npoints = int(s.split(":", 1)[1].strip())
        elif low.startswith("variables:"):
            in_vars = True
        elif in_vars and s:
            parts = s.split()
            if len(parts) >= 2 and parts[0].isdigit():
                names.append(parts[1])
    if not nvars or not npoints or len(names) < nvars:
        raise RuntimeError("LTspice raw 头不完整（nvars=%s npoints=%s names=%d）" % (nvars, npoints, len(names)))
    if "complex" in flags:
        raise RuntimeError("LTspice raw 为复数数据（AC 分析），仅支持 real 瞬态")
    names = names[:nvars]
    if len(data) == npoints * (8 + (nvars - 1) * 4):
        fmt = "<d%df" % (nvars - 1)
    elif len(data) == npoints * nvars * 8:
        fmt = "<%dd" % nvars
    elif len(data) == npoints * nvars * 4:
        fmt = "<%df" % nvars
    else:
        raise RuntimeError("LTspice raw 数据长度与头不符（%d 字节，%d 点 × %d 变量）" % (len(data), npoints, nvars))
    st = struct.Struct(fmt)
    cols = {nm.lower(): [] for nm in names}
    t_ps = []
    for k in range(npoints):
        vals = st.unpack_from(data, k * st.size)
        t_ps.append(vals[0] * 1e12)
        for idx in range(1, nvars):
            cols[names[idx].lower()].append(vals[idx])
    return t_ps, cols


def _simulate_ltspice(ltspice_bin, eq, z0, td_ps, r_load_ohm, c_load_pf, t_stop_ps, dt_ps, workdir=None):
    base = workdir or os.environ.get("SI_IBIS_WORKDIR") or None
    wd = tempfile.mkdtemp(prefix="si_ibis_lt_", dir=base)
    cir = os.path.join(wd, "deck.cir")
    with open(cir, "w", encoding="utf-8") as f:
        f.write(_ltspice_deck(eq, z0, td_ps, r_load_ohm, c_load_pf, t_stop_ps, dt_ps))
    env = dict(os.environ)
    env["TEMP"] = wd
    env["TMP"] = wd
    try:
        r = subprocess.run([ltspice_bin, "-b", "deck.cir"], cwd=wd, env=env,
                           capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise RuntimeError("LTspice 超时（>180s；首次启动初始化或被拦截）")
    raw_path = os.path.join(wd, "deck.raw")
    if not os.path.isfile(raw_path):
        tail = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()[-300:]
        log_path = os.path.join(wd, "deck.log")
        if os.path.isfile(log_path):
            try:
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    tail = (tail + " | " + f.read()[-300:]).strip(" |")
            except OSError:
                pass
        raise RuntimeError("LTspice 运行失败 rc=%s（未生成 deck.raw）: %s" % (r.returncode, tail))
    t_ps, cols = _parse_ltspice_raw(raw_path)
    v = cols.get("v(n3)") or []
    if len(v) < 5:
        raise RuntimeError("LTspice raw 中缺少 V(n3) 波形（变量：%s）" % ", ".join(sorted(cols))[:160])
    rs = eq["ron_ohm"] + eq.get("r_pkg_ohm", 0.0)
    v_dc = eq["vcc"] * max(r_load_ohm, 1e-3) / (max(r_load_ohm, 1e-3) + rs)
    m = _wave_metrics(t_ps, v, eq, v_dc)
    m.update({"engine": "ltspice", "ltspice_bin": ltspice_bin, "points": len(v), "workdir": wd})
    return m, (t_ps, v)


# ===================================================================== 顶层入口
def simulate_channel(ibis_path, model=None, pin=None, z0=50.0, td_ps=500.0, vcc=None,
                     r_load_ohm=1e6, c_load_pf=2.0, attenuation_db=0.0,
                     engine="auto", ngspice_bin=None, t_stop_ps=None, dt_ps=None,
                     workdir=None, ltspice_bin=None):
    """IBIS 驱动 → 传输线 → 负载：返回等效参数、波形指标与 findings。
    engine=auto：ngspice 可用选 ngspice，否则 LTspice 可用选 ltspice，否则内置行波法。"""
    if z0 <= 0 or td_ps <= 0 or r_load_ohm <= 0 or c_load_pf < 0:
        raise ValueError("z0 / td_ps / r_load_ohm 必须为正，c_load_pf >= 0")
    ib = parse_ibis(ibis_path)
    eq = driver_equiv(ib, model_name=model, pin=pin, vcc=vcc)
    if t_stop_ps is None:
        t_stop_ps = 3.0 * td_ps + max(6.0 * eq["rt_ps"], 50.0)
    if dt_ps is None:
        dt_ps = max(0.05, min(td_ps / 16.0, eq["rt_ps"] / 20.0, t_stop_ps / 3000.0))
    ng = detect_ngspice(ngspice_bin)
    lt = detect_ltspice(ltspice_bin)
    use_engine = engine
    if engine == "auto":
        use_engine = "ngspice" if ng else ("ltspice" if lt else "internal")
    if use_engine == "ngspice":
        if not ng:
            raise ValueError("未找到 ngspice（可设 NGSPICE_BIN 或 --ngspice-bin）")
        metrics, wave = _simulate_ngspice(ng, eq, z0, td_ps, r_load_ohm, c_load_pf,
                                          t_stop_ps, dt_ps, workdir=workdir)
    elif use_engine == "ltspice":
        if not lt:
            raise ValueError("未找到 LTspice（可设 LTSPICE_BIN 或 --ltspice-bin）")
        metrics, wave = _simulate_ltspice(lt, eq, z0, td_ps, r_load_ohm, c_load_pf,
                                          t_stop_ps, dt_ps, workdir=workdir)
    elif use_engine == "internal":
        metrics, wave = _simulate_internal(eq, z0, td_ps, r_load_ohm, c_load_pf,
                                           attenuation_db, t_stop_ps)
    else:
        raise ValueError("engine 只能为 auto / internal / ngspice / ltspice")
    out = {
        "status": "ok", "source_file": ib.get("source_file"),
        "ibis_version": ib.get("ibis_version"), "component": ib.get("component"),
        "engine": metrics.get("engine"), "engine_requested": engine,
        "ngspice_available": ng, "ltspice_available": lt, "equivalent": eq,
        "channel": {"z0_ohm": z0, "td_ps": td_ps, "length_unmodeled": True,
                    "r_load_ohm": r_load_ohm, "c_load_pf": c_load_pf,
                    "attenuation_db": attenuation_db if use_engine == "internal" else 0.0},
        "metrics": metrics,
        "limitations": [
            "IBIS 线性化戴维南等效：Ron 由 I-V 表 Vcc/2 处估算，RT 由 [Ramp] 得；非逐点非线性求解",
            "未用 [Rising/Falling Waveform] V-T 表、C_comp 电压依赖、封装 L 仅 ngspice/ltspice 含、未跑 IBIS-AMI",
            "传输线为无损线（internal 可用 attenuation_db 近似衰减；ngspice/ltspice 不含损耗）",
            "结果用于过冲/反射/端接预判，不是合规眼图或签核",
        ],
    }
    findings = []
    if metrics["overshoot_pct"] > 20.0:
        findings.append(_finding(
            "P2", "IBIS_OVERSHOOT",
            "IBIS 等效瞬态过冲 %.1f%%（>20%%），Vmax=%.2f V（稳态 %.2f V）" % (
                metrics["overshoot_pct"], metrics["v_max_v"], metrics["v_dc_v"]),
            "si_ibis.simulate_channel(%s)" % metrics.get("engine"),
            "加串联端接/调整 Ron/减小封装或负载电容；用完整 IBIS 行为级或 HyperLynx 复核",
            "IBIS 线性化等效（G3-lite）", net=model))
    if metrics["ring_count"] >= 3:
        findings.append(_finding(
            "P2", "IBIS_RINGING",
            "IBIS 等效瞬态振铃 %d 次（>2%% 稳态带），td=%.0f ps" % (metrics["ring_count"], td_ps),
            "si_ibis.simulate_channel(%s)" % metrics.get("engine"),
            "核对端接与阻抗匹配、缩短支线", "IBIS 线性化等效（G3-lite）", net=model))
    if not metrics["meets_vinh"]:
        findings.append(_finding(
            "P1", "IBIS_VIH_FAIL",
            "负载直流高电平 %.2f V < Vih %.2f V（阈值来源：%s；Vcc=%.2f，Rs=%.2fΩ，RL=%.3gΩ）" % (
                metrics["v_dc_v"], eq["vinh"], eq["vinh_source"], eq["vcc"],
                eq["ron_ohm"] + eq.get("r_pkg_ohm", 0.0), r_load_ohm),
            "si_ibis.simulate_channel(%s)" % metrics.get("engine"),
            "检查端接分压/直流损耗/驱动能力；用 IBIS 行为级复核",
            "IBIS 等效（G3-lite）", net=model))
    out["findings"] = findings
    return out, wave


# ===================================================================== CLI
def _summary(cmd, out):
    L = ["=== SI IBIS: %s ===" % cmd]
    if cmd == "parse":
        L.append("file: %s | IBIS %s | component=%s | pins=%d | models=%d" % (
            out.get("source_file"), out.get("ibis_version"), out.get("component"),
            len(out.get("pins", [])), len(out.get("models", {}))))
        for name, m in out.get("models", {}).items():
            L.append("  model %-24s type=%-8s C_comp=%s pF ramp_r=%s/%s ns  IV(pu/pd)=%d/%d AMI=%s" % (
                name, m.get("model_type"), m.get("c_comp_pf"), m.get("ramp", {}).get("dvdt_r"),
                m.get("ramp", {}).get("r_time_ns"), len(m.get("pullup", [])),
                len(m.get("pulldown", [])), m.get("has_ami")))
        return "\n".join(L)
    if cmd == "sim":
        eq = out["equivalent"]
        mt = out["metrics"]
        L.append("engine=%s (requested=%s, ngspice=%s, ltspice=%s) model=%s pin=%s" % (
            out["engine"], out["engine_requested"], bool(out["ngspice_available"]),
            bool(out.get("ltspice_available")), eq["model"], eq["pin"]))
        L.append("equiv: Vcc=%.2f V Ron=%.1f Ω(%s) RT=%.1f ps(%s) C_comp=%.1f pF R_pkg=%.2f Ω L_pkg=%.2f nH C_pkg=%.2f pF" % (
            eq["vcc"], eq["ron_ohm"], eq["ron_source"], eq["rt_ps"], eq["rt_source"],
            eq["c_comp_pf"], eq["r_pkg_ohm"], eq["l_pkg_nh"], eq["c_pkg_pf"]))
        L.append("channel: Z0=%.1f Ω TD=%.1f ps RL=%.3g Ω CL=%.2f pF" % (
            out["channel"]["z0_ohm"], out["channel"]["td_ps"], out["channel"]["r_load_ohm"],
            out["channel"]["c_load_pf"]))
        L.append("wave: Vdc=%.3f V Vmax=%.3f V Vmin=%.3f V overshoot=%.1f%% undershoot=%.1f%% (tail=%.3f V)" % (
            mt["v_dc_v"], mt["v_max_v"], mt["v_min_v"], mt["overshoot_pct"], mt["undershoot_pct"], mt["v_tail_v"]))
        L.append("timing: t50=%s ps rise10-90=%s ps ring=%d meets_Vih=%s" % (
            mt["t50_ps"], mt["rise_10_90_ps"], mt["ring_count"], mt["meets_vinh"]))
        for f in out.get("findings", []):
            L.append("  [%s] %s: %s" % (f["severity"], f["code"], f["detail"]))
        L.append("limitations: " + "；".join(out.get("limitations", [])[:2]))
        return "\n".join(L)
    if cmd == "detect":
        L.append("ngspice: %s" % (out.get("ngspice_bin") or "未找到（可用 NGSPICE_BIN 指定）"))
        L.append("ltspice: %s" % (out.get("ltspice_bin") or "未找到（可用 LTSPICE_BIN 指定；免费闭源，需自行安装）"))
        return "\n".join(L)
    return "\n".join(L)


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="IBIS 解析 + 驱动等效 + 通道瞬态（内置 / ngspice / LTspice 桥接）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect", help="探测 ngspice / LTspice")
    p = sub.add_parser("parse", help="解析 .ibs 并概览")
    p.add_argument("ibs")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("sim", help="IBIS 驱动 → 传输线 → 负载瞬态")
    p.add_argument("ibs")
    p.add_argument("--model", default=None)
    p.add_argument("--pin", default=None)
    p.add_argument("--z0", type=float, default=50.0)
    p.add_argument("--td-ps", type=float, default=500.0)
    p.add_argument("--vcc", type=float, default=None)
    p.add_argument("--r-load-ohm", type=float, default=1e6)
    p.add_argument("--c-load-pf", type=float, default=2.0)
    p.add_argument("--attenuation-db", type=float, default=0.0)
    p.add_argument("--engine", choices=["auto", "internal", "ngspice", "ltspice"], default="auto")
    p.add_argument("--ngspice-bin", default=None)
    p.add_argument("--ltspice-bin", default=None)
    p.add_argument("--t-stop-ps", type=float, default=None)
    p.add_argument("--dt-ps", type=float, default=None)
    p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        if a.cmd == "detect":
            out = {"command": "detect", "ngspice_bin": detect_ngspice(), "ltspice_bin": detect_ltspice()}
        elif a.cmd == "parse":
            out = parse_ibis(a.ibs)
            out["command"] = "parse"
            if a.json:
                print(json.dumps(out, ensure_ascii=False, indent=1)[:200000])
                return 0
        else:
            out, _wave = simulate_channel(
                a.ibs, model=a.model, pin=a.pin, z0=a.z0, td_ps=a.td_ps, vcc=a.vcc,
                r_load_ohm=a.r_load_ohm, c_load_pf=a.c_load_pf, attenuation_db=a.attenuation_db,
                engine=a.engine, ngspice_bin=a.ngspice_bin, t_stop_ps=a.t_stop_ps, dt_ps=a.dt_ps,
                ltspice_bin=a.ltspice_bin)
            out["command"] = "sim"
            if a.json:
                print(json.dumps(out, ensure_ascii=False, indent=1)[:200000])
                return 0
    except (OSError, ValueError, KeyError, RuntimeError) as e:
        print("输入错误:", e, file=sys.stderr)
        return 1
    print(_summary(a.cmd, out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
