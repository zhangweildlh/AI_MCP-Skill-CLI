# -*- coding: utf-8 -*-
"""失效容器全覆盖规则与判据（唯一权威定义，纯标准库，不依赖手机端在线）。

分层覆盖：
- L0 容器结构层：容器配置字段（启用、分类快照、标题、分组、主键归属、style/listCount）
- L1 书源与主键层：主键协议、App 内存在性、启用状态、exploreUrl、ruleExplore
- L2 站点连通层：HTTP 404/410、403/429、5xx、DNS/连接重置/超时/SSL
- L3 真机发现层：debug_source 书籍总数、多入口复测 retry、check_source 批量校验
- L4 稳定性与可修性层：多轮复测一致性、保护集、瞬时失败退避、修复动作与复验门

设计原则（多条生态证据交叉收敛）：
- 导入侧严于删除侧：导入是新写入，拒绝一切失效与未验证源；
- 删除侧保护已验证结论与证据不足项，不把测不了写成源死了；
- 真机 debug_source 为唯一交付门，本地连通性只作证据不作最终裁决；
- 不绕过登录、验证码、付费墙、Cloudflare 等合规边界。
"""
from collections import Counter

PRUNE_ACTIONS = {"DEAD_LINK", "DEAD_NET", "INVALID_RULE"}
UNFIXABLE_REASONS = {"NETWORK_RESET", "ERROR_PAGE", "EMPTY_DOWNLOAD_LINK",
                     "BAD_URL_SCHEME", "LOGIN_REQUIRED"}
# 明确网络死类（连接层重置/拒绝/SSL/DNS），区别于「证据不足 / 站点侧不可修 / 鉴权」
NET_DEAD_HTTP_CODES = ("NET_RESET", "NET_SSL", "NET_DNS")
# 不可自动剔除的站点侧不可修与合规边界原因码（网络重置单列，须多轮稳定证据）
PRESERVE_REASONS = (UNFIXABLE_REASONS - {"NETWORK_RESET"}) | {"WAF_BLOCK"}
AUTH_MARKERS = ("need_login", "login_required", "需要登录", "验证码", "captcha",
                "cloudflare", "cf 盾", "cf盾", "5 秒盾", "paywall", "付费墙")
RATE_MARKERS = ("搜索间隔", "频繁请求", "429", "冷却", "rate_limit")

# 失效细分码 → 所属层 → 默认可修性 → 默认修复动作
FAILURE_TAXONOMY = {
    "OK":                        ("OK", "REPAIRABLE", "KEEP"),
    "CONTAINER_DISABLED":        ("L0", "REPAIRABLE", "UPDATE_CONTAINER_META"),
    "CONTAINER_NO_KIND":         ("L0", "REPAIRABLE", "REBUILD_DYNAMIC"),
    "CONTAINER_NO_TITLE":        ("L0", "REPAIRABLE", "UPDATE_CONTAINER_META"),
    "CONTAINER_NO_GROUP":        ("L0", "REPAIRABLE", "UPDATE_CONTAINER_META"),
    "CONTAINER_SOURCE_MISMATCH": ("L0", "REPAIRABLE", "REBUILD_DYNAMIC"),
    "CONTAINER_KIND_INVALID":    ("L0", "REPAIRABLE", "REBUILD_DYNAMIC"),
    "SOURCE_NOT_FOUND":          ("L1", "NOT_REPAIRABLE", "PRUNE"),
    "SOURCE_DISABLED":           ("L1", "REPAIRABLE", "HOLD"),
    "EXPLORE_DISABLED":          ("L1", "REPAIRABLE", "HOLD"),
    "EXPLORE_EMPTY":             ("L1", "REPAIRABLE", "HOLD"),
    "EXPLORE_FORMAT_FAIL":       ("L1", "REPAIRABLE", "REFINE_RULE"),
    "RULE_INVALID":              ("L1", "REPAIRABLE", "REFINE_RULE"),
    "PK_NON_HTTP":               ("L1", "NOT_REPAIRABLE", "HOLD"),
    "HTTP_404":                  ("L2", "NOT_REPAIRABLE", "PRUNE"),
    "HTTP_410":                  ("L2", "NOT_REPAIRABLE", "PRUNE"),
    "HTTP_403":                  ("L2", "UNTESTED", "AUTH_MANUAL_HOLD"),
    "HTTP_429":                  ("L2", "UNTESTED", "HOLD"),
    "HTTP_5XX":                  ("L2", "UNTESTED", "HOLD"),
    "NET_RESET":                 ("L2", "NOT_REPAIRABLE", "PRUNE"),
    "NET_TIMEOUT":               ("L2", "UNTESTED", "HOLD"),
    "NET_SSL":                   ("L2", "NOT_REPAIRABLE", "PRUNE"),
    "NET_DNS":                   ("L2", "NOT_REPAIRABLE", "PRUNE"),
    "NET_OTHER":                 ("L2", "UNTESTED", "HOLD"),
    "AUTH_REQUIRED":             ("L3", "NOT_REPAIRABLE", "AUTH_MANUAL_HOLD"),
    "RATE_LIMITED":              ("L3", "UNTESTED", "HOLD"),
    "JS_EVAL_FAIL":              ("L3", "REPAIRABLE", "REFINE_RULE"),
    "NO_KIND_URL":               ("L3", "REPAIRABLE", "REFINE_RULE"),
    "DEBUG_ZERO_BOOKS":          ("L3", "REPAIRABLE", "REFINE_RULE"),
    "ENTRY_MISMATCH":            ("L3", "REPAIRABLE", "REORDER_ENTRY"),
    "UNTESTED":                  ("L4", "UNTESTED", "HOLD"),
}


