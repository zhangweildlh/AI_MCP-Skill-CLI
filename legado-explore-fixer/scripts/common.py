# -*- coding: utf-8 -*-
"""公共函数库（通用核心）：
- exploreUrl 三格式解析（JSON数组 / 标题::URL / @js脚本）
- URL 归一化（<a,b,c> 候选项 / {{page}} / 相对路径 / 前导冒号）
- debug_source 日志解析（书籍总数 / 根因判定）
- 发现容器列表截断安全计数、逐源精确覆盖矩阵
- 发现容器准入 / 剔除交叉判据与既有容器复测计划（唯一权威定义）
- 来源加载与参数解析
不针对任何特定书源或分组；所有词汇原样处理，不做过滤。
"""
import json
from collections import Counter
import ast
import os
import re
import time
import argparse
from urllib.parse import urljoin


# 站点拦截/人机校验标记（大小写不敏感匹配正文前 4000 字符）
WAF_MARKERS = ("Verify Yourself", "验证码", "身份验证", "Just a moment", "cf-browser-verification",
               "GOEDGE_WAF", "captcha", "Access denied", "请开启JavaScript", "安全检查",
               "浏览器标识异常", "人机验证", "滑动验证", "cf 盾", "cf盾", "5 秒盾")
# 需登录/鉴权标记
AUTH_MARKERS = ("需要登录", "请先登录", "登录后查看", "尚未登录", "未登录", "login_required",
                "LoginRequired", "会员专享", "VIP专享", "付费墙")
# 限流标记
RATE_MARKERS = ("频繁请求", "搜索间隔", "请求过于频繁", "请求过多", "rate_limit",
                "too many requests", "429")


# ---------- 参数 ----------
def base_parser(desc):
    p = argparse.ArgumentParser(description=desc)
    p.add_argument("--in", dest="inp", help="输入 JSON 路径")
    p.add_argument("--out", dest="out", help="输出 JSON 路径")
    p.add_argument("--sources", help="书源集合 JSON 路径")
    p.add_argument("--file", help="权威书源文件 JSON 路径")
    p.add_argument("--group", default="", help="目标分组标记；留空不过滤")
    p.add_argument("--timeout", type=int, default=40, help="debug_source 超时秒")
    return p


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump_json(obj, path):
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


# ---------- 长任务可观测性 ----------
def note(*parts):
    """即时输出：长任务重定向到日志时禁用块缓冲，避免被误判为死循环。"""
    print(*parts, flush=True)


def add_progress_args(p):
    p.add_argument("--checkpoint-every", type=int, default=0,
                   help="每 N 条增量落盘一次进度（0=不落盘）；长任务建议 20")
    p.add_argument("--max-seconds", type=int, default=0,
                   help="整阶段超时预算秒（0=不限）；防止单源长时间挂起")
    p.add_argument("--progress-file", default="", help="进度文件路径（缺省 <out>.progress.json）")
    return p


class Progress:
    def __init__(self, args, total, label="PROGRESS"):
        self.every = getattr(args, "checkpoint_every", 0) or 0
        self.max_seconds = getattr(args, "max_seconds", 0) or 0
        self.total = total
        self.label = label
        self.start = time.time()
        self.path = getattr(args, "progress_file", "") or (
            (args.out + ".progress.json") if getattr(args, "out", "") else "")

    def tick(self, done, extra=None):
        elapsed = time.time() - self.start
        if self.max_seconds and elapsed > self.max_seconds:
            raise TimeoutError(
                "%s超时：%.0fs > %ds，已完成 %d/%d；请调大 --max-seconds 或分片处理"
                % (self.label, elapsed, self.max_seconds, done, self.total))
        if self.every and done % self.every == 0:
            note("%s: %d/%d elapsed=%.0fs" % (self.label, done, self.total, elapsed))
            if self.path:
                dump_json({"done": done, "total": self.total, "elapsed": round(elapsed, 1),
                           "extra": extra or {}}, self.path)

    def done(self, extra=None):
        if self.path and os.path.exists(self.path):
            try:
                os.remove(self.path)
            except OSError:
                pass
        note("%s: DONE %d/%d elapsed=%.0fs" % (self.label, self.total, self.total,
                                              time.time() - self.start))


