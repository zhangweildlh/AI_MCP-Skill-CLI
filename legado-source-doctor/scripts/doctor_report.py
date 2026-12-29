# -*- coding: utf-8 -*-
"""阶段 6：数量守恒与证据链报告（单一权威结论输出）。

数量守恒等式：
  输入总数 = 有效书源（含仅发现失效者） + 精修成功 + 精修失败失效 + 站点不可达 + 未判定
证据链：每个失效/修复项具备「失败阶段、错误类别、原始规则、修复后规则、真机复验结果」。

用法：
  python doctor_report.py --prefilter prefilter.json --check check_result.json \
      --diagnose diagnose.json --fix fix_result.json --out report.json --md report.md
"""
import argparse
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import dump_json, load_json, note  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="数量守恒与证据链报告")
    p.add_argument("--prefilter", required=True)
    p.add_argument("--check", required=True)
    p.add_argument("--diagnose", default="")
    p.add_argument("--fix", default="")
    p.add_argument("--out", required=True)
    p.add_argument("--md", default="")
    args = p.parse_args()

    pre = load_json(args.prefilter)
    chk = load_json(args.check)
    diag = load_json(args.diagnose) if args.diagnose and os.path.isfile(args.diagnose) else {"items": []}
    fix = load_json(args.fix) if args.fix and os.path.isfile(args.fix) else {"fixed": {}, "attempts": []}

    items = chk.get("items", [])
    fixed = fix.get("fixed", {})
    diag_map = {x["url"]: x["diagnosis"] for x in diag.get("items", [])}
    total = len(items)
    valid = [x for x in items if x.get("status") == "VALID"]
    invalid = [x for x in items if x.get("status") == "INVALID"]
    skipped = [x for x in items if x.get("status") == "SKIPPED"]
    dead = [x for x in invalid if x.get("prefilter_class") == "DEAD_SITE"]
    invalid_fixable = [x for x in invalid if x not in dead]
    fixed_list = [x for x in invalid_fixable if x["url"] in fixed]
    unfixed = [x for x in invalid_fixable if x["url"] not in fixed]

    evidence = []
    for x in invalid_fixable:
        u = x["url"]
        d = diag_map.get(u, {})
        rec = fixed.get(u)
        evidence.append({
            "url": u,
            "failed_stage": d.get("stage", ""),
            "error_code": d.get("error_code", ""),
            "error_detail": d.get("error_detail", "")[:200],
            "source_line": d.get("source_line", "")[:160],
            "rule": rec.get("rule", "") if rec else "",
            "patched_paths": list(rec.get("patches", {}).keys()) if rec else [],
            "verdict": "FIXED_VERIFIED" if rec else "UNFIXED",
        })

    report = {
        "input_total": total,
        "valid_total": len(valid),
        "valid_discover_only": sum(1 for x in valid if x.get("discover_only")),
        "invalid_total": len(invalid),
        "skipped_compliance": len(skipped),
        "dead_site": len(dead),
        "fixable_invalid": len(invalid_fixable),
        "fixed_verified": len(fixed_list),
        "unfixed_invalid": len(unfixed),
        "conservation": {
            "input_total": total,
            "valid_total": len(valid),
            "skipped_compliance": len(skipped),
            "dead_site": len(dead),
            "fixed_verified": len(fixed_list),
            "unfixed_invalid": len(unfixed),
            "check_sum": len(valid) + len(skipped) + len(dead) + len(fixed_list) + len(unfixed),
            "balanced": total == len(valid) + len(skipped) + len(dead) + len(fixed_list) + len(unfixed),
        },
        "status_dist": dict(Counter(x.get("status") for x in items)),
        "prefilter_dist": dict(Counter(x.get("prefilter_class") for x in items)),
        "fix_rule_dist": dict(Counter(v.get("rule") for v in fixed.values())),
        "evidence": evidence,
    }
    dump_json(report, args.out)
    if args.md:
        lines = ["# 书源五链路闭环报告", "",
                 "| 指标 | 数值 |", "|---|---:|",
                 "| 输入总数 | %d |" % total,
                 "| 有效书源（含仅发现失效） | %d |" % len(valid),
                 "| 其中仅发现规则失效 | %d |" % report["valid_discover_only"],
                 "| 失效书源 | %d |" % len(invalid),
                 "| 其中站点不可达 | %d |" % len(dead),
                 "| 合规排除（私网/元数据地址） | %d |" % len(skipped),
                 "| 精修成功并真机复验 | %d |" % len(fixed_list),
                 "| 精修失败 | %d |" % len(unfixed),
                 "| 数量守恒 | %s |" % ("通过" if report["conservation"]["balanced"] else "不平衡"), "",
                 "## 修复分布", "", "| 规则 | 数量 |", "|---|---:|"]
        for k, v in report["fix_rule_dist"].items():
            lines.append("| %s | %d |" % (k, v))
        with open(args.md, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        note("SAVED_MD", args.md)
    note("REPORT_DONE total=%d valid=%d fixed=%d unfixed=%d dead=%d balanced=%s" %
         (total, len(valid), len(fixed_list), len(unfixed), len(dead),
          report["conservation"]["balanced"]))


if __name__ == "__main__":
    main()
