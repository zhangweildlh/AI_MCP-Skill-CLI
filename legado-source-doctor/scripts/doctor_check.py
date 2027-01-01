# -*- coding: utf-8 -*-
"""阶段 2：真机五链路批量校验（MCP check_source 分片）+ 静态规则链合并 + 失效口径判定。

五链路定义：
  搜索 search / 详情 detail / 目录 toc / 正文 content / JS-规则-正则 rules
口径（重要）：仅发现规则为空或发现失效、而搜索与详情目录正文均正常者，判为「有效书源」，
不计入失效、不删除；核心四链路任一失效或规则链有确定性错误者判为「失效书源」；
未纳入任何批次返回结果的源判为「UNJUDGED 未判定」（不得当成有效）。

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
MISSING_RE = re.compile(r"未找到源[:：]\s*([^\s,，;；]+)")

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


def _unjudged(reason):
    links = {"search": None, "detail": None, "toc": None, "content": None,
             "rules": None, "discover_failed": False, "site": None}
    return links, {"status": "UNJUDGED", "failed_links": [], "discover_only": False,
                   "reason": reason}


def build_rows(items, bad, good, timed, lint_map):
    """把批次结果折算成逐源五行链路判定行（纯函数，便于回归）。

    关键约束：NEED_CHECK 且未被任何批次返回的源判 UNJUDGED，绝不默认为 VALID。
    """
    rows = []
    timed = set(timed or [])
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
            links, verdict = _unjudged("整批超时未判定")
            reason = "整批超时未判定"
        elif x.get("class") == "DEAD_SITE":
            links = {"search": False, "detail": False, "toc": False, "content": False,
                     "rules": True, "discover_failed": False, "site": False}
            verdict = judge_source_status(links)
            reason = "网络不可达: " + str(x.get("reason", ""))
        elif x.get("class") == "SKIPPED_PRIVATE":
            links = {"search": None, "detail": None, "toc": None, "content": None,
                     "rules": None, "discover_failed": False, "site": None}
            verdict = {"status": "SKIPPED", "failed_links": [], "discover_only": False,
                       "reason": "合规排除: " + str(x.get("reason", ""))}
            reason = x.get("reason", "")
        elif x.get("class") == "NEED_CHECK":
            links, verdict = _unjudged("批次未返回该源（未进入任何批次结果）")
            reason = "批次未返回该源"
        else:
            links = {"search": True, "detail": True, "toc": True, "content": True,
                     "rules": not bool(lint_errors), "discover_failed": False, "site": True}
            verdict = judge_source_status(links)
            reason = "静态校验错误: " + json.dumps(lint_errors, ensure_ascii=False)[:200]
        rows.append({"url": u, "prefilter_class": x.get("class"), "links": links,
                     "status": verdict["status"], "discover_only": verdict["discover_only"],
                     "reason": reason, "lint_errors": lint_errors})
    return rows


def replay_ckpt(lines):
    """从断点 JSONL 记录重建已完成批次结果（bad/good/timed/done），供 --resume 续跑使用。

    续跑必须回放历史批次，否则已校验过的源会因结果集为空被误判为 UNJUDGED。
    """
    bad, good, timed, done = {}, [], [], set()
    for ln in lines:
        ln = (ln or "").strip()
        if not ln:
            continue
        try:
            rec = json.loads(ln)
        except Exception:
            continue
        urls = rec.get("batch_urls") or []
        # 超时批次未取得结论，续跑时须允许退避重试；已确认的 bad/good/missing 才计入 done
        timed_urls = set(urls) if rec.get("timed_out") else set()
        done.update(u for u in urls if u not in timed_urls)
        done.update(rec.get("missing") or [])
        bad.update(rec.get("bad") or {})
        good.extend(rec.get("good") or [])
        if rec.get("timed_out"):
            timed.extend(urls)
    return {"bad": bad, "good": good, "timed": timed, "done": done}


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
    if isinstance(data, dict) and "items" in data and data["items"] \
            and isinstance(data["items"][0], dict) and "class" in data["items"][0]:
        items = data["items"]
    elif isinstance(data, dict) and "items" in data and data["items"]:
        items = [{"url": x.get("url") or x.get("bookSourceUrl"), "class": "NEED_CHECK", "reason": ""}
                 for x in data["items"]]
    else:
        raw = data if isinstance(data, list) else data.get("data", [])
        items = [{"url": str(s.get("bookSourceUrl")), "class": "NEED_CHECK", "reason": ""}
                 for s in raw if isinstance(s, dict)]
    lint_map = {}
    if args.lint_in and os.path.isfile(args.lint_in):
        lit = load_json(args.lint_in)
        key = "items"
        for x in lit.get(key, []):
            lint_map[x.get("url")] = x.get("errors", [])
    targets = [x["url"] for x in items if x.get("class") == "NEED_CHECK"]
    note("CHECK_TARGETS %d (prefilter total %d)" % (len(targets), len(items)))

    ckpt = args.out + ".jsonl"
    resume = {"bad": {}, "good": [], "timed": [], "done": set()}
    if args.resume and os.path.exists(ckpt):
        with open(ckpt, encoding="utf-8") as f:
            resume = replay_ckpt(f)
        note("RESUME done=%d bad=%d good=%d timed=%d" % (
            len(resume["done"]), len(resume["bad"]), len(resume["good"]), len(resume["timed"])))
    todo = [u for u in targets if u not in resume["done"]]
    bad, good, timed, stats = dict(resume["bad"]), list(resume["good"]), list(resume["timed"]), []
    m = LegadoMCP(cfg) if todo else None
    t0 = time.time()
    batches = [todo[i:i + cfg["batch_size"]] for i in range(0, len(todo), cfg["batch_size"])]
    for idx, batch in enumerate(batches, 1):
        rec = {"batch_no": idx, "batch_urls": batch, "bad": {}, "good": [], "timed_out": False}
        try:
            r = m.call("check_source", {"urls": batch, "timeoutSec": cfg["check_timeout"],
                                        "keyword": cfg["keyword"]}, retries=1, backoff=2.0)
            txt = r.get("text", "")
            # App 对不存在源整批原子报错：一次性剔除全部缺失源后重试本批
            for _ in range(5):
                missing = set(MISSING_RE.findall(txt))
                if not missing:
                    break
                rec["missing"] = sorted(missing)
                batch = [u for u in batch if u not in missing]
                rec["batch_urls"] = batch
                if not batch:
                    break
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

    rows = build_rows(items, bad, good, timed, lint_map)
    dist = dict(Counter(r["status"] for r in rows))
    invalid_reasons = dict(Counter(r["reason"].split("|")[0].strip() for r in rows
                                   if r["status"] == "INVALID"))
    dump_json({"total": len(rows), "status_dist": dist, "invalid_reasons": invalid_reasons,
               "batch_stats": stats, "timed_out_batches": len(set(timed)), "items": rows}, args.out)
    note("CHECK_DONE %s invalid=%d" % (dist, dist.get("INVALID", 0)))


if __name__ == "__main__":
    main()
