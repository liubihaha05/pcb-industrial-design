#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""si_engines.py — G3 级数值/解析预仿真与外部 SI/PI 引擎桥接（纯标准库）

定位（严格对应四道签核闸，见 references/13-enterprise-si-review.md §8）：
  - G1 原生 DRC/UNROUTED             → lc_gateway.py / EDA
  - G2 几何 + 公式预筛                → pcb_signal_check.py（14 类）
  - G3 场求解 / 眼图 / PDN 阻抗        → 本脚本的「内置 G3-lite」+ 可选外部引擎桥接
  - G4 板厂测试条 / TDR/VNA/EMC 实测   → 板厂与实验室，脚本不替代

为什么不是「把 HyperLynx 内置进来」：
  HyperLynx 是闭源商业软件，需要许可证，无公开 headless 全板 CLI 开关；
  官方自动化路径为 Python 自动化对象、Batch Wizard、Advanced Solvers 命令行脚本环境与 HLAS Job Distribution。
  因此本脚本只做「探测 + 报告/Touchstone 桥接」，不伪造 API、不声称已跑通真机。
  开源求解器（openEMS / ngspice / SPIKE / PCBPhys / kisi / PyBERT / SignalIntegrity）同理，
  以可选外部引擎形式接入，不打包进 Skill（依赖重、许可不同、成熟度参差）。

本脚本内置的可独立运行数值方法（无第三方依赖，供 G3 前的定量预仿真与具体反馈）：
  1. field_solve_z0    2D 准静态有限差分场解（含介质界面），输出 Z0 / εeff / C / L
  2. rlgc_channel      频变 RLGC（集肤 + 介质损耗）→ S21 插损、回损、时延、阶跃响应与眼高估算
  3. pdn_profile       VRM + 平面电容 + 多电容 RLC 并联 → Z(f) 与 Ztarget 反谐振峰
  4. via_stub          过孔残桩 1/4 波谐振与 Bogatin 桩线时延判据
  5. touchstone        解析 .s2p（MA/DB/RI）→ 插损/回损/群时延/眼高估算
  6. hyperlynx         解析 HyperLynx 导出的 HTML/TXT 报告数值 → 统一 findings（需人工复核）
  7. detect            只读探测本机可用引擎与许可证/成熟度边界

诚实边界：
  - 2D 场解为零厚度导体准静态模型，忽略铜厚、阻焊、玻纤编织与高频色散；
  - 阶跃/眼高为 S21 线性卷积估算，不含 IBIS/AMI 非线性驱动与均衡，不是合规眼图；
  - 任何桥接结果都标 bridge_parsed_requires_engineer_review，绝不凭未识别报告判 PASS。
