# -*- coding: utf-8 -*-
"""第三观测点：以零耦合方式编排外部浏览器技能（chrome-devtools）+ 本地有头浏览器取证。

设计契约（与外部浏览器技能 chrome-devtools 保持完全独立，不 import、不复制其任何代码）：
- 探测（--mode detect，首次调用前必须执行一次）：本 Agent 是否安装 chrome-devtools 技能
  （约定位置 ~/.workbuddy/skills/chrome-devtools，可用环境变量 CHROME_DEVTOOLS_SKILL_DIR 覆盖，
  不硬编码路径）、其 CLI 编排入口是否就绪、本地是否有可连接的有头浏览器（调试端口响应，
  探不到时以宿主 CLI list_pages 真值实测裁决）。任一不成立 → 打印
  BROWSER_PROBE_UNAVAILABLE 并以退出码 0 结束（优雅降级，不报错、不阻塞）。
- 编排（--mode drive）：条件成立时经宿主技能 CLI 子进程逐源驱动有头浏览器：
  new_page → list_pages 锚定新页 → evaluate_script（渲染 DOM 统计 + 原始响应特征）→
  close_page；产物落盘为 <out>/<slug>.json 与 manifest.json。只产取证产物，不产结论。
- 消费（--mode consume）：把取证产物归一为 browser_evidence.json（items + by_url），
  并经本技能内置 browser_candidates 纯标准库结构派生可实测候选规则，供 doctor_fix.py
  --browser-evidence 消费（B1 搜索页 CSR→webView 选项；B2 渲染 DOM→规则候选）与报告消费。

四类指针：技能目录位置（约定 + 环境变量）、CLI 编排入口（技能目录内约定）、
调试端口状态文件 local-config.json、宿主 CLI 真值（子进程返回值）。不硬编码绝对路径。
共享风险消解：真值探测不调用会触发 npm install -g 的 cli_run.cjs，daemon 端口不回退硬编码 9223。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import quote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from browser_candidates import (B2_MAX_CANDIDATES, content_is_blocked,  # noqa: E402
                                derive_candidates, derive_json_candidates, preflight)
from doctor_common import (dump_json, explore_probe_key, host_of_url, load_json,  # noqa: E402
                           note, page_one_url)

SKILL_ENV = "CHROME_DEVTOOLS_SKILL_DIR"


# ---------- 能力探测（首次调用前执行一次） ----------

def skill_root():
    """外部浏览器技能目录：环境变量显式指定优先；未指定时探测用户级约定位置。"""
    env = os.environ.get(SKILL_ENV)
    if env:
        return env
    cand = os.path.join(os.path.expanduser("~"), ".workbuddy", "skills", "chrome-devtools")
    return cand if os.path.isdir(cand) else ""


def _port_is_real_browser(p):
    """判断调试端口是否为真实浏览器（对齐宿主 /json/version UA 判据，排除 Electron）。"""
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(Request("http://127.0.0.1:%d/json/version" % p), timeout=2) as r:
            ver = json.loads(r.read(2000).decode("utf-8", "replace") or "{}")
        ua = str(ver.get("Browser") or "") if isinstance(ver, dict) else ""
        if ua:
            if re.search(r"workbuddy|electron", ua, re.I):
                return False
            if not re.search(r"chrome|chromium|360|edge|headless", ua, re.I):
                return False
        with opener.open(Request("http://127.0.0.1:%d/json" % p), timeout=2) as r:
            body = r.read(2000).decode("utf-8", "replace")
    except Exception:
        return False
    if "webSocketDebuggerUrl" not in body and "Browser" not in body:
        return False
    low = body.lower()
    return not ("electron" in low or "workbuddy" in low)


def _detect_debug_port(skill_dir):
    """有头浏览器调试端口：优先消费宿主技能 local-config.json，扫描 9222-9240 兜底。

    宿主 Electron 实例（调试端口可能同样响应 /json）按版本体特征跳过，避免误连。
    """
    ports = []
    cfg = os.path.join(skill_dir, "local-config.json")
    if os.path.isfile(cfg):
        try:
            with open(cfg, encoding="utf-8") as f:
                p = int(json.load(f).get("debugPort") or 0)
            if p:
                ports.append(p)
        except Exception:
            pass
    ports.extend(q for q in list(range(9223, 9241)) + [9222] if q not in ports)
    for p in ports:
        if _port_is_real_browser(p):
            return p
    return 0


def _cli_truth_probe(skill_dir, node):
    """有头浏览器可用性真值探测（零环境副作用）。

    刻意不调用 localization/cli_run.cjs（其全局包缺失时会自动 npm install -g，属未经
    授权的全局环境改动）；改为先确认全局 CLI bin 已存在，再经 localization/start.cjs
    （只探测/启动浏览器，不自动安装）写入 local-config.json 并验活实测端口。
    """
    start_js = os.path.join(skill_dir, "localization", "start.cjs")
    if not os.path.isfile(start_js) or not _discover_chrome_devtools_bin(node):
        return False
    try:
        proc = subprocess.run([node, start_js], cwd=skill_dir, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=90)
        if proc.returncode != 0:
            return False
        cfg = os.path.join(skill_dir, "local-config.json")
        p = int((load_json(cfg) or {}).get("debugPort") or 0) if os.path.isfile(cfg) else 0
        return bool(p and _port_is_real_browser(p))
    except Exception:
        return False


def detect_capabilities():
    """返回 {"available": bool, "reasons": [...], "skill_dir", "cli_run", "node", "port"}。"""
    reasons = []
    skill_dir = skill_root()
    if not skill_dir:
        reasons.append("未发现 chrome-devtools 技能目录（约定位置不存在，可用环境变量 %s 指定）" % SKILL_ENV)
    elif not os.path.isdir(skill_dir):
        reasons.append("chrome-devtools 技能目录不存在：%s" % skill_dir)
        skill_dir = ""
    cli_run = ""
    if skill_dir:
        cli_run = os.path.join(skill_dir, "localization", "cli_run.cjs")
        if not os.path.isfile(cli_run):
            reasons.append("chrome-devtools 技能缺少 CLI 编排入口 localization/cli_run.cjs")
            cli_run = ""
    node = shutil.which("node") or ""
    if not node:
        reasons.append("本机不可用 node（浏览器技能编排依赖 Node 运行时）")
    port = _detect_debug_port(skill_dir) if skill_dir else 0
    if not port and skill_dir and cli_run and node and _cli_truth_probe(skill_dir, node):
        note("端口探测未命中，宿主 start.cjs 实测浏览器可用（真值探测裁决，无自动安装副作用）")
        port = -1
    if not port:
        reasons.append("无可连接的有头浏览器调试端口（9222-9240 无真实浏览器响应，宿主编排实测亦不可用）")
    return {"available": not reasons, "reasons": reasons, "skill_dir": skill_dir,
            "cli_run": cli_run, "node": node, "port": port}


# ---------- 编排：经外部技能 CLI 驱动有头浏览器 ----------

def _discover_chrome_devtools_bin(node):
    """发现外部技能全局 CLI bin（npm root -g 动态解析，不硬编码路径）。"""
    try:
        proc = subprocess.run([node, "-e",
                               "console.log(require('child_process')"
                               ".execSync('npm root -g').toString().trim())"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
        lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
        root = lines[-1] if lines else ""
        if not root:
            return ""
        cand = os.path.join(root, "chrome-devtools-mcp", "build", "src", "bin",
                            "chrome-devtools.js")
        return cand if os.path.isfile(cand) else ""
    except Exception:
        return ""


class BrowserCli(object):
    """外部浏览器技能 CLI 的子进程包装。

    daemon 模式（默认，页锚定可靠）：先经 skill 的 cli 入口 start 建立常驻 daemon（一次），
    此后调用直接与 daemon 通信，selected 页状态跨调用持久；失败时降级 cli_run 模式。
    """

    def __init__(self, cli_run, node, timeout=60):
        self.node = node
        self.timeout = timeout
        self.mode = "cli"
        self.bin = cli_run
        self._binp = _discover_chrome_devtools_bin(node)

    def ensure_daemon(self, port_hint=0, skill_dir=""):
        if self.mode == "daemon" or not self._binp:
            return self.mode == "daemon"
        # 真值为 -1（宿主自管端口）时不回退硬编码 9223，重新做确定性端口发现
        port = port_hint if port_hint and port_hint > 0 else (_detect_debug_port(skill_dir) if skill_dir else 0)
        if not port:
            note("DAEMON_SKIP: 无确定性调试端口（不回退硬编码 9223）")
            return False
        args = [self.node, self._binp, "start",
                "--browserUrl=http://127.0.0.1:%d" % port, "--no-usage-statistics"]
        try:
            proc = subprocess.run(args, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=120)
            if proc.returncode == 0:
                self.mode = "daemon"
                self.bin = self._binp
                note("DAEMON_READY: 常驻模式（selected 页跨调用持久）")
                return True
            note("DAEMON_START_FAIL:", (proc.stderr or proc.stdout or "")[:120])
        except Exception as e:
            note("DAEMON_START_EXC:", repr(e)[:120])
        return False

    def call(self, tool, *args):
        last = None
        for _ in range(2):
            try:
                proc = subprocess.run([self.node, self.bin, tool, *args],
                                      capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=self.timeout)
                out = (proc.stdout or "")
                if proc.returncode != 0 and not out.strip():
                    raise RuntimeError((proc.stderr or "cli 失败")[:200])
                return out
            except FileNotFoundError as e:
                last = e
                time.sleep(1.5)
        raise last


def _list_page_ids(cli):
    try:
        text = cli.call("list_pages")
    except Exception:
        return []
    return [int(m.group(1)) for m in re.finditer(r"^\s*(\d+):\s+", text or "", re.M)]


def _parse_selected_page_id(text):
    m = re.search(r"^\s*(\d+):\s+.*\[selected\]", text or "", re.M)
    return int(m.group(1)) if m else None


_PROBE_JS = r"""async () => {
  const links = [...document.querySelectorAll('a[href]')];
  const containers = {};
  links.forEach(a => { let n = a.parentElement, d = 0;
    while (n && n !== document.body && d < 4) {
      const cls = (n.className && typeof n.className === 'string') ? n.className.split(' ').slice(0,2).join('.') : '';
      const key = n.tagName.toLowerCase() + (cls ? '.' + cls : '');
      containers[key] = (containers[key] || 0) + 1;
      n = n.parentElement; d++; } });
  let raw = {err: 'not-fetched'};
  try {
    const r = await fetch(location.href, {credentials: 'include'});
    const h = await r.text();
    raw = {status: r.status, len: h.length,
           anchors: (h.match(/<a\s[^>]*href=/g) || []).length,
           sample: h.slice(0, 2000)};
  } catch (e) { raw = {err: String(e).slice(0, 120)}; }
  return {url: location.href, title: document.title,
          linkCount: links.length,
          bodyTextLen: document.body.innerText.length,
          containers: Object.entries(containers).sort((a, b) => b[1] - a[1]).slice(0, 10),
          raw, html: document.body.outerHTML.slice(0, 90000)};
}"""


def _strip_options(url):
    """去掉 Legado URL 的尾随选项块（url,{...}），仅保留浏览器可访问的地址。"""
    u = str(url or "").strip()
    idx = u.rfind(",{")
    return u[:idx].strip() if idx > 0 else u


def _abs_url(u, host):
    u = str(u or "").strip()
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u if host.startswith("https://") else "http:" + u
    if u.startswith("/") and host:
        return host.rstrip("/") + u
    if u.startswith(("http://", "https://")):
        return u
    return ""


def _search_target_url(src, keyword):
    su = str(src.get("searchUrl") or "").strip()
    if not su or su.startswith(("@js:", "<js>", "{{")):
        return ""
    u = _strip_options(su)
    u = u.replace("{{key}}", quote(keyword or "测试"))
    u = page_one_url(u)
    return _abs_url(u, host_of_url(src.get("bookSourceUrl")))


def _explore_target_url(src):
    key = explore_probe_key(src)
    if not key:
        return ""
    _, _, url = key.partition("::")
    return _strip_options(url)


def build_targets(sources, diag_rows, keyword="测试"):
    """按诊断阶段选实测目标：搜索阶段→searchUrl；发现/其他→首个发现入口；跳过 blocked。"""
    src_map = {str(s.get("bookSourceUrl")): s for s in (sources or []) if isinstance(s, dict)}
    targets = []
    for row in diag_rows or []:
        u = row.get("url")
        d = row.get("diagnosis") or {}
        if d.get("blocked"):
            continue
        src = src_map.get(u)
        if not src:
            continue
        stage = d.get("stage") or "unknown"
        if stage == "search":
            tu = _search_target_url(src, keyword)
            kind = "search"
        else:
            tu = _explore_target_url(src)
            kind = "explore"
        if not tu:
            # 回退目标时必须同步校正 target_kind，否则 B1 会把发现页误当搜索页证据
            tu = _explore_target_url(src)
            kind = "explore" if tu else ""
            if not tu:
                tu = _search_target_url(src, keyword)
                kind = "search" if tu else ""
            if not tu:
                tu = _abs_url(str(src.get("bookSourceUrl") or ""), "")
                kind = ""
        if not tu:
            continue
        targets.append({"name": src.get("bookSourceName") or u,
                        "bookSourceUrl": u, "stage": stage, "target_kind": kind,
                        "kind_url": tu})
    return targets


def _extract_cli_json(text):
    m = re.search(r"```json\s*(\{.*\})\s*```", text or "", re.S)
    if m:
        return m.group(1)
    i, j = (text or "").find("{"), (text or "").rfind("}")
    return text[i:j + 1] if 0 <= i < j else None


def _slug_of(name, url):
    """取证产物文件名：名称短前缀 + 书源主键短哈希，避免长名称同前缀互相覆盖。"""
    base = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "_", str(name or ""))[:20] or "source"
    digest = hashlib.sha1(str(url or name or "").encode("utf-8")).hexdigest()[:8]
    return "%s_%s" % (base, digest)


def drive(cli, targets, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    for t in targets:
        slug = _slug_of(t["name"], t["bookSourceUrl"])
        rec = {"name": t["name"], "bookSourceUrl": t["bookSourceUrl"],
               "stage": t.get("stage", ""), "target_kind": t.get("target_kind", ""),
               "kind_url": t.get("kind_url", ""), "error": ""}
        page_id = None
        try:
            before = _list_page_ids(cli)
            out = cli.call("new_page", t["kind_url"], "--timeout", "25000")
            time.sleep(1.5)
            ids = _list_page_ids(cli)
            fresh = [i for i in ids if i not in before]
            page_id = fresh[-1] if fresh else _parse_selected_page_id(out)
            if page_id is not None:
                cli.call("select_page", str(page_id))
            body = cli.call("evaluate_script", _PROBE_JS)
            payload = _extract_cli_json(body)
            try:
                rec["probe"] = json.loads(payload) if payload else {"raw_parse_fail": body[:200]}
            except Exception:
                rec["probe"] = {"raw_parse_fail": body[:200]}
            probe = rec.get("probe") or {}
            raw = probe.get("raw") or {}
            dim = probe.get("linkCount") or 0
            if isinstance(raw, dict) and raw.get("anchors") is not None:
                if raw["anchors"] <= 2 and dim >= 10:
                    rec["render_kind"] = "csr"
                elif dim <= 2:
                    rec["render_kind"] = "blocked_or_empty"
                else:
                    rec["render_kind"] = "ssr_or_static"
        except Exception as e:
            rec["error"] = repr(e)[:160]
        finally:
            if page_id is not None:
                try:
                    cli.call("close_page", str(page_id))
                except Exception:
                    pass
        dump_json(rec, os.path.join(out_dir, slug + ".json"))
        manifest.append({"slug": slug, "name": t["name"], "bookSourceUrl": t["bookSourceUrl"],
                         "target_kind": t.get("target_kind", ""),
                         "render_kind": rec.get("render_kind", ""), "error": rec.get("error", "")})
        note("[%s] %s render=%s links=%s err=%s" % (
            slug, t["name"][:12], rec.get("render_kind", ""),
            (rec.get("probe") or {}).get("linkCount", "-"), rec["error"][:40]))
    dump_json({"generated_by": "browser_probe.py", "targets": len(targets),
               "items": manifest}, os.path.join(out_dir, "manifest.json"))
    note("MANIFEST:", len(manifest), "项 | SAVED:", os.path.join(out_dir, "manifest.json"))
    return manifest


def consume(out_dir):
    """把逐源取证原文归一为 browser_evidence.json（items + by_url），供 doctor_fix/报告消费。

    合规门与消费契约：
    - 取证目录不存在或取证失败（error / blocked_or_empty / 强拦截标记）时不派生候选，
      标 compliance_blocked=true，保证「命中访问控制停手」；
    - 优先消费 raw.sample 的 JSON/JSONP 派生 @json: 候选，否则从渲染 HTML 派生；
    - candidates 与 preflight 同步限流 B2_MAX_CANDIDATES，保持逐项一一对应。
    """
    items = []
    if os.path.isdir(out_dir):
        for fn in sorted(os.listdir(out_dir)):
            if not fn.endswith(".json") or fn in ("manifest.json", "browser_evidence.json"):
                continue
            rec = load_json(os.path.join(out_dir, fn))
            if not isinstance(rec, dict) or "probe" not in rec or not rec.get("bookSourceUrl"):
                continue
            probe = rec.get("probe") or {}
            raw = probe.get("raw") or {}
            html = str(probe.get("html") or "")
            sample = str(raw.get("sample") or "") if isinstance(raw, dict) else ""
            blocked = bool(rec.get("error")) or rec.get("render_kind") == "blocked_or_empty" \
                or content_is_blocked(sample + html)
            cands, pre = [], []
            if not blocked:
                json_cands = derive_json_candidates(sample)
                cands = json_cands or derive_candidates(html)
                if cands:
                    pre = preflight(sample + "\n" + html, cands)[:B2_MAX_CANDIDATES]
            items.append({
                "bookSourceUrl": rec.get("bookSourceUrl"),
                "name": rec.get("name"),
                "stage": rec.get("stage", ""),
                "target_kind": rec.get("target_kind", ""),
                "kind_url": rec.get("kind_url", ""),
                "probe_url": probe.get("url", ""),
                "title": probe.get("title", ""),
                "render_kind": rec.get("render_kind", ""),
                "compliance_blocked": blocked,
                "linkCount": probe.get("linkCount", 0),
                "bodyTextLen": probe.get("bodyTextLen", 0),
                "raw_status": raw.get("status") if isinstance(raw, dict) else None,
                "raw_len": raw.get("len", 0) if isinstance(raw, dict) else 0,
                "raw_anchors": raw.get("anchors", 0) if isinstance(raw, dict) else 0,
                "containers": probe.get("containers", []),
                "candidates": [c for c, d in pre if d.get("keep") is not False],
                "preflight": [d for _, d in pre],
                "error": rec.get("error", ""),
            })
    else:
        note("BROWSER_EVIDENCE_MISSING:", out_dir, "| 输出空证据，不阻塞链路")
    out = {"generated_by": "browser_probe.py",
           "items": items,
           "by_url": {str(x["bookSourceUrl"]): x for x in items}}
    out_path = os.path.join(out_dir, "browser_evidence.json")
    dump_json(out, out_path)
    note("CONSUME_DONE:", len(items), "源 | SAVED:", out_path)
    return out


def main():
    p = argparse.ArgumentParser(description="第三观测点：零耦合编排外部浏览器技能取证")
    p.add_argument("--mode", choices=["detect", "drive", "consume"], default="detect")
    p.add_argument("--sources", default="", help="书源集合 JSON（drive 构造目标用）")
    p.add_argument("--diagnose", default="", help="diagnose.json（按阶段选目标，跳过 blocked）")
    p.add_argument("--keyword", default="测试")
    p.add_argument("--out", default="browser_probe", help="取证产物目录")
    p.add_argument("--timeout", type=int, default=60, help="单次 CLI 调用超时秒")
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args()

    # 纯本地消费不探测、不启动常驻服务与浏览器（生命周期最小化）
    if args.mode == "consume":
        consume(args.out)
        return
    caps = detect_capabilities()
    if not caps["available"]:
        note("BROWSER_PROBE_UNAVAILABLE: " + "；".join(caps["reasons"]))
        note("已按契约优雅降级：不调用外部浏览器技能与有头浏览器。")
        return
    note("BROWSER_PROBE_READY: skill=%s port=%d" % (caps["skill_dir"], caps["port"]))
    if args.mode == "detect":
        return
    if args.mode == "drive":
        diag_rows = (load_json(args.diagnose) or {}).get("items", []) if args.diagnose else []
        sources = load_json(args.sources) if args.sources else []
        targets = build_targets(sources, diag_rows, args.keyword)
        if args.limit:
            targets = targets[:args.limit]
        if not targets:
            note("NO_TARGETS: 无取证目标（需 --sources 与 --diagnose）")
            return
        cli = BrowserCli(caps["cli_run"], caps["node"], timeout=args.timeout)
        cli.ensure_daemon(caps["port"], caps["skill_dir"])
        note("TARGETS:", len(targets))
        drive(cli, targets, args.out)


if __name__ == "__main__":
    main()
