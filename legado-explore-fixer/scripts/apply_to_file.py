# -*- coding: utf-8 -*-
"""阶段4：把入口重排(retry)与通过的规则(refine)写回权威书源文件。

只改技术字段 exploreUrl(入口顺序)/ruleExplore(规则)；不动用户态字段；
bookSourceUrl 主键不擅自改（记录结论即可）。写回前备份，写后回读核验并输出变更台账。

加固点：
- 规则字段白名单：写入的 ruleExplore 只保留发现规则合法字段，多余键丢弃并记入台账；
- 原子写：先写临时文件再替换，避免半写文件；
- --dry-run 只预览变更台账不落盘；
- 未命中/无变更/JS 型 exploreUrl 无法重排等情况均逐条记入 skipped，不静默丢弃。

用法：
  python apply_to_file.py --file "<权威书源.json>" --retry _work/retry_focused.json \
      --refine _work/refine_result.json --backup --out "<权威书源.json>"
"""
import argparse
import json
import os
import re
import shutil
from datetime import datetime

from common import load_json, dump_json

EXPLORE_RULE_FIELDS = ("bookList", "name", "author", "intro", "kind",
                       "lastChapter", "updateTime", "bookUrl", "coverUrl", "wordCount")


def reorder_entry_ex(source, valid_url):
    """把指定入口提到 exploreUrl 首位。返回状态码：
    REORDERED / ALREADY_FIRST / NOT_FOUND / UNSUPPORTED_JS / NO_EXPLORE_URL / NO_CHANGE。"""
    eu = source.get("exploreUrl")
    if not eu:
        return "NO_EXPLORE_URL"
    text = str(eu).strip()
    if text.startswith("@js:") or text.startswith("<js>"):
        return "UNSUPPORTED_JS"
    try:
        kinds = json.loads(eu) if isinstance(eu, str) else eu
        if isinstance(kinds, list):
            target = next((k for k in kinds if isinstance(k, dict) and
                           (k.get("url") == valid_url)), None)
            if target is None:
                return "NOT_FOUND"
            if kinds and kinds[0] == target:
                return "ALREADY_FIRST"
            kinds.remove(target)
            kinds.insert(0, target)
            source["exploreUrl"] = json.dumps(kinds, ensure_ascii=False)
            return "REORDERED"
    except Exception:
        pass
    # 标题::URL 文本格式：APP 原生分隔符是 '&&' 或换行，必须保留原分隔符
    sep = "&&" if "&&" in text else "\n"
    parts = [p for p in re.split(r"(?:&&|\n)+", text) if p.strip()]
    hit = next((p for p in parts if "::" in p and p.split("::", 1)[1].strip() == valid_url), None)
    if hit is None:
        # 兼容无标题的裸 URL 行
        hit = next((p for p in parts if p.strip() == valid_url), None)
    if hit is None:
        return "NOT_FOUND"
    if parts and parts[0] == hit:
        return "ALREADY_FIRST"
    parts.remove(hit)
    parts.insert(0, hit)
    source["exploreUrl"] = sep.join(parts)
    return "REORDERED"


def reorder_entry(source, valid_url):
    """兼容旧签名：返回是否发生重排。"""
    return reorder_entry_ex(source, valid_url) == "REORDERED"


def sanitize_rule(rule):
    """只保留发现规则合法字段，返回 (clean_rule, dropped_keys)。"""
    if not isinstance(rule, dict):
        return {}, ["<非对象规则>"]
    clean, dropped = {}, []
    for k, v in rule.items():
        if k in EXPLORE_RULE_FIELDS and isinstance(v, str):
            clean[k] = v
        else:
            dropped.append(k)
    return clean, sorted(dropped)


def apply_changes(sources, retry_rows=None, refine_rows=None):
    """纯函数：对书源列表应用规则与入口变更，返回 (data, changes, skipped)。
    data 为原地修改后的列表（浅拷贝每项，避免污染调用方字典）。"""
    data = [dict(s) for s in sources]
    by_url = {str(s.get("bookSourceUrl") or ""): s for s in data}
    changes, skipped = [], []

    for r in refine_rows or []:
        url = str(r.get("url") or "")
        chosen = r.get("chosen")
        if not chosen or not chosen.get("rule"):
            continue
        s = by_url.get(url)
        if not s:
            skipped.append({"type": "REFINE", "url": url, "reason": "SOURCE_NOT_IN_FILE"})
            continue
        clean, dropped = sanitize_rule(chosen.get("rule"))
        if not clean.get("bookList"):
            skipped.append({"type": "REFINE", "url": url, "reason": "RULE_NO_BOOKLIST"})
            continue
        before = json.dumps(s.get("ruleExplore") or {}, ensure_ascii=False, sort_keys=True)
        after = json.dumps(clean, ensure_ascii=False, sort_keys=True)
        if before == after:
            skipped.append({"type": "REFINE", "url": url, "reason": "NO_RULE_CHANGE"})
            continue
        s["ruleExplore"] = clean
        changes.append({"type": "RULE", "url": url, "name": r.get("name"),
                        "books": chosen.get("books"), "dropped_fields": dropped,
                        "candidate_index": chosen.get("candidate_index")})

    for r in retry_rows or []:
        url = str(r.get("url") or "")
        best = r.get("retry_best") or {}
        if r.get("retry_status") != "PASS_BY_REORDER" or not best.get("url"):
            continue
        s = by_url.get(url)
        if not s:
            skipped.append({"type": "REORDER", "url": url, "reason": "SOURCE_NOT_IN_FILE"})
            continue
        status = reorder_entry_ex(s, best["url"])
        if status == "REORDERED":
            changes.append({"type": "REORDER", "url": url, "name": r.get("name"),
                            "books": best.get("books"), "entry": best["url"]})
        elif status == "ALREADY_FIRST":
            skipped.append({"type": "REORDER", "url": url, "reason": "ALREADY_FIRST"})
        else:
            skipped.append({"type": "REORDER", "url": url, "reason": status})
    return data, changes, skipped


