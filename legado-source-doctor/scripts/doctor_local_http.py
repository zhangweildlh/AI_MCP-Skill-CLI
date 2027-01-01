# -*- coding: utf-8 -*-
"""方案 A 本地复刻 · 组件① HTTP 会话层（纯标准库，可离线回归）。

职责：把 Legado 规则里的「URL + 尾随 JSON 选项」还原为一次可复现的 HTTP 请求，替代手机端
App 的网络层。覆盖：
- URL 选项解析（headers / charset / method / body / ua / referer / cookie / retry / timeout 等）；
- 模板占位符展开（{{key}} 做 URL 编码、{{page}}、{{searchKey}}）；
- 字符集解码（显式 charset > Content-Type > 页面嗅探，兼容 gb2312/gbk/gb18030）；
- Cookie 会话（http.cookiejar，跨请求保持，支持选项注入 Cookie 头）；
- 同 host 限速（默认 0.2s 间隔）；
- 超时 20s、最多 3 轮（仅对连接层失败与 5xx 重试；4xx/访问控制不重试、不绕过）；
- 合规红线：私网/回环/链路本地地址一律不抓取（返回 PRIVATE_HOST）。

设计约束：不依赖 requests/bs4 等第三方库；不打印凭据；不落盘 Cookie 值。
"""
import gzip
import http.cookiejar
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from doctor_common import _lenient_json_loads, detect_waf, is_blocked_host, sniff_charset

DEFAULT_UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 6 Build/TQ3A.230805.001) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
# URL 选项里本模块显式消费的键（其余键保留在 opts 中供诊断展示，不影响请求）
KNOWN_OPTION_KEYS = ("headers", "charset", "method", "body", "ua", "referer", "cookie",
                     "timeout", "retry", "webView", "webViewDelay", "js", "useWebView")
# 选项里可能携带、但本地不做任何「绕过」动作的键：命中即记录，能力层据此回退手机端
UNSUPPORTED_OPTION_KEYS = ("webView", "webViewDelay", "useWebView", "js")
MAX_BODY_BYTES = 4 * 1024 * 1024
MAX_ATTEMPTS = 3


def split_url_option(url):
    """拆分 Legado 的「url,{json选项}」为 (纯 URL, 选项 dict)。

    仅在 url 末尾存在合法 JSON 对象（或宽松 JSON）时拆分；不合法时原样返回 (url, {})。
    纯函数，可回归。
    """
    u = str(url or "").strip()
    if not u or u.startswith(("@js:", "<js>")):
        return u, {}
    idx = u.rfind(",{")
    if idx <= 0:
        return u, {}
    head, tail = u[:idx].strip(), u[idx + 1:]
    try:
        obj = _lenient_json_loads(tail)
    except Exception:
        obj = None
    if isinstance(obj, dict):
        return head, obj
    return u, {}


def expand_template(url, key="", page=1):
    """展开 URL 模板中的 {{key}} / {{page}} / {{searchKey}}（纯函数）。

    {{key}} 按 Legado 语义做 URL 编码；{{page}} 归一为整数；{{searchKey}} 为 key 的别名。
    """
    s = str(url or "")
    k = urllib.parse.quote(str(key or ""), safe="")
    s = re.sub(r"\{\{\s*(?:key|searchKey)\s*\}\}", lambda _m: k, s)
    s = re.sub(r"\{\{\s*page\s*\}\}", lambda _m: str(int(page) if str(page).lstrip("-").isdigit() else 1), s)
    return s


def template_has_dynamic_expr(url):
    """URL 中是否仍有非 {{key}}/{{page}} 的动态表达式（需 JS 求值或手机端执行）。"""
    s = re.sub(r"\{\{\s*(?:key|searchKey|page)\s*\}\}", "", str(url or ""))
    return "{{" in s


def decode_body(raw, charset="", content_type=""):
    """按显式 charset > Content-Type > 页面嗅探 的顺序解码响应体（纯函数）。"""
    cs = (charset or "").strip().lower()
    if not cs:
        m = re.search(r"charset=([\w-]+)", (content_type or "").lower())
        cs = m.group(1) if m else ""
    if not cs:
        cs = sniff_charset(raw, "") or "utf-8"
    if cs in ("gb2312", "gbk", "gb18030"):
        cs = "gb18030"
    try:
        return raw.decode(cs, "replace"), cs
    except LookupError:
        return raw.decode("utf-8", "replace"), "utf-8"


def merge_headers(option_headers=None, extra_headers=None, ua=None, referer=None, cookie=None):
    """合并请求头：默认 UA < 选项 headers < 显式 headers；Cookie 头可选注入。"""
    out = {"User-Agent": ua or DEFAULT_UA,
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
           "Accept-Encoding": "gzip, deflate"}
    for src in (option_headers, extra_headers):
        if isinstance(src, dict):
            for k, v in src.items():
                if k and v is not None:
                    out[str(k)] = str(v)
    if referer:
        out["Referer"] = str(referer)
    if cookie:
        out["Cookie"] = str(cookie)
    return out


def _decompress(raw, encoding):
    enc = (encoding or "").lower()
    if "gzip" in enc:
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    if "deflate" in enc:
        try:
            return zlib.decompress(raw)
        except Exception:
            try:
                return zlib.decompress(raw, -zlib.MAX_WBITS)
            except Exception:
                return raw
    return raw


class HostLimiter:
    """同 host 最小请求间隔限速（线程安全）。"""

    def __init__(self, min_interval=0.2):
        self.min_interval = max(0.0, float(min_interval or 0.0))
        self._lock = threading.Lock()
        self._last = {}

    def wait(self, host):
        if self.min_interval <= 0 or not host:
            return
        with self._lock:
            now = time.time()
            last = self._last.get(host, 0.0)
            wait_s = self.min_interval - (now - last)
            if wait_s > 0:
                time.sleep(wait_s)
                now = time.time()
            self._last[host] = now


