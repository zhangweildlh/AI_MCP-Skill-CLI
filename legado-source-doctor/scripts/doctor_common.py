# -*- coding: utf-8 -*-
"""legado-source-doctor 通用底座：配置加载、MCP/Web 客户端、保态写回与失效口径判定。

设计约束（跨机器兼容）：
- 不硬编码任何本地路径与 IP；端点、端口、阈值全部来自「命令行 > 环境变量 > 配置文件 > 默认值」。
- Python 解释器使用 sys.executable，不依赖特定运行时。
- Token 只从配置或环境变量读取，不打印、不落盘。

被所有 doctor_* 脚本复用；纯函数部分可被 selftest.py 直接回归。
"""
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- 配置

DEFAULTS = {
    "mcp_url": "",            # MCP 端点，如 http://<host>:1236/mcp
    "mcp_token": "",          # Bearer Token
    "mcp_config": "",         # 兼容桥接配置文件（JSON，含 mcpServers.legado）
    "web_url": "",            # Web 服务基址，如 http://<host>:1122
    "web_port": 1122,         # 未显式给出 web_url 时按 MCP 主机 + 该端口推导
    "batch_size": 50,         # check_source 单批上限（App 硬上限 50）
    "check_timeout": 240,     # check_source 整批超时（秒）
    "debug_timeout": 45,      # debug_source 单源超时（秒）
    "mcp_http_timeout": 330,  # MCP HTTP 单次请求上限（秒）；调用方可用 call(timeout=) 覆盖
    "connect_workers": 16,    # 连通性预筛并发
    "connect_timeout": 10,    # 连通性预筛单请求超时（秒）
    "url_gate_timeout": 20,   # 书源 URL 可达性门控：单次探测超时（秒）
    "url_gate_retries": 3,    # 书源 URL 可达性门控：单 host 最多尝试轮数（仍失败→直接判失效书源）
    "max_fix_rounds": 3,      # 单源精修最大轮数
    "keyword": "测试",         # 搜索关键词
    "delete_failed": False,   # 精修失败是否从手机端删除（默认关闭，须显式开启）
    "fix_dry_run": False,     # 精修只生成候选补丁、不推真机（默认关闭）
    "search_probe": False,    # S1 是否探测站点常见搜索路径（会额外发起 HTTP，默认关闭）
    "verify_strict": True,    # 复验是否要求书籍总数>0 且章节数>1（日志给出统计时生效）
}

ENV_MAP = {
    "LEGADO_MCP_URL": "mcp_url",
    "LEGADO_MCP_TOKEN": "mcp_token",
    "LEGADO_MCP_CONFIG": "mcp_config",
    "LEGADO_WEB_URL": "web_url",
    "LEGADO_WEB_PORT": "web_port",
    "LEGADO_KEYWORD": "keyword",
    "LEGADO_MCP_HTTP_TIMEOUT": "mcp_http_timeout",
    "LEGADO_URL_GATE_TIMEOUT": "url_gate_timeout",
    "LEGADO_URL_GATE_RETRIES": "url_gate_retries",
}

# 脚本通道默认探测的本机桥接配置候选（显式 --mcp-config / LEGADO_MCP_CONFIG 优先；
# 跨机不存在时静默跳过，由调用方向用户索要地址与 Bearer Token）
BRIDGE_CONFIG_CANDIDATES = (r"D:\Tools\MCP_Bridge\dynamic-mcp.json",)

# ---------------------------------------------------------------- 通道分流

CHANNEL_A = "A"  # WorkBuddy 连接器 dynamic-mcp → legado 分组（轻量、探活、可用性确认）
CHANNEL_B = "B"  # 本地 doctor_*.py 脚本直连（大结果、截断敏感、Web 全量读写）

# 通道 A 承担的轻量调用类别（结果体量小、截断风险低）
LIGHT_CHANNEL_KINDS = ("probe", "availability_check", "light_query")
# 通道 B 承担的大结果/截断敏感调用类别（须全量进判定口径或脚本无载荷上限）
HEAVY_CHANNEL_KINDS = ("bulk_check", "debug_trace", "bulk_matrix",
                       "web_bulk_read", "state_writeback")


def channel_call_mode(kind, truncated=False):
    """按调用规模分流通道（唯一权威实现，可回归）。

    - 通道 A 已出现截断或响应不稳定（truncated=True）→ 强制通道 B 重取；
    - 大结果/截断敏感类别（批检回执、调试日志、逐源矩阵、Web 全量读写）→ 通道 B；
    - 轻量查询、探活、编排前可用性确认 → 通道 A（连接器）；
    - 未知类别保守走通道 B，不冒进。
    两通道判定口径、阻断停手与保态红线完全一致，切换须留痕。
    """
    if truncated:
        return CHANNEL_B
    if kind in HEAVY_CHANNEL_KINDS:
        return CHANNEL_B
    if kind in LIGHT_CHANNEL_KINDS:
        return CHANNEL_A
    return CHANNEL_B


