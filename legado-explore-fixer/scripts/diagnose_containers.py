# -*- coding: utf-8 -*-
"""正式回归脚本：失效容器全覆盖测试与稳定可靠性判定（只读，不修改手机端）。

测试层次（与 container_rules.py 一一对应）：
- L0 容器结构层：启用状态、分类入口、标题、主键归属、style/listCount
- L1 书源与主键层：http(s) 主键、App 内存在性、enabled/enabledExplore、exploreUrl、ruleExplore
- L2 站点连通层：--recheck-live 多轮 HTTP 复测，区分 404/410、403/429、5xx、连接层异常
- L3 真机发现层：detect / retry / check_source（--recheck-mcp 可对证据不足项真机复测）
- L4 稳定性与可修性层：多轮观测一致性、保护集、瞬时失败退避、修复动作与置信度

稳定判据：只有多轮一致的 STABLE_DEAD 才允许进入 PRUNE；TRANSIENT / CONFLICT / UNTESTED
一律 HOLD 保留；detect PASS 或 retry PASS_BY_REORDER 一律 KEEP，不推翻已验证结论。

用法：
  python diagnose_containers.py --file "<权威书源.json>" \
      --detect _work/detect_result.json --retry _work/retry_focused.json \
      --connectivity _work/connectivity_result.json --web-sources _work/web_sources.json \
      --container-group "<目标容器分组名>" --recheck-live --rounds 2 \
      --out _work/container_diagnosis.json
"""
import argparse
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from common import (container_coverage, container_count, dump_json, has_group,
                    is_http_source_key, load_json, note)
from container_rules import diagnose_container, load_verdict_indexes
from mcp_client import MCP
from url_connectivity import probe


def source_state_map(web_sources):
    """从 Web 实时源快照构造书源状态索引（L1 层证据）。"""
    if not web_sources:
        return {}
    data = web_sources
    if isinstance(data, dict):
        data = data.get("data") or data.get("bookSources") or data.get("sources") or []
    return {str(s.get("bookSourceUrl") or "").strip(): {
        "enabled": bool(s.get("enabled")) if s.get("enabled") is not None else None,
        "enabledExplore": bool(s.get("enabledExplore")) if s.get("enabledExplore") is not None else None,
        "exploreUrl": s.get("exploreUrl"),
        "ruleExplore": s.get("ruleExplore"),
        "missing": False,
    } for s in data if isinstance(s, dict) and str(s.get("bookSourceUrl") or "").strip()}


# 明确连接层死信号；超时/DNS/SSL/URLError 等按未判定处理，不直接判死
CONN_DEAD_STATUS = ("CONN_FAIL_ConnectionResetError", "CONN_FAIL_ConnectionRefusedError",
                    "CONN_FAIL_RemoteDisconnected")


def live_observations(urls, rounds, workers, timeout):
    """多轮 HTTP 实时复测，返回 (每轮 {url: {"status","code"}}, {url: [PASS/DEAD/UNTESTED]})。"""
    history, obs = [], defaultdict(list)
    for rno in range(1, rounds + 1):
        cur = {}
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = [ex.submit(probe, u, timeout) for u in urls]
            for f in as_completed(futs):
                u, st, code = f.result()
                cur[u] = {"status": st, "code": code}
        history.append(cur)
        for u in urls:
            code, st = cur[u]["code"], str(cur[u]["status"] or "")
            obs[u].append("DEAD" if (code in (404, 410) or st in CONN_DEAD_STATUS)
                          else ("PASS" if code is not None else "UNTESTED"))
        note("LIVE_ROUND %d/%d done=%d" % (rno, rounds, len(cur)))
    return history, obs


