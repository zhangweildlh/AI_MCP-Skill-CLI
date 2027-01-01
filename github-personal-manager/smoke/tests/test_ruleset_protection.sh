#!/usr/bin/env bash
# =============================================================================
# 文件名: smoke/tests/test_ruleset_protection.sh
# 中文名: ruleset 分支保护精确判定专项测试（_sop_check_main_protection）
#
# 【背景】
#   旧实现对 ruleset 响应用「JSON 含 "name" 键 + 全文含 main 子串」粗判，两类缺陷：
#     ① name 含 maintenance/domain 等 "main" 子串、但 target 是其它分支的 ruleset
#       被误判为 main 受保护（误报，阻断合法直推）；
#     ② ref_name.include 用 "~DEFAULT" 占位默认分支（JSON 无字面 main）时漏判，
#       直推被远端拒绝（漏报）。
#   2027-01-01 加固：解析 ref_name.include（或旧式 conditions 对象等价结构），
#   仅当目标分支命中 MAIN_BRANCH（裸名 / refs/heads/<b> / ~DEFAULT / * 或 **）才判
#   受保护；「非 404 核验失败 fail-safe 保守视为受保护」语义保持不变。
#
# 【注入方式】
#   复用既有 fakebin 范式：GH_BIN 指向 fake gh，拦截 `api` 子命令——
#   对 branches/main/protection 返回 HTTP 404（确认无旧式保护），
#   对 rulesets 注入目标 JSON（rc=0）；夹具仓库 origin 用 github 形式 URL。
# =============================================================================

RS_MAIN_DEFAULT='[{"id":1,"name":"default-branch-protection","target":"branch","source_type":"repository","source":"upstreamorg/upstreamrepo","enforcement":"active","conditions":[{"ref_name":{"include":["~DEFAULT"],"exclude":[]}}],"rules":[{"type":"deletion"}]}]'
RS_OTHER_BRANCH='[{"id":2,"name":"docs-maintenance-ruleset","target":"branch","source_type":"repository","source":"upstreamorg/upstreamrepo","enforcement":"active","conditions":[{"ref_name":{"include":["refs/heads/develop"],"exclude":[]}}],"rules":[{"type":"deletion"}]}]'
RS_MAIN_EXPLICIT='[{"id":3,"name":"main-branch-protection","target":"branch","source_type":"repository","source":"upstreamorg/upstreamrepo","enforcement":"active","conditions":[{"ref_name":{"include":["refs/heads/main"],"exclude":[]}}],"rules":[{"type":"deletion"}]}]'

# 构造夹具仓库 + 注入 ruleset JSON 的 fake gh，返回 0/1/2 并把输出写入全局 _RS_OUT
_gpm_ruleset_run_case() {
  local json="$1"
  local rg="$GIT_BIN"; [ -z "$rg" ] && rg="$(command -v git || where.exe git 2>/dev/null | head -1)"
  local fb; fb="$(make_fixture)"
  cat > "$fb/gh" <<EOH
#!/usr/bin/env bash
if [ "\$1" = "api" ]; then
  case "\$2" in
    */branches/main/protection) echo "HTTP 404: Not Found" >&2; exit 1 ;;
    */rulesets) printf '%s\n' '$json'; exit 0 ;;
  esac
fi
exit 1
EOH
  chmod +x "$fb/gh"
  local d; d="$(make_fixture)"
  ( cd "$d" && "$rg" init -q -b "$MAIN_BRANCH" \
    && "$rg" config user.email smoke@example.com && "$rg" config user.name smoke \
    && "$rg" remote add origin "https://github.com/zhangweildlh/demo.git" \
    && echo a > a.txt && "$rg" add -A && "$rg" commit -qm init ) >/dev/null 2>&1
  _RS_OUT="$( cd "$d" \
    && SOP_SELF_DIR="$ROOT_DIR/scripts" \
    && source "$ROOT_DIR/scripts/lib/sop-common.sh" \
    && _sop_load_config >/dev/null 2>&1 \
    && GH_BIN="$fb/gh" _sop_check_main_protection 2>&1 )"
  _RS_RC=$?
  rm -rf "$d" "$fb"
}