"""
import argparse
import cmath
import json
import math
import os
import re
import shutil
import sys

C0 = 299792458.0
MU0 = 4.0 * math.pi * 1e-7
EPS0 = 8.854187817e-12
ETA0 = math.sqrt(MU0 / EPS0)
COPPER_SIGMA = 5.8e7
PS_PER_MM = 6.6933  # FR-4 约 170 ps/in


def _utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass


def finding(severity, code, detail, source, action, basis="G3-lite", net=None, metrics=None):
    return {
        "severity": severity, "code": code, "detail": detail, "source": source,
        "action": action, "basis": basis, "net": net, "metrics": metrics or {},
    }


# ===================================================================== 2D 准静态场解
def field_solve_z0(w_mm, h_mm, er, mode="microstrip", grid_mm=None, max_iters=900, omega=1.85):
    """2D 有限差分 + SOR 求单位长度电容，再由 C/C_air 得 Z0 与 εeff。

    microstrip: 介质厚 h_mm，底面连续参考面 V=0，顶面中心带状导体 V=1，上/侧边界 Neumann。
    stripline : 对称带状线，上下参考面 y=0 与 y=2h 为 V=0，中心 y=h 带状导体 V=1。
    导体视为零厚度；结果与 Hammerstad/HJ 等含铜厚模型会有约 1–8% 差异。
    """
    if min(w_mm, h_mm, er) <= 0:
        raise ValueError("w_mm / h_mm / er 必须为正")
    if mode not in ("microstrip", "stripline"):
        raise ValueError("mode 只能为 microstrip 或 stripline")
    ymax = 2.0 * h_mm if mode == "stripline" else h_mm + max(5.0 * h_mm, 5.0 * w_mm)
    xmax = max(5.0 * h_mm, 5.0 * w_mm)
    if grid_mm is None:
        grid_mm = max(0.015, min(h_mm, w_mm) / 6.0)
    nx = int(round(2.0 * xmax / grid_mm)) + 1
    ny = int(round(ymax / grid_mm)) + 1
    if nx * ny > 14000:
        scale = math.sqrt(nx * ny / 12000.0)
        grid_mm *= scale
        nx = int(round(2.0 * xmax / grid_mm)) + 1
        ny = int(round(ymax / grid_mm)) + 1
    nx = max(nx, 21)
    ny = max(ny, 15)
    dx = 2.0 * xmax / (nx - 1)
    dy = ymax / (ny - 1)

    def _eps_map(e_background):
        eps = [[e_background for _ in range(nx)] for _ in range(ny)]
        if mode == "microstrip":
            j_h = int(round(h_mm / dy))
            for j in range(j_h, ny):
                for i in range(nx):
                    eps[j][i] = 1.0
        return eps

    def _solve(e_background):
        eps = _eps_map(e_background)
        v = [[0.0] * nx for _ in range(ny)]
        fixed = [[False] * nx for _ in range(ny)]
        j_strip = int(round((h_mm if mode == "stripline" else h_mm) / dy))
        i_left = max(1, int(round((xmax - w_mm / 2.0) / dx)))
        i_right = min(nx - 2, int(round((xmax + w_mm / 2.0) / dx)))
        if mode == "stripline":
            j_strip = int(round(h_mm / dy))
            for i in range(nx):
                fixed[0][i] = True
                fixed[ny - 1][i] = True
        else:
            for i in range(nx):
                fixed[0][i] = True
        for i in range(i_left, i_right + 1):
            fixed[j_strip][i] = True
            v[j_strip][i] = 1.0

        # 逐点 SOR；Neumann 边界通过省略越界邻居实现（镜像法一阶近似）
        for _ in range(max_iters):
            delta = 0.0
            for j in range(1, ny - 1):
                row = v[j]
                fx = fixed[j]
                erow = eps[j]
                for i in range(1, nx - 1):
                    if fx[i]:
                        continue
                    num = 0.0
                    den = 0.0
                    for ni, nj in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
                        if ni < 0 or ni >= nx or nj < 0 or nj >= ny:
                            continue
                        e_edge = 0.5 * (erow[i] + eps[nj][ni])
                        num += e_edge * v[nj][ni]
                        den += e_edge
                    new = num / den if den > 0 else 0.0
                    vnew = row[i] + omega * (new - row[i])
                    delta += abs(vnew - row[i])
                    row[i] = vnew
            if delta < 1e-7:
                break

        # 能量法：C = ε0 Σ εr_edge (ΔV)² × (面积/间距²) / V²
        c_sum = 0.0
        for j in range(ny - 1):
            for i in range(nx - 1):
                e_x = 0.5 * (eps[j][i] + eps[j][i + 1])
                e_y = 0.5 * (eps[j][i] + eps[j + 1][i])
                c_sum += e_x * (v[j][i + 1] - v[j][i]) ** 2 * (dy / dx)
                c_sum += e_y * (v[j + 1][i] - v[j][i]) ** 2 * (dx / dy)
        return EPS0 * c_sum, {"nx": nx, "ny": ny, "grid_mm": round(grid_mm, 4)}

    c_real, grid = _solve(er)
    c_air, _ = _solve(1.0)
    if c_real <= 0 or c_air <= 0:
        raise ValueError("场解未收敛（C<=0），请减小 grid_mm 或增大 max_iters")
    eeff = c_real / c_air
    L = MU0 * EPS0 / c_air
    z0 = math.sqrt(L / c_real)
    return {
        "mode": mode, "w_mm": w_mm, "h_mm": h_mm, "er": er,
        "z0_ohm": z0, "eeff": eeff,         "c_pf_per_m": c_real * 1e12,
        "l_nh_per_m": L * 1e9, "td_ps_per_mm": _td_ps_per_mm(z0, eeff),
        "method": "2D FD quasi-static (zero-thickness conductor)",
        "grid": grid,
    }


def _td_ps_per_mm(z0, eeff):
    return math.sqrt(eeff) / C0 * 1e9  # s/m → ps/mm


# ============================================================== 频变 RLGC / 通道响应
def _fft(a, inverse=False):
    n = len(a)
    if n == 0 or (n & (n - 1)):
        raise ValueError("FFT 长度必须为 2 的幂")
    x = list(a)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            x[i], x[j] = x[j], x[i]
    length = 2
    sign = 1.0 if inverse else -1.0
    while length <= n:
        ang = sign * 2.0 * math.pi / length
        wstep = complex(math.cos(ang), math.sin(ang))
        half = length >> 1
        for start in range(0, n, length):
            w = 1 + 0j
            for k in range(half):
                u = x[start + k]
                v = x[start + k + half] * w
                x[start + k] = u + v
                x[start + k + half] = u - v
                w *= wstep
        length <<= 1
    if inverse:
        x = [z / n for z in x]
    return x


def rlgc_channel(z0_dc, eeff, length_mm, w_mm, t_mm=0.035, tan_delta=0.02,
                 roughness=1.0, rt_ns=None, bit_rate_gbps=None,
                 target_z0=None, max_loss_db=None, mode="microstrip", fmax_ghz=None):
    """频变 RLGC → S21/S11、插损、回损、阶跃响应与眼高估算。"""
    if min(z0_dc, eeff, length_mm, w_mm, t_mm) <= 0:
        raise ValueError("通道几何与阻抗参数必须为正")
    C = math.sqrt(eeff) / (z0_dc * C0)
    L = z0_dc * math.sqrt(eeff) / C0
    td_ps = length_mm * _td_ps_per_mm(z0_dc, eeff)
    if rt_ns is None and bit_rate_gbps:
        rt_ns = 1.0 / (bit_rate_gbps * 1e9) * 1e9 * 0.3  # 约 30% UI
    if fmax_ghz is None:
        bw_ghz = 0.35 / rt_ns if rt_ns and rt_ns > 0 else 5.0
        fmax_ghz = max(1.0, min(40.0, 3.0 * bw_ghz))
    fmax = fmax_ghz * 1e9
    nf = 512
    df = fmax / nf
    nfft = 1 << (2 * nf - 1).bit_length()
    dt = 1.0 / (nfft * df)
    freqs = []
    s21 = []
    s11 = []
    rdc = 1.0 / (COPPER_SIGMA * (w_mm * 1e-3) * (t_mm * 1e-3))
    zref = target_z0 if target_z0 else 50.0
    for k in range(1, nf + 1):
        f = k * df
        w = 2.0 * math.pi * f
        rs = math.sqrt(math.pi * f * MU0 / COPPER_SIGMA) * roughness
        r = rdc + 2.0 * rs / (w_mm * 1e-3)
        g = w * C * tan_delta
        zser = complex(r, w * L)
        ypar = complex(g, w * C)
        gamma = cmath.sqrt(zser * ypar)
        zc = cmath.sqrt(zser / ypar)
        ll = length_mm * 1e-3
        s21.append(cmath.exp(-gamma * ll))
        refl = (zc - zref) / (zc + zref)
        s11.append(refl * (1.0 - cmath.exp(-2.0 * gamma * ll)))
        freqs.append(f)

    nyq_hz = (bit_rate_gbps * 1e9 / 2.0) if bit_rate_gbps else fmax / 2.0
    idx_nyq = min(nf - 1, max(1, int(round(nyq_hz / df))))
    il_nyq = -20.0 * math.log10(max(abs(s21[idx_nyq]), 1e-12))
    rl_worst = -20.0 * math.log10(max(max(abs(v) for v in s11[:idx_nyq + 1]), 1e-12))
    # 低相位群时延（数值差分，避免展开）
    ph_step = []
    for k in range(1, min(nf, 64)):
        dphi = cmath.phase(s21[k] / s21[k - 1])
        ph_step.append(-dphi / (2.0 * math.pi * df))
    delay_ps = (sum(ph_step) / len(ph_step)) * 1e12 if ph_step else td_ps

    # 由 S21 单边谱构造 Hermitian 双边谱并 IFFT 得冲激响应 → 阶跃响应
    spec = [0j] * nfft
    for k in range(nf):
        spec[k] = s21[k]
        if 0 < k < nfft // 2:
            spec[nfft - k] = s21[k].conjugate()
    h = _fft(spec, inverse=True)
    hsum = sum(h)
    hs_real = hsum.real if abs(hsum.imag) < 1e-3 * max(abs(hsum), 1e-12) else abs(hsum)
    if abs(hs_real) > 1e-9:
        step = []
        acc = 0.0
        for v in h:
            acc += v.real / hs_real
            step.append(acc)
        step10 = next((i for i, s in enumerate(step) if s >= 0.1), 0)
        step90 = next((i for i, s in enumerate(step) if s >= 0.9), len(step) - 1)
        rt_step_ps = max(0.0, (step90 - step10) * dt * 1e12)
        overshoot_pct = max(0.0, (max(step) - 1.0) * 100.0)
        ui_ps = 1000.0 / bit_rate_gbps if bit_rate_gbps else (rt_ns * 1000.0 if rt_ns else 100.0)
        t50 = next((i for i, s in enumerate(step) if s >= 0.5), 0)
        center_idx = t50 + int(round(0.5 * ui_ps / (dt * 1e12)))
        s_center = step[min(center_idx, len(step) - 1)]
        eye_height_est = max(0.0, min(1.0, 2.0 * s_center - 1.0))
    else:
        rt_step_ps = 0.0
        overshoot_pct = 0.0
        eye_height_est = 1.0

    out = {
        "z0_dc_ohm": z0_dc, "eeff": eeff, "length_mm": length_mm,
        "td_ps": td_ps, "group_delay_ps": delay_ps,
        "insertion_loss_db_at_nyquist": il_nyq, "nyquist_ghz": nyq_hz / 1e9,
        "return_loss_db": rl_worst, "step_10_90_ps": rt_step_ps,
        "overshoot_pct": overshoot_pct, "eye_height_est": eye_height_est,
        "eye_open_pct": eye_height_est * 100.0,
        "method": "frequency-dependent RLGC + S21 IFFT step response (linear, no IBIS-AMI)",
        "fmax_ghz": fmax_ghz, "rt_ns": rt_ns, "bit_rate_gbps": bit_rate_gbps,
    }
    findings = []
    if target_z0 and abs(z0_dc - target_z0) / target_z0 > 0.10:
        findings.append(finding(
            "P1", "FIELD_Z0_DEVIATION",
            "2D 场解 Z0=%.2f Ω，相对目标 %.1f Ω 偏差 %.1f%%（>10%%）" % (
                z0_dc, target_z0, (z0_dc - target_z0) / target_z0 * 100.0),
            "si_engines.field_solve_z0", "按场解调线宽/介质厚，或交板厂叠层复核",
            "Bogatin §6 / Hammerstad 对照"))
    if max_loss_db is not None and il_nyq > max_loss_db:
        findings.append(finding(
            "P1", "CHANNEL_LOSS",
            "奈奎斯特 %.2f GHz 插损 %.2f dB，超过接口预算 %.2f dB" % (
                nyq_hz / 1e9, il_nyq, max_loss_db),
            "si_engines.rlgc_channel", "缩短走线/降损耗材料/改叠层或降速率；需 G3 场求解复核",
            "Bogatin §10 / 接口档案"))
    if rl_worst < 10.0:
        findings.append(finding(
            "P1", "CHANNEL_RETURN_LOSS",
            "回损仅 %.2f dB（|S11| 过大），存在明显阻抗不连续或端接缺失" % rl_worst,
            "si_engines.rlgc_channel", "核对端接、过孔与线宽突变，补 TDR 验证",
            "Bogatin §8"))
    if bit_rate_gbps and eye_height_est < 0.5:
        findings.append(finding(
            "P1", "EYE_HEIGHT_EST_LOW",
            "线性阶跃估算眼高 %.2f UI（<0.50 UI），%g Gbps 下裕量不足" % (
                eye_height_est, bit_rate_gbps),
            "si_engines.rlgc_channel", "需 IBIS-AMI 眼图仿真与均衡评估（本估算不含驱动/均衡）",
            "G3-lite 预筛"))
    return out, findings


# ===================================================================== PDN 阻抗
def pdn_profile(caps, plane_cap_pf=0.0, vrm_r_ohm=0.05, vrm_l_nh=5.0,
                delta_v=0.05, delta_i=2.0, f_start_hz=1e3, f_end_hz=2e8, points=300):
    """多电容并联 + 平面电容 + VRM → Z(f) 与反谐振峰。caps: [{value_uf,esr_mohm,esl_nh,count}]."""
    if delta_v <= 0 or delta_i <= 0 or f_start_hz <= 0 or f_end_hz <= f_start_hz:
        raise ValueError("delta_v / delta_i / 频率范围必须为正")
    ztarget = delta_v / delta_i
    branches = []
    for c in caps:
        cf = float(c.get("value_uf", 0)) * 1e-6 * int(c.get("count", 1))
        esr = float(c.get("esr_mohm", 10)) * 1e-3 / max(1, int(c.get("count", 1)))
        esl = float(c.get("esl_nh", 1.0)) * 1e-9 / max(1, int(c.get("count", 1)))
        branches.append((cf, esr, esl))
    c_plane = plane_cap_pf * 1e-12
    freqs = [f_start_hz * (f_end_hz / f_start_hz) ** (i / (points - 1)) for i in range(points)]
    zs = []
    for f in freqs:
        w = 2.0 * math.pi * max(f, 1.0)
        y = 1.0 / complex(vrm_r_ohm, w * vrm_l_nh * 1e-9) + 1j * w * c_plane
        for cf, esr, esl in branches:
            if cf > 0:
                y += 1.0 / complex(esr, w * esl - 1.0 / (w * cf))
        zs.append(abs(1.0 / y) if abs(y) > 1e-18 else 1e9)
    peaks = []
    for i in range(1, len(zs) - 1):
        if zs[i] > zs[i - 1] and zs[i] >= zs[i + 1] and zs[i] > ztarget:
            peaks.append({"freq_mhz": freqs[i] / 1e6, "z_ohm": zs[i]})
    worst = max(range(len(zs)), key=lambda i: zs[i])
    out = {
        "ztarget_ohm": ztarget, "delta_v": delta_v, "delta_i": delta_i,
        "zmax_ohm": zs[worst], "zmax_freq_mhz": freqs[worst] / 1e6,
        "over_target_count": sum(1 for z in zs if z > ztarget),
        "peaks": peaks[:8], "cap_count": len(branches),
        "method": "parallel RLC + plane capacitance + VRM impedance (G3-lite)",
    }
    findings = []
    if zs[worst] > ztarget:
        findings.append(finding(
            "P1", "PDN_IMPEDANCE_EXCEEDED",
            "PDN 在 %.2f MHz 出现峰值 %.4f Ω > 目标阻抗 %.4f Ω（ΔV=%g V / ΔI=%g A）" % (
                freqs[worst] / 1e6, zs[worst], ztarget, delta_v, delta_i),
            "si_engines.pdn_profile",
            "调整去耦容值梯度/低 ESL 封装/缩短扇出回路，并用 VNA 或 HyperLynx PI 复核",
            "Bogatin §11 / PDN 目标阻抗"))
    if peaks:
        findings.append(finding(
            "P2", "PDN_ANTI_RESONANCE",
            "检出 %d 个反谐振峰，最高 %.2f MHz / %.4f Ω；不同容值并联易产生反谐振" % (
                len(peaks), peaks[0]["freq_mhz"], peaks[0]["z_ohm"]),
            "si_engines.pdn_profile", "核对 ESR 阻尼与布局，必要时加小值低 ESL 电容或阻尼电阻",
            "Bogatin §11"))
    return out, findings


# ===================================================================== 过孔残桩
def via_stub(stub_mm, er=4.4, rt_ns=None, bit_rate_gbps=None, max_stub_mm=None):
    if stub_mm <= 0 or er <= 0:
        raise ValueError("stub_mm / er 必须为正")
    f_res_ghz = C0 / (4.0 * stub_mm * 1e-3 * math.sqrt(er)) / 1e9
    td_ps = stub_mm * PS_PER_MM
    ratio = (td_ps / (rt_ns * 1000.0)) if rt_ns and rt_ns > 0 else None
    nyq_ghz = bit_rate_gbps / 2.0 if bit_rate_gbps else None
    out = {
        "stub_mm": stub_mm, "er": er, "stub_td_ps": td_ps,
        "quarter_wave_resonance_ghz": f_res_ghz,
        "td_over_rt": ratio, "nyquist_ghz": nyq_ghz,
        "method": "quarter-wave open stub + Bogatin 桩线时延 <20%RT",
    }
    findings = []
    if ratio is not None and ratio > 0.20:
        findings.append(finding(
            "P0" if ratio > 0.5 else "P1", "VIA_STUB_TD",
            "过孔残桩 %.3f mm 时延 %.1f ps = %.0f%% RT（>20%% 上限）" % (
                stub_mm, td_ps, ratio * 100.0),
            "si_engines.via_stub", "改背钻/盲埋孔/调整层序以消除残桩",
            "Bogatin §8 / 附录 A"))
    if nyq_ghz and f_res_ghz <= 1.5 * nyq_ghz:
        findings.append(finding(
            "P1", "VIA_STUB_RESONANCE",
            "残桩 1/4 波谐振 %.2f GHz 落入奈奎斯特 %.2f GHz 附近，通道会出现陷波" % (
                f_res_ghz, nyq_ghz),
            "si_engines.via_stub", "背钻至残桩 <0.25 mm 或改用盲孔；以 TDR/S 参数验证",
            "传输线谐振"))
    if max_stub_mm and stub_mm > max_stub_mm:
        findings.append(finding(
            "P1", "VIA_STUB_PROFILE",
            "残桩 %.3f mm 超过接口档案上限 %.3f mm" % (stub_mm, max_stub_mm),
            "si_engines.via_stub", "按接口档案改层序/背钻",
            "si_profiles.json"))
    return out, findings


# ===================================================================== Touchstone .s2p
def parse_touchstone(path):
    """解析 .s2p（# Hz S MA/DB/RI），返回 [(freq_hz, s11, s21, s12, s22)]，S 为复数。"""
    fmt = "MA"
    rows = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("!"):
                continue
            if line.startswith("#"):
                tok = line[1:].strip().lower().split()
                if len(tok) >= 3 and tok[1] == "s":
                    fmt = tok[2].upper()
                continue
            parts = re.split(r"[\s,]+", line)
            if len(parts) < 9:
                continue
            try:
                freq = float(parts[0])
                vals = [float(x) for x in parts[1:9]]
            except ValueError:
                continue
            if fmt == "DB":
                cs = [10.0 ** (vals[i] / 20.0) * cmath.exp(1j * math.radians(vals[i + 1]))
                      for i in (0, 2, 4, 6)] if len(vals) >= 8 else []
            elif fmt == "RI":
                cs = [complex(vals[i], vals[i + 1]) for i in (0, 2, 4, 6)] if len(vals) >= 8 else []
            else:  # MA
                cs = [vals[i] * cmath.exp(1j * math.radians(vals[i + 1]))
                      for i in (0, 2, 4, 6)] if len(vals) >= 8 else []
            if len(cs) == 4:
                rows.append((freq, cs[0], cs[1], cs[2], cs[3]))
    if not rows:
        raise ValueError("Touchstone 未解析出有效 2 端口数据（需 # Hz S MA/DB/RI 且 4 组 S 参数）")
    return rows, fmt


