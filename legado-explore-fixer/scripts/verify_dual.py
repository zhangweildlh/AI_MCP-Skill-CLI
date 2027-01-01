# -*- coding: utf-8 -*-
"""阶段6（双服务最优路径）：三层终检，输出单一权威结论。

① 文件层：Web 全量实时比对 + URL 边界统计；
② 容器结构层：首行计数（不受截断影响）+ 逐源精确覆盖矩阵；
③ 内容层：抽样 debug_source 实测书籍总数>0（--content-check 必须保留）。
只输出技术字段，不输出任何书名或正文。

判定口径（纯函数 evaluate_verdict）：
- 文件层任一字段差异 > 0 → FILE_FIELD_DIFF；
- 通过源在目标容器分组存在缺失 → CONTAINER_MISSING；
- 开启内容层时：样本为空 CONTENT_EMPTY；样本未达 books>0 记 CONTENT_FAIL；
  拿不到书籍总数（书籍数缺失）单独记 CONTENT_UNJUDGED（同样不通过）；
- 无以上任一原因才判 PASS。

用法：
  python verify_dual.py --file "D:/x.json" \
      --detect _work/detect_result.json --retry _work/retry_focused.json \
      --container-group "<目标容器分组名>" --content-check \
      --out _work/verify_dual_result.json
"""
import argparse
from collections import Counter

from common import (dump_json, load_json, count_books, parse_kinds, kind_urls,
                    container_count, container_coverage, has_group,
                    url_boundary_report, note)
from mcp_client import MCP
from web_client import WebClient, USER_STATE_FIELDS


def evaluate_verdict(field_diff, missing, content_check, content_rows):
    """纯函数：由三层事实求单一权威结论，返回 (verdict, reasons)。"""
    reasons = []
    if field_diff and any(v > 0 for v in field_diff.values()):
        reasons.append("FILE_FIELD_DIFF")
    if missing:
        reasons.append("CONTAINER_MISSING")
    if content_check:
        if not content_rows:
            reasons.append("CONTENT_EMPTY")
        else:
            if any(r.get("outcome") == "FAIL" for r in content_rows):
                reasons.append("CONTENT_FAIL")
            if any(r.get("outcome") == "UNJUDGED" for r in content_rows):
                reasons.append("CONTENT_UNJUDGED")
    return ("PASS" if not reasons else "FAIL"), reasons


def content_outcome(book_count):
    if book_count is None:
        return "UNJUDGED"
    return "PASS" if book_count > 0 else "FAIL"


