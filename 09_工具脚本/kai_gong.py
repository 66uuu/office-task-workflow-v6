# -*- coding: utf-8 -*-
"""一键开工引擎（批次 20261204-OA01-v1 · L2）

在桌面创建标准成果目录 + 登记批次 + 初始化阶段门 + 拷贝十一问/任务卡模板，
强制启动 v8-v10 判定层。由 一键开工.bat 调用（bat 仅作 ASCII 启动壳，
规避 cmd 批处理对中文多字节行的解析错乱）。

规则依据：00_成果输出规则_桌面落地.md、24_任务定义十一问与提示词工序_v10.md。
红线：已存在同名目录一律拒绝覆盖；模板从技能包源文件复制，不硬编码内容。
"""
import datetime
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
ROOT = r"D:\UserFiles\Desktop\办公任务成果"
SIX = [
    "00_任务说明",
    "01_资料与输入",
    "02_过程稿与中间结果",
    "03_审查与验收",
    "04_最终交付",
    "99_日志与版本",
]
BAD_CHARS = re.compile(r'[\\/:*?"<>|]')


def fail(msg):
    print("[FAIL] " + msg)
    sys.exit(1)


def main():
    # ---- 参数/交互：任务简称 ----
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if not name:
        try:
            name = input("请输入任务简称（如：季度复盘）: ").strip()
        except (EOFError, KeyboardInterrupt):
            name = ""
    if not name:
        fail("任务简称不能为空。用法: 一键开工.bat 任务简称")
    name = name.strip()
    if not name:
        fail("任务简称不能为空。用法: 一键开工.bat 任务简称")
    if BAD_CHARS.search(name):
        fail('任务简称不能含 \\ / : * ? " < > | 字符。')

    # ---- 预检模板源文件（D-001：先于任何写入，杜绝半成品目录） ----
    for src in ("00_任务卡模板_知识库绑定.md", "00_任务定义模板_v10.md"):
        if not os.path.exists(os.path.join(PACK, src)):
            fail("技能包模板缺失，中止（不创建任何目录）: " + os.path.join(PACK, src))

    # ---- 目录名：YYYYMMDD_任务简称 ----
    stamp = datetime.datetime.now().strftime("%Y%m%d")
    target = os.path.join(ROOT, "%s_%s" % (stamp, name))

    # ---- 已存在同名目录：拒绝覆盖（AC5） ----
    if os.path.exists(target):
        fail("目录已存在，拒绝覆盖: %s（如需重开请先归档旧目录或改用其他简称）" % target)

    # ---- 创建六子目录（AC2，成果输出规则结构） ----
    for d in SIX:
        os.makedirs(os.path.join(target, d), exist_ok=True)

    # ---- 登记批次 + 初始化阶段门（AC3，调既有 gate.py，不重写） ----
    # 批次号 = 日期-全局序号-v1：序号取成果登记表行数+1，保证跨任务唯一
    # （红队 D-FIX：原硬编码日期-OA01-v1 同日多任务撞号，2026-12-04 修复）
    registry = os.path.join(ROOT, "_成果登记.txt")
    seq = 0
    if os.path.exists(registry):
        with open(registry, encoding="utf-8") as fh:
            seq = sum(1 for line in fh if line.strip())
    batch = "%s-%03d-v1" % (stamp, seq + 1)
    gate = os.path.join(HERE, "gate.py")
    try:
        r1 = subprocess.run(
            [sys.executable, gate, target, "--init", "--level", "L2"],
            capture_output=True, timeout=30,
        )
        r2 = subprocess.run(
            [sys.executable, gate, target, "--batch", batch, "--name", name, "--level", "L2"],
            capture_output=True, timeout=30,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        fail("调用 gate.py 失败: %s" % exc)
    if r1.returncode != 0 or r2.returncode != 0:
        out = ((r1.stdout + r1.stderr) + (r2.stdout + r2.stderr)).decode("gbk", "replace")
        fail("gate.py 执行失败（退出码 %s/%s）。%s" % (r1.returncode, r2.returncode, out[:300]))
    # D-002：骨架完整性按 AC3 判据 6/6 校验，而非只验 G0
    missing = [f for f in ("G0_想法卡.md", "G1_证据包.md", "G2_方案.md",
                           "G3_可行性.md", "G5_上线决策.md")
               if not os.path.exists(os.path.join(target, f))]
    if missing:
        fail("阶段门骨架缺失（AC3 要求 6/6）: " + ", ".join(missing))
    if not os.path.exists(os.path.join(target, "00_任务说明", "批次信息.md")):
        fail("批次登记失败（gate.py --batch 未产出批次信息.md）。")

    # ---- 拷贝十一问与任务卡模板（AC4，源文件复制，不硬编码） ----
    dst = os.path.join(target, "00_任务说明")
    shutil.copy2(os.path.join(PACK, "00_任务卡模板_知识库绑定.md"),
                 os.path.join(dst, "任务卡.md"))
    shutil.copy2(os.path.join(PACK, "00_任务定义模板_v10.md"),
                 os.path.join(dst, "任务定义.md"))
    for f in ("任务卡.md", "任务定义.md"):
        if not os.path.exists(os.path.join(dst, f)):
            fail("模板拷贝失败: " + f)

    # ---- 成果登记（供经验库/看板按根检索） ----
    with open(os.path.join(ROOT, "_成果登记.txt"), "a", encoding="utf-8") as fh:
        fh.write("%s\t%s\t%s\t%s\n" % (stamp, batch, name, target))

    # ---- 完成：回显绝对路径（AC7）并打开目录 ----
    print("")
    print("[OK] 开工完成，判定层已启动。")
    print("  成果目录: " + target)
    print("  批次号:   " + batch)
    print("  下一步:   填写 00_任务说明\\任务定义.md（硬三问必填）与验收用例.md")
    try:
        os.startfile(target)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
