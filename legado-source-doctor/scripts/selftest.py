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
from doctor_common import (build_payload, copy_path, delete_payload, detect_waf,  # noqa: E402
                           host_of_url, is_blocked_host, judge_source_status, probe_services,
                           probe_url, set_path, sniff_charset, state_diff)
from doctor_lint import lint_source  # noqa: E402
from doctor_check import build_rows, links_from_reason, parse_summary, replay_ckpt  # noqa: E402
from doctor_diagnose import classify_error, diagnose  # noqa: E402
from doctor_fix import (apply_r1, apply_r2, apply_r3, apply_s1, build_candidates,  # noqa: E402
                        materialize, verify_ok)
from doctor_prefilter import classify as prefilter_classify, host_key  # noqa: E402
from doctor_report import build_report  # noqa: E402
from doctor_writeback import build_writeback_payload  # noqa: E402
from doctor_pipeline import build_plan  # noqa: E402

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


@case("预筛分类：挑战页不判死；404/连接失败判 DEAD_SITE")
def t_prefilter_classify():
    assert prefilter_classify({"lint_errors": []}, {"status": "HTTP_200", "code": 200,
                                                   "waf_marker": None})[0] == "NEED_CHECK"
    assert prefilter_classify({"lint_errors": []}, {"status": "HTTP_404", "code": 404})[0] == "DEAD_SITE"
    assert prefilter_classify({"lint_errors": []}, {"status": "CONN_FAIL_Timeout", "code": None})[0] == "DEAD_SITE"
    assert prefilter_classify({"lint_errors": []}, {"status": "SKIPPED_PRIVATE_ADDRESS",
                                                   "code": None})[0] == "SKIPPED_PRIVATE"
    assert prefilter_classify({"lint_errors": ["E"]}, {"status": "HTTP_200", "code": 200})[0] == "STRUCT_INVALID"


@case("报告：UNJUDGED 与其它分桶数量守恒")
def t_report_conservation():
    items = [{"url": "u1", "status": "VALID"},
             {"url": "u2", "status": "INVALID", "prefilter_class": "NEED_CHECK"},
             {"url": "u3", "status": "INVALID", "prefilter_class": "DEAD_SITE"},
             {"url": "u4", "status": "UNJUDGED"},
             {"url": "u5", "status": "SKIPPED"}]
    diag = [{"url": "u2", "diagnosis": {"stage": "search", "error_code": "JS_ECMASCRIPT",
                                        "subtype": "JSON_SYNTAX", "error_detail": "x"}}]
    rep = build_report(items, diag, {})
    assert rep["conservation"]["balanced"] is True, rep["conservation"]
    assert rep["unjudged_total"] == 1 and rep["unfixed_invalid"] == 1 and rep["dead_site"] == 1
    assert rep["diagnosis_subtype_dist"].get("JSON_SYNTAX") == 1, rep["diagnosis_subtype_dist"]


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
                  "--keyword", "--batch-size"},
        "diagnose": {"--in", "--out", "--config", "--mcp-url", "--mcp-token", "--keyword", "--limit"},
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
    assert st["done"] == {"https://a.com", "https://b.com", "https://c.com", "https://m.com"}, st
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
