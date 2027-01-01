# -*- coding: utf-8 -*-
"""正式回归脚本：复测手机端既有发现容器，剔除不可达 / 失效容器（交叉判据，保守不误删）。

判据统一由 common.container_prune_verdict 定义（唯一事实源）：
- 保护集：detect PASS 或 retry PASS_BY_REORDER 的源一律保留（HTTP 偶发失败不删）；
- DEAD_LINK：HTTP 明确 404 / 410；
- DEAD_NET：明确的连接层网络死（重置/拒绝/SSL/DNS 或 NETWORK_RESET），仍须多轮稳定证据；
- INVALID_RULE：实测 FAIL / NO_KIND_URL 且多入口复测未通过，仍须多轮稳定证据；
- UNTESTED：证据不足、站点侧不可修与鉴权/验证码类一律保留，不写成源已死。
--recheck-live 开启时，对既有容器对应的 URL 做 --rounds 轮实时 HTTP 复测并刷新证据；
仅 HTTP 404/410 或连续多轮 STABLE_DEAD 才进入剔除清单，保护集优先，不用瞬时
失败推翻已验证结论。默认范围仅 --file 权威源对应的容器，不触碰其他分组与未知源；
非 HTTP(s) 主键排除出 search 精确范围。

用法：
  python prune_dead_containers.py --file "D:/x.json" \
      --detect _work/detect_result.json --retry _work/retry_focused.json \
      --connectivity _work/connectivity_result.json \
      --container-group "<目标容器分组名>" --recheck-live --rounds 2 --dry-run \
      --out _work/prune_preview.json
# 审查清单后去掉 --dry-run 正式剔除
"""
import argparse
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from common import (container_coverage, container_count, dump_json, has_group,
                    is_http_source_key, load_json, load_verdict_indexes, note,
                    existing_container_recheck_plan)
from container_rules import stability_verdict
from mcp_client import MCP
from url_connectivity import probe

# 明确连接层死信号；超时/DNS/SSL/URLError 等按未判定处理，不直接判死
CONN_DEAD_STATUS = ("CONN_FAIL_ConnectionResetError", "CONN_FAIL_ConnectionRefusedError",
                    "CONN_FAIL_RemoteDisconnected")


def recheck_live(urls, workers, timeout, rounds=2):
    """多轮实时复测连通性，返回 (最新一轮 {url: {"status","code"}}, {url: [PASS/DEAD/UNTESTED]})。"""
    history, obs = [], defaultdict(list)
    for rno in range(1, max(1, rounds) + 1):
        cur = {}
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = [ex.submit(probe, u, timeout) for u in urls]
            for f in as_completed(futs):
                u, st, code = f.result()
                cur[u] = {"status": st, "code": code}
        history.append(cur)
        for u in urls:
            code, st = cur[u]["code"], str(cur[u]["status"] or "")
            obs[u].append("DEAD" if (code in (404, 410) or st in CONN_DEAD_STATUS)
                          else ("PASS" if code is not None else "UNTESTED"))
        note("RECHECK_LIVE_ROUND %d/%d done=%d" % (rno, rounds, len(cur)))
    return history[-1], obs


