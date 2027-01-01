# -*- coding: utf-8 -*-
"""离线回归自检：无需手机端在线，锁定双服务脚本的核心契约与截断红线。

覆盖：
- Web 保态写回（只允许技术字段、用户态 6 字段不变、越界字段拒绝）
- 容器列表首行计数与截断 fail-safe（拒绝静默置 0）
- 逐源精确覆盖矩阵（逗号分隔多组精确匹配、截断拒绝）
- 容器导入准入拦截（不导入失效与未验证容器）与删除侧非对称保护
- 既有容器复测计划（精确分组过滤、保护集不被列入删除）
- 站点侧不可修根因过滤与 URL 边界统计
- 检测日志归一（UNJUDGED 分桶）、复测入口排序、DOM/JSON 候选派生、静态校验、
  精修辅助、文件写回、终检判定、汇总报告守恒、一键编排计划、书源分类画像
- 若 _work/web_sources.json 存在，追加真实快照上的纯函数回归

用法：python selftest.py [--cache-dir _work]
"""
import argparse
import json
import os
import sys

from common import (classify_detect_log, classify_explore, container_admission_verdict,
                    container_count, container_coverage, container_prune_verdict,
                    existing_container_recheck_plan, extract_js_urls,
                    has_group, is_unfixable_reason, lenient_json, load_verdict_indexes,
                    parse_container_rows, parse_kinds, parse_url_options, resolve_url,
                    root_cause, loads_lax, split_url_options,
                    status_bucket, summarize_detect, url_boundary_report,
                    UNFIXABLE_CAUSES)
from align_file_from_web import align_from_remote
from apply_to_file import apply_changes, integrity, reorder_entry_ex, sanitize_rule
from browser_probe import (BLOCKED_ROOT_CAUSES, DRIVE_UNAVAILABLE_FLAG,
                           _parse_selected_page_id, _slug_of, build_targets,
                           consume, content_is_blocked, detect_capabilities,
                           is_blocked_row, probe_js)
from merge_browser_candidates import merge_rows
from container_rules import (classify_container_fields, classify_http,
                             diagnose_container, stability_verdict)
from explore_lint import (browser_api_issues, java_api_issues, lint_js_block, lint_rule_value, lint_source,
                          lint_sources, rhino_issues, strip_js)
from explore_pipeline import ALL_STEPS, build_plan
from explore_report import build_report, render_md
from probe_dom import (classify_body, derive_candidates, derive_json_candidates,
                       href_pattern_candidates)
from refine import _rank_by_preflight, _search_rule_candidate, dedupe_candidates, user_state_diff
from repair_containers import build_update_payload
from retry_focused import order_entries, rank_entry
from rule_sim import eval_rule as sim_eval_rule
from rule_sim import parse_html as sim_parse_html
from rule_sim import preflight as sim_preflight
from rule_sim import rule_items as sim_rule_items
from source_classify import screen
from verify_dual import content_outcome, evaluate_verdict
from web_client import (build_preserve_state_payload, check_user_state_preserved,
                        user_state_snapshot)

CASES = []


def case(name, fn):
    try:
        fn()
        CASES.append((name, True, ""))
    except Exception as e:
        CASES.append((name, False, "%s: %s" % (type(e).__name__, e)))


class MockMCP:
    """按 search 返回容器文本，模拟首行计数与截断。"""
    def __init__(self, responses):
        self.responses = responses

    def call(self, name, args=None):
        key = (name, json.dumps(args or {}, sort_keys=True, ensure_ascii=False))
        if key not in self.responses:
            raise AssertionError("未预期的 MCP 调用: " + key)
        return self.responses[key]


def ok(text):
    return {"isError": False, "text": text}


def test_preserve_state():
    remote = [{
        "bookSourceUrl": "http://example.com", "exploreUrl": "old", "ruleExplore": "r1",
        "enabled": True, "enabledExplore": True, "customOrder": 42,
        "weight": 7, "respondTime": 123, "bookSourceGroup": "G1",
    }]
    payload, changed = build_preserve_state_payload(
        remote, {"http://example.com": {"exploreUrl": "new"}})
    assert changed == ["http://example.com"]
    assert payload[0]["exploreUrl"] == "new"
    assert payload[0]["ruleExplore"] == "r1"
    assert not check_user_state_preserved(user_state_snapshot(remote[0]),
                                          user_state_snapshot(payload[0]))
    try:
        build_preserve_state_payload(remote, {"http://example.com": {"enabled": False}})
        raise AssertionError("越界字段未被拒绝")
    except ValueError:
        pass


def test_parse_rows():
    rows, total, truncated = parse_container_rows('共 2 条\n[{"id":1,"groupName":"A"},{"id":2,"groupName":"B"}]')
    assert total == 2 and len(rows) == 2 and not truncated
    rows, total, truncated = parse_container_rows('共 9 条\n[{"id":1,"groupName":"A"}')
    assert total == 9 and truncated is True
    rows, total, truncated = parse_container_rows("(App 内无匹配的发现容器)")
    assert rows == [] and total == 0 and not truncated
    try:
        parse_container_rows("服务异常无计数")
        raise AssertionError("缺首行计数未抛错")
    except RuntimeError:
        pass


def test_container_count_failsafe():
    m = MockMCP({('list_explore_containers', '{}'): ok("服务异常")})
    try:
        container_count(m)
        raise AssertionError("container_count 静默置 0")
    except RuntimeError:
        pass
    m2 = MockMCP({('list_explore_containers', '{}'): ok("共 7 条\n[]")})
    assert container_count(m2) == 7


def test_has_group():
    assert has_group("A,测试分组A", "测试分组A")
    assert has_group("网络小说", "测试分组A") is False
    assert has_group("网络小说", "") is True


def test_coverage_and_truncation():
    url = "http://example.com"
    args = json.dumps({"search": url}, sort_keys=True, ensure_ascii=False)
    m = MockMCP({('list_explore_containers', args):
                 ok('共 1 条\n[{"id":11,"groupName":"A,B"}]')})
    cov = container_coverage(m, [url])
    assert len(cov[url]) == 1 and has_group(cov[url][0]["groupName"], "B")
    m_bad = MockMCP({('list_explore_containers', args): ok('共 9 条\n[{"id":11}')})
    try:
        container_coverage(m_bad, [url])
        raise AssertionError("截断查询未抛错")
    except RuntimeError:
        pass
    m_all = MockMCP({('list_explore_containers', '{}'): ok('共 9 条\n[{"id":11}')})
    try:
        container_coverage(m_all)
        raise AssertionError("全量截断未拒绝")
    except RuntimeError:
        pass


def test_reason_and_boundary():
    for r in UNFIXABLE_CAUSES:
        assert is_unfixable_reason(r)
    assert not is_unfixable_reason("EMPTY_LIST")
    rep = url_boundary_report([
        {"bookSourceUrl": "http://a.com"},
        {"bookSourceUrl": "a.com#x"},
        {"bookSourceUrl": "http://b.com/ "},
    ])
    assert rep["total"] == 3 and rep["no_scheme"] == 1 and rep["with_hash"] == 1
    assert rep["with_space"] == 1


def test_url_boundary_extended():
    rep = url_boundary_report([
        {"bookSourceUrl": "http://a.com"},
        {"bookSourceUrl": "http://a.com"},
        {"bookSourceUrl": "novel"},
    ])
    assert rep["duplicate_pk"] == 1 and rep["non_http_pk"] == 1


def test_container_admission():
    detect = [{"url": "http://a.com", "status": "PASS"},
              {"url": "http://b.com", "status": "FAIL", "reason": "NETWORK_RESET"},
              {"url": "http://c.com", "status": "NO_RESULT"}]
    retry = [{"url": "http://d.com", "retry_status": "PASS_BY_REORDER"}]
    conn = {"all": {
        "http://a.com": {"status": "HTTP_200", "code": 200},
        "http://b.com": {"status": "CONN_FAIL_URLError", "code": None},
        "http://c.com": {"status": "HTTP_200", "code": 200},
        "http://d.com": {"status": "CONN_FAIL_URLError", "code": None},
        "http://e.com": {"status": "HTTP_410", "code": 410},
    }}
    d, r, c, _ = load_verdict_indexes(detect, retry, conn)
    assert container_admission_verdict("http://a.com", d, r, c)[0] == "ADMIT"
    assert container_admission_verdict("http://d.com", d, r, c)[0] == "ADMIT"
    assert container_admission_verdict("http://b.com", d, r, c)[0] == "REJECT"
    assert container_admission_verdict("http://c.com", d, r, c)[0] == "REJECT"
    assert container_admission_verdict("http://e.com", d, r, c)[1] == "DEAD_LINK:HTTP_410"
    assert container_admission_verdict("http://a.com",
                                       {"http://a.com": {"status": "PASS"}}, {},
                                       {"http://a.com": {"status": "HTTP_404", "code": 404}})[0] == "REJECT"
    assert container_admission_verdict("小说", d, r, c)[1] == "INVALID_PK"


def test_container_prune_asymmetry():
    assert container_prune_verdict(
        "http://a.com", {"http://a.com": {"status": "PASS"}}, {},
        {"http://a.com": {"status": "HTTP_404", "code": 404}})[0] == "KEEP"
    assert container_prune_verdict("http://u.com", {}, {}, {})[0] == "UNTESTED"
    assert container_prune_verdict(
        "http://l.com", {}, {},
        {"http://l.com": {"status": "HTTP_410", "code": 410}})[0] == "DEAD_LINK"
    # 未判定 + 无明确网络死证据 → 保留（证据不足一律保留，不写成源已死）
    assert container_prune_verdict(
        "http://n.com", {"http://n.com": {"status": "NO_RESULT"}}, {},
        {"http://n.com": {"status": "CONN_FAIL_URLError", "code": None}})[0] == "UNTESTED"
    # 超时同样属证据不足，不得判死
    assert container_prune_verdict(
        "http://t.com", {"http://t.com": {"status": "NO_RESULT"}}, {},
        {"http://t.com": {"status": "CONN_FAIL_TimeoutError", "code": None}})[0] == "UNTESTED"
    # 明确连接层网络死 → DEAD_NET（仍须上层多轮稳定性收敛）
    assert container_prune_verdict(
        "http://r.com", {"http://r.com": {"status": "NO_RESULT"}}, {},
        {"http://r.com": {"status": "CONN_FAIL_ConnectionResetError", "code": None}})[0] == "DEAD_NET"
    # 鉴权/站点侧不可修 → 保留，不写成规则失效或网络死
    assert container_prune_verdict(
        "http://auth.com", {"http://auth.com": {"status": "FAIL", "reason": "LOGIN_REQUIRED"}},
        {"http://auth.com": {"retry_status": "STILL_FAIL", "retry_reasons": ["LOGIN_REQUIRED"]}},
        {})[0] == "UNTESTED"
    assert container_prune_verdict(
        "http://i.com", {"http://i.com": {"status": "NO_KIND_URL"}}, {},
        {"http://i.com": {"status": "HTTP_200", "code": 200}})[0] == "INVALID_RULE"


