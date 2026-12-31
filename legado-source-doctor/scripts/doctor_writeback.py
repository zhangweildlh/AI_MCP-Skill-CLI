# -*- coding: utf-8 -*-
"""阶段 5：回写 —— 精修成功的覆盖回手机端，精修失败的失效源按授权删除，并做保态核验。

安全设计：
- 覆盖回写：以 Web 实时源为基底，只覆盖精修补丁指定的技术字段，用户态 6 字段逐条保留。
- 保态恢复：`--baseline` 给出批检前快照时，先把全部源的用户态 6 字段恢复为快照值
  （撤销 check_source 写入的分组标记、响应耗时等副作用），再叠加补丁。
- 删除失效源：不可逆动作，默认 --dry-run 仅产出清单；须显式 --apply 才执行，
  并支持 --delete-allowlist 仅删除人工确认过的清单。
- 终检：写回后重新读取全量源，核对用户态差异（对照 baseline；无 baseline 则对照写前快照）与技术字段变更数。

用法：
  python doctor_writeback.py --fix fix_result.json --check check_result.json \
      --out writeback.json [--baseline baseline.json] [--delete-failed] [--apply]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import (USER_STATE_FIELDS, LegadoWeb, dump_json, ensure_services,  # noqa: E402
                           load_config, load_json, note, set_path, state_diff)

TECH_EXCLUDE = ("respondTime", "bookSourceGroup", "bookSourceComment")
# check_source 会往失效源的 bookSourceComment 前置「// Error: ...」，属校验副作用；
# 提供 --baseline 时一并按快照恢复（用户态 6 字段之外唯一需要还原的写法字段）。
RESTORE_EXTRA_FIELDS = ("bookSourceComment",)


def build_writeback_payload(fixed, before, baseline=None):
    """构造回写 payload（纯函数）。

    fixed: {url: {"patches": {path: value}}}
    before: 写前实时全量源 {url: source}
    baseline: 批检前快照 {url: source}，非空时对全部源恢复用户态 6 字段
    返回 (payload, written_urls, restored_sources)
    """
    payload, written, restored = [], [], 0
    for url, base in before.items():
        upd = json.loads(json.dumps(base))
        touched = False
        if baseline and url in baseline:
            b = baseline[url]
            changed = False
            for f in USER_STATE_FIELDS + RESTORE_EXTRA_FIELDS:
                if f in b and upd.get(f) != b.get(f):
                    upd[f] = b.get(f)
                    changed = True
            if changed:
                restored += 1
                touched = True
        rec = fixed.get(url)
        if rec:
            for path, value in rec.get("patches", {}).items():
                set_path(upd, path, value)
            written.append(url)
            touched = True
        if touched:
            payload.append(upd)
    return payload, written, restored


def main():
    p = argparse.ArgumentParser(description="精修结果回写与失效源处置")
    p.add_argument("--fix", required=True, help="doctor_fix.py 输出")
    p.add_argument("--check", required=True, help="doctor_check.py 输出")
    p.add_argument("--out", required=True)
    p.add_argument("--config", default=None)
    p.add_argument("--web-url", default=None)
    p.add_argument("--baseline", default="", help="批检前书源快照 JSON（用于恢复用户态与终检对照）")
    p.add_argument("--delete-failed", action="store_true", help="允许处置精修失败的失效源")
    p.add_argument("--apply", action="store_true", help="实际执行删除（缺省仅预览）")
    p.add_argument("--delete-allowlist", default="", help="仅删除该清单内的 URL（JSON 数组）")
    p.add_argument("--save-patched", default="", help="导出修复后书源集合 JSON 路径")
    args = p.parse_args()

    cfg = load_config(args)
    ensure_services(cfg, need_web=True)
    web = LegadoWeb(cfg)
    fix = load_json(args.fix)
    check = load_json(args.check)
    fixed = fix.get("fixed", {})
    check_items = check.get("items", [])
    baseline = None
    if args.baseline and os.path.isfile(args.baseline):
        raw = load_json(args.baseline)
        raw = raw.get("data") if isinstance(raw, dict) else raw
        baseline = {str(s.get("bookSourceUrl")): s for s in raw if isinstance(s, dict)}
        note("BASELINE_LOADED", len(baseline))

    before = {str(s.get("bookSourceUrl")): s for s in web.get_book_sources()}
    note("REMOTE_SOURCES %d" % len(before))

    # 1) 覆盖回写：精修补丁 + 基线用户态恢复
    payload, written_urls, restored = build_writeback_payload(fixed, before, baseline)
    if payload:
        web.save_book_sources(payload)
        note("WRITEBACK_WRITTEN %d (state_restored=%d)" % (len(payload), restored))

    # 2) 失效源处置：精修失败且判定为 INVALID 的源
    to_delete = []
    for x in check_items:
        if x.get("status") != "INVALID":
            continue
        if x["url"] in fixed:
            continue
        to_delete.append(x["url"])
    if args.delete_allowlist and os.path.isfile(args.delete_allowlist):
        allow = set(json.load(open(args.delete_allowlist, encoding="utf-8")))
        to_delete = [u for u in to_delete if u in allow]
    deleted = False
    if args.delete_failed and args.apply:
        if to_delete:
            web.delete_book_sources(to_delete)
            deleted = True
            note("DELETED %d" % len(to_delete))
    else:
        note("DELETE_SKIPPED dry_run=%d apply=%s delete_failed=%s" %
             (len(to_delete), args.apply, args.delete_failed))

    # 3) 终检
    involved = set(written_urls) | set(to_delete)
    if not involved and not payload:
        result = {"written": 0, "written_urls": [], "delete_candidates": to_delete, "deleted": deleted,
                  "user_state_diff_count": 0, "user_state_diff": [],
                  "technical_changed_count": 0, "remote_after": None,
                  "baseline_used": bool(baseline), "state_restored_sources": restored,
                  "note": "无写回与删除动作，跳过全量读回"}
        dump_json(result, args.out)
        note("WRITEBACK_DONE no_action")
        return
    after = {str(s.get("bookSourceUrl")): s for s in web.get_book_sources()}
    diffs, changed = [], []
    for u, b in before.items():
        a = after.get(u)
        if a is None:
            continue  # 已按授权删除的源不在 after 中，不判为差异
        ref = (baseline or {}).get(u, b)
        sd = state_diff(ref, a)
        if baseline and ref.get("bookSourceComment") != a.get("bookSourceComment"):
            sd = list(sd) + ["bookSourceComment"]
        if sd:
            diffs.append({"url": u, "fields": sd})
        tb = {k: b.get(k) for k in b if k not in TECH_EXCLUDE}
        ta = {k: a.get(k) for k in tb}
        if tb != ta:
            changed.append(u)
    result = {"written": len(payload), "written_urls": written_urls,
              "delete_candidates": to_delete, "deleted": deleted,
              "baseline_used": bool(baseline), "state_restored_sources": restored,
              "user_state_diff_count": len(diffs), "user_state_diff": diffs[:50],
              "technical_changed_count": len(changed),
              "remote_after": len(after)}
    dump_json(result, args.out)
    if args.save_patched:
        out = [after[u] for u in after if u in fixed]
        dump_json(out, args.save_patched)
        note("SAVED_PATCHED %d" % len(out))
    note("WRITEBACK_DONE written=%d delete_candidates=%d user_state_diff=%d tech_changed=%d" %
         (len(payload), len(to_delete), len(diffs), len(changed)))


if __name__ == "__main__":
    main()
