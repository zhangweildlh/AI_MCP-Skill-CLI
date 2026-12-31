# -*- coding: utf-8 -*-
"""浏览器取证通道：以外部技能编排方式驱动有头浏览器做第三观测点取证。

设计契约（与宿主浏览器技能 chrome-devtools 保持完全独立）：
- 探测（--detect，首次调用前必须执行一次）：本 Agent 环境是否装有 chrome-devtools
  技能（约定位置 ~/.workbuddy/skills/chrome-devtools，可用环境变量
  CHROME_DEVTOOLS_SKILL_DIR 覆盖，不硬编码）、其 CLI 编排入口是否就绪、
  本地是否有可连接的有头浏览器（调试端口响应）。任一不成立 → 打印
  BROWSER_PROBE_UNAVAILABLE 并以退出码 0 结束（优雅降级，不报错、不阻塞）。
- 编排（--drive）：条件成立时经 chrome-devtools 技能的 CLI 编排入口
  （localization/cli_run.cjs，子进程调用）逐源驱动有头浏览器：导航分类页、
  页面上下文求值（渲染 DOM 统计 + 原始响应特征），产物落盘为
  <out>/<slug>.json 与 manifest.json。只产取证产物，不产结论。
- 消费（--consume）：读取证产物 → derive_candidates + rule_sim 预验 →
  输出与 probe_dom 候选同构的 candidates_from_browser.json，可并入 refine 链路。

本脚本不 import、不复制宿主浏览器技能的任何代码；对其的全部依赖只有三个
「指针」：技能目录位置（约定 + 环境变量）、CLI 编排入口路径（目录内约定）、
调试端口状态文件 local-config.json（由宿主技能自身写入）。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler, Request

from common import load_json, dump_json, note, parse_kinds, resolve_url
from probe_dom import derive_candidates, MAX_CANDIDATES
from rule_sim import preflight as sim_preflight

# ---------- 能力探测（首次调用前执行一次） ----------

SKILL_ENV = "CHROME_DEVTOOLS_SKILL_DIR"


def skill_root():
    """chrome-devtools 技能目录：环境变量显式指定即生效（存在与否由探测判定）；
    未指定时探测用户级约定位置。"""
    env = os.environ.get(SKILL_ENV)
    if env:
        return env
    cand = os.path.join(os.path.expanduser("~"), ".workbuddy", "skills", "chrome-devtools")
    return cand if os.path.isdir(cand) else ""


def _detect_debug_port(skill_dir):
    """有头浏览器调试端口：指针消费宿主技能的 local-config.json，扫描 9222-9240 兜底。"""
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
    ports.extend(q for q in range(9222, 9241) if q not in ports)
    opener = build_opener(ProxyHandler({}))
    for p in ports:
        try:
            with opener.open(Request("http://127.0.0.1:%d/json" % p), timeout=2) as r:
                body = r.read(400).decode("utf-8", "replace")
            if "webSocketDebuggerUrl" in body or "Browser" in body:
                return p
        except Exception:
            continue
    return 0


def _cli_truth_probe(node, cli_run):
    """浏览器可用性真值探测：宿主 CLI list_pages（其内部 ensure 浏览器运行）。

    urllib 端口探测偶发误判（DevTools /json 瞬时无响应而编排实测 reuse 成功），
    端口探不到时以此作最终裁决；成功返回 True。
    """
    try:
        proc = subprocess.run([node, cli_run, "list_pages"], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=90)
        return proc.returncode == 0 and "Pages" in (proc.stdout or "")
    except Exception:
        return False


def detect_capabilities():
    """返回 {"available": bool, "reasons": [...], "skill_dir", "cli_run", "node", "port"}。

    浏览器可用性探测以「宿主 CLI 真值实测」为准：urllib 端口探测偶发误判
    （DevTools /json 瞬时无响应而编排实测 reuse 成功），端口探不到时降级为
    真值探测（_cli_truth_probe）。
    """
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
    if not port and cli_run and node and _cli_truth_probe(node, cli_run):
        note("端口探测未命中，宿主 CLI 实测浏览器可用（真值探测裁决）")
        port = -1  # 可用但端口由宿主编排自管
    if not port:
        reasons.append("无可连接的有头浏览器调试端口（9222-9240 均无响应，宿主编排实测亦不可用）")
    return {"available": not reasons, "reasons": reasons, "skill_dir": skill_dir,
            "cli_run": cli_run, "node": node, "port": port}


# ---------- 编排：经宿主技能 CLI 驱动有头浏览器 ----------

class BrowserCli(object):
    """宿主浏览器技能 CLI 的子进程包装（实测确认的两种模式）。

    - daemon 模式（默认，页锚定可靠）：先经 chrome-devtools.js start 建立常驻
      daemon（一次），此后工具调用直接与 daemon 通信——selected 页状态跨调用
      持久，select_page 锚定生效。cli_run.cjs 每次调用都会「先停后启」daemon，
      selected 状态每次重置（evaluate 落到浏览器当前活跃页）——这就是
      「逐源取证错打同一页」的根因，daemon 模式为其修复。
    - cli_run 模式（降级）：chrome-devtools.js 全局 bin 不可发现时使用，页锚定
      在该模式下不可靠（仅保留探测/消费能力）。
    """

    def __init__(self, cli_run, node, timeout=60):
        self.node = node
        self.timeout = timeout
        self.mode = "cli"
        self.bin = cli_run
        self._binp = _discover_chrome_devtools_bin(node)

    def ensure_daemon(self, port_hint=0):
        """建立常驻 daemon（一次）；成功切 daemon 模式，失败保持 cli_run 降级模式。"""
        if self.mode == "daemon" or not self._binp:
            return self.mode == "daemon"
        port = port_hint if port_hint and port_hint > 0 else 9223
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
        """调用宿主 CLI 工具；编排启动窗口的瞬态失败（如 FileNotFoundError）重试一次。"""
        last = None
        for attempt in range(2):
            try:
                proc = subprocess.run([self.node, self.bin, tool, *args],
                                      capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=self.timeout)
                out = (proc.stdout or "")
                if proc.returncode != 0 and not out.strip():
                    raise RuntimeError((proc.stderr or "cli 失败")[:200])
                return out
            except FileNotFoundError as e:
                # 宿主 CLI 内部启动浏览器编排的启动窗口瞬态：重试一次
                last = e
                time.sleep(1.5)
        raise last


def _discover_chrome_devtools_bin(node):
    """发现 chrome-devtools.js 全局 bin（npm root -g 动态解析，不硬编码路径）。"""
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


def _parse_selected_page_id(text):
    """从 new_page/list_pages 输出解析被选中页面的 id（形如 `2: ... [selected]`）。"""
    for ln in (text or "").splitlines():
        mm = re.match(r"^\s*(\d+):\s+.*\[selected\]", ln)
        if mm:
            return int(mm.group(1))
    return None


def _list_page_ids(cli):
    """list_pages 并返回全部页面 id（用于 new_page 后识别新开页）。"""
    try:
        text = cli.call("list_pages")
    except Exception:
        return []
    ids = []
    for ln in (text or "").splitlines():
        mm = re.match(r"^\s*(\d+):\s+", ln)
        if mm:
            ids.append(int(mm.group(1)))
    return ids


# 页面上下文取证求值体：渲染 DOM 统计 + 原始响应特征（CSR 判定）+ 渲染 HTML 片段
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


def build_targets(sources, detect_rows=None):
    """从 sources（+ 可选 detect 结果）构造取证目标：非 PASS 源的首个分类入口。"""
    skip = set()
    if detect_rows:
        for r in detect_rows:
            if r.get("bucket") == "PASS" or r.get("status") == "PASS":
                skip.add(r.get("url"))
    targets = []
    for s in sources:
        url = s.get("bookSourceUrl")
        if not url or url in skip:
            continue
        kinds, fmt = parse_kinds(s)
        base = s.get("bookSourceUrl")
        cands = [(k.get("title", ""), resolve_url(k.get("url"), base))
                 for k in kinds if resolve_url(k.get("url"), base)]
        pick = next(((t, u) for t, u in cands
                     if any(w in (t + u).lower()
                            for w in ("books", "sort", "kind", "list", "category"))), None)
        if pick is None and cands:
            pick = cands[min(1, len(cands) - 1)]
        if pick:
            targets.append({"name": s.get("bookSourceName", ""), "url": url,
                            "kind_title": pick[0], "kind_url": pick[1], "fmt": fmt})
    return targets


def _extract_cli_json(text):
    """从宿主 CLI 输出提取 evaluate_script 返回的 JSON（```json 围栏或裸 JSON）。"""
    text = text or ""
    m = re.search(r"```json\s*(\{.*\})\s*```", text, re.S)
    if m:
        return m.group(1)
    i, j = text.find("{"), text.rfind("}")
    if 0 <= i < j:
        return text[i:j + 1]
    return None


def drive(cli, targets, out_dir, html_limit=90000):
    """逐源取证：导航 → 页面上下文求值 → 产物落盘；单源失败记录后继续。"""
    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    for t in targets:
        slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "_", t["name"])[:24] or "source"
        rec = {"name": t["name"], "url": t["url"], "kind_title": t.get("kind_title", ""),
               "kind_url": t.get("kind_url", ""), "fmt": t.get("fmt", ""), "error": ""}
        page_id = None
        try:
            # 宿主 CLI 契约（实测确认）：new_page/evaluate_script/close_page/select_page
            # 的主参数均为**位置参数**（--url/--function/--page-id 是 MCP 工具 schema 的
            # 属性名，不是 CLI 旗标）；evaluate_script 返回以 ```json 围栏内联输出，
            # 不走 --filePath（受 daemon 工作区根约束，跨目录落盘必然 FileNotFoundError）。
            # 页面锚定（实测确认）：daemon 的 selected 页在多次 cli 调用间会滞后一拍
            # （evaluate 落到上一次 new_page 的页），故 new_page 后必须 list_pages
            # 解析新页 id 并显式 select_page 锚定，再求值。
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
            # CSR 判定：原始响应无锚点/极短，而渲染 DOM 链接多
            raw = (rec.get("probe") or {}).get("raw") or {}
            dom_links = (rec.get("probe") or {}).get("linkCount") or 0
            if isinstance(raw, dict) and raw.get("anchors") is not None:
                if raw["anchors"] <= 2 and dom_links >= 10:
                    rec["render_kind"] = "csr"
                elif dom_links <= 2:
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
        manifest.append({"slug": slug, "name": t["name"], "url": t["url"],
                         "render_kind": rec.get("render_kind", ""),
                         "error": rec.get("error", "")})
        note("[%s] %s render=%s links=%s err=%s" % (
            slug, t["name"][:12], rec.get("render_kind", ""),
            (rec.get("probe") or {}).get("linkCount", "-"), rec["error"][:40]))
    dump_json({"generated_by": "browser_probe.py", "targets": len(targets),
               "items": manifest}, os.path.join(out_dir, "manifest.json"))
    note("MANIFEST:", len(manifest), "项 | SAVED:", os.path.join(out_dir, "manifest.json"))
    return manifest


