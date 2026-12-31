# -*- coding: utf-8 -*-
"""发现链路静态校验（离线，不依赖手机端）：exploreUrl / ruleExplore 的结构、前缀与 JS 兼容性检查。

只覆盖发现链路字段（分类入口与发现列表规则），不检查搜索/详情/目录/正文链路；
所有判据均为通用语法与引擎事实，不针对任何具体站点。

检查项：
- exploreUrl：三格式识别、JSON 数组逐项（title/url/协议/重复）、`标题::URL` 分隔与形态、
  脚本型（`@js:` / `<js>`）JS 兼容性；
- ruleExplore：对象/字符串形态、字段白名单、bookList 必需、name/bookUrl 缺失、
  章节专用前缀 `-` 误用、规则值类型；
- 规则值：`##` 段数（2 至 4 段）与正则、连接符空分支、前缀合法性、`{{}}` 配平、
  Rhino 不支持语法（async/await/.then(/class/调用处展开）、`java.*` 白名单、浏览器 API 误用。

用法：
  python explore_lint.py --file "<权威书源.json>" --out _work/lint.json
  python explore_lint.py --in _work/sources.json
"""
import argparse
import json
import re
import sys
from collections import Counter

from common import classify_explore, dump_json, lenient_json, load_json, parse_title_url

# ---------- 规则字段与引擎事实 ----------
EXPLORE_RULE_FIELDS = ("bookList", "name", "author", "intro", "kind",
                       "lastChapter", "updateTime", "bookUrl", "coverUrl", "wordCount")

# java.* 白名单（对齐 App 共享 JsExtensions / JsExtensionsAndroid / JsEncodeUtils 导出面）
JAVA_APIS = {
    # 网络与浏览器交互
    "java.ajax", "java.ajaxAll", "java.connect", "java.get", "java.head", "java.post",
    "java.webView", "java.webViewGetSource", "java.webViewGetOverrideUrl",
    "java.startBrowser", "java.startBrowserAwait", "java.openUrl", "java.open",
    "java.showBrowser", "java.getVerificationCode", "java.getCookie", "java.getWebViewUA",
    "java.getSource",
    # 脚本与文件
    "java.importScript", "java.cacheFile", "java.downloadFile", "java.getFile", "java.readFile",
    "java.readTxtFile", "java.deleteFile", "java.unzipFile", "java.unrarFile", "java.un7zFile",
    "java.unArchiveFile", "java.getTxtInFolder", "java.getZipStringContent",
    "java.getZipByteArrayContent", "java.getRarStringContent", "java.getRarByteArrayContent",
    "java.get7zStringContent", "java.get7zByteArrayContent",
    # 编解码与加解密
    "java.strToBytes", "java.bytesToStr", "java.base64Decode", "java.base64DecodeToByteArray",
    "java.base64Encode", "java.hexDecodeToByteArray", "java.hexDecodeToString",
    "java.hexEncodeToString", "java.md5Encode", "java.md5Encode16", "java.digestHex",
    "java.digestBase64Str", "java.HMacHex", "java.HMacBase64", "java.createSymmetricCrypto",
    "java.createAsymmetricCrypto", "java.createSign", "java.aesDecodeToByteArray",
    "java.aesDecodeToString", "java.aesBase64DecodeToByteArray", "java.aesBase64DecodeToString",
    "java.aesEncodeToByteArray", "java.aesEncodeToString", "java.aesEncodeToBase64ByteArray",
    "java.aesEncodeToBase64String", "java.aesEncodeArgsBase64Str", "java.desDecodeToString",
    "java.desBase64DecodeToString", "java.desEncodeToString", "java.desEncodeToBase64String",
    "java.tripleDESDecodeStr", "java.tripleDESEncodeBase64Str",
    # 时间、文本与字体
    "java.timeFormat", "java.timeFormatUTC", "java.encodeURI", "java.htmlFormat", "java.t2s",
    "java.s2t", "java.toURL", "java.queryTTF", "java.queryBase64TTF", "java.replaceFont",
    "java.toNumChapter",
    # 调试、并发与界面
    "java.toast", "java.longToast", "java.log", "java.logType", "java.randomUUID",
    "java.androidId", "java.copyText", "java.refreshBookInfo", "java.refreshBookToc",
    "java.refreshContent", "java.singleFlight", "java.lock", "java.tick",
    # 规则上下文专属（AnalyzeRule 内可用）
    "java.getString", "java.getStringList", "java.setContent", "java.getElement",
    "java.getElements", "java.put", "java.reGetBook", "java.refreshTocUrl", "java.initUrl",
    "java.getStrResponse", "java.url", "java.ruleUrl",
}