def is_http_source_key(url):
    """仅 http(s) 主键可作为 list_explore_containers 的 search 精确条件。"""
    return str(url or "").strip().startswith(("http://", "https://"))


def load_verdict_indexes(detect=None, retry=None, connectivity=None, check=None):
    """把 detect / retry / connectivity / check_source 结果归一成 {url: dict} 索引。"""
    def _idx(data, key="url"):
        if not data:
            return {}
        if isinstance(data, dict):
            if "all" in data and isinstance(data["all"], dict):
                return {str(k): (v if isinstance(v, dict) else {}) for k, v in data["all"].items()}
            if "bad" in data and isinstance(data["bad"], dict):
                return {str(k): {"check_bad": str(v)} for k, v in data["bad"].items()}
            if "data" in data and isinstance(data["data"], list):
                data = data["data"]
            else:
                return {str(k): (v if isinstance(v, dict) else {}) for k, v in data.items()}
        out = {}
        for r in data:
            if isinstance(r, dict) and r.get(key):
                out[str(r[key])] = r
        return out
    return (_idx(detect), _idx(retry), _idx(connectivity), _idx(check))


def classify_http(conn_entry):
    """HTTP 连通层细分码（纯证据分类，不直接决定删除）。"""
    c = conn_entry or {}
    code = c.get("code")
    st = str(c.get("status") or "")
    if code == 404 or st == "HTTP_404":
        return "HTTP_404"
    if code == 410 or st == "HTTP_410":
        return "HTTP_410"
    if code == 403 or st == "HTTP_403":
        return "HTTP_403"
    if code == 429 or st == "HTTP_429":
        return "HTTP_429"
    if isinstance(code, int) and 500 <= code < 600:
        return "HTTP_5XX"
    if code is None and st:
        if "ConnectionReset" in st or "ConnectionRefused" in st or "RemoteDisconnected" in st:
            return "NET_RESET"
        if "Timeout" in st or "timed out" in st:
            return "NET_TIMEOUT"
        if "SSLError" in st or "Cert" in st:
            return "NET_SSL"
        if "GAIService" in st or "socket.gaierror" in st or "DNS" in st:
            return "NET_DNS"
        return "NET_OTHER"
    if code is not None:
        return "OK"
    return "UNTESTED"


