# -*- coding: utf-8 -*-
"""发现链路汇总报告（纯函数 + Markdown 渲染）：把各阶段产物汇总为单一可审计报告。

内容：数量守恒（书源总数 = 各检测分桶之和 + 未检测）、检测状态/分桶/根因分布、
多入口复测结果、精修结果、容器覆盖与追加台账、终检结论与容器诊断分布、证据链完整率。
只输出技术计数与 URL，不输出任何书名或正文。

用法：
  python explore_report.py --sources _work/sources.json --detect _work/detect_result.json \
      --retry _work/retry_focused.json --refine _work/refine_result.json \
      --append _work/append_verified.json --verify _work/verify_dual_result.json \
      --diagnosis _work/container_diagnosis.json --out _work/report.json --md _work/report.md
"""
import argparse
import json
from collections import Counter

from common import dump_json, load_json, note, status_bucket

RETRY_PASS = "PASS_BY_REORDER"


def _rows(data, keys=("url",)):
    if not data:
        return []
    if isinstance(data, dict):
        data = data.get("data") or data.get("items") or []
    if not isinstance(data, list):
        return []
    out = []
    for r in data:
        if isinstance(r, dict) and any(r.get(k) for k in keys):
            out.append(r)
    return out


def build_report(sources=None, detect=None, retry=None, refine=None, append=None,
                 verify=None, diagnosis=None):
    """汇总报告（纯函数）。缺省参数均可为 None。"""
    src = _rows(sources, keys=("bookSourceUrl",))
    total_sources = len(src) if src else None
    det = _rows(detect)
    buckets = Counter(status_bucket(r.get("status")) for r in det)
    status_dist = Counter(r.get("status") for r in det)
    reason_dist = Counter((r.get("reason") or "PASS") for r in det)
    fmt_dist = Counter(r.get("fmt") for r in det)

    ret = _rows(retry)
    retry_status = Counter(r.get("retry_status") for r in ret)
    retry_reasons = Counter(reason for r in ret for reason in (r.get("retry_reasons") or []))
    verified_pass = buckets.get("PASS", 0) + retry_status.get(RETRY_PASS, 0)

    ref = _rows(refine)
    refine_pass = sum(1 for r in ref if r.get("chosen"))
    refine_fail = len(ref) - refine_pass
    rollback_failed = sum(1 for r in ref
                          if (r.get("rollback") or {}).get("needed")
                          and (r.get("rollback") or {}).get("ok") is False)

    app = _rows(append)
    app_summary = {}
    if app or (isinstance(append, dict) and append):
        a = append if isinstance(append, dict) else {}
        app_summary = {
            "dry_run": a.get("dry_run"),
            "verified_pass_pool": a.get("verified_pass_pool"),
            "admitted": len(a.get("admitted") or []) if isinstance(a.get("admitted"), list) else a.get("admitted"),
            "rejected": len(a.get("rejected") or []),
            "reject_dist": a.get("reject_dist") or dict(Counter(
                str(x.get("reason", "")).split(":")[0] for x in (a.get("rejected") or [])
                if isinstance(x, dict))),
            "candidates": len(a.get("candidates") or []) if isinstance(a.get("candidates"), list) else a.get("candidates"),
            "added": a.get("added"),
            "delta_match": a.get("delta_match"),
        }

    ver = verify if isinstance(verify, dict) else {}
    verify_summary = {}
    if ver:
        cont = ver.get("containers") or {}
        verify_summary = {
            "verdict": ver.get("verdict"),
            "reasons": ver.get("verdict_reasons") or [],
            "pass_total": cont.get("pass_total"),
            "pass_covered": cont.get("pass_covered"),
            "pass_missing": len(cont.get("pass_missing") or []),
            "content": {
                "sample_total": (ver.get("content") or {}).get("sample_total"),
                "sample_pass": (ver.get("content") or {}).get("sample_pass"),
                "unjudged": (ver.get("content") or {}).get("unjudged", 0),
            },
            "field_diff": (ver.get("file") or {}).get("field_diff") or {},
            "missing_in_app": (ver.get("file") or {}).get("missing_in_app"),
        }

    diag = diagnosis if isinstance(diagnosis, dict) else {}
    diag_summary = {}
    if diag:
        items = diag.get("items") or []
        diag_summary = {
            "diagnosed": len(items),
            "failure_code": dict(Counter(x.get("failure_code") for x in items)),
            "repair_action": dict(Counter(x.get("repair_action") for x in items)),
            "stability": dict(Counter(x.get("stability") for x in items)),
        }

    # 数量守恒：总数 = 各检测分桶之和 + 未检测；不允许用 max(0,...) 掩盖重复/多检
    bucket_total = sum(buckets.values())
    not_tested = None
    if total_sources is not None:
        not_tested = total_sources - len(det)
    conservation = {
        "total_sources": total_sources,
        "detected": len(det),
        "pass": buckets.get("PASS", 0),
        "fail": buckets.get("FAIL", 0),
        "no_entry": buckets.get("NO_ENTRY", 0),
        "unjudged": buckets.get("UNJUDGED", 0),
        "not_tested": not_tested,
        "balanced": (total_sources is None) or
                    (bucket_total == len(det) and not_tested >= 0 and
                     bucket_total + not_tested == total_sources),
    }

    # 证据链：检测行是否同时具备状态与（非 PASS 时）根因
    evidence_total = len(det)
    evidence_complete = sum(1 for r in det
                            if r.get("status") and (r.get("status") == "PASS" or r.get("reason")))
    return {
        "conservation": conservation,
        "detect": {
            "status_dist": dict(status_dist),
            "bucket_dist": dict(buckets),
            "reason_dist": dict(reason_dist),
            "fmt_dist": dict(fmt_dist),
            "bucket_total": bucket_total,
        },
        "retry": {
            "total": len(ret),
            "status_dist": dict(retry_status),
            "reason_dist": dict(Counter({k: v for k, v in retry_reasons.items() if k})),
            "verified_pass": verified_pass,
        },
        "refine": {
            "total": len(ref),
            "pass": refine_pass,
            "fail": refine_fail,
            "rollback_failed": rollback_failed,
        },
        "append": app_summary,
        "verify": verify_summary,
        "diagnosis": diag_summary,
        "evidence": {
            "total": evidence_total,
            "complete": evidence_complete,
            "complete_ratio": round(evidence_complete / evidence_total, 4) if evidence_total else None,
        },
    }


