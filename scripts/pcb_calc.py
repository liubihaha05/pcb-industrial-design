#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pcb_calc.py — 硬件可制造性/电气快速核算（纯标准库，可直接运行）

用途（PCB 评审 / 布线前核算必用，禁止口算拍脑袋）：
  width    已知电流 → 需要多宽的线（IPC-2221 外层/内层，ΔT 10/20℃）
  current  已知线宽 → 能过多大电流
  z0       单端微带线特征阻抗（Hammerstad-Jensen）
  zdiff    耦合微带差分阻抗 Zdiff = 2*Z0*(1 - 0.347*exp(-2.9*s/h))
  zdiff_solve  给定目标 Zdiff，求所需线宽 w（含间距 s 固定）
  area     钢网开孔面积比/宽厚比（IPC-7525）
  table    打印常用速查表

注意：公式为工程近似——
  · 载流用 **IPC-2221** 的拟合式（源自 1956 NBS / MIL-STD-275 曲线），现行标准是 **IPC-2152(2009)**：
    2221 对现代多层板外层偏保守，对“内层 k=0.024 减半”已被 2152 证明过于悲观。故 width/current 只作**保守初值**，
    ≥3 A 或内层主干请查 IPC-2152 图表 / 板厂计算工具 / 热仿真。
  · 阻抗为微带近似（Hammerstad-Jensen + 耦合项 2·Z0·(1−0.347e^(−2.9s/h))），仅做趋势核算，投板以板厂阻抗计算/测试条为准。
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
    p = sub.add_parser('zdiff'); p.add_argument('w', type=float); p.add_argument('s', type=float); p.add_argument('h', type=float); p.add_argument('er', type=float)
    p = sub.add_parser('zdiff_solve'); p.add_argument('target', type=float); p.add_argument('s', type=float); p.add_argument('h', type=float); p.add_argument('er', type=float)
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
    elif a.cmd == 'zdiff':
        print('Zdiff ≈ %.1f Ω（Z0=%.1f）' % (zdiff_microstrip(a.w, a.s, a.h, a.er), z0_microstrip(a.w, a.h, a.er)))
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