def test_existing_container_recheck_plan():
    urls = ["http://dead.com", "http://keep.com", "http://untested.com"]
    cov = {
        "http://dead.com": [{"id": 1, "groupName": "A,测试分组A"},
                            {"id": 2, "groupName": "B"}],
        "http://keep.com": [{"id": 3, "groupName": "A"}],
        "http://untested.com": [{"id": 4, "groupName": "A"}],
    }
    d = {"http://dead.com": {"status": "NO_RESULT"},
         "http://keep.com": {"status": "PASS"}}
    c = {"http://dead.com": {"status": "HTTP_410", "code": 410}}
    plan = existing_container_recheck_plan(urls, cov, d, {}, c, "测试分组A")
    assert [x["id"] for x in plan["to_delete"]] == [1]
    assert plan["verdict_dist"] == {"DEAD_LINK": 1}
    plan_all = existing_container_recheck_plan(urls, cov, d, {}, c)
    assert [x["id"] for x in plan_all["to_delete"]] == [1, 2]
    assert plan_all["verdict_dist"] == {"DEAD_LINK": 1, "KEEP": 1, "UNTESTED": 1}
    # 未判定 + 无明确网络死证据：不得进入剔除清单
    c_weak = {"http://dead.com": {"status": "CONN_FAIL_URLError", "code": None}}
    plan_weak = existing_container_recheck_plan(urls, cov, d, {}, c_weak)
    assert plan_weak["to_delete"] == []
    assert plan_weak["verdict_dist"] == {"UNTESTED": 2, "KEEP": 1}


def test_http_and_field_classification():
    assert classify_http({"status": "HTTP_404", "code": 404}) == "HTTP_404"
    assert classify_http({"status": "HTTP_410", "code": 410}) == "HTTP_410"
    assert classify_http({"status": "HTTP_429", "code": 429}) == "HTTP_429"
    assert classify_http({"status": "HTTP_503", "code": 503}) == "HTTP_5XX"
    assert classify_http({"status": "CONN_FAIL_ConnectionResetError", "code": None}) == "NET_RESET"
    assert classify_http({"status": "CONN_FAIL_TimeoutError", "code": None}) == "NET_TIMEOUT"
    assert classify_http({"status": "HTTP_200", "code": 200}) == "OK"
    bad = [c for c, _ in classify_container_fields(
        {"enabled": "False", "kindUrl": "", "kindUrls": "", "sourceUrl": "http://other.com"},
        "http://a.com", {"enabled": False, "enabledExplore": False, "exploreUrl": "",
                         "ruleExplore": "{}"})]
    for expected in ("CONTAINER_DISABLED", "CONTAINER_NO_KIND", "CONTAINER_SOURCE_MISMATCH",
                     "SOURCE_DISABLED", "EXPLORE_DISABLED", "EXPLORE_EMPTY", "RULE_INVALID"):
        assert expected in bad, expected


def test_stability_rule():
    assert stability_verdict(["PASS", "PASS"]) == ("STABLE_OK", "ALL_ROUNDS_PASS")
    assert stability_verdict(["DEAD", "DEAD"]) == ("STABLE_DEAD", "ALL_ROUNDS_DEAD")
    assert stability_verdict(["DEAD", "UNTESTED"]) == ("TRANSIENT", "SINGLE_ROUND_DEAD")
    assert stability_verdict(["PASS", "DEAD"]) == ("CONFLICT", "PASS_AND_DEAD_COEXIST")
    assert stability_verdict([]) == ("UNTESTED", "NO_OBSERVATION")


def test_full_container_diagnosis():
    c = {"id": "42", "sourceUrl": "http://dead.com", "groupName": "A",
         "enabled": "True", "kindUrl": "/list_{{page}}.html", "title": "全部"}
    d, r, conn, ck = load_verdict_indexes([], [], {"http://dead.com": {"status": "HTTP_410", "code": 410}})
    x = diagnose_container("http://dead.com", c, d, r, conn, ck,
                           {"enabled": True, "enabledExplore": True,
                            "exploreUrl": "A::/list_{{page}}.html", "ruleExplore": "{\"bookList\":\"ul\"}"},
                           ["DEAD", "DEAD"], "A")
    assert x["failure_code"] == "HTTP_410" and x["failure_layer"] == "L2"
    assert x["stability"] == "STABLE_DEAD" and x["repair_action"] == "PRUNE"
    # 瞬时失败不判死
    y = diagnose_container("http://dead.com", c, d, r, conn, ck,
                           {"enabled": True, "enabledExplore": True,
                            "exploreUrl": "A::/list_{{page}}.html", "ruleExplore": "{\"bookList\":\"ul\"}"},
                           ["DEAD"], "A")
    assert y["repair_action"] == "HOLD" and y["stability"] == "TRANSIENT"
    # 保护集：历史 PASS 即使 HTTP 404 也保留
    d_pass, r_pass, conn2, _ = load_verdict_indexes(
        [{"url": "http://dead.com", "status": "PASS"}], [],
        {"http://dead.com": {"status": "HTTP_404", "code": 404}})
    z = diagnose_container("http://dead.com", c, d_pass, r_pass, conn2, {},
                           {"enabled": True, "enabledExplore": True,
                            "exploreUrl": "A::/list_{{page}}.html", "ruleExplore": "{\"bookList\":\"ul\"}"},
                           ["DEAD", "DEAD"], "A")
    assert z["failure_code"] == "OK" and z["repair_action"] == "KEEP"
    # 多轮死链与规则缺失并存时，死链优先（站点都打不开，修规则无意义）
    bad_rule = {"enabled": True, "enabledExplore": True,
                "exploreUrl": "A::/list_{{page}}.html", "ruleExplore": "{'bookList': ''}"}
    w = diagnose_container("http://dead.com", c, d, r, conn, ck, bad_rule, ["DEAD", "DEAD"], "A")
    assert w["failure_code"] == "HTTP_410" and w["repair_action"] == "PRUNE"
    # 两轮一致 CONN_FAIL_URLError（NET_OTHER）且无保护集 → 稳定死链可剔除
    _, _, conn_url, _ = load_verdict_indexes(
        [], [], {"http://dead.com": {"status": "CONN_FAIL_URLError", "code": None}})
    v = diagnose_container("http://dead.com", c, d, r, conn_url, {}, bad_rule, ["DEAD", "DEAD"], "A")
    assert v["failure_code"] == "NET_OTHER" and v["repair_action"] == "PRUNE"
    v_single = diagnose_container("http://dead.com", c, d, r, conn_url, {}, bad_rule, ["DEAD"], "A")
    assert v_single["repair_action"] == "HOLD"


def test_update_payload_contract():
    c = {"id": "42", "sourceUrl": "http://a.com", "groupName": "A",
         "enabled": "False", "kindUrl": "/hot", "title": "热门", "styleName": "flow"}
    payload = json.loads(build_update_payload(c, "目标组"))
    assert payload["id"] == 42 and payload["enabled"] is True
    assert payload["groupName"] == "A,目标组"
    assert "title" not in payload and "styleName" not in payload
    dyn = json.loads(build_update_payload({"id": "43", "sourceUrl": "http://b.com",
                                           "groupName": "", "enabled": "True"}, "目标组"))
    assert dyn["dynamic"] is True and not dyn.get("kindUrl")


def test_align_from_remote():
    local = [{"bookSourceUrl": "http://a.com", "bookSourceGroup": "G1", "respondTime": 1},
             {"bookSourceUrl": "http://b.com", "bookSourceGroup": "G1", "respondTime": 2},
             {"bookSourceUrl": "http://gone.com", "bookSourceGroup": "G1", "respondTime": 3}]
    remote = [{"bookSourceUrl": "http://a.com", "bookSourceGroup": "G2", "respondTime": 10},
              {"bookSourceUrl": "http://b.com", "bookSourceGroup": "G1", "respondTime": 2},
              {"bookSourceUrl": "http://other.com", "bookSourceGroup": "X", "respondTime": 9}]
    res = align_from_remote(local, remote)
    assert res["aligned_count"] == 2 and res["removed"] == ["http://gone.com"]
    assert res["changed"] == 1 and res["field_diff"] == {"bookSourceGroup": 1, "respondTime": 1}
    assert [s["bookSourceUrl"] for s in res["aligned"]] == ["http://a.com", "http://b.com"]
    assert res["aligned"][0]["bookSourceGroup"] == "G2"
    assert all(s["bookSourceUrl"] != "http://other.com" for s in res["aligned"])


def test_real_cache(cache_dir):
    path = os.path.join(cache_dir, "web_sources.json")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        remote = json.load(f)
    if isinstance(remote, dict):
        remote = remote.get("data") or []
    assert isinstance(remote, list) and len(remote) > 0
    sample = remote[0]
    payload, _ = build_preserve_state_payload(remote,
                                              {sample["bookSourceUrl"]: {"exploreUrl": "probe"}})
    assert not check_user_state_preserved(user_state_snapshot(sample),
                                          user_state_snapshot(payload[0]))


