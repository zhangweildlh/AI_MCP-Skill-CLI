# -*- coding: utf-8 -*-
"""第五链路静态校验：书源内 JS 语法、Rhino 边界、正则、选择器、JSONPath 与规则结构。

定位：在真机校验之前用静态检查把「规则/正则/JS 语法层面的确定性缺陷」挑出来，
既可作为五链路中的第 5 条（规则链），也为自动精修提供确定性补丁目标。
本模块吸收公开校验器的规则（字段白名单、类型约束、replaceRegex 结构、Rhino 不支持语法、
浏览器 API 误用、java.* 白名单），全部以纯标准库实现，不引入 Node 依赖。

判定分级：
- error：确定性语法/结构缺陷（JS 括号不配平、Rhino 不支持语法、正则无法编译、类型错配、必备规则缺失）
- warning：可疑但未必致命（未判空下标、JSON.parse 无容错、未知字段、浏览器 API、未知 java API、可疑正则）

用法：
  python doctor_lint.py --in <书源.json> --out <lint_result.json>
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import dump_json, lenient_json_used, load_json, note, parse_explore_entries  # noqa: E402

RULE_FIELDS = ("ruleSearch", "ruleBookInfo", "ruleToc", "ruleContent", "ruleExplore", "ruleReview")
JS_FIELD_NAMES = ("init", "loginCheckJs", "preUpdateJs", "formatJs", "webJs", "imageDecode",
                  "payAction", "callBackJs", "jsLib", "coverDecodeJs")

# 顶层合法字段（对齐 legadoT BookSource.kt）
VALID_TOP = {
    "bookSourceUrl", "bookSourceName", "bookSourceType", "bookSourceComment", "bookSourceGroup",
    "bookUrlPattern", "enabled", "enabledExplore", "enabledCookieJar", "header", "concurrentRate",
    "jsLib", "loginUrl", "loginUi", "loginCheckJs", "coverDecodeJs", "eventListener",
    "customButton", "customOrder", "variableComment", "exploreScreen", "exploreUrl", "searchUrl",
    "weight", "respondTime", "lastUpdateTime", "ruleSearch", "ruleBookInfo", "ruleToc",
    "ruleContent", "ruleReview", "ruleExplore", "mainJs",
}

# 各规则对象的合法子字段
VALID_RULES = {
    "ruleSearch": {"checkKeyWord", "bookList", "name", "author", "bookUrl", "coverUrl",
                   "kind", "lastChapter", "updateTime", "wordCount", "intro"},
    "ruleBookInfo": {"init", "name", "author", "intro", "coverUrl", "kind", "lastChapter",
                     "tocUrl", "wordCount", "updateTime", "canReName", "downloadUrls"},
    "ruleToc": {"chapterList", "chapterName", "chapterUrl", "nextTocUrl", "isVip", "isPay",
                "isVolume", "preUpdateJs", "formatJs", "updateTime"},
    "ruleContent": {"content", "title", "nextContentUrl", "replaceRegex", "webJs", "sourceRegex",
                    "imageDecode", "payAction", "imageStyle", "callBackJs"},
    "ruleExplore": {"bookList", "name", "author", "bookUrl", "coverUrl", "kind",
                    "lastChapter", "updateTime", "wordCount", "intro"},
    "ruleReview": {"enabled", "reviewSummaryUrl", "summaryListRule", "summaryParagraphIndexRule",
                   "summaryParagraphDataRule", "summaryCountRule", "reviewDetailUrl",
                   "reviewDetailNextPageUrl", "detailListRule", "detailIdRule", "detailAvatarRule",
                   "detailNameRule", "detailBadgeRule", "detailContentRule", "replyListRule",
                   "replyIdRule", "replyAvatarRule", "replyNameRule", "replyBadgeRule",
                   "replyContentRule"},
}

# java.* 白名单（对齐 legadoT JsExtensions / JsExtensionsAndroid / JsEncodeUtils）
JAVA_APIS = {
    "ajax", "ajaxAll", "connect", "get", "head", "post", "webView", "webViewGetSource",
    "webViewGetOverrideUrl", "startBrowser", "startBrowserAwait", "openUrl", "open", "showBrowser",
    "getVerificationCode", "getCookie", "getWebViewUA", "getSource", "importScript", "cacheFile",
    "downloadFile", "getFile", "readFile", "readTxtFile", "deleteFile", "unzipFile", "unrarFile",
    "un7zFile", "unArchiveFile", "getTxtInFolder", "getZipStringContent", "getZipByteArrayContent",
    "getRarStringContent", "getRarByteArrayContent", "get7zStringContent", "get7zByteArrayContent",
    "strToBytes", "bytesToStr", "base64Decode", "base64DecodeToByteArray", "base64Encode",
    "hexDecodeToByteArray", "hexDecodeToString", "hexEncodeToString", "md5Encode", "md5Encode16",
    "digestHex", "digestBase64Str", "HMacHex", "HMacBase64", "createSymmetricCrypto",
    "createAsymmetricCrypto", "createSign", "aesDecodeToByteArray", "aesDecodeToString",
    "aesBase64DecodeToByteArray", "aesBase64DecodeToString", "aesEncodeToByteArray",
    "aesEncodeToString", "aesEncodeToBase64ByteArray", "aesEncodeToBase64String",
    "aesEncodeArgsBase64Str", "desDecodeToString", "desBase64DecodeToString",
    "desEncodeToString", "desEncodeToBase64String", "tripleDESDecodeStr", "tripleDESEncodeBase64Str",
    "timeFormat", "timeFormatUTC", "encodeURI", "htmlFormat", "t2s", "s2t", "toURL", "queryTTF",
    "queryBase64TTF", "replaceFont", "toNumChapter", "toast", "longToast", "log", "logType",
    "randomUUID", "androidId", "copyText", "refreshBookInfo", "refreshBookToc", "refreshContent",
    "singleFlight", "lock", "tick", "getString", "getStringList", "setContent", "getElement",
    "getElements", "put", "reGetBook", "refreshTocUrl", "initUrl", "getStrResponse", "url",
    "ruleUrl", "headerMap", "baseUrl",
}

# 仅在 WebView / 网页上下文可用的浏览器 API（出现在普通 JS 规则里必然 ReferenceError）
BROWSER_GLOBALS = (
    "document", "window", "navigator", "location", "history", "localStorage", "sessionStorage",
    "XMLHttpRequest", "WebSocket", "EventSource", "getElementById", "querySelector",
    "querySelectorAll", "alert", "setTimeout", "setInterval", "requestAnimationFrame",
    "innerHTML", "outerHTML", "classList", "appendChild", "FormData", "FileReader", "atob", "btoa",
)

# Rhino 不支持语法（支持面：let/const、箭头函数、模板字符串、解构、剩余参数、展开、?.、??）
RHINO_UNSUPPORTED = (
    (r"\basync\s+(?:function|\(|\w+\s*\()", "async — Rhino 不支持，java.ajax 等本就是同步"),
    (r"\bawait\s+", "await — Rhino 不支持"),
    (r"\.then\s*\(", ".then( — 引擎无事件循环，Promise 回调不执行"),
    (r"\bclass\s+[A-Za-z_$]", "ES6 class — Rhino 不支持，用 function+prototype"),
)

JS_INLINE_RE = re.compile(r"<js>(.*?)</js>", re.S)
JS_PREFIX_RE = re.compile(r"^@js:", re.S)

# URL 类字段只经 AnalyzeUrl 做模板/选项解析，不接受 XPath；误写 XPath 会在真机触发 SelectorParseException
URL_XPATH_RE = re.compile(r"^(?:\(/|\./|//[A-Za-z_][\w-]*(?:[@/\[]|$))")


def check_url_field(value, path, errors):
    """URL 类字段禁用 XPath 选择器（纯函数；协议相对 URL 不误报）。"""
    if not isinstance(value, str):
        return
    v = value.strip()
    if not v or v.startswith(("<js>", "@js:", "{{")):
        return
    if URL_XPATH_RE.match(v):
        errors.append({"path": path, "type": "URL_XPATH_UNSUPPORTED",
                       "detail": "URL 字段不支持 XPath 选择器，真机会按地址解析并触发 SelectorParseException"})
REGEX_LITERAL_RE = re.compile(r"/([^/\n\\]{1,200})/([gimsuy]{0,6})")
DIV_TYPO_RE = re.compile(r"Math\.(?:floor|ceil|round|abs)\(\s*/\s*(\d+)\s*\)")
UNGUARDED_INDEX_RE = re.compile(r"""([A-Za-z_$][\w$.]*|"[^"\n]*"|'[^'\n]*')\.match\((/[^\n]*?/[gimsuy]*)\)\[(\d+)\]""")
JAVA_CALL_RE = re.compile(r"\bjava\.(\w+)")

