# -*- coding: utf-8 -*-
"""阶段0+：Web 全量实时书源读取、权威文件一致性核验与 URL 边界报告。

Web /getBookSources 流式返回全库（无 MCP 字符截断），适合作为「文件与 App 实时一致」
的权威坐实手段，并产出 _work/web_sources.json 供后续保态写回作基底。
只输出技术字段，不输出任何书名或正文。

用法：
  python web_consistency.py --file "D:/x.json" --out _work/web_sources.json \
      [--web-url http://host:1122] [--json-out _work/consistency.json]
"""
import argparse
import json
import sys

from common import dump_json, load_json, url_boundary_report
from web_client import WebClient, USER_STATE_FIELDS


def main():
    p = argparse.ArgumentParser(description="阶段0+：Web 全量一致性核验与实时源快照")
    p.add_argument("--file", required=True, help="权威书源 JSON 路径")
    p.add_argument("--out", default="_work/web_sources.json", help="实时源快照输出路径")
    p.add_argument("--json-out", help="核验报告 JSON 路径")
    p.add_argument("--web-url", default="", help="Web 服务基地址；缺省从 MCP 桥接配置推导主机 + 1122")
    p.add_argument("--fields", nargs="+",
                   default=["exploreUrl", "ruleExplore", "bookSourceGroup", "enabled",
                            "enabledExplore"] + list(USER_STATE_FIELDS),
                   help="逐字段比对清单")
    args = p.parse_args()

    local = load_json(args.file)
    if isinstance(local, dict):
        local = local.get("bookSources") or local.get("sources") or []
    web = WebClient(args.web_url)
    remote = web.get_book_sources()
    lm = {str(s.get("bookSourceUrl") or ""): s for s in local}
    rm = {str(s.get("bookSourceUrl") or ""): s for s in remote}
    common_urls = sorted(set(lm) & set(rm))
    fields = list(dict.fromkeys(args.fields))
    diff = {k: sum(1 for u in common_urls if lm[u].get(k) != rm[u].get(k)) for k in fields}
    report = {
        "file": args.file,
        "web_base": web.base,
        "file_count": len(local),
        "web_total": len(remote),
        "only_in_file": sorted(set(lm) - set(rm)),
        "only_in_web_count": len(set(rm) - set(lm)),
        "field_diff": diff,
        "consistent": not (set(lm) - set(rm)) and not any(diff.values()),
        "url_boundary": url_boundary_report(local),
    }
    print("FILE_COUNT:", report["file_count"], "WEB_TOTAL:", report["web_total"])
    print("ONLY_IN_FILE:", len(report["only_in_file"]), "ONLY_IN_WEB:", report["only_in_web_count"])
    print("FIELD_DIFF:", diff)
    print("URL_BOUNDARY:", report["url_boundary"])
    print("CONSISTENT:", report["consistent"])
    dump_json(remote, args.out)
    print("SAVED:", args.out)
    if args.json_out:
        dump_json(report, args.json_out)
        print("SAVED:", args.json_out)
    if not report["consistent"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
