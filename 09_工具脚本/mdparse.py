# -*- coding: utf-8 -*-
"""极简 Markdown 解析：只支持办公交付物用得到的子集。

支持：# ~ #### 标题、- / * 无序列表、1. 有序列表、| 表格 |、``` 代码块、> 引用、普通段落。
产出块结构：{'type': 'h1..h4' | 'p' | 'ul' | 'ol' | 'table' | 'code' | 'quote', ...}
"""
import re

_HEAD = re.compile(r'^(#{1,4})\s+(.*)$')
_UL = re.compile(r'^\s*[-*+]\s+')
_OL = re.compile(r'^\s*\d+[.)]\s+')
_SEP = re.compile(r'^:?-{2,}:?$')


def _cells(line):
    return [c.strip() for c in line.strip().strip('|').split('|')]


def parse(text):
    lines = text.splitlines()
    blocks = []
    i, n = 0, len(lines)
    while i < n:
        ln = lines[i].rstrip()
        if not ln.strip():
            i += 1
            continue

        # 代码块
        if ln.startswith('```'):
            i += 1
            buf = []
            while i < n and not lines[i].startswith('```'):
                buf.append(lines[i])
                i += 1
            i += 1
            blocks.append({'type': 'code', 'text': '\n'.join(buf)})
            continue

        # 标题
        m = _HEAD.match(ln)
        if m:
            blocks.append({'type': 'h%d' % len(m.group(1)), 'text': m.group(2).strip()})
            i += 1
            continue

        # 引用
        if ln.lstrip().startswith('>'):
            buf = []
            while i < n and lines[i].lstrip().startswith('>'):
                buf.append(lines[i].lstrip().lstrip('>').strip())
                i += 1
            blocks.append({'type': 'quote', 'text': ' '.join(buf)})
            continue

        # 无序列表
        if _UL.match(ln):
            items = []
            while i < n and _UL.match(lines[i]):
                items.append(_UL.sub('', lines[i]).strip())
                i += 1
            blocks.append({'type': 'ul', 'items': items})
            continue

        # 有序列表
        if _OL.match(ln):
            items = []
            while i < n and _OL.match(lines[i]):
                items.append(_OL.sub('', lines[i]).strip())
                i += 1
            blocks.append({'type': 'ol', 'items': items})
            continue

        # 表格
        if ln.strip().startswith('|'):
            rows = []
            while i < n and lines[i].strip().startswith('|'):
                cells = _cells(lines[i])
                if not all(_SEP.match(c or '-') for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [''] * (width - len(r)) for r in rows]
                blocks.append({'type': 'table', 'rows': rows})
            continue

        # 段落：吃到空行或下一个块标记
        buf = [ln.strip()]
        i += 1
        while i < n and lines[i].strip() and not (
            _HEAD.match(lines[i]) or _UL.match(lines[i]) or _OL.match(lines[i])
            or lines[i].strip().startswith('|') or lines[i].lstrip().startswith('>')
            or lines[i].startswith('```')
        ):
            buf.append(lines[i].strip())
            i += 1
        blocks.append({'type': 'p', 'text': ' '.join(buf)})
    return blocks


def split_sections(blocks):
    """按 h2 切成若干节：[(标题, [blocks]), ...]；h1 之前的块归到"前言"。"""
    sections = []
    cur_title, cur = None, []
    for b in blocks:
        if b['type'] == 'h2':
            if cur or cur_title is not None:
                sections.append((cur_title, cur))
            cur_title, cur = b['text'], []
        else:
            cur.append(b)
    if cur or cur_title is not None:
        sections.append((cur_title, cur))
    return sections


def plain(blocks):
    """把块压成纯文本，用于字数统计与占位符扫描。"""
    out = []
    for b in blocks:
        if b['type'] in ('h1', 'h2', 'h3', 'h4', 'p', 'quote', 'code'):
            out.append(b['text'])
        elif b['type'] in ('ul', 'ol'):
            out.extend(b['items'])
        elif b['type'] == 'table':
            for r in b['rows']:
                out.extend(r)
    return '\n'.join(out)