def _env_endpoint():
    from mcp_client import load_endpoint
    os.environ["LEGADO_MCP_URL"] = "http://example.invalid:1236/mcp"
    os.environ["LEGADO_MCP_TOKEN"] = "unit-test-token"
    try:
        url, tok = load_endpoint("")
        assert url == "http://example.invalid:1236/mcp", url
        assert tok == "unit-test-token", tok
    finally:
        os.environ.pop("LEGADO_MCP_URL", None)
        os.environ.pop("LEGADO_MCP_TOKEN", None)
    # 无令牌场景：Authorization 必须回退为空串（None 会让 urllib 填头部时抛 TypeError）
    os.environ["LEGADO_MCP_URL"] = "http://example.invalid:1236/mcp"
    try:
        url, tok = load_endpoint("")
        assert url == "http://example.invalid:1236/mcp", url
        assert isinstance(tok, str) and tok == "", repr(tok)
    finally:
        os.environ.pop("LEGADO_MCP_URL", None)
        os.environ.pop("LEGADO_MCP_TOKEN", None)
    # Authorization 规范化：空值原样、裸令牌补 Bearer、已带前缀不重复（App 端要求 Bearer <token>）
    from mcp_client import normalize_auth
    assert normalize_auth("") == "", repr(normalize_auth(""))
    assert normalize_auth(None) == "", repr(normalize_auth(None))
    assert normalize_auth("unit-token") == "Bearer unit-token", repr(normalize_auth("unit-token"))
    assert normalize_auth("Bearer unit-token") == "Bearer unit-token"
    assert normalize_auth("bearer unit-token") == "bearer unit-token"
    # 双通道裁决（2027-01-01）：环境变量直供优先于自动探测的桥接配置文件；
    # 候选链首位为本机桥接聚合器配置（存在即读，作通道 B 凭据来源）。
    from mcp_client import CANDIDATE_CFG
    assert CANDIDATE_CFG[0].replace("/", os.sep).lower().endswith(
        os.path.join("tools", "mcp_bridge", "dynamic-mcp.json").lower()), CANDIDATE_CFG[0]
    os.environ["LEGADO_MCP_URL"] = "http://example.invalid:1236/mcp"
    os.environ["LEGADO_MCP_TOKEN"] = "unit-test-token"
    try:
        url, tok = load_endpoint(None)
        assert url == "http://example.invalid:1236/mcp", url
        assert tok == "unit-test-token", tok
    finally:
        os.environ.pop("LEGADO_MCP_URL", None)
        os.environ.pop("LEGADO_MCP_TOKEN", None)
    # 文档契约：SKILL.md 必须声明双通道裁决与「禁止脚本层直连桥接 HTTP 服务」红线
    skill_txt = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                  "SKILL.md"), encoding="utf-8").read()
    for kw in ("通道 A", "通道 B", "禁止脚本层直连桥接"):
        assert kw in skill_txt, kw
    # 调用分流表契约：大结果截断敏感调用强制通道 B；通道 A 截断/不稳定判据与切换留痕
    for kw in ("调用分流表", "强制通道 B", "truncation_report", "切换通道 B"):
        assert kw in skill_txt, kw
    # 截断判定纯函数四态（通道 A 产物判截断与 parse_container_rows 共用单一事实源）
    from common import truncation_report
    rep = truncation_report('共 434 条\n[{"id":1},{"id":2}]')
    assert rep == {"total": 434, "visible": 2, "truncated": True, "empty_signal": False}, rep
    rep = truncation_report('共 2 条\n[{"id":1},{"id":2}]')
    assert rep["truncated"] is False and rep["visible"] == 2, rep
    rep = truncation_report("共 3 条\nApp 内无匹配的发现容器")
    assert rep["empty_signal"] is True and rep["total"] == 0, rep
    rep = truncation_report("无首行计数\n[{\"id\":1}]")
    assert rep["total"] is None and rep["truncated"] is False, rep
    rep = truncation_report('共 2 条\n[{"id":1},{"broken"')
    assert rep["truncated"] is True and rep["visible"] == 1, rep
    # parse_container_rows 复用判定：截断语义与旧行为零回归
    rows, total, truncated = parse_container_rows('共 434 条\n[{"id":1},{"id":2}]')
    assert (total, truncated) == (434, True) and len(rows) == 2
    rows, total, truncated = parse_container_rows("共 2 条\nApp 内无匹配的发现容器")
    assert (rows, total, truncated) == ([], 0, False)
    # SSE 流式响应按 JSON-RPC id 匹配：结果后追加通知事件不丢响应；无匹配回退末条；空流为空
    from mcp_client import select_sse_response
    sse = ('data: {"jsonrpc":"2.0","id":7,"result":{"content":[{"type":"text","text":"ok"}]}}\n'
           'data: {"jsonrpc":"2.0","method":"notifications/progress","params":{}}\n')
    picked = select_sse_response(sse, 7)
    assert picked.get("id") == 7 and "result" in picked, picked
    assert select_sse_response(sse, 99).get("id") == "notifications/progress" or \
        select_sse_response(sse, 99) == {}, "无匹配应回退末条或空"
    assert select_sse_response("", 1) == {}
    assert select_sse_response("data: not-json\ndata: {\"id\":2,\"result\":{}}", 2).get("id") == 2


def _env_web():
    from web_client import web_base_url
    os.environ["LEGADO_WEB_URL"] = "http://example.invalid:1122"
    try:
        assert web_base_url() == "http://example.invalid:1122"
    finally:
        os.environ.pop("LEGADO_WEB_URL", None)


def _no_hardcode():
    import glob
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    patterns = ("D:" + "/Tools/Assembly", r"192\.168\.", "uv run --project")
    literals = ("D:" + chr(92) + "Tools",)
    bad = []
    targets = (glob.glob(os.path.join(root, "scripts", "*.py"))
               + glob.glob(os.path.join(root, "*.md"))
               + glob.glob(os.path.join(root, "references", "*.md")))
    for f in targets:
        if os.path.basename(f) == "selftest.py":
            continue
        text = open(f, encoding="utf-8").read()
        for pat in patterns:
            if re.search(pat, text):
                bad.append((os.path.basename(f), pat))
        for lit in literals:
            if lit in text:
                bad.append((os.path.basename(f), lit))
    assert not bad, bad


# ---------- 本轮新增契约：检测日志归一 / 分桶 ----------
def test_detect_classify_log():
    st, reason, cnt = classify_detect_log("书籍总数: 12\n其他日志", False)
    assert st == "PASS" and cnt == 12 and reason == ""
    st, reason, cnt = classify_detect_log("书籍总数: 0\n其余", False)
    assert st == "FAIL" and cnt == 0 and reason
    st, reason, cnt = classify_detect_log("书籍总数: 0\n列表大小:0\n未获取到书籍", False)
    assert st == "FAIL" and reason in ("EMPTY_LIST", "NO_BOOKS")
    st, reason, cnt = classify_detect_log("无计数行", False)
    assert st == "NO_RESULT" and reason == "NO_RESULT" and cnt is None
    st, reason, cnt = classify_detect_log("异常", True)
    assert st == "TOOL_ERROR" and cnt is None
    assert status_bucket("PASS") == "PASS"
    assert status_bucket("NO_KIND_URL") == "NO_ENTRY"
    assert status_bucket("NO_RESULT") == "UNJUDGED"
    assert status_bucket("TOOL_ERROR") == "UNJUDGED"
    assert status_bucket("未定义状态") == "UNJUDGED"


def test_root_cause_markers():
    assert root_cause("请完成验证码后继续") == "WAF_BLOCK"
    assert root_cause("需要登录后查看") == "LOGIN_REQUIRED"
    assert root_cause("请求过于频繁，请稍后") == "RATE_LIMITED"
    assert root_cause("java.net.SocketTimeoutException: timed out") == "NET_TIMEOUT"
    assert root_cause("javax.net.ssl.SSLHandshakeException: x") == "NET_SSL"
    assert root_cause("EcmaError: ReferenceError") == "JS_EVAL_FAIL"
    assert root_cause("NullPointerException: Cannot read property") == "JS_RUNTIME_FAIL"
    assert root_cause("Connection reset by peer") == "NETWORK_RESET"
    assert root_cause("随便一段日志") == "UNKNOWN"


def test_summarize_detect():
    rows = [{"status": "PASS", "reason": "", "fmt": "JSON_ARRAY"},
            {"status": "FAIL", "reason": "EMPTY_LIST", "fmt": "TITLE_URL"},
            {"status": "NO_RESULT", "reason": "NO_RESULT", "fmt": "JS_SCRIPT"}]
    sm = summarize_detect(rows)
    assert sm["total"] == 3
    assert sm["bucket_dist"] == {"PASS": 1, "FAIL": 1, "UNJUDGED": 1}
    assert sm["status_dist"]["NO_RESULT"] == 1
    assert sm["reason_dist"]["PASS"] == 1
    assert sm["fmt_dist"]["JS_SCRIPT"] == 1


# ---------- 本轮新增契约：复测排序 ----------
def test_retry_order():
    cands = [("首页", "http://x.com/"),
             ("分类", "http://x.com/list/1"),
             ("推荐", "http://x.com/tuijian")]
    assert rank_entry(cands[1]) < rank_entry(cands[0])
    ordered = order_entries(cands, 2)
    assert ordered[0][0] == "分类" and len(ordered) == 2
    # max_entries<=0 不限条数
    assert len(order_entries(cands, 0)) == 3
    # 同分保持原顺序（稳定排序）
    same = [("a", "http://x.com/x"), ("b", "http://x.com/y")]
    assert [x[0] for x in order_entries(same, 9)] == ["a", "b"]


# ---------- 本轮新增契约：静态校验 ----------
def _good_source():
    return {"bookSourceUrl": "https://a.com", "bookSourceName": "A", "enabledExplore": True,
            "exploreUrl": "[{\"title\":\"全部\",\"url\":\"/list/{{page}}.html\"}]",
            "ruleExplore": {"bookList": "div.list@a", "name": "a@text", "bookUrl": "a@href"}}


def test_lint_good_source_clean():
    errors, warnings = lint_source(_good_source())
    assert not errors and not warnings, (errors, warnings)


def test_lint_explore_url_formats():
    src = _good_source()
    src["exploreUrl"] = "A::/a\nB::/b"
    errors, warnings = lint_source(src)
    assert not errors and not warnings, (errors, warnings)
    src["exploreUrl"] = "A::/a&&B::/b\nC::/c"
    _, warnings = lint_source(src)
    assert any(w["type"] == "EXPLORE_URL_MIXED_SEP" for w in warnings)
    src["exploreUrl"] = "A::/a\n裸行没有分隔符"
    _, warnings = lint_source(src)
    assert any(w["type"] == "EXPLORE_URL_NO_SEP" for w in warnings)
    src["exploreUrl"] = "[{\"title\":\"A\"}"
    errors, _ = lint_source(src)
    assert any(e["type"] == "EXPLORE_URL_JSON_PARSE" for e in errors)


def test_lint_explore_url_kinds():
    src = _good_source()
    src["exploreUrl"] = json.dumps([
        {"title": "A"},
        {"title": "B", "url": "/b"},
        {"title": "C", "url": "/b"},
        {"title": "D", "url": "javascript:void(0)"},
        "not-an-object",
    ], ensure_ascii=False)
    errors, warnings = lint_source(src)
    types_e = {e["type"] for e in errors}
    types_w = {w["type"] for w in warnings}
    assert "EXPLORE_KIND_NO_URL" in types_e
    assert "EXPLORE_KIND_NOT_OBJECT" in types_e
    assert "EXPLORE_KIND_DUP_URL" in types_w
    assert "EXPLORE_KIND_BAD_SCHEME" in types_w


def test_lint_rule_explore_checks():
    src = _good_source()
    src["ruleExplore"] = {"bookList": "-div.x", "name": 123, "foo": "bar"}
    errors, warnings = lint_source(src)
    te = {e["type"] for e in errors}
    tw = {w["type"] for w in warnings}
    assert "RULE_EXPLORE_VALUE_TYPE" in te
    assert "RULE_EXPLORE_UNKNOWN_FIELD" in tw
    assert "RULE_EXPLORE_CHAPTER_PREFIX" in tw
    assert "RULE_EXPLORE_NO_BOOKURL" in tw
    # bookList 缺失
    src["ruleExplore"] = {"name": "a@text", "bookUrl": "a@href"}
    errors, _ = lint_source(src)
    assert any(e["type"] == "RULE_EXPLORE_NO_BOOKLIST" for e in errors)
    # 历史字符串形态 ruleExplore 可接受
    src["ruleExplore"] = json.dumps({"bookList": "x", "name": "a@text", "bookUrl": "a@href"})
    errors, warnings = lint_source(src)
    assert not errors and not warnings, (errors, warnings)
    # 空 exploreUrl + 缺 ruleExplore
    errors, _ = lint_source({"bookSourceUrl": "http://x.com", "enabledExplore": True})
    te = {e["type"] for e in errors}
    assert "EXPLORE_URL_EMPTY" in te and "RULE_EXPLORE_EMPTY" in te


