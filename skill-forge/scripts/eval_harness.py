#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""动态质量镜：真实任务用例 + 无技能基线双跑、判据区分力分析与反向注入自检。

纯标准库、离线确定性实现；不替代 11 维度静态校验。

用法：
    python eval_harness.py <用例集 JSON> [--split 0.7] [--json]
    python eval_harness.py --selftest

用例集 JSON 结构：
    {"cases": [
      {"id": "c1", "split": "train|holdout", "content": "完整 Skill 定义文本",
       "expected": "pass|fail", "note": "用例说明"}
    ]}

设计要点：
  - 双跑：有技能判据（本技能快速门禁全集）与无技能基线（仅 name/description 存在性）；
  - 训练/留出集分离：按确定性顺序切分，按留出集表现选优，防过拟合；
  - 判据反评：检测恒真 / 恒假与无区分力判据，PASS 须给出实质证据；
  - 反向注入自检：注入已知缺陷并确认判据如期报错。
"""

import argparse
import json
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from quick_validate import validate_text  # noqa: E402

VALID_SAMPLE = """---
name: sample-skill
description: 从示例输入中提取结构化字段。关键词：示例提取。当用户要求提取示例字段或解析示例文本时触发。适用于示例解析场景。不适用于示例生成场景。
license: Apache-2.0
---

# 示例提取器

## 执行指令

