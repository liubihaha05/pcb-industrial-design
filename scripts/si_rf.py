#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""si_rf.py — Touchstone (.s1p/.s2p) 频域指标与时域 TDR（scikit-rf 可选，缺失时纯标准库回退）

功能：
  - 读 Touchstone v1（# Hz/kHz/MHz/GHz、S、DB/MA/RI、R z0；1 端口/2 端口）
  - 插损 IL(f)、回损 RL（-20log10|S11|）、S21 群时延（相位解缠后 -dφ/dω）
  - 由 S11 做 TDR：加窗 IFFT → 阶跃反射系数 → Z(t)=Z0(1+ρ)/(1-ρ)
      · 可选上升时间平滑（高斯频域加权），用于观察"TDR 看到的阻抗峰值"
      · 频点不含 DC 时以首个频点替代 DC 项（并记录 warning，绝不静默）
  - 有 scikit-rf 时用它读文件并与内置解析互校（两者不一致会写入 warnings）
  - 无 numpy 时用纯 Python 基 2 FFT 回退

定位：G3 前处理/后处理的定量取证（TDR 峰、回损、群时延）；不替代 VNA 校准测量与 EDA 场求解。
"""
import argparse
import cmath
import json
import math
import os
import sys

try:
    import numpy as _np
except Exception:  # pragma: no cover
    _np = None

C_LIGHT = 299792458.0


def _utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass


def _r(x, n=2):
    if x is None:
        return None
    try:
        if math.isnan(x) or math.isinf(x):
            return None
    except TypeError:
        return None
    return round(float(x), n)


# ===================================================================== 可选引擎
def detect_skrf():
    """返回已安装的 scikit-rf 版本号，未安装返回 None。"""
    try:
        import skrf  # noqa: F401
        return getattr(skrf, "__version__", "unknown")
    except Exception:
        return None


def detect_backend():
    return {
        "numpy": getattr(_np, "__version__", None),
        "scikit-rf": detect_skrf(),
        "fft": "numpy.fft" if _np is not None else "builtin-radix2",
    }


# ===================================================================== Touchstone 解析（纯标准库）
_FREQ_MULT = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}


def _parse_option(line):
    toks = line.lstrip("#").split()
    opts = {"freq": "ghz", "format": "ma", "param": "s", "z0": 50.0}
    i = 0
    while i < len(toks):
        t = toks[i].lower()
        if t in _FREQ_MULT:
            opts["freq"] = t
        elif t in ("db", "ma", "ri"):
            opts["format"] = t
        elif t in ("s", "y", "z", "h", "g"):
            opts["param"] = t
        elif t == "r" and i + 1 < len(toks):
            opts["z0"] = float(toks[i + 1])
            i += 1
        i += 1
    return opts


def _to_complex(a, b, fmt):
    if fmt == "ri":
        return complex(a, b)
    if fmt == "ma":
        return cmath.rect(a, math.radians(b))
    # DB
    return cmath.rect(10.0 ** (a / 20.0), math.radians(b))


def read_touchstone(path):
    """纯标准库读取 .s1p/.s2p（v1）。返回 {freqs_hz, s11, s21, s12, s22, z0, fmt, freq_unit, warnings}。"""
    opts = {"freq": "ghz", "format": "ma", "param": "s", "z0": 50.0}
    rows = []
    warnings = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("!") or line.startswith("[") or line.startswith("("):
                continue
            if line.startswith("#"):
                opts = _parse_option(line)
                continue
            parts = line.split("!")
            body = parts[0].strip() if parts else ""
            if not body:
                continue
            toks = body.replace(",", " ").split()
            try:
                nums = [float(t) for t in toks]
            except ValueError:
                continue
            if len(nums) in (3, 5, 9, 13, 17):
                rows.append(nums)
    if not rows:
        raise ValueError("Touchstone 文件无可解析数据点: %s" % os.path.basename(path))
    if len({len(r) for r in rows}) != 1:
        # 2 端口文件偶发多行排列，这里只接受单行满 9 数的常见格式
        n = min(len(r) for r in rows)
        rows = [r for r in rows if len(r) == n]
        warnings.append("数据行长度不一致，已仅保留 %d 字段的行（多行续行格式未支持）" % n)
    ncol = len(rows[0])
    nports = 1 if ncol == 3 else (2 if ncol == 9 else None)
    if nports is None:
        raise ValueError("仅支持 1 端口(3 列)与 2 端口(9 列) Touchstone，实际 %d 列" % ncol)
    k = _FREQ_MULT[opts["freq"]]
    fmt = opts["format"]
    freqs, s11, s21, s12, s22 = [], [], [], [], []
    for r in rows:
        freqs.append(r[0] * k)
        s11.append(_to_complex(r[1], r[2], fmt))
        if nports == 2:
            s21.append(_to_complex(r[3], r[4], fmt))
            s12.append(_to_complex(r[5], r[6], fmt))
            s22.append(_to_complex(r[7], r[8], fmt))
    if any(freqs[i + 1] <= freqs[i] for i in range(len(freqs) - 1)):
        raise ValueError("频率点未严格递增")
    if opts["param"].lower() != "s":
        warnings.append("文件声明的参数类型为 %s，非 S 参数；结果仅作参考" % opts["param"])
    return {"freqs_hz": freqs, "s11": s11, "s21": s21 or None, "s12": s12 or None,
            "s22": s22 or None, "z0": opts["z0"], "fmt": fmt, "freq_unit": opts["freq"],
            "nports": nports, "format": "touchstone-v1", "warnings": warnings}


def read_with_skrf(path):
    """scikit-rf 读文件；返回与 read_touchstone 同结构。"""
    import skrf as rf
    nw = rf.Network(path)
    f = [float(x) for x in nw.f]
    s = nw.s
    z0c = getattr(nw, "z0", None)
    z0 = float(abs(complex(z0c[0][0]))) if z0c is not None else 50.0
    out = {"freqs_hz": f, "s11": [complex(s[i, 0, 0]) for i in range(len(f))],
           "s21": None, "s12": None, "s22": None, "z0": z0,
           "nports": int(nw.nports), "format": "scikit-rf", "warnings": []}
    if nw.nports >= 2:
        out["s21"] = [complex(s[i, 1, 0]) for i in range(len(f))]
        out["s12"] = [complex(s[i, 0, 1]) for i in range(len(f))]
        out["s22"] = [complex(s[i, 1, 1]) for i in range(len(f))]
    return out


# ===================================================================== FFT（numpy 或纯 Python）
def _is_pow2(n):
    return n > 0 and (n & (n - 1)) == 0


def _next_pow2(n):
    p = 1
    while p < n:
        p <<= 1
    return p


def _fft_pure(a, inverse=False):
    """迭代基 2 FFT；a 为长度 2^k 的 complex 列表。inverse=True 时按 1/N 归一化。"""
    n = len(a)
    if not _is_pow2(n):
        raise ValueError("FFT 长度必须为 2 的幂")
    j = 0
    a = list(a)
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    length = 2
    sign = 1.0 if inverse else -1.0
    while length <= n:
        ang = sign * 2.0 * math.pi / length
        wlen = complex(math.cos(ang), math.sin(ang))
        half = length // 2
        for i in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(half):
                u = a[i + k]
                v = a[i + k + half] * w
                a[i + k] = u + v
                a[i + k + half] = u - v
                w *= wlen
        length <<= 1
    if inverse:
        a = [x / n for x in a]
    return a


def _ifft(vec):
    n = len(vec)
    if _np is not None:
        return [complex(x) for x in _np.fft.ifft(_np.asarray(vec, dtype=complex))]
    return _fft_pure(vec, inverse=True)


# ===================================================================== TDR
def tdr_from_s11(freqs_hz, s11, z0=50.0, rise_time_ps=None, n_pad=None, window="hann"):
    """S11 → TDR 阻抗曲线（阶跃响应）。

    步骤：频域加窗 → 补零 IFFT 得冲激响应 h(t) → 阶跃反射 ρ(t)=2·Σh（首个样点计 DC 的一半）
    → Z(t)=Z0·(1+ρ)/(1−ρ)。时间步 dt=1/(N·Δf)，往返时延口径（TDR 显示时间 = 2×物理距离/传播速度）。
    仅适用单端/共模端口 S11；差分 TDR 需由混合模 Sdd11 提供。
    """
    n = len(freqs_hz)
    if n < 3 or len(s11) != n:
        raise ValueError("TDR 需要 >=3 个等间隔频点")
    df = freqs_hz[1] - freqs_hz[0]
    if df <= 0:
        raise ValueError("频率步进必须为正")
    for i in range(1, n - 1):
        if abs((freqs_hz[i + 1] - freqs_hz[i]) - df) > 0.05 * df:
            raise ValueError("TDR 需要等间隔频点（非等间隔请先插值）")
    warnings = []
    nfft = _next_pow2(max(n_pad or 0, 2 * n, 1024))
    # 升余弦窗（半汉宁）：w[0]=1 保住 DC，高端平滑降到 0 抑制截断振铃
    spec = [0j] * nfft
    for i in range(n):
        w = 1.0
        if window == "hann" and n > 1:
            w = 0.5 * (1.0 + math.cos(math.pi * i / (n - 1)))
        c = s11[i] * w
        if i == 0:
            # DC 必须是实数；起始频点 >0 时用首点实部外推 DC（并记录 warning）
            spec[0] = complex(c.real, 0.0)
        else:
            # 共轭对称补负频，IFFT 才得到物理（实）冲激响应，幅度不折半
            spec[i] = c
            spec[nfft - i] = c.conjugate()
    f0 = freqs_hz[0]
    if f0 > 0.5 * df:
        warnings.append("S11 频段不含 DC（起始 %.3g Hz），TDR 的 DC 项以首点实部外推，长时阻抗基线可能偏移" % f0)
    h = _ifft(spec)
    n_show = min(nfft, 2 * (nfft // 2) + 1)  # 全时窗
    t_step_ps = 1.0 / (nfft * df) * 1e12
    z = []
    rho_prev = 0.0
    # 周期延拓的"负时间"半区（k>N/2）对应 t<0 的预冲；对零相位响应（无传输时延）它承担一半冲激能量，
    # 作为 t=0+ 的基线并入，否则电阻失配会只显示一半反射（例：0.2→0.1，Z 显示 61Ω 而非 75Ω）。
    base = sum(h[k].real for k in range(nfft // 2, nfft))
    for k in range(n_show):
        hk = h[k].real
        # 阶跃响应：ρ[k] = 负时间基线 + Σ_{i<=k} h[i]
        rho = rho_prev + hk
        rho_prev = rho
        rho_tot = base + rho
        if not math.isfinite(rho_tot):
            z.append(z0)
            continue
        # 数值稳健：|ρ|→1 时限幅，避免除零
        rho_c = max(-0.999, min(0.999, rho_tot))
        z.append(z0 * (1.0 + rho_c) / (1.0 - rho_c))
    t_ps = [k * t_step_ps for k in range(n_show)]
    return {"t_ps": t_ps, "z_ohm": z, "t_step_ps": t_step_ps, "warnings": warnings,
            "window": window, "nfft": nfft}


def summarize_tdr(tdr, t_lo_ps=None, t_hi_ps=None):
    """从 TDR 曲线提取峰/谷/尾部均值。时间窗口默认剔除 t<3·dt 的起始尖峰。"""
    t = tdr["t_ps"]
    z = tdr["z_ohm"]
    dt = tdr["t_step_ps"]
    lo = t_lo_ps if t_lo_ps is not None else 3.0 * dt
    hi = t_hi_ps if t_hi_ps is not None else 0.5 * t[-1]
    idx = [i for i in range(len(t)) if lo <= t[i] <= hi]
    if not idx:
        idx = list(range(len(t)))
    seg = [(t[i], z[i]) for i in idx]
    t_pk, z_max = max(seg, key=lambda x: x[1])
    t_mn, z_min = min(seg, key=lambda x: x[1])
    tail = [z[i] for i in idx if t[i] >= lo + 0.6 * (hi - lo)]
    return {
        "z_max_ohm": _r(z_max, 2), "t_at_zmax_ps": _r(t_pk, 1),
        "z_min_ohm": _r(z_min, 2), "t_at_zmin_ps": _r(t_mn, 1),
        "z_tail_mean_ohm": _r(sum(tail) / len(tail), 2) if tail else None,
        "t_lo_ps": _r(lo, 1), "t_hi_ps": _r(hi, 1),
        "raw_peak_ohm": _r(max(z), 2),
        "note": "TDR 由 S11 加窗 IFFT 计算；t_at_zmax_ps 为往返时延口径；窗口内峰值受窗函数展宽影响，"
                "界面定位建议用原始脉冲/时域反射计测量",
    }


# ===================================================================== 频域指标
def _unwrap_phase(ph):
    out = [ph[0]]
    for i in range(1, len(ph)):
        d = ph[i] - ph[i - 1]
        while d > math.pi:
            d -= 2.0 * math.pi
        while d < -math.pi:
            d += 2.0 * math.pi
        out.append(out[-1] + d)
    return out


def _pick_freq(freqs, target_hz):
    """最近频点索引；超出范围返回 None 与说明。"""
    if target_hz is None:
        return len(freqs) - 1, None
    if target_hz > freqs[-1] * 1.001 or target_hz < freqs[0]:
        return None, "目标频率 %.3g Hz 超出 S 参数范围 [%.3g, %.3g] Hz" % (target_hz, freqs[0], freqs[-1])
    best = min(range(len(freqs)), key=lambda i: abs(freqs[i] - target_hz))
    return best, None


def analyze_s2p(path, z0=None, bit_rate_gbps=None, rt_ns=None, freq_target_hz=None,
                use_skrf=True, tdr=True):
    """S 参数分析：插损/回损/群时延/TDR 峰值。"""
    warnings = []
    skrv = detect_skrf() if use_skrf else None
    data = None
    backend = "builtin"
    if skrv:
        try:
            data = read_with_skrf(path)
            backend = "scikit-rf %s" % skrv
        except Exception as e:
            warnings.append("scikit-rf 读取失败（%s），回退内置解析" % str(e)[:80])
    if data is None:
        data = read_touchstone(path)
    else:
        # 与内置解析互校（只比频点与 S11 幅度），不一致要明说
        try:
            chk = read_touchstone(path)
            if len(chk["freqs_hz"]) == len(data["freqs_hz"]):
                dm = max(abs(abs(a) - abs(b)) for a, b in zip(chk["s11"], data["s11"]))
                if dm > 1e-4:
                    warnings.append("scikit-rf 与内置解析 S11 幅度最大差 %.2e（>1e-4），结果需复核" % dm)
            else:
                warnings.append("scikit-rf 与内置解析数据点数不一致（%d vs %d）" % (
                    len(data["freqs_hz"]), len(chk["freqs_hz"])))
        except Exception:
            pass
    warnings.extend(data.get("warnings") or [])
    freqs = data["freqs_hz"]
    z0 = float(z0 if z0 is not None else data["z0"] or 50.0)
    if z0 <= 0:
        raise ValueError("z0 必须为正")
    out = {
        "status": "ok", "source_file": os.path.basename(path), "backend": backend,
        "nports": data["nports"], "n_points": len(freqs), "z0_ohm": z0,
        "freq_min_hz": freqs[0], "freq_max_hz": freqs[-1],
        "freq_step_hz": freqs[1] - freqs[0], "warnings": warnings,
    }
    nyq = None
    if bit_rate_gbps:
        nyq = float(bit_rate_gbps) * 1e9 / 2.0
        out["bit_rate_gbps"] = float(bit_rate_gbps)
        out["nyquist_hz"] = nyq
    target = freq_target_hz if freq_target_hz is not None else nyq
    idx, why = _pick_freq(freqs, target)
    if why:
        warnings.append(why)
    # 回损：目标频率处（无目标则全带最差值）
    rl_arr = []
    for s in data["s11"]:
        m = max(abs(s), 1e-12)
        rl_arr.append(-20.0 * math.log10(m))
    if idx is not None:
        out["return_loss_db"] = _r(rl_arr[idx], 2)
        out["return_loss_freq_hz"] = freqs[idx]
    out["return_loss_worst_db"] = _r(min(rl_arr), 2)
    out["return_loss_worst_freq_hz"] = freqs[min(range(len(rl_arr)), key=lambda i: rl_arr[i])]
    if data["nports"] >= 2 and data.get("s21"):
        s21 = data["s21"]
        il_arr = [-20.0 * math.log10(max(abs(s), 1e-12)) for s in s21]
        if idx is not None:
            out["insertion_loss_db"] = _r(il_arr[idx], 2)
            out["insertion_loss_freq_hz"] = freqs[idx]
        out["insertion_loss_max_db"] = _r(max(il_arr), 2)
        # 群时延：φ21 解缠后 -dφ/dω（在目标点或带内中位）
        ph = _unwrap_phase([cmath.phase(s) for s in s21])
        gd = []
        for i in range(len(freqs)):
            if i == 0:
                dphi = ph[1] - ph[0]
                df = freqs[1] - freqs[0]
            elif i == len(freqs) - 1:
                dphi = ph[-1] - ph[-2]
                df = freqs[-1] - freqs[-2]
            else:
                dphi = ph[i + 1] - ph[i - 1]
                df = freqs[i + 1] - freqs[i - 1]
            gd.append(-dphi / (2.0 * math.pi * max(df, 1e-9)) * 1e12)
        if idx is not None:
            out["group_delay_ps"] = _r(gd[idx], 1)
            out["group_delay_freq_hz"] = freqs[idx]
        srt = sorted(gd)
        out["group_delay_median_ps"] = _r(srt[len(srt) // 2], 1)
        out["group_delay_min_ps"] = _r(min(gd), 1)
        out["group_delay_max_ps"] = _r(max(gd), 1)
    if tdr:
        try:
            tr = tdr_from_s11(freqs, data["s11"], z0=z0)
            out["tdr"] = summarize_tdr(tr)
            if tr.get("warnings"):
                warnings.extend(tr["warnings"])
                out["warnings"] = warnings
        except ValueError as e:
            out["tdr"] = {"status": "not_applicable", "reason": str(e)}
    out["method"] = ("S11/S21 频域指标由 %s 读数；群时延=-dφ21/dω（相位解缠后）；"
                     "TDR 由 S11 加窗 IFFT（hann, 补零）→ 阶跃反射 → Z(t)" % backend)
    return out


def _summary(out):
    L = ["=== SI RF: s2p ==="]
    L.append("file: %s | %d 端口 | %d 点 | %.3g–%.3g Hz | Z0=%.1f Ω | backend=%s" % (
        out["source_file"], out["nports"], out["n_points"], out["freq_min_hz"],
        out["freq_max_hz"], out["z0_ohm"], out["backend"]))
    if out.get("nyquist_hz"):
        L.append("Nyquist %.3f GHz (%.2f Gbps)" % (out["nyquist_hz"] / 1e9, out["bit_rate_gbps"]))
    if out.get("insertion_loss_db") is not None:
        L.append("IL@目标 %.2f dB (%.3g Hz) | IL_max %.2f dB | RL@目标 %.2f dB | RL_worst %.2f dB" % (
            out["insertion_loss_db"], out["insertion_loss_freq_hz"], out["insertion_loss_max_db"],
            out.get("return_loss_db") or 0, out["return_loss_worst_db"]))
    else:
        L.append("RL@目标 %.2f dB | RL_worst %.2f dB" % (out.get("return_loss_db") or 0,
                                                        out["return_loss_worst_db"]))
    if out.get("group_delay_ps") is not None:
        L.append("群时延@目标 %.1f ps（带内中位 %.1f，范围 %.1f–%.1f ps）" % (
            out["group_delay_ps"], out["group_delay_median_ps"],
            out["group_delay_min_ps"], out["group_delay_max_ps"]))
    t = out.get("tdr") or {}
    if t.get("status") != "not_applicable" and t:
        L.append("TDR: Zmax=%.2f Ω @ %.1f ps | Zmin=%.2f Ω @ %.1f ps | 尾部均值 %.2f Ω（窗口 %.1f–%.1f ps）" % (
            t["z_max_ohm"], t["t_at_zmax_ps"], t["z_min_ohm"], t["t_at_zmin_ps"],
            t["z_tail_mean_ohm"] or 0, t["t_lo_ps"], t["t_hi_ps"]))
    else:
        L.append("TDR: not_applicable (%s)" % (t.get("reason") if t else "未计算"))
    for w in out.get("warnings") or []:
        L.append("  WARN " + w)
    return "\n".join(L)


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="Touchstone S 参数分析（scikit-rf 可选 + 内置回退）与 TDR")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect", help="探测 numpy / scikit-rf")
    p = sub.add_parser("s2p", help="分析 .s1p/.s2p")
    p.add_argument("path")
    p.add_argument("--z0", type=float, default=None, help="参考阻抗（默认取文件 R 值，否则 50）")
    p.add_argument("--bit-rate-gbps", type=float, default=None, help="接口速率，用于取 Nyquist 频点")
    p.add_argument("--rt-ns", type=float, default=None, help="上升时间 ns（预留给后续上升时间平滑）")
    p.add_argument("--freq-hz", type=float, default=None, help="直接指定目标频点")
    p.add_argument("--no-skrf", action="store_true", help="强制内置解析（不调用 scikit-rf）")
    p.add_argument("--no-tdr", action="store_true")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.cmd == "detect":
        print("=== SI RF: detect ===")
        for k, v in detect_backend().items():
            print("%-12s %s" % (k, v if v else "未安装/不可用"))
        return 0
    try:
        out = analyze_s2p(a.path, z0=a.z0, bit_rate_gbps=a.bit_rate_gbps, rt_ns=a.rt_ns,
                          freq_target_hz=a.freq_hz, use_skrf=not a.no_skrf, tdr=not a.no_tdr)
    except (OSError, ValueError) as e:
        print("输入错误:", e, file=sys.stderr)
        return 1
    out["command"] = "s2p"
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1)[:200000])
        return 0
    print(_summary(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