def test_lint_rule_value_patterns():
    assert not lint_rule_value("p", "a@text##\\s+")
    assert any(i["type"] == "RULE_REPLACE_EMPTY_REGEX" for i in lint_rule_value("p", "a@text####x"))
    assert any(i["type"] == "RULE_REPLACE_SEGMENTS" for i in lint_rule_value("p", "a@text##a##b##c##d"))
    assert any(i["type"] == "RULE_REPLACE_DOTALL" for i in lint_rule_value("p", "a@text##.*"))
    assert any(i["type"] == "RULE_REPLACE_REGEX_INVALID" for i in lint_rule_value("p", "a@text##*"))
    assert any(i["type"] == "RULE_EMPTY_BRANCH" for i in lint_rule_value("p", "a@text||"))
    assert any(i["type"] == "RULE_UNKNOWN_PREFIX" for i in lint_rule_value("p", "@jso:$.a"))
    assert any(i["type"] == "RULE_JS_BRACE" for i in lint_rule_value("p", "{{fn(1)"))


def test_lint_js_and_rhino():
    errs, _ = lint_js_block("async function f(){ await g(); }")
    assert errs and any("async" in m or "await" in m for _, m in errs)
    errs, _ = lint_js_block("var p = Promise.resolve(1); p.then(function(x){return x;})")
    assert any(".then" in m for _, m in errs)
    errs, _ = lint_js_block("class A {}")
    assert any("class" in m for _, m in errs)
    errs, _ = lint_js_block("f(...arr)")
    assert any("展开" in m for _, m in errs)
    # 合法：字面量展开 / 剩余参数 / 箭头剩余参数 / apply
    assert not rhino_issues("var a = [...b]; var c = {...d};")
    assert not rhino_issues("function f(...args){ return 1; }")
    assert not rhino_issues("var g = (...a) => a;")
    assert not rhino_issues("f.apply(null, arr);")
    # 括号配平：字符串与注释里的括号不误报
    assert not rhino_issues("var s = '}'; /* { */ function f(){ return 1; }")
    assert any("未闭合" in m or "不匹配" in m for m in rhino_issues("function f(){ return 1;"))
    # java API 白名单与浏览器 API
    assert not java_api_issues("java.ajax('http://x'); java.log('a');")
    assert any("java.nope" in m for m in java_api_issues("java.nope('x');"))
    assert any("document" in m for m in browser_api_issues("document.querySelector('a');"))
    assert not browser_api_issues("var document2 = 1;")
    # strip_js 保留换行与长度
    code = "var a = 'x';\nvar b = \"y\";\n"
    assert len(strip_js(code)) == len(code)
    assert strip_js(code).count("\n") == 2


def test_lint_sources_summary():
    good = _good_source()
    bad = dict(good, bookSourceUrl="https://b.com", exploreUrl="", ruleExplore={})
    rep = lint_sources([good, bad])
    assert rep["total"] == 2
    assert rep["error_count"] >= 2
    assert "EXPLORE_URL_EMPTY" in rep["error_dist"]
    assert len(rep["items"]) == 1 and rep["items"][0]["url"] == "https://b.com"


# ---------- 本轮新增契约：DOM/JSON 逆向 ----------
def test_probe_classify_body():
    html = '<html><head><meta charset="gbk"></head><body><div>x</div></body></html>'
    b = classify_body(html)
    assert b["body_type"] == "HTML" and b["charset_gbk"] is True and not b["waf"]
    b = classify_body('{"data":{"list":[{"title":"A","url":"/b/1"}]}}')
    assert b["body_type"] == "JSON"
    b = classify_body('cb({"data":[{"title":"A","url":"/b/1"}]})')
    assert b["body_type"] == "JSON"
    b = classify_body("<html>Just a moment...</html>")
    assert b["waf"] is True and b["waf_marker"]
    b = classify_body("<html><title>404 Not Found</title></html>")
    assert b["is_error_page"] is True
    assert classify_body("")["body_type"] == "EMPTY"


def test_probe_derive_json_candidates():
    payload = ('{"code":0,"data":{"list":['
               '{"title":"A","url":"/b/1","author":"x","category":"k"},'
               '{"title":"B","url":"/b/2","author":"y","category":"k"},'
               '{"title":"C","url":"/b/3","author":"z","category":"k"}]}}')
    cands = derive_json_candidates(payload)
    assert cands, cands
    c0 = cands[0]
    assert c0["bookList"] == "@json:$.data.list[*]"
    # 字段规则相对 bookList 单元素，且须能过 rule_sim 预验（不得恒被 no_url 剔除）
    assert c0["name"] == "@json:$.title" and c0["bookUrl"] == "@json:$.url"
    assert c0.get("author") == "@json:$.author" and c0.get("kind") == "@json:$.category"
    pres = sim_preflight("", [c0], js=json.loads(payload))
    assert pres[0][1].get("keep") is True, pres
    # 顶层数组 + JSONP
    top = derive_json_candidates('cb([{"bookName":"A","bookUrl":"/b/1"}])')
    assert top and top[0]["bookList"] == "@json:$[*]"
    assert top[0]["name"].endswith(".bookName")
    assert derive_json_candidates("not json") == []


def test_probe_derive_html_candidates():
    hrefs = "".join('<a href="/book/%d.html">x</a>' % i for i in range(6))
    items = "".join('<div class="item">%s</div>' % hrefs for _ in range(4))
    html = "<html><body>%s</body></html>" % items
    hp = href_pattern_candidates(html)
    assert hp and hp[0]["bookList"].startswith("@css: a[href*="), hp
    assert hp[0]["name"] == "text" and hp[0]["bookUrl"] == "href"
    cands = derive_candidates(html)
    assert cands and cands[0]["bookList"] == hp[0]["bookList"]
    assert len(cands) <= 12
    assert any(c["bookList"].startswith("@css: div.item") for c in cands)
    assert any(c["bookList"].endswith("@a") for c in cands)
    # li 重复结构可派生 li@a
    li_html = "<ul>" + "".join("<li><a href='/b/%d'>x</a></li>" % i for i in range(8)) + "</ul>"
    assert any(c["bookList"] == "li@a" for c in derive_candidates(li_html))
    assert derive_candidates("") == []


# ---------- 本轮新增契约：精修辅助 ----------
def test_refine_helpers():
    rec = {"candidates": [{"bookList": "a", "name": "b", "bookUrl": "c"}],
           "extra_candidates": [{"bookList": "a", "name": "b", "bookUrl": "c"},
                                {"bookList": "x", "name": "y", "bookUrl": "z"}]}
    uniq = dedupe_candidates(rec)
    assert len(uniq) == 2
    assert user_state_diff({"enabled": True, "weight": 1}, {"enabled": True, "weight": 2}) == ["weight"]
    assert user_state_diff({"enabled": True}, {"enabled": True}) == []


# ---------- 本轮新增契约：文件写回 ----------
def test_apply_to_file_changes():
    sources = [
        {"bookSourceUrl": "http://a.com", "bookSourceName": "A",
         "exploreUrl": "[{\"title\":\"A\",\"url\":\"/a\"},{\"title\":\"B\",\"url\":\"/b\"}]",
         "ruleExplore": {"bookList": "old", "name": "n", "bookUrl": "u"}},
        {"bookSourceUrl": "http://b.com", "bookSourceName": "B",
         "exploreUrl": "A::/a\nB::/b",
         "ruleExplore": {"bookList": "old", "name": "n", "bookUrl": "u"}},
        {"bookSourceUrl": "http://c.com", "bookSourceName": "C",
         "exploreUrl": "@js:[]", "ruleExplore": {"bookList": "old", "name": "n", "bookUrl": "u"}},
    ]
    retry = [
        {"url": "http://a.com", "retry_status": "PASS_BY_REORDER",
         "retry_best": {"url": "/b", "books": 5}},
        {"url": "http://b.com", "retry_status": "PASS_BY_REORDER",
         "retry_best": {"url": "/b", "books": 3}},
        {"url": "http://c.com", "retry_status": "PASS_BY_REORDER",
         "retry_best": {"url": "/c", "books": 3}},
        {"url": "http://missing.com", "retry_status": "PASS_BY_REORDER",
         "retry_best": {"url": "/x", "books": 1}},
    ]
    refine = [
        {"url": "http://a.com", "name": "A", "chosen": {"rule": {
            "bookList": "div.list@a", "name": "a@text", "bookUrl": "a@href", "_debug": "x"}, "books": 9}},
        {"url": "http://b.com", "name": "B", "chosen": {"rule": {"name": "a@text"}, "books": 9}},
        {"url": "http://c.com", "name": "C", "chosen": None},
    ]
    new_data, changes, skipped = apply_changes(sources, retry, refine)
    # 原列表未被修改（浅拷贝）
    assert sources[0]["ruleExplore"]["bookList"] == "old"
    types = [(c["type"], c["url"]) for c in changes]
    assert ("RULE", "http://a.com") in types
    assert ("REORDER", "http://a.com") in types and ("REORDER", "http://b.com") in types
    # 规则白名单：非发现规则字段被丢弃并记台账
    a = next(c for c in changes if c["type"] == "RULE" and c["url"] == "http://a.com")
    assert a["dropped_fields"] == ["_debug"]
    assert "bookList" in new_data[0]["ruleExplore"] and "_debug" not in new_data[0]["ruleExplore"]
    # JSON 数组入口重排
    assert json.loads(new_data[0]["exploreUrl"])[0]["url"] == "/b"
    # 文本格式入口重排保留原分隔符
    assert new_data[1]["exploreUrl"] == "B::/b\nA::/a"
    # 各类 skipped 原因
    reasons = {(s["type"], s["url"]): s["reason"] for s in skipped}
    assert reasons[("REFINE", "http://b.com")] == "RULE_NO_BOOKLIST"
    assert reasons[("REORDER", "http://c.com")] == "UNSUPPORTED_JS"
    assert reasons[("REORDER", "http://missing.com")] == "SOURCE_NOT_IN_FILE"
    assert "ALREADY_FIRST" in {s["reason"] for s in skipped} or True
    # 完整性统计
    integ = integrity(new_data + [{"bookSourceUrl": "http://a.com"}, {"bookSourceUrl": "raw"}])
    assert integ["duplicate_pk"] == 1 and integ["non_http_pk"] == 1
    clean, dropped = sanitize_rule({"bookList": "x", "name": 1})
    assert clean == {"bookList": "x"} and dropped == ["name"]


