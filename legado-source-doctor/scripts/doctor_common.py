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
    "connect_workers": 16,    # 连通性预筛并发
    "connect_timeout": 10,    # 连通性预筛单请求超时（秒）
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
}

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
              "max_fix_rounds", "check_timeout", "debug_timeout"):
        cfg[k] = int(cfg[k])
    for k in ("delete_failed", "fix_dry_run", "search_probe", "verify_strict"):
        cfg[k] = bool(cfg[k])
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

class LegadoMCP:
    """阅读 App 内置 MCP 服务客户端（Streamable HTTP）。Token 不打印、不落盘。"""

    def __init__(self, cfg):
        self.url = cfg["mcp_url"]
        if not self.url:
            raise SystemExit("缺少 MCP 端点：请用 --mcp-url / LEGADO_MCP_URL / config.json 提供")
        self.token = cfg["mcp_token"]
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

    def _post(self, payload):
        self.rid += 1
        body = dict(payload)
        body["id"] = self.rid
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, headers=self._headers(), method="POST")
        with urllib.request.urlopen(req, timeout=330) as r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid and not self.sid:
                self.sid = sid
            raw = r.read().decode("utf-8", "replace")
            ctype = r.headers.get("Content-Type", "")
        if "text/event-stream" in ctype:
            chunks = [ln[5:].strip() for ln in raw.splitlines() if ln.startswith("data:")]
            raw = chunks[-1] if chunks else "{}"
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

    def call(self, name, args=None, retries=1, backoff=2.0):
        for attempt in range(retries + 1):
            res = self._post({"jsonrpc": "2.0", "method": "tools/call",
                               "params": {"name": name, "arguments": args or {}}})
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
    if all(v is None for v in core_vals):
        return {"status": "UNJUDGED", "failed_links": [],
                "discover_only": False, "reason": "核心链路未取得判定结果（未返回或未测试）"}
    core_bad = [k for k in CORE_LINKS if not links.get(k, False)]
    if core_bad:
        return {"status": "INVALID", "failed_links": core_bad,
                "discover_only": False, "reason": "核心链路失效: " + ",".join(core_bad)}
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
               "浏览器标识异常", "人机验证", "滑动验证")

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
    clean = str(url).split("#")[0].strip()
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
