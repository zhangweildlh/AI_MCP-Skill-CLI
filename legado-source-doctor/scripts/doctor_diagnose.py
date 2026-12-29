# -*- coding: utf-8 -*-
"""阶段 3：逐源真机诊断，定位失败阶段、错误类别与出错源码行（自动精修的输入）。

对 check_result.json 中判定为 INVALID 的源逐个调用 debug_source，
解析四链路逐步日志，输出失败阶段（search/detail/toc/content）、
错误类别（JS_ECMASCRIPT / CSS_SELECTOR / JSONPATH / NETWORK / TIMEOUT / EMPTY_RESULT 等）
与出错源码行，供 doctor_fix.py 生成定点补丁。

用法：
  python doctor_diagnose.py --in check_result.json --out diagnose.json --limit 0
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import LegadoMCP, dump_json, load_config, load_json, note  # noqa: E402

STAGE_MARKS = [
    ("content", "︾开始解析正文页"),
    ("toc", "︾开始解析目录页"),
    ("detail", "︾开始解析详情页"),
    ("search", "︾开始解析搜索页"),
]
ERR_RE = re.compile(r"(?:com\.script\.ScriptException:\s*)?(org\.htmlunit[^\n]*|java\.[^\n]*Exception[^\n]*|Error:\s*[^\n]+|[^\n]*Exception:[^\n]*)")


def diagnose(text):
    last_stage = "unknown"
    order = {s: i for i, (s, _) in enumerate(STAGE_MARKS)}
    for line in text.splitlines():
        for st, mark in STAGE_MARKS:
            if mark in line:
                if last_stage == "unknown" or order[st] < order.get(last_stage, 99):
                    last_stage = st
                break
    m = ERR_RE.search(text)
    err = m.group(1).strip()[:220] if m else ""
    if "EcmaError" in err:
        code = "JS_ECMASCRIPT"
    elif "SelectorParseException" in err:
        code = "CSS_SELECTOR"
    elif "PathNotFoundException" in err or "InvalidPathException" in err:
        code = "JSONPATH"
    elif any(k in err for k in ("UnknownHost", "ConnectException", "SocketException")):
        code = "NETWORK"
    elif "timeout" in err.lower() or "超时" in err:
        code = "TIMEOUT"
    elif err:
        code = "OTHER_EXCEPTION"
    else:
        code = "EMPTY_RESULT"
    bc = re.search(r"◇书籍总数:(\d+)", text)
    cc = re.search(r"◇目录总数:(\d+)", text)
    ok = (last_stage == "content" and not err and "正文页解析完成" in text)
    return {"stage": last_stage, "error_code": code, "error_detail": err,
            "book_count": int(bc.group(1)) if bc else None,
            "chapter_count": int(cc.group(1)) if cc else None,
            "debug_ok": ok,
            "source_line": next((ln.strip() for ln in text.splitlines() if "→" in ln), "")[:220]}


def main():
    p = argparse.ArgumentParser(description="逐源真机诊断")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--config", default=None)
    p.add_argument("--mcp-url", default=None)
    p.add_argument("--mcp-token", default=None)
    p.add_argument("--debug-timeout", type=int, default=None)
    p.add_argument("--keyword", default=None)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()

    cfg = load_config(args)
    data = load_json(args.inp)
    items = data["items"] if isinstance(data, dict) and "items" in data else data
    targets = [x["url"] for x in items if x.get("status") == "INVALID"]
    if args.limit:
        targets = targets[:args.limit]
    done = {}
    if args.resume and os.path.isfile(args.out):
        done = {x["url"]: x for x in load_json(args.out).get("items", [])}
    todo = [u for u in targets if u not in done]
    note("DIAG_TARGETS %d (todo %d)" % (len(targets), len(todo)))

    m = LegadoMCP(cfg)
    rows = list(done.values())
    t0 = time.time()
    for i, u in enumerate(todo, 1):
        try:
            r = m.call("debug_source", {"url": u, "key": cfg["keyword"],
                                        "timeoutSec": cfg["debug_timeout"]}, retries=1, backoff=1.0)
            d = diagnose(r.get("text", ""))
            d["mcp_error"] = bool(r.get("isError"))
        except Exception as e:
            d = {"stage": "unknown", "error_code": "MCP_EXCEPTION", "debug_ok": False,
                 "error_detail": "%s: %s" % (type(e).__name__, str(e)[:120])}
        rows.append({"url": u, "diagnosis": d})
        if i % 20 == 0 or i == len(todo):
            dump_json({"total": len(rows), "items": rows,
                       "stage_dist": dict(Counter(r["diagnosis"]["stage"] for r in rows)),
                       "code_dist": dict(Counter(r["diagnosis"]["error_code"] for r in rows))},
                      args.out)
            note("DIAG %d/%d elapsed=%.0fs" % (i, len(todo), time.time() - t0))
    dump_json({"total": len(rows), "items": rows,
               "stage_dist": dict(Counter(r["diagnosis"]["stage"] for r in rows)),
               "code_dist": dict(Counter(r["diagnosis"]["error_code"] for r in rows))}, args.out)
    note("DIAG_DONE stage=%s code=%s" % (
        dict(Counter(r["diagnosis"]["stage"] for r in rows)),
        dict(Counter(r["diagnosis"]["error_code"] for r in rows))))


if __name__ == "__main__":
    main()