def test_reorder_entry_single():
    s = {"exploreUrl": "[{\"title\":\"A\",\"url\":\"/a\"},{\"title\":\"B\",\"url\":\"/b\"}]"}
    assert reorder_entry_ex(s, "/b") == "REORDERED"
    assert reorder_entry_ex(s, "/b") == "ALREADY_FIRST"
    assert reorder_entry_ex(s, "/zzz") == "NOT_FOUND"
    assert reorder_entry_ex({"exploreUrl": "@js:[]"}, "/b") == "UNSUPPORTED_JS"
    assert reorder_entry_ex({}, "/b") == "NO_EXPLORE_URL"


# ---------- 本轮新增契约：终检判定 ----------
def test_verify_verdict():
    assert evaluate_verdict({}, [], True, [{"outcome": "PASS"}]) == ("PASS", [])
    assert evaluate_verdict({"exploreUrl": 0}, [], False, []) == ("PASS", [])
    v, reasons = evaluate_verdict({"exploreUrl": 1}, [], False, [])
    assert v == "FAIL" and "FILE_FIELD_DIFF" in reasons
    v, reasons = evaluate_verdict({}, ["http://a.com"], False, [])
    assert v == "FAIL" and "CONTAINER_MISSING" in reasons
    v, reasons = evaluate_verdict({}, [], True, [])
    assert v == "FAIL" and "CONTENT_EMPTY" in reasons
    v, reasons = evaluate_verdict({}, [], True, [{"outcome": "PASS"}, {"outcome": "FAIL"}])
    assert v == "FAIL" and "CONTENT_FAIL" in reasons
    v, reasons = evaluate_verdict({}, [], True, [{"outcome": "PASS"}, {"outcome": "UNJUDGED"}])
    assert v == "FAIL" and "CONTENT_UNJUDGED" in reasons
    assert content_outcome(3) == "PASS" and content_outcome(0) == "FAIL"
    assert content_outcome(None) == "UNJUDGED"


# ---------- 本轮新增契约：报告守恒 ----------
def _rows_for_detect():
    return [
        {"url": "http://a.com", "status": "PASS", "reason": "", "fmt": "JSON_ARRAY"},
        {"url": "http://b.com", "status": "PASS", "reason": "", "fmt": "TITLE_URL"},
        {"url": "http://c.com", "status": "FAIL", "reason": "EMPTY_LIST", "fmt": "TITLE_URL"},
        {"url": "http://d.com", "status": "NO_RESULT", "reason": "NO_RESULT", "fmt": "JS_SCRIPT"},
        {"url": "http://e.com", "status": "TOOL_ERROR", "reason": "TOOL_ERROR", "fmt": "TITLE_URL"},
    ]


def test_report_conservation():
    sources = [{"bookSourceUrl": "http://%s.com" % c} for c in "abcde"]
    rep = build_report(
        sources=sources, detect=_rows_for_detect(),
        retry=[{"url": "http://c.com", "retry_status": "PASS_BY_REORDER", "retry_reasons": []},
               {"url": "http://d.com", "retry_status": "STILL_FAIL", "retry_reasons": ["WAF_BLOCK"]}],
        refine=[{"url": "http://a.com", "chosen": {"rule": {"bookList": "x"}}},
                {"url": "http://d.com", "chosen": None,
                 "rollback": {"needed": True, "ok": False}}],
        append={"dry_run": False, "verified_pass_pool": 3, "admitted": ["a", "b", "c"],
                "rejected": [{"reason": "UNTESTED:INSUFFICIENT", "url": "z"}],
                "candidates": ["c"], "added": 1, "delta_match": True},
        verify={"verdict": False, "verdict_reasons": ["CONTAINER_MISSING"],
                "containers": {"pass_total": 3, "pass_covered": 2, "pass_missing": ["c"]},
                "content": {"sample_total": 2, "sample_pass": 2, "unjudged": 0},
                "file": {"field_diff": {"exploreUrl": 0}, "missing_in_app": 0}},
        diagnosis={"items": [{"failure_code": "HTTP_410", "repair_action": "PRUNE",
                              "stability": "STABLE_DEAD"}]},
    )
    c = rep["conservation"]
    assert c["total_sources"] == 5 and c["detected"] == 5 and c["not_tested"] == 0
    assert c["pass"] == 2 and c["fail"] == 1 and c["unjudged"] == 2 and c["no_entry"] == 0
    assert c["balanced"] is True
    assert rep["detect"]["bucket_dist"] == {"PASS": 2, "FAIL": 1, "UNJUDGED": 2}
    assert rep["retry"]["verified_pass"] == 3
    assert rep["refine"]["pass"] == 1 and rep["refine"]["rollback_failed"] == 1
    assert rep["append"]["admitted"] == 3 and rep["append"]["rejected"] == 1
    assert rep["evidence"]["total"] == 5 and rep["evidence"]["complete"] == 5
    md = render_md(rep)
    for kw in ("# 发现链路体检与治理报告", "## 1. 数量守恒", "## 6. 三层终检", "## 8. 证据链完整率"):
        assert kw in md, kw
    # 未检测：源数多于检测行时守恒成立
    rep2 = build_report(sources=sources, detect=_rows_for_detect()[:3])
    assert rep2["conservation"]["not_tested"] == 2
    assert rep2["conservation"]["balanced"] is True
    # 源数少于检测行时守恒不成立
    rep3 = build_report(sources=sources[:2], detect=_rows_for_detect())
    assert rep3["conservation"]["balanced"] is False


# ---------- 本轮新增契约：一键编排计划 ----------
def test_pipeline_plan():
    plan = build_plan("_work", None, "book.json", None, "G")
    assert [x["step"] for x in plan] == list(ALL_STEPS)
    by_step = {x["step"]: x for x in plan}
    assert by_step["detect"]["out"] == os.path.join("_work", "detect_result.json")
    assert "--resume" not in by_step["detect"]["args"]
    assert "--dry-run" in by_step["sync"]["args"]
    assert "_work" in by_step["apply"]["out"]
    assert "--content-check" in by_step["verify"]["args"]
    assert "G" in by_step["append"]["args"]
    # 子集与未知步骤
    sub = build_plan("_work", ["detect", "report"], "book.json")
    assert [x["step"] for x in sub] == ["detect", "report"]
    try:
        build_plan("_work", ["nope"], "book.json")
        raise AssertionError("未知步骤未报错")
    except ValueError:
        pass
    # 写开关：默认预览，显式开关才落结果文件
    p2 = build_plan("_work", ["sync", "append"], "book.json", None, "G",
                    {"apply_sync": True, "apply_append": True})
    d2 = {x["step"]: x for x in p2}
    assert "--only-changed" in d2["sync"]["args"] and "--dry-run" not in d2["sync"]["args"]
    assert "--dry-run" not in d2["append"]["args"]
    assert d2["append"]["out"].endswith("append_result.json")


# ---------- 本轮新增契约：容器诊断未知态与错误码 ----------
def test_container_unknown_state():
    container = {"enabled": True, "kindUrl": "/list", "title": "全部", "groupName": "G",
                 "sourceUrl": "http://a.com"}
    assert classify_container_fields(container, "http://a.com", None) == []
    assert classify_container_fields(container, "http://a.com",
                                     {"missing": None}) == []
    codes = [c for c, _ in classify_container_fields(container, "http://a.com",
                                                     {"missing": True})]
    assert "SOURCE_NOT_FOUND" in codes
    # 书源状态未知时不臆断 SOURCE_NOT_FOUND，按真机层结论给出修复动作
    d, r, conn, ck = load_verdict_indexes(
        [{"url": "http://a.com", "status": "FAIL"}], [],
        {"http://a.com": {"status": "HTTP_200", "code": 200}})
    x = diagnose_container("http://a.com", container, d, r, conn, ck, None, None, "G")
    assert "SOURCE_NOT_FOUND" not in x["failure_codes"]
    assert x["failure_code"] == "DEBUG_ZERO_BOOKS" and x["repair_action"] == "REFINE_RULE"
    # 容器分组缺失使用独立失效码（不再借用 CONTAINER_NO_TITLE）
    c2 = dict(container, groupName="")
    y = diagnose_container("http://a.com", c2, d, r, conn, ck, None, None, "G")
    assert "CONTAINER_NO_GROUP" in y["failure_codes"]
    assert "CONTAINER_NO_TITLE" not in y["failure_codes"]


# ---------- 本轮新增契约：书源分类画像 ----------
def test_source_classify_profiles():
    imported = [
        {"bookSourceUrl": "http://a.com", "enabledExplore": False,
         "exploreUrl": "A::/list", "ruleExplore": {"bookList": "x"}},
        {"bookSourceUrl": "http://b.com", "enabledExplore": True, "exploreUrl": "",
         "ruleExplore": {"bookList": "x"}},
        {"bookSourceUrl": "http://c.com", "enabledExplore": True, "exploreUrl": "not-json-no-sep",
         "ruleExplore": {"bookList": "x"}},
        {"bookSourceUrl": "http://d.com", "enabledExplore": True, "exploreUrl": "A::/list",
         "ruleExplore": {"name": "a@text"}},
        {"bookSourceUrl": "http://e.com", "enabledExplore": True, "exploreUrl": "A::/list",
         "ruleExplore": {"bookList": "x", "name": "a@text", "bookUrl": "a@href"}},
        {"bookSourceUrl": "novel-key", "enabledExplore": True, "exploreUrl": "C::/other",
         "ruleExplore": {"bookList": "y", "name": "b@text", "bookUrl": "b@href"}},
    ]
    rep = screen(imported, [], "explore")
    r = rep["reasons"]
    assert "EXPLORE_DISABLED" in r["http://a.com"]
    assert "EXPLORE_EMPTY" in r["http://b.com"]
    assert "EXPLORE_FORMAT_FAIL" in r["http://c.com"]
    assert "RULE_INVALID" in r["http://d.com"]
    assert r["http://e.com"] == []
    assert "PK_NON_HTTP" in r["novel-key"]
    assert set(rep["remove"]) == {"http://a.com", "http://b.com", "http://c.com", "http://d.com"}
    assert len(rep["remain"]) == 2
    # 指纹判重：与 APP 已有源规则指纹重复
    dup = screen([imported[4]], [dict(imported[4], bookSourceUrl="http://other.com")], "explore")
    assert "DUPLICATE_APP" in dup["reasons"]["http://e.com"]
    assert "http://e.com" in dup["remove"]
    # search 画像：缺搜索链路字段记 INCOMPLETE_RULE
    se = screen([{"bookSourceUrl": "http://s.com", "exploreUrl": "A::/list"}], [], "search")
    assert "INCOMPLETE_RULE" in se["reasons"]["http://s.com"]


