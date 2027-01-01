# -*- coding: utf-8 -*-
"""阶段3.1：DOM 逆向探测 + 候选 ruleExplore 自动生成（通用核心）。

在 App JS 环境抓分类页 HTML/JSON，先做页面体检（站点拦截、字符集、错误页、正文类型），
再按结构派生候选发现规则。所有候选均为通用结构推导，不写死任何站点、不摘录文本节点。

派生策略：
  - 页面为 JSON（含 JSONP 包裹）：遍历对象数组，按 key 语义映射 name/bookUrl 等字段，
    产出 `@json:$.path[*]` 形式候选；
  - 页面为 HTML：
    1) 详情链接模式候选：按 href 路径前缀（数字归一化）命中次数挑选，`@css:` 属性选择器定位，
       name=text、bookUrl=href（列表项即 <a>，最不易抓错元素）；
    2) 重复块容器候选：重复出现的 (tag.class) 块级容器，派生 `容器@a` + `a@text`/`a@title`/`img@alt`；
       ul/ol 追加 `@li@a`，table/tbody 追加 `@tr@a`，dl 追加 `@dd@a`；
    3) `@css:` 前缀变体（纯 CSS 选 <a> 列表项，配 text/href）。
只输出标签/class/href 结构与页面体检字段，剥除文本节点。

用法：
  python probe_dom.py --in _work/retry_focused.json --sources _work/sources.json \
      --out _work/candidates.json --checkpoint-every 10 --max-seconds 3600
"""
import json
import re
import time
from collections import Counter

from mcp_client import MCP
from common import (load_json, dump_json, base_parser, parse_kinds, kind_urls,
                    find_source, extract_eval_result, note, add_progress_args, Progress,
                    WAF_MARKERS, parse_url_options)
from rule_sim import preflight as sim_preflight

BLOCK_TAGS = ("div", "ul", "ol", "table", "tbody", "tr", "li", "dl", "dd")
BLOCK_CHILD_RULE = {"ul": "li", "ol": "li", "table": "tr", "tbody": "tr", "dl": "dd"}
MAX_CANDIDATES = 12

NAME_KEYS = ("bookName", "name", "title", "articlename", "novelName")
URL_KEYS = ("bookUrl", "url", "href", "link")
AUTHOR_KEYS = ("author", "writer", "auth")
KIND_KEYS = ("kind", "category", "type", "sortName")
LAST_KEYS = ("lastChapter", "lastchapter", "latest", "latestChapter", "lastChapterName")


def strip_text(s):
    return re.sub(r">[^<>]+<", "><", s)


def classify_body(text):
    """页面体检（只看结构与协议特征，不输出正文）：正文类型/站点拦截/字符集/错误页。"""
    t = (text or "")
    info = {"body_type": "EMPTY", "waf": False, "waf_marker": None,
            "is_error_page": False, "charset_gbk": False, "len": len(t)}
    if not t.strip():
        return info
    head = t[:4000]
    low = head.lower()
    for k in WAF_MARKERS:
        if k.lower() in low:
            info["waf"] = True
            info["waf_marker"] = k
            break
    stripped = t.lstrip()
    json_like = stripped[:1] in ("{", "[")
    if not json_like:
        m = re.match(r"^[\w$.]+\s*\(\s*([\[{])", stripped[:64])
        json_like = bool(m)
    if json_like:
        info["body_type"] = "JSON"
    elif "<html" in low or "<!doctype" in low or "<body" in low or "<div" in low:
        info["body_type"] = "HTML"
    else:
        info["body_type"] = "TEXT"
    if re.search(r"charset=[\"']?(gb2312|gbk|gb18030)", head[:2000], re.I):
        info["charset_gbk"] = True
    if re.search(r"class=[\"'][^\"']*error[^\"']*[\"']|<title>[^<]*(404|找不到|错误|Forbidden|Not Found)",
                 head[:2500], re.I):
        info["is_error_page"] = True
    return info


def _json_payload(text):
    """剥离 JSONP 包裹（callback({...})）后返回 JSON 主体文本；非 JSON 返回 None。"""
    s = (text or "").strip()
    if not s:
        return None
    if s[:1] in ("{", "["):
        return s
    m = re.match(r"^[\w$.]+\s*\(\s*(.*?)\s*\)\s*;?$", s, re.S)
    if m and m.group(1)[:1] in ("{", "["):
        return m.group(1)
    return None


def strip_text_nodes(html):
    return strip_text(html or "")


