# -*- coding: utf-8 -*-
"""阶段6：三层终检。①文件完整性 ②容器结构层 ③内容层(debug_source)。
偶发失败看日志区分网络拒绝与规则缺陷。输出单一权威结论。

用法：python verify.py --file "D:/x.json" --group "目标分组" \
        --out _work/verify_result.json [--content-check] [--timeout 30]
"""
import json
import time

from mcp_client import MCP
from common import (load_json, dump_json, count_books, root_cause, eligible,
                    container_count, container_coverage,
                    has_group, url_boundary_report, parse_kinds, kind_urls,
                    note, add_progress_args, Progress)


def main():
    import argparse
    p = argparse.ArgumentParser(description="阶段6：三层终检")
    p.add_argument("--file", required=True)
    p.add_argument("--group", default="", help="兼容旧参数：同时作为书源分组与容器分组的缺省值")
    p.add_argument("--source-group", help="书源 bookSourceGroup 目标值；缺省取 --group")
    p.add_argument("--container-group", help="发现容器 groupName 目标值；缺省取 --group")
    p.add_argument("--coverage-check", action="store_true", help="核验文件源与容器 URL 双向差集（逐源 search，较慢且受截断影响，谨慎用）")
    p.add_argument("--content-check", action="store_true", help="执行内容层逐源实测")
    p.add_argument("--timeout", type=int, default=30)
    p.add_argument("--pause", type=float, default=0.15)
    add_progress_args(p)
    p.add_argument("--out", help="结果输出路径")
    args = p.parse_args()
    source_group = args.source_group or args.group
    container_group = args.container_group or args.group

    data = load_json(args.file)
    targets = eligible(data, require_rule=True)
    print("=== 1. 文件完整性 ===")
    print("  总源数:", len(data))
    print("  enabledExplore=false:", sum(1 for s in data if not s.get("enabledExplore")))
    if source_group:
        print("  书源分组非目标:", sum(1 for s in data if str(s.get("bookSourceGroup") or "") != source_group))
    print("  URL边界:", url_boundary_report(data))

    print("=== 2. 容器结构层（截断安全：计数取首行，分组用逐源精确覆盖矩阵） ===")
    m = MCP()
    total = container_count(m)
    disabled_cnt = container_count(m, {"enabled": False})
    target_urls = [s.get("bookSourceUrl") for s in targets if s.get("bookSourceUrl")]
    # 注意：search 不匹配 groupName，故目标分组容器数须由逐源精确覆盖矩阵统计
    cov = container_coverage(m, target_urls) if args.coverage_check else {}
    target_cnt = len({c.get("id") for rows in cov.values() for c in rows
                      if has_group(c.get("groupName"), container_group) and c.get("id") is not None}) \
        if (container_group and args.coverage_check) else 0
    print("  容器数:", total)
    if container_group:
        print("  目标分组容器(候选源范围):", target_cnt if args.coverage_check else "未执行（加 --coverage-check 启用）")
        if args.coverage_check:
            print("  非目标分组容器(候选源范围):", len(target_urls) - target_cnt)
    print("  禁用容器:", disabled_cnt)
    if args.coverage_check:
        no_any = [u for u in target_urls if not cov.get(u)]
        no_group = [u for u in target_urls
                    if not any(has_group(c.get("groupName"), container_group) for c in cov.get(u, []))]
        missing = no_group if container_group else no_any
        print("  文件源无任何容器:", len(no_any), "/", len(target_urls))
        if container_group:
            print("  文件源目标分组无容器:", len(no_group), "/", len(target_urls))
    else:
        missing = []
        print("  文件源未被容器覆盖: 未执行（加 --coverage-check 启用）")

    content = []
    if args.content_check:
        note("=== 3. 内容层实测 ===")
        prog = Progress(args, len(targets), "VERIFY_CONTENT")
        for s in targets:
            url = s["bookSourceUrl"]
            # 取首个分类入口
            kinds, _ = parse_kinds(s, mcp=m)
            cu = kind_urls(kinds, url)
            if not cu:
                content.append({"url": url, "books": None, "reason": "NO_KIND_URL"})
                continue
            dr = m.call("debug_source", {"url": url, "key": "::" + cu[0][1], "timeoutSec": args.timeout}, retries=2, backoff=1.5)
            cnt = count_books(dr.get("text", ""))
            reason = root_cause(dr.get("text", "")) if not (cnt and cnt > 0) else ""
            content.append({"url": url, "books": cnt, "reason": reason})
            note(f"  {'PASS' if cnt and cnt>0 else 'FAIL':4s} | {url[:48]:48s} | books={cnt} | {reason}")
            prog.tick(len(content), {"last_status": "PASS" if cnt and cnt > 0 else "FAIL"})
            time.sleep(args.pause)
        prog.done()
        ok = sum(1 for c in content if c.get("books") and c["books"] > 0)
        note(f"  内容层通过: {ok}/{len(content)}")

    summary = {
        "file": {"total": len(data), "disabled_explore": sum(1 for s in data if not s.get("enabledExplore")),
                 "source_group": source_group,
                 "group_mismatch": sum(1 for s in data if str(s.get("bookSourceGroup") or "") != source_group) if source_group else None},
        "containers": {"count": total, "container_group": container_group,
                       "group_target": target_cnt, "group_other": total - target_cnt,
                       "disabled": disabled_cnt,
                       "uncovered_sources": len(missing) if args.coverage_check else None},
        "content": content,
    }
    if args.out:
        dump_json(summary, args.out)
        print("SAVED:", args.out)


if __name__ == "__main__":
    main()
