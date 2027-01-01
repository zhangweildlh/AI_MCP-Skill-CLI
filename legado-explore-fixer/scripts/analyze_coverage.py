# -*- coding: utf-8 -*-
"""阶段5.2：精确容器覆盖分析（逐源 search=<主键>，突破 MCP 列表截断）。

不把 search 命中计数当作「目标分组覆盖」，而是解析每源返回的容器 groupName，
与 ExploreContainer.hasGroup 同口径（逗号分隔多组精确匹配）。
只输出技术字段，不输出任何书名或正文。

用法：
  python analyze_coverage.py --file "D:/x.json" \
      --detect _work/detect_result.json --retry _work/retry_focused.json \
      --group "<目标容器分组名>" --out _work/container_coverage.json
"""
import argparse
from collections import Counter

from common import dump_json, load_json, container_coverage, has_group, note
from mcp_client import MCP


def main():
    p = argparse.ArgumentParser(description="阶段5.2：精确容器覆盖分析")
    p.add_argument("--file", required=True, help="权威书源 JSON（源全集）")
    p.add_argument("--sources", help="sources.json；缺省取 --file")
    p.add_argument("--detect", required=True, help="detect_result.json")
    p.add_argument("--retry", help="retry_focused.json / retry_result.json")
    p.add_argument("--group", required=True, help="目标容器分组名")
    p.add_argument("--out", required=True, help="覆盖矩阵输出路径")
    args = p.parse_args()

    sources = load_json(args.sources or args.file)
    if isinstance(sources, dict):
        sources = sources.get("bookSources") or sources.get("sources") or []
    detect = load_json(args.detect)
    status = {r["url"]: r for r in detect}
    retry = load_json(args.retry) if args.retry else []
    retry_best = {r["url"]: r for r in retry if r.get("retry_status") == "PASS_BY_REORDER"}
    pass_urls = {r["url"] for r in detect if r.get("status") == "PASS"} | set(retry_best)

    urls = [str(s.get("bookSourceUrl") or "") for s in sources if s.get("bookSourceUrl")]
    m = MCP()
    cov = container_coverage(m, urls)
    rows = []
    for s in sources:
        u = str(s.get("bookSourceUrl") or "")
        d = status.get(u, {})
        cs = [{"id": c.get("id"), "groupName": c.get("groupName"),
               "enabled": c.get("enabled")} for c in cov.get(u, [])]
        rows.append({
            "bookSourceUrl": u,
            "enabledExplore": s.get("enabledExplore"),
            "group": s.get("bookSourceGroup"),
            "detect_status": d.get("status", "NOT_TESTED"),
            "detect_reason": d.get("reason", ""),
            "books": d.get("book_count", 0),
            "containers": cs,
        })

    dump_json(rows, args.out)
    covered = sum(1 for r in rows if r["containers"])
    pass_total = len(pass_urls)
    pass_in_group = sum(1 for u in pass_urls
                        if any(has_group(c.get("groupName"), args.group) for c in cov.get(u, [])))
    need_append = sorted(u for u in pass_urls
                         if not any(has_group(c.get("groupName"), args.group) for c in cov.get(u, [])))
    note("SOURCES:", len(rows), "COVERED:", covered, "UNCOVERED:", len(rows) - covered)
    note("DETECT_X_COVER:", dict(Counter((r["detect_status"], bool(r["containers"])) for r in rows)))
    note("CONTAINER_GROUPS:", dict(Counter(
        c.get("groupName") for r in rows for c in r["containers"])))
    note("VERIFIED_PASS:", pass_total, "PASS_IN_GROUP:", pass_in_group, "NEED_APPEND:", len(need_append))
    note("APPEND_URLS:", need_append)
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
