# -*- coding: utf-8 -*-
"""附属脚本：书源集合的「本地化能力画像」（复用 doctor_backend.local_capability）。

对给定书源集合逐源判能力分级（LOCAL_OK / LOCAL_JS_OK / NEEDS_APP / NEEDS_WEBVIEW），
输出分布、缺口原因与可选逐源明细，用于决定本地后端覆盖率与需回退手机端的集合。

用法：
  python ops_capability_profile.py --sources baseline.json --out capability_profile.json \
      [--js-available auto|true|false]
"""
import argparse
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_backend import local_capability  # noqa: E402
from doctor_local_js import detect_node  # noqa: E402


def profile(sources, js_available=None):
    """纯函数：返回能力画像字典。"""
    js_avail = bool(detect_node()) if js_available is None else bool(js_available)
    dist, reason_dist, items = Counter(), Counter(), []
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        cap = local_capability(s, js_avail)
        dist[cap["cap"]] += 1
        for r in cap["reasons"]:
            reason_dist[r] += 1
        items.append({"url": str(s.get("bookSourceUrl") or "").strip(),
                      "cap": cap["cap"], "reasons": cap["reasons"]})
    total = len(items)
    local = dist.get("LOCAL_OK", 0) + dist.get("LOCAL_JS_OK", 0)
    return {"total": total, "js_available": js_avail, "node": detect_node(),
            "dist": dict(dist), "reason_dist": dict(reason_dist),
            "local_cover_rate": round(local / total, 4) if total else 0.0,
            "items": items}


def main():
    p = argparse.ArgumentParser(description="书源本地化能力画像")
    p.add_argument("--sources", required=True, help="书源集合 JSON（list 或 {data:[...]}）")
    p.add_argument("--out", required=True, help="画像 JSON 输出路径")
    p.add_argument("--js-available", default="auto", choices=("auto", "true", "false"),
                   help="是否可用 JS 沙箱（默认自动探测 Node）")
    args = p.parse_args()

    raw = json.load(open(args.sources, encoding="utf-8-sig"))
    seq = raw.get("data") if isinstance(raw, dict) else raw
    js_avail = None if args.js_available == "auto" else (args.js_available == "true")
    rep = profile(seq or [], js_avail)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print("CAPABILITY total=%d local_cover=%.1f%% dist=%s" % (
        rep["total"], rep["local_cover_rate"] * 100, rep["dist"]))
    print("SAVED", os.path.abspath(args.out))


if __name__ == "__main__":
    sys.exit(main())
