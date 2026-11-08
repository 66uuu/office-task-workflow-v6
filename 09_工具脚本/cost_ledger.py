# -*- coding: utf-8 -*-
"""成本台账：记录每个批次用了哪个模型、多少 Token、多少分钟、多少钱。

用法：
  python cost_ledger.py add --dir 项目目录 --batch 20261108-OA01-v1 --level L2 \
      --model local-qwen --input-tokens 1200 --output-tokens 3400 --minutes 6 --cost 0 \
      --note "L2 方案段"
  python cost_ledger.py report --root D:/UserFiles/Desktop/办公任务成果
  python cost_ledger.py report --root . --json
  python cost_ledger.py report --root . --write 成本汇总.md

存储：项目内 `99_日志与版本/成本台账.md`（人读）+ `costs.jsonl`（机器汇总）。
口径：成本为估算值（元），本地模型填 0；耗时按实际墙钟分钟填。
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime

DEFAULT_ROOT = r'D:\UserFiles\Desktop\办公任务成果'
HEADER = '| 时间 | 批次 | 级别 | 模型 | 输入Token | 输出Token | 耗时(分钟) | 成本(元) | 备注 |'
SEP = '|---|---|---|---|---|---|---|---|---|'


def _read(path):
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def _esc(s):
    return str(s or '').replace('|', '\\|').replace('\n', ' ').strip()


def _paths(project):
    base = os.path.join(os.path.abspath(project), '99_日志与版本')
    return os.path.join(base, '成本台账.md'), os.path.join(base, 'costs.jsonl')


def add(args):
    if args.level not in ('L1', 'L2', 'L3'):
        print('FAIL  --level 只能是 L1/L2/L3')
        return 1
    for name in ('input_tokens', 'output_tokens', 'minutes', 'cost'):
        if getattr(args, name) < 0:
            print('FAIL  --%s 不能为负' % name.replace('_', '-'))
            return 1
    md_path, jsonl_path = _paths(args.dir)
    os.makedirs(os.path.dirname(md_path), exist_ok=True)
    row = {
        'ts': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'batch': args.batch, 'level': args.level, 'model': args.model or '未记',
        'input_tokens': args.input_tokens, 'output_tokens': args.output_tokens,
        'minutes': args.minutes, 'cost': round(args.cost, 4), 'note': args.note,
    }
    with open(jsonl_path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')
    if not os.path.exists(md_path):
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write('# 成本台账\n\n' + HEADER + '\n' + SEP + '\n')
    with open(md_path, 'a', encoding='utf-8') as f:
        f.write('| %s | %s | %s | %s | %d | %d | %.1f | %.2f | %s |\n' % (
            row['ts'], _esc(args.batch), args.level, _esc(args.model), args.input_tokens,
            args.output_tokens, args.minutes, args.cost, _esc(args.note) or '-'))
    print('PASS  已记成本：%s ｜ %s ｜ Token %d+%d ｜ %.1f 分钟 ｜ %.2f 元'
          % (args.batch, args.model or '未记', args.input_tokens, args.output_tokens,
             args.minutes, args.cost))
    return 0


def _load_rows(root, since=''):
    rows = []
    for path in glob.glob(os.path.join(glob.escape(root), '**', 'costs.jsonl'), recursive=True):
        for line in _read(path).splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if since and str(r.get('ts', '')) < since:
                continue
            rows.append(r)
    return rows


def summarize(rows):
    if not rows:
        return {'calls': 0}
    return {
        'calls': len(rows),
        'batches': len({r.get('batch') for r in rows}),
        'input_tokens': sum(int(r.get('input_tokens') or 0) for r in rows),
        'output_tokens': sum(int(r.get('output_tokens') or 0) for r in rows),
        'total_tokens': sum(int(r.get('input_tokens') or 0) + int(r.get('output_tokens') or 0) for r in rows),
        'minutes': round(sum(float(r.get('minutes') or 0) for r in rows), 1),
        'cost': round(sum(float(r.get('cost') or 0) for r in rows), 4),
        'by_model': dict(Counter(r.get('model') or '未记' for r in rows)),
        'by_level': dict(Counter(r.get('level') or '-' for r in rows)),
    }


def report(args):
    rows = _load_rows(args.root, args.since)
    s = summarize(rows)
    if args.json:
        print(json.dumps({'summary': s, 'rows': rows}, ensure_ascii=False, indent=2))
        return 0 if s['calls'] else 1
    print('== 成本台账汇总 ==')
    print('范围：%s%s' % (args.root, '（自 %s 起）' % args.since if args.since else ''))
    if not s['calls']:
        print('FAIL  没有找到成本记录。先跑 cost_ledger.py add。')
        return 1
    print('调用数：%d ｜ 批次数：%d ｜ 分级：%s' % (
        s['calls'], s['batches'], ' / '.join('%s %d' % (k, v) for k, v in s['by_level'].items())))
    print('Token：输入 %d ｜ 输出 %d ｜ 合计 %d' % (
        s['input_tokens'], s['output_tokens'], s['total_tokens']))
    print('耗时：%.1f 分钟 ｜ 成本：%.2f 元' % (s['minutes'], s['cost']))
    print('模型：%s' % ('、'.join('%s×%d' % (k, v) for k, v in s['by_model'].items()) or '无'))
    if args.write:
        lines = ['# 成本汇总', '', '- 范围：%s' % args.root,
                 '- 调用数：%d ｜ 批次数：%d' % (s['calls'], s['batches']),
                 '- Token：输入 %d / 输出 %d / 合计 %d' % (
                     s['input_tokens'], s['output_tokens'], s['total_tokens']),
                 '- 耗时：%.1f 分钟' % s['minutes'], '- 成本：%.2f 元' % s['cost'],
                 '- 模型：%s' % ('、'.join('%s×%d' % (k, v) for k, v in s['by_model'].items()) or '无'), '']
        with open(args.write, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        print('已写入：%s' % args.write)
    return 0


def main():
    ap = argparse.ArgumentParser(description='成本台账：add / report')
    sub = ap.add_subparsers(dest='cmd')

    a = sub.add_parser('add', help='追加一次调用')
    a.add_argument('--dir', required=True, help='项目成果目录')
    a.add_argument('--batch', required=True)
    a.add_argument('--level', default='L2', choices=['L1', 'L2', 'L3'])
    a.add_argument('--model', default='未记')
    a.add_argument('--input-tokens', type=int, default=0)
    a.add_argument('--output-tokens', type=int, default=0)
    a.add_argument('--minutes', type=float, default=0.0)
    a.add_argument('--cost', type=float, default=0.0)
    a.add_argument('--note', default='')

    r = sub.add_parser('report', help='汇总所有成本记录')
    r.add_argument('--root', default=DEFAULT_ROOT)
    r.add_argument('--since', default='')
    r.add_argument('--json', action='store_true')
    r.add_argument('--write', default='')

    args = ap.parse_args()
    if args.cmd == 'add':
        return add(args)
    if args.cmd == 'report':
        return report(args)
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
