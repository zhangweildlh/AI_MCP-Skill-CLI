# -*- coding: utf-8 -*-
"""阶段2：聚焦多入口复测（按根因跳过站点侧不可修项，只输出技术字段）。

与 retry_entries.py 的差异：
- 按 --skip-reasons 过滤 NETWORK_RESET/EMPTY_DOWNLOAD_LINK/ERROR_PAGE/WAF_BLOCK 等
  站点拒绝项，避免对不可修源反复做多入口实测；
- 遇站点网络拒绝或人机校验立即终止该源后续入口；遇限流同样终止，避免继续撞击；
- 入口排序为通用启发式（真实分类页优先、首页/推荐后置），不针对任何站点；
- 控制台只打印 URL、入口序号、书数与根因，不打印分类标题或书名；
- 输出结构与 retry_entries.py 兼容（retry_status=PASS_BY_REORDER / STILL_FAIL）。

用法：
  python retry_focused.py --in _work/detect_result.json --sources _work/sources.json \
      --out _work/retry_focused.json --max-entries 4 --timeout 25 \
      --checkpoint-every 10 --max-seconds 3600
"""
import argparse
import re
import time
from collections import Counter

from common import (load_json, dump_json, parse_kinds, kind_urls, count_books,
                    root_cause, find_source, is_unfixable_reason, note,
                    add_progress_args, Progress)
from mcp_client import MCP

# 通用排序启发式（仅影响尝试顺序，不改变候选集合）
TITLE_HINTS_FIRST = ("分类", "排行", "全部", "列表", "最新", "书库", "完本")
URL_HINTS_FIRST = ("list", "category", "fenlei", "sort", "rank", "class", "booklist", "top")
URL_HINTS_LAST = ("/index", "/home", "/main")
TITLE_HINTS_LAST = ("首页", "推荐")
# 功能页/噪声标题：真机实证（废文网「我要签到」占据首入口）——这类入口不是书单页，
# 排到末尾仍保留可测（部分站的功能页也挂书单）
TITLE_HINTS_LAST += ("签到", "登录", "注册", "收藏", "书架", "充值", "会员", "帮助", "客服",
                     "反馈", "关于", "联系", "公告", "任务", "福利", "app下载", "客户端")
# 接口/静态资源类地址不像「可浏览的列表页」（吸收 iatneh _NON_PAGE_RE 思路）：
# 探测价值低于 HTML 列表页，排序靠后，但保留可测（部分接口直接返回 JSON 书单）
NON_PAGE_RE = re.compile(
    r"\.(?:json|js|css|png|jpe?g|gif|svg|ico|xml|txt)(?:$|\?)|"
    r"/api/|/ajax/|/proxy/", re.I)
# 命中即终止该源后续入口（站点拒绝/人机校验/限流，继续撞击无收益）
STOP_REASONS = ("RATE_LIMITED",)


def rank_entry(c):
    """入口排序键：真实分类页在前，接口/静态资源与首页/推荐在后；返回分值（越小越先试）。"""
    title = str(c[0] or "") if len(c) > 0 else ""
    url = str(c[1] or "").lower() if len(c) > 1 else ""
    score = 0
    if any(w in title for w in TITLE_HINTS_LAST):
        score += 2
    if any(w in title for w in TITLE_HINTS_FIRST):
        score -= 1
    if any(w in url for w in URL_HINTS_FIRST):
        score -= 1
    if any(w in url for w in URL_HINTS_LAST):
        score += 1
    if NON_PAGE_RE.search(url):
        score += 3
    return score


def order_entries(cands, max_entries):
    """稳定排序后截断：同分保持原 exploreUrl 声明顺序。"""
    ordered = sorted(cands, key=rank_entry)
    return ordered[:max_entries] if max_entries and max_entries > 0 else ordered


def main():
    p = argparse.ArgumentParser(description="阶段2：聚焦多入口复测（跳过站点侧不可修）")
    p.add_argument("--in", dest="inp", required=True, help="detect_result.json")
    p.add_argument("--sources", required=True, help="sources.json")
    p.add_argument("--out", required=True, help="复测结果输出路径")
    p.add_argument("--max-entries", type=int, default=4)
    p.add_argument("--timeout", type=int, default=25)
    p.add_argument("--eval-timeout", type=int, default=45)
    p.add_argument("--skip-reasons", nargs="+",
                   default=["NETWORK_RESET", "EMPTY_DOWNLOAD_LINK", "ERROR_PAGE",
                            "BAD_URL_SCHEME", "WAF_BLOCK"],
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
        cands = order_entries(cands, args.max_entries)
        best = None
        reasons = []
        tried = 0
        for ti, (title, ku) in enumerate(cands, 1):
            tried = ti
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
            if is_unfixable_reason(reason) or reason in STOP_REASONS:
                break
            time.sleep(args.pause)
        rec = dict(r)
        rec["entries_tested"] = tried
        rec["retry_best"] = best
        rec["retry_reasons"] = sorted(set(reasons))
        rec["retry_status"] = "PASS_BY_REORDER" if best else "STILL_FAIL"
        out.append(rec)
        prog.tick(len(out), {"last_status": rec["retry_status"]})
    prog.done()
    dump_json(out, args.out)
    note("RETRY_FOCUSED_SUMMARY:", dict(Counter(x["retry_status"] for x in out)))
    note("RETRY_FOCUSED_REASONS:", dict(Counter(
        reason for x in out for reason in (x.get("retry_reasons") or []))))
    note("PASS_BY_REORDER_URLS:", [x["url"] for x in out if x["retry_status"] == "PASS_BY_REORDER"])
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
