# -*- coding: utf-8 -*-
"""离线回归自检：无需手机端在线，锁定双服务脚本的核心契约与截断红线。

覆盖：
- Web 保态写回（只允许技术字段、用户态 6 字段不变、越界字段拒绝）
- 容器列表首行计数与截断 fail-safe（拒绝静默置 0）
- 逐源精确覆盖矩阵（逗号分隔多组精确匹配、截断拒绝）
- 容器导入准入拦截（不导入失效与未验证容器）与删除侧非对称保护
- 既有容器复测计划（精确分组过滤、保护集不被列入删除）
- 站点侧不可修根因过滤与 URL 边界统计
- 若 _work/web_sources.json 存在，追加真实快照上的纯函数回归

用法：python selftest.py [--cache-dir _work]
"""
import argparse
import json
import os
import sys

from common import (container_admission_verdict, container_count, container_coverage,
                    container_prune_verdict, existing_container_recheck_plan,
                    has_group, is_unfixable_reason, load_verdict_indexes,
                    parse_container_rows, url_boundary_report, UNFIXABLE_CAUSES)
from align_file_from_web import align_from_remote
from container_rules import (classify_container_fields, classify_http,
                             diagnose_container, stability_verdict)
from repair_containers import build_update_payload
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
    assert has_group("A,🔞第一版主－ZW", "🔞第一版主－ZW")
    assert has_group("网络小说", "🔞第一版主－ZW") is False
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
    # 导入侧比删除侧更严：历史 PASS 但 HTTP 明确 404 时拒绝新导入
    assert container_admission_verdict("http://a.com",
                                       {"http://a.com": {"status": "PASS"}}, {},
                                       {"http://a.com": {"status": "HTTP_404", "code": 404}})[0] == "REJECT"
    assert container_admission_verdict("小说", d, r, c)[1] == "INVALID_PK"


def test_container_prune_asymmetry():
    # 删除侧保护已验证结论：PASS 且 HTTP 404 不推翻
    assert container_prune_verdict(
        "http://a.com", {"http://a.com": {"status": "PASS"}}, {},
        {"http://a.com": {"status": "HTTP_404", "code": 404}})[0] == "KEEP"
    assert container_prune_verdict("http://u.com", {}, {}, {})[0] == "UNTESTED"
    assert container_prune_verdict(
        "http://l.com", {}, {},
        {"http://l.com": {"status": "HTTP_410", "code": 410}})[0] == "DEAD_LINK"
    assert container_prune_verdict(
        "http://n.com", {"http://n.com": {"status": "NO_RESULT"}}, {},
        {"http://n.com": {"status": "CONN_FAIL_URLError", "code": None}})[0] == "DEAD_NET"
    assert container_prune_verdict(
        "http://i.com", {"http://i.com": {"status": "NO_KIND_URL"}}, {},
        {"http://i.com": {"status": "HTTP_200", "code": 200}})[0] == "INVALID_RULE"


def test_existing_container_recheck_plan():
    urls = ["http://dead.com", "http://keep.com", "http://untested.com"]
    cov = {
        "http://dead.com": [{"id": 1, "groupName": "A,🔞第一版主－ZW"},
                            {"id": 2, "groupName": "B"}],
        "http://keep.com": [{"id": 3, "groupName": "A"}],
        "http://untested.com": [{"id": 4, "groupName": "A"}],
    }
    d = {"http://dead.com": {"status": "NO_RESULT"},
         "http://keep.com": {"status": "PASS"}}
    c = {"http://dead.com": {"status": "CONN_FAIL_URLError", "code": None}}
    plan = existing_container_recheck_plan(urls, cov, d, {}, c, "🔞第一版主－ZW")
    assert [x["id"] for x in plan["to_delete"]] == [1]
    assert plan["verdict_dist"] == {"DEAD_NET": 1}
    plan_all = existing_container_recheck_plan(urls, cov, d, {}, c)
    assert [x["id"] for x in plan_all["to_delete"]] == [1, 2]
    assert plan_all["verdict_dist"] == {"DEAD_NET": 1, "KEEP": 1, "UNTESTED": 1}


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
    # 多轮死链与规则缺失并存时，死链优先（站点打不开，修规则无意义）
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
    # 兼容两种真实缓存形态：Web 响应信封 {"data":[...]} 或纯源数组 [...]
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


case("跨机兼容：MCP 端点与凭据可由环境变量直供", _env_endpoint)
case("跨机兼容：Web 基址可由环境变量覆盖", _env_web)
case("跨机兼容：脚本与文档不含本机解释器路径与局域网地址", _no_hardcode)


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
    for name, passed, err in CASES:
        print(("  PASS  " if passed else "  FAIL  ") + name + ((" | " + err) if err else ""))
    ok_n = sum(1 for _, passed, _ in CASES if passed)
    print("SELFTEST: %d/%d PASS" % (ok_n, len(CASES)))
    if ok_n != len(CASES):
        sys.exit(1)


if __name__ == "__main__":
    main()
