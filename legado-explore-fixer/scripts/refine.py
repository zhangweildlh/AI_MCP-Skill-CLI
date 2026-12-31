# -*- coding: utf-8 -*-
"""阶段3.2：逐站精修实测。对每源逐个候选：save_source 写入 -> debug_source 实测 ->
书籍总数达到 --min-books 即采用；全失败回滚原规则并读回核验。

候选来源：probe_dom.py 自动派生的 candidates，加上执行者补充的 extra_candidates
（人工读结构输出补的自定义候选；仍是结构驱动，不写死站点/书名）。

加固点：
- 采用门 `--min-books`（默认 1）：只有实测书籍数达标才采用，避免误命中单条噪声页；
- `--best-of N`：找到 N 个通过候选后择优（取书籍数最多），默认 1 即首个通过即采用；
- 只在确有写入时回滚，回滚后读回核验规则已复原，失败明确报 ROLLBACK_FAILED 并置退出码 5；
- 写入前后核对用户态 6 字段（save_source 服务端保态），出现差异报 USER_STATE_ERROR 并置退出码 3；
- `--dry-run` 只预览候选池，不写手机端；`--only-url` 限定单源。

用法：
  python refine.py --in _work/candidates.json --sources _work/sources.json \
      --out _work/refine_result.json --timeout 35 --min-books 1 \
      --checkpoint-every 10 --max-seconds 3600
"""
import json
import time

from mcp_client import MCP
from common import (load_json, dump_json, base_parser, count_books, find_source,
                    note, add_progress_args, Progress)
from web_client import USER_STATE_FIELDS


