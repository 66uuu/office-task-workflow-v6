# -*- coding: utf-8 -*-
"""经验台账：把"这次学到什么"变成下次开工能检索的条目。

用法：
  python lessons_ledger.py add --dir 项目目录 --batch 20261108-OA01-v1 --type "季度复盘" \
      --level L2 --op OP-07 --defect D-DATA --tags 数字,汇总 \
      --lesson "汇总行必须与明细逐项复算，差额为 0 才放行" \
      --action "OP-08 前用脚本复算，差额写进 AC 证据"
  python lessons_ledger.py search --root D:/UserFiles/Desktop/办公任务成果 --query 汇总 数字
  python lessons_ledger.py search --root . --defect D-DATA --tag 汇总
  python lessons_ledger.py list --root . --limit 20

存储：项目内 `99_日志与版本/经验台账.md`（人读）+ `lessons.jsonl`（机器检索）。
规则：同批次 + 同一条教训不重复入库；缺陷码必须合法；教训 ≥10 字，对策必填。
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys
from datetime import datetime

CODES = {'D-FACT', 'D-EVID', 'D-LOGIC', 'D-ALIGN', 'D-EXPR',
         'D-FORMAT', 'D-DATA', 'D-PLACE', 'D-BOUND'}
DEFAULT_ROOT = r'D:\UserFiles\Desktop\办公任务成果'
HEADER = '| 时间 | 批次 | 级别 | 工序 | 缺陷 | 标签 | 教训 | 对策 |'
SEP = '|---|---|---|---|---|---|---|---|'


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
    return os.path.join(base, '经验台账.md'), os.path.join(base, 'lessons.jsonl')


def _load_rows(root):
    rows = []
    for path in glob.glob(os.path.join(glob.escape(root), '**', 'lessons.jsonl'), recursive=True):
        for line in _read(path).splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            row['_file'] = path
            rows.append(row)
    return rows


def add(args):
    level = args.level
    if level not in ('L1', 'L2', 'L3'):
        print('FAIL  --level 只能是 L1/L2/L3')
        return 1
    defect = args.defect.strip().upper()
    if defect and defect not in CODES:
        print('FAIL  缺陷码不合法：%s（可用：%s）' % (defect, '/'.join(sorted(CODES))))
        return 1
    lesson = args.lesson.strip()
    action = args.action.strip()
    if len(lesson) < 10:
        print('FAIL  教训至少 10 字，写具体现象与原因，不写“要注意”')
        return 1
    if not action:
        print('FAIL  对策必填：下次在哪个工序做什么')
        return 1

    md_path, jsonl_path = _paths(args.dir)
    os.makedirs(os.path.dirname(md_path), exist_ok=True)
    rows = _load_rows(args.dir)
    lid = hashlib.sha1((args.batch + '|' + lesson).encode('utf-8')).hexdigest()[:12]
    if any(r.get('id') == lid for r in rows):
        print('FAIL  同一批次已记录过这条教训，不重复入库：%s' % lid)
        return 1

    tags = [t.strip() for t in re.split(r'[,，、\s]+', args.tags) if t.strip()]
    row = {
        'id': lid, 'ts': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'batch': args.batch, 'type': args.type, 'level': level,
        'op': args.op, 'defect': defect, 'tags': tags,
        'lesson': lesson, 'action': action,
    }
    with open(jsonl_path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')

    if not os.path.exists(md_path):
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write('# 经验台账\n\n' + HEADER + '\n' + SEP + '\n')
    with open(md_path, 'a', encoding='utf-8') as f:
        f.write('| %s | %s | %s | %s | %s | %s | %s | %s |\n' % (
            row['ts'], _esc(args.batch), level, _esc(args.op) or '-', defect or '-',
            _esc(','.join(tags)) or '-', _esc(lesson), _esc(action)))
    print('PASS  经验已入库：%s ｜ 缺陷 %s ｜ 标签 %s' % (lid, defect or '无', ','.join(tags) or '无'))
    return 0


def _score(row, tokens):
    hay = ' '.join(str(row.get(k, '')) for k in ('lesson', 'action', 'tags', 'op', 'type', 'defect')).lower()
    return sum(1 for t in tokens if t.lower() in hay)


def search(args):
    rows = _load_rows(args.root)
    if args.defect:
        rows = [r for r in rows if r.get('defect') == args.defect]
    if args.tag:
        rows = [r for r in rows if args.tag in (r.get('tags') or [])]
    tokens = [t for t in re.split(r'[,，、\s]+', ' '.join(args.query)) if t]
    if tokens:
        rows = [r for r in rows if _score(r, tokens) > 0]
    rows.sort(key=lambda r: (_score(r, tokens), r.get('ts', '')), reverse=True)
    rows = rows[:args.limit]
    if not rows:
        print('FAIL  没有匹配的经验条目。换关键词，或先 add 一条。')
        return 1

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    print('== 经验检索（%d 条）==' % len(rows))
    for r in rows:
        tags = ','.join(r.get('tags') or []) or '-'
        print('\n[%s] %s ｜ %s ｜ %s ｜ 缺陷 %s ｜ 标签 %s' % (
            r.get('level', '-'), r.get('batch', '-'), r.get('type', '-') or '-',
            r.get('op', '-') or '-', r.get('defect', '-') or '-', tags))
        print('  教训：%s' % r.get('lesson', ''))
        print('  对策：%s' % r.get('action', ''))
    return 0


def main():
    ap = argparse.ArgumentParser(description='经验台账：add / search / list')
    sub = ap.add_subparsers(dest='cmd')

    a = sub.add_parser('add', help='追加一条经验')
    a.add_argument('--dir', required=True, help='项目成果目录')
    a.add_argument('--batch', required=True)
    a.add_argument('--type', default='')
    a.add_argument('--level', default='L2', choices=['L1', 'L2', 'L3'])
    a.add_argument('--op', default='', help='工序，如 OP-07')
    a.add_argument('--defect', default='', help='缺陷码，如 D-DATA')
    a.add_argument('--tags', default='', help='逗号分隔关键词')
    a.add_argument('--lesson', required=True, help='发生了什么、为什么')
    a.add_argument('--action', required=True, help='下次在哪个工序做什么')

    s = sub.add_parser('search', help='按关键词/缺陷码/标签检索')
    s.add_argument('--root', default=DEFAULT_ROOT)
    s.add_argument('--query', nargs='*', default=[])
    s.add_argument('--defect', default='')
    s.add_argument('--tag', default='')
    s.add_argument('--limit', type=int, default=5)
    s.add_argument('--json', action='store_true')

    l = sub.add_parser('list', help='列出最近的条目')
    l.add_argument('--root', default=DEFAULT_ROOT)
    l.add_argument('--limit', type=int, default=10)

    args = ap.parse_args()
    if args.cmd == 'add':
        return add(args)
    if args.cmd == 'search':
        return search(args)
    if args.cmd == 'list':
        args.query = []
        args.defect = ''
        args.tag = ''
        return search(args)
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
