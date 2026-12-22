#!/usr/bin/env bash
#
# guard.sh — code-review-combo 仓库一致性守卫（离线，无需 ocr / LLM Key）
# ==========================================================================
# 融合自上游 zhu1090093659/spec_driven_develop/scripts/validate.sh
#   （MIT License，Copyright (c) 2026 spec-driven-develop contributors，
#    blob ca48847ebcbceac3ddf9826572d7288000f817b3）
# 适配 code-review-combo 扁平布局，实现 4 项检查：
#   (a) 引用存在性  — .md 中 `./...` / 已知根相对路径须可解析（多基准：仓库根 + 引用文件目录向上级 + 各子技能根）
#   (c) 版本一致性  — SKILL.md frontmatter version 须与 README 引用版本一致
#   (d) JSON 合法性 — 仓库内全部 .json（排除 gitignored providers.json）须可解析
#   (e) Schema 一致性 — merge_reports 真实输出字段 须与 SKILL.md Schema 双向一致（2026-10-13 新增）
#   (f) py_compile  — 仓库内 .py（review-spd/scripts/review-context.py）语法编译（可选：无 python 则跳过）
#   (g) 本地质量镜 — SA-1~9 / TR-1~6 编号连续 + ⊘ 形态标记（v1.2.0 新增）
# 退出码：0 = 全部检查通过；非 0 = 任一检查失败。
# 依赖：bash + node（(a)(c)(d)(e)）；python/uv（(f)，缺失则跳过而非失败）。
# ==========================================================================

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOTW="$(cd "$ROOT" && pwd -W 2>/dev/null || echo "$ROOT")"   # Windows 原生路径（供 python 使用）
cd "$ROOT"

FAILURES=0

run_check() {
  local id="$1"; shift
  local desc="$1"; shift
  if "$@"; then
    echo "[PASS] ($id) $desc"
  else
    echo "[FAIL] ($id) $desc"
    FAILURES=$((FAILURES + 1))
  fi
}

# ---------------------------------------------------------------------------
# (a) + (c) + (d) 统一由 node 完成（引用存在性 / 版本一致性 / JSON 合法性）
# ---------------------------------------------------------------------------
run_check a_c_d "reference-existence + version-parity + json-validity" node -e '
const fs = require("fs");
const path = require("path");

const ROOT = process.cwd();
let fails = 0;

// ---- 收集仓库内文件（排除 .git / node_modules） ----
function walk(dir, pred, out) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === ".git" || e.name === "node_modules") continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) { walk(p, pred, out); }
    else if (pred(e.name)) { out.push(p); }
  }
}
const mdFiles = [], jsonFiles = [];
walk(ROOT, (n) => n.endsWith(".md"), mdFiles);
walk(ROOT, (n) => n.endsWith(".json"), jsonFiles);
const jsonChecked = jsonFiles.filter((f) => !f.endsWith(path.sep + "providers.json"));