def as_bool(value):
    """把配置中的布尔/数值/字符串按配置语义归一。

    Python 的 bool("false") == True 会把配置文件里的 "false"/"0"/"no" 误判为开启，
    对 delete_failed 等破坏性开关尤其危险；此处显式识别常见假值字符串。
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("", "false", "0", "no", "off", "n"):
            return False
        if low in ("true", "1", "yes", "on", "y"):
            return True
    return bool(value)


# 保态红线：Web 批量写回不调用 App 侧 preserveUserState，必须以实时源为基底保留这些字段
USER_STATE_FIELDS = ("enabled", "enabledExplore", "customOrder", "weight",
                     "respondTime", "bookSourceGroup")

# 五链路：搜索 / 详情 / 目录 / 正文 / JS-规则-正则
CORE_LINKS = ("search", "detail", "toc", "content")
FIVE_LINKS = CORE_LINKS + ("rules",)


def load_config(args=None, config_path=None):
    """合并顺序：默认值 < 配置文件 < 环境变量 < 命令行参数。"""
    cfg = dict(DEFAULTS)
    path = config_path or getattr(args, "config", None) or os.environ.get("LEGADO_CONFIG")
    if not path:
        for cand in (os.path.join(os.getcwd(), "config.json"),
                     os.path.join(SKILL_DIR, "config.json"),
                     os.path.join(SKILL_DIR, "..", "config.json")):
            if os.path.isfile(cand):
                path = cand
                break
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    for env_key, name in ENV_MAP.items():
        if os.environ.get(env_key):
            cfg[name] = os.environ[env_key]
    if args is not None:
        for k in DEFAULTS:
            v = getattr(args, k, None)
            if v is not None:
                cfg[k] = v
    for k in ("batch_size", "web_port", "connect_workers", "connect_timeout",
              "max_fix_rounds", "check_timeout", "debug_timeout", "mcp_http_timeout",
              "url_gate_timeout", "url_gate_retries"):
        cfg[k] = int(cfg[k])
    for k in ("delete_failed", "fix_dry_run", "search_probe", "verify_strict"):
        cfg[k] = as_bool(cfg[k])
    if not cfg["mcp_config"]:
        for cand in BRIDGE_CONFIG_CANDIDATES:
            if os.path.isfile(cand):
                cfg["mcp_config"] = cand
                break
    if not cfg["mcp_token"] and cfg["mcp_config"] and os.path.isfile(cfg["mcp_config"]):
        try:
            with open(cfg["mcp_config"], encoding="utf-8") as f:
                node = json.load(f)["mcpServers"]["legado"]
            cfg["mcp_url"] = cfg["mcp_url"] or node.get("url", "")
            cfg["mcp_token"] = cfg["mcp_token"] or node.get("headers", {}).get("Authorization", "")
        except Exception:
            pass
    if not cfg["web_url"] and cfg["mcp_url"]:
        host = urllib.parse.urlparse(cfg["mcp_url"]).hostname
        if host:
            cfg["web_url"] = "http://%s:%d" % (host, cfg["web_port"])
    return cfg


# ---------------------------------------------------------------- 小工具

def note(*args):
    print(*args, flush=True)


def load_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def dump_json(obj, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    note("SAVED", path)


def append_jsonl(obj, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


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


# ---------------------------------------------------------------- MCP 客户端

def select_sse_response(raw, expected_id):
    """从 Streamable HTTP 的 SSE 文本中按 JSON-RPC id 选出当前请求的响应。

    服务端可能在结果之后追加通知事件；只取最后一条 data: 行会丢失真正的响应。
    """
    chunks = [ln[5:].strip() for ln in str(raw or "").splitlines() if ln.startswith("data:")]
    objs = []
    for c in chunks:
        try:
            o = json.loads(c)
        except Exception:
            continue
        if isinstance(o, dict):
            objs.append(o)
    for o in objs:
        if o.get("id") == expected_id and ("result" in o or "error" in o):
            return o
    return objs[-1] if objs else {}


class LegadoMCP:
    """阅读 App 内置 MCP 服务客户端（Streamable HTTP）。Token 不打印、不落盘。"""

    def __init__(self, cfg):
        self.url = cfg["mcp_url"]
        if not self.url:
            raise SystemExit("缺少 MCP 端点：请用 --mcp-url / LEGADO_MCP_URL / config.json 提供")
        self.token = cfg["mcp_token"]
        self.http_timeout = int(cfg.get("mcp_http_timeout") or 330)
        self.sid = None
        self.rid = 0
        self._init()

    def _headers(self):
        h = {"Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"}
        if self.token:
            h["Authorization"] = self.token
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        return h

    def _post(self, payload, timeout=None):
        self.rid += 1
        body = dict(payload)
        body["id"] = self.rid
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, headers=self._headers(), method="POST")
        with urllib.request.urlopen(req, timeout=timeout or self.http_timeout) as r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid and not self.sid:
                self.sid = sid
            raw = r.read().decode("utf-8", "replace")
            ctype = r.headers.get("Content-Type", "")
        if "text/event-stream" in ctype:
            return select_sse_response(raw, body["id"])
        return json.loads(raw) if raw.strip() else {}

    def _init(self):
        self._post({"jsonrpc": "2.0", "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                               "clientInfo": {"name": "legado-source-doctor", "version": "1.0"}}})
        data = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized",
                           "params": {}}).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, headers=self._headers(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
        except Exception:
            pass

    def call(self, name, args=None, retries=1, backoff=2.0, timeout=None):
        for attempt in range(retries + 1):
            res = self._post({"jsonrpc": "2.0", "method": "tools/call",
                              "params": {"name": name, "arguments": args or {}}}, timeout=timeout)
            if "error" in res:
                return {"isError": True, "text": str(res["error"])}
            content = res.get("result", {}).get("content", [])
            text = "".join(c.get("text", "") for c in content if c.get("type") == "text")
            is_err = bool(res.get("result", {}).get("isError"))
            if ("占用中" in text or "busy" in text.lower()) and attempt < retries:
                time.sleep(backoff * (2 ** attempt))
                continue
            return {"isError": is_err, "text": text}
        return {"isError": True, "text": "retry exhausted"}


# ---------------------------------------------------------------- Web 客户端

class LegadoWeb:
    """阅读 App 内置 Web 服务客户端：全量无截断读取 + 批量写回 + 批量删除。"""

    def __init__(self, cfg):
        self.base = (cfg.get("web_url") or "").rstrip("/")
        if not self.base:
            raise SystemExit("缺少 Web 端点：请用 --web-url / LEGADO_WEB_URL / config.json 提供")
        self.timeout = 180

    def _req(self, path, params=None, body=None, method=None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method=method or ("POST" if data else "GET"))
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def get_book_sources(self, retries=3, backoff=2.0):
        """全量读取（无字符截断）。大集合下 App 端可能主动断连，做退避重试。"""
        last = None
        for attempt in range(retries):
            try:
                res = self._req("/getBookSources")
                if not res.get("isSuccess") or not isinstance(res.get("data"), list):
                    raise RuntimeError("Web /getBookSources 失败: " + str(res.get("errorMsg")))
                return res["data"]
            except Exception as e:
                last = e
                time.sleep(backoff * (attempt + 1))
        raise RuntimeError("Web /getBookSources 读取失败: %s" % last)

    def get_book_source(self, url):
        res = self._req("/getBookSource", {"url": url})
        if not res.get("isSuccess") or not isinstance(res.get("data"), dict):
            raise RuntimeError("Web /getBookSource 失败: " + str(res.get("errorMsg")))
        return res["data"]

    def save_book_sources(self, sources):
        if not sources:
            return []
        res = self._req("/saveBookSources", body=sources)
        if not res.get("isSuccess"):
            raise RuntimeError("Web /saveBookSources 失败: " + str(res.get("errorMsg")))
        return res.get("data") or []

    def delete_book_sources(self, urls):
        if not urls:
            return []
        res = self._req("/deleteBookSources", body=delete_payload(urls))
        if not res.get("isSuccess"):
            raise RuntimeError("Web /deleteBookSources 失败: " + str(res.get("errorMsg")))
        return res.get("data") or []


# ---------------------------------------------------------------- 保态写回

def copy_path(dst, src, path):
    """按同结构点分路径复制（src 与 dst 结构一致，取 src[path] 写入 dst[path]）。"""
    parts = path.split(".")
    s, d = src, dst
    for k in parts[:-1]:
        if not isinstance(s, dict) or k not in s or not isinstance(d.get(k), dict):
            return False
        s, d = s[k], d[k]
    if isinstance(s, dict) and isinstance(d, dict) and parts[-1] in s:
        d[parts[-1]] = s[parts[-1]]
        return True
    return False


def set_path(dst, path, value):
    """按点分路径写入（缺失的中间层自动建字典）。返回是否写入成功。"""
    parts = path.split(".")
    cur = dst
    for k in parts[:-1]:
        if not isinstance(cur.get(k), dict):
            cur[k] = {}
        cur = cur[k]
    if isinstance(cur, dict):
        cur[parts[-1]] = value
        return True
    return False


def build_payload(remote_map, patches):
    """以 Web 实时源为基底，仅覆盖补丁指定的技术字段；返回 (payload, changed_urls)。

    patches: {bookSourceUrl: {"ruleContent.content": 新值, ...}}
    """
    payload, changed = [], []
    for url, patch in patches.items():
        base = remote_map.get(url)
        if base is None:
            continue
        upd = json.loads(json.dumps(base))
        hit = False
        for path, value in patch.items():
            hit = set_path(upd, path, value) or hit
        if hit:
            changed.append(url)
        payload.append(upd)
    return payload, changed


def delete_payload(urls):
    """Web /deleteBookSources 的请求体：BookSource 对象数组（字符串数组会被 Gson 拒绝）。"""
    return [{"bookSourceUrl": str(u)} for u in (urls or [])]


def user_state(source):
    return {k: source.get(k) for k in USER_STATE_FIELDS}


def state_diff(a, b):
    return [k for k in USER_STATE_FIELDS if user_state(a).get(k) != user_state(b).get(k)]


RUNTIME_METRIC_FIELDS = ("respondTime",)


def baseline_diff(base_items, cur_items, ignore=RUNTIME_METRIC_FIELDS):
    """基线与实时源的全字段对账（按 bookSourceUrl 主键，默认忽略运行期自动指标）。

    返回 {"missing": [...], "extra": [...], "diffs": {url: [字段名]}}。
    respondTime 由被测系统保存时自动刷新，属运行期指标，不应当作规则/用户态漂移。
    """
    ig = set(ignore or ())
    base_map = {str(s.get("bookSourceUrl")): s for s in (base_items or []) if isinstance(s, dict)}
    cur_map = {str(s.get("bookSourceUrl")): s for s in (cur_items or []) if isinstance(s, dict)}
    missing = sorted(u for u in base_map if u not in cur_map)
    extra = sorted(u for u in cur_map if u not in base_map)
    diffs = {}
    for u, b in base_map.items():
        t = cur_map.get(u)
        if t is None:
            continue
        changed = sorted(k for k in (set(b) | set(t)) if k not in ig and b.get(k) != t.get(k))
        if changed:
            diffs[u] = changed
    return {"missing": missing, "extra": extra, "diffs": diffs}


# ---------------------------------------------------------------- 失效口径

def judge_source_status(links):
    """五链路判定核心函数（可回归）。

    links: {"search": bool, "detail": bool, "toc": bool, "content": bool, "rules": bool|None,
            "discover_failed": bool}
    口径：搜索/详情/目录/正文任一失效即「失效书源」；
    规则链（JS/正则/选择器/JSONPath/规则结构）存在确定性错误同样判「失效书源」；
    仅发现（explore）规则为空或失效、而四链路正常者判「有效书源」，不删除、不计失效。
    """
    core_vals = [links.get(k) for k in CORE_LINKS]
    # 任一核心链路明确失效即判 INVALID；无明确失效但存在状态缺失（None）时判 UNJUDGED，
    # 不得把「未返回/未测试」的链路当作 False 而误判为失效（进而误进删除清单）。
    core_bad = [k for k in CORE_LINKS if links.get(k) is not None and not links.get(k)]
    if core_bad:
        return {"status": "INVALID", "failed_links": core_bad,
                "discover_only": False, "reason": "核心链路失效: " + ",".join(core_bad)}
    if any(v is None for v in core_vals):
        missing = [k for k, v in zip(CORE_LINKS, core_vals) if v is None]
        return {"status": "UNJUDGED", "failed_links": [],
                "discover_only": False, "reason": "核心链路状态缺失: " + ",".join(missing)}
    if links.get("rules") is False:
        return {"status": "INVALID", "failed_links": ["rules"],
                "discover_only": False, "reason": "规则链存在确定性错误（JS/正则/选择器/规则结构）"}
    return {"status": "VALID", "failed_links": [],
            "discover_only": bool(links.get("discover_failed")),
            "reason": "四链路正常" + ("（发现规则缺失或失效，但不影响有效判定）"
                                      if links.get("discover_failed") else "")}


def probe_services(cfg):
    """探测 Web 与 MCP 两个服务是否可达；返回诊断字典，不抛异常。

    用于流水线第 0 步预检：区分「地址写错」「设备不在同一局域网」「App 服务未开启」
    三类外部原因，避免把外部故障误判为脚本缺陷。
    """
    out = {"web": {}, "mcp": {}}
    if cfg.get("web_url"):
        try:
            with urllib.request.urlopen(cfg["web_url"] + "/getBookSource?url=probe", timeout=8) as r:
                out["web"] = {"reachable": True, "status": r.status}
        except Exception as e:
            out["web"] = {"reachable": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120])}
    else:
        out["web"] = {"reachable": False, "error": "未配置 Web 端点"}
    if cfg.get("mcp_url"):
        try:
            m = LegadoMCP(cfg)
            r = m.call("list_sources", {"search": "__probe__"}, retries=0)
            out["mcp"] = {"reachable": not r.get("isError"),
                          "error": "" if not r.get("isError") else str(r.get("text", ""))[:120]}
        except Exception as e:
            out["mcp"] = {"reachable": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120])}
    else:
        out["mcp"] = {"reachable": False, "error": "未配置 MCP 端点"}
    out["hints"] = []
    if not out["web"]["reachable"]:
        out["hints"].append("Web 服务不可达：确认 App 已开启 Web 服务、设备与本机同一局域网、端口与地址正确")
    if not out["mcp"]["reachable"]:
        out["hints"].append("MCP 服务不可达：确认 App 已开启 MCP 服务并处于前台、Token 有效、端口与地址正确")
    return out


def ensure_services(cfg, need_web=False):
    """流水线入口守卫：不可达时给出可读提示并终止，不以栈信息掩盖外部原因。"""
    p = probe_services(cfg)
    if not p["mcp"]["reachable"] or (need_web and not p["web"]["reachable"]):
        for line in p["hints"]:
            note("[预检] " + line)
        note("[预检] MCP=%s Web=%s" % (p["mcp"], p["web"]))
        raise SystemExit(2)
    return p


# ---------------------------------------------------------------- 连通性探测

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

# 私网、回环、链路本地与云元数据地址一律不发起抓取（合规红线）
_BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "metadata", "metadata.google.internal",
                  "instance-data", "169.254.169.254"}


def _ip_is_private(ip):
    import ipaddress
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved
            or addr.is_multicast or addr.is_unspecified)


def is_blocked_host(host):
    """判定主机是否属于禁止抓取的私网/回环/链路本地/云元数据地址。"""
    if not host:
        return True
    h = host.strip("[]").lower()
    if h in _BLOCKED_HOSTS or h.endswith(".local") or h.endswith(".localhost"):
        return True
    try:
        infos = socket.getaddrinfo(h, None)
    except Exception:
        return False
    for info in infos:
        ip = info[4][0]
        if _ip_is_private(ip):
            return True
    return False


WAF_MARKERS = ("Verify Yourself", "验证码", "身份验证", "Just a moment", "cf-browser-verification",
               "GOEDGE_WAF", "captcha", "Access denied", "请开启JavaScript", "安全检查",
               "浏览器标识异常", "人机验证", "滑动验证", "_cf_chl_opt",
               "403 Forbidden", "429 Too Many Requests", "Too many requests",
               "访问过于频繁", "请求过于频繁", "verify you are human",
               "challenges.cloudflare.com")

# 显式访问控制状态码（不绕过、不盲改选择器、不批量探测变体）
ACCESS_CONTROL_CODES = (401, 403, 407, 429)

_LIMIT_MARKERS = ("访问过于频繁", "请求过于频繁", "Too many requests", "429 Too Many Requests")
_AUTH_MARKERS = ("login required", "sign in to continue", "请先登录", "登录已过期", "需要登录")

# 常见正文字段命中的字符集关键字（仅作提示，不替代真机 charset 选项）
_GBK_RE = re.compile(rb"charset=[\"']?(gb2312|gbk|gb18030)")


def host_of_url(url):
    """取 scheme://host[:port]；无 scheme 时返回空串。"""
    m = re.match(r"^(https?://[^/]+)", str(url or ""))
    return m.group(1) if m else ""


