# -*- coding: utf-8 -*-
"""正式回归自检：纯函数级校验，不触网、不依赖设备。

覆盖：失效口径判定（含 UNJUDGED）、保态写回/基线恢复与点分路径、第五链路静态校验
（类型约束、replaceRegex、Rhino 边界、浏览器 API、java 白名单、文件源差异）、
各精修补丁生成（R1 带 flags、R2 通用变量、R3 多函数、S1 多变体）、严格复验门、
批检结果解析与未返回判定、失败分组到链路的映射、调试日志解析与亚型分类、
报告数量守恒、六步编排计划。

用法：
  python selftest.py            # 逐项输出 PASS/FAIL 并以退出码表态
  python selftest.py --json     # 额外输出机器可读结果
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (URL_UNREACHABLE_LABEL, as_bool, baseline_diff, build_payload,  # noqa: E402
                           channel_call_mode, copy_path,
                           delete_payload, detect_access_control, detect_waf, eval_page_one,  # noqa: E402
                           host_of_url, load_config,
                           is_alias_source_url, is_blocked_host, is_url_probe_failure,
                           judge_source_status,
                           lenient_json_used, merge_url_option, page_one_url,
                           parse_explore_entries, probe_bucket, probe_services, probe_url,
                           probe_url_ex, rank_explore_entry, select_sse_response,
                           set_path, sniff_charset, state_diff, strict_explore_json,
                           url_access_status, url_gate_verdict)
from doctor_lint import lint_source  # noqa: E402
from doctor_check import build_rows, links_from_reason, parse_summary, replay_ckpt  # noqa: E402
from doctor_diagnose import classify_error, diagnose, fault_domain, select_targets  # noqa: E402
from doctor_fix import (apply_r1, apply_r2, apply_r3, apply_r4, apply_s1, browser_rule_candidates,  # noqa: E402
                        build_candidates, evidence_map, explore_probe_key, materialize,
                        needs_explore_verify, verify_ok)
import browser_candidates  # noqa: E402
from browser_candidates import B2_MAX_CANDIDATES, _href_selector, content_is_blocked  # noqa: E402
import browser_probe  # noqa: E402
from doctor_prefilter import (_rank_update, classify as prefilter_classify,  # noqa: E402
                              host_key)
from doctor_report import build_report  # noqa: E402
from doctor_writeback import build_writeback_payload  # noqa: E402
from doctor_pipeline import build_plan, redact_args  # noqa: E402

CASES = []


def case(name):
    def deco(fn):
        CASES.append((name, fn))
        return fn
    return deco


def _types(errs):
    return {e["type"] for e in errs}


@case("失效口径：四链路正常 + 发现失效 → 有效书源")
def t_discover_only_valid():
    v = judge_source_status({"search": True, "detail": True, "toc": True, "content": True,
                              "discover_failed": True})
    assert v["status"] == "VALID" and v["discover_only"] is True, v


@case("失效口径：搜索失效 → 失效书源")
def t_search_invalid():
    v = judge_source_status({"search": False, "detail": True, "toc": True, "content": True})
    assert v["status"] == "INVALID" and "search" in v["failed_links"], v


@case("失效口径：目录失效 → 失效书源")
def t_toc_invalid():
    v = judge_source_status({"search": True, "detail": True, "toc": False, "content": True})
    assert v["status"] == "INVALID" and v["failed_links"] == ["toc"], v


@case("失效口径：规则链确定性错误 → 失效书源")
def t_rules_invalid():
    v = judge_source_status({"search": True, "detail": True, "toc": True, "content": True,
                              "rules": False})
    assert v["status"] == "INVALID" and v["failed_links"] == ["rules"], v


@case("失效口径：五链路全未判定 → UNJUDGED，不判有效")
def t_unjudged():
    v = judge_source_status({"search": None, "detail": None, "toc": None, "content": None})
    assert v["status"] == "UNJUDGED" and v["failed_links"] == [], v


@case("静态校验：JS 内联正则按 Python 方言编译失败仅告警不阻断")
def t_lint_regex_warn():
    src = {"bookSourceUrl": "u", "searchUrl": "@js:\nvar a=/a{2,1}/;",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"},
           "ruleToc": {"chapterList": "a"}, "ruleContent": {"content": "b"}}
    errs, warns = lint_source(src)
    assert "REGEX_INVALID" in _types(warns) and "REGEX_INVALID" not in _types(errs), (errs, warns)


@case("服务预检：端点缺失时返回不可达与提示，不抛异常")
def t_probe_services():
    p = probe_services({"web_url": "", "mcp_url": "", "mcp_token": ""})
    assert p["web"]["reachable"] is False and p["mcp"]["reachable"] is False
    assert p["hints"] and len(p["hints"]) == 2, p


@case("合规：私网、回环与元数据地址被阻断，不发起抓取")
def t_private_block():
    for h in ("127.0.0.1", "localhost", "192.168.1.10", "169.254.169.254"):
        assert is_blocked_host(h) is True, h
    assert is_blocked_host("example.com") is False
    st = probe_url("http://127.0.0.1:8080/x")[1]
    assert st == "SKIPPED_PRIVATE_ADDRESS", st


@case("合规：WAF/挑战页标记识别与 host 归并")
def t_waf_and_host():
    assert detect_waf("<html>Just a moment...") == "Just a moment"
    assert detect_waf("<html>normal page</html>") is None
    assert host_of_url("https://a.com/x?y=1") == "https://a.com"
    assert host_key("http://a.com/p1") == host_key("http://a.com/p2")


@case("保态：用户态 6 字段差异被检出")
def t_state_diff():
    a = {"enabled": True, "enabledExplore": True, "customOrder": 0, "weight": 0,
         "respondTime": 10, "bookSourceGroup": "g"}
    b = dict(a, enabled=False)
    assert state_diff(a, b) == ["enabled"], state_diff(a, b)
    assert state_diff(a, dict(a)) == []


@case("保态：批量 payload 不改用户态、只改技术字段")
def t_build_payload():
    remote = {"u1": {"bookSourceUrl": "u1", "enabled": True, "customOrder": 3,
                     "ruleSearch": {"bookList": "old"}}}
    payload, changed = build_payload(remote, {"u1": {"ruleSearch.bookList": "new"}})
    assert changed == ["u1"] and payload[0]["ruleSearch"]["bookList"] == "new"
    assert payload[0]["enabled"] is True and payload[0]["customOrder"] == 3, payload


@case("点分路径：set_path 写入嵌套规则字段、copy_path 同结构复制")
def t_copy_path():
    dst = {"ruleContent": {"content": "a"}}
    assert set_path(dst, "ruleContent.content", "b") is True
    assert dst["ruleContent"]["content"] == "b"
    src = {"ruleContent": {"content": "c"}}
    assert copy_path(dst, src, "ruleContent.content") is True
    assert dst["ruleContent"]["content"] == "c"
    assert copy_path(dst, {}, "x.y") is False


@case("静态校验：JS 括号不配平判 error；字符串内括号不误报")
def t_lint_bracket():
    src = {"bookSourceUrl": "u", "searchUrl": "@js:\nfoo(",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, _ = lint_source(src)
    assert "JS_BRACKET" in _types(errs), errs
    ok_src = {"bookSourceUrl": "u", "searchUrl": "@js:\nvar a = ')(';",
              "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs2, _ = lint_source(ok_src)
    assert "JS_BRACKET" not in _types(errs2), errs2


@case("静态校验：正则字面量误用除法判 error")
def t_lint_div_typo():
    src = {"bookSourceUrl": "u", "searchUrl": "@js:\njava.put('cid',Math.floor(/1000)+1)",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, _ = lint_source(src)
    assert "JS_REGEX_DIV_TYPO" in _types(errs), errs


@case("静态校验：未判空下标判 warning 并标出可修规则 R1")
def t_lint_unguarded():
    src = {"bookSourceUrl": "u", "searchUrl": "@js:\nvar a=result.match(/x(\\d+)/)[1];",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, warns = lint_source(src)
    assert "JS_UNGUARDED_INDEX" in _types(warns), warns
    assert any(w.get("fix_rule") == "R1" for w in warns), warns


@case("静态校验：缺必备规则键判 error")
def t_lint_rule_keys():
    src = {"bookSourceUrl": "u", "searchUrl": "https://x/s",
           "ruleSearch": {"bookList": "a"}}
    errs, _ = lint_source(src)
    assert "RULE_KEY_MISSING" in _types(errs), errs


@case("静态校验：类型约束（header 对象 / concurrentRate 数字）判 error")
def t_lint_types():
    s1 = {"bookSourceUrl": "u", "bookSourceName": "n", "searchUrl": "https://x/s",
          "header": {"User-Agent": "ua"},
          "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    e1, _ = lint_source(s1)
    assert "TYPE_MISMATCH" in _types(e1), e1
    s2 = {"bookSourceUrl": "u", "bookSourceName": "n", "searchUrl": "https://x/s",
          "concurrentRate": 1000,
          "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    e2, _ = lint_source(s2)
    assert any(x["path"] == "concurrentRate" for x in e2), e2


@case("静态校验：replaceRegex 段数非法判 error")
def t_lint_replace_regex():
    src = {"bookSourceUrl": "u", "bookSourceName": "n", "searchUrl": "https://x/s",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"},
           "ruleContent": {"content": "c", "replaceRegex": "广告"}}
    errs, _ = lint_source(src)
    assert "REPLACE_REGEX_FORMAT" in _types(errs), errs
    good = {"bookSourceUrl": "u", "bookSourceName": "n", "searchUrl": "https://x/s",
            "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"},
            "ruleContent": {"content": "c", "replaceRegex": "广告##"}}
    _, warns = lint_source(good)
    assert "REPLACE_REGEX_FORMAT" not in _types(warns)


@case("静态校验：Rhino 不支持语法（async/class/.then/调用处展开）判 error")
def t_lint_rhino():
    s1 = {"bookSourceUrl": "u", "bookSourceName": "n", "searchUrl": "@js:\nasync function f(){}",
          "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    e1, _ = lint_source(s1)
    assert "JS_RHINO_UNSUPPORTED" in _types(e1), e1
    s2 = {"bookSourceUrl": "u", "bookSourceName": "n", "searchUrl": "@js:\nvar a=[1]; f(...a);",
          "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    e2, _ = lint_source(s2)
    assert "JS_RHINO_UNSUPPORTED" in _types(e2), e2


@case("静态校验：浏览器 API 与未知 java API 仅告警不阻断")
def t_lint_browser_java_warn():
    src = {"bookSourceUrl": "u", "bookSourceName": "n",
           "searchUrl": "@js:\nwindow.alert(1); java.notExistApi(1);",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, warns = lint_source(src)
    wt = _types(warns)
    assert "JS_BROWSER_API" in wt and "JAVA_API_UNKNOWN" in wt, warns
    assert "JS_BROWSER_API" not in _types(errs) and "JAVA_API_UNKNOWN" not in _types(errs), errs


@case("静态校验：文件源(bookSourceType=3)不要求目录/正文，提示 downloadUrls")
def t_lint_file_source():
    src = {"bookSourceType": 3, "bookSourceUrl": "u", "bookSourceName": "n",
           "searchUrl": "https://x/s",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, warns = lint_source(src)
    assert "RULE_TOC_MISSING" not in _types(warns) and "RULE_CONTENT_MISSING" not in _types(warns), warns
    assert "FILE_SOURCE_NO_DOWNLOAD" in _types(warns), warns
    assert not errs, errs


@case("精修 R1：未判空下标被替换为安全解包（支持带 flags 正则）")
def t_r1():
    src = {"searchUrl": "@js:\nvar a=result.match(/x(\\d+)/g)[1];", "ruleContent": {"content": "z"}}
    p = apply_r1(src)
    assert any("function(m)" in v for v in p.values()), p


@case("精修 R2：JSON.parse 注入尾随逗号容错（任意变量名）")
def t_r2():
    src = {"searchUrl": "@js:\nvar d=JSON.parse(result); var e=JSON.parse(resp);",
           "ruleContent": {"content": "z"}}
    p = apply_r2(src)
    v = p.get("searchUrl", "")
    assert v.count("replace(/,") == 2, v


@case("精修 R3：Math.floor/ceil 正则字面量误用被改正")
def t_r3():
    src = {"searchUrl": "@js:\njava.put('cid',Math.floor(/1000)+1); var b=Math.ceil(/10);"}
    p = apply_r3(src)
    v = p.get("searchUrl", "")
    assert "Math.floor(1000)" in v and "Math.ceil(10)" in v, v


@case("精修 S1：相对搜索路径补全为绝对地址，并生成多路变体")
def t_s1():
    src = {"bookSourceUrl": "https://x.com", "searchUrl": "/search?kw={{key}}"}
    p = apply_s1(src)
    assert p.get("searchUrl", "").startswith("https://x.com/"), p
    src2 = {"bookSourceUrl": "https://x.com", "searchUrl": "https://x.com/search?kw={{key}}"}
    cands = build_candidates(src2, {"error_code": "EMPTY_RESULT", "stage": "search",
                                    "subtype": "EMPTY_SEARCH"})
    assert sum(1 for t, _ in cands if t.startswith("S1_")) >= 2, cands


@case("补丁落地：materialize 只改指定路径")
def t_materialize():
    src = {"ruleContent": {"content": "old", "payAction": "p"}}
    out, applied = materialize(src, {"ruleContent.content": "new"})
    assert out["ruleContent"]["content"] == "new" and out["ruleContent"]["payAction"] == "p"
    assert "ruleContent.content" in applied


@case("复验门：章节数<=1 或书籍数=0 判未通过，日志无统计时只看 debug_ok")
def t_verify_gate():
    assert verify_ok({"debug_ok": True, "chapter_count": 20, "book_count": 3}) is True
    assert verify_ok({"debug_ok": True, "chapter_count": 1}) is False
    assert verify_ok({"debug_ok": True, "book_count": 0}) is False
    assert verify_ok({"debug_ok": True}) is True
    assert verify_ok({"debug_ok": True, "chapter_count": 1}, strict=False) is True
    assert verify_ok({"debug_ok": False}) is False


@case("批检解析：✓/✗ 行提取")
def t_parse_summary():
    text = ("坏源 1/2:\n✗ 甲(https://a.com):搜索失效 | // Error: 搜索失效\n\n"
            "正常 1/2:\n✓ 乙(https://b.com) 校验成功\n")
    bad, good = parse_summary(text)
    assert bad == {"https://a.com": "搜索失效 | // Error: 搜索失效"}, bad
    assert good == ["https://b.com"], good


@case("失败分组映射：发现失效不牵连核心链路")
def t_links_discover():
    links = links_from_reason("发现失效", [])
    assert links["search"] and links["toc"] and links["content"]
    assert links["discover_failed"] is True


@case("失败分组映射：js 失效标记规则链")
def t_links_js():
    links = links_from_reason("js失效", [{"type": "JS_BRACKET"}])
    assert links["rules"] is False and links["search"] is True


@case("批检行：NEED_CHECK 未返回结果判 UNJUDGED，不冒充有效")
def t_rows_unjudged():
    items = [{"url": "https://a.com", "class": "NEED_CHECK"},
             {"url": "https://b.com", "class": "NEED_CHECK"}]
    rows = build_rows(items, {"https://a.com": "搜索失效"}, {"https://b.com": []} if False else [good_url()],
                      [], {})
    st = {r["url"]: r["status"] for r in rows}
    assert st["https://a.com"] == "INVALID", st
    items2 = [{"url": "https://c.com", "class": "NEED_CHECK"}]
    rows2 = build_rows(items2, {}, [], [], {})
    assert rows2[0]["status"] == "UNJUDGED", rows2


def good_url():
    return "https://b.com"


@case("调试日志解析：定位失败阶段与源码行")
def t_diagnose_parse():
    text = ("[00:00.000] ︾开始解析搜索页\n[00:00.100] ≡获取成功:https://a\n"
            "[00:00.200] com.script.ScriptException: org.htmlunit.corejs.javascript.EcmaError: "
            "TypeError: 无法读取 null 的属性 “1”\n  → 1 │ a = result.match(/x/)[1];\n")
    d = diagnose(text)
    assert d["stage"] == "search" and d["error_code"] == "JS_ECMASCRIPT", d
    assert d["subtype"] == "NULL_ACCESS" and "match" in d["source_line"], d


@case("诊断亚型：JSON 语法错误 / 正则误用 / 网络可重试 / 源不存在")
def t_diagnose_subtypes():
    c1 = classify_error("org.htmlunit.corejs.javascript.SyntaxError: Unexpected token: ]")
    assert c1 == ("JS_ECMASCRIPT", "JSON_SYNTAX"), c1
    c2 = classify_error("com.script.ScriptException: java.util.regex.PatternSyntaxException: 正则文字没有限制")
    assert c2 == ("OTHER_EXCEPTION", "REGEX_DIV_TYPO"), c2
    d3 = diagnose("java.net.UnknownHostException: x.com")
    assert d3["error_code"] == "NETWORK" and d3["retryable"] is True, d3
    d4 = diagnose("错误: 未找到源:https://a.com")
    assert d4["error_code"] == "SOURCE_NOT_FOUND" and d4["retryable"] is False, d4
    d5 = diagnose("调试通道占用中, 请稍后再试")
    assert d5["error_code"] == "CHANNEL_BUSY" and d5["retryable"] is True, d5


@case("回写纯函数：补丁+基线恢复用户态，不丢其它字段")
def t_writeback_payload():
    before = {"u": {"bookSourceUrl": "u", "enabled": True, "respondTime": 999,
                    "bookSourceGroup": "失效", "searchUrl": "old", "ruleSearch": {"bookList": "x"}}}
    baseline = {"u": {"bookSourceUrl": "u", "enabled": True, "respondTime": 10,
                      "bookSourceGroup": "我的分组", "searchUrl": "old"}}
    fixed = {"u": {"patches": {"searchUrl": "new"}}}
    payload, written, restored = build_writeback_payload(fixed, before, baseline)
    assert written == ["u"] and restored == 1 and len(payload) == 1, (payload, written, restored)
    assert payload[0]["searchUrl"] == "new" and payload[0]["respondTime"] == 10
    assert payload[0]["bookSourceGroup"] == "我的分组" and payload[0]["ruleSearch"]["bookList"] == "x"


@case("URL 门控：不可达/非 2xx/访问控制一律直接判失效书源，不再验证/精修")
def t_prefilter_classify():
    assert prefilter_classify({"lint_errors": []}, {"status": "HTTP_200", "code": 200,
                                                   "waf_marker": None})[0] == "NEED_CHECK"
    assert prefilter_classify({"lint_errors": []}, {"status": "HTTP_404", "code": 404})[0] == "DEAD_SITE"
    assert prefilter_classify({"lint_errors": []}, {"status": "HTTP_410", "code": 410})[0] == "DEAD_SITE"
    # 连接层失败、非 2xx、访问控制/挑战页：按口径直接判 DEAD_SITE（不再 NEED_CHECK 放行）
    for probe in ({"status": "CONN_FAIL_Timeout", "code": None},
                  {"status": "CONN_FAIL_TimeoutError", "code": None},
                  {"status": "HTTP_403", "code": 403},
                  {"status": "HTTP_502", "code": 502},
                  {"status": "HTTP_200", "code": 200, "waf_marker": "Just a moment"}):
        cls, reason = prefilter_classify({"lint_errors": []}, probe)
        assert cls == "DEAD_SITE", (probe, cls, reason)
        assert URL_UNREACHABLE_LABEL in reason and "不再验证/精修" in reason, reason
    # 别名标签单独放行；合规排除地址不抓取；静态错误仅对可达源判 STRUCT_INVALID
    assert prefilter_classify({"lint_errors": []}, {"status": "SKIPPED_ALIAS_LABEL",
                                                    "code": None})[0] == "NEED_CHECK"
    assert prefilter_classify({"lint_errors": ["E"]}, {"status": "HTTP_200", "code": 200})[0] == "STRUCT_INVALID"
    assert prefilter_classify({"lint_errors": []}, {"status": "SKIPPED_PRIVATE_ADDRESS",
                                                   "code": None})[0] == "SKIPPED_PRIVATE"
    # 纯函数：门控结论与可达性分层一致
    assert url_access_status({"status": "HTTP_200", "code": 200}) == "reachable"
    assert url_access_status({"status": "CONN_FAIL_TimeoutError", "code": None}) == "unreachable"
    assert url_access_status({"status": "HTTP_403", "code": 403}) == "blocked"
    assert url_access_status({"status": "SKIPPED_ALIAS_LABEL", "code": None}) == "alias"
    assert url_access_status({"status": "SKIPPED_PRIVATE_ADDRESS", "code": None}) == "private"
    assert is_url_probe_failure({"status": "SKIPPED_ALIAS_LABEL", "code": None}) is False
    assert is_url_probe_failure({"status": "HTTP_500", "code": 500}) is True
    v = url_gate_verdict({"status": "CONN_FAIL_Timeout", "code": None})
    assert v["gate"] == "URL_UNREACHABLE_SKIPPED" and v["unreachable"] is True, v
    assert url_gate_verdict({"status": "HTTP_200", "code": 200})["gate"] == "URL_REACHABLE"
    assert url_gate_verdict({"status": "SKIPPED_ALIAS_LABEL", "code": None})["gate"] == "ALIAS_LABEL_SKIPPED"
    assert url_gate_verdict({"status": "SKIPPED_PRIVATE_ADDRESS", "code": None})["gate"] == "PRIVATE_SKIPPED"


@case("证据分层：单次探测证据桶与访问控制日志识别")
def t_probe_bucket_and_access_control():
    assert probe_bucket({"status": "SKIPPED_PRIVATE_ADDRESS", "code": None}) == "compliance"
    assert probe_bucket({"status": "HTTP_403", "code": 403}) == "blocked"
    assert probe_bucket({"status": "HTTP_200", "code": 200, "waf_marker": "Just a moment"}) == "blocked"
    assert probe_bucket({"status": "HTTP_410", "code": 410}) == "dead"
    assert probe_bucket({"status": "CONN_FAIL_TimeoutError", "code": None}) == "transient"
    assert probe_bucket({"status": "HTTP_200", "code": 200}) == "ok"
    assert detect_access_control("请求过于频繁，请稍后再试")[0] == "limit"
    assert detect_access_control("login required")[0] == "auth"
    assert detect_access_control("Just a moment...")[0] == "site"
    assert detect_access_control("︽搜索页解析完成") is None


@case("故障域归因：访问控制命中即停手且不可重试")
def t_fault_domain_and_blocked():
    assert fault_domain("SITE_BLOCK", "", "", "访问过于频繁") == ("limit", True)
    assert fault_domain("EMPTY_RESULT", "EMPTY_SEARCH", "", "Just a moment") == ("site", True)
    assert fault_domain("NETWORK", "", "UnknownHostException") == ("network", False)
    assert fault_domain("JS_ECMASCRIPT", "NULL_ACCESS", "err") == ("rule", False)
    assert fault_domain("SOURCE_NOT_FOUND", "") == ("unknown", True)
    d = diagnose("︾开始解析搜索页\n访问过于频繁\n")
    assert d["fault_domain"] == "limit" and d["blocked"] is True and d["retryable"] is False, d


@case("阻断停手：命中访问控制时自动精修不生成候选、不探测变体")
def t_fix_blocked_no_candidates():
    src = {"bookSourceUrl": "https://example.com/", "searchUrl": "/search?keyword={{key}}"}
    diag = {"stage": "search", "error_code": "EMPTY_RESULT", "subtype": "EMPTY_SEARCH",
            "fault_domain": "limit", "blocked": True}
    assert build_candidates(src, diag) == []
    diag2 = {"stage": "search", "error_code": "EMPTY_RESULT", "subtype": "EMPTY_SEARCH",
             "fault_domain": "rule", "blocked": False}
    assert build_candidates(src, diag2), "非阻断的搜索空结果仍应生成 S1 候选"


@case("静态校验：URL 字段禁用 XPath，协议相对地址不误报")
def t_lint_url_xpath():
    src = {"bookSourceUrl": "https://example.com/", "bookSourceName": "x",
           "searchUrl": "/search?q={{key}}", "exploreUrl": "//cdn.example.com/list",
           "ruleSearch": {"bookList": "class.item", "name": "tag.a@text", "bookUrl": "tag.a@href"},
           "ruleToc": {"nextTocUrl": "//a[text()='下一页']/@href"},
           "ruleContent": {"content": "id.content@text"}}
    errs, _ = lint_source(src)
    types = _types(errs)
    assert "URL_XPATH_UNSUPPORTED" in types, errs
    assert not any(e["path"] == "exploreUrl" for e in errs), errs
    assert any(e["path"] == "ruleToc.nextTocUrl" for e in errs), errs


@case("别名门禁：标签型 bookSourceUrl 不探测、不判死，交真机裁决")
def t_alias_source_gate():
    assert is_alias_source_url("QQ浏览器") is True
    assert is_alias_source_url("DragonQuestQBall#🎃") is True
    assert is_alias_source_url("www.qidian.com/") is False
    assert is_alias_source_url("https://www.qidian.com/") is False
    assert probe_bucket({"status": "SKIPPED_ALIAS_LABEL", "code": None}) == "alias"
    cls, reason = prefilter_classify({"lint_errors": []}, {"status": "SKIPPED_ALIAS_LABEL", "code": None})
    assert cls == "NEED_CHECK" and "别名" in reason, (cls, reason)


@case("发现入口解析：名称::URL、&& 与 JSON 数组跳过按钮项")
def t_parse_explore_entries():
    assert parse_explore_entries("榜单::https://a.com/rank?page={{page}}&&推荐::https://a.com/new") == [
        ("榜单", "https://a.com/rank?page={{page}}"), ("推荐", "https://a.com/new")]
    arr = '[{"title":"分类","url":""},{"title":"关键词","type":"text"},{"title":"热门","url":"/hot"}]'
    assert parse_explore_entries(arr) == [("热门", "/hot")], parse_explore_entries(arr)


@case("E1 发现复用：沿用本站搜索规则并以「标题::入口」真机复验")
def t_e1_explore_reuse():
    src = {"bookSourceUrl": "https://a.com/", "bookSourceName": "A",
           "searchUrl": "/search?q={{key}}",
           "exploreUrl": "榜单::https://a.com/rank?page={{page}}",
           "ruleSearch": {"bookList": "class.hit", "name": "tag.a@text", "bookUrl": "tag.a@href"}}
    assert explore_probe_key(src) == "榜单::https://a.com/rank?page=1"
    cands = build_candidates(src, {"error_code": "", "blocked": False},
                             fix_explore=True, only_rules=["E1"])
    assert len(cands) == 1 and cands[0][0] == "E1_EXPLORE_REUSE", cands
    assert cands[0][1]["ruleExplore"] == src["ruleSearch"], cands
    assert "$.data[*]" not in json.dumps(cands, ensure_ascii=False)
    diag = diagnose("︾开始解析发现页\n︽发现页解析完成\n︾开始解析正文页\n︽正文页解析完成\n")
    assert diag["explore_ok"] is True and diag["debug_ok"] is True, diag
    assert explore_probe_key({"exploreUrl": "@js:return []"}) == ""


@case("发现入口宽松 JSON：单引号/无引号键/字面量换行/尾逗号/串联对象")
def t_lenient_explore_json():
    raw = "[{title:'🔖标签',url:'',style:{layout_flexGrow: 1}},\n" \
          "{title:'爽文',url:'https://www.popo.tw/tags?id=1&page={{page}}',}]"
    assert lenient_json_used(raw) is True
    assert parse_explore_entries(raw) == [("爽文", "https://www.popo.tw/tags?id=1&page={{page}}")]
    assert lenient_json_used("榜单::https://a.com/rank") is False
    assert lenient_json_used('[{"title":"好","url":"https://a.com/x"}]') is False
    concat = '{"title":"a","url":"https://a.com/1"},\n{"title":"b","url":"https://a.com/2"},'
    assert parse_explore_entries(concat) == [("a", "https://a.com/1"), ("b", "https://a.com/2")]


@case("发现页码求值：算术/条件表达式与 <a,b,c> 角标模板按 page=1 归一")
def t_page_one_expr():
    assert eval_page_one("page-1") == "0"
    assert eval_page_one("(page-1)*20") == "0"
    assert eval_page_one("page-1==0?'index':'index_'+page") == "index"
    assert eval_page_one('page - 1 == 0 ? "" : "index"+page+".html"') == ""
    assert eval_page_one("java.put(\"page\",page)") is None
    assert page_one_url("/xuanhuan/<,{{page}}.html>") == "/xuanhuan/"
    assert page_one_url("/kind?start={{(page-1)*20}}") == "/kind?start=0"
    src = {"bookSourceUrl": "https://a.com/", "exploreUrl": "玄幻::/xuanhuan/<,{{page}}.html>"}
    assert explore_probe_key(src) == "玄幻::https://a.com/xuanhuan/"
    src2 = {"exploreUrl": "榜单::https://a.com/rank?start={{(page-1)*20}}"}
    assert explore_probe_key(src2) == "榜单::https://a.com/rank?start=0"


@case("发现入口排序：接口与静态资源降权，列表页优先")
def t_explore_entry_rank():
    assert rank_explore_entry(("榜单", "https://a.com/rank")) < rank_explore_entry(
        ("接口", "https://a.com/api/list.json"))
    src = {"exploreUrl": "接口::https://a.com/api/list.json&&榜单::https://a.com/rank?page={{page}}"}
    assert explore_probe_key(src) == "榜单::https://a.com/rank?page=1"


@case("发现入口静态校验：宽松 JSON 与接口型入口仅告警不判失效")
def t_lint_explore_hints():
    base = {"bookSourceName": "A", "bookSourceUrl": "https://a.com/",
            "searchUrl": "/search?q={{key}}",
            "ruleSearch": {"bookList": "class.hit", "name": "a@text", "bookUrl": "a@href"},
            "exploreUrl": "[{title:'x',url:'https://a.com/api/list.json?p={{page}}',}]"}
    errors, warnings = lint_source(base)
    types = {w["type"] for w in warnings}
    assert "EXPLORE_URL_JSON_LENIENT" in types, types
    assert "EXPLORE_KIND_API_HINT" in types, types
    assert not errors, errors


@case("E1 扩展：发现链路失败且已有 ruleExplore 时也生成同构复用候选")
def t_e1_explore_broken_rule():
    src = {"bookSourceUrl": "https://a.com/", "bookSourceName": "A",
           "searchUrl": "/search?q={{key}}",
           "exploreUrl": "榜单::https://a.com/rank?page={{page}}",
           "ruleSearch": {"bookList": "class.hit", "name": "tag.a@text", "bookUrl": "tag.a@href"},
           "ruleExplore": {"bookList": "class.bad", "name": "tag.a@text", "bookUrl": "tag.a@href"}}
    cands = build_candidates(src, {"error_code": "EMPTY_RESULT", "stage": "explore", "blocked": False},
                             fix_explore=True, only_rules=["E1"])
    assert len(cands) == 1 and cands[0][0] == "E1_EXPLORE_REUSE", cands
    assert cands[0][1]["ruleExplore"] == src["ruleSearch"]
    # 发现规则已存在且非发现阶段失败时，不主动覆盖
    assert build_candidates(src, {"error_code": "", "stage": "search", "blocked": False},
                            fix_explore=True, only_rules=["E1"]) == []


@case("报告：UNJUDGED 与其它分桶数量守恒")
def t_report_conservation():
    items = [{"url": "u1", "status": "VALID"},
             {"url": "u2", "status": "INVALID", "prefilter_class": "NEED_CHECK"},
             {"url": "u3", "status": "INVALID", "prefilter_class": "DEAD_SITE"},
             {"url": "u4", "status": "UNJUDGED"},
             {"url": "u5", "status": "SKIPPED"}]
    diag = [{"url": "u2", "diagnosis": {"stage": "search", "error_code": "JS_ECMASCRIPT",
                                        "subtype": "JSON_SYNTAX", "error_detail": "x",
                                        "fault_domain": "rule", "blocked": False}},
            {"url": "u5", "diagnosis": {"stage": "search", "error_code": "SITE_BLOCK",
                                        "subtype": "WAF", "fault_domain": "site", "blocked": True}}]
    rep = build_report(items, diag, {})
    assert rep["conservation"]["balanced"] is True, rep["conservation"]
    assert rep["unjudged_total"] == 1 and rep["unfixed_invalid"] == 1 and rep["dead_site"] == 1
    assert rep["diagnosis_subtype_dist"].get("JSON_SYNTAX") == 1, rep["diagnosis_subtype_dist"]
    assert rep["fault_domain_dist"] == {"rule": 1, "site": 1}, rep["fault_domain_dist"]
    assert rep["blocked_count"] == 1, rep["blocked_count"]


@case("编排：各步骤只透传自身支持的参数（不广播未知开关）")
def t_pipeline_arg_whitelist():
    plan = build_plan("run_x", ["probe", "prefilter", "check", "diagnose", "fix", "writeback", "report"],
                      sources="", from_web=True,
                      opts={"config": "c.json", "mcp_url": "u", "mcp_token": "t", "web_url": "w",
                            "keyword": "k", "baseline": "b.json"})
    by = {x["step"]: x["args"] for x in plan}
    sup = {
        "probe": {"--config", "--mcp-url", "--mcp-token", "--web-url"},
        "prefilter": {"--in", "--from-web", "--out", "--lint-out", "--config", "--web-url"},
        "check": {"--in", "--lint-in", "--out", "--config", "--mcp-url", "--mcp-token",
                  "--keyword", "--batch-size", "--backend", "--sources", "--audit-dir",
                  "--workers"},
        "diagnose": {"--in", "--out", "--config", "--mcp-url", "--mcp-token", "--keyword", "--limit",
                     "--backend", "--sources", "--audit-dir", "--golden"},
        "fix": {"--in", "--from-web", "--sources", "--out", "--config", "--mcp-url", "--mcp-token",
                "--web-url", "--keyword", "--max-rounds", "--fix-explore", "--only-rules", "--dry-run"},
        "writeback": {"--fix", "--check", "--out", "--config", "--web-url", "--baseline",
                      "--delete-failed", "--apply"},
        "report": {"--prefilter", "--check", "--diagnose", "--fix", "--out", "--md"},
    }
    for st, argv in by.items():
        flags = {a for a in argv if a.startswith("--")}
        bad = flags - sup[st]
        assert not bad, (st, sorted(bad))
    assert "--keyword" not in by["prefilter"] and "--keyword" not in by["writeback"], by
    assert "--keyword" in by["check"] and "--keyword" in by["diagnose"] and "--keyword" in by["fix"], by


@case("编排：build_plan 步骤顺序完整且透传关键参数")
def t_pipeline_plan():
    plan = build_plan("run_x", ["probe", "prefilter", "check", "diagnose", "fix", "writeback", "report"],
                      from_web=True, opts={"baseline": "b.json", "max_rounds": 2, "only_rules": "R1,R2"})
    names = [x["step"] for x in plan]
    assert names == ["probe", "prefilter", "check", "diagnose", "fix", "writeback", "report"], names
    pre = next(x for x in plan if x["step"] == "prefilter")
    assert "--from-web" in pre["args"] and pre["out"].endswith("prefilter.json"), pre
    fix = next(x for x in plan if x["step"] == "fix")
    assert "--from-web" in fix["args"] and "--only-rules" in fix["args"], fix
    wb = next(x for x in plan if x["step"] == "writeback")
    assert "--baseline" in wb["args"] and any(str(a).endswith("b.json") for a in wb["args"]), wb
    rep = next(x for x in plan if x["step"] == "report")
    assert "--md" in rep["args"], rep


@case("字符集嗅探：GBK 页面按字节头给出提示，UTF-8 与无法判定分别处理")
def t_sniff_charset():
    assert sniff_charset(b'<meta charset="gbk">', "text/html") == "gbk"
    assert sniff_charset(b"<html>...", "text/html; charset=GB2312") == "gbk"
    assert sniff_charset(b"<html>hello", "text/html; charset=utf-8") == "utf-8"
    assert sniff_charset(b"<html>hello", "text/html") == ""


@case("编排：相对 sources/baseline/config 路径被绝对化（子进程 cwd 不同也能用）")
def t_pipeline_paths_abs():
    plan = build_plan("run_y", ["prefilter", "fix", "writeback"], sources="sub/s.json", from_web=False,
                      opts={"baseline": "sub/b.json", "config": "sub/c.json"})
    by = {x["step"]: x["args"] for x in plan}
    assert os.path.isabs(by["prefilter"][by["prefilter"].index("--in") + 1]), by["prefilter"]
    assert os.path.isabs(by["fix"][by["fix"].index("--sources") + 1]), by["fix"]
    assert os.path.isabs(by["writeback"][by["writeback"].index("--baseline") + 1]), by["writeback"]
    assert os.path.isabs(by["prefilter"][by["prefilter"].index("--config") + 1]), by["prefilter"]


@case("编排：发现失效可选诊断与浏览器取证参数透传且路径绝对化")
def t_pipeline_browser_options():
    plan = build_plan("run_b", ["diagnose", "fix", "report"], sources="sub/s.json",
                      from_web=False,
                      opts={"include_discover_failed": True,
                            "browser_evidence": "sub/e.json"})
    by = {x["step"]: x["args"] for x in plan}
    diag, fix, rep = by["diagnose"], by["fix"], by["report"]
    assert "--include-discover-failed" in diag, diag
    assert os.path.isabs(diag[diag.index("--sources") + 1]), diag
    assert "--browser-evidence" in fix and os.path.isabs(fix[fix.index("--browser-evidence") + 1]), fix
    assert "--browser-evidence" in rep and os.path.isabs(rep[rep.index("--browser-evidence") + 1]), rep
    # 未开启时两个开关都不出现（默认口径不变）
    plan2 = build_plan("run_b", ["diagnose", "fix", "report"], sources="sub/s.json")
    by2 = {x["step"]: x["args"] for x in plan2}
    assert "--include-discover-failed" not in by2["diagnose"]
    assert "--browser-evidence" not in by2["fix"] and "--browser-evidence" not in by2["report"]


@case("诊断：本地化 EvaluatorException 按出错源码行判定亚型")
def t_diag_localized():
    c1 = classify_error("EvaluatorException: 返回的值无效 (<script-48>#1)",
                        '→ 1 │ var g = "book7".match(/z(\\d+)/)[1];')
    assert c1 == ("JS_ECMASCRIPT", "NULL_ACCESS"), c1
    c2 = classify_error("EvaluatorException: 返回的值无效 (<script-49>#1)",
                        '→ 1 │ var d = JSON.parse(\'{"a":1,}\');')
    assert c2 == ("JS_ECMASCRIPT", "JSON_SYNTAX"), c2
    c3 = classify_error("EvaluatorException: 语法错误 (<script-50>#1)",
                        "→ 1 │ var z = Math.floor(/100);")
    assert c3 == ("OTHER_EXCEPTION", "REGEX_DIV_TYPO"), c3
    c4 = classify_error("EvaluatorException: 其它异常", "→ 1 │ var x = 1;")
    assert c4 == ("OTHER_EXCEPTION", "GENERIC"), c4


@case("精修候选：按亚型分派 R1/R2/R3（错误码文案变化不阻断）")
def t_fix_candidates_localized():
    src = {"bookSourceUrl": "https://x.com", "searchUrl": "@js:var g = 'a'.match(/z/)[1];",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    c1 = build_candidates(src, {"error_code": "JS_ECMASCRIPT", "subtype": "NULL_ACCESS",
                                "error_detail": "返回的值无效",
                                "source_line": "var g = 'a'.match(/z/)[1];"})
    assert any(t.startswith("R1") for t, _ in c1), c1
    src2 = {"bookSourceUrl": "https://x.com", "searchUrl": "@js:var d = JSON.parse('{\"a\":1,}');"}
    c2 = build_candidates(src2, {"error_code": "JS_ECMASCRIPT", "subtype": "JSON_SYNTAX",
                                 "error_detail": "返回的值无效",
                                 "source_line": "var d = JSON.parse('{\"a\":1,}');"})
    assert any(t.startswith("R2") for t, _ in c2), c2
    src3 = {"bookSourceUrl": "https://x.com", "searchUrl": "@js:var z = Math.floor(/100);"}
    c3 = build_candidates(src3, {"error_code": "OTHER_EXCEPTION", "subtype": "REGEX_DIV_TYPO",
                                 "error_detail": "语法错误",
                                 "source_line": "var z = Math.floor(/100);"})
    assert any(t.startswith("R3") for t, _ in c3), c3


@case("批检续跑：从 JSONL 断点回放已完成的 bad/good/timed/missing")
def t_check_resume_replay():
    lines = [
        json.dumps({"batch_urls": ["https://a.com", "https://b.com"],
                    "bad": {"https://a.com": "搜索失效"}, "good": ["https://b.com"],
                    "timed_out": False, "missing": ["https://m.com"]}),
        "",
        json.dumps({"batch_urls": ["https://c.com"], "bad": {}, "good": [], "timed_out": True}),
    ]
    st = replay_ckpt(lines)
    assert st["bad"] == {"https://a.com": "搜索失效"} and st["good"] == ["https://b.com"], st
    assert st["timed"] == ["https://c.com"], st
    # 超时批次未取得结论，续跑时须允许退避重试，故不进入 done
    assert st["done"] == {"https://a.com", "https://b.com", "https://m.com"}, st
    rows = build_rows([{"url": "https://a.com", "class": "NEED_CHECK"},
                       {"url": "https://b.com", "class": "NEED_CHECK"}],
                      st["bad"], st["good"], st["timed"], {})
    assert rows[0]["status"] == "INVALID" and rows[1]["status"] == "VALID", rows


@case("批检续跑：从 JSONL 断点重建已完成的 bad/good/timed")
def t_check_resume_replay_legacy():
    st = replay_ckpt([])
    assert st == {"bad": {}, "good": [], "timed": [], "done": set()}, st


@case("回写：基线恢复同时还原 bookSourceComment（撤销校验写入的 // Error: 污染）")
def t_writeback_comment_restore():
    before = {"u": {"bookSourceUrl": "u", "bookSourceComment": "// Error: 搜索失效\n原注释",
                    "searchUrl": "s", "enabled": True, "respondTime": 999}}
    baseline = {"u": {"bookSourceUrl": "u", "bookSourceComment": "原注释",
                      "searchUrl": "s", "enabled": True, "respondTime": 10}}
    payload, written, restored = build_writeback_payload({}, before, baseline)
    assert restored == 1 and len(payload) == 1, (restored, payload)
    assert payload[0]["bookSourceComment"] == "原注释" and payload[0]["respondTime"] == 10
    assert written == []


@case("删除：deleteBookSources 载荷为 BookSource 对象数组")
def t_delete_payload():
    assert delete_payload(["https://a.com"]) == [{"bookSourceUrl": "https://a.com"}]
    assert delete_payload([]) == [] and delete_payload(None) == []


@case("别名门禁端到端：probe_url_ex 先判别名再补协议，不发起网络请求")
def t_alias_probe_end_to_end():
    p = probe_url_ex("标签型别名源")
    assert p["status"] == "SKIPPED_ALIAS_LABEL", p
    assert probe_bucket(p) == "alias", probe_bucket(p)
    p2 = probe_url_ex("http://127.0.0.1:9/x")
    assert p2["status"] == "SKIPPED_PRIVATE_ADDRESS", p2


@case("R4 宽松 exploreUrl 归一：严格化补丁可解析、诊断归发现阶段 rule 域")
def t_r4_explore_json_normalize():
    raw = "[{title:'玄幻',url:'https://a.com/list_{{page}}.html',style:{layout_flexGrow:1}},]"
    assert strict_explore_json(raw) == \
        '[{"title":"玄幻","url":"https://a.com/list_{{page}}.html","style":{"layout_flexGrow":1}}]'
    assert strict_explore_json('[{"title":"a","url":"/x"}]') is None
    src = {"bookSourceUrl": "https://a.com/", "exploreUrl": raw,
           "searchUrl": "/s?q={{key}}"}
    assert "exploreUrl" in apply_r4(src)
    cands = build_candidates(src, {"error_code": "EXPLORE_URL_JSON_SYNTAX",
                                   "subtype": "EXPLORE_JSON_INVALID", "blocked": False},
                             only_rules=["R4"])
    assert len(cands) == 1 and cands[0][0] == "R4_EXPLORE_JSON_NORMALIZE", cands
    json.loads(cands[0][1]["exploreUrl"])
    d = diagnose("︾开始解析正文页\n校验失败:Expected URL scheme 'http' or 'https' but was "
                 "'com.google.gson.JsonSyntaxException'\n")
    assert d["stage"] == "explore" and d["error_code"] == "EXPLORE_URL_JSON_SYNTAX", d
    assert d["subtype"] == "EXPLORE_JSON_INVALID" and d["fault_domain"] == "rule", d


@case("E1 扩展：仅发现失效的有效源可显式纳入诊断（默认关闭，保持 VALID 口径）")
def t_diagnose_discover_failed_optin():
    items = [
        {"url": "u1", "status": "INVALID"},
        {"url": "u2", "status": "VALID", "discover_only": True,
         "links": {"discover_failed": True, "search": True}},
        {"url": "u3", "status": "VALID", "links": {"discover_failed": False}},
    ]
    src = {"u2": {"bookSourceUrl": "u2",
                  "exploreUrl": "榜单::https://a.com/rank?page={{page}}",
                  "ruleSearch": {"bookList": "class.hit", "name": "a@text", "bookUrl": "a@href"}}}
    assert select_targets(items, src) == [("u1", None)]
    got = select_targets(items, src, include_discover_failed=True)
    assert got == [("u1", None), ("u2", "榜单::https://a.com/rank?page=1")], got
    cands = build_candidates(src["u2"], {"error_code": "", "stage": "explore", "blocked": False},
                             fix_explore=True, only_rules=["E1"])
    assert cands and cands[0][0] == "E1_EXPLORE_REUSE"
    assert build_candidates({"bookSourceUrl": "u2", "exploreUrl": "榜单::https://a.com/rank"},
                            {"error_code": "EMPTY_RESULT", "stage": "explore", "blocked": False},
                            fix_explore=True, only_rules=["E1"]) == []


@case("B1 浏览器取证：CSR 证据生成 webView 候选，非 CSR 不生成")
def t_b1_csr_webview():
    assert merge_url_option("https://a.com/s?q={{key}}", {"webView": True}) == \
        'https://a.com/s?q={{key}},{"webView":true}'
    assert merge_url_option('https://a.com/s?q={{key}},{"charset":"gbk"}', {"webView": True}) == \
        'https://a.com/s?q={{key}},{"charset":"gbk","webView":true}'
    assert merge_url_option("@js:return 'x'", {"webView": True}) == "@js:return 'x'"
    src = {"bookSourceUrl": "https://a.com/", "searchUrl": "https://a.com/s?q={{key}}"}
    ev = {"https://a.com/": {"render_kind": "csr", "target_kind": "search"}}
    cands = build_candidates(src, {"error_code": "EMPTY_RESULT", "stage": "search",
                                   "blocked": False}, only_rules=["B1"], browser_evidence=ev)
    assert len(cands) == 1 and cands[0][0] == "B1_CSR_WEBVIEW", cands
    assert '{"webView":true}' in cands[0][1]["searchUrl"]
    assert build_candidates(src, {"error_code": "EMPTY_RESULT", "stage": "search",
                                  "blocked": False}, only_rules=["B1"],
                            browser_evidence={"https://a.com/": {"render_kind": "ssr_or_static",
                                                                 "target_kind": "search"}}) == []
    assert evidence_map({"items": [{"bookSourceUrl": "u"}]}) == {"u": {"bookSourceUrl": "u"}}
    assert evidence_map({"by_url": {"u": {"a": 1}}}) == {"u": {"a": 1}}


@case("基线对账：运行期指标 respondTime 不当作漂移，规则字段变更仍可检出")
def t_baseline_diff_ignores_runtime_metric():
    base = [{"bookSourceUrl": "u", "respondTime": 10, "ruleExplore": {"bookList": "x"}}]
    cur = [{"bookSourceUrl": "u", "respondTime": 99, "ruleExplore": {"bookList": "x"}}]
    assert baseline_diff(base, cur) == {"missing": [], "extra": [], "diffs": {}}, baseline_diff(base, cur)
    cur[0]["ruleExplore"] = {"bookList": "y"}
    d = baseline_diff(base, cur)
    assert d["diffs"] == {"u": ["ruleExplore"]}, d
    assert baseline_diff(base, [])["missing"] == ["u"]


@case("第三观测点探测与目标构造：技能缺失优雅降级、按失败阶段选实测地址")
def t_browser_probe_contract():
    old = os.environ.get("CHROME_DEVTOOLS_SKILL_DIR")
    try:
        os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = "Z:/not-exist-chrome-devtools"
        caps = browser_probe.detect_capabilities()
        assert caps["available"] is False and caps["reasons"], caps
    finally:
        if old is None:
            os.environ.pop("CHROME_DEVTOOLS_SKILL_DIR", None)
        else:
            os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = old
    src = [{"bookSourceUrl": "https://a.com", "bookSourceName": "A",
            "searchUrl": "https://a.com/s?k={{key}}&p={{page}}",
            "exploreUrl": "榜单::/rank/{{page}}.html"}]
    rows = [{"url": "https://a.com", "diagnosis": {"stage": "search", "blocked": False}},
            {"url": "https://a.com", "diagnosis": {"stage": "explore", "blocked": False}},
            {"url": "https://a.com", "diagnosis": {"stage": "search", "blocked": True}}]
    targets = browser_probe.build_targets(src, rows, "斗罗")
    assert targets[0]["target_kind"] == "search" and "k=%E6%96%97%E7%BD%97" in targets[0]["kind_url"]
    assert targets[1]["target_kind"] == "explore" and targets[1]["kind_url"] == \
        "https://a.com/rank/1.html", targets[1]
    assert len(targets) == 2  # blocked 源跳过


@case("配置布尔：字符串 false/0/no/off 不误判为开启（防破坏性开关误开）")
def t_config_bool_strings():
    assert as_bool("false") is False and as_bool("0") is False
    assert as_bool("no") is False and as_bool("off") is False and as_bool("") is False
    assert as_bool("true") is True and as_bool(1) is True and as_bool(True) is True
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"delete_failed": "false", "verify_strict": "0",
                       "fix_dry_run": "no", "search_probe": "off"}, f)
        class A:
            config = None
        cfg = load_config(A(), config_path=path)
        assert all(cfg[k] is False for k in
                   ("delete_failed", "verify_strict", "fix_dry_run", "search_probe")), cfg
    finally:
        os.remove(path)


@case("失效口径：部分核心链路状态缺失判 UNJUDGED，不误判失效")
def t_unjudged_partial_core():
    v = judge_source_status({"search": True, "detail": None, "toc": None, "content": None})
    assert v["status"] == "UNJUDGED" and v["failed_links"] == [], v
    v2 = judge_source_status({"search": False, "detail": None, "toc": None, "content": None})
    assert v2["status"] == "INVALID" and v2["failed_links"] == ["search"], v2


@case("诊断分类：具体异常优先于源码行 hint，不被误判为 JS 亚型")
def t_diagnose_specific_exception_priority():
    assert classify_error("SelectorParseException: Could not parse query",
                          '→ 1 │ var d = JSON.parse(x);') == ("CSS_SELECTOR", "")
    assert classify_error("PathNotFoundException: no such path",
                          '→ 1 │ var g = "a".match(/z/)[1];') == ("JSONPATH", "")
    # hint 仍在本地化文案无法区分时生效
    assert classify_error("EvaluatorException: 返回的值无效",
                          "→ 1 │ var d = JSON.parse(x);") == ("JS_ECMASCRIPT", "JSON_SYNTAX")


@case("静态校验：除法表达式不误吞括号，正则误用仍检出")
def t_lint_div_typo_with_division():
    src = {"bookSourceUrl": "u", "bookSourceName": "n",
           "searchUrl": "@js:java.put('cid',Math.floor(/1000)+1);var x = a / b;",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, _ = lint_source(src)
    types = _types(errs)
    assert "JS_REGEX_DIV_TYPO" in types and "JS_BRACKET" not in types, errs


@case("预筛去重：lastUpdateTime 混合数字与字符串不崩溃")
def t_prefilter_rank_mixed_last_update():
    a, b = _rank_update(1700000000000), _rank_update("2026-12-31")
    assert a > b and isinstance(a, tuple) and isinstance(b, tuple), (a, b)
    assert _rank_update(None) == _rank_update("")


@case("凭据红线：pipeline 日志与 plan.json 脱敏 --mcp-token，执行参数不变")
def t_pipeline_token_redacted():
    args = ["--mcp-token", "FAKE_DEMO_TOKEN_NOT_REAL", "--mcp-url", "http://localhost:1236/mcp"]
    safe = redact_args(args)
    assert "FAKE_DEMO_TOKEN_NOT_REAL" not in " ".join(safe), safe
    assert safe[safe.index("--mcp-token") + 1] == "<redacted>", safe
    assert args[1] == "FAKE_DEMO_TOKEN_NOT_REAL" and safe[-1] == args[-1]
    assert "FAKE_DEMO_TOKEN_NOT_REAL" in args  # 执行用原参数未被修改


@case("浏览器取证：回退 URL 同步校正 target_kind，长同名产物不碰撞")
def t_browser_probe_fallback_and_slug():
    src = [{"bookSourceUrl": "https://a.com", "bookSourceName": "A",
            "searchUrl": "@js:return 'x'",
            "exploreUrl": "榜单::https://a.com/rank?page={{page}}"}]
    rows = [{"url": "https://a.com", "diagnosis": {"stage": "search", "blocked": False}}]
    targets = browser_probe.build_targets(src, rows)
    assert len(targets) == 1 and targets[0]["target_kind"] == "explore", targets
    assert targets[0]["kind_url"] == "https://a.com/rank?page=1", targets
    s1 = browser_probe._slug_of("书" * 24 + "甲", "https://a.com/1")
    s2 = browser_probe._slug_of("书" * 24 + "乙", "https://a.com/2")
    assert s1 != s2 and browser_probe._slug_of("书" * 24 + "甲", "https://a.com/1") == s1, (s1, s2)


@case("浏览器候选派生：JSON/JSONP 优先、HTML 结构兜底，预验仅滤确定差")
def t_browser_candidates_derive_and_preflight():
    jsonp = 'cb({"code":0,"data":{"list":[{"bookName":"甲","bookUrl":"/b/1"}]}})'
    jc = browser_candidates.derive_candidates(jsonp)
    assert jc and jc[0]["bookList"] == "@json:$.data.list[*]", jc
    assert jc[0]["name"] == "@json:$.data.list[*].bookName", jc
    assert browser_candidates._json_payload("not-json") is None
    html = ('<div class="item"><a href="/book/1">甲</a></div>'
            '<div class="item"><a href="/book/2">乙</a></div>'
            '<ul class="list"><li><a href="/x/1">丙</a></li><li><a href="/x/2">丁</a></li></ul>')
    hc = browser_candidates.derive_candidates(html)
    assert hc and any(c["bookList"].startswith("@css:a[href*=") for c in hc), hc
    assert any(c["bookList"].endswith("@a") for c in hc), hc
    pre = browser_candidates.preflight(html, hc)
    assert len(pre) == len(hc)
    bad = browser_candidates.preflight("<html></html>", [{"bookList": '@css:a[href*="/missing"]'}])
    assert bad[0][1]["keep"] is False and bad[0][1]["reason"] == "NO_HREF_PREFIX", bad
    assert [c for c, d in bad if d.get("keep") is not False] == []
    assert browser_candidates.derive_candidates("") == []


@case("B2 浏览器证据闭环：consume 纯本地派生候选，doctor_fix 仅产候选交真机裁决")
def t_b2_browser_evidence_loop():
    import tempfile
    import shutil
    tmp = tempfile.mkdtemp(prefix="bsd_b2_")
    try:
        html = ('<div class="item"><a href="/book/1">甲</a></div>'
                '<div class="item"><a href="/book/2">乙</a></div>')
        rec = {"name": "测试源", "bookSourceUrl": "https://a.com/", "stage": "search",
               "target_kind": "search", "kind_url": "https://a.com/s?k=x",
               "render_kind": "ssr_or_static",
               "probe": {"url": "https://a.com/s?k=x", "title": "搜索", "html": html,
                         "linkCount": 2, "bodyTextLen": 4, "raw": {"status": 200}}}
        with open(os.path.join(tmp, "test_12345678.json"), "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        # 无浏览器环境下 consume 仍须成功（纯本地、不探测、不启动服务）
        old = os.environ.get("CHROME_DEVTOOLS_SKILL_DIR")
        try:
            os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = "Z:/not-exist-chrome-devtools"
            out = browser_probe.consume(tmp)
        finally:
            if old is None:
                os.environ.pop("CHROME_DEVTOOLS_SKILL_DIR", None)
            else:
                os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = old
        item = out["by_url"]["https://a.com/"]
        assert item["candidates"] and "preflight" in item, item
        src = {"bookSourceUrl": "https://a.com/", "searchUrl": "https://a.com/s?k={{key}}"}
        cands = build_candidates(src, {"error_code": "EMPTY_RESULT", "stage": "search",
                                       "blocked": False}, only_rules=["B2"],
                                 browser_evidence=out)
        assert cands and cands[0][0] == "B2_SEARCH_RULE_1", cands
        assert "ruleSearch" in cands[0][1], cands
        # 与基线相同 / blocked / 阶段或目标不匹配 / blocked_or_empty 均不生成
        base_with = dict(src, ruleSearch=cands[0][1]["ruleSearch"])
        assert browser_rule_candidates({"render_kind": "ssr_or_static", "target_kind": "search",
                                        "candidates": [cands[0][1]["ruleSearch"]]},
                                       "search", base_with) == [], "与基线相同不应重复生成"
        assert build_candidates(src, {"error_code": "SITE_BLOCK", "stage": "search",
                                      "blocked": True}, only_rules=["B2"], browser_evidence=out) == [], \
            "blocked 命中不得生成候选"
        assert build_candidates(src, {"error_code": "EMPTY_RESULT", "stage": "explore",
                                      "blocked": False}, only_rules=["B2"], browser_evidence=out) == [], \
            "证据目标与诊断阶段不匹配不得生成"
        assert browser_rule_candidates({"render_kind": "blocked_or_empty",
                                        "target_kind": "search", "candidates": item["candidates"]},
                                       "search", src) == [], "blocked_or_empty 不得派生规则"
        # 发现阶段证据只写 ruleExplore
        item_e = dict(item, target_kind="explore")
        ecands = browser_rule_candidates(item_e, "explore", src)
        assert ecands and "ruleExplore" in ecands[0][1], ecands
        # 限流不超过 3
        many = {"render_kind": "ssr_or_static", "target_kind": "search",
                "candidates": [{"bookList": "@css:a[href*='/p%d']" % i} for i in range(8)]}
        assert len(browser_rule_candidates(many, "search", src)) == browser_candidates.B2_MAX_CANDIDATES
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@case("审计回归：B2 合规门、发现阶段复验、JSON 候选接线与预验对齐")
def t_b2_audit_regressions():
    import tempfile
    import shutil
    # 强拦截标记命中，弱词（会员角标/登录入口）不误杀
    assert content_is_blocked("Just a moment...") and content_is_blocked("请完成验证码")
    assert not content_is_blocked('<div class="tag">会员专享</div><a href="/b/1">书</a>')
    # B2 发现阶段候选必须按「标题::入口」复验 explore_ok
    assert needs_explore_verify("B2_EXPLORE_RULE_1") is True
    assert needs_explore_verify("B2_SEARCH_RULE_1") is False
    assert needs_explore_verify("E1_EXPLORE_REUSE") is True
    # 基线含额外字段时，三键子集相同不产生冗余候选
    src = {"bookSourceUrl": "https://a.com/",
           "ruleSearch": {"bookList": "@css:a", "name": "a@text", "bookUrl": "a@href",
                          "searchUrl": "@js:x"}}
    ev = {"render_kind": "ssr_or_static", "target_kind": "search",
          "candidates": [{"bookList": "@css:a", "name": "a@text", "bookUrl": "a@href"}]}
    assert browser_rule_candidates(ev, "search", src) == []
    # raw.sample 的 JSONP 候选被消费；preflight 与 candidates 一一对应且限流
    tmp = tempfile.mkdtemp(prefix="bsd_audit_")
    try:
        html = ('<ul class="books"><li><a href="/b/1">甲</a></li>'
                '<li><a href="/b/2">乙</a></li><li><a href="/b/3">丙</a></li></ul>')
        recs = [
            {"bookSourceUrl": "https://json.com/", "render_kind": "ssr_or_static",
             "probe": {"html": html, "raw": {"status": 200,
                       "sample": 'cb({"data":{"list":[{"bookName":"甲","bookUrl":"/b/1"}]}})'}}},
            {"bookSourceUrl": "https://waf.com/", "render_kind": "blocked_or_empty",
             "probe": {"html": html, "raw": {"status": 403, "sample": "Just a moment"}}},
            {"bookSourceUrl": "https://challenge.com/", "render_kind": "ssr_or_static",
             "probe": {"html": html, "raw": {"status": 200, "sample": "请完成验证码"}}},
        ]
        for i, r in enumerate(recs):
            with open(os.path.join(tmp, "r%d.json" % i), "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False)
        out = browser_probe.consume(tmp)
        by = out["by_url"]
        jc = by["https://json.com/"]
        assert any(c["bookList"].startswith("@json:") for c in jc["candidates"]), jc
        assert len(jc["candidates"]) == len(jc["preflight"]) <= browser_candidates.B2_MAX_CANDIDATES
        assert by["https://waf.com/"]["candidates"] == [] and by["https://waf.com/"]["compliance_blocked"]
        assert by["https://challenge.com/"]["candidates"] == [] \
            and by["https://challenge.com/"]["compliance_blocked"]
        # 取证目录缺失：优雅降级，不抛 FileNotFoundError
        empty = browser_probe.consume(os.path.join(tmp, "not-exists"))
        assert empty["items"] == []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@case("二轮审计回归：相对路径选择器、空渲染结论、基线子规则保留与常量单一事实源")
def t_b2_second_round_regressions():
    from doctor_fix import B2_MAX_CANDIDATES as FIX_B2_LIMIT
    # 常量单一事实源：doctor_fix 与 browser_candidates 一致
    assert FIX_B2_LIMIT == B2_MAX_CANDIDATES == 3
    # ./ 与 ../ 相对路径不把 "." / ".." 写入 CSS 前缀
    assert _href_selector("./book/12.html") == "/book/"
    assert _href_selector("../book/12.html") == "/book/"
    rel_cands = browser_candidates.derive_html_candidates(
        '<a href="./book/1.html">甲</a><a href="./book/2.html">乙</a>')
    assert any(c["bookList"] == '@css:a[href*="/book/"]' for c in rel_cands), rel_cands
    # render_kind 缺失（None）或 compliance_blocked 均不得派生候选
    good = [{"bookList": "@css:a[href*='/b/']", "name": "a@text", "bookUrl": "a@href"}]
    assert browser_rule_candidates({"target_kind": "search", "candidates": good},
                                   "search", {}) == []
    assert browser_rule_candidates({"render_kind": "ssr_or_static", "target_kind": "search",
                                    "compliance_blocked": True, "candidates": good},
                                   "search", {}) == []
    # B2 补丁保留基线 ruleSearch 的额外子规则字段，不整体覆盖
    base = {"bookSourceUrl": "https://a.com/",
            "ruleSearch": {"bookList": "old", "name": "a@text", "bookUrl": "a@href",
                           "author": "a.author@text", "kind": "a.kind@text"}}
    patched = browser_rule_candidates(
        {"render_kind": "ssr_or_static", "target_kind": "search", "candidates": good},
        "search", base)
    assert patched and patched[0][1]["ruleSearch"]["author"] == "a.author@text"
    assert patched[0][1]["ruleSearch"]["kind"] == "a.kind@text"
    assert patched[0][1]["ruleSearch"]["bookList"] == good[0]["bookList"]


@case("MCP SSE：响应后追加通知事件时按 id 匹配，不丢结果")
def t_sse_response_by_id():
    sse = ('data: {"jsonrpc":"2.0","id":7,"result":{"content":[{"type":"text","text":"OK"}]}}\n\n'
           'data: {"jsonrpc":"2.0","method":"notifications/message","params":{}}\n\n')
    got = select_sse_response(sse, 7)
    assert got["result"]["content"][0]["text"] == "OK", got
    assert select_sse_response("data: not-json\n\n", 7) == {}
    assert select_sse_response("", 7) == {}


@case("脚本通道：自动发现并消费桥接配置，文件不存在时静默跳过")
def t_bridge_config_autodiscovery():
    import doctor_common
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"legado": {
                "url": "http://127.0.0.1:1236/mcp",
                "headers": {"Authorization": "Bearer <REDACTED>"}}}}, f)
        old = doctor_common.BRIDGE_CONFIG_CANDIDATES
        try:
            class A:
                config = None
            doctor_common.BRIDGE_CONFIG_CANDIDATES = (path,)
            cfg = load_config(A())
            assert cfg["mcp_config"] == path, cfg
            assert cfg["mcp_url"] == "http://127.0.0.1:1236/mcp", cfg
            assert cfg["mcp_token"] == "Bearer <REDACTED>", cfg
            assert cfg["web_url"] == "http://127.0.0.1:1122", cfg
            doctor_common.BRIDGE_CONFIG_CANDIDATES = (path + ".missing",)
            cfg2 = load_config(A())
            assert cfg2["mcp_config"] == "" and cfg2["mcp_url"] == "" and cfg2["mcp_token"] == "", cfg2
        finally:
            doctor_common.BRIDGE_CONFIG_CANDIDATES = old
    finally:
        os.remove(path)


@case("脚本通道：显式 LEGADO_MCP_CONFIG 优先于桥接配置自动发现")
def t_bridge_config_explicit_override():
    import doctor_common
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".json")
    old_env = os.environ.get("LEGADO_MCP_CONFIG")
    old_cands = doctor_common.BRIDGE_CONFIG_CANDIDATES
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"legado": {
                "url": "http://example.invalid/mcp",
                "headers": {"Authorization": "Bearer explicit"}}}}, f)
        os.environ["LEGADO_MCP_CONFIG"] = path
        doctor_common.BRIDGE_CONFIG_CANDIDATES = (path + ".missing",)

        class A:
            config = None
        cfg = load_config(A())
        assert cfg["mcp_url"] == "http://example.invalid/mcp" and cfg["mcp_token"] == "Bearer explicit", cfg
    finally:
        doctor_common.BRIDGE_CONFIG_CANDIDATES = old_cands
        if old_env is None:
            os.environ.pop("LEGADO_MCP_CONFIG", None)
        else:
            os.environ["LEGADO_MCP_CONFIG"] = old_env
        os.remove(path)


@case("连接契约：连接器优先→脚本退化→桥接配置自动消费→缺失索要")
def t_channel_priority_contract():
    import doctor_common
    skill_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "SKILL.md")
    skill = open(skill_path, encoding="utf-8").read()
    assert "通道 A（首选）：WorkBuddy 连接器" in skill
    assert "通道 B（退化）：本地 `doctor_*.py` 脚本直连" in skill
    assert "group must be equal to allowed values" in skill
    assert "doctor_common.BRIDGE_CONFIG_CANDIDATES" in skill  # 单一事实源在代码，定义文本不硬编码路径
    assert "向用户索要 MCP 地址与 Bearer Token" in skill
    assert any("dynamic-mcp.json" in str(p) for p in doctor_common.BRIDGE_CONFIG_CANDIDATES)


@case("通道分流：轻量→A、大结果→B、截断→B、未知→B（唯一权威分派）")
def t_channel_call_mode_dispatch():
    assert channel_call_mode("probe") == "A"
    assert channel_call_mode("availability_check") == "A"
    assert channel_call_mode("light_query") == "A"
    assert channel_call_mode("bulk_check") == "B"
    assert channel_call_mode("debug_trace") == "B"
    assert channel_call_mode("bulk_matrix") == "B"
    assert channel_call_mode("web_bulk_read") == "B"
    assert channel_call_mode("state_writeback") == "B"
    # 通道 A 截断/不稳定：强制切通道 B，即使类别本身是轻量
    assert channel_call_mode("light_query", truncated=True) == "B"
    assert channel_call_mode("probe", truncated=True) == "B"
    # 未知类别保守走脚本通道
    assert channel_call_mode("mystery_kind") == "B"
    assert channel_call_mode("") == "B"


@case("分流契约：SKILL.md 声明按调用规模分流矩阵与截断切换条款")
def t_channel_split_contract():
    skill_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "SKILL.md")
    skill = open(skill_path, encoding="utf-8").read()
    assert "### 2.4 按调用规模分流（通道 A/B 选择矩阵）" in skill
    assert "`bulk_check`（批检全量回执）" in skill and "`bulk_matrix`（逐源精确覆盖矩阵）" in skill
    assert "返回体截断/响应不稳定" in skill
    assert "channel_call_mode(kind, truncated=True)" in skill
    assert "不得把被截断的通道 A 结果当作完整判定输入" in skill


@case("URL 门控：诊断目标跳过 DEAD_SITE（URL 不可达不验证不精修）")
def t_select_targets_skips_dead_site():
    items = [{"url": "u1", "status": "INVALID", "prefilter_class": "DEAD_SITE"},
             {"url": "u2", "status": "INVALID", "prefilter_class": "NEED_CHECK"},
             {"url": "u3", "status": "UNJUDGED"}, {"url": "u4", "status": "VALID"}]
    assert select_targets(items) == [("u2", None)]


@case("诊断：四链路走通且正文解析完成 → error_code=OK、故障域 none")
def t_diagnose_ok_code():
    txt = ("︾开始解析搜索页\n︾开始解析详情页\n︾开始解析目录页\n︾开始解析正文页\n正文页解析完成\n"
           "◇书籍总数:3\n◇目录总数:12")
    d = diagnose(txt)
    assert d["debug_ok"] is True and d["error_code"] == "OK", d
    assert d["fault_domain"] == "none" and d["retryable"] is False, d
    assert fault_domain("OK") == ("none", False)


@case("本地 HTTP：url 选项拆分、模板展开、编码解码、请求头合并")
def t_local_http_helpers():
    from doctor_local_http import split_url_option, expand_template, decode_body, merge_headers
    base, opt = split_url_option('https://a.com/s?q={{key}},{"charset":"gbk","method":"POST"}')
    assert base == "https://a.com/s?q={{key}}" and opt["charset"] == "gbk" and opt["method"] == "POST"
    assert split_url_option("https://a.com/s")[1] == {}
    assert split_url_option("@js:return 'x'") == ("@js:return 'x'", {})
    assert expand_template("https://a.com/s?q={{key}}&p={{page}}", "测 试", 2) == \
        "https://a.com/s?q=%E6%B5%8B%20%E8%AF%95&p=2"
    text, cs = decode_body("中文".encode("gb18030"), "gbk")
    assert text == "中文" and cs == "gb18030"
    h = merge_headers({"Referer": "https://r.com"}, None, ua="UA", cookie="a=1")
    assert h["Referer"] == "https://r.com" and h["User-Agent"] == "UA" and h["Cookie"] == "a=1"


@case("本地规则引擎：CSS/JSONPath/组合/替换/索引/属性")
def t_local_engine_rules():
    from doctor_local_engine import RuleEngine, parse_html, css_select, node_text, jsonpath_values
    html = ('<ul class="list"><li><a class="t" href="/b/1">书一</a></li>'
            '<li><a class="t" href="/b/2">书二</a></li></ul>')
    root = parse_html(html)
    assert len(css_select(root, ".list li")) == 2
    assert [node_text(n) for n in css_select(root, ".list > li a.t")] == ["书一", "书二"]
    eng = RuleEngine()
    ctx = {"html": html, "json": None, "url": "https://a.com", "key": "k", "page": 1}
    assert eng.eval_str(".list li a.t@text[0]", ctx) == "书一"
    assert eng.eval_str(".list li a.t@href", ctx).splitlines() == ["/b/1", "/b/2"]
    assert eng.eval_str(".list li a.t@text##书##卷", ctx).splitlines() == ["卷一", "卷二"]
    obj = {"data": {"list": [{"n": "A"}, {"n": "B"}]}}
    assert jsonpath_values(obj, "$.data.list[*].n") == ["A", "B"]
    ctxj = {"html": "", "json": obj, "root": None, "url": "https://a.com", "key": "k", "page": 1}
    assert eng.eval_list("$.data.list[*].n", ctxj) == ["A", "B"]
    assert eng.eval_str(".none || .list li a.t@text[0]", ctx) == "书一"


@case("本地 JS 沙箱：java shim 与模板求值（无 Node 时优雅跳过）")
def t_local_js_shim():
    from doctor_local_js import JsRunner
    r = JsRunner()
    if not r.available:
        return
    out = r.run("java.put('k', 'v'); return java.md5Encode('abc') + '|' + java.get('k');", {})
    assert out["ok"] and out["result"].startswith("900150983cd24fb0d6963f7d28e17f72|v"), out
    bad = r.run("return java.ajax('https://x.com');", {})
    assert bad["ok"] is False and "JAVA_NET_API_UNSUPPORTED" in bad["error"], bad
    assert r.eval_template("https://a.com/{{page}}/{{key}}", {"page": 3, "key": "kw"}) == \
        "https://a.com/3/kw"


@case("能力门控：webview/登录/网络 java API/xpath/多级规则/无 Node 的 JS → 需手机端")
def t_local_capability_levels():
    from doctor_backend import (local_capability, CAP_LOCAL_OK, CAP_LOCAL_JS_OK,
                                CAP_NEEDS_APP, CAP_NEEDS_WEBVIEW)
    base = {"bookSourceUrl": "https://a.com", "searchUrl": "https://a.com/s?q={{key}}",
            "ruleSearch": {"bookList": ".list li", "name": "a@text", "bookUrl": "a@href"},
            "ruleBookInfo": {"name": "h1"}, "ruleToc": {"chapterList": ".ch a"},
            "ruleContent": {"content": "#c"}}
    assert local_capability(base, True)["cap"] == CAP_LOCAL_OK
    assert local_capability(dict(base, searchUrl='https://a.com/s?q={{key}},{"webView":true}'),
                            True)["cap"] == CAP_NEEDS_WEBVIEW
    assert local_capability(dict(base, loginUrl="https://a.com/login"), True)["cap"] == CAP_NEEDS_APP
    assert local_capability(dict(base, searchUrl="@js:return java.ajax('https://a.com');"),
                            True)["cap"] == CAP_NEEDS_APP
    assert local_capability(dict(base, ruleContent={"content": "@xpath://div"}),
                            True)["cap"] == CAP_NEEDS_APP
    assert local_capability(dict(base, ruleSearch={"bookList": [".a", ".b"]}),
                            True)["cap"] == CAP_NEEDS_APP
    js_src = dict(base, searchUrl="@js:return 'https://a.com/s?q=' + key;")
    assert local_capability(js_src, True)["cap"] == CAP_LOCAL_JS_OK
    assert local_capability(js_src, False)["cap"] == CAP_NEEDS_APP


@case("本地四链路：离线假会话走通 search→detail→toc→content，失败定位阶段")
def t_local_backend_flow():
    import urllib.parse
    from doctor_backend import LocalBackend
    pages = {
        "https://a.com/s?q=%E6%B5%8B%E8%AF%95":
            '<ul class="list"><li><a class="t" href="/b/1">书一</a></li>'
            '<li><a class="t" href="/b/2">书二</a></li></ul>',
        "https://a.com/b/1": '<h1>书一</h1><a class="toc" href="/toc/1">目录</a>',
        "https://a.com/toc/1": '<div class="ch"><a href="/c/1">第一章</a><a href="/c/2">第二章</a></div>',
        "https://a.com/c/1": '<div id="content">正文内容</div>',
    }

    class FakeFetcher:
        def fetch(self, url, **kw):
            u = str(url).split(",")[0]
            if u in pages:
                return {"ok": True, "code": 200, "status": "HTTP_200", "text": pages[u],
                        "final_url": u, "kind": "ok", "error": ""}
            return {"ok": False, "code": 404, "status": "HTTP_404", "text": "", "final_url": u,
                    "kind": "http_error", "error": "HTTP 404"}

        def fetch_absolute(self, base, href):
            return urllib.parse.urljoin(base or "", str(href or "").strip())

    src = {"bookSourceUrl": "https://a.com", "searchUrl": "https://a.com/s?q={{key}}",
           "ruleSearch": {"bookList": "class.list li", "name": "a.t@text", "bookUrl": "a.t@href"},
           "ruleBookInfo": {"name": "h1@text", "tocUrl": "a.toc@href"},
           "ruleToc": {"chapterList": ".ch a", "chapterName": "text", "chapterUrl": "href"},
           "ruleContent": {"content": "#content@text"}}
    lb = LocalBackend(fetcher=FakeFetcher())
    ok = lb.check(src, keyword="测试")
    assert ok["debug_ok"] is True and ok["links"]["search"] and ok["links"]["content"], ok
    assert ok["book_count"] == 2 and ok["chapter_count"] == 2, ok
    bad = lb.check(dict(src, searchUrl="https://a.com/nope?q={{key}}"), keyword="测试")
    assert bad["debug_ok"] is False and bad["links"]["search"] is False, bad
    assert bad["stage"] == "search", bad
    d = lb.debug(src, keyword="测试")
    assert d["debug_ok"] is True and d["error_code"] == "OK" and d["fault_domain"] == "none", d


@case("路由与审计：auto 本地优先/能力不足回退、缺口台账、一致率安全阀")
def t_backend_router_and_consistency():
    from doctor_backend import BackendRouter, consistency_report, apply_consistency
    rt = BackendRouter(mode="auto", local=object(), mcp=object(), js_available=True)
    r1 = rt.route({"bookSourceUrl": "u1", "searchUrl": "https://a.com/s?q={{key}}",
                   "ruleSearch": {"bookList": ".a"}, "ruleToc": {"chapterList": ".b"},
                   "ruleContent": {"content": ".c"}})
    r2 = rt.route({"bookSourceUrl": "u2", "loginUrl": "https://a.com/login",
                   "searchUrl": "https://a.com/s?q={{key}}"})
    assert r1["chosen"] == "local" and r2["chosen"] == "mcp", (r1, r2)
    au = rt.audit()
    assert au["fallback_plan"]["fallback_count"] == 1 and au["local_gaps"]["gap_count"] == 1, au
    assert au["local_capabilities"]["dist"].get("LOCAL_OK") == 1
    rep = consistency_report([
        {"url": "u1",
         "local": {"links": {"search": True, "detail": True, "toc": True, "content": True}},
         "mcp": {"links": {"search": True, "detail": True, "toc": True, "content": False}}}])
    assert rep["rate"] == 0.0 and rep["safe_mode"] is True, rep
    apply_consistency(rt, rep)
    assert rt.safe_mode is True and rt.route({"bookSourceUrl": "u3"})["chosen"] == "mcp"
    rt2 = BackendRouter(mode="mcp", local=object(), mcp=object(), js_available=True)
    assert rt2.route({"bookSourceUrl": "u4"})["chosen"] == "mcp"


@case("编排：--backend/--audit-dir/--golden 透传到 check/diagnose，不广播到其它步骤")
def t_pipeline_backend_passthrough():
    plan = build_plan("run_bk", ["prefilter", "check", "diagnose", "fix"],
                      sources="s.json", from_web=False,
                      opts={"backend": "local", "audit_dir": "out/audit", "golden": "g.json",
                            "workers": 4})
    by = {x["step"]: x["args"] for x in plan}
    assert "--backend" in by["check"] and by["check"][by["check"].index("--backend") + 1] == "local"
    assert "--audit-dir" in by["check"] and "--audit-dir" in by["diagnose"]
    assert "--golden" in by["diagnose"] and "--golden" not in by["check"]
    assert "--sources" in by["check"] and "--sources" in by["diagnose"]
    assert "--workers" in by["check"]
    for st in ("prefilter", "fix"):
        assert "--backend" not in by[st] and "--golden" not in by[st], (st, by[st])
    assert os.path.isabs(by["check"][by["check"].index("--audit-dir") + 1])


@case("校验合批：本地逐源结论优先合入 build_rows，未支持源保持未判定")
def t_check_local_rows():
    items = [{"url": "u1", "class": "NEED_CHECK"}, {"url": "u2", "class": "NEED_CHECK"},
             {"url": "u3", "class": "NEED_CHECK"}]
    local = {"u1": {"links": {"search": True, "detail": True, "toc": True, "content": True,
                              "rules": True, "discover_failed": False, "site": True}, "reason": ""},
             "u3": {"links": None, "reason": "NEEDS_APP: 需登录"}}
    rows = build_rows(items, {}, [], [], {}, local_rows=local)
    by = {r["url"]: r for r in rows}
    assert by["u1"]["status"] == "VALID" and by["u1"].get("backend") == "local", by["u1"]
    assert by["u3"]["status"] == "UNJUDGED", by["u3"]
    assert by["u2"]["status"] == "UNJUDGED", by["u2"]


@case("附属脚本：命中提取（含失败等价词）/本地导出/失败归因/能力画像")
def t_ops_scripts():
    from ops_extract_hits import extract
    from ops_export_local import build_export
    from ops_analyze_fix_fail import analyze
    from ops_capability_profile import profile
    hits, idx = extract([
        {"bookSourceUrl": "u1", "bookSourceName": "A", "bookSourceGroup": "搜索失效"},
        {"bookSourceUrl": "u2", "bookSourceName": "B", "bookSourceComment": "发现目录失败"},
        {"bookSourceUrl": "u3", "bookSourceName": "C", "bookSourceGroup": "正常分组"}])
    assert [h["bookSourceUrl"] for h in hits] == ["u1", "u2"], hits
    assert "发现目录失败" in idx[1]["matched"], idx[1]
    base = [{"bookSourceUrl": "u1", "bookSourceName": "A", "bookSourceType": 0,
             "searchUrl": "old", "ruleSearch": {"bookList": "x"}},
            {"bookSourceUrl": "u2", "bookSourceName": "B", "bookSourceType": 0, "searchUrl": "old2"}]
    res = build_export(base, {"u1": {"rule": "S1", "patches": {"searchUrl": "new"},
                                     "verify": {"book_count": 2, "chapter_count": 5}}},
                       hit_urls={"u1"})
    assert res["fixed_list"][0]["searchUrl"] == "new" and res["full_list"][0]["searchUrl"] == "new"
    assert len(res["hit_list"]) == 1 and res["hit_list"][0]["searchUrl"] == "new"
    assert res["manifest"][0]["patches"][0]["old"] == "old"
    rep = analyze([
        {"url": "u1", "diagnosis": {"stage": "search", "error_code": "EMPTY_RESULT"}},
        {"url": "u2", "diagnosis": {"stage": "content", "error_code": "OK", "debug_ok": True}}],
        {"fixed": {}, "failed": [{"url": "u1", "reason": "VERIFY_FAILED"},
                                 {"url": "u2", "reason": "NO_PATCH:EMPTY_RESULT"}],
         "attempts": [{"url": "u1", "rule": "S1", "error_code": "CHANNEL_BUSY"}]})
    assert rep["channel_busy"]["all_attempts_busy_sources"] == 1, rep
    assert rep["debug_ok_false_negative"]["failed_with_debug_ok"] == 1, rep
    prof = profile(base + [{"bookSourceUrl": "u3", "searchUrl": "@js:return java.ajax('x');"}], True)
    assert prof["total"] == 3 and prof["dist"].get("LOCAL_OK") == 2 and prof["dist"].get("NEEDS_APP") == 1, prof


@case("本地引擎回归：@attr 纯属性取值、索引先于属性、标量列表项与相对 searchUrl 补全")
def t_local_engine_attr_and_relative():
    import urllib.parse
    from doctor_local_engine import RuleEngine, parse_html, css_select
    from doctor_backend import LocalBackend
    html = '<div class="chs"><a href="/c/1">第一章</a><a href="/c/2">第二章</a></div>'
    eng = RuleEngine()
    node = css_select(parse_html(html), ".chs a")[0]
    ctx = {"html": "", "json": None, "root": node, "url": "https://a.com/toc",
           "key": "k", "page": 1}
    assert eng.eval_str("@href", ctx) == "/c/1", eng.eval_str("@href", ctx)
    assert eng.eval_str("@text", ctx) == "第一章"
    ctx2 = {"html": html, "json": None, "url": "https://a.com", "key": "k", "page": 1}
    assert eng.eval_str(".chs a@href[1]", ctx2) == "/c/2"
    assert eng.eval_str(".chs a@href", ctx2).splitlines() == ["/c/1", "/c/2"]

    class FakeFetcher:
        def fetch(self, url, **kw):
            return {"ok": True, "code": 200, "status": "HTTP_200",
                    "text": '{"data":{"list":["条目一","条目二"]}}', "final_url": url,
                    "kind": "ok", "error": ""}

        def fetch_absolute(self, base, href):
            return urllib.parse.urljoin(base or "", str(href or "").strip())

    src = {"bookSourceUrl": "https://a.com", "searchUrl": "/s?q={{key}}",
           "ruleSearch": {"bookList": "$.data.list[*]", "name": "$", "bookUrl": "url"},
           "ruleBookInfo": {"name": "h1"}, "ruleToc": {"chapterList": ".ch a"},
           "ruleContent": {"content": "#c"}}
    r = LocalBackend(fetcher=FakeFetcher()).check(src, keyword="k")
    assert r["book_count"] == 2 and r["links"]["search"] is True, r
    assert r["debug_ok"] is False and r["stage"] in ("search", "detail"), r


def main():
    ap = argparse.ArgumentParser(description="legado-source-doctor 回归自检")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    passed, failed = 0, []
    for name, fn in CASES:
        try:
            fn()
            passed += 1
            print("  PASS  %s" % name, flush=True)
        except AssertionError as e:
            failed.append({"name": name, "error": str(e)[:200]})
            print("  FAIL  %s :: %s" % (name, str(e)[:160]), flush=True)
        except Exception as e:
            failed.append({"name": name, "error": "%s: %s" % (type(e).__name__, str(e)[:160])})
            print("  ERROR %s :: %s" % (name, str(e)[:160]), flush=True)
    print("SELFTEST: %d/%d PASS" % (passed, len(CASES)), flush=True)
    if args.json:
        out = {"passed": passed, "total": len(CASES), "failed": failed}
        print(json.dumps(out, ensure_ascii=False, indent=1))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
