# -*- coding: utf-8 -*-
"""阶段2：聚焦多入口复测（按根因跳过站点侧不可修项，只输出技术字段）。

与 retry_entries.py 的差异：
- 按 --skip-reasons 过滤 NETWORK_RESET/EMPTY_DOWNLOAD_LINK/ERROR_PAGE 等站点拒绝项，
  避免对不可修源反复做多入口实测；
- 遇站点网络拒绝立即终止该源后续入口；
- 控制台只打印 URL、入口序号、书数与根因，不打印分类标题或书名；
- 输出结构与 retry_entries.py 兼容（retry_status=PASS_BY_REORDER / STILL_FAIL）。

用法：
  python retry_focused.py --in _work/detect_result.json --sources _work/sources.json \
      --out _work/retry_focused.json --max-entries 4 --timeout 25 \
      --checkpoint-every 10 --max-seconds 3600
"""
import argparse
import time
from collections import Counter

from common import (load_json, dump_json, parse_kinds, kind_urls, count_books,
                    root_cause, find_source, is_unfixable_reason, note,
                    add_progress_args, Progress)
from mcp_client import MCP


def rank_entry(c):
    """首页/推荐类入口后置，优先真实分类页。"""
    t = c[0]
    return 1 if any(w in t for w in ("首页", "推荐")) else 0


def main():
    p = argparse.ArgumentParser(description="阶段2：聚焦多入口复测（跳过站点侧不可修）")
    p.add_argument("--in", dest="inp", required=True, help="detect_result.json")
    p.add_argument("--sources", required=True, help="sources.json")
    p.add_argument("--out", required=True, help="复测结果输出路径")
    p.add_argument("--max-entries", type=int, default=4)
    p.add_argument("--timeout", type=int, default=25)
    p.add_argument("--eval-timeout", type=int, default=45)
    p.add_argument("--skip-reasons", nargs="+",
                   default=["NETWORK_RESET", "EMPTY_DOWNLOAD_LINK", "ERROR_PAGE", "BAD_URL_SCHEME"],
                   help="根因命中即跳过复测（站点侧不可修）")
    p.add_argument("--pause", type=float, default=0.15)
    add_progress_args(p)
    args = p.parse_args()

    detect = load_json(args.inp)
    sources = load_json(args.sources)
    skip = set(args.skip_reasons)
    # 已 PASS 的源不复测；站点侧不可修的跳过；NO_KIND_URL 无入口可测
    targets = [r for r in detect
               if r.get("status") not in ("PASS", "NO_KIND_URL")
               and r.get("reason") not in skip]
    note("FOCUS_TARGETS:", len(targets), "(raw_non_pass=%d, skipped=%d)" %
         (sum(1 for r in detect if r.get("status") != "PASS"),
          sum(1 for r in detect if r.get("status") != "PASS" and r.get("reason") in skip)))

    m = MCP()
    out = []
    prog = Progress(args, len(targets), "RETRY_FOCUS")
    for r in targets:
        s = find_source(sources, r["url"])
        if not s:
            continue
        kinds, fmt = parse_kinds(s, mcp=m, eval_timeout=args.eval_timeout)
        cands = kind_urls(kinds, r["url"])
        cands.sort(key=rank_entry)
        cands = cands[:args.max_entries]
        best = None
        reasons = []
        for ti, (title, ku) in enumerate(cands, 1):
            dr = m.call("debug_source", {"url": r["url"], "key": "::" + ku,
                                         "timeoutSec": args.timeout}, retries=1, backoff=0.5)
            cnt = count_books(dr.get("text", ""))
            reason = root_cause(dr.get("text", ""))
            note("[%d/%d] %s entry=%d/%d books=%s reason=%s" %
                 (len(out) + 1, len(targets), r["url"][:48], ti, len(cands), cnt, reason))
            if cnt is not None and cnt > 0 and best is None:
                best = {"title": title, "url": ku, "books": cnt}
            if reason and reason != "UNKNOWN":
                reasons.append(reason)
            if is_unfixable_reason(reason):
                break
            time.sleep(args.pause)
        rec = dict(r)
        rec["retry_best"] = best
        rec["retry_reasons"] = sorted(set(reasons))
        rec["retry_status"] = "PASS_BY_REORDER" if best else "STILL_FAIL"
        out.append(rec)
        prog.tick(len(out), {"last_status": rec["retry_status"]})
    prog.done()
    dump_json(out, args.out)
    note("RETRY_FOCUSED_SUMMARY:", dict(Counter(x["retry_status"] for x in out)))
    note("PASS_BY_REORDER_URLS:", [x["url"] for x in out if x["retry_status"] == "PASS_BY_REORDER"])
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