# ---------- exploreUrl 三格式解析 ----------
def lenient_json(raw):
    """宽松 JSON 解析：无引号 key 补引号、单引号字符串转双引号、尾逗号去除。

    真机实证：现网大量 exploreUrl 呈 JSON 形态但非严格 JSON（JS 对象字面量、
    单引号、尾逗号），严格 json.loads 失败后被当文本行拆出畸形 URL。本函数
    提供降级通道：成功返回解析对象（list/dict），失败返回 None。宽松解析成功
    属「源不规范」信号，由 lint 单独告警，不在解析层静默吞掉。
    """
    s = str(raw or "").strip()
    if not s:
        return None
    s = re.sub(r",\s*([\]}])", r"\1", s)
    s = re.sub(r"([{,]\s*)([A-Za-z_][\w-]*)\s*:", r'\1"\2":', s)
    s = re.sub(r"'([^']*)'", lambda m: '"' + m.group(1).replace('"', '\\"') + '"', s)
    try:
        return json.loads(s)
    except Exception:
        return None


def extract_js_urls(js):
    """从 JS 脚本文本提取内嵌的 http(s) URL（去重，剥尾随引号逗号）。

    降级用途：@js:/<js> 形态 exploreUrl 在 App 端求值失败时，脚本里通常
    仍内嵌了各分类的真实地址，静态提取出来作为候选入口实测。
    """
    out, seen = [], set()
    for m in re.finditer(r"https?://[^\s'\"<>\\)]+", str(js or "")):
        u = m.group(0).rstrip('",')
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def extract_json_tail(eu):
    """「URL 前缀 + JSON 数组」拼接形态降级：取第一个 ``[`` 起的 JSON 段宽松解析。

    真机实证（豆瓣阅读）：exploreUrl 写成 ``https://站点/[{...分类...}]``，
    整串既非合法 JSON 也非 ``标题::URL`` 文本行。剥掉 URL 前缀后 JSON 段
    宽松可解析即采用；失败返回 None。
    """
    eu = str(eu or "").strip()
    i = eu.find("[")
    if i <= 0:
        return None
    arr = lenient_json(eu[i:])
    return arr if isinstance(arr, list) and arr else None


def classify_explore(eu):
    eu = str(eu or "").strip()
    if eu.startswith("@js:") or eu.startswith("<js>"):
        return "JS_SCRIPT"
    try:
        json.loads(eu)
        return "JSON_ARRAY"
    except Exception:
        if lenient_json(eu) is not None or extract_json_tail(eu) is not None:
            return "JSON_LENIENT"
        return "TITLE_URL"


def parse_title_url(text):
    """按 APP 原生 (&|\\n)+ 分割 + '::' 拆分。"""
    kinds = []
    for part in re.split(r"(&&|\n)+", text):
        part = part.strip()
        if not part:
            continue
        if "::" in part:
            title, url = part.split("::", 1)
        else:
            title, url = "", part
        kinds.append({"title": title.strip(), "url": url.strip()})
    return kinds


def extract_eval_result(text):
    """从 eval_js 返回文本取 '-- 结果 --' 段。
    注意：不能用 '耗时' 硬切——结果 JSON 内可能含'耗时'字样(如 {'title':'耗时榜'})，
    硬切会把合法 JSON 截断成非法片段，导致 JS 源被误判 JS_EVAL_FAIL。
    策略：先取整段尝试 JSON 解析；只在明确是脚本日志尾行时才剥离耗时。"""
    if "-- 结果 --" not in text:
        return ""
    seg = text.split("-- 结果 --", 1)[1].strip()
    # 优先整段作为 JSON（含耗时字样的合法 JSON 可正确保留）
    try:
        json.loads(seg)
        return seg
    except Exception:
        pass
    # 非 JSON：按行取结果段，跳过以'耗时'开头的计时尾行
    lines = [ln for ln in seg.splitlines() if ln.strip() and not ln.strip().startswith("耗时")]
    return "\n".join(lines).strip()