# ---------- 消费：取证产物 → 候选规则（与 probe_dom 候选同构） ----------

def consume(out_dir, html_limit=90000):
    """读取证产物逐源派生候选 + 预验；输出 candidates_from_browser.json。"""
    rows = []
    for fn in sorted(os.listdir(out_dir)):
        if not fn.endswith(".json") or fn in ("manifest.json", "_tmp_eval.json"):
            continue
        rec = load_json(os.path.join(out_dir, fn))
        if not isinstance(rec, dict) or "probe" not in rec:
            continue
        probe = rec.get("probe") or {}
        html = str(probe.get("html") or "")
        raw = probe.get("raw") or {}
        out_rec = {"name": rec.get("name"), "url": rec.get("url"),
                   "kind_url": rec.get("kind_url", ""), "kind_title": rec.get("kind_title", ""),
                   "source": "browser", "render_kind": rec.get("render_kind", ""),
                   "candidates": [], "preflight": [], "preflight_keep": 0,
                   "body": {"body_type": "HTML", "html_len": len(html),
                            "raw_len": raw.get("len", 0), "raw_anchors": raw.get("anchors", 0)}}
        if html:
            cands = derive_candidates(html)
            if cands:
                results = sim_preflight(html, cands)
                out_rec["preflight"] = [d for _, d in results]
                out_rec["candidates"] = [c for c, d in results
                                         if d.get("keep") is not False][:MAX_CANDIDATES]
                out_rec["preflight_keep"] = sum(1 for _, d in results if d.get("keep") is True)
        rows.append(out_rec)
        note("[consume] %s | cands=%d keep=%d kind=%s" % (
            rec.get("name", "")[:12], len(out_rec["candidates"]),
            out_rec["preflight_keep"], out_rec["render_kind"]))
    out_path = os.path.join(out_dir, "candidates_from_browser.json")
    dump_json(rows, out_path)
    note("CONSUME_DONE:", len(rows), "源 | SAVED:", out_path)
    return rows


