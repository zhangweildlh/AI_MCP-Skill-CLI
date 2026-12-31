# -*- coding: utf-8 -*-
"""阶段1：全量检测发现页能否解析出书籍（带 UNJUDGED 分桶与根因归一）。

对每源取 classify_explore 支持的首个分类 URL，用 debug_source(::URL) 实测书籍总数。
只有「拿到书籍总数且为 0」才判规则失效；拿不到计数（工具报错/日志无计数行）一律进
UNJUDGED 分桶，不冒充有效也不冒充失效。只输出技术字段，不输出任何书名正文。

用法：
  python detect.py --in _work/sources.json --out _work/detect_result.json --timeout 40 \
      --checkpoint-every 20 --max-seconds 3600 [--resume]
"""
import os
import time

from mcp_client import MCP
from common import (load_json, dump_json, base_parser, parse_kinds, kind_urls,
                    classify_detect_log, eligible, note, add_progress_args, Progress,
                    status_bucket, summarize_detect)


def main():
    p = base_parser("阶段1：全量发现解析检测")
    p.add_argument("--eval-timeout", type=int, default=60, help="eval_js 脚本求值超时秒")
    p.add_argument("--pause", type=float, default=0.2, help="每源间隔秒")
    p.add_argument("--resume", action="store_true", help="从已有 --out 结果续跑，跳过已完成 URL")
    add_progress_args(p)
    args = p.parse_args()

    sources = load_json(args.inp)
    targets = eligible(sources, require_rule=True)
    note("TARGETS:", len(targets), "(raw eligible=%d)" % len(eligible(sources)))

    done = {}
    if args.resume and args.out and os.path.exists(args.out):
        try:
            for row in load_json(args.out):
                if isinstance(row, dict) and row.get("url") and row.get("status"):
                    done[row["url"]] = row
        except Exception as e:
            note("RESUME_IGNORED:", type(e).__name__, str(e)[:80])
        note("RESUME_DONE:", len(done))

    m = None
    results = []
    prog = Progress(args, len(targets), "DETECT")
    for idx, s in enumerate(targets, 1):
        name = s.get("bookSourceName")
        url = s.get("bookSourceUrl")
        if url in done:
            results.append(done[url])
            prog.tick(idx)
            continue
        if m is None:
            m = MCP()
        kinds, fmt = parse_kinds(s, mcp=m, eval_timeout=args.eval_timeout)
        cands = kind_urls(kinds, url)
        title, test_url = cands[0] if cands else ("", "")
        row = {"i": idx, "name": name, "url": url, "fmt": fmt,
               "kinds_count": len(kinds), "kind_title": title, "kind_url": test_url}
        if not test_url:
            row.update({"status": "NO_KIND_URL", "bucket": "NO_ENTRY", "book_count": 0,
                        "reason": "NO_KIND_URL"})
            note(f"[{idx:03d}] {name} | {fmt} | NO_KIND_URL")
            results.append(row)
            prog.tick(idx)
            continue
        r = m.call("debug_source", {"url": url, "key": "::" + test_url,
                                    "timeoutSec": args.timeout}, retries=2, backoff=1.5)
        status, reason, cnt = classify_detect_log(r.get("text", ""), bool(r.get("isError")))
        row.update({"status": status, "bucket": status_bucket(status),
                    "book_count": cnt if cnt is not None else 0,
                    "reason": "" if status == "PASS" else reason})
        note(f"[{idx:03d}] {name} | {fmt} | {status} | books={cnt} | {test_url[:60]}")
        results.append(row)
        prog.tick(idx, {"last_status": status})
        time.sleep(args.pause)

    dump_json(results, args.out)
    prog.done()
    sm = summarize_detect(results)
    note("SUMMARY:", sm["status_dist"])
    note("BUCKETS:", sm["bucket_dist"])
    note("REASONS:", sm["reason_dist"])
    note("FORMATS:", sm["fmt_dist"])
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
