#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""si_mtl.py — 多导体 2D 准静态场解（有限铜厚 / 阻焊 / 多层介质）与多攻击线串扰（v1.8.0）

与 si_engines.field_solve_z0 的关系：
  field_solve_z0 只支持单线、零厚度、单一介质（v1.6 基线，保留兼容）；
  本模块用非均匀网格有限差分 + 能量法求 Maxwell 电容矩阵 C 与真空电容矩阵 C0：
      L = μ0 ε0 · C0⁻¹                      （准 TEM 多导体传输线）
      Zc = L^½ · (L^½ C L^½)^(-½) · L^½      （特征阻抗矩阵）
  再由 C / C0 得 εeff、时延、奇偶模与串扰耦合系数。

支持的几何：
  - microstrip：基板（h, εr）+ 有限厚度铜箔（t）+ 阻焊（厚度 mask、εr）+ 空气；
  - stripline ：h 为上下参考面总间距（b），铜箔居中、厚度 t，介质均匀 εr；
  - N 导体：单线 / 差分对（偶模 Ze、奇模 Zo、Zdiff=2Zo、Zcommon=Ze/2）/ 多攻击线串扰。

串扰公式（弱耦合、含饱和判据，依据 Bogatin / Samtec / NovaSolver 公开材料）：
  kC = |Cij| / sqrt(Cii·Cjj)，kL = |Lij| / sqrt(Lii·Ljj)
  NEXT_sat = ¼ (kC + kL)，FEXT_sat = ¼ |kL − kC|（Kf = ½(kC−kL)，V_FEXT = Kf·TD/tr，TD ≥ tr/2 饱和）
  带状线均匀介质时 kC = kL → FEXT≈0（可用作自检）。

诚实边界：
  - 准静态 2D（不含量化色散/辐射/玻纤各向异性/表面粗糙度）；
  - 串扰为一阶弱耦合 + 饱和因子，不含反射、损耗、多线强耦合时域波形；
  - 导体截面为矩形（未做梯形侧蚀）；精度验证见 selftest_mtl.py 与 si_baseline.py。
