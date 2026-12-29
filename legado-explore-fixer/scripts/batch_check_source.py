# -*- coding: utf-8 -*-
"""正式回归脚本：经 MCP check_source 分批批量校验，解析坏源 URL 与原因。

判据固化自 conversation-review/run_check.py（已参数化）：
- 单批 <=50（App 侧硬上限），默认 25；整批超时与异常单独记录，不静默丢弃。
- 校验期 debug_source/eval_js 报忙，须避免与实测任务并发。
只输出技术字段，不输出任何书名或正文。

用法：
  python batch_check_source.py --urls _work/connectivity_result.json \
      --out _work/check_result.json --batch-size 25 --timeout 240
"""
import argparse
import re
import time
from collections import Counter

from common import dump_json, load_json, note
from mcp_client import MCP

DEFAULT_PAT = re.compile(r"✗\s+[^\(]*\((https?://[^)]+)\):([^\n|]*)")


def extract_urls(data):
    if isinstance(data, dict):
        if "to_check" in data:
            return list(data["to_check"])
        data = data.get("data") or data.get("sources") or data.get("bookSources") or data.get("urls") or []
    if isinstance(data, list):
        if data and isinstance(data[0], str):
            return list(dict.fromkeys(u.strip() for u in data if u.strip()))
        return list(dict.fromkeys(
            str(s.get("bookSourceUrl") or "").strip() for s in data
            if isinstance(s, dict) and str(s.get("bookSourceUrl") or "").strip()))
    raise ValueError("无法从输入提取 URL 列表")


def main():
    p = argparse.ArgumentParser(description="MCP check_source 分批批量校验")
    p.add_argument("--urls", required=True, help="URL 数组 JSON / 连通性结果 JSON / 书源 JSON")
    p.add_argument("--out", required=True, help="坏源结果输出路径")
    p.add_argument("--batch-size", type=int, default=25)
    p.add_argument("--timeout", type=int, default=240)
    p.add_argument("--pause", type=float, default=0.2)
    args = p.parse_args()

    urls = extract_urls(load_json(args.urls))
    note("CHECK_TARGETS:", len(urls), "BATCH:", args.batch_size)
    m = MCP()
    bad, timed_out = {}, []
    t0 = time.time()
    total_batches = (len(urls) + args.batch_size - 1) // args.batch_size
    for i in range(0, len(urls), args.batch_size):
        batch = urls[i:i + args.batch_size]
        bno = i // args.batch_size + 1
        try:
            r = m.call("check_source", {"urls": batch, "timeoutSec": args.timeout})
            txt = r.get("text", "")
            found = DEFAULT_PAT.findall(txt)
            for u, reason in found:
                bad[u.strip()] = reason.strip()
            is_to = "整批超时" in txt or r.get("isError") and not found
            if is_to:
                timed_out.append(batch)
            note("BATCH %d/%d size=%d bad=%d timeout=%s elapsed=%.0fs" %
                 (bno, total_batches, len(batch), len(found), is_to, time.time() - t0))
        except Exception as e:
            timed_out.append(batch)
            note("BATCH %d/%d ERROR %s" % (bno, total_batches, type(e).__name__))
        time.sleep(args.pause)
    dump_json({"bad": bad, "timed_out_batches": timed_out, "checked": len(urls)}, args.out)
    note("CHECK_DONE checked=%d bad=%d timeout_batches=%d elapsed=%.0fs" %
         (len(urls), len(bad), len(timed_out), time.time() - t0))
    note("BAD_REASON_DIST:", Counter(bad.values()).most_common(10))
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
