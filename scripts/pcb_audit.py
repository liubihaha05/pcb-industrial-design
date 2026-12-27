#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pcb_audit.py — 从正在打开的嘉立创 EDA 工程实时提取“可制造性指标”（纯标准库）

不是评审的全部：它负责 DRC 之外、能直接从几何量出来的那一半（03 手册 §2 的前 8 项）。
搭配 scripts/lc_gateway.py 使用（同目录）：
  python pcb_audit.py                  # 现场读当前 PCB（需网关在线 + PCB 为活动文档）
  python pcb_audit.py snap.json        # 离线分析上一次 lc_gateway.py snapshot 的结果
  python pcb_audit.py --json out.json  # 把指标落盘，供报告引用

输出指标（单位：mil / mm 双注）：
  1. 线宽直方图 + 最细线列表 + 每网络最大/最小线宽
  2. “突然变细”瓶颈段：w < 50% 该网最大宽度 且 长度 > 3×w 且 差值 ≥2mil（02 手册规则）
  3. 过孔规格统一率（(d,h) 分组）、GND 过孔占比
  4. 盘中孔候选（过孔中心落在焊盘内）：同网 / 异网，异网必须 P0 处理
  5. 焊盘/器件统计：SMD vs PTH、缺位号器件
字段名做了多版本兼容（lc_gateway.snapshot 已归一）；某字段若为 null，指标显示 n/a，
不要当成 0 —— 先 `python lc_gateway.py probe` 看该版本字段名。
"""
import json, os, sys, argparse
from collections import Counter, defaultdict

MIL2MM = 0.0254


def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def analyze(snap):
    lines = snap.get('lines') or []
    vias = snap.get('vias') or []
    pads = snap.get('pads') or []
    comps = snap.get('comps') or []
    out = {'counts': {'lines': len(lines), 'vias': len(vias), 'pads': len(pads), 'comps': len(comps)}}

    # ---- 线宽
    hist = Counter()
    widths = []
    per_net = defaultdict(list)
    thin = []
    for l in lines:
        w = l.get('w')
        if w is None:
            continue
        w = round(_num(w), 2)
        widths.append(w)
        hist[round(w, 1)] += 1
        net = l.get('net') or '?'
        per_net[net].append((w, l))
    if widths:
        mn = min(widths)
        out['line_width'] = {
            'min_mil': mn, 'min_mm': round(mn * MIL2MM, 3),
            'hist_mil': {str(k): v for k, v in sorted(hist.items())},
            'thinnest_segments': sum(1 for w in widths if w <= mn + 0.05),
        }
        # “突然变细”瓶颈
        bottleneck = []
        for net, arr in per_net.items():
            wmax = max(w for w, _ in arr)
            for w, l in arr:
                if w >= 0.5 * wmax or (wmax - w) < 2.0:
                    continue
                x1, y1, x2, y2 = (_num(l.get(k)) for k in ('x1', 'y1', 'x2', 'y2'))
                length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
                if length > 3.0 * w:
                    bottleneck.append({'net': net, 'w': w, 'net_max': wmax,
                                       'len_mil': round(length, 1), 'len_mm': round(length * MIL2MM, 2),
                                       'x': round(x1, 1), 'y': round(y1, 1), 'layer': l.get('layer')})
        bottleneck.sort(key=lambda d: -d['len_mm'])
        out['bottleneck'] = {'count': len(bottleneck), 'worst': bottleneck[:15]}
        out['per_net_width'] = {
            n: {'max': max(w for w, _ in arr), 'min': min(w for w, _ in arr), 'segs': len(arr)}
            for n, arr in sorted(per_net.items(), key=lambda kv: -max(w for w, _ in kv[1]))[:20]}
    else:
        out['line_width'] = 'n/a (no width field)'

    # ---- 过孔
    if vias:
        groups = Counter()
        gnd = 0
        for v in vias:
            d = v.get('d'); h = v.get('h')
            if d is None:
                continue
            key = (round(_num(d) * MIL2MM, 2), round(_num(h) * MIL2MM, 2) if h is not None else None)  # (外径, 孔径)
            groups[key] += 1
            nm = str(v.get('net') or '').upper()
            if nm == 'GND' or nm.startswith('GND_') or nm.startswith('GND'):
                gnd += 1
        total = sum(groups.values())
        if total:
            top = max(groups.values())
            out['via'] = {
                'total': total,
                'sizes_mm_hole_outer': [{'hole': k[1], 'outer': k[0], 'n': n} for k, n in groups.most_common(6)],
                'uniformity_pct': round(100.0 * top / total, 1),
                'gnd_share_pct': round(100.0 * gnd / total, 1),
            }
        # ---- 盘中孔候选（近似：焊盘按中心 + 宽/高 bbox；无宽/高时用中心 0.3mm 内）
        vip = {'same_net': 0, 'diff_net': 0, 'unknown': 0, 'detail': []}
        pad_geo = []
        for p in pads:
            if p.get('x') is None or p.get('y') is None:
                continue
            w = _num(p.get('w'), 0); h = _num(p.get('h'), 0)
            pad_geo.append((p, w, h))
        for v in vias:
            vx = v.get('x'); vy = v.get('y')
            if vx is None or vy is None:
                continue
            for p, w, h in pad_geo:
                px = p.get('x'); py = p.get('y')
                if px is None or py is None:
                    continue
                dx = abs(_num(vx) - _num(px)); dy = abs(_num(vy) - _num(py))
                inside = (dx <= w / 2 and dy <= h / 2) if (w > 0 and h > 0) else (dx <= 12 and dy <= 12)
                if not inside:
                    continue
                vn = str(v.get('net') or ''); pn = str(p.get('net') or '')
                if not vn or not pn:
                    vip['unknown'] += 1
                elif vn == pn:
                    vip['same_net'] += 1
                else:
                    vip['diff_net'] += 1
                if len(vip['detail']) < 15:
                    vip['detail'].append({'via': (round(_num(vx), 1), round(_num(vy), 1)), 'net': vn,
                                          'pad_net': pn, 'pad_layer': p.get('layer')})
                break
        out['via_in_pad'] = vip

    # ---- 焊盘 / 器件
    if pads:
        smd = sum(1 for p in pads if p.get('hole') in (None, '', 0, '0'))
        out['pads'] = {'total': len(pads), 'smd': smd, 'pth': len(pads) - smd,
                       'layers': dict(Counter(str(p.get('layer')) for p in pads).most_common(5))}
    if comps:
        out['comps'] = {'total': len(comps),
                        'missing_designator': [c.get('id') for c in comps if not c.get('des')][:10],
                        'top_layer': sum(1 for c in comps if str(c.get('layer')) in ('1', '1.0'))}
    return out


def _summary(m):
    c = m['counts']
    lines = []
    lines.append('图元: 线段 %s | 过孔 %s | 焊盘 %s | 器件 %s' % (c['lines'], c['vias'], c['pads'], c['comps']))
    lw = m.get('line_width')
    if isinstance(lw, dict):
        hist = ' '.join('%smil:%d' % (k, v) for k, v in lw['hist_mil'].items())
        lines.append('线宽: min %s mil (%s mm)，分布 %s' % (lw['min_mil'], lw['min_mm'], hist))
        bn = m.get('bottleneck') or {}
        lines.append('瓶颈段(细于本网50%%且长于3w): %s 段' % bn.get('count'))
        for b in (bn.get('worst') or [])[:8]:
            lines.append('   %s w=%smil/%smil len=%smm @(%s,%s) L%s' % (
                b['net'], b['w'], b['net_max'], b['len_mm'], b['x'], b['y'], b['layer']))
    else:
        lines.append('线宽: n/a')
    via = m.get('via')
    if via:
        sizes = ' '.join('%.2f/%.2f:%d' % (s['hole'] or 0, s['outer'], s['n']) for s in via['sizes_mm_hole_outer'])
        lines.append('过孔: %d 个，规格 %s；统一率 %s%%，GND 占比 %s%%' % (
            via['total'], sizes, via['uniformity_pct'], via['gnd_share_pct']))
    vip = m.get('via_in_pad')
    if vip:
        lines.append('盘中孔候选: 同网 %d / 异网 %d / 网络未知 %d（异网=P0；同网需 VIPPO 或改出盘）' % (
            vip['same_net'], vip['diff_net'], vip['unknown']))
    p = m.get('pads')
    if p:
        lines.append('焊盘: SMD %d / PTH %d；层分布 %s' % (p['smd'], p['pth'], p['layers']))
    return '\n'.join(lines)


def _utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except Exception:
            pass


def main():
    _utf8()
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('snapshot', nargs='?', help='lc_gateway.py snapshot 生成的 json；省略则现场读取')
    ap.add_argument('--json', dest='out', help='把指标写入 json')
    a = ap.parse_args()
    if a.snapshot:
        try:
            snap = json.load(open(a.snapshot, encoding='utf-8'))
        except Exception as e:
            print('读取快照失败:', a.snapshot, '->', e)
            return 1
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lc_gateway
        ok, info = lc_gateway.online()
        if not ok:
            print('gateway OFFLINE:', info)
            print('提示：打开嘉立创 EDA 专业版并停在 PCB 页面，点顶部菜单 Run API Gateway → 开启桥接... 后重试；')
            print('      或先 python lc_gateway.py snapshot out.json，再 python pcb_audit.py out.json 离线分析。')
            return 1
        try:
            snap = lc_gateway.snapshot()
        except Exception as e:
            print('读取 PCB 快照失败:', e)
            return 1
    if not isinstance(snap, dict) or not any(k in snap for k in ('lines', 'vias', 'pads', 'comps')):
        print('快照格式不符：缺 lines/vias/pads/comps —— 这不是 lc_gateway.py snapshot 的输出？')
        print('  先 python scripts/lc_gateway.py snapshot out.json，再 python scripts/pcb_audit.py out.json')
        return 1
    if not any(snap.get(k) for k in ('lines', 'vias', 'pads', 'comps')):
        print('快照为空：lines/vias/pads/comps 全为 0 —— 抓取时 PCB 未打开或 EDA 字段不兼容。')
        print('  先 python scripts/lc_gateway.py probe 核对字段名；不要把空快照当成“板子没问题”。')
        return 1
    m = analyze(snap)
    print(_summary(m))
    if a.out:
        json.dump(m, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('metrics ->', a.out)


if __name__ == '__main__':
    sys.exit(main())
