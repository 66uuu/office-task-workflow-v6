# -*- coding: utf-8 -*-
"""把 Markdown 交付稿落成 docx / xlsx / pptx。

用法：
  python build.py 交付稿.md --to docx -o 交付物.docx [--cover] [--toc]
  python build.py 交付稿.md --to xlsx -o 交付物.xlsx
  python build.py 交付稿.md --to pptx -o 交付物.pptx [--subtitle 副标题]

约定（故意做得简单，够办公用）：
  docx：h1=文档标题，h2=一级标题，h3=二级标题，表格自动套 Table Grid
  xlsx：每个 h2 一张工作表，h2 下的第一张表写入该表；没有表则把条目写成单列
  pptx：h1=封面标题，每个 h2=一页，条目=要点，表格=独立一页
"""
import argparse
import os
import re
import sys

import mdparse


def _zh_font(run, name='宋体'):
    run.font.name = name
    r = run._element
    rPr = r.get_or_add_rPr()
    rFonts = rPr.find('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts')
    if rFonts is None:
        from docx.oxml.ns import qn
        rFonts = rPr.makeelement(qn('w:rFonts'), {})
        rPr.append(rFonts)
    from docx.oxml.ns import qn
    rFonts.set(qn('w:eastAsia'), name)


def build_docx(blocks, out, cover=False, toc=False):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, Cm
    from docx.oxml.ns import qn

    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Cm(2.4)
    sec.left_margin = sec.right_margin = Cm(2.6)

    st = doc.styles['Normal']
    st.font.name = '宋体'
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')

    title = ''
    for b in blocks:
        if b['type'] == 'h1':
            title = b['text']
            break

    if cover and title:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(160)
        r = p.add_run(title)
        r.bold = True
        r.font.size = Pt(26)
        _zh_font(r, '黑体')
        doc.add_page_break()

    if toc:
        p = doc.add_paragraph()
        r = p.add_run('目录')
        r.bold = True
        r.font.size = Pt(16)
        _zh_font(r, '黑体')
        doc.add_paragraph('（在 Word 中按 Ctrl+A 后 F9 更新域，生成页码目录）')
        doc.add_page_break()

    first_h1_used = False
    for b in blocks:
        t = b['type']
        if t == 'h1':
            if not cover:
                p = doc.add_paragraph(style='Title')
                r = p.add_run(b['text'])
                r.bold = True
                r.font.size = Pt(20)
                _zh_font(r, '黑体')
            first_h1_used = True
        elif t == 'h2':
            doc.add_heading(b['text'], level=1)
        elif t == 'h3':
            doc.add_heading(b['text'], level=2)
        elif t == 'h4':
            doc.add_heading(b['text'], level=3)
        elif t == 'p':
            doc.add_paragraph(b['text'])
        elif t == 'quote':
            p = doc.add_paragraph(b['text'])
            p.paragraph_format.left_indent = Cm(0.8)
        elif t in ('ul', 'ol'):
            style = 'List Bullet' if t == 'ul' else 'List Number'
            for it in b['items']:
                doc.add_paragraph(it, style=style)
        elif t == 'table':
            rows = b['rows']
            tb = doc.add_table(rows=len(rows), cols=len(rows[0]))
            tb.style = 'Table Grid'
            for ri, row in enumerate(rows):
                for ci, cell in enumerate(row):
                    c = tb.cell(ri, ci)
                    c.text = ''
                    run = c.paragraphs[0].add_run(cell)
                    run.font.size = Pt(9.5)
                    if ri == 0:
                        run.bold = True
        elif t == 'code':
            for line in b['text'].splitlines():
                p = doc.add_paragraph(line)
                p.paragraph_format.left_indent = Cm(0.5)
                for r in p.runs:
                    r.font.name = 'Consolas'
                    r.font.size = Pt(9)

    # 页脚页码
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run()
    fld = run._r.makeelement(
        '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fldSimple',
        {'{http://schemas.openxmlformats.org/wordprocessingml/2006/main}instr': 'PAGE'})
    run._r.append(fld)

    doc.save(out)
    return out


