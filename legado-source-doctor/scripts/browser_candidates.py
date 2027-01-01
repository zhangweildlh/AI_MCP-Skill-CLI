# -*- coding: utf-8 -*-
"""浏览器取证渲染 HTML 的结构驱动候选派生（纯标准库、零外部技能依赖）。

设计边界：
- 只从渲染后 DOM / 原始响应结构中推导通用候选规则，不摘录书名与正文文本；
- 预验只滤「确定差」（结构不成立 / 零命中），其余一律交真机 debug_source 裁决；
- 与 chrome-devtools 及任何其它技能零耦合：本模块不 import、不复制其任何代码。
"""
import json
import re
from collections import Counter
from html.parser import HTMLParser

MAX_CANDIDATES = 12
B2_MAX_CANDIDATES = 3
# 强拦截/鉴权挑战标记：只收录「整页挑战/阻断」特征，不收录「会员专享」「验证码登录」
# 等可能作为正常页面角标出现的弱词，避免合规门误杀可修复源。
STRONG_BLOCK_MARKERS = ("verify yourself", "just a moment", "cf-browser-verification",
                        "cf 盾", "cf盾", "5 秒盾", "goedge_waf", "人机验证",
                        "滑动验证", "请完成验证码", "login_required")


def content_is_blocked(text):
    """强拦截/鉴权页判据：命中整页挑战标记时停手，不派生候选。"""
    low = str(text or "")[:4000].lower()
    return any(m.lower() in low for m in STRONG_BLOCK_MARKERS)


NAME_KEYS = ("bookname", "name", "title", "articlename", "novelname")
URL_KEYS = ("bookurl", "url", "href", "link", "booklink")
BLOCK_TAGS = ("div", "ul", "ol", "table", "tbody", "tr", "li", "dl", "dd")


def _json_payload(text):
    """剥离 JSONP 包裹（callback({...})）后返回 JSON 主体文本；非 JSON 返回 None。"""
    s = str(text or "").strip()
    if s[:1] in ("{", "["):
        return s
    m = re.match(r"^[\w$.]+\s*\(\s*(.*?)\s*\)\s*;?$", s, re.S)
    if m and m.group(1)[:1] in ("{", "["):
        return m.group(1)
    return None


def _walk_arrays(obj, path="$", depth=0, out=None):
    """收集对象数组位置与首项样本（限制深度，避免深层噪声）。"""
    out = [] if out is None else out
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
    """从 JSON/JSONP 对象数组派生 @json: 候选规则。"""
    body = _json_payload(payload)
    if body is None:
        return []
    try:
        data = json.loads(body)
    except Exception:
        return []
    out = []
    for path, sample in _walk_arrays(data):
        low = {str(k).lower(): k for k in sample.keys()}
        name = next((low[k] for k in NAME_KEYS if k in low), None)
        url = next((low[k] for k in URL_KEYS if k in low), None)
        if not (name and url):
            continue
        out.append({"bookList": "@json:" + path,
                    "name": "@json:" + path + "." + name,
                    "bookUrl": "@json:" + path + "." + url})
    return out


