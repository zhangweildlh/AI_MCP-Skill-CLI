# -*- coding: utf-8 -*-
"""阶段5.2：仅追加通过准入判据的源到目标发现容器分组（非破坏性，幂等）。

硬约束（导入侧采用比删除侧更严格的交叉判据，不导入失效与未验证容器）：
1. 候选池只取 detect PASS 或 retry PASS_BY_REORDER，并逐源经 container_admission_verdict
   复核；DEAD_LINK / DEAD_NET / INVALID_RULE / UNTESTED / 非 HTTP(s) 主键一律拒绝；
2. 不清空已有容器，已覆盖目标分组的源跳过（精确解析 groupName，不靠 search 计数）；
3. dynamic=true 让容器入口运行时跟随书源最新 exploreUrl；groupName 显式传；
4. 单批 <=50；严格模式整批失败时二分拆批定位无效项，绝不复现同批；
5. 容器总数只取首行「共 N 条」，不受服务端截断影响；写回后校验增量。

用法：
  python append_verified.py --detect _work/detect_result.json \
      --retry _work/retry_focused.json --connectivity _work/connectivity_result.json \
      --group "<目标容器分组名>" --batch-size 50 --dry-run --out _work/append_result.json
"""
import argparse
import time
from collections import Counter

from common import (container_admission_verdict, container_count, container_coverage,
                    dump_json, has_group, load_json, load_verdict_indexes, note)
from mcp_client import MCP


def main():
    p = argparse.ArgumentParser(description="阶段5.2：经验证源追加到目标发现容器分组（含导入准入拦截）")
    p.add_argument("--detect", required=True, help="detect_result.json")
    p.add_argument("--retry", help="retry_focused.json / retry_result.json")
    p.add_argument("--connectivity", help="url_connectivity.py 输出（导入侧交叉证据）")
    p.add_argument("--group", required=True, help="目标容器分组名（必填）")
    p.add_argument("--dynamic", default="true", choices=["true", "false"])
    p.add_argument("--batch-size", type=int, default=50)
    p.add_argument("--pause", type=float, default=0.3)
    p.add_argument("--max-rounds", type=int, default=10)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--out", help="结果输出路径")
    args = p.parse_args()

    detect_rows = load_json(args.detect)
    retry_rows = load_json(args.retry) if args.retry else []
    conn_raw = load_json(args.connectivity) if args.connectivity else None
    d_map, r_map, c_map, _ = load_verdict_indexes(detect_rows, retry_rows, conn_raw)

    pool = sorted({r["url"] for r in detect_rows if r.get("status") == "PASS"} |
                  {r["url"] for r in retry_rows if r.get("retry_status") == "PASS_BY_REORDER"})
    admitted, rejected = [], []
    for u in pool:
        act, reason, ev = container_admission_verdict(u, d_map, r_map, c_map)
        if act == "ADMIT":
            admitted.append(u)
        else:
            rejected.append({"url": u, "reason": reason, "evidence": ev})
    note("VERIFIED_PASS_POOL:", len(pool), "ADMITTED:", len(admitted), "REJECTED:", len(rejected))
    if rejected:
        note("ADMISSION_REJECTED:", rejected)
    if not admitted:
        raise SystemExit("NO_ADMITTED_SOURCE: 无通过准入判据的源，终止（拒绝导入失效/未验证容器）")

    m = MCP()
    before_total = container_count(m)
    cov = container_coverage(m, admitted)
    candidates = sorted(u for u in admitted
                        if not any(has_group(c.get("groupName"), args.group) for c in cov.get(u, [])))
    note("NEED_APPEND:", len(candidates))
    note("APPEND_URLS:", candidates)
    if args.dry_run:
        note("DRY_RUN: 未写入。拟新增 %d 个到分组 %s" % (len(candidates), args.group))
        if args.out:
            dump_json({"group": args.group, "dry_run": True,
                       "verified_pass_pool": len(pool), "admitted": admitted,
                       "rejected": rejected, "candidates": candidates,
                       "before_total": before_total}, args.out)
            note("SAVED:", args.out)
        return

    added, batches, dropped = 0, [], []
    queue = list(candidates)
    pos = 0
    rounds = 0
    while pos < len(queue) and rounds < args.max_rounds:
        batch = queue[pos:pos + args.batch_size]
        rounds += 1
        r = m.call("add_explore_containers", {
            "sourceUrls": batch,
            "groupName": args.group,
            "dynamic": args.dynamic == "true",
        })
        ok = not r.get("isError")
        msg = r.get("text", "").replace("\n", " ")[:160]
        note("BATCH%d size=%d ok=%s | %s" % (rounds, len(batch), ok, msg))
        batches.append({"round": rounds, "size": len(batch), "ok": ok, "msg": msg})
        if ok:
            added += len(batch)
            pos += args.batch_size
        else:
            if len(batch) == 1:
                dropped.append(batch[0])
                note("DROP_INVALID:", batch[0])
                pos += 1
            else:
                # 二分拆批定位无效项，不整体重试同批
                half = len(batch) // 2
                queue[pos:pos + len(batch)] = batch[:half] + batch[half:]
        time.sleep(args.pause)

    after_total = container_count(m)
    delta = after_total - before_total
    note("BEFORE_TOTAL:", before_total, "AFTER_TOTAL:", after_total,
         "ADDED:", added, "DELTA:", delta, "DELTA_MATCH:", delta == added)
    if args.out:
        dump_json({"group": args.group, "dry_run": False,
                   "verified_pass_pool": len(pool), "admitted": admitted,
                   "rejected": rejected,
                   "reject_dist": dict(Counter(x["reason"].split(":")[0] for x in rejected)),
                   "candidates": candidates, "added": added, "dropped": dropped,
                   "before_total": before_total, "after_total": after_total,
                   "delta": delta, "delta_match": delta == added,
                   "batches": batches}, args.out)
        note("SAVED:", args.out)


if __name__ == "__main__":
    main()
