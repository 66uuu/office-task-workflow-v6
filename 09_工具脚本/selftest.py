# -*- coding: utf-8 -*-
"""工作流回归测试：把"改动工作流后还能不能跑"变成一条命令。

用法：
  python selftest.py                 # 跑全部用例，临时目录自动清理
  python selftest.py --keep          # 保留临时目录，便于排查
  python selftest.py --verbose       # 失败时打印完整输出

覆盖：
  宪法漂移、阶段门初始化、状态机跳级、盲检前置、放行前置、
  缺陷记录、良率台账、验收用例、封条、--next 建议、
  经验库、成本台账、看板、AQL 抽样记录、多格式提取。

退出码：0 = 全部 PASS；1 = 有 FAIL。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, '09_工具脚本')


def run(script, *args, cwd=None):
    cmd = [sys.executable, os.path.join(SCRIPTS, script)] + list(args)
    p = subprocess.run(cmd, cwd=cwd or ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def read(path):
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--verbose', action='store_true')
    a = ap.parse_args()

    results = []

    def ok(name, cond, detail=''):
        results.append((name, bool(cond), detail))

    def expect(name, script, args, code):
        got, out = run(script, *args)
        ok(name, got == code, '' if got == code else 'exit=%d（期望 %d）%s'
           % (got, code, out.strip()[-180:]))
        return out

    tmp = tempfile.mkdtemp(prefix='wfs_selftest_')
    proj = os.path.join(tmp, 'L1样例')
    empty = os.path.join(tmp, '空交付')
    os.makedirs(proj)
    os.makedirs(empty)

    # 1. 宪法与脚本/文档一致
    expect('宪法漂移校验', 'verify_workflow.py', ['--check'], 0)

    # 2. 阶段门初始化按级别裁剪
    expect('L1 初始化', 'gate.py', [proj, '--init', '--level', 'L1'], 0)
    ok('L1 只生成 G0/G5', os.path.exists(os.path.join(proj, 'G0_想法卡.md'))
       and os.path.exists(os.path.join(proj, 'G5_上线决策.md'))
       and not os.path.exists(os.path.join(proj, 'G1_证据包.md')), '')
    expect('空模板不得通过', 'gate.py', [proj, '--level', 'L1'], 1)

    # 3. 批次与起步状态
    expect('登记批次', 'gate.py', [proj, '--batch', '20261108-TEST-v1', '--level', 'L1'], 0)
    expect('重复批次拒绝', 'gate.py', [proj, '--batch', '20261108-TEST-v2', '--level', 'L1'], 1)
    expect('起步不得跳到 GATE', 'gate.py', [proj, '--set-status', 'GATE'], 1)
    expect('起步 WIP', 'gate.py', [proj, '--set-status', 'WIP'], 0)
    expect('WIP→SELF', 'gate.py', [proj, '--set-status', 'SELF'], 0)

    # 4. 互检强制独立上下文
    expect('无互检记录不得进 BLIND', 'gate.py', [proj, '--set-status', 'BLIND'], 1)
    write(os.path.join(proj, '00_任务说明', '互检记录.md'),
          '# 互检记录\n\n- 复核人/会话：新会话 #T-01\n- 独立上下文：是\n'
          '- 结论：CONCERNS\n- 发现项：无\n')
    expect('有独立互检可进 BLIND', 'gate.py', [proj, '--set-status', 'BLIND'], 0)
    expect('BLIND→GATE', 'gate.py', [proj, '--set-status', 'GATE'], 0)

    # 5. 放行前置
    expect('无放行单不得放行', 'gate.py', [proj, '--set-status', 'RELEASED'], 1)
    write(os.path.join(proj, '00_任务说明', '放行单.md'),
          '# 放行单\n\n- 三态裁定：PASS\n'
          '- 裁定理由：字段齐全、证据可定位、抽样已完成，风险已列明并接受。\n')
    expect('有放行单可放行', 'gate.py', [proj, '--set-status', 'RELEASED'], 0)

    # 6. 缺陷记录
    expect('非法缺陷码拒绝', 'gate.py', [proj, '--defect', 'D-XXX', '--at', 'OP-07'], 1)
    expect('缺陷无定位拒绝', 'gate.py', [proj, '--defect', 'D-DATA'], 1)
    expect('合法缺陷记录', 'gate.py', [proj, '--defect', 'D-DATA', '--at', 'OP-07 汇总行'], 0)
    ok('不良记录落表', 'D-DATA' in read(os.path.join(proj, '99_日志与版本', '不良记录.md')), '')

    # 7. 良率台账
    expect('台账记账', 'quality_ledger.py',
           ['add', '--dir', proj, '--batch', '20261108-TEST-v1', '--type', '回归',
            '--level', 'L1', '--rounds', '0', '--first'], 0)
    expect('台账不重复记账', 'quality_ledger.py',
           ['add', '--dir', proj, '--batch', '20261108-TEST-v1', '--type', '回归',
            '--level', 'L1'], 1)
    out = expect('台账汇总', 'quality_ledger.py', ['report', '--root', proj, '--json'], 0)
    try:
        data = json.loads(out[out.index('{'):out.rindex('}') + 1])
        summary = data['summary']
        ok('FPY=100%', summary.get('fpy_rate') == 1.0, json.dumps(summary, ensure_ascii=False))
        ok('任务数=1', summary.get('total') == 1, '')
    except (ValueError, KeyError):
        ok('FPY=100%', False, 'JSON 解析失败')

    # 8. 验收用例
    expect('无 AC 表拒绝', 'check_acceptance.py', [proj, '--level', 'L1'], 1)
    os.makedirs(os.path.join(proj, '04_最终交付'), exist_ok=True)
    write(os.path.join(proj, '04_最终交付', '成果.md'), '# 成果\n\n回归测试交付物。\n')
    write(os.path.join(proj, '00_任务说明', '验收用例.md'),
          '# 验收用例\n\n| 用例 | 验收标准 | 判据类型 | 阈值 | 证据位置 | 结果 |\n'
          '|---|---|---|---|---|---|\n'
          '| AC-01 | 交付文件存在且非空 | 存在性 | 文件大小 > 0 | 04_最终交付/成果.md | PASS |\n')
    expect('AC 表通过', 'check_acceptance.py', [proj, '--level', 'L1'], 0)
    expect('AC 放行模式通过', 'check_acceptance.py', [proj, '--level', 'L1', '--release'], 0)
    write(os.path.join(proj, '00_任务说明', '验收用例.md'),
          '# 验收用例\n\n| 用例 | 验收标准 | 判据类型 | 阈值 | 证据位置 | 结果 |\n'
          '|---|---|---|---|---|---|\n'
          '| AC-01 | 交付文件存在且非空 | 存在性 | 文件大小 > 0 | 04_最终交付/成果.md | 待检 |\n')
    expect('待检不得放行', 'check_acceptance.py', [proj, '--level', 'L1', '--release'], 1)

    # 9. 封条与建议
    out = expect('封条生成', 'trace_seal.py', [proj], 0)
    ok('封条含指纹', 'SHA256' in read(os.path.join(proj, '99_日志与版本', '产物清单.md')), '')
    expect('空交付不得封条', 'trace_seal.py', [empty], 1)
    out = expect('--next 给建议', 'gate.py', [proj, '--next'], 0)
    ok('--next 指向记账/封条', 'quality_ledger.py add' in out, out.strip()[-120:])
    ok('事件日志存在', os.path.exists(os.path.join(proj, '99_日志与版本', 'events.jsonl')), '')

    # 10. v8.1 经验库
    lesson_args = ['add', '--dir', proj, '--batch', '20261108-TEST-v1', '--type', '回归',
                   '--level', 'L1', '--op', 'OP-07', '--defect', 'D-DATA',
                   '--tags', '汇总,复算',
                   '--lesson', '汇总行必须与明细逐项复算，差额为 0 才放行',
                   '--action', 'OP-08 前用脚本复算，差额写进 AC 证据']
    expect('经验过短拒绝', 'lessons_ledger.py',
           ['add', '--dir', proj, '--batch', '20261108-TEST-v1', '--lesson', '注意点',
            '--action', '改'], 1)
    expect('经验入库', 'lessons_ledger.py', lesson_args, 0)
    expect('经验去重', 'lessons_ledger.py', lesson_args, 1)
    out = expect('经验检索命中', 'lessons_ledger.py',
                 ['search', '--root', proj, '--query', '复算'], 0)
    ok('经验检索出条目', 'D-DATA' in out and '复算' in out, '')
    expect('经验检索无命中', 'lessons_ledger.py',
           ['search', '--root', proj, '--query', '完全不存在的关键词'], 1)

    # 11. v8.1 成本台账与看板
    expect('成本录入', 'cost_ledger.py',
           ['add', '--dir', proj, '--batch', '20261108-TEST-v1', '--level', 'L1',
            '--model', 'selftest', '--input-tokens', '100', '--output-tokens', '200',
            '--minutes', '3', '--cost', '0.5'], 0)
    out = expect('成本汇总', 'cost_ledger.py', ['report', '--root', proj, '--json'], 0)
    try:
        data = json.loads(out[out.index('{'):out.rindex('}') + 1])
        s = data['summary']
        ok('成本 Token 合计=300', s.get('total_tokens') == 300, json.dumps(s, ensure_ascii=False))
        ok('成本金额=0.5', abs(float(s.get('cost', 0)) - 0.5) < 1e-6, '')
    except (ValueError, KeyError):
        ok('成本 Token 合计=300', False, 'JSON 解析失败')
    expect('看板生成', 'dashboard.py', [proj], 0)
    board = read(os.path.join(proj, '99_日志与版本', '看板.html'))
    ok('看板含事件时间线', '事件时间线' in board and '20261108-TEST-v1' in board, '')
    ok('看板含成本卡', '0.50 元' in board, '')

    # 12. v8.1 AQL 抽样记录骨架
    aql = os.path.join(tmp, '抽样记录.md')
    deliverable = os.path.join(proj, '04_最终交付', '成果.md')
    expect('AQL 骨架生成', 'check_deliverable.py',
           [deliverable, '--aql-write', aql], 0)
    expect('AQL 待填不通过', 'check_deliverable.py',
           [deliverable, '--aql-record', aql], 1)
    write(aql, read(aql).replace('待填（填写实际复核人/会话后，再用 --aql-record 复核）',
                                 '新会话 #T-02'))
    expect('AQL 填写后通过', 'check_deliverable.py',
           [deliverable, '--aql-record', aql], 0)

    # 13. v8.1 多格式提取（内置 docx 路径）
    src = os.path.join(tmp, 'docx源.md')
    write(src, '# 回归文档\n\n这是内置 docx 提取回归。\n')
    docx_path = os.path.join(tmp, '回归.docx')
    docx_md = os.path.join(tmp, '回归提取.md')
    expect('docx 构建', 'build.py', [src, '--to', 'docx', '-o', docx_path], 0)
    expect('docx 内置提取', 'extract.py', [docx_path, '--engine', 'builtin', '-o', docx_md], 0)
    ok('docx 提取含正文', '内置 docx 提取回归' in read(docx_md), '')

    # 汇总
    bad = [r for r in results if not r[1]]
    print('== 工作流回归测试 ==')
    for name, good, detail in results:
        print('%s  %-34s %s' % ('PASS' if good else 'FAIL', name, detail))
    print('---- 合计：%d 通过 / %d 失败' % (len(results) - len(bad), len(bad)))

    if not a.keep:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print('临时目录保留：%s' % tmp)
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