def parse_kinds(source, mcp=None, eval_timeout=60):
    """返回 (kinds:list[dict], fmt:str)。JS_SCRIPT 需 mcp 在 App JS 环境求值。

    降级通道（真机 E2E 实证缺陷修复）：
    - JSON 严格解析失败 → 宽松解析（无引号 key/单引号/尾逗号）；
    - JS 求值失败 → 从脚本文本静态提取内嵌 http(s) URL 作候选入口。
    """
    eu = str(source.get("exploreUrl") or "").strip()
    if not eu:
        return [], "EMPTY"
    fmt = classify_explore(eu)
    if fmt in ("JSON_ARRAY", "JSON_LENIENT"):
        if fmt == "JSON_ARRAY":
            try:
                arr = json.loads(eu)
                return (arr if isinstance(arr, list) else []), fmt
            except Exception:
                arr = lenient_json(eu)
                if isinstance(arr, list) and arr:
                    return arr, fmt
                return [], "JSON_PARSE_FAIL"
        arr = lenient_json(eu)
        if isinstance(arr, list) and arr:
            return arr, fmt
        arr = extract_json_tail(eu)
        if isinstance(arr, list) and arr:
            return arr, fmt
        return parse_title_url(eu), fmt
    if fmt == "JS_SCRIPT":
        if mcp is None:
            return [], "JS_NEEDS_MCP"
        js = eu[4:] if eu.startswith("@js:") else (eu[4:eu.rfind("<")] if "<" in eu else eu[4:])
        r = mcp.call("eval_js", {"js": js, "url": source.get("bookSourceUrl"), "timeoutSec": eval_timeout})
        seg = extract_eval_result(r.get("text", ""))
        if r.get("isError") or not seg:
            urls = extract_js_urls(js)
            if urls:
                return [{"title": "", "url": u} for u in urls], fmt
            return [], "JS_EVAL_FAIL"
        try:
            arr = json.loads(seg)
            if isinstance(arr, list):
                return arr, fmt
        except Exception:
            pass
        return parse_title_url(seg), fmt
    return parse_title_url(eu), fmt


def resolve_url(raw, base):
    """URL 归一化：{{page}} 表达式按 page=1 求值；<a,b,c> 按 Legado 语义取第 1 项；
    前导冒号去除；相对路径转绝对。

    语义对齐源码（AnalyzeUrl.replaceKeyPageJs / <a,b,c> 模板）：
    - `<a,b,c>` 按当前页码取第 page 项，page=1 取第 1 项——首项可为空
      （`<,{{page}}>` 表示首页无页码），不再是「首个非空」；
    - `{{...page...}}` 支持算术/比较/三元表达式（如 `{{(page-1)*20}}`、
      `{{page-1==0?"":page}}`），按 page=1 求值；不含 page 的模板原样保留。
    """
    raw = str(raw or "").strip()
    if not raw or raw.startswith("javascript:"):
        return ""

    def repl(mo):
        parts = mo.group(1).split(",")
        if parts:
            return parts[0].strip()
        return ""

    raw = re.sub(r"<([^<>]*)>", repl, raw)
    raw = re.sub(r"\{\{([^{}]*)\}\}", lambda m: eval_page_expr(m.group(1)), raw)
    if raw.startswith(":"):
        raw = raw[1:]
    if raw.startswith("http://") or raw.startswith("https://"):
        return raw
    return urljoin(base, raw)


# 页码表达式白名单求值（ast 节点白名单，page 固定为 1）
_AST_OK = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Load,
           ast.Compare, ast.IfExp, ast.BoolOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
           ast.Mod, ast.Pow, ast.Eq, ast.NotEq, ast.Lt, ast.Gt, ast.LtE, ast.GtE,
           ast.And, ast.Or, ast.Not, ast.USub, ast.UAdd)