def analyze_touchstone(path, rt_ns=None, bit_rate_gbps=None, max_loss_db=None, net=None):
    rows, fmt = parse_touchstone(path)
    freqs = [r[0] for r in rows]
    s11 = [r[1] for r in rows]
    s21 = [r[2] for r in rows]
    fmax = freqs[-1]
    nyq = (bit_rate_gbps * 1e9 / 2.0) if bit_rate_gbps else fmax / 2.0
    idx = min(len(freqs) - 1, max(0, sum(1 for f in freqs if f <= nyq) - 1))

    def interp(arr, f):
        if f <= freqs[0]:
            return arr[0]
        if f >= freqs[-1]:
            return arr[-1]
        lo = sum(1 for x in freqs if x <= f) - 1
        hi = min(lo + 1, len(freqs) - 1)
        t = (f - freqs[lo]) / max(freqs[hi] - freqs[lo], 1e-9)
        return arr[lo] * (1.0 - t) + arr[hi] * t

    il = -20.0 * math.log10(max(abs(interp(s21, nyq)), 1e-12))
    rl = -20.0 * math.log10(max(max(abs(v) for v in s11[:idx + 1]), 1e-12))
    # 均匀重采样后 IFFT 估算阶跃/眼高
    nf = 256
    nfft = 1024
    df = fmax / nf
    dt = 1.0 / (nfft * df)
    spec = [0j] * nfft
    for k in range(nf):
        v = interp(s21, k * df)
        spec[k] = v
        if 0 < k < nfft // 2:
            spec[nfft - k] = v.conjugate()
    h = _fft(spec, inverse=True)
    hs = sum(h)
    hs_real = hs.real if abs(hs.imag) < 1e-3 * max(abs(hs), 1e-12) else abs(hs)
    if abs(hs_real) > 1e-9:
        step = []
        acc = 0.0
        for v in h:
            acc += v.real / hs_real
            step.append(acc)
        ui_ps = 1000.0 / bit_rate_gbps if bit_rate_gbps else (rt_ns * 1000.0 if rt_ns else 100.0)
        t50 = next((i for i, s in enumerate(step) if s >= 0.5), 0)
        ci = t50 + int(round(0.5 * ui_ps / (dt * 1e12)))
        eye = max(0.0, min(1.0, 2.0 * step[min(ci, len(step) - 1)] - 1.0))
    else:
        eye = 0.0
    out = {
        "source_file": os.path.basename(path), "format": fmt, "points": len(rows),
        "fmax_ghz": fmax / 1e9, "nyquist_ghz": nyq / 1e9,
        "insertion_loss_db_at_nyquist": il, "return_loss_db": rl,
        "eye_height_est": eye, "eye_open_pct": eye * 100.0,
        "method": "Touchstone .s2p parse + IFFT step response (G3-lite)",
    }
    findings = []
    if max_loss_db is not None and il > max_loss_db:
        findings.append(finding(
            "P1", "TOUCHSTONE_LOSS",
            "%s 在 %.2f GHz 插损 %.2f dB > 预算 %.2f dB" % (
                out["source_file"], nyq / 1e9, il, max_loss_db),
            "si_engines.analyze_touchstone",
            "缩短通道/改低损耗材料/背钻；用原厂 IBIS-AMI 复核", "Touchstone 实测/仿真", net))
    if rl < 10.0:
        findings.append(finding(
            "P1", "TOUCHSTONE_RETURN_LOSS",
            "%s 回损 %.2f dB（<10 dB），阻抗不连续明显" % (out["source_file"], rl),
            "si_engines.analyze_touchstone", "定位 TDR 反射点：过孔/连接器/线宽突变",
            "Touchstone 实测/仿真", net))
    if bit_rate_gbps and eye < 0.5:
        findings.append(finding(
            "P1", "TOUCHSTONE_EYE_LOW",
            "%s 线性眼高估算 %.2f UI <0.50 UI" % (out["source_file"], eye),
            "si_engines.analyze_touchstone", "补 IBIS-AMI 眼图与均衡验证", "G3-lite", net))
    return out, findings