# 仅在浏览器/WebView 上下文存在；规则与发现规则 JS 中直接调用会 ReferenceError
BROWSER_APIS = ("document", "window", "navigator", "location", "history", "localStorage",
                "sessionStorage", "fetch", "XMLHttpRequest", "WebSocket", "getElementById",
                "querySelector", "querySelectorAll", "alert", "confirm", "prompt",
                "innerHTML", "className", "classList", "parentNode", "firstChild",
                "nextSibling", "dataset", "getAttribute", "setAttribute",
                "addEventListener", "removeEventListener")

# Rhino 不支持面（边界见 App 侧 JS 测试：不支持 async/await/Promise/class/调用处展开）
RHINO_PATTERNS = (
    (re.compile(r"\basync\s+(?:function|\(|\w+\s*\()"), "async 语法：Rhino 不支持，java.ajax 等本为同步调用"),
    (re.compile(r"\bawait\s+"), "await：Rhino 不支持"),
    (re.compile(r"\.then\s*\("), "Promise 回调 .then(：引擎无事件循环，回调不会执行"),
    (re.compile(r"\bclass\s+[A-Za-z_$]"), "ES6 class：Rhino 不支持，改用 function + prototype"),
)

_STR_PATTERNS = (
    re.compile(r"`[^`\\]*(?:\\.[^`\\]*)*`"),
    re.compile(r'"[^"\n\\]*(?:\\.[^"\n\\]*)*"'),
    re.compile(r"'[^'\n\\]*(?:\\.[^'\n\\]*)*'"),
    re.compile(r"/[^/\n\\*][^/\n\\]*(?:\.[^/\n\\]*)*/[gimsuy]*"),
    re.compile(r"/\*[\s\S]*?\*/"),
    re.compile(r"//[^\n]*"),
)

KNOWN_PREFIXES = ("@css:", "@@", "@xpath:", "@json:", "@js:", "<js>", "$.", "$[", "/", ":")


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def strip_js(code):
    """把字符串/正则/注释替换为等长空白（保留换行），使剥离后行号与原文一致。"""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))

    out = code
    for pat in _STR_PATTERNS:
        out = pat.sub(blank, out)
    return out


def brace_issues(clean):
    stack, pairs = [], {"{": "}", "[": "]", "(": ")"}
    closing = {"}": "{", "]": "[", ")": "("}
    for i, ch in enumerate(clean):
        if ch in pairs:
            stack.append(ch)
        elif ch in closing:
            if not stack or stack[-1] != closing[ch]:
                return ["括号不匹配 '%s'（第 %d 行）" % (ch, line_of(clean, i))]
            stack.pop()
    if stack:
        return ["括号未闭合：%s（第 %d 行）" % (stack[-1], line_of(clean, clean.rfind(stack[-1])))]
    return []


def _enclosing_open(code, pos):
    depth = {")": 0, "]": 0, "}": 0}
    closer_of = {"(": ")", "[": "]", "{": "}"}
    for i in range(pos - 1, -1, -1):
        ch = code[i]
        if ch in depth:
            depth[ch] += 1
        elif ch in closer_of:
            if depth[closer_of[ch]] > 0:
                depth[closer_of[ch]] -= 1
            else:
                return ch, i
    return None


def _match_close(code, open_pos):
    open_ch = code[open_pos]
    close_ch = {"(": ")", "[": "]", "{": "}"}[open_ch]
    depth = 0
    for i in range(open_pos, len(code)):
        if code[i] == open_ch:
            depth += 1
        elif code[i] == close_ch:
            depth -= 1
            if depth == 0:
                return i
    return -1


def _next_non_space(code, start):
    for i in range(start, len(code)):
        if not code[i].isspace():
            return i
    return -1


def spread_issues(clean):
    """`...` 分类：字面量展开/剩余参数/剩余解构合法；调用处 f(...arr) 不支持。"""
    issues, i = [], 0
    while i + 2 < len(clean):
        if clean[i:i + 3] != "...":
            i += 1
            continue
        op = _enclosing_open(clean, i)
        if op and op[0] == "(":
            close = _match_close(clean, op[1])
            after = _next_non_space(clean, close + 1) if close >= 0 else -1
            is_param_list = after >= 0 and (
                clean[after] == "{" or clean[after:after + 2] == "=>")
            if not is_param_list:
                issues.append("函数调用展开 f(...arr)：Rhino 不支持（第 %d 行），改用 fn.apply(null, arr)"
                              % line_of(clean, i))
        i += 3
    return issues


