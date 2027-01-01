# -*- coding: utf-8 -*-
"""把浏览器取证派生候选并入探测候选池，形成证据→决策链闭环（纯本地、零外部依赖）。

输入：
  --in       probe_dom / retry 产出的 candidates.json（列表）
  --browser  browser_probe.py --mode consume 产出的 candidates_from_browser.json（列表）
  --out      candidates_merged.json（供 refine.py --in 消费）

合并契约：
- 按书源 url 精确对齐；浏览器候选追加到目标源的 extra_candidates（与
  refine.dedupe_candidates 的候选池契约一致），不覆盖自动派生 candidates；
- 按 JSON 归一化去重；仅接收含 bookList 的结构候选；
- 命中访问控制/空壳（compliance_blocked 或 render_kind=blocked_or_empty）的源不并入；
- browser 文件缺失时原样透传 candidates.json 并打印 BROWSER_EVIDENCE_MISSING（退出码 0），
  保证编排链路不因第三观测点未启用而中断；若取证目录含 _drive_unavailable 哨兵则额外
  打印 BROWSER_EVIDENCE_DEGRADED，显式区分「取证已降级」与「正常无候选」。
"""
import argparse
import json
import os

from common import dump_json, load_json, note
from browser_probe import DRIVE_UNAVAILABLE_FLAG


def merge_rows(rows, browser_rows):
    """纯函数：返回 (合并后候选列表, 统计字典)。"""
    out = json.loads(json.dumps(rows if isinstance(rows, list) else []))
    bmap = {}
    for r in (browser_rows or []):
        if isinstance(r, dict) and r.get("url"):
            bmap[str(r["url"])] = r
    matched, added = 0, 0
    for rec in out:
        if not isinstance(rec, dict):
            continue
        b = bmap.get(str(rec.get("url")))
        if not b or b.get("compliance_blocked") or b.get("render_kind") == "blocked_or_empty":
            continue
        cands = [c for c in (b.get("candidates") or [])
                 if isinstance(c, dict) and str(c.get("bookList") or "").strip()]
        if not cands:
            continue
        extra = list(rec.get("extra_candidates") or [])
        seen = {json.dumps(c, ensure_ascii=False, sort_keys=True)
                for c in (list(rec.get("candidates") or []) + extra)}
        n = 0
        for c in cands:
            key = json.dumps(c, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                extra.append(c)
                seen.add(key)
                n += 1
        if n:
            rec["extra_candidates"] = extra
            rec["browser_evidence"] = {
                "source": "browser",
                "render_kind": b.get("render_kind", ""),
                "preflight_keep": b.get("preflight_keep", 0),
                "added": n,
            }
            matched += 1
            added += n
    return out, {"sources": len(out), "matched": matched, "added": added}


def main():
    p = argparse.ArgumentParser(description="浏览器证据候选并入精修候选池")
    p.add_argument("--in", dest="inp", required=True, help="candidates.json")
    p.add_argument("--browser", required=True, help="candidates_from_browser.json")
    p.add_argument("--out", required=True, help="candidates_merged.json")
    args = p.parse_args()

    rows = load_json(args.inp) if os.path.isfile(args.inp) else []
    degraded = os.path.isfile(os.path.join(os.path.dirname(args.browser), DRIVE_UNAVAILABLE_FLAG))
    if degraded:
        note("BROWSER_EVIDENCE_DEGRADED: 浏览器取证不可用，本轮未采集浏览器证据")
    if not os.path.isfile(args.browser):
        note("BROWSER_EVIDENCE_MISSING:", args.browser, "| 原样透传探测候选")
        dump_json(rows, args.out)
        return
    browser_rows = load_json(args.browser) or []
    merged, stats = merge_rows(rows, browser_rows)
    dump_json(merged, args.out)
    note("BROWSER_MERGE_DONE: sources=%d matched=%d added=%d | SAVED: %s" %
         (stats["sources"], stats["matched"], stats["added"], args.out))


if __name__ == "__main__":
    main()
