# -*- coding: utf-8 -*-
"""工作流宪法校验器：检查文档与脚本有没有偏离 workflow.spec.json。

用法：
  python verify_workflow.py --check          # 全量校验（默认）
  python verify_workflow.py --json           # 机器可读结果
  python verify_workflow.py --check --root D:\某份工作流副本

校验三类：
  1. 宪法自身不变量：级别子集、状态可达、工序/缺陷码数量与唯一性；
  2. 脚本实现与宪法一致：gate.py、quality_ledger.py 的硬编码常量；
  3. 文档与宪法一致：13/14 号文件是否覆盖全部工序、状态、缺陷码、阶段门。

退出码：0 = 全部 PASS；1 = 有 FAIL。
"""
import argparse
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC_PATH = os.path.join(ROOT, 'workflow.spec.json')
SCRIPTS = os.path.join(ROOT, '09_工具脚本')

REQUIRED_FILES = [
    'SKILL.md', '00_总说明_v6.md', '13_工序卡与工位定义_v7.md',
    '14_缺陷代码与良率台账_v7.md', '15_变更控制ECN与回滚_v7.md',
    '16_生产线看板_v7.md', '17_工厂化生产线升级策划与落地记录_v7.md',
    '18_盲检与红队提示词_v8.md', '19_任务规格与验收用例_v8.md',
    '20_工作流v8升级说明.md', '25_门禁格式速查卡_v10.md', 'workflow.spec.json',
    '09_工具脚本/gate.py', '09_工具脚本/quality_ledger.py',
    '09_工具脚本/trace_seal.py', '09_工具脚本/check_deliverable.py',
    '09_工具脚本/check_acceptance.py', '09_工具脚本/selftest.py',
    '09_工具脚本/lessons_ledger.py', '09_工具脚本/cost_ledger.py',
    '09_工具脚本/dashboard.py',
]


