#!/usr/bin/env bash
# =============================================================================
# 文件名: smoke/tests/test_probe.sh
# 中文名: L0 工具探测专项测试（_sop_probe_tools）
#
# 【功能】
#   针对公共库函数 _sop_probe_tools 的专项用例集，验证「阶段 0 工具探测」的三种分支，
#   共三条用例：
#     1. 工具齐全：git 与 gh 均可用时返回 0；
#     2. git 缺失：优雅失败，返回非 0 并打印纯中文说明，不抛出英文栈信息；
#     3. gh 缺失：同上，同样要求返回非 0 且提示为中文。
#   与 test_env.sh 的区别：那边验证「本机环境是否真的就绪」，这边验证「探测函数
#   在各种环境下的行为是否正确」，即便本机环境完好也能覆盖缺失分支。
#
# 【用途 / 使用场景】
#   1. 修改公共库工具探测逻辑后的回归验证。
#   2. 确认缺失工具时的报错文案符合「纯中文说明」的输出规范。
#   3. 对应需求项：指令 1（阶段 0 探测）与指令 5（脚本层 _sop_probe_tools 加固）。
#
# 【详细用法】
#   本文件不单独执行，由 smoke/run-smoke.sh 自动 source 并注册用例。
#   运行冒烟测试后，查看输出中前缀为「L0-探测」的三条记录即可。
#
#   实现要点:
#     直接以 source 方式载入公共库 scripts/lib/sop-common.sh，
#     刻意绕开 _sop_load_config——因为后者在配置缺失时会直接结束进程，
#     若在测试进程内触发会连带终止整个测试框架。
#   缺失分支通过临时把工具路径指向不存在的命令来模拟，不会真的卸载任何工具。
#
#   依赖的外部变量（由 run-smoke.sh 预先准备）:
#     ROOT_DIR   技能根目录，用于定位公共库
#
# 【注意事项】
#   - 用例会临时改写 GIT_BIN / GH_BIN 变量；因每条用例运行在子 shell 中，不会污染后续用例。
#   - 本文件为纯只读验证，不创建仓库、不发起任何网络请求。
# =============================================================================

SOP_SELF_DIR="$ROOT_DIR/scripts"
# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/lib/sop-common.sh"

test_probe_tools_present() {
  GIT_BIN="git"; GH_BIN="gh"
  if _sop_probe_tools; then
    pass "工具齐全时 _sop_probe_tools 返回 0（git/gh 均可用）"
    return 0
  else
    fail "_sop_probe_tools 在工具齐全时不应失败"
    return 1
  fi
}

test_probe_git_missing() {
  GIT_BIN="/nonexistent/git-binary"; GH_BIN="gh"
  local out; out="$( _sop_probe_tools 2>&1 )"; local rc=$?
  if [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q "git"; then
    pass "git 缺失时 _sop_probe_tools 返回非0 且打印中文说明（含 git 字样）"
    return 0
  fi
  fail "git 缺失时探测未正确失败: rc=$rc out=$out"
  return 1
}

test_probe_gh_missing() {
  GIT_BIN="git"; GH_BIN="/nonexistent/gh-binary"
  local out; out="$( _sop_probe_tools 2>&1 )"; local rc=$?
  if [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q "gh"; then
    pass "gh 缺失时 _sop_probe_tools 返回非0 且打印中文说明（含 gh 字样）"
    return 0
  fi
  fail "gh 缺失时探测未正确失败: rc=$rc out=$out"
  return 1
}

# ===== where.exe 多行输出选择加固用例（2027-01-01）=====
# 背景：装了 MSYS2/ucrt64 工具链的机器上 where.exe git 返回多条路径且 ucrt64\bin 常排
# 在 Git for Windows 标准入口 cmd\git.exe 之前；旧实现 head -n1 恒取首条。此外实测
# where.exe（Windows 程序）输出行尾为 CRLF，选中值须剥离 CR。以下用例用 fake where.exe
# 注入多行/单行输出断言选择逻辑（fake 路径无须真实存在：探测分支选中后无可用性校验）。
# PATH 注入注意：make_fixture 返回 Windows 形式路径（D:/...），而 MSYS bash 的
# command -v 按 POSIX 形式 PATH 条目查找——须先 cygpath -u 转换再前置 PATH，
# 否则 fake where.exe 不生效、用例静默退化到真实 where.exe（首轮冒烟实测踩坑）。

_gpm_probe_fake_where() {
  # $1=fakebin 目录，$2=git 输出（多行），$3=gh 输出（多行）
  local fb="$1" git_out="$2" gh_out="$3"
  cat > "$fb/where.exe" <<EOF
#!/usr/bin/env bash
tool="\$1"
if [ "\$tool" = "git" ]; then printf '%b' '$git_out'; exit 0; fi
if [ "\$tool" = "gh" ]; then printf '%b' '$gh_out'; exit 0; fi
exit 1
EOF
  chmod +x "$fb/where.exe"
}

# fake PATH 前置值：Windows 形式夹具路径转 POSIX（无 cygpath 的环境原样返回）
_gpm_probe_fake_path() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -u "$1"; else printf '%s\n' "$1"; fi
}

test_probe_where_multiline_picks_cmd_entry() {
  local fb; fb="$(make_fixture)"
  # 顺序镜像本机实测：msys64 在前、ucrt64 居中、标准入口 cmd\git.exe 在第 3 条
  _gpm_probe_fake_where "$fb" 'D:\\msys64\\usr\\bin\\git.exe\nD:\\Git\\ucrt64\\bin\\git.exe\nD:\\Git\\cmd\\git.exe\n' 'D:\\Tools\\gh.exe\n'
  GIT_BIN=""; GH_BIN=""
  PATH="$(_gpm_probe_fake_path "$fb"):$PATH" _sop_probe_tools >/dev/null 2>&1
  if [ "${GIT_BIN:-}" = 'D:\Git\cmd\git.exe' ] && case "${GIT_BIN:-}" in *$'\r'*) false ;; *) true ;; esac; then
    pass "where.exe 多行输出优先选中 cmd\git.exe 标准入口且剥离 CR"; return 0
  fi
  fail "多行输出未选中 cmd\git.exe 或含 CR: GIT_BIN=[${GIT_BIN:-<空>}]"; return 1
}