def rhino_issues(code):
    clean = strip_js(code)
    issues = brace_issues(clean)
    for pat, msg in RHINO_PATTERNS:
        m = pat.search(clean)
        if m:
            issues.append("%s（第 %d 行）" % (msg, line_of(clean, m.start())))
    issues.extend(spread_issues(clean))
    return issues


def java_api_issues(code):
    clean = strip_js(code)
    clean = re.sub(r"\bPackages\s*\.\s*[\w.]+", " ", clean)
    unknown = sorted({c for c in re.findall(r"\bjava\.\w+", clean) if c not in JAVA_APIS})
    return ["未知 java API：%s（不在 java.* 导出面，运行期为 undefined）" % c for c in unknown]


def browser_api_issues(code):
    clean = strip_js(code)
    out = []
    for api in BROWSER_APIS:
        if re.search(r"(?<![\w.$])" + re.escape(api) + r"\b", clean):
            out.append("浏览器 API '%s'：仅 java.webView()/webJs 上下文可用，此处调用会 ReferenceError" % api)
    return out


def lint_js_block(code):
    """返回 (errors, warnings)：Rhino/括号为错误，未知 java API 与浏览器 API 为告警。"""
    code = code or ""
    if not code.strip():
        return [], []
    errors = [("JS_RHINO", m) for m in rhino_issues(code)]
    warnings = [("JS_JAVA_UNKNOWN", m) for m in java_api_issues(code)]
    warnings += [("JS_BROWSER_API", m) for m in browser_api_issues(code)]
    return errors, warnings


# ---------- exploreUrl ----------
def _extract_script(eu):
    """取出 exploreUrl 的脚本正文（@js: / <js>…</js> / {{…}} 表达式）。"""
    if eu.startswith("@js:"):
        return eu[4:]
    if eu.startswith("<js>"):
        end = eu.rfind("</js>")
        return eu[4:end] if end > 0 else eu[4:]
    if "{{" in eu and "}}" in eu:
        return "\n".join(re.findall(r"\{\{(.*?)\}\}", eu, re.S))
    return ""


# 接口/静态资源类地址：直接 GET 往往拿不到列表页，提示考虑 method/body 选项
_API_URL_RE = re.compile(
    r"\.(?:json|js|css|png|jpe?g|gif|svg|ico|xml|txt)(?:$|\?)|"
    r"/api/|/ajax/|/proxy/", re.I)


def _check_kind_entries(add, arr):
    """JSON 数组分类条目校验（严格与宽松解析共用）。"""
    seen = set()
    for i, item in enumerate(arr):
        path = "exploreUrl[%d]" % i
        if not isinstance(item, dict):
            add("error", "EXPLORE_KIND_NOT_OBJECT", path,
                "分类项不是对象（实际 %s）" % type(item).__name__)
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title:
            add("warning", "EXPLORE_KIND_NO_TITLE", path, "分类项缺 title")
        if not url:
            add("error", "EXPLORE_KIND_NO_URL", path, "分类项缺 url")
            continue
        if url.lower().startswith("javascript:"):
            add("warning", "EXPLORE_KIND_BAD_SCHEME", path, "分类 url 为 javascript: 协议")
        if _API_URL_RE.search(url):
            add("warning", "EXPLORE_KIND_API_HINT", path,
                "分类 url 像接口/静态资源地址，直连 GET 可能拿不到列表页；"
                "实测空列表时考虑 method/body/headers 等 URL 选项")
        if url in seen:
            add("warning", "EXPLORE_KIND_DUP_URL", path, "分类 url 重复：%s" % url)
        seen.add(url)