REQUIRED_RULE_KEYS = {
    "ruleSearch": ("bookList", "name", "bookUrl"),
}


_REGEX_CONTEXT_KEYWORDS = ("return", "case", "throw", "typeof", "void", "in", "of",
                           "new", "delete", "yield", "await", "else", "do")


def _regex_literal_at(text, start):
    """判断 text[start] 处的 '/' 是否位于允许正则字面量的表达式起始上下文。

    除法表达式（如 `a / b`）之前的非空白字符是值结尾（标识符、右括号、引号等），
    不能当作正则字面量起始；否则会把跨越两个除号的中间代码整段剥离。
    """
    j = start - 1
    while j >= 0 and text[j].isspace():
        j -= 1
    if j < 0:
        return True
    prev = text[j]
    if prev in "(,=:[!&|?{};+-*%~^<>":
        return True
    if prev.isalnum() or prev in "_$)]}\"'`":
        k = j
        while k >= 0 and (text[k].isalnum() or text[k] in "_$"):
            k -= 1
        return text[k + 1:j + 1] in _REGEX_CONTEXT_KEYWORDS
    return False


def strip_js(code):
    """剥离模板串、字符串、正则字面量与注释（保留换行，使行号对齐原文）。"""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))

    def blank_regex(m):
        # 起始位置须为表达式上下文，且正则字面量不跨语句分号（排除 `a / b ... ; c / d` 误配）
        if ";" in m.group(0)[1:] or not _regex_literal_at(out, m.start()):
            return m.group(0)
        return blank(m)

    out = re.sub(r"`[^`\\]*(?:\\.[^`\\]*)*`", blank, code)
    out = re.sub(r'"[^"\n\\]*(?:\\.[^"\n\\]*)*"', blank, out)
    out = re.sub(r"'[^'\n\\]*(?:\\.[^'\n\\]*)*'", blank, out)
    out = re.sub(r"/[^/\n\\*][^/\n\\]*(?:\\.[^/\n\\]*)*/[gimsuy]*", blank_regex, out)
    out = re.sub(r"/\*[\s\S]*?\*/", blank, out)
    out = re.sub(r"//[^\n]*", blank, out)
    return out


