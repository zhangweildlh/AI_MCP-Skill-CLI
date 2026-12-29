# -*- coding: utf-8 -*-
"""发现容器「追加模式」：保留已有容器，把指定书源以新分组追加到发现页。

与 rebuild_containers.py 的区别：
  - rebuild = 先清空全部容器再重建（破坏性，分组被整体替换）
  - append  = 不清空，只新增目标分组缺失的源（幂等，适合多分组共存）

加固点（来自实跑踩坑）：
  1. 写入前逐源 get_source 预检，剔除 APP 库中不存在的 URL（严格模式整批零写入的根因）；
  2. 容器内 URL 用首行计数 + search 掩码判断，避免列表 JSON 被服务端截断误判；
  3. 单批失败时不重试同批，而是定位无效项剔除后重提；
  4. --dry-run 列出将新增的源数与目标分组现状，不写 APP。

用法：
  python append_containers.py --file "D:/书源.json" --group "网络小说" \
      --source-group "" --batch-size 50 --out _work/append_result.json
  python append_containers.py --urls-file urls.txt --group "网络小说" --dry-run
"""
import argparse
import json
import time

from mcp_client import MCP
from common import (load_json, dump_json, container_count, container_coverage, has_group)


def load_urls(args):
    urls = []
    if args.file:
        data = load_json(args.file)
        if isinstance(data, dict):
            data = data.get("bookSources") or data.get("sources") or []
        for s in data:
            if args.source_group:
                if str(s.get("bookSourceGroup") or "").strip() != args.source_group:
                    continue
            if s.get("enabledExplore") is not False and str(s.get("exploreUrl") or "").strip():
                urls.append(str(s.get("bookSourceUrl") or "").strip())
    if args.urls_file:
        with open(args.urls_file, encoding="utf-8") as f:
            urls.extend(ln.strip() for ln in f if ln.strip())
    return list(dict.fromkeys(u for u in urls if u))


def main():
    p = argparse.ArgumentParser(description="发现容器追加模式（不清空，幂等，批失败自动剔除重试）")
    p.add_argument("--file", help="书源 JSON 文件（从中提取 URL）")
    p.add_argument("--urls-file", help="纯 URL 清单文件（每行一个），可与 --file 叠加")
    p.add_argument("--group", required=True, help="目标容器分组名，必须显式传")
    p.add_argument("--source-group", default="", help="只取该书源分组的源；留空不过滤")
    p.add_argument("--batch-size", type=int, default=50)
    p.add_argument("--dynamic", default="true", choices=["true", "false"])
    p.add_argument("--pause", type=float, default=0.3)
    p.add_argument("--max-rounds", type=int, default=5, help="单批失败后最多剔除重试轮数")
    p.add_argument("--dry-run", action="store_true", help="只预览，不写 APP")
    p.add_argument("--out", help="结果 JSON 路径")
    args = p.parse_args()

    urls = load_urls(args)
    if not urls:
        print("NO_URLS: 未取得任何源 URL，请检查 --file/--urls-file/--source-group")
        return
    m = MCP()
    before_total = container_count(m)
    # 兼容历史输出字段：search 不匹配 groupName，此处仅为 search 命中计数，真实分组计数见 PRECHECK
    before_group = container_count(m, {"search": args.group})
    print("CANDIDATES:", len(urls))
    print("BEFORE_TOTAL:", before_total, "BEFORE_GROUP:", before_group)

    # 1) 预检：库中是否存在 + 该源是否已有目标分组容器（精确解析 groupName，
    # 不把 search 命中计数当作目标分组覆盖，避免截断与其他分组误判）
    valid, missing, skipped = [], [], []
    existing = []
    for u in urls:
        r = m.call("get_source", {"url": u})
        if r.get("isError") or not r.get("text", "").lstrip().startswith("{"):
            missing.append(u)
        else:
            existing.append(u)
    cov = container_coverage(m, existing) if existing else {}
    valid, skipped = [], []
    for u in existing:
        rows = cov.get(u, [])
        if any(has_group(c.get("groupName"), args.group) for c in rows):
            skipped.append(u)
        else:
            valid.append(u)
    print("PRECHECK: valid=%d missing=%d already_covered=%d" % (len(valid), len(missing), len(skipped)))
    for u in missing:
        print("  MISSING:", u)

    if args.dry_run:
        print("DRY_RUN: 未写入。拟新增 %d 个到分组 %s" % (len(valid), args.group))
        return

    # 2) 分批写入；失败则剔除无效项后重提，不整体重试
    added, batches = 0, []
    queue = list(valid)
    round_no = 0
    pos = 0
    while pos < len(queue) and round_no < args.max_rounds:
        batch = queue[pos:pos + args.batch_size]
        round_no += 1
        r = m.call("add_explore_containers", {
            "sourceUrls": batch,
            "groupName": args.group,
            "dynamic": args.dynamic == "true",
        })
        ok = not r.get("isError")
        msg = r.get("text", "").replace("\n", " ")[:160]
        print("BATCH%d size=%d ok=%s | %s" % (round_no, len(batch), ok, msg))
        batches.append({"round": round_no, "size": len(batch), "ok": ok, "msg": msg})
        if ok:
            added += len(batch)
            pos += args.batch_size
        else:
            # 逐项预检，剔除库中不存在的；仍失败则二分缩小批次
            bad = []
            for u in batch:
                rr = m.call("get_source", {"url": u})
                if rr.get("isError") or not rr.get("text", "").lstrip().startswith("{"):
                    bad.append(u)
            if bad:
                print("  DROP_INVALID:", len(bad))
                queue = [x for x in queue if x not in set(bad)]
                missing.extend(bad)
            else:
                # 无库中缺失项：可能是某源分类无效，缩小批次再试
                args.batch_size = max(1, args.batch_size // 2)
                print("  SHRINK_BATCH:", args.batch_size)
            round_no += 0  # 轮数仅按提交次数计，不因缩小重置
        time.sleep(args.pause)

    after_total = container_count(m)
    after_group = container_count(m, {"search": args.group})
    print("AFTER_TOTAL:", after_total, "AFTER_GROUP:", after_group)
    print("ADDED:", added, "GROUP_DELTA:", after_group - before_group)
    if args.out:
        dump_json({"before_total": before_total, "before_group": before_group,
                   "after_total": after_total, "after_group": after_group,
                   "added": added, "missing": missing, "skipped": skipped,
                   "batches": batches}, args.out)
        print("SAVED:", args.out)


if __name__ == "__main__":
    main()
