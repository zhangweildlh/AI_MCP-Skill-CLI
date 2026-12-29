# -*- coding: utf-8 -*-
"""阶段2：多入口复测。对非 PASS 源遍历全部分类入口，任一 PASS 即判入口错配
（把有效入口提到 exploreUrl 首位即可，无需改规则）；全入口失败才进阶段3精修。
只输出技术字段，不输出书名正文。

用法：python retry_entries.py --in _work/detect_result.json --sources _work/sources.json \
        --out _work/retry_result.json --max-entries 4
"""
import time

from mcp_client import MCP
from common import (load_json, dump_json, base_parser, parse_kinds, kind_urls,
                    count_books, root_cause, find_source, note, add_progress_args, Progress)


def rank_entry(c):
    """首页/推荐类入口后置，优先真实分类页。"""
    t = c[0]
    return 1 if any(w in t for w in ("首页", "推荐")) else 0


def main():
    p = base_parser("阶段2：多入口复测")
    p.add_argument("--max-entries", type=int, default=4, help="每源最多测试入口数")
    p.add_argument("--eval-timeout", type=int, default=60)
    p.add_argument("--pause", type=float, default=0.2)
    add_progress_args(p)
    args = p.parse_args()

    detect = load_json(args.inp)
    sources = load_json(args.sources)
    bad = [r for r in detect if r.get("status") != "PASS"]
    note("RETRY_TARGETS:", len(bad))

    m = MCP()
    out = []
    prog = Progress(args, len(bad), "RETRY")
    for r in bad:
        s = find_source(sources, r["url"])
        if not s:
            out.append({**r, "retry_status": "SOURCE_MISSING", "retry_best": None})
            prog.tick(len(out))
            continue
        kinds, fmt = parse_kinds(s, mcp=m, eval_timeout=args.eval_timeout)
        cands = kind_urls(kinds, r["url"])
        cands.sort(key=rank_entry)
        cands = cands[:args.max_entries]
        print(f"\n== {r['name']} | entries={len(cands)}")
        best = None
        reasons = []
        for title, ku in cands:
            dr = m.call("debug_source", {"url": r["url"], "key": "::" + ku, "timeoutSec": args.timeout}, retries=2, backoff=1.5)
            cnt = count_books(dr.get("text", ""))
            reason = root_cause(dr.get("text", ""))
            print(f"   [{title[:12]:12s}] books={cnt} reason={reason} {ku[:55]}")
            if cnt is not None and cnt > 0 and best is None:
                best = {"title": title, "url": ku, "books": cnt}
            if reason != "UNKNOWN":
                reasons.append(reason)
            time.sleep(args.pause)
        rec = dict(r)
        rec["retry_best"] = best
        rec["retry_reasons"] = sorted(set(reasons))
        rec["retry_status"] = "PASS_BY_REORDER" if best else "STILL_FAIL"
        out.append(rec)
        prog.tick(len(out), {"last_status": rec["retry_status"]})

    dump_json(out, args.out)
    prog.done()
    from collections import Counter
    note("RETRY_SUMMARY:", dict(Counter(x["retry_status"] for x in out)))
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