def detect_waf(text):
    """从响应文本识别挑战页/访问控制页标记；命中返回标记词，否则返回 None。"""
    if not text:
        return None
    head = text[:4000]
    for k in WAF_MARKERS:
        if k in head:
            return k
    return None


def is_alias_source_url(url):
    """bookSourceUrl 是别名/标签（如 'QQ浏览器'）而非主机地址，不应对标签发起探测。"""
    clean = str(url or "").split("#")[0].strip()
    if not clean or clean.startswith(("http://", "https://")):
        return False
    host = clean.split("/")[0]
    return "." not in host and ":" not in host


_UNQUOTED_KEY_RE = re.compile(r"[A-Za-z_][\w-]*")
_JSON_VALUE_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")
_JSON_STREAM = json.JSONDecoder()


def _lenient_json_loads(raw):
    """宽松解析 JS 对象字面量风格的发现入口（单引号、无引号键/值、字面量 \\n、尾逗号）。

    字符串感知扫描，纯标准库；严格 json.loads 失败后才调用。失败返回 None。
    """
    s = str(raw or "").strip()
    if not s or s[0] not in "[{":
        return None
    out = []
    i, n = 0, len(s)
    stack = []
    expect_value = False
    while i < n:
        ch = s[i]
        if ch in "\"'":
            quote = ch
            out.append('"')
            i += 1
            while i < n:
                c = s[i]
                if c == "\\" and i + 1 < n:
                    nxt = s[i + 1]
                    if nxt == "'":
                        out.append("'")
                    elif nxt == '"':
                        out.append('\\"')
                    elif nxt in "nrt" and quote == "'":
                        out.append("\\" + nxt)
                    else:
                        out.append(c + nxt)
                    i += 2
                    continue
                if c == quote:
                    out.append('"')
                    i += 1
                    break
                if c == '"':
                    out.append('\\"')
                elif ord(c) < 0x20:
                    out.append({"\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(c, " "))
                else:
                    out.append(c)
                i += 1
            else:
                return None
            expect_value = False
            continue
        if ch == "\\" and i + 1 < n and s[i + 1] in "nrt":
            out.append(" ")
            i += 2
            continue
        if ch.isspace():
            out.append(" ")
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and (s[j].isspace() or (s[j] == "\\" and j + 1 < n and s[j + 1] in "nrt")):
                j += 2 if s[j] == "\\" else 1
            if j < n and s[j] in "}]":
                i += 1
                continue
            out.append(",")
            expect_value = bool(stack) and stack[-1] == "["
            i += 1
            continue
        if ch == ":":
            out.append(":")
            expect_value = True
            i += 1
            continue
        if ch in "[]{}":
            out.append(ch)
            if ch in "[{":
                stack.append(ch)
                expect_value = False
            else:
                if stack:
                    stack.pop()
                expect_value = False
            i += 1
            continue
        if expect_value:
            m = _JSON_VALUE_RE.match(s, i)
            if m and (m.end() >= n or s[m.end()] in ",\r\n\t }]"):
                out.append(m.group(0))
                expect_value = False
                i = m.end()
                continue
            j = i
            while j < n and s[j] not in ",\r\n}]":
                j += 1
            token = s[i:j].strip()
            if token:
                out.append('"' + token.replace("\\", "\\\\").replace('"', '\\"') + '"')
            expect_value = False
            i = j
            continue
        m = _UNQUOTED_KEY_RE.match(s, i)
        if m:
            k = m.end()
            while k < n and s[k].isspace():
                k += 1
            if k < n and s[k] == ":":
                out.append('"' + m.group(0) + '"')
                i = m.end()
                continue
        return None
    text = re.sub(r",\s*([}\]])", r"\1", "".join(out))
    idx, n, items = 0, len(text), []
    try:
        while idx < n:
            while idx < n and text[idx].isspace():
                idx += 1
            if idx >= n:
                break
            obj, end = _JSON_STREAM.raw_decode(text, idx)
            items.append(obj)
            idx = end
            while idx < n and text[idx].isspace():
                idx += 1
            if idx < n and text[idx] == ",":
                idx += 1
    except Exception:
        return None
    return items[0] if len(items) == 1 else items


def lenient_json_used(raw):
    """发现入口是否仅在宽松解析下可读（静态校验提示用）。"""
    text = str(raw or "").strip()
    if not text or text[0] not in "[{":
        return False
    try:
        json.loads(text)
        return False
    except Exception:
        return isinstance(_lenient_json_loads(text), (list, dict))


def strict_explore_json(raw):
    """把宽松 JSON 形态的 exploreUrl 归一为严格 JSON 字符串（R4 补丁用）。

    仅当原文非严格 JSON 且宽松解析成功时返回规范化字符串；无需或无法归一返回 None。
    真机 App 的 Gson 不接受单引号/无引号键/尾逗号，故宽松形态须先归一才能过真机。
    """
    text = str(raw or "").strip()
    if not text or text[0] not in "[{":
        return None
    try:
        json.loads(text)
        return None
    except Exception:
        pass
    data = _lenient_json_loads(text)
    if data is None:
        return None
    try:
        out = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        return None
    try:
        json.loads(out)
    except Exception:
        return None
    return out


_PAGE_TOKEN_RE = re.compile(
    r"\s*(?:(\d+(?:\.\d+)?)|('(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\")"
    r"|([A-Za-z_]\w*)|(==|!=|>=|<=|[+\-*/()?:<>]))")
_ANGLE_TPL_RE = re.compile(r"<([^<>\r\n]{0,200})>")
_NON_PAGE_RE = re.compile(
    r"/(?:api|ajax|servlet|rpc|static|assets)/|\.(?:json|js|css|png|jpe?g|gif|svg|ico|woff2?|ttf)(?:\?|$)",
    re.I)


class _PageExprParser:
    """受限 page=1 表达式求值器：只认数字、字符串、page、四则/比较/三元，不执行任意 JS。"""

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self, expected=None):
        t = self.peek()
        if t is None or (expected is not None and t != expected):
            raise ValueError("unexpected token")
        self.pos += 1
        return t

    def parse(self):
        val = self.cond()
        if self.pos != len(self.tokens):
            raise ValueError("trailing token")
        return val

    def cond(self):
        v = self.compare()
        if self.peek() == "?":
            self.take("?")
            a = self.cond()
            self.take(":")
            b = self.cond()
            return a if v else b
        return v

    def compare(self):
        v = self.add()
        while self.peek() in ("==", "!=", ">", "<", ">=", "<="):
            op = self.take()
            r = self.add()
            v = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b,
                 ">": lambda a, b: a > b, "<": lambda a, b: a < b,
                 ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}[op](v, r)
        return v

    def add(self):
        v = self.mul()
        while self.peek() in ("+", "-"):
            op = self.take()
            r = self.mul()
            if op == "+":
                if isinstance(v, str) or isinstance(r, str):
                    v = ("%s%s" % (v, r) if isinstance(v, str) and isinstance(r, str)
                         else self._str(v) + self._str(r))
                else:
                    v = v + r
            else:
                v = v - r
        return v

    def _str(self, v):
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)

    def mul(self):
        v = self.unary()
        while self.peek() in ("*", "/"):
            op = self.take()
            r = self.unary()
            if op == "*":
                v = v * r
            else:
                if r == 0:
                    raise ValueError("zero division")
                v = v / r
        return v

    def unary(self):
        if self.peek() == "-":
            self.take("-")
            return -self.unary()
        if self.peek() == "+":
            self.take("+")
            return self.unary()
        return self.primary()

    def primary(self):
        t = self.peek()
        if t is None:
            raise ValueError("eof")
        if t == "(":
            self.take("(")
            v = self.cond()
            self.take(")")
            return v
        self.take()
        if isinstance(t, tuple):
            return t[1]
        if t == "page":
            return 1
        if t[0] in "\"'":
            return json.loads(t) if t[0] == '"' else t[1:-1].replace("\\'", "'")
        return float(t)


