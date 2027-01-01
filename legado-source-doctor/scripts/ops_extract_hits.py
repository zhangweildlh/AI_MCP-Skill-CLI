# -*- coding: utf-8 -*-
"""附属脚本：从全量书源基线中提取「分组/注释命中失效字符串」的书源集合。

口径：bookSourceGroup 或 bookSourceComment 含任一失效字符串即命中；
「失败」与「失效」语义等价（如 发现目录失败 ≡ 发现目录失效），默认词表同时收录两种写法。
产出（写入 --out-dir）：
  hit_sources.json  命中源完整对象（供预筛/精修使用）
  hit_index.json    命中明细（名称/URL/分组/注释摘要/命中字符串/启用态）

用法：
  python ops_extract_hits.py --baseline baseline.json --out-dir run/
"""
import argparse
import json
import os
import sys
from collections import Counter

DEFAULT_PATTERNS = [
    "发现规则为空", "发现目录失败", "发现目录失效", "发现失效", "发现正文失效", "发现正文失败",
    "发现失败", "搜索链接规则为空", "搜索目录失效", "搜索目录失败", "搜索失效", "搜索失败",
    "搜索正文失效", "搜索正文失败", "网站失效", "网站失败", "校验超时", "js失效", "js失败",
]


def extract(sources, patterns=None):
    """纯函数：返回 (hits, index_items)。"""
    pats = list(patterns or DEFAULT_PATTERNS)
    hits, index = [], []
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        g = str(s.get("bookSourceGroup") or "")
        c = str(s.get("bookSourceComment") or "")
        text = g + "\n" + c
        matched = [p for p in pats if p in text]
        if not matched:
            continue
        hits.append(s)
        index.append({"bookSourceName": s.get("bookSourceName"),
                      "bookSourceUrl": s.get("bookSourceUrl"),
                      "bookSourceGroup": g,
                      "comment_head": c.splitlines()[0][:160] if c else "",
                      "matched": matched,
                      "enabled": bool(s.get("enabled"))})
    return hits, index


def main():
    p = argparse.ArgumentParser(description="提取分组/注释命中失效字符串的书源")
    p.add_argument("--baseline", required=True, help="全量书源 JSON（list 或 {data:[...]}）")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--patterns", default="", help="逗号分隔的命中词表（覆盖默认）")
    args = p.parse_args()

    with open(args.baseline, encoding="utf-8-sig") as f:
        data = json.load(f)
    sources = data.get("data") if isinstance(data, dict) else data
    if not isinstance(sources, list):
        raise SystemExit("基线结构异常：未找到书源数组")
    pats = [x.strip() for x in args.patterns.split(",") if x.strip()] or DEFAULT_PATTERNS
    hits, index = extract(sources, pats)

    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "hit_sources.json"), "w", encoding="utf-8") as f:
        json.dump(hits, f, ensure_ascii=False)
    dist = dict(Counter(p for x in index for p in x["matched"]))
    with open(os.path.join(args.out_dir, "hit_index.json"), "w", encoding="utf-8") as f:
        json.dump({"total_in": len(sources), "hit_total": len(hits), "patterns": pats,
                   "pattern_dist": dist, "items": index}, f, ensure_ascii=False, indent=1)
    print("TOTAL_IN %d HIT %d" % (len(sources), len(hits)))
    print("PATTERN_DIST", dist)


if __name__ == "__main__":
    sys.exit(main())