# 用例1（修复前漏判）：默认分支受 ruleset 保护（~DEFAULT，无字面 main）→ 须判受保护 rc=1
test_ruleset_default_branch_protected() {
  _gpm_ruleset_run_case "$RS_MAIN_DEFAULT"
  if [ "$_RS_RC" -eq 1 ] && printf '%s' "$_RS_OUT" | grep -qF "已开启分支保护"; then
    pass "ruleset ref_name.include=[~DEFAULT] 判受保护（rc=1，修复前漏判）"; return 0
  fi
  fail "~DEFAULT ruleset 应判受保护 rc=1, 实际 rc=$_RS_RC out=$_RS_OUT"; return 1
}

# 用例2（修复前误判）：develop 专属 ruleset、name 含 maintenance 子串 → 须判可直推 rc=0
test_ruleset_other_branch_not_protected() {
  _gpm_ruleset_run_case "$RS_OTHER_BRANCH"
  if [ "$_RS_RC" -eq 0 ] && printf '%s' "$_RS_OUT" | grep -qF "未受保护"; then
    pass "develop 专属 ruleset（name 含 maintenance 子串）不误判（rc=0，修复前误判）"; return 0
  fi
  fail "develop 专属 ruleset 应判可直推 rc=0, 实际 rc=$_RS_RC out=$_RS_OUT"; return 1
}

# 用例3（显式命中）：ref_name.include=[refs/heads/main] → 判受保护 rc=1（正向保护不削弱）
test_ruleset_explicit_main_protected() {
  _gpm_ruleset_run_case "$RS_MAIN_EXPLICIT"
  if [ "$_RS_RC" -eq 1 ] && printf '%s' "$_RS_OUT" | grep -qF "已开启分支保护"; then
    pass "ruleset include=[refs/heads/main] 判受保护（rc=1，保护语义不削弱）"; return 0
  fi
  fail "refs/heads/main ruleset 应判受保护 rc=1, 实际 rc=$_RS_RC out=$_RS_OUT"; return 1
}

# 用例4（fail-safe 保留）：rulesets 查询非 404 失败 → 保守视为受保护 rc=1
test_ruleset_non404_failsafe_kept() {
  local rg="$GIT_BIN"; [ -z "$rg" ] && rg="$(command -v git || where.exe git 2>/dev/null | head -1)"
  local fb; fb="$(make_fixture)"
  cat > "$fb/gh" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = "api" ]; then
  case "$2" in
    */branches/main/protection) echo "HTTP 404: Not Found" >&2; exit 1 ;;
    */rulesets) echo "fake gh api error: network unreachable" >&2; exit 1 ;;
  esac
fi
exit 1
EOF
  chmod +x "$fb/gh"
  local d; d="$(make_fixture)"
  ( cd "$d" && "$rg" init -q -b "$MAIN_BRANCH" \
    && "$rg" config user.email smoke@example.com && "$rg" config user.name smoke \
    && "$rg" remote add origin "https://github.com/zhangweildlh/demo.git" \
    && echo a > a.txt && "$rg" add -A && "$rg" commit -qm init ) >/dev/null 2>&1
  local out rc
  out="$( cd "$d" \
    && SOP_SELF_DIR="$ROOT_DIR/scripts" \
    && source "$ROOT_DIR/scripts/lib/sop-common.sh" \
    && _sop_load_config >/dev/null 2>&1 \
    && GH_BIN="$fb/gh" _sop_check_main_protection 2>&1 )"; rc=$?
  rm -rf "$d" "$fb"
  if [ "$rc" -eq 1 ] && printf '%s' "$out" | grep -qF "保守视为受保护"; then
    pass "ruleset 非 404 核验失败仍 fail-safe 保守视为受保护（语义保留）"; return 0
  fi
  fail "非 404 fail-safe 应 rc=1 且含保守提示, 实际 rc=$rc out=$out"; return 1
}

register_test "ruleset: ~DEFAULT 默认分支判受保护" test_ruleset_default_branch_protected
register_test "ruleset: 他分支规则不误判 main" test_ruleset_other_branch_not_protected
register_test "ruleset: 显式 refs/heads/main 判受保护" test_ruleset_explicit_main_protected
register_test "ruleset: 非 404 fail-safe 语义保留" test_ruleset_non404_failsafe_kept
