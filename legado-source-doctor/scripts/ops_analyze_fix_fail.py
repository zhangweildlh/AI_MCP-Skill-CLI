# -*- coding: utf-8 -*-
"""附属脚本：精修失败归因分析（定位「本可修复」却被误计失败的源）。

输入：diagnose.json（doctor_diagnose.py 输出）+ fix_result.json（doctor_fix.py 输出）
输出：失败归因摘要（终端）与可选 JSON 报告（--json-out）：
  - CHANNEL_BUSY 干扰：尝试记录中出现/全部为通道占用（占用中）的源数；
  - debug_ok 假阴性：诊断 debug_ok=True 却被计入 failed 的源数（已由 doctor_fix 跳过，仅作复核）；
  - NO_PATCH 细分：EMPTY_RESULT 的 stage/subtype/blocked 分布；
  - VERIFY_FAILED 末次尝试错误码分布；
  - failed 源 stage 分布与精修规则分布。

用法：
  python ops_analyze_fix_fail.py --diagnose diagnose.json --fix fix_result.json \
      [--json-out fix_fail_report.json]
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict


def analyze(diag_items, fix):
    """纯函数：diag_items=[{url, diagnosis}]，fix=fix_result 字典 → 归因报告字典。"""
    diag = {x["url"]: x.get("diagnosis") or {} for x in diag_items or [] if isinstance(x, dict)}
    failed = fix.get("failed") or []
    attempts = fix.get("attempts") or []
    by_url = defaultdict(list)
    for a in attempts:
        by_url[a.get("url")].append(a)
    err_reason = {f.get("url"): str(f.get("reason", "")).split(":")[0] for f in failed}

    busy_urls = [u for u, aa in by_url.items() if any(a.get("error_code") == "CHANNEL_BUSY" for a in aa)]
    pure_busy = [u for u, aa in by_url.items() if aa and all(a.get("error_code") == "CHANNEL_BUSY" for a in aa)]
    no_patch_empty = [f.get("url") for f in failed
                      if str(f.get("reason", "")).startswith("NO_PATCH:EMPTY_RESULT")]
    verify_failed_last = Counter()
    for f in failed:
        if str(f.get("reason", "")).startswith("VERIFY_FAILED"):
            aa = by_url.get(f.get("url")) or []
            verify_failed_last[aa[-1].get("error_code") if aa else "NO_ATTEMPT"] += 1
    fixed = fix.get("fixed") or {}
    return {
        "failed_count": len(failed),
        "fixed_count": len(fixed),
        "channel_busy": {
            "any_attempt_busy_sources": len(busy_urls),
            "all_attempts_busy_sources": len(pure_busy),
            "diagnose_code_dist": dict(Counter(diag.get(u, {}).get("error_code") for u in busy_urls)),
            "failed_reason_dist": dict(Counter(err_reason.get(u, "FIXED_OR_OTHER") for u in busy_urls)),
        },
        "debug_ok_false_negative": {
            "failed_with_debug_ok": sum(1 for u in err_reason
                                        if u is not None and diag.get(u, {}).get("debug_ok") is True),
        },
        "no_patch_empty_result": {
            "count": len(no_patch_empty),
            "stage_dist": dict(Counter(diag.get(u, {}).get("stage") for u in no_patch_empty)),
            "subtype_dist": dict(Counter(diag.get(u, {}).get("subtype") for u in no_patch_empty)),
            "blocked_count": sum(1 for u in no_patch_empty if diag.get(u, {}).get("blocked")),
        },
        "verify_failed_last_error": dict(verify_failed_last),
        "failed_stage_dist": dict(Counter(diag.get(f.get("url"), {}).get("stage") for f in failed)),
        "fixed_rule_dist": dict(Counter((v or {}).get("rule") for v in fixed.values())),
        "failed_reason_dist": dict(Counter(str(f.get("reason", "")).split(":")[0] for f in failed)),
    }


def _print_report(r):
    def sec(title, obj):
        print("== %s ==" % title)
        print(json.dumps(obj, ensure_ascii=False, indent=1))
    print("failed=%d fixed=%d" % (r["failed_count"], r["fixed_count"]))
    for k in ("channel_busy", "debug_ok_false_negative", "no_patch_empty_result",
              "verify_failed_last_error", "failed_stage_dist", "fixed_rule_dist",
              "failed_reason_dist"):
        sec(k, r[k])


def main():
    p = argparse.ArgumentParser(description="精修失败归因分析")
    p.add_argument("--diagnose", required=True, help="diagnose.json")
    p.add_argument("--fix", required=True, help="fix_result.json")
    p.add_argument("--json-out", default="", help="可选：归因报告 JSON 输出路径")
    args = p.parse_args()

    diag = json.load(open(args.diagnose, encoding="utf-8-sig"))
    items = diag.get("items") if isinstance(diag, dict) else diag
    fix = json.load(open(args.fix, encoding="utf-8-sig"))
    report = analyze(items, fix)
    _print_report(report)
    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        print("SAVED", os.path.abspath(args.json_out))


if __name__ == "__main__":
    sys.exit(main())