class _LinkParser(HTMLParser):
    """提取链接路径模式与块级容器类名（不采集文本节点）。"""

    def __init__(self):
        HTMLParser.__init__(self)
        self.hrefs = []
        self.classes = Counter()
        self.stack = []

    def handle_starttag(self, tag, attrs):
        tag = (tag or "").lower()
        ad = dict(attrs or [])
        if tag == "a":
            href = str(ad.get("href") or "").strip()
            if href.startswith(("http://", "https://", "/", "./")):
                self.hrefs.append(href)
        if tag in BLOCK_TAGS:
            cls = str(ad.get("class") or "").strip()
            for token in cls.split()[:2]:
                if re.match(r"^[A-Za-z_][\w-]*$", token):
                    self.classes[(tag, token)] += 1
        if tag not in ("br", "img", "input", "meta", "link", "hr"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        if tag in self.stack:
            while self.stack and self.stack[-1] != tag:
                self.stack.pop()
            if self.stack:
                self.stack.pop()


# 数字页段：纯数字或「数字.扩展名」（如 12 / 12.html / 12.shtml），用于归一与截断
NUM_SEG_RE = re.compile(r"^\d+(?:\.[A-Za-z0-9]+)?$")


def _href_prefix(href):
    """把路径中的数字页段归一为 #，返回稳定前缀（不含查询串）。"""
    p = href.split("?")[0].split("#")[0]
    if p.startswith(("http://", "https://")):
        m = re.match(r"^(https?://[^/]+)(/.*)?$", p)
        if not m:
            return ""
        p = m.group(2) or "/"
    parts = [("#" if NUM_SEG_RE.fullmatch(x) else x)
             for x in p.split("/") if x and x not in (".", "..")]
    return "/" + "/".join(parts[:3]) if parts else ""


def _href_selector(href):
    """从样本链接提取可在真实 DOM 命中的稳定静态前缀（数字段前截断，避免 # 写入 CSS）。"""
    p = str(href or "").split("?")[0].split("#")[0]
    if p.startswith(("http://", "https://")):
        m = re.match(r"^(https?://[^/]+)(/.*)?$", p)
        p = (m.group(2) or "/") if m else ""
    static = []
    for seg in [x for x in p.split("/") if x]:
        # 相对路径段 ./ 与 ../ 不写入 CSS 选择器：真实 href 含 "/book/"，用 "/book/" 即可命中
        if seg in (".", ".."):
            continue
        if NUM_SEG_RE.fullmatch(seg):
            break
        static.append(seg)
    if not static:
        return ""
    return "/" + "/".join(static[:3]) + "/"


def derive_html_candidates(html):
    """从渲染 HTML 派生结构驱动候选：链接路径模式 + 重复块容器。"""
    text = str(html or "")
    if not text or "<" not in text:
        return []
    parser = _LinkParser()
    try:
        parser.feed(text[:90000])
        parser.close()
    except Exception:
        return []
    out = []
    # 1) 链接路径模式候选：按归一模式分组，用静态前缀生成真实可命中的 CSS 选择器
    groups = {}
    for h in parser.hrefs:
        pat = _href_prefix(h)
        if pat:
            groups.setdefault(pat, []).append(h)
    ranked = sorted(groups.items(), key=lambda kv: len(kv[1]), reverse=True)
    for prefix, hrefs in ranked[:2]:
        if len(hrefs) < 2:
            continue
        sel_prefix = next((s for s in (_href_selector(h) for h in hrefs) if len(s) > 1), "")
        if not sel_prefix:
            continue
        sel = 'a[href*="%s"]' % sel_prefix
        out.append({"bookList": "@css:" + sel,
                    "name": "@css:" + sel + "@text",
                    "bookUrl": "@css:" + sel + "@href"})
    # 2) 重复块容器候选（含 @a 双语义变体）
    for (tag, cls), cnt in parser.classes.most_common(3):
        if cnt < 2:
            continue
        sel = "%s.%s@a" % (tag, cls)
        out.append({"bookList": sel, "name": "a@text", "bookUrl": "a@href"})
    return out


def derive_candidates(html):
    """统一入口：JSON/JSONP 优先，否则 HTML；去重并限流。"""
    text = str(html or "")
    body = _json_payload(text)
    cands = derive_json_candidates(body) if body else []
    if not cands:
        cands = derive_html_candidates(text)
    seen, uniq = set(), []
    for c in cands:
        key = json.dumps(c, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq[:MAX_CANDIDATES]


def preflight(html, cands):
    """保守预验：仅剔除「确定差」候选（零命中 / 结构不成立），其余交真机。"""
    text = str(html or "")
    low = text.lower()
    results = []
    for c in cands or []:
        d = {"keep": None, "reason": ""}
        bl = str(c.get("bookList") or "")
        if not bl:
            d.update({"keep": False, "reason": "EMPTY_BOOK_LIST"})
        elif bl.startswith("@json:"):
            path = bl[6:].replace("[*]", "").split(".")
            if path and path[0] == "$":
                d["keep"] = None  # JsonPath 语义由真机裁决，不做离线误杀
            else:
                d.update({"keep": False, "reason": "BAD_JSON_PATH"})
        elif bl.startswith("@css:"):
            m = re.search(r'href\*="([^"]+)"', bl)
            token = m.group(1) if m else ""
            if token:
                d["keep"] = True if token.lower() in low else False
                if d["keep"] is False:
                    d["reason"] = "NO_HREF_PREFIX"
            else:
                d["keep"] = None  # 复合选择器交真机裁决
        else:
            d["keep"] = None
        results.append((c, d))
    return results
