# -*- coding: utf-8 -*-
"""阶段门门禁：把 G0–G6 从"文字建议"变成"退出码判定"。

用法：
  python gate.py 项目目录                    # 检查全部阶段门（默认按 L3）
  python gate.py 项目目录 --level L2          # 按级别只查必要的门
  python gate.py 项目目录 --gate G1           # 只查某一个门
  python gate.py 项目目录 --init              # 生成 G0–G6 骨架文件
  python gate.py 项目目录 --init --level L1    # 只生成该级别要过的门（L1 只有 G0、G5）
  python gate.py 项目目录 --archive           # 通过后归档到 Codex 知识库
  python gate.py 项目目录 --archive --kb 知识库路径

v7（工厂化）：
  python gate.py 项目目录 --batch 20261101-OA01-v1 --level L2   # 登记批次号
  python gate.py 项目目录 --status                              # 看当前在制品状态
  python gate.py 项目目录 --set-status SELF                     # 推进状态（受状态机约束）
  python gate.py 项目目录 --set-status REWORK --defect D-DATA --rework-op OP-07 --at "OP-07 汇总行"
  python gate.py 项目目录 --defect D-PLACE --at "OP-09 文件名" --note "占位符未清"

退出码：0 = 全部 PASS；1 = 有 FAIL。

说明：本脚本判定"字段是否齐全、有无占位符残留"，外加几条内容线索
（证据有没有落表、成本/预算里有没有具体数字、决策有没有写理由）。
它不判定内容是否正确——那是人工判据，见 03_质量门与验收速查卡.md。
"""
import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime

PLACEHOLDERS = ['【', '】', 'TODO', '待补充', 'XXX', '_待填_']

# 阶段门定义：(编号, 文件名前缀, 标题, 必填字段列表, 最低字数)
GATES = [
    ('G0', 'G0_想法卡', '入口：想法是否说清',
     ['服务对象', '要解决的问题', '预期成果', '约束', '负责人'], 200),
    ('G1', 'G1_证据包', '需求：有没有真实需求',
     ['关键假设', '证据来源', '置信度', '仍缺什么'], 300),
    ('G2', 'G2_方案', '方案：做什么最合适',
     ['最小可行版本', '非目标', '方案取舍', '成功指标'], 300),
    ('G3', 'G3_可行性', '可行性：能不能做、代价多大',
     ['技术可行性', '成本', '合规与法务', '风险与降级'], 300),
    ('G4', 'G4_试点包', '试点：小规模能否成立',
     ['试点对象', '周期', '成功阈值', '停止条件', '预算上限'], 300),
    ('G5', 'G5_上线决策', '上线：是否值得扩大',
     ['决策结论', '风险控制'], 200),
    ('G6', 'G6_复盘卡', '复盘：是否形成资产',
     ['实际结果', '成本差异', '可复用项'], 200),
]

# 分级要求跑哪些门；L1 只走入口与上线决策，L2 走 G0–G3 加 G5，L3 全跑
LEVEL_GATES = {
    'L1': ['G0', 'G5'],
    'L2': ['G0', 'G1', 'G2', 'G3', 'G5'],
    'L3': ['G0', 'G1', 'G2', 'G3', 'G4', 'G5', 'G6'],
}

DECISIONS = ['继续', '调整', '暂停', '终止']

# v7：在制品状态机（谁能走到谁）
STATES = ['WIP', 'SELF', 'BLIND', 'GATE', 'RELEASED', 'REWORK', 'SCRAP']
ALLOWED = {
    '': {'WIP', 'SCRAP'},
    'WIP': {'SELF', 'REWORK', 'SCRAP'},
    'SELF': {'BLIND', 'REWORK', 'SCRAP'},
    'BLIND': {'GATE', 'REWORK', 'SCRAP'},
    'GATE': {'RELEASED', 'REWORK', 'SCRAP'},
    'REWORK': {'GATE', 'SCRAP'},
    'RELEASED': {'REWORK', 'SCRAP'},
    'SCRAP': set(),
}
STATE_NAMES = {
    'WIP': '在制', 'SELF': '自检', 'BLIND': '互检', 'GATE': '专检',
    'RELEASED': '放行', 'REWORK': '返修', 'SCRAP': '终止/报废',
}
# v7：固定缺陷代码，禁止自创同义词
DEFECTS = {
    'D-FACT': '事实错误/编造',
    'D-EVID': '证据缺失/不可定位',
    'D-LOGIC': '逻辑断裂/矛盾',
    'D-ALIGN': '未对齐验收标准',
    'D-EXPR': '空话套话/夸大',
    'D-FORMAT': '格式/命名/字段不符',
    'D-DATA': '数字口径错/加总不平',
    'D-PLACE': '占位符残留',
    'D-BOUND': '越界（对外发送/越权动作）',
}

