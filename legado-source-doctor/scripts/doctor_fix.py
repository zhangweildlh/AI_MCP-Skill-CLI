# -*- coding: utf-8 -*-
"""阶段 4：规则自动精修引擎 —— 按诊断结果分派确定性补丁，真机四链路复验、零退化回滚。

精修规则（按诊断错误码分派）：
  R1 JS_MATCH_GUARD  未判空 X.match(R)[n] → 安全解包（修 Rhino TypeError: 无法读取 null 的属性）
  R2 JSON_TOLERANT  JSON.parse 尾随逗号容错（修 SyntaxError: Unexpected token: ]）
  R3 REGEX_DIV_TYPO  Math.floor(/1000) 正则误用（修 EvaluatorException: 正则表达式文字没有限制）
  S1 SEARCH_VARIANT  搜索入口确定性变体（缺 scheme / charset / 常见搜索路径）

硬门：每个候选必须经 debug_source 四链路全绿才保留，否则立即回滚原源；每源最多 max_rounds 轮。
发现规则缺失/失效不作为修复目标（按口径仍属有效书源），仅在 --fix-explore 时尝试结构补全。

用法：
  python doctor_fix.py --in diagnose.json --sources sources.json --out fix_result.json
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (LegadoMCP, LegadoWeb, copy_path, dump_json, ensure_services,  # noqa: E402
                           load_config, load_json, note, set_path)
from doctor_diagnose import diagnose  # noqa: E402

MATCH_RE = re.compile(r"([A-Za-z_$][\w$.]*)\.match\((/[^\n]*?/)\)\[(\d+)\]")
DIV_TYPO_RE = re.compile(r"Math\.floor\(\s*/\s*(\d+)\s*\)")
JS_FIELDS = ("searchUrl", "exploreUrl", "loginCheckJs", "loginUi", "jsLib")
RULE_FIELDS = ("ruleSearch", "ruleBookInfo", "ruleToc", "ruleContent", "ruleExplore")
COMMON_SEARCH_PATHS = ["/search?keyword={{key}}", "/search?keywords={{key}}", "/search?key={{key}}",
                       "/search?wd={{key}}", "/search/{{key}}", "/s?wd={{key}}", "/s/{{key}}",
                       "/search.php?keyword={{key}}", "/so/{{key}}"]


def iter_strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_strings(v, path + "." + str(k) if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_strings(v, "%s.%d" % (path, i) if path else str(i))


def host_of(url):
    m = re.match(r"^(https?://[^/]+)", str(url or ""))
    return m.group(1) if m else ""


def apply_r1(src):
    patches = {}
    for path, val in iter_strings(src):
        if path.split(".")[0] not in JS_FIELDS + RULE_FIELDS:
            continue
        new = MATCH_RE.sub(
            lambda m: "(function(m){return m?m[%s]:''})(%s.match(%s))" % (m.group(3), m.group(1), m.group(2)),
            val)
        if new != val:
            patches[path] = new
    return patches


def apply_r2(src):
    patches = {}
    for path, val in iter_strings(src):
        if path.split(".")[0] not in JS_FIELDS + RULE_FIELDS:
            continue
        new = val.replace("JSON.parse(result)", "JSON.parse(String(result).replace(/,\\s*([}\\]])/g,'$1'))")
        new = new.replace("JSON.parse(json)", "JSON.parse(String(json).replace(/,\\s*([}\\]])/g,'$1'))")
        if new != val:
            patches[path] = new
    return patches


def apply_r3(src):
    patches = {}
    for path, val in iter_strings(src):
        if path.split(".")[0] not in JS_FIELDS + RULE_FIELDS:
            continue
        new = DIV_TYPO_RE.sub(lambda m: m.group(1), val)
        if new != val:
            patches[path] = new
    return patches


def apply_s1(src):
    su = str(src.get("searchUrl") or "").strip()
    base = host_of(src.get("bookSourceUrl"))
    if not su or not base:
        return {}
    out = {}
    if not su.startswith(("http://", "https://", "@js:", "<js>", "{{")):
        out["searchUrl"] = base + (su if su.startswith("/") else "/" + su)
    elif su.startswith(("http://", "https://")) and "," not in su and ',"charset"' not in su:
        out["searchUrl_charset"] = su + ',{"charset":"gb2312"}'
    elif (not su.startswith(("@js:", "<js>", "{{"))) and "," not in su and "{" not in su.split(",", 1)[0]:
        for path in COMMON_SEARCH_PATHS[:4]:
            cand = base + path
            if cand != su:
                out["searchUrl"] = cand
                break
    return out


def build_candidates(src, diag, fix_explore=False):
    code, detail, line = diag.get("error_code", ""), diag.get("error_detail", ""), diag.get("source_line", "")
    cands = []
    if code == "JS_ECMASCRIPT" and ("null 的属性" in detail or "undefined 的属性" in detail) and "match(" in line:
        p = apply_r1(src)
        if p:
            cands.append(("R1_JS_MATCH_GUARD", p))
    if code == "JS_ECMASCRIPT" and "Unexpected token" in detail and "JSON.parse" in line:
        p = apply_r2(src)
        if p:
            cands.append(("R2_JSON_TOLERANT", p))
    if code == "OTHER_EXCEPTION" and "正则文字没有限制" in detail:
        p = apply_r3(src)
        if p:
            cands.append(("R3_REGEX_DIV_TYPO", p))
    if code == "EMPTY_RESULT" and diag.get("stage") == "search":
        p = apply_s1(src)
        if p:
            cands.append(("S1_SEARCH_VARIANT", p))
    if fix_explore and not src.get("ruleExplore") and src.get("exploreUrl"):
        cands.append(("E1_EXPLORE_STRUCT", {"ruleExplore": "{\"bookList\":\"$.data[*]\",\"name\":\"$.name\",\"bookUrl\":\"$.url\"}"}))
    return cands


def materialize(src, patches):
    out = json.loads(json.dumps(src))
    applied = {}
    for path, value in patches.items():
        if path.endswith("_charset"):
            path = path[: -len("_charset")]
        if set_path(out, path, value):
            applied[path] = value
    return out, applied


def main():
    p = argparse.ArgumentParser(description="规则自动精修引擎")
    p.add_argument("--in", dest="inp", required=True, help="diagnose.json")
    p.add_argument("--sources", default="", help="书源集合 JSON（取基线源对象）")
    p.add_argument("--from-web", action="store_true", help="基线取自手机端实时源（更可靠）")
    p.add_argument("--out", required=True)
    p.add_argument("--config", default=None)
    p.add_argument("--mcp-url", default=None)
    p.add_argument("--mcp-token", default=None)
    p.add_argument("--web-url", default=None)
    p.add_argument("--debug-timeout", type=int, default=None)
    p.add_argument("--keyword", default=None)
    p.add_argument("--max-rounds", type=int, default=None)
    p.add_argument("--fix-explore", action="store_true")
    args = p.parse_args()

    cfg = load_config(args)
    ensure_services(cfg)
    diag_rows = load_json(args.inp)["items"]
    if args.from_web:
        remote = {str(s.get("bookSourceUrl")): s for s in LegadoWeb(cfg).get_book_sources()}
    else:
        if not args.sources:
            raise SystemExit("需指定 --sources 或 --from-web")
        raw = load_json(args.sources)
        raw = raw.get("data") if isinstance(raw, dict) else raw
        remote = {str(s.get("bookSourceUrl")): s for s in raw if isinstance(s, dict)}

    m = LegadoMCP(cfg)
    fixed, attempts, failed = {}, [], []
    t0 = time.time()
    for i, row in enumerate(diag_rows, 1):
        u = row["url"]
        base = remote.get(u)
        if base is None:
            failed.append({"url": u, "reason": "源不在基线集合"})
            continue
        cands = build_candidates(base, row["diagnosis"], args.fix_explore)
        if not cands:
            failed.append({"url": u, "reason": "无可用确定性补丁: " + row["diagnosis"].get("error_code", "")})
            continue
        for tag, patches in cands[:max(1, cfg["max_fix_rounds"])]:
            new_src, applied = materialize(base, patches)
            if not applied:
                continue
            w = m.call("save_source", {"source": json.dumps(new_src, ensure_ascii=False)})
            if w.get("isError"):
                attempts.append({"url": u, "rule": tag, "stage": "save", "ok": False,
                                 "detail": w.get("text", "")[:160]})
                continue
            r = m.call("debug_source", {"url": u, "key": cfg["keyword"],
                                        "timeoutSec": cfg["debug_timeout"]}, retries=1, backoff=1.0)
            d = diagnose(r.get("text", ""))
            ok = d.get("debug_ok", False)
            attempts.append({"url": u, "rule": tag, "stage": d.get("stage"),
                             "error_code": d.get("error_code"), "ok": ok,
                             "patched_paths": list(applied.keys())})
            if ok:
                fixed[u] = {"rule": tag, "patches": applied}
                break
            rb = m.call("save_source", {"source": json.dumps(base, ensure_ascii=False)})
            if rb.get("isError"):
                note("ROLLBACK_FAILED", u)
        if u not in fixed and not any(a["url"] == u for a in attempts):
            failed.append({"url": u, "reason": "补丁未通过四链路复验"})
        if i % 20 == 0 or i == len(diag_rows):
            note("FIX %d/%d fixed=%d elapsed=%.0fs" % (i, len(diag_rows), len(fixed), time.time() - t0))
    dump_json({"total": len(diag_rows), "fixed": fixed,
               "fixed_count": len(fixed),
               "rule_dist": dict(Counter(v["rule"] for v in fixed.values())),
               "attempts": attempts, "failed": failed,
               "elapsed": round(time.time() - t0, 1)}, args.out)
    note("FIX_DONE fixed=%d/%d dist=%s elapsed=%.0fs" %
         (len(fixed), len(diag_rows), dict(Counter(v["rule"] for v in fixed.values())), time.time() - t0))


if __name__ == "__main__":
    main()