_TERN_RE = re.compile(r"^(.+)\?(.+):(.+)$", re.S)


def _ast_ok(node):
    if not isinstance(node, _AST_OK):
        return False
    for child in ast.iter_child_nodes(node):
        if not _ast_ok(child):
            return False
    return True


def _page_scalar(expr):
    """把含 page 的算术/比较表达式按 page=1 求值；失败返回 1。"""
    expr = expr.replace("===", "==").replace("!==", "!=")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except Exception:
        return 1
    if not _ast_ok(tree.body):
        return 1
    try:
        return eval(compile(tree, "<page>", "eval"), {"__builtins__": {}}, {"page": 1})
    except Exception:
        return 1


def eval_page_expr(expr):
    """{{...}} 内含 page 的表达式按 page=1 求值；支持 JS 三元 `cond ? a : b`；
    不含 page 的模板原样返回（保留 {{key}} 等占位不被破坏）。
    """
    expr = (expr or "").strip()
    if not re.search(r"\bpage\b", expr):
        return "{{" + expr + "}}"
    m = _TERN_RE.match(expr)
    if m:
        cond = _page_scalar(m.group(1))
        branch = (m.group(2) if cond else m.group(3)).strip()
        if branch == "":
            return ""
        if re.match(r"^(['\"]).*\1$", branch):
            return branch[1:-1]
        if re.match(r"^-?\d+$", branch):
            return branch
        return eval_page_expr(branch)
    return str(_page_scalar(expr))


def kind_urls(kinds, base):
    """从 kinds 提取去重后的 [(title, absolute_url)]。"""
    out = []
    for k in kinds:
        if not isinstance(k, dict):
            continue
        u = resolve_url(k.get("url"), base)
        t = str(k.get("title") or "").strip()
        if u and u not in [x[1] for x in out]:
            out.append((t, u))
    return out


# ---------- URL 尾部选项解析 ----------
# 移植自 GitHub farfarfun-read/funread（MIT）的 engine/fetch.py 核心三件套：
# 从末尾找配平 {...}、GSON 宽松对齐解析、url,{options} 切分。真机实证：
# 选项段语法成立但内容读不懂时也必须从 URL 摘掉——带着 ,{...} 发请求必然 404。
_LAX_IDENT_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-$.")


def _find_trailing_json(text):
    """从末尾找配平的 ``{...}`` 起始下标；不能 split(",")——URL 与 JSON 值里都可能有逗号。"""
    stripped = text.rstrip()
    if not stripped.endswith("}"):
        return None
    depth = 0
    in_string = False
    index = len(stripped) - 1
    while index >= 0:
        char = stripped[index]
        if in_string:
            if char == '"' and (index == 0 or stripped[index - 1] != "\\"):
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "}":
            depth += 1
        elif char == "{":
            depth -= 1
            if depth == 0:
                return index
        index -= 1
    return None


def _is_number_word(word):
    try:
        float(word)
    except ValueError:
        return False
    return True


