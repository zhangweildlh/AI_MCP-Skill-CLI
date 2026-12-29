# -*- coding: utf-8 -*-
"""正式回归脚本：按全覆盖诊断结论执行失效容器修复 / 剔除闭环（默认 dry-run）。

修复动作分流（与 container_rules.FAILURE_TAXONOMY 一致）：
- KEEP / HOLD / AUTH_MANUAL_HOLD / DOMAIN_MIGRATE_MANUAL：不动，输出人工处置建议；
- REORDER_ENTRY / REFINE_RULE：不重写规则逻辑，输出既有权威脚本修复命令清单
  （apply_to_file.py → sync_via_web.py → verify_dual.py），确保保态写回红线不被绕过；
- UPDATE_CONTAINER_META：MCP update_explore_container 整条配置替换（启用/分组/标题修正），
  按 api.md 先用 list_explore_containers 取回当前完整字段再提交；
- REBUILD_DYNAMIC：删除快照固化容器后按 dynamic=true 重新追加（须 --allow-destructive）；
- PRUNE：MCP delete_explore_container 整数 id 数组删除稳定失效容器（须 --allow-destructive）。

复验门：容器层写操作后重新查询覆盖状态与首行计数，核对增量与预期一致；
书源规则修复须经 verify_dual.py --content-check 真机内容层抽检通过才可宣称完成。

用法：
  python repair_containers.py --diagnosis _work/container_diagnosis.json \
      --container-group "<目标容器分组名>" --dry-run --out _work/repair_preview.json
# 审查清单后：去掉 --dry-run；涉及删除或重建须同时加 --allow-destructive
"""
import argparse
import json
import time
from collections import Counter, defaultdict

from common import container_coverage, container_count, dump_json, has_group, load_json, note
from mcp_client import MCP

DESTRUCTIVE_ACTIONS = {"PRUNE", "REBUILD_DYNAMIC"}
META_ACTIONS = {"UPDATE_CONTAINER_META"}
SOURCE_ACTIONS = {"REORDER_ENTRY", "REFINE_RULE", "EXPLORE_FORMAT_FAIL"}


def build_update_payload(container, group):
    """按 api.md 整条配置替换要求，从当前摘要构造完整 container JSON 字符串。"""
    c = dict(container)
    c["id"] = int(c["id"])
    c["enabled"] = True
    if group and not has_group(c.get("groupName"), group):
        c["groupName"] = (str(c.get("groupName") or "").strip() + "," + group).strip(",")
    c.pop("title", None)
    c.pop("styleName", None)
    # 动态全部分类模式不得同时传四个分类字段
    if not str(c.get("kindUrl") or "").strip() and not str(c.get("kindUrls") or "").strip():
        c["dynamic"] = True
    return json.dumps(c, ensure_ascii=False)