def classify_container_fields(container, expected_url=None, source_state=None):
    """L0 容器字段层 + L1 书源层缺陷清单，返回 [(code, detail)]。"""
    c = container or {}
    bad = []
    enabled = c.get("enabled")
    if enabled is False or str(enabled).strip().lower() in ("false", "0", "no"):
        bad.append(("CONTAINER_DISABLED", "enabled=%s" % enabled))
    kind_url = str(c.get("kindUrl") or "").strip()
    kind_urls = str(c.get("kindUrls") or "").strip()
    if not kind_url and not kind_urls:
        bad.append(("CONTAINER_NO_KIND", "kindUrl 与 kindUrls 均为空"))
    if kind_url.startswith("javascript:") or kind_urls.startswith("javascript:"):
        bad.append(("CONTAINER_KIND_INVALID", "分类入口含 javascript: 协议"))
    if not str(c.get("title") or "").strip() and not str(c.get("kindTitle") or "").strip():
        bad.append(("CONTAINER_NO_TITLE", "标题与分类名均为空"))
    cu = str(c.get("sourceUrl") or "").strip()
    if expected_url and cu and cu != expected_url:
        bad.append(("CONTAINER_SOURCE_MISMATCH", "容器 sourceUrl=%s" % cu))
    s = source_state or {}
    # 书源侧证据三态：missing=True 确认缺失；missing=None 未知（未提供实时快照，不下判据）；
    # 其余（含缺省键且字典非空）视为已确认存在并逐项检查字段。
    if not s:
        missing_flag = None
    elif "missing" in s:
        missing_flag = s.get("missing")
    else:
        missing_flag = False
    if missing_flag is True:
        bad.append(("SOURCE_NOT_FOUND", "App 内无该书源"))
    elif missing_flag is None:
        pass
    else:
        if s.get("enabled") is False:
            bad.append(("SOURCE_DISABLED", "书源已禁用"))
        if s.get("enabledExplore") is False:
            bad.append(("EXPLORE_DISABLED", "书源发现已禁用"))
        eu = str(s.get("exploreUrl") or "").strip()
        if not eu:
            bad.append(("EXPLORE_EMPTY", "exploreUrl 为空"))
        elif eu.startswith("@js:") or eu.startswith("<js>"):
            pass
        else:
            try:
                import json
                arr = json.loads(eu)
                if not isinstance(arr, list) or not arr:
                    bad.append(("EXPLORE_FORMAT_FAIL", "exploreUrl JSON 数组为空或格式错误"))
            except Exception:
                if "::" not in eu:
                    bad.append(("EXPLORE_FORMAT_FAIL", "exploreUrl 不是 JSON 数组或 标题::URL"))
        rule = s.get("ruleExplore")
        if rule is not None and not (("bookList" in str(rule)) if not isinstance(rule, dict) else bool(str(rule.get("bookList") or "").strip())):
            bad.append(("RULE_INVALID", "ruleExplore 缺少 bookList"))
    return bad


def container_prune_verdict(url, detect, retry, conn):
    """删除侧交叉判据：保护集优先，证据不足与站点侧不可修一律保留。
    与 SKILL.md §4.1/§4.3 及 references/容器准入剔除与五层判据.md §1.1/§3 同口径：
    - 明确死链（HTTP 404/410）→ DEAD_LINK；
    - 明确网络死（连接重置/拒绝/SSL/DNS 或 NETWORK_RESET）→ DEAD_NET，
      仍须上层多轮稳定性收敛后才允许剔除；
    - 实测失败或无入口且复测未通过 → INVALID_RULE；
    - 未判定、鉴权/验证码/付费墙、错误页、空下载链接、缺协议等站点侧不可修 → UNTESTED 保留。
    返回 (action, reason, evidence)；
    action ∈ KEEP / DEAD_LINK / DEAD_NET / INVALID_RULE / UNTESTED。
    """
    d = detect.get(url, {}) or {}
    r = retry.get(url, {}) or {}
    c = conn.get(url, {}) or {}
    code = c.get("code")
    st = c.get("status", "")
    d_status = d.get("status", "NOT_TESTED")
    d_reason = d.get("reason", "")
    r_status = r.get("retry_status", "")
    r_reasons = r.get("retry_reasons", []) or []
    ev = {"http": st, "detect": d_status, "detect_reason": d_reason,
          "retry": r_status, "retry_reasons": r_reasons}

    # 实测通过一律保护，避免网络波动误删
    if d_status == "PASS" or r_status == "PASS_BY_REORDER":
        return "KEEP", "VERIFIED_PASS", ev
    if code in (404, 410):
        return "DEAD_LINK", "HTTP_%d" % code, ev
    # 站点侧不可修 / 鉴权 / 合规边界：标注保留，不写成规则失效或网络死
    if d_reason in PRESERVE_REASONS or any(x in PRESERVE_REASONS for x in r_reasons):
        return "UNTESTED", "UNFIXABLE_OR_AUTH", ev
    net_dead = (classify_http(c) in NET_DEAD_HTTP_CODES or d_reason == "NETWORK_RESET"
                or "NETWORK_RESET" in r_reasons)
    if net_dead:
        return "DEAD_NET", st or d_reason or "NET_DEAD", ev
    if d_status in ("FAIL", "NO_KIND_URL") and r_status != "PASS_BY_REORDER":
        return "INVALID_RULE", "DETECT_" + d_status, ev
    return "UNTESTED", "INSUFFICIENT_EVIDENCE", ev


