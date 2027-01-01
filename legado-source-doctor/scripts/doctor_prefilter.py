# -*- coding: utf-8 -*-
"""阶段 1：输入归一化 + 结构/规则静态校验 + 书源 URL 可达性门控，产出待真机校验集合。

输入二选一：
  --in <书源.json>          本地书源集合文件
  --from-web                经 Web 服务实时批量获取手机端全部书源

输出 prefilter.json：
  DEAD_SITE        书源 URL 不可达/访问失败（连接层失败、非 2xx、访问控制/挑战页）→ 失效书源，
                   按口径直接判失效，不再验证、不再精修（url_gate=URL_UNREACHABLE_SKIPPED）
  STRUCT_INVALID   规则/JS/正则静态校验存在 error → 失效，可自动精修
  NEED_CHECK       书源 URL 可达且无静态错误，进入真机五链路校验
  SKIPPED_PRIVATE  私网/回环/元数据地址，按合规红线不抓取
另附每条源的 probe_bucket（compliance/alias/blocked/dead/transient/ok）、url_gate
（URL_REACHABLE / URL_UNREACHABLE_SKIPPED / ALIAS_LABEL_SKIPPED / PRIVATE_SKIPPED）、
waf_suspected（命中挑战页标记）与 charset_hint（GBK 等编码提示），供诊断与报告分层归因。
连通性按 host 去重探测（同域只探一次），失败按 url_gate_retries 最多复核 3 轮（默认每轮超时
url_gate_timeout=20s），仍失败即判 DEAD_SITE；命中访问控制/挑战页不重试、不绕过。

用例：
  python doctor_prefilter.py --in sources.json --out prefilter.json --lint-out lint.json
  python doctor_prefilter.py --from-web --out prefilter.json
"""
import argparse
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (LegadoWeb, dump_json, ensure_services, load_config, load_json,  # noqa: E402
                           note, probe_bucket, probe_url_ex, url_access_status,
                           url_gate_verdict)
from doctor_lint import lint_source  # noqa: E402


def host_key(url):
    """按 host 归并（同域只探测一次）。"""
    u = str(url or "").strip()
    for prefix in ("https://", "http://"):
        if u.startswith(prefix):
            rest = u[len(prefix):]
            return prefix + rest.split("/")[0]
    return u.split("/")[0]


def probe_host(url, timeout=10, attempts=1):
    """单 host 连通性探测（最多 attempts 轮复核），返回 (probe, 尝试次数)。

    仅对「unreachable」重试；命中访问控制/挑战页（blocked）不重试、不绕过。
    """
    res = probe_url_ex(url, timeout)
    n = 1
    while n < max(1, attempts) and url_access_status(res) == "unreachable":
        res = probe_url_ex(url, timeout)
        n += 1
    return res, n


def classify(item, probe):
    """把书源 URL 可达性探测结果折算成预筛分类（纯函数）。

    口径：书源 URL（bookSourceUrl）不可达/访问失败（连接层失败、非 2xx、访问控制/
    挑战页）一律直接判 DEAD_SITE（失效书源），不再验证、不再精修；别名标签与合规
    排除地址例外。
    """
    gate = url_gate_verdict(probe)
    if gate["gate"] == "PRIVATE_SKIPPED":
        return "SKIPPED_PRIVATE", gate["reason"]
    if gate["gate"] == "ALIAS_LABEL_SKIPPED":
        return "NEED_CHECK", gate["reason"]
    if gate["unreachable"]:
        return "DEAD_SITE", gate["reason"]
    if item.get("lint_errors"):
        return "STRUCT_INVALID", "静态校验错误 %d 项" % len(item["lint_errors"])
    return "NEED_CHECK", ""


