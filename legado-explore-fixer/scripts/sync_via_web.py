# -*- coding: utf-8 -*-
"""阶段5.1（双服务最优路径）：经 Web 批量接口保态同步技术字段到 APP。

与 sync_to_app.py（MCP 逐源 save_source）的差异：
- Web /saveBookSources 一次批量写回，无 MCP 往返成本；
- 但该接口不调用 preserveUserState，故必须以 Web 实时源对象为基底只覆盖
  exploreUrl/ruleExplore，写回后读回核验用户态字段未变。
- 默认只同步变更源；--all 才全量覆盖。不新增/删除主键，避免破坏容器引用。

用法：
  python sync_via_web.py --file "D:/x.json" --retry _work/retry_focused.json \
      --refine _work/refine_result.json --dry-run [--web-url http://host:1122]
"""
import argparse

from common import dump_json, load_json, note
from web_client import (WebClient, build_preserve_state_payload,
                        check_user_state_preserved, user_state_snapshot)


def main():
    p = argparse.ArgumentParser(description="阶段5.1：Web 保态批量同步（仅技术字段）")
    p.add_argument("--file", required=True, help="权威书源 JSON 路径")
    p.add_argument("--only-changed", action="store_true", help="仅同步变更源（默认行为）")
    p.add_argument("--all", action="store_true", help="显式全量同步（风险高）")
    p.add_argument("--dry-run", action="store_true", help="只预览拟同步源，不写 APP")
    p.add_argument("--retry", help="retry_result.json / retry_focused.json")
    p.add_argument("--refine", help="refine_result.json")
    p.add_argument("--url", help="只同步指定 bookSourceUrl")
    p.add_argument("--web-url", default="", help="Web 服务基地址；缺省自动推导")
    p.add_argument("--out", help="结果输出路径")
    args = p.parse_args()

    local = load_json(args.file)
    if isinstance(local, dict):
        local = local.get("bookSources") or local.get("sources") or []
    by_url = {str(s.get("bookSourceUrl") or ""): s for s in local}

    if args.url:
        targets = [by_url[args.url]] if args.url in by_url else []
    elif args.all:
        targets = list(local)
    else:
        urls = set()
        if args.refine:
            urls |= {r["url"] for r in load_json(args.refine) if r.get("chosen")}
        if args.retry:
            urls |= {r["url"] for r in load_json(args.retry)
                     if r.get("retry_status") == "PASS_BY_REORDER"}
        targets = [s for s in local if str(s.get("bookSourceUrl") or "") in urls]

    note("SYNC_TARGETS:", len(targets))
    if args.dry_run:
        preview_urls = [str(s.get("bookSourceUrl")) for s in targets]
        note("DRY_RUN: 未写入。拟同步源 URL:", preview_urls)
        if args.out:
            dump_json({"dry_run": True, "targets": len(targets),
                       "preview_urls": preview_urls}, args.out)
            note("SAVED:", args.out)
        return
    if not targets:
        note("NO_CHANGES: 无变更源。如确需全量覆盖请显式加 --all")
        return

    web = WebClient(args.web_url)
    remote = web.get_book_sources()
    remote_by_url = {str(s.get("bookSourceUrl") or ""): s for s in remote}

    changes = {}
    missing = []
    for s in targets:
        u = str(s.get("bookSourceUrl") or "")
        if u not in remote_by_url:
            missing.append(u)
            continue
        patch = {k: s.get(k) for k in ("exploreUrl", "ruleExplore")
                 if k in s and s.get(k) != remote_by_url[u].get(k)}
        if patch:
            changes[u] = patch
    if not changes:
        note("NO_FIELD_DIFF: 技术字段与 APP 实时状态一致，无需写入")
        return

    payload, changed = build_preserve_state_payload(remote, changes)
    before = {u: user_state_snapshot(remote_by_url[u]) for u in changed}
    saved = web.save_book_sources(payload)
    note("WEB_SAVE:", len(saved), "/", len(changed), "MISSING_IN_APP:", len(missing))

    # 读回验证：技术字段生效 + 用户态字段不变
    ok = bad_state = 0
    rows = []
    for u in changed:
        after_src = web.get_book_source(u)
        after_state = user_state_snapshot(after_src)
        state_diff = check_user_state_preserved(before[u], after_state)
        tech_ok = all(after_src.get(k) == changes[u][k] for k in changes[u])
        if state_diff:
            bad_state += 1
        if tech_ok and not state_diff:
            ok += 1
        rows.append({"url": u, "tech_ok": tech_ok, "user_state_diff": state_diff})
    note("SYNC_SUMMARY: updated=%d failed=%d user_state_violations=%d" %
         (ok, len(changed) - ok, bad_state))
    if bad_state:
        note("USER_STATE_ERROR: 用户态字段被改变，请立即核查 Web /saveBookSources 基底！")
    if missing:
        note("MISSING_IN_APP:", missing[:20])
    if args.out:
        dump_json({"targets": len(targets), "changed": len(changed), "ok": ok,
                   "bad_state": bad_state, "missing_in_app": missing, "rows": rows}, args.out)
        note("SAVED:", args.out)
    if bad_state:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
