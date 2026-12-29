# -*- coding: utf-8 -*-
"""阶段3.1：DOM 逆向探测 + 候选 ruleExplore 自动生成（通用核心）。
在 App JS 环境抓分类页 HTML，统计重复容器，按结构派生候选规则，不写死任何站点。
只输出标签/class/href 结构，剥除文本节点。

派生策略（通用）：
  - 统计重复出现的 (tag.class) 块级容器；
  - 对每个容器，找出其内 <a> 的 href 模式与文本/属性位置；
  - 生成候选：bookList=容器选择器，name/bookUrl 用常见组合；
  - 额外提供 @css: 前缀候选（对含 JS 规则失效的站更稳）。

用法：python probe_dom.py --in _work/retry_result.json --sources _work/sources.json \
        --out _work/candidates.json --html-limit 90000
"""
import re
import time
from collections import Counter, defaultdict

from mcp_client import MCP
from common import (load_json, dump_json, base_parser, parse_kinds, kind_urls,
                    find_source, extract_eval_result, note, add_progress_args, Progress)


def strip_text(s):
    return re.sub(r">[^<>]+<", "><", s)


def pick_kind_url(s, m, eval_timeout):
    kinds, _ = parse_kinds(s, mcp=m, eval_timeout=eval_timeout)
    cands = kind_urls(kinds, s.get("bookSourceUrl"))
    if not cands:
        return "", []
    cands.sort(key=lambda c: 1 if any(w in c[0] for w in ("首页", "推荐")) else 0)
    return cands[0][1], [u for _, u in cands]


def derive_candidates(html, book_url_pattern=None):
    """从 HTML 结构派生候选 ruleExplore 列表（去重，最多 8 个）。"""
    cands = []
    seen = set()

    def add(book_list, name, book_url):
        key = (book_list, name, book_url)
        if key not in seen:
            seen.add(key)
            cands.append({"bookList": book_list, "name": name, "bookUrl": book_url})

    # 1) 统计重复块级 (tag.class)
    blocks = Counter()
    for mt in re.finditer(r'<(div|ul|ol|table|tbody|tr|li|dl)\b([^>]*)>', html, re.I):
        cm = re.search(r'class=["\']([^"\']+)["\']', mt.group(2), re.I)
        cls = cm.group(1).split()[0] if cm else ""
        key = mt.group(1).lower() + ("." + cls if cls else "")
        blocks[key] += 1
    repeated = [(k, n) for k, n in blocks.most_common(12) if n >= 3 and k not in ("div.", "li.", "ul.")]

    # 2) 找含详情链接的 <a> 的 class/title 情况
    a_classes = Counter()
    for mt in re.finditer(r'<a\b([^>]*)>', html, re.I):
        cm = re.search(r'class=["\']([^"\']+)["\']', mt.group(1), re.I)
        if cm:
            a_classes[cm.group(1).split()[0]] += 1

    # 3) 派生：标签选择器 + 属性组合
    for tag_cls, _ in repeated[:6]:
        tag, _, cls = tag_cls.partition(".")
        # 容器取子 a
        add(f"{tag_cls}@a", "a@text", "a@href")
        add(f"{tag_cls}@a", "img@alt", "a@href")
        add(f"{tag_cls}@a", "a@title", "a@href")
        add(f"@css: .{cls}" if cls else tag_cls, "@css: a@text", "@css: a@href")

    # 4) 常见 <a class> 作为列表项
    for ac, _ in a_classes.most_common(4):
        if ac and not ac.startswith("nav"):
            add(f"a.{ac}@", "a@text", "a@href")

    return cands[:8]


def main():
    p = base_parser("阶段3.1：DOM 探测与候选规则自动生成")
    p.add_argument("--html-limit", type=int, default=90000)
    p.add_argument("--eval-timeout", type=int, default=60)
    p.add_argument("--pause", type=float, default=0.2)
    add_progress_args(p)
    args = p.parse_args()

    retry = load_json(args.inp)
    sources = load_json(args.sources)
    targets = [r for r in retry if r.get("retry_status") == "STILL_FAIL"]
    note("PROBE_TARGETS:", len(targets))

    m = MCP()
    out = []
    prog = Progress(args, len(targets), "PROBE")
    for r in targets:
        s = find_source(sources, r["url"])
        if not s:
            prog.tick(len(out))
            continue
        ku, all_urls = pick_kind_url(s, m, args.eval_timeout)
        rec = {"name": r["name"], "url": r["url"], "kind_url": ku,
               "all_kind_urls": all_urls, "html_len": 0, "a_count": 0,
               "top_blocks": [], "skeleton": "", "candidates": [],
               "extra_candidates": []}
        if not ku:
            rec["error"] = "NO_KIND_URL"
            out.append(rec)
            prog.tick(len(out))
            continue
        js = f'String(java.ajax("{ku}")).substring(0,{args.html_limit})'
        rr = m.call("eval_js", {"js": js, "url": r["url"], "timeoutSec": args.eval_timeout})
        text = rr.get("text", "")
        if "-- 结果 --" not in text:
            rec["error"] = "FETCH_FAIL"
            out.append(rec)
            note(f"[{r['name'][:12]:12s}] FETCH_FAIL")
            prog.tick(len(out))
            continue
        # 用公共解析：不再按'耗时'硬切，避免 HTML 内含该字样被截断
        html = extract_eval_result(text).strip().strip('"')
        rec["html_len"] = len(html)
        rec["a_count"] = len(re.findall(r"<a\s[^>]*href=", html, re.I))
        # 结构统计
        blocks = Counter()
        for mt in re.finditer(r'<(div|ul|ol|table|tbody|tr|li|dl)\b([^>]*)>', html, re.I):
            cm = re.search(r'class=["\']([^"\']+)["\']', mt.group(2), re.I)
            cls = cm.group(1).split()[0] if cm else ""
            blocks[mt.group(1).lower() + ("." + cls if cls else "")] += 1
        rec["top_blocks"] = [{"k": k, "n": n} for k, n in blocks.most_common(10)]
        # 骨架（定位首个含 href 的块）
        pos = re.search(r"href=", html)
        if pos:
            rec["skeleton"] = strip_text(html[max(0, pos.start()-300):pos.start()+500])
        rec["candidates"] = derive_candidates(html)
        out.append(rec)
        prog.tick(len(out))
        note(f"[{r['name'][:12]:12s}] len={rec['html_len']} a={rec['a_count']} cands={len(rec['candidates'])}")
        time.sleep(args.pause)

    dump_json(out, args.out)
    prog.done()
    note("CANDIDATE_BUILD_DONE")
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