def lint_explore_url(source):
    """返回 issue 列表；每条为 dict(type/severity/path/msg)。"""
    issues = []
    eu_raw = source.get("exploreUrl")
    eu = "" if eu_raw is None else str(eu_raw).strip()
    enabled = source.get("enabledExplore")

    def add(sev, typ, path, msg):
        issues.append({"type": typ, "severity": sev, "path": path, "msg": msg})

    if not eu:
        if enabled is not False and enabled is not None:
            add("error", "EXPLORE_URL_EMPTY", "exploreUrl",
                "enabledExplore 为真但 exploreUrl 为空，发现页无分类入口")
        return issues
    if enabled is False:
        add("warning", "EXPLORE_DISABLED_WITH_URL", "enabledExplore",
            "enabledExplore 为假但 exploreUrl 非空，发现页不会展示该源")

    fmt = classify_explore(eu)
    if fmt == "JS_SCRIPT":
        js = _extract_script(eu)
        if not js.strip():
            add("error", "EXPLORE_URL_JS_EMPTY", "exploreUrl", "脚本型 exploreUrl 正文为空")
        errs, warns = lint_js_block(js)
        for typ, msg in errs:
            add("error", "EXPLORE_URL_" + typ, "exploreUrl", msg)
        for typ, msg in warns:
            add("warning", "EXPLORE_URL_" + typ, "exploreUrl", msg)
        return issues

    if fmt == "JSON_PARSE_FAIL" or (fmt == "TITLE_URL" and eu[:1] in ("[", "{")):
        try:
            json.loads(eu)
        except Exception as e:
            arr = lenient_json(eu)
            if isinstance(arr, list) and arr:
                add("warning", "EXPLORE_URL_JSON_LENIENT", "exploreUrl",
                    "exploreUrl 呈 JSON 形态但非严格 JSON（%s）；宽松解析可出 %d 项，"
                    "建议规范化为标准 JSON 以免部分版本解析失败" % (str(e)[:60], len(arr)))
                _check_kind_entries(add, arr)
                return issues
            add("error", "EXPLORE_URL_JSON_PARSE", "exploreUrl",
                "exploreUrl 呈 JSON 形态但解析失败：%s" % e)
            return issues

    if fmt == "JSON_LENIENT":
        arr = lenient_json(eu)
        if isinstance(arr, list) and arr:
            add("warning", "EXPLORE_URL_JSON_LENIENT", "exploreUrl",
                "exploreUrl 呈 JSON 形态但非严格 JSON（无引号 key/单引号/尾逗号）；"
                "宽松解析可出 %d 项，建议规范化为标准 JSON 以免部分版本解析失败" % len(arr))
            _check_kind_entries(add, arr)
            return issues

    if fmt == "JSON_ARRAY":
        try:
            arr = json.loads(eu)
        except Exception as e:
            add("error", "EXPLORE_URL_JSON_PARSE", "exploreUrl", "JSON 数组解析失败：%s" % e)
            return issues
        if not isinstance(arr, list):
            add("error", "EXPLORE_URL_JSON_NOT_ARRAY", "exploreUrl", "JSON 不是数组")
            return issues
        if not arr:
            add("error", "EXPLORE_URL_EMPTY_ARRAY", "exploreUrl", "JSON 数组为空")
            return issues
        _check_kind_entries(add, arr)
        return issues

    # TITLE_URL 多行文本
    if "&&" in eu and "\n" in eu:
        add("warning", "EXPLORE_URL_MIXED_SEP", "exploreUrl",
            "同时使用 && 与换行分隔，易出现空项，建议统一分隔符")
    parts = [p.strip() for p in re.split(r"(?:&&|\n)+", eu) if p.strip()]
    if not parts:
        add("error", "EXPLORE_URL_PARSE", "exploreUrl", "无法解析出任何分类项")
        return issues
    seen = set()
    for i, part in enumerate(parts):
        path = "exploreUrl[%d]" % i
        has_sep = "::" in part
        title, url = part.split("::", 1) if has_sep else ("", part)
        title, url = title.strip(), url.strip()
        if not url:
            add("error", "EXPLORE_KIND_NO_URL", path, "缺少分类 URL")
            continue
        if not has_sep and not re.match(r"^(https?://|/|:)", url, re.I):
            add("warning", "EXPLORE_URL_NO_SEP", path,
                "该行既无 '::' 分隔也不像 URL/路径，可能缺分隔符")
        if url.lower().startswith("javascript:"):
            add("warning", "EXPLORE_KIND_BAD_SCHEME", path, "分类 url 为 javascript: 协议")
        if url in seen:
            add("warning", "EXPLORE_KIND_DUP_URL", path, "分类 url 重复：%s" % url)
        seen.add(url)
    # 复用公共解析做一次一致性校验（解析结果条数应与手工切分一致）
    if len(parse_title_url(eu)) != len(parts):
        add("warning", "EXPLORE_URL_PARSE_DRIFT", "exploreUrl", "公共解析器与手工切分的分类条数不一致")
    return issues