def _table(d, limit=20):
    if not d:
        return "- （无）"
    lines = []
    for k, v in sorted(d.items(), key=lambda x: (-(x[1] if isinstance(x[1], (int, float)) else 0), str(x[0])))[:limit]:
        lines.append("| `%s` | %s |" % (k, v))
    return "\n".join(["| 项 | 数量 |", "|---|---|"] + lines)


def render_md(rep):
    """把汇总结构渲染为 Markdown（供人工审阅/归档）。"""
    c = rep["conservation"]
    d = rep["detect"]
    lines = [
        "# 发现链路体检与治理报告",
        "",
        "> 只含技术计数与分布；不含书名、正文等文本内容。",
        "",
        "## 1. 数量守恒",
        "",
        "| 项 | 数量 |",
        "|---|---|",
        "| 书源总数 | %s |" % c["total_sources"],
        "| 已检测 | %s |" % c["detected"],
        "| 通过 PASS | %s |" % c["pass"],
        "| 规则失效 FAIL | %s |" % c["fail"],
        "| 无可用入口 NO_ENTRY | %s |" % c["no_entry"],
        "| 未判定 UNJUDGED | %s |" % c["unjudged"],
        "| 未检测 NOT_TESTED | %s |" % c["not_tested"],
        "| 守恒等式成立 | %s |" % ("是" if c["balanced"] else "否"),
        "",
        "守恒等式：书源总数 = 通过 + 规则失效 + 无可用入口 + 未判定 + 未检测。",
        "",
        "## 2. 检测分布",
        "",
        "### 2.1 状态",
        "",
        _table(d["status_dist"]),
        "",
        "### 2.2 分桶",
        "",
        _table(d["bucket_dist"]),
        "",
        "### 2.3 根因",
        "",
        _table(d["reason_dist"]),
        "",
        "### 2.4 入口格式",
        "",
        _table(d["fmt_dist"]),
        "",
        "## 3. 多入口复测",
        "",
        "总数 %d；通过入口重排 %d；已验证通过合计 %d。" % (
            rep["retry"]["total"], rep["retry"]["status_dist"].get(RETRY_PASS, 0),
            rep["retry"]["verified_pass"]),
        "",
        _table(rep["retry"]["status_dist"]),
        "",
        "## 4. 规则精修",
        "",
        "候选实测总数 %d；通过 %d；未通过 %d；回滚失败 %d。" % (
            rep["refine"]["total"], rep["refine"]["pass"], rep["refine"]["fail"],
            rep["refine"]["rollback_failed"]),
        "",
        "## 5. 容器追加",
        "",
    ]
    if rep["append"]:
        a = rep["append"]
        lines += [
            "验证池 %s；准入 %s；拒绝 %s；待追加 %s；新增 %s；增量匹配 %s。" % (
                a.get("verified_pass_pool"), a.get("admitted"), a.get("rejected"),
                a.get("candidates"), a.get("added"), a.get("delta_match")),
            "",
            _table(a.get("reject_dist") or {}),
        ]
    else:
        lines.append("- （未提供追加台账）")
    lines += ["", "## 6. 三层终检", ""]
    if rep["verify"]:
        v = rep["verify"]
        lines += [
            "- 结论：**%s**" % ("PASS" if v.get("verdict") else "FAIL"),
            "- 原因：%s" % (",".join(v.get("reasons") or []) or "无"),
            "- 通过源覆盖：%s/%s（缺失 %s）" % (v.get("pass_covered"), v.get("pass_total"),
                                          v.get("pass_missing")),
            "- 内容层抽检：%s/%s（未判定 %s）" % (
                (v.get("content") or {}).get("sample_pass"),
                (v.get("content") or {}).get("sample_total"),
                (v.get("content") or {}).get("unjudged")),
            "",
            _table(v.get("field_diff") or {}),
        ]
    else:
        lines.append("- （未提供终检结果）")
    lines += ["", "## 7. 容器诊断", ""]
    if rep["diagnosis"]:
        lines += [
            "已诊断 %s；" % rep["diagnosis"].get("diagnosed"),
            "",
            _table(rep["diagnosis"].get("failure_code") or {}),
            "",
            _table(rep["diagnosis"].get("repair_action") or {}),
            "",
            _table(rep["diagnosis"].get("stability") or {}),
        ]
    else:
        lines.append("- （未提供诊断结果）")
    ev = rep["evidence"]
    lines += [
        "",
        "## 8. 证据链完整率",
        "",
        "检测行 %s 条，状态与根因齐全 %s 条，完整率 %s。" % (
            ev["total"], ev["complete"], ev["complete_ratio"]),
        "",
    ]
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="发现链路汇总报告")
    p.add_argument("--sources", help="sources.json（书源全集）")
    p.add_argument("--detect", help="detect_result.json")
    p.add_argument("--retry", help="retry_focused.json")
    p.add_argument("--refine", help="refine_result.json")
    p.add_argument("--append", help="append_verified.json / append_result.json")
    p.add_argument("--verify", help="verify_dual_result.json")
    p.add_argument("--diagnosis", help="container_diagnosis.json")
    p.add_argument("--out", help="报告 JSON 输出路径")
    p.add_argument("--md", help="报告 Markdown 输出路径")
    args = p.parse_args()

    rep = build_report(
        sources=load_json(args.sources) if args.sources else None,
        detect=load_json(args.detect) if args.detect else None,
        retry=load_json(args.retry) if args.retry else None,
        refine=load_json(args.refine) if args.refine else None,
        append=load_json(args.append) if args.append else None,
        verify=load_json(args.verify) if args.verify else None,
        diagnosis=load_json(args.diagnosis) if args.diagnosis else None,
    )
    c = rep["conservation"]
    note("CONSERVATION:", json.dumps(c, ensure_ascii=False))
    note("BUCKETS:", rep["detect"]["bucket_dist"])
    note("VERIFIED_PASS:", rep["retry"]["verified_pass"])
    note("CONSERVATION_OK:", c["balanced"])
    if args.out:
        dump_json(rep, args.out)
        note("SAVED:", args.out)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_md(rep))
        note("SAVED:", args.md)


if __name__ == "__main__":
    main()
