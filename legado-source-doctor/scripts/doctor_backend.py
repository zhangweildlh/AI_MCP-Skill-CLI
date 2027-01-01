# -*- coding: utf-8 -*-
"""方案 A′：双后端 + 能力门控 + 自动回退（LocalBackend / McpBackend / BackendRouter）。

- LocalBackend：本地复刻四链路校验（search → detail → toc → content），零手机端依赖；
- McpBackend：手机端 MCP debug_source（只读、不回写），仅作回退与黄金对照；
- BackendRouter：按 local_capability() 逐源路由（auto），并记录回退清单、缺口台账、
  一致率安全阀（< 阈值自动降级回手机端 MCP）。

门控分级：
  LOCAL_OK         纯声明式规则（CSS/JSONPath/正则/模板），本地四链路可复刻；
  LOCAL_JS_OK      含 JS 但无本地未实现的 java 网络 API，Node 沙箱可执行；
  NEEDS_WEBVIEW    规则要求 webView 渲染；
  NEEDS_APP        登录态/多级规则列表/java 网络 API/xpath/无 Node 运行时可执行 JS。
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import dump_json, note  # noqa: E402
from doctor_local_engine import RuleEngine, css_select, jsonpath_values, parse_html, node_text  # noqa: E402
from doctor_local_http import LocalFetcher, expand_template, split_url_option  # noqa: E402
from doctor_local_js import JsRunner, detect_node, js_has_js_semantics, js_has_net_api  # noqa: E402

CAP_LOCAL_OK = "LOCAL_OK"
CAP_LOCAL_JS_OK = "LOCAL_JS_OK"
CAP_NEEDS_APP = "NEEDS_APP"
CAP_NEEDS_WEBVIEW = "NEEDS_WEBVIEW"
LOCAL_CAPS = (CAP_LOCAL_OK, CAP_LOCAL_JS_OK)
CONSISTENCY_THRESHOLD = 0.9

RULE_FIELDS = ("ruleSearch", "ruleExplore", "ruleBookInfo", "ruleToc", "ruleContent")
URL_FIELDS = ("searchUrl", "exploreUrl", "loginUrl", "loginUi", "loginCheckJs",
              "header", "jsLib", "bookSourceUrl")
# 规则列表（Legado 多级规则）本地未实现：出现即 NEEDS_APP
_LIST_RULE_FIELDS = ("bookList", "name", "author", "bookUrl", "coverUrl", "intro", "kind",
                     "lastChapter", "wordCount", "tocUrl", "chapterList", "chapterName",
                     "chapterUrl", "content")


def _iter_strings(obj):
    if isinstance(obj, str):
        if obj:
            yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            for s in _iter_strings(v):
                yield s
    elif isinstance(obj, list):
        for v in obj:
            for s in _iter_strings(v):
                yield s


def _has_list_rule(source):
    for rf in RULE_FIELDS:
        rules = source.get(rf)
        if isinstance(rules, dict):
            for k, v in rules.items():
                if isinstance(v, list) and len(v) > 1:
                    return True
    return False


def local_capability(source, js_available=None):
    """本地能力门控（纯函数，可回归）。返回 {cap, reasons, features}。

    判定顺序：webView → 登录/多级规则/java 网络 API/xpath → JS 语义（Node 可用性）→ LOCAL_OK。
    """
    src = source if isinstance(source, dict) else {}
    if js_available is None:
        js_available = bool(detect_node())
    texts = list(_iter_strings(src))
    joined = "\n".join(texts)
    feats = {
        "webview": ("webview" in joined.lower()) or ("usewebview" in joined.lower()),
        "login": bool(str(src.get("loginUrl") or "").strip()) or bool(str(src.get("loginCheckJs") or "").strip()),
        "login_ui": bool(str(src.get("loginUi") or "").strip()),
        "net_api": any(js_has_net_api(t) for t in texts),
        "xpath": any("@xpath:" in t for t in texts),
        "multi_rule": _has_list_rule(src),
        "need_js": any(js_has_js_semantics(t) for t in texts),
    }
    reasons = []
    if feats["webview"]:
        reasons.append("规则要求 webView 渲染")
    if feats["login"] or feats["login_ui"]:
        reasons.append("需要登录态（loginUrl/loginCheckJs/loginUi）")
    if feats["net_api"]:
        reasons.append("JS 调用本地未实现的 java 网络 API")
    if feats["xpath"]:
        reasons.append("规则使用 @xpath:（本地未接入 XPath 引擎）")
    if feats["multi_rule"]:
        reasons.append("规则为多级规则列表（本地仅支持单级规则）")
    cap = CAP_LOCAL_OK
    if reasons:
        cap = CAP_NEEDS_WEBVIEW if feats["webview"] else CAP_NEEDS_APP
    elif feats["need_js"]:
        if js_available:
            cap = CAP_LOCAL_JS_OK
        else:
            cap = CAP_NEEDS_APP
            reasons.append("规则含 JS 但本机无 Node 运行时")
    return {"cap": cap, "reasons": reasons, "features": feats}


# ---------------------------------------------------------------- 本地后端

def _looks_json(text):
    t = (text or "").lstrip()
    return t.startswith("{") or t.startswith("[")


def _parse_json_text(text):
    """尝试解析 JSON / JSONP 响应；失败返回 None。"""
    import json
    t = (text or "").strip()
    if not t:
        return None
    if not _looks_json(t):
        # JSONP: callback({...})
        i, j = t.find("{"), t.rfind("}")
        if i <= 0 or j <= i:
            return None
        t = t[i:j + 1]
    try:
        return json.loads(t)
    except Exception:
        return None


class LocalBackend(object):
    """本地复刻后端：用本地 HTTP 会话 + 规则引擎走通四链路（纯本地，不依赖手机端）。"""

    def __init__(self, cfg=None, fetcher=None, engine=None, js_runner=None):
        self.cfg = cfg or {}
        self.js = js_runner if js_runner is not None else JsRunner()
        self.fetcher = fetcher if fetcher is not None else LocalFetcher(
            timeout=self.cfg.get("url_gate_timeout", 20),
            retries=self.cfg.get("url_gate_retries", 3))
        self.engine = engine if engine is not None else RuleEngine(self.js)

    # -- 工具
    def _rule(self, rules, key):
        v = (rules or {}).get(key)
        if isinstance(v, list):
            v = [x for x in v if isinstance(x, str)]
            return "&&".join(v) if v else ""
        return str(v or "")

    def _resolve_js_url(self, raw, env):
        """searchUrl 可能是 @js:/<js>/{{表达式}}；本地求值（能力层已保证可用）。"""
        s = str(raw or "").strip()
        if s.startswith("@js:") or s.startswith("<js>"):
            script = s[4:]
            if script.endswith("</js>"):
                script = script[:-5]
            r = self.js.run(script, env)
            return r["result"].strip() if r.get("ok") else ""
        if "{{" in s:
            s = expand_template(s, env.get("key", ""), env.get("page", 1))
        if "{{" in s:
            s = self.js.eval_template(s, env)
        return s.strip()

    def _page_ctx(self, resp, key, page):
        text = resp.get("text") or ""
        obj = _parse_json_text(text)
        ctx = {"html": text, "json": obj, "root": None, "url": resp.get("final_url", ""),
               "key": key, "page": page}
        if obj is None:
            ctx["root"] = parse_html(text)
        return ctx

    def _container_list(self, rule, ctx):
        r = str(rule or "").strip()
        if not r:
            return []
        if ctx.get("json") is not None and not r.startswith("@css:"):
            path = r[6:] if r.startswith("@json:") else r
            if not path.startswith("$") and not path.startswith("["):
                path = "$." + path.lstrip(".")
            return jsonpath_values(ctx["json"], path) or []
        if ctx.get("root") is None:
            return []
        e = r[5:] if r.startswith("@css:") else r
        if e.startswith("class."):
            e = "." + e[6:]
        elif e.startswith("tag."):
            e = e[4:]
        elif e.startswith("id."):
            e = "#" + e[3:]
        return css_select(ctx["root"], e)

    def _sub_ctx(self, item, ctx):
        base = {"url": ctx.get("url", ""), "key": ctx.get("key", ""),
                "page": ctx.get("page", 1)}
        if isinstance(item, dict) or isinstance(item, list):
            return dict(base, json=item, html="", root=None)
        if item is None or isinstance(item, str):
            # 纯标量列表项无法再下钻子字段（交由调用方按 URL 兜底或判空）
            return dict(base, json=None, html="", root=None)
        return dict(base, json=None, html="", root=item)

    def _extract(self, rule, ctx):
        vals = self.engine.eval_list(rule, ctx)
        return vals[0] if vals else ""

    def _href(self, item):
        if isinstance(item, dict):
            for k in ("url", "href", "link", "chapterUrl"):
                if item.get(k):
                    return str(item[k])
            return ""
        try:
            return str(item.attrs.get("href", ""))
        except Exception:
            return ""

    def _fatal(self, resp):
        if resp.get("kind") == "blocked":
            return "SITE_BLOCK", resp.get("error") or "访问控制/挑战页"
        if resp.get("kind") == "network":
            return "NETWORK", resp.get("error") or "连接失败"
        if resp.get("kind") == "invalid":
            return "OTHER_EXCEPTION", resp.get("error") or "URL 无效"
        return "OTHER_EXCEPTION", resp.get("error") or ("HTTP %s" % resp.get("code"))

    # -- 四链路校验
    def check(self, source, keyword="测试", page=1):
        """对单个书源执行本地四链路校验，返回结构化结论。"""
        src = source if isinstance(source, dict) else {}
        cap = local_capability(src, self.js.available)
        links = {"search": None, "detail": None, "toc": None, "content": None,
                 "rules": True, "discover_failed": False, "site": True}
        base_ret = {"supported": cap["cap"] in LOCAL_CAPS, "cap": cap, "links": links,
                    "stage": "", "error_code": "", "subtype": "", "detail": "",
                    "book_count": None, "chapter_count": None, "debug_ok": False,
                    "explore_ok": False, "blocked": False}
        if cap["cap"] not in LOCAL_CAPS:
            base_ret.update({"stage": "capability", "error_code": "NEEDS_APP",
                             "detail": "; ".join(cap["reasons"]) or cap["cap"]})
            return base_ret

        rule_search = src.get("ruleSearch") or {}
        rule_info = src.get("ruleBookInfo") or {}
        rule_toc = src.get("ruleToc") or {}
        rule_content = src.get("ruleContent") or {}
        env = {"key": keyword, "page": page, "source": str(src.get("bookSourceUrl") or ""),
               "baseUrl": str(src.get("bookSourceUrl") or "")}

        # 1) search
        su = str(src.get("searchUrl") or "").strip()
        if not su:
            links["search"] = False
            base_ret.update({"stage": "search", "error_code": "EMPTY_RESULT",
                             "detail": "搜索链接规则为空"})
            return base_ret
        surl = self._resolve_js_url(su, env)
        if surl.startswith("/"):
            # 相对搜索入口按 bookSourceUrl 补全为绝对地址（Legado S1 同口径）
            surl = self.fetcher.fetch_absolute(str(src.get("bookSourceUrl") or ""), surl)
        if not surl:
            links["search"] = False
            base_ret.update({"stage": "search", "error_code": "JS_ECMASCRIPT",
                             "detail": "searchUrl 求值为空"})
            return base_ret
        resp = self.fetcher.fetch(surl, key=keyword, page=page)
        if not resp.get("ok"):
            code, detail = self._fatal(resp)
            links["search"] = False
            if code == "SITE_BLOCK":
                links["site"] = False
            base_ret.update({"stage": "search", "error_code": code, "detail": detail,
                             "blocked": code == "SITE_BLOCK"})
            return base_ret
        sctx = self._page_ctx(resp, keyword, page)
        try:
            items = self._container_list(self._rule(rule_search, "bookList"), sctx)
        except Exception as e:
            items = []
            base_ret["detail"] = "%s: %s" % (type(e).__name__, str(e)[:120])
        book_count = len(items)
        base_ret["book_count"] = book_count
        if not items:
            links["search"] = False
            base_ret.update({"stage": "search", "error_code": "EMPTY_RESULT",
                             "subtype": "EMPTY_SEARCH",
                             "detail": base_ret["detail"] or "搜索列表为空"})
            return base_ret
        links["search"] = True
        first = items[0]
        sub = self._sub_ctx(first, sctx)
        book_url = self._extract(self._rule(rule_search, "bookUrl"), sub) or self._href(first)
        book_url = self.fetcher.fetch_absolute(resp.get("final_url") or surl, book_url)
        if not book_url:
            links["detail"] = False
            base_ret.update({"stage": "search", "error_code": "EMPTY_RESULT",
                             "subtype": "EMPTY_BOOK_URL", "detail": "bookUrl 为空"})
            return base_ret

        # 2) detail
        dresp = self.fetcher.fetch(book_url, key=keyword, page=page)
        if not dresp.get("ok"):
            code, detail = self._fatal(dresp)
            links["detail"] = False
            base_ret.update({"stage": "detail", "error_code": code, "detail": detail,
                             "blocked": code == "SITE_BLOCK"})
            return base_ret
        dctx = self._page_ctx(dresp, keyword, page)
        name_rule = self._rule(rule_info, "name")
        if name_rule and not self._extract(name_rule, dctx):
            links["detail"] = False
            base_ret.update({"stage": "detail", "error_code": "EMPTY_RESULT",
                             "subtype": "EMPTY_DETAIL", "detail": "详情 name 规则为空"})
            return base_ret
        links["detail"] = True

        # 3) toc
        turl = self._extract(self._rule(rule_info, "tocUrl"), dctx) if self._rule(rule_info, "tocUrl") else ""
        turl_abs = self.fetcher.fetch_absolute(dresp.get("final_url") or book_url, turl) if turl else \
            (dresp.get("final_url") or book_url)
        if turl_abs and turl_abs != (dresp.get("final_url") or book_url):
            tresp = self.fetcher.fetch(turl_abs, key=keyword, page=page)
            if not tresp.get("ok"):
                code, detail = self._fatal(tresp)
                links["toc"] = False
                base_ret.update({"stage": "toc", "error_code": code, "detail": detail,
                                 "blocked": code == "SITE_BLOCK"})
                return base_ret
            tctx = self._page_ctx(tresp, keyword, page)
        else:
            tresp = dresp
            tctx = dctx
        try:
            chapters = self._container_list(self._rule(rule_toc, "chapterList"), tctx)
        except Exception:
            chapters = []
        base_ret["chapter_count"] = len(chapters)
        if not chapters:
            links["toc"] = False
            base_ret.update({"stage": "toc", "error_code": "EMPTY_RESULT",
                             "detail": "目录列表为空"})
            return base_ret
        links["toc"] = True
        ch = chapters[0]
        ch_sub = self._sub_ctx(ch, tctx)
        ch_url = self._extract(self._rule(rule_toc, "chapterUrl"), ch_sub) or self._href(ch)
        ch_url = self.fetcher.fetch_absolute(tresp.get("final_url") or turl_abs, ch_url)
        if not ch_url:
            links["content"] = False
            base_ret.update({"stage": "toc", "error_code": "EMPTY_RESULT",
                             "detail": "chapterUrl 为空"})
            return base_ret

        # 4) content
        cresp = self.fetcher.fetch(ch_url, key=keyword, page=page)
        if not cresp.get("ok"):
            code, detail = self._fatal(cresp)
            links["content"] = False
            base_ret.update({"stage": "content", "error_code": code, "detail": detail,
                             "blocked": code == "SITE_BLOCK"})
            return base_ret
        cctx = self._page_ctx(cresp, keyword, page)
        content_rule = self._rule(rule_content, "content")
        content = self._extract(content_rule, cctx) if content_rule else node_text(cctx.get("root"))
        if not content:
            links["content"] = False
            base_ret.update({"stage": "content", "error_code": "EMPTY_RESULT",
                             "detail": "正文内容为空"})
            return base_ret
        links["content"] = True
        base_ret.update({"stage": "content", "error_code": "OK", "subtype": "",
                         "detail": "", "debug_ok": True})
        return base_ret

    def debug(self, source, keyword="测试", timeout=45):
        """本地诊断：与 doctor_diagnose.diagnose() 输出同构（供 fix 复验门复用）。"""
        r = self.check(source, keyword=keyword)
        links = r.get("links") or {}
        return {"stage": r.get("stage") or "unknown",
                "error_code": r.get("error_code") or "OTHER_EXCEPTION",
                "subtype": r.get("subtype") or "",
                "error_detail": r.get("detail") or "",
                "error_lines": [r.get("detail") or ""][:1] if r.get("detail") else [],
                "retryable": r.get("error_code") in ("NETWORK", "TIMEOUT", "CHANNEL_BUSY"),
                "fault_domain": _fault_domain(r.get("error_code") or "", r.get("subtype") or "",
                                              r.get("detail") or "", links),
                "blocked": bool(r.get("blocked")),
                "book_count": r.get("book_count"),
                "chapter_count": r.get("chapter_count"),
                "debug_ok": bool(r.get("debug_ok")), "explore_ok": False,
                "source_line": "", "source_line_no": None,
                "backend": "local", "links": links}


def _fault_domain(code, subtype, detail, links):
    """与 doctor_diagnose.fault_domain 对齐的最小故障域映射。"""
    if code == "OK":
        return "none"
    if code == "SITE_BLOCK":
        return "site"
    if code in ("NETWORK", "TIMEOUT"):
        return "network"
    if code in ("JS_ECMASCRIPT", "OTHER_EXCEPTION"):
        return "engine" if code == "JS_ECMASCRIPT" else "rule"
    if code == "EMPTY_RESULT":
        return "rule"
    if code == "NEEDS_APP":
        return "channel"
    return "unknown"


# ---------------------------------------------------------------- 路由与审计

class BackendRouter(object):
    """按能力门控逐源路由：local（本地）/ mcp（回退）/ unavailable（无通道）。

    mode: local | mcp | auto（默认）。auto 下：能力满足走本地，否则回退 MCP；
    审计记录逐源（cap/chosen/reason），供 fallback_plan / local_gaps / local_capabilities 落盘。
    """

    def __init__(self, mode="auto", cfg=None, local=None, mcp=None, js_available=None):
        self.mode = mode if mode in ("local", "mcp", "auto") else "auto"
        self.cfg = cfg or {}
        self.local = local if local is not None else LocalBackend(self.cfg)
        self.mcp = mcp
        if js_available is None:
            js_available = bool(getattr(getattr(self.local, "js", None), "available", False))
        self.js_available = js_available
        self.safe_mode = False
        self.safe_reason = ""
        self.records = []
        self.consistency = None

    def route(self, source):
        """返回逐源路由结论并记入审计。"""
        cap = local_capability(source, self.js_available)
        url = str((source or {}).get("bookSourceUrl") or "")
        if self.mode == "mcp":
            chosen, reason = "mcp", "显式 --backend mcp"
        elif self.mode == "local":
            chosen, reason = "local", "显式 --backend local（无论能力）"
        elif self.safe_mode:
            chosen, reason = "mcp", "一致率安全阀触发，降级回手机端 MCP：%s" % self.safe_reason
        elif cap["cap"] in LOCAL_CAPS:
            chosen, reason = "local", "本地能力满足（%s）" % cap["cap"]
        elif self.mcp is not None:
            chosen, reason = "mcp", "本地能力不足（%s）回退 MCP：%s" % (
                cap["cap"], "; ".join(cap["reasons"]))
        else:
            chosen, reason = "unavailable", "本地能力不足（%s）且未提供 MCP 通道" % cap["cap"]
        rec = {"url": url, "cap": cap["cap"], "chosen": chosen, "reason": reason,
               "reasons": cap["reasons"], "features": cap["features"]}
        self.records.append(rec)
        return rec

    # -- 审计产物（纯内存 → 可落盘）
    def audit(self):
        caps = Counter(r["cap"] for r in self.records)
        chosen = Counter(r["chosen"] for r in self.records)
        fallback = [r for r in self.records if r["chosen"] != "local"]
        gaps = [{"url": r["url"], "cap": r["cap"], "reasons": r["reasons"]}
                for r in self.records if r["cap"] not in LOCAL_CAPS]
        total = len(self.records) or 0
        caps_report = {
            "backend_mode": self.mode,
            "js_runtime": {"node": detect_node(), "available": bool(self.js_available)},
            "total": total,
            "dist": dict(caps),
            "items": [{"url": r["url"], "cap": r["cap"], "reasons": r["reasons"]}
                      for r in self.records],
        }
        fallback_report = {
            "total": total,
            "local_count": chosen.get("local", 0),
            "fallback_count": len(fallback),
            "unavailable_count": chosen.get("unavailable", 0),
            "fallback_rate": round(len(fallback) / total, 4) if total else 0.0,
            "dist": dict(chosen),
            "items": [{"url": r["url"], "cap": r["cap"], "chosen": r["chosen"],
                       "reason": r["reason"]} for r in fallback],
        }
        gaps_report = {
            "gap_count": len(gaps),
            "dist": dict(Counter(g["cap"] for g in gaps)),
            "items": gaps,
        }
        return {"local_capabilities": caps_report, "fallback_plan": fallback_report,
                "local_gaps": gaps_report}

    def write_audit(self, audit_dir):
        """把本地能力分布 / 回退清单 / 缺口台账 / 一致率报告落盘到 audit_dir。"""
        if not audit_dir:
            return []
        os.makedirs(audit_dir, exist_ok=True)
        reports = self.audit()
        out = []
        for name, payload in reports.items():
            p = os.path.join(audit_dir, name + ".json")
            dump_json(payload, p)
            out.append(p)
        if self.consistency is not None:
            p = os.path.join(audit_dir, "consistency_report.json")
            dump_json(self.consistency, p)
            out.append(p)
        return out


def consistency_report(items, threshold=CONSISTENCY_THRESHOLD):
    """一致率审计（纯函数）：items=[{url, local:{links}, mcp:{links}}] → 报告 + 安全阀结论。"""
    compared, agree, diffs = 0, 0, []
    for it in items or []:
        lo = (it.get("local") or {}).get("links")
        mc = (it.get("mcp") or {}).get("links")
        if not isinstance(lo, dict) or not isinstance(mc, dict):
            continue
        compared += 1
        keys = ("search", "detail", "toc", "content")
        bad = [k for k in keys if bool(lo.get(k)) != bool(mc.get(k))]
        if bad:
            diffs.append({"url": it.get("url"), "diff_links": bad,
                          "local": {k: lo.get(k) for k in keys},
                          "mcp": {k: mc.get(k) for k in keys}})
        else:
            agree += 1
    rate = round(agree / compared, 4) if compared else None
    safe = bool(rate is not None and rate < threshold)
    return {"compared": compared, "agree": agree, "rate": rate, "threshold": threshold,
            "safe_mode": safe, "diffs": diffs[:50],
            "verdict": ("一致率 %.1f%% 低于阈值 %.0f%%，触发安全阀：降级手机端 MCP" %
                        ((rate or 0) * 100, threshold * 100)) if safe else
                       ("一致率 %s，本地后端可放行" %
                        ("%.1f%%" % (rate * 100) if rate is not None else "未评估（无对照样本）"))}


def apply_consistency(router, report):
    """把一致率安全阀结论回写到路由器（触发后 auto 模式后续一律走 MCP）。"""
    router.consistency = report
    if report and report.get("safe_mode"):
        router.safe_mode = True
        router.safe_reason = report.get("verdict") or "一致率低于阈值"
    return router
