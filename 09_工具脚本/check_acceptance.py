# -*- coding: utf-8 -*-
"""验收用例门禁：把"验收标准"变成逐条可判定的 AC 表。

用法：
  python check_acceptance.py 项目目录
  python check_acceptance.py 项目目录 --level L2
  python check_acceptance.py 项目目录 --release          # 放行模式：不得有待检/FAIL
  python check_acceptance.py 项目目录 --file 00_任务说明/验收用例.md
  python check_acceptance.py 项目目录 --json

表格格式（见 19_任务规格与验收用例_v8.md）：
  | 用例 | 验收标准 | 判据类型 | 阈值 | 证据位置 | 结果 |

规则：
  1. L1 至少 1 条、L2 至少 3 条、L3 至少 5 条验收用例；
  2. 六列不得缺失；判据类型必须是固定枚举；
  3. 证据位置必须能定位到项目内真实文件（或写明命令/脚本/人工记录）；
  4. --release 时结果只能是 PASS 或 CONCERNS，不得有"待检"或 FAIL。

退出码：0 = 全部 PASS；1 = 有 FAIL。
"""
import argparse
import json
import os
import re
import sys

PLACEHOLDERS = ['【', '】', 'TODO', '待补充', '_待填_', '___', 'XXX']
TYPES = {'字段齐全', '数值', '一致性', '存在性', '抽样', '人工判据', '格式', '引用'}
RESULTS = {'PASS', 'CONCERNS', 'FAIL', '待检'}
RELEASE_OK = {'PASS', 'CONCERNS'}
HEADERS = ['用例', '验收标准', '判据类型', '阈值', '证据位置', '结果']
LEVEL_MIN = {'L1': 1, 'L2': 3, 'L3': 5}


def _read(path):
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def find_file(project, explicit=''):
    if explicit:
        p = explicit if os.path.isabs(explicit) else os.path.join(project, explicit)
        return p if os.path.exists(p) else ''
    for rel in ('00_任务说明/验收用例.md', '验收用例.md', '00_任务说明/AC.md', '99_日志与版本/验收用例.md'):
        p = os.path.join(project, rel)
        if os.path.exists(p):
            return p
    return ''


def parse_table(text):
    lines = text.splitlines()
    headers, rows = [], []
    for i, line in enumerate(lines):
        s = line.strip()
        if not s.startswith('|'):
            continue
        if '用例' in s and '结果' in s:
            headers = [c.strip() for c in s.strip('|').split('|')]
            for l in lines[i + 1:]:
                t = l.strip()
                if not t.startswith('|'):
                    break
                if re.fullmatch(r'\|[\s\-:|]*\|', t):
                    continue
                cells = [c.strip() for c in t.strip('|').split('|')]
                if len(cells) < len(headers):
                    cells += [''] * (len(headers) - len(cells))
                rows.append(dict(zip(headers, cells)))
            break
    return headers, rows


def _evidence(project, value):
    ev = value.strip().strip('`').strip()
    if not ev or any(p in ev for p in PLACEHOLDERS):
        return False, '空或占位符'
    if re.match(r'^(命令|脚本|人工记录)[:：]\s*\S+', ev):
        return True, ev[:40]
    left = re.split(r'[#｜|]', ev)[0].strip().strip('`"\'')
    if not left:
        return False, '未给路径'
    path = left if os.path.isabs(left) else os.path.join(project, left)
    if os.path.exists(path):
        return True, os.path.relpath(path, project)
    return False, '路径不存在：%s' % left


def audit(project, file='', level='L2', release=False):
    results = []

    def add(name, ok, detail=''):
        results.append((name, ok, detail))

    path = find_file(project, file)
    if not path:
        add('验收用例文件存在', False, '未找到 00_任务说明/验收用例.md（模板见 19_任务规格与验收用例_v8.md）')
        return results
    add('验收用例文件存在', True, os.path.relpath(path, project))

    text = _read(path)
    headers, rows = parse_table(text)
    if not headers:
        add('找到验收用例表', False, '没有表头（需含“用例”和“结果”两列）')
        return results
    add('找到验收用例表', True, '列：%s' % ' / '.join(headers))

    missing = [h for h in HEADERS if h not in headers]
    add('六列齐全', not missing, '缺：%s' % ','.join(missing) if missing else '')
    if missing:
        return results

    rows = [r for r in rows if any((r.get(h) or '').strip() for h in HEADERS)]
    need = LEVEL_MIN.get(level, 1)
    add('用例数量 ≥ %d（%s）' % (need, level), len(rows) >= need, '实际 %d 条' % len(rows))

    seen = set()
    dup = []
    for i, r in enumerate(rows, 1):
        rid = (r.get('用例') or '').strip() or '(第%d行)' % i
        if rid in seen:
            dup.append(rid)
        seen.add(rid)
        add('用例编号唯一：%s' % rid, rid not in dup, '重复' if rid in dup else '')

        std = (r.get('验收标准') or '').strip()
        add('%s 验收标准 ≥8 字' % rid, len(std) >= 8, '实际 %d 字' % len(std))

        typ = (r.get('判据类型') or '').strip()
        add('%s 判据类型合法' % rid, typ in TYPES,
            '当前：%s（可用：%s）' % (typ or '空', '/'.join(sorted(TYPES))))

        thr = (r.get('阈值') or '').strip()
        bad = any(p in thr for p in PLACEHOLDERS)
        add('%s 阈值已填' % rid, bool(thr) and not bad, thr[:40] if thr else '空')

        ok, detail = _evidence(project, (r.get('证据位置') or '').strip())
        add('%s 证据可定位' % rid, ok, detail)

        res = (r.get('结果') or '').strip().upper()
        add('%s 结果合法' % rid, res in RESULTS,
            '当前：%s（可用：PASS/CONCERNS/FAIL/待检）' % (res or '空'))
        if release:
            add('%s 放行结果非待检/非FAIL' % rid, res in RELEASE_OK,
                '当前：%s' % (res or '待检'))

    hits = sorted({p for p in PLACEHOLDERS if p in text})
    add('全表无占位符残留', not hits, '发现：%s' % ','.join(hits) if hits else '0 处')
    return results


def main():
    ap = argparse.ArgumentParser(description='验收用例 AC 表门禁')
    ap.add_argument('project', help='项目成果目录')
    ap.add_argument('--file', default='', help='验收用例文件（相对项目目录）')
    ap.add_argument('--level', default='L2', choices=['L1', 'L2', 'L3'])
    ap.add_argument('--release', action='store_true', help='放行模式：不得有待检/FAIL')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    project = os.path.abspath(a.project)
    if not os.path.isdir(project):
        print('FAIL  项目目录不存在：%s' % project)
        return 1

    results = audit(project, a.file, a.level, a.release)
    bad = [r for r in results if not r[1]]
    if a.json:
        print(json.dumps({'passed': len(results) - len(bad), 'failed': len(bad),
                          'results': [{'name': n, 'ok': ok, 'detail': d} for n, ok, d in results]},
                         ensure_ascii=False, indent=2))
    else:
        print('== 验收用例门禁 ｜ %s ｜ %s ==' % (os.path.basename(project),
                                                   '放行模式' if a.release else '检查模式'))
        for name, ok, detail in results:
            print('%s  %-30s %s' % ('PASS' if ok else 'FAIL', name, detail))
        print('---- 合计：%d 通过 / %d 失败' % (len(results) - len(bad), len(bad)))
        if bad:
            print('提示：验收用例是"需求的单元测试"，先补齐 AC 表再放行，不能靠交付说明替代。')
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