def dedupe_candidates(rec):
    """自动派生 + 人工补充，按 JSON 归一化去重，保持原顺序。"""
    pool = list(rec.get("candidates") or []) + list(rec.get("extra_candidates") or [])
    seen, uniq = set(), []
    for c in pool:
        if not isinstance(c, dict):
            continue
        key = json.dumps(c, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq


def user_state_diff(before, after):
    """返回用户态 6 字段差异键列表（空列表=完全保留）。"""
    return [k for k in USER_STATE_FIELDS if (before or {}).get(k) != (after or {}).get(k)]


def read_source(m, url):
    """按主键读回完整书源；失败或非 JSON 返回 None。"""
    try:
        r = m.call("get_source", {"url": url})
    except Exception:
        return None
    txt = (r.get("text") or "").lstrip()
    if r.get("isError") or not txt.startswith("{"):
        return None
    try:
        return json.loads(txt)
    except Exception:
        return None


def _same_rule(a, b):
    return json.dumps(a or {}, ensure_ascii=False, sort_keys=True) == \
        json.dumps(b or {}, ensure_ascii=False, sort_keys=True)


def _rank_by_preflight(uniq, rec):
    """按探测期本机预验结果稳定重排：keep=True 在前、keep=None 次之、
    keep=False（确定差，如 0 条目/好链占比过低）跳过；无预验信息保持原序。
    """
    diag = rec.get("preflight") or []
    if not diag:
        return uniq
    # dedupe 可能合并/改序，按候选内容回查对应诊断
    cand_diag = {}
    cands_all = (rec.get("candidates") or [])
    for i, d in enumerate(diag):
        if i < len(cands_all):
            key = json.dumps(cands_all[i], ensure_ascii=False, sort_keys=True)
            cand_diag[key] = d
    keep, unknown, drop = [], [], []
    for c in uniq:
        d = cand_diag.get(json.dumps(c, ensure_ascii=False, sort_keys=True))
        if d is None or d.get("keep") is None:
            unknown.append(c)
        elif d.get("keep") is True:
            keep.append(c)
        else:
            drop.append(c)
    if drop:
        note("   预验剔除 %d 个候选（0条目/质量门未过），保留 %d + 未判定 %d"
             % (len(drop), len(keep), len(unknown)))
    return keep + unknown


def _search_rule_candidate(src):
    """把 ruleSearch 转成发现页同构候选（发现页与搜索结果页常为同一套模板）。

    吸收自 iatneh/legado-booksource-validator（MIT）supplement_one 的候选 1
    策略；仅在自动派生候选为空时注入，且仍须过真机 --min-books 门槛。
    """
    rules = src.get("ruleSearch") or {}
    if not isinstance(rules, dict):
        return None
    bl = str(rules.get("bookList") or "").strip()
    name = str(rules.get("name") or "").strip()
    book_url = str(rules.get("bookUrl") or "").strip()
    if not (bl and name and book_url):
        return None
    rule = {"bookList": bl, "name": name, "bookUrl": book_url}
    if str(rules.get("author") or "").strip():
        rule["author"] = str(rules.get("author")).strip()
    return rule


def main():
    p = base_parser("阶段3.2：逐站精修实测与回滚")
    p.add_argument("--pause", type=float, default=0.2)
    p.add_argument("--min-books", type=int, default=1, help="采用候选的最低书籍数阈值（默认 1）")
    p.add_argument("--best-of", type=int, default=1, help="找到 N 个达标候选后择优（默认 1=首个达标即用）")
    p.add_argument("--only-url", default="", help="只处理指定 bookSourceUrl")
    p.add_argument("--dry-run", action="store_true", help="只预览候选池，不写手机端")
    add_progress_args(p)
    args = p.parse_args()

    cands = load_json(args.inp)
    if args.only_url:
        cands = [r for r in cands if r.get("url") == args.only_url]
    sources = load_json(args.sources)
    m = None if args.dry_run else MCP()
    results = []
    prog = Progress(args, len(cands), "REFINE")
    rollback_failed = user_state_bad = 0

    for rec in cands:
        s = find_source(sources, rec["url"])
        if not s:
            note("MISSING_SOURCE:", rec.get("url"))
            prog.tick(len(results) + 1)
            continue
        name = rec["name"]
        url = rec["url"]
        test_url = rec.get("kind_url", "")
        orig = json.loads(json.dumps(s.get("ruleExplore") or {}))
        uniq = dedupe_candidates(rec)
        uniq = _rank_by_preflight(uniq, rec)
        if not uniq:
            syn = _search_rule_candidate(s)
            if syn:
                uniq = [syn]
                note("   同构候选：沿用 ruleSearch（发现页与搜索页常同构）")
        note("\n===== %s | candidates=%d | %s" % (name, len(uniq), test_url[:60]))
        base_row = {"name": name, "url": url, "test_url": test_url, "orig_rule": orig,
                    "chosen": None, "tried": [], "writes": 0, "state_checked": False,
                    "user_state_diff": [], "rollback": {"needed": False, "ok": None}}
        if not uniq:
            base_row["status"] = "NO_CANDIDATES"
            results.append(base_row)
            prog.tick(len(results), {"last_status": "NO_CANDIDATES"})
            continue
        if args.dry_run:
            base_row["status"] = "DRY_RUN"
            base_row["candidate_preview"] = uniq[:3]
            results.append(base_row)
            note("   DRY_RUN preview:", json.dumps(uniq[:2], ensure_ascii=False)[:160])
            prog.tick(len(results), {"last_status": "DRY_RUN"})
            continue

        live = read_source(m, url) or s
        state_before = {k: live.get(k) for k in USER_STATE_FIELDS}
        passes, last_saved_rule = [], None
        min_books = max(1, args.min_books)
        best_of = max(1, args.best_of)
        for ci, rule in enumerate(uniq):
            ts = json.loads(json.dumps(live))
            ts["ruleExplore"] = rule
            wr = m.call("save_source", {"source": json.dumps(ts, ensure_ascii=False), "format": "json"})
            if wr.get("isError"):
                note("   C%d SAVE_FAIL" % ci)
                base_row["tried"].append({"c": ci, "books": None, "rule": rule, "save_ok": False})
                continue
            base_row["writes"] += 1
            last_saved_rule = rule
            time.sleep(args.pause)
            dr = m.call("debug_source", {"url": url, "key": "::" + test_url,
                                         "timeoutSec": args.timeout}, retries=2, backoff=1.5)
            cnt = count_books(dr.get("text", ""))
            base_row["tried"].append({"c": ci, "books": cnt, "rule": rule, "save_ok": True})
            note("   C%d books=%s | %s" % (ci, cnt, json.dumps(rule, ensure_ascii=False)[:80]))
            if cnt is not None and cnt >= min_books:
                passes.append({"candidate_index": ci, "rule": rule, "books": cnt,
                               "test_url": test_url})
                if len(passes) >= best_of:
                    break
            time.sleep(args.pause)

        chosen = max(passes, key=lambda x: x["books"]) if passes else None
        if chosen:
            if not _same_rule(last_saved_rule, chosen["rule"]):
                ts = json.loads(json.dumps(live))
                ts["ruleExplore"] = chosen["rule"]
                m.call("save_source", {"source": json.dumps(ts, ensure_ascii=False), "format": "json"})
                base_row["writes"] += 1
            base_row["chosen"] = chosen
            base_row["status"] = "PASS"
            note("   RESULT: PASS books=%s (candidate %d)" % (chosen["books"], chosen["candidate_index"]))
        elif base_row["writes"] > 0:
            rb = json.loads(json.dumps(live))
            rb["ruleExplore"] = orig
            m.call("save_source", {"source": json.dumps(rb, ensure_ascii=False), "format": "json"})
            base_row["rollback"]["needed"] = True
            back = read_source(m, url)
            ok_rb = bool(back) and _same_rule(back.get("ruleExplore"), orig)
            base_row["rollback"]["ok"] = ok_rb
            if not ok_rb:
                rollback_failed += 1
                note("   RESULT: STILL_FAIL + ROLLBACK_FAILED (规则未能复原，请人工核查)")
            else:
                note("   RESULT: STILL_FAIL (rolled back, verified)")
            base_row["status"] = "STILL_FAIL"
        else:
            base_row["status"] = "STILL_FAIL"
            note("   RESULT: STILL_FAIL (no write happened)")

        back = read_source(m, url)
        if back:
            diff = user_state_diff(state_before, {k: back.get(k) for k in USER_STATE_FIELDS})
            base_row["state_checked"] = True
            base_row["user_state_diff"] = diff
            if diff:
                user_state_bad += 1
                note("   USER_STATE_ERROR:", diff)
        results.append(base_row)
        prog.tick(len(results), {"last_status": base_row["status"]})

    dump_json(results, args.out)
    prog.done()
    passed = sum(1 for r in results if r.get("chosen"))
    note("REFINE_SUMMARY: PASS=%d/%d ROLLBACK_FAILED=%d USER_STATE_VIOLATIONS=%d"
         % (passed, len(results), rollback_failed, user_state_bad))
    note("SAVED:", args.out)
    if rollback_failed:
        raise SystemExit(5)
    if user_state_bad:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