def integrity(data):
    """文件完整性四项核验。"""
    return {
        "total": len(data),
        "enabledExplore_false": sum(1 for s in data if not s.get("enabledExplore")),
        "url_with_space": sum(1 for s in data
                              if s.get("bookSourceUrl") != str(s.get("bookSourceUrl", "")).strip()),
        "non_http_pk": sum(1 for s in data
                           if not str(s.get("bookSourceUrl") or "").startswith(("http://", "https://"))),
        "duplicate_pk": len([s for s in data if s.get("bookSourceUrl")]) -
                        len({s.get("bookSourceUrl") for s in data if s.get("bookSourceUrl")}),
    }


def main():
    p = argparse.ArgumentParser(description="阶段4：写回权威文件（备份 + 仅技术字段）")
    p.add_argument("--file", required=True, help="权威书源文件路径")
    p.add_argument("--retry", help="retry_result.json 路径")
    p.add_argument("--refine", help="refine_result.json 路径")
    p.add_argument("--backup", action="store_true", help="写回前备份")
    p.add_argument("--dry-run", action="store_true", help="只输出变更台账，不落盘")
    p.add_argument("--out", help="输出路径（缺省覆盖 --file）")
    p.add_argument("--ledger", help="变更台账 JSON 输出路径")
    args = p.parse_args()

    out_path = args.out or args.file
    data = load_json(args.file)
    if isinstance(data, dict):
        data = data.get("bookSources") or data.get("sources") or []
    new_data, changes, skipped = apply_changes(
        data,
        load_json(args.retry) if args.retry else None,
        load_json(args.refine) if args.refine else None)

    print("CHANGES:", len(changes))
    for ch in changes:
        print("  %s | %s | books=%s %s" % (
            ch["type"], ch.get("name") or ch.get("url"),
            ch.get("books"),
            ("| dropped=" + ",".join(ch["dropped_fields"])) if ch.get("dropped_fields") else ""))
    if skipped:
        from collections import Counter
        print("SKIPPED:", dict(Counter(x["reason"] for x in skipped)))
        for x in skipped[:10]:
            print("  SKIP %s | %s | %s" % (x["type"], x["reason"], x["url"][:60]))

    if args.dry_run:
        print("DRY_RUN: 未写入文件。拟写目标:", out_path)
        if args.ledger:
            dump_json({"dry_run": True, "changes": changes, "skipped": skipped,
                       "integrity": integrity(new_data)}, args.ledger)
            print("SAVED:", args.ledger)
        return

    if args.backup:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        for src in dict.fromkeys([args.file, out_path]):
            if os.path.exists(src):
                bak = "%s.bak-%s" % (src, ts)
                shutil.copyfile(src, bak)
                print("BACKUP:", bak)

    parent = os.path.dirname(os.path.abspath(out_path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    tmp_path = out_path + ".tmp-%d" % os.getpid()
    dump_json(new_data, tmp_path)
    os.replace(tmp_path, out_path)
    print("WRITTEN:", out_path)

    # 回读核验：条数与变更后文件一致，且文件可再次解析
    reloaded = load_json(out_path)
    if isinstance(reloaded, dict):
        reloaded = reloaded.get("bookSources") or reloaded.get("sources") or []
    integ = integrity(reloaded)
    print("TOTAL:", integ["total"], "RELOAD_MATCH:", len(reloaded) == len(new_data))
    print("enabledExplore=false:", integ["enabledExplore_false"],
          "URL含空格:", integ["url_with_space"], "非http主键:", integ["non_http_pk"],
          "重复主键:", integ["duplicate_pk"])
    if args.ledger:
        dump_json({"dry_run": False, "out": out_path, "changes": changes,
                   "skipped": skipped, "integrity": integ,
                   "reload_match": len(reloaded) == len(new_data)}, args.ledger)
        print("SAVED:", args.ledger)


if __name__ == "__main__":
    main()
