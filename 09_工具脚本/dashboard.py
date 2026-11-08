# -*- coding: utf-8 -*-
"""单项目看板：把 events.jsonl + 台账 + AC 表压成一页 HTML。

用法：
  python dashboard.py 项目目录
  python dashboard.py 项目目录 -o 看板.html
  python dashboard.py 项目目录 --limit 50

输出默认：项目目录/99_日志与版本/看板.html
不依赖外部 CSS/JS/网络；生成后可直接双击打开，或给同事发文件。
"""
import argparse
import html
import json
import os
import re
import sys
from datetime import datetime

STATE_HINT = {
    '': '登记批次，进入 WIP',
    'WIP': '填自检表，推进 SELF',
    'SELF': '新会话盲检，推进 BLIND',
    'BLIND': '机器验收 + 阶段门，推进 GATE',
    'GATE': '补齐 AC 证据 + 放行单，推进 RELEASED',
    'RELEASED': '记账、出封条、复盘回灌',
    'REWORK': '按缺陷码只改缺口，回对应工序',
    'SCRAP': '终止归档，新批次重启',
}


def _read(path):
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def _jsonl(path):
    rows = []
    for line in _read(path).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _field(text, label, default='-'):
    m = re.search(r'(?m)^\s*[-*]?\s*' + label + r'[:：]\s*(.*)$', text)
    return m.group(1).strip() if m else default


def _table_rows(text, min_cells=0):
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith('|') or re.fullmatch(r'\|[\s\-:|]*\|', s):
            continue
        cells = [c.strip() for c in s.strip('|').split('|')]
        if len(cells) >= min_cells:
            rows.append(cells)
    return rows


def _ac_stats(text):
    rows = _table_rows(text, 6)
    data = [r for r in rows if re.match(r'^AC-', r[0])]
    stats = {'total': len(data), 'PASS': 0, 'CONCERNS': 0, 'FAIL': 0, '待检': 0}
    for r in data:
        key = r[5].upper()
        if key in stats:
            stats[key] += 1
        else:
            stats['待检'] += 1
    return stats, data


def _defects(text):
    rows = _table_rows(text, 6)
    data = [r for r in rows if r[0] and not r[0].startswith('时间')]
    codes = {}
    for r in data:
        code = r[1] if len(r) > 1 else ''
        codes[code] = codes.get(code, 0) + 1
    return data, codes


def _cost(text):
    rows = _table_rows(text, 9)
    data = [r for r in rows if r[0] and not r[0].startswith('时间')]
    total = 0.0
    tokens = 0
    minutes = 0.0
    for r in data:
        try:
            tokens += int(re.sub(r'[^\d]', '', r[4] or '0') or 0)
            tokens += int(re.sub(r'[^\d]', '', r[5] or '0') or 0)
            minutes += float(re.sub(r'[^\d.]', '', r[6] or '0') or 0)
            total += float(re.sub(r'[^\d.]', '', r[7] or '0') or 0)
        except ValueError:
            continue
    return {'calls': len(data), 'tokens': tokens, 'minutes': minutes, 'cost': total}


def _timeline(events, limit):
    out = []
    for e in events[-limit:]:
        bits = []
        if e.get('from') or e.get('to'):
            bits.append('%s → %s' % (e.get('from') or '未开始', e.get('to') or ''))
        for k in ('batch', 'defect', 'at', 'rework_op', 'note'):
            if e.get(k):
                bits.append('%s：%s' % (k, e[k]))
        out.append((e.get('ts', '-'), e.get('event', '-'), ' ｜ '.join(bits) or '-'))
    return out