# ===================================================================== 外部引擎探测
ENGINE_CATALOG = [
    ("hyperlynx", "Siemens HyperLynx SI/PI + Advanced Solvers", "商业/需许可证",
     "Python 自动化对象 / Batch Wizard / HLAS 命令行脚本环境；无公开 headless 全板 CLI 开关",
     "G3/G4 签核级（需 Siemens AE 脚本指南与合法许可）"),
    ("openems", "openEMS (FDTD 3D EM)", "GPL",
     "Python/Octave 脚本；可用 hyp2mat 导入 HyperLynx 格式 PCB", "G3 3D 结构 S 参数"),
    ("ngspice", "ngspice (SPICE)", "BSD-like",
     "纯命令行网表；支持 S 参数计算但不支持基于 S 参数的瞬态", "G3 电路级"),
    ("ltspice", "LTspice (Analog Devices)", "免费闭源（非开源；不得再分发安装包）",
     "Windows 原生；-b 批处理网表生成 .raw，无头运行需本机已安装；本包只探测与调用，不捆绑",
     "G3 单线 IBIS 瞬态复核（与内置/ngspice 三引擎互校）"),
    ("signalintegrity", "SignalIntegrity", "开源",
     "Python 包；少数支持 S 参数 → 瞬态/眼图", "G3 通道时域"),
    ("pybert", "PyBERT / PyIBIS-AMI / PyChOpMarg", "开源",
     "Python 包；眼图/浴盆/抖动/CTLE-DFE/COM；通道模型需外部级联", "G3 串行链路预研"),
    ("spike", "SPIKE PCB Multiphysics Workbench", "Apache-2.0",
     "headless CLI + MCP；KiCad/ODB++ 导入；0.5.7 实验预览，production_qualified=false", "G3 实验性"),
    ("pcbphys", "PCBPhys", "GPL-3.0",
     "Python API + JSONL；EasyEDA Pro/KiCad 导入，SI/PI/回流/热", "G3 预筛"),
    ("kisi", "kisi", "GPL-3.0",
     "Node CLI + KiCad 插件；阻抗/损耗/串扰/IR drop/PDN", "G2/G3 早期版"),
    ("hyperlynx_drc_free", "HyperLynx DRC Free Edition", "免费（需 Siemens 账号下载）",
     "GUI 规则批处理 + 报告导出；无 headless 自动化填补，需人工导出后与本包同规则互校", "G2/G3 预筛互校"),
    ("scikit-rf", "scikit-rf (skrf)", "BSD-3-Clause",
     "Python 包；Touchstone 读写、网络级联、时域/频域后处理（si_rf.py 可选引擎）", "G3 S 参数后处理"),
]


