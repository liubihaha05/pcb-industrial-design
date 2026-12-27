#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pcb_calc.py — 硬件可制造性/电气快速核算（纯标准库，可直接运行）

用途（PCB 评审 / 布线前核算必用，禁止口算拍脑袋）：
  width    已知电流 → 需要多宽的线（IPC-2221 外层/内层，ΔT 10/20℃）
  current  已知线宽 → 能过多大电流
  z0       单端微带线特征阻抗（Hammerstad 双分支，~1%）
  zdiff    耦合微带差分阻抗 Zdiff = 2*Z0*(1 - 0.347*exp(-2.9*s/h))
  zdiff_solve  给定目标 Zdiff，求所需线宽 w（含间距 s 固定）
  compare  微带多模型交叉核对（HJ 1980 / IPC-2141 / Wheeler-Wadell / 双分支）
  stripline 对称带状线阻抗（IPC-2141 / Cohn 近似）
  area     钢网开孔面积比/宽厚比（IPC-7525）
  table    打印常用速查表

注意：公式为工程近似——
  · 载流用 **IPC-2221** 的拟合式（源自 1956 NBS / MIL-STD-275 曲线），现行标准是 **IPC-2152(2009)**：
    2221 对现代多层板外层偏保守，对“内层 k=0.024 减半”已被 2152 证明过于悲观。故 width/current 只作**保守初值**，
    ≥3 A 或内层主干请查 IPC-2152 图表 / 板厂计算工具 / 热仿真。
  · 阻抗：HJ 1980 准静态模型精度 0.01–0.03%（含 Wheeler 铜厚修正）；IPC-2141 仅 0.1<w/h<2.0，
    宽线可偏低 30%；Wheeler/Wadell 相对 HJ 偏差 −0.63%～+0.37%（Ahn & Choi 2012）。
    差分耦合项为经验近似（另有 2·Z0·(1−0.48e^(−0.96s/h)) 模型，差异见 compare）。
    高频（>4 GHz）色散、阻焊、铜厚与粗糙度影响需 2D 场求解 / TDR 测试条，投板以板厂复核为准。
  · 钢网面积比/宽厚比严格按 IPC-7525C（AR≥0.66、宽厚比≥1.5）。
  · 投板前最终参数以板厂按实际层压/铜厚复核为准；输出里要如实写明这一点。