class LocalFetcher:
    """本地 HTTP 会话：替代手机端 App 的请求层（预览/诊断/复验共用）。"""

    def __init__(self, timeout=20, retries=MAX_ATTEMPTS, min_interval=0.2, ua=None,
                 cookie_jar=None):
        self.timeout = max(1, int(timeout or 20))
        self.retries = max(1, min(MAX_ATTEMPTS, int(retries or MAX_ATTEMPTS)))
        self.limiter = HostLimiter(min_interval)
        self.ua = ua or DEFAULT_UA
        self.jar = cookie_jar if cookie_jar is not None else http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _one(self, req, timeout):
        with self.opener.open(req, timeout=timeout) as r:
            raw = r.read(MAX_BODY_BYTES + 1)
            if len(raw) > MAX_BODY_BYTES:
                raw = raw[:MAX_BODY_BYTES]
            return r.getcode(), r.headers, raw, r.geturl()

    def fetch(self, url, opts=None, key="", page=1, method=None, body=None, headers=None,
              charset="", timeout=None, retries=None):
        """发起一次请求，返回结构化结果（不抛异常）。

        结果字段：ok / code / status / text / raw_len / charset / final_url / waf_marker /
                  error / attempts / kind（ok|private|blocked|http_error|network）
        """
        base, uopt = split_url_option(url)
        base = expand_template(base, key=key, page=page)
        o = dict(uopt or {})
        if opts:
            o.update(opts)
        if base.startswith("/"):
            # 协议相对/站点相对路径：调用方应传入绝对地址
            base = "http:" + base if base.startswith("//") else base
        if not re.match(r"^https?://", base, re.I):
            if base and not base.startswith("/"):
                base = "http://" + base
        parts = urllib.parse.urlsplit(base)
        host = parts.hostname or ""
        if not host:
            return {"ok": False, "code": None, "status": "INVALID_URL", "text": "",
                    "raw_len": 0, "charset": "", "final_url": base, "waf_marker": "",
                    "error": "URL 无效", "attempts": 0, "kind": "invalid"}
        if is_blocked_host(host):
            return {"ok": False, "code": None, "status": "SKIPPED_PRIVATE_ADDRESS", "text": "",
                    "raw_len": 0, "charset": "", "final_url": base, "waf_marker": "",
                    "error": "合规排除：私网/回环/链路本地地址", "attempts": 0, "kind": "private"}

        m = str(method or o.get("method") or ("POST" if body or o.get("body") else "GET")).upper()
        raw_body = body if body is not None else o.get("body")
        data = None
        if raw_body not in (None, ""):
            data = raw_body if isinstance(raw_body, bytes) else str(raw_body).encode("utf-8")
        hdr = merge_headers(o.get("headers"), headers, o.get("ua") or self.ua,
                            o.get("referer"), o.get("cookie"))
        req = urllib.request.Request(base, data=data, headers=hdr, method=m)

        tries = max(1, min(MAX_ATTEMPTS, int(retries or o.get("retry") or self.retries)))
        to = int(timeout or o.get("timeout") or self.timeout)
        self.limiter.wait(host)
        last_err, last_code, attempts = "", None, 0
        for attempt in range(1, tries + 1):
            attempts = attempt
            try:
                code, rh, raw, final_url = self._one(req, to)
                raw = _decompress(raw, rh.get("Content-Encoding", ""))
                text, cs = decode_body(raw, str(o.get("charset") or charset),
                                       rh.get("Content-Type", ""))
                waf = detect_waf(text) or ""
                ok = 200 <= int(code) < 300 and not waf
                kind = "ok" if ok else ("blocked" if waf or int(code) in (401, 403, 407, 429)
                                        else "http_error")
                return {"ok": ok, "code": int(code), "status": "HTTP_%d" % int(code),
                        "text": text, "raw_len": len(raw), "charset": cs,
                        "final_url": final_url, "waf_marker": waf, "error": "",
                        "attempts": attempts, "kind": kind}
            except urllib.error.HTTPError as e:
                last_code = int(e.code)
                try:
                    raw = _decompress(e.read(MAX_BODY_BYTES), e.headers.get("Content-Encoding", ""))
                    text, cs = decode_body(raw, str(o.get("charset") or charset),
                                           e.headers.get("Content-Type", ""))
                except Exception:
                    text, cs = "", ""
                waf = detect_waf(text) or ""
                last_err = "HTTP %d" % last_code
                # 4xx 与访问控制：不重试、不绕过（按口径直接判 URL 不可达/访问失败）
                if 400 <= last_code < 500 or waf:
                    return {"ok": False, "code": last_code, "status": "HTTP_%d" % last_code,
                            "text": text, "raw_len": len(raw), "charset": cs,
                            "final_url": base, "waf_marker": waf, "error": last_err,
                            "attempts": attempts, "kind": "blocked" if waf else "http_error"}
            except Exception as e:
                last_err = "%s: %s" % (type(e).__name__, str(e)[:120])
                last_code = None
            if attempt < tries:
                time.sleep(min(2.0, 0.4 * attempt))
        return {"ok": False, "code": last_code,
                "status": ("HTTP_%d" % last_code) if last_code else "CONN_FAIL",
                "text": "", "raw_len": 0, "charset": "", "final_url": base,
                "waf_marker": "", "error": last_err, "attempts": attempts,
                "kind": "network"}

    def fetch_absolute(self, base_url, href):
        """把页面相对链接按基准 URL 解析为绝对地址（纯函数封装）。"""
        if not href:
            return ""
        return urllib.parse.urljoin(base_url or "", str(href).strip())