def _line_of(text, pos):
    return text[:pos].count("\n") + 1


def brace_issues(code):
    """剥离字符串与注释后做括号配平检查，返回 (issues, clean)。"""
    clean = strip_js(code)
    stack, issues = [], []
    pairs = {"{": "}", "[": "]", "(": ")"}
    closing = {"}": "{", "]": "[", ")": "("}
    for i, ch in enumerate(clean):
        if ch in pairs:
            stack.append((ch, i))
        elif ch in closing:
            if not stack or stack[-1][0] != closing[ch]:
                issues.append("括号不匹配 '%s' at line %d" % (ch, _line_of(clean, i)))
                return issues, clean
            stack.pop()
    if stack:
        issues.append("未闭合: " + ", ".join("'%s' at line %d" % (c, _line_of(clean, p))
                                           for c, p in stack[:4]))
    return issues, clean


def _enclosing_open(clean, pos):
    depth = {")": 0, "]": 0, "}": 0}
    closer_of = {"(": ")", "[": "]", "{": "}"}
    for i in range(pos - 1, -1, -1):
        ch = clean[i]
        if ch in depth:
            depth[ch] += 1
        elif ch in closer_of:
            if depth[closer_of[ch]] > 0:
                depth[closer_of[ch]] -= 1
            else:
                return ch, i
    return None