"""
import math, sys, argparse

OZ_TO_MIL = 1.378  # 1 oz 铜厚 ≈ 1.378 mil ≈ 35 µm

# ---------------------------------------------------------------- 载流（IPC-2221）
def ipc2221_current(width_mil, oz=1.0, dT=10.0, layer='outer'):
    """I = k * dT^0.44 * A^0.725；A(mil^2)=w*t。k_outer=0.048, k_inner=0.024。"""
    k = 0.048 if layer == 'outer' else 0.024
    A = width_mil * oz * OZ_TO_MIL
    return k * (dT ** 0.44) * (A ** 0.725)

def ipc2221_width(current_a, oz=1.0, dT=10.0, layer='outer'):
    k = 0.048 if layer == 'outer' else 0.024
    A = (current_a / (k * (dT ** 0.44))) ** (1.0 / 0.725)
    return A / (oz * OZ_TO_MIL)

# ---------------------------------------------------------------- 微带阻抗
def _eeff(w, h, er):
    wh = w / h
    if wh <= 1.0:
        return (er + 1) / 2 + (er - 1) / 2 * ((1 + 12 / wh) ** -0.5 + 0.04 * (1 - wh) ** 2)
    return (er + 1) / 2 + (er - 1) / 2 * (1 + 12 / wh) ** -0.5

def z0_microstrip(w, h, er):
    """w,h 同单位；不含铜厚修正（t 影响约 ±2%）。"""
    wh = w / h
    ee = _eeff(w, h, er)
    if wh <= 1.0:
        return 60.0 / math.sqrt(ee) * math.log(8.0 / wh + 0.25 * wh)
    return 120.0 * math.pi / (math.sqrt(ee) * (wh + 1.393 + 0.667 * math.log(wh + 1.444)))

def zdiff_microstrip(w, s, h, er):
    """耦合微带差分阻抗近似；s 为两线边到边间距（edge-to-edge）。"""
    z0 = z0_microstrip(w, h, er)
    return 2.0 * z0 * (1.0 - 0.347 * math.exp(-2.9 * s / h))

def solve_width(target_zdiff, s, h, er):
    """在固定 s/h/er 下二分求 w（单位与 h 一致）。Zdiff 随 w 增大单调下降。"""
    lo, hi = 0.05 * h, 10.0 * h
    for _ in range(100):
        mid = (lo + hi) / 2
        if zdiff_microstrip(mid, s, h, er) > target_zdiff:
            lo = mid          # 阻抗偏高 → 加宽
        else:
            hi = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------- 多模型阻抗交叉核对
ETA0 = 120.0 * math.pi  # 自由空间波阻抗 ≈ 376.99 Ω


def _weff(w, h, t):
    """Wheeler / Hammerstad-Jensen 铜厚等效加宽（w,h,t 同单位）。"""
    if t <= 0:
        return w
    return w + (t / math.pi) * (1.0 + math.log(4.0 * math.e * h / t))


def z0_hj(w, h, t, er):
    """Hammerstad & Jensen (1980) 单端微带准静态模型，含 Wheeler 铜厚修正。
    适用：0.01 <= u <= 100、1 < er <= 128；Z01 误差 0.01%(u<1) / 0.03%(u<1000)。"""
    if min(w, h, er) <= 0 or er <= 0.9 or t < 0:
        raise ValueError('w/h/er 必须为正，er>0.9，t>=0')
    u = _weff(w, h, t) / h
    fu = 6.0 + (2.0 * math.pi - 6.0) * math.exp(-((30.666 / u) ** 0.7528))
    z01 = ETA0 / (2.0 * math.pi) * math.log(fu / u + math.sqrt(1.0 + (2.0 / u) ** 2))
    a = (1.0 + (1.0 / 49.0) * math.log((u ** 4 + (u / 52.0) ** 2) / (u ** 4 + 0.432))
         + (1.0 / 18.7) * math.log(1.0 + (u / 18.1) ** 3))
    b = 0.564 * ((er - 0.9) / (er + 3.0)) ** 0.053
    ee = (er + 1.0) / 2.0 + (er - 1.0) / 2.0 * (1.0 + 10.0 / u) ** (-a * b)
    return z01 / math.sqrt(ee)


def z0_ipc2141(w, h, t, er):
    """IPC-2141A 微带经验式。声明范围 0.1 < w/h < 2.0、1 < er < 15，宽线偏差可达 30%。"""
    if min(w, h, er) <= 0 or t < 0:
        raise ValueError('w/h/er 必须为正，t>=0')
    return 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))


def z0_wheeler(w, h, t, er):
    """Wheeler (1977) / Wadell 微带式；Ahn & Choi (2012) 评为其相对 HJ 偏差 −0.63%～+0.37%。"""
    if min(w, h, er) <= 0 or t < 0:
        raise ValueError('w/h/er 必须为正，t>=0')
    u = _weff(w, h, t) / h
    A = (4.0 / u) * (14.0 + 8.0 / er) / 11.0
    return 42.397 / math.sqrt(er + 1.0) * math.log(
        1.0 + (4.0 / u) * (A + math.sqrt(A * A + (math.pi ** 2 / 2.0) * (1.0 + 1.0 / er))))


def z0_stripline(w, b, t, er):
    """对称居中带状线（Cohn / IPC-2141A 近似）；b 为两参考面间距。
    声明范围 w/(b−t) < 0.35、t/b < 0.25；非居中需 Cohn 偏置带状线模型。"""
    if min(w, b, er) <= 0 or t < 0:
        raise ValueError('w/b/er 必须为正，t>=0')
    return 60.0 / math.sqrt(er) * math.log(4.0 * b / (0.67 * math.pi * (0.8 * w + t)))


def zdiff_coupling(z0, s, h, model='exp'):
    """两种常见差分耦合近似：exp=2Z0(1−0.347e^(−2.9s/h))；ns=2Z0(1−0.48e^(−0.96s/h))。"""
    if model == 'exp':
        return 2.0 * z0 * (1.0 - 0.347 * math.exp(-2.9 * s / h))
    return 2.0 * z0 * (1.0 - 0.48 * math.exp(-0.96 * s / h))


def _validity_notes(w, h, t, er, freq=None):
    notes = []
    u = w / h
    if not (0.1 < u < 2.0):
        notes.append('w/h=%.3f 超出 IPC-2141 声明范围 0.1–2.0，其经验式不可信' % u)
    if t > 0 and t / h > 0.25:
        notes.append('铜厚/介质厚 t/h=%.3f 偏大，厚导体公式误差上升（Ahn 1998）' % (t / h))
    if freq and freq >= 4.0:
        notes.append('工作频率 %.1f GHz ≥4 GHz：准静态公式忽略色散，需 2D 场求解 / TDR 复核' % freq)
    notes.append('无阻焊/粗糙度/玻璃纤维编织效应；最终以板厂叠层与测试条 TDR 为准')
    return notes


# ---------------------------------------------------------------- 钢网（IPC-7525）
def stencil_metrics(w, h, t=0.12):
    """w,h,t 同单位(mm)。返回 (面积比, 宽厚比)。面积比 ≥0.66 合格；
    <0.66 只能减薄钢网或改 1:1/更大开孔——内缩开孔会让面积比更差。"""
    area_ratio = (w * h) / (2.0 * (w + h) * t)
    aspect_ratio = min(w, h) / t
    return area_ratio, aspect_ratio

def stencil_advice(w, h, t=0.12):
    """面积比不足时的可行手段（注意：内缩开孔会让面积比更差，不能靠缩孔解决）。
    返回 (当前面积比, 建议)。"""
    ar, asp = stencil_metrics(w, h, t)
    if ar >= 0.66 and asp >= 1.5:
        return ar, '合格（t=%gmm）' % t
    tips = []
    if ar < 0.66:
        # 减薄钢网：面积比 ∝ 1/t
        t_need = t * ar / 0.66
        tips.append('钢网减薄到 ≤ %.2f mm（面积比 ∝ 1/t，需 t≤%.2f）' % (max(0.08, math.floor(t_need * 100) / 100), t_need))
        tips.append('或改用阶梯钢网/电铸钢网，或把开孔放大到焊盘 1:1（已 1:1 则无空间）')
    if asp < 1.5:
        tips.append('宽厚比不足：优先减薄钢网或加长开孔')
    return ar, '；'.join(tips)


def fmt_mm(x):
    return '%.3f' % x


def main():
    ap = argparse.ArgumentParser(description='PCB 载流/阻抗/钢网计算器')
    sub = ap.add_subparsers(dest='cmd')

    p = sub.add_parser('width'); p.add_argument('current', type=float); p.add_argument('--oz', type=float, default=1.0)
    p.add_argument('--dT', type=float, default=10.0); p.add_argument('--layer', default='outer', choices=['outer', 'inner']); p.add_argument('--margin', type=float, default=1.3)
    p = sub.add_parser('current'); p.add_argument('width', type=float); p.add_argument('--oz', type=float, default=1.0)
    p.add_argument('--dT', type=float, default=10.0); p.add_argument('--layer', default='outer', choices=['outer', 'inner'])
    p = sub.add_parser('z0'); p.add_argument('w', type=float); p.add_argument('h', type=float); p.add_argument('er', type=float)
    p.add_argument('--t', type=float, default=0.0, help='铜厚（与 w/h 同单位，如 1oz=1.378 mil）')
    p.add_argument('--freq', type=float, default=None, help='工作频率 GHz（用于色散提醒）')
    p = sub.add_parser('zdiff'); p.add_argument('w', type=float); p.add_argument('s', type=float); p.add_argument('h', type=float); p.add_argument('er', type=float)
    p.add_argument('--t', type=float, default=0.0); p.add_argument('--freq', type=float, default=None)
    p = sub.add_parser('zdiff_solve'); p.add_argument('target', type=float); p.add_argument('s', type=float); p.add_argument('h', type=float); p.add_argument('er', type=float)
    p = sub.add_parser('compare'); p.add_argument('w', type=float); p.add_argument('h', type=float); p.add_argument('er', type=float)
    p.add_argument('--t', type=float, default=1.378); p.add_argument('--s', type=float, default=None, help='差分边到边间距，给出后同时对比 Zdiff')
    p.add_argument('--freq', type=float, default=None)
    p = sub.add_parser('stripline'); p.add_argument('w', type=float); p.add_argument('b', type=float); p.add_argument('er', type=float)
    p.add_argument('--t', type=float, default=1.378); p.add_argument('--target', type=float, default=50.0)
    p = sub.add_parser('area'); p.add_argument('w', type=float); p.add_argument('h', type=float); p.add_argument('--t', type=float, default=0.12)
    sub.add_parser('table')

    a = ap.parse_args()
    if a.cmd == 'width':
        w = ipc2221_width(a.current, a.oz, a.dT, a.layer) * a.margin
        print('需要线宽 ≈ %.1f mil（含 %.0f%% 余量，%s %s oz，ΔT=%g℃）' % (w, (a.margin - 1) * 100, a.layer, a.oz, a.dT))
        if a.current >= 3.0 or a.layer == 'inner':
            print('[依据] IPC-2221 拟合式（1956 NBS 曲线，已被 IPC-2152:2009 细化）→ 仅作保守初值；'
                  '≥3 A 或内层请按 IPC-2152 / 板厂工具 / 热仿真复核。')
    elif a.cmd == 'current':
        i = ipc2221_current(a.width, a.oz, a.dT, a.layer)
        print('%g mil 线宽 ≈ %.2f A（%s %s oz，ΔT=%g℃）' % (a.width, i, a.layer, a.oz, a.dT))
        if a.layer == 'inner' or i >= 3.0:
            print('[依据] IPC-2221 拟合式（1956 NBS 曲线，已被 IPC-2152:2009 细化）→ 仅作保守初值；'
                  '≥3 A 或内层请按 IPC-2152 / 板厂工具 / 热仿真复核。')
    elif a.cmd == 'z0':
        print('Z0 ≈ %.1f Ω' % z0_microstrip(a.w, a.h, a.er))
        if a.t:
            print('含铜厚修正 t=%g mil → HJ1980 %.1f Ω | IPC-2141 %.1f Ω | Wheeler %.1f Ω'
                  % (a.t, z0_hj(a.w, a.h, a.t, a.er), z0_ipc2141(a.w, a.h, a.t, a.er),
                     z0_wheeler(a.w, a.h, a.t, a.er)))
        for n in _validity_notes(a.w, a.h, a.t, a.er, a.freq):
            print('  [适用范围] ' + n)
    elif a.cmd == 'zdiff':
        print('Zdiff ≈ %.1f Ω（Z0=%.1f）' % (zdiff_microstrip(a.w, a.s, a.h, a.er), z0_microstrip(a.w, a.h, a.er)))
        if a.t:
            z0 = z0_hj(a.w, a.h, a.t, a.er)
            print('含铜厚 HJ1980：Z0=%.1f Ω，Zdiff(exp)=%.1f Ω，Zdiff(ns)=%.1f Ω'
                  % (z0, zdiff_coupling(z0, a.s, a.h, 'exp'), zdiff_coupling(z0, a.s, a.h, 'ns')))
        for n in _validity_notes(a.w, a.h, a.t, a.er, a.freq):
            print('  [适用范围] ' + n)
    elif a.cmd == 'compare':
        vals = [('HJ 1980 (基准)', z0_hj(a.w, a.h, a.t, a.er)),
                ('Wheeler/Wadell', z0_wheeler(a.w, a.h, a.t, a.er)),
                ('Hammerstad 双分支(无厚)', z0_microstrip(a.w, a.h, a.er)),
                ('IPC-2141A', z0_ipc2141(a.w, a.h, a.t, a.er))]
        base = vals[0][1]
        print('== 微带单端模型交叉核对（w=%g h=%g er=%g t=%g mil）==' % (a.w, a.h, a.er, a.t))
        for name, z in vals:
            print('  %-24s Z0 = %6.1f Ω   相对 HJ 偏差 %+6.2f%%' % (name, z, 100.0 * (z - base) / base))
        if a.s is not None:
            z0 = vals[0][1]
            print('== 差分耦合模型（s=%g mil）==' % a.s)
            print('  exp: 2Z0(1−0.347e^(−2.9s/h)) = %.1f Ω' % zdiff_coupling(z0, a.s, a.h, 'exp'))
            print('  ns : 2Z0(1−0.48e^(−0.96s/h))  = %.1f Ω' % zdiff_coupling(z0, a.s, a.h, 'ns'))
            print('  注：两种耦合项为不同拟合来源，差异应写进报告，不要挑一个当“标准值”。')
        for n in _validity_notes(a.w, a.h, a.t, a.er, a.freq):
            print('  [适用范围] ' + n)
    elif a.cmd == 'stripline':
        z = z0_stripline(a.w, a.b, a.t, a.er)
        print('对称带状线 Z0 ≈ %.1f Ω（目标 %g Ω，偏差 %+.1f%%；b=%g t=%g er=%g）'
              % (z, a.target, 100.0 * (z - a.target) / a.target, a.b, a.t, a.er))
        if a.w / max(1e-9, a.b - a.t) >= 0.35 or a.t / a.b >= 0.25:
            print('  [适用范围] 超出 IPC-2141 带状线声明范围 w/(b−t)<0.35 或 t/b<0.25，需用场求解器复核。')
        print('  [适用范围] 仅对称居中；非居中需 Cohn 偏置带状线模型，最终以板厂测试条为准。')
    elif a.cmd == 'zdiff_solve':
        w = solve_width(a.target, a.s, a.h, a.er)
        print('目标 Zdiff=%gΩ → 需 w ≈ %.3f（与 h 同单位），核对：%.1fΩ' % (a.target, w, zdiff_microstrip(w, a.s, a.h, a.er)))
    elif a.cmd == 'area':
        ar, asp = stencil_metrics(a.w, a.h, a.t)
        print('面积比 %.2f（%s≥0.66），宽厚比 %.2f（%s≥1.5），t=%gmm' % (
            ar, '合格' if ar >= 0.66 else '不足', asp, '合格' if asp >= 1.5 else '不足', a.t))
        if ar < 0.66 or asp < 1.5:
            _, adv = stencil_advice(a.w, a.h, a.t)
            print('建议：' + adv)
    elif a.cmd == 'table':
        print('== IPC-2221 外层 1oz ΔT=10℃：线宽 → 电流 ==')
        for w in (7.5, 8, 10, 12, 16, 20, 24, 32, 40, 50, 60):
            print('  %4g mil → %.2f A' % (w, ipc2221_current(w, 1, 10, 'outer')))
        print('== 常见需求 → 外层 1oz ΔT=10℃ 所需线宽（×1.3 余量）==')
        for i in (0.3, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0):
            print('  %3g A → %.0f mil' % (i, ipc2221_width(i, 1, 10, 'outer') * 1.3))
        print('== 微带差分速查（h=8.3mil, Er=4.4, s=9.7mil）==')
        for w in (8, 10, 12, 15, 18):
            print('  w=%2g mil → Z0 %.1fΩ, Zdiff %.1fΩ' % (w, z0_microstrip(w, 8.3, 4.4), zdiff_microstrip(w, 9.7, 8.3, 4.4)))
        print('== 钢网面积比（t=0.12mm）==')
        for (w, h) in ((0.25, 0.25), (0.3, 0.3), (0.4, 0.4), (0.5, 0.5), (0.6, 0.3), (0.3, 0.8), (0.2, 0.6)):
            ar, asp = stencil_metrics(w, h, 0.12)
            print('  %.2f×%.2f mm → 面积比 %.2f %s' % (w, h, ar, 'OK' if ar >= 0.66 else '低'))
    else:
        ap.print_help()


def _utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except Exception:
            pass


if __name__ == '__main__':
    _utf8()
    sys.exit(main())