def _read(path):
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _reachable(states, start='WIP'):
    seen, queue = {start}, [start]
    while queue:
        cur = queue.pop(0)
        for nxt in states.get(cur, []):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def check():
    out = []

    def add(name, ok, detail=''):
        out.append((name, ok, detail))

    if not os.path.exists(SPEC_PATH):
        add('宪法文件存在', False, SPEC_PATH)
        return out
    try:
        spec = json.loads(_read(SPEC_PATH))
    except ValueError as e:
        add('宪法 JSON 可解析', False, str(e))
        return out
    add('宪法 JSON 可解析', True, 'schema=%s version=%s' % (spec.get('schema'), spec.get('version')))

    levels = spec.get('levels', {})
    gates = spec.get('gates', [])
    ops = spec.get('ops', [])
    states = spec.get('states', {})
    codes = spec.get('defect_codes', {})

    gate_ids = [g['id'] for g in gates]
    op_ids = [o['id'] for o in ops]

    # 1. 宪法自身不变量
    add('阶段门数量为 7', len(gates) == 7 and set(gate_ids) == {'G%d' % i for i in range(7)},
        '实际 %d：%s' % (len(gates), ','.join(gate_ids)))
    add('工序数量为 15（IQC 3 + OP 12）', len(ops) == 15,
        '实际 %d' % len(ops))
    add('工序编号唯一', len(op_ids) == len(set(op_ids)), '')
    add('缺陷码为 9 个且唯一', len(codes) == 9 and len(set(codes)) == 9, '实际 %d' % len(codes))
    add('级别为 L1/L2/L3', set(levels) == {'L1', 'L2', 'L3'}, ','.join(levels))

    all_ops, all_gates = set(op_ids), set(gate_ids)
    for lv in ('L1', 'L2', 'L3'):
        cfg = levels.get(lv, {})
        add('%s 阶段门均存在' % lv, set(cfg.get('gates', [])) <= all_gates,
            '越界：%s' % ','.join(set(cfg.get('gates', [])) - all_gates))
        add('%s 工序均存在' % lv, set(cfg.get('ops', [])) <= all_ops,
            '越界：%s' % ','.join(set(cfg.get('ops', [])) - all_ops))
    add('L1 工序 ⊆ L2 工序 ⊆ L3 工序',
        set(levels.get('L1', {}).get('ops', [])) <= set(levels.get('L2', {}).get('ops', []))
        and set(levels.get('L2', {}).get('ops', [])) <= set(levels.get('L3', {}).get('ops', [])), '')
    add('L1 阶段门 ⊆ L2 ⊆ L3 同理',
        set(levels.get('L1', {}).get('gates', [])) <= set(levels.get('L2', {}).get('gates', []))
        and set(levels.get('L2', {}).get('gates', [])) <= set(levels.get('L3', {}).get('gates', [])), '')
    add('L3 必须全跑 15 道工序', len(levels.get('L3', {}).get('ops', [])) == 15,
        '实际 %d' % len(levels.get('L3', {}).get('ops', [])))

    reach = _reachable(states)
    add('状态可从 WIP 到达 RELEASED', 'RELEASED' in reach, '可达：%s' % ','.join(sorted(reach)))
    add('状态机包含全部 7 个状态', set(states) == {'', 'WIP', 'SELF', 'BLIND', 'GATE', 'RELEASED', 'REWORK', 'SCRAP'},
        ','.join(k or '(空)' for k in states))
    add('起步只能进 WIP 或 SCRAP', set(states.get('', [])) <= {'WIP', 'SCRAP'},
        ','.join(states.get('', [])))
    add('SCRAP 为终态', states.get('SCRAP') == [], '')
    add('无不可达状态', all(s in reach or s == '' for s in states),
        '不可达：%s' % ','.join(s for s in states if s not in reach and s != ''))

    # 2. 脚本实现与宪法一致
    if not os.path.isdir(SCRIPTS):
        add('脚本目录存在', False, SCRIPTS)
        return out
    gate = _load(os.path.join(SCRIPTS, 'gate.py'), 'gate_mod')
    ledger = _load(os.path.join(SCRIPTS, 'quality_ledger.py'), 'ledger_mod')
    lessons = _load(os.path.join(SCRIPTS, 'lessons_ledger.py'), 'lessons_mod')

    add('gate.LEVEL_GATES 与宪法一致',
        {k: list(v) for k, v in gate.LEVEL_GATES.items() if k in ('L1', 'L2', 'L3')}
        == {k: levels[k]['gates'] for k in ('L1', 'L2', 'L3')},
        str(gate.LEVEL_GATES))
    add('gate.DEFECTS 与宪法一致', set(gate.DEFECTS) == set(codes), ','.join(gate.DEFECTS))
    add('gate.ALLOWED 与宪法一致',
        {k: sorted(v) for k, v in gate.ALLOWED.items()} == {k: sorted(v) for k, v in states.items()},
        '')
    add('gate.GATES 字段与宪法一致',
        all(list(g[3]) == x['fields'] and g[4] == x['min_chars'] and g[1] == x['file']
            for g, x in zip(gate.GATES, gates)),
        '')
    add('quality_ledger.CODES 与宪法一致', set(ledger.CODES) == set(codes), ','.join(sorted(ledger.CODES)))
    add('lessons_ledger.CODES 与宪法一致', set(lessons.CODES) == set(codes), ','.join(sorted(lessons.CODES)))
    add('v8.1 产物路径已登记',
        all(k in spec.get('artifacts', {}) for k in
            ('lessons', 'lessons_jsonl', 'cost', 'cost_jsonl', 'dashboard', 'aql_record')), '')

    # 3. 文档与宪法一致（只查关键词覆盖，不判语义）
    d13 = _read(os.path.join(ROOT, '13_工序卡与工位定义_v7.md'))
    d14 = _read(os.path.join(ROOT, '14_缺陷代码与良率台账_v7.md'))
    d17 = _read(os.path.join(ROOT, '17_工厂化生产线升级策划与落地记录_v7.md'))
    add('13 号文件覆盖全部工序', all(x in d13 for x in op_ids),
        '缺：%s' % ','.join(x for x in op_ids if x not in d13))
    add('13 号文件覆盖全部状态', all(x in d13 for x in states if x),
        '缺：%s' % ','.join(x for x in states if x and x not in d13))
    add('13 号文件覆盖全部阶段门', all(x in d13 for x in gate_ids),
        '缺：%s' % ','.join(x for x in gate_ids if x not in d13))
    add('14 号文件覆盖全部缺陷码', all(x in d14 for x in codes),
        '缺：%s' % ','.join(x for x in codes if x not in d14))
    add('17 号文件记录了五段十二工序', '五段十二工序' in d17 or '十二道' in d17, '')

    # 4. 必需文件存在
    missing = [f for f in REQUIRED_FILES if not os.path.exists(os.path.join(ROOT, f))]
    add('必需文件齐全', not missing, '缺：%s' % ','.join(missing) if missing else '%d 个' % len(REQUIRED_FILES))
    return out


def main():
    ap = argparse.ArgumentParser(description='校验 workflow.spec.json 与文档/脚本的一致性')
    ap.add_argument('--check', action='store_true', help='执行全量校验（默认）')
    ap.add_argument('--json', action='store_true', help='输出 JSON')
    ap.add_argument('--root', default='', help='工作流根目录（默认本文件上一级）')
    a = ap.parse_args()
    global ROOT, SPEC_PATH, SCRIPTS
    if a.root:
        ROOT = os.path.abspath(a.root)
        SPEC_PATH = os.path.join(ROOT, 'workflow.spec.json')
        SCRIPTS = os.path.join(ROOT, '09_工具脚本')

    results = check()
    bad = [r for r in results if not r[1]]
    if a.json:
        print(json.dumps({'version': 'v8.1', 'passed': len(results) - len(bad),
                          'failed': len(bad),
                          'results': [{'name': n, 'ok': ok, 'detail': d} for n, ok, d in results]},
                         ensure_ascii=False, indent=2))
    else:
        print('== 工作流宪法校验 ==')
        for name, ok, detail in results:
            print('%s  %-32s %s' % ('PASS' if ok else 'FAIL', name, detail))
        print('---- 合计：%d 通过 / %d 失败' % (len(results) - len(bad), len(bad)))
        if bad:
            print('提示：先改 workflow.spec.json 与实现，再同步文档；不要只改文档不改脚本。')
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