def _rank_update(value):
    """把 lastUpdateTime 归一为可比较排序键，兼容数字时间戳与字符串时间。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (1, float(value), "")
    return (0, 0.0, str(value or ""))


def main():
    p = argparse.ArgumentParser(description="书源预筛：归一化 + 静态校验 + 连通性")
    p.add_argument("--in", dest="inp", help="本地书源集合 JSON")
    p.add_argument("--from-web", action="store_true", help="从手机端 Web 服务实时拉取全量书源")
    p.add_argument("--out", required=True)
    p.add_argument("--lint-out", default="", help="静态校验明细输出路径")
    p.add_argument("--config", default=None)
    p.add_argument("--web-url", default=None)
    p.add_argument("--connect-workers", type=int, default=None)
    p.add_argument("--connect-timeout", type=int, default=None)
    p.add_argument("--url-gate-timeout", type=int, default=None,
                   help="书源 URL 可达性门控单次探测超时（秒，默认 20）")
    p.add_argument("--url-gate-retries", type=int, default=None,
                   help="书源 URL 可达性门控单 host 最多尝试轮数（默认 3，仍失败即判失效书源）")
    args = p.parse_args()

    cfg = load_config(args)
    if args.from_web:
        ensure_services(cfg, need_web=True)
        sources = LegadoWeb(cfg).get_book_sources()
        note("WEB_SOURCES", len(sources))
    else:
        if not args.inp:
            raise SystemExit("需指定 --in 或 --from-web")
        sources = load_json(args.inp)
        if isinstance(sources, dict):
            sources = sources.get("data") or sources.get("sources") or []
    sources = [s for s in sources if isinstance(s, dict)]

    # 主键去重：启用 > 注释全 > 分组多 > 更新新
    best = {}
    for s in sources:
        u = str(s.get("bookSourceUrl") or "").strip()
        if not u:
            continue
        rank = (bool(s.get("enabled")), len(str(s.get("bookSourceComment") or "")),
                len(str(s.get("bookSourceGroup") or "").split(",")),
                _rank_update(s.get("lastUpdateTime")))
        if u not in best or rank > best[u][0]:
            best[u] = (rank, s)
    unique = [v[1] for v in best.values()]
    dup = len(sources) - len(unique)
    note("INPUT total=%d unique=%d duplicate=%d" % (len(sources), len(unique), dup))

    lint_items, items = [], []
    for s in unique:
        errors, warnings = lint_source(s)
        u = str(s.get("bookSourceUrl") or "").strip()
        lint_items.append({"url": u, "errors": errors, "warnings": warnings,
                           "blocking": bool(errors)})
        items.append({"url": u, "lint_errors": errors, "lint_warnings": warnings})
    if args.lint_out:
        dump_json({"total": len(lint_items), "items": lint_items}, args.lint_out)

    # 书源 URL 可达性门控：按 host 去重，失败按 url_gate_retries 最多复核 3 轮
    hosts = {}
    for x in items:
        hosts.setdefault(host_key(x["url"]), x["url"])
    host_res, host_attempts = {}, {}
    attempts = max(1, cfg["url_gate_retries"])
    with ThreadPoolExecutor(max_workers=max(1, cfg["connect_workers"])) as ex:
        futs = {ex.submit(probe_host, url, cfg["url_gate_timeout"], attempts): h
                for h, url in hosts.items()}
        for i, f in enumerate(as_completed(futs), 1):
            h = futs[f]
            try:
                res, n = f.result()
            except Exception as e:
                res, n = {"status": "CONN_FAIL_" + type(e).__name__, "code": None,
                          "waf_marker": None, "charset_hint": ""}, attempts
            host_res[h] = res
            host_attempts[h] = n
            if i % 200 == 0 or i == len(futs):
                note("PROBE %d/%d (hosts=%d attempts=%d)" % (i, len(futs), len(hosts), attempts))

    conn = {}
    for x in items:
        h = host_key(x["url"])
        res = host_res.get(h, {})
        x["host"] = h
        x["probe_bucket"] = probe_bucket(res)
        x["url_gate"] = url_gate_verdict(res)["gate"]
        x["probe_attempts"] = host_attempts.get(h, 1)
        x["waf_suspected"] = bool(res.get("waf_marker"))
        x["waf_marker"] = res.get("waf_marker") or ""
        x["charset_hint"] = res.get("charset_hint") or ""
        cls, reason = classify(x, res)
        x["class"] = cls
        x["reason"] = reason
        conn[x["url"]] = res

    dump_json({"input_total": len(sources), "unique_total": len(unique), "duplicate": dup,
               "connectivity": conn,
               "host_probe_count": len(hosts),
               "class_dist": dict(Counter(x["class"] for x in items)),
               "url_gate_dist": dict(Counter(x["url_gate"] for x in items)),
               "probe_attempts_dist": dict(Counter(x["probe_attempts"] for x in items)),
               "waf_suspected": sum(1 for x in items if x["waf_suspected"]),
               "charset_hint_dist": dict(Counter(x["charset_hint"] for x in items if x["charset_hint"])),
               "items": items}, args.out)
    note("PREFILTER_DONE %s waf=%d gate=%s" % (
        dict(Counter(x["class"] for x in items)),
        sum(1 for x in items if x["waf_suspected"]),
        dict(Counter(x["url_gate"] for x in items))))


if __name__ == "__main__":
    main()