def container_admission_verdict(url, detect, retry, conn):
    """导入侧准入判据（严于删除侧）：仅经验证通过且无明确失效信号才准入。
    返回 (ADMIT / REJECT, reason, evidence)。
    """
    if not is_http_source_key(url):
        return "REJECT", "INVALID_PK", {"url": url}
    c = conn.get(url, {})
    code = c.get("code")
    st = c.get("status", "")
    if code in (404, 410):
        return "REJECT", "DEAD_LINK:HTTP_%d" % code, {
            "http": st, "detect": (detect.get(url, {}) or {}).get("status", "NOT_TESTED")}
    action, reason, ev = container_prune_verdict(url, detect, retry, conn)
    if action == "KEEP":
        return "ADMIT", "VERIFIED_PASS", ev
    return "REJECT", action + ":" + reason, ev


def existing_container_recheck_plan(urls, cov, detect, retry, conn, container_group="", has_group_fn=None):
    """基于既有容器精确覆盖矩阵生成复查/剔除计划。
    has_group_fn 由调用方注入（避免循环依赖），缺省按逗号分隔精确匹配。
    """
    if has_group_fn is None:
        def has_group_fn(group_name, group):
            if not group:
                return True
            parts = [p.strip() for p in str(group_name or "").replace("，", ",").split(",") if p.strip()]
            return group in parts
    rows, to_delete = [], []
    for u in urls:
        cs = cov.get(u, [])
        if not cs:
            continue
        targets = [c for c in cs
                   if not container_group or has_group_fn(c.get("groupName"), container_group)]
        if not targets:
            continue
        action, reason, ev = container_prune_verdict(u, detect, retry, conn)
        rows.append({"url": u, "action": action, "reason": reason,
                     "container_ids": [c.get("id") for c in targets],
                     "groupNames": [c.get("groupName") for c in targets],
                     "evidence": ev})
        if action in PRUNE_ACTIONS:
            for c in targets:
                to_delete.append({"id": c.get("id"), "url": u,
                                  "groupName": c.get("groupName"),
                                  "action": action, "reason": reason})
    return {"rows": rows, "to_delete": to_delete,
            "verdict_dist": dict(Counter(r["action"] for r in rows))}


def stability_verdict(observations):
    """多轮观测稳定性判定：只有稳定失效才允许剔除，瞬时失败一律 HOLD。
    observations ∈ {"PASS", "DEAD", "UNTESTED"} 列表。
    """
    obs = [o for o in (observations or []) if o]
    if not obs:
        return "UNTESTED", "NO_OBSERVATION"
    if "PASS" in obs and "DEAD" in obs:
        return "CONFLICT", "PASS_AND_DEAD_COEXIST"
    if all(o == "PASS" for o in obs):
        return "STABLE_OK", "ALL_ROUNDS_PASS"
    if all(o == "DEAD" for o in obs) and len(obs) >= 2:
        return "STABLE_DEAD", "ALL_ROUNDS_DEAD"
    if "DEAD" in obs:
        return "TRANSIENT", "SINGLE_ROUND_DEAD"
    return "UNTESTED", "NO_DECISIVE_EVIDENCE"


