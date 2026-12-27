#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gerber_check.py — 独立于 EDA 的 Gerber 几何核验（纯 Python + Pillow）

用途：板子导出 Gerber 后，不信 EDA 的 DRC 结果，用几何栅格独立核验“DRC 查不出”的缺陷。

用法：
  python gerber_check.py <gerber目录> [--scale 50] [--margin 1] [--json out.json] [--quiet]

核验内容：
  1. 板框（GKO/GM1/Outline）包围盒 → 板尺寸 mm；缺失层/文件提示
  2. 丝印∩阻焊开窗（GTO∩GTS，GTO∩GTP，GBO∩GBS）→ 簇数、像素、mm²、板坐标 bbox
  3. 阻焊开窗(flash) 与铜层焊盘(flash) 对应：不缺失、不小于焊盘（露铜不足）、不超大（疑似错窗）
  4. 钢网(flash) 与铜层焊盘(flash) 对应：只判“开孔不在任何焊盘内/越出焊盘”与“开孔大于焊盘”
     （1:1、略内缩、散热盘网格/分割开孔（整孔落在焊盘 bbox 内）均属正常，不判缺陷）
  5. 钻孔文件：各刀具直径 → 孔数
说明：
  - 栅格 scale 为 px/mm（50 = 0.02mm/px；建议 ≥ 40，太小会漏薄丝印）
  - 板坐标 y 向下（与 EasyEDA/KiCad 顶视图一致，原点=板框左上角）
  - 仅做几何核验，不能替代：叠层核对、网表/原理图一致性、信号完整性仿真
  - 支持文件命名：EasyEDA Pro（Gerber_TopSilkscreenLayer.GTO…）或标准后缀（*.GTO/*.GTO）
"""
import os, re, sys, json, math, argparse
from collections import Counter

try:
    from PIL import Image, ImageDraw
except Exception:
    Image = None

# ------------------------------------------------------------------ 解析
def arc_points(x1, y1, x2, y2, i, j, cw, step=0.05):
    cx, cy = x1 + i, y1 + j
    r = math.hypot(x1 - cx, y1 - cy)
    a1 = math.atan2(y1 - cy, x1 - cx); a2 = math.atan2(y2 - cy, x2 - cx)
    if cw:
        if a2 >= a1: a2 -= 2 * math.pi
    else:
        if a2 <= a1: a2 += 2 * math.pi
    da = a2 - a1
    n = max(2, int(abs(da) * r / step) + 1)
    return [(cx + r * math.cos(a1 + da * k / n), cy + r * math.sin(a1 + da * k / n)) for k in range(n + 1)]

def parse_gerber(path):
    """返回 (aps, ops, fmt)
    aps: code -> ('C',[d]) | ('R',[w,h]) | ('O',[w,h]) | ('P',[d,n,rot]) | ('MACRO',[name]+params+[macro_body])
    ops: ('flash',ap,x,y,pol) | ('line',ap,x1,y1,x2,y2,pol) | ('arc',ap,x1,y1,x2,y2,i,j,cw,pol) | ('region',pts,pol)
    """
    txt = open(path, encoding='utf-8', errors='ignore').read()
    aps = {}; macros = {}
    for m in re.finditer(r'%AM([A-Za-z0-9_]+)\*([^%]*)%', txt):
        macros[m.group(1)] = m.group(2)
    for m in re.finditer(r'%ADD(\d+)([A-Za-z0-9_]+)(?:,([^*%]+))?\*%', txt):
        num, typ = m.group(1), m.group(2)
        par = m.group(3) or ''
        vals = [float(x) for x in re.split(r'[Xx]', par) if x.strip()]
        if typ in macros or not vals:
            aps[num] = ('MACRO', [typ] + vals + [macros.get(typ, '')])
        else:
            aps[num] = (typ, vals)
    scale = 1e5
    m = re.search(r'%FSLAX(\d)(\d)Y', txt)
    if m: scale = 10 ** int(m.group(2))
    body = txt.replace('\n', '').replace('\r', '')
    blocks = []; i = 0
    while i < len(body):
        if body.startswith('%', i):
            j = body.find('%', i + 1)
            if j < 0: break
            blocks.append(body[i:j + 1]); i = j + 1
        else:
            j = body.find('*', i)
            if j < 0: break
            blocks.append(body[i:j + 1]); i = j + 1
    cur_ap = None; pol = 'D'; interp = 'G01'; region = False; cx = cy = 0.0
    ops = []; region_pts = []
    for blk in blocks:
        b = blk.strip()
        if not b: continue
        if b.startswith('%'):
            if b.startswith('%LP'): pol = b[3]
            continue
        if b == 'G36*': region = True; region_pts = []; continue
        if b == 'G37*':
            if len(region_pts) >= 3: ops.append(('region', list(region_pts), pol))
            region = False; region_pts = []; continue
        if b.startswith('G01'): interp = 'G01'
        elif b.startswith('G02'): interp = 'G02'
        elif b.startswith('G03'): interp = 'G03'
        elif b.startswith('G04') or b.startswith('M02') or b.startswith('G75'): continue
        m54 = re.match(r'^G54D(\d+)\*$', b)
        if m54: cur_ap = str(int(m54.group(1))); continue
        if re.match(r'^D\d+\*$', b):
            dd = int(b[1:-1])
            if dd >= 10: cur_ap = str(dd)
            continue
        m = re.match(r'^(?:G0[123])?(?:X([+-]?\d+))?(?:Y([+-]?\d+))?(?:I([+-]?\d+))?(?:J([+-]?\d+))?D0*(\d+)\*$', b)
        if not m: continue
        nx = float(m.group(1)) / scale if m.group(1) is not None else cx
        ny = float(m.group(2)) / scale if m.group(2) is not None else cy
        ii = float(m.group(3)) / scale if m.group(3) is not None else 0.0
        jj = float(m.group(4)) / scale if m.group(4) is not None else 0.0
        d = int(m.group(5))
        if region:
            if d == 2:
                if len(region_pts) >= 3: ops.append(('region', list(region_pts), pol))
                region_pts = [(nx, ny)]
            elif d == 1:
                if interp in ('G02', 'G03') and (ii or jj):
                    pts = arc_points(cx, cy, nx, ny, ii, jj, interp == 'G02')
                    region_pts.extend(pts[1:] if region_pts else pts)
                else:
                    if not region_pts: region_pts = [(cx, cy)]
                    region_pts.append((nx, ny))
            cx, cy = nx, ny; continue
        if d == 2: cx, cy = nx, ny; continue
        if d == 1:
            if interp in ('G02', 'G03') and (ii or jj):
                ops.append(('arc', cur_ap, cx, cy, nx, ny, ii, jj, interp == 'G02', pol))
            else:
                ops.append(('line', cur_ap, cx, cy, nx, ny, pol))
            cx, cy = nx, ny; continue
        if d == 3:
            ops.append(('flash', cur_ap, nx, ny, pol)); cx, cy = nx, ny; continue
    return aps, ops

def ap_dim(aps, code):
    """返回 (w, h) 单位 mm；未知返回 None。RoundRect 宏按 max(|x1|,|x2|)+r 取半宽。"""
    if code not in aps: return None
    typ, v = aps[code]
    try:
        if typ == 'C': return (v[0], v[0])
        if typ in ('R', 'O'): return (v[0], v[1])
        if typ == 'P': return (v[0], v[0])
        if typ == 'MACRO':
            name = v[0]; prm = v[1:-1]
            if name.startswith('RoundRect') and len(prm) >= 5:
                r = prm[0] / 2.0
                hw = max(abs(prm[1]), abs(prm[3])) + r
                hh = max(abs(prm[2]), abs(prm[4])) + r
                return (2 * hw, 2 * hh)
            if len(prm) >= 2: return (max(abs(prm[0]), abs(prm[1])) * 2, max(abs(prm[0]), abs(prm[1])) * 2)
    except Exception:
        return None
    return None

def ap_stroke(aps, code):
    """线/弧使用的孔径直径（mm）；RoundRect/矩形 取等效值。"""
    d = ap_dim(aps, code)
    if not d: return 0.1
    return d if isinstance(d, (int, float)) else max(d)

# ------------------------------------------------------------------ 渲染
def render(path, scale, view):
    """view = (x0, y0, W, H) 世界 mm 原点(左下)与尺寸；返回 PIL 'L' 图（255=图元，0=空）。y 翻转。"""
    aps, ops = parse_gerber(path)
    x0, y0, W, H = view
    img = Image.new('L', (int(round(W * scale)), int(round(H * scale))), 0)
    dr = ImageDraw.Draw(img)
    def P(x, y): return ((x - x0) * scale, (y0 + H - y) * scale)
    def draw_flash(ap_code, x, y, col):
        dim = ap_dim(aps, ap_code)
        px, py = P(x, y)
        if not dim: return
        typ, v = aps[ap_code]
        if typ == 'C' or (typ == 'MACRO' and not (v[0].startswith('RoundRect') and len(v) >= 6)):
            r = dim[0] / 2 * scale
            dr.ellipse([px - r, py - r, px + r, py + r], fill=col)
        elif typ == 'R':
            w, h = v[0] / 2 * scale, v[1] / 2 * scale
            dr.rectangle([px - w, py - h, px + w, py + h], fill=col)
        elif typ == 'O':
            w, h = v[0] * scale, v[1] * scale
            r = min(w, h) / 2
            dr.rounded_rectangle([px - w / 2, py - h / 2, px + w / 2, py + h / 2], radius=r, fill=col)
        elif typ == 'P':
            d, n = v[0] * scale / 2, int(v[1]); rot = v[2] if len(v) > 2 else 0
            pts = [(px + d * math.cos(math.radians(rot + k * 360 / n)), py + d * math.sin(math.radians(rot + k * 360 / n))) for k in range(n)]
            dr.polygon(pts, fill=col)
        elif typ == 'MACRO':
            # RoundRect: r, x1,y1,x2,y2（四角坐标按 max 取）
            r = v[1] / 2.0
            hw = max(abs(v[2]), abs(v[4])) + r
            hh = max(abs(v[3]), abs(v[5])) + r
            dr.rounded_rectangle([px - hw * scale, py - hh * scale, px + hw * scale, py + hh * scale], radius=r * scale, fill=col)
    def stroke(x1, y1, x2, y2, w, col):
        p1, p2 = P(x1, y1), P(x2, y2)
        wp = max(1, int(round(w * scale)))
        dr.line([p1, p2], fill=col, width=wp)
        r = wp / 2.0
        dr.ellipse([p1[0] - r, p1[1] - r, p1[0] + r, p1[1] + r], fill=col)
        dr.ellipse([p2[0] - r, p2[1] - r, p2[0] + r, p2[1] + r], fill=col)
    for op in ops:
        col = 255 if op[-1] == 'D' else 0
        if op[0] == 'region':
            pts = [P(a, b) for a, b in op[1]]
            if len(pts) >= 3: dr.polygon(pts, fill=col)
        elif op[0] == 'flash':
            draw_flash(op[1], op[2], op[3], col)
        elif op[0] == 'line':
            stroke(op[2], op[3], op[4], op[5], ap_stroke(aps, op[1]), col)
        elif op[0] == 'arc':
            _, ap, x1, y1, x2, y2, i, j, cw, pol = op
            pts = arc_points(x1, y1, x2, y2, i, j, cw, step=max(0.02, 0.4 / scale))
            w = ap_stroke(aps, ap)
            for k in range(len(pts) - 1):
                stroke(pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1], w, col)
    return img, aps, ops

# ------------------------------------------------------------------ 分析
def bbox_of(ops, aps):
    xs = []; ys = []
    for op in ops:
        if op[0] == 'line':
            xs += [op[2], op[4]]; ys += [op[3], op[5]]
        elif op[0] == 'flash':
            xs.append(op[2]); ys.append(op[3])
        elif op[0] == 'arc':
            pts = arc_points(op[2], op[3], op[4], op[5], op[6], op[7], op[8], step=0.1)
            xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
        elif op[0] == 'region':
            xs += [p[0] for p in op[1]]; ys += [p[1] for p in op[1]]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None

def overlap_clusters(imgA, imgB, scale, view, min_px=1):
    """两图同时为 255 的像素 → 8 连通簇；输出板坐标（原点=view 内板框左上，y 向下）。"""
    pa = imgA.load(); pb = imgB.load()
    W, H = imgA.size
    x0, y0, _, _ = view
    top = y0 + (view[3])          # 世界 y 上边界
    vis = bytearray(W * H)
    clusters = []
    for y in range(H):
        base = y * W
        for x in range(W):
            if vis[base + x]: continue
            if pa[x, y] > 127 and pb[x, y] > 127:
                st = [(x, y)]; vis[base + x] = 1; pts = 0
                minx = maxx = x; miny = maxy = y
                while st:
                    cx, cy = st.pop(); pts += 1
                    if cx < minx: minx = cx
                    if cx > maxx: maxx = cx
                    if cy < miny: miny = cy
                    if cy > maxy: maxy = cy
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < W and 0 <= ny < H:
                                idx = ny * W + nx
                                if not vis[idx] and pa[nx, ny] > 127 and pb[nx, ny] > 127:
                                    vis[idx] = 1; st.append((nx, ny))
                if pts >= min_px:
                    clusters.append(dict(px=pts, area_mm2=round(pts / (scale * scale), 4),
                                         x1=round(x0 + minx / scale, 2), x2=round(x0 + (maxx + 1) / scale, 2),
                                         y1=round(top - (maxy + 1) / scale, 2), y2=round(top - miny / scale, 2)))
    clusters.sort(key=lambda c: -c['px'])
    return clusters

def flashes_near(flashes_copper, x, y, tol=0.05):
    for i, f in enumerate(flashes_copper):
        if abs(f[0] - x) < tol and abs(f[1] - y) < tol:
            return i
    return -1

TOL_EQ = 0.012          # 尺寸相等容差 mm（与 Gerber 坐标取整同量级）
MASK_OVER_MAX = 0.40    # 阻焊开窗比焊盘大超过此值才提示核对（mm）
PASTE_OVER_MAX = 0.05   # 钢网开孔比焊盘大超过此值报“过大”（mm，连锡风险）


def compare_flash_layers(name_copper, apsC, opsC, name_other, apsO, opsO, kind='mask'):
    """other(阻焊/钢网) 的 flash 与铜 flash 对比，返回统计和异常样本。

    kind='mask'  阻焊开窗：同坐标必须匹配；比焊盘小 >TOL_EQ（露铜不足）或比焊盘大
                 >MASK_OVER_MAX（疑似错开窗）记异常。
    kind='paste' 钢网开孔：同坐标匹配，或整个开孔落在某个铜焊盘 bbox 内（网格/分割/
                 内缩开孔）都算正常对应；内缩不判缺陷（仅计数 smaller_info）；只把
                 “比焊盘大 >PASTE_OVER_MAX”（连锡风险）与“不在任何焊盘内/越出焊盘”记异常。
    """
    cu = []; ot = []
    for op in opsC:
        if op[0] == 'flash' and op[4] == 'D':
            d = ap_dim(apsC, op[1])
            if d: cu.append((op[2], op[3], d[0], d[1]))
    for op in opsO:
        if op[0] == 'flash' and op[4] == 'D':
            d = ap_dim(apsO, op[1])
            if d: ot.append((op[2], op[3], d[0], d[1]))
    matched = 0; no_cu = []; too_small = []; too_big = []
    seg_in_pad = []; smaller_info = 0
    used = set()
    for (x, y, w, h) in ot:
        i = flashes_near(cu, x, y)
        exact = i >= 0
        if i < 0 and kind == 'paste':
            # 非焊盘中心：若整个开孔落在某个铜焊盘 bbox 内 → 网格/分割/内缩开孔（正常）
            for j, (cx, cy, cw, ch) in enumerate(cu):
                if (abs(x - cx) + w / 2.0 <= cw / 2.0 + TOL_EQ and
                        abs(y - cy) + h / 2.0 <= ch / 2.0 + TOL_EQ):
                    i = j
                    seg_in_pad.append((round(x, 3), round(y, 3), (round(cw, 3), round(ch, 3)),
                                       (round(w, 3), round(h, 3))))
                    break
        if i < 0:
            no_cu.append((round(x, 3), round(y, 3), round(w, 3), round(h, 3))); continue
        if exact:
            matched += 1
        used.add(i)
        cw, ch = cu[i][2], cu[i][3]
        if kind == 'paste':
            if w > cw + PASTE_OVER_MAX or h > ch + PASTE_OVER_MAX:
                too_big.append((round(x, 3), round(y, 3), (round(cw, 3), round(ch, 3)), (round(w, 3), round(h, 3))))
            elif exact and (w + TOL_EQ < cw or h + TOL_EQ < ch):
                smaller_info += 1        # 内缩：正常工艺，仅统计不报异常（网格分割另计）
        else:
            if w + TOL_EQ < cw or h + TOL_EQ < ch:
                too_small.append((round(x, 3), round(y, 3), (round(cw, 3), round(ch, 3)), (round(w, 3), round(h, 3))))
            if w > cw + MASK_OVER_MAX or h > ch + MASK_OVER_MAX:
                too_big.append((round(x, 3), round(y, 3), (round(cw, 3), round(ch, 3)), (round(w, 3), round(h, 3))))
    cu_only = [(round(f[0], 3), round(f[1], 3)) for i, f in enumerate(cu) if i not in used]
    return dict(kind=kind, copper_flashes=len(cu), other_flashes=len(ot), matched=matched,
                segmented_in_pad=len(seg_in_pad), matched_or_in_pad=matched + len(seg_in_pad),
                other_without_copper=len(no_cu), other_smaller_than_copper=len(too_small),
                other_oversize=len(too_big), copper_only_flashes=len(cu_only),
                smaller_info=smaller_info,
                samples_no_cu=no_cu[:8], samples_small=too_small[:8], samples_big=too_big[:8],
                samples_cu_only=cu_only[:8], samples_segmented=seg_in_pad[:8])

def parse_drill(path):
    tools = {}; cnt = Counter(); cur = None
    for ln in open(path, encoding='utf-8', errors='ignore'):
        ln = ln.strip()
        m = re.match(r'^(T\d+)C([\d.]+)$', ln)
        if m: tools[m.group(1)] = float(m.group(2)); continue
        m = re.match(r'^(T\d+)$', ln)
        if m: cur = m.group(1); continue
        if re.match(r'^X[+-]?[\d.]+Y[+-]?[\d.]+', ln) and cur: cnt[cur] += 1
    out = Counter()
    for t, n in cnt.items(): out[tools.get(t, t)] += n
    return {'tools_mm': {('%.3f' % k): v for k, v in sorted(out.items())}, 'total': sum(out.values())}

def find_files(G):
    """按后缀识别层文件；兼容任意前缀命名。"""
    ext = {}
    for f in os.listdir(G):
        p = os.path.join(G, f)
        if not os.path.isfile(p): continue
        u = f.upper()
        for e in ('.GTL', '.GBL', '.G1', '.G2', '.G3', '.GTS', '.GBS', '.GTP', '.GBP', '.GTO', '.GBO', '.GKO', '.GM1'):
            if u.endswith(e) and e not in ext:
                ext[e] = p
        if u.endswith('.DRL'):
            ext.setdefault('_DRLS', []).append(p)
        if u.endswith('.GDD'):
            ext['.GDD'] = p
    # G1/G2 在内层时按 Gerber_InnerLayer1/2 命名更可靠
    for f in os.listdir(G):
        p = os.path.join(G, f); u = f.upper()
        m = re.search(r'INNERLAYER(\d+)\.G(\d)$', u)
        if m: ext['.G' + m.group(1)] = p
    return ext

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('gerber_dir')
    ap.add_argument('--scale', type=int, default=50)
    ap.add_argument('--margin', type=float, default=1.0)
    ap.add_argument('--json', default=None)
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()
    if Image is None:
        print('需要 Pillow：pip install pillow'); sys.exit(2)
    G = a.gerber_dir
    ext = find_files(G)
    need = {'.GTL': '顶铜', '.GBL': '底铜', '.GTS': '顶阻焊', '.GTO': '顶丝印', '.GKO': '板框'}
    missing = [k for k in need if k not in ext]
    res = {'dir': G, 'missing_layers': missing, 'scale_px_per_mm': a.scale}
    if '.GKO' not in ext:
        print('缺板框层(.GKO/.GM1)，无法定位'); sys.exit(1)
    gko_aps, gko_ops = parse_gerber(ext['.GKO'])
    bb = bbox_of(gko_ops, gko_aps)
    ox, oy, ex, ey = bb
    res['board'] = {'w_mm': round(ex - ox, 3), 'h_mm': round(ey - oy, 3),
                    'raw_bbox': [round(ox, 3), round(oy, 3), round(ex, 3), round(ey, 3)]}
    m = a.margin
    view = (ox - m, oy - m, (ex - ox) + 2 * m, (ey - oy) + 2 * m)

    def board_coords(c):
        # 换算到板坐标：原点=板框左上角，y 向下
        return dict(px=c['px'], area_mm2=c['area_mm2'],
                    x1=round(c['x1'] - (ox - m), 2), x2=round(c['x2'] - (ox - m), 2),
                    y1=round(c['y1'] - (oy - m), 2), y2=round(c['y2'] - (oy - m), 2))

    pairs = [('.GTO', '.GTS', '丝印∩阻焊开窗(顶层)'), ('.GTO', '.GTP', '丝印∩钢网(顶层)'), ('.GBO', '.GBS', '丝印∩阻焊开窗(底层)')]
    res['overlaps'] = {}
    for la, lb, label in pairs:
        if la in ext and lb in ext:
            ia, _, _ = render(ext[la], a.scale, view)
            ib, _, _ = render(ext[lb], a.scale, view)
            cl = [board_coords(c) for c in overlap_clusters(ia, ib, a.scale, view, min_px=2)]
            res['overlaps'][label] = {'clusters': len(cl), 'total_px': sum(c['px'] for c in cl),
                                      'total_mm2': round(sum(c['area_mm2'] for c in cl), 4), 'detail': cl[:30]}
        else:
            res['overlaps'][label] = {'skipped': True}

    # 阻焊/钢网 与 铜焊盘 flash 对比
    def load(p):
        aps, ops = parse_gerber(p)
        return aps, ops
    res['mask_paste'] = {}
    for cu, ot, label, kind in (('.GTL', '.GTS', '顶层铜 vs 阻焊', 'mask'),
                                ('.GBL', '.GBS', '底层铜 vs 阻焊', 'mask'),
                                ('.GTL', '.GTP', '顶层铜 vs 钢网', 'paste')):
        if cu in ext and ot in ext:
            apsC, opsC = load(ext[cu]); apsO, opsO = load(ext[ot])
            res['mask_paste'][label] = compare_flash_layers(cu, apsC, opsC, ot, apsO, opsO, kind)

    res['drills'] = {}
    for p in ext.get('_DRLS', []):
        res['drills'][os.path.basename(p)] = parse_drill(p)

    if a.json:
        json.dump(res, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    if not a.quiet:
        b = res['board']
        print('Gerber 目录: %s' % G)
        print('缺层: %s' % (', '.join(missing) if missing else '无'))
        print('板框包围盒: %.3f × %.3f mm' % (b['w_mm'], b['h_mm']))
        for label, o in res['overlaps'].items():
            if o.get('skipped'): print('%s: 跳过(缺层)' % label); continue
            print('%s: %d 簇 / %d px / %.4f mm²' % (label, o['clusters'], o['total_px'], o['total_mm2']))
            for c in o['detail'][:12]:
                print('   %4dpx  (%.2f,%.2f)-(%.2f,%.2f)  %.4fmm²' % (c['px'], c['x1'], c['y1'], c['x2'], c['y2'], c['area_mm2']))
        for label, r in res['mask_paste'].items():
            if r.get('kind') == 'paste':
                print('%s: 铜flash %d / 对方flash %d / 匹配 %d（另焊盘内分割 %d）/ 对方多出 %d / 对方过大 %d / 仅铜flash %d（内缩 %d 处，正常不判缺陷）' % (
                    label, r['copper_flashes'], r['other_flashes'], r['matched'], r['segmented_in_pad'],
                    r['other_without_copper'], r['other_oversize'], r['copper_only_flashes'], r['smaller_info']))
                keys = ('samples_no_cu', 'samples_big', 'samples_cu_only', 'samples_segmented')
            else:
                print('%s: 铜flash %d / 对方flash %d / 匹配 %d / 对方多出 %d / 对方过小 %d / 对方超大 %d / 仅铜flash %d' % (
                    label, r['copper_flashes'], r['other_flashes'], r['matched'], r['other_without_copper'],
                    r['other_smaller_than_copper'], r['other_oversize'], r['copper_only_flashes']))
                keys = ('samples_no_cu', 'samples_small', 'samples_big', 'samples_cu_only')
            for key in keys:
                if r.get(key): print('   %s: %s' % (key, r[key][:4]))
        for fn, d in res['drills'].items():
            print('%s: %d 孔  %s' % (fn, d['total'], d['tools_mm']))

def _utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except Exception:
            pass


if __name__ == '__main__':
    _utf8()
    sys.exit(main())