TEMPLATES = {
    'G0_想法卡': """# G0 想法卡

## 服务对象
_待填_（提示：谁用，越具体越好）

## 要解决的问题
_待填_（提示：一句话，不要写方案）

## 预期成果
_待填_（提示：文件 / 产品 / 服务 / 流程 / 决策）

## 约束
_待填_（提示：时间、预算、工具、人员、合规、格式）

## 负责人
_待填_（提示：谁决策、谁执行）

## 不做什么
_待填_（提示：明确排除的范围）
""",
    'G1_证据包': """# G1 证据包

## 关键假设
_待填_（提示：不超过 5 条，按"最可能导致失败"排序）

## 证据来源
_待填_（提示：逐行填写下方表格，每行一条真实证据）

| 问题 | 来源 | 样本/范围 | 结论 | 置信度 |
|---|---|---|---|---|
|  |  |  |  |  |

## 置信度
_待填_（提示：哪些是硬证据，哪些只是推断）

## 仍缺什么
_待填_（提示：补证据清单；没有就写"无"）
""",
    'G2_方案': """# G2 方案

## 最小可行版本
_待填_（提示：MVP 做到什么程度算成立）

## 非目标
_待填_（提示：这次明确不做的）

## 方案取舍
_待填_（提示：至少 2 个方案，各自优劣与选择理由）

## 成功指标
_待填_（提示：可量化，能被 G4 试点验证）
""",
    'G3_可行性': """# G3 可行性

## 技术可行性
_待填_（提示：已验证 / 可推断 / 待实验，分别说明）

## 成本
_待填_（提示：人工、软件、模型/API、算力、返工、机会成本）

## 合规与法务
_待填_（提示：版权、隐私、合同、行业规则；无依据不下结论）

## 风险与降级
_待填_（提示：主要风险、触发条件、降级方案）
""",
    'G4_试点包': """# G4 试点包

## 试点对象
_待填_（提示：样本是谁、多少量）

## 周期
_待填_（提示：起止时间）

## 成功阈值
_待填_（提示：达到什么算通过）

## 停止条件
_待填_（提示：出现什么立即停）

## 预算上限
_待填_（提示：超出即回到 G3 重新决策）
""",
    'G5_上线决策': """# G5 上线决策

## 决策结论
_待填_（提示：继续 / 调整 / 暂停 / 终止，四选一并写理由）

## 风险控制
_待填_（提示：放大规模后如何控制主要风险）
""",
    'G6_复盘卡': """# G6 复盘卡

## 实际结果
_待填_（提示：对照 G2 成功指标，逐条给结论）

## 成本差异
_待填_（提示：预算 vs 实际，差在哪）

## 可复用项
_待填_（提示：哪些模板、结论、素材可以留给下一个项目）
""",
}