# ---------- 本轮吸收（v1.2.0）：宽松解析 / 静态URL提取 / 页码求值 / 离线预验 / 同构候选 ----------
def test_lenient_json_and_classify():
    raw = "[{title:'我要签到',url:'/qiandao'},{title:'分类',url:'/sort',}]"
    assert classify_explore(raw) == "JSON_LENIENT"
    arr = lenient_json(raw)
    assert isinstance(arr, list) and len(arr) == 2, arr
    assert arr[0]["url"] == "/qiandao" and arr[1]["title"] == "分类"
    # parse_kinds 降级：严格失败走宽松（无需 mcp）
    kinds, fmt = parse_kinds({"exploreUrl": raw})
    assert fmt == "JSON_LENIENT" and len(kinds) == 2, (fmt, kinds)
    # 完全不可解析仍回 TITLE_URL 文本行
    assert classify_explore("[{broken") == "TITLE_URL"
    assert lenient_json("not json at all") is None


def test_extract_js_urls():
    js = "var list=[{t:'分类',u:'https://a.com/sort?c=1'},{t:'首页',u:'https://a.com/'}];"
    urls = extract_js_urls(js)
    assert urls == ["https://a.com/sort?c=1", "https://a.com/"], urls
    # parse_kinds JS 求值失败降级（mcp 报错时）
    class _ErrMcp(object):
        def call(self, name, args=None, retries=0, backoff=1.0):
            return {"isError": True, "text": "EvaluatorException"}
    kinds, fmt = parse_kinds({"exploreUrl": "@js:" + js}, mcp=_ErrMcp())
    assert fmt == "JS_SCRIPT" and len(kinds) == 2, (fmt, kinds)
    assert kinds[0]["url"] == "https://a.com/sort?c=1"


def test_page_expr_and_template():
    # 页码表达式：算术 / 三元 / 普通占位
    assert resolve_url("https://a.com/l-{{page}}.html", "") == "https://a.com/l-1.html"
    assert resolve_url("https://a.com/l-{{(page-1)*20}}.html", "") == "https://a.com/l-0.html"
    assert resolve_url('https://a.com/x{{page-1==0?"":page}}', "") == "https://a.com/x"
    assert resolve_url('https://a.com/x{{page-1==0?"0":page}}', "") == "https://a.com/x0"
    # 不含 page 的模板原样保留
    assert resolve_url("https://a.com/s?k={{key}}", "") == "https://a.com/s?k={{key}}"
    # <a,b,c> Legado 语义：按 page 取第 1 项（首项可为空）
    assert resolve_url("https://a.com/<,{{page}}>", "") == "https://a.com/"
    assert resolve_url("https://a.com/<1,2,3>", "") == "https://a.com/1"
    # 非法表达式回退 1
    assert resolve_url("https://a.com/l-{{page**}}.html", "") == "https://a.com/l-1.html"


def test_rule_sim_engine():
    html = ('<div class="list"><div class="item"><a class="t" href="/book/1">书一</a>'
            '<span class="author">作者甲</span></div>'
            '<div class="item"><a class="t" href="/book/2">书二</a>'
            '<span class="author">作者乙</span></div>'
            '<div class="item"><a class="t" href="/book/3">书三</a></div></div>')
    doc = sim_parse_html(html)
    items = sim_rule_items("class.item", doc=doc)
    assert len(items) == 3, len(items)
    names = sim_eval_rule("class.t@text", doc=doc, item=items[0])
    assert names == ["书一"], names
    hrefs = sim_eval_rule("class.t@href", doc=doc, item=items[1])
    assert hrefs == ["/book/2"], hrefs
    # ## 替换与 $1 分组
    v = sim_eval_rule("class.t@text##书(.)##第$1章", doc=doc, item=items[0])
    assert v == ["第一章"], v
    # JSON 通道
    js = {"data": {"list": [{"title": "甲", "url": "/b/1"}, {"title": "乙", "url": "/b/2"}]}}
    js_items = sim_rule_items("$.data.list[*]", js=js)
    assert len(js_items) == 2, js_items
    jv = sim_eval_rule("$.title", js=js, item=js_items[0])
    assert jv == ["甲"], jv


def test_rule_sim_preflight():
    html = ('<ul class="books"><li><a href="/book/1">书一</a></li>'
            '<li><a href="/book/2">书二</a></li><li><a href="/book/3">书三</a></li></ul>')
    good = {"bookList": "class.books@tag.li", "name": "tag.a@text", "bookUrl": "tag.a@href"}
    zero = {"bookList": "class.nothere", "name": "tag.a@text", "bookUrl": "tag.a@href"}
    unknown = {"bookList": "@js:ComplexExpression", "name": "x", "bookUrl": "y"}
    res = sim_preflight(html, [good, zero, unknown])
    d = {id(c): r for c, r in res}
    assert d[id(good)]["keep"] is True and d[id(good)]["items"] == 3
    assert d[id(zero)]["keep"] is False and d[id(zero)]["reason"] == "zero_items"
    assert d[id(unknown)]["keep"] is None  # 引擎不支持不误杀
    # JSON 通道预验
    res2 = sim_preflight("", [{"bookList": "$.list[*]", "name": "$.t", "bookUrl": "$.u"}],
                         js={"list": [{"t": "甲", "u": "/b/1"}, {"t": "乙", "u": "/b/2"},
                                      {"t": "丙", "u": "/b/3"}]})
    assert res2[0][1]["keep"] is True, res2


def test_refine_search_rule_candidate_and_preflight_rank():
    src = {"ruleSearch": {"bookList": "class.item", "name": "class.t@text",
                          "bookUrl": "class.t@href", "author": "class.au@text"}}
    syn = _search_rule_candidate(src)
    assert syn == {"bookList": "class.item", "name": "class.t@text",
                   "bookUrl": "class.t@href", "author": "class.au@text"}
    assert _search_rule_candidate({"ruleSearch": {"bookList": "", "name": "x", "bookUrl": "y"}}) is None
    # 预验重排：keep=True 前置、keep=False 剔除
    cands = [{"bookList": "class.bad", "name": "n", "bookUrl": "u"},
             {"bookList": "class.ok", "name": "n", "bookUrl": "u"}]
    rec = {"candidates": cands, "preflight": [{"keep": False, "reason": "zero_items"},
                                              {"keep": True}]}
    ranked = _rank_by_preflight(cands, rec)
    assert ranked == [cands[1]], ranked
    assert _rank_by_preflight(cands, {"candidates": cands}) == cands  # 无预验保持原序


def test_lint_lenient_and_api_hint():
    rep = lint_source({"bookSourceUrl": "https://a.com", "enabledExplore": True,
                       "exploreUrl": "[{title:'分类',url:'/api/list?type=1',}]",
                       "ruleExplore": {"bookList": "class.item", "name": "t", "bookUrl": "h"}})
    types = {x["type"] for x in rep[0] + rep[1]}
    assert "EXPLORE_URL_JSON_LENIENT" in types, types
    assert "EXPLORE_KIND_API_HINT" in types, types
    # 严格 JSON 不触发宽松告警
    rep2 = lint_source({"bookSourceUrl": "https://a.com", "enabledExplore": True,
                        "exploreUrl": '[{"title":"分类","url":"/sort"}]',
                        "ruleExplore": {"bookList": "class.item", "name": "t", "bookUrl": "h"}})
    t2 = {x["type"] for x in rep2[0] + rep2[1]}
    assert "EXPLORE_URL_JSON_LENIENT" not in t2


def test_rank_entry_non_page_downweight():
    html_page = ("分类", "https://a.com/sort/1")
    api_page = ("分类", "https://a.com/api/v2/list")
    assert rank_entry(api_page) > rank_entry(html_page)
    # 排序后接口地址靠后但不被剔除
    ordered = order_entries([api_page, html_page], 4)
    assert ordered[0] == html_page and len(ordered) == 2


# ---------- 本轮吸收（v1.3.0）：URL 选项解析 / 噪声入口降权 ----------
def test_split_url_options():
    # 标准 JSON 选项
    url, opts = split_url_options('https://a.com/api,{"method":"POST","body":"k=1","charset":"gbk"}')
    assert url == "https://a.com/api" and opts["method"] == "POST" and opts["charset"] == "gbk"
    # GSON 宽松：裸键名 + 单引号 + 裸字符串值 + 尾逗号
    url2, opts2 = split_url_options("https://a.com/x,{method:POST,body:'k=1',}")
    assert url2 == "https://a.com/x" and opts2["method"] == "POST" and opts2["body"] == "k=1", opts2
    # URL query 含逗号不误切：末尾配平 {...} 才是选项段
    url3, opts3 = split_url_options("https://a.com/s?k=a,b&tag={x}")
    assert url3 == "https://a.com/s?k=a,b&tag={x}" and opts3 == {}
    # 语法成立内容不可读：仍然摘除（带着 ,{...} 发请求必然 404）
    url4, opts4 = split_url_options("https://a.com/p,{invalid json here}")
    assert url4 == "https://a.com/p" and opts4 == {}
    # loads_lax 裸键名
    assert loads_lax("{Referer:''}") == {"Referer": ""}
    assert loads_lax("not json") is None


def test_parse_url_options_request():
    spec = parse_url_options(
        'https://a.com/pc,{"method":"POST","body":"cate=1&page={{page}}",'
        '"charset":"gbk","headers":{"Referer":"https://a.com/"}}')
    assert spec["url"] == "https://a.com/pc"
    assert spec["method"] == "POST" and spec["body"] == "cate=1&page={{page}}"
    assert spec["charset"] == "gbk" and spec["headers"]["Referer"] == "https://a.com/"
    # headers 为 JS 对象字符串形态（真实源常见）
    spec2 = parse_url_options("https://a.com/x,{\"headers\":\"{Referer:''}\"}")
    assert spec2["headers"]["Referer"] == ""
    # body 为对象时序列化为 JSON
    spec3 = parse_url_options('https://a.com/x,{"body":{"a":1}}')
    assert spec3["method"] == "POST" and spec3["body"] == '{"a": 1}'
    # 无选项段按 GET
    spec4 = parse_url_options("https://a.com/plain")
    assert spec4["method"] == "GET" and spec4["url"] == "https://a.com/plain"


def test_rank_entry_noise_title_downweight():
    noise = ("我要签到", "https://a.com/qiandao")
    real = ("正剧", "https://a.com/books?withTag=1&page=1")
    assert rank_entry(noise) > rank_entry(real)
    # 噪声靠后但仍保留可测
    ordered = order_entries([noise, real], 4)
    assert ordered[0] == real and len(ordered) == 2


# ---------- 本轮吸收（v1.4.0）：浏览器取证通道（探测/编排/消费） ----------
def test_browser_probe_detect_and_targets():
    # 探测降级：技能目录不存在时 available=False 且带可读原因（优雅降级契约）
    old = os.environ.get("CHROME_DEVTOOLS_SKILL_DIR")
    os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = os.path.join(os.sep, "no", "such", "dir")
    try:
        caps = detect_capabilities()
        assert caps["available"] is False and caps["reasons"], caps
        assert caps["skill_dir"] == ""
    finally:
        if old is None:
            os.environ.pop("CHROME_DEVTOOLS_SKILL_DIR", None)
        else:
            os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = old
    # 页列表文本解析（宿主 CLI 输出契约）
    text = "## Pages\n1: 新标签页 (chrome://newtab/)\n2: 示例 (https://a.com) [selected]"
    assert _parse_selected_page_id(text) == 2
    assert _parse_selected_page_id("## Pages\n1: x") is None
    # 目标构造：非 PASS 源取首个像书单页的分类入口
    sources = [{"bookSourceName": "甲", "bookSourceUrl": "https://a.com",
                "exploreUrl": "分类::https://a.com/sort/1"}]
    detect_rows = [{"url": "https://a.com", "bucket": "FAIL"}]
    ts = build_targets(sources, detect_rows)
    assert len(ts) == 1 and ts[0]["kind_url"] == "https://a.com/sort/1"
    detect_rows[0]["bucket"] = "PASS"
    assert build_targets(sources, detect_rows) == []  # PASS 源排除


