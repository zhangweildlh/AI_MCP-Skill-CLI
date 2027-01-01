# -*- coding: utf-8 -*-
"""方案 A 本地复刻 · 组件③ JS 沙箱（Node vm + java.* shim）。

职责：在电脑端执行书源 JS（@js: / <js> / {{}} 表达式 / ruleXxx 里的 js 片段），
      java 常用纯函数用 shim 实现；网络类 java API（ajax/connect/webView/cookie）
      本地不实现——由能力层预判为 NEEDS_APP 并回退手机端 MCP。

对外：
  detect_node()               定位 node 可执行文件（LEGADO_NODE > PATH > 常见安装目录）
  js_has_net_api(text)        文本是否调用本地未实现的网络类 java API
  js_has_js_semantics(text)   文本是否需要 JS 执行（@js:/<js>/{{表达式}}/规则内 js 片段）
  JsRunner.run(script, env)   -> {ok, result, error}
"""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "doctor_local_js_runner.js")

# 本地未实现的网络类 java API（命中即 NEEDS_APP）
NET_API_RE = re.compile(
    r"java\.(ajax|ajaxAll|connect|getCookie|putCookie|removeCookie|webView|webViewGetSource|"
    r"webViewGetOverrideUrl|webViewGetSourceExt|getFromMemory|putToMemory)\s*\(")

# 需要 JS 执行的语义特征（不含 {{key}}/{{page}} 模板占位符）
JS_SCRIPT_RE = re.compile(r"(^\s*(@js:|<js>))|(</js>)|(java\.)", re.I)
JS_EXPR_RE = re.compile(r"\{\{(?!\s*(?:key|searchKey|page)\s*\}\})")
JS_RULE_HINT_RE = re.compile(r"@js:|<js>|\.match\(|JSON\.parse\(|java\.")

NODE_CANDIDATES = (r"D:\Tools\Assembly\nodejs\node.exe", r"C:\Program Files\nodejs\node.exe",
                   r"C:\Program Files (x86)\nodejs\node.exe")


def detect_node():
    """定位 node 可执行文件；不存在返回空串（能力层据此判 NEEDS_APP）。"""
    env = os.environ.get("LEGADO_NODE")
    if env and os.path.isfile(env):
        return env
    w = shutil.which("node") or shutil.which("node.exe")
    if w:
        return w
    for cand in NODE_CANDIDATES:
        if os.path.isfile(cand):
            return cand
    return ""


def js_has_net_api(text):
    """文本是否调用本地不实现的 java 网络 API。"""
    return bool(NET_API_RE.search(str(text or "")))


def js_has_js_semantics(text):
    """文本是否需要 JS 执行（含 @js:/<js>/{{表达式}}/java.*）。纯函数。"""
    s = str(text or "")
    if not s:
        return False
    if JS_SCRIPT_RE.search(s):
        return True
    if JS_EXPR_RE.search(s):
        # 仅当 {{...}} 内不是纯占位符时才需要 JS
        for m in re.finditer(r"\{\{(.*?)\}\}", s, re.S):
            if m.group(1).strip() not in ("key", "page", "searchKey"):
                return True
    return False


class JsRunner:
    """Node vm 沙箱执行器（带超时与结构化结果）。"""

    def __init__(self, node_path=None, timeout_ms=8000):
        self.node = node_path if node_path is not None else detect_node()
        self.timeout_ms = int(timeout_ms)

    @property
    def available(self):
        return bool(self.node and os.path.isfile(RUNNER))

    def run(self, script, env=None, timeout_ms=None):
        """执行一段 Legado JS 函数体；失败不抛异常，返回 {ok, result, error}。"""
        if not self.available:
            return {"ok": False, "result": "", "error": "NODE_UNAVAILABLE"}
        payload = {"script": str(script or ""), "env": env or {},
                   "timeoutMs": int(timeout_ms or self.timeout_ms)}
        try:
            proc = subprocess.run([self.node, RUNNER],
                                  input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=max(1.0, (timeout_ms or self.timeout_ms) / 1000.0 + 2.0))
            out = (proc.stdout or b"").decode("utf-8", "replace").strip()
            if not out:
                err = (proc.stderr or b"").decode("utf-8", "replace")[:160]
                return {"ok": False, "result": "", "error": "EMPTY_OUTPUT:" + err}
            data = json.loads(out.splitlines()[-1])
            return {"ok": bool(data.get("ok")), "result": str(data.get("result", "")),
                    "error": str(data.get("error", ""))}
        except subprocess.TimeoutExpired:
            return {"ok": False, "result": "", "error": "JS_TIMEOUT"}
        except Exception as e:
            return {"ok": False, "result": "", "error": "%s: %s" % (type(e).__name__, str(e)[:120])}

    def eval_template(self, text, env=None):
        """对含 {{expr}} 的字符串求值（替换为表达式结果）；无表达式时原样返回。"""
        s = str(text or "")
        if "{{" not in s:
            return s
        env = dict(env or {})
        env.setdefault("result", "")

        def _sub(m):
            expr = m.group(1).strip()
            if expr in ("key", "page", "searchKey"):
                return str(env.get("key" if expr == "searchKey" else expr, ""))
            r = self.run("return (" + expr + ");", env)
            return r["result"] if r.get("ok") else ""

        return re.sub(r"\{\{(.*?)\}\}", _sub, s, flags=re.S)