# ---------- ruleExplore 与规则值 ----------
def _as_rule_obj(raw):
    """ruleExplore 可为对象，或历史遗留的 JSON 字符串；返回 (dict|None, 问题描述|None)。"""
    if isinstance(raw, dict):
        return raw, None
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None, None
        try:
            val = json.loads(s)
        except Exception as e:
            return None, "字符串非合法 JSON：%s" % e
        if isinstance(val, dict):
            return val, None
        return None, "字符串解析结果不是对象（实际 %s）" % type(val).__name__
    if raw is None:
        return None, None
    return None, "类型应为对象，实际 %s" % type(raw).__name__


def lint_rule_value(path, value):
    """检查单个规则值：正则改写段、连接符、前缀、{{}} 配平与内嵌 JS。"""
    issues = []

    def add(sev, typ, msg):
        issues.append({"type": typ, "severity": sev, "path": path, "msg": msg})

    val = value or ""
    if "##" in val:
        parts = val.split("##")
        if len(parts) < 2 or len(parts) > 4:
            add("error", "RULE_REPLACE_SEGMENTS",
                "## 改写应为 2~4 段（规则##正则[##替换[##首个标记]]），实际 %d 段" % len(parts))
        elif not parts[0].strip():
            add("error", "RULE_REPLACE_NO_BASE", "## 之前的取元素规则为空")
        else:
            rx = parts[1]
            if not rx.strip():
                add("error", "RULE_REPLACE_EMPTY_REGEX", "## 后的匹配正则为空")
            else:
                try:
                    re.compile(rx)
                except Exception as e:
                    add("warning", "RULE_REPLACE_REGEX_INVALID",
                        "正则编译失败（Java/JS 引擎可能接受）：%s；正则=%s" % (e, rx))
                if re.search(r"\.\*|\.\+", rx) and "[\\s\\S]" not in rx:
                    add("warning", "RULE_REPLACE_DOTALL",
                        ".* 或 .+ 在 Java 中默认不匹配换行，跨行请用 [\\s\\S]")
    for sep in ("||", "&&", "%%"):
        if sep in val:
            segs = val.split(sep)
            if any(not s.strip() for s in segs):
                add("warning", "RULE_EMPTY_BRANCH", "连接符 %s 存在空分支" % sep)
    head = val.lstrip()
    if head.startswith("@") and not any(head.lower().startswith(p) or head.lower() == p
                                         for p in KNOWN_PREFIXES if p.startswith("@") or p == "@@"):
        # 仅当 @ 前缀后面紧跟 : 形态的可疑前缀时告警（CSS 选择器的 @ 取文本 token 不在此列）
        m = re.match(r"^@([A-Za-z]+):", head)
        if m and ("@" + m.group(1).lower() + ":") not in KNOWN_PREFIXES:
            add("warning", "RULE_UNKNOWN_PREFIX", "未知规则前缀 @%s:" % m.group(1))
    if val.count("{{") != val.count("}}"):
        add("error", "RULE_JS_BRACE", "{{ }} 未配平（{{=%d, }}=%d）"
            % (val.count("{{"), val.count("}}")))
    # 内嵌 JS 片段
    blocks = []
    if val.lstrip().startswith("@js:"):
        blocks.append(val.lstrip()[4:])
    if "<js>" in val:
        for m in re.finditer(r"<js>(.*?)</js>", val, re.S):
            blocks.append(m.group(1))
    if "{{" in val:
        blocks.append("\n".join(re.findall(r"\{\{(.*?)\}\}", val, re.S)))
    for code in blocks:
        errs, warns = lint_js_block(code)
        for typ, msg in errs:
            add("error", "RULE_" + typ, msg)
        for typ, msg in warns:
            add("warning", "RULE_" + typ, msg)
    return issues


