#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lc_gateway.py — 嘉立创 EDA 专业版（EasyEDA Pro）网关客户端 + 改板闭环（纯标准库）

前置（用户只需点一次）：
      嘉立创 EDA 专业版 → 顶部菜单 **Run API Gateway → 开启桥接...** →（"设置..." 可看端口/令牌）
      成功后本机生成 %LOCALAPPDATA%/easyeda-gateway/endpoint.json 与 tokens.json；
      再打开工程并停在 PCB 页。没有网关/未开启桥接时本脚本报 OFFLINE（不会改坏工程）。

用法（命令行）：
  python lc_gateway.py status                     # 网关是否在线 + 工具数 + 当前活动文档
  python lc_gateway.py tools                      # 列出网关 MCP 工具
  python lc_gateway.py probe                      # 打印 line/via/pad/component 的字段名（版本变化先跑这个）
  python lc_gateway.py js "<async JS 代码>"        # 在 EDA 里执行 eda.* 脚本并返回结果
  python lc_gateway.py call eda_check '{"action":"run_drc","target":"pcb"}'
  python lc_gateway.py drc                        # DRC + UNROUTED 数字
  python lc_gateway.py cycle <pcb_uuid>           # 保存 → 关 → 重开 → 等加载（之后再做 drc）
  python lc_gateway.py rebuild                    # rebuildAllCopperRegions
  python lc_gateway.py gerber <zip路径> [解压目录]  # 导出 Gerber 并可选解压
  python lc_gateway.py snapshot out.json          # 导出 lines/vias/pads/comps 快照（供 pcb_audit.py）
  python lc_gateway.py stackup stackup.json       # 导出真实叠层（getStackup，供 pcb_signal_check.py --stackup 做 ps 级时延/通道仿真）
  # 完整板级 SI：python pcb_signal_check.py snap.json --stackup stackup.json --simulate --json si.json

作为模块：
  import lc_gateway as gw
  gw.js("..."); gw.drc(); gw.unrouted(); gw.cycle(uuid); gw.export_gerber(zip_path); gw.snapshot()
  批量改板：gw.route_tracks(tracks)（20 条/批）、gw.add_vias(vias)（40 个/批）；叠层：gw.stackup()

已知接口（EasyEDA Pro 4.1.x，版本升级前先 probe 一遍）：
  eda.pcb_PrimitiveLine/Via/Pad/Component.getAll()
  eda.pcb_PrimitiveLine.modify(id,{lineWidth|startX..}), eda.pcb_PrimitiveComponent.modify(id,{x,y})
  eda.pcb_PrimitivePour.rebuildAllCopperRegions()
  eda_check  action=run_drc|get_unrouted target=pcb
  eda_project action=open_page|get_status|save_document uuid=<pcb uuid>
  eda_export  action=export_gerber path=<可写目录> overwrite=true
