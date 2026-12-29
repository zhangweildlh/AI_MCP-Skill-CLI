# -*- coding: utf-8 -*-
"""阶段5.1：文件 -> APP 同步。用纯 save_source 覆盖 ruleExplore/exploreUrl
（用户态字段由 App 保留；不用 delete_sources 重建主键，避免破坏容器引用）。

用法：python sync_to_app.py --file "D:/x.json" [--only-changed --refine _work/refine_result.json \
        --retry _work/retry_result.json] [--url 单个URL] --out _work/sync_result.json
"""
import json
import time

from mcp_client import MCP
from common import load_json, dump_json


def main():
    import argparse
    p = argparse.ArgumentParser(description="阶段5.1：文件同步到 APP（save_source 覆盖）")
    p.add_argument("--file", required=True)
    p.add_argument("--only-changed", action="store_true", help="仅同步有变更的源（默认行为）")
    p.add_argument("--all", action="store_true", help="显式全量同步（风险高：覆盖全部源规则字段）")
    p.add_argument("--dry-run", action="store_true", help="只列出拟同步源，不写 APP")
    p.add_argument("--refine", help="refine_result.json（配合 --only-changed）")
    p.add_argument("--retry", help="retry_result.json（配合 --only-changed）")
    p.add_argument("--url", help="只同步指定 bookSourceUrl（单源）")
    p.add_argument("--pause", type=float, default=0.15)
    p.add_argument("--out", help="结果输出路径")
    args = p.parse_args()

    data = load_json(args.file)
    by_url = {s.get("bookSourceUrl"): s for s in data}
    if args.url:
        targets = [by_url[args.url]] if args.url in by_url else []
    elif args.all:
        targets = list(data)
    else:
        # 默认仅变更源：未提供变更清单时不写 APP，避免全量覆盖
        urls = set()
        if args.refine:
            urls |= {r["url"] for r in load_json(args.refine) if r.get("chosen")}
        if args.retry:
            urls |= {r["url"] for r in load_json(args.retry) if r.get("retry_status") == "PASS_BY_REORDER"}
        targets = [s for s in data if s.get("bookSourceUrl") in urls]

    print("SYNC_TARGETS:", len(targets))
    if args.dry_run:
        print("DRY_RUN: 未写入。拟同步源数:", len(targets))
        return
    if not targets:
        print("NO_CHANGES: 无变更源。如确需全量覆盖请显式加 --all")
        return
    m = MCP()
    updated = failed = 0
    rows = []
    for s in targets:
        w = m.call("save_source", {"source": json.dumps(s, ensure_ascii=False), "format": "json"})
        ok = not w.get("isError")
        print(f"  {'OK' if ok else 'FAIL'}: {s.get('bookSourceName')}" +
              ("" if ok else " | " + w.get("text", "")[:70]))
        updated += ok
        failed += (not ok)
        rows.append({"url": s.get("bookSourceUrl"), "name": s.get("bookSourceName"), "ok": ok})
        time.sleep(args.pause)
    print(f"SYNC_SUMMARY: updated={updated} failed={failed}")
    if args.out:
        dump_json(rows, args.out)
        print("SAVED:", args.out)


if __name__ == "__main__":
    main()