def mcp_check_unverified(urls, detect, retry, batch_size, timeout, pause):
    """对证据不足的既有容器 URL 调 MCP check_source 分批真机复测。"""
    d, r, _, _ = load_verdict_indexes(detect, retry)
    targets = [u for u in urls if not (d.get(u, {}).get("status") == "PASS"
                                       or r.get(u, {}).get("retry_status") == "PASS_BY_REORDER")]
    if not targets:
        return {}, {}
    note("MCP_CHECK_TARGETS:", len(targets), "BATCH:", batch_size)
    m = MCP()
    bad, obs = {}, defaultdict(list)
    for i in range(0, len(targets), batch_size):
        batch = targets[i:i + batch_size]
        try:
            res = m.call("check_source", {"urls": batch, "timeoutSec": timeout})
            txt = res.get("text", "")
            import re
            pat = re.compile(r"✗\s+[^\(]*\((https?://[^)]+)\):([^\n|]*)")
            found = pat.findall(txt)
            for u, reason in found:
                bad[u.strip()] = reason.strip()
            bad_set = {u.strip() for u, _ in found}
            timed_out = "整批超时" in txt or (res.get("isError") and not found)
            for u in batch:
                if timed_out:
                    obs[u].append("UNTESTED")
                else:
                    obs[u].append("DEAD" if u in bad_set else "PASS")
            note("MCP_CHECK_BATCH %d/%d bad=%d timeout=%s" %
                 (i // batch_size + 1, (len(targets) + batch_size - 1) // batch_size,
                  len(found), timed_out))
        except Exception as e:
            for u in batch:
                obs[u].append("UNTESTED")
            note("MCP_CHECK_BATCH %d ERROR %s" % (i // batch_size + 1, type(e).__name__))
        time.sleep(pause)
    return bad, obs


def main():
    p = argparse.ArgumentParser(description="失效容器全覆盖测试与稳定可靠性判定（只读）")
    p.add_argument("--file", required=True, help="权威书源 JSON（限定复查范围）")
    p.add_argument("--detect", required=True, help="detect_result.json")
    p.add_argument("--retry", help="retry_focused.json / retry_result.json")
    p.add_argument("--connectivity", help="url_connectivity.py 输出")
    p.add_argument("--check", help="batch_check_source.py 输出（可选）")
    p.add_argument("--web-sources", help="Web 实时源快照 _work/web_sources.json（L1 层证据）")
    p.add_argument("--container-group", default="", help="只处理该容器分组；留空=全部")
    p.add_argument("--rounds", type=int, default=2, help="稳定性复测轮次（>=2 才可判 STABLE_DEAD）")
    p.add_argument("--recheck-live", action="store_true", help="对既有容器 URL 多轮实时 HTTP 复测")
    p.add_argument("--recheck-workers", type=int, default=16)
    p.add_argument("--recheck-timeout", type=int, default=10)
    p.add_argument("--recheck-mcp", action="store_true", help="对证据不足项用 MCP check_source 真机复测")
    p.add_argument("--batch-size", type=int, default=25, help="check_source 单批 <=50")
    p.add_argument("--pause", type=float, default=0.2)
    p.add_argument("--out", required=True, help="诊断结果输出路径")
    args = p.parse_args()

    local = load_json(args.file)
    if isinstance(local, dict):
        local = local.get("data") or local.get("bookSources") or local.get("sources") or []
    all_urls = sorted({str(s.get("bookSourceUrl") or "").strip() for s in local
                       if str(s.get("bookSourceUrl") or "").strip()})
    invalid_keys = [u for u in all_urls if not is_http_source_key(u)]
    urls = [u for u in all_urls if is_http_source_key(u)]
    note("INVALID_PK_KEYS:", invalid_keys, "(excluded from scope)")
    detect, retry, conn, check = load_verdict_indexes(
        load_json(args.detect),
        load_json(args.retry) if args.retry else None,
        load_json(args.connectivity) if args.connectivity else None,
        load_json(args.check) if args.check else None)
    state_map = source_state_map(load_json(args.web_sources) if args.web_sources else None)

    observations = {}
    if args.recheck_live:
        history, obs = live_observations(urls, max(1, args.rounds),
                                         args.recheck_workers, args.recheck_timeout)
        conn = dict(conn)
        conn.update(history[-1])
        observations = obs
    if args.recheck_mcp:
        bad, mcp_obs = mcp_check_unverified(urls, detect, retry,
                                            min(50, args.batch_size), 240, args.pause)
        check = dict(check)
        check.update({u: {"check_bad": v} for u, v in bad.items()})
        for u, vals in mcp_obs.items():
            observations.setdefault(u, []).extend(vals)

    m = MCP()
    before_total = container_count(m)
    cov = container_coverage(m, urls)
    items = []
    unknown_state = 0
    for u in urls:
        # 未提供实时快照时书源层状态未知：传 None 跳过书源层判据，
        # 不臆断 SOURCE_NOT_FOUND（该码会直接进入 PRUNE，属高危误判）
        sstate = state_map.get(u)
        if sstate is None:
            unknown_state += 1
        for c in cov.get(u, []):
            if args.container_group and not has_group(c.get("groupName"), args.container_group):
                continue
            items.append(diagnose_container(
                u, c, detect, retry, conn, check, sstate,
                observations.get(u), args.container_group))
    if unknown_state:
        note("SOURCE_STATE_UNKNOWN:", unknown_state,
             "(未提供 --web-sources 或快照缺该主键，跳过书源层判据)")

    summary = {
        "container_total": before_total,
        "diagnosed_containers": len(items),
        "scope_urls": len(urls),
        "source_state_unknown": unknown_state,
        "failure_code": dict(Counter(x["failure_code"] for x in items)),
        "failure_layer": dict(Counter(x["failure_layer"] for x in items)),
        "stability": dict(Counter(x["stability"] for x in items)),
        "repairable": dict(Counter(x["repairable"] for x in items)),
        "repair_action": dict(Counter(x["repair_action"] for x in items)),
        "confidence": dict(Counter(x["confidence"] for x in items)),
    }
    plan = defaultdict(list)
    for x in items:
        if x["repair_action"] not in ("KEEP", "HOLD"):
            plan[x["repair_action"]].append({"id": x["id"], "url": x["url"],
                                             "groupName": x["groupName"],
                                             "failure_code": x["failure_code"],
                                             "stability": x["stability"]})
    note("DIAGNOSIS_SUMMARY:", summary)
    note("REPAIR_PLAN:", {k: len(v) for k, v in plan.items()})
    dump_json({"summary": summary, "options": {
        "container_group": args.container_group, "rounds": args.rounds,
        "recheck_live": args.recheck_live, "recheck_mcp": args.recheck_mcp},
        "invalid_pk_keys": invalid_keys,
        "repair_plan": dict(plan), "items": items}, args.out)
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