def eval_page_one(expr):
    """对含 page 的 {{...}} 表达式按 page=1 受限求值；不支持的形态返回 None。"""
    expr = str(expr or "").strip()
    if not expr or len(expr) > 200 or "page" not in expr:
        return None
    pos, tokens = 0, []
    while pos < len(expr):
        m = _PAGE_TOKEN_RE.match(expr, pos)
        if not m:
            return None
        if m.group(1) is None and m.group(2) is None and m.group(3) is None and m.group(4) is None:
            return None
        tokens.append(m.group(4) or m.group(3) or m.group(2) or ("NUM", m.group(1)))
        pos = m.end()
    # 数字 token 以 ("NUM", "1") 传递，其余为字符串字面量或标识符/运算符
    norm = [("N", float(v[1])) if isinstance(v, tuple) else v for v in tokens]
    try:
        val = _PageExprParser(norm).parse()
    except Exception:
        return None
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val)


def _fill_page_one(part):
    def repl(m):
        expr = m.group(1)
        if "page" not in expr:
            return m.group(0)
        val = eval_page_one(expr)
        return "1" if val is None else val
    return re.sub(r"\{\{([^{}]*)\}\}", repl, part)


def page_one_url(url):
    """把发现入口 URL 归一到 page=1：支持 {{page}}、算术/条件表达式与 <a,b,c> 角标模板。"""
    text = str(url or "")

    def angle_repl(m):
        inner = m.group(1)
        if "page" not in inner:
            return m.group(0)
        return _fill_page_one(inner.split(",")[0])

    return _fill_page_one(_ANGLE_TPL_RE.sub(angle_repl, text))