def _relax_lax_json(text):
    """把 JS 对象字面量修成合法 JSON：单引号串、裸键名、裸字符串值、尾逗号、
    字符串外二次编码反斜杠（Legado 端 GSON 宽松模式本就接受，属行为对齐非容错）。"""
    out = []
    index = 0
    total = len(text)
    while index < total:
        char = text[index]
        if char == '"':
            out.append(char)
            index += 1
            while index < total:
                out.append(text[index])
                if text[index] == "\\" and index + 1 < total:
                    index += 1
                    out.append(text[index])
                elif text[index] == '"':
                    index += 1
                    break
                index += 1
            continue
        if char == "\\":
            nxt = text[index + 1] if index + 1 < total else ""
            if nxt in "ntr":
                out.append(" ")
                index += 2
            else:
                index += 1
            continue
        if char == "'":
            index += 1
            buf = []
            while index < total and text[index] != "'":
                if text[index] == "\\" and index + 1 < total:
                    buf.append(text[index + 1] if text[index + 1] != "'" else "'")
                    index += 2
                    continue
                buf.append(text[index])
                index += 1
            index += 1
            out.append(json.dumps("".join(buf), ensure_ascii=False))
            continue
        if char in _LAX_IDENT_CHARS:
            start = index
            while index < total and text[index] in _LAX_IDENT_CHARS:
                index += 1
            word = text[start:index]
            after = index
            while after < total and text[after].isspace():
                after += 1
            if after < total and text[after] == ":":
                out.append(json.dumps(word, ensure_ascii=False))
            elif word in ("true", "false", "null") or _is_number_word(word):
                out.append(word)
            else:
                out.append(json.dumps(word, ensure_ascii=False))
            continue
        if char in "}]":
            while out and (out[-1].isspace() or out[-1] == ","):
                if out[-1] == ",":
                    out.pop()
                    break
                out.pop()
        out.append(char)
        index += 1
    return "".join(out)


def loads_lax(text):
    """按 GSON 宽松程度解析一段 JSON；失败返回 None。"""
    stripped = (text or "").strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except Exception:
        pass
    try:
        return json.loads(_relax_lax_json(stripped))
    except Exception:
        return None


def split_url_options(raw):
    """把 ``url,{options}`` 切成 ``(url, options_dict)``；无选项返回 ``(原文, {})``。

    选项段语法上成立（逗号 + 配平 ``{}``）但内容读不懂时同样摘除——只摘不拼。
    """
    text = (raw or "").strip()
    if not text:
        return "", {}
    start = _find_trailing_json(text)
    if start is None or start == 0:
        return text, {}
    head = text[:start].rstrip()
    if not head.endswith(","):
        return text, {}
    options = loads_lax(text[start:])
    url = head[:-1].rstrip()
    if not isinstance(options, dict):
        return url, {}
    return url, options


def parse_url_options(raw, default_headers=None):
    """解析一条带选项的 URL 规则，返回
    ``{"url","method","body","charset","headers"}``；无选项段时按 GET 直发。
    """
    url, options = split_url_options(raw)
    headers = dict(default_headers or {})
    raw_headers = options.get("headers")
    if isinstance(raw_headers, dict):
        headers.update({str(k): str(v) for k, v in raw_headers.items()})
    elif isinstance(raw_headers, str) and raw_headers.strip():
        parsed = loads_lax(raw_headers)
        if isinstance(parsed, dict):
            headers.update({str(k): str(v) for k, v in parsed.items()})
    body = options.get("body", "")
    if isinstance(body, (dict, list)):
        body = json.dumps(body, ensure_ascii=False)
    method = str(options.get("method") or ("POST" if body else "GET")).upper()
    return {
        "url": url,
        "method": method,
        "body": str(body or ""),
        "charset": str(options.get("charset") or ""),
        "headers": headers,
    }


# ---------- debug_source 结果解析 ----------
def count_books(text):
    for ln in (text or "").splitlines():
        mm = re.search(r"书籍总数:\s*(\d+)", ln)
        if mm:
            return int(mm.group(1))
    return None


