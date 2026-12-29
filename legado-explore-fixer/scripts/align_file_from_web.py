# -*- coding: utf-8 -*-
"""正式回归脚本：按手机端 Web 实时态对齐权威文件（保原范围，不覆盖手机端）。

方法论依据：p2-失效容器全覆盖判据与诊断修复闭环_20261229-144933.md
- 终检文件层出现大面积用户态偏移时，先二次抓取确认实时态稳定（持久外部变化），
  再交用户裁决对齐方向；禁止把离线权威文件全量推回覆盖手机端用户态；
- 裁决「以手机端为准」后，仅按权威文件原有主键顺序以实时对象逐条覆盖，
  手机端已删主键从本地结果移除；不把手机端全库灌入权威文件；
- 默认 dry-run，写操作须 --apply；写前自动备份 *.bak-<时间戳>；
- 可选 --refresh-cache 同步刷新 Web 快照缓存，避免阶段6 误用过期证据。

用法：
  python align_file_from_web.py --file "<权威书源.json>" --dry-run \
      --out _work/align_preview.json
  python align_file_from_web.py --file "<权威书源.json>" --apply \
      --refresh-cache _work/web_sources.json --out _work/align_result.json
"""
import argparse
import json
import shutil
from datetime import datetime

from common import dump_json, load_json, note
from web_client import WebClient, USER_STATE_FIELDS


def align_from_remote(local, remote):
    """纯函数：按原主键范围以实时对象覆盖，返回对齐结果与差异统计。"""
    rm = {str(s.get("bookSourceUrl") or "").strip(): s for s in remote
          if isinstance(s, dict) and str(s.get("bookSourceUrl") or "").strip()}
    aligned, removed = [], []
    changed = 0
    field_diff = {}
    for s in local:
        u = str(s.get("bookSourceUrl") or "").strip()
        if u in rm:
            cur = rm[u]
            if cur != s:
                changed += 1
                for k in set(s.keys()) | set(cur.keys()):
                    if s.get(k) != cur.get(k):
                        field_diff[k] = field_diff.get(k, 0) + 1
            aligned.append(cur)
        else:
            removed.append(u)
    return {
        "aligned": aligned, "removed": removed, "changed": changed,
        "field_diff": field_diff,
        "local_count": len(local), "remote_count": len(remote),
        "aligned_count": len(aligned),
    }


def refresh_cache(path, remote):
    """保持 Web 响应信封格式刷新实时源快照缓存。"""
    data = load_json(path) if path else None
    env = dict(data) if isinstance(data, dict) else {}
    env.update({"data": remote, "isSuccess": True, "errorMsg": ""})
    dump_json(env, path)
    note("CACHE_REFRESHED:", path, len(remote))


def main():
    p = argparse.ArgumentParser(description="按手机端 Web 实时态对齐权威文件（保原范围）")
    p.add_argument("--file", required=True, help="权威书源 JSON 路径")
    p.add_argument("--dry-run", action="store_true", help="仅预览差异（缺省行为）")
    p.add_argument("--apply", action="store_true", help="实际写回权威文件（写前备份）")
    p.add_argument("--no-verify-twice", action="store_true",
                   help="跳过二次抓取稳定性确认（不推荐）")
    p.add_argument("--refresh-cache", help="写回后刷新的 Web 快照缓存路径（如 _work/web_sources.json）")
    p.add_argument("--web-url", default="", help="Web 服务基地址；缺省自动推导")
    p.add_argument("--out", required=True, help="对齐结果输出路径")
    args = p.parse_args()

    if args.dry_run and args.apply:
        raise SystemExit("DRY_RUN_CONFLICT: --dry-run 与 --apply 不可同时使用")
    local = load_json(args.file)
    if isinstance(local, dict):
        local = local.get("bookSources") or local.get("sources") or local.get("data") or []
    web = WebClient(args.web_url)
    remote = web.get_book_sources()
    if not args.no_verify_twice:
        remote2 = web.get_book_sources()
        m1 = {str(s.get("bookSourceUrl") or ""): s for s in remote}
        m2 = {str(s.get("bookSourceUrl") or ""): s for s in remote2}
        if m1 != m2:
            raise SystemExit("UNSTABLE_REMOTE: 两次抓取实时态不一致（%d vs %d），拒绝基于不稳定态对齐" %
                             (len(remote), len(remote2)))
        note("REMOTE_STABLE_TWICE:", len(remote))

    res = align_from_remote(local, remote)
    note("ALIGN_SUMMARY:", {k: v for k, v in res.items() if k != "aligned"})
    note("REMOVED_KEYS:", res["removed"])
    note("USER_STATE_FIELDS:", list(USER_STATE_FIELDS))

    report = {k: v for k, v in res.items() if k != "aligned"}
    report["dry_run"] = not args.apply
    if args.apply:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        bak = args.file + ".bak-" + ts
        shutil.copyfile(args.file, bak)
        dump_json(res["aligned"], args.file)
        note("BACKUP:", bak)
        note("WRITTEN:", args.file, res["aligned_count"])
        if args.refresh_cache:
            refresh_cache(args.refresh_cache, remote)
    else:
        note("DRY_RUN: 未写入权威文件")
    dump_json(report, args.out)
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
