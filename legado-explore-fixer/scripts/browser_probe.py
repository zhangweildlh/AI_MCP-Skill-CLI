# -*- coding: utf-8 -*-
"""浏览器取证通道：以外部技能编排方式驱动有头浏览器做第三观测点取证。

设计契约（与宿主浏览器技能 chrome-devtools 保持完全独立）：
- 探测（--detect，首次调用前必须执行一次）：本 Agent 环境是否装有 chrome-devtools
  技能（约定位置 ~/.workbuddy/skills/chrome-devtools，可用环境变量
  CHROME_DEVTOOLS_SKILL_DIR 覆盖，不硬编码）、其 CLI 编排入口是否就绪、
  本地是否有可连接的有头浏览器（调试端口响应，排除 WorkBuddy 自身 Electron
  实例；端口探不到时以全局 CLI bin + start.cjs 实测裁决）。任一不成立 → 打印
  BROWSER_PROBE_UNAVAILABLE 并以退出码 0 结束（优雅降级，不报错、不阻塞）。
- 编排（--drive）：条件成立时经 chrome-devtools 技能的 CLI 编排入口
  （localization/cli_run.cjs，子进程调用）逐源驱动有头浏览器：导航分类页、
  页面上下文求值（渲染 DOM 统计 + 原始响应特征），产物落盘为
  <out>/<slug>.json 与 manifest.json；slug 含书源主键短哈希防同名覆盖；
  --limit 控量。只产取证产物，不产结论。命中 WAF/登录/鉴权/错误页的源一律跳过，
  不绕过访问控制。
- 消费（--consume）：纯本地执行（不探测、不启动常驻服务与浏览器）；读取证产物 →
  derive_candidates + rule_sim 预验 → 输出与 probe_dom 候选同构的
  candidates_from_browser.json，可经 merge_browser_candidates.py 并入 refine 链路。

本脚本不 import、不复制宿主浏览器技能的任何代码；对其的全部依赖只有四个
「指针」：技能目录位置（约定 + 环境变量）、CLI 编排入口路径（目录内约定）、
调试端口状态文件 local-config.json（由宿主技能自身写入）、宿主 CLI 实测真值。
共享风险消解：真值探测不调用会自动 npm install -g 的 cli_run.cjs；daemon 端口
不回退硬编码 9223（改为确定性发现，无端口即 DAEMON_SKIP）。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from urllib.request import build_opener, ProxyHandler, Request

from common import (AUTH_MARKERS, WAF_MARKERS, load_json, dump_json, note,
                    parse_kinds, resolve_url, root_cause)
from probe_dom import (_json_payload, derive_candidates, derive_json_candidates,
                       MAX_CANDIDATES)
from rule_sim import preflight as sim_preflight

# 合规停手根因：命中即以「不绕过访问控制 / 限流即止」红线排除，不送浏览器探测
BLOCKED_ROOT_CAUSES = ("WAF_BLOCK", "LOGIN_REQUIRED", "PAYWALL", "AUTH_REQUIRED",
                       "ERROR_PAGE", "RATE_LIMITED")
BROWSER_MAX_CANDIDATES = 3
# 强拦截/鉴权挑战标记：只认整页挑战，不收录「会员专享」「验证码登录」等正常页面角标
STRONG_BLOCK_MARKERS = ("verify yourself", "just a moment", "cf-browser-verification",
                        "cf 盾", "cf盾", "5 秒盾", "goedge_waf", "人机验证",
                        "滑动验证", "请完成验证码", "login_required")
# 降级哨兵：区分「取证成功但无候选」与「浏览器不可用导致未取证」，避免流水线静默通过
DRIVE_COMPLETE_FLAG = "_drive_complete"
DRIVE_UNAVAILABLE_FLAG = "_drive_unavailable"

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
    """有头浏览器调试端口：优先宿主技能 local-config.json，扫描 9223-9240 后 9222 兜底。

    宿主 Electron 实例（常占 9222，/json 同样响应）按版本体特征跳过，避免误连。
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

    刻意不调用 localization/cli_run.cjs（全局包缺失时会自动 npm install -g，属未经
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
    """返回 {"available": bool, "reasons": [...], "skill_dir", "cli_run", "node", "port"}。

    浏览器可用性探测以「全局 CLI bin + start.cjs 实测端口」为准：urllib 端口
    探测偶发误判（DevTools /json 瞬时无响应而编排实测 reuse 成功），端口探不到
    时降级为零安装副作用的真值探测（_cli_truth_probe）。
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
    if not port and skill_dir and cli_run and node and _cli_truth_probe(skill_dir, node):
        note("端口探测未命中，宿主 start.cjs 实测浏览器可用（零安装副作用真值裁决）")
        port = -1  # 可用但端口由宿主编排自管
    if not port:
        reasons.append("无可连接的有头浏览器调试端口（9222-9240 无真实浏览器响应，宿主编排实测亦不可用）")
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

    def ensure_daemon(self, port_hint=0, skill_dir=""):
        """建立常驻 daemon（一次）；成功切 daemon 模式，失败保持 cli_run 降级模式。

        真值为 -1（宿主自管端口）或 0 时不回退硬编码 9223，重新做确定性端口发现；
        仍无真实浏览器端口则跳过 daemon，避免误连 WorkBuddy 自身 Electron。
        """
        if self.mode == "daemon" or not self._binp:
            return self.mode == "daemon"
        port = port_hint if port_hint and port_hint > 0 else (
            _detect_debug_port(skill_dir) if skill_dir else 0)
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
        """调用宿主 CLI 工具；编排启动窗口的瞬态失败（如 FileNotFoundError）重试一次。"""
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
_PROBE_JS_TEMPLATE = r"""async () => {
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
          raw, html: document.body.outerHTML.slice(0, __HTML_LIMIT__)};
}"""


def probe_js(html_limit=90000):
    """按调用方上限生成求值体，避免 html_limit 成为死参数。"""
    limit = max(1, int(html_limit or 90000))
    return _PROBE_JS_TEMPLATE.replace("__HTML_LIMIT__", str(limit))


_PROBE_JS = probe_js()


def is_blocked_row(row):
    """合规门：detect/验证记录是否命中 WAF、登录/鉴权、付费墙或错误页，命中即停手不探测。"""
    if not isinstance(row, dict):
        return False
    rc = str(row.get("root_cause") or row.get("reason") or "")
    if rc in BLOCKED_ROOT_CAUSES:
        return True
    txt = " ".join(str(row.get(k) or "") for k in ("reason", "reasons", "error", "detail"))
    if root_cause(txt[:4000]) in ("WAF_BLOCK", "LOGIN_REQUIRED", "ERROR_PAGE"):
        return True
    low = txt.lower()
    return any(m.lower() in low for m in WAF_MARKERS + AUTH_MARKERS)


def content_is_blocked(text, link_count=None):
    """渲染/原始响应二次合规门：仅整页挑战强标记，或弱标记叠加空壳页才判拦截。

    单独出现「会员专享」「VIP专享」「验证码登录」等角标不判拦截，避免误杀
    正常分类页；CF 盾 / Just a moment / login_required 等强挑战标记一律停手。
    """
    low = str(text or "")[:4000].lower()
    if any(m.lower() in low for m in STRONG_BLOCK_MARKERS):
        return True
    if link_count is not None and link_count <= 2:
        return any(m.lower() in low for m in WAF_MARKERS + AUTH_MARKERS)
    return False


def build_targets(sources, detect_rows=None):
    """从 sources（+ 可选 detect 结果）构造取证目标：非 PASS 且未命中访问控制的首个分类入口。"""
    skip, blocked = set(), set()
    if detect_rows:
        for r in detect_rows:
            if not isinstance(r, dict):
                continue
            if r.get("bucket") == "PASS" or r.get("status") == "PASS":
                skip.add(r.get("url"))
            elif is_blocked_row(r):
                blocked.add(r.get("url"))
    targets = []
    for s in sources:
        url = s.get("bookSourceUrl")
        if not url or url in skip or url in blocked:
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


def _slug_of(name, url):
    """取证产物文件名：名称短前缀 + 书源主键短哈希，避免同名书源文件互相覆盖。"""
    base = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "_", str(name or ""))[:20] or "source"
    digest = hashlib.sha1(str(url or name or "").encode("utf-8")).hexdigest()[:8]
    return "%s_%s" % (base, digest)


def drive(cli, targets, out_dir, html_limit=90000):
    """逐源取证：导航 → 页面上下文求值 → 产物落盘；单源失败记录后继续。"""
    os.makedirs(out_dir, exist_ok=True)
    unavail = os.path.join(out_dir, DRIVE_UNAVAILABLE_FLAG)
    if os.path.isfile(unavail):
        try:
            os.remove(unavail)
        except OSError:
            pass
    manifest = []
    note("DRIVE_TARGETS:", len(targets))
    for t in targets:
        slug = _slug_of(t["name"], t["url"])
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
            body = cli.call("evaluate_script", probe_js(html_limit))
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
            probe_txt = str((rec.get("probe") or {}).get("html") or "") + \
                str((raw.get("sample") if isinstance(raw, dict) else "") or "")
            if rec.get("render_kind") == "blocked_or_empty" or content_is_blocked(
                    probe_txt, (rec.get("probe") or {}).get("linkCount")):
                rec["compliance_blocked"] = True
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
    with open(os.path.join(out_dir, DRIVE_COMPLETE_FLAG), "w", encoding="utf-8") as f:
        f.write("targets=%d\n" % len(manifest))
    note("MANIFEST:", len(manifest), "项 | SAVED:", os.path.join(out_dir, "manifest.json"))
    return manifest


# ---------- 消费：取证产物 → 候选规则（与 probe_dom 候选同构） ----------

def consume(out_dir, html_limit=90000):
    """读取证产物逐源派生候选 + 预验；输出 candidates_from_browser.json。"""
    if not os.path.isdir(out_dir):
        note("CONSUME_DIR_MISSING:", out_dir, "| 输出空证据")
        dump_json([], os.path.join(out_dir, "candidates_from_browser.json"))
        return []
    if os.path.isfile(os.path.join(out_dir, DRIVE_UNAVAILABLE_FLAG)):
        note("BROWSER_DRIVE_DEGRADED_WARNING: 浏览器取证已降级，本轮未采集新证据")
    limit = max(1, int(html_limit or 90000))
    rows = []
    for fn in sorted(os.listdir(out_dir)):
        if not fn.endswith(".json") or fn in ("manifest.json", "_tmp_eval.json"):
            continue
        rec = load_json(os.path.join(out_dir, fn))
        if not isinstance(rec, dict) or "probe" not in rec:
            continue
        probe = rec.get("probe") or {}
        html = str(probe.get("html") or "")[:limit]
        raw = probe.get("raw") or {}
        out_rec = {"name": rec.get("name"), "url": rec.get("url"),
                   "kind_url": rec.get("kind_url", ""), "kind_title": rec.get("kind_title", ""),
                   "source": "browser", "render_kind": rec.get("render_kind", ""),
                   "candidates": [], "preflight": [], "preflight_keep": 0,
                   "compliance_blocked": bool(rec.get("compliance_blocked")),
                   "body": {"body_type": "HTML", "html_len": len(html),
                            "raw_len": raw.get("len", 0), "raw_anchors": raw.get("anchors", 0)}}
        # 合规门二次裁决：命中访问控制/空壳的取证一律不派生候选
        if html and not out_rec["compliance_blocked"] and rec.get("render_kind") != "blocked_or_empty" \
                and not content_is_blocked(html + str(raw.get("sample") or ""),
                                           probe.get("linkCount")):
            sample = str(raw.get("sample") or "")
            # 原始响应 JSON/JSONP 优先派生 @json: 候选，空则退回渲染 DOM 结构候选
            json_cands = derive_json_candidates(sample) if sample else []
            cands = (json_cands or derive_candidates(html))[:MAX_CANDIDATES]
            if cands:
                if json_cands:
                    # JSON/JSONP 需剥壳并传 js 载荷预验；解析失败保守标未判定，不误杀
                    body = _json_payload(sample)
                    js_obj = None
                    if body:
                        try:
                            js_obj = json.loads(body)
                        except Exception:
                            js_obj = None
                    results = (sim_preflight("", cands, js=js_obj) if js_obj is not None
                               else [(c, {"keep": None, "reason": "jsonp_unparsed"}) for c in cands])
                else:
                    results = sim_preflight(html, cands)
                out_rec["preflight"] = [d for _, d in results]
                out_rec["candidates"] = [c for c, d in results
                                         if d.get("keep") is not False][:BROWSER_MAX_CANDIDATES]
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
    p.add_argument("--limit", type=int, default=0, help="最多取证源数（0=不限；借鉴批量控量）")
    args = p.parse_args()

    # 纯本地消费不探测、不启动常驻服务与浏览器（生命周期最小化）
    if args.mode == "consume":
        consume(args.out)
        return

    caps = detect_capabilities()
    if not caps["available"]:
        note("BROWSER_PROBE_UNAVAILABLE: " + "；".join(caps["reasons"]))
        note("已按契约优雅降级：不调用宿主浏览器技能与有头浏览器。")
        if args.mode == "drive":
            os.makedirs(args.out, exist_ok=True)
            with open(os.path.join(args.out, DRIVE_UNAVAILABLE_FLAG), "w", encoding="utf-8") as f:
                f.write("；".join(caps["reasons"]) + "\n")
        return
    note("BROWSER_PROBE_READY: skill=%s port=%d" % (caps["skill_dir"], caps["port"]))
    if args.mode == "detect":
        return

    cli = BrowserCli(caps["cli_run"], caps["node"], timeout=args.timeout)
    cli.ensure_daemon(caps["port"], caps["skill_dir"])  # daemon 模式：selected 页跨调用持久
    if args.mode == "drive":
        if args.targets:
            targets = load_json(args.targets)
        else:
            sources = load_json(args.sources) if args.sources else []
            if args.detect_file and os.path.isfile(args.detect_file):
                detect_rows = load_json(args.detect_file)
            else:
                if args.detect_file:
                    note("DETECT_FILE_MISSING:", args.detect_file, "| 忽略该排除表")
                detect_rows = []
            targets = build_targets(sources, detect_rows)
        if args.limit > 0:
            targets = targets[:args.limit]
            note("LIMIT:", args.limit)
        if not targets:
            note("NO_TARGETS: 无取证目标")
            return
        note("TARGETS:", len(targets))
        drive(cli, targets, args.out)


if __name__ == "__main__":
    main()
