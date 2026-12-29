# -*- coding: utf-8 -*-
"""阶段1：全量检测发现页能否解析出书籍。
对每源取 classify_explore 支持的首个分类 URL，用 debug_source(::URL) 实测书籍总数。
只输出技术字段，剥除文本节点，不输出任何书名正文。

用法：python detect.py --in _work/sources.json --out _work/detect_result.json --timeout 40
"""
import time
from collections import Counter

from mcp_client import MCP
from common import (load_json, dump_json, base_parser, parse_kinds, kind_urls,
                    count_books, root_cause, eligible, note, add_progress_args, Progress)


def main():
    p = base_parser("阶段1：全量发现解析检测")
    p.add_argument("--eval-timeout", type=int, default=60, help="eval_js 脚本求值超时秒")
    p.add_argument("--pause", type=float, default=0.2, help="每源间隔秒")
    add_progress_args(p)
    args = p.parse_args()

    sources = load_json(args.inp)
    targets = eligible(sources, require_rule=True)
    note("TARGETS:", len(targets), "(raw eligible=%d)" % len(eligible(sources)))

    m = MCP()
    results = []
    prog = Progress(args, len(targets), "DETECT")
    for idx, s in enumerate(targets, 1):
        name = s.get("bookSourceName")
        url = s.get("bookSourceUrl")
        kinds, fmt = parse_kinds(s, mcp=m, eval_timeout=args.eval_timeout)
        cands = kind_urls(kinds, url)
        title, test_url = cands[0] if cands else ("", "")
        row = {"i": idx, "name": name, "url": url, "fmt": fmt,
               "kinds_count": len(kinds), "kind_title": title, "kind_url": test_url}
        if not test_url:
            row.update({"status": "NO_KIND_URL", "book_count": 0})
            note(f"[{idx:03d}] {name} | {fmt} | NO_KIND_URL")
            results.append(row)
            prog.tick(idx)
            continue
        r = m.call("debug_source", {"url": url, "key": "::" + test_url, "timeoutSec": args.timeout}, retries=2, backoff=1.5)
        cnt = count_books(r.get("text", ""))
        if r.get("isError") and cnt is None:
            status = "TOOL_ERROR"
        elif cnt is None:
            status = "NO_RESULT"
        elif cnt > 0:
            status = "PASS"
        else:
            status = "FAIL"
        row.update({"status": status, "book_count": cnt if cnt is not None else 0,
                    "reason": root_cause(r.get("text", "")) if status != "PASS" else ""})
        note(f"[{idx:03d}] {name} | {fmt} | {status} | books={cnt} | {test_url[:60]}")
        results.append(row)
        prog.tick(idx, {"last_status": status})
        time.sleep(args.pause)

    dump_json(results, args.out)
    prog.done()
    note("SUMMARY:", dict(Counter(r["status"] for r in results)))
    note("FORMATS:", dict(Counter(r["fmt"] for r in results)))
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
