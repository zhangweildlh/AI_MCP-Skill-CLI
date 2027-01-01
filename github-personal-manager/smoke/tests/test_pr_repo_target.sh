#!/usr/bin/env bash
# =============================================================================
# 文件名: smoke/tests/test_pr_repo_target.sh
# 中文名: PR 目标仓库(--repo)取值语义对抗式测试
#
# 【背景】
#   sop_pr_create.sh 工作流语义为「向上游仓库贡献代码」——有 upstream 时 PR 必须开向
#   upstream；无 upstream（自有仓库）时回退 fork(origin) 自身，属合法场景。
#   此前一次修复仅改了打印行(echo)，漏改真实执行行（gh pr create --repo ...），
#   导致 fork 工作流下实际仍向 fork 自身开 PR。该缺陷因缺少 --repo 取值断言而漏网
#   （冒烟全绿但行为错误）。本测试显式捕获 fake gh 收到的 --repo 实参，断言其取值正确，
#   闭合「假设每一步无效/有 BUG，用测试证伪」的对抗式验证。
#
# 【注入方式】
#   复用 test_failure_injection.sh 已验证的环境变量注入范式：GIT_BIN=/GH_BIN= 指向
#   fake 工具，兼容脚本绝对路径调用架构。
#   - fake git：仅拦截 push（短路返回 0，避免真实联网），其余透传真实 git。
#   - fake gh：拦截 `pr create`，把 --repo 之后的实参写入 marker 文件后返回 0；其余
#     gh 命令一律返回 0（no-op），避免无关调用中断流程。
# =============================================================================