def _read(path):
    try:
        # utf-8-sig 兼容带 BOM 的文件（Windows 记事本/PowerShell 常见），普通 utf-8 也能读
        with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def _write(path, text):
    """原子写：先写 .tmp 再替换，避免中途失败把状态文件写坏。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)


def _append_event(project, event, **fields):
    """追加一行 JSONL 事件，供 --timeline 与外部工具读取；不破坏原有 Markdown。"""
    path = _paths(project)['events']
    os.makedirs(os.path.dirname(path), exist_ok=True)
    row = {'ts': _now(), 'event': event}
    row.update({k: v for k, v in fields.items() if v})
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


def _level_of(project):
    m = re.search(r'(?m)^\s*[-*]?\s*任务级别[:：]\s*(L[123])', _read(_paths(project)['info']))
    return m.group(1) if m else 'L2'


def _blind_ok(project):
    """进入 BLIND 前的硬前置：必须有独立上下文盲检记录，同会话换角色不算。"""
    text = _read(_paths(project)['blind'])
    if not text.strip():
        return False, '未找到 00_任务说明/互检记录.md；互检必须新会话盲检（见 18_盲检与红队提示词_v8.md）'
    m = re.search(r'(?m)^\s*[-*]?\s*独立上下文[:：]\s*(是|否)', text)
    if not m or m.group(1) != '是':
        return False, '互检记录须写“独立上下文：是”（同会话换角色不算互检）'
    if not re.search(r'(?m)^\s*[-*]?\s*(复核人(?:/会话)?|复核会话|会话)[:：]\s*\S', text):
        return False, '互检记录缺少“复核人/会话”'
    got = set(re.findall(r'(?m)^\s*[-*]?\s*结论[:：]\s*(PASS|CONCERNS|FAIL)', text))
    if len(got) != 1:
        return False, '互检结论须 PASS/CONCERNS/FAIL 三选一（当前：%s）' % ('/'.join(sorted(got)) or '未识别')
    if not re.search(r'(?m)^\s*[-*]?\s*发现项[:：]\s*\S', text):
        return False, '互检记录缺少“发现项”（无发现写“无”）'
    return True, '独立盲检已记录：%s' % list(got)[0]


def _find(project, prefix):
    """按前缀找阶段门文件，允许 G0_想法卡.md 或 00_想法卡.md 这类写法。"""
    for pat in (prefix + '.md', prefix.replace('G', '') + '*.md', prefix[:2] + '*.md'):
        hits = glob.glob(os.path.join(project, pat))
        if hits:
            return sorted(hits)[0]
    return None


def _has_field(text, label):
    """字段存在性：支持 '## 字段'、'- 字段：'、'字段：' 三种写法。"""
    esc = re.escape(label)
    pats = [
        r'(?m)^#{1,6}\s*' + esc,
        r'(?m)^\s*[-*]\s*' + esc + r'\s*[：:]',
        r'(?m)^\s*' + esc + r'\s*[：:]',
    ]
    return any(re.search(p, text) for p in pats)


def _field_body(text, label):
    """取某字段名之后、下一个标题之前的正文，用于做单字段的精确判定。"""
    esc = re.escape(label)
    m = re.search(r'(?m)^#{1,6}\s*' + esc + r'\s*\n(.*?)(?=\n#{1,6}\s|\Z)', text, re.S)
    if m:
        return m.group(1).strip()
    m = re.search(r'(?m)^\s*[-*]?\s*' + esc + r'\s*[：:]\s*(.*)$', text)
    return m.group(1).strip() if m else ''


def _body_chars(text):
    """去掉标题与空行后的有效字数，避免靠标题堆字数。"""
    lines = [l.strip() for l in text.splitlines()]
    body = [l for l in lines if l and not l.startswith('#')]
    return sum(len(l) for l in body)


def _filled_rows(body):
    """数表格里真正填了内容的行（去掉表头行、分隔行和全空行）。"""
    rows = []
    for l in body.splitlines():
        s = l.strip()
        if not s.startswith('|') or re.fullmatch(r'\|[\s\-:|]*\|', s):
            continue
        cells = [c.strip() for c in s.strip('|').split('|')]
        if cells and ('问题' in cells[0] or '来源' in cells[0]):
            continue  # 表头
        rows.append(cells)
    return [r for r in rows if any(c for c in r)]


def check_gate(project, gate):
    gid, prefix, title, fields, min_chars = gate
    path = _find(project, prefix)
    results = []
    if not path:
        results.append(('文件存在', False, '未找到 %s.md（可先跑 --init）' % prefix))
        return gid, title, results
    text = _read(path)
    results.append(('文件存在', True, os.path.basename(path)))

    chars = _body_chars(text)
    results.append(('有效字数 ≥ %d' % min_chars, chars >= min_chars, '实际 %d' % chars))

    for f in fields:
        results.append(('字段：%s' % f, _has_field(text, f), ''))

    hits = sorted({p for p in PLACEHOLDERS if p in text})
    results.append(('无占位符残留', not hits, '发现：%s' % ','.join(hits) if hits else '0 处'))

    # 下面几项是"内容有没有落到具体东西"的启发式检查，不能判定内容对不对
    if gid == 'G1':
        body = _field_body(text, '证据来源')
        rows = _filled_rows(body)
        bullets = [l for l in body.splitlines()
                   if l.strip().startswith(('-', '*')) and len(l.strip()) >= 10]
        results.append(('证据已落表或成条', len(rows) >= 1 or len(bullets) >= 2,
                        '表格数据行 %d，证据条目 %d' % (len(rows), len(bullets))))

    if gid in ('G3', 'G4'):
        label = '成本' if gid == 'G3' else '预算上限'
        body = ' '.join(_field_body(text, label).split())
        results.append(('%s含具体数字' % label, bool(re.search(r'\d', body)),
                        body[:40] if body else '空'))

    if gid == 'G5':
        # 只认“决策结论”字段正文里的选择，避免模板提示语列出了四个选项导致误判 PASS
        body = _field_body(text, '决策结论')
        got = [d for d in DECISIONS if d in body]
        ok = len(got) == 1
        detail = '识别到：%s' % '/'.join(got) if got else '未识别'
        if len(got) > 1:
            detail += '（须四选一，不能并列）'
        results.append(('决策为四选一', ok, detail))

        rest = re.sub(r'（提示[^）]*）', '', body)
        for d in DECISIONS:
            rest = rest.replace(d, '')
        rest = ' '.join(rest.replace('_待填_', '').split())
        results.append(('决策附理由', len(rest) >= 20, '理由 %d 字' % len(rest)))

    return gid, title, results


def run_init(project, level='L3'):
    os.makedirs(project, exist_ok=True)
    wanted = LEVEL_GATES[level]
    created = []
    for name, body in TEMPLATES.items():
        if name[:2] not in wanted:
            continue  # 只生成本级别真正要过的门，避免多填用不上的文件
        p = os.path.join(project, name + '.md')
        if not os.path.exists(p):
            _write(p, body)
            created.append(name + '.md')
    print('已生成 %d 个骨架文件（%s）：%s' % (len(created), level, ', '.join(created) if created else '无（都已存在）'))
    print('填好后运行：python gate.py "%s" --level %s' % (project, level))
    return 0


def _update_index(index_path, name, level, updated, rel_link):
    """按知识库既有规则，把项目登记到 02-Projects/项目索引.md 的表格里。"""
    text = _read(index_path)
    if not text:
        return '索引文件不存在，未登记'
    if re.search(r'(?m)^\|\s*' + re.escape(name) + r'\s*\|', text):
        return '索引里已有本项目，未重复登记'
    lines = text.splitlines()
    head = None
    for i, l in enumerate(lines):
        s = l.strip()
        if s.startswith('|') and '项目' in s and '状态' in s:
            head = i
            break
    if head is None:
        return '索引里找不到项目表格，未登记'
    end = head
    while end + 1 < len(lines) and lines[end + 1].strip().startswith('|'):
        end += 1
    row = '| %s | %s 阶段门通过 | `%s` | %s | 由 gate.py --archive 自动登记 |' % (
        name, level, rel_link, updated)
    lines.insert(end + 1, row)
    with open(index_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return '已登记到项目索引'


def archive(project, kb, level):
    """把项目按知识库既有规则落成项目页，并登记到 02-Projects/项目索引.md。"""
    proj_dir = os.path.join(kb, '02-Projects')
    if not os.path.isdir(proj_dir):
        print('FAIL  知识库路径不可用：%s' % proj_dir)
        return 1

    name = os.path.basename(os.path.abspath(project))
    today = datetime.now().strftime('%Y-%m-%d')
    g0 = _read(_find(project, 'G0_想法卡') or '')
    g2 = _read(_find(project, 'G2_方案') or '')
    g5 = _read(_find(project, 'G5_上线决策') or '')
    g6 = _read(_find(project, 'G6_复盘卡') or '')

    def grab(text, label):
        return ' '.join(_field_body(text, label).split()) or '未填'

    page = [
        '---',
        'type: project',
        'status: active',
        'scope: shared',
        'updated: %s' % today,
        'source: agent',
        'confidence: confirmed',
        '---',
        '',
        '# %s' % name,
        '',
        '## 目标',
        '',
        '- 服务对象：%s' % grab(g0, '服务对象'),
        '- 要解决的问题：%s' % grab(g0, '要解决的问题'),
        '- 预期成果：%s' % grab(g0, '预期成果'),
        '',
        '## 当前状态',
        '',
        '- 分级：%s；阶段门：%s 全部通过 gate.py 脚本判定（%s）' % (level, '、'.join(LEVEL_GATES[level]), today),
        '- 决策结论：%s' % grab(g5, '决策结论'),
        '',
        '## 约束与边界',
        '',
        '- %s' % grab(g0, '约束'),
        '- 本技能包只读，成果只落成果目录。',
        '',
        '## 关键决策',
        '',
        '- 最小可行版本：%s' % grab(g2, '最小可行版本'),
        '- 非目标：%s' % grab(g2, '非目标'),
        '- 风险控制：%s' % grab(g5, '风险控制'),
        '',
        '## 待办与下一步',
        '',
        '- 实际结果：%s' % grab(g6, '实际结果'),
        '- 成本差异：%s' % grab(g6, '成本差异'),
        '',
        '## 相关路径与链接',
        '',
        '- 成果目录：%s' % os.path.abspath(project),
        '- 可复用项：%s' % grab(g6, '可复用项'),
    ]

    page_path = os.path.join(proj_dir, name + '.md')
    if os.path.exists(page_path):
        print('项目页已存在，未覆盖：%s' % page_path)
    else:
        with open(page_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(page) + '\n')
        print('已生成项目页：%s' % page_path)

    msg = _update_index(os.path.join(proj_dir, '项目索引.md'), name, level, today, name + '.md')
    print(msg)
    return 0


def _paths(project):
    p = os.path.abspath(project)
    return {
        'info': os.path.join(p, '00_任务说明', '批次信息.md'),
        'state': os.path.join(p, '00_任务说明', '在制品状态.md'),
        'release': os.path.join(p, '00_任务说明', '放行单.md'),
        'blind': os.path.join(p, '00_任务说明', '互检记录.md'),
        'accept': os.path.join(p, '00_任务说明', '验收用例.md'),
        'defect': os.path.join(p, '99_日志与版本', '不良记录.md'),
        'events': os.path.join(p, '99_日志与版本', 'events.jsonl'),
    }


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M')


def set_batch(project, batch, level, name=''):
    """登记批次号；已存在不同批次时拒绝覆盖。"""
    level = level or 'L3'  # --level 省略时的兜底（与历史默认一致）
    info = _paths(project)['info']
    os.makedirs(os.path.dirname(info), exist_ok=True)
    old = _read(info)
    m = re.search(r'(?m)^\s*[-*]?\s*批次号[:：]\s*([^\s|]+)', old)
    if m and m.group(1) != batch:
        print('FAIL  目录里已有批次号 %s，未覆盖；确需换批请人工确认后编辑。' % m.group(1))
        return 1
    if not old:
        lines = ['# 批次信息', '',
                 '- 批次号：%s' % batch,
                 '- 任务级别：%s' % level,
                 '- 任务名称：%s' % (name or os.path.basename(os.path.abspath(project))),
                 '- 建立时间：%s' % _now(),
                 '- 成果目录：%s' % os.path.abspath(project), '']
        _write(info, '\n'.join(lines))
    _append_event(project, 'BATCH', batch=batch, level=level)
    print('PASS  批次号 %s（%s）已登记：%s' % (batch, level, info))
    return 0


def _batch_of(project):
    text = _read(_paths(project)['info'])
    m = re.search(r'(?m)^\s*[-*]?\s*批次号[:：]\s*([^\s|]+)', text)
    return m.group(1) if m else ''


def _detect_level(project):
    """从批次信息读任务级别；读不到返回 L3（与历史默认一致）。

    v10 修复：原先 --level 默认 L3，L2 批次跑 --archive 会被强查 G4/G6，
    与 LEVEL_GATES 的 L2 定义（G0-G3+G5）矛盾，导致 L2 被迫填用不上的卡。
    """
    text = _read(_paths(project)['info'])
    m = re.search(r'(?m)^\s*[-*]?\s*任务级别[:：]\s*(L[123])', text)
    return m.group(1) if m else 'L3'


def _current_state(project):
    text = _read(_paths(project)['state'])
    m = re.search(r'(?m)^\s*[-*]?\s*当前状态[:：]\s*([A-Z]+)', text)
    return m.group(1) if m else ''


def show_status(project):
    state = _current_state(project)
    batch = _batch_of(project) or '未登记'
    text = _read(_paths(project)['state'])
    print('批次号：%s' % batch)
    print('当前状态：%s（%s）' % (state or '未开始', STATE_NAMES.get(state, '尚未推进')))
    history = [l.strip() for l in text.splitlines() if re.match(r'^-\s*20\d{2}-', l.strip())]
    if history:
        print('\n最近流水：')
        for l in history[-5:]:
            print('  ' + l)
    return 0


def _release_ok(project):
    """放行前置：放行单必须有三态裁定且非 FAIL，理由 ≥20 字。"""
    text = _read(_paths(project)['release'])
    if not text:
        return False, '未找到 00_任务说明/放行单.md，不能进入 RELEASED'
    m = re.search(r'(?m)^\s*[-*]?\s*三态裁定[:：]\s*(.*)$', text)
    if not m:
        return False, '放行单缺少"三态裁定"行'
    got = [d for d in ('PASS', 'CONCERNS', 'FAIL') if d in m.group(1)]
    if len(got) != 1:
        return False, '三态裁定须 PASS/CONCERNS/FAIL 三选一，当前：%s' % ('/'.join(got) or '未识别')
    if got[0] == 'FAIL':
        return False, '裁定为 FAIL，不能放行'
    r = re.search(r'(?m)^\s*[-*]?\s*裁定理由[:：]\s*(.*)$', text)
    body = r.group(1) if r else ''
    body = ' '.join(re.sub(r'（提示[^）]*）', '', body).split())
    if len(body) < 20:
        return False, '裁定理由不足 20 字（当前 %d 字）' % len(body)
    return True, '%s ｜ 理由 %d 字' % (got[0], len(body))


def set_state(project, target, defect='', rework_op='', note=''):
    """按状态机推进；证据不足时拒绝，而不是让执行者自说自话。"""
    target = target.upper()
    if target not in STATES:
        print('FAIL  未知状态：%s（可用：%s）' % (target, '/'.join(STATES)))
        return 1
    defect = (defect or '').upper()
    if defect and defect not in DEFECTS:
        print('FAIL  缺陷代码不合法：%s（见 14_缺陷代码与良率台账_v7.md）' % defect)
        return 1
    if target == 'REWORK' and (not defect or not rework_op):
        print('FAIL  进入 REWORK 必须带 --defect 与 --rework-op（返修范围要能定位）')
        return 1
    if target == 'RELEASED':
        ok, msg = _release_ok(project)
        if not ok:
            print('FAIL  %s' % msg)
            return 1
        print('PASS  放行前置检查：%s' % msg)
    if target == 'BLIND':
        ok, msg = _blind_ok(project)
        if not ok:
            print('FAIL  %s' % msg)
            return 1
        print('PASS  互检前置检查：%s' % msg)

    state_path = _paths(project)['state']
    text = _read(state_path)
    cur = _current_state(project)
    if target not in ALLOWED.get(cur, set()):
        print('FAIL  状态机不允许 %s → %s（合法下一步：%s）'
              % (cur or '未开始', target, '/'.join(sorted(ALLOWED.get(cur, set()))) or '无'))
        return 1

    history = [l.strip() for l in text.splitlines() if re.match(r'^-\s*20\d{2}-', l.strip())]
    extra = []
    if defect:
        extra.append(defect)
    if rework_op:
        extra.append('回到 ' + rework_op)
    if note:
        extra.append(note)
    suffix = '（' + '；'.join(extra) + '）' if extra else ''
    history.append('- %s  %s → %s（%s）%s' % (_now(), cur or '未开始', target, STATE_NAMES[target], suffix))

    lines = ['# 在制品状态', '',
             '- 当前状态：%s（%s）' % (target, STATE_NAMES[target]),
             '- 更新时间：%s' % _now(),
             '- 批次号：%s' % (_batch_of(project) or '未登记'), '',
             '## 状态流水', ''] + history + ['']
    _write(state_path, '\n'.join(lines))
    _append_event(project, 'STATE', batch=_batch_of(project), **{'from': cur or '', 'to': target,
                                                                 'defect': defect, 'rework_op': rework_op,
                                                                 'note': note})
    print('PASS  %s → %s（%s）' % (cur or '未开始', target, STATE_NAMES[target]))
    return 0


def record_defect(project, code, where, note=''):
    """把一次失败记成可统计的不良记录；没有定位的不收。"""
    code = (code or '').upper()
    if code not in DEFECTS:
        print('FAIL  缺陷代码不合法：%s（可用：%s）' % (code, '/'.join(DEFECTS)))
        return 1
    if not where.strip():
        print('FAIL  缺少定位（--at），如 "OP-07 汇总行"，否则不算缺陷记录')
        return 1
    path = _paths(project)['defect']
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        _write(path, '# 不良记录\n\n| 时间 | 代码 | 名称 | 批次 | 定位 | 备注 |\n|---|---|---|---|---|---|\n')
    row = '| %s | %s | %s | %s | %s | %s |\n' % (
        _now(), code, DEFECTS[code], _batch_of(project) or '-', where.strip(), note.strip() or '-')
    with open(path, 'a', encoding='utf-8') as f:
        f.write(row)
    _append_event(project, 'DEFECT', batch=_batch_of(project), defect=code, at=where.strip(), note=note)
    print('PASS  已记录不良：%s（%s）｜%s' % (code, DEFECTS[code], where.strip()))
    return 0


def _missing_gates(project, level):
    return [g[1] for g in GATES if g[0] in LEVEL_GATES[level] and not _find(project, g[1])]


def next_action(project):
    """按当前状态给唯一建议动作；只读事实，不替执行者判断内容。"""
    batch = _batch_of(project)
    state = _current_state(project)
    level = _level_of(project)
    print('批次号：%s ｜ 级别：%s ｜ 当前状态：%s（%s）'
          % (batch or '未登记', level, state or '未开始', STATE_NAMES.get(state, '尚未推进')))
    if level in ('L2', 'L3') and state in ('', 'WIP'):
        print('开工提醒：先检索经验库 → python lessons_ledger.py search --root "%s" --query 任务关键词'
              % os.path.dirname(os.path.abspath(project)))
    missing = _missing_gates(project, level)
    if missing:
        print('缺阶段门文件：%s' % '、'.join(missing))
        print('  下一步：python gate.py "%s" --init --level %s' % (os.path.abspath(project), level))
        return 0
    if not batch:
        print('下一步：python gate.py "%s" --batch YYYYMMDD-任务ID-v1 --level %s'
              % (os.path.abspath(project), level))
        return 0
    if not state:
        print('下一步：python gate.py "%s" --set-status WIP' % os.path.abspath(project))
        return 0
    steps = {
        'WIP': '填自检表（九维逐条 + 断言实际值），再 --set-status SELF',
        'SELF': '新会话盲检（18 号提示词），写 00_任务说明/互检记录.md（独立上下文：是），再 --set-status BLIND',
        'BLIND': '跑 check_deliverable.py --strict 与 gate.py --level；补齐 00_任务说明/验收用例.md，再 --set-status GATE',
        'GATE': '写放行单（三态裁定 + 理由≥20字），跑 check_acceptance.py --release，再 --set-status RELEASED',
        'RELEASED': 'quality_ledger.py add 记账 → cost_ledger.py add 记成本 → trace_seal.py 出封条 → lessons_ledger.py add 复盘回灌 → dashboard.py 出看板 → 归档',
        'REWORK': '按缺陷码只改缺口，回到对应工序；同一缺陷最多 2 轮，第 3 次改工序或终止',
        'SCRAP': '终止并记录原因；需要重启时新开批次，不在旧批次上硬改',
    }
    print('下一步：%s' % steps.get(state, '检查状态文件是否损坏'))
    if not os.path.exists(_paths(project)['accept']):
        print('  提醒：缺 00_任务说明/验收用例.md（模板见 19_任务规格与验收用例_v8.md）')
    return 0


def show_timeline(project, limit=20):
    path = _paths(project)['events']
    if not os.path.exists(path):
        print('未找到事件日志：%s（先跑 --batch 或 --set-status 生成）' % path)
        return 1
    rows = []
    for line in _read(path).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    print('== 事件时间线（最近 %d 条，共 %d 条）==' % (min(limit, len(rows)), len(rows)))
    for r in rows[-limit:]:
        bits = [r.get('ts', ''), r.get('event', '')]
        if r.get('from') or r.get('to'):
            bits.append('%s→%s' % (r.get('from') or '未开始', r.get('to') or ''))
        for k in ('batch', 'defect', 'at', 'rework_op', 'note'):
            if r.get(k):
                bits.append('%s=%s' % (k, r[k]))
        print('  ' + ' ｜ '.join(bits))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('project', help='项目成果目录')
    ap.add_argument('--level', default=None, choices=['L1', 'L2', 'L3'],
                    help='检查级别；省略时自动读批次信息的任务级别，读不到才按 L3')
    ap.add_argument('--gate', default='', help='只查指定门，如 G1')
    ap.add_argument('--init', action='store_true', help='生成阶段门骨架文件')
    ap.add_argument('--archive', action='store_true', help='通过后归档到知识库')
    ap.add_argument('--kb', default=r'D:\UserFiles\Desktop\Codex知识库', help='知识库根路径')
    ap.add_argument('--batch', default='', help='登记批次号，如 20261101-OA01-v1')
    ap.add_argument('--name', default='', help='任务名称（配合 --batch）')
    ap.add_argument('--status', action='store_true', help='查看在制品状态')
    ap.add_argument('--set-status', default='', help='推进状态：WIP/SELF/BLIND/GATE/RELEASED/REWORK/SCRAP')
    ap.add_argument('--defect', default='', help='缺陷代码，如 D-DATA；单独使用即记录不良')
    ap.add_argument('--at', default='', help='缺陷定位，如 "OP-07 汇总行"')
    ap.add_argument('--note', default='', help='备注')
    ap.add_argument('--rework-op', default='', help='返修回退工序，如 OP-07')
    ap.add_argument('--next', action='store_true', help='按当前状态给出唯一建议动作')
    ap.add_argument('--timeline', action='store_true', help='查看 JSONL 事件时间线')
    ap.add_argument('--limit', type=int, default=20, help='时间线显示条数')
    a = ap.parse_args()

    if a.next or a.timeline:
        if not os.path.isdir(a.project):
            print('FAIL  项目目录不存在：%s' % a.project)
            return 1
        return next_action(a.project) if a.next else show_timeline(a.project, a.limit)
    if a.batch:
        return set_batch(a.project, a.batch, a.level, a.name)
    if a.status:
        return show_status(a.project)
    if a.set_status:
        return set_state(a.project, a.set_status, a.defect, a.rework_op, a.note)
    if a.defect and not a.set_status:
        return record_defect(a.project, a.defect, a.at, a.note)

    if a.init:
        return run_init(a.project, a.level or 'L3')

    if not os.path.isdir(a.project):
        print('FAIL  项目目录不存在：%s' % a.project)
        return 1

    # v10 修复：--level 省略时自动读批次信息级别（原默认 L3 会把 L2 批次
    # 的 --archive 强查成七卡，与 LEVEL_GATES 的 L2 定义矛盾）
    if a.level is None:
        a.level = _detect_level(a.project)
        print('（级别自动探测：%s%s）' % (a.level, '，来自批次信息' if a.level else ''))

    wanted = [a.gate.upper()] if a.gate else LEVEL_GATES[a.level]
    total_bad = 0
    print('== %s ｜ 分级 %s ｜ 检查 %s ==' % (os.path.basename(os.path.abspath(a.project)), a.level, ','.join(wanted)))
    for gate in GATES:
        if gate[0] not in wanted:
            continue
        gid, title, results = check_gate(a.project, gate)
        print('\n[%s] %s' % (gid, title))
        for name, ok, detail in results:
            print('%s  %-22s %s' % ('PASS' if ok else 'FAIL', name, detail))
        total_bad += sum(1 for _, ok, _ in results if not ok)

    print('\n---- 合计：%d 项未通过' % total_bad)
    if total_bad:
        print('提示：本脚本查字段齐全、占位符残留和几条内容线索（证据落表、数字、决策理由）；'
              '内容本身对不对仍需人工判定。')
        return 1

    print('全部阶段门字段齐全。内容质量请对照 03_质量门与验收速查卡.md 人工复核。')
    if a.archive:
        return archive(a.project, a.kb, a.level)
    print('提示：过门后建议立即归档，任务才算结项 → python gate.py "%s" --level %s --archive'
          % (os.path.abspath(a.project), a.level))
    return 0


if __name__ == '__main__':
    sys.exit(main())