def render(project, limit=30):
    base = os.path.join(project, '99_日志与版本')
    info = _read(os.path.join(project, '00_任务说明', '批次信息.md'))
    state = _read(os.path.join(project, '00_任务说明', '在制品状态.md'))
    ac = _read(os.path.join(project, '00_任务说明', '验收用例.md'))
    defect = _read(os.path.join(base, '不良记录.md'))
    cost = _read(os.path.join(base, '成本台账.md'))
    events = _jsonl(os.path.join(base, 'events.jsonl'))
    lessons = _jsonl(os.path.join(base, 'lessons.jsonl'))

    batch = _field(info, '批次号')
    level = _field(info, '任务级别', 'L2')
    name = _field(info, '任务名称', os.path.basename(project))
    cur = _field(state, '当前状态', '')
    cur = re.sub(r'（.*', '', cur).strip()
    acs, ac_rows = _ac_stats(ac)
    defects, codes = _defects(defect)
    costs = _cost(cost)
    last = events[-1]['ts'] if events else '暂无事件'

    def esc(s):
        return html.escape(str(s or '-'))

    stat_cards = [
        ('当前状态', '%s / %s' % (cur or '未开始', STATE_HINT.get(cur, '未知')), 'state'),
        ('验收用例', '%d 条 ｜ PASS %d ｜ CONCERNS %d ｜ FAIL %d ｜ 待检 %d'
         % (acs['total'], acs['PASS'], acs['CONCERNS'], acs['FAIL'], acs['待检']), 'ac'),
        ('缺陷记录', '%d 条 ｜ %s' % (len(defects), '、'.join('%s×%d' % (k, v) for k, v in codes.items()) or '无'), 'defect'),
        ('成本', '%d 次调用 ｜ %d Token ｜ %.1f 分钟 ｜ %.2f 元' % (
            costs['calls'], costs['tokens'], costs['minutes'], costs['cost']), 'cost'),
        ('经验条目', '%d 条' % len(lessons), 'lesson'),
        ('最近事件', str(last), 'event'),
    ]
    cards_html = '\n'.join(
        '<div class="card"><div class="k">%s</div><div class="v">%s</div></div>' % (esc(k), esc(v))
        for k, v, _ in stat_cards)

    tl_html = '\n'.join(
        '<li><time>%s</time><b>%s</b><span>%s</span></li>' % (esc(ts), esc(ev), esc(txt))
        for ts, ev, txt in _timeline(events, limit)) or '<li class="empty">暂无事件</li>'

    ac_html = '\n'.join(
        '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="%s">%s</td></tr>'
        % (esc(r[0]), esc(r[1]), esc(r[2]), esc(r[3]), esc(r[4]),
           'ok' if r[5].upper() in ('PASS', 'CONCERNS') else 'bad', esc(r[5]))
        for r in ac_rows[:30]) or '<tr><td colspan="6" class="empty">暂无 AC 表</td></tr>'

    def_html = '\n'.join(
        '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
        % (esc(r[0]), esc(r[1]), esc(r[2]), esc(r[3]), esc(r[4]))
        for r in defects[:20]) or '<tr><td colspan="5" class="empty">暂无缺陷</td></tr>'

    return """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>生产线看板 · %(batch)s</title>
<style>
:root{--bg:#0f172a;--panel:#111c31;--line:#24344d;--text:#e6edf7;--muted:#8ca0bb;--blue:#5aa9ff;--green:#35d07f;--amber:#f4b740;--red:#ff6b6b}
*{box-sizing:border-box}body{margin:0;background:linear-gradient(180deg,#0b1220,#0f172a 40%%,#0b1220);color:var(--text);font:14px/1.6 "Microsoft YaHei","PingFang SC",system-ui,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 22px 60px}
header{display:flex;justify-content:space-between;gap:20px;align-items:flex-end;border-bottom:1px solid var(--line);padding-bottom:18px}
h1{margin:0;font-size:24px;letter-spacing:.5px}h2{font-size:16px;margin:0 0 12px;color:var(--blue)}
.sub{color:var(--muted);font-size:13px}
.badge{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:4px 10px;color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:20px 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.card .k{color:var(--muted);font-size:12px;margin-bottom:6px}.card .v{font-size:15px;font-weight:600;word-break:break-all}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px;margin-top:16px}
.two{display:grid;grid-template-columns:1.05fr .95fr;gap:16px}@media(max-width:820px){.two{grid-template-columns:1fr}}
ul.tl{list-style:none;margin:0;padding:0}ul.tl li{display:grid;grid-template-columns:132px 88px 1fr;gap:8px;padding:8px 0;border-bottom:1px dashed var(--line);font-size:13px}
ul.tl time{color:var(--muted)}ul.tl b{color:var(--blue);font-weight:600}ul.tl span{color:#c8d4e5}
table{width:100%%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:500;font-size:12px}.ok{color:var(--green)}.bad{color:var(--red)}.empty{color:var(--muted);text-align:center}
.note{margin-top:10px;color:var(--muted);font-size:12px}
footer{margin-top:24px;color:#61738e;font-size:12px;text-align:right}
</style></head><body><div class="wrap">
<header><div><h1>%(name)s</h1><div class="sub">批次 %(batch)s ｜ 级别 %(level)s ｜ 由 events.jsonl 与台账自动生成</div></div>
<div class="badge">%(cur)s</div></header>
<div class="grid">%(cards)s</div>
<div class="two">
<section class="panel"><h2>事件时间线</h2><ul class="tl">%(timeline)s</ul><div class="note">来源：99_日志与版本/events.jsonl</div></section>
<section class="panel"><h2>验收用例</h2><table><thead><tr><th>用例</th><th>标准</th><th>类型</th><th>阈值</th><th>证据</th><th>结果</th></tr></thead><tbody>%(ac)s</tbody></table></section>
</div>
<section class="panel"><h2>缺陷记录</h2><table><thead><tr><th>时间</th><th>代码</th><th>名称</th><th>定位</th><th>备注</th></tr></thead><tbody>%(defects)s</tbody></table></section>
<footer>dashboard.py 生成于 %(now)s ｜ 单文件、无外部依赖</footer>
</div></body></html>""" % {
        'batch': esc(batch), 'level': esc(level), 'name': esc(name), 'cur': esc(cur or '未开始'),
        'cards': cards_html, 'timeline': tl_html, 'ac': ac_html, 'defects': def_html,
        'now': datetime.now().strftime('%Y-%m-%d %H:%M'),
    }


def main():
    ap = argparse.ArgumentParser(description='生成单项目 HTML 看板')
    ap.add_argument('project')
    ap.add_argument('-o', '--out', default='')
    ap.add_argument('--limit', type=int, default=30)
    a = ap.parse_args()
    project = os.path.abspath(a.project)
    if not os.path.isdir(project):
        print('FAIL  项目目录不存在：%s' % project)
        return 1
    out = a.out or os.path.join(project, '99_日志与版本', '看板.html')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(render(project, a.limit))
    print('PASS  看板已生成：%s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
