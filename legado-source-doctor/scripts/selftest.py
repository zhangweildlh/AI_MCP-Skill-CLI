# -*- coding: utf-8 -*-
"""正式回归自检：纯函数级校验，不触网、不依赖设备。

覆盖：失效口径判定、保态写回与点分路径、第五链路静态校验、各精修补丁生成、
批检结果解析、失败分组到链路的映射、调试日志解析。

用法：
  python selftest.py            # 逐项输出 PASS/FAIL 并以退出码表态
  python selftest.py --json     # 额外输出机器可读结果
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (build_payload, copy_path, is_blocked_host, judge_source_status,  # noqa: E402
                           probe_services, probe_url, set_path, state_diff)
from doctor_lint import lint_source  # noqa: E402
from doctor_check import links_from_reason, parse_summary  # noqa: E402
from doctor_diagnose import diagnose  # noqa: E402
from doctor_fix import apply_r1, apply_r2, apply_r3, apply_s1, materialize  # noqa: E402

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


@case("静态校验：JS 内联正则按 Python 方言编译失败仅告警不阻断")
def t_lint_regex_warn():
    # Java 与 Python 对量词上界处理不同：a{2,1} 在 Python 报错，属典型方言差异，不得据此阻断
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


@case("静态校验：JS 括号不配平判 error")
def t_lint_bracket():
    src = {"bookSourceUrl": "u", "searchUrl": "@js:\nfoo(",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, _ = lint_source(src)
    assert "JS_BRACKET" in _types(errs), errs


@case("静态校验：正则字面量误用除法判 error")
def t_lint_div_typo():
    src = {"bookSourceUrl": "u", "searchUrl": "@js:\njava.put('cid',Math.floor(/1000)+1)",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, _ = lint_source(src)
    assert "JS_REGEX_DIV_TYPO" in _types(errs), errs


@case("静态校验：未判空下标判 warning")
def t_lint_unguarded():
    src = {"bookSourceUrl": "u", "searchUrl": "@js:\nvar a=result.match(/x(\\d+)/)[1];",
           "ruleSearch": {"bookList": "a", "name": "b", "bookUrl": "c"}}
    errs, warns = lint_source(src)
    assert "JS_UNGUARDED_INDEX" in _types(warns), warns


@case("静态校验：缺必备规则键判 error")
def t_lint_rule_keys():
    src = {"bookSourceUrl": "u", "searchUrl": "https://x/s",
           "ruleSearch": {"bookList": "a"}}
    errs, _ = lint_source(src)
    assert "RULE_KEY_MISSING" in _types(errs), errs


@case("精修 R1：未判空下标被替换为安全解包")
def t_r1():
    src = {"searchUrl": "@js:\nvar a=result.match(/x(\\d+)/)[1];", "ruleContent": {"content": "z"}}
    p = apply_r1(src)
    assert any("function(m)" in v for v in p.values()), p


@case("精修 R2：JSON.parse 注入尾随逗号容错")
def t_r2():
    src = {"searchUrl": "@js:\nvar d=JSON.parse(result);"}
    p = apply_r2(src)
    assert any("replace(/" in v for v in p.values()), p


@case("精修 R3：正则字面量误用被改正")
def t_r3():
    src = {"searchUrl": "@js:\njava.put('cid',Math.floor(/1000)+1)"}
    p = apply_r3(src)
    assert any("1000" in v and "/1000" not in v for v in p.values()), p


@case("精修 S1：相对搜索路径补全为绝对地址")
def t_s1():
    src = {"bookSourceUrl": "https://x.com", "searchUrl": "/search?kw={{key}}"}
    p = apply_s1(src)
    assert p.get("searchUrl", "").startswith("https://x.com/"), p


@case("补丁落地：materialize 只改指定路径")
def t_materialize():
    src = {"ruleContent": {"content": "old", "payAction": "p"}}
    out, applied = materialize(src, {"ruleContent.content": "new"})
    assert out["ruleContent"]["content"] == "new" and out["ruleContent"]["payAction"] == "p"
    assert "ruleContent.content" in applied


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


@case("调试日志解析：定位失败阶段与源码行")
def t_diagnose_parse():
    text = ("[00:00.000] ︾开始解析搜索页\n[00:00.100] ≡获取成功:https://a\n"
            "[00:00.200] com.script.ScriptException: org.htmlunit.corejs.javascript.EcmaError: "
            "TypeError: 无法读取 null 的属性 “1”\n  → 1 │ a = result.match(/x/)[1];\n")
    d = diagnose(text)
    assert d["stage"] == "search" and d["error_code"] == "JS_ECMASCRIPT", d
    assert "match" in d["source_line"], d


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
