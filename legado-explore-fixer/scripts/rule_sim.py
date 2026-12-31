# -*- coding: utf-8 -*-
"""离线迷你规则引擎：对本机抓到的页面预验 bookList / 字段候选规则。

用途：probe/refine 派生出候选发现规则后，先在本机对真实响应预跑一遍，
过滤掉「0 条目 / 好链占比过低 / 书名不像样」的候选，再送真机实测——
减少无效的真机 debug_source 调用，提升候选命中率。离线预验只产「候选」，
不替代真机结论（知识库 13.1.3 分级门禁口径）。

规则语义对齐来源：
- 引擎本体移植自 GitHub `iatneh/legado-booksource-validator`（MIT）的
  `legado_validator/engine.py`（纯标准库，仅 import re），按本技能需要
  精简保留：HTML 解析、CSS 子集、Legado 链式语法（class./tag./id./
  children/索引/排除/伪类）、`##` 三段语义、`@js:` 尾段拼接求值、
  JsonPath 子集与 eval_rule / rule_items 两个入口。
- 行为口径以 `D:\\Documents\\AI_Work_Temp\\legadoT` 源码知识库为准
  （AnalyzeRule.kt 模式判定、ElementsSingle 语法、`##` 第四段 first-match）。
"""
import re

# ---------- 常量与词法（移植自 iatneh/legado-booksource-validator，MIT） ----------

VOID_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
             'param', 'source', 'track', 'wbr', 'basefont', 'frame', 'isindex'}
TAG_RE = re.compile(r'<(/?)([a-zA-Z][\w:-]*)((?:"[^"]*"|\'[^\']*\'|[^>"\'])*?)(/?)>', re.S)
ATTR_RE = re.compile(r'([\w:.-]+)(?:\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'>]+)))?')
SIMPLE_RE = re.compile(r'^([a-zA-Z][\w-]*)?((?:[.#][\w-]+)*)$')
PSEUDO_RE = re.compile(
    r'^(.*?):(nth-child|nth-of-type|first-child|last-child|eq|not)'
    r'(?:\(\s*(-?\d+)\s*)?\)?$')
NOT_RE = re.compile(r'^(.*?):not\(([^()]*)\)$')
ATTR_SEL_RE = re.compile(
    r'\[\s*([\w-]+)\s*(?:(\*=|\^=|\$=|!=|=)\s*(?:"([^"]*)"|\'([^\']*)\'|([^\]]*?))\s*)?\]')
# 隐式闭合：li/p/tr/td 等同类兄弟自动弹栈（对齐浏览器解析习惯）
IMPLICIT_PARENT = {
    'li': {'li'}, 'p': {'p'}, 'tr': {'tr', 'td', 'th'}, 'td': {'td', 'th'},
    'th': {'td', 'th'}, 'option': {'option'}, 'dd': {'dd', 'dt'}, 'dt': {'dt', 'dd'},
    'tbody': {'tbody', 'thead', 'tfoot', 'tr', 'td', 'th'},
}
COMMON_TAGS = set(('a div span p li ul ol tr td th h1 h2 h3 h4 h5 h6 img table tbody '
                   'thead body dd dt dl section article label form input button em strong '
                   'i b br hr pre code').split())


