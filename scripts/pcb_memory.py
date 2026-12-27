#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pcb_memory.py - 个人 PCB 习惯记忆（纯标准库，按 profile 隔离）

设计参考（见 references/10-memory-protocol.md）：
  - OpenClaw 记忆分层：USER.md(偏好指令) / MEMORY.md(长期) / memory/YYYY-MM-DD.md(日志)
  - fockus/skill-memory-bank、somestay07/claude-memory-skill：
      · 个人存储与项目存储分离，个人档不进仓库/不进技能包
      · 去重合并、只归档不硬删（supersede）、防膨胀（条数上限）
  - Agent Skills 渐进披露：本脚本只把 ≤60 条精简指令注入上下文，细节留文件

存储位置（技能目录只读，记忆绝不写进技能包）：
  ~/.pcb-industrial-design/memory/profiles/<profile>/habits.json   # 个人习惯（机读）
  ~/.pcb-industrial-design/memory/profiles/<profile>/PROFILE.md     # 同内容（人读，自动生成）
  当前工作目录/.pcb-memory/project.json                            # 项目事实（板子参数）
  当前工作目录/.pcb-memory/review-log.md                           # 评审/改板追加日志

profile 解析顺序：--profile > 环境变量 PCB_PROFILE > 系统用户名
记忆根目录：--home > 环境变量 PCB_MEMORY_HOME > ~/.pcb-industrial-design/memory

用法：
  python pcb_memory.py init
  python pcb_memory.py remember --category routing --level never \\
      --rule "电源线不得突变变细" --evidence "v30 用户追问'突然变细的电源线真的没事吗'"
  python pcb_memory.py show                 # 开工读这个：精简 Markdown 约束清单
  python pcb_memory.py list [--json]
  python pcb_memory.py hit --id h-001
  python pcb_memory.py forget --id h-001    # 归档（status=archived），不硬删
  python pcb_memory.py project set layers=4 board=RV1126BJ-core
  python pcb_memory.py project show
  python pcb_memory.py log --entry "v40 DRC=0 UNROUTED=0 丝印∩开窗 0 簇"
  python pcb_memory.py export --out my_habits.json
  python pcb_memory.py import --in my_habits.json
  python pcb_memory.py profiles | doctor
