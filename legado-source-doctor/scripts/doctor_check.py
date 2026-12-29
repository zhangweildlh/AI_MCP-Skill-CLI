# -*- coding: utf-8 -*-
"""阶段 2：真机五链路批量校验（MCP check_source 分片）+ 静态规则链合并 + 失效口径判定。

五链路定义：
  搜索 search / 详情 detail / 目录 toc / 正文 content / JS-规则-正则 rules
口径（重要）：仅发现规则为空或发现失效、而搜索与详情目录正文均正常者，判为「有效书源」，
不计入失效、不删除；核心四链路任一失效或规则链有确定性错误者判为「失效书源」。

用法：
  python doctor_check.py --in prefilter.json --out check_result.json --batch-size 50
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (LegadoMCP, append_jsonl, dump_json, ensure_services,  # noqa: E402
                           judge_source_status, load_config, load_json, note)

BAD_RE = re.compile(r"^✗\s+.*?\((https?://[^)]+)\):\s*(.*)$")
GOOD_RE = re.compile(r"^✓\s+.*?\((https?://[^)]+)\)")

GROUP_TO_LINK = {
    "搜索失效": "search", "搜索链接规则为空": "search",
    "目录失效": "toc", "搜索目录失效": "toc", "发现目录失效": "toc",
    "正文失效": "content", "搜索正文失效": "content", "发现正文失效": "content",
    "js失效": "rules",
}
DISCOVER_GROUPS = ("发现失效", "发现规则为空")
SITE_GROUPS = ("网站失效", "校验超时", "timeout")


def parse_summary(text):
    bad, good = {}, []
    for line in text.splitlines():
        line = line.strip()
        m = BAD_RE.match(line)
        if m:
            bad[m.group(1)] = m.group(2).strip()
            continue
        m = GOOD_RE.match(line)
        if m:
            good.append(m.group(1))
    return bad, good


def links_from_reason(reason, lint_errors):
    """把 App 失效分组映射为五链路状态。"""
    groups = [g.strip() for g in re.split(r"[,，|]", reason) if g.strip()]
    links = {"search": True, "detail": True, "toc": True, "content": True,
             "rules": not lint_errors, "discover_failed": False, "site": True}
    for g in groups:
        if g in GROUP_TO_LINK:
            links[GROUP_TO_LINK[g]] = False
        elif g in DISCOVER_GROUPS:
            links["discover_failed"] = True
        elif any(g.startswith(s) for s in SITE_GROUPS):
            links["site"] = False
            links["search"] = False
    if not links["search"]:
        links["detail"] = False
    if not links["site"]:
        links["search"] = links["detail"] = links["toc"] = links["content"] = False
    return links


def main():
    p = argparse.ArgumentParser(description="真机五链路批量校验")
    p.add_argument("--in", dest="inp", required=True, help="prefilter.json 或书源集合 JSON")
    p.add_argument("--out", required=True)
    p.add_argument("--lint-in", default="", help="doctor_lint.py 输出，用于合并规则链")
    p.add_argument("--config", default=None)
    p.add_argument("--mcp-url", default=None)
    p.add_argument("--mcp-token", default=None)
    p.add_argument("--batch-size", type=int, default=None)
    p.add_argument("--check-timeout", type=int, default=None)
    p.add_argument("--keyword", default=None)
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()

    cfg = load_config(args)
    ensure_services(cfg)
    data = load_json(args.inp)
    if "items" in data and data["items"] and isinstance(data["items"][0], dict) and "class" in data["items"][0]:
        items = data["items"]
    else:
        items = [{"url": str(s.get("bookSourceUrl")), "class": "NEED_CHECK", "reason": ""}
                 for s in (data if isinstance(data, list) else data.get("data", []))]
    lint_map = {}
    if args.lint_in and os.path.isfile(args.lint_in):
        for x in load_json(args.lint_in).get("items", []):
            lint_map[x["url"]] = x.get("errors", [])
    targets = [x["url"] for x in items if x.get("class") == "NEED_CHECK"]
    note("CHECK_TARGETS %d (prefilter total %d)" % (len(targets), len(items)))

    ckpt = args.out + ".jsonl"
    done = set()
    if args.resume and os.path.exists(ckpt):
        with open(ckpt, encoding="utf-8") as f:
            for ln in f:
                try:
                    done.update(json.loads(ln).get("batch_urls", []))
                except Exception:
                    pass
    todo = [u for u in targets if u not in done]
    m = LegadoMCP(cfg)
    bad, good, timed, stats = {}, [], [], []
    t0 = time.time()
    batches = [todo[i:i + cfg["batch_size"]] for i in range(0, len(todo), cfg["batch_size"])]
    for idx, batch in enumerate(batches, 1):
        rec = {"batch_no": idx, "batch_urls": batch, "bad": {}, "good": [], "timed_out": False}
        try:
            r = m.call("check_source", {"urls": batch, "timeoutSec": cfg["check_timeout"],
                                        "keyword": cfg["keyword"]}, retries=1, backoff=2.0)
            txt = r.get("text", "")
            mm = re.search(r"未找到源:([^\s]+)", txt)
            if mm:  # App 侧整批原子报错：剔除不存在的源后重试本批
                rec["batch_urls"] = [u for u in batch if u != mm.group(1)]
                batch = rec["batch_urls"]
                r = m.call("check_source", {"urls": batch, "timeoutSec": cfg["check_timeout"],
                                            "keyword": cfg["keyword"]}, retries=1, backoff=2.0)
                txt = r.get("text", "")
            b, g = parse_summary(txt)
            rec["bad"], rec["good"] = b, g
            rec["timed_out"] = ("整批超时" in txt) or (r.get("isError") and not b and not g)
        except Exception as e:
            rec["timed_out"] = True
            rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:160])
        bad.update(rec["bad"])
        good.extend(rec["good"])
        if rec["timed_out"]:
            timed.extend(rec["batch_urls"])
        stats.append({"batch_no": idx, "size": len(rec["batch_urls"]), "bad": len(rec["bad"]),
                      "good": len(rec["good"]), "timed_out": rec["timed_out"]})
        append_jsonl(rec, ckpt)
        note("BATCH %d/%d size=%d bad=%d good=%d timeout=%s elapsed=%.0fs" %
             (idx, len(batches), len(rec["batch_urls"]), len(rec["bad"]), len(rec["good"]),
              rec["timed_out"], time.time() - t0))

    # 汇总五链路判定
    rows = []
    for x in items:
        u = x["url"]
        lint_errors = lint_map.get(u, [])
        if u in bad:
            links = links_from_reason(bad[u], lint_errors)
            verdict = judge_source_status(links)
            reason = bad[u]
        elif u in good:
            links = {"search": True, "detail": True, "toc": True, "content": True,
                     "rules": not lint_errors, "discover_failed": False, "site": True}
            verdict = judge_source_status(links)
            reason = ""
        elif u in timed:
            links = {"search": False, "detail": False, "toc": False, "content": False,
                     "rules": not bool(lint_errors), "discover_failed": False, "site": False}
            verdict = judge_source_status(links)
            reason = "整批超时未判定"
        else:
            if x.get("class") == "DEAD_SITE":
                links = {"search": False, "detail": False, "toc": False, "content": False,
                         "rules": True, "discover_failed": False, "site": False}
                verdict = judge_source_status(links)
                reason = "网络不可达: " + x.get("reason", "")
            elif x.get("class") == "SKIPPED_PRIVATE":
                links = {"search": None, "detail": None, "toc": None, "content": None,
                         "rules": None, "discover_failed": False, "site": None}
                verdict = {"status": "SKIPPED", "failed_links": [], "discover_only": False,
                           "reason": "合规排除: " + x.get("reason", "")}
                reason = x.get("reason", "")
            else:
                links = {"search": True, "detail": True, "toc": True, "content": True,
                         "rules": not bool(lint_errors), "discover_failed": False, "site": True}
                verdict = judge_source_status(links)
                reason = "静态校验错误: " + json.dumps(lint_errors, ensure_ascii=False)[:200]
        rows.append({"url": u, "prefilter_class": x.get("class"), "links": links,
                     "status": verdict["status"], "discover_only": verdict["discover_only"],
                     "reason": reason, "lint_errors": lint_errors})
    dump_json({"total": len(rows),
               "status_dist": dict(Counter(r["status"] for r in rows)),
               "invalid_reasons": dict(Counter(r["reason"].split("|")[0].strip() for r in rows
                                               if r["status"] == "INVALID")),
               "batch_stats": stats, "timed_out_batches": len(timed),
               "items": rows}, args.out)
    note("CHECK_DONE %s invalid=%d" % (dict(Counter(r["status"] for r in rows)),
                                       sum(1 for r in rows if r["status"] == "INVALID")))


if __name__ == "__main__":
    main()
