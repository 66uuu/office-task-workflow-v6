# -*- coding: utf-8 -*-
"""把已有的 docx / xlsx / pptx 读成 Markdown，供 AI 直接引用。

用法：
  python extract.py 原件.docx
  python extract.py 原件.xlsx -o 原件.md
  python extract.py 原件.pptx --max-rows 200
  python extract.py 来件.pdf --engine auto        # 走 MarkItDown（需先安装）
  python extract.py 来件.html --engine markitdown

为什么需要它：办公任务的大量时间花在"把来件内容复制给 AI"。
本脚本把来件转成 Markdown，既省掉复制粘贴，也保留了标题层级与表格结构。

做不到的（要老实说）：图片、批注、修订痕迹、页眉页脚、合并单元格语义、
Excel 公式的计算结果（读的是缓存值）、PPT 的图形/图表。

MarkItDown 回退：PDF/HTML/EML/CSV 等格式交给 Microsoft MarkItDown；
未安装时给出安装提示，不静默失败。安装：pip install "markitdown[all]"
"""
import argparse
import os
import sys


def _esc(s):
    return str(s).replace('|', '\\|').replace('\n', ' ').strip()


def _table(rows, max_rows=0):
    rows = [[_esc(c) for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    if max_rows and len(rows) > max_rows:
        head, body = rows[0], rows[1:max_rows]
        note = ['', '> 表已截断：原 %d 行，仅显示前 %d 行（改大 --max-rows 可读全）。'
                % (len(rows), max_rows)]
    else:
        head, body, note = rows[0], rows[1:], []
    n = max(len(r) for r in rows)
    head = head + [''] * (n - len(head))
    out = ['| ' + ' | '.join(head) + ' |',
           '|' + '|'.join([' --- '] * n) + '|']
    for r in body:
        out.append('| ' + ' | '.join(r + [''] * (n - len(r))) + ' |')
    return out + note


def do_docx(path, max_rows):
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(path)
    md, ol = [], 0
    for child in doc.element.body.iterchildren():
        tag = child.tag.split('}')[-1]
        if tag == 'p':
            p = Paragraph(child, doc)
            text = p.text.strip()
            if not text:
                continue
            style = (p.style.name or '')
            if style.startswith('Heading'):
                try:
                    lv = int(style.split()[-1])
                except ValueError:
                    lv = 2
                md.append('#' * (lv + 1) + ' ' + text)
                ol = 0
            elif 'List Bullet' in style:
                md.append('- ' + text)
                ol = 0
            elif 'List Number' in style:
                ol += 1
                md.append('%d. %s' % (ol, text))
            else:
                md.append(text)
                ol = 0
        elif tag == 'tbl':
            t = Table(child, doc)
            md.append('')
            md.extend(_table([[c.text for c in r.cells] for r in t.rows], max_rows))
            md.append('')
            ol = 0
    return md


def do_xlsx(path, max_rows):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    md = []
    for name in wb.sheetnames:
        ws = wb[name]
        rows = []
        for row in ws.iter_rows(values_only=True):
            if all(v is None or str(v).strip() == '' for v in row):
                continue
            rows.append(['' if v is None else str(v) for v in row])
        md.append('## ' + name)
        md.append('')
        md.extend(_table(rows, max_rows))
        md.append('')
    return md


def do_pptx(path, max_rows):
    from pptx import Presentation
    prs = Presentation(path)
    md = []
    for i, s in enumerate(prs.slides, 1):
        title = ''
        if s.shapes.title is not None and s.shapes.title.has_text_frame:
            title = s.shapes.title.text.strip()
        if i == 1:
            # 封面标题写成 h1，回写成 pptx 时封面才不会变成"（未命名）"
            md.append('# ' + (title or '（无标题）'))
        else:
            md.append('## 第%d页：%s' % (i, title or '（无标题）'))
        md.append('')
        for sh in s.shapes:
            if sh.has_table:
                md.extend(_table([[c.text for c in r.cells] for r in sh.table.rows], max_rows))
                md.append('')
                continue
            if not sh.has_text_frame or sh == s.shapes.title:
                continue
            for p in sh.text_frame.paragraphs:
                text = p.text.strip()
                if not text:
                    continue
                md.append(('-' if p.level == 0 else '  -') + ' ' + text)
        md.append('')
    return md


def do_markitdown(path, max_rows):
    """Microsoft MarkItDown 回退：PDF/HTML/EML/CSV 等交给它，缺依赖时明确报错。"""
    try:
        from markitdown import MarkItDown
    except ImportError:
        sys.exit('未安装 MarkItDown，无法读取 %s。\n安装后重试：pip install "markitdown[all]"'
                 % os.path.splitext(path)[1])
    result = MarkItDown().convert(path)
    text = (getattr(result, 'text_content', '') or '').strip()
    return text.splitlines()


def main():
    ap = argparse.ArgumentParser(description='文档 → Markdown（Office 内置，其他格式走 MarkItDown）')
    ap.add_argument('src')
    ap.add_argument('-o', '--out', help='输出 md 路径（默认与源同目录同名）')
    ap.add_argument('--max-rows', type=int, default=0, help='表格最多读多少行，0=不限')
    ap.add_argument('--engine', choices=['auto', 'builtin', 'markitdown'], default='auto',
                    help='auto=Office 用内置、其他用 MarkItDown；builtin 仅 Office；markitdown 强制走回退')
    a = ap.parse_args()

    if not os.path.exists(a.src):
        sys.exit('找不到文件：%s' % a.src)
    ext = os.path.splitext(a.src)[1].lower().lstrip('.')
    builtin = {'docx': do_docx, 'xlsx': do_xlsx, 'pptx': do_pptx}
    fallback = {'pdf', 'html', 'htm', 'eml', 'msg', 'csv', 'txt', 'md', 'json', 'xml', 'zip', 'epub'}
    if a.engine == 'builtin':
        fn = builtin.get(ext)
        if fn is None:
            sys.exit('--engine builtin 不支持 %s（仅 docx / xlsx / pptx）' % ext)
    elif a.engine == 'markitdown':
        fn = do_markitdown
    elif ext in builtin:
        fn = builtin[ext]
    else:
        if ext not in fallback:
            sys.exit('不支持的类型：%s（Office 三件用内置；PDF/HTML/EML/CSV 等用 MarkItDown）' % ext)
        fn = do_markitdown

    lines = fn(a.src, a.max_rows)
    text = '\n'.join(lines).strip() + '\n'
    if not text.strip():
        sys.exit('没读到文字（可能全是图片或空文件）：%s' % a.src)

    out = a.out or (os.path.splitext(a.src)[0] + '.md')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(text)
    print('已输出：%s  (%d 字符)' % (out, len(text)))


if __name__ == '__main__':
    main()
