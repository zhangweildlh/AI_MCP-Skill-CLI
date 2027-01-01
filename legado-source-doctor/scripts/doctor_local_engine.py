# -*- coding: utf-8 -*-
"""方案 A 本地复刻 · 组件② 规则引擎（纯标准库；JS 段委托 doctor_local_js）。

支持范围（覆盖 Legado 书源声明的常见语法子集）：
- 默认规则：HTML→CSS 选择器（class.xxx / tag.cls / #id / [attr=..]），JSON→JSONPath 子集；
- 显式前缀：@css: / @json: / @js: / <js>…</js>（@xpath: 交能力层判定 NEEDS_APP）；
- 组合：&&（合并）、||（取首个非空）、%%（列表合并）；
- 替换：##正则##替换（第三段存在时仅替换首个）；
- 取值后缀：@text（默认）/@ownText/@html/@attr（如 @href、@data-src）；
- 索引：[n] 负索引；JSONPath：$.a.b[0].c、[*]、.*、..key、['k']；
- 模板：{{key}}/{{page}}/{{表达式}}（表达式交 JsRunner）。

不支持的规则形态返回空串，由 doctor_backend 能力门控先行拦截为 NEEDS_APP，避免误判。
"""
import re

from doctor_local_js import JsRunner, js_has_js_semantics

VOID_TAGS = {"br", "img", "meta", "link", "input", "hr", "area", "base", "col", "embed",
             "param", "source", "track", "wbr"}
INDEX_RE = re.compile(r"\[(-?\d+)\]$")
ATTR_SUFFIX_RE = re.compile(r"@(text|ownText|html|href|src|value|title|alt|content|"
                            r"data-[\w-]+|[A-Za-z_][\w-]*)$")


# ---------------------------------------------------------------- HTML 迷你 DOM

class Node(object):
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag="", attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []
        self.parent = parent

    def __repr__(self):
        return "<Node %s %r children=%d>" % (self.tag, self.attrs, len(self.children))


class _DomBuilder(object):
    """用 html.parser 构建迷你 DOM（文本节点以 str 存储）。"""

    def __init__(self, parser_cls):
        self.root = Node("#root")
        self.stack = [self.root]
        self._p = parser_cls(self)

    def feed(self, html):
        self._p.feed(html or "")
        self._p.close()
        return self.root

    def add_tag(self, tag, attrs, self_closing=False):
        tag = tag.lower()
        node = Node(tag, {str(k).lower(): (v or "") for k, v in (attrs or [])}, self.stack[-1])
        self.stack[-1].children.append(node)
        if not self_closing and tag not in VOID_TAGS:
            self.stack.append(node)
        return node

    def end_tag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def add_text(self, data):
        if data:
            self.stack[-1].children.append(str(data))


def parse_html(html):
    """解析 HTML 为迷你 DOM 根节点（纯标准库）。"""
    from html.parser import HTMLParser

    class _P(HTMLParser):
        def __init__(self, b):
            super().__init__(convert_charrefs=True)
            self.b = b

        def handle_starttag(self, tag, attrs):
            self.b.add_tag(tag, attrs)

        def handle_startendtag(self, tag, attrs):
            self.b.add_tag(tag, attrs, self_closing=True)

        def handle_endtag(self, tag):
            self.b.end_tag(tag)

        def handle_data(self, data):
            self.b.add_text(data)

    return _DomBuilder(_P).feed(html)


def node_text(node):
    """textContent 语义：拼接全部后代文本并压缩空白。"""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    parts = []

    def walk(n):
        for c in n.children:
            if isinstance(c, str):
                parts.append(c)
            elif c.tag not in ("script", "style"):
                walk(c)

    walk(node)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def own_text(node):
    if node is None or isinstance(node, str):
        return node or ""
    return re.sub(r"\s+", " ", "".join(c for c in node.children if isinstance(c, str))).strip()


def inner_html(node):
    if node is None or isinstance(node, str):
        return node or ""
    out = []
    for c in node.children:
        if isinstance(c, str):
            out.append(c)
        else:
            attrs = "".join(' %s="%s"' % (k, v) for k, v in c.attrs.items())
            out.append("<%s%s>%s</%s>" % (c.tag, attrs, inner_html(c), c.tag))
    return "".join(out)


# ---------------------------------------------------------------- CSS 选择器子集