def merge_url_option(url, opts):
    """给 Legado URL 追加/合并 JSON 选项（如 {"webView":true}）；脚本/模板/非 URL 返回原串。

    兼容已有尾随选项（url,{"charset":"gbk"}）：合并为单个严格 JSON 对象，避免叠加多个选项块。
    """
    u = str(url or "").strip()
    if not u or not isinstance(opts, dict) or u.startswith(("@js:", "<js>", "{{")):
        return u
    idx = u.rfind(",{")
    if idx > 0:
        head, tail = u[:idx], u[idx + 1:]
        obj = None
        try:
            obj = json.loads(tail)
        except Exception:
            obj = _lenient_json_loads(tail)
        if isinstance(obj, dict):
            merged = dict(obj)
            merged.update(opts)
            return head + "," + json.dumps(merged, ensure_ascii=False, separators=(",", ":"))
    if u.startswith(("http://", "https://", "/")):
        return u + "," + json.dumps(opts, ensure_ascii=False, separators=(",", ":"))
    return u


def rank_explore_entry(entry):
    """发现入口排序键：接口/静态资源靠后，像列表页的入口优先；同档保原序。"""
    title, url = entry
    u = str(url or "")
    return (1 if _NON_PAGE_RE.search(u) else 0, 0 if str(title or "").strip() else 1)