def _match_close(clean, open_pos):
    open_ch = clean[open_pos]
    close_ch = {"(": ")", "[": "]", "{": "}"}[open_ch]
    depth = 0
    for i in range(open_pos, len(clean)):
        if clean[i] == open_ch:
            depth += 1
        elif clean[i] == close_ch:
            depth -= 1
            if depth == 0:
                return i
    return -1


def _next_non_space(clean, n):
    for i in range(n, len(clean)):
        if not clean[i].isspace():
            return i
    return -1


def spread_issues(clean):
    """区分 `...` 合法用法（字面量展开/剩余参数/剩余解构）与非法用法（调用处展开 f(...arr)）。"""
    issues = []
    i = 0
    while i + 2 < len(clean):
        if clean[i:i + 3] != "...":
            i += 1
            continue
        open_info = _enclosing_open(clean, i)
        if open_info and open_info[0] == "(":
            close = _match_close(clean, open_info[1])
            after = _next_non_space(clean, close + 1) if close >= 0 else -1
            is_param_list = after >= 0 and (clean[after] == "{" or clean[after:after + 2] == "=>")
            if not is_param_list:
                issues.append("函数调用展开 f(...arr) — Rhino 不支持，用 fn.apply(null, arr)")
        i += 3
    return issues


def rhino_issues(code):
    clean = strip_js(code)
    out = []
    for pat, msg in RHINO_UNSUPPORTED:
        m = re.search(pat, clean)
        if m:
            out.append((_line_of(clean, m.start()), msg))
    for msg in spread_issues(clean):
        out.append((0, msg))
    return out


def browser_api_issues(code, path):
    if any(k in path for k in ("webJs", "webView", "exploreUrl", "jsLib", "mainJs")):
        return []
    clean = strip_js(code)
    out = []
    for api in BROWSER_GLOBALS:
        if re.search(r"\b" + re.escape(api) + r"\b", clean):
            out.append("%s — 仅在 java.webView() 参数或 webJs 中可用，普通规则中会 ReferenceError" % api)
    return out


def unknown_java_apis(code):
    clean = strip_js(code)
    clean = re.sub(r"\bPackages\s*\.\s*[\w.]+", " ", clean)
    return sorted({m.group(1) for m in JAVA_CALL_RE.finditer(clean)} - JAVA_APIS)