def main():
    p = argparse.ArgumentParser(description="复测既有发现容器并剔除不可达/失效容器")
    p.add_argument("--file", required=True, help="权威书源 JSON（限定复查范围）")
    p.add_argument("--detect", required=True, help="detect_result.json")
    p.add_argument("--retry", help="retry_focused.json / retry_result.json")
    p.add_argument("--connectivity", help="url_connectivity.py 输出")
    p.add_argument("--container-group", default="", help="只处理该容器分组；留空=全部")
    p.add_argument("--recheck-live", action="store_true",
                   help="对既有容器 URL 多轮实时复测 HTTP 连通性并刷新证据（保护集仍优先）")
    p.add_argument("--rounds", type=int, default=2,
                   help="--recheck-live 复测轮次（>=2 才允许判 STABLE_DEAD）")
    p.add_argument("--recheck-workers", type=int, default=16)
    p.add_argument("--recheck-timeout", type=int, default=10)
    p.add_argument("--batch-size", type=int, default=50)
    p.add_argument("--pause", type=float, default=0.3)
    p.add_argument("--dry-run", action="store_true", help="只输出待剔除清单，不删除")
    p.add_argument("--apply", action="store_true", help="显式确认执行剔除（与 --dry-run 互斥）")
    p.add_argument("--allow-destructive", action="store_true",
                   help="破坏性门：真正删除容器必须显式开启（须与 --apply 同用）")
    p.add_argument("--out", help="结果输出路径")
    args = p.parse_args()

    if args.dry_run and args.apply:
        raise SystemExit("DRY_RUN_CONFLICT: --dry-run 与 --apply 不可同时使用")

    local = load_json(args.file)
    if isinstance(local, dict):
        local = local.get("data") or local.get("bookSources") or local.get("sources") or []
    all_urls = sorted({str(s.get("bookSourceUrl") or "").strip() for s in local
                       if str(s.get("bookSourceUrl") or "").strip()})
    # 非 http(s) 主键（如纯文本）不能作为 search 精确条件，否则会命中大量无关容器；
    # 仅记录，不纳入容器剔除范围（主键红线：不擅自改 bookSourceUrl）
    invalid_keys = [u for u in all_urls if not is_http_source_key(u)]
    urls = [u for u in all_urls if is_http_source_key(u)]
    note("INVALID_PK_KEYS:", invalid_keys, "(excluded from scope)")
    detect, retry, conn, _ = load_verdict_indexes(
        load_json(args.detect),
        load_json(args.retry) if args.retry else None,
        load_json(args.connectivity) if args.connectivity else None)

    observations = {}
    if args.recheck_live:
        live, observations = recheck_live(urls, args.recheck_workers,
                                          args.recheck_timeout, args.rounds)
        conn = dict(conn)
        conn.update(live)

    m = MCP()
    before_total = container_count(m)
    cov = container_coverage(m, urls)
    plan = existing_container_recheck_plan(urls, cov, detect, retry, conn,
                                           args.container_group, has_group_fn=has_group)
    rows, to_delete = plan["rows"], plan["to_delete"]

    # 稳定性收敛：HTTP 404/410 明确死链直接剔除；其余须连续多轮 STABLE_DEAD 才允许剔除
    row_by_url = {r["url"]: r for r in rows}
    stable_to_delete = []
    for x in to_delete:
        if x["action"] == "DEAD_LINK":
            stable_to_delete.append(x)
            continue
        st, _ = stability_verdict(observations.get(x["url"]))
        if st == "STABLE_DEAD":
            stable_to_delete.append(x)
        else:
            row = row_by_url.get(x["url"])
            if row:
                row["action"] = "UNTESTED"
                row["reason"] = "STABILITY_" + st
    to_delete = stable_to_delete
    verdict_dist = dict(Counter(r["action"] for r in rows))

    note("SCOPE_URLS:", len(urls), "COVERED_URLS:", len(rows))
    note("VERDICT_DIST:", verdict_dist)
    note("DELETE_CONTAINERS:", len(to_delete),
         "BY_ACTION:", dict(Counter(x["action"] for x in to_delete)))
    note("DELETE_LIST:", [{"id": x["id"], "url": x["url"], "group": x["groupName"],
                           "reason": x["action"] + ":" + x["reason"]} for x in to_delete])
    if args.dry_run:
        note("DRY_RUN: 未删除任何容器")
        if args.out:
            dump_json({"before_total": before_total, "dry_run": True,
                       "recheck_live": args.recheck_live, "rounds": args.rounds,
                       "verdict_dist": verdict_dist,
                       "to_delete": to_delete, "rows": rows}, args.out)
            note("SAVED:", args.out)
        return
    if not args.apply or not args.allow_destructive:
        # 破坏性门：容器剔除不可静默执行，须显式 --apply 且 --allow-destructive
        note("PREVIEW_ONLY: 未删除。待剔除 %d 条，请审查后以 --apply --allow-destructive 重跑"
             % len(to_delete))
        if args.out:
            dump_json({"before_total": before_total, "dry_run": True,
                       "blocked_by_gate": True, "recheck_live": args.recheck_live,
                       "verdict_dist": verdict_dist,
                       "to_delete": to_delete, "rows": rows}, args.out)
            note("SAVED:", args.out)
        raise SystemExit("NEEDS_ALLOW_DESTRUCTIVE: 容器剔除须同时显式加 --apply --allow-destructive")

    # api.md 要求 delete_explore_container.ids 为原生 JSON 整数数组
    ids = [int(x["id"]) for x in to_delete if x.get("id") is not None]
    deleted = 0
    for i in range(0, len(ids), args.batch_size):
        batch = ids[i:i + args.batch_size]
        r = m.call("delete_explore_container", {"ids": batch})
        ok = not r.get("isError")
        note("DELETE_BATCH %d/%d size=%d ok=%s" %
             (i // args.batch_size + 1, (len(ids) + args.batch_size - 1) // args.batch_size,
              len(batch), ok))
        deleted += len(batch) if ok else 0
        time.sleep(args.pause)
    after_total = container_count(m)
    note("BEFORE_TOTAL:", before_total, "AFTER_TOTAL:", after_total,
         "EXPECTED_DELTA:", -deleted, "ACTUAL_DELTA:", after_total - before_total,
         "DELTA_MATCH:", after_total - before_total == -deleted)
    if args.out:
        dump_json({"before_total": before_total, "after_total": after_total,
                   "dry_run": False, "recheck_live": args.recheck_live,
                   "deleted": deleted, "delta_match": after_total - before_total == -deleted,
                   "verdict_dist": verdict_dist,
                   "to_delete": to_delete, "rows": rows}, args.out)
        note("SAVED:", args.out)


if __name__ == "__main__":
    main()