def root_cause(text):
    """按日志特征判根因，避免盲目重试。
    归一顺序：站点拦截/安全校验 > 网络层 > 协议/下载链接 > 鉴权/限流 > 错误页
    > 脚本运行时 > 空列表 > 无书籍；均不命中记 UNKNOWN。"""
    t = text or ""
    low = t.lower()
    for k in WAF_MARKERS:
        if k.lower() in low:
            return "WAF_BLOCK"
    if "Connection reset" in t or "ERR_CONNECTION" in t or "ERR_CONNECTION_REFUSED" in t:
        return "NETWORK_RESET"
    if "timed out" in low or "timeout" in low or "TimeoutException" in t or "超时" in t:
        return "NET_TIMEOUT"
    if "SSLHandshakeException" in t or "SSLException" in t or "CertPathValidator" in t \
            or "certificate" in low:
        return "NET_SSL"
    if "Expected URL scheme" in t or "MalformedURLException" in t:
        return "BAD_URL_SCHEME"
    if "下载链接为空" in t:
        return "EMPTY_DOWNLOAD_LINK"
    for k in AUTH_MARKERS:
        if k in t:
            return "LOGIN_REQUIRED"
    if any(k.lower() in low for k in RATE_MARKERS):
        return "RATE_LIMITED"
    if re.search(r"error_page|class=[\"']error", t):
        return "ERROR_PAGE"
    if "EcmaError" in t or "SyntaxError" in t or "JSONException" in t or "Unexpected token" in t:
        return "JS_EVAL_FAIL"
    if "NullPointerException" in t or "null 的属性" in t or "undefined 的属性" in t \
            or "Cannot read property" in t:
        return "JS_RUNTIME_FAIL"
    if "列表大小:0" in t:
        return "EMPTY_LIST"
    if "未获取到书籍" in t:
        return "NO_BOOKS"
    return "UNKNOWN"


# 站点侧不可修根因：命中即跳过复测/逆向，不反复撞击站点
UNFIXABLE_CAUSES = {"NETWORK_RESET", "EMPTY_DOWNLOAD_LINK", "ERROR_PAGE", "WAF_BLOCK"}

# 检测状态 → 判定分桶（UNJUDGED 不冒充有效/失效，须复测）
STATUS_BUCKETS = {"PASS": "PASS", "FAIL": "FAIL", "NO_KIND_URL": "NO_ENTRY",
                  "NO_RESULT": "UNJUDGED", "TOOL_ERROR": "UNJUDGED"}


def status_bucket(status):
    return STATUS_BUCKETS.get(str(status or ""), "UNJUDGED")


def classify_detect_log(text, is_error=False):
    """把 debug_source 返回文本归一成 (status, reason, book_count)。
    缺「书籍总数」行时不判规则失效：工具报错记 TOOL_ERROR，其余记 NO_RESULT（分桶 UNJUDGED）。"""
    cnt = count_books(text)
    if cnt is None:
        status = "TOOL_ERROR" if is_error else "NO_RESULT"
        return status, status, None
    if cnt > 0:
        return "PASS", "", cnt
    return "FAIL", root_cause(text), cnt


def summarize_detect(rows):
    """检测结果汇总（状态/分桶/根因/格式四维计数），供脚本输出与报告复用。"""
    return {
        "total": len(rows),
        "status_dist": dict(Counter(r.get("status") for r in rows)),
        "bucket_dist": dict(Counter(status_bucket(r.get("status")) for r in rows)),
        "reason_dist": dict(Counter(r.get("reason") or "PASS" for r in rows)),
        "fmt_dist": dict(Counter(r.get("fmt") for r in rows)),
    }


# ---------- 来源筛选 ----------
def filter_sources(sources, group=""):
    if not group:
        return list(sources)
    return [s for s in sources if str(s.get("bookSourceGroup") or "").strip() == group]


def rule_effective(rule):
    """判定 ruleExplore 是否具备最小可用结构（不针对具体站点）。"""
    if isinstance(rule, dict):
        return bool(str(rule.get("bookList") or "").strip())
    if isinstance(rule, str):
        return "bookList" in rule
    return False


def eligible(sources, require_rule=False):
    """可加入发现页的源：启用发现 + exploreUrl 非空。
    require_rule=True 时额外要求 ruleExplore 有效（推荐给 detect/verify，
    避免无列表规则的源占用大量 debug_source 实测时间）。"""
    return [s for s in sources
            if s.get("enabledExplore")
            and str(s.get("exploreUrl") or "").strip()
            and (not require_rule or rule_effective(s.get("ruleExplore")))]


def find_source(sources, url):
    return next((s for s in sources if s.get("bookSourceUrl") == url), None)