def parse_explore_entries(raw):
    """解析发现入口 exploreUrl（纯标准库）：支持 名称::URL（&&/换行）、严格/宽松 JSON 数组。

    返回 [(标题, URL), ...]，跳过无 URL 的按钮/分隔项；保持原有出现顺序。
    """
    text = str(raw or "").strip()
    if not text:
        return []
    out = []
    if text[0] in "[{":
        data = None
        try:
            data = json.loads(text)
        except Exception:
            data = _lenient_json_loads(text)
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list):
            for it in data:
                if not isinstance(it, dict):
                    continue
                if it.get("type") not in (None, "", "url"):
                    continue
                u = str(it.get("url") or "").strip()
                t = str(it.get("title") or it.get("name") or "").strip()
                if u:
                    out.append((t, u))
            return out
    for part in re.split(r"[\r\n]+|&&", text):
        part = part.strip()
        if not part:
            continue
        t, sep, u = part.partition("::")
        if not sep:
            t, u = "", part
        u = u.strip()
        if u:
            out.append((t.strip(), u))
    return out


def explore_probe_key(src):
    """构造发现链路的 debug_source key（标题::首个可用入口，page=1 求值、列表页优先）。"""
    src = src or {}
    entries = parse_explore_entries(src.get("exploreUrl"))
    base_host = host_of_url(src.get("bookSourceUrl"))
    ranked = []
    for idx, item in enumerate(entries):
        u = page_one_url(item[1])
        if u.startswith("/") and not u.startswith("//") and base_host:
            u = base_host + u
        if u.startswith(("http://", "https://")):
            ranked.append((rank_explore_entry(item), idx, item[0], u))
    if not ranked:
        return ""
    ranked.sort(key=lambda x: (x[0], x[1]))
    _, _, title, u = ranked[0]
    return "%s::%s" % (title, u)