def detect_engines():
    import importlib.util
    found = {}

    def has_mod(name):
        try:
            return importlib.util.find_spec(name) is not None
        except Exception:
            return False

    for key, name, lic, auto, qual in ENGINE_CATALOG:
        available = False
        path = None
        note = ""
        if key == "hyperlynx":
            roots = [os.environ.get("HYPERLYNX_ROOT"), os.environ.get("MENTOR_HOME"),
                     os.environ.get("SIEMENS_EDA_HOME"), "C:/MentorGraphics",
                     "C:/SiemensEDA", "C:/Program Files/Siemens EDA"]
            for r in roots:
                if r and os.path.isdir(r):
                    path = r
                    available = True
                    break
            note = ("检测到安装目录≠脚本已配置；请先 probe 并确认许可证/自动化对象可用" if available
                    else "未检测到 HyperLynx 安装目录（可选 HYPERLYNX_ROOT / MENTOR_HOME / SIEMENS_EDA_HOME）")
        elif key == "openems":
            available = has_mod("openEMS") or bool(os.environ.get("OPENEMS_ROOT"))
            path = os.environ.get("OPENEMS_ROOT")
        elif key == "ngspice":
            path = shutil.which("ngspice") or shutil.which("ngspice_con")
            try:
                import si_ibis
                path = si_ibis.detect_ngspice() or path
            except Exception:
                pass
            available = bool(path)
            if available:
                note = "批处理用 ngspice_con -b；TEMP 指向工作区目录（si_ibis.py 已处理）"
        elif key == "ltspice":
            try:
                import si_ibis
                path = si_ibis.detect_ltspice()
            except Exception:
                path = None
            available = bool(path)
            if available:
                note = "批处理用 LTspice.exe -b deck.cir 生成 deck.raw（si_ibis.py 已实现 raw 解析）"
            else:
                note = "未检测到；免费但闭源，需自行安装（设 LTSPICE_BIN 或默认用户级安装目录）"
        elif key == "scikit-rf":
            available = has_mod("skrf")
            if available:
                try:
                    import si_rf
                    note = "版本 %s" % si_rf.detect_skrf()
                except Exception:
                    note = ""
        elif key == "hyperlynx_drc_free":
            roots = [os.environ.get("HYPERLYNX_DRC_ROOT"), os.environ.get("HYPERLYNX_ROOT"),
                     "C:/MentorGraphics", "C:/SiemensEDA", "C:/Program Files/Siemens EDA"]
            for r in roots:
                if r and os.path.isdir(r):
                    path = r
                    break
            if path:
                # 仅在目录内真的出现 DRC 可执行/程序名时才算可用，避免把 HyperLynx SI 目录误报为 DRC Free
                hits = []
                for base, dirs, files in os.walk(path):
                    low_dirs = [d.lower() for d in dirs]
                    if any("drc" in d for d in low_dirs):
                        hits.append(base)
                        break
                    if base.count(os.sep) - path.count(os.sep) > 3:
                        dirs[:] = []
                available = bool(hits)
                if available:
                    path = hits[0]
            if not available:
                note = "未检测到；免费版需 Siemens 账号下载安装，互校步骤见 references/17"
        elif key == "signalintegrity":
            available = has_mod("SignalIntegrity")
        elif key == "pybert":
            available = has_mod("pybert") or has_mod("PyIBISAMI")
        elif key == "spike":
            path = shutil.which("spike") or shutil.which("SPIKE")
            available = bool(path)
        elif key == "pcbphys":
            available = has_mod("pcbphys")
        elif key == "kisi":
            path = shutil.which("node")
            available = bool(path) and os.path.isfile(os.environ.get("KISI_CLI", "kisi.mjs"))
        found[key] = {
            "name": name, "license": lic, "available": available,
            "path": path, "automation": auto, "qualification": qual, "note": note,
        }
    return {
        "status": "detected_read_only",
        "builtin_g3_lite": {
            "available": True, "module": "scripts/si_engines.py",
            "qualification": "预仿真/定量反馈，非全波 3D 场求解或 IBIS-AMI 合规签核",
        },
        "builtin_v18": {
            "si_mtl": {"module": "scripts/si_mtl.py", "what": "多导体 2D 准静态场解（铜厚/阻焊/多介质、差分对、多攻击线串扰）",
                       "optional": "numpy（缺失自动纯 Python 回退，网格≤5）"},
            "si_ibis": {"module": "scripts/si_ibis.py", "what": "IBIS 解析 + 线性化等效 + 内置行波法 / ngspice / LTspice 瞬态桥接",
                        "optional": "ngspice 47（ngspice_con -b）或 LTspice（LTspice.exe -b，免费闭源需本机安装）"},
            "si_rf": {"module": "scripts/si_rf.py", "what": "Touchstone 频域指标 + TDR（S11 加窗 IFFT 阶跃）",
                      "optional": "scikit-rf（读文件与互校）/ numpy（FFT）；均缺时纯标准库回退"},
            "si_baseline": {"module": "scripts/si_baseline.py", "what": "误差带基准检查（si_golden.json 闭式解/恒等式锚点）"},
        },
        "engines": found,
    }