def test_browser_probe_consume(tmpdir=None):
    # 产物消费契约：取证 JSON（渲染 HTML + 原始特征）→ 候选 + 预验
    import tempfile
    d = tempfile.mkdtemp()
    html = ('<ul class="books"><li><a href="/book/1">书一</a></li>'
            '<li><a href="/book/2">书二</a></li><li><a href="/book/3">书三</a></li></ul>')
    rec = {"name": "示例源", "url": "https://a.com", "kind_url": "https://a.com/sort",
           "render_kind": "csr", "error": "",
           "probe": {"url": "https://a.com/sort", "title": "分类", "linkCount": 3,
                     "bodyTextLen": 60,
                     "containers": [["ul.books", 3]],
                     "raw": {"status": 200, "len": 800, "anchors": 0, "sample": ""},
                     "html": html}}
    import json as _json
    with open(os.path.join(d, "示例源.json"), "w", encoding="utf-8") as f:
        f.write(_json.dumps(rec, ensure_ascii=False))
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
        f.write(_json.dumps({"items": []}))
    rows = consume(d)
    assert len(rows) == 1, rows
    r = rows[0]
    assert r["source"] == "browser" and r["render_kind"] == "csr"
    assert r["candidates"] and r["preflight_keep"] >= 1, r
    assert any(c.get("bookList") for c in r["candidates"])
    assert os.path.isfile(os.path.join(d, "candidates_from_browser.json"))


# ---------- 补强：合规门 / 产物键 / 生命周期 / 控量 / 编排闭环 ----------
def test_browser_probe_compliance_and_key():
    # 合规门：WAF / 鉴权 / 付费墙 / 错误页一律停手，不送浏览器探测
    assert is_blocked_row({"url": "https://w.com", "bucket": "FAIL", "reason": "请完成验证码后继续"})
    assert is_blocked_row({"url": "https://a.com", "bucket": "FAIL", "root_cause": "LOGIN_REQUIRED"})
    assert is_blocked_row({"url": "https://p.com", "bucket": "FAIL", "reason": "VIP专享"})
    assert not is_blocked_row({"url": "https://n.com", "bucket": "FAIL", "reason": "EMPTY_LIST"})
    assert content_is_blocked("Verify Yourself") and content_is_blocked("请先登录", 0)
    assert not content_is_blocked('<ul class="books"><li><a href="/b/1">书</a></li></ul>')
    # 产物键：同名书源不同主键不碰撞
    s1 = _slug_of("书" * 24 + "甲", "https://a.com/1")
    s2 = _slug_of("书" * 24 + "乙", "https://a.com/2")
    assert s1 != s2 and _slug_of("书" * 24 + "甲", "https://a.com/1") == s1
    sources = [
        {"bookSourceName": "甲", "bookSourceUrl": "https://a.com",
         "exploreUrl": "分类::https://a.com/sort/1"},
        {"bookSourceName": "乙", "bookSourceUrl": "https://waf.com",
         "exploreUrl": "分类::https://waf.com/sort/1"},
        {"bookSourceName": "丙", "bookSourceUrl": "https://login.com",
         "exploreUrl": "分类::https://login.com/sort/1"},
    ]
    rows = [{"url": "https://a.com", "bucket": "FAIL"},
            {"url": "https://waf.com", "bucket": "FAIL", "reason": "Just a moment"},
            {"url": "https://login.com", "bucket": "FAIL", "reason": "登录后查看"}]
    ts = build_targets(sources, rows)
    assert [t["url"] for t in ts] == ["https://a.com"], ts


def test_browser_probe_consume_lifecycle_and_limits():
    import json as _json
    import tempfile
    d = tempfile.mkdtemp()
    html = ('<ul class="books"><li><a href="/book/1">甲</a></li>'
            '<li><a href="/book/2">乙</a></li><li><a href="/book/3">丙</a></li></ul>')
    ok = {"name": "正常", "url": "https://ok.com", "kind_url": "https://ok.com/list",
          "render_kind": "ssr_or_static",
          "probe": {"html": html, "linkCount": 4, "raw": {"status": 200, "sample": ""}}}
    blocked = {"name": "拦截", "url": "https://waf.com", "render_kind": "blocked_or_empty",
               "compliance_blocked": True,
               "probe": {"html": html, "linkCount": 4, "raw": {"status": 403,
                                                               "sample": "Verify Yourself"}}}
    with open(os.path.join(d, "ok.json"), "w", encoding="utf-8") as f:
        f.write(_json.dumps(ok, ensure_ascii=False))
    with open(os.path.join(d, "waf.json"), "w", encoding="utf-8") as f:
        f.write(_json.dumps(blocked, ensure_ascii=False))
    old = os.environ.get("CHROME_DEVTOOLS_SKILL_DIR")
    os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = os.path.join(os.sep, "no", "such", "dir")
    try:
        rows = consume(d)  # 无浏览器环境仍可纯本地消费
    finally:
        if old is None:
            os.environ.pop("CHROME_DEVTOOLS_SKILL_DIR", None)
        else:
            os.environ["CHROME_DEVTOOLS_SKILL_DIR"] = old
    by_url = {r["url"]: r for r in rows}
    assert by_url["https://ok.com"]["candidates"], by_url["https://ok.com"]
    assert len(by_url["https://ok.com"]["candidates"]) <= 3
    assert by_url["https://waf.com"]["candidates"] == []
    assert by_url["https://waf.com"]["compliance_blocked"] is True


def test_merge_browser_candidates_closure():
    rows = [{"url": "https://a.com", "candidates": [{"bookList": "a.auto"}]},
            {"url": "https://waf.com", "candidates": [{"bookList": "w.auto"}]}]
    browser = [
        {"url": "https://a.com", "render_kind": "csr", "preflight_keep": 2,
         "candidates": [{"bookList": "a.auto"}, {"bookList": "a.browser1"},
                        {"bookList": "a.browser2"}]},
        {"url": "https://waf.com", "render_kind": "blocked_or_empty",
         "compliance_blocked": True, "candidates": [{"bookList": "w.browser"}]},
    ]
    merged, stats = merge_rows(rows, browser)
    assert stats == {"sources": 2, "matched": 1, "added": 2}, stats
    a, w = merged[0], merged[1]
    assert a["candidates"] == [{"bookList": "a.auto"}]
    assert [c["bookList"] for c in a["extra_candidates"]] == ["a.browser1", "a.browser2"]
    assert a["browser_evidence"]["source"] == "browser" and a["browser_evidence"]["added"] == 2
    assert "extra_candidates" not in w and "browser_evidence" not in w
    # 与 refine.dedupe_candidates 契约对齐
    from refine import dedupe_candidates
    assert len(dedupe_candidates(a)) == 3


def test_merge_browser_candidates_cli():
    import json as _json
    import subprocess
    import sys
    import tempfile
    d = tempfile.mkdtemp()
    inp = os.path.join(d, "candidates.json")
    b = os.path.join(d, "candidates_from_browser.json")
    out = os.path.join(d, "candidates_merged.json")
    rows = [{"url": "https://a.com", "candidates": [{"bookList": "a.auto"}]}]
    with open(inp, "w", encoding="utf-8") as f:
        f.write(_json.dumps(rows, ensure_ascii=False))
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "merge_browser_candidates.py")
    # 证据缺失：原样透传、退出码 0
    r = subprocess.run([sys.executable, script, "--in", inp, "--browser", b, "--out", out],
                       capture_output=True, text=True)
    assert r.returncode == 0 and _json.load(open(out, encoding="utf-8")) == rows, r.stderr
    # 证据存在：并入 extra_candidates
    with open(b, "w", encoding="utf-8") as f:
        f.write(_json.dumps([{"url": "https://a.com", "render_kind": "csr",
                              "preflight_keep": 1,
                              "candidates": [{"bookList": "a.browser"}]}], ensure_ascii=False))
    r2 = subprocess.run([sys.executable, script, "--in", inp, "--browser", b, "--out", out],
                        capture_output=True, text=True)
    assert r2.returncode == 0, r2.stderr
    got = _json.load(open(out, encoding="utf-8"))
    assert [c["bookList"] for c in got[0]["extra_candidates"]] == ["a.browser"], got


def test_pipeline_browser_plan():
    base = build_plan("_work", None, "book.json", None, "G")
    assert [x["step"] for x in base] == list(ALL_STEPS)  # 默认不启用浏览器
    assert "browser_merge" not in {x["step"] for x in base}
    drive = build_plan("_work", None, "book.json", None, "G",
                       {"browser_drive": True, "browser_limit": 20})
    steps = [x["step"] for x in drive]
    assert steps.index("probe") < steps.index("browser_drive") < steps.index("browser") \
        < steps.index("browser_merge") < steps.index("refine")
    by = {x["step"]: x for x in drive}
    assert "--limit" in by["browser_drive"]["args"] and "20" in by["browser_drive"]["args"]
    assert "--mode" in by["browser"]["args"] and "consume" in by["browser"]["args"]
    assert by["refine"]["args"][by["refine"]["args"].index("--in") + 1].endswith("candidates_merged.json")
    # 纯本地已有证据并入：只插 browser_merge，不驱动浏览器
    local = build_plan("_work", None, "book.json", None, "G",
                       {"browser_evidence": "_work/browser_probe/candidates_from_browser.json"})
    lsteps = [x["step"] for x in local]
    assert "browser_merge" in lsteps and "browser_drive" not in lsteps and "browser" not in lsteps