"""
import json, os, sys, time, urllib.request

TIMEOUT = 180


# ---------------------------------------------------------------- 配置与 RPC
def _home():
    if os.environ.get('EASYEDA_GATEWAY_HOME'):
        return os.environ['EASYEDA_GATEWAY_HOME']
    cands = [
        os.path.join(os.environ.get('LOCALAPPDATA', ''), 'easyeda-gateway'),
        os.path.join(os.environ.get('APPDATA', ''), 'easyeda-gateway'),
        os.path.expanduser('~/.easyeda-gateway'),
        os.path.expanduser('~/.config/easyeda-gateway'),
        os.path.expanduser('~/Library/Application Support/easyeda-gateway'),
    ]
    for c in cands:
        if c and os.path.isdir(c) and os.path.exists(os.path.join(c, 'endpoint.json')):
            return c
    raise RuntimeError(
        '找不到 easyeda-gateway 配置（endpoint.json）。请先在嘉立创 EDA 专业版顶部菜单点 '
        '"Run API Gateway → 开启桥接..."（"设置..." 里可看端口/令牌），再打开工程 PCB 页面；'
        '配置默认在 %LOCALAPPDATA%/easyeda-gateway/，自定义路径可设环境变量 EASYEDA_GATEWAY_HOME。')


def _cfg():
    home = _home()
    ep = json.load(open(os.path.join(home, 'endpoint.json'), encoding='utf-8'))
    tk = json.load(open(os.path.join(home, 'tokens.json'), encoding='utf-8'))
    return 'http://%s:%s/mcp' % (ep.get('host', '127.0.0.1'), ep['port']), tk['agent']


def rpc(method, params=None, _id=1, timeout=TIMEOUT):
    url, tok = _cfg()
    body = {'jsonrpc': '2.0', 'id': _id, 'method': method}
    if params is not None:
        body['params'] = params
    req = urllib.request.Request(
        url, data=json.dumps(body).encode('utf-8'),
        headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        txt = r.read().decode('utf-8')
    return json.loads(txt) if txt.strip() else None


def online(timeout=5):
    """快速探测网关是否可达（一次 tools/list，不重试）。返回 (True, 工具数) 或 (False, 错误文本)。"""
    try:
        r = rpc('tools/list', timeout=timeout) or {}
        return True, len(((r.get('result') or {}).get('tools')) or [])
    except Exception as e:
        return False, str(e)


def call(name, args=None, retries=3, retry_wait=4):
    """调一个网关工具，返回文本结果；失败返回 'ERR:...'。"""
    last = None
    for _ in range(retries):
        try:
            r = rpc('tools/call', {'name': name, 'arguments': args or {}})
            if r.get('error'):
                return 'ERR:' + json.dumps(r['error'], ensure_ascii=False)
            txt = r['result']['content'][0]['text']
            # 大结果会被转存为文件
            if txt[:200].lstrip().startswith('{') and '__largeResult' in txt[:400]:
                try:
                    j = json.loads(txt)
                    if j.get('path') and os.path.exists(j['path']):
                        txt = open(j['path'], encoding='utf-8', errors='ignore').read()
                except Exception:
                    pass
            return txt
        except Exception as e:  # 网关冷启动/暂时忙
            last = e
            time.sleep(retry_wait)
    return 'ERR:' + str(last)


def js(code, intent='js'):
    """在 EDA 活动文档里执行一段 async JS（可用 await eda.*；必须 return 字符串/JSON）。"""
    return call('eda_script', {'code': code, 'intent': intent})


def js_json(code, intent='js', tries=3):
    """执行 JS 并把返回的 JSON 文本解析成 Python 对象；失败抛异常并带原文。"""
    txt = js(code, intent)
    for _ in range(tries):
        try:
            j = json.loads(txt)
            if isinstance(j, str):          # 被二次序列化
                j = json.loads(j)
            return j
        except Exception:
            if txt.startswith('ERR'):
                break
            time.sleep(1)
    raise RuntimeError('JS 返回非 JSON: ' + str(txt)[:300])


# ---------------------------------------------------------------- 闭环动作
def drc():
    """重开后跑一次 DRC。返回 {'total': n, 'violations': [...]}；-1 表示调用/解析失败（附 raw）。"""
    t = call('eda_check', {'action': 'run_drc', 'target': 'pcb'})
    try:
        d = json.loads(t)
        total = d.get('total')
        return {'total': int(total) if total is not None else -1,
                'violations': d.get('violations') or []}
    except Exception:
        return {'total': -1, 'violations': [], 'raw': str(t)[:300]}


def unrouted():
    """返回 (未布线数, 明细列表)；调用/解析失败返回 (-1, [])（明细永远是列表，便于直接遍历）。"""
    t = call('eda_check', {'action': 'get_unrouted', 'target': 'pcb'})
    try:
        d = json.loads(t)
        n = d.get('unroutedCount')
        items = d.get('unrouted') or []
        if not isinstance(items, list):
            items = []
        return (int(n) if n is not None else -1), items
    except Exception:
        return -1, []


def rebuild():
    return js("try{ await eda.pcb_PrimitivePour.rebuildAllCopperRegions(); return 'rebuilt'; }"
              "catch(e){ return 'ERR:'+e.message; }", 'rebuild pours')


def route_tracks(tracks):
    """批量布线：tracks=[{net, layer, width, points:[[x,y],...]}]（走 eda_pcb route_tracks，20 条/批）。
    返回列表，每项是网关原文；失败项以 ERR: 开头。"""
    out = []
    for i in range(0, len(tracks), 20):
        out.append(call('eda_pcb', {'action': 'route_tracks', 'tracks': tracks[i:i + 20]}))
    return out


def add_vias(vias):
    """批量打孔：vias=[{net, x, y, diameter, holeDiameter}]（走 eda_pcb add_vias，40 个/批）。"""
    out = []
    for i in range(0, len(vias), 40):
        out.append(call('eda_pcb', {'action': 'add_vias', 'vias': vias[i:i + 40]}))
    return out


def stackup():
    """读取当前 PCB 的叠层与铜厚（eda.pcb_Layer.getStackup，beta；字段以实测为准）。"""
    return js("try{ const s=await eda.pcb_Layer.getStackup(); return JSON.stringify(s); }"
              "catch(e){ return 'ERR:'+e.message; }", 'stackup')


def save(uuid):
    return call('eda_project', {'action': 'save_document', 'uuid': uuid})


def close_page(uuid):
    """open_page 拿 tabId → closeDocument；返回关闭结果文本。"""
    r = call('eda_project', {'action': 'open_page', 'uuid': uuid})
    try:
        tab = json.loads(r).get('tabId')
    except Exception:
        tab = None
    if not tab:
        return 'no tabId: ' + r[:120]
    return js("try{ const r=await eda.dmt_EditorControl.closeDocument('%s'); return JSON.stringify(r); }"
              "catch(e){ return 'ERR:'+e.message; }" % tab, 'close page')


def wait_active(timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            s = call('eda_project', {'action': 'get_status'})
            d = json.loads(s)
            docs = d.get('documents') or []
            act = [(x.get('uuid'), x.get('type') or x.get('docType')) for x in docs if x.get('active') or x.get('isActive')]
            if act:
                return act
        except Exception:
            pass
        time.sleep(2)
    return []


def cycle(uuid, reopen_wait=10):
    """标准复验前置：保存 → 关闭页面 → 重新打开 → 等文档就绪。之后调用 drc()/unrouted()。"""
    out = {'save': save(uuid)[:160]}
    out['close'] = close_page(uuid)[:160]
    time.sleep(2)
    out['open'] = call('eda_project', {'action': 'open_page', 'uuid': uuid})[:160]
    out['active'] = wait_active(60)
    time.sleep(reopen_wait)
    return out


def export_gerber(zip_path, unpack_dir=None):
    """导出 Gerber 到可写目录（不要放工程受限目录，否则 SAVE_FAILED）；可选解压。"""
    r = call('eda_export', {'action': 'export_gerber', 'path': zip_path, 'overwrite': True})
    res = {'raw': str(r)[:200], 'zip': zip_path, 'exists': os.path.exists(zip_path)}
    if unpack_dir and os.path.exists(zip_path):
        import zipfile
        os.makedirs(unpack_dir, exist_ok=True)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(unpack_dir)
        res['files'] = len(os.listdir(unpack_dir))
    return res


# ---------------------------------------------------------------- 快照（字段做了多版本兼容）
SNAP_JS = r"""
const g=(o,...ks)=>{for(const k of ks){if(o&&o[k]!==undefined&&o[k]!==null&&o[k]!=='')return o[k];}return null;};
const o={};
const lines=await eda.pcb_PrimitiveLine.getAll();
o.lines=lines.map(l=>({id:g(l,'primitiveId','id'),net:g(l,'netName','net'),layer:g(l,'layerId','layer'),
  x1:g(l,'startX','x1'),y1:g(l,'startY','y1'),x2:g(l,'endX','x2'),y2:g(l,'endY','y2'),
  w:g(l,'lineWidth','width')}));