# ===================================================================== HyperLynx 报告桥接
REPORT_PATTERNS = [
    ("impedance_ohm", r"(?:Z0|Impedance|特征阻抗)[^\n]{0,40}?(\d+(?:\.\d+)?)\s*(?:Ω|ohm)", "Ω"),
    ("insertion_loss_db", r"(?:Insertion\s*Loss|插损)[^\n]{0,40}?(-?\d+(?:\.\d+)?)\s*dB", "dB"),
    ("next_pct", r"(?:NEXT|近端串扰)[^\n]{0,40}?(\d+(?:\.\d+)?)\s*%", "%"),
    ("fext_pct", r"(?:FEXT|远端串扰)[^\n]{0,40}?(\d+(?:\.\d+)?)\s*%", "%"),
    ("eye_height", r"(?:Eye\s*Height|眼高)[^\n]{0,40}?(\d+(?:\.\d+)?)\s*(mV|V|UI)?", "eye"),
    ("eye_width", r"(?:Eye\s*Width|眼宽)[^\n]{0,40}?(\d+(?:\.\d+)?)\s*(ps|ns|UI)?", "eye"),
    ("ir_drop", r"(?:IR\s*Drop|压降)[^\n]{0,40}?(\d+(?:\.\d+)?)\s*(mV|V|%)?", "drop"),
    ("pdn_impedance", r"(?:PDN\s*Impedance|目标阻抗)[^\n]{0,40}?(\d+(?:\.\d+)?)\s*(mΩ|Ω|ohm)", "Ω"),
    ("violation_count", r"(?:Violations?|违规|Fail(?:ed)?)\s*[:=]?\s*(\d+)", "count"),
]


