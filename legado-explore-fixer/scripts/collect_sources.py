# -*- coding: utf-8 -*-
"""阶段0：书源收集。支持两种来源（优先级 MCP实时 > 用户JSON文件）。
来源由用户显式指定；未指定时交互询问，不自行假设。

用法：
  python collect_sources.py --source mcp --group "目标分组" --out _work/sources.json
  python collect_sources.py --source json --file "D:/x.json" --group "目标分组" --out _work/sources.json
  python collect_sources.py --out _work/sources.json        # 未指定来源→交互询问
"""
import json
import sys
from mcp_client import MCP
from common import load_json, dump_json, filter_sources

FIELDS = ("bookSourceName", "bookSourceUrl", "enabledExplore", "exploreUrl", "ruleExplore", "bookSourceGroup")


def ask_source():
    print("请确认本批书源的来源（优先级：MCP实时 > 用户JSON文件）：")
    print("  1) mcp  —— 经 dynamic-mcp 从 legado T App 实时获取（推荐/优先）")
    print("  2) json —— 我指定的书源 JSON 文件（请同时给出绝对路径）")
    try:
        choice = input("输入 1 或 2：").strip()
    except EOFError:
        choice = ""
    if choice == "1":
        return "mcp", None
    if choice == "2":
        path = input("请输入书源 JSON 绝对路径：").strip().strip('"')
        return "json", path
    print("未得到明确选择，终止。请重新运行并指定 --source 或交互输入。", file=sys.stderr)
    sys.exit(2)


def ask_group(group):
    if group:
        return group
    try:
        ans = input("目标分组标记（回车表示不按分组过滤，全量）：").strip()
    except EOFError:
        ans = ""
    return ans


def slim(s):
    return {k: s.get(k) for k in FIELDS}


def parse_sources_text(text):
    """从 list_sources 文本中解析书源数组；容错截断（丢弃末尾不完整项）。"""
    start = text.find("[")
    if start < 0:
        return []
    body = text[start:]
    try:
        arr = json.loads(body)
        return arr if isinstance(arr, list) else []
    except Exception:
        pass
    # 截断兜底：逐个对象切分，保留完整项
    objs, depth, buf = [], 0, []
    for ch in body[1:]:
        if ch == "{":
            if depth == 0:
                buf = []
            depth += 1
        if depth:
            buf.append(ch)
        if ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    objs.append(json.loads("".join(buf)))
                except Exception:
                    pass
    return objs


def from_mcp(search=""):
    m = MCP()
    args = {"search": search} if search else {}
    r = m.call("list_sources", args)
    if r.get("isError"):
        print("LIST_SOURCES_FAIL:", r.get("text", "")[:200], file=sys.stderr)
        sys.exit(1)
    text = r.get("text", "")
    arr = parse_sources_text(text)
    truncated = ("已截断" in text) or (not text.rstrip().endswith("]"))
    lacks_explore = bool(arr) and "exploreUrl" not in (arr[0] or {})
    if truncated or lacks_explore:
        reason = "响应被服务端截断" if truncated else "列表摘要不含发现入口与发现规则字段"
        print("LIST_SOURCES_INCOMPLETE: MCP %s（解析到 %d 条），改用 Web 全量读取"
              % (reason, len(arr)), file=sys.stderr)
        from web_client import WebClient
        try:
            arr = WebClient().get_book_sources()
        except Exception as e:
            if arr:
                print("WEB_FALLBACK_FAIL: %s %s；继续使用已解析的 %d 条"
                      % (type(e).__name__, str(e)[:120], len(arr)), file=sys.stderr)
            else:
                print("WEB_FALLBACK_FAIL:", type(e).__name__, str(e)[:160], file=sys.stderr)
                sys.exit(1)
        else:
            print("SOURCE_FALLBACK_WEB: %d" % len(arr), file=sys.stderr)
    return arr


def from_json(path):
    data = load_json(path)
    if isinstance(data, dict):
        data = data.get("bookSources") or data.get("sources") or []
    return data


def main():
    import argparse
    p = argparse.ArgumentParser(description="阶段0：书源收集（来源交互确认 + 分组过滤）")
    p.add_argument("--source", choices=["mcp", "json"], help="书源来源；未指定则交互询问")
    p.add_argument("--file", help="来源=json 时的书源 JSON 绝对路径")
    p.add_argument("--group", default="", help="目标分组标记；未指定则交互询问")
    p.add_argument("--search", default="", help="MCP 实时枚举时的名称或主键过滤（不匹配分组名）")
    p.add_argument("--out", required=True, help="输出 sources.json 路径")
    args = p.parse_args()

    source, path = args.source, args.file
    if source is None:
        source, path = ask_source()
    if source == "json" and not path:
        path = input("请输入书源 JSON 绝对路径：").strip().strip('"')
    group = ask_group(args.group)

    raw = from_mcp(args.search) if source == "mcp" else from_json(path)
    filtered = filter_sources(raw, group)
    out = [slim(s) for s in filtered]
    dump_json(out, args.out)
    print(f"SOURCE: {source}")
    print(f"GROUP_FILTER: {group or '(none)'} ")
    print(f"SOURCE_COUNT: {len(out)} (raw={len(raw)})")
    print("SAVED:", args.out)


if __name__ == "__main__":
    main()