def main():
    p = argparse.ArgumentParser(description="阶段6：双服务三层终检")
    p.add_argument("--file", required=True, help="权威书源 JSON")
    p.add_argument("--detect", required=True, help="detect_result.json")
    p.add_argument("--retry", help="retry_focused.json / retry_result.json")
    p.add_argument("--append-result", help="append_verified.json（用于优先抽检新增源）")
    p.add_argument("--container-group", required=True, help="目标容器分组名")
    p.add_argument("--source-group", default="", help="书源分组名（用于文件分组统计）")
    p.add_argument("--content-check", action="store_true", help="执行内容层抽检")
    p.add_argument("--sample-size", type=int, default=10)
    p.add_argument("--timeout", type=int, default=25)
    p.add_argument("--web-url", default="", help="Web 服务基地址；缺省自动推导")
    p.add_argument("--out", help="结果输出路径")
    args = p.parse_args()

    local = load_json(args.file)
    if isinstance(local, dict):
        local = local.get("bookSources") or local.get("sources") or []
    detect = load_json(args.detect)
    retry = load_json(args.retry) if args.retry else []
    pass_urls = {r["url"] for r in detect if r.get("status") == "PASS"}
    pass_urls |= {r["url"] for r in retry if r.get("retry_status") == "PASS_BY_REORDER"}
    first_url = {r["url"]: r.get("kind_url") for r in detect}
    for r in retry:
        if r.get("retry_best"):
            first_url[r["url"]] = r["retry_best"]["url"]

    # 1. 文件层
    note("=== 1. 文件完整性 ===")
    web = WebClient(args.web_url)
    remote = web.get_book_sources()
    lm = {str(s.get("bookSourceUrl") or ""): s for s in local}
    rm = {str(s.get("bookSourceUrl") or ""): s for s in remote}
    common_urls = sorted(set(lm) & set(rm))
    fields = list(dict.fromkeys(
        ["exploreUrl", "ruleExplore", "bookSourceGroup", "enabled", "enabledExplore"] + list(USER_STATE_FIELDS)))
    diff = {k: sum(1 for u in common_urls if lm[u].get(k) != rm[u].get(k)) for k in fields}
    note("FILE_COUNT:", len(local), "WEB_TOTAL:", len(remote),
         "MISSING_IN_APP:", len(set(lm) - set(rm)), "FIELD_DIFF:", diff)
    note("URL_BOUNDARY:", url_boundary_report(local))
    if args.source_group:
        note("SOURCE_GROUP_MISMATCH:",
             sum(1 for s in local if str(s.get("bookSourceGroup") or "") != args.source_group))

    # 2. 容器结构层
    note("=== 2. 容器结构层（截断安全） ===")
    m = MCP()
    total = container_count(m)
    cov = container_coverage(m, sorted(pass_urls))
    covered = [u for u in sorted(pass_urls)
               if any(has_group(c.get("groupName"), args.container_group) for c in cov.get(u, []))]
    missing = sorted(pass_urls - set(covered))
    note("CONTAINER_TOTAL:", total, "PASS_IN_GROUP:", len(covered), "/", len(pass_urls))
    note("PASS_MISSING:", missing)
    note("CONTAINER_GROUP_DISTRIBUTION:", dict(Counter(
        c.get("groupName") for rows in cov.values() for c in rows)))

    # 3. 内容层抽检
    content = []
    if args.content_check:
        note("=== 3. 内容层抽检 ===")
        preferred = []
        if args.append_result:
            ar = load_json(args.append_result)
            preferred = [u for u in ar.get("candidates", []) if u in pass_urls]
        sample = list(dict.fromkeys(preferred + sorted(pass_urls)))[:args.sample_size]
        for u in sample:
            ku = first_url.get(u)
            if not ku:
                s = lm.get(u)
                if not s:
                    continue
                kinds, _ = parse_kinds(s, mcp=m)
                cu = kind_urls(kinds, u)
                ku = cu[0][1] if cu else ""
            if not ku:
                note("  SKIP", u, "NO_KIND_URL")
                content.append({"url": u, "books": None, "outcome": "UNJUDGED"})
                continue
            dr = m.call("debug_source", {"url": u, "key": "::" + ku,
                                         "timeoutSec": args.timeout}, retries=1)
            cnt = count_books(dr.get("text", ""))
            row = {"url": u, "books": cnt, "outcome": content_outcome(cnt)}
            content.append(row)
            note("  ", u, "books=", cnt, "->", row["outcome"])
        ok = sum(1 for c in content if c.get("outcome") == "PASS")
        unjudged = sum(1 for c in content if c.get("outcome") == "UNJUDGED")
        note("CONTENT_SAMPLE_PASS:", ok, "/", len(content), "UNJUDGED:", unjudged)
    else:
        ok = 0

    verdict, reasons = evaluate_verdict(diff, missing, args.content_check, content)
    conclusion = {
        "file": {"total": len(local), "web_total": len(remote),
                 "missing_in_app": len(set(lm) - set(rm)), "field_diff": diff,
                 "url_boundary": url_boundary_report(local)},
        "containers": {"total": total, "container_group": args.container_group,
                       "pass_total": len(pass_urls), "pass_covered": len(covered),
                       "pass_missing": missing},
        "content": {"sample_pass": ok, "sample_total": len(content), "rows": content,
                    "unjudged": sum(1 for c in content if c.get("outcome") == "UNJUDGED")},
        "verdict": verdict == "PASS",
        "verdict_reasons": reasons,
    }
    note("FINAL_VERDICT:", verdict, ("| " + ",".join(reasons)) if reasons else "")
    if args.out:
        dump_json(conclusion, args.out)
        note("SAVED:", args.out)
    if verdict != "PASS":
        raise SystemExit(4)


if __name__ == "__main__":
    main()
