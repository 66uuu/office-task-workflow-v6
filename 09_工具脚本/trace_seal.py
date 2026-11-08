# -*- coding: utf-8 -*-
"""交付封条：给每份交付物留下可复核的追溯信息。

用法：
  python trace_seal.py 项目目录
  python trace_seal.py 项目目录 --deliver 04_最终交付 --out 99_日志与版本/产物清单.md
  python trace_seal.py 项目目录 --print      # 只打印，不写文件

封条内容：批次号、版本、字数/页数、SHA256 前 16 位、输入快照、经过工序、三检结果、放行时间。
写入位置：按标记块替换，不破坏文件其他内容。

退出码：0 = 生成成功；1 = 缺少批次号 / 缺少交付物。
"""
import argparse
import hashlib
import os
import re
import sys
from datetime import datetime

START = '<!-- seal:start -->'
END = '<!-- seal:end -->'


def _read(path):
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def _sha16(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()[:16].upper()


def _chars(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.md', '.txt', '.csv'):
        return len(_read(path))
    return None


def _batch(project):
    text = _read(os.path.join(project, '00_任务说明', '批次信息.md'))
    m = re.search(r'(?m)^\s*[-*]?\s*批次号[:：]\s*([^\s|]+)', text)
    return m.group(1) if m else ''


def _states(project):
    text = _read(os.path.join(project, '00_任务说明', '在制品状态.md'))
    history = [l.strip() for l in text.splitlines() if re.match(r'^-\s*20\d{2}-', l.strip())]
    released = ''
    for line in history:
        if '→ RELEASED' in line:
            m = re.match(r'-\s*(20\d{2}-\d{2}-\d{2}\s+\d{2}:\d{2})', line)
            released = m.group(1) if m else line.split('→')[0].strip('- ').strip()
    checks = []
    for s, name in (('SELF', '自检'), ('BLIND', '互检'), ('GATE', '专检')):
        checks.append('%s%s' % (name, '✓' if any('→ ' + s in l for l in history) else '✗'))
    return history, released, ' '.join(checks)


def _inputs(project):
    d = os.path.join(project, '01_输入材料')
    rows = []
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                rows.append('| %s | %s | %.1f KB |' % (name, _sha16(p), os.path.getsize(p) / 1024.0))
    return rows


def build(project, deliver, out, print_only=False):
    batch = _batch(project)
    if not batch:
        print('FAIL  未找到批次号，先跑：python gate.py "%s" --batch 2026MMDD-任务ID-v1 --level L2' % project)
        return 1
    ddir = os.path.join(project, deliver)
    files = []
    if os.path.isdir(ddir):
        for root, _, names in os.walk(ddir):
            for n in names:
                p = os.path.join(root, n)
                if os.path.isfile(p):
                    files.append(p)
    if not files:
        print('FAIL  交付目录为空：%s（先把定稿放进 04_最终交付 再封条）' % ddir)
        return 1

    history, released, checks = _states(project)
    lines = [START, '', '## 交付封条（自动生成，勿手改）', '',
             '- 批次号：%s' % batch,
             '- 生成时间：%s' % datetime.now().strftime('%Y-%m-%d %H:%M'),
             '- 放行时间：%s' % (released or '未放行（状态未到 RELEASED）'),
             '- 三检结果：%s' % checks,
             '- 经过工序：%s' % ('；'.join(h.lstrip('- ').split('  ')[-1] for h in history) or '无流水'),
             '', '| 交付物 | 版本 | 字数 | 大小 | SHA256前16 |', '|---|---|---|---|---|']
    for p in files:
        rel = os.path.relpath(p, ddir).replace('\\', '/')
        m = re.search(r'_v(\d+)', rel)
        chars = _chars(p)
        lines.append('| %s | %s | %s | %.1f KB | %s |' % (
            rel, ('v' + m.group(1)) if m else '-',
            chars if chars is not None else '-',
            os.path.getsize(p) / 1024.0, _sha16(p)))
    inputs = _inputs(project)
    if inputs:
        lines += ['', '### 输入快照', '', '| 文件 | SHA256前16 | 大小 |', '|---|---|---|'] + inputs
    lines += ['', END, '']
    block = '\n'.join(lines)

    if print_only:
        print(block)
        return 0

    os.makedirs(os.path.dirname(out), exist_ok=True)
    old = _read(out)
    if START in old and END in old:
        old = re.sub(re.escape(START) + r'.*?' + re.escape(END), block.strip(), old, flags=re.S)
        content = old
    else:
        content = (old.rstrip() + '\n\n' + block) if old.strip() else '# 产物清单\n\n' + block
    with open(out, 'w', encoding='utf-8') as f:
        f.write(content)
    print('PASS  封条已写入：%s（%d 份交付物，批次 %s）' % (out, len(files), batch))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('project')
    ap.add_argument('--deliver', default='04_最终交付', help='交付物目录（相对项目目录）')
    ap.add_argument('--out', default='99_日志与版本/产物清单.md')
    ap.add_argument('--print', action='store_true', help='只打印，不写文件')
    a = ap.parse_args()
    project = os.path.abspath(a.project)
    if not os.path.isdir(project):
        print('FAIL  项目目录不存在：%s' % project)
        return 1
    out = os.path.join(project, a.out) if not os.path.isabs(a.out) else a.out
    return build(project, a.deliver, out, a.print)


if __name__ == '__main__':
    sys.exit(main())