def _match_simple(node, simple):
    if isinstance(node, str) or not node.tag or node.tag.startswith("#"):
        return False
    s = simple.strip()
    if not s:
        return True
    m = re.match(r"^([a-zA-Z][\w-]*|\*)?", s)
    tag = m.group(1) if m else ""
    rest = s[len(tag):] if tag else s
    if tag and tag != "*" and node.tag != tag.lower():
        return False
    # 逐段解析 .class / #id / [attr...]
    for mm in re.finditer(r"\.([\w-]+)|#([\w-]+)|\[([\w-]+)(?:([~^$*|]?=)([^\]]*))?\]", rest):
        if mm.group(1):
            if mm.group(1) not in str(node.attrs.get("class", "")).split():
                return False
        elif mm.group(2):
            if str(node.attrs.get("id", "")) != mm.group(2):
                return False
        else:
            attr, op, val = mm.group(3).lower(), mm.group(4), mm.group(5)
            if attr not in node.attrs:
                return False
            if op:
                v = str(node.attrs.get(attr, ""))
                want = (val or "").strip().strip('"').strip("'")
                if op == "=" and v != want:
                    return False
                if op == "^=" and not v.startswith(want):
                    return False
                if op == "$=" and not v.endswith(want):
                    return False
                if op == "*=" and want not in v:
                    return False
                if op == "~=" and want not in v.split():
                    return False
                if op == "|=" and v != want and not v.startswith(want + "-"):
                    return False
    return True


def _split_selector_groups(selector):
    """按逗号分组（忽略 [] 与引号内的逗号）。"""
    groups, buf, depth, quote = [], [], 0, ""
    for ch in str(selector or ""):
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in ('"', "'"):
            quote = ch
            buf.append(ch)
        elif ch == "[":
            depth += 1
            buf.append(ch)
        elif ch == "]":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            groups.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        groups.append("".join(buf).strip())
    return [g for g in groups if g]


def _selector_tokens(group):
    """把「a > b c」拆为 [(combinator, simple)]，首项 combinator=''。"""
    s = re.sub(r"\s*>\s*", " > ", str(group or "").strip())
    parts = s.split()
    out, comb = [], ""
    for p in parts:
        if p == ">":
            comb = ">"
            continue
        out.append((comb, p))
        comb = " "
    return out


def _descendants(node):
    for c in getattr(node, "children", []) or []:
        if not isinstance(c, str):
            yield c
            for d in _descendants(c):
                yield d


def _match_group(root, group):
    toks = _selector_tokens(group)
    if not toks:
        return []

    def match_from(node, idx):
        # 从右向左匹配：node 需匹配 toks[idx]，再回溯父级
        comb, simple = toks[idx]
        if not _match_simple(node, simple):
            return False
        if idx == 0:
            return True
        parent = node.parent
        if comb == ">":
            return parent is not None and parent is not root and match_from(parent, idx - 1)
        while parent is not None and parent is not root:
            if match_from(parent, idx - 1):
                return True
            parent = parent.parent
        return False

    # 候选：所有后代节点；首项起匹配以缩小范围（简单遍历）
    out = []
    for n in _descendants(root):
        if match_from(n, len(toks) - 1):
            out.append(n)
    # 去重保持文档序
    seen, uniq = set(), []
    for n in out:
        if id(n) not in seen:
            seen.add(id(n))
            uniq.append(n)
    return uniq


def css_select(root, selector):
    """CSS 选择器子集：返回匹配节点列表（文档序、去重）。"""
    out, seen = [], set()
    for g in _split_selector_groups(selector):
        for n in _match_group(root, g):
            if id(n) not in seen:
                seen.add(id(n))
                out.append(n)
    return out


# ---------------------------------------------------------------- JSONPath 子集

_JP_TOKEN_RE = re.compile(
    r"(\.\.)([A-Za-z_$][\w$]*|\*)|\.([A-Za-z_$][\w$]*|\*)|\[(-?\d+|\*|'[^']*'|\"[^\"]*\")\]")


def _jp_tokens(expr):
    s = str(expr or "").strip()
    if s.startswith("$"):
        s = s[1:]
    toks, pos = [], 0
    while pos < len(s):
        m = _JP_TOKEN_RE.match(s, pos)
        if not m:
            # 跳过空白或未识别字符
            if s[pos].isspace() or s[pos] == ".":
                pos += 1
                continue
            return None
        if m.group(1):
            toks.append(("..", m.group(2)))
        elif m.group(3) is not None:
            toks.append((".", m.group(3)))
        else:
            toks.append(("[", m.group(4)))
        pos = m.end()
    return toks