// ---- (a) 引用存在性（多基准解析，对齐上游 validate.sh 的 rel_bases） ----
const SKIP = new Set(["<", ">", "{", "}", "*"]);
const KNOWN = ["local/", "scripts/", "review-spd/", "open-code-review-delegate/", "config/", "tests/"];
const SKILL_ROOTS = ["review-spd", "open-code-review-delegate"].map((s) => path.join(ROOT, s));
const bt = /`([^`\n]+)`/g;
const missing = [];
for (const f of mdFiles) {
  let text;
  try { text = fs.readFileSync(f, "utf8"); } catch { continue; }
  const refDir = path.dirname(f);
  let m;
  while ((m = bt.exec(text))) {
    const c = m[1].trim();
    if (!c) continue;
    if ([...c].some((ch) => SKIP.has(ch))) continue;
    if (/\s/.test(c)) continue;
    if (c.startsWith("http")) continue;
    if (c.startsWith("../")) continue;            // 运行时相对路径，跳过
    if (c.startsWith("plugins/")) continue;       // 上游仓库路径（非 combo 内部），跳过
    if (c.startsWith("zhu1090093659/")) continue; // 上游仓库全路径（非 combo 内部），跳过
    let rel = null;
    if (c.startsWith("./")) rel = c.slice(2);
    else if (KNOWN.some((r) => c.startsWith(r))) rel = c;
    if (rel === null) continue;
    if (rel.includes("providers.json")) continue; // gitignored 真实配置，跳过
    // 多基准：仓库根 -> 引用文件目录向上级 -> 各子技能根
    const bases = [ROOT];
    let d = refDir;
    while (true) { bases.push(d); if (d === ROOT) break; d = path.dirname(d); }
    for (const sr of SKILL_ROOTS) bases.push(sr);
    const ok = bases.some((b) => fs.existsSync(path.join(b, rel)));
    if (!ok) missing.push(rel + "  (in " + path.relative(ROOT, f) + ")");
  }
}
if (missing.length) {
  for (const x of missing) console.log("  (a) broken reference: " + x);
  fails++;
} else {
  console.log("  (a) reference-existence: OK (" + mdFiles.length + " .md scanned)");
}

// ---- (c) 版本一致性：SKILL.md frontmatter version 须被 README 引用 ----
const skill = fs.readFileSync(path.join(ROOT, "SKILL.md"), "utf8");
const fm = skill.match(/^---\s*\n(.*?)\n---/s);
const block = fm ? fm[1] : "";
const vm = block.match(/^\s*version:\s*"?([^"\n]+)"?\s*$/m);
if (!vm) { console.log("  (c) SKILL.md frontmatter 缺少 version"); fails++; }
else {
  const ver = vm[1].trim();
  const readme = fs.readFileSync(path.join(ROOT, "README.md"), "utf8");
  if (readme.includes(ver) || readme.includes("v" + ver)) {
    console.log("  (c) version-parity: SKILL.md version=" + ver + " 被 README 引用 OK");
  } else {
    console.log("  (c) version-parity: README 未引用版本 " + ver);
    fails++;
  }
}

// ---- (d) JSON 合法性 ----
let bad = 0;
for (const f of jsonChecked) {
  try { JSON.parse(fs.readFileSync(f, "utf8")); }
  catch (e) { console.log("  (d) invalid JSON: " + path.relative(ROOT, f) + " -> " + e.message); bad++; }
}
if (bad === 0) console.log("  (d) json-validity: OK (" + jsonChecked.length + " .json)");
else fails += bad;

process.exit(fails === 0 ? 0 : 1);
'

# ---------------------------------------------------------------------------
# (e) Schema 一致性：merge_reports 真实输出 须与 SKILL.md Schema 双向一致（2026-10-13 新增）
# 背景（自审 finding #1）：SKILL.md 曾声明summary 顶层存在扁平 critical/high/medium/low 别名，
#     但实现从未回填、Schema 代码块也未列——三项证据全依赖人工实跑才暴露，(a)(c)(d) 均不覆盖
#     「字段级不一致」。本项据此补齐该盲区。
# 判据：实跑 merge_reports 读真实产出的键（实现产出集）↔ SKILL.md Schema 块声明的键（文档声明集），
#     要求**双向相等**——实现有而文档无 = 文档漏写；文档有而实现无 = 文档声称存在但实际不存在。
#     另校验 verified_by/cross_check/category/severity 的枚举取值一致。
# 依赖：node + bash；缺 node / merge_reports / fixtures 时判 SKIP（不因环境缺失而失败）。
# 比对逻辑独立成 tests/schema_parity.js：内联会让 JS 反引号与 bash -c '...' 嵌套冲突。
# ---------------------------------------------------------------------------
SCHEMA_JS="$SCRIPT_DIR/schema_parity.js"
run_check e "schema-parity (merge_reports 输出 ⊆ SKILL.md Schema 声明，双向)" bash -c '
set -uo pipefail
G_ROOT="'"$ROOT"'"
MERGE="$G_ROOT/scripts/merge_reports"
SCHEMA_JS="'"$SCHEMA_JS"'"
FIXTURE="$G_ROOT/tests/fixtures"

command -v node >/dev/null 2>&1 || { echo "  (e) SKIP - 未找到 node"; exit 0; }
[ -f "$MERGE" ] || { echo "  (e) SKIP - 未找到 scripts/merge_reports"; exit 0; }
[ -f "$SCHEMA_JS" ] || { echo "  (e) SKIP - 未找到 tests/schema_parity.js"; exit 0; }

IN=""
for f in ocr_report.json delegate_report.json reviewspd_report.md; do
  [ -f "$FIXTURE/$f" ] && IN="$IN $FIXTURE/$f"
done
[ -n "$IN" ] || { echo "  (e) SKIP - tests/fixtures 无可用输入样本"; exit 0; }

OUT_DIR="$(mktemp -d 2>/dev/null)" || { echo "  (e) SKIP - mktemp 失败"; exit 0; }
trap '"'"'rm -rf "$OUT_DIR"'"'"' EXIT

# 用 Windows 原生路径（merge_reports 内部以 pwd -W 取路径，POSIX 路径会落错位置）
OUT_DIR_W="$(cd "$OUT_DIR" && pwd -W 2>/dev/null || echo "$OUT_DIR")"
if ! ( cd "$G_ROOT" && bash "$MERGE" $IN "$OUT_DIR/probe.json" ) >/dev/null 2>&1; then
  echo "  (e) merge_reports 实跑失败，无法校验 Schema 一致性"; exit 1
fi
[ -s "$OUT_DIR/probe.json" ] || { echo "  (e) merge_reports 未产出 JSON"; exit 1; }

SKILL_W="$(cd "$G_ROOT" && pwd -W)/SKILL.md"
node "$SCHEMA_JS" "$SKILL_W" "$OUT_DIR_W/probe.json"
'

# ---------------------------------------------------------------------------
# (f) py_compile（可选；用 Windows 原生路径避免 python 不识 POSIX 路径）
# ---------------------------------------------------------------------------
PYBIN=""
if command -v uv >/dev/null 2>&1; then PYBIN="uv run python";
elif command -v python3 >/dev/null 2>&1; then PYBIN="python3";
elif command -v python >/dev/null 2>&1; then PYBIN="python"; fi

if [ -z "$PYBIN" ]; then
  echo "[SKIP] (f) py_compile — 未找到 python/uv，跳过（非失败）"
else
  py_files=$(find "$ROOTW" -name "*.py" -not -path "*/.git/*" -not -path "*/node_modules/*" 2>/dev/null)
  if [ -z "$py_files" ]; then
    echo "[PASS] (f) py_compile — 无可编译 .py"
  else
    if $PYBIN -m py_compile $py_files 2>/tmp/guard_py.err; then
      # py_compile 会在各 .py 同级写入 __pycache__/*.pyc。这是校验的临时副产物，须即时清理：
      # 不清理会随技能副本一起进入交付目录（实测部署态残留 2 个 .pyc），污染部署产物。
      find "$ROOTW" -type d -name "__pycache__" -not -path "*/.git/*" -exec rm -rf {} + 2>/dev/null || true
      echo "[PASS] (f) py_compile — $(echo "$py_files" | wc -l | tr -d ' ') .py OK"
    else
      echo "[FAIL] (f) py_compile — 见 /tmp/guard_py.err"
      cat /tmp/guard_py.err >&2
      FAILURES=$((FAILURES + 1))
    fi
  fi
fi

# ---------------------------------------------------------------------------
# (g) 本地质量镜存在性 + 维度编号连续 + ⊘ 形态标记（v1.2.0 新增，离线）
# (a) 已通用覆盖 ./local/*.md 引用存在性；本项补充「文件非空 + 维度编号连续 +
#     ⊘ 标记在位」的轻量契约，防止质量镜文件被清空或维度断裂而 (a) 仍绿。
# ---------------------------------------------------------------------------
run_check g "local-quality-mirrors (SA-1~9 / TR-1~6 连续 + ⊘ 标记)" node -e '
const fs = require("fs");
const path = require("path");
const ROOT = process.cwd();
let fails = 0;
function check(name, cond) {
  if (cond) console.log("  (g) PASS " + name);
  else { console.log("  (g) FAIL " + name); fails++; }
}
const mirrors = [
  { rel: "local/skill-audit-dimensions.md", prefix: "SA", count: 9, morph: "单文件型 ⊘" },
  { rel: "local/text-rules-audit.md", prefix: "TR", count: 6, morph: "⊘" },
];
for (const m of mirrors) {
  const p = path.join(ROOT, m.rel);
  let text = "";
  try { text = fs.readFileSync(p, "utf8"); }
  catch { check(m.rel + " 存在且非空", false); continue; }
  check(m.rel + " 存在且非空", text.trim().length > 0);
  const nums = [];
  const re = new RegExp(m.prefix + "-(\\d+)", "g");
  let mm;
  while ((mm = re.exec(text))) nums.push(Number(mm[1]));
  const unique = [...new Set(nums)].sort((a, b) => a - b);
  const expected = Array.from({ length: m.count }, (_, i) => i + 1);
  check(m.rel + " " + m.prefix + "-1~" + m.count + " 编号连续",
    JSON.stringify(unique) === JSON.stringify(expected));
  check(m.rel + " 含 ⊘ 形态标记", text.includes(m.morph));
}
process.exit(fails === 0 ? 0 : 1);
'

# ---------------------------------------------------------------------------
# (h) ocr-safe TMP 归一化（2026-12-22 新增，离线；同日二次修复扩展形态）
#     根因：WorkBuddy 注入的 TMP/TEMP 是「会话临时根」的深层子目录，形态随 shell 变：
#       Bash=POSIX /tmp；PowerShell=Windows 路径含 client-tmp 段。
#     ocr Go 二进制 captureWorkspace 不认两类路径 → "capture workspace: path not found"
#     / "The system cannot find the path specified."。ocr-safe 须把两类注入形态都转为
#     Windows 标准临时目录，且对标准临时目录/用户自定义/相对路径原样保留。
#     用 --print-env 内部模式验证，不 exec ocr、不依赖 LLM。
# ---------------------------------------------------------------------------
run_check h "ocr-safe tmp-normalization (POSIX+Windows→Windows / 原样保留 / 覆盖)" bash -c '
set -uo pipefail
G_ROOT="'"$ROOT"'"
SAFE="$G_ROOT/scripts/ocr-safe"
[ -f "$SAFE" ] || { echo "  (h) 缺少 scripts/ocr-safe"; exit 1; }
[ -x "$SAFE" ] || chmod +x "$SAFE" 2>/dev/null || true

fail=0
# 取 --print-env 输出的 TMP 值
get_tmp() { TMP="$1" TEMP="$1" bash "$SAFE" --print-env 2>/dev/null | sed -n "1s/^TMP=//p"; }
# 判定是否为 Windows 盘符路径
is_win_path() { case "$1" in [A-Za-z]:/*|[A-Za-z]:\\*) return 0;; *) return 1;; esac; }

# 1) POSIX 绝对路径须转为 Windows 盘符路径（Bash 注入形态）
v1="$(get_tmp /tmp)"
is_win_path "$v1" || { echo "  (h) FAIL POSIX /tmp 未转为 Windows 路径: [$v1]"; fail=1; }
# 2) Windows 深层 client-tmp 正斜杠（PowerShell 注入形态的一种）须转为标准临时目录
v2="$(get_tmp "C:/Users/tester/AppData/Roaming/WorkDaddy/client-tmp/sess")"
is_win_path "$v2" || { echo "  (h) FAIL Windows client-tmp 未归一化: [$v2]"; fail=1; }
case "$v2" in *client-tmp*) echo "  (h) FAIL Windows client-tmp 归一化后仍含 client-tmp: [$v2]"; fail=1;; esac
# 3) Windows 深层 client-tmp 反斜杠（PowerShell 原生形态）须转为标准临时目录
v3="$(get_tmp "C:\\Users\\tester\\AppData\\Roaming\\WorkDaddy\\client-tmp\\sess")"
is_win_path "$v3" || { echo "  (h) FAIL Windows 反斜杠 client-tmp 未归一化: [$v3]"; fail=1; }
case "$v3" in *client-tmp*) echo "  (h) FAIL 反斜杠 client-tmp 归一化后仍含: [$v3]"; fail=1;; esac
# 4) 标准临时目录原样保留
v4="$(get_tmp "C:/Users/tester/AppData/Local/Temp")"
[ "$v4" = "C:/Users/tester/AppData/Local/Temp" ] || { echo "  (h) FAIL 标准临时目录被改写: [$v4]"; fail=1; }
# 5) 用户自定义 Windows 路径（非 client-tmp）原样保留（契约保真：不越界覆盖）
v5="$(get_tmp "D:/my_custom_tmp")"
[ "$v5" = "D:/my_custom_tmp" ] || { echo "  (h) FAIL 用户自定义路径被改写: [$v5]"; fail=1; }
# 6) 相对路径原样保留
v6="$(get_tmp reltmp)"
[ "$v6" = "reltmp" ] || { echo "  (h) FAIL 相对路径被改写: [$v6]"; fail=1; }
# 7) OCR_SAFE_TMP 覆盖生效
v7="$(TMP=/tmp OCR_SAFE_TMP="C:/Windows/Temp" bash "$SAFE" --print-env 2>/dev/null | sed -n "1s/^TMP=//p")"
[ "$v7" = "C:/Windows/Temp" ] || { echo "  (h) FAIL OCR_SAFE_TMP 覆盖未生效: [$v7]"; fail=1; }

[ "$fail" -eq 0 ] && echo "  (h) ocr-safe tmp-normalization: OK (7 用例)"
exit "$fail"
'

# ---------------------------------------------------------------------------
# (i) audit_quality_gate 确定性 advisory 校验（2026-12-22 新增，离线）
#     质量镜（local/review-quality-metrics.md）的确定性执行层：脚本须能
#     ①自检 3 组 fixture 全过（完整/缺字段/critical 无证据锚），
#     ②对 merge_reports 真实产物报 PASS，③对缺字段报告报 WARN（advisory 不阻断）。
#     用 --self-test 与内存 fixture 验证，不依赖 LLM / 外部报告。
# ---------------------------------------------------------------------------
run_check i "audit_quality_gate advisory (self-test 3/3 + WARN 判别力)" bash -c '
set -uo pipefail
G_ROOT="'"$ROOT"'"
GATE="$G_ROOT/scripts/audit_quality_gate"
[ -f "$GATE" ] || { echo "  (i) 缺少 scripts/audit_quality_gate"; exit 1; }
[ -x "$GATE" ] || chmod +x "$GATE" 2>/dev/null || true

fail=0
out="$(bash "$GATE" --self-test 2>&1)"
case "$out" in *"SELFTEST PASS 5/5"*) : ;; *) echo "  (i) FAIL 自检未过: $out"; fail=1;; esac
# Q4 判据须在自检中被覆盖（防「自检绿但 Q4 无测试」的假绿回归）
case "$out" in *"Q4 双口径冲突(倍差2)"*|*"Q4 双口径冲突"*) : ;; *) echo "  (i) FAIL 自检未覆盖 Q4: $out"; fail=1;; esac
# 反向测试：缺字段报告须命中 WARN（证明判据有判别力）；用 case 匹配避免 grep -q 在 pipefail 下的 SIGPIPE 假阴性
tmpf="$(mktemp 2>/dev/null)"
[ -n "$tmpf" ] || { echo "  (i) FAIL mktemp 失败"; exit 1; }
printf "%s" "{\"summary\":{\"total_findings\":1},\"findings\":[]}" > "$tmpf"
out2="$(bash "$GATE" "$tmpf" 2>&1)"
case "$out2" in *WARN*) : ;; *) echo "  (i) FAIL 缺字段报告未报 WARN: $out2"; fail=1;; esac
# advisory 纪律：退出码须恒 0（不阻断）
bash "$GATE" "$tmpf" >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] || { echo "  (i) FAIL advisory 退出码非 0: $rc"; fail=1; }
rm -f "$tmpf"

[ "$fail" -eq 0 ] && echo "  (i) audit_quality_gate advisory: OK (自检 5/5 含 Q4 + WARN 判别力 + 不阻断)"
exit "$fail"
'

echo
if [ "$FAILURES" -gt 0 ]; then
  echo "guard.sh: $FAILURES check(s) FAILED" >&2
  exit 1
fi
echo "guard.sh: all checks passed"
exit 0
