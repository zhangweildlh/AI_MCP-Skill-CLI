# -*- coding: utf-8 -*-
"""阶段 6：数量守恒与证据链报告（单一权威结论输出）。

数量守恒等式：
  输入总数 = 有效书源（含仅发现失效者） + 合规排除 + 未判定 + 站点不可达 + 精修成功 + 精修失败失效
证据链：每个失效/修复项具备「失败阶段、错误类别（含亚型）、原始规则、修复后规则、真机复验结果」。

用法：
  python doctor_report.py --prefilter prefilter.json --check check_result.json \
      --diagnose diagnose.json --fix fix_result.json --out report.json --md report.md
"""
import argparse
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import dump_json, load_json, note  # noqa: E402


def build_report(items, diag_items, fixed, browser_evidence=None):
    diag_map = {x["url"]: x.get("diagnosis", {}) for x in diag_items}
    ev_items = browser_evidence.get("items", []) if isinstance(browser_evidence, dict) else (browser_evidence or [])
    ev_items = [x for x in ev_items if isinstance(x, dict)]
    total = len(items)
    valid = [x for x in items if x.get("status") == "VALID"]
    invalid = [x for x in items if x.get("status") == "INVALID"]
    skipped = [x for x in items if x.get("status") == "SKIPPED"]
    unjudged = [x for x in items if x.get("status") == "UNJUDGED"]
    dead = [x for x in invalid if x.get("prefilter_class") == "DEAD_SITE"]
    invalid_fixable = [x for x in invalid if x.get("prefilter_class") != "DEAD_SITE"]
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
            "subtype": d.get("subtype", ""),
            "error_detail": str(d.get("error_detail", ""))[:200],
            "source_line": str(d.get("source_line", ""))[:160],
            "rule": rec.get("rule", "") if rec else "",
            "patched_paths": list(rec.get("patches", {}).keys()) if rec else [],
            "verify": rec.get("verify") if rec else None,
            "verdict": "FIXED_VERIFIED" if rec else "UNFIXED",
        })
    complete = sum(1 for e in evidence
                   if e["failed_stage"] and e["error_code"] and e["verdict"])
    unfixed_by_code = Counter()
    for e in evidence:
        if e["verdict"] == "UNFIXED":
            unfixed_by_code["%s/%s" % (e["failed_stage"] or "unknown", e["error_code"] or "unknown")] += 1

    balanced = total == (len(valid) + len(skipped) + len(unjudged) + len(dead)
                         + len(fixed_list) + len(unfixed))
    return {
        "input_total": total,
        "valid_total": len(valid),
        "valid_discover_only": sum(1 for x in valid if x.get("discover_only")),
        "invalid_total": len(invalid),
        "skipped_compliance": len(skipped),
        "unjudged_total": len(unjudged),
        "dead_site": len(dead),
        "fixable_invalid": len(invalid_fixable),
        "fixed_verified": len(fixed_list),
        "unfixed_invalid": len(unfixed),
        "unfixed_by_code": dict(unfixed_by_code),
        "diagnosis_stage_dist": dict(Counter(d.get("stage") for d in diag_map.values() if d)),
        "diagnosis_code_dist": dict(Counter(d.get("error_code") for d in diag_map.values() if d)),
        "diagnosis_subtype_dist": dict(Counter(d.get("subtype") for d in diag_map.values() if d.get("subtype"))),
        "fault_domain_dist": dict(Counter(d.get("fault_domain") for d in diag_map.values()
                                          if d and d.get("fault_domain"))),
        "blocked_count": sum(1 for d in diag_map.values() if d and d.get("blocked")),
        "evidence_total": len(evidence),
        "evidence_complete": complete,
        "evidence_complete_ratio": round(complete / len(evidence), 3) if evidence else 1.0,
        "conservation": {
            "input_total": total,
            "valid_total": len(valid),
            "skipped_compliance": len(skipped),
            "unjudged_total": len(unjudged),
            "dead_site": len(dead),
            "fixed_verified": len(fixed_list),
            "unfixed_invalid": len(unfixed),
            "check_sum": len(valid) + len(skipped) + len(unjudged) + len(dead)
                         + len(fixed_list) + len(unfixed),
            "balanced": balanced,
        },
        "status_dist": dict(Counter(x.get("status") for x in items)),
        "prefilter_dist": dict(Counter(x.get("prefilter_class") for x in items)),
        "fix_rule_dist": dict(Counter(v.get("rule") for v in fixed.values())),
        "evidence": evidence,
        "browser_evidence_total": len(ev_items),
        "browser_render_dist": dict(Counter(x.get("render_kind") for x in ev_items if x.get("render_kind"))),
    }