def build_xlsx(blocks, out):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)

    sections = mdparse.split_sections(blocks)
    # 丢掉"只有标题、没有正文"的前言片段，避免生成空的 Sheet1
    keep = []
    for title, body in sections:
        has_body = any(b['type'] in ('table', 'ul', 'ol', 'p', 'quote') for b in body)
        if title is None and not has_body:
            continue
        keep.append((title, body))
    sections = keep or [(None, blocks)]

    used = set()
    for title, body in sections:
        name = re.sub(r'[\\/*?:\[\]]', '', (title or 'Sheet1'))[:31] or 'Sheet1'
        base, k = name, 2
        while name in used:
            name = ('%s_%d' % (base[:28], k))
            k += 1
        used.add(name)
        ws = wb.create_sheet(name)

        table = next((b for b in body if b['type'] == 'table'), None)
        if table:
            for row in table['rows']:
                vals = []
                for c in row:
                    v = c.strip()
                    if re.fullmatch(r'-?\d+(\.\d+)?', v):
                        vals.append(float(v) if '.' in v else int(v))
                    else:
                        vals.append(v)
                ws.append(vals)
            for c in ws[1]:
                c.font = Font(bold=True, color='FFFFFF')
                c.fill = PatternFill('solid', fgColor='1F3864')
                c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            ws.freeze_panes = 'A2'
        else:
            items = []
            for b in body:
                if b['type'] in ('ul', 'ol'):
                    items.extend(b['items'])
                elif b['type'] in ('p', 'quote'):
                    items.append(b['text'])
            if not items:
                items = ['（本节无内容）']
            ws.append(['内容'])
            ws['A1'].font = Font(bold=True)
            for it in items:
                ws.append([it])

        # 列宽自适应（按显示宽度估算，中文按 2）
        for col in ws.columns:
            width = 8
            for cell in col:
                s = '' if cell.value is None else str(cell.value)
                w = sum(2 if ord(ch) > 127 else 1 for ch in s)
                width = max(width, min(w + 2, 60))
            ws.column_dimensions[get_column_letter(col[0].column)].width = width

    if not wb.sheetnames:
        wb.create_sheet('Sheet1')
    wb.save(out)
    return out


def build_pptx(blocks, out, subtitle=''):
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    W, H = prs.slide_width, prs.slide_height

    title = ''
    for b in blocks:
        if b['type'] == 'h1':
            title = b['text']
            break

    # 封面
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = title or '（未命名）'
    s.placeholders[1].text = subtitle or ''

    def add_bullets(heading, items):
        chunk, idx = [], 0
        for it in items:
            chunk.append(it)
            if len(chunk) == 6:
                _slide(heading if idx == 0 else heading + '（续）', chunk)
                chunk, idx = [], idx + 1
        if chunk or idx == 0:
            _slide(heading if idx == 0 else heading + '（续）', chunk or ['（无要点）'])

    def _slide(heading, items):
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        sl.shapes.title.text = heading
        body = sl.placeholders[1].text_frame
        body.text = items[0]
        for it in items[1:]:
            p = body.add_paragraph()
            p.text = it
            p.level = 0
        for p in body.paragraphs:
            for r in p.runs:
                r.font.size = Pt(18)

    def add_table(heading, rows):
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = heading
        r, c = len(rows), len(rows[0])
        top = Inches(1.7)
        height = min(Inches(5.0), Inches(0.4) * r)
        shape = sl.shapes.add_table(r, c, Inches(0.6), top, W - Inches(1.2), height)
        tb = shape.table
        for ri, row in enumerate(rows):
            for ci, cell in enumerate(row):
                tb.cell(ri, ci).text = str(cell)
                for p in tb.cell(ri, ci).text_frame.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(12)
                        run.font.bold = (ri == 0)

    for heading, body in mdparse.split_sections(blocks):
        items, tables = [], []
        for b in body:
            if b['type'] in ('ul', 'ol'):
                items.extend(b['items'])
            elif b['type'] in ('p', 'quote'):
                items.append(b['text'])
            elif b['type'] == 'table':
                tables.append(b['rows'])
        if heading is None:
            if items:
                add_bullets(title or '正文', items)
        else:
            if items:
                add_bullets(heading, items)
            for rows in tables:
                add_table(heading + '（表格）', rows)

    prs.save(out)
    return out


def main():
    ap = argparse.ArgumentParser(description='Markdown 交付稿 → docx / xlsx / pptx')
    ap.add_argument('src')
    ap.add_argument('--to', required=True, choices=['docx', 'xlsx', 'pptx'])
    ap.add_argument('-o', '--out')
    ap.add_argument('--cover', action='store_true', help='docx 加封面页')
    ap.add_argument('--toc', action='store_true', help='docx 加目录占位（Word 里 F9 更新）')
    ap.add_argument('--subtitle', default='', help='pptx 封面副标题')
    a = ap.parse_args()

    if not os.path.exists(a.src):
        sys.exit('找不到源文件：%s' % a.src)
    text = open(a.src, encoding='utf-8').read()
    blocks = mdparse.parse(text)
    if not blocks:
        sys.exit('源文件没有可识别内容')

    out = a.out or (os.path.splitext(a.src)[0] + '.' + a.to)
    if a.to == 'docx':
        build_docx(blocks, out, cover=a.cover, toc=a.toc)
    elif a.to == 'xlsx':
        build_xlsx(blocks, out)
    else:
        build_pptx(blocks, out, subtitle=a.subtitle)

    print('已生成：%s  (%d 字节)' % (out, os.path.getsize(out)))


if __name__ == '__main__':
    main()
