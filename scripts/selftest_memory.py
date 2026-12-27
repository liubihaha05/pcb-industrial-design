#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest_memory.py - pcb_memory.py 自测（纯标准库，不需要 EDA，不碰真实 profile）

在临时目录里用假 HOME/工作区跑真实 CLI 与模块逻辑，覆盖：
  init / remember 新增 / 同类去重计数 / 近似合并 / 级别升级 / profile 隔离 /
  show 注入内容 / project / log / hit / forget / export / import / doctor / 上限保护 / 参数错误
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MEM = os.path.join(HERE, 'pcb_memory.py')
PASS = FAIL = 0


def check(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  ' + msg)
    else:
        FAIL += 1
        print('  FAIL  ' + msg)


def run(home, work, profile, *args):
    env = os.environ.copy()
    env['PCB_MEMORY_HOME'] = home
    env['PCB_PROFILE'] = profile
    env['PYTHONIOENCODING'] = 'utf-8'
    r = subprocess.run([sys.executable, MEM, '--home', home, '--profile', profile] + list(args),
                       cwd=work, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r.returncode, (r.stdout or '').strip(), (r.stderr or '').strip()


def main():
    tmp = tempfile.mkdtemp(prefix='pcb_mem_test_')
    home = os.path.join(tmp, 'memhome')
    work = os.path.join(tmp, 'proj')
    os.makedirs(work)
    try:
        print('[1] init 与目录结构')
        rc, out, _ = run(home, work, 'liu', 'init')
        check(rc == 0 and 'profile dir' in out, 'init 成功')
        pj = os.path.join(work, '.pcb-memory', 'project.json')
        hb = os.path.join(home, 'profiles', 'liu', 'habits.json')
        check(os.path.isfile(hb) and os.path.isfile(pj), '生成 profile habits.json 与项目 .pcb-memory/project.json')
        check(os.path.isfile(os.path.join(home, 'profiles', 'liu', 'PROFILE.md')), '生成人读 PROFILE.md')

        print('[2] remember 新增 / 去重 / 近似合并 / 级别升级')
        rc, out, _ = run(home, work, 'liu', 'remember', '--category', 'silkscreen', '--level', 'should',
                         '--rule', '丝印不得压焊盘或开窗', '--evidence', 'v28 用户截图反复要求')
        check(rc == 0 and out.startswith('NEW h-001') and 'count=1' in out, '首次写入 NEW h-001')
        rc, out, _ = run(home, work, 'liu', 'remember', '--category', 'silkscreen', '--level', 'should',
                         '--rule', '丝印不得压焊盘或开窗', '--evidence', 'v30 再次强调')
        check('UPDATED h-001' in out and 'count=2' in out, '完全同规则 -> UPDATED count=2')
        rc, out, _ = run(home, work, 'liu', 'remember', '--category', 'silkscreen', '--level', 'never',
                         '--rule', '丝印不得压焊盘或开窗，压了优先去掉外层丝印', '--evidence', 'v35')
        check('UPDATED h-001' in out and 'count=3' in out, '包含关系近似规则 -> 合并计数，不新建')
        rc, out, _ = run(home, work, 'liu', 'remember', '--category', 'safety', '--level', 'never',
                         '--rule', '原理图绝不修改，尤其 FPC1 座子')
        check('NEW h-002' in out, '第二条独立规则 NEW h-002')
        rc, out, _ = run(home, work, 'liu', 'remember', '--level', 'never',
                         '--rule', '电源线不得突然变细')
        check('NEW h-003' in out, '第三条 NEW h-003')
        rc, out, _ = run(home, work, 'liu', 'list', '--json')
        j = json.loads(out)
        h1 = [h for h in j['active'] if h['id'] == 'h-001'][0]
        check(h1['level'] == 'never' and h1['count'] == 3 and '压了优先去掉外层丝印' in h1['rule'],
              '合并后：级别升级为 never、计数 3、保留更完整规则')

        print('[3] profile 隔离（每个使用者独立）')
        rc, out, _ = run(home, work, 'bob', 'remember', '--category', 'routing', '--level', 'must',
                         '--rule', '电源线不得突然变细')
        check(rc == 0 and out.startswith('NEW h-001'), 'bob 的同名规则是自己的 NEW h-001')
        rc, out, _ = run(home, work, 'bob', 'list', '--json')
        jb = json.loads(out)
        check(len(jb['active']) == 1 and jb['active'][0]['rule'] == '电源线不得突然变细',
              'bob 只有 1 条，未看到 liu 的 3 条')
        rc, out, _ = run(home, work, 'liu', 'show')
        check('原理图绝不修改' in out and 'routing' not in out.split('项目事实')[0],
              'liu 的 show 不包含 bob 的 routing 条目')
        rc, out, _ = run(home, work, 'liu', 'profiles')
        check('bob' in out and 'liu' in out, 'profiles 列出两套独立画像')

        print('[4] show 注入内容与项目事实')
        run(home, work, 'liu', 'project', 'set', 'board=RV1126BJ-core', 'layers=4', 'size_mm=94x63')
        rc, out, _ = run(home, work, 'liu', 'project', 'show')
        check('layers: 4' in out and 'board: RV1126BJ-core' in out, 'project set/show 正常')
        rc, out, _ = run(home, work, 'liu', 'show')
        check('个人 PCB 习惯记忆（profile=liu，3 条）' in out, 'show 头部计数正确')
        check('禁忌 never' in out and '原理图绝不修改' in out and '丝印不得压焊盘' in out, 'show 输出 never 条目')
        check('## 项目事实' in out and 'layers: 4' in out, 'show 带项目事实')
        check(out.count('\n') < 30, 'show 输出精简（%d 行）' % (out.count('\n') + 1))
        rc, out, _ = run(home, work, 'liu', 'project', 'unset', 'size_mm')
        check('now 2 facts' in out, 'project unset 生效')

        print('[5] hit / forget（归档不硬删）')
        rc, out, _ = run(home, work, 'liu', 'hit', '--id', 'h-002')
        check(out == 'HIT h-002 count=2', 'hit 计数 +1')
        rc, out, _ = run(home, work, 'liu', 'hit', '--id', 'h-999')
        check(rc == 1 and out.startswith('ERR:'), '不存在的 id 返回非 0')
        rc, out, _ = run(home, work, 'liu', 'forget', '--id', 'h-003')
        check(rc == 0 and out.startswith('ARCHIVED'), 'forget 归档成功')
        rc, out, _ = run(home, work, 'liu', 'list', '--json')
        jl = json.loads(out)
        check(len(jl['active']) == 2 and len(jl['archived']) == 1 and jl['archived'][0]['id'] == 'h-003',
              '归档条目仍在文件中，但不算活跃')
        rc, out, _ = run(home, work, 'liu', 'show')
        check('电源线不得突然变细' not in out, '归档条目不进入 show')

        print('[6] log 追加式日志')
        run(home, work, 'liu', 'log', '--entry', 'v40 DRC=0 UNROUTED=0 丝印∩开窗 0 簇')
        run(home, work, 'liu', 'log', '--entry', 'v41 复验通过')
        logp = os.path.join(work, '.pcb-memory', 'review-log.md')
        txt = open(logp, encoding='utf-8').read()
        check('v40 DRC=0' in txt and 'v41 复验通过' in txt and txt.count('- 20') == 2, '日志追加 2 条且保留历史')

        print('[7] export / import 迁移')
        exp = os.path.join(tmp, 'liu_habits.json')
        rc, out, _ = run(home, work, 'liu', 'export', '--out', exp)
        check(rc == 0 and os.path.isfile(exp), 'export 生成 JSON')
        rc, out, _ = run(home, work, 'carol', 'import', '--in', exp)
        check(rc == 0 and '2 new' in out, 'import 到新 profile：2 条活跃')
        rc, out, _ = run(home, work, 'carol', 'list', '--json')
        jc = json.loads(out)
        rules = sorted(h['rule'] for h in jc['active'])
        check(len(jc['active']) == 2 and any('原理图绝不修改' in r for r in rules), 'carol 拿到 liu 的画像')
        rc, out, _ = run(home, work, 'carol', 'import', '--in', exp)
        check('0 new, 2 merged' in out, '重复 import 不产生重复条目')
        bad = os.path.join(tmp, 'bad.json')
        open(bad, 'w', encoding='utf-8').write('{"x":1}')
        rc, out, _ = run(home, work, 'carol', 'import', '--in', bad)
        check(rc == 1 and out.startswith('ERR:'), '非法导入文件被拒')

        print('[8] 参数校验与 doctor')
        rc, out, _ = run(home, work, 'liu', 'remember', '--rule', '   ')
        check(rc == 1 and out.startswith('ERR:'), '空规则被拒')
        rc, out, _ = run(home, work, 'liu', 'remember', '--category', 'banana', '--level', 'must', '--rule', 'x')
        check(rc == 2, '非法 category 被拒（退出码 2，不静默记成 other）')
        rc, out, _ = run(home, work, 'liu', 'remember', '--level', 'must', '--rule', 'x')
        rc, out, _ = run(home, work, 'liu', 'doctor')
        check(rc == 0 and 'HEALTHY' in out and 'active=3' in out, 'doctor 健康（3 活跃含 x）')
        rc, out, _ = run(home, work, 'nobody', 'doctor')
        check(rc == 1 and 'MISSING' in out, '不存在的 profile doctor 返回 1')

        print('[9] 上限保护（模块级）')
        spec = importlib.util.spec_from_file_location('pcb_memory_mod', MEM)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        old = mod.MAX_ACTIVE
        mod.MAX_ACTIVE = 2
        d = mod.empty_profile('capped')
        mod.record(None, d, 'other', 'must', '第一条规则')
        mod.record(None, d, 'other', 'must', '第二条规则')
        try:
            mod.record(None, d, 'other', 'must', '第三条规则')
            raised = False
        except RuntimeError:
            raised = True
        mod.MAX_ACTIVE = old
        check(raised, '超过 MAX_ACTIVE 抛出 RuntimeError（提示归档）')

        print('[10] 持久化文件可读')
        raw = json.load(open(os.path.join(home, 'profiles', 'liu', 'habits.json'), encoding='utf-8'))
        check(raw.get('schema') == 1 and raw.get('profile') == 'liu' and len(raw['habits']) == 4
              and sum(1 for h in raw['habits'] if h.get('status') == 'archived') == 1,
              'habits.json 结构完整（schema=1，4 条历史含 1 条归档）')
        check(not os.path.exists(os.path.join(HERE, '..', 'habits.json'))
              and not os.path.exists(os.path.join(HERE, 'habits.json')),
              '技能目录未写入任何记忆文件')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        print('\nRESULT: %d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    sys.exit(main())