class El(object):
    """极简 DOM 元素：tag / attrs / children（字符串=文本节点）/ parent。"""

    __slots__ = ('tag', 'attrs', 'children', 'parent')

    def __init__(self, tag, attrs=None, children=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = children if children is not None else []
        self.parent = None

    def classes(self):
        return set(c for c in (self.attrs.get('class') or '').split() if c)

    def text(self):
        out = []

        def walk(n):
            for c in n.children:
                if isinstance(c, El):
                    if c.tag in ('script', 'style'):
                        continue
                    walk(c)
                else:
                    out.append(c)
        walk(self)
        return ''.join(out)

    def iter_desc(self):
        for c in self.children:
            if isinstance(c, El):
                yield c
                for d in c.iter_desc():
                    yield d


def parse_attrs(txt):
    attrs = {}
    for m in ATTR_RE.finditer(txt or ''):
        k = m.group(1).lower()
        v = m.group(2)
        if v is None:
            v = m.group(3)
        if v is None:
            v = m.group(4)
        attrs[k] = '' if v is None else v
    return attrs


def parse_html(html):
    """容错 HTML 解析：正则切标签 + 栈配对 + 隐式闭合 + script/style 原文保留。"""
    root = El('#root')
    stack = [root]
    i = 0
    n = len(html)
    lower = html.lower()
    while i < n:
        lt = html.find('<', i)
        if lt < 0:
            stack[-1].children.append(html[i:])
            break
        if lt > i:
            stack[-1].children.append(html[i:lt])
        if html.startswith('<!--', lt):
            end = html.find('-->', lt)
            i = end + 3 if end >= 0 else n
            continue
        if html.startswith('<!', lt) or html.startswith('<?', lt):
            end = html.find('>', lt)
            i = end + 1 if end >= 0 else n
            continue
        m = TAG_RE.match(html, lt)
        if not m:
            stack[-1].children.append('<')
            i = lt + 1
            continue
        closing, tag, attrtext, selfclose = m.group(1), m.group(2).lower(), m.group(3) or '', m.group(4)
        i = m.end()
        if closing:
            for idx in range(len(stack) - 1, 0, -1):
                if stack[idx].tag == tag:
                    del stack[idx:]
                    break
            continue
        el = El(tag, parse_attrs(attrtext))
        el.parent = stack[-1]
        stack[-1].children.append(el)
        if tag in ('script', 'style'):
            end = lower.find('</' + tag, i)
            if end < 0:
                end = n
            el.children.append(html[i:end])
            i = end
            continue
        if tag in VOID_TAGS or selfclose == '/':
            continue
        parents = IMPLICIT_PARENT.get(tag)
        if parents:
            while len(stack) > 1 and stack[-1].tag in parents:
                stack.pop()
        stack.append(el)
    return root


# ---------- `##` 正则改写（Legado 三段语义） ----------

def split_hash(rule):
    """拆 ``规则##正则##替换``：2 段=删除；3 段=全替换；>3 段=仅首匹配。"""
    parts = rule.split('##')
    if len(parts) == 1:
        return parts[0], None, None
    if len(parts) == 2:
        return parts[0], parts[1], ''
    return parts[0], parts[1], parts[2]


def _normalize_replacement(repl):
    """Legado 风格 ``$1`` / ``${1}`` 捕获组引用转 Python ``\\1``。"""
    if not repl:
        return repl
    out = []
    i, n = 0, len(repl)
    while i < n:
        c = repl[i]
        if c == '$' and i + 1 < n:
            nxt = repl[i + 1]
            if nxt == '$':
                out.append('$')
                i += 2
                continue
            m = re.match(r'\$\{(\d+)\}', repl[i:])
            if m:
                out.append('\\%s' % m.group(1))
                i += m.end()
                continue
            m = re.match(r'\$(\d+)', repl[i:])
            if m:
                out.append('\\%s' % m.group(1))
                i += m.end()
                continue
        out.append(c)
        i += 1
    return ''.join(out)


def apply_hash(value, rx, repl, first=False):
    """``规则##正则##替换`` 全替换；第四段存在时只处理首个匹配且未命中返回空串。"""
    if rx is None:
        return value
    try:
        if first:
            m = re.search(rx, value)
            if not m:
                return ''
            return re.sub(rx, _normalize_replacement(repl), m.group(0), count=1)
        return re.sub(rx, _normalize_replacement(repl), value)
    except re.error:
        return value


# ---------- `@js:` 尾段（极简：仅字符串字面量与 result 的拼接） ----------

_JS_CONCAT_RE = re.compile(
    r"""^\s*(?:'[^']*'|"[^"]*"|result)\s*(?:\+\s*(?:'[^']*'|"[^"]*"|result)\s*)*$""")
_JS_PART_RE = re.compile(r"""'[^']*'|"[^"]*"|result""")


def _split_js_suffix(rule):
    if '@js:' in rule:
        head, expr = rule.rsplit('@js:', 1)
        return head, expr
    return rule, None


def _eval_js_concat(expr, values):
    """不跑完整 JS：只支持 ``'前缀'+result+'后缀'`` 拼接，其余返回空保持未解析。"""
    expr = (expr or '').strip()
    if not expr or not _JS_CONCAT_RE.match(expr):
        return ''
    val = ''
    for v in values or []:
        if isinstance(v, str) and v.strip():
            val = v
            break
    out = []
    for part in _JS_PART_RE.findall(expr):
        out.append(val if part == 'result' else part[1:-1])
    return ''.join(out)


# ---------- CSS 子集求值 ----------

def _attr_match(el, attr, op, want):
    val = el.attrs.get(attr)
    if val is None:
        return False
    if op is None:
        return True
    if op == '=':
        return val == want
    if op == '*=':
        return want in val
    if op == '^=':
        return val.startswith(want)
    if op == '$=':
        return val.endswith(want)
    if op == '!=':
        return val != want
    return False


def _match_attrs(el, sel):
    for m in ATTR_SEL_RE.finditer(sel):
        want = m.group(3)
        if want is None:
            want = m.group(4)
        if want is None:
            want = m.group(5)
        want = (want or '').strip()
        if not _attr_match(el, m.group(1), m.group(2), want):
            return False
    return True


def _match_pseudo(el, kind, arg):
    parent = el.parent
    if parent is None:
        return False
    if kind == 'nth-of-type':
        sibs = [c for c in parent.children if isinstance(c, El) and c.tag == el.tag]
    else:
        sibs = [c for c in parent.children if isinstance(c, El)]
    try:
        idx = sibs.index(el)
    except ValueError:
        return False
    if kind == 'first-child':
        return idx == 0
    if kind == 'last-child':
        return idx == len(sibs) - 1
    if kind in ('nth-child', 'nth-of-type'):
        n = int(arg) if arg else 1
        return idx + 1 == n
    if kind == 'eq':
        return True  # 集合层语义，由 css_find 收集后统一取
    if kind == 'not':
        return not _match_not_arg(el, arg)
    return False


def _match_not_arg(el, arg):
    arg = str(arg or '').strip()
    if not arg:
        return False
    if arg.startswith('['):
        return _match_attrs(el, arg)
    return simple_match(el, arg)


def _split_pseudo(sel):
    sel = str(sel or '').strip()
    m = PSEUDO_RE.match(sel)
    if not m:
        return sel, None, None
    return m.group(1).strip(), m.group(2), m.group(3)


def simple_match(el, sel):
    sel = sel.strip()
    not_arg = None
    m = NOT_RE.match(sel)
    if m:
        not_arg = m.group(2).strip()
        sel = m.group(1).strip()
    pseudo = None
    m = PSEUDO_RE.match(sel)
    if m:
        sel = m.group(1).strip()
        pseudo = (m.group(2), m.group(3))
    if '[' in sel:
        if not _match_attrs(el, sel):
            return False
        sel = ATTR_SEL_RE.sub('', sel).strip()
    m = SIMPLE_RE.match(sel)
    if not m:
        return False
    tag = m.group(1)
    if tag and el.tag != tag.lower():
        return False
    for tok in re.findall(r'[.#][\w-]+', m.group(2) or ''):
        if tok[0] == '.':
            if tok[1:] not in el.classes():
                return False
        else:
            if (el.attrs.get('id') or '') != tok[1:]:
                return False
    if pseudo and not _match_pseudo(el, pseudo[0], pseudo[1]):
        return False
    if not_arg is not None and _match_not_arg(el, not_arg):
        return False
    return True


def split_css(selector):
    """按空白与 ``>`` ``+`` ``~`` 拆选择器；``[attr="带 空格"]`` 内部不拆。"""
    parts = []
    buf = []
    depth = 0
    quote = None
    comb = ' '

    def flush():
        if buf:
            parts.append((comb, ''.join(buf)))
            del buf[:]

    for ch in selector:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            buf.append(ch)
            continue
        if ch == '[':
            depth += 1
        elif ch == ']':
            depth = max(0, depth - 1)
        if depth == 0 and ch in '>+~':
            flush()
            comb = ch
            continue
        if ch.isspace() and depth == 0:
            if buf:
                flush()
                comb = ' '
            continue
        buf.append(ch)
    flush()
    return parts


def _element_siblings(el):
    parent = el.parent
    if parent is None:
        return []
    return [c for c in parent.children if isinstance(c, El)]


def _next_siblings(el):
    sibs = _element_siblings(el)
    try:
        i = sibs.index(el)
    except ValueError:
        return []
    return sibs[i + 1:i + 2]


def _following_siblings(el):
    sibs = _element_siblings(el)
    try:
        i = sibs.index(el)
    except ValueError:
        return []
    return sibs[i + 1:]


def css_find(root, selector):
    parts = split_css(selector.strip())
    if not parts:
        return []
    cur = [root]
    for pi, (comb, p) in enumerate(parts):
        _, kind, arg = _split_pseudo(p)
        nxt = []
        for scope in cur:
            if pi == 0:
                cands = [scope]
                cands.extend(scope.iter_desc())
            elif comb == '>':
                cands = [c for c in scope.children if isinstance(c, El)]
            elif comb == '+':
                cands = _next_siblings(scope)
            elif comb == '~':
                cands = _following_siblings(scope)
            else:
                cands = list(scope.iter_desc())
            for el in cands:
                if simple_match(el, p):
                    nxt.append(el)
        if kind == 'eq':
            n = int(arg) if arg else 0
            nxt = [nxt[n]] if 0 <= n < len(nxt) else []
        cur = nxt
        if not cur:
            break
    return cur


# ---------- Legado 链式语法（class./tag./id./children/索引/排除） ----------

class Step(object):
    __slots__ = ('kind', 'name', 'index', 'neg', 'from_end', 'exclude', 'pseudo')

    def __init__(self, kind, name=None, index=None, neg=False, from_end=False,
                 exclude=None, pseudo=None):
        self.kind = kind
        self.name = name
        self.index = index
        self.neg = neg
        self.from_end = from_end
        self.exclude = exclude or []
        self.pseudo = pseudo


def _split_exclude(name):
    """``dd!0:1:2`` -> ('dd', [0,1,2])：Legado 多下标排除写法。"""
    if '!' not in name:
        return name, []
    head, tail = name.split('!', 1)
    idxs = []
    for t in tail.split(':'):
        t = t.strip()
        if t.isdigit():
            idxs.append(int(t))
    return head, idxs


def _split_index(rest):
    neg = False
    idx = None
    from_end = False
    if rest.startswith('!'):
        neg = True
        rest = rest[1:]
    if '.' in rest:
        head, tail = rest.rsplit('.', 1)
        if head:
            rest = head
        if tail.isdigit():
            idx = int(tail)
        elif tail.startswith('-') and tail[1:].isdigit():
            from_end = True
            idx = int(tail[1:])
    return rest, idx, neg, from_end


def parse_step(tok):
    tok = tok.strip()
    if not tok:
        return None
    low = tok.lower()
    if low in ('text', 'textnodes'):
        return Step('text')
    if low == 'html':
        return Step('html')
    if low == 'children' or low.startswith('children.'):
        name, idx, neg, fe = _split_index(low)
        return Step('children', None, idx, neg, fe)
    if low.startswith('class.'):
        name, excl = _split_exclude(tok[6:])
        name, idx, neg, fe = _split_index(name)
        return Step('class', name, idx, neg, fe, excl)
    if low.startswith('id.'):
        name, excl = _split_exclude(tok[3:])
        name, idx, neg, fe = _split_index(name)
        return Step('id', name, idx, neg, fe, excl)
    if low.startswith('tag.'):
        name, excl = _split_exclude(tok[4:])
        name, idx, neg, fe = _split_index(name)
        return Step('tag', name, idx, neg, fe, excl)
    if tok.startswith('.'):
        name, excl = _split_exclude(tok[1:])
        name, idx, neg, fe = _split_index(name)
        return Step('class', name, idx, neg, fe, excl)
    if tok.startswith('#'):
        name, excl = _split_exclude(tok[1:])
        name, idx, neg, fe = _split_index(name)
        return Step('id', name, idx, neg, fe, excl)
    if tok.startswith('!'):
        try:
            return Step('index', None, int(tok[1:]), True)
        except ValueError:
            return None
    if tok.isdigit():
        return Step('index', None, int(tok), False)
    if re.match(r'^[a-zA-Z][\w-]*$', tok):
        return Step('tag', tok.lower(), None, False)
    if re.match(r'^[a-zA-Z][\w-]*\.\-?\d+$', tok):
        name, idx, neg, fe = _split_index(tok)
        return Step('tag', name.lower(), idx, neg, fe)
    pm = PSEUDO_RE.match(tok)
    if pm and pm.group(1):
        head = pm.group(1).strip()
        pseudo = (pm.group(2), pm.group(3))
        if re.match(r'^[a-zA-Z][\w-]*$', head):
            return Step('tag', head.lower(), None, False, False, None, pseudo)
        return Step('sel', tok)
    nm = NOT_RE.match(tok)
    if nm and nm.group(1):
        head = nm.group(1).strip()
        if re.match(r'^[a-zA-Z][\w-]*$', head):
            return Step('tag', head.lower(), None, False, False, None,
                        ('not', nm.group(2)))
        return Step('sel', tok)
    return None


def _pick_index(cands, st):
    if st.exclude:
        drop = set(st.exclude)
        return [c for i, c in enumerate(cands) if i not in drop]
    if st.index is None:
        return cands
    if st.neg:
        if len(cands) > st.index:
            return cands[:st.index] + cands[st.index + 1:]
        return cands
    if st.from_end:
        pos = len(cands) - st.index
        if 0 <= pos < len(cands):
            return cands[pos:pos + 1]
        return []
    return cands[st.index:st.index + 1]


def chain_find(scopes, steps):
    cur = list(scopes)
    for st in steps:
        if st.kind == 'index':
            nxt = []
            for scope in cur:
                cands = list(scope.iter_desc())
                nxt.extend(_pick_index(cands, st))
            cur = nxt
            continue
        if st.kind == 'children':
            nxt = []
            for scope in cur:
                cands = [c for c in scope.children if isinstance(c, El)]
                nxt.extend(_pick_index(cands, st))
            cur = nxt
            if not cur:
                break
            continue
        if st.kind == 'sel':
            nxt = []
            for scope in cur:
                cands = [el for el in css_find(scope, st.name) if el is not scope]
                nxt.extend(_pick_index(cands, st))
            cur = nxt
            if not cur:
                break
            continue
        nxt = []
        matched = []
        for scope in cur:
            cands = []
            for el in scope.iter_desc():
                if st.kind == 'class' and st.name in el.classes():
                    cands.append(el)
                elif st.kind == 'id' and (el.attrs.get('id') or '') == st.name:
                    cands.append(el)
                elif st.kind == 'tag' and el.tag == st.name:
                    cands.append(el)
            if st.pseudo and st.pseudo[0] != 'eq':
                kind, arg = st.pseudo
                cands = [el for el in cands if _match_pseudo(el, kind, arg)]
            matched.extend(cands)
        if st.pseudo and st.pseudo[0] == 'eq':
            n = int(st.pseudo[1]) if st.pseudo[1] else 0
            matched = [matched[n]] if 0 <= n < len(matched) else []
        nxt.extend(_pick_index(matched, st))
        cur = nxt
        if not cur:
            break
    return cur


# ---------- JsonPath 子集 ----------

def json_path_multi(obj, path):
    """逐层展开求值：``*`` 作用于 list 时展开每个元素。"""
    p = path.strip()
    if '&&' in p:
        p = p.split('&&')[-1].strip()
    if p.startswith('{{') and p.endswith('}}'):
        p = p[2:-2].strip()
    if p.startswith('@json:'):
        p = p[6:].strip()
    if p.startswith('$'):
        p = p[1:]
        if p.startswith('.'):
            p = p[1:]
    p = p.replace('[', '.').replace(']', '')
    segs = [s for s in p.split('.') if s]
    cur = [obj]
    for seg in segs:
        nxt = []
        for c in cur:
            if seg == '*':
                if isinstance(c, list):
                    nxt.extend(c)
                elif isinstance(c, dict):
                    nxt.extend(c.values())
            elif isinstance(c, dict):
                if seg in c:
                    nxt.append(c[seg])
            elif isinstance(c, list):
                if seg.isdigit():
                    i = int(seg)
                    if i < len(c):
                        nxt.append(c[i])
                else:
                    for e in c:
                        if isinstance(e, dict) and seg in e:
                            nxt.append(e[seg])
        cur = nxt
        if not cur:
            break
    return cur


def json_collect(values):
    out = []
    for v in values:
        if isinstance(v, list):
            out.extend(v)
        elif isinstance(v, dict):
            sub = json_items(v)
            out.extend(sub if sub else [v])
        else:
            out.append(v)
    return out


def json_items(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for k in ('list', 'data', 'book', 'books', 'items', 'result', 'rows'):
            v = value.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                for k2 in ('list', 'data', 'books', 'items'):
                    v2 = v.get(k2)
                    if isinstance(v2, list):
                        return v2
    return []


# ---------- 求值入口 ----------

def eval_rule(rule, doc=None, js=None, item=None):
    """对 HTML 文档（doc）或 JSON 载荷（js）求值一条 Legado 规则，返回值列表。"""
    if rule is None:
        return []
    base, rx, repl = split_hash(str(rule))
    base = base.strip()
    hash_first = len(str(rule).split('##')) > 3
    base, js_expr = _split_js_suffix(base)
    base = base.strip()
    if not base and not js_expr:
        return []
    out = []
    if js is not None:
        # JSON 列表项字段在当前条目上求值（对齐 Legado：字段规则相对 bookList 单元素）
        obj = item if item is not None else js
        out = json_collect(json_path_multi(obj, base))
    elif base.startswith('@css:'):
        sel = base[5:].strip()
        attr = None
        if '@' in sel:
            head, tail = sel.rsplit('@', 1)
            if re.match(r'^[a-zA-Z_][\w-]*$', tail.strip()):
                attr = tail.strip().lower()
                sel = head
        root = item if item is not None else doc
        els = css_find(root, sel) if root is not None else []
        if attr is None:
            out = list(els)
        elif attr in ('text', 'textnodes'):
            out = [e.text() for e in els]
        else:
            out = [e.attrs.get(attr, '') for e in els]
    else:
        raw_steps = base.split('@')
        first = raw_steps[0].strip()
        if (' ' in first or '[' in first) and not first.startswith('<'):
            sel = first
            attr = None
            if len(raw_steps) > 1 and re.match(r'^[a-zA-Z_][\w-]*$', raw_steps[-1].strip()):
                attr = raw_steps[-1].strip().lower()
            root = item if item is not None else doc
            els = css_find(root, sel) if root is not None else []
            if attr is None:
                out = list(els)
            elif attr in ('text', 'textnodes'):
                out = [e.text() for e in els]
            else:
                out = [e.attrs.get(attr, '') for e in els]
            if js_expr:
                return [_eval_js_concat(js_expr, out)]
            return [apply_hash(v, rx, repl, hash_first) if isinstance(v, str) else v
                    for v in out]
        steps = [parse_step(s) for s in raw_steps]
        if any(s is None for s in steps):
            return []
        terminal = None
        last = raw_steps[-1].strip()
        if steps and steps[-1].kind == 'text':
            terminal = steps.pop()
        elif steps and steps[-1].kind == 'html':
            terminal = steps.pop()
        elif last.lower() not in COMMON_TAGS and re.match(r'^[a-zA-Z_][\w-]*$', last):
            terminal = Step('attr', last.lower())
            steps.pop()
        root = item if item is not None else doc
        if not isinstance(root, El):
            return []
        els = chain_find([root], steps) if steps else [root]
        if terminal is None:
            out = list(els)
        elif terminal.kind == 'text':
            out = [e.text() for e in els]
        elif terminal.kind == 'html':
            out = [''.join(c if isinstance(c, str) else '' for c in e.children) for e in els]
        else:
            out = [e.attrs.get(terminal.name, '') for e in els]
    if js_expr:
        return [_eval_js_concat(js_expr, out)]
    res = []
    for v in out:
        if isinstance(v, str):
            res.append(apply_hash(v, rx, repl, hash_first))
        elif isinstance(v, (int, float, bool)):
            res.append(apply_hash(str(v), rx, repl, hash_first))
        else:
            res.append(v)
    return res


def rule_items(rule, doc=None, js=None):
    """返回 bookList 规则命中的条目列表（getElements 语义）。"""
    base, rx, repl = split_hash(str(rule or ''))
    base = base.strip()
    if not base:
        return []
    if js is not None:
        return json_collect(json_path_multi(js, base))
    if base.startswith('@css:'):
        sel = base[5:].strip()
        if '@' in sel:
            head, tail = sel.rsplit('@', 1)
            if re.match(r'^[a-zA-Z_][\w-]*$', tail.strip()):
                sel = head
        return css_find(doc, sel) if doc is not None else []
    raw_steps = base.split('@')
    first = raw_steps[0].strip()
    if (' ' in first or '[' in first) and not first.startswith('<'):
        return css_find(doc, first) if doc is not None else []
    steps = [parse_step(s) for s in raw_steps]
    if any(s is None for s in steps):
        return []
    if steps and steps[-1].kind in ('text', 'html'):
        steps = steps[:-1]
    if not steps:
        return []
    return chain_find([doc], steps) if doc is not None else []


# ---------- 候选预验（本技能封装，非移植） ----------

# 书名噪声词：命中即不像「书名」（iatneh proposer 同源词表，精选子集）
NAME_NOISE_RE = re.compile(
    r'(推荐|排行|榜单|热门|更多|首页|上一页|下一页|点击|阅读|全文|目录|'
    r'书友|求票|收藏|投票|举报|广告|返回|顶部|底部|展开|收起|详情|简介)', re.I)
# 书名链接路径的常见语义段（iatneh _plausible_prefix 子集）
PLAUSIBLE_SEG_RE = re.compile(r'\d|book|read|novel|info|detail|item|view', re.I)


def _good_book_url(u):
    u = str(u or '').strip()
    if not u or u.startswith(('javascript:', '#', 'mailto:')):
        return False
    path = u.split('?')[0].split('#')[0]
    segs = [s for s in path.split('/') if s]
    if not segs:
        return False
    tail = segs[-1]
    if tail.endswith(('.css', '.js', '.ico', '.xml')):
        return False
    return True


def _name_ok(name):
    name = re.sub(r'\s+', ' ', str(name or '')).strip()
    if not name or len(name) < 2 or len(name) > 40:
        return False
    return not NAME_NOISE_RE.search(name)


def _plausible_prefix(prefix):
    if not prefix:
        return False
    segs = [s for s in prefix.split('/') if s]
    if len(segs) >= 2:
        return True
    return bool(segs and PLAUSIBLE_SEG_RE.search(segs[0]))


def _common_prefix(paths):
    segs = [str(p or '').split('?')[0].split('#')[0].split('/') for p in paths if p]
    if not segs:
        return ''
    common = []
    for parts in zip(*segs):
        if len(set(parts)) == 1:
            common.append(parts[0])
        else:
            break
    return '/'.join(common)


def preflight(html, cands, js=None, max_items=60, min_items=3, min_ratio=0.6):
    """候选规则本机预验。

    参数：html 为分类页响应文本（HTML 时建 DOM；JSON 载荷直接传 js）；
    cands 为候选规则 dict 列表（须含 bookList/name/bookUrl）。

    返回 [(cand, diag)]，diag 含 items/name/url/ratio/name_ok/keep；
    keep=False 的候选不送真机。引擎不支持或解析失败的候选 keep=None
    （未判定，仍送真机——离线预验只滤「确定差」的候选）。
    """
    doc = None
    if js is None and html:
        try:
            doc = parse_html(html)
        except Exception:
            doc = None
    out = []
    for c in cands:
        bl = str((c or {}).get('bookList') or '').strip()
        if not bl:
            out.append((c, {'keep': None, 'reason': 'no_booklist'}))
            continue
        # 引擎不支持面：脚本/模板/未识别语法一律「未判定」，不冒充 0 条目误杀
        if bl.startswith('@js:') or '<js>' in bl or '{{' in bl:
            out.append((c, {'keep': None, 'reason': 'engine_skip'}))
            continue
        try:
            items = rule_items(bl, doc=doc, js=js)
        except Exception:
            items = None
        if items is None:
            out.append((c, {'keep': None, 'reason': 'engine_skip'}))
            continue
        diag = {'items': len(items)}
        if not items:
            out.append((c, dict(diag, keep=False, reason='zero_items')))
            continue
        if len(items) > max_items:
            out.append((c, dict(diag, keep=False, reason='too_many')))
            continue
        urls, names = [], []
        for it in items[:8]:
            try:
                uv = eval_rule(str(c.get('bookUrl') or ''), doc=doc, js=js, item=it)
            except Exception:
                uv = []
            u = next((v for v in uv if isinstance(v, str) and v.strip()), '')
            urls.append(u)
            try:
                nv = eval_rule(str(c.get('name') or ''), doc=doc, js=js, item=it)
            except Exception:
                nv = []
            names.append(re.sub(r'\s+', ' ', next(
                (v for v in nv if isinstance(v, str) and v.strip()), '')).strip())
        filled = [u for u in urls if u]
        if not filled:
            out.append((c, dict(diag, keep=False, reason='no_url')))
            continue
        prefix_ok = _plausible_prefix(_common_prefix(filled))
        good = [u for u in filled if _good_book_url(u) or prefix_ok]
        ratio = len(good) / float(len(urls))
        uniq = len(set(n for n in names if n)) / float(len([n for n in names if n])) \
            if any(n for n in names) else 0.0
        name_ok = _name_ok(names[0]) if names and names[0] else False
        diag.update({'ratio': round(ratio, 2), 'uniq': round(uniq, 2),
                     'name': names[0] if names else '', 'name_ok': name_ok,
                     'prefix_ok': prefix_ok})
        if ratio < min_ratio or len(items) < min_items:
            out.append((c, dict(diag, keep=False, reason='quality_gate')))
        else:
            out.append((c, dict(diag, keep=True)))
    return out