def _walk_arrays(obj, path="$", depth=0, out=None):
    """收集对象数组位置与首项样本：返回 [(json_path, sample_dict)]。"""
    out = out if out is not None else []
    if depth > 6:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk_arrays(v, "%s.%s" % (path, k), depth + 1, out)
    elif isinstance(obj, list):
        if obj and isinstance(obj[0], dict):
            out.append(("%s[*]" % path, obj[0]))
        if obj:
            _walk_arrays(obj[0], "%s[*]" % path, depth + 1, out)
    return out


def derive_json_candidates(payload):
    """从 JSON 响应派生候选（@json: 前缀显式声明 JsonPath，避免父内容判定歧义）。"""
    text = payload if isinstance(payload, str) else None
    if text is not None:
        body = _json_payload(text)
        if body is None:
            return []
        try:
            obj = json.loads(body)
        except Exception:
            return []
    else:
        obj = payload
    cands, seen = [], set()
    for arr_path, sample in _walk_arrays(obj):
        low = {str(k).lower(): k for k in sample.keys()}
        nkey = next((low[k.lower()] for k in NAME_KEYS if k.lower() in low), None)
        ukey = next((low[k.lower()] for k in URL_KEYS if k.lower() in low), None)
        if not nkey and not ukey:
            continue
        # Legado 契约：字段规则相对 bookList 定位后的单元素（@json:$.字段），
        # 不可重复写完整数组路径，否则真机与离线预验均取不到值。
        rule = {"bookList": "@json:" + arr_path}
        if nkey:
            rule["name"] = "@json:$.%s" % nkey
        if ukey:
            rule["bookUrl"] = "@json:$.%s" % ukey
        akey = next((low[k.lower()] for k in AUTHOR_KEYS if k.lower() in low), None)
        if akey:
            rule["author"] = "@json:$.%s" % akey
        kkey = next((low[k.lower()] for k in KIND_KEYS if k.lower() in low), None)
        if kkey:
            rule["kind"] = "@json:$.%s" % kkey
        lkey = next((low[k.lower()] for k in LAST_KEYS if k.lower() in low), None)
        if lkey:
            rule["lastChapter"] = "@json:$.%s" % lkey
        key = json.dumps(rule, ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        cands.append(rule)
        if len(cands) >= MAX_CANDIDATES:
            break
    return cands


def href_pattern_candidates(html, min_hits=5):
    """按详情链接路径前缀（数字归一化）派生候选：bookList=@css:<tag>[href*='前缀']。"""
    pats = Counter()
    for m in re.finditer(r"<a\b[^>]*href=[\"']([^\"']+)[\"']", html or "", re.I):
        href = m.group(1)
        if href.lower().startswith(("javascript:", "#", "mailto:")):
            continue
        norm = re.sub(r"\d+", "#", href)
        prefix = norm[:norm.rfind("/") + 1] if "/" in norm else ""
        if len(prefix) < 3 or "#" not in norm:
            continue
        pats[prefix] += 1
    out = []
    for prefix, n in pats.most_common(3):
        if n < min_hits:
            continue
        safe = prefix.replace("'", "")
        if any(ch in safe for ch in (" ", '"', ">", "<", "\\")):
            continue
        out.append({"bookList": "@css: a[href*='%s']" % safe, "name": "text", "bookUrl": "href"})
    return out


def derive_candidates(html, book_url_pattern=None):
    """从 HTML 结构派生候选 ruleExplore 列表（去重，最多 MAX_CANDIDATES 个）。"""
    cands = []
    seen = set()

    def add(book_list, name, book_url, **extra):
        rule = {"bookList": book_list, "name": name, "bookUrl": book_url}
        rule.update(extra)
        key = json.dumps(rule, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            cands.append(rule)

    # 1) 详情链接模式优先（列表项即 <a>，最不易抓错元素）
    for c in href_pattern_candidates(html):
        add(c["bookList"], c["name"], c["bookUrl"])
    limit = MAX_CANDIDATES - len(cands)

    # 2) 统计重复块级 (tag.class)
    blocks = Counter()
    for mt in re.finditer(r"<(%s)\b([^>]*)>" % "|".join(BLOCK_TAGS), html or "", re.I):
        cm = re.search(r"class=[\"']([^\"']+)[\"']", mt.group(2), re.I)
        cls = cm.group(1).split()[0] if cm else ""
        blocks[mt.group(1).lower() + ("." + cls if cls else "")] += 1
    repeated = [(k, n) for k, n in blocks.most_common(14)
                if n >= 3 and k not in ("div.", "li.", "ul.")]

    # 3) 派生：标签选择器 + 属性组合
    for tag_cls, _ in repeated[:max(1, limit)]:
        tag, _, cls = tag_cls.partition(".")
        add("%s@a" % tag_cls, "a@text", "a@href")
        child = BLOCK_CHILD_RULE.get(tag)
        if child:
            add("%s@%s@a" % (tag_cls, child), "a@text", "a@href")
        add("%s@a" % tag_cls, "a@title", "a@href")
        add("%s@a" % tag_cls, "img@alt", "a@href")
        if cls:
            add("@css: %s.%s a" % (tag, cls), "text", "href")

    # 4) 常见 <a class> 作为列表项
    a_classes = Counter()
    for mt in re.finditer(r"<a\b([^>]*)>", html or "", re.I):
        cm = re.search(r"class=[\"']([^\"']+)[\"']", mt.group(1), re.I)
        if cm:
            a_classes[cm.group(1).split()[0]] += 1
    for ac, _ in a_classes.most_common(4):
        if ac and not ac.startswith("nav"):
            add("a.%s@a" % ac, "a@text", "a@href")
            add("@css: a.%s" % ac, "text", "href")

    # 5) 裸 li/dd/tr 列表（无 class 的常见结构）
    for tag in ("li", "dd", "tr"):
        if blocks.get(tag, 0) >= 5:
            add("%s@a" % tag, "a@text", "a@href")

    # 6) 容器型变体：`X@a` 形态的 bookList 在不同引擎下末段语义有歧义
    #    （下钻取 a 集合 vs 当属性），补一组「bookList 匹配容器本身、字段相对容器」
    #    的变体候选（App 真机与离线预验各按自身语义择优，互为备份）。
    container_variants = []
    for rule in cands:
        bl = str(rule.get("bookList") or "")
        if bl.endswith("@a") and rule.get("bookUrl") == "a@href":
            container = bl[:-2].rstrip(".") or "a"
            variant = {"bookList": container, "name": "a@text", "bookUrl": "a@href"}
            key = json.dumps(variant, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                seen.add(key)
                container_variants.append(variant)
    cands.extend(container_variants)
    return cands[:MAX_CANDIDATES]


def pick_kind_url(s, m, eval_timeout):
    kinds, _ = parse_kinds(s, mcp=m, eval_timeout=eval_timeout)
    cands = kind_urls(kinds, s.get("bookSourceUrl"))
    if not cands:
        return "", []
    cands.sort(key=lambda c: 1 if any(w in c[0] for w in ("首页", "推荐")) else 0)
    return cands[0][1], [u for _, u in cands]


_MOBILE_UA = ("Mozilla/5.0 (Linux; Android 12; M2102K1C) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")


def _local_fetch_candidates(url, html_limit):
    """本机直探降级：按入口 URL 的选项段发请求（method/body/headers/charset，
    移动 UA 兜底、15s 超时、不走系统代理）→ 派生候选 + 预验。

    仅在 App JS 环境抓取失败时触发；只产候选不产结论。失败返回 None。
    """
    import urllib.request
    import urllib.parse
    try:
        spec = parse_url_options(url)
        target = spec["url"]
        data = None
        headers = dict(spec["headers"])
        headers.setdefault("User-Agent", _MOBILE_UA)
        if spec["body"]:
            body = spec["body"].replace("{{key}}", "").replace("{{page}}", "1")
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
            data = body.encode(spec["charset"] or "utf-8", "replace")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(target, data=data, headers=headers,
                                     method=spec["method"])
        with opener.open(req, timeout=15) as resp:
            raw = resp.read(200000)
        enc = spec["charset"] or "utf-8"
        try:
            html = raw.decode(enc)
        except Exception:
            html = raw.decode("utf-8", "replace")
        html = html[:html_limit]
        cands = derive_candidates(html)
        if not cands:
            return None
        results = sim_preflight(html, cands)
        kept = [c for c, d in results if d.get("keep") is True] or cands
        return kept[:MAX_CANDIDATES]
    except Exception:
        return None


def _apply_preflight(rec, html=None):
    """候选本机预验（rule_sim）：keep=False 的候选不送真机。

    JSON 响应先解析为载荷走 js 通道；HTML 走 DOM 通道。diag 写入
    rec["preflight"]（与 candidates 等长对齐），rec["preflight_keep"] 为
    keep=True 数。预验失败静默降级为全 None，不阻塞探测主流程——
    离线预验只滤「确定差」候选，不产结论。
    """
    cands = rec.get("candidates") or []
    rec["preflight"] = [{"keep": None, "reason": "no_preflight"} for _ in cands]
    rec["preflight_keep"] = 0
    if not cands or not html:
        return
    js = None
    if (rec.get("body") or {}).get("body_type") == "JSON":
        try:
            js = json.loads(html)
            html = ""
        except Exception:
            return
    try:
        results = sim_preflight(html, cands, js=js)
    except Exception:
        return
    diag_all, keep = [], 0
    for _, d in results:
        diag_all.append(d)
        if d.get("keep") is True:
            keep += 1
    rec["preflight"] = diag_all
    rec["preflight_keep"] = keep


def main():
    p = base_parser("阶段3.1：DOM 探测与候选规则自动生成")
    p.add_argument("--html-limit", type=int, default=90000)
    p.add_argument("--eval-timeout", type=int, default=60)
    p.add_argument("--pause", type=float, default=0.2)
    p.add_argument("--href-min-hits", type=int, default=5)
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
               "extra_candidates": [], "body": {}, "error": ""}
        # 规则形态标签：bookList 为脚本/模板型时，结构反推与同构候选天然无效，
        # 剩余失败应归「站点运行时类」而非选择器类
        rule = s.get("ruleExplore") or {}
        bl = str((rule.get("bookList") if isinstance(rule, dict) else "") or "")
        rec["runtime_kind"] = ("script" if (bl.startswith(("<js>", "@js:")) or "{{" in bl)
                               else "declarative")
        if not ku:
            rec["error"] = "NO_KIND_URL"
            out.append(rec)
            prog.tick(len(out))
            continue
        js = f'String(java.ajax("{ku}")).substring(0,{args.html_limit})'
        rr = m.call("eval_js", {"js": js, "url": r["url"], "timeoutSec": args.eval_timeout})
        text = rr.get("text", "")
        if "-- 结果 --" not in text:
            # 本机直探降级（App JS 环境抓取失败时）：urllib GET + 移动 UA；
            # 只产「候选」，不作任何结论——候选仍须真机 refine 实测。
            local = _local_fetch_candidates(ku, args.html_limit)
            if local is not None:
                rec["candidates"] = local
                rec["local_probe"] = True
                rec["body"] = classify_body("JSON" if all(
                    isinstance(c, dict) and "$" in str(c.get("bookList") or "")
                    for c in local) and local else "HTML")
            else:
                rec["error"] = "FETCH_FAIL"
                rec["body"] = classify_body(text)
            out.append(rec)
            note(f"[{r['name'][:12]:12s}] FETCH_FAIL -> local_probe={local is not None} "
                 f"cands={len(rec['candidates'])}")
            prog.tick(len(out))
            continue
        # 公共解析：不按'耗时'硬切，避免正文含该字样被截断
        html = extract_eval_result(text).strip().strip('"')
        body = classify_body(html)
        rec["body"] = body
        rec["html_len"] = len(html)
        if body["body_type"] == "JSON":
            rec["candidates"] = derive_json_candidates(html)
            _apply_preflight(rec, html=html)
            rec["error"] = "WAF_SUSPECTED" if body["waf"] else ""
            out.append(rec)
            prog.tick(len(out))
            note(f"[{r['name'][:12]:12s}] JSON len={len(html)} cands={len(rec['candidates'])}")
            time.sleep(args.pause)
            continue
        rec["a_count"] = len(re.findall(r"<a\s[^>]*href=", html, re.I))
        # 结构统计
        blocks = Counter()
        for mt in re.finditer(r"<(%s)\b([^>]*)>" % "|".join(BLOCK_TAGS), html, re.I):
            cm = re.search(r"class=[\"']([^\"']+)[\"']", mt.group(2), re.I)
            cls = cm.group(1).split()[0] if cm else ""
            blocks[mt.group(1).lower() + ("." + cls if cls else "")] += 1
        rec["top_blocks"] = [{"k": k, "n": n} for k, n in blocks.most_common(10)]
        # 骨架（定位首个含 href 的块）
        pos = re.search(r"href=", html)
        if pos:
            rec["skeleton"] = strip_text_nodes(html[max(0, pos.start() - 300):pos.start() + 500])
        rec["candidates"] = derive_candidates(html)
        _apply_preflight(rec, html=html)
        if body["waf"]:
            rec["error"] = "WAF_SUSPECTED"
        out.append(rec)
        prog.tick(len(out))
        note(f"[{r['name'][:12]:12s}] len={rec['html_len']} a={rec['a_count']} "
             f"type={body['body_type']} waf={body['waf']} "
             f"cands={len(rec['candidates'])} keep={rec.get('preflight_keep')}")
        time.sleep(args.pause)

    dump_json(out, args.out)
    prog.done()
    note("BODY_TYPES:", dict(Counter(x.get("body", {}).get("body_type") for x in out)))
    note("WAF_SUSPECTED:", sum(1 for x in out if x.get("body", {}).get("waf")))
    note("CANDIDATE_BUILD_DONE")
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