def probe_bucket(probe):
    """把单次连通性探测折算成证据桶（纯函数，单次失败不判死站）。

    compliance 合规排除；alias 别名标签非主机；blocked 显式访问控制/挑战页；
    dead 明确 404/410；transient 单次探测失败/超时/异常；ok 可继续真机校验。
    """
    st = probe or {}
    if st.get("status") == "SKIPPED_PRIVATE_ADDRESS":
        return "compliance"
    if st.get("status") == "SKIPPED_ALIAS_LABEL":
        return "alias"
    if st.get("code") in ACCESS_CONTROL_CODES or st.get("waf_marker"):
        return "blocked"
    if st.get("code") in (404, 410):
        return "dead"
    if st.get("code") is None:
        return "transient"
    return "ok"


# ---------------------------------------------------------------- 书源 URL 可达性门控
# 口径（用户 2027-01-01 指令）：书源 URL（bookSourceUrl）不可达/访问失败时，无论其
# 搜索、发现、详情、目录、正文、js 是否有效，均直接判「失效书源」，不再验证、不再精修。
# 「网络不可达」只指书源 URL 不可达/访问失败，不是整个网络环境断线。
# 严谨称呼：书源 URL 不可达/访问失败（不得写成「网络不可达」）。

URL_UNREACHABLE_LABEL = "书源 URL 不可达/访问失败"


def is_url_probe_failure(probe):
    """书源 URL 层是否访问失败（连接层失败 / 非 2xx 响应）。别名/合规地址不算失败。"""
    st = probe or {}
    if st.get("status") in ("SKIPPED_PRIVATE_ADDRESS", "SKIPPED_ALIAS_LABEL"):
        return False
    code = st.get("code")
    if code is None:
        return True
    return not (200 <= int(code) < 300)


