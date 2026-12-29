# -*- coding: utf-8 -*-
"""阶段 1：输入归一化 + 结构/规则静态校验 + 连通性预筛，产出待真机校验集合。

输入二选一：
  --in <书源.json>          本地书源集合文件
  --from-web                经 Web 服务实时批量获取手机端全部书源

输出 prefilter.json：
  DEAD_SITE        网络不可达（404/410/连接失败）→ 失效，站点侧不可修
  STRUCT_INVALID   规则/JS/正则静态校验存在 error → 失效，可自动精修
  NEED_CHECK       结构与连通性正常 → 进入真机五链路校验
  DUPLICATE        主键重复（按 bookSourceUrl 去重时保留项）→ 标记不单独计入

用法：
  python doctor_prefilter.py --in sources.json --out prefilter.json --lint-out lint.json
  python doctor_prefilter.py --from-web --out prefilter.json
"""
import argparse
import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (LegadoWeb, dump_json, ensure_services, load_config, load_json,  # noqa: E402
                           note, probe_url)
from doctor_lint import lint_source  # noqa: E402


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
                len(str(s.get("bookSourceGroup") or "").split(",")), s.get("lastUpdateTime") or 0)
        if u not in best or rank > best[u][0]:
            best[u] = (rank, s)
    unique = [v[1] for v in best.values()]
    dup = len(sources) - len(unique)
    note("INPUT total=%d unique=%d duplicate=%d" % (len(sources), len(unique), dup))

    lint_items, items = [], []
    for s in unique:
        errors, warnings = lint_source(s)
        u = str(s.get("bookSourceUrl") or "").strip()
        lint_items.append({"url": u, "errors": errors, "warnings": warnings})
        items.append({"url": u, "source": s, "lint_errors": errors, "lint_warnings": warnings})
    if args.lint_out:
        dump_json({"total": len(lint_items), "items": lint_items}, args.lint_out)

    # 连通性预筛
    urls = [x["url"] for x in items]
    conn = {}
    with ThreadPoolExecutor(max_workers=max(1, cfg["connect_workers"])) as ex:
        futs = {ex.submit(probe_url, u, cfg["connect_timeout"]): u for u in urls}
        for i, f in enumerate(as_completed(futs), 1):
            u, st, code = f.result()
            conn[u] = {"status": st, "code": code}
            if i % 200 == 0 or i == len(futs):
                note("PROBE %d/%d" % (i, len(futs)))

    for x in items:
        st = conn.get(x["url"], {})
        code = st.get("code")
        if st.get("status") == "SKIPPED_PRIVATE_ADDRESS":
            x["class"] = "SKIPPED_PRIVATE"
            x["reason"] = "私网/回环/链路本地/云元数据地址，按合规红线不发起抓取"
        elif code in (404, 410) or code is None:
            x["class"] = "DEAD_SITE"
            x["reason"] = st.get("status", "CONN_FAIL")
        elif x["lint_errors"]:
            x["class"] = "STRUCT_INVALID"
            x["reason"] = "静态校验错误 %d 项" % len(x["lint_errors"])
        else:
            x["class"] = "NEED_CHECK"
            x["reason"] = ""
        x.pop("source", None)
    dump_json({"input_total": len(sources), "unique_total": len(unique), "duplicate": dup,
               "connectivity": conn,
               "class_dist": dict(Counter(x["class"] for x in items)),
               "items": items}, args.out)
    note("PREFILTER_DONE %s" % dict(Counter(x["class"] for x in items)))


if __name__ == "__main__":
    main()
