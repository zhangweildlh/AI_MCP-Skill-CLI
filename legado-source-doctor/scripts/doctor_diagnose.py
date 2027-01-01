# -*- coding: utf-8 -*-
"""阶段 3：逐源真机诊断，定位失败阶段、错误类别、亚型与出错源码行（自动精修的输入）。

对 check_result.json 中判定为 INVALID 的源逐个调用 debug_source，
解析四链路逐步日志，输出：
- stage        失败阶段（search/detail/toc/content/unknown）
- error_code   OK（四链路走通且正文页解析完成） /
               JS_ECMASCRIPT / CSS_SELECTOR / JSONPATH / NETWORK / TIMEOUT / OTHER_EXCEPTION /
               EMPTY_RESULT / SOURCE_NOT_FOUND / CHANNEL_BUSY / SITE_BLOCK / MCP_EXCEPTION
- subtype      JS 亚型（NULL_ACCESS / JSON_SYNTAX / REGEX_DIV_TYPO / GENERIC）或 EMPTY_SEARCH 等
- retryable    是否属瞬时类（NETWORK/TIMEOUT/CHANNEL_BUSY/MCP_EXCEPTION，且未命中阻断）
- fault_domain 故障域（network/site/auth/limit/engine/rule/channel/unknown）
- blocked      是否命中访问控制/挑战页或源缺失（命中即停手，不进入自动精修）
- source_line / source_line_no  出错规则源码行及行号
- book_count / chapter_count    调试日志中的书籍总数与目录总数（供复验门使用）

用法：
  python doctor_diagnose.py --in check_result.json --out diagnose.json --limit 0
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (LegadoMCP, detect_access_control, detect_waf, dump_json,  # noqa: E402
                           explore_probe_key, load_config, load_json, note)

STAGE_MARKS = [
    ("content", "︾开始解析正文页"),
    ("toc", "︾开始解析目录页"),
    ("detail", "︾开始解析详情页"),
    ("search", "︾开始解析搜索页"),
    ("explore", "︾开始解析发现页"),
]
ERR_RE = re.compile(
    r"(?:com\.script\.ScriptException:\s*)?"
    r"(org\.htmlunit[^\n]*|java\.[^\n]*Exception[^\n]*|Error:\s*[^\n]+|[^\n]*Exception:[^\n]*)")
LINE_NO_RE = re.compile(r"→\s*(\d+)\s*[│|]")
RETRYABLE_CODES = ("NETWORK", "TIMEOUT", "CHANNEL_BUSY", "MCP_EXCEPTION")
FAULT_DOMAINS = ("none", "network", "site", "auth", "limit", "engine", "rule", "channel", "unknown")


def fault_domain(code, subtype="", detail="", text=""):
    """故障域分层归因 + 是否命中阻断（命中访问控制立即停手，不盲改选择器）。

    故障域：none / network / site / auth / limit / engine / rule / channel / unknown。
    """
    if code == "OK":
        return "none", False
    ac = detect_access_control(str(detail or "") + "\n" + str(text or ""))
    if code == "SITE_BLOCK" or ac:
        return (ac[0] if ac else "site"), True
    if code in ("NETWORK", "TIMEOUT"):
        return "network", False
    if code in ("CHANNEL_BUSY", "MCP_EXCEPTION"):
        return "channel", False
    if code == "SOURCE_NOT_FOUND":
        return "unknown", True
    if code == "EXPLORE_URL_JSON_SYNTAX" or subtype == "EXPLORE_JSON_INVALID":
        return "rule", False
    if code in ("CSS_SELECTOR", "JSONPATH") or subtype in (
            "NULL_ACCESS", "JSON_SYNTAX", "REGEX_DIV_TYPO"):
        return "rule", False
    if code in ("JS_ECMASCRIPT", "OTHER_EXCEPTION", "EMPTY_RESULT"):
        return "engine" if code != "EMPTY_RESULT" else "rule", False
    return "unknown", False


def _line_hints(line):
    """从出错源码行提取可判定的规则形态（本地化错误文案无法区分时用）。"""
    ln = line or ""
    if re.search(r"Math\.(?:floor|ceil|round|abs)\(\s*/\s*\d+", ln):
        return "REGEX_DIV_TYPO"
    if "JSON.parse(" in ln:
        return "JSON_SYNTAX"
    if re.search(r"\.match\(.*\)\s*\[", ln):
        return "NULL_ACCESS"
    return ""


def classify_error(err, line=""):
    """错误文本（可带出错源码行）→ (error_code, subtype)。

    真机 Rhino 对同一类 JS 缺陷会给出不同本地化文案（EcmaError/TypeError 与
    EvaluatorException「返回的值无效」「语法错误」等）；文案不能区分时，以出错源码行的
    规则形态（.match()[n] / JSON.parse( / Math.floor(/n)）作为亚型判据。
    """
    e = err or ""
    if not e:
        return "EMPTY_RESULT", ""
    # 具体异常类型优先于源码行形态提示（hint 仅用于本地化文案无法区分 Js 亚型时）
    if "JsonSyntaxException" in e or "MalformedJsonException" in e or "Expected URL scheme" in e:
        return "EXPLORE_URL_JSON_SYNTAX", "EXPLORE_JSON_INVALID"
    if "SelectorParseException" in e:
        return "CSS_SELECTOR", ""
    if "PathNotFoundException" in e or "InvalidPathException" in e:
        return "JSONPATH", ""
    hint = _line_hints(line)
    if "EcmaError" in e:
        sub = "GENERIC"
        if "null 的属性" in e or "undefined 的属性" in e:
            sub = "NULL_ACCESS"
        elif "Unexpected token" in e or "SyntaxError" in e:
            sub = "JSON_SYNTAX"
        if sub == "GENERIC" and hint:
            sub = hint
        return "JS_ECMASCRIPT", sub
    if "正则文字没有限制" in e or "正则表达式文字没有限制" in e:
        return "OTHER_EXCEPTION", "REGEX_DIV_TYPO"
    if "Unexpected token" in e or ("SyntaxError" in e and "JSON" in e):
        return "JS_ECMASCRIPT", "JSON_SYNTAX"
    if hint:
        if hint == "REGEX_DIV_TYPO":
            return "OTHER_EXCEPTION", hint
        return "JS_ECMASCRIPT", hint
    if any(k in e for k in ("UnknownHost", "ConnectException", "SocketException", "UnknownHostException")):
        return "NETWORK", ""
    if "timeout" in e.lower() or "超时" in e or "Timeout" in e:
        return "TIMEOUT", ""
    return "OTHER_EXCEPTION", "GENERIC"


def diagnose(text):
    text = text or ""
    # MCP 层直接报错（未进入解析管线）
    if "未找到源" in text and not ERR_RE.search(text):
        return {"stage": "unknown", "error_code": "SOURCE_NOT_FOUND", "subtype": "",
                "error_detail": "源不在 App 书源库", "retryable": False,
                "fault_domain": "unknown", "blocked": True,
                "book_count": None, "chapter_count": None, "debug_ok": False,
                "explore_ok": False, "source_line": "", "source_line_no": None, "error_lines": []}
    if ("占用中" in text or "busy" in text.lower()) and not ERR_RE.search(text):
        return {"stage": "unknown", "error_code": "CHANNEL_BUSY", "subtype": "",
                "error_detail": "调试通道占用", "retryable": True,
                "fault_domain": "channel", "blocked": False,
                "book_count": None, "chapter_count": None, "debug_ok": False,
                "explore_ok": False, "source_line": "", "source_line_no": None, "error_lines": []}

    last_stage = "unknown"
    order = {s: i for i, (s, _) in enumerate(STAGE_MARKS)}
    for line in text.splitlines():
        for st, mark in STAGE_MARKS:
            if mark in line:
                if last_stage == "unknown" or order[st] < order.get(last_stage, 99):
                    last_stage = st
                break
    errors = [m.group(1).strip()[:220] for m in ERR_RE.finditer(text)]
    err = errors[0] if errors else ""
    src_line = next((ln.strip() for ln in text.splitlines() if "→" in ln), "")[:220]
    json_bad_line = next((ln.strip() for ln in text.splitlines()
                          if "JsonSyntaxException" in ln or "MalformedJsonException" in ln
                          or "Expected URL scheme" in ln), "")
    if json_bad_line:
        err = err or json_bad_line[:220]
    code, subtype = classify_error(err, src_line)
    if code == "EXPLORE_URL_JSON_SYNTAX":
        # 该错误发生在解析 exploreUrl 时，与执行到哪条链路无关，阶段强制归发现链路
        last_stage = "explore"
    if not err:
        if detect_waf(text):
            code, subtype = "SITE_BLOCK", "WAF"
        elif last_stage == "search":
            subtype = "EMPTY_SEARCH"
    bc = re.search(r"◇书籍总数:(\d+)", text)
    cc = re.search(r"◇目录总数:(\d+)", text)
    ok = (last_stage == "content" and not err and "正文页解析完成" in text)
    explore_ok = ("︾开始解析发现页" in text) and ("发现页解析完成" in text) and not err
    if ok:
        # 四链路已走通（搜索→详情→目录→正文且「正文页解析完成」）：诊断结论为通过，
        # 不得因 err=="" 被误标 EMPTY_RESULT（否则会被误送精修并计入未修复）。
        code, subtype = "OK", ""
    m_no = LINE_NO_RE.search(src_line)
    domain, blocked = fault_domain(code, subtype, err, text)
    return {"stage": last_stage, "error_code": code, "subtype": subtype,
            "error_detail": err, "error_lines": errors[:3],
            "retryable": (code in RETRYABLE_CODES) and not blocked,
            "fault_domain": domain, "blocked": blocked,
            "book_count": int(bc.group(1)) if bc else None,
            "chapter_count": int(cc.group(1)) if cc else None,
            "debug_ok": ok, "explore_ok": explore_ok, "source_line": src_line,
            "source_line_no": int(m_no.group(1)) if m_no else None}


def select_targets(items, sources_map=None, include_discover_failed=False):
    """选择诊断目标：默认仅 INVALID；显式开启后附加「仅发现失效但四链路正常」的有效源，
    并为其返回发现链路 probe key（标题::入口），用于按发现阶段实测。返回 [(url, key|None)]。
    """
    src_map = sources_map or {}
    out = []
    for x in items:
        st = x.get("status")
        if st == "INVALID":
            # 口径：书源 URL 不可达/访问失败（DEAD_SITE）直接判失效书源，不进入诊断/精修
            if x.get("prefilter_class") == "DEAD_SITE":
                continue
            out.append((x["url"], None))
            continue
        if include_discover_failed and st == "VALID":
            links = x.get("links") or {}
            if links.get("discover_failed") or x.get("discover_only"):
                key = explore_probe_key(src_map.get(x["url"]))
                if key:
                    out.append((x["url"], key))
    return out


def _stage_links(stage, debug_ok):
    """把调试阶段/是否通过折算为 4 链路布尔（一致率审计用近似口径）。"""
    order = ("search", "detail", "toc", "content")
    if debug_ok:
        return {k: True for k in order}
    idx = order.index(stage) if stage in order else 0
    return {k: (i < idx) for i, k in enumerate(order)}


def golden_sources(path):
    """载入一致率黄金样本：支持 [书源...] / {items:[...]} / [{url, source}]。"""
    raw = load_json(path)
    seq = raw.get("items") if isinstance(raw, dict) else raw
    out = []
    for it in seq or []:
        if not isinstance(it, dict):
            continue
        src = it.get("source") if isinstance(it.get("source"), dict) else (
            it if it.get("bookSourceUrl") and (it.get("searchUrl") or it.get("ruleSearch")) else None)
        if src:
            out.append(src)
    return out


def consistency_from_golden(router, golden_path, cfg):
    """黄金样本对照：local check vs mcp debug_source 的四链路一致率。"""
    from doctor_backend import consistency_report
    items = []
    for src in golden_sources(golden_path):
        u = str(src.get("bookSourceUrl") or "")
        try:
            loc = router.local.check(src, keyword=cfg["keyword"])
        except Exception as e:
            loc = {"supported": False, "detail": "%s: %s" % (type(e).__name__, str(e)[:120])}
        mc = None
        if router.mcp is not None:
            try:
                r = router.mcp.call("debug_source", {"url": u, "key": cfg["keyword"],
                                                     "timeoutSec": cfg["debug_timeout"]},
                                    retries=1, timeout=cfg["debug_timeout"] + 10)
                d = diagnose(r.get("text", ""))
                if d.get("error_code") not in ("SOURCE_NOT_FOUND", "CHANNEL_BUSY", "MCP_EXCEPTION"):
                    mc = {"links": _stage_links(d.get("stage"), bool(d.get("debug_ok") or
                                                                    d.get("error_code") == "OK"))}
            except Exception:
                mc = None
        if loc.get("supported") and mc is not None:
            items.append({"url": u, "local": {"links": loc.get("links")}, "mcp": mc})
    return consistency_report(items)


def main():
    p = argparse.ArgumentParser(description="逐源真机诊断")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--config", default=None)
    p.add_argument("--mcp-url", default=None)
    p.add_argument("--mcp-token", default=None)
    p.add_argument("--debug-timeout", type=int, default=None)
    p.add_argument("--keyword", default=None)
    p.add_argument("--sources", default="", help="书源集合 JSON（--include-discover-failed / 本地诊断需要）")
    p.add_argument("--include-discover-failed", action="store_true",
                   help="显式附加「仅发现失效但四链路正常」的有效源，按发现阶段实测（默认关闭）")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--retries", type=int, default=None,
                   help="MCP 单次调用重试次数（默认由 --max-rounds 派生；0=不重试）")
    p.add_argument("--max-rounds", type=int, default=3,
                   help="单源最多尝试轮数（默认 3；失败达上限即判该源失败并跳过）")
    p.add_argument("--backend", choices=("auto", "local", "mcp"), default="auto",
                   help="诊断后端：local 本地复刻 / mcp 手机端 / auto 能力门控（默认）")
    p.add_argument("--audit-dir", default="", help="方案 A 审计产物目录（默认与 --out 同目录）")
    p.add_argument("--golden", default="", help="一致率黄金样本 JSON（触发安全阀则后续降级 MCP）")
    args = p.parse_args()
    retries = args.retries if args.retries is not None else max(0, args.max_rounds - 1)

    cfg = load_config(args)
    data = load_json(args.inp)
    items = data["items"] if isinstance(data, dict) and "items" in data else data
    src_map = {}
    if args.sources and os.path.isfile(args.sources):
        raw = load_json(args.sources)
        raw = raw.get("data") if isinstance(raw, dict) else raw
        src_map = {str(s.get("bookSourceUrl") or "").strip(): s
                   for s in (raw or []) if isinstance(s, dict)}
    elif args.include_discover_failed:
        raise SystemExit("--include-discover-failed 需同时提供 --sources")
    targets = select_targets(items, src_map, args.include_discover_failed)
    if args.limit:
        targets = targets[:args.limit]
    done = {}
    if args.resume and os.path.isfile(args.out):
        done = {x["url"]: x for x in load_json(args.out).get("items", [])}
    todo = [(u, k) for u, k in targets if u not in done]
    note("DIAG_TARGETS %d (todo %d)" % (len(targets), len(todo)))

    # 方案 A′：后端路由（auto 本地优先，能力不足回退 MCP；一致率安全阀可降级 MCP）
    router, m = None, None
    if args.backend != "mcp":
        from doctor_backend import BackendRouter, apply_consistency
        mcp_client = None
        try:
            mcp_client = LegadoMCP(cfg) if cfg.get("mcp_url") else None
        except Exception:
            mcp_client = None
        router = BackendRouter(mode=args.backend, cfg=cfg, mcp=mcp_client)
        m = mcp_client
        if args.golden and os.path.isfile(args.golden):
            rep = consistency_from_golden(router, args.golden, cfg)
            apply_consistency(router, rep)
            router.write_audit(args.audit_dir or os.path.dirname(os.path.abspath(args.out)))
            note("CONSISTENCY %s safe_mode=%s" % (rep.get("verdict"), rep.get("safe_mode")))
    else:
        m = LegadoMCP(cfg)

    rows = list(done.values())
    t0 = time.time()
    for i, (u, key_override) in enumerate(todo, 1):
        try:
            src = src_map.get(u)
            chosen = "mcp"
            if router is not None:
                if src is None:
                    chosen = "mcp" if m is not None else "unavailable"
                else:
                    rec = router.route(src)
                    chosen = rec["chosen"]
            if chosen == "local":
                d = router.local.debug(src, keyword=key_override or cfg["keyword"])
                d["probe_key_kind"] = "explore" if key_override else "search"
                d["mcp_error"] = False
            elif chosen == "unavailable" or m is None:
                d = {"stage": "unknown", "error_code": "NO_CHANNEL", "subtype": "",
                     "error_detail": "本地能力不足且未提供 MCP 通道",
                     "retryable": False, "fault_domain": "channel", "blocked": False,
                     "debug_ok": False, "explore_ok": False}
            else:
                r = m.call("debug_source", {"url": u, "key": key_override or cfg["keyword"],
                                            "timeoutSec": cfg["debug_timeout"]},
                           retries=retries, backoff=1.0, timeout=cfg["debug_timeout"] + 10)
                d = diagnose(r.get("text", ""))
                d["probe_key_kind"] = "explore" if key_override else "search"
                d["mcp_error"] = bool(r.get("isError"))
        except Exception as e:
            d = {"stage": "unknown", "error_code": "MCP_EXCEPTION", "subtype": "",
                 "error_detail": "%s: %s" % (type(e).__name__, str(e)[:120]),
                 "retryable": True, "fault_domain": "channel", "blocked": False,
                 "debug_ok": False, "explore_ok": False}
        rows.append({"url": u, "diagnosis": d})
        if i % 20 == 0 or i == len(todo):
            dump_json({"total": len(rows), "items": rows,
                       "stage_dist": dict(Counter(r["diagnosis"]["stage"] for r in rows)),
                       "code_dist": dict(Counter(r["diagnosis"]["error_code"] for r in rows)),
                       "retryable_count": sum(1 for r in rows if r["diagnosis"].get("retryable"))},
                      args.out)
            note("DIAG %d/%d elapsed=%.0fs" % (i, len(todo), time.time() - t0))
    if router is not None:
        router.write_audit(args.audit_dir or os.path.dirname(os.path.abspath(args.out)))
    dump_json({"total": len(rows), "items": rows,
               "stage_dist": dict(Counter(r["diagnosis"]["stage"] for r in rows)),
               "code_dist": dict(Counter(r["diagnosis"]["error_code"] for r in rows)),
               "retryable_count": sum(1 for r in rows if r["diagnosis"].get("retryable"))}, args.out)
    note("DIAG_DONE stage=%s code=%s" % (
        dict(Counter(r["diagnosis"]["stage"] for r in rows)),
        dict(Counter(r["diagnosis"]["error_code"] for r in rows))))


if __name__ == "__main__":
    main()
