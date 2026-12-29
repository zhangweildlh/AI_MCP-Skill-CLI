# -*- coding: utf-8 -*-
"""阶段5.2：发现页/发现容器维护。清空旧容器后，以 sourceUrls + dynamic=true + groupName 重建。
两条硬约束：dynamic 防入口固化；groupName 必须显式传（sourceUrls 模式默认空）。
单批 <=50；仅纳入启用发现且 exploreUrl 非空的源。

用法：python rebuild_containers.py --file "D:/x.json" --group "目标分组" \
        --dynamic true --batch-size 50 --out _work/container_result.json
"""
import json
import time
from collections import Counter

from mcp_client import MCP
from common import (load_json, dump_json, eligible, parse_kinds, kind_urls,
                    container_count, container_ids)


def has_valid_kind(s, m, eval_timeout=60):
    """严格模式准入：能解析出至少一个有效分类 URL。"""
    kinds, _ = parse_kinds(s, mcp=m, eval_timeout=eval_timeout)
    return len(kind_urls(kinds, s.get("bookSourceUrl"))) > 0


def main():
    import argparse
    p = argparse.ArgumentParser(description="阶段5.2：发现容器重建（dynamic + groupName）")
    p.add_argument("--file", required=True)
    p.add_argument("--group", required=True, help="目标分组名（必须显式传）")
    p.add_argument("--dynamic", default="true", choices=["true", "false"])
    p.add_argument("--batch-size", type=int, default=50)
    p.add_argument("--eval-timeout", type=int, default=60)
    p.add_argument("--pause", type=float, default=0.4)
    p.add_argument("--dry-run", action="store_true", help="只预览将删除的容器数与拟写入源数，不写 APP")
    p.add_argument("--out", help="结果输出路径")
    args = p.parse_args()

    data = load_json(args.file)
    cand = eligible(data)
    m = MCP()
    urls = []
    for s in cand:
        if has_valid_kind(s, m, args.eval_timeout):
            urls.append(s["bookSourceUrl"])
    print("ELIGIBLE_SOURCES:", len(urls))

    # 清空（截断安全：列表被截断时 id 不完整，禁止按部分 id 删除）
    ids, total, truncated = container_ids(m)
    print("EXISTING_CONTAINERS:", total, "(visible_ids=%d, truncated=%s)" % (len(ids), truncated))
    if truncated or len(ids) != total:
        raise RuntimeError(
            "容器列表被服务端截断(id可见%d/总数%d)，为保证清空完整已拒绝执行。"
            "请先用 list_explore_containers 的 search 分片逐组删除，或改用 append_containers.py 追加，勿用本脚本重建。"
            % (len(ids), total))
    print("DELETE_IDS:", len(ids))
    if args.dry_run:
        print("DRY_RUN: 未删除、未写入。拟写入源数:", len(urls))
        return
    if ids:
        m.call("delete_explore_container", {"ids": ids})
        time.sleep(args.pause)

    # 分批重建
    added = 0
    rows = []
    for i in range(0, len(urls), args.batch_size):
        batch = urls[i:i + args.batch_size]
        a = m.call("add_explore_containers", {
            "sourceUrls": batch,
            "dynamic": args.dynamic == "true",
            "groupName": args.group,
        })
        ok = not a.get("isError")
        print(f"BATCH {i//args.batch_size+1}: {len(batch)} -> " +
              ("OK" if ok else a.get("text", "")[:150]))
        added += len(batch) if ok else 0
        rows.append({"batch": i//args.batch_size+1, "count": len(batch), "ok": ok})
        time.sleep(args.pause)

    # 复核：计数取首行，分组分布用 search 分组查询规避截断
    final_count = container_count(m)
    group_count = container_count(m, {"search": args.group})
    disabled_count = container_count(m, {"enabled": False})
    print(f"FINAL_CONTAINERS: {final_count}")
    print(f"GROUP_TARGET: {group_count} (group={args.group})")
    print(f"GROUP_OTHER: {final_count - group_count}")
    print("DISABLED:", disabled_count)
    if args.out:
        dump_json({"added": added, "batches": rows, "final_count": final_count,
                   "group_target": group_count, "group_other": final_count - group_count,
                   "disabled": disabled_count}, args.out)
        print("SAVED:", args.out)


if __name__ == "__main__":
    main()
