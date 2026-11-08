# -*- coding: utf-8 -*-
"""良率台账：把每个任务的返修情况记成可统计的数据。

用法：
  python quality_ledger.py add --dir 项目目录 --batch 20261101-OA01-v1 --type "季度复盘" --level L2 \
      --rounds 1 --defects D-DATA --where "OP-07 汇总行" --note "明细与汇总差 3"
  python quality_ledger.py report                        # 扫默认成果目录，输出 FPY / 返工率 / 缺陷 TOP3
  python quality_ledger.py report --root D:\某目录 --since 2026-10-01
  python quality_ledger.py report --json                 # 机器可读
  python quality_ledger.py report --write 汇总.md         # 另存一份 Markdown

说明：FPY = 首轮即放行的任务占比；返工率 = 返修轮次 > 0 的任务占比。
本脚本只统计台账里写下的东西，不判断内容质量。台账规则见 14_缺陷代码与良率台账_v7.md。
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime

CODES = {'D-FACT', 'D-EVID', 'D-LOGIC', 'D-ALIGN', 'D-EXPR',
         'D-FORMAT', 'D-DATA', 'D-PLACE', 'D-BOUND'}
HEADER = ('| 批次号 | 任务类型 | 级别 | 是否首件 | 返修轮次 | 是否一次通过 | '
          '缺陷代码 | 缺陷定位 | 人工干预次数 | 放行日期 | 备注 |')
SEP = '|---|---|---|---|---|---|---|---|---|---|---|'
DEFAULT_ROOT = r'D:\UserFiles\Desktop\办公任务成果'


def _ledger_path(project):
    return os.path.join(os.path.abspath(project), '99_日志与版本', '良率台账.md')


def add_row(project, batch, task_type, level, rounds, defects, where, note, manual, date, first=False):
    if level not in ('L1', 'L2', 'L3'):
        print('FAIL  --level 只能是 L1/L2/L3')
        return 1
    bad = [c for c in defects if c not in CODES]
    if bad:
        print('FAIL  缺陷代码不合法：%s（可用：%s）' % (','.join(bad), '/'.join(sorted(CODES))))
        return 1
    if rounds < 0:
        print('FAIL  --rounds 不能为负')
        return 1
    path = _ledger_path(project)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write('# 良率台账\n\n' + HEADER + '\n' + SEP + '\n')
    text = open(path, 'r', encoding='utf-8-sig', errors='ignore').read()
    if re.search(r'(?m)^\|\s*' + re.escape(batch) + r'\s*\|', text):
        print('FAIL  批次号 %s 已存在，不重复记账（返修请另起版本号）' % batch)
        return 1
    fpy = '是' if rounds == 0 else '否'
    first = '是' if first else '否'
    row = '| %s | %s | %s | %s | %d | %s | %s | %s | %s | %s | %s |\n' % (
        batch, task_type or '-', level, first, rounds,
        fpy, ','.join(defects) or '-', where or '-', manual, date, note or '-')
    with open(path, 'a', encoding='utf-8') as f:
        f.write(row)
    print('PASS  已记账：%s ｜ FPY %s ｜ 轮次 %d ｜ 缺陷 %s' % (batch, fpy, rounds, ','.join(defects) or '无'))
    return 0


def _parse_ledger(path):
    rows = []
    text = open(path, 'r', encoding='utf-8-sig', errors='ignore').read()
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith('|') or re.fullmatch(r'\|[\s\-:|]*\|', s):
            continue
        cells = [c.strip() for c in s.strip('|').split('|')]
        if len(cells) != 11 or cells[0] == '批次号':
            continue
        batch, task_type, level, first, rounds, fpy, defects, where, manual, date, note = cells
        try:
            rounds_n = int(re.sub(r'[^\d]', '', rounds) or 0)
        except ValueError:
            rounds_n = 0
        code_list = [c for c in re.split(r'[,，、\s]+', defects) if c in CODES]
        rows.append({
            'batch': batch, 'type': task_type, 'level': level, 'first': first,
            'rounds': rounds_n, 'fpy': fpy == '是', 'defects': code_list,
            'where': where, 'manual': manual, 'date': date, 'note': note,
            'file': path,
        })
    return rows


def collect(root, since=''):
    rows = []
    for path in glob.glob(os.path.join(glob.escape(root), '**', '良率台账.md'), recursive=True):
        for r in _parse_ledger(path):
            if since and r['date'] and r['date'] < since:
                continue
            rows.append(r)
    return rows


def summarize(rows):
    total = len(rows)
    if not total:
        return {'total': 0}
    fpy = sum(1 for r in rows if r['fpy'])
    rework = sum(1 for r in rows if r['rounds'] > 0)
    avg_rounds = round(sum(r['rounds'] for r in rows) / float(total), 2)
    codes = Counter()
    for r in rows:
        for c in r['defects']:
            codes[c] += 1
    levels = Counter(r['level'] for r in rows)
    return {
        'total': total,
        'fpy': fpy,
        'fpy_rate': round(fpy / float(total), 3),
        'rework': rework,
        'rework_rate': round(rework / float(total), 3),
        'avg_rounds': avg_rounds,
        'defects': dict(codes.most_common()),
        'top3': codes.most_common(3),
        'levels': dict(levels),
        'first_article': sum(1 for r in rows if r['first'] == '是'),
    }


def report(root, since='', as_json=False, write=''):
    rows = collect(root, since)
    s = summarize(rows)
    if as_json:
        print(json.dumps({'summary': s, 'rows': rows}, ensure_ascii=False, indent=2))
        return 0 if s['total'] else 1

    print('== 良率台账汇总 ==')
    print('范围：%s%s' % (root, '（自 %s 起）' % since if since else ''))
    if not s['total']:
        print('FAIL  没有找到任何台账记录。先跑 quality_ledger.py add，或在成果目录里创建 99_日志与版本/良率台账.md')
        return 1
    print('任务数：%d ｜ 首件数：%d ｜ 分级：%s' % (
        s['total'], s['first_article'], ' / '.join('%s %d' % (k, v) for k, v in s['levels'].items())))
    print('FPY 一次通过率：%.1f%%（%d/%d）' % (s['fpy_rate'] * 100, s['fpy'], s['total']))
    print('返工率：%.1f%%（%d/%d）' % (s['rework_rate'] * 100, s['rework'], s['total']))
    print('平均放行轮次：%.2f（目标 ≤2）' % s['avg_rounds'])
    print('缺陷 TOP3：%s' % ('、'.join('%s×%d' % (c, n) for c, n in s['top3']) or '无'))
    if s['avg_rounds'] > 2:
        print('提示：平均轮次超过 2，按 14 号文件先改工序或防错，不要靠"多改几遍"。')

    lines = ['# 良率汇总', '', '- 范围：%s' % root,
             '- 任务数：%d' % s['total'], '- FPY：%.1f%%' % (s['fpy_rate'] * 100),
             '- 返工率：%.1f%%' % (s['rework_rate'] * 100),
             '- 平均放行轮次：%.2f' % s['avg_rounds'],
             '- 缺陷 TOP3：%s' % ('、'.join('%s×%d' % (c, n) for c, n in s['top3']) or '无'), '']
    if write:
        with open(write, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        print('已写入：%s' % write)
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd')
    a = sub.add_parser('add', help='给某个项目追加一行台账')
    a.add_argument('--dir', required=True, help='项目成果目录')
    a.add_argument('--batch', required=True)
    a.add_argument('--type', default='')
    a.add_argument('--level', default='L2')
    a.add_argument('--rounds', type=int, default=0)
    a.add_argument('--defects', default='', help='逗号分隔，如 D-DATA,D-EVID')
    a.add_argument('--where', default='', help='缺陷定位')
    a.add_argument('--note', default='')
    a.add_argument('--manual', default='0', help='人工干预次数')
    a.add_argument('--date', default=datetime.now().strftime('%Y-%m-%d'))
    a.add_argument('--first', action='store_true', help='本批是首件')

    r = sub.add_parser('report', help='汇总所有台账')
    r.add_argument('--root', default=DEFAULT_ROOT)
    r.add_argument('--since', default='')
    r.add_argument('--json', action='store_true')
    r.add_argument('--write', default='')

    args = ap.parse_args()
    if args.cmd == 'add':
        defects = [c.strip().upper() for c in re.split(r'[,，、\s]+', args.defects) if c.strip()]
        return add_row(args.dir, args.batch, args.type, args.level, args.rounds,
                       defects, args.where, args.note, args.manual, args.date, args.first)
    if args.cmd == 'report':
        return report(args.root, args.since, args.json, args.write)
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