def diagnose_container(url, container, detect, retry, conn, check=None,
                       source_state=None, observations=None, container_group=""):
    """单容器全覆盖诊断，返回统一结构（技术字段，不输出书名或正文）。"""
    d = detect.get(url, {}) or {}
    r = retry.get(url, {}) or {}
    c = conn.get(url, {}) or {}
    ck = check.get(url, {}) or {}
    d_status = d.get("status", "NOT_TESTED")
    d_reason = str(d.get("reason") or "")
    r_status = r.get("retry_status", "")
    r_reasons = r.get("retry_reasons") or []
    ck_bad = str(ck.get("check_bad") or "")
    http_code = classify_http(c)
    http_status = str(c.get("status") or "")

    # 保护集：实测通过或入口重排通过，不推翻已验证结论
    verified = d_status == "PASS" or r_status == "PASS_BY_REORDER"
    codes = []
    if container_group and not str(container.get("groupName") or "").strip():
        codes.append("CONTAINER_NO_GROUP")
    codes.extend(code for code, _ in classify_container_fields(container, url, source_state))
    codes = list(dict.fromkeys(codes))

    if verified:
        stability, stab_reason = "STABLE_OK", "VERIFIED_PASS"
    else:
        stability, stab_reason = stability_verdict(observations)
        if stability == "UNTESTED":
            stability, stab_reason = stability_verdict(
                ["DEAD" if http_code in ("HTTP_404", "HTTP_410", "NET_RESET", "NET_SSL", "NET_DNS")
                 or d_status in ("FAIL", "NO_KIND_URL") else "UNTESTED"])

    # 综合失效码优先级：合规边界 > 容器结构/书源层 > HTTP 明确死链 > 真机规则失效 > 网络层
    if any(m in (d_reason + " " + ck_bad + " " + " ".join(r_reasons)).lower() for m in AUTH_MARKERS):
        codes.append("AUTH_REQUIRED")
    elif any(m in (d_reason + " " + ck_bad + " " + " ".join(r_reasons)).lower() for m in RATE_MARKERS) or http_code == "HTTP_429":
        codes.append("RATE_LIMITED")

    if http_code in ("HTTP_404", "HTTP_410", "NET_RESET", "NET_SSL", "NET_DNS"):
        codes.append(http_code)
    elif http_code in ("HTTP_403", "HTTP_429", "HTTP_5XX", "NET_TIMEOUT", "NET_OTHER"):
        codes.append(http_code)

    if r_status == "PASS_BY_REORDER":
        codes.append("ENTRY_MISMATCH")
    elif d_status == "NO_KIND_URL":
        codes.append("NO_KIND_URL")
    elif r_status == "STILL_FAIL" and d_status == "NO_RESULT":
        codes.append("DEBUG_ZERO_BOOKS")
    elif d_status == "FAIL":
        codes.append("DEBUG_ZERO_BOOKS")

    codes = list(dict.fromkeys(codes))
    stable_dead = next((c for c in codes
                        if c in ("HTTP_404", "HTTP_410", "NET_RESET", "NET_SSL",
                                 "NET_DNS", "NET_OTHER")), None)
    if verified:
        primary = "OK"
    elif stability == "STABLE_DEAD" and stable_dead:
        # 多轮一致的站点/网络死链优先于规则缺失：站点都打不开，修规则无意义
        primary = stable_dead
    else:
        primary = codes[0] if codes else "UNTESTED"

    layer, repairable, action = FAILURE_TAXONOMY.get(primary, ("L4", "UNTESTED", "HOLD"))
    # 稳定性收敛：瞬时失败或证据冲突一律不判死，降级为 HOLD
    if stability in ("TRANSIENT", "CONFLICT", "UNTESTED") and action == "PRUNE":
        repairable, action = "UNTESTED", "HOLD"
    if stability == "STABLE_DEAD" and primary in ("HTTP_404", "HTTP_410", "NET_RESET",
                                                  "NET_SSL", "NET_DNS", "NET_OTHER"):
        repairable, action = "NOT_REPAIRABLE", "PRUNE"
    if primary == "OK":
        layer, repairable, action = "OK", "REPAIRABLE", "KEEP"

    confidence = "HIGH" if (verified or stability in ("STABLE_OK", "STABLE_DEAD")) else (
        "MEDIUM" if stability == "CONFLICT" else "LOW")
    return {
        "id": container.get("id"),
        "url": url,
        "groupName": container.get("groupName"),
        "enabled": container.get("enabled"),
        "kindTitle": container.get("kindTitle"),
        "kindUrl": container.get("kindUrl"),
        "failure_code": primary,
        "failure_codes": codes,
        "failure_layer": layer,
        "stability": stability,
        "stability_reason": stab_reason,
        "repairable": repairable,
        "repair_action": action,
        "confidence": confidence,
        "evidence": {
            "detect": d_status, "detect_reason": d_reason,
            "retry": r_status, "retry_reasons": r_reasons,
            "http": http_status, "http_code": c.get("code"),
            "check_bad": ck_bad,
            "container_fields": [{"code": x, "detail": y} for x, y in
                                 classify_container_fields(container, url, source_state)],
        },
    }