def _jp_walk(cur, tok):
    kind, key = tok
    if kind == ".":
        if key == "*":
            return list(cur.values()) if isinstance(cur, dict) else (
                list(cur) if isinstance(cur, list) else [])
        if isinstance(cur, dict):
            return [cur[key]] if key in cur else []
        return []
    if kind == "[":
        k = key.strip("'\"")
        if key == "*":
            return list(cur.values()) if isinstance(cur, dict) else (
                list(cur) if isinstance(cur, list) else [])
        if re.match(r"^-?\d+$", key):
            idx = int(key)
            if isinstance(cur, list) and -len(cur) <= idx < len(cur):
                return [cur[idx]]
            return []
        if isinstance(cur, dict):
            return [cur[k]] if k in cur else []
        return []
    # 递归下降
    out = []

    def rec(v):
        if isinstance(v, dict):
            if key == "*":
                out.extend(v.values())
            elif key in v:
                out.append(v[key])
            for x in v.values():
                rec(x)
        elif isinstance(v, list):
            for x in v:
                rec(x)

    rec(cur)
    return out


def jsonpath_values(obj, expr):
    """JSONPath 子集求值，返回命中值列表；表达式非法返回 None。"""
    toks = _jp_tokens(expr)
    if toks is None:
        return None
    cur = [obj]
    for tok in toks:
        nxt = []
        for c in cur:
            nxt.extend(_jp_walk(c, tok))
        cur = nxt
    return cur


# ---------------------------------------------------------------- 规则求值

def _split_combinators(rule):
    """按最外层 && / || / %% 拆分规则段，返回 [(op, segment)]。"""
    s = str(rule or "")
    out, buf, i = [], [], 0
    depth = 0
    while i < len(s):
        ch = s[i]
        if ch in "[(":
            depth += 1
        elif ch in "])":
            depth = max(0, depth - 1)
        if depth == 0 and s[i:i + 2] in ("&&", "||", "%%"):
            out.append(("".join(buf), s[i:i + 2]))
            buf = []
            i += 2
            continue
        buf.append(ch)
        i += 1
    out.append(("".join(buf), ""))
    return out


def _apply_replace(text, rule):
    """处理 ##正则##替换（第三段存在则仅替换首个）。返回 (rule_head, text)。"""
    if "##" not in rule:
        return rule, text
    parts = rule.split("##")
    head = parts[0]
    if len(parts) < 2 or not parts[1]:
        return rule, text
    pat = parts[1]
    rep = (parts[2] if len(parts) >= 3 else "").replace("$1", r"\1")
    first_only = len(parts) >= 4 and parts[3].strip() != ""
    try:
        if first_only:
            text = re.sub(pat, rep, text, count=1)
        else:
            text = re.sub(pat, rep, text)
    except re.error:
        return head, text
    return head, text


