# -*- coding: utf-8 -*-
"""通用 MCP 客户端：连接阅读 App 内置 MCP 服务（Streamable HTTP）。

双通道架构（宿主裁决，2027-01-01）：
- 通道 A（优先）：由宿主（Agent 会话）经 dynamic-mcp 连接器中转调用手机端 MCP；
  分组显示已连接 ≠ 工具可调用，无效判据（分组 failed / 工具缺失 / 枚举冻结
  `group must be equal to allowed values` / 真机调用失败）任一命中即留痕退化通道 B。
- 通道 B（退化）：本脚本层直连手机端 App MCP 端点。凭据顺序：
  命令行/环境变量 > 自动探测桥接配置文件（存在即读 URL 与 Bearer Token，
  Web 端点由其主机推导）> 向用户索要。
- 红线：禁止脚本层直连桥接聚合器 HTTP 服务——桥接文件只作凭据来源读取，
  直连目标恒为 App 端点。

端点与凭据来源按优先级解析（通道 B）：
  1) 环境变量 LEGADO_MCP_URL + LEGADO_MCP_TOKEN（直供，无需桥接配置文件）
  2) 环境变量 LEGADO_MCP_CONFIG 指向的桥接配置文件
  3) 配置文件中的 mcpServers.<分组>
  4) 下方候选路径中第一个存在的文件
Token 只从上述来源读取，绝不打印、绝不写入任何产物。
"""
import json
import os
import time
import urllib.request

# 候选桥接配置路径：按序探测第一个存在的文件（可被环境变量 LEGADO_MCP_CONFIG 覆盖）。
# 首位为本机桥接聚合器配置（用户 2027-01-01 裁决：存在即读其 URL 与 Bearer Token 作
# 通道 B 凭据；文件不存在时自动跳过，跨机无害）。其余为通用兜底。
CANDIDATE_CFG = (
    os.path.join("D:", os.sep, "Tools", "MCP_Bridge", "dynamic-mcp.json"),
    os.path.join("config", "dynamic-mcp.json"),
    os.path.join(os.path.expanduser("~"), ".workbuddy", "dynamic-mcp.json"),
    "/etc/legado/dynamic-mcp.json",
)


def _default_cfg():
    env = os.environ.get("LEGADO_MCP_CONFIG")
    if env:
        return env
    for cand in CANDIDATE_CFG:
        if os.path.isfile(cand):
            return cand
    return ""


def load_endpoint(cfg=None, group="legado"):
    """返回 (url, authorization)。token 仅内存返回，调用方不得打印。

    凭据顺序（通道 B，宿主裁决 2027-01-01）：命令行/环境变量直供
    （LEGADO_MCP_URL + LEGADO_MCP_TOKEN 最高）> 自动探测桥接配置文件
    （cfg 为 None 时经 _default_cfg 探测，首位为本机桥接聚合器配置，存在即读）
    > 均失败时抛出带排查提示的异常（由调用方向用户索要）。
    cfg 为 dict 时按 dict 取（显式字典优先于环境变量直供）；为路径时按文件取。
    """
    cfg = _default_cfg() if cfg is None else cfg
    env_url = os.environ.get("LEGADO_MCP_URL")
    env_token = os.environ.get("LEGADO_MCP_TOKEN")
    if env_url and not isinstance(cfg, dict):
        # 未设令牌时必须回退为空串：Authorization 头为 None 会在 urllib 填头部时抛 TypeError
        return env_url, env_token or ""
    if isinstance(cfg, dict):
        node = cfg
    else:
        if not cfg or not os.path.isfile(cfg):
            raise RuntimeError(
                "未找到 MCP 桥接配置：请设置环境变量 LEGADO_MCP_URL 与 LEGADO_MCP_TOKEN，"
                "或用 LEGADO_MCP_CONFIG 指向含 mcpServers.%s 的配置文件" % group)
        with open(cfg, encoding="utf-8-sig") as f:
            node = json.load(f)["mcpServers"][group]
    return node["url"], node.get("headers", {}).get("Authorization", "")


def normalize_auth(auth):
    """Authorization 规范化：空值原样；无 Bearer 前缀时补 Bearer（App 端要求 Bearer <token>）。

    桥接配置文件里若已写全 "Bearer x" 则保持不变；环境变量直供的裸令牌在此统一补前缀。
    """
    auth = auth or ""
    if auth and not auth.lower().startswith("bearer "):
        return "Bearer " + auth
    return auth


def select_sse_response(raw, expected_id):
    """从 Streamable HTTP 的 SSE 文本中按 JSON-RPC id 选出当前请求的响应。

    服务端可能在结果之后追加通知事件；只取最后一条 data: 行会丢失真正的响应。
    无匹配时回退末条对象（尽力而为），空流返回空 dict。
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


class MCP:
    def __init__(self, cfg=None, group="legado"):
        # 配置在实例化时解析（非导入时求值），保证环境变量在导入后设置仍生效
        cfg = _default_cfg() if cfg is None else cfg
        self.url, auth = load_endpoint(cfg, group)
        self.headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": normalize_auth(auth),
        }
        self.sid = None
        self.id = 0
        self._init()

    def _post(self, payload):
        self.id += 1
        payload = dict(payload)
        payload["id"] = self.id
        data = json.dumps(payload).encode("utf-8")
        h = dict(self.headers)
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, data=data, headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=300) as r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid and not self.sid:
                self.sid = sid
            raw = r.read().decode("utf-8", "replace")
            ctype = r.headers.get("Content-Type", "")
        if "text/event-stream" in ctype:
            # SSE 流式响应按 JSON-RPC id 匹配：服务端可能在结果后追加通知事件，
            # 只取末条 data: 会丢真正响应（纯函数 select_sse_response，selftest 覆盖）
            raw = json.dumps(select_sse_response(raw, self.id), ensure_ascii=False)
        if not raw.strip():
            return {}
        return json.loads(raw)

    def _init(self):
        self._post({
            "jsonrpc": "2.0", "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "source-explore-sop", "version": "1.0"},
            },
        })
        data = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}).encode("utf-8")
        h = dict(self.headers)
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, data=data, headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
        except Exception:
            pass

    def call(self, name, args=None, retries=0, backoff=1.0):
        """调用工具，返回 {"isError":bool, "text":str}。
        retries>0 时对「调试通道占用中」(check_source 与 debug/eval 互斥) 做指数退避重试，
        避免长任务中把暂时占用误判为 NO_RESULT/TOOL_ERROR。"""
        for attempt in range(retries + 1):
            res = self._post({
                "jsonrpc": "2.0", "method": "tools/call",
                "params": {"name": name, "arguments": args or {}},
            })
            if "error" in res:
                return {"isError": True, "text": str(res["error"])}
            content = res.get("result", {}).get("content", [])
            text = "".join(c.get("text", "") for c in content if c.get("type") == "text")
            is_err = bool(res.get("result", {}).get("isError"))
            busy = "占用中" in text or "busy" in text.lower()
            if busy and attempt < retries:
                time.sleep(backoff * (2 ** attempt))
                continue
            return {"isError": is_err, "text": text}
        return {"isError": True, "text": "retry exhausted"}


if __name__ == "__main__":
    import sys
    # 连通性自检：只打印是否成功，不打印 Token / 端点细节
    try:
        m = MCP()
        r = m.call("list_explore_containers", {})
        print("MCP_OK" if not r.get("isError") else "MCP_ERROR: " + r.get("text", "")[:120])
    except Exception as e:
        print("MCP_CONNECT_FAIL:", type(e).__name__)
        sys.exit(1)