const vias=await eda.pcb_PrimitiveVia.getAll();
o.vias=vias.map(v=>({id:g(v,'primitiveId','id'),x:g(v,'x','centerX'),y:g(v,'y','centerY'),
  net:g(v,'netName','net'),d:g(v,'diameter','outerDiameter'),h:g(v,'holeDiameter','hole'),layer:g(v,'layerId','layer')}));
const pads=await eda.pcb_PrimitivePad.getAll();
o.pads=pads.map(p=>{const pa=Array.isArray(p.pad)?p.pad:null;return {id:g(p,'primitiveId','id'),num:g(p,'padNumber','number'),layer:g(p,'layerId','layer'),
  x:g(p,'x','centerX'),y:g(p,'y','centerY'),net:g(p,'netName','net'),hole:g(p,'hole'),
  shape:pa?pa[0]:g(p,'shape'),
  w:pa?pa[1]:g(p,'width','padWidth','w'),h:(pa&&pa.length>2)?pa[2]:g(p,'height','padHeight','h')};});
const comps=await eda.pcb_PrimitiveComponent.getAll();
o.comps=comps.map(c=>({id:g(c,'primitiveId','id'),des:g(c,'designator'),x:g(c,'x'),y:g(c,'y'),
  rot:g(c,'rotation'),layer:g(c,'layerId','layer'),fp:c.footprint&&c.footprint.uuid,fpn:c.footprint&&c.footprint.name}));