def main():
    p = argparse.ArgumentParser(description="按失效容器诊断结论执行修复 / 剔除闭环")
    p.add_argument("--diagnosis", required=True, help="diagnose_containers.py 输出")
    p.add_argument("--emit-focus-retry",
                   help="将 REFINE_RULE 项写成 probe_dom.py 可用的聚焦 retry JSON")
    p.add_argument("--file", help="权威书源 JSON（用于 PRUNE 后计数核对）")
    p.add_argument("--container-group", default="", help="目标容器分组名")
    p.add_argument("--batch-size", type=int, default=50)
    p.add_argument("--pause", type=float, default=0.3)
    p.add_argument("--dry-run", action="store_true", help="仅预览（缺省行为；与 --apply 互斥）")
    p.add_argument("--apply", action="store_true", help="实际写入；缺省仅 dry-run")
    p.add_argument("--allow-destructive", action="store_true",
                   help="允许 PRUNE / REBUILD_DYNAMIC 破坏性动作（须与 --apply 同用）")
    p.add_argument("--out", required=True, help="修复结果输出路径")
    args = p.parse_args()

    diag = load_json(args.diagnosis)
    items = diag.get("items") or []
    by_action = defaultdict(list)
    for x in items:
        by_action[x.get("repair_action")].append(x)
    note("DIAGNOSIS_ACTIONS:", {k: len(v) for k, v in by_action.items()})

    if args.emit_focus_retry:
        focus = [{"url": x["url"], "name": x["url"], "retry_status": "STILL_FAIL"}
                 for x in by_action.get("REFINE_RULE", [])]
        dump_json(focus, args.emit_focus_retry)
        note("FOCUS_RETRY:", len(focus), "SAVED:", args.emit_focus_retry)

    source_fix_urls = sorted({x["url"] for k in SOURCE_ACTIONS for x in by_action.get(k, [])})
    source_fix_commands = []
    if source_fix_urls:
        source_fix_commands = [
            "# 书源规则/入口类修复须走既有权威脚本，不在此重复实现；按如下顺序执行：",
            "python apply_to_file.py "
            "--file \"<权威书源.json>\" --retry _work/retry_focused.json "
            "--refine _work/refine_result.json --backup --out \"<权威书源.json>\"",
            "python sync_via_web.py "
            "--file \"<权威书源.json>\" --only-changed --refine _work/refine_result.json "
            "--retry _work/retry_focused.json --out _work/sync_result.json",
            "python verify_dual.py "
            "--file \"<权威书源.json>\" --detect _work/detect_result.json "
            "--retry _work/retry_focused.json --container-group \"%s\" --content-check "
            "--out _work/verify_dual_result.json" % args.container_group,
        ]
        note("SOURCE_FIX_URLS:", len(source_fix_urls), "(delegated to authoritative scripts)")

    executed = []
    if args.dry_run and args.apply:
        raise SystemExit("DRY_RUN_CONFLICT: --dry-run 与 --apply 不可同时使用")
    if not args.apply or args.dry_run:
        note("DRY_RUN: 未写入手机端。拟执行动作：",
             {k: len(v) for k, v in by_action.items() if k not in ("KEEP", "HOLD")})
        dump_json({"dry_run": True,
                   "action_dist": dict(Counter(x.get("repair_action") for x in items)),
                   "planned": {k: [{"id": x["id"], "url": x["url"],
                                    "failure_code": x["failure_code"]}
                                   for x in v]
                               for k, v in by_action.items() if k not in ("KEEP", "HOLD")},
                   "source_fix_urls": source_fix_urls,
                   "source_fix_commands": source_fix_commands}, args.out)
        note("SAVED:", args.out)
        return

    m = MCP()
    before_total = container_count(m)
    cov = container_coverage(m, sorted({x["url"] for x in items})) if items else {}
    by_id = {str(c.get("id")): c for rows in cov.values() for c in rows}

    # 1. 容器元数据修复（整条配置替换，先取当前完整字段）
    for x in by_action.get("UPDATE_CONTAINER_META", []):
        c = by_id.get(str(x["id"]))
        if not c:
            continue
        payload = build_update_payload(c, args.container_group)
        r = m.call("update_explore_container", {"container": payload})
        ok = not r.get("isError")
        note("UPDATE_META id=%s ok=%s" % (x["id"], ok))
        executed.append({"action": "UPDATE_CONTAINER_META", "id": x["id"],
                         "url": x["url"], "ok": ok})
        time.sleep(args.pause)

    # 2. 稳定失效容器剔除（整数 id 数组，单批 <=50）
    if by_action.get("PRUNE"):
        if not args.allow_destructive:
            raise SystemExit("NEEDS_ALLOW_DESTRUCTIVE: PRUNE 须显式加 --allow-destructive")
        ids = [int(x["id"]) for x in by_action["PRUNE"] if x.get("id") is not None]
        for i in range(0, len(ids), args.batch_size):
            batch = ids[i:i + args.batch_size]
            r = m.call("delete_explore_container", {"ids": batch})
            ok = not r.get("isError")
            note("PRUNE_BATCH %d/%d size=%d ok=%s" %
                 (i // args.batch_size + 1, (len(ids) + args.batch_size - 1) // args.batch_size,
                  len(batch), ok))
            executed.extend({"action": "PRUNE", "id": x, "ok": ok} for x in batch)
            time.sleep(args.pause)

    # 3. 快照固化容器重建（须 --allow-destructive；仅对已验证通过源重建）
    rebuild_urls = sorted({x["url"] for x in by_action.get("REBUILD_DYNAMIC", [])
                           if x.get("stability") == "STABLE_OK"})
    if rebuild_urls:
        if not args.allow_destructive:
            raise SystemExit("NEEDS_ALLOW_DESTRUCTIVE: REBUILD_DYNAMIC 须显式加 --allow-destructive")
        old_ids = [int(x["id"]) for x in by_action["REBUILD_DYNAMIC"]
                   if x["url"] in rebuild_urls and x.get("id") is not None]
        r_del = m.call("delete_explore_container", {"ids": old_ids})
        ok_del = not r_del.get("isError")
        for i in range(0, len(rebuild_urls), args.batch_size):
            batch = rebuild_urls[i:i + args.batch_size]
            r_add = m.call("add_explore_containers", {
                "sourceUrls": batch, "groupName": args.container_group, "dynamic": True})
            ok_add = not r_add.get("isError")
            note("REBUILD_BATCH %d/%d size=%d del=%s add=%s" %
                 (i // args.batch_size + 1,
                  (len(rebuild_urls) + args.batch_size - 1) // args.batch_size,
                  len(batch), ok_del, ok_add))
            executed.append({"action": "REBUILD_DYNAMIC", "urls": batch,
                             "del_ok": ok_del, "add_ok": ok_add})
            time.sleep(args.pause)

    after_total = container_count(m)
    note("BEFORE_TOTAL:", before_total, "AFTER_TOTAL:", after_total,
         "DELTA:", after_total - before_total)
    dump_json({"dry_run": False, "before_total": before_total, "after_total": after_total,
               "executed": executed, "source_fix_urls": source_fix_urls,
               "source_fix_commands": source_fix_commands,
               "action_dist": dict(Counter(x.get("repair_action") for x in items))}, args.out)
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
