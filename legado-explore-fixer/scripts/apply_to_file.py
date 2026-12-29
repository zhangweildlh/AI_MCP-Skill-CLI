# -*- coding: utf-8 -*-
"""阶段4：把入口重排(retry)与通过的规则(refine)写回权威书源文件。
只改技术字段 exploreUrl(入口顺序)/ruleExplore(规则)；不动用户态字段；
bookSourceUrl 主键不擅自改（记录结论即可）。写回前备份。

用法：python apply_to_file.py --file "D:/x.json" --retry _work/retry_result.json \
        --refine _work/refine_result.json --backup --out "D:/x.json"
"""
import json
import os
import re
import shutil
import time
from datetime import datetime

from common import load_json, dump_json


def reorder_entry(source, valid_url):
    """把指定入口提到 exploreUrl 首位（支持 JSON数组 / 标题::URL 两格式）。"""
    eu = source.get("exploreUrl")
    if not eu:
        return False
    try:
        kinds = json.loads(eu) if isinstance(eu, str) else eu
        target = next((k for k in kinds if isinstance(k, dict) and
                       (k.get("url") == valid_url)), None)
        if target and kinds and kinds[0] != target:
            kinds.remove(target)
            kinds.insert(0, target)
            source["exploreUrl"] = json.dumps(kinds, ensure_ascii=False)
            return True
    except Exception:
        # 标题::URL 文本格式：APP 原生分隔符是 '&&' 或换行，必须保留原分隔符
        text = str(eu)
        sep = "&&" if "&&" in text else "\n"
        parts = [p for p in re.split(r"(?:&&|\n)+", text) if p.strip()]
        hit = next((p for p in parts if "::" in p and p.split("::", 1)[1].strip() == valid_url), None)
        if hit is None:
            # 兼容无标题的裸 URL 行
            hit = next((p for p in parts if p.strip() == valid_url), None)
        if hit and parts and parts[0] != hit:
            parts.remove(hit)
            parts.insert(0, hit)
            source["exploreUrl"] = sep.join(parts)
            return True
    return False


def main():
    import argparse
    p = argparse.ArgumentParser(description="阶段4：写回权威文件（备份 + 仅技术字段）")
    p.add_argument("--file", required=True, help="权威书源文件路径")
    p.add_argument("--retry", help="retry_result.json 路径")
    p.add_argument("--refine", help="refine_result.json 路径")
    p.add_argument("--backup", action="store_true", help="写回前备份")
    p.add_argument("--out", help="输出路径（缺省覆盖 --file）")
    args = p.parse_args()

    out_path = args.out or args.file
    if args.backup:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        for src in dict.fromkeys([args.file, out_path]):
            if os.path.exists(src):
                bak = f"{src}.bak-{ts}"
                shutil.copyfile(src, bak)
                print("BACKUP:", bak)

    data = load_json(args.file)
    by_url = {s.get("bookSourceUrl"): s for s in data}
    changes = []

    if args.refine:
        for r in load_json(args.refine):
            c = r.get("chosen")
            if not c:
                continue
            s = by_url.get(r["url"])
            if not s:
                continue
            old = json.loads(json.dumps(s.get("ruleExplore") or {}))
            s["ruleExplore"] = c["rule"]
            changes.append(("RULE", r["name"], c["books"]))

    if args.retry:
        for r in load_json(args.retry):
            if r.get("retry_status") != "PASS_BY_REORDER" or not r.get("retry_best"):
                continue
            s = by_url.get(r["url"])
            if not s:
                continue
            if reorder_entry(s, r["retry_best"]["url"]):
                changes.append(("REORDER", r["name"], r["retry_best"]["books"]))

    dump_json(data, out_path)
    print("WRITTEN:", out_path)
    print("CHANGES:", len(changes))
    for ch in changes:
        print(f"  {ch[0]} | {ch[1]} | books={ch[2]}")

    # 完整性核验
    print("TOTAL:", len(data))
    print("enabledExplore=false:", sum(1 for s in data if not s.get("enabledExplore")))
    print("URL含空格:", sum(1 for s in data if s.get("bookSourceUrl") != str(s.get("bookSourceUrl", "")).strip()))


if __name__ == "__main__":
    main()
