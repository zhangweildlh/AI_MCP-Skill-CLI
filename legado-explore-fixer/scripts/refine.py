# -*- coding: utf-8 -*-
"""阶段3.2：逐站精修实测。对每源逐个候选：save_source 写入 -> debug_source 实测 ->
书籍总数>0 即采用；全失败回滚原规则。

候选来源：probe_dom.py 自动派生的 candidates，加上执行者补充的 extra_candidates
（人工读结构输出补的自定义候选；仍是结构驱动，不写死站点/书名）。

用法：python refine.py --in _work/candidates.json --sources _work/sources.json \
        --out _work/refine_result.json --timeout 35
"""
import json
import time

from mcp_client import MCP
from common import (load_json, dump_json, base_parser, count_books, find_source,
                    note, add_progress_args, Progress)


def main():
    p = base_parser("阶段3.2：逐站精修实测与回滚")
    p.add_argument("--pause", type=float, default=0.2)
    add_progress_args(p)
    args = p.parse_args()

    cands = load_json(args.inp)
    sources = load_json(args.sources)
    m = MCP()
    results = []
    prog = Progress(args, len(cands), "REFINE")
    for rec in cands:
        s = find_source(sources, rec["url"])
        if not s:
            print("MISSING_SOURCE:", rec.get("url"))
            continue
        name = rec["name"]
        url = rec["url"]
        test_url = rec.get("kind_url", "")
        orig = json.loads(json.dumps(s.get("ruleExplore") or {}))
        # 候选合并：自动派生 + 人工补充，去重
        pool = list(rec.get("candidates") or []) + list(rec.get("extra_candidates") or [])
        seen, uniq = set(), []
        for c in pool:
            key = json.dumps(c, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                seen.add(key)
                uniq.append(c)
        print(f"\n===== {name} | candidates={len(uniq)} | {test_url[:60]}")
        chosen = None
        tried = []
        for ci, rule in enumerate(uniq):
            ts = json.loads(json.dumps(s))
            ts["ruleExplore"] = rule
            wr = m.call("save_source", {"source": json.dumps(ts, ensure_ascii=False), "format": "json"})
            if wr.get("isError"):
                print(f"   C{ci} SAVE_FAIL")
                tried.append({"c": ci, "books": None, "rule": rule})
                continue
            time.sleep(args.pause)
            dr = m.call("debug_source", {"url": url, "key": "::" + test_url, "timeoutSec": args.timeout}, retries=2, backoff=1.5)
            cnt = count_books(dr.get("text", ""))
            tried.append({"c": ci, "books": cnt, "rule": rule})
            print(f"   C{ci} books={cnt} | {json.dumps(rule, ensure_ascii=False)[:80]}")
            if cnt is not None and cnt > 0:
                chosen = {"candidate_index": ci, "rule": rule, "books": cnt, "test_url": test_url}
                break
            time.sleep(args.pause)
        if chosen is None:
            rb = json.loads(json.dumps(s))
            rb["ruleExplore"] = orig
            m.call("save_source", {"source": json.dumps(rb, ensure_ascii=False), "format": "json"})
            print("   RESULT: STILL_FAIL (rolled back)")
        else:
            print(f"   RESULT: PASS books={chosen['books']}")
        results.append({"name": name, "url": url, "test_url": test_url,
                        "chosen": chosen, "orig_rule": orig, "tried": tried})
        prog.tick(len(results), {"last_status": "PASS" if chosen else "FAIL"})

    dump_json(results, args.out)
    prog.done()
    passed = sum(1 for r in results if r["chosen"])
    note(f"REFINE_SUMMARY: PASS={passed}/{len(results)}")
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
