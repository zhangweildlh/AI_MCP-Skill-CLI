#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""方案 A 条件式双输出报告生成器（纯标准库，零第三方依赖）。

用法：
    python diff_report.py <报告 JSON 路径> [--full --revision <修正版路径>]
                          [--output <输出路径>] [--confirm-overwrite]

输入 JSON 结构：
    {
      "skill_name": "示例",
      "check_time": "2026-01-01T00:00:00",
      "strict_mode": false,
      "input_length": 555,
      "items": [
        {"id": "1.3", "dimension": 1, "status": "fail|pass|na",
         "severity": "fatal|serious|minor", "description": "...",
         "suggestion": "...", "original": "...", "revised": "...", "evidence": "..."}
      ]
    }

约束：
  - 默认仅输出「结构化校验报告 + 差异修改清单」，绝不无条件输出完整修正版；
  - 完全合规时修正版分支仅输出「✅ 无需修改 Skill」；
  - 默认仅写 stdout，不写盘；落盘前执行覆盖前检测并留痕；
  - ⊘ 不适用条目只计入不适用统计，不进入「问题项」表与「问题汇总」表。
"""

import argparse
import json
import sys
from pathlib import Path

DIMENSIONS = {
    1: "Frontmatter 结构完整性",
    2: "Name 与目录对应关系",
    3: "渐进式加载适配",
    4: "可选目录与文件结构",
    5: "字段自洽与逻辑正确性",
    6: "参数体系规范性",
    7: "可执行性与无歧义",
    8: "通用性与无硬编码",
    9: "示例有效性",
    10: "触发匹配合理性",
    11: "模块组织与结构质量",
}
SEVERITY_LABEL = {"fatal": "❌致命", "serious": "⚠️严重", "minor": "ℹ️一般"}
SEVERITY_ORDER = {"fatal": 0, "serious": 1, "minor": 2}


def _escape_cell(text):
    if text is None:
        return "—"
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def build_report(data, full_revision=None):
    """按方案 A 生成报告文本；返回 (报告文本, 统计字典)。"""
    items = data.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("items 必须为非空数组")

    passed, failed, na = [], [], []
    for idx, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"第 {idx} 项不是对象")
        status = item.get("status")
        if status not in ("pass", "fail", "na"):
            raise ValueError(f"第 {idx} 项 status 非法：{status}")
        if status == "fail":
            sev = item.get("severity")
            if sev not in SEVERITY_LABEL:
                raise ValueError(f"第 {idx} 项 severity 非法：{sev}")
            failed.append(item)
        elif status == "na":
            na.append(item)
        else:
            passed.append(item)

    fatal = sum(1 for x in failed if x["severity"] == "fatal")
    serious = sum(1 for x in failed if x["severity"] == "serious")
    minor = sum(1 for x in failed if x["severity"] == "minor")
    total = len(items)
    if len(passed) + len(failed) + len(na) != total:
        raise ValueError("统计总数与 items 数量不一致")

    if fatal:
        verdict = "❌ 校验失败"
    elif failed:
        verdict = "⚠️ 存在问题"
    else:
        verdict = "✅ 校验通过"

    dist = []
    for dim in sorted(DIMENSIONS):
        count = sum(1 for x in failed if x.get("dimension") == dim)
        dist.append(f"维度 {dim}: {count}")

    lines = [
        "# Skill 校验报告",
        "",
        "## 基本信息",
        f"- Skill 名称：{data.get('skill_name', '未知')}",
        f"- 校验时间：{data.get('check_time', '未知')}",
        f"- 校验模式：{'严格' if data.get('strict_mode') else '非严格'}",
        f"- 输入长度：{data.get('input_length', '未知')}",
        "",
        "## 校验结果汇总",
        f"- 总检查项数：{total}",
        f"- 通过（✅）：{len(passed)}",
        f"- 致命问题（❌）：{fatal}",
        f"- 严重问题（⚠️）：{serious}",
        f"- 一般问题（ℹ️）：{minor}",
        f"- 不适用（⊘）：{len(na)}",
        f"- 最终判定：{verdict}",
        "",
        "## 量化摘要",
        f"- 通过项数：{len(passed)}",
        f"- 失败项数：{len(failed)}（致命 {fatal} / 严重 {serious} / 一般 {minor}）",
        f"- 不适用项数：{len(na)}",
        f"- 按维度问题分布：{', '.join(dist)}",
        "",
        "## 逐维度检查结果",
        "",
    ]

    for dim, title in DIMENSIONS.items():
        dim_pass = [x for x in passed if x.get("dimension") == dim]
        dim_fail = sorted(
            (x for x in failed if x.get("dimension") == dim),
            key=lambda x: (SEVERITY_ORDER[x["severity"]], str(x.get("id", ""))),
        )
        dim_na = [x for x in na if x.get("dimension") == dim]
        lines.append(f"### 维度 {dim}：{title}")
        lines.append("")
        lines.append("**合规项：**")
        lines.append("")
        if dim_pass:
            for x in dim_pass:
                lines.append(f"- {x.get('id', '—')}：{x.get('description', '合规')}")
        else:
            lines.append("无。")
        lines.append("")
        lines.append("**问题项：**")
        lines.append("")
        if dim_fail:
            lines.append("| 编号 | 严重级别 | 问题描述 |")
            lines.append("|------|---------|----------|")
            for x in dim_fail:
                lines.append(
                    f"| {_escape_cell(x.get('id'))} | {SEVERITY_LABEL[x['severity']]} | "
                    f"{_escape_cell(x.get('description'))} |"
                )
        else:
            lines.append("无。")
        lines.append("")
        lines.append("**修改建议：**")
        lines.append("")
        suggestions = [x for x in dim_fail if x.get("suggestion")]
        if suggestions:
            for x in suggestions:
                lines.append(f"- {x.get('id', '—')}：{x['suggestion']}")
        else:
            lines.append("无。")
        if dim_na:
            lines.append("")
            lines.append(f"**不适用项（⊘）：** {len(dim_na)} 项，仅计入不适用统计，不列入问题项表。")
        lines.append("")

    lines.extend([
        "## 差异修改清单",
        "",
        "| 序号 | 检查项编号或章节位置 | 原句摘录 | 改后句 | 严重级别 |",
        "|------|---------------------|---------|--------|---------|",
    ])
    if failed:
        for idx, x in enumerate(sorted(failed, key=lambda y: (SEVERITY_ORDER[y["severity"]], str(y.get("id", "")))), 1):
            lines.append(
                f"| {idx} | {_escape_cell(x.get('id'))} | {_escape_cell(x.get('original'))} | "
                f"{_escape_cell(x.get('revised'))} | {SEVERITY_LABEL[x['severity']]} |"
            )
    else:
        lines.append("| 无 | — | — | — | — |")
    lines.extend([
        "",
        "## 问题汇总",
        "",
        "| 编号 | 严重级别 | 维度 | 问题描述 | 修改建议 |",
        "|------|---------|------|---------|----------|",
    ])
    if failed:
        for x in sorted(failed, key=lambda y: (SEVERITY_ORDER[y["severity"]], str(y.get("id", "")))):
            lines.append(
                f"| {_escape_cell(x.get('id'))} | {SEVERITY_LABEL[x['severity']]} | "
                f"{DIMENSIONS.get(x.get('dimension'), '未知')} | {_escape_cell(x.get('description'))} | "
                f"{_escape_cell(x.get('suggestion'))} |"
            )
    else:
        lines.append("| 无 | — | — | — | — |")
    lines.extend(["", "## 修正版输出", ""])
    if not failed:
        lines.append("✅ 无需修改 Skill")
    elif full_revision is not None:
        lines.extend(["以下是修正后的完整 Skill 定义：", "", "```markdown", full_revision.rstrip("\n"), "```"])
    else:
        lines.append("默认仅输出差异修改清单，不写盘；如需完整修正版，请显式要求「输出完整修正版」。")

    stats = {
        "total": total, "passed": len(passed), "failed": len(failed), "na": len(na),
        "fatal": fatal, "serious": serious, "minor": minor, "verdict": verdict,
    }
    return "\n".join(lines) + "\n", stats


def main():
    parser = argparse.ArgumentParser(description="方案 A 条件式双输出报告生成器")
    parser.add_argument("report_json", help="校验结果 JSON 路径")
    parser.add_argument("--full", action="store_true", help="显式要求展开完整修正版")
    parser.add_argument("--revision", help="完整修正版 Skill 定义文件路径（--full 时必填）")
    parser.add_argument("--output", help="输出文件路径；默认仅写 stdout，不写盘")
    parser.add_argument("--confirm-overwrite", action="store_true", help="允许覆盖已存在的输出文件")
    args = parser.parse_args()

    try:
        data = json.loads(Path(args.report_json).read_text(encoding="utf-8"))
        full_revision = None
        if args.full:
            if not args.revision:
                raise ValueError("使用 --full 时必须提供 --revision")
            full_revision = Path(args.revision).read_text(encoding="utf-8")
        report, stats = build_report(data, full_revision)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"❌ 报告生成失败：{exc}", file=sys.stderr)
        return 2

    if args.output:
        dest = Path(args.output)
        if dest.exists() and not args.confirm_overwrite:
            print(f"❌ 覆盖前检测：目标已存在 {dest}，未获 --confirm-overwrite，拒绝写盘", file=sys.stderr)
            return 1
        print(f"[覆盖前检测] 目标={'已存在（经确认覆盖）' if dest.exists() else '不存在（新建）'}：{dest}", file=sys.stderr)
        dest.write_text(report, encoding="utf-8", newline="\n")
        print(f"[写盘留痕] 已写入 {dest}；统计：{stats}", file=sys.stderr)
    else:
        sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