return JSON.stringify(o);
"""


def snapshot():
    return js_json(SNAP_JS, 'snapshot pcb')


def probe():
    """返回每类图元第一项的字段名 + 样例值，版本差异先看这个。"""
    code = r"""
const types=['pcb_PrimitiveLine','pcb_PrimitiveVia','pcb_PrimitivePad','pcb_PrimitiveComponent','pcb_PrimitivePour'];
const out={};
for(const t of types){
  try{ const a=await eda[t].getAll(); const one=a[0]||{};
    const k={}; for(const n of Object.keys(one)){ const v=one[n]; k[n]=(typeof v==='object')?(v===null?null:Array.isArray(v)?'[array]':'{obj}'):String(v).slice(0,40); }
    out[t]={count:a.length, keys:k};
  }catch(e){ out[t]={error:String(e && e.message||e)}; }
}
return JSON.stringify(out);
"""
    return js_json(code, 'probe api')


# ---------------------------------------------------------------- CLI
GATEWAY_CMDS = ('tools', 'probe', 'js', 'call', 'drc', 'cycle', 'rebuild', 'gerber', 'snapshot', 'stackup')
OFFLINE_HINT = ('请先打开嘉立创 EDA 专业版并停在 PCB 页面，点顶部菜单 '
                'Run API Gateway → 开启桥接...（"设置..." 可看端口/令牌）后重试。')


def _main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 0
    cmd = argv[1]
    if cmd == 'status':
        ok, info = online()
        if not ok:
            print('gateway OFFLINE:', info)
            return 1
        print('gateway ONLINE, tools:', info)
        print('status:', call('eda_project', {'action': 'get_status'})[:400])
        return 0
    if cmd not in GATEWAY_CMDS:
        print(__doc__)
        return 2
    # 所有需要网关的命令先做一次快速连通性探测：离线时立即提示并返回 1，不抛 traceback
    ok, info = online()
    if not ok:
        print('gateway OFFLINE:', info)
        print(OFFLINE_HINT)
        return 1
    try:
        return _dispatch(cmd, argv)
    except Exception as e:
        print('失败:', e)
        return 1


def _dispatch(cmd, argv):
    if cmd == 'tools':
        for t in rpc('tools/list').get('result', {}).get('tools', []):
            print('-', t['name'], '::', (t.get('description') or '').split('\n')[0][:110])
    elif cmd == 'probe':
        print(json.dumps(probe(), ensure_ascii=False, indent=1)[:4000])
    elif cmd == 'js':
        print(js(argv[2]))
    elif cmd == 'call':
        print(call(argv[2], json.loads(argv[3]) if len(argv) > 3 else {}))
    elif cmd == 'drc':
        d = drc(); print('DRC TOTAL', d['total'])
        if d['total'] < 0 and d.get('raw'):
            print('  raw:', d['raw'])
        for v in d['violations'][:40]:
            print('  ', v)
        n, u = unrouted(); print('UNROUTED', n)
        for x in u[:20]:
            print('  ', x)
        if d['total'] < 0 or n < 0:
            print('DRC/UNROUTED 查询失败（退出码 1；确认已停在 PCB 页面或看上方 raw）')
            return 1
    elif cmd == 'cycle':
        print(json.dumps(cycle(argv[2]), ensure_ascii=False)[:600])
    elif cmd == 'rebuild':
        print(rebuild())
    elif cmd == 'gerber':
        up = argv[3] if len(argv) > 3 else None
        print(json.dumps(export_gerber(argv[2], up), ensure_ascii=False))
    elif cmd == 'snapshot':
        snap = snapshot()
        with open(argv[2], 'w', encoding='utf-8') as f:
            json.dump(snap, f, ensure_ascii=False)
        print('snapshot ->', argv[2], {k: len(v) for k, v in snap.items()})
    elif cmd == 'stackup':
        raw = stackup()
        if isinstance(raw, str) and raw.startswith('ERR:'):
            print('stackup 读取失败:', raw, file=sys.stderr)
            return 1
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
        except Exception as e:
            print('stackup 返回不是 JSON:', str(raw)[:300], e, file=sys.stderr)
            return 1
        out = argv[2] if len(argv) > 2 else None
        if out:
            with open(out, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            print('stackup ->', out, {'layers': len(data.get('layers') or []),
                                      'total': data.get('totalThickness'), 'unit': data.get('unit')})
        else:
            print(json.dumps(data, ensure_ascii=False)[:2000])
    return 0


def _utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except Exception:
            pass


if __name__ == '__main__':
    _utf8()
    sys.exit(_main(sys.argv))
