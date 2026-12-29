# -*- coding: utf-8 -*-
"""Web 服务客户端（双服务最优路径底座）。

能力边界（由仓库源码 HttpServer.kt / BookSourceController.kt 坐实）：
- GET  /getBookSources  : 全量书源，>3000 条时流式返回，无 MCP 字符截断
- GET  /getBookSource   : 按 url 取单源
- POST /saveBookSources : 批量写回书源数组，直接入库且不调用 preserveUserState
- Web 服务不提供发现容器接口；容器管理必须走 MCP

凭证纪律：本模块不读取、不打印、不落盘任何 Token；Web 服务为局域网免鉴权端口。
"""
import json
import os
import time
import urllib.parse
import urllib.request

from mcp_client import _default_cfg, load_endpoint

# Web 批量写回必须保护的用户态字段（BookSourceController.preserveUserState 同口径）
USER_STATE_FIELDS = ("enabled", "enabledExplore", "customOrder", "weight", "respondTime", "bookSourceGroup")
# 允许经 Web 批量同步覆盖的技术字段（发现链路）
TECHNICAL_FIELDS = ("exploreUrl", "ruleExplore")


def web_base_url(web_url="", mcp_cfg=None, default_port=None):
    """推导 Web 基地址：显式 --web-url 优先；其次环境变量 LEGADO_WEB_URL；
    否则从 MCP 端点取主机 + 端口（LEGADO_WEB_PORT 覆盖，默认 1122）。"""
    if web_url:
        return web_url.rstrip("/")
    env_url = os.environ.get("LEGADO_WEB_URL")
    if env_url:
        return env_url.rstrip("/")
    port = int(os.environ.get("LEGADO_WEB_PORT") or (default_port or 1122))
    host = urllib.parse.urlparse(
        load_endpoint(mcp_cfg if mcp_cfg is not None else _default_cfg())[0]).hostname
    if not host:
        raise RuntimeError("无法从 MCP 端点推导主机地址，请显式传 --web-url 或设置 LEGADO_WEB_URL")
    return "http://%s:%d" % (host, port)


class WebClient:
    def __init__(self, web_url="", mcp_cfg=None, default_port=None, timeout=90):
        self.base = web_base_url(web_url, mcp_cfg, default_port)
        self.timeout = timeout

    def get(self, path, params=None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(url, timeout=self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def post(self, path, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.base + path, data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def get_book_sources(self, retries=3, backoff=2.0):
        """全量读取（无字符截断）。大集合下服务端可能瞬时断连，做退避重试。"""
        last = None
        for attempt in range(retries):
            try:
                res = self.get("/getBookSources")
                if not res.get("isSuccess") or not isinstance(res.get("data"), list):
                    raise RuntimeError("Web /getBookSources 失败: " + str(res.get("errorMsg")))
                return res["data"]
            except Exception as e:
                last = e
                time.sleep(backoff * (attempt + 1))
        raise RuntimeError("Web /getBookSources 读取失败: %s" % last)

    def get_book_source(self, url):
        res = self.get("/getBookSource", {"url": url})
        if not res.get("isSuccess") or not isinstance(res.get("data"), dict):
            raise RuntimeError("Web /getBookSource 失败: " + str(res.get("errorMsg")))
        return res["data"]

    def save_book_sources(self, sources):
        """批量保存；调用方必须先以实时源对象为基底，避免破坏用户态字段。"""
        if not sources:
            return []
        res = self.post("/saveBookSources", sources)
        if not res.get("isSuccess"):
            raise RuntimeError("Web /saveBookSources 失败: " + str(res.get("errorMsg")))
        return res.get("data") or []


def build_preserve_state_payload(remote_sources, local_changes, fields=TECHNICAL_FIELDS):
    """以 Web 实时源为基底，仅覆盖指定技术字段；返回 (payload, changed_urls)。

    local_changes: {bookSourceUrl: {技术字段: 新值}}
    键集合必须属于 fields，防止越界改写用户态或主键。
    """
    allowed = set(fields)
    bad = [k for item in local_changes.values() for k in item if k not in allowed]
    if bad:
        raise ValueError("禁止覆盖非技术字段: " + ",".join(sorted(set(bad))))

    by_url = {s.get("bookSourceUrl"): s for s in remote_sources}
    payload, changed = [], []
    for url, patch in local_changes.items():
        base = by_url.get(url)
        if base is None:
            continue
        updated = dict(base)
        for k, v in patch.items():
            if updated.get(k) != v:
                updated[k] = v
        payload.append(updated)
        changed.append(url)
    return payload, changed


def user_state_snapshot(source):
    return {k: source.get(k) for k in USER_STATE_FIELDS}


def check_user_state_preserved(before, after):
    """返回用户态差异字段列表（空列表=完全保留）。"""
    return [k for k in USER_STATE_FIELDS if before.get(k) != after.get(k)]