def bridge_engine_report(path, engine="hyperlynx"):
    """从外部引擎导出的 HTML/TXT 报告中提取定量指标（只读，不判 PASS）。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        raw = f.read()
    text = re.sub(r"<[^>]+>", " ", raw)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    metrics = []
    for key, pat, kind in REPORT_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if not m:
            continue
        val = float(m.group(1))
        unit = (m.group(2) or "") if m.lastindex and m.lastindex >= 2 else ""
        metrics.append({
            "metric": key, "value": val, "unit": unit,
            "evidence_line": next((ln for ln in lines if m.group(0) in ln), m.group(0))[:200],
        })
    out = {
        "engine": engine, "source_file": os.path.basename(path),
        "status": "bridge_parsed_requires_engineer_review" if metrics else "not_applicable",
        "metrics": metrics,
        "reason": None if metrics else "未识别到可量化指标；不得把报告当作 PASS",
        "disclaimer": "仅提取原文数值与证据行，不代替 G3 场求解或 G4 实测；阈值判定需结合接口档案由工程师确认",
    }
    findings = []
    for mt in metrics:
        if mt["metric"] == "violation_count" and mt["value"] > 0:
            findings.append(finding(
                "P0", "EXTERNAL_REPORT_VIOLATIONS",
                "%s 报告违规 %d 项" % (engine, int(mt["value"])),
                "si_engines.bridge_engine_report", "按原报告逐条定位整改并复跑引擎",
                "外部引擎报告", metrics=mt))
        if mt["metric"] == "next_pct" and mt["value"] > 10.0:
            findings.append(finding(
                "P1", "EXTERNAL_NEXT_HIGH",
                "%s 报告 NEXT %.1f%% >10%% 经验预算" % (engine, mt["value"]),
                "si_engines.bridge_engine_report", "加大间距/缩短并行/改带状线；以仿真复核",
                "外部引擎报告", metrics=mt))
        if mt["metric"] == "eye_height" and mt["unit"].lower() == "ui" and mt["value"] < 0.5:
            findings.append(finding(
                "P0", "EXTERNAL_EYE_LOW",
                "%s 报告眼高 %.3f UI <0.50 UI" % (engine, mt["value"]),
                "si_engines.bridge_engine_report", "调整通道/端接/均衡后复验",
                "外部引擎报告", metrics=mt))
    return out, findings


# ===================================================================== CLI
def _summary(out):
    lines = ["=== SI ENGINES: %s ===" % out.get("command")]
    for k, v in out.items():
        if k in ("command", "findings", "metrics", "engines"):
            continue
        if isinstance(v, (dict, list)):
            lines.append("[%s] %s" % (k, json.dumps(v, ensure_ascii=False)))
        else:
            lines.append("[%s] %s" % (k, v))
    for key, e in (out.get("engines") or {}).items():
        lines.append("  [%s] %-18s %s%s" % ("可用" if e.get("available") else "不可用", key, e.get("name", ""),
                                           ("｜" + e["note"]) if e.get("note") else ""))
    if "metrics" in out:
        for mt in out["metrics"]:
            lines.append("  指标 %s = %s %s | 证据: %s" % (
                mt["metric"], mt["value"], mt.get("unit", ""), mt.get("evidence_line", "")))
    for f in out.get("findings", []):
        lines.append("  [%s/%s] %s: %s | 整改: %s" % (
            f["severity"], f["basis"], f["code"], f["detail"], f["action"]))
    return "\n".join(lines)


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="内置 G3-lite 数值仿真与外部 SI/PI 引擎桥接")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("detect", help="只读探测本机可用 SI/PI 引擎与能力边界")

    p = sub.add_parser("channel", help="2D 场解 Z0 + 频变 RLGC + 阶跃/眼高估算")
    p.add_argument("--w-mm", type=float, required=True)
    p.add_argument("--h-mm", type=float, required=True)
    p.add_argument("--er", type=float, default=4.4)
    p.add_argument("--mode", choices=["microstrip", "stripline"], default="microstrip")
    p.add_argument("--length-mm", type=float, required=True)
    p.add_argument("--t-mm", type=float, default=0.035)
    p.add_argument("--tan-delta", type=float, default=0.02)
    p.add_argument("--roughness", type=float, default=1.0)
    p.add_argument("--rt-ns", type=float, default=None)
    p.add_argument("--bit-rate-gbps", type=float, default=None)
    p.add_argument("--target-z0", type=float, default=None)
    p.add_argument("--max-loss-db", type=float, default=None)

    p = sub.add_parser("pdn", help="PDN 阻抗谱与反谐振峰")
    p.add_argument("--caps", required=True, help="电容 JSON 数组文件或 JSON 字符串")
    p.add_argument("--plane-cap-pf", type=float, default=0.0)
    p.add_argument("--vrm-r-ohm", type=float, default=0.05)
    p.add_argument("--vrm-l-nh", type=float, default=5.0)
    p.add_argument("--delta-v", type=float, default=0.05)
    p.add_argument("--delta-i", type=float, default=2.0)

    p = sub.add_parser("via", help="过孔残桩谐振与时延")
    p.add_argument("--stub-mm", type=float, required=True)
    p.add_argument("--er", type=float, default=4.4)
    p.add_argument("--rt-ns", type=float, default=None)
    p.add_argument("--bit-rate-gbps", type=float, default=None)
    p.add_argument("--max-stub-mm", type=float, default=None)

    p = sub.add_parser("touchstone", help="解析 .s2p 并估算插损/回损/眼高")
    p.add_argument("s2p")
    p.add_argument("--rt-ns", type=float, default=None)
    p.add_argument("--bit-rate-gbps", type=float, default=None)
    p.add_argument("--max-loss-db", type=float, default=None)
    p.add_argument("--net", default=None)

    p = sub.add_parser("bridge", help="解析 HyperLynx 等外部引擎报告数值")
    p.add_argument("report")
    p.add_argument("--engine", default="hyperlynx")

    a = ap.parse_args()
    try:
        out = {"command": a.cmd, "findings": []}
        if a.cmd == "detect":
            out.update(detect_engines())
        elif a.cmd == "channel":
            fd = field_solve_z0(a.w_mm, a.h_mm, a.er, a.mode)
            ch, fs = rlgc_channel(fd["z0_ohm"], fd["eeff"], a.length_mm, a.w_mm, a.t_mm,
                                  a.tan_delta, a.roughness, a.rt_ns, a.bit_rate_gbps,
                                  a.target_z0, a.max_loss_db, a.mode)
            out["field"] = fd
            out["channel"] = ch
            out["findings"] = fs
        elif a.cmd == "pdn":
            caps = json.loads(a.caps) if a.caps.strip().startswith("[") else json.load(open(a.caps, encoding="utf-8"))
            prof, fs = pdn_profile(caps, a.plane_cap_pf, a.vrm_r_ohm, a.vrm_l_nh,
                                   a.delta_v, a.delta_i)
            out["pdn"] = prof
            out["findings"] = fs
        elif a.cmd == "via":
            r, fs = via_stub(a.stub_mm, a.er, a.rt_ns, a.bit_rate_gbps, a.max_stub_mm)
            out["via_stub"] = r
            out["findings"] = fs
        elif a.cmd == "touchstone":
            r, fs = analyze_touchstone(a.s2p, a.rt_ns, a.bit_rate_gbps, a.max_loss_db, a.net)
            out["touchstone"] = r
            out["findings"] = fs
        elif a.cmd == "bridge":
            r, fs = bridge_engine_report(a.report, a.engine)
            out["bridge"] = r
            out["findings"] = fs
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print("输入错误:", e, file=sys.stderr)
        return 1
    print(_summary(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