def iter_strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_strings(v, path + "." + str(k) if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_strings(v, "%s.%d" % (path, i) if path else str(i))


def _is_login_url_js(value):
    v = value.strip()
    if not v:
        return False
    if v.startswith("@js:") or "<js>" in v:
        return True
    return not re.match(r"^https?://", v, re.I)


def js_fragments(source):
    """提取书源中所有 JS 代码片段，返回 [(路径, 代码)]。"""
    out = []
    for path, val in iter_strings(source):
        base = path.split(".")[-1]
        if base in JS_FIELD_NAMES:
            if val.strip():
                out.append((path, val))
            continue
        if base == "loginUrl" and _is_login_url_js(val):
            out.append((path, val))
            continue
        for m in JS_INLINE_RE.finditer(val):
            out.append((path + "[<js>]", m.group(1)))
        s = val.strip()
        if JS_PREFIX_RE.match(s):
            out.append((path + "[@js:]", s[4:]))
    return out


def check_js(code, path, errors, warnings):
    issues, clean = brace_issues(code)
    for msg in issues:
        errors.append({"path": path, "type": "JS_BRACKET", "detail": msg})
    if DIV_TYPO_RE.search(clean or code):
        errors.append({"path": path, "type": "JS_REGEX_DIV_TYPO", "fix_rule": "R3",
                       "detail": "正则字面量被当作除数（Rhino 解析为正则）"})
    for line, msg in rhino_issues(code):
        errors.append({"path": path, "type": "JS_RHINO_UNSUPPORTED",
                       "detail": msg + (" (line %d)" % line if line else "")})
    for m in UNGUARDED_INDEX_RE.finditer(code):
        warnings.append({"path": path, "type": "JS_UNGUARDED_INDEX", "fix_rule": "R1",
                         "detail": "%s.match(...)[%s] 未判空" % (m.group(1), m.group(3))})
    if "JSON.parse(" in code and "replace(" not in code:
        warnings.append({"path": path, "type": "JSON_PARSE_NO_TOLERANCE", "fix_rule": "R2",
                         "detail": "JSON.parse 未做尾随逗号容错"})
    for m in REGEX_LITERAL_RE.finditer(code):
        body, flags = m.group(1), m.group(2)
        if not body or (body.startswith(" ") and body.strip() == ""):
            continue
        pyflags = 0
        for ch in flags:
            pyflags |= {"i": re.I, "m": re.M, "s": re.S}.get(ch, 0)
        try:
            re.compile(body, pyflags)
        except re.error as e:
            # Java 与 Python 正则方言不同，编译失败只作提示，不作为阻断项
            warnings.append({"path": path, "type": "REGEX_INVALID",
                             "detail": "正则按 Python 方言无法编译（需人工确认）: %s" % str(e)[:60]})
    for msg in browser_api_issues(code, path):
        warnings.append({"path": path, "type": "JS_BROWSER_API", "detail": msg})
    for name in unknown_java_apis(code):
        warnings.append({"path": path, "type": "JAVA_API_UNKNOWN",
                         "detail": "未知 java API: java.%s（不在白名单内，可能为拼写错误）" % name})


def check_css(value, path, errors, warnings):
    if not value or not isinstance(value, str):
        return
    if value.count("(") != value.count(")"):
        errors.append({"path": path, "type": "CSS_BRACKET", "detail": "选择器括号不配平"})
    if value.count("[") != value.count("]"):
        errors.append({"path": path, "type": "CSS_BRACKET", "detail": "选择器方括号不配平"})
    if "@" in value and not re.search(r"@\w+@|@text|@href|@src|@class|@id|@html", value):
        warnings.append({"path": path, "type": "CSS_AT_ATTR",
                         "detail": "疑似把 @attr 写进了选择器，应使用 selector@attr"})


def check_jsonpath(value, path, errors, warnings):
    if not value or not isinstance(value, str):
        return
    if value.startswith("$") or value.startswith("{{") or value.startswith("<js>"):
        return
    if "{" in value and "}" in value and not value.startswith("{."):
        warnings.append({"path": path, "type": "JSONPATH_TEMPLATED",
                         "detail": "疑似 {$.} 模板写法，需确认取值上下文"})


def validate_replace_regex(rr, path, errors, warnings):
    """replaceRegex 结构校验：##regex[##replacement]，末尾第三段存在即表示仅处理首个匹配。"""
    if not rr or not isinstance(rr, str) or not rr.strip():
        return
    parts = rr.split("##")
    if parts[-1].strip() in ("", "#") and len(parts) > 2:
        parts = parts[:-1]
    if len(parts) < 2 or len(parts) > 3:
        errors.append({"path": path, "type": "REPLACE_REGEX_FORMAT",
                       "detail": "replaceRegex 段数非法：应为 ##regex 或 ##regex##replacement（当前 %d 段）"
                                 % len(rr.split("##"))})
        return
    regex_str = parts[1]
    if not regex_str:
        errors.append({"path": path, "type": "REPLACE_REGEX_EMPTY", "detail": "replaceRegex 的正则为空"})
        return
    try:
        re.compile(regex_str)
    except re.error as e:
        warnings.append({"path": path, "type": "REPLACE_REGEX_INVALID",
                         "detail": "replaceRegex 正则按 Python 方言无法编译（需人工确认）: %s" % str(e)[:60]})
    if re.search(r"\.\*|\.\+", regex_str) and "[\\s\\S]" not in regex_str:
        warnings.append({"path": path, "type": "REPLACE_REGEX_DOTALL",
                         "detail": ".* / .+ 在 Java 中不匹配换行，跨行请用 [\\s\\S]"})


def _rule_of(source, field):
    rule = source.get(field)
    if rule is None:
        return None
    if isinstance(rule, str):
        try:
            rule = json.loads(rule)
        except Exception:
            return "__INVALID_JSON__"
    return rule


def lint_source(source):
    errors, warnings = [], []
    src_type = source.get("bookSourceType", 0)
    is_file_source = src_type == 3

    # 1) JS 片段：括号、Rhino 边界、浏览器 API、java API 白名单、R1/R2/R3 提示
    for path, code in js_fragments(source):
        if not code.strip():
            continue
        check_js(code, path, errors, warnings)

    # 2) 选择器与模板
    for path, val in iter_strings(source):
        top = path.split(".")[0]
        if top not in RULE_FIELDS[:5]:
            continue
        check_css(val, path, errors, warnings)
        if top == "ruleSearch" and path.endswith("bookList"):
            check_jsonpath(val, path, errors, warnings)

    # 3) 规则对象结构（JSON 字符串解析 / 必备键 / 未知字段）
    for field in RULE_FIELDS:
        rule = _rule_of(source, field)
        if rule == "__INVALID_JSON__":
            errors.append({"path": field, "type": "RULE_NOT_JSON", "detail": "规则字段不是合法 JSON"})
            continue
        if field == "ruleSearch":
            if not isinstance(rule, dict):
                errors.append({"path": field, "type": "RULE_MISSING", "detail": "缺少 ruleSearch 规则"})
                continue
            for k in REQUIRED_RULE_KEYS["ruleSearch"]:
                if not rule.get(k):
                    errors.append({"path": "%s.%s" % (field, k), "type": "RULE_KEY_MISSING",
                                   "detail": "缺少 %s.%s" % (field, k)})
        if isinstance(rule, dict):
            for k in rule:
                if k not in VALID_RULES.get(field, set()):
                    warnings.append({"path": "%s.%s" % (field, k), "type": "UNKNOWN_RULE_FIELD",
                                     "detail": "%s 包含未知字段 %s" % (field, k)})

    # 4) 顶层字段白名单与入口
    for k in source:
        if k not in VALID_TOP:
            warnings.append({"path": k, "type": "UNKNOWN_FIELD", "detail": "未知顶层字段: %s" % k})
    if not source.get("searchUrl"):
        errors.append({"path": "searchUrl", "type": "SEARCH_URL_MISSING", "detail": "缺少搜索入口"})
    if not str(source.get("bookSourceUrl") or "").strip():
        errors.append({"path": "bookSourceUrl", "type": "SOURCE_URL_MISSING", "detail": "缺少主键 bookSourceUrl"})
    if not str(source.get("bookSourceName") or "").strip():
        errors.append({"path": "bookSourceName", "type": "SOURCE_NAME_MISSING", "detail": "缺少书源名 bookSourceName"})
    for f in ("searchUrl", "exploreUrl"):
        check_url_field(source.get(f), f, errors)
    # 发现入口形态提示：宽松 JSON 可解析 / 入口疑似接口地址（仅 warning，不判失效）
    explore = source.get("exploreUrl")
    if isinstance(explore, str) and explore.strip():
        if lenient_json_used(explore):
            warnings.append({"path": "exploreUrl", "type": "EXPLORE_URL_JSON_LENIENT",
                             "detail": "发现入口为非严格 JSON（单引号/无引号键/字面量换行），已按宽松通道解析"})
        if any(re.search(r"/(?:api|ajax|servlet|rpc)/|\.json(?:\?|$)", u, re.I)
               for _, u in parse_explore_entries(explore)):
            warnings.append({"path": "exploreUrl", "type": "EXPLORE_KIND_API_HINT",
                             "detail": "发现入口包含接口型地址，可能需要 method/body 选项"})
    for parent, field in (("ruleBookInfo", "tocUrl"), ("ruleToc", "nextTocUrl"),
                          ("ruleContent", "nextContentUrl")):
        rule = _rule_of(source, parent)
        if isinstance(rule, dict):
            check_url_field(rule.get(field), "%s.%s" % (parent, field), errors)

    # 5) 字段类型约束
    if isinstance(src_type, bool) or not isinstance(src_type, int):
        warnings.append({"path": "bookSourceType", "type": "TYPE_MISMATCH",
                         "detail": "bookSourceType 必须为数字 0/1/2/3，当前为 %s（按字符串处理会让类型判定失效）"
                                   % type(src_type).__name__})
        is_file_source = False
    elif src_type not in (0, 1, 2, 3):
        warnings.append({"path": "bookSourceType", "type": "TYPE_MISMATCH",
                         "detail": "bookSourceType=%s 超出 0-3（可能是下游分支扩展值）" % src_type})
    if "concurrentRate" in source and source.get("concurrentRate") is not None \
            and not isinstance(source.get("concurrentRate"), str):
        errors.append({"path": "concurrentRate", "type": "TYPE_MISMATCH",
                       "detail": "concurrentRate 必须是字符串（如 \"1000\" 或 \"20/60000\"），不能是数字"})
    if source.get("header") is not None and not isinstance(source.get("header"), str):
        errors.append({"path": "header", "type": "TYPE_MISMATCH",
                       "detail": "header 必须是 JSON 字符串，不能直接写对象"})
    val = source.get("bookUrlPattern")
    if isinstance(val, str) and val.strip():
        try:
            re.compile(val)
        except re.error as e:
            errors.append({"path": "bookUrlPattern", "type": "REGEX_PATTERN_INVALID",
                           "detail": "bookUrlPattern 正则无效: %s" % str(e)[:60]})
    rule_content = _rule_of(source, "ruleContent")
    if isinstance(rule_content, dict):
        src_regex = rule_content.get("sourceRegex")
        if isinstance(src_regex, str) and src_regex.strip():
            try:
                re.compile(src_regex)
            except re.error as e:
                errors.append({"path": "ruleContent.sourceRegex", "type": "REGEX_PATTERN_INVALID",
                               "detail": "sourceRegex 正则无效: %s" % str(e)[:60]})

    # 6) replaceRegex 结构校验
    for path, val in iter_strings(source):
        if path.endswith("replaceRegex"):
            validate_replace_regex(val, path, errors, warnings)

    # 7) 缺失规则提示（文件源不要求目录/正文）
    if not is_file_source:
        if not source.get("ruleContent"):
            warnings.append({"path": "ruleContent", "type": "RULE_CONTENT_MISSING", "detail": "缺少正文规则"})
        if not source.get("ruleToc"):
            warnings.append({"path": "ruleToc", "type": "RULE_TOC_MISSING", "detail": "缺少目录规则"})
    else:
        info = _rule_of(source, "ruleBookInfo")
        if not (isinstance(info, dict) and info.get("downloadUrls")):
            warnings.append({"path": "ruleBookInfo.downloadUrls", "type": "FILE_SOURCE_NO_DOWNLOAD",
                             "detail": "文件源(bookSourceType=3)通常应在 ruleBookInfo 配置 downloadUrls"})
    return errors, warnings


def main():
    p = argparse.ArgumentParser(description="书源 JS/正则/选择器/规则静态校验（第五链路）")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--blocking-only", action="store_true", help="只输出存在 error 的源")
    args = p.parse_args()

    data = load_json(args.inp)
    if isinstance(data, dict):
        data = data.get("data") or data.get("sources") or []
    items = []
    for s in data:
        if not isinstance(s, dict):
            continue
        errors, warnings = lint_source(s)
        items.append({"url": s.get("bookSourceUrl"), "name": s.get("bookSourceName"),
                      "errors": errors, "warnings": warnings, "blocking": bool(errors)})
    if args.blocking_only:
        items = [x for x in items if x["blocking"]]
    dist = Counter()
    for x in items:
        for e in x["errors"]:
            dist[e["type"]] += 1
    warn_dist = Counter()
    for x in items:
        for w in x["warnings"]:
            warn_dist[w["type"]] += 1
    dump_json({"total": len(items), "error_dist": dict(dist), "warning_dist": dict(warn_dist),
               "blocking": sum(1 for x in items if x["blocking"]),
               "items": items}, args.out)
    note("LINT_DONE total=%d blocking=%d errors=%s warnings=%s" %
         (len(items), sum(1 for x in items if x["blocking"]),
          dist.most_common(10), warn_dist.most_common(10)))


if __name__ == "__main__":
    main()