# 用例1: 存在 upstream 远端 → PR 必须开向 upstream（fork 贡献工作流的正确语义）
test_pr_targets_upstream_when_upstream_exists() {
  local d; d="$(make_fixture)"
  init_fixture_repo "$d"
  ( cd "$d" \
    && "$GIT_BIN" remote add origin "https://github.com/zhangweildlh/forkrepo.git" \
    && "$GIT_BIN" remote add upstream "https://github.com/upstreamorg/upstreamrepo.git" \
    && "$GIT_BIN" checkout -q -b feat/demo \
    && echo "x" > file.txt && "$GIT_BIN" add -A && "$GIT_BIN" commit -qm "demo" ) \
    || { fail "夹具初始化失败"; return 1; }

  local rg="$GIT_BIN"; [ -z "$rg" ] && rg="$(command -v git || where.exe git 2>/dev/null | head -1)"
  local fb; fb="$(make_fixture)"
  cat > "$fb/git" <<EOF
#!/usr/bin/env bash
[ "\$1" = "push" ] && exit 0
exec "$rg" "\$@"
EOF
  chmod +x "$fb/git"

  local marker="$fb/repo_marker.txt"
  cat > "$fb/gh" <<EOF
#!/usr/bin/env bash
if [ "\$1" = "pr" ] && [ "\$2" = "create" ]; then
  args=( "\$@" )
  for ((i=0; i<\${#args[@]}; i++)); do
    if [ "\${args[i]}" = "--repo" ]; then echo "\${args[i+1]}" > "$marker"; break; fi
  done
  exit 0
fi
exit 0
EOF
  chmod +x "$fb/gh"

  local out rc
  out="$(GIT_BIN="$fb/git" GH_BIN="$fb/gh" bash "$ROOT_DIR/scripts/sop_pr_create.sh" "$d" --confirm 2>&1)"; rc=$?
  if assert_true "$rc"; then :; else fail "PR 流程应成功(rc=0), rc=$rc | out=$out"; return 1; fi
  if [ ! -f "$marker" ]; then fail "fake gh 未捕获 --repo 实参: $out"; return 1; fi
  local got; got="$(cat "$marker")"
  if [ "$got" != "upstreamorg/upstreamrepo" ]; then
    fail "PR 应开向上游(upstreamorg/upstreamrepo), 实际=[$got] | out=$out"
    return 1
  fi
  pass "有 upstream 时 PR 开向上游(真实执行行 --repo 语义正确)"
}

# 用例2: 无 upstream 远端、无 UPSTREAM_REPO 环境变量 → 回退 fork(origin) 自身（自有仓库合法场景）
test_pr_falls_back_to_fork_when_no_upstream() {
  local d; d="$(make_fixture)"
  init_fixture_repo "$d"
  ( cd "$d" \
    && "$GIT_BIN" remote add origin "https://github.com/zhangweildlh/ownrepo.git" \
    && "$GIT_BIN" checkout -q -b feat/demo \
    && echo "x" > file.txt && "$GIT_BIN" add -A && "$GIT_BIN" commit -qm "demo" ) \
    || { fail "夹具初始化失败"; return 1; }

  local rg="$GIT_BIN"; [ -z "$rg" ] && rg="$(command -v git || where.exe git 2>/dev/null | head -1)"
  local fb; fb="$(make_fixture)"
  cat > "$fb/git" <<EOF
#!/usr/bin/env bash
[ "\$1" = "push" ] && exit 0
exec "$rg" "\$@"
EOF
  chmod +x "$fb/git"

  local marker="$fb/repo_marker.txt"
  cat > "$fb/gh" <<EOF
#!/usr/bin/env bash
if [ "\$1" = "pr" ] && [ "\$2" = "create" ]; then
  args=( "\$@" )
  for ((i=0; i<\${#args[@]}; i++)); do
    if [ "\${args[i]}" = "--repo" ]; then echo "\${args[i+1]}" > "$marker"; break; fi
  done
  exit 0
fi
exit 0
EOF
  chmod +x "$fb/gh"

  local out rc
  # 显式清除 UPSTREAM_REPO，确保走「无 upstream → 回退 fork」分支
  out="$(env -u UPSTREAM_REPO GIT_BIN="$fb/git" GH_BIN="$fb/gh" bash "$ROOT_DIR/scripts/sop_pr_create.sh" "$d" --confirm 2>&1)"; rc=$?
  if assert_true "$rc"; then :; else fail "PR 流程应成功(rc=0), rc=$rc | out=$out"; return 1; fi
  if [ ! -f "$marker" ]; then fail "fake gh 未捕获 --repo 实参: $out"; return 1; fi
  local got; got="$(cat "$marker")"
  if [ "$got" != "zhangweildlh/ownrepo" ]; then
    fail "无 upstream 时应回退 fork(zhangweildlh/ownrepo), 实际=[$got] | out=$out"
    return 1
  fi
  pass "无 upstream 时 PR 回退 fork(自有仓库语义正确)"
}

# ===== 重复 PR 查重用例（作者口径，2027-01-01 加固）=====
# 背景：此前脚本注释明言「不做重复创建的兜底」，同分支重跑会撞 gh 的 already exists
# 错误且先执行了无谓的 push。现 --confirm 路径在 push 之前以 gh pr list --author
# <GH_USER> --head <cur> --state open 查重，命中即拒绝并打印已有 PR 链接。
# 注入：fake gh 拦截 pr list / pr create，各写 marker 供「是否被执行」断言；fake git
# 拦截 push 写 marker。查重命中时 push 尚未执行（查重位于 push 前），marker 均不应存在。

# 构造 fork + upstream 夹具，fake 工具与 marker 一次就绪；输出各 marker 路径
_gpm_dup_pr_setup() {
  local list_out="$1" list_rc="$2"
  local rg="$GIT_BIN"; [ -z "$rg" ] && rg="$(command -v git || where.exe git 2>/dev/null | head -1)"
  local fb; fb="$(make_fixture)"
  cat > "$fb/git" <<EOF
#!/usr/bin/env bash
[ "\$1" = "push" ] && { echo pushed > "$fb/push_marker.txt"; exit 0; }
exec "$rg" "\$@"
EOF
  chmod +x "$fb/git"
  cat > "$fb/gh" <<EOF
#!/usr/bin/env bash
if [ "\$1" = "pr" ] && [ "\$2" = "list" ]; then
  echo listed > "$fb/list_marker.txt"
  if [ "$list_rc" -ne 0 ]; then echo "fake gh pr list error: network unreachable" >&2; exit $list_rc; fi
  printf '%s\n' '$list_out'
  exit 0
fi
if [ "\$1" = "pr" ] && [ "\$2" = "create" ]; then
  echo created > "$fb/create_marker.txt"
  exit 0
fi
exit 0
EOF
  chmod +x "$fb/gh"
  local d; d="$(make_fixture)"
  ( cd "$d" && "$rg" init -q -b "$MAIN_BRANCH" \
    && "$rg" config user.email smoke@example.com && "$rg" config user.name smoke \
    && "$rg" remote add origin "https://github.com/zhangweildlh/forkrepo.git" \
    && "$rg" remote add upstream "https://github.com/upstreamorg/upstreamrepo.git" \
    && "$rg" checkout -q -b feat/demo \
    && echo x > file.txt && "$rg" add -A && "$rg" commit -qm demo ) >/dev/null 2>&1
  DUP_FB="$fb"; DUP_D="$d"
}

# 用例3（拦截）：已存在同作者同分支开放 PR → rc≠0、不执行 push 与 pr create、输出含链接
test_pr_create_blocked_by_existing_open_pr() {
  _gpm_dup_pr_setup '[{"number":42,"url":"https://github.com/upstreamorg/upstreamrepo/pull/42"}]' 0
  local out rc
  out="$( cd "$DUP_D" && env -u UPSTREAM_REPO GIT_BIN="$DUP_FB/git" GH_BIN="$DUP_FB/gh" \
    bash "$ROOT_DIR/scripts/sop_pr_create.sh" "$DUP_D" --confirm 2>&1 )"; rc=$?
  if [ "$rc" -eq 0 ]; then fail "查重命中应拒绝创建 rc!=0, 实际 rc=0: $out"; return 1; fi
  if [ -f "$DUP_FB/push_marker.txt" ]; then fail "查重命中不应执行 git push"; return 1; fi
  if [ -f "$DUP_FB/create_marker.txt" ]; then fail "查重命中不应执行 gh pr create"; return 1; fi
  if ! printf '%s' "$out" | grep -qF "https://github.com/upstreamorg/upstreamrepo/pull/42"; then
    fail "拒绝输出应含已有 PR 链接: $out"; return 1
  fi
  if [ ! -f "$DUP_FB/list_marker.txt" ]; then fail "应先执行 gh pr list 查重"; return 1; fi
  pass "查重命中: rc!=0 且不执行 git push / gh pr create，输出含已有 PR 链接"
}

# 用例4（放行·零回归）：无同分支开放 PR（空数组）→ 正常走 push + pr create
test_pr_create_proceeds_when_no_duplicate() {
  _gpm_dup_pr_setup '[]' 0
  local out rc
  out="$( cd "$DUP_D" && env -u UPSTREAM_REPO GIT_BIN="$DUP_FB/git" GH_BIN="$DUP_FB/gh" \
    bash "$ROOT_DIR/scripts/sop_pr_create.sh" "$DUP_D" --confirm 2>&1 )"; rc=$?
  if [ "$rc" -ne 0 ]; then fail "无重复 PR 应正常创建 rc=0, 实际 rc=$rc: $out"; return 1; fi
  if [ ! -f "$DUP_FB/create_marker.txt" ]; then fail "空数组放行后应执行 gh pr create: $out"; return 1; fi
  if [ ! -f "$DUP_FB/push_marker.txt" ]; then fail "放行后应先执行 git push"; return 1; fi
  pass "无重复 PR（空数组）正常创建（查重不误伤，零回归）"
}

# 用例5（放行·保真）：查重查询本身失败（网络/鉴权）→ 告警但不阻断原流程
test_pr_create_proceeds_when_dup_check_fails() {
  _gpm_dup_pr_setup '[]' 1
  local out rc
  out="$( cd "$DUP_D" && env -u UPSTREAM_REPO GIT_BIN="$DUP_FB/git" GH_BIN="$DUP_FB/gh" \
    bash "$ROOT_DIR/scripts/sop_pr_create.sh" "$DUP_D" --confirm 2>&1 )"; rc=$?
  if [ "$rc" -ne 0 ]; then fail "查重失败应告警放行 rc=0, 实际 rc=$rc: $out"; return 1; fi
  if ! printf '%s' "$out" | grep -qF "预检失败"; then fail "应打印预检失败告警: $out"; return 1; fi
  if [ ! -f "$DUP_FB/create_marker.txt" ]; then fail "查重失败放行后应执行 gh pr create: $out"; return 1; fi
  pass "查重查询失败：告警留痕不阻断（既有行为保真）"
}

register_test "PR 目标: 有 upstream 开向上游" test_pr_targets_upstream_when_upstream_exists
register_test "PR 目标: 无 upstream 回退 fork" test_pr_falls_back_to_fork_when_no_upstream
register_test "PR 查重: 命中开放 PR 拦截" test_pr_create_blocked_by_existing_open_pr
register_test "PR 查重: 无重复放行(零回归)" test_pr_create_proceeds_when_no_duplicate
register_test "PR 查重: 查询失败告警放行" test_pr_create_proceeds_when_dup_check_fails