"""
import argparse
import getpass
import json
import os
import re
import sys
import unicodedata
from datetime import datetime

SCHEMA = 1
MAX_ACTIVE = 80          # 活跃个人习惯上限，防膨胀
SHOW_LIMIT = 60          # show 注入上限
LEVELS = ('never', 'must', 'should')
LEVEL_DESC = {
    'never': '禁忌（用户明确说“不要/不能/禁止”）',
    'must': '必须（用户反复强调的硬要求）',
    'should': '偏好（风格/默认做法，可被用户当次指令覆盖）',
}
CATEGORIES = (
    'safety', 'placement', 'routing', 'power', 'diff', 'pour', 'silkscreen',
    'mask', 'process', 'deliverable', 'report', 'workflow', 'other',
)
SEP = '-' * 62


# ------------------------------------------------------------------ 基础
def _utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except Exception:
            pass


def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def today():
    return datetime.now().strftime('%Y-%m-%d')


def slug(text):
    s = unicodedata.normalize('NFKC', str(text)).strip().lower()
    s = re.sub(r'[^a-z0-9._-]+', '-', s)
    return s.strip('-') or 'default'


def mem_home(arg=None):
    p = arg or os.environ.get('PCB_MEMORY_HOME') or os.path.join(
        os.path.expanduser('~'), '.pcb-industrial-design', 'memory')
    return os.path.abspath(os.path.expanduser(p))


def profile_id(arg=None):
    raw = arg or os.environ.get('PCB_PROFILE')
    if not raw:
        try:
            raw = getpass.getuser()
        except Exception:
            raw = os.environ.get('USERNAME') or os.environ.get('USER') or 'default'
    return slug(raw)


def project_dir(cwd=None):
    return os.path.join(os.path.abspath(cwd or os.getcwd()), '.pcb-memory')


def read_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write('\n')
    os.replace(tmp, path)


def norm_rule(text):
    s = unicodedata.normalize('NFKC', text).lower()
    return re.sub(r'[\s\u3000,.;:!?，。；：！？、（）()【】\[\]"\'“”‘’`~·—\-_/\\]+', '', s)


def _bigrams(s):
    return {s[i:i + 2] for i in range(max(0, len(s) - 1))}


def similar(a, b):
    """两条规则是否同一件事：规范化相等 / 包含且长度接近 / 二元组 Jaccard 高。"""
    na, nb = norm_rule(a), norm_rule(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(short) >= 6 and short in long_ and len(short) / len(long_) >= 0.35:
        return True
    ga, gb = _bigrams(na), _bigrams(nb)
    if ga and gb:
        j = len(ga & gb) / len(ga | gb)
        if j >= 0.55:
            return True
    return False


# ------------------------------------------------------------------ 读写
def empty_profile(pid):
    return {'schema': SCHEMA, 'profile': pid, 'created': now(), 'updated': now(), 'habits': []}


def profile_path(args, pid):
    return os.path.join(mem_home(getattr(args, 'home', None)), 'profiles', pid, 'habits.json')


def load_profile(args, pid):
    p = profile_path(args, pid)
    d = read_json(p, None)
    if not d:
        d = empty_profile(pid)
    d.setdefault('habits', [])
    return d


def render_profile_md(data):
    pid = data.get('profile', '?')
    active = [h for h in data.get('habits', []) if h.get('status', 'active') == 'active']
    out = ['# 个人 PCB 习惯画像（profile: %s）' % pid, '',
           '> 本文件由 `pcb_memory.py` 自动生成，勿手改；改习惯用 `remember` / `forget`。',
           '> 更新时间：%s ｜ 活跃 %d 条 ｜ 上限 %d 条' % (data.get('updated', ''), len(active), MAX_ACTIVE), '',
           '**生效优先级**：安全门禁 / A 级标准 ＞ 本文件 `never` ＞ `must` ＞ `should` ＞ 技能默认经验值（D 级）。',
           '本文件任何条目都不得覆盖 DRC=0、安规隔离、阻焊/开窗底线；冲突时须停下并提示用户。', '']
    for lv in LEVELS:
        items = [h for h in active if h.get('level') == lv]
        if not items:
            continue
        items.sort(key=lambda h: (-int(h.get('count', 1)), h.get('id', '')))
        out.append('## %s（%d）' % (LEVEL_DESC[lv], len(items)))
        for h in items:
            tag = h.get('category', 'other')
            out.append('- `%s` [%s] %s（命中×%d，最近 %s）' % (
                h.get('id', '?'), tag, h.get('rule', ''), int(h.get('count', 1)),
                (h.get('last_hit') or h.get('created') or '')[:10]))
        out.append('')
    if not active:
        out += ['（暂无个人习惯；用 `remember` 写入，或用 `import` 导入已有画像。）', '']
    return '\n'.join(out)


def save_profile(args, data, pid):
    data['updated'] = now()
    d = os.path.dirname(profile_path(args, pid))
    os.makedirs(d, exist_ok=True)
    write_json(profile_path(args, pid), data)
    with open(os.path.join(d, 'PROFILE.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(render_profile_md(data))


def next_id(data):
    mx = 0
    for h in data.get('habits', []):
        m = re.match(r'h-(\d+)$', h.get('id', ''))
        if m:
            mx = max(mx, int(m.group(1)))
    return 'h-%03d' % (mx + 1)


def record(args, data, category, level, rule, evidence='', scope='pcb'):
    """写入一条习惯；命中已有同类规则则计数 +1 并补证据（不重复建条）。"""
    rule = ' '.join(str(rule).split())
    if not rule:
        raise ValueError('rule 不能为空')
    category = category if category in CATEGORIES else 'other'
    if level not in LEVELS:
        raise ValueError('level 只能是 %s' % '/'.join(LEVELS))
    active = [h for h in data['habits'] if h.get('status', 'active') == 'active']
    for h in active:
        if similar(h['rule'], rule):
            h['count'] = int(h.get('count', 1)) + 1
            h['last_hit'] = now()
            ev = (evidence or '').strip()
            if ev:
                evs = h.setdefault('evidence', [])
                if ev not in evs:
                    evs.append(ev)
                    del evs[:-3]
            if len(rule) > len(h['rule']) and h['rule'] in rule:
                h['rule'] = rule
            # never 优先级最高；否则保留更严格者
            if level == 'never' or (h.get('level') == 'should' and level == 'must'):
                h['level'] = level
            if category != 'other' and h.get('category') == 'other':
                h['category'] = category
            return h, 'UPDATED'
    if len(active) >= MAX_ACTIVE:
        raise RuntimeError('活跃习惯已达上限 %d；先 forget 归档过时条目，或合并相近条目' % MAX_ACTIVE)
    if evidence:
        evs = [evidence.strip()]
    else:
        evs = []
    item = {
        'id': next_id(data), 'category': category, 'level': level, 'rule': rule,
        'count': 1, 'evidence': evs, 'scope': scope,
        'created': now(), 'last_hit': now(), 'status': 'active',
    }
    data['habits'].append(item)
    return item, 'NEW'


# ------------------------------------------------------------------ show
def render_show(args, pid):
    data = load_profile(args, pid)
    active = [h for h in data.get('habits', []) if h.get('status', 'active') == 'active']
    lines = ['# 个人 PCB 习惯记忆（profile=%s，%d 条）' % (pid, len(active)),
             '生效优先级：安全/DRC 门禁(A 级) ＞ never ＞ must ＞ should ＞ 技能默认经验值(D 级)；'
             '冲突时停下说明，不得用记忆覆盖安全底线。']
    shown = 0
    for lv in LEVELS:
        items = [h for h in active if h.get('level') == lv]
        if not items:
            continue
        items.sort(key=lambda h: (-int(h.get('count', 1)), h.get('id', '')))
        lines.append('## %s' % level_title(lv))
        for h in items:
            if shown >= SHOW_LIMIT:
                break
            lines.append('- [%s][%s] %s%s' % (h.get('id', '?'), h.get('category', 'other'),
                                              h.get('rule', ''),
                                              '' if int(h.get('count', 1)) < 2 else '（×%d）' % int(h['count'])))
            shown += 1
    if not active:
        lines.append('（该 profile 暂无习惯；按技能默认规则执行，并在用户明确偏好后 remember。）')
    # 项目级事实
    pj = read_json(os.path.join(project_dir(), 'project.json'), None)
    if pj and pj.get('facts'):
        lines.append('## 项目事实（%s）' % os.path.basename(os.path.dirname(project_dir())))
        for k in sorted(pj['facts']):
            v = str(pj['facts'][k])
            lines.append('- %s: %s' % (k, v if len(v) <= 200 else v[:197] + '...'))
    else:
        lines.append('## 项目事实\n（当前目录无 .pcb-memory/project.json；需要时 `project set k=v`。）')
    return '\n'.join(lines)


def level_title(lv):
    return {'never': '禁忌 never（不可做）', 'must': '必须 must（硬要求）',
            'should': '偏好 should（默认照做）'}[lv]


# ------------------------------------------------------------------ 命令
def cmd_init(args):
    pid = profile_id(args.profile)
    d = os.path.dirname(profile_path(args, pid))
    os.makedirs(d, exist_ok=True)
    data = load_profile(args, pid)
    save_profile(args, data, pid)
    pj = os.path.join(project_dir(), 'project.json')
    if not os.path.exists(pj):
        write_json(pj, {'schema': SCHEMA, 'created': now(), 'updated': now(), 'facts': {}})
    print('profile dir : %s' % d)
    print('project dir : %s' % project_dir())
    print('habits      : %d active' % len([h for h in data['habits'] if h.get('status', 'active') == 'active']))
    return 0


def cmd_remember(args):
    pid = profile_id(args.profile)
    data = load_profile(args, pid)
    item, action = record(args, data, args.category, args.level, args.rule, args.evidence or '', args.scope or 'pcb')
    save_profile(args, data, pid)
    print('%s %s [%s/%s] count=%d :: %s' % (action, item['id'], item['category'], item['level'],
                                            item['count'], item['rule']))
    return 0


def cmd_list(args):
    pid = profile_id(args.profile)
    data = load_profile(args, pid)
    active = [h for h in data.get('habits', []) if h.get('status', 'active') == 'active']
    arch = [h for h in data.get('habits', []) if h.get('status') != 'active']
    if args.json:
        print(json.dumps({'profile': pid, 'active': active, 'archived': arch}, ensure_ascii=False, indent=1))
        return 0
    print('profile=%s  active=%d  archived=%d  home=%s' % (pid, len(active), len(arch), mem_home(args.home)))
    for lv in LEVELS:
        for h in active:
            if h.get('level') == lv:
                print('  %s [%s/%s] x%d %s' % (h['id'], h['category'], h['level'], h['count'], h['rule']))
    for h in arch:
        print('  (archived) %s [%s] %s' % (h['id'], h['category'], h['rule']))
    return 0


def cmd_hit(args):
    pid = profile_id(args.profile)
    data = load_profile(args, pid)
    for h in data['habits']:
        if h['id'] == args.id and h.get('status', 'active') == 'active':
            h['count'] = int(h.get('count', 1)) + 1
            h['last_hit'] = now()
            save_profile(args, data, pid)
            print('HIT %s count=%d' % (h['id'], h['count']))
            return 0
    print('ERR: 找不到活跃条目 %s' % args.id)
    return 1


def cmd_forget(args):
    pid = profile_id(args.profile)
    data = load_profile(args, pid)
    for h in data['habits']:
        if h['id'] == args.id and h.get('status', 'active') == 'active':
            h['status'] = 'archived'
            h['archived_at'] = now()
            save_profile(args, data, pid)
            print('ARCHIVED %s :: %s（记录保留，不硬删）' % (h['id'], h['rule']))
            return 0
    print('ERR: 找不到活跃条目 %s' % args.id)
    return 1


def cmd_show(args):
    print(render_show(args, profile_id(args.profile)))
    return 0


def cmd_profiles(args):
    root = os.path.join(mem_home(args.home), 'profiles')
    if not os.path.isdir(root):
        print('（尚无 profile；先运行 init）')
        return 0
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name, 'habits.json')
        d = read_json(p, None) or {'habits': []}
        n = len([h for h in d.get('habits', []) if h.get('status', 'active') == 'active'])
        print('%-20s active=%-3d  %s' % (name, n, os.path.join(root, name)))
    return 0


def cmd_project(args):
    pd = project_dir()
    pj = os.path.join(pd, 'project.json')
    d = read_json(pj, {'schema': SCHEMA, 'created': now(), 'updated': now(), 'facts': {}})
    d.setdefault('facts', {})
    if args.paction == 'set':
        if not args.kv:
            print('ERR: project set 需要 key=value')
            return 2
        for kv in args.kv:
            if '=' not in kv:
                print('ERR: 不是 key=value：%s' % kv)
                return 2
            k, v = kv.split('=', 1)
            d['facts'][k.strip()] = v.strip()
        d['updated'] = now()
        write_json(pj, d)
        print('saved -> %s' % pj)
        for k in sorted(d['facts']):
            print('  %s: %s' % (k, d['facts'][k]))
        return 0
    if args.paction == 'unset':
        for k in (args.kv or []):
            d['facts'].pop(k.strip(), None)
        d['updated'] = now()
        write_json(pj, d)
        print('removed; now %d facts' % len(d['facts']))
        return 0
    # show
    if not d['facts']:
        print('（当前目录 .pcb-memory 无项目事实；`project set key=value` 写入）')
        return 0
    print('project facts (%s):' % pj)
    for k in sorted(d['facts']):
        print('  %s: %s' % (k, d['facts'][k]))
    return 0


def cmd_log(args):
    pd = project_dir()
    os.makedirs(pd, exist_ok=True)
    p = os.path.join(pd, 'review-log.md')
    new = not os.path.exists(p)
    with open(p, 'a', encoding='utf-8', newline='\n') as f:
        if new:
            f.write('# PCB 项目评审/改板日志（追加式）\n\n')
        f.write('- %s | %s\n' % (now()[:16], ' '.join(args.entry.split())))
    print('appended -> %s' % p)
    return 0


def cmd_export(args):
    pid = profile_id(args.profile)
    data = load_profile(args, pid)
    out = args.out or ('%s_habits_%s.json' % (pid, today()))
    write_json(os.path.abspath(out), data)
    print('exported %d habits -> %s' % (len([h for h in data['habits'] if h.get('status', 'active') == 'active']),
                                        os.path.abspath(out)))
    return 0


def cmd_import(args):
    pid = profile_id(args.profile)
    src = read_json(os.path.abspath(args.infile), None)
    if not src or 'habits' not in src:
        print('ERR: 不是有效的 habits 导出文件：%s' % args.infile)
        return 1
    data = load_profile(args, pid)
    added = merged = 0
    for h in src.get('habits', []):
        if h.get('status', 'active') != 'active':
            continue
        item, action = record(args, data, h.get('category', 'other'), h.get('level', 'should'),
                              h.get('rule', ''), '; '.join(h.get('evidence', [])[:2]) or 'import', h.get('scope', 'pcb'))
        if action == 'NEW':
            added += 1
            if int(h.get('count', 1)) > 1:
                item['count'] = int(h.get('count', 1))
        else:
            merged += 1
    save_profile(args, data, pid)
    print('imported: %d new, %d merged -> profile %s' % (added, merged, pid))
    return 0


def cmd_doctor(args):
    home = mem_home(args.home)
    pid = profile_id(args.profile)
    p = profile_path(args, pid)
    print('memory home : %s' % home)
    print('profile     : %s' % pid)
    print('habits file : %s (%s)' % (p, 'exists' if os.path.exists(p) else 'MISSING'))
    if not os.path.exists(p):
        print('=> 运行 `python pcb_memory.py init` 或 `remember` 创建')
        return 1
    data = load_profile(args, pid)
    active = [h for h in data['habits'] if h.get('status', 'active') == 'active']
    arch = [h for h in data['habits'] if h.get('status') != 'active']
    bad_level = [h['id'] for h in active if h.get('level') not in LEVELS]
    bad_cat = [h['id'] for h in active if h.get('category') not in CATEGORIES]
    dup = 0
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            if similar(a['rule'], b['rule']):
                dup += 1
    stale = 0
    for h in active:
        t = (h.get('last_hit') or h.get('created') or '')[:10]
        if int(h.get('count', 1)) == 1 and t:
            try:
                age = (datetime.now() - datetime.strptime(t, '%Y-%m-%d')).days
                if age > 90:
                    stale += 1
            except ValueError:
                pass
    print('active=%d  archived=%d  cap=%d (%s)' % (len(active), len(arch), MAX_ACTIVE,
                                                  'OK' if len(active) <= MAX_ACTIVE else 'OVER'))
    print('bad_level=%s  bad_category=%s  near_duplicates=%d  stale_90d=%d' % (
        bad_level or 0, bad_cat or 0, dup, stale))
    if len(active) > MAX_ACTIVE * 0.8:
        print('=> 快满：用 forget 归档过时条目（不要硬删文件）')
    if dup:
        print('=> 有相近条目：人工确认后 forget 保留更准的那条')
    if stale:
        print('=> 有 >90 天仅命中 1 次的条目：可 forget 归档，保持画像精简')
    if not (bad_level or bad_cat or dup):
        print('=> HEALTHY')
    return 0


# ------------------------------------------------------------------ CLI
def build_parser():
    p = argparse.ArgumentParser(
        prog='pcb_memory.py',
        description='PCB 技能个人习惯记忆（每个使用者独立 profile；技能目录只读，记忆另存）')
    p.add_argument('--profile', help='profile 名（默认 环境变量 PCB_PROFILE 或系统用户名）')
    p.add_argument('--home', help='记忆根目录（默认 ~/.pcb-industrial-design/memory）')
    sub = p.add_subparsers(dest='cmd')

    sp = sub.add_parser('init', help='初始化个人 profile 与当前项目 .pcb-memory/')
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser('remember', help='写入/累加一条习惯（同类自动合并计数）')
    sp.add_argument('--category', default='other', choices=CATEGORIES, help='/%s/' % '|'.join(CATEGORIES))
    sp.add_argument('--level', default='should', choices=LEVELS)
    sp.add_argument('--rule', required=True, help='一句话规则（祈使句，可执行）')
    sp.add_argument('--evidence', default='', help='来源：用户原话/日期/报告编号')
    sp.add_argument('--scope', default='pcb', help='适用范围（pcb/deliverable/report…）')
    sp.set_defaults(func=cmd_remember)

    sp = sub.add_parser('show', help='打印开工约束清单（≤%d 条，供注入上下文）' % SHOW_LIMIT)
    sp.set_defaults(func=cmd_show)

    sp = sub.add_parser('list', help='列出全部条目')
    sp.add_argument('--json', action='store_true')
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser('hit', help='某条习惯被再次确认（计数 +1）')
    sp.add_argument('--id', required=True)
    sp.set_defaults(func=cmd_hit)

    sp = sub.add_parser('forget', help='归档一条（status=archived，不硬删）')
    sp.add_argument('--id', required=True)
    sp.set_defaults(func=cmd_forget)

    sp = sub.add_parser('project', help='项目级事实：set k=v / show / unset k')
    sp.add_argument('paction', choices=['set', 'show', 'unset'], nargs='?', default='show')
    sp.add_argument('kv', nargs='*')
    sp.set_defaults(func=cmd_project)

    sp = sub.add_parser('log', help='追加一条评审/改板日志到 .pcb-memory/review-log.md')
    sp.add_argument('--entry', required=True)
    sp.set_defaults(func=cmd_log)

    sp = sub.add_parser('export', help='导出当前 profile 为 JSON（迁移/备份）')
    sp.add_argument('--out')
    sp.set_defaults(func=cmd_export)

    sp = sub.add_parser('import', help='导入/合并一个 habits JSON 到当前 profile')
    sp.add_argument('--in', dest='infile', required=True)
    sp.set_defaults(func=cmd_import)

    sp = sub.add_parser('profiles', help='列出本机所有 profile')
    sp.set_defaults(func=cmd_profiles)

    sp = sub.add_parser('doctor', help='体检：条数/上限/重复/过期/非法值')
    sp.set_defaults(func=cmd_doctor)
    return p


def main(argv=None):
    _utf8()
    ap = build_parser()
    a = ap.parse_args(argv)
    if not getattr(a, 'func', None):
        ap.print_help()
        return 2
    try:
        return a.func(a)
    except Exception as e:
        print('ERR: %s' % e)
        return 1


if __name__ == '__main__':
    sys.exit(main())