1. 读取输入
2. 提取字段
"""

INJECTIONS = [
    ("缺 description", lambda s: s.replace("description: 从示例输入中提取结构化字段。关键词：示例提取。当用户要求提取示例字段或解析示例文本时触发。适用于示例解析场景。不适用于示例生成场景。\n", "")),
    ("非法 name 大写", lambda s: s.replace("name: sample-skill", "name: Sample-Skill")),
    ("连续连字符", lambda s: s.replace("name: sample-skill", "name: sample--skill")),
    ("未知顶层键", lambda s: s.replace("license: Apache-2.0", "unknown_key: 1\nlicense: Apache-2.0")),
    ("CRLF 换行", lambda s: s.replace("\n", "\r\n")),
    ("UTF-8 BOM", lambda s: "\ufeff" + s),
    ("描述含模糊词", lambda s: s.replace("适用于示例解析场景。", "适用于示例解析等场景。")),
]


def _baseline_check(content):
    """无技能基线：只检查 name 与 description 键是否存在。"""
    findings = []
    if "name:" not in content:
        findings.append("基线：缺少 name 键")
    if "description:" not in content:
        findings.append("基线：缺少 description 键")
    return findings


def _evidence_from_issues(issues):
    return [f"校验判据：{issue}" for issue in issues]


def evaluate_case(case, mode):
    """对单个用例执行双跑之一，返回含实质证据的字典。"""
    content = case.get("content", "")
    expected = case.get("expected", "fail")
    start = time.perf_counter()
    if mode == "with_skill":
        ok, issues, meta = validate_text(content)
        evidence = _evidence_from_issues(issues) if issues else [
            "校验判据：真解析通过，name/description/顶层键白名单/编码与行尾/描述五要素全部命中"
        ]
        pred = "pass" if ok else "fail"
        detail = {"name": meta.get("name"), "issue_count": len(issues)}
    else:
        findings = _baseline_check(content)
        evidence = findings if findings else ["基线判据：仅检出 name 与 description 键存在"]
        pred = "pass" if not findings else "fail"
        detail = {"issue_count": len(findings)}
    elapsed_ms = round((time.perf_counter() - start) * 1000, 3)
    return {
        "case_id": case.get("id", "未命名"),
        "split": case.get("split", "holdout"),
        "mode": mode,
        "expected": expected,
        "predicted": pred,
        "correct": pred == expected,
        "evidence": evidence,
        "detail": detail,
        "elapsed_ms": elapsed_ms,
    }


def analyze_discrimination(results):
    """判据反评：检测恒真 / 恒假与区分度不足的判据。

    输入为 evaluate_case 的结果列表；返回无区分力判据告警清单。
    """
    by_criterion = {}
    for res in results:
        if res["mode"] != "with_skill":
            continue
        for ev in res["evidence"]:
            key = ev.split("：", 1)[0]
            bucket = by_criterion.setdefault(key, {"true": 0, "false": 0})
            if ev.startswith("校验判据：真解析通过"):
                bucket["true"] += 1
            else:
                bucket["false"] += 1
    weak = []
    for key, counts in sorted(by_criterion.items()):
        if counts["true"] == 0 or counts["false"] == 0:
            weak.append({"criterion": key, **counts, "reason": "恒真或恒假判据，无区分力"})
    return weak


def split_cases(cases, ratio):
    """确定性训练 / 留出集切分，不依赖随机种子。"""
    if not 0.1 <= ratio <= 0.9:
        raise ValueError("split 比例须在 0.1 至 0.9 之间")
    train, holdout = [], []
    for idx, case in enumerate(cases):
        declared = case.get("split")
        if declared == "train":
            train.append(case)
        elif declared == "holdout":
            holdout.append(case)
        else:
            (train if idx < round(len(cases) * ratio) else holdout).append(case)
    return train, holdout


def selftest():
    """反向注入自检：确认每条注入缺陷均被检出，且恒真判据可被反评检出。"""
    failures = []
    for label, mutate in INJECTIONS:
        ok, issues, _ = validate_text(mutate(VALID_SAMPLE))
        if ok:
            failures.append(f"注入未被检出：{label}")
    ok, issues, _ = validate_text(VALID_SAMPLE)
    if not ok:
        failures.append(f"合规样本被误判：{issues}")
    weak = analyze_discrimination([
        {"mode": "with_skill", "expected": "pass", "evidence": ["恒真判据：永远通过"]},
        {"mode": "with_skill", "expected": "fail", "evidence": ["恒真判据：永远通过"]},
    ])
    if not any(w["criterion"] == "恒真判据" for w in weak):
        failures.append("恒真判据未被区分力分析检出")

    report = {
        "selftest": "通过" if not failures else "失败",
        "injected": len(INJECTIONS),
        "detected": len(INJECTIONS) - sum(1 for f in failures if f.startswith("注入未被检出")),
        "baseline_valid": ok,
        "discrimination_probe": "通过" if any(w["criterion"] == "恒真判据" for w in weak) else "失败",
        "failures": failures,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description="动态质量镜与判据反评")
    parser.add_argument("cases_json", nargs="?", help="用例集 JSON 路径")
    parser.add_argument("--split", type=float, default=0.7, help="训练 / 留出集确定性切分比例")
    parser.add_argument("--selftest", action="store_true", help="运行反向注入自检")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出评测结果")
    args = parser.parse_args()

    if args.selftest:
        return selftest()
    if not args.cases_json:
        parser.error("未提供 cases_json，且未指定 --selftest")

    try:
        data = json.loads(Path(args.cases_json).read_text(encoding="utf-8"))
        cases = data.get("cases")
        if not isinstance(cases, list) or not cases:
            raise ValueError("cases 必须为非空数组")
        train, holdout = split_cases(cases, args.split)
        results = []
        for case in cases:
            results.append(evaluate_case(case, "with_skill"))
            results.append(evaluate_case(case, "baseline"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"❌ 评测失败：{exc}", file=sys.stderr)
        return 2

    def summarize(subset, mode):
        rows = [r for r in results if r["mode"] == mode and r["split"] in subset]
        correct = sum(1 for r in rows if r["correct"])
        return {"total": len(rows), "correct": correct, "accuracy": round(correct / len(rows), 4) if rows else 0}

    train_ids = {c.get("id") for c in train}
    holdout_ids = {c.get("id") for c in holdout}
    report = {
        "split_ratio": args.split,
        "train_size": len(train),
        "holdout_size": len(holdout),
        "train": {
            "with_skill": summarize(train_ids, "with_skill"),
            "baseline": summarize(train_ids, "baseline"),
        },
        "holdout": {
            "with_skill": summarize(holdout_ids, "with_skill"),
            "baseline": summarize(holdout_ids, "baseline"),
        },
        "weak_criteria": analyze_discrimination(results),
        "results": results,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"训练集 {len(train)} 例 / 留出集 {len(holdout)} 例")
        print(f"留出集 有技能判据：{report['holdout']['with_skill']}")
        print(f"留出集 无技能基线：{report['holdout']['baseline']}")
        print(f"无区分力判据：{len(report['weak_criteria'])} 项")
        for item in report["weak_criteria"]:
            print(f"  - {item['criterion']}：{item['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