def render_md(rep):
    lines = ["# 书源五链路闭环报告", "",
             "| 指标 | 数值 |", "|---|---:|",
             "| 输入总数 | %d |" % rep["input_total"],
             "| 有效书源（含仅发现失效） | %d |" % rep["valid_total"],
             "| 其中仅发现规则失效 | %d |" % rep["valid_discover_only"],
             "| 失效书源 | %d |" % rep["invalid_total"],
             "| 其中站点不可达 | %d |" % rep["dead_site"],
             "| 合规排除（私网/元数据地址） | %d |" % rep["skipped_compliance"],
             "| 未判定（超时/未返回） | %d |" % rep["unjudged_total"],
             "| 命中访问控制并停手 | %d |" % rep["blocked_count"],
             "| 精修成功并真机复验 | %d |" % rep["fixed_verified"],
             "| 精修失败 | %d |" % rep["unfixed_invalid"],
             "| 证据链完整率 | %.1f%%（%d/%d） |" % (rep["evidence_complete_ratio"] * 100,
                                             rep["evidence_complete"], rep["evidence_total"]),
             "| 数量守恒 | %s |" % ("通过" if rep["conservation"]["balanced"] else "不平衡"), "",
             "## 修复分布", "", "| 规则 | 数量 |", "|---|---:|"]
    for k, v in rep["fix_rule_dist"].items():
        lines.append("| %s | %d |" % (k, v))
    if rep["diagnosis_code_dist"]:
        lines += ["", "## 诊断错误码分布", "", "| 错误码 | 数量 |", "|---|---:|"]
        for k, v in rep["diagnosis_code_dist"].items():
            lines.append("| %s | %d |" % (k, v))
    if rep["fault_domain_dist"]:
        lines += ["", "## 故障域分布", "", "| 故障域 | 数量 |", "|---|---:|"]
        for k, v in rep["fault_domain_dist"].items():
            lines.append("| %s | %d |" % (k, v))
    if rep["unfixed_by_code"]:
        lines += ["", "## 未修复项分布（阶段/错误码）", "", "| 分类 | 数量 |", "|---|---:|"]
        for k, v in rep["unfixed_by_code"].items():
            lines.append("| %s | %d |" % (k, v))
    if rep.get("browser_evidence_total"):
        lines += ["", "## 第三观测点取证（浏览器）", "",
                  "| 渲染类型 | 数量 |", "|---|---:|"]
        for k, v in rep.get("browser_render_dist", {}).items():
            lines.append("| %s | %d |" % (k, v))
        lines.append("| 合计 | %d |" % rep["browser_evidence_total"])
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description="数量守恒与证据链报告")
    p.add_argument("--prefilter", required=True)
    p.add_argument("--check", required=True)
    p.add_argument("--diagnose", default="")
    p.add_argument("--fix", default="")
    p.add_argument("--browser-evidence", default="",
                   help="浏览器取证产物 JSON（browser_evidence.json；可选）")
    p.add_argument("--out", required=True)
    p.add_argument("--md", default="")
    args = p.parse_args()

    _ = load_json(args.prefilter)
    chk = load_json(args.check)
    diag = load_json(args.diagnose) if args.diagnose and os.path.isfile(args.diagnose) else {"items": []}
    fix = load_json(args.fix) if args.fix and os.path.isfile(args.fix) else {"fixed": {}, "attempts": []}
    ev = load_json(args.browser_evidence) if args.browser_evidence and os.path.isfile(args.browser_evidence) else None

    report = build_report(chk.get("items", []), diag.get("items", []), fix.get("fixed", {}),
                          browser_evidence=ev)
    dump_json(report, args.out)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_md(report))
        note("SAVED_MD", args.md)
    note("REPORT_DONE total=%d valid=%d fixed=%d unfixed=%d dead=%d unjudged=%d balanced=%s" %
         (report["input_total"], report["valid_total"], report["fixed_verified"],
          report["unfixed_invalid"], report["dead_site"], report["unjudged_total"],
          report["conservation"]["balanced"]))


if __name__ == "__main__":
    main()