# ---------- 入口 ----------

def main():
    p = argparse.ArgumentParser(
        description="浏览器取证通道（探测 → 编排 → 消费；能力不成立时优雅降级）")
    p.add_argument("--mode", choices=["detect", "drive", "consume"], default="detect")
    p.add_argument("--sources", help="sources.json（drive 模式自动构造取证目标）")
    p.add_argument("--detect", dest="detect_file", help="detect_result.json（排除已 PASS 源）")
    p.add_argument("--targets", help="取证目标 JSON（[{'name','kind_url',...}]；与 --sources 二选一）")
    p.add_argument("--out", default="browser_probe", help="取证产物目录")
    p.add_argument("--timeout", type=int, default=60, help="单次 CLI 调用超时秒")
    args = p.parse_args()

    caps = detect_capabilities()
    if not caps["available"]:
        note("BROWSER_PROBE_UNAVAILABLE: " + "；".join(caps["reasons"]))
        note("已按契约优雅降级：不调用宿主浏览器技能与有头浏览器。")
        return
    note("BROWSER_PROBE_READY: skill=%s port=%d" % (caps["skill_dir"], caps["port"]))
    if args.mode == "detect":
        return

    cli = BrowserCli(caps["cli_run"], caps["node"], timeout=args.timeout)
    cli.ensure_daemon(caps["port"])  # daemon 模式：selected 页跨调用持久（页锚定生效）
    if args.mode == "drive":
        if args.targets:
            targets = load_json(args.targets)
        else:
            sources = load_json(args.sources) if args.sources else []
            detect_rows = load_json(args.detect_file) if args.detect_file else []
            targets = build_targets(sources, detect_rows)
        if not targets:
            note("NO_TARGETS: 无取证目标")
            return
        note("TARGETS:", len(targets))
        drive(cli, targets, args.out)
        return

    if args.mode == "consume":
        consume(args.out)


if __name__ == "__main__":
    main()
