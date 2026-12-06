# -*- coding: utf-8 -*-
"""交付稿内容体检（v11.1）

用途：流程门禁只能证明"文件齐了"，本脚本补一层"内容像不像样"的快速体检。
不做语义判断，只查可机械验证的 10 项，给出 0-100 分。

用法：
  python content_eval.py 交付稿.md
  python content_eval.py 交付稿.md --min-score 70
  python content_eval.py 交付稿.md --json

退出码：0 = 达到阈值；1 = 低于阈值；2 = 文件不存在。
"""
import argparse
import json
import os
import re
import sys

URL_RE = re.compile(r'https?://[^\s\)\]\>"]+')
HEADING_RE = re.compile(r'^#{1,6}\s+\S', re.M)
DATE_RE = re.compile(r'20\d{2}[-/年]\d{1,2}[-/月]\d{1,2}|20\d{2}年')
VAGUE_RE = re.compile(r'综上所述|众所周知|大家都知道|不言而喻')

CHECKS = [
    # (id, 名称, 权重)
    ("conclusion_first", "结论先行", 10),
    ("structure", "结构清晰（≥3 个标题）", 8),
    ("sources", "来源可追溯（≥2 个链接）", 14),
    ("deps_section", "含「外部依赖与来源」", 14),
    ("numbers_dates", "有数字与日期", 8),
    ("unknown_marked", "未验证/未获取有标注", 8),
    ("executable", "有可执行步骤或命令", 10),
    ("risks", "写了风险/反例/边界", 8),
    ("length", "篇幅在 800–30000 字", 8),
    ("no_filler", "空话套话少", 12),
]


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def evaluate(text):
    head = text[:600]
    links = URL_RE.findall(text)
    headings = HEADING_RE.findall(text)
    chars = len(re.sub(r"\s", "", text))

    deps_hit = bool(re.search(r"外部依赖与来源|依赖与来源|参考来源|参考与来源", text))
    result = {
        "conclusion_first": any(k in head for k in ("结论", "建议", "推荐", "答案", "一句话")),
        "structure": len(headings) >= 3,
        "sources": len(links) >= 2,
        "deps_section": deps_hit,
        "numbers_dates": len(re.findall(r"\d", text)) >= 10 and bool(DATE_RE.search(text)),
        "unknown_marked": any(k in text for k in ("未验证", "未获取", "待核", "假设", "未实测")),
        "executable": ("```" in text) or any(k in text for k in ("步骤", "命令", "执行", "运行")),
        "risks": any(k in text for k in ("风险", "反例", "边界", "限制", "不适用")),
        "length": 800 <= chars <= 30000,
        "no_filler": len(VAGUE_RE.findall(text)) <= 2,
    }
    score = sum(w for cid, _, w in CHECKS if result[cid])
    return result, score, chars, len(links)


def main():
    ap = argparse.ArgumentParser(description="交付稿内容体检（10 项，0-100 分）")
    ap.add_argument("path")
    ap.add_argument("--min-score", type=int, default=60)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.path):
        print("文件不存在：%s" % args.path)
        sys.exit(2)

    text = read_text(args.path)
    result, score, chars, links = evaluate(text)

    if args.json:
        print(json.dumps({
            "path": args.path, "score": score, "min_score": args.min_score,
            "chars": chars, "links": links, "checks": result,
            "passed": score >= args.min_score,
        }, ensure_ascii=False, indent=2))
    else:
        print("内容体检：%s" % os.path.basename(args.path))
        print("字数=%d  链接=%d  得分=%d/100  阈值=%d" % (chars, links, score, args.min_score))
        for cid, name, w in CHECKS:
            print("  %s %-22s %+d" % ("PASS" if result[cid] else "FAIL", name, w if result[cid] else 0))
        print("结论：%s" % ("PASS" if score >= args.min_score else "FAIL（低于阈值）"))

    sys.exit(0 if score >= args.min_score else 1)


if __name__ == "__main__":
    main()
