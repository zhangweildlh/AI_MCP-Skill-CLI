# -*- coding: utf-8 -*-
"""阶段 4：规则自动精修引擎 —— 按诊断结果分派确定性补丁，真机四链路复验、零退化回滚。

精修规则（按诊断错误码与亚型分派）：
  R1 JS_MATCH_GUARD  未判空 X.match(R)[n] → 安全解包（修 Rhino TypeError: 无法读取 null 的属性）
  R2 JSON_TOLERANT   JSON.parse(变量) 注入尾随逗号容错（修 SyntaxError: Unexpected token / 尾部逗号）
  R3 REGEX_DIV_TYPO  Math.floor(/1000) 一类正则误用 → 数值（修 EvaluatorException: 正则文字没有限制）
  R4 EXPLORE_JSON_NORMALIZE  宽松 JSON 的 exploreUrl 规范化为严格 JSON（修 App Gson 解析失败）
  S1 SEARCH_VARIANT  搜索入口确定性变体：相对地址补全 / charset 变体 / 常见搜索路径（可选先探测）
  E1 EXPLORE_REUSE   显式开启 --fix-explore 且发现规则缺失或发现链路失败时复用本站 ruleSearch，按「标题::入口」真机复验
  B1 CSR_WEBVIEW     浏览器取证判定搜索页为 CSR 空壳时，为 searchUrl 追加 {"webView":true} 选项
  B2 RENDER_RULE     浏览器取证渲染 DOM 派生结构规则候选（ruleSearch / ruleExplore），仅作候选、真机裁决

硬门：每个候选必须经 debug_source 四链路全绿（verify_strict 时另要求书籍总数>0、章节数>1）才保留，
否则立即回滚原源；每源最多 max_fix_rounds 个候选。发现规则缺失不作为默认修复目标。

用法：
  python doctor_fix.py --in diagnose.json --sources sources.json --out fix_result.json
  python doctor_fix.py --in diagnose.json --from-web --out fix_result.json [--dry-run]
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (LegadoMCP, LegadoWeb, dump_json, ensure_services, explore_probe_key,  # noqa: E402
                           host_of_url, load_config, load_json, merge_url_option, note,
                           page_one_url, parse_explore_entries, probe_url_ex,
                           rank_explore_entry, set_path, strict_explore_json)
from doctor_diagnose import diagnose  # noqa: E402
from browser_candidates import B2_MAX_CANDIDATES, content_is_blocked  # noqa: E402

MATCH_RE = re.compile(r"""([A-Za-z_$][\w$.]*|"[^"\n]*"|'[^'\n]*')\.match\((/[^\n]*?/[gimsuy]*)\)\[(\d+)\]""")
DIV_TYPO_RE = re.compile(r"Math\.(floor|ceil|round|abs)\(\s*/\s*(\d+)\s*\)")
JSON_PARSE_RE = re.compile(r"JSON\.parse\(\s*([^()]+?)\s*\)")
JS_FIELDS = ("searchUrl", "exploreUrl", "loginCheckJs", "loginUi", "jsLib")
RULE_FIELDS = ("ruleSearch", "ruleBookInfo", "ruleToc", "ruleContent", "ruleExplore")
COMMON_SEARCH_PATHS = ["/search?keyword={{key}}", "/search?keywords={{key}}", "/search?key={{key}}",
                       "/search?wd={{key}}", "/search/{{key}}", "/s?wd={{key}}", "/s/{{key}}",
                       "/search.php?keyword={{key}}", "/so/{{key}}"]
ALL_RULES = ("R1", "R2", "R3", "R4", "S1", "E1", "B1", "B2")