def url_access_status(probe):
    """书源 URL 可达性分层：private / alias / blocked / unreachable / reachable。"""
    st = probe or {}
    if st.get("status") == "SKIPPED_PRIVATE_ADDRESS":
        return "private"
    if st.get("status") == "SKIPPED_ALIAS_LABEL":
        return "alias"
    if st.get("code") in ACCESS_CONTROL_CODES or st.get("waf_marker"):
        return "blocked"
    if is_url_probe_failure(st):
        return "unreachable"
    return "reachable"


def url_gate_verdict(probe):
    """书源 URL 门控结论（纯函数）：{gate, access, unreachable, reason}。

    gate: URL_REACHABLE / URL_UNREACHABLE_SKIPPED / ALIAS_LABEL_SKIPPED / PRIVATE_SKIPPED
    unreachable=True 即直接判「失效书源」，后续 check / diagnose / fix 全部跳过。
    """
    st = probe or {}
    access = url_access_status(st)
    detail = str(st.get("status") or "")
    if access == "reachable":
        return {"gate": "URL_REACHABLE", "access": access, "unreachable": False, "reason": ""}
    if access == "private":
        return {"gate": "PRIVATE_SKIPPED", "access": access, "unreachable": False,
                "reason": "合规排除：私网/回环/链路本地/云元数据地址，不发起抓取"}
    if access == "alias":
        return {"gate": "ALIAS_LABEL_SKIPPED", "access": access, "unreachable": False,
                "reason": "别名/标签型 bookSourceUrl（非主机地址），交真机裁决"}
    if access == "blocked":
        reason = "%s（访问控制/挑战页 %s）：按口径直接判失效书源，不再验证/精修" % (
            URL_UNREACHABLE_LABEL, st.get("waf_marker") or detail)
    else:
        reason = "%s（%s）：按口径直接判失效书源，不再验证/精修" % (URL_UNREACHABLE_LABEL, detail)
    return {"gate": "URL_UNREACHABLE_SKIPPED", "access": access, "unreachable": True,
            "reason": reason}


def detect_access_control(text):
    """从真机调试日志识别访问控制/限流证据，返回 (故障域, 证据词) 或 None。"""
    head = (text or "")[:6000]
    if not head:
        return None
    low = head.lower()
    for k in _LIMIT_MARKERS:
        if k.lower() in low:
            return "limit", k
    for k in _AUTH_MARKERS:
        if k.lower() in low:
            return "auth", k
    waf = detect_waf(head)
    if waf:
        return "site", waf
    return None


def sniff_charset(raw, ctype=""):
    """从 Content-Type 与页面头部嗅探字符集，返回建议 charset 或空串（仅提示）。"""
    m = re.search(r"charset=([\w-]+)", (ctype or "").lower())
    if m:
        enc = m.group(1).lower()
        return "gbk" if enc in ("gb2312", "gbk", "gb18030") else enc
    if raw and _GBK_RE.search(raw[:2000].lower()):
        return "gbk"
    return ""


def probe_url_ex(url, timeout=10, ua="Mozilla/5.0 (Linux; Android 13)"):
    """连通性探测增强版：返回 dict，含状态、WAF 标记与字符集提示。

    状态口径与 probe_url 一致（HTTP_xxx / CONN_FAIL_xxx / SKIPPED_PRIVATE_ADDRESS），
    另追加 waf_marker（命中挑战页标记时非空）与 charset_hint（GBK 等非 UTF-8 提示）。
    """
    raw = str(url).split("#")[0].strip()
    # 别名/标签判定必须先于协议补全，否则补成 http:// 后 is_alias_source_url 恒为 False
    if is_alias_source_url(raw):
        return {"url": raw, "status": "SKIPPED_ALIAS_LABEL", "code": None,
                "waf_marker": None, "charset_hint": ""}
    clean = raw
    if not clean.startswith("http"):
        clean = "http://" + clean
    parts = urllib.parse.urlsplit(clean)
    host = parts.hostname or ""
    if is_blocked_host(host):
        return {"url": clean, "status": "SKIPPED_PRIVATE_ADDRESS", "code": None,
                "waf_marker": None, "charset_hint": ""}
    clean = urllib.parse.urlunsplit((
        parts.scheme, parts.netloc,
        urllib.parse.quote(parts.path, safe="/:@!$&'()*+,;=%"),
        urllib.parse.quote(parts.query, safe="/:@!$&'()*+,;=%?="),
        parts.fragment))
    try:
        req = urllib.request.Request(clean, headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            raw = r.read(60000)
            ctype = r.headers.get("Content-Type", "")
            text = raw.decode("utf-8", "replace")
            return {"url": clean, "status": "HTTP_%d" % r.status, "code": r.status,
                    "waf_marker": detect_waf(text), "charset_hint": sniff_charset(raw, ctype)}
    except urllib.error.HTTPError as e:
        try:
            body = e.read(20000)
        except Exception:
            body = b""
        text = body.decode("utf-8", "replace")
        return {"url": clean, "status": "HTTP_%d" % e.code, "code": e.code,
                "waf_marker": detect_waf(text), "charset_hint": sniff_charset(body, "")}
    except Exception as e:
        return {"url": clean, "status": "CONN_FAIL_" + type(e).__name__, "code": None,
                "waf_marker": None, "charset_hint": ""}


def probe_url(url, timeout=10, ua="Mozilla/5.0 (Linux; Android 13)"):
    """兼容旧签名的三返值包装。"""
    r = probe_url_ex(url, timeout=timeout, ua=ua)
    return r["url"], r["status"], r["code"]
