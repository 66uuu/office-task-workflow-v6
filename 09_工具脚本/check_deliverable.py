# -*- coding: utf-8 -*-
"""交付物验收：把"看着不错"变成可打印的 PASS/FAIL。

用法：
  python check_deliverable.py 交付物.docx --min-chars 3000 --contains 风险
  python check_deliverable.py 交付物.xlsx --sheets 汇总,明细 --min-rows 10
  python check_deliverable.py 交付物.pptx --slides 12
  python check_deliverable.py 交付物.docx --strict      # 有占位符残留即 FAIL

退出码：0 = 全部 PASS；1 = 有 FAIL。
"""
import argparse
import os
import re
import sys

PLACEHOLDERS = ['【', '】', 'TODO', '待补充', '__', 'XXX']


def _docx(path):
    from docx import Document
    d = Document(path)
    texts = [p.text for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                texts.append(c.text)
    return {
        'type': 'docx',
        'chars': sum(len(t) for t in texts),
        'tables': len(d.tables),
        'headings': sum(1 for p in d.paragraphs
                        if p.style.name.startswith(('Heading', 'Title'))),
        'text': '\n'.join(texts),
    }


def _xlsx(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    sheets = wb.sheetnames
    rows = {}
    text = []
    for name in sheets:
        ws = wb[name]
        rows[name] = ws.max_row
        for row in ws.iter_rows(values_only=True):
            text.extend('' if v is None else str(v) for v in row)
    return {'type': 'xlsx', 'sheets': sheets, 'rows': rows,
            'chars': sum(len(t) for t in text), 'text': '\n'.join(text)}


def _pptx(path):
    from pptx import Presentation
    prs = Presentation(path)
    text = []
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                text.append(sh.text_frame.text)
            if sh.has_table:
                for row in sh.table.rows:
                    for c in row.cells:
                        text.append(c.text)
    return {'type': 'pptx', 'slides': len(prs.slides),
            'chars': sum(len(t) for t in text), 'text': '\n'.join(text)}


def _plain(path):
    with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
        text = f.read()
    return {'type': 'text', 'chars': len(text), 'text': text}


def _sentences(text):
    return len([p for p in re.split(r'[。！？!?\n]', text) if len(p.strip()) >= 4])


def _numbers(text):
    return len(re.findall(r'\d+(?:\.\d+)?', text))


def _tables(info):
    if info['type'] == 'docx':
        return info.get('tables', 0)
    if info['type'] == 'xlsx':
        return len(info.get('sheets', []))
    return 0


def _aql_plan(info):
    sents = _sentences(info['text'])
    nums = _numbers(info['text'])
    tabs = _tables(info)
    plan = [
        '[AQL 抽样方案]',
        '结论/判断句：总量 %d，抽 %d 句' % (sents, min(10, sents)),
        '表格：总量 %d，抽 %d 行 × 全列' % (tabs, min(3, tabs)),
        '数字：全检（共 %d 个）' % nums,
        '引用/来源：抽 5 条（不足 5 全检）',
        '格式/占位符：全检',
        '高风险结论（金额/法务/对外承诺）：全检',
        '提示：把抽样结果写进放行单的“抽样记录”（总量/抽样量/方法/未覆盖/抽样人），再用 --aql-record 复核。',
    ]
    return '\n'.join(plan)


def _check_aql_record(path):
    text = open(path, 'r', encoding='utf-8-sig', errors='ignore').read()
    need = ['总量', '抽样量', '抽样方法', '未覆盖', '抽样人']
    out = []
    for label in need:
        m = re.search(r'(?m)^\s*[-*]?\s*' + label + r'[:：]\s*(.*)$', text)
        body = m.group(1).strip() if m else ''
        body = body.strip('-_ ')
        ok = bool(body) and body not in ('待填', '待补充', '无', '-') \
            and not body.startswith(('待填', '待补充', 'TODO', 'TBD'))
        out.append(('抽样记录：%s' % label, ok, body[:30] if body else '缺失'))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--min-chars', type=int, default=0)
    ap.add_argument('--min-rows', type=int, default=0)
    ap.add_argument('--sheets', default='')
    ap.add_argument('--slides', type=int, default=0)
    ap.add_argument('--contains', action='append', default=[], help='必须出现的词，可多次')
    ap.add_argument('--strict', action='store_true', help='占位符残留判 FAIL')
    ap.add_argument('--aql', action='store_true', help='打印抽样方案（结论抽10句/表格抽3行/数字全检）')
    ap.add_argument('--aql-record', default='', help='复核抽样记录文件，五个字段齐全才 PASS')
    ap.add_argument('--aql-write', default='', help='生成抽样记录骨架（抽样人留待填，填写后再用 --aql-record）')
    a = ap.parse_args()

    if not os.path.exists(a.path):
        print('FAIL  文件不存在：%s' % a.path)
        return 1
    size = os.path.getsize(a.path)
    ext = os.path.splitext(a.path)[1].lower().lstrip('.')
    if size == 0:
        print('FAIL  文件为空：%s' % a.path)
        return 1

    try:
        info = {'docx': _docx, 'xlsx': _xlsx, 'pptx': _pptx,
                'md': _plain, 'markdown': _plain, 'txt': _plain,
                'csv': _plain, 'json': _plain}[ext](a.path)
    except KeyError:
        sys.exit('不支持的类型：%s' % ext)

    results = []

    def add(name, ok, detail=''):
        results.append((name, ok, detail))

    plan = ''
    if a.aql:
        plan = _aql_plan(info)
        add('抽样方案已生成', True, '结论/表格/数字各有抽样量')
    if a.aql_write:
        sents = _sentences(info['text'])
        tabs = _tables(info)
        nums = _numbers(info['text'])
        rec = [
            '# 抽样记录', '',
            '- 总量：结论/判断句 %d 句；表格 %d 个；数字 %d 个' % (sents, tabs, nums),
            '- 抽样量：结论 %d 句；表格 %d 行 × 全列；数字全检 %d 个；引用抽 5 条'
            % (min(10, sents), min(3, tabs), nums),
            '- 抽样方法：结论随机抽 + 表格抽行全列 + 数字全检 + 引用抽 5 条 + 格式全检',
            '- 未覆盖：见放行单“未解决事项与风险”栏',
            '- 抽样人：待填（填写实际复核人/会话后，再用 --aql-record 复核）', '',
        ]
        out = a.aql_write
        if os.path.dirname(out):
            os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'w', encoding='utf-8') as f:
            f.write('\n'.join(rec))
        add('抽样记录骨架已写入', True, out)
    if a.aql_record:
        results.extend(_check_aql_record(a.aql_record))

    add('文件非空', True, '%.1f KB' % (size / 1024.0))
    if a.min_chars:
        add('字符数 ≥ %d' % a.min_chars, info['chars'] >= a.min_chars, '实际 %d' % info['chars'])
    if ext == 'docx':
        add('表格数量', True, '%d 个' % info['tables'])
        add('标题层级', info['headings'] > 0, '%d 个' % info['headings'])
    if ext == 'xlsx':
        if a.sheets:
            want = [s.strip() for s in a.sheets.split(',') if s.strip()]
            miss = [s for s in want if s not in info['sheets']]
            add('工作表齐全', not miss, '缺失：%s' % ','.join(miss) if miss else '共 %d 张' % len(info['sheets']))
        if a.min_rows:
            low = [k for k, v in info['rows'].items() if v < a.min_rows]
            add('每表行数 ≥ %d' % a.min_rows, not low, '不足：%s' % ','.join(low) if low else '最少 %d 行' % min(info['rows'].values()))
    if ext == 'pptx' and a.slides:
        add('页数 ≥ %d' % a.slides, info['slides'] >= a.slides, '实际 %d 页' % info['slides'])
    for kw in a.contains:
        add('包含“%s”' % kw, kw in info['text'], '')
    hits = sorted({p for p in PLACEHOLDERS if p in info['text']})
    add('无占位符残留', not hits, '发现：%s' % ','.join(hits) if hits else '0 处')
    if hits and not a.strict:
        results[-1] = ('无占位符残留（仅提示）', True, '发现：%s，建议交付前清掉' % ','.join(hits))

    print('== %s ==' % os.path.basename(a.path))
    if plan:
        print(plan)
        print()
    for name, ok, detail in results:
        print('%s  %-22s %s' % ('PASS' if ok else 'FAIL', name, detail))
    bad = sum(1 for _, ok, _ in results if not ok)
    print('---- 合计：%d 通过 / %d 失败' % (len(results) - bad, bad))
    return 0 if bad == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