"""
import argparse
import json
import math
import sys

EPS0 = 8.854187817e-12
MU0 = 4.0e-7 * math.pi
C0 = 299792458.0

try:
    import numpy as _np
except Exception:  # pragma: no cover
    _np = None


def _utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass


def _r(x, n=3):
    return None if x is None else round(float(x), n)


# ===================================================================== 网格
def _air_points(near, far, first, ratio):
    """从 near 向 far 按首步 first、每次 ×ratio 生成严格在 (near, far] 的节点。"""
    sgn = 1.0 if far > near else -1.0
    pts = []
    cur = near
    step = max(first, 1e-9)
    guard = 0
    while abs(far - cur) > step * 1.05 and guard < 200:
        cur += sgn * step
        pts.append(cur)
        step *= ratio
        guard += 1
    pts.append(far)
    return pts


def _subdivide(a, b, step, min_cells=1):
    """(a, b] 区间均匀细分，返回不含 a、含 b 的节点列表。"""
    if b <= a + 1e-15:
        return []
    n = max(min_cells, int(math.ceil((b - a) / max(step, 1e-9) - 1e-9)))
    return [a + (b - a) * k / n for k in range(1, n + 1)]


def _uniq_sorted(vals, tol=1e-9):
    out = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def _build_domain(spans, mode, h_mm, t_mm, mask_mm, cells):
    """非均匀网格：细区覆盖导体与间距，外侧按 1.45 比例拉伸到远场边界。"""
    w_min = min(s[1] - s[0] for s in spans)
    base = max(1e-3, min(h_mm, w_min))
    step = base / max(3.0, float(cells))
    x_lo = min(s[0] for s in spans)
    x_hi = max(s[1] for s in spans)
    x_lim = max(abs(x_lo), abs(x_hi)) + 2.0 * h_mm
    x_far = x_lim + max(5.0 * h_mm, 1.0)

    edges = _uniq_sorted([s[0] for s in spans] + [s[1] for s in spans])
    bps = _uniq_sorted([-x_lim] + [e for e in edges if -x_lim + 1e-9 < e < x_lim - 1e-9] + [x_lim])
    fine = []
    prev = bps[0]
    for bp in bps[1:]:
        fine += _subdivide(prev, bp, step, 1)
        prev = bp
    left = list(reversed(_air_points(-x_lim, -x_far, step, 1.45)))
    right = _air_points(x_lim, x_far, step, 1.45)
    xs = left + [bps[0]] + fine + right

    if mode == "microstrip":
        cu0 = h_mm
        cu1 = h_mm + max(t_mm, 0.0)
        mask_top = cu1 + max(mask_mm, 0.0)
        y_far = mask_top + max(5.0 * h_mm, 1.0)
        ys = [0.0]
        ys += _subdivide(0.0, h_mm, step, max(4, int(cells)))
        if cu1 > cu0 + 1e-12:
            ys += _subdivide(cu0, cu1, cu1 - cu0, max(2, int(cells) // 4))
        if mask_mm > 1e-12:
            ys += _subdivide(cu1, mask_top, mask_mm, max(1, int(round(mask_mm / step))))
        ys += _air_points(ys[-1], y_far, step * 1.4, 1.45)
    else:  # stripline：h_mm 为上下参考面总间距 b，导体居中
        mid = 0.5 * h_mm
        cu0 = mid - 0.5 * max(t_mm, 0.0)
        cu1 = mid + 0.5 * max(t_mm, 0.0)
        half_n = max(4, int(cells * 0.75))
        ys = [0.0]
        ys += _subdivide(0.0, cu0, step, half_n)
        if cu1 > cu0 + 1e-12:
            ys += _subdivide(cu0, cu1, cu1 - cu0, max(2, int(cells) // 4))
        ys += _subdivide(cu1, h_mm, step, half_n)
    return xs, ys, cu0, cu1


def _weights_lists(xs, ys, E):
    """非结构网格有限体积权重：wE/wW/wN/wS 对应东/西/北/南邻居。"""
    ny, nx = len(ys), len(xs)
    dx = [xs[i + 1] - xs[i] for i in range(nx - 1)]
    dy = [ys[j + 1] - ys[j] for j in range(ny - 1)]
    dxn = [0.5 * ((dx[i - 1] if i > 0 else 0.0) + (dx[i] if i < nx - 1 else 0.0)) for i in range(nx)]
    dyn = [0.5 * ((dy[j - 1] if j > 0 else 0.0) + (dy[j] if j < ny - 1 else 0.0)) for j in range(ny)]
    EE = [[0.0] * (nx - 1) for _ in range(ny)]
    for j in range(ny):
        for i in range(nx - 1):
            if j == 0:
                EE[j][i] = E[0][i]
            elif j == ny - 1:
                EE[j][i] = E[ny - 2][i]
            else:
                EE[j][i] = 0.5 * (E[j - 1][i] + E[j][i])
    NN = [[0.0] * nx for _ in range(ny - 1)]
    for j in range(ny - 1):
        for i in range(nx):
            if i == 0:
                NN[j][i] = E[j][0]
            elif i == nx - 1:
                NN[j][i] = E[j][nx - 2]
            else:
                NN[j][i] = 0.5 * (E[j][i - 1] + E[j][i])
    wE = [[0.0] * nx for _ in range(ny)]
    wW = [[0.0] * nx for _ in range(ny)]
    wN = [[0.0] * nx for _ in range(ny)]
    wS = [[0.0] * nx for _ in range(ny)]
    for j in range(ny):
        for i in range(nx):
            if i < nx - 1:
                wE[j][i] = EE[j][i] * dyn[j] / dx[i]
            if i > 0:
                wW[j][i] = EE[j][i - 1] * dyn[j] / dx[i - 1]
            if j < ny - 1:
                wN[j][i] = NN[j][i] * dxn[i] / dy[j]
            if j > 0:
                wS[j][i] = NN[j - 1][i] * dxn[i] / dy[j - 1]
    return wE, wW, wN, wS


def _solve_pure(xs, ys, wE, wW, wN, wS, fixed_mask, fixed_val, omega=1.85, max_iters=600, tol=1e-6):
    ny, nx = len(ys), len(xs)
    W = nx + 2
    V = [0.0] * ((ny + 2) * W)
    nodes = []
    for j in range(ny):
        for i in range(nx):
            k = (j + 1) * W + (i + 1)
            if fixed_mask[j][i]:
                V[k] = fixed_val[j][i]
            else:
                ws = wE[j][i] + wW[j][i] + wN[j][i] + wS[j][i]
                if ws > 0.0:
                    nodes.append((k, wE[j][i], wW[j][i], wN[j][i], wS[j][i], 1.0 / ws))
    dmax = 0.0
    it = 0
    for it in range(1, max_iters + 1):
        dmax = 0.0
        for k, we, ww, wn, wsd, inv in nodes:
            nv = (we * V[k + 1] + ww * V[k - 1] + wn * V[k + W] + wsd * V[k - W]) * inv
            old = V[k]
            upd = old + omega * (nv - old)
            d = upd - old
            if d < 0:
                d = -d
            if d > dmax:
                dmax = d
            V[k] = upd
        if dmax < tol:
            break
    out = [[V[(j + 1) * W + (i + 1)] for i in range(nx)] for j in range(ny)]
    return out, it, dmax


def _solve_np(xs, ys, wE, wW, wN, wS, fixed_mask, fixed_val, omega=1.88, max_iters=1600, tol=1e-6):
    np = _np
    ny, nx = len(ys), len(xs)
    wsum = wE + wW + wN + wS
    fixed = np.array(fixed_mask, dtype=bool)
    V = np.array(fixed_val, dtype=float)
    V[~fixed] = 0.0
    free = (~fixed) & (wsum > 0.0)
    rb = ((np.arange(ny)[:, None] + np.arange(nx)[None, :]) % 2) == 0
    num = np.empty((ny, nx))
    dmax = 0.0
    it = 0
    for it in range(1, max_iters + 1):
        dmax = 0.0
        for col in (rb, ~rb):
            num[:] = 0.0
            num[:, :-1] += wE[:, :-1] * V[:, 1:]
            num[:, 1:] += wW[:, 1:] * V[:, :-1]
            num[:-1, :] += wN[:-1, :] * V[1:, :]
            num[1:, :] += wS[1:, :] * V[:-1, :]
            upd = free & col
            if not upd.any():
                continue
            newv = num[upd] / wsum[upd]
            d = float(np.max(np.abs(newv - V[upd])))
            if d > dmax:
                dmax = d
            V[upd] = (1.0 - omega) * V[upd] + omega * newv
        if dmax < tol:
            break
    return V, it, dmax


def _energy_np(V, wE, wN):
    """面通量能量：E = ½ ε0 Σ_faces w·(ΔV)²（与有限体积刚度矩阵一致）。"""
    dvx = V[:, 1:] - V[:, :-1]
    dvy = V[1:, :] - V[:-1, :]
    e = 0.5 * EPS0 * (float(_np.sum(wE[:, :-1] * dvx * dvx)) + float(_np.sum(wN[:-1, :] * dvy * dvy)))
    return e, dvx, dvy


def _energy_pure(V, wE, wN):
    ny, nx = len(V), len(V[0])
    dvx = [[V[j][i + 1] - V[j][i] for i in range(nx - 1)] for j in range(ny)]
    dvy = [[V[j + 1][i] - V[j][i] for i in range(nx)] for j in range(ny - 1)]
    s = 0.0
    for j in range(ny):
        for i in range(nx - 1):
            s += wE[j][i] * dvx[j][i] * dvx[j][i]
    for j in range(ny - 1):
        for i in range(nx):
            s += wN[j][i] * dvy[j][i] * dvy[j][i]
    return 0.5 * EPS0 * s, dvx, dvy


def _cross_np(d1, d2, wE, wN):
    return EPS0 * (float(_np.sum(wE[:, :-1] * d1[0] * d2[0])) + float(_np.sum(wN[:-1, :] * d1[1] * d2[1])))


def _cross_pure(d1, d2, wE, wN):
    ny = len(d1[0])
    nx = len(d1[0][0]) + 1
    s = 0.0
    for j in range(ny):
        for i in range(nx - 1):
            s += wE[j][i] * d1[0][j][i] * d2[0][j][i]
    for j in range(ny - 1):
        for i in range(nx):
            s += wN[j][i] * d1[1][j][i] * d2[1][j][i]
    return EPS0 * s


def _capacitance_matrices(spans, mode, h_mm, er, t_mm, mask_mm, mask_er,
                          quality="auto", backend="auto"):
    """求 Maxwell 电容矩阵 C（含介质）与真空矩阵 C0（F/m）。"""
    if backend == "auto":
        backend = "numpy" if _np is not None else "pure"
    if backend == "numpy" and _np is None:
        backend = "pure"
    cells = {"fast": 5, "auto": 8, "fine": 12, "ultra": 18}.get(quality, 8)
    if backend == "pure":
        cells = min(cells, 5)
    xs, ys, cu0, cu1 = _build_domain(spans, mode, h_mm, t_mm, mask_mm, cells)
    nx, ny = len(xs), len(ys)

    # 固定节点：参考面 + 全部导体
    fixed = [[False] * nx for _ in range(ny)]
    if mode == "stripline":
        for i in range(nx):
            fixed[0][i] = True
            fixed[ny - 1][i] = True
    else:
        for i in range(nx):
            fixed[0][i] = True
    cond_nodes = []
    for (x0, x1) in spans:
        lst = []
        for j, y in enumerate(ys):
            if cu0 - 1e-9 <= y <= cu1 + 1e-9:
                for i, x in enumerate(xs):
                    if x0 - 1e-9 <= x <= x1 + 1e-9:
                        lst.append((j, i))
        if not lst:
            raise ValueError("导体宽度小于网格分辨率，无法落点：请提高 quality 或检查几何")
        for (j, i) in lst:
            fixed[j][i] = True
        cond_nodes.append(lst)

    # 单元介电常数（按单元中心 y 分层）
    def _er_cell(yc):
        if mode == "stripline":
            return er
        if yc <= h_mm + 1e-12:
            return er
        if mask_mm > 1e-12 and yc <= h_mm + max(t_mm, 0.0) + mask_mm + 1e-12:
            return mask_er
        return 1.0

    E_real = [[_er_cell(0.5 * (ys[j] + ys[j + 1])) for _ in range(nx - 1)] for j in range(ny - 1)]
    E_vac = [[1.0] * (nx - 1) for _ in range(ny - 1)]

    def _run(E_cells, tol):
        n = len(spans)
        fields = []
        wE, wW, wN, wS = _weights_lists(xs, ys, E_cells)
        if backend == "numpy":
            wEn = _np.array(wE, dtype=float)
            wWn = _np.array(wW, dtype=float)
            wNn = _np.array(wN, dtype=float)
            wSn = _np.array(wS, dtype=float)
        for k in range(n):
            if backend == "numpy":
                fv = _np.zeros((ny, nx))
                for (j, i) in cond_nodes[k]:
                    fv[j, i] = 1.0
                V, it, d = _solve_np(xs, ys, wEn, wWn, wNn, wSn, fixed, fv, tol=tol)
                en, dvx, dvy = _energy_np(V, wEn, wNn)
                fields.append({"energy": en, "dv": (dvx, dvy)})
            else:
                fv = [[0.0] * nx for _ in range(ny)]
                for (j, i) in cond_nodes[k]:
                    fv[j][i] = 1.0
                V, it, d = _solve_pure(xs, ys, wE, wW, wN, wS, fixed, fv, tol=tol)
                en, dvx, dvy = _energy_pure(V, wE, wN)
                fields.append({"energy": en, "dv": (dvx, dvy)})
            fields[-1].update({"iters": it, "delta": d})
        C = [[0.0] * n for _ in range(n)]
        for a in range(n):
            C[a][a] = 2.0 * fields[a]["energy"]
            for b in range(a + 1, n):
                if backend == "numpy":
                    c = _cross_np(fields[a]["dv"], fields[b]["dv"], wEn, wNn)
                else:
                    c = _cross_pure(fields[a]["dv"], fields[b]["dv"], wE, wN)
                C[a][b] = C[b][a] = c
        return C, fields

    C_real, fr = _run(E_real, 6e-7)
    C_vac, fv = _run(E_vac, 6e-7)
    iters = max(f["iters"] for f in fr + fv)
    delta = max(f["delta"] for f in fr + fv)
    return {
        "C": C_real, "C0": C_vac, "xs": xs, "ys": ys, "cu": (cu0, cu1),
        "grid": {"nx": nx, "ny": ny, "cells_per_min_dim": cells},
        "backend": backend, "iterations": iters, "delta": delta,
        "converged": delta < 6e-6,
        "warnings": ([] if backend == "numpy" else ["pure 后端：网格较粗（cells≤5）且收敛较慢，结果精度略降"]),
    }


# ===================================================================== 矩阵工具
def _mat_inv(A):
    n = len(A)
    M = [list(map(float, A[i])) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-18:
            raise ValueError("矩阵奇异")
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        M[col] = [v / pv for v in M[col]]
        for r in range(n):
            if r != col and M[r][col] != 0.0:
                f = M[r][col]
                M[r] = [a - f * b for a, b in zip(M[r], M[col])]
    return [row[n:] for row in M]


def _mat_mul(A, B):
    n, m, p = len(A), len(B), len(B[0])
    return [[sum(A[i][k] * B[k][j] for k in range(m)) for j in range(p)] for i in range(n)]


def _jacobi_eig(A, tol=1e-13, max_sweeps=80):
    """对称矩阵 Jacobi 特征分解（先按元素量级归一化，避免 pF 级矩阵被误判收敛）。"""
    n = len(A)
    a = [list(map(float, row)) for row in A]
    scale = max(abs(a[i][j]) for i in range(n) for j in range(n))
    if scale <= 0.0:
        return [0.0] * n, [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    a = [[v / scale for v in row] for row in a]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for _ in range(max_sweeps):
        off = sum(a[i][j] ** 2 for i in range(n) for j in range(n) if i != j)
        if off < tol:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                if abs(a[p][q]) < 1e-16:
                    continue
                theta = (a[q][q] - a[p][p]) / (2.0 * a[p][q])
                t = (1.0 if theta >= 0 else -1.0) / (abs(theta) + math.sqrt(theta * theta + 1.0))
                c = 1.0 / math.sqrt(t * t + 1.0)
                s = t * c
                for k in range(n):
                    akp, akq = a[k][p], a[k][q]
                    a[k][p] = c * akp - s * akq
                    a[k][q] = s * akp + c * akq
                for k in range(n):
                    apk, aqk = a[p][k], a[q][k]
                    a[p][k] = c * apk - s * aqk
                    a[q][k] = s * apk + c * aqk
                for k in range(n):
                    vkp, vkq = v[k][p], v[k][q]
                    v[k][p] = c * vkp - s * vkq
                    v[k][q] = s * vkp + c * vkq
    return [a[i][i] * scale for i in range(n)], v


def _sym_pow(A, power):
    """对称正定矩阵的 sgn(A)·|A|^power（power=0.5 / -0.5）。"""
    vals, vec = _jacobi_eig(A)
    n = len(A)
    for i, lam in enumerate(vals):
        if lam < 0 and power < 0:
            raise ValueError("矩阵非正定，无法求负幂")
    D = [0.0] * n
    for i, lam in enumerate(vals):
        D[i] = (abs(lam) ** power) if power != 0.5 else (lam ** 0.5 if lam > 0 else 0.0)
    # A^p = V D V^T
    return [[sum(vec[i][k] * D[k] * vec[j][k] for k in range(n)) for j in range(n)] for i in range(n)]


def _line_params(C, C0m):
    """由 C、C0 求 L、Zc 与每线 εeff。"""
    n = len(C)
    L = [[MU0 * EPS0 * x for x in row] for row in _mat_inv(C0m)]
    Lhalf = [[math.sqrt(MU0 * EPS0) * x for x in row] for row in _sym_pow(C0m, -0.5)]
    A = _mat_mul(_mat_mul(Lhalf, C), Lhalf)
    Ainvh = _sym_pow(A, -0.5)
    Zc = _mat_mul(_mat_mul(Lhalf, Ainvh), Lhalf)
    if C0m[0][0] <= 0:
        raise ValueError("真空电容矩阵异常")
    eeff = [C[i][i] / C0m[i][i] for i in range(n)]
    return {"L": L, "Zc": Zc, "eeff": eeff}


def _matrix_summary(res, C, C0m, lp):
    n = len(C)
    return {
        "n_conductors": n,
        "C_pf_per_m": [[_r(v * 1e12, 3) for v in row] for row in C],
        "C0_pf_per_m": [[_r(v * 1e12, 3) for v in row] for row in C0m],
        "L_nh_per_m": [[_r(v * 1e9, 4) for v in row] for row in lp["L"]],
        "Zc_ohm": [[_r(v, 2) for v in row] for row in lp["Zc"]],
        "eeff_by_line": [_r(v, 4) for v in lp["eeff"]],
        "grid": res["grid"], "backend": res["backend"], "iterations": res["iterations"],
        "converged": res["converged"],
        "warnings": res["warnings"],
        "method": "非均匀网格 2D 有限差分/有限体积准静态场解 + 能量法电容矩阵（含有限铜厚/阻焊/多层介质）",
    }


# ===================================================================== 单线
def analyze_single(w_mm, h_mm, er=4.4, t_mm=0.035, mask_mm=0.0, mask_er=3.3,
                   mode="microstrip", quality="auto", backend="auto"):
    """单线 2D 场解：Z0、εeff、td、C。stripline 时 h_mm 为上下参考面总间距 b。"""
    if w_mm <= 0 or h_mm <= 0 or er < 1.0:
        raise ValueError("w_mm / h_mm 必须为正且 er >= 1")
    spans = [(-w_mm / 2.0, w_mm / 2.0)]
    res = _capacitance_matrices(spans, mode, h_mm, er, t_mm, mask_mm, mask_er, quality, backend)
    C = res["C"][0][0]
    C0m = res["C0"][0][0]
    eeff = C / C0m
    z0 = 1.0 / (C0 * math.sqrt(C * C0m))
    out = {
        "mode": mode, "w_mm": w_mm, "h_mm": h_mm, "er": er, "t_mm": t_mm,
        "mask_mm": mask_mm, "mask_er": (mask_er if mask_mm > 0 else None),
        "z0_ohm": _r(z0, 2), "eeff": _r(eeff, 4),
        "td_ps_per_mm": _r(math.sqrt(eeff) / C0 * 1e9, 3),
        "c_pf_per_m": _r(C * 1e12, 3), "c0_pf_per_m": _r(C0m * 1e12, 3),
        "l_nh_per_m": _r(MU0 * EPS0 / C0m * 1e9, 4),
    }
    out.update(_matrix_summary(res, [[C]], [[C0m]], _line_params([[C]], [[C0m]])))
    # 单线时 _line_params 结果是一致的（Z0 = sqrt(L/C)），保留顶层字段
    return out


# ===================================================================== 差分对 / 耦合对
def analyze_pair(w_mm, gap_mm, h_mm, er=4.4, t_mm=0.035, mask_mm=0.0, mask_er=3.3,
                 mode="microstrip", length_mm=None, rt_ps=None, quality="auto", backend="auto"):
    """对称耦合对：偶/奇模阻抗、Zdiff、Zcommon、εeff、kC/kL、NEXT/FEXT 饱和系数。"""
    if w_mm <= 0 or gap_mm <= 0 or h_mm <= 0 or er < 1.0:
        raise ValueError("w_mm / gap_mm / h_mm 必须为正且 er >= 1")
    spans = [(-w_mm - gap_mm / 2.0, -gap_mm / 2.0), (gap_mm / 2.0, w_mm + gap_mm / 2.0)]
    res = _capacitance_matrices(spans, mode, h_mm, er, t_mm, mask_mm, mask_er, quality, backend)
    C, C0m = res["C"], res["C0"]
    lp = _line_params(C, C0m)
    zc = lp["Zc"]
    z11 = 0.5 * (zc[0][0] + zc[1][1])
    z12 = 0.5 * (zc[0][1] + zc[1][0])
    ze = z11 + z12
    zo = z11 - z12
    c_even = C[0][0] + C[0][1]
    c_odd = C[0][0] - C[0][1]
    c0_even = C0m[0][0] + C0m[0][1]
    c0_odd = C0m[0][0] - C0m[0][1]
    eeff_e = c_even / c0_even
    eeff_o = c_odd / c0_odd
    kc = abs(C[0][1]) / math.sqrt(C[0][0] * C[1][1])
    kl = abs(lp["L"][0][1]) / math.sqrt(lp["L"][0][0] * lp["L"][1][1])
    next_sat = 0.25 * (kc + kl)
    fext_sat = 0.25 * abs(kl - kc)
    out = {
        "mode": mode, "w_mm": w_mm, "gap_mm": gap_mm, "h_mm": h_mm, "er": er,
        "t_mm": t_mm, "mask_mm": mask_mm, "mask_er": (mask_er if mask_mm > 0 else None),
        "z_even_ohm": _r(ze, 2), "z_odd_ohm": _r(zo, 2),
        "zdiff_ohm": _r(2.0 * zo, 2), "zcommon_ohm": _r(ze / 2.0, 2),
        "eeff_even": _r(eeff_e, 4), "eeff_odd": _r(eeff_o, 4),
        "td_even_ps_per_mm": _r(math.sqrt(eeff_e) / C0 * 1e9, 3),
        "td_odd_ps_per_mm": _r(math.sqrt(eeff_o) / C0 * 1e9, 3),
        "k_c": _r(kc, 4), "k_l": _r(kl, 4),
        "next_sat_pct": _r(next_sat * 100.0, 2), "fext_sat_pct": _r(fext_sat * 100.0, 2),
        "fext_kf_pct": _r(0.5 * (kc - kl) * 100.0, 2),
        "crosstalk_method": "弱耦合近似：NEXT_sat=¼(kC+kL)，FEXT_sat=¼|kL−kC|（TD≥RT/2 饱和）",
    }
    if length_mm and rt_ps:
        td = length_mm * math.sqrt(eeff_o) / C0 * 1e9
        fac = min(1.0, 2.0 * td / max(rt_ps, 1e-9))
        out.update({
            "length_mm": length_mm, "rt_ps": rt_ps, "td_odd_ps": _r(td, 1),
            "sat_factor": _r(fac, 3), "fext_kf_pct": _r(0.5 * (kc - kl) * 100.0, 2),
            "next_pct": _r(next_sat * fac * 100.0, 2),
            "fext_pct": _r(fext_sat * fac * 100.0, 2),
        })
    out.update(_matrix_summary(res, C, C0m, lp))
    return out


# ===================================================================== 多攻击线串扰
def analyze_xtalk(widths_mm, gaps_mm, victim=0, h_mm=0.21, er=4.4, t_mm=0.035,
                  mask_mm=0.0, mask_er=3.3, mode="microstrip", length_mm=None,
                  rt_ps=None, quality="auto", backend="auto"):
    """多攻击线（victim + 若干 aggressor）串扰：逐线 kC/kL 与最坏线性叠加。"""
    n = len(widths_mm)
    if n < 2 or len(gaps_mm) != n - 1:
        raise ValueError("需要 >=2 条线，gaps_mm 长度 = 线数 − 1")
    if victim < 0 or victim >= n:
        raise ValueError("victim 索引越界")
    spans = []
    cursor = 0.0
    for i in range(n):
        spans.append((cursor, cursor + widths_mm[i]))
        cursor += widths_mm[i]
        if i < n - 1:
            cursor += gaps_mm[i]
    mid = 0.5 * (spans[0][0] + spans[-1][1])
    spans = [(a - mid, b - mid) for (a, b) in spans]
    res = _capacitance_matrices(spans, mode, h_mm, er, t_mm, mask_mm, mask_er, quality, backend)
    C, C0m = res["C"], res["C0"]
    lp = _line_params(C, C0m)
    L = lp["L"]
    eeff_v = C[victim][victim] / C0m[victim][victim]
    td = None
    fac = None
    if length_mm and rt_ps:
        td = length_mm * math.sqrt(eeff_v) / C0 * 1e9
        fac = min(1.0, 2.0 * td / max(rt_ps, 1e-9))
    aggs = []
    next_total = 0.0
    fext_total = 0.0
    for j in range(n):
        if j == victim:
            continue
        kc = abs(C[victim][j]) / math.sqrt(C[victim][victim] * C[j][j])
        kl = abs(L[victim][j]) / math.sqrt(L[victim][victim] * L[j][j])
        next_sat = 0.25 * (kc + kl)
        fext_sat = 0.25 * abs(kl - kc)
        scale = fac if fac is not None else 1.0
        next_total += next_sat * scale
        fext_total += fext_sat * scale
        aggs.append({
            "index": j, "width_mm": widths_mm[j],
            "gap_mm": (min(abs(spans[victim][0] - spans[j][1]), abs(spans[j][0] - spans[victim][1]))
                       if j != victim else 0.0),
            "k_c": _r(kc, 4), "k_l": _r(kl, 4),
            "next_sat_pct": _r(next_sat * 100.0, 2), "fext_sat_pct": _r(fext_sat * 100.0, 2),
            "next_pct": _r(next_sat * scale * 100.0, 2),
            "fext_pct": _r(fext_sat * scale * 100.0, 2),
        })
    aggs.sort(key=lambda a: -a["next_pct"])
    out = {
        "mode": mode, "n_lines": n, "victim": victim, "h_mm": h_mm, "er": er,
        "t_mm": t_mm, "mask_mm": mask_mm, "widths_mm": list(widths_mm), "gaps_mm": list(gaps_mm),
        "eeff_victim": _r(eeff_v, 4),
        "aggressors": aggs,
        "next_total_pct": _r(next_total * 100.0, 2),
        "fext_total_pct": _r(fext_total * 100.0, 2),
        "worst_next_aggressor": aggs[0]["index"] if aggs else None,
        "length_mm": length_mm, "rt_ps": rt_ps,
        "td_ps": _r(td, 1) if td is not None else None,
        "sat_factor": _r(fac, 3) if fac is not None else None,
        "note": "各攻击线取弱耦合饱和式；总串扰为线性最坏叠加，未计反射/损耗/强耦合",
    }
    out.update(_matrix_summary(res, C, C0m, lp))
    return out


# ===================================================================== CLI
def _summary(cmd, out):
    L = ["=== SI MTL: %s ===" % cmd]
    keys = ["mode", "z0_ohm", "zdiff_ohm", "zcommon_ohm", "z_even_ohm", "z_odd_ohm",
            "eeff", "eeff_even", "eeff_odd", "td_ps_per_mm", "td_odd_ps_per_mm", "td_odd_ps", "td_ps",
            "k_c", "k_l", "next_sat_pct", "fext_sat_pct", "next_pct", "fext_pct",
            "next_total_pct", "fext_total_pct", "length_mm", "rt_ps", "td_ps"]
    for k in keys:
        if k in out and out[k] is not None:
            L.append("%-20s %s" % (k, out[k]))
    if out.get("grid"):
        g = out["grid"]
        L.append("%-20s %dx%d, backend=%s, iters=%s, converged=%s" % (
            "grid", g["nx"], g["ny"], out.get("backend"), out.get("iterations"), out.get("converged")))
    for a in out.get("aggressors", []):
        L.append("  agg#%d w=%.3f gap=%.3f mm: kC=%.3f kL=%.3f NEXT=%.2f%% FEXT=%.2f%%" % (
            a["index"], a["width_mm"], a["gap_mm"], a["k_c"], a["k_l"], a["next_pct"], a["fext_pct"]))
    for w in out.get("warnings") or []:
        L.append("  WARN " + w)
    return "\n".join(L)


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="多导体 2D 准静态场解（铜厚/阻焊/多介质）与串扰")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def _common(p):
        p.add_argument("--h-mm", type=float, required=True, help="微带: 介质厚; 带状线: 上下参考面总间距 b")
        p.add_argument("--er", type=float, default=4.4)
        p.add_argument("--t-mm", type=float, default=0.035, help="铜厚（0=零厚度）")
        p.add_argument("--mask-mm", type=float, default=0.0, help="阻焊厚度（微带）")
        p.add_argument("--mask-er", type=float, default=3.3)
        p.add_argument("--mode", choices=["microstrip", "stripline"], default="microstrip")
        p.add_argument("--quality", choices=["fast", "auto", "fine"], default="auto")
        p.add_argument("--backend", choices=["auto", "numpy", "pure"], default="auto")

    p = sub.add_parser("single", help="单线 Z0/εeff/td")
    p.add_argument("--w-mm", type=float, required=True)
    _common(p)

    p = sub.add_parser("pair", help="耦合对 Zdiff/Zcommon/εeff 与 NEXT/FEXT")
    p.add_argument("--w-mm", type=float, required=True)
    p.add_argument("--gap-mm", type=float, required=True)
    p.add_argument("--length-mm", type=float, default=None)
    p.add_argument("--rt-ps", type=float, default=None)
    _common(p)

    p = sub.add_parser("xtalk", help="多攻击线串扰")
    p.add_argument("--widths", required=True, help="线宽列表 mm，逗号分隔")
    p.add_argument("--gaps", required=True, help="相邻边间距列表 mm，逗号分隔（N−1 个）")
    p.add_argument("--victim", type=int, default=0)
    p.add_argument("--length-mm", type=float, default=None)
    p.add_argument("--rt-ps", type=float, default=None)
    _common(p)

    a = ap.parse_args()
    try:
        if a.cmd == "single":
            out = analyze_single(a.w_mm, a.h_mm, a.er, a.t_mm, a.mask_mm, a.mask_er,
                                 a.mode, a.quality, a.backend)
        elif a.cmd == "pair":
            out = analyze_pair(a.w_mm, a.gap_mm, a.h_mm, a.er, a.t_mm, a.mask_mm, a.mask_er,
                               a.mode, a.length_mm, a.rt_ps, a.quality, a.backend)
        else:
            ws = [float(x) for x in a.widths.split(",") if x.strip()]
            gs = [float(x) for x in a.gaps.split(",") if x.strip()]
            out = analyze_xtalk(ws, gs, a.victim, a.h_mm, a.er, a.t_mm, a.mask_mm, a.mask_er,
                                a.mode, a.length_mm, a.rt_ps, a.quality, a.backend)
    except (ValueError, OSError) as e:
        print("输入错误:", e, file=sys.stderr)
        return 1
    print(_summary(a.cmd, out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
