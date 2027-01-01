# -*- coding: utf-8 -*-
"""阶段 1：输入归一化 + 结构/规则静态校验 + 连通性预筛，产出待真机校验集合。

输入二选一：
  --in <书源.json>          本地书源集合文件
  --from-web                经 Web 服务实时批量获取手机端全部书源

输出 prefilter.json：
  DEAD_SITE        明确 404/410 → 失效，站点侧不可修
  STRUCT_INVALID   规则/JS/正则静态校验存在 error → 失效，可自动精修
  NEED_CHECK       可进入真机五链路校验（含单次连通失败与访问控制/挑战页，均不离线判死）
  SKIPPED_PRIVATE  私网/回环/元数据地址，按合规红线不抓取
另附每条源的 probe_bucket（compliance/alias/blocked/dead/transient/ok）、waf_suspected
（命中挑战页标记）与 charset_hint（GBK 等编码提示），供诊断与报告分层归因。
连通性按 host 去重探测，避免同域重复请求；单次探测失败与限流页不得直接判死站，
须交由真机四链路裁决，命中访问控制后立即停手、不盲改选择器。

用法：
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
                           note, probe_bucket, probe_url_ex)
from doctor_lint import lint_source  # noqa: E402


def host_key(url):
    """按 host 归并（同域只探测一次）。"""
    u = str(url or "").strip()
    for prefix in ("https://", "http://"):
        if u.startswith(prefix):
            rest = u[len(prefix):]
            return prefix + rest.split("/")[0]
    return u.split("/")[0]


def classify(item, probe):
    """把连通性探测结果折算成预筛分类（纯函数；单次失败不判死站）。"""
    st = probe or {}
    bucket = probe_bucket(st)
    if bucket == "compliance":
        return "SKIPPED_PRIVATE", "私网/回环/链路本地/云元数据地址，按合规红线不发起抓取"
    if bucket == "alias":
        return "NEED_CHECK", "别名/标签型 bookSourceUrl，非主机地址，交真机裁决"
    if bucket == "blocked":
        return "NEED_CHECK", "访问控制/挑战页（%s），单次探测不作死站判定，命中即停手" % (
            st.get("waf_marker") or st.get("status", ""))
    if bucket == "dead":
        return "DEAD_SITE", st.get("status", "HTTP_404")
    if item.get("lint_errors"):
        return "STRUCT_INVALID", "静态校验错误 %d 项" % len(item["lint_errors"])
    if bucket == "transient":
        return "NEED_CHECK", "单次连通失败（%s），证据不足，交真机四链路裁决" % st.get("status", "CONN_FAIL")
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

    # 连通性预筛：按 host 去重
    hosts = {}
    for x in items:
        hosts.setdefault(host_key(x["url"]), x["url"])
    host_res = {}
    with ThreadPoolExecutor(max_workers=max(1, cfg["connect_workers"])) as ex:
        futs = {ex.submit(probe_url_ex, url, cfg["connect_timeout"]): h for h, url in hosts.items()}
        for i, f in enumerate(as_completed(futs), 1):
            h = futs[f]
            try:
                host_res[h] = f.result()
            except Exception as e:
                host_res[h] = {"status": "CONN_FAIL_" + type(e).__name__, "code": None,
                               "waf_marker": None, "charset_hint": ""}
            if i % 200 == 0 or i == len(futs):
                note("PROBE %d/%d (hosts=%d)" % (i, len(futs), len(hosts)))

    conn = {}
    for x in items:
        h = host_key(x["url"])
        res = host_res.get(h, {})
        x["host"] = h
        x["probe_bucket"] = probe_bucket(res)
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
               "waf_suspected": sum(1 for x in items if x["waf_suspected"]),
               "charset_hint_dist": dict(Counter(x["charset_hint"] for x in items if x["charset_hint"])),
               "items": items}, args.out)
    note("PREFILTER_DONE %s waf=%d" % (dict(Counter(x["class"] for x in items)),
                                        sum(1 for x in items if x["waf_suspected"])))


if __name__ == "__main__":
    main()