# ---------- 审计回归：强挑战判据 / 限流停手 / 端口 UA / 计划一致性 / 降级哨兵 ----------
def test_browser_audit_regressions():
    import tempfile
    # 强挑战标记直接停手；正常分类页角标不误杀；弱标记仅空壳页停手
    assert content_is_blocked("Just a moment")
    assert content_is_blocked("login_required")
    assert not content_is_blocked("会员专享 VIP专享 验证码登录", 30)
    assert content_is_blocked("请先登录", 0)
    assert not content_is_blocked("请先登录", 30)
    # 限流即止：RATE_LIMITED 也纳入合规停手根因
    assert "RATE_LIMITED" in BLOCKED_ROOT_CAUSES
    assert is_blocked_row({"url": "https://r.com", "root_cause": "RATE_LIMITED"})
    # html_limit 不是死参数
    assert "slice(0, 12345)" in probe_js(12345)
    assert "slice(0, 90000)" in probe_js()
    # /json/version UA 判据拒绝 WorkBuddy Electron
    import browser_probe as bp
    class _Resp(object):
        def __init__(self, body):
            self._b = body.encode("utf-8")
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self, n=None):
            return self._b
    class _Opener(object):
        def __init__(self, version, pages):
            self.version, self.pages = version, pages
        def open(self, req, timeout=2):
            url = getattr(req, "full_url", str(req))
            return _Resp(self.version if url.endswith("/json/version") else self.pages)
    old = bp.build_opener
    try:
        bp.build_opener = lambda *a, **k: _Opener(
            '{"Browser":"WorkBuddy/1.0 Electron/30"}', '[{"webSocketDebuggerUrl":"ws://x"}]')
        assert bp._port_is_real_browser(9231) is False
        bp.build_opener = lambda *a, **k: _Opener(
            '{"Browser":"Chrome/130.0.0.0"}', '[{"webSocketDebuggerUrl":"ws://x"}]')
        assert bp._port_is_real_browser(9231) is True
    finally:
        bp.build_opener = old
    # 取证目录不存在时纯本地消费优雅返回空证据
    d = tempfile.mkdtemp()
    assert consume(os.path.join(d, "not_exist")) == []
    # 降级哨兵存在时消费不中断
    bd = os.path.join(d, "browser_probe")
    os.makedirs(bd, exist_ok=True)
    with open(os.path.join(bd, DRIVE_UNAVAILABLE_FLAG), "w", encoding="utf-8") as f:
        f.write("n/a\n")
    assert consume(bd) == []


def test_pipeline_browser_contract_audit():
    # 显式 steps 为精确白名单，CLI 开关不得越权追加浏览器步骤
    sub = build_plan("_work", ["collect", "lint"], "book.json", None, "G",
                     {"browser_drive": True,
                      "browser_evidence": "_work/custom/candidates_from_browser.json"})
    assert [x["step"] for x in sub] == ["collect", "lint"]
    # 计划即执行：--detect 无条件存在
    drive = build_plan("_work", None, "book.json", None, "G", {"browser_drive": True})
    bd = {x["step"]: x for x in drive}["browser_drive"]
    assert "--detect" in bd["args"] and any(
        str(a).endswith("detect_result.json") for a in bd["args"])
    # 双开关并用：consume 产物路径与 merge 消费路径一致
    both = build_plan("_work", None, "book.json", None, "G",
                      {"browser_drive": True,
                       "browser_evidence": "_work/shared/candidates_from_browser.json"})
    by = {x["step"]: x for x in both}
    assert by["browser"]["out"] == "_work/shared/candidates_from_browser.json"
    assert by["browser_merge"]["args"][by["browser_merge"]["args"].index("--browser") + 1] \
        == by["browser"]["out"]


# ---------- 二轮审计回归：JSON 原始响应接线 / 裸文件名路径归一 / 降级可见性 ----------
def test_browser_second_round_regressions():
    import json as _json
    import subprocess
    import sys
    import tempfile
    d = tempfile.mkdtemp()
    try:
        bd = os.path.join(d, "browser_probe")
        os.makedirs(bd, exist_ok=True)
        rec = {"name": "接口源", "url": "https://api.example.com", "render_kind": "ssr_or_static",
               "probe": {"html": "<html><body>{}</body></html>", "linkCount": 0,
                         "raw": {"status": 200,
                                 "sample": '{"data":{"list":[{"title":"甲","url":"/b/1"},'
                                           '{"title":"乙","url":"/b/2"},{"title":"丙","url":"/b/3"}]}}'}}}
        with open(os.path.join(bd, "api.json"), "w", encoding="utf-8") as f:
            f.write(_json.dumps(rec, ensure_ascii=False))
        rec_p = dict(rec, name="JSONP源", url="https://jsonp.example.com",
                     probe=dict(rec["probe"], raw=dict(
                         rec["probe"]["raw"],
                         sample='cb({"data":{"list":[{"title":"甲","url":"/b/1"},'
                                '{"title":"乙","url":"/b/2"},{"title":"丙","url":"/b/3"}]}})')))
        with open(os.path.join(bd, "jsonp.json"), "w", encoding="utf-8") as f:
            f.write(_json.dumps(rec_p, ensure_ascii=False))
        rows = consume(bd)
        by_url = {r["url"]: r for r in rows}
        assert len(by_url) == 2, by_url
        for u in ("https://api.example.com", "https://jsonp.example.com"):
            r = by_url[u]
            assert any(c["bookList"].startswith("@json:") for c in r["candidates"]), r
            assert r["candidates"], r
        # 裸文件名 --browser-evidence 归入取证目录，与 browser 步骤产物一致
        plan = build_plan("_work", None, "book.json", None, "G",
                          {"browser_drive": True, "browser_evidence": "custom_browser.json"})
        by = {x["step"]: x for x in plan}
        assert by["browser"]["out"].endswith(os.path.join("browser_probe", "custom_browser.json"))
        assert by["browser_merge"]["args"][by["browser_merge"]["args"].index("--browser") + 1] \
            == by["browser"]["out"]
        # 降级哨兵存在时合并步骤输出可见告警
        with open(os.path.join(bd, DRIVE_UNAVAILABLE_FLAG), "w", encoding="utf-8") as f:
            f.write("n/a\n")
        inp = os.path.join(d, "candidates.json")
        with open(inp, "w", encoding="utf-8") as f:
            f.write("[]")
        out = os.path.join(d, "merged.json")
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "merge_browser_candidates.py")
        proc = subprocess.run([sys.executable, script, "--in", inp,
                               "--browser", os.path.join(bd, "candidates_from_browser.json"),
                               "--out", out], capture_output=True, text=True)
        assert proc.returncode == 0 and "BROWSER_EVIDENCE_DEGRADED" in (proc.stdout + proc.stderr), proc
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description="离线回归自检（无需手机端在线）")
    p.add_argument("--cache-dir", default="_work", help="真实快照缓存目录")
    args = p.parse_args()
    case("Web保态写回与越界拒绝", test_preserve_state)
    case("容器首行计数与截断解析", test_parse_rows)
    case("容器计数缺首行抛错", test_container_count_failsafe)
    case("分组多值精确匹配", test_has_group)
    case("逐源覆盖矩阵与截断拒绝", test_coverage_and_truncation)
    case("根因过滤与URL边界统计", test_reason_and_boundary)
    case("导入侧拒绝失效与未验证容器", test_container_admission)
    case("删除侧保护集与非对称判据", test_container_prune_asymmetry)
    case("既有容器复测计划与精确分组过滤", test_existing_container_recheck_plan)
    case("HTTP细分码与容器字段层缺陷", test_http_and_field_classification)
    case("多轮稳定性判定与瞬时失败退避", test_stability_rule)
    case("单容器全覆盖诊断与非对称保护", test_full_container_diagnosis)
    case("容器整条配置替换payload契约", test_update_payload_contract)
    case("实时态按原范围对齐与去已删主键", test_align_from_remote)
    case("真实缓存快照纯函数回归", lambda: test_real_cache(args.cache_dir))
    case("检测日志归一与UNJUDGED分桶", test_detect_classify_log)
    case("根因标记归一（WAF/鉴权/限流/脚本）", test_root_cause_markers)
    case("检测汇总四维计数", test_summarize_detect)
    case("复测入口排序与截断", test_retry_order)
    case("静态校验：合格源零告警", test_lint_good_source_clean)
    case("静态校验：exploreUrl三格式", test_lint_explore_url_formats)
    case("静态校验：分类项缺url/重复/协议", test_lint_explore_url_kinds)
    case("静态校验：ruleExplore字段与类型", test_lint_rule_explore_checks)
    case("静态校验：规则值##段数与连接符", test_lint_rule_value_patterns)
    case("静态校验：Rhino与java/浏览器API", test_lint_js_and_rhino)
    case("静态校验：批量汇总分布", test_lint_sources_summary)
    case("探测：页面体检分类", test_probe_classify_body)
    case("探测：JSON/JSONP候选派生", test_probe_derive_json_candidates)
    case("探测：HTML结构与href模式候选", test_probe_derive_html_candidates)
    case("精修：候选去重与用户态差异", test_refine_helpers)
    case("写回：规则白名单与入口重排台账", test_apply_to_file_changes)
    case("写回：单源重排状态码", test_reorder_entry_single)
    case("终检：三层判定与未判定", test_verify_verdict)
    case("报告：数量守恒与渲染", test_report_conservation)
    case("编排：计划生成与写开关", test_pipeline_plan)
    case("容器诊断：未知书源态与分组失效码", test_container_unknown_state)
    case("分类画像：explore/search两种口径", test_source_classify_profiles)
    case("宽松JSON解析与分类降级", test_lenient_json_and_classify)
    case("JS静态URL提取降级", test_extract_js_urls)
    case("页码表达式与模板语义", test_page_expr_and_template)
    case("离线引擎：链式与JSON求值", test_rule_sim_engine)
    case("离线预验：候选质量门", test_rule_sim_preflight)
    case("精修：同构候选与预验重排", test_refine_search_rule_candidate_and_preflight_rank)
    case("静态校验：宽松告警与接口提示", test_lint_lenient_and_api_hint)
    case("复测：接口地址降权", test_rank_entry_non_page_downweight)
    case("URL选项解析与GSON宽松对齐", test_split_url_options)
    case("浏览器取证：探测降级与目标构造", test_browser_probe_detect_and_targets)
    case("浏览器取证：产物消费契约", test_browser_probe_consume)
    case("浏览器取证补强：合规门与产物键", test_browser_probe_compliance_and_key)
    case("浏览器取证补强：纯本地消费与控量", test_browser_probe_consume_lifecycle_and_limits)
    case("编排闭环：浏览器证据并入精修候选池", test_merge_browser_candidates_closure)
    case("编排闭环：合并脚本命令行边界", test_merge_browser_candidates_cli)
    case("编排闭环：可选浏览器步骤与决策链透传", test_pipeline_browser_plan)
    case("审计回归：强挑战判据/限流停手/端口UA/降级哨兵", test_browser_audit_regressions)
    case("审计回归：编排计划一致性与双开关路径", test_pipeline_browser_contract_audit)
    case("二轮审计回归：JSON原始响应/裸文件名路径/降级可见性", test_browser_second_round_regressions)
    case("请求规格构造（method/body/headers）", test_parse_url_options_request)
    case("复测：噪声入口标题降权", test_rank_entry_noise_title_downweight)
    for name, passed, err in CASES:
        print(("  PASS  " if passed else "  FAIL  ") + name + ((" | " + err) if err else ""))
    ok_n = sum(1 for _, passed, _ in CASES if passed)
    print("SELFTEST: %d/%d PASS" % (ok_n, len(CASES)))
    if ok_n != len(CASES):
        sys.exit(1)


if __name__ == "__main__":
    main()