def iter_strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_strings(v, path + "." + str(k) if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_strings(v, "%s.%d" % (path, i) if path else str(i))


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
        new = JSON_PARSE_RE.sub(
            lambda m: "JSON.parse(String(%s).replace(/,\\s*([}\\]])/g,'$1'))" % m.group(1), val)
        if new != val:
            patches[path] = new
    return patches


def apply_r3(src):
    patches = {}
    for path, val in iter_strings(src):
        if path.split(".")[0] not in JS_FIELDS + RULE_FIELDS:
            continue
        new = DIV_TYPO_RE.sub(lambda m: "Math.%s(%s)" % (m.group(1), m.group(2)), val)
        if new != val:
            patches[path] = new
    return patches


def search_url_variants(src):
    """生成搜索入口的确定性候选补丁（不含网络探测）。"""
    su = str(src.get("searchUrl") or "").strip()
    base = host_of_url(src.get("bookSourceUrl"))
    if not su or not base:
        return []
    out = []
    if not su.startswith(("http://", "https://", "@js:", "<js>", "{{")):
        out.append({"searchUrl": base + (su if su.startswith("/") else "/" + su)})
        return out
    if su.startswith(("http://", "https://")) and ',"charset"' not in su and "charset" not in su:
        out.append({"searchUrl": su + ',{"charset":"gb2312"}'})
    if not su.startswith(("@js:", "<js>", "{{")) and "," not in su:
        for path in COMMON_SEARCH_PATHS:
            cand = base + path
            if cand != su:
                out.append({"searchUrl": cand})
    return out


def apply_r4(src):
    """宽松 JSON 的 exploreUrl 归一为严格 JSON（修 App Gson 解析异常）。"""
    patches = {}
    for path, val in iter_strings(src):
        if path.split(".")[0] not in ("exploreUrl",):
            continue
        strict = strict_explore_json(val)
        if strict:
            patches[path] = strict
    return patches


def evidence_map(data):
    """浏览器取证产物 → {bookSourceUrl: 记录}（兼容 by_url 映射与 items 列表两种形态）。"""
    if isinstance(data, dict):
        by = data.get("by_url")
        if isinstance(by, dict):
            return by
        items = data.get("items")
        if isinstance(items, list):
            return {str(x.get("bookSourceUrl")): x for x in items if isinstance(x, dict) and x.get("bookSourceUrl")}
        if data and all(isinstance(v, dict) for v in data.values()):
            return data
    if isinstance(data, list):
        return {str(x.get("bookSourceUrl")): x for x in data if isinstance(x, dict) and x.get("bookSourceUrl")}
    return {}


def browser_rule_candidates(ev, stage, src=None):
    """从浏览器取证记录派生可实测规则候选 [(标签, 补丁字典)]。

    保守门控（只产候选、不裁决）：
    - render_kind 须为有效渲染结论，blocked_or_empty / 空值一律不派生；
    - 证据目标类型须与诊断阶段一致（search→ruleSearch，explore→ruleExplore）；
    - 只接收含 bookList 的结构规则字典；与基线源既有规则相同者剔除；
    - 最多 B2_MAX_CANDIDATES 个，按浏览器预验顺序交真机 debug_source 裁决。
    """
    if not isinstance(ev, dict) or stage not in ("search", "explore"):
        return []
    if ev.get("compliance_blocked") or content_is_blocked(
            str(ev.get("sample") or "") + str(ev.get("html") or "")):
        return []
    # 渲染结论缺失（None）同样视为未取证，不得绕过保守门
    if str(ev.get("render_kind") or "") in ("", "blocked_or_empty") \
            or ev.get("target_kind") != stage:
        return []
    rule_field = "ruleSearch" if stage == "search" else "ruleExplore"
    base_rule = (src or {}).get(rule_field) if isinstance(src, dict) else None
    existing = ({k: base_rule.get(k) for k in ("bookList", "name", "bookUrl")
                 if base_rule.get(k)} if isinstance(base_rule, dict) else None)
    out = []
    for c in (ev.get("candidates") or []):
        if len(out) >= B2_MAX_CANDIDATES:
            break
        if not isinstance(c, dict) or not str(c.get("bookList") or "").strip():
            continue
        rule = {k: v for k, v in c.items() if k in ("bookList", "name", "bookUrl") and v}
        if not rule or rule == existing:
            continue
        # 以基线规则为底合并三键，避免覆盖 author/category 等既有子规则造成退化
        merged = dict(base_rule) if isinstance(base_rule, dict) else {}
        merged.update(rule)
        out.append(("B2_%s_RULE_%d" % (stage.upper(), len(out) + 1), {rule_field: merged}))
    return out


def apply_s1(src):
    """兼容旧签名：返回优先级最高的单个 S1 候选补丁。"""
    variants = search_url_variants(src)
    return variants[0] if variants else {}


def probe_search_variants(src, keyword, timeout=8):
    """按顺序探测候选搜索地址，返回第一个 HTTP 200 且非挑战页的候选。"""
    kw = keyword or "测试"
    for patches in search_url_variants(src):
        cand = patches.get("searchUrl", "")
        if not cand or cand.startswith(("@js:", "$", "{{")):
            continue
        url = cand.replace("{{key}}", quote(kw))
        r = probe_url_ex(url, timeout=timeout)
        if str(r.get("status")) == "HTTP_200" and not r.get("waf_marker"):
            return [patches]
    return []


def build_candidates(src, diag, fix_explore=False, probe_paths=None, only_rules=None,
                     browser_evidence=None):
    """按诊断结果生成候选补丁列表 [(规则标签, 补丁字典)]。

    probe_paths：可选的已探测搜索候选（由 probe_search_variants 产出）；为 None 时用无网络的变体。
    browser_evidence：可选浏览器取证映射（bookSourceUrl -> 取证记录），用于 B1（CSR→webView）
      与 B2（渲染 DOM→规则候选），全部候选均须经真机四链路复验才保留。
    """
    code = diag.get("error_code", "")
    subtype = diag.get("subtype", "")
    detail = diag.get("error_detail", "")
    line = diag.get("source_line", "")
    allow = set(r.upper() for r in only_rules) if only_rules else set(ALL_RULES)
    # 命中访问控制/挑战页/源缺失：立即停手，不生成任何补丁、不探测搜索变体
    if diag.get("blocked"):
        return []
    cands = []
    r1_hit = subtype == "NULL_ACCESS" or (
        subtype in ("", "GENERIC") and code == "JS_ECMASCRIPT"
        and ("null 的属性" in detail or "undefined 的属性" in detail))
    if "R1" in allow and r1_hit and ("match(" in (line or "") or "match(" in (detail or "")):
        p = apply_r1(src)
        if p:
            cands.append(("R1_JS_MATCH_GUARD", p))
    r2_hit = subtype == "JSON_SYNTAX" or (
        subtype == "" and "Unexpected token" in detail and "JSON" in (line + detail))
    if "R2" in allow and r2_hit:
        p = apply_r2(src)
        if p:
            cands.append(("R2_JSON_TOLERANT", p))
    r3_hit = (subtype == "REGEX_DIV_TYPO" or "正则文字没有限制" in detail
              or "正则表达式文字没有限制" in detail)
    if "R3" in allow and r3_hit:
        p = apply_r3(src)
        if p:
            cands.append(("R3_REGEX_DIV_TYPO", p))
    if "R4" in allow and (code == "EXPLORE_URL_JSON_SYNTAX" or subtype == "EXPLORE_JSON_INVALID"):
        p = apply_r4(src)
        if p:
            cands.append(("R4_EXPLORE_JSON_NORMALIZE", p))
    # 单次归一证据表，B1/B2 共用，避免对千级源重复扫描整表
    ev_map = evidence_map(browser_evidence) if browser_evidence else {}
    ev = ev_map.get(str(src.get("bookSourceUrl")))
    ev = ev if isinstance(ev, dict) else {}
    if "B1" in allow:
        su = str(src.get("searchUrl") or "")
        if (ev.get("render_kind") == "csr" and ev.get("target_kind") == "search"
                and su and "webView" not in su and not su.startswith(("@js:", "<js>"))):
            merged = merge_url_option(su, {"webView": True})
            if merged != su:
                cands.append(("B1_CSR_WEBVIEW", {"searchUrl": merged}))
    if "B2" in allow and browser_evidence:
        cands.extend(browser_rule_candidates(ev, diag.get("stage", ""), src))
    if "S1" in allow and code == "EMPTY_RESULT" and diag.get("stage") == "search":
        variants = probe_paths if probe_paths is not None else search_url_variants(src)
        for i, p in enumerate(variants, 1):
            if p:
                cands.append(("S1_SEARCH_VARIANT_%d" % i, p))
    if "E1" in allow and fix_explore and explore_probe_key(src) and (
            not src.get("ruleExplore") or diag.get("stage") == "explore"):
        # 发现页与搜索页常同构：复用本站 ruleSearch，不套固定模板；须经发现链路真机复验
        search_rule = src.get("ruleSearch")
        if isinstance(search_rule, dict) and search_rule.get("bookList"):
            cands.append(("E1_EXPLORE_REUSE",
                          {"ruleExplore": json.loads(json.dumps(search_rule))}))
    return cands


def needs_explore_verify(tag):
    """哪些补丁必须按「标题::入口」复验发现阶段（explore_ok）。"""
    return tag.startswith(("E1", "R4")) or (tag.startswith("B2") and "_EXPLORE_" in tag)


def materialize(src, patches):
    out = json.loads(json.dumps(src))
    applied = {}
    for path, value in patches.items():
        if set_path(out, path, value):
            applied[path] = value
    return out, applied


def verify_ok(diag, strict=True):
    """复验硬门：四链路全绿；strict 模式下另要求书籍总数>0 且章节数>1（日志给出统计时）。"""
    if not diag.get("debug_ok"):
        return False
    if not strict:
        return True
    bc = diag.get("book_count")
    cc = diag.get("chapter_count")
    if bc is not None and bc == 0:
        return False
    if cc is not None and cc <= 1:
        return False
    return True


def _push(m, src_obj):
    """save_source 单次上限 20 秒、不重试：保存 API 快速失败，避免单源长时间挂起。"""
    r = m.call("save_source", {"source": json.dumps(src_obj, ensure_ascii=False)},
               retries=0, timeout=20)
    return bool(r.get("isError")), str(r.get("text", ""))[:160]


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
    p.add_argument("--only-rules", default="", help="仅启用指定规则，逗号分隔，如 R1,R2")
    p.add_argument("--browser-evidence", default="",
                   help="浏览器取证产物 JSON（browser_probe.py --mode consume 输出；用于 B1 CSR→webView 与 B2 规则候选）")
    p.add_argument("--select", default="", help="仅处理指定 URL 子串命中的源（可逗号分隔多个）")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--retries", type=int, default=1, help="MCP 单次调用重试次数（0=不重试，失败立即跳过本轮）")
    p.add_argument("--source-budget", type=int, default=0,
                   help="单源累计耗时预算（秒），0=不限；超出即判该源精修失败并跳过")
    p.add_argument("--dry-run", action="store_true", help="只生成候选补丁并落盘，不推真机")
    p.add_argument("--resume", action="store_true", help="跳过输出中已成功的源")
    args = p.parse_args()

    cfg = load_config(args)
    only_rules = [x.strip() for x in (args.only_rules or "").split(",") if x.strip()]
    browser_evidence = None
    if args.browser_evidence:
        if os.path.isfile(args.browser_evidence):
            browser_evidence = evidence_map(load_json(args.browser_evidence))
            note("BROWSER_EVIDENCE_LOADED", len(browser_evidence))
        else:
            note("BROWSER_EVIDENCE_MISSING:", args.browser_evidence)
    diag_rows = load_json(args.inp)["items"]
    if args.select:
        keys = [k for k in args.select.split(",") if k]
        diag_rows = [r for r in diag_rows if any(k in r["url"] for k in keys)]
    if args.limit:
        diag_rows = diag_rows[:args.limit]

    fixed, attempts, failed, passed = {}, [], [], []
    if args.resume and os.path.isfile(args.out):
        prev = load_json(args.out)
        fixed = dict(prev.get("fixed", {}))
        attempts = list(prev.get("attempts", []))
        passed = list(prev.get("passed", []))
        done_urls = set(fixed) | set(passed) | {a.get("url") for a in attempts}
        diag_rows = [r for r in diag_rows if r["url"] not in done_urls]
        note("RESUME skip=%d todo=%d" % (len(done_urls), len(diag_rows)))

    if args.from_web:
        ensure_services(cfg, need_web=True)
        remote = {str(s.get("bookSourceUrl")): s for s in LegadoWeb(cfg).get_book_sources()}
    else:
        if not args.sources:
            raise SystemExit("需指定 --sources 或 --from-web")
        raw = load_json(args.sources)
        raw = raw.get("data") if isinstance(raw, dict) else raw
        remote = {str(s.get("bookSourceUrl")): s for s in raw if isinstance(s, dict)}

    m = None
    if not args.dry_run:
        ensure_services(cfg)
        m = LegadoMCP(cfg)
    t0 = time.time()

    def _snapshot():
        return {"total": len(diag_rows), "fixed": fixed,
                "fixed_count": len(fixed), "passed": passed,
                "passed_count": len(passed),
                "rule_dist": dict(Counter(v["rule"] for v in fixed.values())),
                "attempts": attempts, "failed": failed,
                "failed_dist": dict(Counter(str(x.get("reason", "")).split(":")[0] for x in failed)),
                "dry_run": bool(args.dry_run),
                "elapsed": round(time.time() - t0, 1)}

    for i, row in enumerate(diag_rows, 1):
        u = row["url"]
        base = remote.get(u)
        if base is None:
            failed.append({"url": u, "reason": "SOURCE_NOT_IN_BASE"})
            continue
        diag = row["diagnosis"]
        # 诊断已通过（四链路走通且正文页解析完成）：无需精修，也不计入未修复
        if diag.get("debug_ok") or diag.get("error_code") == "OK":
            passed.append(u)
            continue
        probe_paths = None
        if cfg["search_probe"] and cfg["keyword"] and not diag.get("blocked"):
            try:
                probe_paths = probe_search_variants(base, cfg["keyword"])
            except Exception:
                probe_paths = None
        cands = build_candidates(base, diag, args.fix_explore, probe_paths=probe_paths,
                                 only_rules=only_rules, browser_evidence=browser_evidence)
        if not cands:
            failed.append({"url": u, "reason": "NO_PATCH:" + str(diag.get("error_code", "")),
                           "fault_domain": diag.get("fault_domain", ""),
                           "blocked": bool(diag.get("blocked"))})
            continue
        budget = max(1, cfg["max_fix_rounds"])
        if args.dry_run:
            for tag, patches in cands[:budget]:
                new_src, applied = materialize(base, patches)
                attempts.append({"url": u, "rule": tag, "stage": "dry_run", "ok": None,
                                 "patched_paths": list(applied.keys())})
            continue
        saved_ok = False
        budget_hit = False
        t_source = time.time()
        for tag, patches in cands[:budget]:
            if args.source_budget and (time.time() - t_source) > args.source_budget:
                # 单源耗时预算耗尽：判本轮失败、跳过该源（不再尝试剩余候选）
                budget_hit = True
                attempts.append({"url": u, "rule": tag, "stage": "budget_exceeded",
                                 "ok": False, "detail": "单源耗时超过 %ds 预算" % args.source_budget})
                break
            new_src, applied = materialize(base, patches)
            if not applied:
                continue
            try:
                err, detail_txt = _push(m, new_src)
            except Exception as e:
                attempts.append({"url": u, "rule": tag, "stage": "save", "ok": False,
                                 "detail": "%s: %s" % (type(e).__name__, str(e)[:120])})
                continue
            if err:
                attempts.append({"url": u, "rule": tag, "stage": "save", "ok": False,
                                 "detail": detail_txt})
                continue
            ok = False
            d = {}
            try:
                # 发现链路相关补丁（E1 复用规则 / R4 归一 exploreUrl）以「标题::入口」复验发现阶段
                explore_tag = needs_explore_verify(tag)
                dbg_key = explore_probe_key(base) if explore_tag else cfg["keyword"]
                r = m.call("debug_source", {"url": u, "key": dbg_key,
                                            "timeoutSec": cfg["debug_timeout"]},
                           retries=args.retries, backoff=1.0, timeout=cfg["debug_timeout"] + 10)
                d = diagnose(r.get("text", ""))
                ok = verify_ok(d, cfg["verify_strict"])
                if explore_tag and not d.get("explore_ok"):
                    ok = False
            except Exception as e:
                d = {"error_code": "MCP_EXCEPTION", "stage": "exception",
                     "error_detail": "%s: %s" % (type(e).__name__, str(e)[:120])}
            attempts.append({"url": u, "rule": tag, "stage": d.get("stage"),
                             "error_code": d.get("error_code"), "subtype": d.get("subtype"),
                             "ok": ok, "book_count": d.get("book_count"),
                             "chapter_count": d.get("chapter_count"),
                             "patched_paths": list(applied.keys())})
            if ok:
                fixed[u] = {"rule": tag, "patches": applied,
                            "verify": {"book_count": d.get("book_count"),
                                       "chapter_count": d.get("chapter_count")}}
                saved_ok = True
                break
            # 未通过立即回滚原源；回滚失败必须显式告警
            try:
                rb_err, _ = _push(m, base)
                if rb_err:
                    note("ROLLBACK_FAILED", u)
            except Exception as e:
                note("ROLLBACK_FAILED", u, type(e).__name__)
        if not saved_ok:
            failed.append({"url": u,
                           "reason": "TIME_BUDGET_EXCEEDED" if budget_hit else "VERIFY_FAILED",
                           "fault_domain": diag.get("fault_domain", "")})
        if i % 20 == 0 or i == len(diag_rows):
            # 周期性快照落盘：长时间运行被中断时已完成的 fixed/passed/attempts 不丢
            dump_json(_snapshot(), args.out)
            note("FIX %d/%d fixed=%d passed=%d elapsed=%.0fs" %
                 (i, len(diag_rows), len(fixed), len(passed), time.time() - t0))
    dump_json(_snapshot(), args.out)
    note("FIX_DONE fixed=%d/%d passed=%d dist=%s elapsed=%.0fs" %
         (len(fixed), len(diag_rows), len(passed),
          dict(Counter(v["rule"] for v in fixed.values())), time.time() - t0))


if __name__ == "__main__":
    main()