# ---------- 发现容器列表：截断安全 ----------
# 服务端 McpFormat.TRUNCATE_LIMIT=100000 会截断容器列表 JSON。
# 铁律：计数一律取返回首行「共 N 条」；绝不对被截断文本做 json.loads 后静默置空。
def container_list_text(mcp, args=None):
    r = mcp.call("list_explore_containers", args or {})
    if r.get("isError"):
        raise RuntimeError("list_explore_containers 失败: " + r.get("text", "")[:200])
    return r.get("text", "")


def container_count(mcp, args=None):
    """容器条数：只读返回首行「共 N 条」，不受 JSON 截断影响。
    缺少首行计数时明确抛错，禁止把解析失败静默当成 0 个容器。"""
    text = container_list_text(mcp, args)
    mm = re.search(r"共\s*(\d+)\s*条", text)
    if not mm:
        raise RuntimeError("容器列表缺少首行「共 N 条」计数，拒绝按 0 处理")
    return int(mm.group(1))


def container_ids(mcp):
    """返回 (完整id列表, 服务端报告总数, 是否截断)。
    截断时从前缀提取可见 id，但调用方必须自行fail-safe，不得把部分id当全量删除依据。"""
    text = container_list_text(mcp)
    mm = re.search(r"共\s*(\d+)\s*条", text)
    total = int(mm.group(1)) if mm else 0
    i = text.find("[")
    if i < 0:
        return [], total, False
    frag = text[i:]
    try:
        arr = json.loads(frag)
        return [c["id"] for c in arr if isinstance(c, dict) and "id" in c], total, False
    except Exception:
        ids = [int(x) for x in re.findall(r'"id"\s*:\s*(\d+)', frag)]
        return ids, total, True


# ---------- 精确覆盖矩阵（截断安全，逐源 search） ----------
# 服务端 search 只匹配标题/书源名/书源 URL/分类名，不匹配 groupName；
# 因此「按分组名 search」得到的计数不可信，须解析每源返回的容器 groupName 精确匹配。
def truncation_report(text):
    """容器列表截断判定（纯函数，双通道裁决共用，宿主裁决 2027-01-01）。

    返回 {"total", "visible", "truncated", "empty_signal"}：
    - total：首行「共 N 条」计数；缺首行时为 None（不臆断）；
    - visible：可解析出的容器对象数（JSON 解析失败时按可见 id 计数）；
    - truncated：total 有效且 visible < total；
    - empty_signal：命中服务端明确空集信号「无匹配的发现容器」。

    用途：通道 A（宿主经连接器）返回的容器列表先过本判定——truncated=True 或
    多轮 total 不一致（不稳定）即留痕切换通道 B；parse_container_rows 复用本
    判定，截断口径单一事实源。
    """
    t = str(text or "")
    if "无匹配的发现容器" in t:
        return {"total": 0, "visible": 0, "truncated": False, "empty_signal": True}
    mm = re.search(r"共\s*(\d+)\s*条", t)
    total = int(mm.group(1)) if mm else None
    i = t.find("[")
    visible = 0
    if i >= 0:
        try:
            arr = json.loads(t[i:])
            visible = len([c for c in arr if isinstance(c, dict)])
        except Exception:
            visible = len(re.findall(r'"id"\s*:\s*\d+', t))
    return {"total": total, "visible": visible,
            "truncated": total is not None and visible < total,
            "empty_signal": False}


def parse_container_rows(text):
    """返回 (rows, total, truncated)。
    服务端明确空集信号「App 内无匹配的发现容器」按 0 条处理；
    其余缺首行计数或非空却无 JSON 一律抛错，不静默置空。
    截断判定复用 truncation_report（单一事实源）。"""
    rep = truncation_report(text)
    if rep["empty_signal"]:
        return [], 0, False
    if rep["total"] is None:
        raise RuntimeError("容器列表缺少首行「共 N 条」计数，拒绝按空列表处理")
    t = text or ""
    i = t.find("[")
    if i < 0:
        if rep["total"] > 0:
            raise RuntimeError("容器列表报告共 %d 条但无 JSON 数组，拒绝按空列表处理" % rep["total"])
        return [], rep["total"], False
    try:
        arr = json.loads(t[i:])
        return [c for c in arr if isinstance(c, dict)], rep["total"], rep["truncated"]
    except Exception:
        return [], rep["total"], True


