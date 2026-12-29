# -*- coding: utf-8 -*-
"""第五链路静态校验：书源内 JS 语法、正则表达式、CSS 选择器、JSONPath 与规则结构。

定位：在真机校验之前用静态检查把「规则/正则/JS 语法层面的确定性缺陷」挑出来，
既可作为五链路中的第 5 条（规则链），也为自动精修提供确定性补丁目标。

判定分级：
- error：确定性语法/结构缺陷（JS 语法错误、正则无法编译、选择器非法、必备规则缺失）
- warning：可疑但未必致命（未判空下标、JSON.parse 无容错、缺详情规则等）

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
from doctor_common import dump_json, extract_urls, load_json, note  # noqa: E402

JS_FIELDS = ("searchUrl", "exploreUrl", "loginCheckJs", "loginUi", "jsLib", "header")
RULE_FIELDS = ("ruleSearch", "ruleBookInfo", "ruleToc", "ruleContent", "ruleExplore")

JS_INLINE_RE = re.compile(r"<js>(.*?)</js>", re.S)
JS_PREFIX_RE = re.compile(r"^@js:", re.S)
REGEX_LITERAL_RE = re.compile(r"/([^/\n\\]{1,200})/([gimsuy]{0,6})")
DIV_TYPO_RE = re.compile(r"Math\.floor\(\s*/\s*\d+\s*\)")
UNGUARDED_INDEX_RE = re.compile(r"([A-Za-z_$][\w$.]*)\.match\((/[^\n]*?/)\)\[(\d+)\]")
CSS_AT_RE = re.compile(r"(^|\s)@([A-Za-z]+)")
REQUIRED_RULE_KEYS = {
    "ruleSearch": ("bookList", "name", "bookUrl"),
}


def iter_strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_strings(v, path + "." + str(k) if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_strings(v, "%s.%d" % (path, i) if path else str(i))


def js_fragments(source):
    """提取书源中所有 JS 代码片段，返回 [(路径, 代码)]。"""
    out = []
    for path, val in iter_strings(source):
        if path.split(".")[0] not in JS_FIELDS + RULE_FIELDS:
            continue
        for m in JS_INLINE_RE.finditer(val):
            out.append((path, m.group(1)))
        stripped = val.strip()
        if JS_PREFIX_RE.match(stripped):
            out.append((path, stripped[4:]))
    return out


def check_js(code, path, errors, warnings):
    if code.count("(") != code.count(")"):
        errors.append({"path": path, "type": "JS_BRACKET", "detail": "括号不配平"})
    if code.count("{") != code.count("}"):
        errors.append({"path": path, "type": "JS_BRACKET", "detail": "花括号不配平"})
    if DIV_TYPO_RE.search(code):
        errors.append({"path": path, "type": "JS_REGEX_DIV_TYPO",
                       "detail": "正则字面量被当作除数（Rhino 解析为正则）"})
    for m in UNGUARDED_INDEX_RE.finditer(code):
        warnings.append({"path": path, "type": "JS_UNGUARDED_INDEX",
                         "detail": "%s.match(...)[%s] 未判空" % (m.group(1), m.group(3))})
    if "JSON.parse(" in code and "replace(" not in code:
        warnings.append({"path": path, "type": "JSON_PARSE_NO_TOLERANCE",
                         "detail": "JSON.parse 未做尾随逗号容错"})
    for m in REGEX_LITERAL_RE.finditer(code):
        body, flags = m.group(1), m.group(2)
        if not body or body.startswith(" ") and body.strip() == "":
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


def lint_source(source):
    errors, warnings = [], []
    for path, code in js_fragments(source):
        check_js(code, path, errors, warnings)
    for path, val in iter_strings(source):
        top = path.split(".")[0]
        if top not in RULE_FIELDS and path not in JS_FIELDS:
            continue
        if top == "ruleSearch" or top in ("ruleBookInfo", "ruleToc", "ruleContent"):
            check_css(val, path, errors, warnings)
        if top == "ruleSearch" and path.endswith("bookList"):
            check_jsonpath(val, path, errors, warnings)
    for field, keys in REQUIRED_RULE_KEYS.items():
        rule = source.get(field)
        if isinstance(rule, str):
            try:
                rule = json.loads(rule)
            except Exception:
                errors.append({"path": field, "type": "RULE_NOT_JSON", "detail": "规则字段不是合法 JSON"})
                rule = {}
        if not isinstance(rule, dict):
            errors.append({"path": field, "type": "RULE_MISSING", "detail": "缺少 %s 规则" % field})
            continue
        for k in keys:
            if not rule.get(k):
                errors.append({"path": "%s.%s" % (field, k), "type": "RULE_KEY_MISSING",
                               "detail": "缺少 %s.%s" % (field, k)})
    if not source.get("searchUrl"):
        errors.append({"path": "searchUrl", "type": "SEARCH_URL_MISSING", "detail": "缺少搜索入口"})
    if not source.get("ruleContent"):
        warnings.append({"path": "ruleContent", "type": "RULE_CONTENT_MISSING", "detail": "缺少正文规则"})
    if not source.get("ruleToc"):
        warnings.append({"path": "ruleToc", "type": "RULE_TOC_MISSING", "detail": "缺少目录规则"})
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
    dump_json({"total": len(items), "error_dist": dict(dist),
               "blocking": sum(1 for x in items if x["blocking"]),
               "items": items}, args.out)
    note("LINT_DONE total=%d blocking=%d dist=%s" % (len(items), sum(1 for x in items if x["blocking"]),
                                                     dist.most_common(10)))


if __name__ == "__main__":
    main()