def lint_rule_explore(source):
    issues = []
    enabled = source.get("enabledExplore")

    def add(sev, typ, path, msg):
        issues.append({"type": typ, "severity": sev, "path": path, "msg": msg})

    raw = source.get("ruleExplore")
    if raw in (None, "", {}):
        if enabled is not False and enabled is not None:
            add("error", "RULE_EXPLORE_EMPTY", "ruleExplore",
                "enabledExplore 为真但 ruleExplore 为空，发现页无法解析列表")
        return issues
    rule, problem = _as_rule_obj(raw)
    if problem:
        add("error", "RULE_EXPLORE_NOT_OBJECT", "ruleExplore", problem)
        return issues
    if not rule:
        add("warning", "RULE_EXPLORE_EMPTY_OBJECT", "ruleExplore", "ruleExplore 为空对象")
        return issues
    extra = [k for k in rule if k not in EXPLORE_RULE_FIELDS]
    if extra:
        add("warning", "RULE_EXPLORE_UNKNOWN_FIELD", "ruleExplore",
            "出现非发现规则字段（引擎忽略）：%s" % ",".join(sorted(extra)))
    book_list = str(rule.get("bookList") or "").strip()
    if not book_list:
        add("error", "RULE_EXPLORE_NO_BOOKLIST", "ruleExplore.bookList",
            "bookList 为空，无法定位列表项")
    elif book_list.startswith("-"):
        add("warning", "RULE_EXPLORE_CHAPTER_PREFIX", "ruleExplore.bookList",
            "bookList 以 '-' 开头（目录专用反向标记），发现列表无此语义")
    for req in ("name", "bookUrl"):
        if not str(rule.get(req) or "").strip():
            add("warning", "RULE_EXPLORE_NO_" + req.upper(), "ruleExplore." + req,
                "缺少 %s，结果可能出现空书名或无法进入详情" % req)
    for k, v in rule.items():
        path = "ruleExplore.%s" % k
        if v is None:
            continue
        if not isinstance(v, str):
            add("error", "RULE_EXPLORE_VALUE_TYPE", path,
                "规则值必须是字符串，实际 %s" % type(v).__name__)
            continue
        if not v.strip():
            continue
        issues.extend(lint_rule_value(path, v))
    return issues


def lint_source(source):
    """返回 (errors, warnings)。"""
    all_items = lint_explore_url(source) + lint_rule_explore(source)
    errors = [x for x in all_items if x["severity"] == "error"]
    warnings = [x for x in all_items if x["severity"] != "error"]
    return errors, warnings


def lint_sources(sources):
    """批量校验，返回汇总结构（含 error_dist / warning_dist / items）。"""
    items, err_dist, warn_dist = [], Counter(), Counter()
    for s in sources:
        if not isinstance(s, dict):
            continue
        errors, warnings = lint_source(s)
        if errors or warnings:
            items.append({"url": s.get("bookSourceUrl"), "name": s.get("bookSourceName"),
                          "errors": errors, "warnings": warnings})
        for e in errors:
            err_dist[e["type"]] += 1
        for w in warnings:
            warn_dist[w["type"]] += 1
    return {
        "total": len(sources),
        "error_count": sum(err_dist.values()),
        "warning_count": sum(warn_dist.values()),
        "error_dist": dict(err_dist),
        "warning_dist": dict(warn_dist),
        "items": items,
    }


def main():
    p = argparse.ArgumentParser(description="发现链路静态校验（exploreUrl / ruleExplore）")
    p.add_argument("--file", help="权威书源集合 JSON")
    p.add_argument("--in", dest="inp", help="sources.json（与 --file 二选一）")
    p.add_argument("--out", help="结果 JSON 输出路径")
    p.add_argument("--max-print", type=int, default=20, help="控制台最多打印的问题条数")
    args = p.parse_args()

    path = args.file or args.inp
    if not path:
        print("NEED_INPUT: 请用 --file 或 --in 指定书源 JSON", file=sys.stderr)
        sys.exit(2)
    data = load_json(path)
    if isinstance(data, dict):
        data = data.get("data") or data.get("bookSources") or data.get("sources") or []
    rep = lint_sources(data)
    print("LINT: sources=%d errors=%d warnings=%d"
          % (rep["total"], rep["error_count"], rep["warning_count"]))
    print("ERROR_DIST:", rep["error_dist"])
    print("WARNING_DIST:", rep["warning_dist"])
    shown = 0
    for row in rep["items"]:
        for issue in row["errors"] + row["warnings"]:
            if shown >= args.max_print:
                break
            print("  [%s] %s | %s | %s | %s" % (
                "E" if issue["severity"] == "error" else "W",
                issue["type"], issue["path"], (row["url"] or "")[:48], issue["msg"]))
            shown += 1
    if args.out:
        dump_json(rep, args.out)
        print("SAVED:", args.out)


if __name__ == "__main__":
    main()
