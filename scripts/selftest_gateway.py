#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest_gateway.py — 用本地“假网关”验证 lc_gateway.py 全链路（不需要 EDA）。

为什么需要：lc_gateway.py 的在线路径依赖本机 EasyEDA Pro 的 Run API Gateway 桥接；
桥接没开时只能验证到 OFFLINE 分支。本脚本起一个 127.0.0.1 的假 MCP 网关（实现
initialize/tools/list/tools/call 的同一协议、同一 Bearer 鉴权、同样的返回文本格式），
把 status/probe/drc/cycle/snapshot/gerber/js/route_tracks/add_vias 全部跑一遍，
并把 snapshot 结果直接喂给 pcb_audit.analyze 校验指标计算。

用法：  python selftest_gateway.py        # 全部通过返回 0；失败打印 FAIL 并返回 1
注意：  这是客户端协议自测，不能代替真实 EDA 的验证（字段值来自真实板子的比例示例）。
"""
import json, os, shutil, sys, tempfile, threading, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

TOKEN = 'selftest-agent-token-0123456789'
CALLS = []           # 记录收到的 tools/call 名称，供断言
FAIL = {'drc': False, 'unrouted': False}   # 置 True 让假网关对相应检查返回 ERR 文本，验证失败分支

# ---- 模拟数据：字段形状与真实板子一致（pad 为数组 ["RECT",w,h,rot]；hole 为数组/None）
SNAP = {
    'lines': [
        {'id': 'l1', 'net': 'VCC_5V', 'layer': 1, 'x1': 0, 'y1': 0, 'x2': 300, 'y2': 0, 'w': 32},
        {'id': 'l2', 'net': 'VCC_5V', 'layer': 1, 'x1': 300, 'y1': 0, 'x2': 600, 'y2': 0, 'w': 8},    # 瓶颈段
        {'id': 'l3', 'net': 'SIG_A', 'layer': 1, 'x1': 0, 'y1': 50, 'x2': 200, 'y2': 50, 'w': 8},
        {'id': 'l4', 'net': 'SIG_B', 'layer': 2, 'x1': 0, 'y1': 80, 'x2': 40, 'y2': 80, 'w': 7.5},
    ],
    'vias': [
        {'id': 'v1', 'x': 100, 'y': 100, 'net': 'GND', 'd': 24, 'h': 12, 'layer': 1},
        {'id': 'v2', 'x': 300, 'y': 100, 'net': 'GND', 'd': 24, 'h': 12, 'layer': 1},
        {'id': 'v3', 'x': 500, 'y': 100, 'net': 'SIG_A', 'd': 24, 'h': 12, 'layer': 1},
    ],
    'pads': [
        {'id': 'p1', 'num': '1', 'layer': 1, 'x': 100, 'y': 100, 'net': 'GND', 'hole': None,
         'shape': 'RECT', 'w': 60, 'h': 60},                      # 同网盘中孔
        {'id': 'p2', 'num': '2', 'layer': 1, 'x': 500, 'y': 100, 'net': 'SIG_B', 'hole': None,
         'shape': 'RECT', 'w': 60, 'h': 60},                      # 异网盘中孔
        {'id': 'p3', 'num': '3', 'layer': 1, 'x': 800, 'y': 100, 'net': 'SIG_A', 'hole': None,
         'shape': 'RECT', 'w': 30, 'h': 30},
        {'id': 'p4', 'num': 'A1', 'layer': 12, 'x': 900, 'y': 100, 'net': '', 'hole': ['ROUND', 106.3],
         'shape': 'ELLIPSE', 'w': 120, 'h': 120},
    ],
    'comps': [
        {'id': 'c1', 'des': 'R1', 'x': 0, 'y': 0, 'rot': 0, 'layer': 1, 'fp': 'fp1', 'fpn': 'R0402'},
        {'id': 'c2', 'des': None, 'x': 5, 'y': 5, 'rot': 90, 'layer': 1, 'fp': 'fp2', 'fpn': 'C0402'},
    ],
}

PROBE = {
    'pcb_PrimitiveLine': {'count': 4, 'keys': {'primitiveId': 'l1', 'net': 'GND', 'layer': '1'}},
    'pcb_PrimitiveVia': {'count': 3, 'keys': {'x': '100', 'y': '100', 'diameter': '24'}},
    'pcb_PrimitivePad': {'count': 4, 'keys': {'padNumber': '1', 'pad': '{obj}', 'hole': '{obj}'}},
    'pcb_PrimitiveComponent': {'count': 2, 'keys': {'designator': 'R1', 'footprint': '{obj}'}},
    'pcb_PrimitivePour': {'count': 3, 'keys': {'primitiveId': 'p1'}},
}


def _large_payload():
    """让 call() 走一次 __largeResult 文件回读分支。"""
    p = os.path.join(_TMP, 'large_result.json')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(json.dumps({'ok': True, 'items': [1, 2, 3]}, ensure_ascii=False))
    return json.dumps({'__largeResult': True, 'path': p})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        auth = self.headers.get('Authorization') or ''
        n = int(self.headers.get('Content-Length') or 0)
        try:
            req = json.loads(self.rfile.read(n).decode('utf-8'))
        except Exception:
            return self._send(400, {'error': 'bad json'})
        if auth != 'Bearer ' + TOKEN:
            return self._send(401, {'error': 'unauthorized'})
        mid = req.get('id', 1)
        method = req.get('method')
        p = req.get('params') or {}

        def ok(result):
            self._send(200, {'jsonrpc': '2.0', 'id': mid, 'result': result})

        def text(s):
            ok({'content': [{'type': 'text', 'text': s}], 'isError': False})

        if method == 'initialize':
            return ok({'protocolVersion': '2024-11-05', 'serverInfo': {'name': 'mock-gateway', 'version': '1.0'}})
        if method == 'tools/list':
            return ok({'tools': [{'name': n_, 'description': 'mock ' + n_}
                                 for n_ in ('eda_project', 'eda_pcb', 'eda_check', 'eda_export', 'eda_script')]})
        if method != 'tools/call':
            return ok({})

        name = p.get('name')
        args = p.get('arguments') or {}
        CALLS.append(name)

        if name == 'eda_script':
            code = args.get('code') or ''
            if 'o.lines' in code:
                return text(json.dumps(SNAP, ensure_ascii=False))
            if "types=['pcb_PrimitiveLine'" in code:
                return text(json.dumps(PROBE, ensure_ascii=False))
            if 'rebuildAllCopperRegions' in code:
                return text('rebuilt')
            if 'closeDocument' in code:
                return text('{"closed":true}')
            if 'getStackup' in code:
                return text(json.dumps({'layers': [{'id': 1, 'copper': 1.0}, {'id': 2, 'copper': 0.5}]}))
            if '__mock_large__' in code:
                return text(_large_payload())
            if 'JSON.stringify(JSON.stringify' in code:
                return text(json.dumps(json.dumps({'a': 1})))   # 与真实 EDA 一样返回“被二次序列化”的字符串
            return text('OK')
        if name == 'eda_check':
            act = args.get('action')
            if act == 'run_drc':
                if FAIL['drc']:
                    return text('ERR:mock drc failure')
                return text(json.dumps({'total': 0, 'violations': []}))
            if act == 'get_unrouted':
                if FAIL['unrouted']:
                    return text('ERR:mock unrouted failure')
                return text(json.dumps({'unroutedCount': 0, 'unrouted': []}))
            return text('ERR:unknown action ' + str(act))
        if name == 'eda_project':
            act = args.get('action')
            if act == 'get_status':
                return text(json.dumps({'documents': [{'uuid': 'mock-doc-uuid-0001', 'type': 'pcb', 'active': True}]}))
            if act == 'save_document':
                return text(json.dumps({'saved': True, 'target': 'pcb'}))
            if act == 'open_page':
                return text(json.dumps({'tabId': 'mock-doc-uuid-0001@mock', 'ready': True}))
            return text('ERR:unknown action ' + str(act))
        if name == 'eda_export':
            if args.get('action') == 'export_gerber':
                zp = args.get('path')
                with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
                    z.writestr('Gerber_BoardOutlineLayer.GKO', 'G04 mock*')
                    z.writestr('Gerber_TopLayer.GTL', 'G04 mock*')
                return text(json.dumps({'exported': True, 'path': zp}))
            return text('ERR:unknown action')
        if name == 'eda_pcb':
            if args.get('action') in ('route_tracks', 'add_vias'):
                key = 'tracks' if args.get('action') == 'route_tracks' else 'vias'
                return text(json.dumps({'ok': True, 'n': len(args.get(key) or [])}))
            return text('ERR:unknown action')
        return text('ERR:unknown tool ' + str(name))


# ---- 断言小工具
_PASS, _FAIL = 0, 0


def check(cond, msg):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print('  PASS', msg)
    else:
        _FAIL += 1
        print('  FAIL', msg)


def main():
    global _TMP
    _TMP = tempfile.mkdtemp(prefix='lcgw_selftest_')
    home = os.path.join(_TMP, 'gateway')
    os.makedirs(home)
    srv = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with open(os.path.join(home, 'endpoint.json'), 'w', encoding='utf-8') as f:
        json.dump({'service': 'easyeda-gateway', 'host': '127.0.0.1', 'port': port, 'pid': os.getpid()}, f)
    with open(os.path.join(home, 'tokens.json'), 'w', encoding='utf-8') as f:
        json.dump({'agent': TOKEN, 'panel': 'x'}, f)
    os.environ['EASYEDA_GATEWAY_HOME'] = home

    import lc_gateway as gw
    import pcb_audit

    print('[1] 协议与配置')
    tl = gw.rpc('tools/list')['result']['tools']
    check(len(tl) == 5, 'tools/list 返回 5 个工具')

    print('[2] js / 大结果回读 / 双次序列化')
    check(gw.js("await eda.pcb_PrimitivePour.rebuildAllCopperRegions(); return 'rebuilt';") == 'rebuilt', 'js 执行 rebuild 返回 rebuilt')
    lr = gw.js('/*__mock_large__*/')
    check('__largeResult' not in lr and json.loads(lr)['ok'] is True, '大结果标记被自动替换为文件内容')
    j = gw.js_json('return JSON.stringify(JSON.stringify({a:1}))')
    check(j == {'a': 1}, 'js_json 兼容“二次序列化”的返回值')

    print('[3] probe / stackup')
    pr = gw.probe()
    check(pr['pcb_PrimitivePad']['count'] == 4 and 'pad' in pr['pcb_PrimitivePad']['keys'], 'probe 返回焊盘字段名')

    print('[4] DRC / UNROUTED')
    d = gw.drc()
    check(d['total'] == 0 and d['violations'] == [], 'drc() 解析 total=0')
    n, u = gw.unrouted()
    check(n == 0 and u == [], 'unrouted() 解析 unroutedCount=0')

    print('[5] cycle（保存 → 关闭 → 重开 → 等就绪）')
    c = gw.cycle('mock-doc-uuid-0001', reopen_wait=0)
    check(c['active'] and c['active'][0][0] == 'mock-doc-uuid-0001', 'cycle 后 wait_active 拿到活动文档')

    print('[6] gerber 导出与解压')
    zp = os.path.join(_TMP, 'out_gerber.zip')
    r = gw.export_gerber(zp, os.path.join(_TMP, 'gbr'))
    check(r['exists'] and r.get('files') == 2, 'export_gerber 落盘并解压 2 个文件')

    print('[7] route_tracks / add_vias 分批')
    rs = gw.route_tracks([{'net': 'GND', 'layer': 1, 'width': 8, 'points': [[0, 0], [10, 0]]}] * 25)
    vs = gw.add_vias([{'net': 'GND', 'x': 0, 'y': 0, 'diameter': 24, 'holeDiameter': 12}] * 85)
    check(len(rs) == 2 and len(vs) == 3, '25 条线分 2 批、85 个孔分 3 批')

    print('[8] snapshot → pcb_audit 指标')
    snap = gw.snapshot()
    m = pcb_audit.analyze(snap)
    check(m['counts'] == {'lines': 4, 'vias': 3, 'pads': 4, 'comps': 2}, '图元计数正确')
    check(m['bottleneck']['count'] == 1, '检出 1 段瓶颈线（w=8 < 50%×32 且长于 3w）')
    check(m['via']['total'] == 3 and m['via']['uniformity_pct'] == 100.0 and m['via']['gnd_share_pct'] == 66.7, '过孔统计正确')
    check(m['via_in_pad']['same_net'] == 1 and m['via_in_pad']['diff_net'] == 1, '盘中孔：同网 1、异网 1')
    check(m['pads']['pth'] == 1 and m['pads']['smd'] == 3, '焊盘 SMD/PTH 判别正确')
    check(m['comps']['missing_designator'] == ['c2'] and m['comps']['total'] == 2, '缺位号器件被标出')
    print('  --- pcb_audit 摘要 ---')
    for ln in pcb_audit._summary(m).split('\n'):
        print('  |', ln)

    print('[9] CLI 冒烟（status / tools / probe / drc / snapshot / gerber）')
    import subprocess
    env = dict(os.environ, EASYEDA_GATEWAY_HOME=home)
    gwpy = os.path.join(HERE, 'lc_gateway.py')

    def cli(*a):
        r = subprocess.run([sys.executable, gwpy] + list(a), capture_output=True, text=True,
                           timeout=60, env=env, encoding='utf-8', errors='ignore')
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    rc, o = cli('status')
    check(rc == 0 and 'gateway ONLINE, tools: 5' in o and 'mock-doc-uuid-0001' in o, 'CLI status 显示 ONLINE 与当前文档')
    rc, o = cli('tools')
    check(o.count('\n- ') >= 4 and 'eda_script' in o, 'CLI tools 列出工具')
    rc, o = cli('probe')
    check('"pcb_PrimitivePad"' in o, 'CLI probe 输出字段名')
    rc, o = cli('drc')
    check('DRC TOTAL 0' in o and 'UNROUTED 0' in o, 'CLI drc 打印 DRC TOTAL 0 / UNROUTED 0')
    snap_path = os.path.join(_TMP, 'cli_snap.json')
    rc, o = cli('snapshot', snap_path)
    check(os.path.exists(snap_path) and json.load(open(snap_path, encoding='utf-8'))['lines'][0]['id'] == 'l1',
          'CLI snapshot 落盘且内容可读')
    rc, o = cli('gerber', os.path.join(_TMP, 'cli_gerber.zip'), os.path.join(_TMP, 'cli_gbr'))
    check(os.path.exists(os.path.join(_TMP, 'cli_gerber.zip')) and '"files": 2' in o, 'CLI gerber 导出并解压')
    # pcb_audit CLI 离线分析
    r = subprocess.run([sys.executable, os.path.join(HERE, 'pcb_audit.py'), snap_path], capture_output=True,
                       text=True, timeout=60, encoding='utf-8', errors='ignore')
    check('盘中孔候选: 同网 1 / 异网 1' in (r.stdout or ''), 'pcb_audit.py 离线读取 snapshot 输出指标')

    print('[10] 失败返回：unrouted() 明细恒为列表，CLI 退出码非 0')
    FAIL['unrouted'] = True
    n, u = gw.unrouted()
    check(n == -1 and u == [], 'unrouted() 失败返回 (-1, [])，不是字符串')
    rc, o = cli('drc')
    check(rc == 1 and 'UNROUTED -1' in o and 'E R R' not in o and 'Traceback' not in o,
          'CLI drc 在 unrouted 失败时退出码 1，且不把 ERR 逐字符打印')
    FAIL['unrouted'] = False
    FAIL['drc'] = True
    d = gw.drc()
    check(d['total'] == -1 and d['violations'] == [] and 'raw' in d, 'drc() 失败返回 total=-1、空列表与 raw')
    rc, o = cli('drc')
    check(rc == 1 and 'DRC TOTAL -1' in o and 'raw:' in o, 'CLI drc 在 DRC 失败时退出码 1 并打印 raw')
    FAIL['drc'] = False

    print('[11] 鉴权失败与离线分支')
    with open(os.path.join(home, 'tokens.json'), 'w', encoding='utf-8') as f:
        json.dump({'agent': 'wrong-token', 'panel': 'x'}, f)
    r401 = gw.call('eda_project', {'action': 'get_status'}, retries=1, retry_wait=0)
    check(r401.startswith('ERR:'), '错误令牌被拒（返回 ERR:...）')
    with open(os.path.join(home, 'tokens.json'), 'w', encoding='utf-8') as f:
        json.dump({'agent': TOKEN, 'panel': 'x'}, f)
    with open(os.path.join(home, 'endpoint.json'), 'w', encoding='utf-8') as f:
        json.dump({'host': '127.0.0.1', 'port': 1, 'pid': 0}, f)
    try:
        gw.rpc('tools/list')
        off = False
    except Exception:
        off = True
    check(off, '端口关闭时 rpc 抛错')
    ok, info = gw.online()
    check(ok is False and info, 'online() 探测返回离线与原因')

    # 离线 CLI：每条命令都必须“友好提示 + 退出码 1 + 无 traceback”
    off_snap = os.path.join(_TMP, 'offline_snap.json')
    for args, label in ((('status',), 'status'), (('probe',), 'probe'), (('drc',), 'drc'),
                        (('snapshot', off_snap), 'snapshot'), (('tools',), 'tools')):
        rc, o = cli(*args)
        check(rc == 1 and 'gateway OFFLINE' in o and 'Traceback' not in o and 'E R R' not in o,
              'CLI %s 离线：退出码 1、只打印 gateway OFFLINE、无 traceback' % label)
    check(not os.path.exists(off_snap), 'CLI snapshot 离线时不写半截快照')
    r = subprocess.run([sys.executable, os.path.join(HERE, 'pcb_audit.py')], capture_output=True, text=True,
                       timeout=60, env=env, encoding='utf-8', errors='ignore')
    check(r.returncode == 1 and 'gateway OFFLINE' in (r.stdout or '')
          and 'Traceback' not in ((r.stdout or '') + (r.stderr or '')),
          'pcb_audit.py 无快照且离线：退出码 1、无 traceback')

    print('[12] 输入校验（陌生/空快照不当成“板子没问题”）与 UTF-8 管道输出')
    bad_snap = os.path.join(_TMP, 'bad_snap.json')
    json.dump({'ok': True, 'components': [], 'outlineIds': []}, open(bad_snap, 'w', encoding='utf-8'))
    r = subprocess.run([sys.executable, os.path.join(HERE, 'pcb_audit.py'), bad_snap], capture_output=True,
                       text=True, timeout=60, encoding='utf-8', errors='replace')
    out = (r.stdout or '') + (r.stderr or '')
    check(r.returncode == 1 and '格式不符' in out and 'Traceback' not in out,
          '陌生快照格式：pcb_audit 退出码 1 并提示“格式不符”（不静默输出全 0）')
    empty_snap = os.path.join(_TMP, 'empty_snap.json')
    json.dump({'lines': [], 'vias': [], 'pads': [], 'comps': []}, open(empty_snap, 'w', encoding='utf-8'))
    r = subprocess.run([sys.executable, os.path.join(HERE, 'pcb_audit.py'), empty_snap], capture_output=True,
                       text=True, timeout=60, encoding='utf-8', errors='replace')
    out = (r.stdout or '') + (r.stderr or '')
    check(r.returncode == 1 and '快照为空' in out and 'Traceback' not in out,
          '空快照：pcb_audit 退出码 1 并提示“快照为空”')
    clean = {k: v for k, v in os.environ.items() if k not in ('PYTHONIOENCODING', 'PYTHONUTF8')}
    r = subprocess.run([sys.executable, os.path.join(HERE, 'pcb_calc.py'), 'width', '1.5', '--oz', '1', '--dT', '10'],
                       capture_output=True, timeout=60, env=clean)
    try:
        txt = r.stdout.decode('utf-8')
        utf8_ok = r.returncode == 0 and '需要线宽' in txt
    except UnicodeDecodeError:
        utf8_ok = False
    check(utf8_ok, '无 PYTHONIOENCODING 时管道 stdout 仍为 UTF-8（其他 agent 捕获不乱码）')

    srv.shutdown()
    shutil.rmtree(_TMP, ignore_errors=True)
    print('\nRESULT: %d passed, %d failed' % (_PASS, _FAIL))
    return 0 if _FAIL == 0 else 1


def _utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except Exception:
            pass


if __name__ == '__main__':
    _utf8()
    sys.exit(main())