def has_group(group_name, group):
    """与 ExploreContainer.hasGroup 同口径：逗号分隔多组精确匹配。"""
    if not group:
        return True
    parts = [p.strip() for p in re.split(r"[,，]", str(group_name or "")) if p.strip()]
    return group in parts


def container_coverage(mcp, urls=None):
    """逐源 search=<源主键> 精确统计容器覆盖，返回 {url: [container, ...]}。
    urls 为空时取全量列表；若全量列表被截断则拒绝执行（避免基于部分 id 误判）。"""
    if urls is None:
        rows, total, truncated = parse_container_rows(container_list_text(mcp))
        if truncated or len(rows) != total:
            raise RuntimeError(
                "全量容器列表被截断(可见%d/共%d)，精确统计请传入 urls 逐源 search，禁止按部分结果判断"
                % (len(rows), total))
        by_url = {}
        for c in rows:
            by_url.setdefault(str(c.get("sourceUrl") or ""), []).append(c)
        return by_url
    by_url = {}
    for u in urls:
        rows, total, truncated = parse_container_rows(container_list_text(mcp, {"search": u}))
        if truncated or len(rows) != total:
            raise RuntimeError("源 %s 的容器查询被截断(可见%d/共%d)，拒绝按部分结果判断" % (u, len(rows), total))
        # 容器摘要含 sourceUrl 时按精确主键二次过滤，避免 search 子串误命中；
        # 摘要字段缺失时沿用 search=<完整源主键> 的服务端过滤结果（不臆造字段）。
        by_url[u] = [c for c in rows
                     if not str(c.get("sourceUrl") or "").strip()
                     or str(c.get("sourceUrl") or "").strip() == u]
    return by_url


def container_group_count(mcp, urls, group):
    """按精确覆盖矩阵统计目标分组容器数（按容器 id 去重，不受 search=groupName 失效影响）。"""
    cov = container_coverage(mcp, urls)
    ids = {c.get("id") for rows in cov.values() for c in rows
           if has_group(c.get("groupName"), group) and c.get("id") is not None}
    return len(ids)


def is_unfixable_reason(reason):
    """站点侧不可修根因判定，避免对网络拒绝/错误页/需登录源反复复测。"""
    return reason in UNFIXABLE_CAUSES or reason in ("BAD_URL_SCHEME", "LOGIN_REQUIRED")


def url_boundary_report(sources):
    """URL 边界统计（只记录，不改主键；bookSourceUrl 变更会破坏容器引用）。"""
    urls = [str(s.get("bookSourceUrl") or "") for s in sources]
    return {
        "total": len(urls),
        "with_space": sum(1 for u in urls if u != u.strip() or " " in u),
        "no_scheme": sum(1 for u in urls if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", u)),
        "with_hash": sum(1 for u in urls if "#" in u),
        "non_http_pk": sum(1 for u in urls if not u.strip().startswith(("http://", "https://"))),
        "duplicate_pk": len(urls) - len(set(urls)),
    }


# ---------- 发现容器准入 / 剔除交叉判据（委托 container_rules 唯一权威定义） ----------
# 兼容重导出：既有脚本仍可从 common 导入；判据本体统一在 container_rules.py 维护。
from container_rules import (  # noqa: E402,F401
    FAILURE_TAXONOMY, PRUNE_ACTIONS, UNFIXABLE_REASONS,
    container_admission_verdict, container_prune_verdict,
    diagnose_container, existing_container_recheck_plan,
    is_http_source_key, load_verdict_indexes, stability_verdict,
)