class RuleEngine(object):
    """书源规则求值器：给定 HTML 或 JSON 响应与上下文，按 Legado 语义提取字符串/列表。"""

    def __init__(self, js_runner=None):
        self.js = js_runner if js_runner is not None else JsRunner()
        self._cache_html = None
        self._cache_root = None

    # -- 上下文
    def _prepare(self, ctx):
        root = ctx.get("root")
        if root is None:
            html = ctx.get("html") or ""
            if self._cache_html != html:
                self._cache_root = parse_html(html) if html else None
                self._cache_html = html
            root = self._cache_root
        c = dict(ctx)
        c["root"] = root
        return c

    # -- 公共入口
    def eval_str(self, rule, ctx):
        """规则求值为字符串（列表以 \n 连接）。"""
        vals = self.eval_list(rule, ctx)
        return "\n".join(v for v in vals if v != "") if vals else ""

    def eval_list(self, rule, ctx):
        """规则求值为非空字符串列表。"""
        r = str(rule or "").strip()
        if not r:
            return []
        c = self._prepare(dict(ctx or {}))
        segs = _split_combinators(r)
        acc_eq = []
        for seg, op in segs:
            vals = self._eval_segment(seg.strip(), c)
            if op == "||":
                if vals:
                    return vals
                acc_eq = []
                continue
            if op == "%%":
                acc_eq.extend(vals)
                continue
            # &&（合并）
            acc_eq.extend(vals)
        return [v for v in acc_eq if v != ""]

    # -- 单段求值
    def _eval_segment(self, seg, ctx):
        if not seg:
            return []
        head, tail = seg, ""
        if "##" in seg:
            head = seg.split("##", 1)[0]
        # @js: / <js> 脚本段
        if head.startswith("@js:") or head.startswith("<js>") or "<js>" in seg:
            script = seg
            if seg.startswith("@js:"):
                script = seg[4:]
            elif seg.startswith("<js>"):
                script = seg[4:]
            if script.endswith("</js>"):
                script = script[:-5]
            env = {"result": ctx.get("result", ""), "source": ctx.get("source", ""),
                   "key": ctx.get("key", ""), "page": ctx.get("page", 1),
                   "baseUrl": ctx.get("url", ""), "book": ctx.get("book", {})}
            res = self.js.run(script, env)
            if not res.get("ok"):
                return []
            text = _apply_replace_pairs(res.get("result", ""), seg)
            return [text] if text != "" else []
        mode = "auto"
        expr = head
        for prefix, m in (("@css:", "css"), ("@json:", "json"), ("@xpath:", "xpath")):
            if expr.startswith(prefix):
                mode, expr = m, expr[len(prefix):]
                break
        if mode == "xpath":
            return []  # 本地未实现，能力层已拦截 NEEDS_APP
        if mode == "auto":
            mode = "json" if ctx.get("json") is not None else "css"
        if mode == "json":
            vals = self._eval_json(expr, ctx)
        else:
            vals = self._eval_css(expr, ctx)
        out = []
        for v in vals:
            v2 = _apply_replace_pairs(v, seg)
            out.append(v2)
        return out

    # -- JSON 规则
    def _eval_json(self, expr, ctx):
        obj = ctx.get("json")
        if obj is None:
            return []
        e = str(expr or "").strip()
        if not e:
            return [str(obj)]
        # 路径中的 {{page}} / {{key}} / 表达式：统一交模板求值
        e = self.js.eval_template(e, {"key": ctx.get("key", ""), "page": ctx.get("page", 1)})
        if not e.startswith("$") and not e.startswith("["):
            e = "$." + e.lstrip(".")
        vals = jsonpath_values(obj, e)
        if vals is None:
            return []
        out = []
        for v in vals:
            if v is None:
                continue
            if isinstance(v, (dict, list)):
                import json as _json
                out.append(_json.dumps(v, ensure_ascii=False))
            else:
                out.append(str(v))
        return out

    # -- CSS 规则
    def _eval_css(self, expr, ctx):
        root = ctx.get("root")
        if root is None or isinstance(root, str):
            return []
        e = str(expr or "").strip()
        if not e:
            return []
        e = e.strip("{}").strip()
        # Legado 默认规则：class.xxx / tag.xxx / id.xxx
        m = re.match(r"^class\.(.+)$", e)
        if m:
            e = "." + m.group(1)
        elif re.match(r"^tag\.(.+)$", e):
            e = e[4:]
        elif re.match(r"^id\.(.+)$", e):
            e = "#" + e[3:]
        take = ""
        # 先剥离尾部索引 [n]，再识别取值后缀（纯 @attr 或 选择器@attr）
        idx = None
        im = INDEX_RE.search(e)
        if im:
            idx = int(im.group(1))
            e = e[:im.start()].strip()
        if e.startswith("@"):
            take = e[1:].strip()
            e = ""
        else:
            am = ATTR_SUFFIX_RE.search(e)
            if am:
                take = am.group(1)
                e = e[:am.start()].strip()
        e = self.js.eval_template(e, {"key": ctx.get("key", ""), "page": ctx.get("page", 1)})
        nodes = css_select(root, e) if e else [root]
        if idx is not None:
            if -len(nodes) <= idx < len(nodes):
                nodes = [nodes[idx]]
            else:
                nodes = []
        out = []
        for n in nodes:
            if take in ("", "text", None):
                out.append(node_text(n))
            elif take == "ownText":
                out.append(own_text(n))
            elif take == "html":
                out.append(inner_html(n))
            elif isinstance(n, str):
                out.append(n if take == "value" else "")
            else:
                out.append(str(n.attrs.get(take.lower(), "")))
        return out


def _apply_replace_pairs(text, full_seg):
    """对完整段（含 ##正则##替换）应用替换，返回最终文本。"""
    if "##" not in full_seg:
        return text
    _, text = _apply_replace(text, full_seg)
    return text
