# -*- coding: utf-8 -*-
"""正式回归脚本：书源 / 发现容器站点的 HTTP 连通性并发探测。

判据（离线分类自 conversation-review/connectivity.py，已参数化）：
- HTTP 404 / 410 或连接层异常（DNS/超时/拒绝/SSL 等）→ dead（不可达）
- 其余 HTTP 状态 → to_check（需进一步用 debug_source / check_source 判定规则有效性）
只输出技术字段，不输出任何书名或正文。

用法：
  python url_connectivity.py --in _work/sources.json --out _work/connectivity_result.json \
      [--workers 16] [--timeout 10] [--web-url http://host:1122]
"""
import argparse
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from common import dump_json, load_json, note

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (Linux; Android 13)"


def extract_urls(data, url_key="bookSourceUrl"):
    if isinstance(data, dict):
        data = data.get("data") or data.get("sources") or data.get("bookSources") or []
    if isinstance(data, list):
        if data and isinstance(data[0], str):
            return list(dict.fromkeys(u.strip() for u in data if u.strip()))
        return list(dict.fromkeys(
            str(s.get(url_key) or "").strip() for s in data
            if isinstance(s, dict) and str(s.get(url_key) or "").strip()))
    raise ValueError("无法从输入提取 URL 列表")


def probe(u, timeout=10):
    clean = u.split("#")[0].strip()
    if not clean.startswith("http"):
        clean = "http://" + clean
    # 非 ASCII 路径须百分号编码，避免 UnicodeEncodeError 被误判为站点不可达
    parts = urllib.parse.urlsplit(clean)
    clean = urllib.parse.urlunsplit((
        parts.scheme, parts.netloc,
        urllib.parse.quote(parts.path, safe="/:@!$&'()*+,;=%"),
        urllib.parse.quote(parts.query, safe="/:@!$&'()*+,;=%?="),
        parts.fragment))
    try:
        req = urllib.request.Request(clean, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return u, "HTTP_%d" % r.status, r.status
    except urllib.error.HTTPError as e:
        return u, "HTTP_%d" % e.code, e.code
    except Exception as e:
        return u, "CONN_FAIL_" + type(e).__name__, None


def main():
    p = argparse.ArgumentParser(description="HTTP 连通性并发探测（404/410/连接失败判不可达）")
    p.add_argument("--in", dest="inp", required=True, help="书源 JSON 或 URL 数组 JSON")
    p.add_argument("--out", required=True, help="探测结果输出路径")
    p.add_argument("--url-key", default="bookSourceUrl")
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--timeout", type=int, default=10)
    p.add_argument("--pause", type=float, default=0.0, help="可选限流（一般不需要）")
    args = p.parse_args()

    urls = extract_urls(load_json(args.inp), args.url_key)
    note("PROBE_TARGETS:", len(urls))
    out = {}
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = [ex.submit(probe, u, args.timeout) for u in urls]
        for i, f in enumerate(as_completed(futs), 1):
            u, st, code = f.result()
            out[u] = {"status": st, "code": code}
            if i % 200 == 0 or i == len(futs):
                note("PROGRESS %d/%d" % (i, len(futs)))
    dead = sorted(u for u, d in out.items()
                  if d["code"] in (404, 410) or d["code"] is None)
    to_check = sorted(set(out) - set(dead))
    note("STATUS_DIST:", Counter(d["status"] for d in out.values()).most_common(12))
    note("CONN_DEAD:", len(dead), "TO_CHECK:", len(to_check))
    dump_json({"all": out, "dead": dead, "to_check": to_check}, args.out)
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