test_probe_where_multiline_no_cmd_falls_back_to_first() {
  local fb; fb="$(make_fixture)"
  # 输出无 cmd\ 形态 → 回退首条（既有行为零回归）
  _gpm_probe_fake_where "$fb" 'D:\\Git\\bin\\git.exe\nD:\\Git\\mingw64\\bin\\git.exe\n' 'D:\\Tools\\gh.exe\n'
  GIT_BIN=""; GH_BIN=""
  PATH="$(_gpm_probe_fake_path "$fb"):$PATH" _sop_probe_tools >/dev/null 2>&1
  if [ "${GIT_BIN:-}" = 'D:\Git\bin\git.exe' ]; then
    pass "多行输出无 cmd\ 形态时回退首条（零回归）"; return 0
  fi
  fail "无 cmd 形态未回退首条: GIT_BIN=[${GIT_BIN:-<空>}]"; return 1
}

test_probe_where_gh_multiline_picks_cmd_entry() {
  local fb; fb="$(make_fixture)"
  # gh 走同一选择函数：多行输出同样优先 cmd\ 形态
  _gpm_probe_fake_where "$fb" 'D:\\Tools\\Assembly\\git\\cmd\\git.exe\n' 'D:\\msys64\\usr\\bin\\gh.exe\nD:\\Tools\\Assembly\\gh\\cmd\\gh.exe\n'
  GIT_BIN=""; GH_BIN=""
  PATH="$(_gpm_probe_fake_path "$fb"):$PATH" _sop_probe_tools >/dev/null 2>&1
  if [ "${GH_BIN:-}" = 'D:\Tools\Assembly\gh\cmd\gh.exe' ]; then
    pass "gh 多行输出同样优先 cmd\ 入口（共享选择逻辑）"; return 0
  fi
  fail "gh 多行输出未选中 cmd\ 入口: GH_BIN=[${GH_BIN:-<空>}]"; return 1
}

test_probe_where_singleline_passthrough() {
  local fb; fb="$(make_fixture)"
  # 单行输出（gh 常态）→ 原样选中（含 CR 剥离断言）
  _gpm_probe_fake_where "$fb" 'D:\\Tools\\Assembly\\git\\cmd\\git.exe\n' 'D:\\Tools\\gh.exe\n'
  GIT_BIN=""; GH_BIN=""
  PATH="$(_gpm_probe_fake_path "$fb"):$PATH" _sop_probe_tools >/dev/null 2>&1
  if [ "${GH_BIN:-}" = 'D:\Tools\gh.exe' ] && case "${GH_BIN:-}" in *$'\r'*) false ;; *) true ;; esac; then
    pass "单行输出原样选中且剥离 CR（gh 常态零回归）"; return 0
  fi
  fail "单行输出未正确选中或含 CR: GH_BIN=[${GH_BIN:-<空>}]"; return 1
}

register_test "L0-探测: 工具齐全通过" test_probe_tools_present
register_test "L0-探测: git 缺失优雅失败" test_probe_git_missing
register_test "L0-探测: gh 缺失优雅失败" test_probe_gh_missing
register_test "L0-探测: 多行输出选 cmd 标准入口" test_probe_where_multiline_picks_cmd_entry
register_test "L0-探测: 无 cmd 形态回退首条" test_probe_where_multiline_no_cmd_falls_back_to_first
register_test "L0-探测: gh 多行选 cmd 入口" test_probe_where_gh_multiline_picks_cmd_entry
register_test "L0-探测: 单行原样选中剥 CR" test_probe_where_singleline_passthrough
