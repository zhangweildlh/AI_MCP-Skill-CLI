---

## [2027-01-01]

### Added
- **dir/legado-source-doctor：书源 URL 可达性门控 + 双后端能力门控与本地复刻（方案 A′），升级 v1.6.0**：① URL 可达性门控——`doctor_common.py` 新增 `url_access_status(probe)`（private/alias/blocked/unreachable/reachable）、`url_gate_verdict(probe)`（URL_REACHABLE / URL_UNREACHABLE_SKIPPED / ALIAS_LABEL_SKIPPED / PRIVATE_SKIPPED）、`is_url_probe_failure(probe)` 与统一文案 `URL_UNREACHABLE_LABEL`「书源 URL 不可达/访问失败」，`DEFAULTS` 新增 `url_gate_timeout=20`、`url_gate_retries=3`（`LEGADO_URL_GATE_TIMEOUT/RETRIES`）；`doctor_prefilter.py` 新增 `--url-gate-timeout/--url-gate-retries`，非 2xx / 访问控制 / 挑战页 / 网络层失败直判 `DEAD_SITE` 且不再验证与精修，别名标签不探测（`NEED_CHECK`），私网跳过（`SKIPPED_PRIVATE`）；新增 `probe_host()` 仅对 unreachable 类失败重试（最多 3 轮 × 20s，blocked 不重试）；items 增 `url_gate`/`probe_attempts`，输出增 `url_gate_dist`/`probe_attempts_dist`。② 失败与失效语义等价——`doctor_check.py` 的 `GROUP_TO_LINK` 增「失败」等价词，`DISCOVER_GROUPS` 增「发现失败」，`SITE_GROUPS` 增「网站失败」，`DEAD_SITE` 分支 reason 采用统一文案且 `failed_links=["url"]`。③ 方案 A′ 双后端能力门控——新增 `doctor_backend.py`（`local_capability()` 分级 `LOCAL_OK/LOCAL_JS_OK/NEEDS_APP/NEEDS_WEBVIEW`；`LocalBackend` 四链路 check 与同构 debug；`BackendRouter(mode, cfg, local, mcp, js_available)` 含 route/audit/write_audit；`consistency_report(threshold=0.9)` 与 `apply_consistency()` 一致率安全阀，低于阈值降级 MCP；`fault_domain`），`doctor_check.py` / `doctor_diagnose.py` / `doctor_pipeline.py` 新增 `--backend auto|local|mcp`（默认 auto）、`--audit-dir`、`--workers`、`--golden` 等透传与并发路由，`--backend mcp` 保留原批检链路零回归。④ 本地复刻三组件——新增 `doctor_local_http.py`（HTTP 会话、URL 选项、charset 解码、CookieJar、host 限速、20s×3 轮、私网阻断，返回结构化结果）、`doctor_local_engine.py`（迷你 DOM、CSS 选择器子集含 `[n]`/`@attr`、JSONPath 子集、`&&/||/%%`、`##` 替换）、`doctor_local_js.py` + `doctor_local_js_runner.js`（Node `vm` 沙箱 + `java.*` shim，网络类 API 抛 `JAVA_NET_API_UNSUPPORTED` 回退 MCP）；审计三件套 `local_capabilities.json`/`fallback_plan.json`/`local_gaps.json` 落盘。⑤ 诊断与精修加固——`doctor_diagnose.py` 新增 `OK` 码（`fault_domain` 增 `none`）、`select_targets()` 跳过 `DEAD_SITE`、`--max-rounds`；`doctor_fix.py` 跳过已通过源（`passed` 计数）、每 20 源周期快照落盘、`_push` 超时 20s 零重试、`--source-budget` 预算（`TIME_BUDGET_EXCEEDED`）。⑥ 高复用临时脚本固化——新增 `ops_extract_hits.py`（19 词命中提取，含失败/失效等价）、`ops_export_local.py`（本地导出 fixed/hit/full 三视图与 manifest）、`ops_analyze_fix_fail.py`（失败归因单遍 O(n)）、`ops_capability_profile.py`（能力画像）。⑦ 文档与自检——`SKILL.md` 升 v1.6.0（新增 §2.5 双后端与能力门控、§3.1–3.3 口径、§4/§5/§6/§7 同步，红线 9/10/11），三篇 references 同步；`selftest.py` 由 82 项扩至 **94 项全 PASS**，新增用例覆盖 URL 门控分类、DEAD_SITE 跳过、OK 码、本地 HTTP/引擎/JS shim、能力分级、FakeFetcher 离线四链路、路由与一致率、编排透传、本地行合并、附属脚本。验证：`selftest.py` 94/94 PASS、`run_all.py --scope dir/legado-source-doctor --project-tests` PASS=1 FAIL=0、离线冒烟 `smoke_backend.py` / `smoke_local_backend.py` 通过、`code-review-combo` 三路交叉审查（`ocr review` 子路运行失败后按技能规则降级 `ocr delegate` + `review-spd` 两路）发现 B1–B9 九项缺陷并全部修复；§7.2 实测列由 `gen-registry-row.cjs --ref 1686199` 复采（27 文件 / 444739 B / 8773 行 / 0 CR / 聚合 md5 `6f470f00…`），合并后经 §7.7 唯一入口覆盖部署。新增文件测试覆盖分析（§9.8）：新增 9 个脚本（`doctor_backend.py`、`doctor_local_http.py`、`doctor_local_engine.py`、`doctor_local_js.py`、`doctor_local_js_runner.js`、`ops_extract_hits.py`、`ops_export_local.py`、`ops_analyze_fix_fail.py`、`ops_capability_profile.py`）由 12 项新增离线回归用例覆盖（FakeFetcher 四链路主路径、规则引擎属性与相对路径、JS shim、能力分级、路由与一致率、编排透传、附属脚本纯函数），判定无需另建独立冒烟脚本；真实网络链路的最终裁决仍以真机 MCP 为准。契约边界：本地复刻仅作无通道时的第一判定建议与审计留痕，真机 MCP 为最终裁决，一致率低于 0.9 自动降级；URL 门控只依据探测事实判死，别名/私网例外不变；纯标准库，Node 为可选运行时（缺失时 JS 源自动回退 MCP）。
- **dir/github-personal-manager：三项执行层可加固（where 多行入口 / ruleset 精确判定 / PR 查重）**：① `_sop_probe_tools` 工具探测加固——新增 `_sop_pick_tool_from_where`：where.exe 多行输出时优先选 Git for Windows 标准入口（`cmd\git.exe`；实测本机首条为 `ucrt64\bin\git.exe`，旧逻辑 `head -n1` 恒选错入口），无 cmd 形态回退首条（零回归），选中值剥离 CR（实测 where.exe 输出行尾为 CRLF，旧 GIT_BIN 一直隐含 `\r`），并验证 cygpath 可用性（缺失仅提示不阻断）；保持「调用方环境变量 > config 显式值 > where.exe/PATH 探测」优先级不变；`smoke/run-smoke.sh` 的同构解析统一改为 source 公共库复用该函数（消除双实现漂移）。② `_sop_check_main_protection` ruleset 判定精确化——新增 `_sop_ruleset_targets_main` 解析 `ref_name.include`（兼容旧式 `conditions` 对象等价结构与 `[^{}]*` 无嵌套提取），仅当目标分支命中 `MAIN_BRANCH`（裸名 / `refs/heads/<b>` / `~DEFAULT` 占位 / `*`、`**` 通配）才判受保护：修复旧「全文含 main 子串」粗判的两类缺陷（name 含 maintenance/domain 等 `main` 子串的他分支 ruleset 误判受保护；`~DEFAULT` 占位默认分支的 ruleset 漏判致直推被远端拒）；「非 404 核验失败 fail-safe 保守视为受保护」语义保留不变；调用点 `sop_sync_pull_ff.sh` / `sop_sync_upstream.sh` 同步受益；判据用 `grep -c` 读到 EOF（门禁铁律④，规避 `grep -q` SIGPIPE 假阴性）。③ `sop_pr_create.sh` 创建前作者口径查重——`--confirm` 路径在 push 之前以 `gh pr list --repo <目标> --author <GH_USER> --head <当前分支> --state open --json number,url` 预检，命中开放 PR 即拒绝重复创建并打印已有 PR 链接（不再执行 `git push` 与 `gh pr create`）；查询失败（网络/鉴权）仅告警不阻断（既有行为保真）；`GH_USER` 为空时跳过并告警；目标仓库口径与 `pr create` 完全一致（有 upstream 开向上游、无则回退 fork 自身），dry-run 模式不查重（最小作用域）。④ 附带执行层缺口修复：`regression/run.sh` 夹具根支持 `TEST_REPO_DIR` 环境变量重定向（与 `smoke/run-smoke.sh` 同名同语义）——worktree 内开发态验证时技能路径本身很深，默认 `regression/tmp` 触发 git `fatal: '$GIT_DIR' too big`（Windows 路径长度约束，实测坐实）导致回归无法自验证。验证：新增/受影响用例 11 条（探测 4：多行选 cmd 入口+CR 剥离 / 无 cmd 形态回退首条 / gh 多行共享逻辑 / 单行原样选中；ruleset 4：`~DEFAULT` 判受保护 / 他分支不误判 / 显式 `refs/heads/main` 判受保护 / 非 404 fail-safe 保留；PR 查重 3：命中拦截 rc≠0 且不执行 push 与 pr create 且输出含链接 / 空数组放行零回归 / 查询失败告警放行）；每项先写确定性复现（打印实际 vs 期望，修复前三项复现全部命中缺陷态、修复后全部转期望态）；`bash smoke/run-smoke.sh` 由基线 114 PASS / 2 SKIP / 0 FAIL 升至 **125 PASS / 2 SKIP / 0 FAIL**；`regression/run.sh`（TEST_REPO_DIR 短路径）**70 PASS / 0 FAIL**；`bash -n` 全部 .sh 通过；`run_all.py --scope dir/github-personal-manager` 23 OK / 0 FATAL / 2 WARN（既有 code-review-combo 历史 description 警告）；三技能零指针扫描 0 命中；隐私闸门 rc=0 放行。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采整行替换（59 文件 / 594482 B / 9864 行 / 0 CR / 聚合 md5 `e200e130…`）。新增文件测试覆盖分析（§9.8）：新增 `smoke/tests/test_ruleset_protection.sh` 即本项 ruleset 判定的冒烟+全场景+边界覆盖载体（含正向保护不削弱与 fail-safe 语义保留断言），由唯一清单 `gpm-smoke`（run-smoke.sh 自动 source）调度，判定无需另建独立测试文件。契约边界：默认行为对既有 114 项断言零回归；分支保护 fail-safe 语义不削弱；不触碰强推 / 删 main / 推 upstream 红线；合并后经 §7.7 唯一入口覆盖部署。
- **dir/legado-explore-fixer：浏览器证据流入精修决策链、合规门与端口健壮性补强，升级 v1.4.1**：① 新增 `scripts/merge_browser_candidates.py`，形成 `candidates_from_browser.json → merge_browser_candidates.py → candidates_merged.json → refine.py` 决策链，按源 `url` 精确对齐追加到 `extra_candidates`，`compliance_blocked` 或 `render_kind=blocked_or_empty` 证据不并入；`explore_pipeline.py` 增加可选流水线步骤 `browser_drive → browser → browser_merge`，显式 `steps` 采用精确白名单、`--detect` 无条件追加、`--browser-drive` 与 `--browser-evidence` 路径统一、裸文件名归入 `browser_dir`。② `browser_probe.py` 双重合规门：`content_is_blocked()` 区分强挑战整页标记（`verify yourself`/`just a moment`/`cf 盾`/`人机验证`/`login_required`）与弱角标叠加空壳页（`link_count <= 2`），`BLOCKED_ROOT_CAUSES` 含 `WAF_BLOCK`/`LOGIN_REQUIRED`/`PAYWALL`/`AUTH_REQUIRED`/`ERROR_PAGE`/`RATE_LIMITED` 命中即停手不绕过；`_port_is_real_browser()` 按 `/json/version` 的 `Browser` UA 排除 `workbuddy|electron`；`drive()` 成功写 `_drive_complete`、不可用写 `_drive_unavailable`，`consume()` 据此输出 `BROWSER_DRIVE_DEGRADED_WARNING` 区分「取证成功无候选」与「浏览器不可用」；`probe_js(html_limit=90000)` 与 `BROWSER_MAX_CANDIDATES=3` 控量，主键哈希 slug 防同名取证覆盖，`--detect` 文件缺失容错；`consume()` 优先派生 JSON/JSONP 原始响应并用 `_json_payload()` 剥壳预验，解析失败保守标 `keep=None, reason=jsonp_unparsed` 不误杀。③ `probe_dom.derive_json_candidates()` 字段规则由完整数组路径改为相对 `bookList` 单元素的 `@json:$.字段`，修复 Legado 契约冲突与 `rule_sim` 预验 `no_url`。④ 三轮「审计 → 修改」收敛与 `skill-forge` 11 维度校验 0 致命/0 严重/0 一般：`SKILL.md` 25585 B / CR=0 / 无 BOM / 225 行 / 正文 219 行 / `name+desc=461` / `<>` 17/17 / 绝对本机路径 0；跨技能引用 0。验证：`selftest.py` 由 50 项扩至 58 项且 **58/58 PASS**；`py_compile` 全过；`run_all.py --tier 0,1,2,5` 71 OK / 0 FATAL / 1 WARN（既有 `code-review-combo` 历史 description 警告）。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD --rewrite` 复采（39 文件 / 483060 B / 9867 行 / 0 CR / 聚合 md5 `368fecca…`），合并后经 §7.7 唯一入口覆盖部署。新增文件测试覆盖分析（§9.8）：新增 `scripts/merge_browser_candidates.py` 由 `test_browser_audit_regressions`、`test_pipeline_browser_contract_audit`、`test_browser_second_round_regressions` 覆盖冒烟（空证据/降级哨兵/合规阻断不并入）、全场景回归（按 `url` 精确对齐并入 `extra_candidates`）与边界（降级可见性、双开关路径），判定无需另建独立冒烟脚本或全场景矩阵文件——该模块为仅由本技能流水线调用的纯合并层，58 项离线回归即其完整可复用测试面，符合 §9.4 复用优先。契约边界：仅零耦合引用外部 `chrome-devtools` 位置/CLI/端口状态四指针，真机 `verify`/`refine.py` 仍为唯一裁决门，不 import、不内嵌、不改变其他技能。
- **dir/legado-source-doctor：B2 浏览器候选闭环、合规门与端口健壮性补强，升级 v1.5.4**：① 新增 `scripts/browser_candidates.py`（纯标准库、零外部技能依赖）：从第三观测点原始 JSON/JSONP 与渲染 DOM 派生 B2 结构规则候选（JSON 优先、CSS 静态前缀截断数字页段、限量 `B2_MAX_CANDIDATES=3`），并以 `content_is_blocked()` 强挑战标记门控，命中 `verify yourself`/`just a moment`/`cf 盾`/`人机验证`/`login_required` 等即停手不派生。② `browser_probe.py` 升级：`_port_is_real_browser()` 按 `/json/version` 的 `Browser` UA 排除 `workbuddy|electron` 并仅放行真实 Chrome/Chromium/360/Edge/Headless；`_cli_truth_probe` 改用全局 CLI bin + `start.cjs` 消除自动 `npm install -g` 副作用；`ensure_daemon` 在 `port=-1/0` 时不回退硬编码 `9223`，改确定性发现、无端口即 `DAEMON_SKIP`；`consume()` 纯本地消费不启动常驻服务，补 `compliance_blocked` 与目录缺失优雅降级。③ `doctor_fix.py` 将 B2 候选纳入 `ALL_RULES` 并在补丁生成时以基线规则为底合并，避免覆盖 `author`/`kind` 子字段造成退化；`needs_explore_verify()` 对 `E1`/`R4`/`B2_*_EXPLORE_*` 走 `explore_ok` 发现阶段复验，真机 `debug_source`/`check_source` 仍为唯一裁决门。④ 文档同步与三轮「审计 → 修改」收敛、skill-forge 11 维度校验 0 致命/0 严重/0 一般：`SKILL.md` CR=0 / 无 BOM / 正文 200 行 / `name+desc=356` / `<>` 3/3 / 绝对本机路径 0；跨技能引用 0、主工作树无污染。验证：`selftest.py` 由 78 项扩至 82 项且 **82/82 PASS**；`py_compile` 全过；`run_all.py --tier 0,1,2,5` 71 OK / 0 FATAL / 1 WARN（既有 `code-review-combo` 历史 description 警告）；`--scope dir/legado-source-doctor --project-tests` PASS=1 FAIL=0。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD --rewrite` 复采（18 文件 / 313663 B / 6056 行 / 0 CR / 聚合 md5 `8caae26b…`），合并后经 §7.7 唯一入口覆盖部署。新增文件测试覆盖分析（§9.8）：新增 `scripts/browser_candidates.py` 由 `t_b2_browser_evidence_loop`、`t_b2_audit_regressions`、`t_b2_second_round_regressions` 三组纯函数用例覆盖冒烟（派生/拦截/限流）与边界（`./`/`../`/数字文件名、字段相对路径、合规门阻断），判定无需另建独立冒烟脚本或全场景矩阵文件——该模块为仅由本技能内部调用的纯标准库派生层，82 项离线回归即其完整且可复用的测试面，符合 §9.4 复用优先。契约边界：仅零耦合引用外部 `chrome-devtools` 位置/CLI/端口状态四指针，不 import、不内嵌、不改变其他技能。
- **dir/skill-forge：根级单文件升级为目录型 v4.0.0，落地 14 项借鉴资产与方案 A**：① 形态迁移——删除根级 `Skill-元技能，Skill创建校验器.md`（852 行），新建 `skill-forge/` 15 文件（109711 B / 2133 行 / 0 CR），`SKILL.md` 收敛至 188 行核心流程，按三层加载模型拆分 `references/` 五篇（编写标准、11 维度 72 项唯一权威校验标准、条件式报告模板、对照示例、渐进式加载与骨架决策树）与 `assets/skeletons/` 四种骨架模板；② 1.1 内置版 6 项全部落地——骨架选择决策树、确定性快速门禁、不通过即阻断交付、交付排除清单、渐进式加载三层与「信息只存一处」、覆盖前检测与留痕；③ 1.2 官方完整版 8 项全部落地——纯标准库 YAML 子集真解析与顶层键白名单、真实任务用例 + 无技能基线双跑、评分者反评判据（PASS 须实质证据）、恒真 / 恒假无区分力判据分析、训练 / 留出集确定性分离、量化摘要、规则附「为什么」、大文件分层；④ 方案 A 条件式双输出正式落地——默认输出结构化校验报告 + 差异修改清单 + 量化摘要，完全合规仅输出「✅ 无需修改 Skill」，仅用户显式要求时展开完整修正版，默认不写盘；示例 1/2 同步剔除 ⊘ 条目混入问题项表；⑤ 判据硬化——1.15 跳过围栏与行内代码、排除引用块引导符与比较符、按码点区分中文弯引号与英文直引号，10.6 模糊词纳入确定性门禁，3.3 补外置参考加载触发条件与粒度，替换 `writing-standards.md` 中 6 处 `######` 标题越级。验证：两套测试 28/28 PASS（14 项快速门禁反向注入 + 14 项综合契约与方案 A 反向注入，含 7 类缺陷注入自检与恒真判据反评），自身确定性门禁 `ok=true`，静态审计 15 文件 CR=0 / BOM=False / 0 断链 / 15 项借鉴与方案 A 落点全命中；仓库 `--tier 0,1,2,3,5,6` 80 OK / 0 FATAL。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD --rewrite` 复采（15 文件 / 109711 B / 2133 行 / 0 CR / 聚合 md5 `daf251a2…`），§7.6.6 旧版元技能规范引述同步更正，合并后经 §7.7 唯一入口覆盖部署。新增文件测试覆盖分析（§9.8）：`SKILL.md` 与 5 篇 references 由目录契约与方案 A 断言覆盖；3 个脚本由 28 项反向注入 / 契约测试覆盖；4 个骨架资产属静态模板、由存在性契约覆盖，无需独立冒烟用例。契约边界：仅按用户授权吸收两版 `skill-creator` 的可验证原则与判据，不照搬具体阈值、专有文件名与平台表达；R1–R8 宿主纪律冲突分析按用户指令不实施。
- **dir/legado-source-doctor：按调用规模分流双通道并新增截断切换判据，升级 v1.5.3**：① `SKILL.md` 新增第 2.4 节「按调用规模分流（通道 A/B 选择矩阵）」——轻量查询、探活与编排前可用性确认（`probe`/`availability_check`/`light_query`）走通道 A（连接器）；大结果、截断敏感调用（`bulk_check` 批检全量回执、`debug_trace` 逐源调试日志、`bulk_matrix` 逐源精确覆盖矩阵、`web_bulk_read`/`state_writeback` Web 全量读写与保态写回）走通道 B（脚本直连，无会话载荷上限）；未知类别保守走通道 B。② 通道 A 无效判据补「返回体截断/响应不稳定」：出现容器列表或阶段返回信息被截断、连续超时报错时，按 `channel_call_mode(kind, truncated=True)` 立即切换通道 B 重取并留痕「A 截断 → B 重取」，不得把截断结果当完整判定输入。③ `doctor_common.py` 新增唯一权威分派纯函数 `channel_call_mode()` 与 `LIGHT_CHANNEL_KINDS`/`HEAVY_CHANNEL_KINDS` 常量；`SOP` 前置与故障处置同步分流与截断处置；`selftest.py` 由 76 项扩至 78 项（分派纯函数、分流契约文本断言）。验证：`selftest.py` 78/78 PASS、唯一入口 `doctor-selftest` PASS=1 FAIL=0、scoped `--tier 0,1,2,5` 16 OK / 0 FATAL、编译通过、CR=0。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采（17 文件 / 285830 B / 5544 行 / 0 CR / 聚合 md5 `94c4677b…`），合并后经 §7.7 唯一入口覆盖部署。契约边界：两通道判定口径、阻断停手与保态红线完全一致，分流仅改「谁执行」不改「怎么判」。
- **dir/legado-source-doctor：双通道连接优先级与桥接配置自动发现，升级 v1.5.2（消除重复索要地址与 Bearer Token）**：① `SKILL.md` 新增第 2 节「双通道连接与退化顺序」——通道 A（首选）为 WorkBuddy 连接器 `dynamic-mcp → legado` 分组，`connected` 时经连接器中转调用 29 个真机 MCP 工具，不再预先索要凭据；分组 `failed`、工具层枚举冻结（`group must be equal to allowed values`）、工具缺失或真机调用失败时判通道 A 无效并如实留痕退化为通道 B；通道 A 仅承担真机 MCP 判定与复验，Web 全量读写仍由通道 B 的 `LegadoWeb` 承担（连接器无 Web 全量接口）。② 通道 B（退化）顺序为「命令行/环境变量 > `doctor_common.load_config()` 自动探测并消费本机桥接配置 `D:\Tools\MCP_Bridge\dynamic-mcp.json`（存在即读取 `mcpServers.legado.url` 与 `headers.Authorization` 并推导 Web 端点，跨机不存在则静默跳过）> 向用户索要地址与 Bearer Token」，显式 `--mcp-config`/`LEGADO_MCP_CONFIG` 优先于自动发现。③ `doctor_common.py` 新增 `BRIDGE_CONFIG_CANDIDATES` 默认探测，`SKILL.md`/`SOP-五链路闭环执行细则.md` 同步通道判据、前置条件与故障处置，`selftest.py` 由 73 项扩至 76 项（自动发现、显式覆盖、通道契约文本断言）。验证：`selftest.py` 76/76 PASS；唯一入口 `doctor-selftest` PASS=1 FAIL=0；仓库 `--tier 0,1` 33 OK / 0 FATAL、scoped `--tier 0,1,2,5` 16 OK / 0 FATAL；CR=0。实测零参数运行 `doctor_probe.py` 自动消费 `D:\Tools\MCP_Bridge\dynamic-mcp.json` 输出 `PROBE_RESULT READY`（MCP/Web 均可达），不再索要凭据；同时实测连接器 `legado` 分组 `connected` 但工具层枚举冻结，坐实退化判据必要性。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采（17 文件 / 280140 B / 5467 行 / 0 CR / 聚合 md5 `a33d983e…`），合并后经 §7.7 唯一入口覆盖部署。

### Fixed
- **dir/legado-explore-fixer：双通道调用分流表与通道 A 截断/不稳定切换协议（宿主 2027-01-01 裁决）**：① `SKILL.md` §6.2 新增调用分流表——探活/编排前可用性确认/单源摘要查询走通道 A（宿主经连接器），**容器计数、逐源精确覆盖矩阵、全量容器列表强制通道 B**（大结果截断敏感，计数只取首行「共 N 条」），`debug_source`/`check_source`/`eval_js` 长任务与全部写类调用归通道 B（断点续跑、检查点落盘、破坏性门）；② 新增通道 A 截断/不稳定判据与切换协议——通道 A 返回的容器列表先过脚本层纯函数 `common.truncation_report`（返回 `total/visible/truncated/empty_signal`，截断口径单一事实源）：`truncated=true` 判截断、两轮 `total` 不一致或调用失败判不稳定，任一命中留痕（判据 + 两轮证据摘要）后切换通道 B 重放并标注退化原因，禁止在截断/不稳定的通道 A 结果上做任何计数或裁决；③ `common.parse_container_rows` 复用 `truncation_report` 判定（语义零回归），通道 A 真机探活实证（`共 434 条` vs 可见 247 id）与该判据吻合；④ `selftest.py` 新增截断判定四态 + 复用零回归 + 分流表关键词契约断言。验证：`selftest.py` 50/50 PASS、Ruff 仅余 Python 3.8+ 兼容不适用项、真机探活数据与判据一致（434/247 → truncated=true）。契约边界：通道 A 调用与判稳主体为宿主层，脚本层不实现通道 A（禁止直连桥接 HTTP）；既有 `parse_container_rows` 行为零回归。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采（38 文件 / 447306 B / 9277 行 / 0 CR / 聚合 md5 `627ed054…`），合并后经 §7.7 唯一入口覆盖部署。
- **dir/legado-explore-fixer：MCP 调用双通道裁决落地与凭据自动探测（宿主 2027-01-01 裁决）**：① `SKILL.md` 新增 §6.2「MCP 调用通道裁决（双通道）」——通道 A（优先）由宿主经 dynamic-mcp 连接器中转，分组显示已连接 ≠ 工具可调用，无效判据（分组 `failed` / 工具缺失 / 枚举冻结 / 真机调用失败）任一命中须留痕退化通道 B；通道 B 为脚本层直连手机端 App 端点，凭据顺序「命令行/环境变量 > 自动探测桥接配置文件（首位 `D:\Tools\MCP_Bridge\dynamic-mcp.json`，存在即读 URL 与 Bearer Token，Web 端点由主机推导）> 向用户索要」；红线：禁止脚本层直连桥接聚合器 HTTP 服务，桥接文件仅作凭据来源读取。② `mcp_client.py`：候选链首位加入本机桥接聚合器配置（存在即读，跨机不存在时静默跳过）；`load_endpoint` 改为环境变量直供最高优先（原实现被候选文件存在性压制）；桥接文件读取容 BOM（`utf-8-sig`）。③ 借鉴独立技能连接层实证方法（方法借鉴、零指针零依赖）：SSE 流式响应新增 `select_sse_response` 按 JSON-RPC id 匹配，结果后追加通知事件不再丢响应，`_post` 接入。④ `selftest.py` 新增双通道契约回归：直供优先于自动探测文件、候选链首位路径断言、SKILL.md 通道章节关键词契约、SSE 匹配四态。⑤ `config.example.json` 与 `references/SOP` 同步凭据顺序。验证：`selftest.py` 50/50 PASS、通道 B 真机自检 `MCP_OK`（零环境变量，自动探测命中桥接文件）、Ruff 仅余 Python 3.8+ 兼容不适用项、通道 A 探活实测 `legado` 分组 `failed` 留痕退化。契约边界：脚本层不实现通道 A（禁止直连桥接 HTTP）；默认行为对既有断言零回归。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采（38 文件 / 442737 B / 9215 行 / 0 CR / 聚合 md5 `a14b422b…`），合并后经 §7.7 唯一入口覆盖部署。
- **dir/github-personal-manager：工作树干净守卫口径错位修复与执行层加固**：① `_sop_is_clean()` 全仓 `git status --porcelain` 被 9 个脚本复用，在「单 git 仓库、多独立 Skill」场景下把其它无关单元未提交改动误判为冲突（图谱 `trace_path` 坐实 10 个调用点）；新增 `_sop_is_clean_outside_scope` / `_sop_status_outside_scope` 与 `sop_worktree_add.sh --allow-outside-scope-dirty`（须与 `--scope` 同用，仅要求目标目录干净，只读列出并原样保留 scope 外改动，不改默认全仓干净门），`SKILL.md` 工作流五同步说明；② `sop_worktree_add.sh` 的 `git fetch` 原静默吞失败致可能基于陈旧主线建树，改为显式报错；③ `.git/info/exclude` 判据由 `grep -qxF` 改为 `grep -Fx` 确定性写法，与 `sop_worktree_cleanup.sh` 同款规避 `pipefail` 下 SIGPIPE 假阴性；④ 新增 `--branch` 重复 `--scope` 前缀校验与干跑时间戳重生成声明；⑤ `_sop_detect_local_origin` / `_sop_detect_origin_upstream` 在远端引用缺失时原静默输出 `0 0` 伪装已同步，改为向 stderr 明确告警并保留数值契约。验证：`bash smoke/run-smoke.sh` 由基线 109 PASS / 2 SKIP / 0 FAIL 升至 **114 PASS / 2 SKIP / 0 FAIL**（新增 5 条回归：scope 外脏改动放行且保持原样、scope 内脏改动硬停、隔离开关须配 `--scope`、重复前缀 rc=2、引用缺失显式告警）；全脚本 `bash -n` 通过；仓库 `run_all.py --scope dir/github-personal-manager` 23 OK / 0 FATAL；三技能零指针校验 0 命中。契约边界：默认行为与既有 109 项断言零回归，隔离模式仅由显式开关启用；`gh` 双账号登录态、外部 CLI 参数冲突与 ruleset 精确解析属环境/外部契约，未静默改动。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采（58 文件 / 571814 B / 9482 行 / 0 CR / 聚合 md5 `2af211d6…`）。
- **dir/legado-explore-fixer：三轮循环审计修复 4 项 P1 + 6 项 P2，解除与独立技能的文档指针耦合**：① `SKILL.md` 速查索引表被 `## 6.1` 正文整段插入并错位闭合，恢复表格结构并把 `6.1` 正文归位、修正 2 处索引锚点；② `container_rules.container_prune_verdict` 违背「证据不足 / 站点侧不可修 / 鉴权一律保留」权威口径，把 `NO_RESULT`、超时、鉴权/错误页等折叠为 `DEAD_NET` / `INVALID_RULE`，且精简剔除路径缺多轮稳定性门——改为仅明确连接层网络死且连续多轮 `STABLE_DEAD` 才剔除（HTTP 404/410 直接剔除），同步修正 `prune_dead_containers.py`（新增 `--rounds 2` 多轮观测与稳定性收敛）、`diagnose_containers.py`（`code is None` 按状态细分，超时/DNS/SSL 不判死）、判据文档与自检断言；③ `mcp_client.MCP.__init__` 默认参数在导入时求值使导入后设置的环境变量不生效，改为实例化时解析；④ SOP 中 `<a,b,c>` 取「首个非空」与代码按页取首项（可为空）口径冲突、`--web-sources` 参数归属错位、数量守恒 `max(0,...)` 掩盖重复多检、`sync_via_web --dry-run` 不落预览文件、本机路径与特定分组名硬编码、15 项未使用导入与 1 项未使用循环变量，均已修正；⑤ 解除 `references/方法论与生态参考.md` 对另一独立技能的点名指针与隐含指向，落实三技能零依赖、零隶属、零调用、零指针。验证：`selftest.py` 50/50 PASS、`run_all.py --scope dir/legado-explore-fixer` 23 OK / 0 FATAL、提交前全量钩子 33 OK / 0 FATAL / 0 WARN、结构/索引锚点/脚本索引/零耦合校验 `ISSUES 0`、文档命令与编排 14 步参数契约 0 错、Ruff 仅余 Python 3.8+ 兼容不适用项 `B905`；Web 真实态只读全量读取 3010 源、用户态 6 字段齐全；MCP 鉴权经 Bearer 令牌实测 `MCP_OK`。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采（38 文件 / 436806 B / 9139 行 / 0 CR / 聚合 md5 `5969848d…`），合并后经 §7.7 唯一入口覆盖部署。
- **dir/legado-source-doctor：三轮循环审计修复九项确定性缺陷，升级 v1.5.1（配置/判据/安全/协议/取证全链路）**：① `doctor_common.as_bool()` 归一布尔配置，`"false"/"0"/"no"/"off"` 不再被真值函数误判为开启（防 `delete_failed` 等破坏性开关误开）；② `judge_source_status()` 改为「有明确链路失败→失效；无失败但有核心链路状态缺失→未判定」，防部分缺失误判失效并误进删除清单；③ `doctor_pipeline.redact_args()` 脱敏 `--mcp-token`，`plan.json` 与标准输出零明文凭据（执行参数不变）；④ `doctor_diagnose.classify_error()` 将 `SelectorParseException`/`PathNotFoundException` 判定前移到源码行启发式 hint 之前，防误判为 JS 亚型并生成错误补丁；⑤ `doctor_check.replay_ckpt()` 超时批次 URL 不再计入 `done`，续跑可退避重试（同步修正固化错误契约的旧断言）；⑥ `doctor_lint.strip_js()` 增加正则字面量上下文与语句分号边界判别，消除除法误吞括号导致的括号误报与 `JS_REGEX_DIV_TYPO` 漏检；⑦ `doctor_prefilter._rank_update()` 归一 `lastUpdateTime` 数字/字符串排序键，防混合类型比较崩溃；⑧ `browser_probe._slug_of()` 以名称短前缀 + 主键短哈希避免长同名取证产物覆盖，`build_targets()` 回退 URL 时同步校正 `target_kind`；⑨ `doctor_common.select_sse_response()` 按 JSON-RPC `id` 匹配流式响应，防结果后追加通知事件丢响应。`SKILL.md` 用例计数同步 65→73，`selftest.py` 由 65 项扩至 73 项。验证：`selftest.py` 73/73 PASS（唯一入口 `doctor-selftest` PASS=1 FAIL=0）、仓库 `--tier 0,1` 33 OK / 0 FATAL、scoped `--tier 0,1,2,5` 16 OK / 0 FATAL、编译通过、CR=0、凭据脱敏端到端泄漏计数 0、图谱影响面 40 符号全在目标技能内。真机五链路端到端复验（Web/MCP 双服务可达、6 个离线画像真实样本）：七步闭环全跑通，`check_source` 5 源批检 61 秒无超时、诊断 4 源 57 秒、修复门拒绝 1 个未过复验的补丁并回滚、`writeback` 用户态恢复 5 源后 `user_state_diff=0`/`tech_changed=0`、未执行任何删除；报告数量守恒 `balanced=True`；全库 3010 源基线终检 `missing=0/extra=0/field_diffs=0/user_state_diff_count=0`。§7.2 实测列由 `gen-registry-row.cjs --ref HEAD` 复采（17 文件 / 272806 B / 5365 行 / 0 CR / 聚合 md5 `c24ff2bb…`），合并后经 §7.7 唯一入口覆盖部署。契约边界：R1/R2 修补范围仍限定 `.match()[n]` 与裸变量 `JSON.parse`，链式空对象访问（如 `JSON.parse(java.ajax(url)).data.x`）按既有契约判 `NO_PATCH`，不擅自扩大自动修补作用域。

## [2026-12-31]

### Changed
- **dir/legado-source-doctor：缺陷修复 + 零耦合第三观测点落地，升级 v1.5.0（真机全矩阵测试缺陷驱动）**：① 修复确定性 BUG——`probe_url_ex` 原先把非 http 地址先补 `http://` 再判别名，导致 `is_alias_source_url` 恒 False、真实别名标签仍发起探测并报 `UnicodeEncodeError`（与「别名标签不探测」红线相悖）；改为先判别名再补协议，`probe_bucket` 真机命中 `alias`。② 能力局限修复——`doctor_diagnose` 新增错误码 `EXPLORE_URL_JSON_SYNTAX` / 亚型 `EXPLORE_JSON_INVALID`，识别 App Gson 拒绝非严格 JSON `exploreUrl` 的异常并强制阶段归 `explore`、故障域 `rule`；`doctor_fix` 新增 `R4_EXPLORE_JSON_NORMALIZE`（`strict_explore_json()` 归一为严格 JSON，按 `标题::入口` 复验且要求 `explore_ok`）；`doctor_diagnose` / `doctor_pipeline` 新增显式开关 `--include-discover-failed`（需 `--sources`、默认关闭），把「仅发现失效但四链路正常」的有效源按发现阶段诊断并可走 E1，不改变有效/失效口径。③ 新增 `scripts/browser_probe.py`（纯标准库，零耦合编排外部 `chrome-devtools` 技能 + 本地有头浏览器：`detect` 探测技能安装/CLI/调试端口并在缺失时优雅降级退出 0；`drive` 以常驻 daemon + 新页锚定逐源取证，跳过 blocked 源；`consume` 归一 `browser_evidence.json`），`doctor_fix` 新增 `B1_CSR_WEBVIEW`（取证 `render_kind=csr` 且搜索页时给 `searchUrl` 合并 `{"webView":true}`，真机复验门不变），`doctor_report` 增浏览器取证分布，`doctor_pipeline` 透传 `--browser-evidence`/`--include-discover-failed`；证据只作归因与候选，不参与有效/失效裁决。④ 测试口径工具 `baseline_diff()` 默认忽略运行期 `respondTime`，防把被测系统自动刷新误判为基线漂移；`selftest.py` 由 58 项扩至 65 项（别名端到端、R4、发现失效可选诊断、B1/证据映射、基线对账、探测降级与目标构造、编排透传）。验证：`selftest.py` 65/65 PASS、项目级 `doctor-selftest` PASS=1 FAIL=0 SKIP=0、`py_compile` 全通过、真机浏览器 `detect/drive/consume` 实测产出 `browser_evidence.json`、CLI 干跑验证 R4/B1 候选生成、无外部技能名引用（`chrome-devtools` 为授权的零耦合编排对象）、无硬编码本机路径、CR=0。
- **dir/Workbuddy专属：wechat-article-to-ima dedupKey 全/半角标点归一（B 卡复盘根治入库标题漂移）**：B 卡实跑三向实证（进度 × KB 全量拉取 × 前缀模糊配对）坐实根因——服务端入库会把标题半角标点改写为全角（150 条 ingested 中 84 条漂移），`dedupKey` 不做全/半角等价 → 去重失配 → 同文重复入库且不可逆（KB「城市更新」folder 1033 条中 45 组重复/107 条，历史多轮重搜反复灌入）；KB 复核/report 幽灵判定按标题匹配随之失真（连拉两次 KB 集合完全一致，排除分页丢页）。修复：`state.js dedupKey` 增加全角→半角标点归一映射（，。！？：；、（）「」『』《》“”‘’＂＇．～·）后再比对，去重/KB 复核/report 共用该单一事实源；`SKILL.md`「不可用整标题精确比对」节同步内联实现与「双重漂移陷阱」（截断 30 字符 + 全角化）说明。裁决记录：曾实施 `mark-ingested --kb-title` 回写 KB 存储标题方案，黑盒测试 2 项红（KB 存储标题带 `.md` 后缀，破坏「进度 title=文章标题」契约），已撤销；键归一为根治且零契约破坏。验证：`test_state.js` 105/0（新增 4 项 dedupKey 归一回归）、`test_pipeline_contract.js` 181/0、`test_guide_reverse.py` 19/0、`--scope dir/Workbuddy专属 --project-tests` 15/15、Tier0/1 33 OK；§7.2 `wechat-article-to-ima` 实测列由 `gen-registry-row.cjs --rewrite` 复采。遗留：KB 内 45 组历史重复条目（开放接口无 delete 端点）交人工处理。
- **dir/legado-source-doctor：第二轮发现入口增量吸收，升级 v1.4.1（基于 3010 条真机基线四门裁决）**：以「复现性 / 可迁移性 / 区分度 / 边界清晰」四门逐项裁决，仅落地通过项并严守纯标准库、真机四链路为唯一交付事实、自包含不指名外部来源三条红线。① `doctor_common.py` 新增字符串感知宽松 JSON 解析（单引号、无引号键/值、字面量换行、尾逗号、多对象串联），51/51 条真机样本解析成功且均产出真实 URL 入口；② 新增受限 `page=1` 表达式求值器 `eval_page_one()` 与 `page_one_url()`（覆盖 `{{(page-1)*20}}`→`0`、`{{page-1==0?'index':'index_'+page}}`→`index`、`<a,b,c>` 角标首项，拒绝任意 JS 执行），修正旧实现把页码表达式统一替为 `1` 的首页入口错误；③ 新增 `rank_explore_entry()` 将 `/api/`、`.json`、静态资源靠后、列表页优先，同档保原序；④ `doctor_fix.py` 的 `explore_probe_key()` 接入 page=1 求值、入口排序与相对入口按 `bookSourceUrl` 补全，E1 扩展到「发现规则已存在但发现链路失败」的源（仍须 `explore_ok` 与四链路全绿真机复验、失败回滚）；⑤ `doctor_lint.py` 新增 `EXPLORE_URL_JSON_LENIENT` / `EXPLORE_KIND_API_HINT` 两个仅告警不判失效的静态提示；⑥ `SKILL.md`、`references/判定矩阵与失效口径.md`、`references/方法论与生态参考.md` 同步口径与裁决表；`selftest.py` 由 53 项扩至 58 项。否决项及依据：JS `exploreUrl` 静态 URL 提取（222 条中 107 条含静态 URL 但多为鉴权/API 端点或拼接碎片、仅 5 条有「标题::URL」配对，且目标 JS 源硬编码 URL 为 0）、离线迷你规则引擎与选择器派生质量门（本技能无 HTML 候选派生阶段，无真实调用点且违背最小自包含红线）、作者类名词表（属从零造源边界）。验证：`selftest.py` 58/58 PASS、项目级 `doctor-selftest` PASS=1 FAIL=0 SKIP=0、`py_compile` 全通过、3010 条基线全量回归零崩溃且发现入口可定位数由 1235 提升至 1706（+471）、外部来源名检索 0 命中、CR=0；§7.2 实测列由 `gen-registry-row.cjs --rewrite` 同源口径复采。
- **dir/legado-source-doctor：第三方最优解自包含移植，升级 v1.4.0（全量知识库研读 + 真机 E2E 缺陷复盘）**：完整研读 19 份知识库文档并复盘真机暴露缺陷，按四门裁决采纳并纯标准库重写：① 证据分桶 `probe_bucket()`（compliance/alias/blocked/dead/transient/ok），单次连通失败与访问控制不离线判死，仅明确 404/410 判 `DEAD_SITE`；② 故障域分层 `fault_domain()`（network/site/auth/limit/engine/rule/channel/unknown）与命中访问控制立即停手硬门；③ 别名/标签型 `bookSourceUrl` 不作主机探测；④ URL 字段禁用 XPath（源码 `AnalyzeUrl` 不做选择器解析，基线命中 16 源 / 23 处、无误报）；⑤ 发现入口结构化解析 `parse_explore_entries()` 与 E1 复用本站 `ruleSearch`（取代固定 `$.data[*]` 骨架，须按 `标题::入口` 真机复验）；否决 `header` 内层严格 JSON 校验（147 条真实源误报）与完整离线规则引擎运行时。`selftest.py` 由 46 项扩至 53 项；`SKILL.md` 与三篇 references 同步并全量匿名化。验证：`selftest.py` 53/53 PASS、项目级测试 PASS=1 FAIL=0 SKIP=0、`py_compile` 全通过、外部技能/仓库名检索 0 命中、CR=0。
- **dir/legado-explore-fixer：第二轮吸收——离线迷你引擎与解析降级链，升级 v1.2.0（真机 E2E 失败面驱动）**：对 8 个 GitHub 仓库（DandanLLab/legadoSkill、z1131392774/legado-book-source-skill、h11128/legado-cli、iatneh/legado-booksource-validator、wuwowudao/legado-bookforge、farfarfun-read/funread、z1131392774/legado-source-generator、jiwangyihao/legado-cli）与既有第三方技能实证核验后落地。① 新增 `scripts/rule_sim.py`——纯标准库离线迷你规则引擎（移植 `iatneh/legado-booksource-validator` engine.py 核心，MIT 归属标注）：HTML 解析/CSS 子集/Legado 链式语法/`##` 三段语义/`@js` 尾段拼接/JsonPath 子集，`preflight` 候选质量门（条目数/好链占比/书名像样度；`@js` 与模板类记「未判定」不误杀）；② `common.py` 分类入口解析降级链——`lenient_json`（无引号 key/单引号/尾逗号，真机复验青花鱼 39 分类/废文网 47 分类原 FAIL 转 JSON_LENIENT）、`extract_json_tail`（URL 前缀+JSON 段拼接剥离）、`extract_js_urls`（`@js:` 求值失败静态提取内嵌分类地址），`resolve_url` 页码表达式 ast 白名单求值（算术/比较/三元，page=1）并修正 `<a,b,c>` 为 Legado 按页取项语义（首项可为空）；③ `probe_dom.py` 候选接预验（确定差不出探测阶段），App 抓取失败降级本机直探（移动 UA、不走系统代理、只产候选）；④ `refine.py` 预验重排剔除确定差候选 + 派生为空注入 `ruleSearch` 同构候选；⑤ `retry_focused.py` 接口/静态资源地址排序降权（`NON_PAGE_RE`）；⑥ `explore_lint.py` 新增 `EXPLORE_URL_JSON_LENIENT`/`EXPLORE_KIND_API_HINT` 告警；⑦ `SKILL.md` 升 `metadata.version: 1.2.0`，两篇 references 补第二轮吸收映射（含不移植清单与理由）。验证：`selftest.py` 45/45 PASS（原 37 项全保留、新增 8 项）、`py_compile` 全通过、真机失败源离线复验通过、CR=0；§7.2 实测列由 `gen-registry-row.cjs --rewrite` 复采。

### Fixed
- **dir/Workbuddy专属：wechat-article-to-ima 全家桶 2026-12-31 校准（隔离区限流退避 + level3 轮次/文案 + 引导词与 SKILL.md 新入口口径对齐）**：① `pipeline.js`：`--ingest-quarantine` 增 KB 列表缓存（单次 run 内复用、复验后刷新）+ 403/200001 频率超限指数退避重试（1.5→3→6s，涵盖 `listAllKb`/`import_doc`/`add_knowledge`），`--ingest-pending` 同步接入重试；通用 `withRateLimitRetry` 收敛重复循环；修复隔离区补入逐篇全量拉取触发限流、需十余轮手工冷却的缺陷；② `level3_drive.js`：`--max-rounds` 默认 20→0（不限，直到本卡 stub 清零）、NaN 归安全值、连续 3 轮 stub 不减少自动停机护栏；「退役已删除页」文案改为「退役无正文/失效页」；③ `引导词.md` 四套（A/B/C/续跑守护）对齐检索新入口 `www.sogou.com/iweixin`（纯 HTTP 免 Cookie）、补 `level3_drive.js` 关键命令、`--verify-batch --batch-id "default"` 与隔离区限流提示；④ `SKILL.md` 全文校准旧「A 主检索路径 / B 有头兜底 / 无 Cookie 极易触发 ANTI_SPIDER / 一级二级解析」等口径；⑤ 契约测试白名单补 `level3_drive.js` 参数解析（`arg()`/`argv.includes`）。验证：`test_pipeline_contract.js` 181/0、`test_guide_reverse.py` 19/0、`--scope dir/Workbuddy专属 --project-tests` 15/15、Tier0/1 33 OK；§7.2 `wechat-article-to-ima` 实测列由 `gen-registry-row.cjs --rewrite` 复采。
- **meta / 测试资产登记：`dir/legado-source-doctor` 的 `selftest.py` 升入项目级测试清单**：`scripts/smoke/test_manifest.py` 新增 `doctor-selftest` 条目（scope=`dir/legado-source-doctor`、kind=regression、risk=offline、入口 `legado-source-doctor/scripts/selftest.py`），纳入 `run_all.py --scope dir/legado-source-doctor --project-tests` 统一调度（此前面向该 scope 的项目级测试为空）。验证：`run_all.py --list-tests` 可见该条，`--scope dir/legado-source-doctor --project-tests` 实跑 `SELFTEST: 44/44 PASS`；清单变更与技能测试文件同步提交于同日 meta PR。
- **dir/legado-explore-fixer：吸收公开校验器与站点体检经验，升级 v1.1.0（静态校验、未判定分桶、探测精修强化、数量守恒报告与一键编排）**：① 新增 `explore_lint.py`——发现链路离线静态校验（`exploreUrl` 三格式与解析漂移、分类项缺地址/重复/非 http(s)、`ruleExplore` 10 字段白名单与值类型、`##` 段数与空正则、连接符空分支、`{{ }}` 配平、Rhino 不支持语法为错误、`java.*` 非白名单与浏览器 API 误用为告警）；② 新增 `explore_report.py`——数量守恒式（总数 = 通过 + 规则失效 + 无可用入口 + 未判定 + 未检测）、检测四桶与根因、复测/精修/追加/终检/诊断汇总、证据链完整率与 8 节 Markdown；③ 新增 `explore_pipeline.py`——14 步固定编排 fail-fast，`build_plan` 纯函数与 `plan.json` 可复核，`sync`/`append` 默认预览，须 `--apply-sync`/`--apply-append` 才写；④ `common.py` 新增 `classify_detect_log`/`status_bucket`/`summarize_detect` 与 WAF/鉴权/限流根因码，日志缺「书籍总数」一律记未判定；⑤ `retry_focused.py` 入口启发式重排后截断、`WAF_BLOCK` 跳过、限流即停；⑥ `probe_dom.py` 页面体检（HTML/JSON/JSONP/WAF/字符集）与 `@json:`、href 模式双通道候选派生；⑦ `refine.py` 候选去重、`--min-books`/`--best-of`/`--only-url`/`--dry-run`、回滚读回核验与用户态差异核对（退出码 3/5）；⑧ `apply_to_file.py` 规则白名单清洗、入口重排状态码、临时文件原子写与 `RELOAD_MATCH` 回读、`--ledger` 台账与五维完整性核验；⑨ `verify_dual.py` 三层合取判定、内容样本未判定单列、`verdict_reasons` 原因码；⑩ 修复 `diagnose_containers.py` 缺 `--web-sources` 时全量误判 `SOURCE_NOT_FOUND`（书源状态三态化、未知态不下判据），`container_rules.py` 新增 `CONTAINER_NO_GROUP`（原误归 `CONTAINER_NO_TITLE`）；⑪ `prune_dead_containers.py` 新增破坏性门（须同时 `--apply --allow-destructive`，缺一仅落预览）；⑫ `source_classify.py` 双画像（`--profile explore|search`，默认发现链路口径）；⑬ `SKILL.md` 补齐描述五要素并升 `metadata.version: 1.1.0`，同步判定表/阶段表/脚本索引/红线/最小示例，三篇 references 与 `config.example.json` 同步。验证：`selftest.py` 37/37 PASS（原 15 项全保留、新增 22 项）、`py_compile` 全通过、12 个脚本 `--help` 冒烟通过、CLI 冒烟（lint/report/pipeline/apply/source_classify）通过、CR=0；§7.2 `legado-explore-fixer` 实测列由 `gen-registry-row.cjs --rewrite` 复采（36 文件 / 332771 B / 6840 行 / 0 CR / 聚合 md5 `83eddc21…`）。
- **dir/legado-source-doctor：吸收公开校验器与站点体检经验，升级 v1.3.0（静态校验扩容、UNJUDGED 分桶、精修多变体、基线保态与一键编排）**：① 静态规则链 `doctor_lint.py` 由 5 类检查扩到 12 类——顶层/规则字段白名单、类型约束（`header` 字符串、`concurrentRate` 字符串、`bookSourceType` 数字）、`replaceRegex` 段数与空正则、Rhino 不支持语法（`async`/`await`/`.then(`/`class`/调用处展开）、浏览器 API 误用与 `java.*` 白名单、文件源免目录/正文并提示 `downloadUrls`，括号配平改为先剥离字符串/注释再判，issue 附 `fix_rule`（R1/R2/R3）；② `doctor_check.py` 引入 `UNJUDGED` 独立分桶（批次超时或未返回不再默认有效），并一次性剔除 App 报「未找到源」的全部缺失源再重试本批；③ `doctor_diagnose.py` 增 `subtype`（NULL_ACCESS/JSON_SYNTAX/REGEX_DIV_TYPO/GENERIC/EMPTY_SEARCH）、`retryable`、`source_line_no`、`error_lines` 与 `SITE_BLOCK`/`SOURCE_NOT_FOUND`/`CHANNEL_BUSY` 错误码；④ `doctor_fix.py` R1 支持带 flags 正则、R2 泛化为任意 `JSON.parse(变量)`、R3 覆盖 floor/ceil/round/abs、S1 输出有序多变体（相对地址补全→charset 变体→9 条常见搜索路径，可选 `search_probe` 先探测），新增 `verify_strict` 复验门（书籍数>0、章节数>1）、异常安全回滚、`--dry-run/--only-rules/--select/--limit/--resume`；⑤ `doctor_prefilter.py` 连通性按 host 去重并输出 `waf_suspected`/`charset_hint`；⑥ `doctor_writeback.py` 新增 `--baseline` 整库恢复用户态 6 字段并对照基线终检（纯函数 `build_writeback_payload`）；⑦ `doctor_report.py` 增未判定分桶、诊断分布、未修分布与证据链完整率；⑧ 新增纯编排 `doctor_pipeline.py` 一键七步与 `build_plan` 回归；⑨ `SKILL.md` 描述补五要素并升 `metadata.version: 1.3.0`，三篇 references 同步。验证：`selftest.py` 37/37 PASS（原 23 项全保留）、`py_compile` 全通过、`run_all.py --scope dir/legado-source-doctor --tier 0,1,2,3,5` 0 FATAL 0 WARN、CR=0；§7.2 `legado-source-doctor` 实测列由 `gen-registry-row.cjs --rewrite` 复采（16 文件 / 170687 B / 3386 行 / 0 CR）。

### Fixed
- **dir/legado-explore-fixer：MCP Authorization 统一补 Bearer 前缀，修复环境直供裸令牌 401 鉴权失败（真机 E2E 暴露）**：`LEGADO_MCP_TOKEN` 直供裸令牌时 `MCP.headers` 发送 `Authorization: <token>`，App 端要求 `Bearer <token>`，返回 401「MCP 鉴权失败:Authorization 头需为 Bearer <token>」（真机复现；桥接配置文件路径因 Authorization 已带前缀不受影响）。修复：新增 `normalize_auth` 纯函数统一规范化（空值原样、无前缀补 `Bearer `、已带前缀不重复），`MCP.__init__` 接入；`selftest` 端点用例补规范化断言（空/None/裸令牌/已带前缀四种输入）。验证：`selftest.py` 37/37 PASS、`py_compile` 通过、CR=0；修复部署后真机 MCP 自检 `MCP_OK`。§7.2 实测列由 `gen-registry-row.cjs --rewrite` 复采。
- **dir/legado-explore-fixer：修复「环境变量直供端点且未设令牌」时 MCP 连接即崩（真机 E2E 首检暴露）**：`mcp_client.load_endpoint` 的环境变量直供分支在 `LEGADO_MCP_TOKEN` 未设置时返回 `None`，`MCP.headers["Authorization"]` 为 `None`，`urllib` 填写请求头时抛 `TypeError: expected string or bytes-like object, got 'NoneType'`，全部真机脚本在无令牌端点上不可用（桥接配置文件路径不受影响，其缺省本就回空串）。修复：直供分支改为返回 `env_token or ""`；`selftest` 端点用例补充无令牌分支（断言 `Authorization` 为空串而非 `None`）。验证：`selftest.py` 37/37 PASS、`py_compile` 通过、CR=0；修复部署后真机 MCP 自检 `MCP_OK`。§7.2 实测列由 `gen-registry-row.cjs --rewrite` 复采（36 文件 / 333352 B / 6850 行 / 0 CR）。
- **dir/legado-source-doctor：修复 Web 删除书源载荷格式与基线恢复漏掉 `bookSourceComment` 污染（v1.3.4）**：真机 E2E 收尾暴露两处缺陷——① `LegadoWeb.delete_book_sources` 以字符串数组 POST `/deleteBookSources`，App 侧 Gson 按 `BookSource` 对象数组反序列化失败（`Expected BEGIN_OBJECT but was STRING`），删除失效源链路在真实设备上不可用；新增 `delete_payload(urls)` 生成 `[{"bookSourceUrl": ...}]` 对象数组。② `--baseline` 保态恢复只覆盖用户态 6 字段，`check_source` 写入失效源的 `// Error:` 前缀 `bookSourceComment` 残留（实测 6 源）；恢复集合扩为 6 字段 + `bookSourceComment`，终检差异判定同步纳入。验证：`selftest.py` 44→46 项全 PASS（新增删除载荷与注释恢复回归）；真机实测删除 4 条测试源成功、6 条被污染注释按基线恢复后全库 3010 条与基线全字段 0 差异；§7.2 实测列由 `gen-registry-row.cjs --rewrite` 复采。
- **dir/legado-source-doctor：修复 `doctor_check --resume` 丢弃历史批次结果导致已校验源变 UNJUDGED（v1.3.3）**：原逻辑只用 JSONL 检查点的 `batch_urls` 过滤待跑集合，不把历史 `bad/good/timed_out` 回放进结果集，续跑后已完成的源全部落入「未判定」（真机复现：对已完成 5 源的 ckpt 加 `--resume`，输出由 `VALID 1/INVALID 6/SKIPPED 1/UNJUDGED 1` 退化为 `UNJUDGED 5/INVALID 3/SKIPPED 1`，且空批次被标 `timed_out`）。新增纯函数 `replay_ckpt(lines)` 回放 `bad/good/timed/missing` 并纳入 `done`，主流程续跑时先回放再仅跑剩余源；无待跑源时不再发空批次。验证：新增 2 项回归（回放与续跑后行状态、空输入 ∈ `selftest.py` 44/44 PASS），部署后真机 `--resume` 复跑状态分布与首跑一致。§7.2 实测列由 `gen-registry-row.cjs --rewrite` 复采。
- **dir/legado-source-doctor：真机端到端暴露的 4 个运行期缺陷修复（v1.3.2）**：① `doctor_common.sniff_charset` 的 `_GBK_RE` 误写为 bytes 字面量未编译，命中无 charset 响应时抛 `AttributeError`，使 `probe_url_ex` 返回 `CONN_FAIL_AttributeError`、正常 HTTPS 源被误判 `DEAD_SITE`（真机复现：`https://app-cdn.jjwxc.net`）；改为 `re.compile(rb"…")`。② `doctor_pipeline.build_plan` 未把相对 `--sources/--baseline/--config` 绝对化，而编排子进程 `cwd=scripts/`，相对路径解析失败（真机 E2E 首跑 `FileNotFoundError: fixture.json`）；改为按调用时 cwd 绝对化。③ 真机 Rhino 对 JS 缺陷输出本地化 `EvaluatorException`（「返回的值无效」「语法错误」）而非预期英文文案，原亚型判定失配导致 R1/R2/R3 不产出候选；`classify_error(err, line)` 增加出错源码行形态判据（`.match(...)[n]`→NULL_ACCESS、`JSON.parse(`→JSON_SYNTAX、`Math.xxx(/n)`→REGEX_DIV_TYPO），`doctor_fix` 候选分派改以亚型为主判据。④ `apply_r1` 支持字符串字面量接收者、`apply_r2` 的 `JSON.parse(...)` 参数从「仅裸标识符」放宽到无嵌套括号表达式（覆盖 `JSON.parse('…')` 字面量场景），同步放宽 lint 的未判空下标正则。验证：`selftest.py` 38→42 项全 PASS（新增字符集嗅探、路径绝对化、本地化亚型判定、按亚型分派候选 4 用例）；真机 E2E 夹具（1 真实好源 + R1/R2/R3/S1 合成源 + 4 分类样本）全链路复跑，R1/R2/R3 修复并真机复验通过、S1 多变体尝试后回滚、基线保态 0 差异；§7.2 实测列由 `gen-registry-row.cjs --rewrite` 复采。
- **dir/legado-source-doctor：修复一键编排把通用参数广播给不支持步骤导致真实端到端首跑中断（v1.3.1）**：`doctor_pipeline.build_plan` 原将 `--keyword/--mcp-url/--mcp-token/--web-url/--config` 无条件附加到所有步骤，`doctor_prefilter.py` 不识别 `--keyword` 直接 exit 2（真机 E2E 首跑复现）。改为按各脚本 argparse 真实支持面逐步骤白名单透传（probe：config+mcp+web；prefilter：config+web；check/diagnose：config+mcp+keyword；fix：config+mcp+web+keyword；writeback：config+web+baseline；report 无外部参数）。同步按自包含要求清除技能内对其他技能、市场或外部工具名的指向与来源指名：`references/方法论与生态参考.md` 第 5 节改写为不指名的外部经验规则表，桥接配置表述通用化（不再出现外部聚合器名）。验证：新增回归用例「编排：各步骤只透传自身支持的参数」覆盖 7 步参数白名单（`selftest.py` 38/38 PASS），`py_compile` 通过，真机端到端夹具全链路复跑通过；§7.2 实测列由 `gen-registry-row.cjs --rewrite` 复采。
- **dir/chrome-devtools：临时 profile 复用前做过期检查，修复「调试浏览器登录态不继承」**：`start_helpers.cjs` 的 `prepareTempProfile` 原先只要临时目录存在即无条件 `reused=true`，源头 User Data 更新的 Cookies / Login Data / Local State / Preferences 永不进入副本（实测 9223 实例沿用旧快照、站点仍为未登录态）。修复：新增 `findStaleCriticalFiles` / `syncCriticalFiles`，复用前按关键登录态文件 mtime+size 判定过期并增量刷新（被占用时保留旧副本并计数）；`start.cjs` 输出刷新结果；新增 T23 回归用例，`localize.test.cjs` 26 项全通过。§7.2 `chrome-devtools` 实测列同步复采。
- **dir/Workbuddy专属/wechat-article-search：搜狗微信检索改走 `www.sogou.com/iweixin` 新入口，修复「出口 IP 封锁」误诊**：实测旧入口 `weixin.sogou.com/weixin?type=2` 已返回 HTTP 302（137 字节空壳页），而 `httpGet` 丢弃状态码且不跟随重定向 → 正文落入 `isAntiSpider` 长度兜底被误判为 `ANTI_SPIDER`，导致卡片 A 连续两轮被误记为 `antispider_partial`。修复：`search_wechat.js` 新增 `httpGetMeta`（暴露 statusCode、按 host 设 Host/Referer）、`buildIweixinUrl` 与 `parseArticlesFromIweixinHtml`（解析 Next.js 流式 SSR 的 `article.result-card`，直出 `mp.weixin.qq.com` 直链）；新入口优先、不可用才回退旧入口，瞬时失败做 2 次短退避重试；`--from-html` 同时兼容新旧入口 HTML。同步 `wechat-article-search/SKILL.md` 与 `wechat-article-to-ima/SKILL.md`（Cookie 改为可选、封锁判据改用新入口交叉验证、禁止再以旧入口空页判「出口 IP 封锁」）。验证：新增 `tests/fixtures/sogou_iweixin.html` 与 NW1–NW8 回归用例（`run_tests.js` 67 PASS / 0 FAIL、`test_cli_contract.js` 17/17、`--scope dir/Workbuddy专属 --project-tests` 15/15、Tier0/1 33 OK）；真实网络实测「工程总承包 -n 5」得 5 条、`-n 2 -r -d 365` 抓 6 条并 2/2 解析直链成功。

### Changed
- **meta / AGENTS.md §7.2：实测列由唯一生成器 `gen-registry-row.cjs --rewrite` 复采**：更新 `wechat-article-search`（14 文件 / 142304 B）与 `wechat-article-to-ima`（29 文件 / 537602 B）两行，并顺带校正 `workflow-distill`、`github-personal-manager` 两行既有陈旧实测值。

## [2026-12-30]

### Fixed
- **dir/Workbuddy专属/wechat-article-to-ima：续跑守护契约加固与 Cookie 三键预检假绿修复**：基于 A 卡出口 IP 封锁与 A/B/C 三卡「`report closed=true` 但仍有 5/20/14 词未搜」实跑证据，定位并修复五项契约缺口——① `check-deps.js` E3 由两键松判改为与消费脚本一致的 `SNUID + (SUID|cuid) + SUV` 三键全判据，消除缺 `SNUID` 或缺 `SUID/cuid` 时的假绿；② `chromeDevtools.installed` 去除对运行期 `local-config.json` 的依赖，仅判委派目标 `start.cjs` 存在，避免清理后假阴性；③ `state.js update-card` 补接 `--folder-id` 回写实时解析所得目录标识，并以真值判断防止空串缺省值在常规更新时清空既有值；④ `diff-keywords --json` 增 `pendingDrift` 命名漂移告警（不改 `remaining=[]` 唯一机读判据）；⑤ `report --json` 增 `keywordCoverageNote` 提示。`SKILL.md` 同步精确口径，新增「冷却与全局熔断短路」「关键词覆盖唯一机读判据」两章，消除「免 Cookie / 2 级兜底」与可选依赖旧表述冲突，步骤 12 清扫白名单收敛为指向「收尾清扫」单一权威定义。验证：23 项新回归用例按 §9.4 复用优先并入 3 个已登记测试文件，全量 12 套 JS 测试 514/514、引导词逆向门禁 19/19、部署一致性 10/10 全绿；§7.2 实测列由唯一生成器复采（**29 文件 / 536982 B / 7653 行 / 0 CR / 聚合 md5 `c84ab945…`**），合并后由 §7.7 唯一入口从 main blob 覆盖部署。

## [2026-12-29]

### Added
- **dir/legado-source-doctor：迁入书源五链路体检与自动精修自包含目录型 Skill**：以本地书源 JSON 或 Web/MCP 双服务实时书源为输入，完成预筛、五链路实测（搜索/详情/目录/正文/JS-规则-正则）、规则自动精修、真机复验、保态回写与失效源处置闭环。15 文件自包含（SKILL.md、配置模板、3 篇 references、10 个纯标准库脚本 + 回归自检）；跨机兼容，端点/凭据由命令行、环境变量或配置文件提供，不硬编码本机路径与地址；已剔除对其他技能的提及与指向，并清除审计文件与审计产出物。部署态无同名目录，登记于 `AGENTS.md` §7.2.1 未部署补充表。验证：`scripts/selftest.py` 23/23 PASS、Tier1 结构冒烟合法、仓库 smoke 与远端 CI 全绿。
- **dir/legado-explore-fixer：迁入发现链路专项自包含目录型 Skill**：覆盖书源发现分类入口 `exploreUrl`、发现列表规则 `ruleExplore`、URL 边界与发现容器治理（来源确认、全量检测、多入口复测、DOM 逆向与真机精修、保态写回、三层终检、容器准入剔除与分层诊断修复闭环）。33 文件自包含（SKILL.md、配置模板、3 篇 references、28 个纯标准库脚本 + 离线契约回归自检）；跨机兼容，端点/凭据由命令行、环境变量或配置文件提供，不硬编码本机路径与地址；已剔除对其他技能的提及与指向，并清除审计文件与审计产出物。部署态无同名目录，登记于 `AGENTS.md` §7.2.1 未部署补充表。验证：`scripts/selftest.py` 18/18 PASS、真机冒烟全量发现检测 55 源 PASS 46 / NO_RESULT 6 / FAIL 3、仓库 smoke 与远端 CI 全绿。
- **meta / 部署登记：将 `dir/legado-source-doctor` 与 `dir/legado-explore-fixer` 由 §7.2.1 未部署补充表升入 §7.2 已部署主表**：两行实测列均由 `scripts/gen-registry-row.cjs --skill <name> --ref main` 唯一生成器复采整行替换（15 文件 / 105673 B / 2234 行 / 0 CR，聚合 md5 `53cd9c94…`；33 文件 / 214276 B / 4506 行 / 0 CR，聚合 md5 `32957887…`），供合并后经 §7.7 唯一入口 `scripts/deploy-skill.cjs` 覆盖部署到用户级 skills 目录。

## [2026-12-28]

### Removed
- **meta / 记忆体系：清理已注销的两项本地文件读写与全盘检索 MCP 服务的文档引用**：两项服务已从聚合器配置注销且本机安装包、命令入口与缓存已清理，同步移除 `Memory-Data/Memory-入口能力与图谱.md` 分组表 2 行及 `Memory-Data/Memory-多工具协同SOP.md` §6-1~§6-8 中相关步骤与示例，保留原有章节编号，本地检索路径统一由 WorkBuddy Glob/Grep 与代码图谱承担。验证：记忆体系 `test_memory_system.py` 35/35、`memory-mgr.py --no-interactive verify` 五项全过；远端 CI 见本轮合并请求。
- **meta / 全仓库：注销 MiMo 与 REA 两套独立无关对象的全部活跃残留**：按「独立词段」口径（排除 `read`/`reason`/`real`/`README` 等仅含字母子串的普通词）全仓内容与代码级搜索，确认 7 项本体文件（`mimo_mcp.py`、`mimo-code-collab/` 6 文件）、19 文件 87 行引用、1 个未跟踪历史压缩包与 `.mimocode` 生态衍生残留。本轮清理：①删除本体与 `mimo_mcp.py` 密钥豁免（`EXEMPT_SCAN_PATHS` 置空）；②摘除 `AGENTS.md` §1.2/§2.1/§2.3/§3.2/§7.2.1/§8.1 登记与目录计数（14→13）、`.githooks/pre-commit` 与 `scripts/sop_scope_check.sh` 放行清单、`README.md` 第 6 项与详细说明第 6 节并重编号；③移除 `Memory-Data` 中 MiMo 自动激活条目与停用注记；④删除 2 篇 REA 专属方法论文档并泛化另 2 篇中的 REA 特指表述；⑤移除 `code-review-combo` provider 配置中的 MiMo 模型条目、`github-personal-manager` 与 `Workbuddy专属` 的 `.mimocode` 排除逻辑与宿主路径；⑥删除未跟踪的 MiMo 安装存档压缩包。`CHANGELOG.md` 历史流水与工作区/GoodSync 历史日志按事实留痕原则不回改。验证：仓库冒烟与记忆体系验收、部署一致性校验见本轮提交记录。

## [2026-12-25]

### Changed
- **dir/Workbuddy专属/wechat-article-to-ima：基于卡片 A 与续跑守护实跑证据优化四套引导词，并完成双态闭环**：实跑卡片 A 与 A/B/C 续跑守护，定位 6 项文档/代码/报告口径落差（report 的 closed=true 不覆盖关键词覆盖层；A/B/C 缺 --verify-batch 门禁；--search 描述过时；有头浏览器与 Cookie 预检门控缺失；F4a 熔断未收敛全部未搜词；守护缺 nextRetryAt 冷却与跨卡全局熔断短路）。四套引导词按实跑证据校准，契约门禁 174/174、反向门禁 19/19 全绿；经 worktree → commit → push → PR #280（CI 全绿）→ 合并 main（f7581f8），清理工作树与本地/远端分支、stash 后，经 §7.7 唯一入口从 fresh main blob 覆盖部署，29/29 三项判据全过、部署态专有物 ima_credentials.json 保留。§7.2 实测列由唯一生成器复采：29 文件 / 523692 B / 7524 行 / 0 CR / 聚合 md5 4366c29a…。


## [2026-12-22]

### Fixed
- **dir/code-review-combo：以本技能三路审计自身，循环迭代 3 轮修复 `audit_quality_gate` 的 Q4 假绿**：用户要求「循环迭代的审计并修复技能 code-review-combo」。按 `audit_target_type=skill-dir` 走宿主静态直读路径（主体为 .md），三路审计（宿主 delegate 主审 + review-spd 五焦点 + SA-1~9 / TR-1~6 质量镜）。**第 1 轮**坐实 F-A1（medium）：`scripts/audit_quality_gate` 的 Q4 判据（双口径覆盖率冲突倍差≥2）无任何测试覆盖——自检 3 组 fixture 与 `guard.sh` (i) 反向测试均只测 Q1/Q2/Q3；且自检块 `audit()` 与主校验重复定义、自检不含 Q4，形成「自检绿 ≠ 主校验对」的假绿；另有 `require("child_process")` 未使用死代码。**第 2 轮**修复：提取唯一 `auditReport()` 实现（单一事源），自检改走同一函数并新增 2 组 Q4 fixture（倍差 2 应 WARN / 倍差 1 应 PASS，自检 3/3→5/5），删除未用 require；反向测试注入 Q4 判据失效后自检明确报 `FAIL Q4 双口径冲突`、guard (i) exit 1，还原后全绿——同时修复本轮引入的 guard 断言回归（硬编码 `SELFTEST PASS 3/3`→`5/5` + Q4 覆盖断言）。**第 3 轮**确认 F-A1 消除（`auditReport` 唯一定义 / Q4 双 fixture / 死代码清零 / 边界退出码语义正确）、无新增阻断性 BUG。验证：guard.sh / test_merge_reports.sh / verify_matrix.sh / audit_quality_gate --self-test 5/5 全绿；仓库 smoke tier0-3+5+6 **78 OK / 0 FATAL / 3 WARN**；全文件 CR=0；advisory 语义（不重判不阻断、退出码恒 0）与 bash+node 零依赖契约保持。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采。

### Changed
- **dir/code-review-combo：README 清理冗余历史 + 模块化重组（file-structure-organizer 12 条强制要求）**：用户要求清理 README 冗余/非必须信息/非必要历史记录/修改记录，并做模块化排版改造（合并同类、强关联毗邻）。清理：①头部 v1.2.0/v1.1.0/v1.0.1 三条能力变更史（CHANGELOG 已有权威记录）；②§6.6 同步记录 15 行历史修改记录→精简为指向 CHANGELOG 的当前态指针；③§7.3 逐项明细表由 8 列（含「为何本地化/实现路线/在原文件改了什么」等历史与修改记录）精简为 4 列当前态（内容/落点/用途），历史归 CHANGELOG。模块化重组：①文首加 8 行速查索引（第 6 条常用前置 + 第 10 条导航豁免）；②§7.5 跟进 SOP 移入第六章成为 §6.5（同类合并：两个跟进操作章节合一）；③原 §6.5 检查脚本并入 §6.3（同流程相邻）；④修 6.1.2/6.1.3 编号乱序（借鉴来源原误排在映射说明之后）；⑤章号重排为一~八连续、6.1~6.7 连续、7.1~7.4 连续；⑥14 个前向引用改后序/自然描述、5 个悬空引用（§7.5→§6.5）修复。**功能保真**：上一轮补齐的上游跟进闭环 8 环节（来源表/触发条件/检查命令/检查脚本/保全清单/SOP 三情形/地图/收尾核对）全部保留，Agent 模拟走查跟进命令仍可执行（delegate v1.14.17 / tri-review 1.7.0 / council da4144a）。验证：`single_audit.py` 六类违规清零（error 15→0、FWD 14→0、DANGLING 1→0、导航可达 8/8）；12 条强制要求逐条复检全通过；`guard.sh` 全绿（含 (h)(i)）；仓库 smoke tier0-3+5+6 **78 OK / 0 FATAL / 3 WARN**；README 80531→59447 B（-26%）、CR=0；备份 `README.md.bak` 已生成并被 gitignore 忽略。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采。
- **dir/code-review-combo：深度审计 README 上游跟进机制并补齐新移植资产覆盖（G1–G8）**：用户要求审计开发态 README 是否仍能稳定支持「Agent 阅读后自行检查上游更新 + 快速跟进」，尤其本轮新添加功能/代码/技能。深度审计结论：原资产（delegate / review-spd / 三项融合范式）跟进机制完整，但新移植资产（review-quality-metrics.md / audit_quality_gate / tri-review / council 来源）存在 8 项缺口——§6.2 无新触发条件、§6.3 无新来源检查命令、§6.5 检查脚本未含、§6.7 保全清单无 ⑦⑧、§7.5 无情形 C、§6.1.1 无新来源表、§7.1 地图无 URL/版本、§6.4 收尾未核新项；即 Agent 读后**无法自检新资产上游更新**，与用户「必须实现」要求冲突。逐项补齐：①新增 §6.1.3「借鉴方法论来源」表（tri-review SkillHub `v1.7.0` MIT + council GitHub `da4144a`，含已借鉴/未借鉴清单与「理念供给方非镜像、不覆盖文件」判定原则）；②§6.2 触发条件 5；③§6.3 两来源实测可用检查命令（SkillHub API 取 latestVersion+changelog、GitHub commits/文件 blob SHA）；④§6.5 检查脚本补两命令；⑤§6.7 保全清单加 ⑦（质量镜 MIT 署名+理念口径+绝不引入治理层）⑧（advisory 零依赖不重判不阻断）；⑥§6.4 收尾与 §7.5 结尾核对项同步，并修正①旧表述「中文 1.1.0」→「v1.14.17 纯镜像」；⑦§7.5 新增**情形 C**「借鉴方法论来源更新 SOP」（比对版本/SHA→判断相关性→理念吸收非复制→脚本层同步→收尾，明确拒绝治理层/审批门/Debate Loop）；⑧§6/§7 开头声明改为「5 类来源 + 三情形」。验证：**Agent 模拟走查 §6.3 全部 5 类来源检查命令实测通过且返回值与基线全一致**（delegate v1.14.17 / review-spd d5d3477 / 三范式 3eb0550·37e2c6c·ca48847 / tri-review 1.7.0 / council da4144a）；guard.sh 全绿（含 (a) 引用存在性 / (h) / (i)）；仓库 smoke 78 OK/0 FATAL；README CR=0。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采。

### Added
- **dir/code-review-combo：借鉴移植「审查质量自证镜」——覆盖度账本 + 反证据关闭门 + 严重度校准（advisory 增强）**：用户以 find-skills-enhanced（六层搜索）+ github-repo-downloader（GitHub API 按 Star 排序）+ deep-discuss（7 阶段含 5Why/Premortem）序贯执行三任务（完整分析→技能发现→深度借鉴移植）。搜索得候选：SkillHub `tri-review` v1.7.0（MIT，1284 下载）、GitHub `csy-csy123/pr-review-agent-council`（88★，Debate Loop + AI Judge 六维）、`tirth8205/code-review-graph`（33254★，图谱+爆炸半径，与本地 codebase-memory 重叠）、`pbakaus/impeccable`（129347★）等。deep-discuss 裁决：combo 缺的不是发现能力而是**审查过程可自证性**（零问题报告无法自证「查了什么」、单源/disputed 项无关闭状态、定级无 rubric）；仅借鉴理念（非逐字复制、MIT 署名、不引入依赖/审批门/治理闸），**未借鉴** tri-review 15 闸治理层/双审批门/council Debate Loop（违反 combo 单一写者+确定性合并+全自动化契约）。落地：①新增 `local/review-quality-metrics.md`（覆盖度账本双源分离 `self_reported`/`machine_observed`+gaps+四数收尾+双口径冲突倍差≥2 判 CONFLICT；反证据关闭门三态 `confirmed`/`ruled_out`/`open_proof_gap`+关闭句强制+四类不算反证据；严重度四档判据+可达性前置+校准自检）；②新增 `scripts/audit_quality_gate`（bash+node 零依赖 advisory 校验器，Q1 四数收尾/Q2 关闭证据/Q3 定级可追溯/Q4 双口径冲突，`--self-test` 三组 fixture；只读不重判不阻断，退出码恒 0）；③`SKILL.md` Stage3.5 引用质量镜（advisory）；④`guard.sh` 新增 (i) 检查（自检 3/3 + 反向测试 WARN 判别力 + advisory 不阻断）；⑤README §6.6 同步记录 / §7.2 地图（补 ocr-safe 与两个新文件）/ §8 验证清单同步。验证：`guard.sh` 全绿（含 (i)）、反向测试注入缺陷（WARN 恒不输出）后 (i) 如期 FAIL（exit 1）、逐字节还原后全绿；`test_merge_reports.sh` / `verify_matrix.sh` PASS；仓库 smoke tier0-3+5+6 **78 OK / 0 FATAL / 3 WARN**；全文件 CR=0、`audit_quality_gate` mode 100755。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采。

### Changed
- **dir/code-review-combo：上游 open-code-review-delegate 文档副本跟进至 v1.13.3 → v1.14.17（§6 上游演进跟进 SOP）**：例行按 README §6.3 检查上游发现 `alibaba/open-code-review` 最新 release 为 `v1.14.17`（仓库最新 commit `d4b858c`，本地 `ocr --version` 实测 `v1.14.17 (b3d51d12)`），而 combo 内嵌 doc 副本仍为 v1.13.3 纯镜像。变更：delegate `SKILL.md` 按 §7.5-A 整文件覆盖上游 v1.14.17 正文并补回本地增强（顶部镜像声明版本号 → v1.14.17、`disable-model-invocation: true`、`version` 注释实测值 → v1.14.17）；上游实质增量 = description 重写（host-agent 模型复用 vs native pipeline 二选一）、Step 1「跳过 OCR provider 设置与 `ocr llm test`」提示、`--from` 无 `--to` 时 preview/rule 默认 HEAD、Step 2 `rule` 补 range/commit 参数、Step 4「host-driven 行为变化审查」+「删除接口无新增行也须关注」、Step 6「识别 review mode=delegation」+「material behavior change 独立报告」、Gotchas「No LLM needed on OCR side → Host-driven analysis」、Troubleshooting 补 CLI 未安装处理。**JSON Schema（8 类 `category` / 4 类 `severity`）与 `ocr delegate preview/rule --format json` 契约零变化**，对 combo Stage1/Stage3 与 delegate 第三源无破坏影响。断言式 `diff` 确认与上游正文仅 version 注释 1 处本地增强偏离。文档同步：README §6.1 注意 / §6.4 基线 / §6.7 保全清单① / §7.2 地图 / §7.5 模板、`SKILL.md`、`local/setup.md` 当前态版本引用全更新为 v1.14.17；§6.6 同步记录新增 2026-12-22 行（历史记录行不回改）。review-spd 真上游仍冻结 `d5d3477`、combo fork 副本 `35cc1e8` 领先上游，三项融合范式 blob SHA（`3eb0550`/`37e2c6c`/`ca48847`）复核一致，均无需跟随。验证：`guard.sh` / `test_merge_reports.sh` / `verify_matrix.sh` / 仓库 smoke 全绿。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采。

### Fixed
- **dir/policy-audit：需求1-4落地 + code-review-combo 三轮审计加固（v1.3.0 → v1.4.0）**：应消费者视角审计需求，补齐四项能力并维持原架构。①需求1：extract_pdf.py 增加绝对路径/存在/非空/.pdf 前置核验与可读性核验，SKILL.md Phase1/异常处理同步；②需求2：新增核心铁律「全文必读」，脚本输出「全量阅读核验」（总页数=已提取页数）；③需求3：新增 Phase 3A「初析后信息缺口复核」，建立「信息缺失问用户 / 价值取舍请用户裁决 / 技术口径内部裁决」分层；④需求4：新增 references/sales-promise-check.md（主动询问销售承诺 + 保险法第10/17条与监管文件依据 + 四列核验矩阵 + 取证动作），矩阵新增 L 组6项，报告第8章承载比对小节。借鉴 insurance-mislead-detect 的误导话术规则与保盾的法条依据，弃其付费网关与销售立场话术。随后以 code-review-combo 三轮循环审计（文本层/功能层/契约层）修复共 13 项 BUG：英文残词、矩阵组序、outdir校验、清单数字、需求1契约矛盾、空全文检查顺序、模板注释形态、个性化金额残留、inflation除零与负数幂失真、nominal_irr全零现金流误判、universal_fv账户负余额、death_scenario首年身故高估、文档与代码契约不同步。验证：功能测试0失败、多参数组合回归全绿、结构校验 Skill is valid、extract_pdf 正反用例、英文残词/个性化/历史BUG关键词全0、CR/BOM 0。§7.2 实测列由唯一生成器 --ref HEAD 复采：**10 文件 / 83202 B / 1343 行 / 0 CR / 聚合 md5 `4a701008…`**。部署态由 main blob 经 §7.7 唯一入口覆盖（写后三项判据核验）。
- **dir/code-review-combo：`ocr-safe` 补齐另一 shell 会话注入的 Windows 深层 TMP 形态（上轮修复的盲区）**：上轮新增的 `scripts/ocr-safe` 仅归一化 POSIX 绝对路径（`/tmp`），但另一 shell 会话把 `TMP`/`TEMP` 注入为 Windows 形态深层路径（`.../WorkDaddy/client-tmp/<子目录>`），该形态被原样放行，`ocr` Go 二进制 `captureWorkspace` 仍报 `The system cannot find the path specified.` / `prepare code tools: capture workspace: ...`。实测坐实：直接调 `ocr review` 失败、把 TMP 改为 Windows 标准临时目录即 `exit 0`；经旧 wrapper 跑同一坏 TMP 仍 `exit 1`。修复：判据从「仅 POSIX 绝对路径」扩展为「POSIX 绝对路径 **或** 含 `client-tmp` 段的 Windows 路径（正斜杠/反斜杠两种写法）」，命中后统一归一化到 `$LOCALAPPDATA/Temp`（`OCR_SAFE_TMP` 可覆盖）；标准临时目录、用户自定义路径、相对路径一律原样保留（契约保真，不越界覆盖合法 TMP）。文档：`SKILL.md`「Windows 路径注意」补两种 shell 形态说明与「禁止直接调 `ocr review`/`ocr scan`、必须走 `ocr-safe`」硬约束，Stage1 注释与失败处理段同步；`local/setup.md` §3.1 补另一 shell 形态与实测结论。`tests/guard.sh` (h) 由 4 用例扩至 **7 用例**（新增 Windows `client-tmp` 正斜杠 / 反斜杠归一化 + 用户自定义路径保真）。验证：反向测试注入缺陷后 (h) 用例 2/3 如期 FAIL（`exit 1`）、逐字节还原后全绿；`guard.sh` 7 用例全过；用户复现场景经修复 wrapper 实跑 `ocr review --preview` `exit 0`；仓库 smoke tier0-3+5+6 **78 OK / 0 FATAL / 3 WARN**；全文件 CR=0、`ocr-safe` mode 100755。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采：**31 文件 / 308448 B / 5014 行 / 0 CR**（旧 31 文件 / 305644 B / 4986 行）。合并后须在 fresh main 经 `scripts/deploy-skill.cjs --all --verify` 校验门禁并覆盖部署 combo（写后三项判据核验）。


## [2026-12-22]

### Fixed
- **dir/code-review-combo：ocr review/scan 在 WorkBuddy Bash 报 `capture workspace: path not found` / `The system cannot find the path specified.` 根因修复**：实测坐实根因不在 `--repo` 路径格式（正斜杠 / 反斜杠 / cwd 三种方式全部无效），而在 **`TMP`/`TEMP` 被 WorkBuddy Bash 注入为 POSIX 路径 `/tmp`**（底层映射到 `.../WorkDaddy/client-tmp/<子目录>` 这类深层路径）；`ocr` 是 Go 二进制，其 `captureWorkspace` 阶段创建临时文件不认该路径，Go 在 Windows 上 `os.TempDir()` 只读 `TMP`（实测 `TMPDIR`/`TEMP` 均无效）。定位链：从二进制符号 `internal/diff.captureWorkspace` + `capture workspace: %w` 错误模板 → git 包装器确认失败发生在调用 git 之前 → 逐变量测试确认仅改 `TMP` 为 Windows 路径即 `ocr review --preview` exit 0 → 逐级路径测试确认 `WorkDaddy/client-tmp/<子目录>` 深层路径不被接受、`%LOCALAPPDATA%/Temp` 等标准临时目录可用。修复：新增 `scripts/ocr-safe` 包装器（参数原样透传），自动把 POSIX 绝对路径 `TMP`/`TEMP` 替换为 Windows 标准临时目录 `$LOCALAPPDATA/Temp`（可经 `OCR_SAFE_TMP` 覆盖），`--print-env` 内部模式供离线测试；`SKILL.md`「Windows 路径注意」扩写 TMP 陷阱 + 改用 `ocr-safe` 的 Stage1 命令示例 + 失败处理新增「非 Key 类启动失败先排除 TMP」；`local/setup.md` 新增 §3.1 TMP 陷阱自检；`tests/guard.sh` 新增 (h) 归一化检查（POSIX→Windows / Windows 原样 / 相对路径原样 / 覆盖 4 用例），反向测试注入缺陷后 (h) 如期 FAIL（2 用例命中、exit 1）、逐字节还原后复验全绿。验证：`guard.sh` 全绿、`ocr-safe` 实跑 `ocr review --preview` exit 0、仓库 smoke tier0-3+5+6 **78 OK / 0 FATAL / 3 WARN**、全文件 CR=0、`ocr-safe` mode 100755。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采：**31 文件 / 305644 B / 4986 行 / 0 CR / 聚合 md5 `7d1b9701…`**（旧 30 文件 / 296528 B / `1fa3b39d…`）。合并后须在 fresh main 经 `scripts/deploy-skill.cjs --all --verify` 校验门禁并覆盖部署 combo（写后三项判据核验）。


## [2026-12-21]

### Added
- **dir/policy-audit：新增投保人视角商业保险合同审计技能（v1.3.0）**：以投保人 / 被保险人 / 受益人立场对上传的养老 / 年金 / 分红 / 重疾 / 保障 / 万能型商业保险合同做全维度、全矩阵、全边界条件审计，产出大白话、结构化、结论先行的自包含 HTML 报告（可转 PDF）。核心纪律：立场唯一、A—J 十组约 70 项 + K 组专项速查逐格核对、缺关键信息硬门禁交互询问、结论唯一且附推理链、所有数字脚本重算、原文引用下限（每条主要结论附原文+页码）、必述风险清单。9 文件自包含（SKILL.md + 4 references + 3 scripts + 1 HTML 模板），**无任何姓名 / 年龄 / 城市 / 保单号 / 具体金额等个性化信息硬编码**，通用适配任一商业保险合同。验证：全文件 CR=0、无五类禁入库文件、本地 smoke 32 OK / 0 FATAL、scope `dir/policy-audit` 校验通过、脚本 --demo 与 py_compile 通过。§2.1 清单由 `sync-scope-manifest.py --update` 登记（目录型 13→14）；§7.2 实测列由 `gen-registry-row.cjs --rewrite --ref HEAD` 复采：**9 文件 / 67443 B / 1161 行 / 0 CR / 聚合 md5 `d5340534…`**。部署态由 main blob 经 §7.7 唯一入口覆盖（写后三项判据核验）。


## [2026-11-20]

### Fixed
- **file/skill-forge：code-review-combo 审计 5 项 finding 逐一实测坐实并修复（PR #265，merge `53d957e`）**：以 `code-review-combo`（PR #262 升级版 Skill 结构镜 SA + 文本规则镜 TR）静态审计元技能自身，产出 5 项 finding 后逐条用确定性脚本实证，遵循 2-2「先复现 / 最小修复 / 联动验证」纪律。**F1（medium，双源 confirmed）**：维度1 的 1.13「非空字符串」与 L178/L236「数组变体不判违规」口径冲突且与 1.18 重叠 → 1.13 纯化为非空性检查、1.18 定义为形态合法性（三形态与字段表声明一致）。**F2（medium，双源 confirmed）**：6.5/6.6 判定动作逻辑等价、重复计致命项——首轮仅改标题被独立复审判「未根治」，依 5.7 采用根因合并：两项合并为「正文占位符是否都在参数表严格同名声明」单检查项，原 6.7 重编号 6.6，并完整联动派生值（总数 **73→72**、不适用示例1 **34→33** / 示例2 **54→53**、`6.1–6.7`→`6.1–6.6`、交叉引用同步）。**F3（low）**：7.1 删除过宽搜索词单独「等」，对齐 L118/L373 的具体搭配口径。**F4（low）**：校验示例1「输入长度 618」实算对不上任何口径 → 改 555（与示例2 的 +LF 口径一致）；**示例2 的 66 经实证正确未改**（纠正上一轮审计报告误列的"66→65"建议）。**F5（low）**：9.6 区分「结构省略」与「示例数据内部省略号」，消除与自身示例 `...` 的自指冲突。验证：确定性脚本两版共 22 项断言全 PASS（F1-F5 消除 + 派生值联动 + CR=0 / 无 BOM / 符号闭合 / 5 条硬裁决零命中）；code-review-combo 两轮迭代（第 1 轮发现 F2 未根治 → 合并修复 → 第 2 轮独立复审 `No findings`）；本地 smoke 31 OK / 0 FATAL；CI 三项全绿（scope-map / smoke / smoke-scoped file/skill-forge）；合并时 main 新增 #264 致 strict 保护拒合 → 以 --no-ff 普通 merge 同步（无强推）后重跑 CI 全绿再合并。§7.2 实测列由唯一生成器 `--ref HEAD` 复采：**1 文件 / 51931 B / 852 行 / 0 CR / 聚合 md5 `62264f45…`**（旧值 51069 B / 853 行 / `4a2c0d0c…`）。部署态 `skill-forge/SKILL.md` 须在 meta 提交后经 `scripts/deploy-skill.cjs --skill skill-forge --ref HEAD` 覆盖并逐字节核验。
- **dir/code-review-combo：combo 自审 8 项 finding 逐一实测坐实并修复（S.U.P.E.R + SA-1~9 + TR-1~6 三镜组自审，裁决 ESCALATE）**：以本技能审计本技能（产物在 `.workbuddy/combo-self-audit-20261120/`，`dual-cross-validation` 双源交叉），8 项 finding 全部回溯至磁盘真实行号坐实后，按 R1 方案单一权威口径最小修复。**O1（high，规则自相矛盾）**：`SKILL.md` 参数表 / Stage0.5.4 / 异常处理与技能 `README.md` 对 `audit_target_type` 缺省存在「一律回退 `program-code`」与「显式指定」两套口径——依 R1 方案 B11 / §3.1 裁定权威为**缺省按目标形态推断（目录 → `skill-dir`、单文件 → `skill-file`，无法判定才回退 `program-code`），非法取值才回退 `program-code`**，四处表述统一、不追问用户。**O2**：技能 README 四阶段工作流改为 Stage0~Stage4 完整链路。**O3**：README 示例 `summary` 由扁平 `high/medium` 改为唯一权威 `severity_dist`。**O4**：`verified_by` 三值残留补齐为四值（`review-spd-only`）。**O5**：`local/coverage.md` 非 Git 由「不适用」改为「适用（`ocr scan` / 通用非 Git 委托分支）」，根 README §5 同步消除跨文档矛盾（旧节仍写「不适用非 Git 文件夹」，与 v1.2.0 能力直接冲突）。**O6**：严重度映射三处重复定义收敛为 `SKILL.md` 唯一权威，SA/TR 两镜改指针。**O7**：`scripts/merge_reports` 删除恒 false 的顶层扁平 severity 回填死代码，实跑确认 `summary` 无 `high` 顶层键。**T1（判据失效）**：`tests/verify_matrix.sh` 以 `&&` 把互斥表述共存误判为 PASS，改为「语义口径唯一」判据（`SKILL.md` 必须有「按目标形态推断」、不得有「一律回退」，README 同步）并新增 `fallback-reverse` 反向测试组——注入矛盾后判据如期报 `MISS SKILL 无一律回退`，证明判据有检出力，非为过门而改测试。附带补齐 `local/report-narrative.md` 测试类别编号 `T1`–`T99`，消除 Residual Risk。范围纪律：未触碰 `Skill-元技能，Skill创建校验器.md`，未改 Schema / 三流水线 / 单一写者契约，未新增子技能。验证：`bash -n` 全过、全文件 CR=0、`guard.sh` 全绿、`verify_matrix.sh` **11 组全 PASS**、`test_merge_reports.sh` PASS、merge 实跑 `severity_dist={"critical":1,"high":3,"medium":3,"low":2}` 且无顶层扁平 severity、`run_all.py --tier 0,1` **31 OK / 0 FATAL**、`--scope dir/code-review-combo --project-tests` **PASS=2 / FAIL=0**、`git diff --check` 干净。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采：**30 文件 / 296528 B / 4825 行 / 0 CR / 聚合 md5 `1fa3b39d…`**（旧 30 文件 / 291841 B / 4762 行 / `c93106ae…`）；合并后须在 fresh main 经 `scripts/deploy-skill.cjs --all --verify` 校验门禁并覆盖部署 combo。

### Changed
- **dir/code-review-combo：本地质量镜家族扩展 — Skill 结构审计 + 文本规则审计（v1.1.0 → v1.2.0）**：经多轮对齐与用户全链路授权，在维持 README 架构基线（三路交叉验证 / 单一写者 / `merge_reports` / Schema / 解耦架构全部零改动）前提下，以路径二（local/ 质量镜家族，复用 S.U.P.E.R 已验证范式）新增两类非代码审计能力。① 新增输入参数 `audit_target_type`（`program-code` / `skill-dir` / `skill-file` / `text-rules`），显式路由、无资格判定决策树、不反问用户；缺省按目标形态推断、非法回退 `program-code` 并报告注明。② 新增 `local/skill-audit-dimensions.md`（SA-1~9 结构镜，单文件型 SA-2 标 ⊘）与 `local/text-rules-audit.md`（TR-1~6 文本规则镜）；判据为 combo 自有定义（仅借鉴通用元技能质量模型的分类思想，非任何第三方仓库的代码镜像 / 内联 / 引用），严重度沿用 combo 语义（`致命→high` / `严重→medium` / `一般→low` / `⊘` 形态不适用 / `critical` 专留运行时后果，文档缺陷默认不占）。③ 新增 Stage0.5.4 挂载点 + 核心原则段 + 3 条异常处理（缺省/非法回退、无法定位入 Residual Risks）；`report-narrative.md` / `coverage.md` 同步登记 SA/TR 子类标签。**自包含**：`SKILL.md` / `local/*.md` / `tests/*` 零外部技能名 / URL / 跨技能调用（矩阵 `self-contained` 组断言）。**测试增强**（AGENTS.md §9）：`guard.sh` 加 (g) 镜契约检查；新增 `tests/verify_matrix.sh`（S1-S9 × B1-B14 十组离线断言，禁用 `grep -q` 避 SIGPIPE 假阴性）+ 3 份 fixtures；`verify_combo.sh` 加镜自审断言；新增矩阵测试登记 `crc-matrix`（scope dir/code-review-combo，regression/offline）随配对 meta PR 落地。验证：`guard.sh` 全绿、`verify_matrix.sh` 九组 PASS（manifest 组待 meta PR 合入后全量复跑）、仓库级 tier0/1 31 OK / 0 FATAL、`git diff --check` 干净、全文件 CR=0；§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采：**30 文件 / 291841 B / 4762 行 / 0 CR / 聚合 md5 `c93106ae…`**（旧 24 文件 / 261090 B / `5953f59d…`）。合并后须在 fresh main 经 `scripts/deploy-skill.cjs --skill code-review-combo` 覆盖部署（写后三项判据核验）。
- **file/skill-forge：B 型增量进化 + code-review-combo 两轮循环审计修正（PR #260，merge `5dbef01`）**：经 `@skill:deep-discuss` 多轮对齐与用户 5 条硬裁决授权，对元技能定义做纯增量 + 无冲突增强，从第三方元技能只借"可验证原则与判据"、不抄枚举值/阈值/专有文件名/平台风格。改动：① frontmatter `compatibility` 与角色目标由"网页版/网页 AI"扩展为"任一支持 Agent Skills 标准的 AI Agent（含 WorkBuddy 等本地桌面端与网页端）"；② 新增「Skill 工程溯源与迭代纪律（元原则）」6 条（溯源 / 四门借鉴测试 / 借纪律不借风格 / 先收边界再加内容 / 验证先于细节 / 首版收尾）；③ 维度 5 新增 5.11（`compatibility`↔正文环境一致）/ 5.12（枚举值"须与目标客户端/声明契约自洽"，不写死值清单）+ 注（不要求 `interface.yaml`/`manifest.json`，单文件型同等适用）；④ 维度 7 新增 7.7（文档/报告类输出受众/场景/结构）；⑤ 阶段一访谈加"推断优先 +（推断）标签"、阶段四加"交付收尾指向元原则第 6 条"、边界与限制新增第 12 条"借鉴与移植纪律"。**5 条硬裁决逐条坐实**：保留 500 行 + 规范类豁免（不引入 300 行门禁）、无契约文件必填、无写死枚举、无资格判定树、兼容单文件型。
- **file/skill-forge：两轮循环审计闭环（code-review-combo 双源交叉，`dual-cross-validation`）**：目标为 `.md`（OCR 不支持该扩展名），按「.md 边界」走宿主 delegate 主审 + review-spd 五焦点两源，未伪造 OCR findings。第一轮发现 4 处缺陷：两个校验示例"总检查项数 70"与新增后权威总数 73 失配、示例明细编号范围 `5.1–5.10`/`7.1–7.6` 未同步、边界与限制编号 `…7,11,8,9,10,12` 跳号（11 为 HEAD 既有错插）。修正时遵守"禁止修一漏一"——改总数同步联动"不适用"计数 31→34 / 51→54 保持分类和 = 总数。第二轮终审 `No findings` / `APPROVED`。验证：程序化逐维度统计权威总数 73、两示例分类和均 73、11 维度内编号全连续、边界编号 1–12 连续、交叉引用有效、硬裁决红线全 0 命中、CR=0 / 853 行 / 无 BOM。**CI 全绿**：`scope-map` / `smoke` / `smoke-scoped (file/skill-forge)` 三项 COMPLETED/SUCCESS。§7.2 实测列由唯一生成器 `--ref HEAD` 复采：**1 文件 / 51069 B / 853 行 / 0 CR / 聚合 md5 `4a2c0d0c…`**（旧值 47275 B / 834 行 / `5d3c0ab2…`）。部署态 `skill-forge/SKILL.md` 须在 meta 提交后经 `scripts/deploy-skill.cjs --all --verify` 覆盖并逐字节核验。

## [2026-11-16]

### Changed
- **形态 A（单 PR 闭环）端到端首个实证 + dir/Workbuddy专属：wechat-article-to-ima 引导词措辞精简**：直接采纳用户手动修改 `引导词.md`（4 段引导词：卡片 A/B/C + 续跑守护）——① 「调用 `wechat-article-to-ima`」统一为「调用技能 `wechat-article-to-ima`」；② 删除各段重复的「本段是本卡调用范式的唯一权威：单段自含、可独立复制粘贴……」长句；③ 「唯一事实源分工（本段适用）」简化为「唯一事实源分工」。纯措辞精简，调用契约 / 参数 / 路径符号 / 命令 / 闭环判据零改动；改动后 blob sha `8773bd3b…` 与用户修改逐字节一致（主工作树 → 补丁 → worktree 落地，hash-object 两次核验相同）。**本 PR 是 PR #246 确立形态 A 为首选后首个真实技能改动**：全程走「专用 worktree 内技能 commit（`f234cc8`，仅引导词.md）→ 同一 worktree 内追加 docs(meta) commit（CHANGELOG + AGENTS §7.2）→ 同一分支单 PR 闭环」，meta commit 暂存 `CHANGELOG.md`/`AGENTS.md` 由 `.githooks/pre-commit` §2.3 `dir` scope 形态 A 窄例外放行，端到端坐实形态 A 在 worktree 纪律下完全可达（不再依赖「切回主工作树追加」这一不可达旧措辞）。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采：**29 文件 / 513590 B / 7497 行 / 0 CR / 聚合 md5 `7674e5a6…`**（引导词.md `08c19c2c…`→`8773bd3b…`，字节 514836→513590 为删长句所致、行数不变），其余 19 行幂等无 diff。验证：技能 commit 冒烟 31 OK / 0 FATAL、scope `dir/Workbuddy专属` 通过；合并后须在 fresh main 经 `scripts/deploy-skill.cjs --all --verify` 校验门禁并覆盖部署 `wechat-article-to-ima`（写后 29/29），`wai-deploy-parity` 复跑全绿。
- **dir/Workbuddy专属：wechat-article-to-ima 明确「引导词.md 仅模板、执行期禁校验用户指令」定位纠偏（本 PR）**：经 `@skill:deep-discuss` 全流程（Phase 1-6：问题审查 / 5Why / 方案 A / Premortem 自检）对齐用户诉求——Agent 执行本技能时常自动读 / 分析 `引导词.md` 并拿用户指令与它比对、据此判用户引导词对错，属**定位错置**：引导词只是给用户参考的示例 / 范式 / 模板，判据只认 `SKILL.md` + `scripts/`。根因（5Why 坐实）：引导词.md 定位从未被明确为「仅模板」，且 SKILL.md 第 202/308/313 行反把它写成「闭环判据 / 收尾门禁 / 命令契约」来源，造成双事实源 + 自我宣称可执行契约，诱导 Agent 以它校验用户指令。方案 A 修复：① SKILL.md 新增「引导词.md 定位与使用边界（执行态 / 维护态二分）」权威节——执行态禁止扫描 / 读取 / 对比 / 分析引导词、禁止据此判用户指令，维护态仅在依据 SKILL.md/scripts 确认 BUG 且模板有同类缺陷时**单向**回流修正（严禁反向），冲突以后者为准；② SKILL.md 三处判据指向改为指向自身章节 + scripts、消除「引导词=判据」暗示；③ 引导词.md 顶部加定位 / 执行期铁律 / 维护期例外三段声明，4 套「唯一事实源分工」追加「示例模板、非执行判据、不据本段校验用户指令」（保留测试锚词）；④ **`test_pipeline_contract.js` §⑪ 同步修复上一轮 PR #258 遗留的 4 项基线 FAIL**——`SELF_CONTAINED` 移除已删除且与新定位冲突的 4 个「自含权威契约」锁定词（唯一权威 / 单段自含 / 可独立复制粘贴 / 已加载本技能）、保留 12 项模板防漂移门禁，契约脚本由 170/4→**174/0**、反向测试 **19/0**（6 组注入）、node -c 通过。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采：**29 文件 / 517781 B / 7516 行 / 0 CR / 聚合 md5 `fb4da90d…`**（SKILL.md `dc263a29…`→`e190fc79…`、引导词.md `8773bd3b…`→`31a40a6c…`、test_pipeline_contract.js `f3aa0c7f…`→`64c584c2…`，其余 19 行幂等无 diff）。验证：契约脚本 174/0、`test_guide_reverse` 19/0、hook 冒烟 31 OK / 0 FATAL、scope `dir/Workbuddy专属` 通过、CR=0；合并后须在 fresh main 经 `--all --verify` 门禁并覆盖部署（写后 29/29）、`wai-deploy-parity` 复跑全绿。

## [2026-11-14]

### Changed
- **dir/Workbuddy专属：wechat-article-to-ima 统一第 3 级有头采集 + 卡片 A 13 项代码问题修复（本 PR）**：基于卡片 A 全量采集/续跑实测，把抓取链从 `0→1→2→3` 改造为 **`0（仅中转链解析）→3（有头正文采集）` 单一路径**。① 删除 `pipeline.js::fetchArticle()` 1 级无头 HTTP 正文抓取与 `--search` 直接入库分支，每篇候选一律经 `emitNeedsFetch()` 落 `pending_fetch/<card>__<key>.md`（`triedLevels=[0]`、`provenance=null`）；② `validateHandback()` 仅接受 `provenance.level=3` 且 `triedLevels=[0]`，拒收 `level=2` / `[0,1]` 旧形态；③ 新增技能正式脚本 `scripts/level3_cdp_fetch.js`（有头 CDP 取回、可见 `采集证据：` 行、`--close-tabs`）与 `scripts/level3_drive.js`（续跑守护编排、retry 对账、`--l3-checkpoint` 断点），实现第 3 级回交/消费闭环；④ 从 `check-deps.js` 删除 2 级 `web-search/firecrawl` 软依赖探测（含 `FIRECRAWL_API_KEY` 判定与 `soft.firecrawl`/`resolved.firecrawlUsable` 字段），`SKILL.md` 升 v1.4.0 并新增「统一第 3 级采集契约」权威章节（覆盖历史措辞 + A5 运维提示），`引导词.md` 同步措辞。13 项问题按 5 批修复：**P0-1**（B4 `rankOf` 组合定序、B5 usage）、**P0-2**（A3+B2 新增 `quarantineStub()` 统一落 `failed_quarantine/`，仅「永久不可达无正文 stub 占位文件」保留有意删除例外并注明理由）、**P0-3**（A2+B7 `stripEvidenceComments` 按纯正文计字、入库前 `bodyChars` 二次校验、可见证据行 + 完整 provenance 落进度/批次清单）、**P1-1**（B1 retry 对账、B3 断点写入 `_progress_<card>.json`、B9 `stubs()` 统计本卡全部 `.md`、B8 `--direct` fallback 告警）、**P1-2**（A1 `report` 按 `rep.closed` 设 EXIT 码、A4 `provenanceSource`/`provenanceValidNote`、B6 `state()` 统一回显 stderr）。另修本轮改造引入的回归：`state.js` 的 `--l3-checkpoint` 默认空串触发 `JSON.parse('')`（改 `if (opt.l3Checkpoint)`），并恢复 E-22 要求的 `gate.chars/gate.periods` 成功日志。测试按 §9.4 复用优先：新增 `tests/level3_unified_cases.js`（42 条断言）由已登记的 `test_pipeline_contract.js` 调用，清单 kind/risk/cmd 不变、不另造平行测试入口。验证：契约测试 **174/0**、`test_guide_reverse.py` **19/0**、12 套 JS 套件全绿、`test_pending_handback` 54/0、`test_state` 92/0、全量 tier0-3+5+6 **76 OK / 0 FATAL**、项目级 **PASS=14 / FAIL=1**（唯一 `wai-deploy-parity` 因部署态已回流本轮修复而 main 尚未更新，属 post-merge 预期项，CI 走自检模式不受影响，合并后覆盖部署即消）、`git diff --check` 与全脚本 `node -c` 通过、CR=0。§7.2 实测列由唯一生成器 `--rewrite --ref HEAD` 复采：**29 文件 / 514836 B / 7497 行 / 0 CR / 聚合 md5 `aeaa2b54…`**（26→29 文件为两个新脚本 + 用例模块）。合并后须在 fresh main 经 `scripts/deploy-skill.cjs --all --verify` 覆盖部署，写后校验 **29/29**、项目级 `wai-deploy-parity` 复跑全绿。**遗留（代码不可代劳）**：B-03 修复前已致 24 篇短文误入库、2 篇边界待人工复核，ima 开放接口无 delete 端点，污染不可逆，须在 ima 客户端人工处置。

### Fixed
- **meta：AGENTS.md §7.2 主表「实测」列不可复现根因坐实并修复（待建 meta PR，分支 `meta/2026-11-14-registry-row-reproducibility`）**：经 `@skill:deep-discuss` 全链路授权审核坐实，§7.2 主表各「实测」列历史值由一次性脚本 `_recapture_72.py` 手写粘贴，其逐文件排序与 §7.3 规范（按相对路径升序）不一致，致聚合 md5 不可复现；且 `wechat-article-to-ima` 行曾把 metric 嵌入开发态形态列、缺「实测 / 判定」两列（仅 6 段 / 7 列畸形），`codebase-memory` 行 deployPath 列含内联反引号（`（**仅** `README.md` + `SKILL.md`）`）破坏解析正则，二者均无法被生成器识别。本轮：① 新增 `scripts/gen-registry-row.cjs`（零第三方依赖、纯 Node 内置模块）作为 §7.2「实测」列唯一可复现生成器，口径与 §7.3 完全一致（按相对路径升序序贯喂入 `相对路径+\0+文件字节` 取 md5）；② 以 `--rewrite` 全量刷新 20 个已部署行实测列（文件数 / 字节 / 行数等维度数保持原值不变，仅聚合 md5 按 canonical 序重算；如 `wechat-article-to-ima` 由 `c884bfb6…`→`27da87b6…`、`codebase-memory` 由 `cfad4df2…`→`cd836b1c…`），并修复上述两畸形行至 9 段 / 7 列规范结构（共 22 主表行 0 畸形、`ROW_RE` 解析 20 行全过）；③ 新增 §7.5.1「实测」列生成纪律（禁止手写粘贴、一律由生成器整列替换）与 §7.7「合并后校验门禁（post-merge gate）」（合并后须运行 `node scripts/deploy-skill.cjs --all --verify`，`verifyBad>0` 即阻断清理）。

### Added
- **meta：新增 `scripts/gen-registry-row.cjs`（§7.2 主表「实测」列可复现生成器）并补离线回归**：零第三方依赖、纯 Node 内置模块；`--skill <name>` / `--skill-rel <路径>` / `--list` / `--rewrite` / `--json` 五种入口，从 `<ref>`（默认 main）的 git blob 逐字节复采，输出可直接粘贴的表格行文本，确保跨 PR 可复现、杜绝列错位。同步新增 `scripts/smoke/test_gen_registry_row.py`（17 断言：--list 解析主表映射 / --skill 输出含聚合 md5 与文件数维度 / --json 输出 aggregate_md5 为 32 位 hex；纯只读复采、不调用 `--rewrite`、不写盘），已登记进 `scripts/smoke/test_manifest.py`（`gen-registry-row`，scope `meta`，regression/offline），经 §9 唯一入口 `--scope meta --project-tests` 调度。

## [2026-11-13]

### Fixed
- **dir/Workbuddy专属：wechat-article-to-ima 强化「有头操作铁律」、消除 0→1→2→3 降级链 6 处歧义缺口（PR #253）**：经 `@skill:deep-discuss` 全链路授权审核（AGENTS.md 纪律与 workflow 前提下），对开发态副本（含 引导词.md）及其内联/引用的第三方技能 chrome-devtools、chrome-devtools MCP 服务做全面深度审核，核验 0→1→2→3 抓取降级链是否完整精准实现「对抗锁 IP 限流、防爬、防无头浏览器」设计意图。审核结论：结构合规（读取 chrome-devtools 主 SKILL.md、拉起有头浏览器、打开直链、G3 复验；`pipeline.js` 三互斥模式代码零改动仅编排层内联），但存在 6 处措辞/歧义缺口使「有头」与「无头」语义碰撞，无法无歧义保证「3 级必须是针对主 Skill.md 文件与本地 360Chromex 的有头操作、真实模拟用户」。本次「彻底修改技能代码」= 强化 SKILL.md/引导词.md 指令本身（非重构）：① 步骤 9.1 显式强制「拉起/复用有头浏览器（铁律：必须为有头/可见操作，禁止无头）」；② 步骤 9.2 显式「2/3 级抓取回交（铁律：有头驱动，禁止无头回退/截图 OCR/消费产物）」，点明经 `navigate_page`/`take_snapshot`/`evaluate_script` 读渲染 `js_content`，严禁 `fetch()`/无头/截图 OCR/代抓代理；③ 降级链三级升级为「有头逃逸舱」，显式对抗「防无头浏览器」；④ 新增「有头操作铁律」专节 + 术语澄清「无 Agent 编排在场 ≠ 无头浏览器」（旧文「无头模式」与「无头浏览器」碰撞彻底消除）；⑤ G3 门禁、原则章、步骤 9.5、断点续跑节等 6 处歧义缺口全面对齐；⑥ `SOGOU_CDP_PORT` 桥梁语义澄清（0 级+Cookie 桥梁共用同一有头实例；3 级经 MCP `--browserUrl` 直连该实例）。验证：CR=0（SKILL/引导词均 0）；`tests/test_guide_reverse.py` PASS=19 FAIL=0、契约基线 123/0 全绿；pre-commit 冒烟 31 OK/0 FATAL、scope 校验 `dir/Workbuddy专属` 通过。§7.2 复采刷新：26 文件 / 394461 B / 5813 行 / 0 CR / 聚合 md5 `6aa755c494c23c1972c635cc7b0df9e4`；SKILL.md `9566d1b4…`→`9153baa3…`、引导词.md `fd4b33be…`→`d9d9e557…`；部署态待合并后经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建并刷新 §7.2（26/26）。

- **dir/Workbuddy专属：wechat-article-to-ima 缺陷 A-E 下沉消除（PR #250，`f7ec227`）**：基于卡片 A 全量强制重搜执行审计，将 5 项「能下沉到 SKILL 代码中消除」的缺陷全部闭环修复（IP 级限流按用户授权保留为运行期不可下沉项）。① 缺陷 A（`--pending-keywords` 覆盖写入致续跑差集丢失）：`state.js` 改为 Set 并集累积（`split` → `Set` 去重合并），续跑 `diff-keywords` 差集不再丢词。② 缺陷 B（`check-deps.js` 缺 ima 凭据就绪预检）：新增 `imaCredentialReady()`（校验 `IMA_CLIENT_ID/IMA_OPENAPI_CLIENTID` + `IMA_API_KEY/IMA_OPENAPI_APIKEY` 环境变量，或 `~/.config/ima/client_id`+`api_key` 文件，长度≥16 且 ≠'dummy'），`main()` 暴露 `result.hard.imaCredentials` 并 `module.exports` 导出。③ 缺陷 C（`pipeline.js` 入参汇总统计口径错误：`shouldIngest/newlyIngested/dupSkipped/filtered/failed` 错算）：抽取纯函数 `computeIngestSummary(stat)`（`newlyIngested = max(0, ingested - dupSkipped)`），内联汇总改调该函数。④ 缺陷 D（`pipeline.js` 反爬/验证码页误判为「内容已删除」→ 续跑被错杀）：抽取纯函数 `classifyFetchResult(html)`（`looksLikeErrorPage`→`error-page`；`js_content` 空/过短→`empty`；否则 `ok`），`antispider+empty` 仍判 `error-page` 不误判 `empty` 核心，下游续跑 `pending_fetch` 正确保留。⑤ 缺陷 E（`mark-needs-fetch` 未清 `gateResult`，默认 pass 经 `upsertArticle` 漏判）：`cmdMarkNeedsFetch` 在 `ingestStatus='pending'` 后补 `art.gateResult = ''`。新增离线回归：`tests/test_sink_defects_cd.js`（C/D 纯函数 10 断言）、`tests/test_state.js` 补 A/E 回归、`tests/test_deps_and_folder.js` 补 B 回归（`withImaEnv` 隔离宿主真实 env/`~/.config/ima`）；`scripts/smoke/test_manifest.py` 登记 `wai-sink-defects-cd`（scope `dir/Workbuddy专属`，regression/offline，10 断言）。验证：目录级全测 11 JS 套件 + 2 Python 套件 = **380 断言 / 0 失败**；pre-commit 冒烟 + scope 校验 `Workbuddy专属` 通过；因 `Workbuddy专属/` 顶层无 SKILL.md 被 scope-map 判为 meta，本 PR 触发**全量** tier0-3+5+6 且三项全绿。§7.2 聚合 md5 待下一轮 canonical 复采刷新（本条目不引入非权威 hash）；已更新 5 个变更文件 blob sha（state.js `605b4fef…`→`5b31f8d5…`、scripts/pipeline.js `ee344d00…`→`45b8dc95…`、tests/test_state.js `fbbc4f24…`→`4191dd3f…`、tests/test_deps_and_folder.js `b0e71f54…`→`b340d2a7…`、新增 tests/test_sink_defects_cd.js `512ec741…`）+ 引导词.md 陈旧值更正 `0934b089…`→`2c5be7d6…`；26 文件 / 387499 B / 5800 行，写后校验 25/25→26/26，项目级测试 13 套→14 套。部署态待合并后经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建并刷新 §7.2。

- **dir/Workbuddy专属：wechat-article-to-ima 主流程内联 2/3 级回交闭环消除卡点①②（PR #252）**：原主流程（「工作流」步骤 1-12）仅跑 `--search`，1 级抓取失败落盘的 `pending_fetch` stub 与 `failed_quarantine` 残留须留待「下一轮」或人工二次发起采集任务才能回收（卡点①：流程缺口）；2/3 级抓取（含 chrome-devtools 有头浏览器）从未被主流程串起（卡点②：编排未内联）。本次在「工作流」插入**步骤 9（2/3 级 Agent 编排抓取回交与消费闭环）**，当次会话内串起：9.1 经 chrome-devtools 技能拉起/复用有头浏览器并回传 `SOGOU_CDP_PORT`；9.2 遍历 `pending_fetch` stub 经 chrome-devtools 真实打开直链提取正文并覆写 handback（去 `NEEDS_FETCH`）；9.3 `--ingest-pending` 消费 handback（G3 强制复验）入库；9.4 `--ingest-quarantine` 回收隔离区残留；9.5 闭环约束（无头模式降级为仅跑 9.4）。原步骤 9-12 顺延为 10-13，同步修正 3 处交叉引用（步骤 8 引用、入库流程步骤引用、状态命令步骤引用）。引导词.md 顶部新增「主流程闭环说明」，断点续跑节新增「主流程已内联收尾回收」说明。卡点③（技能不自调度）经实测确认已由 WorkBuddy 定时任务「公众号文章入库-续跑守护（限流冷却后自动接续）」（PAUSED，FREQ=HOURLY;INTERVAL=3 工作日）+ 三卡每 10 天触发任务（ACTIVE）解决，待用户启用即闭环，本 PR 不重复。`pipeline.js` 三模式（`--search`/`--ingest-pending`/`--ingest-quarantine`）已就绪，本次仅编排层内联、代码零改动；无头模式行为不变。§7.2 实测值刷新：26 文件 / 391394 B / 5811 行 / 0 CR / 聚合 md5 `8fefeca3e6ea575cfb4b5348b381738b`；SKILL.md `debb2733…`→`9566d1b4…`、引导词.md `2c5be7d6…`→`fd4b33be…`；写后校验 26/26。

## [2026-11-12]

### Added
- **目录型 Skill：`deep-discuss` 部署态增强回流开发态（PR #237）**：唯一同步器首次 `--verify --all --ref main` 全量复核 20 个已部署技能时，发现该技能 2 个文件三项判据不过。全量盘点 13 对 13 文件、零专有物、逐字节一致 11 个、内容不同 2 个；`git log --all -S"持久化感知"` 与全历史 blob 尺寸比对均无命中，坐实属「部署态写入未回流」（§7.6.3），非分支遗漏。回流的 `references/enhancements/sequential-thinking-adapter.md`（13242→17230 B）新增「持久化感知探活」（调用前取当前思维计数 N，`thought_number=N+1`、`total_thoughts=N+1`，禁写死 1）、「`isError:true` 默认先修正重试一次」、「调用报错 ≠ 服务不可用」与 §4 全阶段同一铁律；`scripts/probe_seq_thinking.py`（4085→5245 B）为配套清单化提醒，二者同批回流以免口径分叉。增强版保留全部自检契约标记与 §3.5 标题（`SKILL.md:324` 引用），无跨文件断链。验证：`selfcheck.py` 全绿、`probe_seq_thinking.py` 机制自检 2/2、全量冒烟 76 OK / 0 FATAL、CI 三项全绿。合并后以 fresh main blob 覆盖部署，13/13 三项判据全过、`verifyBad=0`。
- **meta：新增仓库级唯一「开发态 → 部署态」同步器 `scripts/deploy-skill.cjs`**：零第三方依赖、纯 Node 内置模块。① **单一事实源**：运行时解析 `AGENTS.md` §7.2 主表前三列取映射，不另建映射登记；解析出 20 个已部署条目并自动跳过已移除行。② **能力可组合**：`sync` / `verify` / `plan(--dry-run)` / `expand` / `prune` 经参数组合，`--all` / `--skill` 定范围、`--ref` 定内容源、`--to` 或 `WORKBUDDY_SKILLS_DIR` 定部署态根、`--exclude` 叠加排除、`--json` 输出格式化 JSON。③ **零硬编码跨机可移植**：仓库根按脚本位置运行时上溯 `.git`，部署态根按参数 > 环境变量 > `os.homedir()` 探查，不写死用户名 / 盘符 / 绝对路径；主定义文件 YAML `name` 与注册表第一列运行时比对，不一致即报错拒绝同步。④ **形态转换**：单文件型开发态 `.md` → 部署态 `<name>/SKILL.md`；目录型逐文件由 `git cat-file blob` 重建。⑤ **安全默认**：只写不删，部署态专有物天然保留；`--prune` 须 manifest 显式启用。⑥ **项目级下沉**：`preserve` / `exclude` / `expand` / `prune` 由技能内 `deploy-manifest.json` 或 `scripts/deploy-manifest.json` 按技能名兜底声明，覆盖部署态展开 / 衍生 / 修剪 / 联网下载场景。验证：`--list` 20 项、`--help`、单文件型预演零写盘均通过。
- **meta：新增 `scripts/deploy-manifest.json` 集中兜底配置 + `scripts/smoke/test_deploy_skill.py` 离线回归**：前者仅登记「仓库专有、不入部署态」的部署形态差异（`codebase-memory` 排除 `codebase-memory-mcp/`），不存映射。后者 21 条断言覆盖注册表解析、单文件型 name 与目录名一致、`--dry-run` 零写盘、真实同步 + §7.3 三项判据（逐字节 == blob / `hash-object --no-filters` == blob sha / CR=0）、落盘内容逐字节 == main blob、`--exclude` 生效、未登记技能拒绝、`--help`；**按门禁铁律②做反向测试**：注入 1 字节腐坏后 `--verify` 如期 exit=1 且输出含「校验不一致」，逐字节还原后恢复通过，证明判据确有检出力。仅写 `tempfile` 临时目录、自动清理，不触碰真实部署态。实测 **21/21 PASS**。已按 §9.6.1 登记进 `scripts/smoke/test_manifest.py`（`deploy-skill-regression`，scope `meta`，regression/offline）。
- **目录型 Skill 分层归一落地（PR #234 / #235 / #236）**：① `Workbuddy专属` 两份 `deploy.js`（原各 174 行、公共行 116/174）改写为薄包装，共享 `Workbuddy专属/deploy-skill-wrapper.cjs` 做参数转发，同步逻辑 100% 复用 §7.7 唯一入口；新增两份项目级 `deploy-manifest.json`（`preserve` 登记 `_skillhub_meta.json` / `ima_credentials.json`，`prune` 恒关闭）。② `open-medical-skills` `scripts/deploy.mjs` 改名 `deploy.js` 并改写为薄包装：技能名取自 `config.json`、部署目标取自 `config.json.targets` 或 `--to`，按 §7.2 登记的 5 行逐技能调用唯一入口；废弃 `fs.cpSync` 拷工作树 + `fs.rmSync` 删目标（违反 §7.3 且会误删部署态专有物）；联网刷新上游下沉为项目级 `--sync`，覆盖部署恒离线。③ `chrome-devtools/localization/deploy.cjs` 按实际功能改名 `install.cjs`，**35 处引用 / 11 文件**调用链（含 `upstream.cjs` 实际调用点、两份 `fragments/` 片段、README/SKILL）全量同步。三条 PR 均经 worktree → commit → push → PR → CI 三项全绿 → squash 合并 → SOP 清理本地/远端分支与工作树闭环，仓库零冗余零脏。

### Changed
- **meta：`AGENTS.md §7.2` 随回流闭环再刷新**：`deep-discuss` 行实测值更新为 fresh main（`1d5f2df`）的 13 文件 / 117726 B / 2175 行 / 0 CR / 聚合 md5 `15c8dfd2…`；表头「本轮 8 个变更技能」更正为 9 个；`ref-material-writing` 行补注 `LICENSE` 由兜底 manifest 显式排除。
- **meta：`AGENTS.md` §7 由「特殊 Skill 副本纪律」重写为「全量注册 + 全生命周期纪律」**：① 新增 §7.2 判据说明与主表机器可读格式约束；② 新增 **§7.2.1 补充表**，登记 9 个未部署 Skill（6 个根级单文件 + 3 个目录型）、5 个外部安装体（`browser-skill` / `gate-reverse-test` / `ima-skills` / `skill-optimizer` / `self-improvement-system__skillhub`）与 1 项已移除裁决留痕，与主表合起来构成全仓 Skill 全量注册表；③ 新增 **§7.6 副本全生命周期纪律**（7.6.1 优先级链与部署态唯一判据 / 7.6.2 写操作落开发态 / 7.6.3 部署态写须大白话告知 + 显式授权 + 闭环回流 / 7.6.4 审计测试优先开发态与收尾打扫最小化 / 7.6.5 PR 闭环后覆盖部署与文档维护 / 7.6.6 元技能合规与规范性冲突处理 / 7.6.7 引用方向）；④ 新增 **§7.7 唯一同步入口与脚本命名规范**（含四脚本分层归一裁决表）；⑤ 更新 §0.3、§7.5 维护规则。实测基准：部署态 25 个含 `SKILL.md` 的目录逐目录查证，主表 20 项已部署与部署态对应项 **20/20 吻合**，无漏登；9 项未部署与 5 项外部体此前完全未登记。
- **meta：`README.md` 去除硬编码技能计数、修正悬空引用、新增副本管理指针节**：技能形态与路径改为指向 `AGENTS.md` §2.1 / §2.2 / §7.2 权威登记；第 9 节 chrome-devtools 备注改述唯一同步入口与 `install.cjs` 真实职责；新增「六、开发态 / 部署态副本管理」节（只作指针，不重述 §7.6 细则）；「五、仓库内辅助体系」补登 `scripts/deploy-skill.cjs`。
- **meta：`AGENTS.md` §7.2 / §7.3 / §7.7 随本轮闭环刷新**：以 fresh main（`aaec251`）的 git blob 全量复采 8 个变更技能实测值（文件数 / 字节 / 行数 / 0 CR / 聚合 md5 / 逐文件 blob sha），并更正 `open-medical-skills` 双形态描述、4 个临床子技能分发路径；§7.7 四脚本裁决表由「计划」改为「✅ 已落地」并标注 PR 号；§7.1 与 §7.7 的「8 处引用」更正为实测 **35 处 / 11 文件**。
- **meta：`AGENTS.md` §5.5 确立「单 PR 闭环」与「成对模式」两种合规形态 + §7.6.5 补注形态 A/B 引用**：原 §5.5 仅述「目录型 commit 与 docs(meta) commit 的成对模式」（技能 worktree PR + meta 标准分支 PR，须分属两 PR），经技术 / Git 管理 / 文件安全三层面自检确认——两 commit 由 pre-commit hook 强制（scope 级纯一，不可合并），但两 PR 由 §5.5 / §7.6.5 措辞引发（非 hook），可消除。故增补两种合规形态：**形态 A（推荐 · 单 PR 闭环）**：技能 commit 后切回主工作树对该分支追加独立 `docs(meta)` commit（仅 CHANGELOG/README/§7.2 等 meta 文件），随后从**同一分支**开**一个 PR** 闭环；**形态 B（meta 批量归集）**：多技能注册表 / 流水刷新归集到一条 meta PR（§7.4「同一条 meta PR 按序多提交」）。两形态均满足 commit 级 scope 纯一（hook 强制不可削弱）；形态 A 仅将旧规「合并后另开独立 meta PR」放宽为「同分支按序两 commit、单 PR 闭环」，不削弱任何安全 / 校验门禁；CI 对无法判定 scope 的提交保守触发全量 tier0-3+5+6（与 meta 同），单 PR 闭环形态 A 在 CI 层面等价于 meta PR，风险可控。
- **meta：`AGENTS.md` §7.2 `skill-forge` 实测值随 PR #239 刷新**：该技能 13 项修订（PR #239，`7af72d6`）使开发态 `Skill-元技能，Skill创建校验器.md` 由 43220 B 增至 **47275 B**；本轮以 fresh main blob 重算并刷新 §7.2 行实测值为 **1 文件 / 47275 B / 0 CR / 聚合 md5 `5d3c0ab2…`**（单文件型口径：相对路径取 `SKILL.md`，序贯喂入 `SKILL.md\0` + 文件字节后取 md5，全值 `5d3c0ab2e1a56906adc211bc9eca9fa6`；原值 43220 B / `7ec93d52…`）。部署态 `skill-forge/SKILL.md` 已随 PR #239 合并后经 §7.7 唯一入口 `deploy-skill.cjs --skill skill-forge --ref origin/main` 从 main blob 逐字节重建（47275 B，§7.3 三项判据零不一致）。

### Fixed
- **meta：唯一同步器兜底 `scripts/deploy-manifest.json` 漏登记 `ref-material-writing/LICENSE` 排除**：`AGENTS.md §7.2` 早已声明该文件「仓库专有、不入部署态」，但新建的 §7.7 同步器只登记了 `codebase-memory` 一项，导致 `--verify --all` 把「部署态本就不该有 LICENSE」误报为三项判据不一致（20 技能中 2 个技能共 3 个 `bad`）。本轮按登记表补登 `ref-material-writing.exclude = ["LICENSE"]`；修复后全量 `--verify --all` 为 20 技能 / `verifyBad=0`。属门禁铁律①「有能力但没接线」的同类缺口：声明在册 ≠ 实现接线。
- **meta：修正 `AGENTS.md` §7.1 与 §7.2 的 chrome-devtools 事实矛盾**：基于部署态副本实际代码核验（`localization/deploy.cjs` 与开发态逐字节一致，部署态内 README 第 64 行自述「全局安装 + 构建 + vendoring + 配置编排」，8 处引用均指向安装 / 激活，无一写用户级 skills 目录），坐实旧 §7.1「部署副本由 `node localization/deploy.cjs` 生成」「每次改主副本须重跑它同步」两处为事实错误，已改写为「副本同步由 §7.7 唯一入口从 main blob 逐字节重建」，并声明旧表述作废。
- **meta：`AGENTS.md` §7.3 作废「单纯 CRLF 差异一律豁免」历史措辞**：改为唯一判等口径「逐字节 == main blob + `hash-object --no-filters` == blob sha + CR = 0」三项；`.gitattributes`（`* text=auto eol=lf`）生效后 blob 与工作树恒 LF，不存在需豁免的行尾差异。主表各判定列残留的「CRLF 豁免口径」按新条统一释义，**不回改旧条目**（表内记当前状态、CHANGELOG 记历史流水）。
- **meta：`README.md` 第 143 行悬空脚本引用**：`sync_and_deploy.cjs` / `mirror_to_target.cjs` 两个文件实测已不存在（技能内 README 第 78 行明确「方案 A 下移除」），本轮更正为现行 `localization/*.cjs` 职责说明。
- **meta：`AGENTS.md` §7.2 表头与全表残留的「CRLF 豁免口径」彻底清理**：表头仍写「判等口径依 §7.3『单纯 CRLF 差异一律豁免』」，与 §7.3 已作废该措辞的三项判据直接矛盾；本轮把表头、§7.3 说明与 16 处判定列等**共 23 处**历史措辞统一改为「§7.3 三项判据全过」，并同步修订 §7.3 中「不回改旧条目」「逐字节 == blob（去 CR 后）」两处过时表述。全表复扫 `CRLF 豁免口径` = 0。
- **后续更正·必读（覆盖本日两条前序 Fixed 条目）**：① 前序「修正 §7.1 与 §7.2 事实矛盾」条目写「8 处引用均指向安装/激活」，该计数只统计了 `localization/fragments/` 两份片段；本轮逐文件复核实测为 **35 处 / 11 文件**，§7.1 与 §7.7 均已更正，PR #236 的调用链同步亦按 35 处完成。② 前序「§7.3 作废 CRLF 豁免口径」条目写「主表判定列残留措辞按新条统一释义、不回改旧条目」，该阶段性处置已被本轮**全表清理**取代；旧条目保留作历史流水，以本条目为当前状态。
- **目录型 Skill：`open-medical-skills/README.md` 双形态事实错误**：旧模块五称「4 个子技能不作为 `skills/` 下独立兄弟目录、不单独被 Agent 激活」，与实测（4 个目录真实存在、`SKILL.md` 的 YAML `name` 与目录名一致、§7.2 已逐行登记）不符；已更正为「内嵌父包 + 独立顶层目录」双形态，薄包装两种形态都同步。

- **dir/Workbuddy专属：wechat-article-to-ima 卡片残留清理 + reset-card 累计态清零 + Cookie 完整性预检（PR #241，`183742c`）**：基于卡片 A 全量重搜执行审计（E1~E6/D6 等）做根因修复。① `reset-card` 残留清理：`state.js` 新增 `cleanCardResidue(opt,data)` 删除本卡 `pending_fetch/<dedupKey(title)>.md` 桩、`failed_quarantine/<card>__*.md` 隔离区文件、`_process_summary_<card>.json`，并清理空 `pending_fetch/`；`cmdResetCard` 先清残留再清 articles，保留 `name`（E6）、归零 `searchedKeywords/failureClass/status/note/attempts/nextRetryAt/pendingKeywords`。② 修复 `state.js` `cmdResetCard` 的 TDZ 致命缺陷（引用 `data.cards[card]` 早于 `const card = ensureCard(...)` 声明，导致 `reset-card` 必现 `ReferenceError` 阻断）。③ Cookie 完整性预检：`check-deps.js` 新增 `checkCookieCompleteness(cookieFile)`，要求 Cookie 同时含 `SUV` 与 `SNUID`/`SUID`，缺失 `SUV`（会话级访客标识，缺失即触发搜狗反爬熔断，即 E3）明确告警；`SKILL.md` 同步补「Cookie 须含 SUV」「每轮重跑 check-deps 探活调试浏览器存活（E2 反爬熔断浏览器死亡韧性）」两条提示。`SKILL.md`/`引导词.md` 端口事实更正：9222 为 WorkBuddy Electron（被 `resolve_midlink` 拒绝），真实调试浏览器（360Chrome）在 9223 或 9222~9240 其它高位端口，须显式 `export SOGOU_CDP_PORT=<真实端口>`；续跑守护 `antispider_partial` 闭环补 `--failure-class transient`。新增离线回归 `tests/test_reset_card_cleanup.js`（17 断言：A 卡残留全删、B 卡对照零误删、name 保留、累计态归零）。验证：目录级 `run_all.py --scope dir/Workbuddy专属 --project-tests` PASS=13/FAIL=0；因 `Workbuddy专属/` 顶层无 SKILL.md 被 scope-map 判为 meta，本 PR 触发**全量** tier0-3+5+6 且三项全绿；新增 1 套测试已登 `test_manifest.py`。部署态待合并后经 `scripts/deploy.js` 从 main blob 逐字节重建并刷新 §7.2（25 文件）。

- **meta：AGENTS.md §7.2 映射表随 PR #241 重新复采刷新**：`wechat-article-to-ima` 行实测由 24 文件 / 349468 B / 5291 行 / 聚合 md5 `d00648cf…` 更新为 **25 文件 / 363616 B / 5483 行 / 0 CR / 聚合 md5 `f748c900…`**；4 个变更文件 blob sha 同步更新（SKILL.md `2670755a…`→`debb2733…`、scripts/check-deps.js `e22b49e4…`→`82c552d3…`、scripts/state.js `621776bc…`→`605b4fef…`、引导词.md `d3f7f439…`→`0934b089…`）+ 新增 tests/test_reset_card_cleanup.js `fe56b2c8…`，其余 20 文件 sha 不变；「项目级测试 12 套」同步校正为 13 套，写后校验 24/24→25/25。部署态经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建（写入 5 / 未变化 20 / 失败 0），写后校验 25/25；§7.3 三项判据全过：部署态逐字节 == blob 25/25、`git hash-object --no-filters` == blob sha 25/25、CR=0。

- **meta：澄清 `AGENTS.md` §5.5 形态 A 与 §4 worktree 纪律矛盾（D1）+ `dir/Workbuddy专属` CI scope 一致性（D2）**：① §5.5「形态 A（单 PR 闭环）」要求「技能 commit 后切回主工作树对该分支追加 docs(meta) commit」，但 §1.3/§4 强制每个 Skill 改动必开专用 worktree（分支恒被该 worktree 占用），主工作树 `git checkout <该分支>` 必报 `fatal: '<分支>' is already used by worktree at '<worktree-path>'`（已实测复现：主工作树 `git checkout feat/Workbuddy专属-wechat-article-search-e3-cookie-suv-20261112155612` 报同式 fatal，exit 128，主工作树保持 main 无副作用）。故形态 A 对 Skill 改动**实际不可达**，其 meta 登记（§7.2/CHANGELOG/README）**必须**走形态 B（独立 meta PR）；形态 A 文字保留作完整性参考但明确标注「对 Skill 改动不适用」。同步修正 §7.6.5（原「可经形态 A 单 PR 闭环」改为「必须走形态 B」）。② §5.3 补注 `dir/Workbuddy专属` 的 CI 实际行为：`Workbuddy专属/` 顶层无 SKILL.md，CI scope-map 仅当 `<顶层目录>/SKILL.md` 存在才产出 `dir/<顶层目录>` scope，故落在该目录下的改动一律判 meta（全量 CI）、永不触发 `dir/Workbuddy专属` scoped smoke——属文档与 CI 行为一致性加固，不改 CI 代码。

- **dir/Workbuddy专属：wechat-article-search E3 从根因消除 Cookie 缺 SUV（PR #244，`adc0b4b`）**：`scripts/get_sogou_cookie.js` 关键 Cookie 完整性校验集合 `KEY_COOKIE_NAMES` 原仅含 `[SNUID, SUID]`，缺失反爬熔断关键会话标识 **SUV**，致退出码 3 把「仅 SNUID/SUID、缺 SUV」的残缺 Cookie 误判为完整、放行流入下游检索，稳定触发搜狗反爬验证码（E3 根因）。修复：① `KEY_COOKIE_NAMES` 提升为模块级常量并补入 `'SUV'`；② 抽取纯函数 `evaluateKeyCookies(seen)`（缺失键判定）并 `module.exports` 导出，供离线回归复用；③ 增加 `require.main === module` 守卫，被 `require` 时不自动启动 `main()` 连接浏览器；④ 错误文案显式点名 SUV 为反爬会话级访客标识。`tests/run_tests.js` 新增 `[Step4/E3]` 离线回归（零网络）断言四态判定。验证：目录级 `node tests/run_tests.js` **59/59 全部通过**（含 E3/E3a/E3b/E3c/E3d 共 5 项断言）；pre-commit 冒烟 31 OK/0 FATAL、scope 校验 `dir/Workbuddy专属` 通过；因 `Workbuddy专属/` 顶层无 SKILL.md 被 scope-map 判为 meta，本 PR 触发**全量** tier0-3+5+6 且三项全绿。部署态待合并后经 `scripts/deploy.js` 从 main blob 逐字节重建并刷新 §7.2（13 文件）。

- **meta：AGENTS.md §7.2 映射表随 PR #244 重新复采刷新**：`wechat-article-search` 行实测由 13 文件 / 114460 B / 2339 行 / 聚合 md5 `01cdb0fa…` 更新为 **13 文件 / 117930 B / 2389 行 / 0 CR / 聚合 md5 `71af7cfc…`**；2 个变更文件 blob sha 同步更新（scripts/get_sogou_cookie.js `2ba333d3…`→`b7ce89f2…`、tests/run_tests.js `3f43ab20…`→`a83113c5…`），其余 11 文件 sha 不变；项目级测试仍为 2 套（E3 回归并入 `run_tests.js`，未新增文件）。部署态经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建（写入 2 / 未变化 11 / 失败 0），写后校验 13/13；§7.3 三项判据全过（复采从 main blob 逐字节复采完成）。

- **后续更正·必读（覆盖本日 PR #243 条目「形态 A 不可达 → 一律走形态 B」的错误结论）**：PR #243 正确识别了 §5.5 旧措辞「切回主工作树对该分支追加」在 worktree 纪律下不可达（已实测复现 `fatal: '<分支>' is already used by worktree`），但据此得出「形态 A 对 Skill 改动不可达、一律走形态 B」属**错误推导**，直接推翻了 PR #240 确立的「单 PR 闭环（形态 A）」目标形态。正确解法是**修正机制而非放弃形态 A**：功能分支既已在专用 worktree 检出，meta 登记 commit（仅 `CHANGELOG.md`/`README.md`/`AGENTS.md` §7.2）直接**在该 worktree 内（分支已检出）追加**即可，无需 checkout 到主工作树；同步在 §4.3 开「形态 A」窄例外、`.githooks/pre-commit` 的 `dir` scope 校验放行上述三个 meta 登记文件（hook §2.3）。三处齐改后，形态 A 在 worktree 纪律下**完全可达**，为单技能改动的首选单 PR 闭环形态；形态 B 保留为「多技能 meta 批量归集」形态。AGENTS.md §5.5 / §4.3 / §7.6.5 已同步修订，本条目为当前状态。

- **dir/Workbuddy专属：修复卡片 A 强制重搜核验发现的 D1/D2/D3/D4/D6 缺陷（PR #247，`2866c2d`）**：基于 `2026-11-12_A_audit.md` 闭环审计，修复 5 项缺陷。`wechat-article-search/SKILL.md` + `get_sogou_cookie.js` 端口契约统一为「9222=WorkBuddy Electron 必拒、真实调试浏览器落 9223+」（D3，接纳用户权威修正）；`wechat-article-to-ima/check-deps.js` 浏览器未就绪时 `cdp_port` 不再输出误导性 9222、改置 `null` 以「— 不可用」呈现（D1）；`state.js` 新增 `CARD_NAMES` 常量 + 接线 `--name`，`reset-card` 重建卡时回填展示名（`A=总包/B=城更/C=全域土地`，D2）；`引导词.md` 限定 `searchedKeywords` 仅记「成功产出结果」的检索词、被 ANTI_SPIDER 阻断的词不记 `searchedKeywords` 改入 `pendingKeywords`（D4，续跑 `diff-keywords` 差集可重新纳入重试）；澄清 F4a 触发 → `completed` 不可达、唯一正确出口是 `antispider_partial`（D6）。`node --check` 三 JS 全过；离线端到端实测 D2（`reset-card --name` 与常量回退）与 D4（成功词入 searched / 阻断词入 pending / `diff-keywords` 正确重纳入 3 阻断词）均正确。部署态经 §7.7 唯一入口从 main blob 逐字节重建；§7.2 聚合 md5 由下一轮 canonical 复采刷新（本条目不引入非权威 hash）。

- **dir/chrome-devtools：示例配置调试端口 9222→9223（PR #248，`37dbd21`）**：`local-config.example.json`（`debugPort`）与 `mcp-local-config.example.json`（`--browserUrl`）两份示例端口改为 9223，与运行时默认启动端口（9223）及端口契约一致（9222 为 WorkBuddy 自身 Electron，被 `resolve_midlink.js`/`get_sogou_cookie.js` 按 UA 正则甄别并拒绝）。不入库的 `local-config.json`/`mcp-local-config.json` 不受影响。

---

## [2026-11-11]

### Fixed
- **dir/Workbuddy专属：wechat-article-to-ima 修复依赖误报 + folder_id 硬编码错位 + 去重分页缺陷（Issue 1/2/3/5，PR #217）**：针对固化的 5 项问题中的三项代码级缺陷进行核查坐实与修复。① Issue1（firecrawl CLI 缺失误报）：`scripts/check-deps.js` 拆除裸 `spawnSync('firecrawl')` 误报根源 `firecrawlCliOk()`，firecrawl 改判「委派目标 web-search/firecrawl 存在 + 密钥就绪」硬门禁（`cliDelegated:true`、`usable=skillPresent&&keyPresent`），不再因 Windows 下全局无扩展名 bash 脚本 ENOENT 误报缺失。② Issue2（chrome-devtools 端口不可达误报）：`scripts/resolve_midlink.js` 移除读陈旧 `local-config.json` 的逻辑，`resolveCdpPort()` 改为「编排回传 `SOGOU_CDP_PORT` 优先、缺省 9222、绝不自行扫描/拉起」；`check-deps.js` 软依赖 chrome-devtools 仅判目录存在 + 实时探活编排回传端口，缺失仅告警并指回 Agent 编排拉起。③ Issue3（folder_id 配置错位）：`scripts/state.js` 新增 `resolve-folder` 子命令，按任务卡配置表的 `folder_name`（ima 实际子目录名）实时向 `openapi/wiki/v1/get_knowledge_list` 探查真实 `folder_id`（media_id），分页遍历根目录、仅匹配 `media_type!==11` 的文件夹、去重键归一化；`SKILL.md` 任务卡配置表 folder_id 列改为 folder_name（工程总承包EPC/城市更新/全域土地和生态修复），入库流程要求先经 `resolve-folder` 实时解析（禁止硬编码）。④ Issue5（去重分页缺陷）：`scripts/pipeline.js` 新增 `listAllKb(kbId, folderId)` 游标分页（保留 media_type，循环至 200 页），替换原 5 处单页 `limit:50` 调用，消除子目录笔记 >50 时去重/复验不全。另：`SKILL.md` 降级链与第三方技能编排章明确 2/3 级经 Agent 编排（硬门禁 G1/G2/G3）委派 web-search/firecrawl 与 chrome-devtools，本技能不再重复造轮子。新增离线回归 `tests/test_deps_and_folder.js`（30 断言，ima_api.cjs 由本地桩接管，覆盖 Issue1/2/3 契约）。验证：目录级 `run_all.py --scope dir/Workbuddy专属 --project-tests` PASS=12 FAIL=0（新增 1）；仓库级 `run_all.py --tier 0,1,2,3,4,5,6` 76 OK/0 FATAL；`test_manifest.py` 已补登（配套 meta 分支）。部署态待 dir PR 合并后经 `scripts/deploy.js` 从 main blob 逐字节重建并刷新 §7.2。


### Added
- **dir/Workbuddy专属：wechat-article-to-ima 新增「编排协调型架构原则」章并清理 SKILL.md 修改日志式冗余标注（PR #219，`1dfdc90`）**：① 新增「编排协调型架构原则（本技能定位与协作纪律）」章，确立五条根本约定——一、两种调用方式（Agent 编排为主配硬门禁 G1/G2/G3 + 代码自动为辅，仅承担 0/1 级链路/过滤/闸门/状态机/ima 开放接口 HTTP 调用/handback 回收）；二、派发→回收消费（含过程产出物 `pending_fetch/`·`failed_quarantine/`，铁律「先复验、再消费」）；三、不重复造轮子（检索→`wechat-article-search`、2 级→`web-search`→`firecrawl`、3 级→`chrome-devtools`、入库→`ima-skills`；`dedupKey`/`locateImaApi`/`checkBrowser` 单一事实源）；四、不越独立技能主 `SKILL.md` 调脚本（唯一必要高价值例外 = `ima_api.cjs` 模块导出 + `resolve_midlink.js` 直连 CDP `/json`，均已注明理由）；五、统一优雅编排风格（三段式「触发→读其 `SKILL.md`→按工序」+ 降级 0→1→2→3 + handback 统一 `NEEDS_FETCH` 标记 + 缺依赖降级告警文档回退）。既有「第三方技能编排（Agent 路由与硬门禁）」章加交叉引用，形成「原则↔细则」互引。② 无损清理 SKILL.md 20 处修改日志式冗余标注（日期戳与「实测更新/修正/强化/新增/沉淀/补齐」「改动 B」「现已去除」「旧值」等），仅剥离历史叙述、保留功能性约束与防错依据（30 字符截断规则、F4a/b 拆分后果、93% 误杀率、幽灵记录成因）。代码经全量审计确认完全合规，无需修复。验证：pre-commit 门禁（Tier0 密钥/忽略、Tier1 结构冒烟、scope 校验 `dir/Workbuddy专属`）全过；部署态经 `scripts/deploy.js` 从 main blob 逐字节重建（21 文件；§7.2 映射表实际刷新见本日配套 meta PR #221，此前 #220 条目误述已刷新）。

### Fixed
- **meta：刷新 AGENTS.md §7.2 映射表（wechat-article-to-ima），纠正 #220 误述已刷新（PR #221）**：§7.2 该条目自 PR #209（2026-11-10）刷新为「17 文件 / 254450 B / 3905 行 / 聚合 md5 `9d54629e…`」后，#211（新增 test_fetch_diagnosis/test_aux_markdown + tests/fixtures 3 件套）、#217（新增 scripts/check-deps.js + tests/test_deps_and_folder.js、改 pipeline/resolve_midlink/state）、#219（SKILL.md 编排协调型章 + 20 处清理、引导词.md 修订）累积改动使开发态文件集与字节数变化，但 §7.2 未同步；且 #220 的 CHANGELOG 条目误述「已刷新 §7.2」。本次从 main blob 权威复采并全量登记逐文件 sha：21 文件 / 302435 B / 4606 行 / 0 CR；聚合 md5 `7e4384eb…`；SKILL.md `003a15c4…`、引导词.md `d6a83eb7…`、.gitignore `1933586d…`、scripts/check-deps.js `cf6eaccd…`、scripts/deploy.js `68c74da9…`、scripts/pipeline.js `769f3f36…`、scripts/resolve_midlink.js `ca8fe25c…`、scripts/state.js `82ffbc48…`、tests/ 下 10 套 .js（`4ff7bc1e`/`04935a32`/`b0e71f54`/`c871594a`/`3468c14f`/`772cc123`/`b729e1d2`/`f40af02b`/`1aeef37a`/`c6c8448e`）+ 3 fixtures（`99d28e1f`/`b057b95d`/`d77a314a`）。与 deploy.js `--ref main` 实测「21 文件 / 21/21 逐字节一致」吻合。验证：meta PR 触发全量 CI（tier0-3,5,6）须全绿。
### Fixed
- **dir/Workbuddy专属：wechat-article-to-ima 卡片 A 审计缺陷闭环 + 四套引导词与代码契约对齐（PR #222）**：基于部署态卡片 A 全量重搜执行审计（E-01～E-21）做交叉/关联分析，按「代码层 or 引导词层」裁决归属并双向对齐。① 代码层：E-17 反爬验证码页「假成功」（新增 `looksLikeErrorPage()` / `validateHandback()`，`evaluateGate()` 错误页语义最高优先否决，`consumePending()` 拒收并保留文件，杜绝无 delete 端点的不可逆 KB 污染）；E-16 `reset-card` × 隔离区闸 2 死锁（`ingestQuarantine()` 接纳带本卡前缀的孤立残留）；E-19 跳过统计拆细；E-06 主流程入库复验改 `listAllKb()` 全量分页；E-07 `reset-card` 归零 `status/note/attempts/nextRetryAt/pendingKeywords`；E-12 `classifyReport.closed` + `report` 输出「闭环判定」行（四栏齐全≠闭环）；E-02/E-08 `checkBrowser()` 拒绝 WorkBuddy Electron 身份；E-22 入库成功日志改 `gate.chars/gate.periods`（原引用未定义变量会在已写 KB 后抛 `ReferenceError` 被误判失败）。② 本轮新发现并修复两个入口级 BUG：E-23 `pipeline.js` 参数守卫漏 `opt.ingestPending`，使四套引导词里的 `--ingest-pending` handback 回收命令 exit=1 只打印用法；E-24 `state.js` 对 `--progress` 强制必填、仅 `resolve-folder` 提前分流，而 `classify-failure` 是纯函数却被拦，与 `SKILL.md`「离线判定」自相矛盾。③ 引导词层：禁硬编码 `folder_id`，改 `folder_name` + `resolve-folder` 实时解析；`[SKILL]/[WS]/[FID]` 绝对路径；不复述 12 步工作流/过滤/闸门/状态机/降级链；补齐 `--workspace/--card/--kb-id/--folder-id`；新增 `--ingest-pending` / `--ingest-quarantine` 两条回收命令；收尾 `completed`↔`partial` 二选一；闭环判据扩到第五栏「移交Agent编排」+ `pending_fetch/` 余量 + `failed_quarantine/` 残留 + 两词簇全搜；续跑守护禁用 `reset-card`；`SKILL.md` 内联引导词副本改唯一指针。验证：`run_all.py --scope dir/Workbuddy专属 --project-tests` PASS=54/FAIL=0（项目级 12/12）、`--tier 0,1` 31 OK/0 FATAL、`--tier 0,1 --staged` 31 OK/0 FATAL；E-23 按门禁铁律②注入缺陷复跑确认两条断言均 `✗` + `[FAIL] wai-pipeline-contract (exit=1)` 后逐字节还原；引导词全量命令参数与 `parseArgs` 契约静态核验通过；9 文件 +296/−118、纯 LF、零未跟踪。
- **meta：AGENTS.md §7.2 映射表随 PR #222 重新复采刷新**：`wechat-article-to-ima` 行实测由 21 文件 / 302435 B / 4606 行 / 聚合 md5 `7e4384eb…` 更新为 **21 文件 / 318883 B / 4784 行 / 0 CR / 聚合 md5 `03543ab6…`**；9 个变更文件 blob sha 同步更新（SKILL.md `003a15c4…`→`07445974…`、引导词.md `d6a83eb7…`→`89722cbc…`、check-deps.js `cf6eaccd…`→`e22b49e4…`、pipeline.js `769f3f36…`→`ee344d00…`、resolve_midlink.js `ca8fe25c…`→`5cc854bb…`、state.js `82ffbc48…`→`621776bc…`、test_pending_handback.js `f40af02b…`→`da04f544…`、test_pipeline_contract.js `1aeef37a…`→`ccf525bb…`、test_state.js `c6c8448e…`→`fbbc4f24…`），其余 12 文件 sha 不变。部署态经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建（写入 9 / 未变化 12 / 失败 0），写后校验 21/21；§7.3 三项判据复采全过：部署态逐字节 == blob 21/21、`git hash-object --no-filters` == blob sha 21/21、CR=0。
- **dir/Workbuddy专属：wechat-article-to-ima 补齐 `引导词.md` 两层测试零读取缺口（§⑪ 契约覆盖，PR #224）**：核查坐实仓库级 `scripts/smoke/`（含唯一清单 10 条 wai 条目）、`.githooks/` 与本技能 `tests/` 均未读取或校验 `引导词.md`，致 E-23（`--ingest-pending` 被参数守卫拒绝）/E-24（`classify-failure` 被 `--progress` 必填拦住）「文档写着能跑、实跑 exit=1」长期无人察觉。按 §9.4 复用优先，在唯一清单已登记的 `wai-pipeline-contract`（`tests/test_pipeline_contract.js`）新增 §⑪「引导词.md 契约覆盖」+112 行：静态判据（4 套自含性 / `[WS][SKILL][FID]` 占位符 / 禁硬编码 `folder_id` / 从 `parseArgs` 源码抽参数白名单逐条比对 ≥20 条命令 / 闭环判据 / 续跑守护禁 `reset-card` / `reset-card` 恰 3 处）+ 行为判据（把引导词命令实例化真跑 `--ingest-pending`、裸跑 `classify-failure`）。验证：`run_all.py --scope dir/Workbuddy专属 --project-tests` PASS=12 FAIL=0（§⑪ 32 条断言全 ✓）；按门禁铁律②文件式脚本 4 组注入缺陷（硬编码 folder_id / 错误参数 `--ingest-pendng` / `classify-failure` 误加 `--progress` / 抹除「闭环判定」）均如期 exit=1 + `[FAIL] wai-pipeline-contract`，逐字节还原后 `引导词.md` == main blob `89722cbc…`；`--tier 0,1 --staged` 31 OK/0 FATAL/0 WARN；pre-commit hook 二次门禁 + scope 校验通过。清单 `kind/risk/cmd` 三者未变，按 §9.6.2 无需同步 `test_manifest.py`。
- **meta：AGENTS.md §7.2 映射表随 PR #224 重新复采刷新**：`wechat-article-to-ima` 行实测由 21 文件 / 318883 B / 4784 行 / 聚合 md5 `03543ab6…` 更新为 **21 文件 / 326350 B / 4896 行 / 0 CR / 聚合 md5 `5c9ac140…`**；仅 `tests/test_pipeline_contract.js` blob sha `ccf525bb…`→`257712d3…`（+112 行 / +7467 B，与提交 diff 完全吻合），其余 20 文件 sha 不变。部署态经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建（写入 1 / 未变化 20 / 失败 0），写后校验 21/21；§7.3 三项判据全过：部署态逐字节 == blob 21/21、`git hash-object --no-filters` == blob sha 21/21、CR=0。
- **dir/Workbuddy专属：wechat-article-to-ima 四套引导词章节自含化 + §⑪ 章节级契约覆盖（PR #226，`35645f9`）**：按「复制单套章节即零编辑可执行」目标，取消 `引导词.md` 顶部共享前置区，把 5 类必要内容（定位与自含声明 / 已加载本技能前提 / 唯一事实源分工 / `[WS][SKILL][FID]` 三符号定义与路径纪律 / 闭环通则）逐套下沉到 A / B / C / 续跑守护；同时把「步骤 1 代码级入口 / 步骤 8 入库与步骤 9 复验 / 冷却 120 秒」等逐步说明压成单一「按 `SKILL.md` 工作流端到端执行」指针句，续跑守护删去触发场景与续跑 1–7 步逐条复述，不复述主 `SKILL.md` 流程与实现细节。`SKILL.md` 调用示例章措辞同步。`tests/test_pipeline_contract.js` §⑪ 由 `GUIDE.includes()` 全文全局断言（只要任意一套或共享区出现符号即通过，结构上检不出单套缺失）升级为逐章节断言：每套 16 项必要内容 / 零跨段引用 / 不复述实现细节 / 无硬编码 `folder_id` / `resolve-folder --name` 与本卡 `folder_name` 一致 / 单段命令数下限，保留命令参数白名单与 E-23·E-24 端到端实跑。验证：自含性机器核查 55/55 PASS（含 4 套单段隔离落盘 + A 套 `--ingest-pending` 与续跑 `classify-failure` 实例化实跑 `exit=0`）；统一入口 `PASS=12 FAIL=0 SKIP=0`；反向测试 6 组注入缺陷全部如期 `[FAIL] wai-pipeline-contract`、逐字节还原后基线复跑全绿；`--tier 0,1 --staged` 31 OK / 0 FATAL / 0 WARN。依 §9.4 复用已登记 `wai-pipeline-contract`，kind/risk/cmd 三者未变，按 §9.6.2 无需同步 `test_manifest.py`；本 PR 无新增文件，§9.8 新增文件覆盖分析不适用。
- **meta：AGENTS.md §7.2 映射表随 PR #226 重新复采刷新**：`wechat-article-to-ima` 行实测由 21 文件 / 326350 B / 4896 行 / 聚合 md5 `5c9ac140…` 更新为 **21 文件 / 332595 B / 4949 行 / 0 CR / 聚合 md5 `ab56d861…`**；3 个变更文件 blob sha 同步更新（SKILL.md `07445974…`→`8b3c5431…`、引导词.md `89722cbc…`→`d3f7f439…`、tests/test_pipeline_contract.js `257712d3…`→`2ba106ef…`），其余 18 文件 sha 不变。部署态经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建（写入 3 / 未变化 18 / 失败 0），写后校验 21/21；§7.3 三项判据全过：部署态逐字节 == blob 21/21、`git hash-object --no-filters` == blob sha 21/21、CR=0。

- **dir/Workbuddy专属：wechat-article-to-ima 回流外部工区高复用脚本 + 删除 SKILL.md 调用示例章（PR #228，`f859414`）**：全量盘点外部工区 128 文件（50 运行期/隔离区、26 日志、25 检索结果 JSON、15 一次性报告、12 脚本候选），按 §8.3 五类禁入库规则与「高频复用」判据逐项裁决：仅回流 2 类，其余 10 个脚本与 116 个非脚本文件明确不入库。① `_recapture_72.py`（本轮 PR #222/#224/#226 已用 3 次的 §7.2 复采工具）参数化为 `tests/test_deploy_parity.py`：`--repo/--ref/--skill-rel/--deploy/--json`，仓库根由 `__file__` 上溯 `.git` 推导；双模式（真实部署态 / 部署态缺失时由 main blob 合成副本自检，杜绝静默 SKIP）；三项判据（逐字节 == blob、`hash-object --no-filters` == blob sha、CR=0）+ 判据自身有效性下限 + 独立临时目录 1 字节腐坏反例注入验证检出力后逐字节还原。② 合并 `_guide_selfcontained_reverse_test.py` 与 `_guide_reverse_test.py`（后者判据名在 PR #226 后已部分失效）为 `tests/test_guide_reverse.py`：6 组缺陷注入 → 断言被测门禁 `test_pipeline_contract.js` 如期 `✗` 且 exit≠0 → 逐字节还原 → 基线复跑，直接跑被测门禁避免自身被统一入口调度时递归。③ `_guide_selfcontained_check.py` 的 55 项判据已由既有 `wai-pipeline-contract §⑪` 覆盖，按 §9.4 复用优先**不回流**，不重复造轮子。④ 删除 `SKILL.md`「调用示例（引导词）」章节（5 行），全仓库无悬空引用。验证：`--scope dir/Workbuddy专属 --project-tests` PASS=12/FAIL=0；`--tier 0,1 --staged` 31 OK/0 FATAL/0 WARN；两脚本真实/自检双模式与 `--json` 全绿（反向测试 6/6 检出、基线 123/0）；4 文件 CR=0。§9.8 新增文件覆盖分析已在 PR 描述留痕。
- **meta：AGENTS.md §7.2 映射表随 PR #228 重新复采刷新 + test_manifest.py 登记两项回流测试**：`wechat-article-to-ima` 行实测由 21 文件 / 332595 B / 4949 行 / 聚合 md5 `ab56d861…` 更新为 **23 文件 / 354131 B / 5433 行 / 0 CR / 聚合 md5 `3a78d347…`**；3 个变更 blob sha 同步（SKILL.md `8b3c5431…`→`46ef25d1…`、新增 tests/test_deploy_parity.py `9ff23f68…`、新增 tests/test_guide_reverse.py `f4aa08c9…`），其余 20 文件 sha 不变；「项目级测试 10 套」同步校正为 12 套，写后校验 21/21→23/23。部署态经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建（写入 3 / 未变化 20 / 失败 0），写后校验 23/23；§7.3 三项判据全过（复采由本轮回流的 `test_deploy_parity.py` 自举完成）。`scripts/smoke/test_manifest.py` 新增 `wai-deploy-parity` / `wai-guide-reverse` 两条 `dir/Workbuddy专属` 登记（regression/offline），经唯一入口 `--scope dir/Workbuddy专属 --project-tests` 调度 PASS=14/FAIL=0/SKIP=0。
- **dir/Workbuddy专属：wechat-article-to-ima 修正 deploy.js 头注释过时 CRLF 理由（PR #230，`c636291`）**：纯注释改动（1 文件 / +6 −4），CLI / 函数 / 流程零变更。删除「`core.autocrlf=true` ⇒ 工作树恒 CRLF」旧结论（2026-11-11 实测已作废：根 `.gitattributes` 含 `* text=auto eol=lf`，blob 与工作树均恒为 LF，CRLF 不再由 checkout 产生），重建逻辑真实动机更正为「内容权威 + 避免未提交差异污染」，并保留 §7.3 行尾纪律说明。验证：目录级 `run_all.py --scope dir/Workbuddy专属 --project-tests` PASS=14/FAIL=0；`--help` 注释抽取正常；旧措辞 `core.autocrlf=true` 已清除、新措辞落地；文件 CR=0；§9.8 测试覆盖分析——纯注释修改不新增行为、既有契约测试均不读该注释，无新增测试缺口。
- **meta：AGENTS.md §7.2 映射表随 PR #230 重新复采刷新**：`wechat-article-to-ima` 行实测由 23 文件 / 354131 B / 5433 行 / 聚合 md5 `3a78d347…` 更新为 **23 文件 / 354421 B / 5435 行 / 0 CR / 聚合 md5 `11ceaca3…`**；仅 `scripts/deploy.js` blob sha `68c74da9…`→`15ec7951…`（注释 +2 行 / +290 B），其余 22 文件 sha 不变。部署态经 `scripts/deploy.js --ref main` 从 main blob 逐字节重建（写入 1 / 未变化 22 / 失败 0），写后校验 23/23；§7.3 三项判据全过（复采由 `test_deploy_parity.py` 自举完成）。

---

## [2026-11-10]

### Added
- **dir/Workbuddy专属：wechat-article-to-ima 落地四套引导词（引导词.md）+ SKILL.md 调用示例，修 reset-card 措辞，补 G4 回归（PR #201，`83ccdba`）**：新增 `引导词.md`——沉淀修正后四套引导词（引导词 A/B/C 各自针对卡片 A/B/C 全量采集，平行关系、进度按卡隔离互不污染；续跑守护针对 A/B/C 断点续跑，以 `diff-keywords` 取差集 + `--ingest-quarantine` 消费本卡隔离区，检测信号 = `status` ∪ `diff-keywords` 差集 ∪ 隔离区残差，修正仅看 `status` 的漏判）。`SKILL.md` 新增「调用示例」章节（引导词 A + 续跑守护全文）；修正 `reset-card` 措辞（重跑前重置；续跑请用 `diff-keywords`、勿调 `reset-card`）。`tests/test_pipeline_contract.js` 新增 ⑩ 隔离区残差消费不依赖 `status`（G4 回归，搜索完成但入库失败残留仍须被续跑守护消费）。验证：`test_state.js` 76/0、`test_pipeline_contract.js` 57/0（新增 4 项）；pre-commit 门禁（Tier0 密钥/忽略、Tier1 结构冒烟、scope 校验 dir/Workbuddy专属）全过；部署态经 `scripts/deploy.js` 从 main blob 逐字节重建 16/16 一致（含新 `引导词.md`），保留 `ima_credentials.json`。
- **dir/Workbuddy专属：wechat-article-to-ima 三卡进度文件隔离 + 每卡文件锁 + R8 防护 + 通用默认参数透传（PR #203，`ae669ce`）**：三卡共用同一 `[WS]` 时进度/结果文件由单份 `_progress.json` 拆为 `_progress_A/B/C.json`，消除整文件级 read-modify-write 丢失更新（lost update）；锁粒度从全局降为每卡文件（`_progress_<card>.json.lock`，`fs.openSync(path,'wx')` 自管互斥、陈旧 >5min 自动回收、零 npm 依赖），A↔B 互不争锁。`scripts/state.js` 新增 R8 防护（解析出的工作区/进度目录落在技能自身目录树内即报错拒绝，修复跨盘 `path.relative` 误判 bug）；`locateImaApi` 新增 `--skill-base` 透传（优先级高于 `IMA_API_CJS`/用户级/`__dirname` 推导）。通用默认参数优先级：`[WS]`/`card_id`/`技能基址` 由调度方经引导词传入、缺失回落内置默认（`[WS]` 内置 `D:\Documents\AI_Work_Temp\ima+WorkBuddy`）。零 Agent 表述：技能代码/文档不指定执行主体，执行拓扑由调度方手动经引导词传入。新增 `tests/test_concurrent_lock.js`（12 进程并发、10 断言全绿）验证隔离与锁争用；`tests/test_pipeline_contract.js` 适配每卡文件设计（58/0 PASS）。验证：目录级 6 套 node 测试全绿、仓库级 `run_all.py --tier 0,1` 31 OK/0 FATAL；deploy.js 从 main blob 逐字节重建 17/17 一致。
- **dir/Workbuddy专属：wechat-article-to-ima 整理 SKILL.md 冗余 + 引导词.md 精简为单段可闭环（PR #205，`329c14f`）**：按 skill-forge「单一事实源 / 不重复造轮子」原则收敛双源漂移。`SKILL.md` 删除与 `引导词.md` 逐字重复的「引导词 A」+「续跑守护」内联代码块；「限流与断点续跑」节改名「限流退避」并删除与「断点续跑与续跑守护」重复的第 7–8 项，第 6 项后补回指句；「调用示例」节仅保留指向 `引导词.md` 的指针。`引导词.md` 重写——A/B/C/续跑守护 各为单段、可独立粘贴给任一 Agent 闭环执行，不再复现技能已有 8 步命令块与关键词簇（改指 SKILL.md「任务卡配置表」「采集工作流」），消除重复造轮子。验证：pre-commit 门禁（Tier0 密钥/忽略、Tier1 结构冒烟、scope 校验 dir/Workbuddy专属）全过；部署态经 deploy.js 从 main blob 逐字节重建 17/17 一致（SKILL.md 61780 B / 引导词.md 3555 B 已覆盖），保留 `ima_credentials.json`；§7.2 映射表同步刷新为 17 文件 / 244113 B / 3830 行 / 聚合 md5 `799213e8…`。

- **dir/Workbuddy专属：wechat-article-to-ima 引导词 A/B/C 完整自包含 + SKILL.md 调用示例内联（PR #207，`e83c4ee`）**：依指令核查坐实并推翻 #205「仅留指针」设计。`引导词.md` 重写——A/B/C 各套完整自包含（各自显式声明 `[WS]=D:\Documents\AI_Work_Temp\ima+WorkBuddy`、本卡 `folder_id`、全量关键词簇（主+变体）、`reset-card --card X` 前置强制全量重搜、C 卡隔离区要点），删除互引（`工作流同 A` / `闭环判据同 A`）与「首跑/周期全搜/普通周期续跑」区分；「断点续跑」定义按用户口径（任一 Agent 未能完整执行 A/B/C 均算断点）收归「续跑守护」。`SKILL.md`「调用示例（引导词）」节完整内联「引导词 A」+「续跑守护」全文，与 `引导词.md` 逐字一致。验证：内联区块与 `引导词.md` 对应区块 byte-identical、违规短语已清除、四套引导词均含显式 `[WS]` 声明；pre-commit 门禁（Tier0/1 冒烟、scope `dir/Workbuddy专属`）全过；部署态经 deploy.js 从 main blob 逐字节重建 17/17 一致；§7.2 映射表同步刷新为 17 文件 / 254980 B / 3902 行 / 聚合 md5 `f36e1bf9…`。

### Fixed
- **dir/Workbuddy专属：wechat-article-to-ima 对齐 SKILL.md 内联引导词 A 与 引导词.md 逐字一致 + A/B 补隔离区要点，并刷新 §7.2（PR #209，`4628472`）**：采纳用户手动修订后的 `SKILL.md` 与 `引导词.md`，使两文件在「引导词 A」区块逐字一致并补齐隔离区要点。`SKILL.md` 内联「引导词 A」标题去 `（从头强制全量重搜）` 后缀、去冗余括号说明与本卡参数/关键命令前缀、闭环判据尾句「转续跑守护」删除、新增 A 卡隔离区要点；`引导词.md` A/B/C 标题去后缀、去开头括号说明、本卡参数/关键命令去前缀、闭环判据尾句删除、A/B 两卡新增隔离区要点（原仅 C 有），三套现同构。验证：pre-commit 门禁（Tier0/1 冒烟、scope `dir/Workbuddy专属`）全过；CI（smoke + scope-map）全绿；部署态经 deploy.js 从 main blob 逐字节重建 17/17 一致。本 PR 配套的 meta 提交同步刷新 AGENTS.md §7.2 映射表：聚合 md5 `f36e1bf9…`→`9d54629e…`、SKILL.md blob `8a439e83…`→`7de5c5d9…`、引导词.md blob `fee8cf0e…`→`3f0ff6ac…`，实测 17 文件 / 254450 B / 3905 行 / 0 CR（CRLF 豁免口径下最强一致态）。
- **dir/Workbuddy专属：wechat-article-to-ima D1-D3 抓取诊断保真 + 微信直连 Referer（PR #211，`b62200a`）**：修复抓取降级链三类缺陷。`scripts/pipeline.js` 新增 `buildFetchFailureReason(nativeErr, firecrawlReason)` 分离「原生 fetch 失败」与「firecrawl 兜底失败」双原因、不再吞掉 HTTP 状态码（D1）；`buildFetchHeaders()` 向微信直连注入 `Referer: https://mp.weixin.qq.com/` 提升直连命中率（D2）；`auxCriteria(html, text)` 对 firecrawl 直出 markdown 源按 markdown 语法（列表/标题/表格）判辅助判据、不再恒为 0 误关优质 md（D3）。新增离线单测 `tests/test_fetch_diagnosis.js`（9 断言，覆盖 D1 四组合 + D2 Referer + HTTP 状态码可见性护栏）/ `tests/test_aux_markdown.js`（6 断言，覆盖 markdown 三类结构 + HTML 源不退化 + 短 md 短路），优先失败用例、最小化修复、未改无关代码。验证：Skill 级 8 套离线测试全绿（pipeline_contract 58 / filter_rules 47 / fetch_failure_taxonomy 12 / state 76 / kb_consistency 10 / concurrent_lock 10 / fetch_diagnosis 9 / aux_markdown 6）；仓库级 `run_all.py --tier 0,1 --staged` 31 OK/0 FATAL；scope 校验 `dir/Workbuddy专属` 通过；`test_manifest.py` 已补登两测试（配套 meta 分支）。部署态待 dir PR 合并后经 `scripts/deploy.js` 从 main blob 逐字节重建。

### Changed
- **dir/Workbuddy专属：wechat-article-to-ima 抓取降级链重构——2/3 级改 Agent 编排 + pending_fetch handback 合同（Phase 7，PR 待建）**：将「1 级原生抓取失败后代码自动调用 firecrawl」彻底移除，改为 `pipeline.js` 落盘 `pending_fetch/<url>.md`（含 `<!-- NEEDS_FETCH -->` 标记 + 原 URL + 候选直链 + 失败原因 + 已试层级）移交 Agent 编排；由 Agent 经读 `web-search`/`chrome-devtools` 主 `SKILL.md` 后执行 2 级（`web-search`→`firecrawl` 正文抓取）/3 级（chrome-devtools）取正文并覆写同一文件回交；`--ingest-pending` 消费 handback 时重跑本技能过滤 + 完整性闸门（G3 强制复验，`evaluateGate` 纯函数复用）后入库。`state.js` 新增 `mark-needs-fetch`（`fetchStatus=needs-fetch`、`ingestStatus=pending`，不计入失败，`report` 单列「移交Agent编排」）。`SKILL.md` 新增「第三方技能编排（Agent 路由与硬门禁）」章（下级路由表 + G1 强制读源 / G2 强制顺级禁止跳级硬判失败 / G3 强制复验 + handback 合同），并改写「抓取降级链」「检索执行规则」「依赖检查」等节，去除对 `web-search`/`chrome-devtools` 内部步骤的冗余复述（遵循 self-contained 纪律）。`buildFetchFailureReason` 语义由「原生+firecrawl」更正为「原生+Agent 编排兜底（2/3 级）」双原因分离。`tests/test_fetch_diagnosis.js`/`tests/test_aux_markdown.js` 文案由 firecrawl 口径改为 Agent 编排口径；新增离线单测 `tests/test_pending_handback.js`（17 断言，覆盖 pendingKeyOf 确定性+防碰撞 / emitNeedsFetch 落盘 stub / isPendingStub 对 stub·handback 判别）。验证：目录级 `run_all.py --scope dir/Workbuddy专属 --project-tests` PASS=11 FAIL=0（含新测试）；`pipeline.js`/`state.js` `node --check` 通过；部署态待 dir PR 合并后经 `scripts/deploy.js` 从 main blob 逐字节重建并刷新 §7.2。

---

## [2026-11-09]

### Fixed
- **dir/Workbuddy专属：wechat-article-to-ima 断点续跑根治——partial 状态机 + searchedKeywords 定向续搜 + 隔离区补入（PR #197，`e7bae01`）**：修复续跑守护漏卡根因——旧实现 `pendingKeywords` 写而不读、`searchedKeywords`/`partial` 字段本不存在，导致重跑时无法判定「哪些词已搜、哪些卡需补入」。`scripts/state.js` 卡结构新增 `searchedKeywords`（累积去重集合）与 `failureClass`（`transient`/`permanent`），新增 `update-card --searched-keywords/--clear-searched/--failure-class`、`diff-keywords`（输出未搜词差集）、`classify-failure`（瞬时限流/网络 vs 永久凭据失效分类）；`validate` 向后兼容旧卡缺新字段。`scripts/pipeline.js` 新增 `--ingest-quarantine` 消费 `failed_quarantine/` 下未入库 `.md` 直接补入库（`shouldReingest` 纯函数跳过闸门未过篇目、KB 去重、复验 `media_type===11`），且检索前若 `pendingKeywords`/未搜词非空则只搜剩余词（避免重触发限流）。`SKILL.md` 新增「断点续跑与续跑守护」专章（触发场景一~四、可机读信号、五步续跑法、`permanent` 失败交人工且守护停止续跑）。测试扩展 `test_state.js`（73/0）+ `test_pipeline_contract.js`（44/0），全仓 5 套离线测试（test_state 73 / test_pipeline_contract 44 / test_filter_rules 47 / test_fetch_failure_taxonomy 12 / test_kb_consistency 10）全 0 失败。验证：CI 全量门禁（meta 分类触发 tier0-3,5,6）pass；部署态由 main blob 逐字节重建 15/15 一致、0 CR；保留 `ima_credentials.json`。
- **dir/Workbuddy专属：wechat-article-to-ima 修复 reset-card 累积态未清 + 隔离区跨卡污染 + 隔离区补入静默失效（PR #199，`3bd9d04`）**：方案 B 续跑守护上线后审计复现三处缺陷。① 缺陷 B（reset-card 累积态未清）：`reset-card` 原仅 `filter` 文章记录，未清卡级 `searchedKeywords`/`failureClass` → 强制全量重搜失效、旧 `permanent` 失败类沿用阻断重试；现清空本卡两字段且仅清本卡。② 缺陷 C（隔离区跨卡污染）：`--ingest-quarantine` 读共享 `failed_quarantine/` 时，对「本卡进度无记录」的文件仍 `shouldReingest(title,undefined)`（恒 true）→ 误将他卡残留 `.md` 入库本卡、同标题误食对方内容；现加双重闸（文件名卡前缀 `safeFile(card)+'__'` 非本卡跳过 + 无本卡进度记录跳过），写入侧文件名加卡前缀消除同标题跨卡碰撞。③ 连带缺陷（隔离区补入静默失效，测试中暴露）：`mark-ingested` 原无条件拒绝 `failed`/`filtered`→`ingested`，而隔离区补入恰是对 `failed` 文章重入 → 文件被删、进度仍 `failed`、功能形同虚设；现改为「未联机复核时拒绝，复核通过（KB 确存 `media_type===11`）则允许翻正」。测试扩展 `test_state.js` ⑥ 段（断言 reset-card 清本卡累积态且不影响他卡）+ `test_pipeline_contract.js` ⑨ 段（双模桩覆盖跨卡负向 + 同卡正向），全仓 5 套离线测试（test_state 76 / test_pipeline_contract 53 / test_filter_rules 40 / test_fetch_failure_taxonomy 12 / test_kb_consistency 10）全 0 失败；`run_all.py --scope dir/Workbuddy专属 --project-tests` PASS=7。验证：CI smoke/scope-map pass、mergeable；部署态由 main blob 逐字节重建（4 文件 hash 全 == blob）。

---

## [2026-11-05]

### Added
- **dir/Workbuddy专属：wechat-article-to-ima 补开发态→部署态同步脚本 `scripts/deploy.js`（PR #191，`831b9b7`）**：此前该技能无部署同步脚本，部署只能靠一次性临时脚本完成、不可复现，且易绕过 §7.3「部署态一律由 main blob 逐字节重建（不经工作树）」硬规则。新脚本零依赖（Node 内置模块），走 `git cat-file blob` 逐字节重建、含写后逐文件字节校验；`ima_credentials.json` 为部署态专有物（凭据明文，§3.3）显式保留不覆盖；支持 `--repo/--skill-path/--ref/--to/--dry-run`。SKILL.md「技能脚本清单」补对应条目。部署态实测 7/7 与 main blob 逐字节一致。
- **dir/Workbuddy专属：两技能测试资产迁移与补齐（PR #194，`22bf1cb`）**：把任务卡 A 执行期散落在工区的一次性诊断脚本按 §8.3⑤「可复用测试脚本允许入库」甄别后，改造并剪切/移动入仓库，形成 **7 套 / 217 断言** 的测试资产，覆盖冒烟·回归·真实态三类。
  - **搬入**：`test_kb_consistency.js`（ima 库五维一致性审计：重复条目/front-matter 污染/服务端截断/非笔记媒体类型/幽灵记录/孤儿条目）、`test_fetch_failure_taxonomy.js`（抓取失败五类归因分类器 + `url_resolved` 交叉表）、`test_state.js`（state.js 全子命令 + 强约束 + `dedupKey` 截断语义，**该脚本此前零测试**）、`test_pipeline_contract.js`（响应解析层/过滤分层/闸门判据/元数据头形态/CLI 契约）、`test_cli_contract.js`（检索技能**命令行契约层**，此前仅测内部函数）。
  - **不搬**：`_migrate.js`/`_process.js`/`_resolve.js`（已分别下沉为 `state.js migrate`/`pipeline.js`/`resolve_midlink.js`，重复）；`_write_memory.js`/`_search_a.sh`/`*.log`/`*_summary.json`（§8.3④⑤ 过程与衍生文件）。
  - **改造要点**：去本机绝对路径（改 `__dirname` 相对定位 + 环境变量覆盖）、样本固化为技能内 `tests/fixtures/`（大体积样本用运行时确定性补白组合，不留大 blob）、真实态用例默认跳过须 `--allow-real` 门控（§9.3）、临时文件自清理（§9.5）、PASS/FAIL 计数 + 非零退出码。
  - **顺带修掉两个自身缺陷**：① `pipeline.js` 的 `--dry-run` 守卫位于 `mark-filtered`/`mark-ingested` 之后 →「预演」会污染进度文件，已前移并加断言；② 响应解析层不可单测 → 抽出纯函数 `parseImaResponse()` 并导出（解析缺失曾致去重失效、重复入库不可逆）。
  - **验证**：离线 217 断言全通过；经唯一入口 `run_all.py --scope dir/Workbuddy专属 --project-tests` 调度 **PASS=7 FAIL=0 SKIP=0**；部署态 7 套回归全通过，§7.3 三项判据 14/14 与 12/12 全过。

### Fixed
- **dir/Workbuddy专属：wechat-article-to-ima / wechat-article-search 下沉 11 项采集链路缺陷修复（PR #190，`ef32020`）**：来源为 2026-11-05 任务卡 A（总包/EPC）全链路执行 + 三技能联合复测坐实，**11 项可下沉项全部落地**。
  - **S1 中转链接未解析致 91% 抓取失败**：搜狗 `url_resolved=false` 条目的 `&` 被写作 HTML 实体 `&amp;`，URL 畸形 → 直连被重定向到 `weixin.sogou.com/antispider/`，实测 23 篇抓取失败中 21 篇因此失败。修复：① `search_wechat.js` 在 href 提取与 `getRealUrl` 内解码 URL 实体（实测含未解码实体 4/4 → 0/4）；② 新增 `scripts/resolve_midlink.js`（降级链零级，走 Chrome DevTools HTTP 端点 `/json/new`+`/json/list`+`/json/close`，**不依赖 MCP、不依赖 WebSocket**，实测 18/24 条中转链接解析为真实直链）。
  - **S2 笔记去重用整标题精确比对，但服务端截断标题至 30 字符**：实测 28 条中 11 条被截断 → 续跑必然重复入库，而**开放接口无 delete/remove 端点、重复不可逆**。修复：去重键改「归一化标题前 30 字符」，且**先剥末尾 `...` 再切片**（标题恰为 30 字时截断标记落在切片内仍会失配——实测命中 20→22、缺失 6→4）；实测 KB 17 条原始 → 14 唯一。
  - **S3 过滤规则为无边界子串匹配，误杀 93%**：实测 29 篇被过滤中 27 篇误杀（「大力推广」「评标办法和标准」「招标人与中标人的责任」等政策套话/法规原文），且「动工」⊂「推动」、「开工」⊂「召开」。修复：词族分层（强特征/弱特征 + 上下文模式 + 词边界守卫），正文层仅强特征且须同族命中 ≥2；回归断言 29 条历史误杀样本全部不再拦截 + 3 条真命中仍拦截 + 11 条子串边界用例（43/43 通过）。
  - **S5 `state.js` 缺三个子命令致 F9 与 SKILL.md 自相矛盾**：`report` 的「被过滤」列因无写入入口恒为 0；步骤 12 的卡级字段无法经唯一入口写入；旧 `failed` 记录永久阻断重跑。修复：新增 `mark-filtered` / `update-card` / `reset-card`。
  - **S6 `_progress.json` 历史 schema 与 `state.js` 不兼容**（旧 `status/ingested/gatePassed` vs 新 `fetchStatus/filterResult/gateResult/ingestStatus`，`validate` 直接判非法）。修复：新增 `migrate` 幂等迁移，卡级字段零改动；SKILL.md 补 articles 条目完整 schema。
  - **S7 `mark-ingested` 默认不联机复核**，历史进度出现「声称已入库而 KB 全库查无此文」的幽灵记录。修复：默认复核 `media_type===11`，`--no-verify` 显式关闭。
  - **S4 抓取降级链三级降级全无代码实现**：新增 `scripts/pipeline.js` 固化「抓取→过滤→闸门→入库→状态回写」全流水线（ima 调用经 `ima_api.cjs` 模块导出，规避长正文 CLI 参数长度上限）。
  - **S8 元数据头用 YAML front-matter 致标题污染**：服务端把正文首个元数据行当标题，实测历史条目 5/11 出现 `title: "…`。修复：元数据头锁定内联形态、禁 front-matter、`title` 显式传参；并记入「`import_doc` 不接受 `folder_id`（code=310001）」陷阱。
  - **S9 调试端口「配置有、实际没在跑」且运行中消失**：前置检查改为实测连通 + 自愈拉起（`resolve_midlink.js --check`）。
  - **S10 F4 熔断语义过宽致丢弃已取回数据**：拆为 F4a（停检索、保留已取回数据并继续处理）/ F4b（零有效结果才整体终止）——实测原语义会使产出归零，按 F4a 后同批数据产出 14 篇。
  - **S11 `cardId` / `card` 字段名不统一**：读取兼容、写入归一。
  - **S12 版本戳同步**：to-ima 1.2.3 → 1.3.0、search 0.1.5 → 0.1.6。
  - 另：`恢复指南-ima-skills上游更新重放修复.md` 新增 P-ima-NOTE-FOLDER（import_doc 契约项）+ D13 文档修复项 + §0.4 覆盖检测 grep；部署态 `ima-skills` 的 `notes/SKILL.md` 与 `knowledge-base/SKILL.md` 同步沉淀该组契约事实。
  - **验证**：过滤规则回归 43/43；search 自带测试 47 → 54 全通过；state.js 全子命令实测（migrate 幂等且卡级字段零丢失、mark-filtered 使 report 被过滤列可产出、mark-ingested 默认复核缺参即拒、filtered→ingested 被强约束拦截、reset-card 生效）；pipeline 实测（KB 去重键 17→14、去重命中零新增条目、真实入库 3 篇并复验 `media_type===11`、闸门未过件正确隔离）；仓库 smoke tier0/1 31 OK/0 FATAL/0 WARN。部署态 §7.3 三项判据全过（7/7 与 11/11）。
  - **未修项（量化披露）**：ima 开放接口无 delete 端点 → Card A 历史 3 条重复副本不可逆；Card C 历史 5 条 front-matter 污染标题无删除/改名端点，不可自动修复。

### Changed
- **meta（`scripts/smoke/test_manifest.py` 扫描口径）**：`scan_unregistered()` 原只遍历仓库根下一层目录，导致**嵌套技能目录**（合集目录内的子技能，如 `Workbuddy专属/<子技能>/tests/`）的测试目录完全不被扫描 —— 「新增测试未登记」无法被发现（§9.4 扫描优先 / §9.7 清单与 CI 协同）。现改为按「含 `SKILL.md` 的目录即技能根」逐层发现，覆盖嵌套技能；已做负向验证：临时移除某条登记后扫描即报出该未登记目录。
- **dir/Workbuddy专属：wechat-article-search F1 端口自动探测兜底 + F2 残缺/空 Cookie 文案澄清（PR #186，`af1cfc3`）**：F1 消除「默认 9223」误导——`get_sogou_cookie.js` 改候选端口探测数组（9222~9240，按 UA 过滤跳过 WorkBuddy/Electron 自身）+ 读 `SOGOU_CDP_PORT`，未命中再报全候选不可达；错误提示改为「本机实测常为 9222 而非默认 9223」。F2 冷 profile 无 Cookie 退出码 2 文案点明「当前调试浏览器 profile 尚未访问过 weixin.sogou.com」。SKILL.md 去 9223 硬编码、补退出码 3 语义与回退段 `SOGOU_CDP_PORT` 说明。CI smoke/scope-map pass；部署态经 `scripts/deploy.js` 从 main blob 逐字节同步一致。
- **dir/Workbuddy专属：wechat-article-to-ima 问题3上升前置契约 + F4 即停试/会话级熔断 + F5 两段式 + F8 笔记去重 + F9 state.js + F12/F13/F14 文档修正（PR #187，`f052de7`）**：① 问题3上升前置契约（chrome-devtools 调试浏览器就绪 + `SOGOU_CDP_PORT` 契约，与 wechat-article-search 呼应）；② F4 退出码 1+ANTI_SPIDER 仅记 1 次尝试不累加 attempts + 会话级反爬熔断（连续 ≥2 关键词命中即整体终止）；③ F5 提取与检索两段式范式（严禁 `&&` 串联）；④ F8 笔记类（media_type=11）去重改 `get_knowledge_list` 按 title 比对；⑤ F9 新增零依赖 `scripts/state.js` 作 `_progress.json` 唯一读写入口（强约束：failed 严禁标 ingested、mark-ingested 须复核 media_type===11）；⑥ F12 口径调和、F13 软告警（句号数不足但满足辅助判据不自动拒）、F14 凭据优先级（环境变量→`~/.config/ima/`→技能目录兜底）、F10 陷阱段改写（ima_api.cjs 现已校验 HTTP 状态码）。CI smoke pass；部署态由 main blob 逐字节重建（SKILL.md + scripts/state.js），保留 `ima_credentials.json`。
- **dir/Workbuddy专属：恢复指南追加 ima-skills F6 参数契约 + F10 HTTP 状态码重放项（PR #188，`878fb3c`）**：① F6（`ima_api.cjs` 位置参数无 `--help`/无格式校验）→ 补 `--help`/`-h` 用法输出（exit 0）+ `apiPath` 须 `openapi/<module>/v1/<action>` 前缀校验（exit 1 + code -100）；② F10 `postJson` 校验 `res.ok`，非 2xx 抛错（含 `httpStatus`/`body`，`main` catch 透出到 stderr JSON）；§0.4 覆盖检测桩补两项 grep、附录 A 回归补 IA-01b；同步 `wechat-article-to-ima/SKILL.md` 空响应陷阱段改写。部署态 `ima_api.cjs` 已本地 node 功能测试 4/4 通过。

---

## [2026-11-04]

### Fixed
- **dir/chrome-devtools：修复「连不上 9223（ECONNREFUSED）」与「全新 --user-data-dir 丢登录态」两坐实问题（PR #176，`bb14d36`/`e50d7bb`）**：① 端口硬编码→自动探测（扫 9222~9240，跳过 WorkBuddy/Electron 自身 UA，兼容 Chrome/360Chromex/Edge/Brave）；② 新增 `prepareTempProfile` 把真实 User Data 全量拷贝到临时副本启动（继承登录态、隔离不污染真实 profile、避单实例锁；遇独占锁文件跳过继续，改手动递归拷贝替代 `fs.cpSync` 防 EBUSY）。登录态边界诚实标注（运行中浏览器独占 Cookies → 临时 profile 仅部分继承，推荐复用已开放端口）。CI smoke/scope-map/smoke-scoped 全 pass；单测 14→25；本地门禁 12 OK/0 FATAL/0 WARN。
- **dir/github-personal-manager：修复 `sop_worktree_cleanup.sh` squash 合并陷阱——squash 合并且内容已在主线时原仅依赖祖先判据恒假、误拒回收（PR #179，`63a15a1`）**：新增 squash 双代理（① `gh pr list --head <b> --state merged` 存在已合并 PR；② `git log --format=%T HEAD | grep -qx` tip 树在主线历史），任一命中即走 `git branch -D`；删后校验改判「TIP 树仍在主线历史」；安全闸门全保留。squash 真实场景实跑坐实（PR #178/#179 回收分支，零提交丢失）。
  - **【后续更正·必读】** PR #179「proxy2 兜底路径已验证可用」在脚本自身 `set -uo pipefail` 下不成立：`git log | grep -qx` 触发 SIGPIPE 假阴性、代理2 实为废码；PR #180 回收即命中假告警，逐字节核验内容零丢失（属误报非事故）。修复见下条（PR #181）。
- **dir/github-personal-manager：修复树判据 SIGPIPE 假阴性（PR #181，`935515a`）**：`git log | grep -qx` 命中即退 → git log 收 SIGPIPE(141) → 删后校验随机误报 exit 1；抽出 `tree_in_main_history()` 改用 `grep -Fx`+stdout 重定向（读尽输入无 SIGPIPE）。实测 Windows Git Bash 管道缓冲 4096B（Linux CI 64KB 不复现）→ 旧判据 10 次 2 次误报、新判据 10/10 确定；新增 2 回归用例（共 17）；本地冒烟 PASS=109/SKIP=2/FAIL=0，CI 三项全 pass；部署态重建 58/58 一致、实跑回收本 PR squash 分支无假告警。

### Changed
- **meta（AGENTS.md §4.2 / CHANGELOG.md）：清理 4 本地 + 6 远端冗余分支（对应已合并 PR #170–#177，#176/#177 为 squash 合并），提交零丢失**；§4.2 增补「全链路授权例外条款」——单条指令显式授予本地+远端清理全链路授权时经一次 `--confirm` 完成，未合并内容校验/开放 PR 告警/受保护分支红线不受影响。
- **meta（AGENTS.md §7.3 / §7.2 / 根 `.gitattributes` / `test_manifest.py`，早前条目，已于本文件最新条目反转）**：副本判等口径由「去 CR 后一致」升级为「字节严格一致」并全量重建部署态 LF；① §7.3 改判据为逐字节==main blob 且两侧 CR=0（旧 CRLF 豁免口径废止）；② §7.2 补登记此前未登记的 11 个 Skill、聚合 md5 统一口径、更正「部署副本共两份」为「NTFS Junction 物理一份」；③ 根 `.gitattributes` 新增 `* text=auto eol=lf`；④ `test_manifest.py` 的 `CLEANUP_DIRS` 补收录 `github-personal-manager/regression/tmp`；⑤ 修正 markdown 表格管道转义；⑥ `.githooks/pre-commit` 两处 meta 白名单补 `.gitattributes`。（**本轮末已反转回 CRLF 豁免 + 强制 LF，见下方最新条目**）
- **meta（AGENTS.md §7.3 反转 + §7.2 精简 + 纪律瘦身，本轮）**：副本判等口径**由「字节严格一致」回退为「单纯 CRLF 差异一律豁免」**（去 CR 后一致即视为一致），并新增强制 LF 两项：① 仓库内文件一律 LF（根 `.gitattributes` `* text=auto eol=lf`）；② 部署文件一律 LF（以本仓库文件为基部署到仓库外时，一律由 main git blob 逐字节重建、不经工作树；重建后须 `逐字节==blob(去CR)` + `hash-object --no-filters==blob sha` + `CR=0` 三项全过）。§7.2 映射表保留紧凑实测、删除叙述；`grep -c $'\r'` 失守、唯一可信判据改为 Python 逐字节 `count`。AGENTS.md 同步瘦身（删冗余、与功能/角色无关信息不内联复述）。
- **meta（scripts/smoke/test_manifest.py / AGENTS.md §7.2）**：`CLEANUP_DIRS` 已收录 `github-personal-manager/regression/tmp`（PR #183），与 §7.2 记载一致；§7.2 该条目陈旧「须手动清理」注记已更正为「已收录、无需手动清理」。
- **meta（CHANGELOG.md / README.md 瘦身，本轮）**：CHANGELOG 全量统一压缩（保留「改了什么 / PR 号 / 关键验证结论」，删重复实测证据与步骤流水）；README 删除与 AGENTS.md §2 重复元信息、压缩与 SKILL.md 重复备注、修正过时路径（`D:\Documents\AI_Work_Temp`→`D:\Documents\AI_MCP-Skill-CLI`）。

---

## [2026-11-02]

### Added
- **dir/Workbuddy专属：新增 wechat-article-search 开发态副本（PR #156，`2c7b08c`/`5a0fc08`）**：纳入「微信公众号文章搜索」技能为主副本，部署态 `wechat-article-search/`；刻意排除 `tests/audit/`、`_skillhub_meta.json`（字节差恰等于二者）。判等（§7.3 旧口径）字节完全一致；CI 全量门禁 77 OK/0 FATAL/3 WARN（环境项）。
- **dir/Workbuddy专属：新增 wechat-article-to-ima 开发态副本并实施方案乙 v1.2.0（PR #162，`c06e532`/`e73192e`）**：七项（优先 `-c` Cookie 接口 / 退出码判据表 / 零结果细化 / url_resolved 降级链 / attempts 上限 / 前置依赖校验 / 双态映射修正）；CI smoke/scope-map pass。
- **dir/Workbuddy专属：新增 ima-skills 上游更新重放修复指南（PR #170，`c92c2e3`/`9e7cf95`）**：上游分发源为 SkillHub 企业源 `@tencent-adm/ima-skills`（无公开 GitHub，外部 PR 不可行）；新增《恢复指南-ima-skills上游更新重放修复.md》（317 行，九项代码 + 十项文档修复重放清单）；隐私闸门 PASS、凭证零入库。

### Fixed
- **dir/Workbuddy专属：wechat-article-search 首轮静态审计与缺陷修复（PR #158/#159/#160，`e2a1efc`/`69f4dd2`/`8809220`）**：code-review-combo 三路交叉审计得 40 发现，坐实 8 缺陷 + 2 误报；三轮迭代均由部署态复测驱动（#158→#159→#160 逐轮抓出新缺陷）。修复含 `isAntiSpider` 合法空结果豁免、北京时间口径、`parseRelativeTime` 支持「刚刚」、严格参数校验、WebSocket 帧长 RFC 6455 修正、`get_sogou_cookie.js` 单一出口、删死代码、新增 `scripts/deploy.js` 等。新增 17 回归用例，`node tests/run_tests.js` PASS=47；CI 全量 pass。
- **dir/deep-discuss：修正增强模块相对路径 CWD 漂移误判（PR #154，`783b1ea`/`840fa55`）**：部署态以相对路径搜 `references/enhancements/*.md` 因 CWD 漂移 0 命中、错误降级；新增 `scripts/discover_resources.py` 以 `__file__` 锚定技能根，SKILL.md/version-lock.md/README 同步；部署态逐字节同步 4 文件一致。

### Changed
- **dir/Workbuddy专属：更新 ima-skills 恢复指南（H1/H2/D11/D12 加固批次，PR #172，`bdaaf6b`/`6392c87`）**：§2 代码重放 9→11 项、§3 文档 10→12 项、§0.3/§0.4 检测判据同步、§4.3 加固防线验证；指南 317→411 行自包含。
- **dir/Workbuddy专属：wechat-article-to-ima 双态 QA 首轮修复（v1.2.0→v1.2.1，PR #166，`4fcacd7`/`69bc6c2`）**：收尾清扫数据丢失（改保留未成功 `.md` 至 `failed_quarantine/`）、`search_script_dir` 默认路径、ima-mcp 连通性告警、进度模板/Cookie 安全等；基线 CRLF/LF 差异归误报。
- **dir/Workbuddy专属：wechat-article-to-ima 凭据固化与 knowledge_base_id 更新（v1.2.1→v1.2.2，PR #168，`408b491`/`ee97e40`）**：凭据三层固化（环境变量 + 双副本 `ima_credentials.json` + `~/.config/ima/` 兜底，明文零入库）；SKILL.md 第 7 项凭据探测；knowledge_base_id 实测更新 `ima_kb_QFSIbCma`；部署态由 main blob 逐字节重建一致。
- **dir/Workbuddy专属：E2E 真实入库测试问题下沉修复（wechat-article-to-ima v1.2.2→v1.2.3；wechat-article-search v0.1.4→v0.1.5，PR #174，`b7be914`/`e134405`/`441e336`）**：打通 E2E 全链路（Cookie 突破反爬→检索 27→抓取 1→入库 note_id→复验命中子目录）；逐项归因下沉：Cookie 齐全性校验（`SNUID`/`SUID`）、`-c` 残缺告警、中转链接先解析、入库流程固化 2026-11-02 实测路径、第四步入库复验、`ima_api.cjs` 空响应陷阱警示。部署闭环一致；CI pass。
- **meta / dir/Workbuddy专属：修正 wechat-article-to-ima 副本映射并退役根级旧文件，闭环 PR #164（`4b2b64b`）**：`git rm` 根级单文件 `Skill-微信公众号文章抓取入iam库.md`（原拟 PR #163 因 tier5 死锁未合并，收拢本 PR 一并闭环）；§7.2 补登记映射行；放宽 pre-commit 主工作树放行清单新增 `Skill-*.md` 破除死锁；同步 README/AGENTS.md 计数。
- **meta（AGENTS.md §7.2）：复采 wechat-article-to-ima 双态实测值，闭环同步收尾（PR #165）**：部署态由 main blob 逐字节同步、0 CR、一致；§7.2 该映射行「预测」更「实测」。
- **meta（AGENTS.md §7.2）：更新 wechat-article-search 副本映射表实测值与部署方式**：首轮审计修复后复采 11 文件/102928 B、判定实质一致；补记部署方式（统一由 `scripts/deploy.js` 从 main blob 同步，不经工作树）。
- **meta（AGENTS.md §5.5）：补 dir/deep-discuss PR #154 的成对 docs(meta) 提交**：依 §5.5 目录型 commit 与 docs(meta) commit 成对模式，独立于功能 PR 走 meta 分支。

---

## [2026-10-26]

### Changed
- **dir/Workbuddy专属：memory-consolidate v2.4.0→v2.5.0「开发态→部署态」标准闭环审计与重构（PR #148，`15ff006`）**：8 步闭环审计识别 32 条 canonical findings，归因 A 类 32 / B 类 0 / C 类 0（B=0 因部署态与 blob 字节完全一致，C=0 因全实读坐实）；结构恢复 4.12 规范、条款恢复、合规修正（禁用词指针引用手册 §10.9 消除双源漂移、嵌套列表表格化、统一 LF/UTF-8 无 BOM）；正文 234→364 行。验证：skill-forge 11 维自检 60/60、矩阵 74/74、跨引擎 10/10、反向测试 GATE_VERIFIED、仓库 smoke 78 OK/0 FATAL/2 WARN、CI pass；部署态同步双副本一致。

### Fixed
- **门禁判据自身缺陷 7 处（审计中发现并当场修正）**：`mc_skill_check` 标题统计未剥离代码围栏 / 有序序号遇非有序项重置 / 禁用词清单未与 `FORMAT_BANNED_WORDS` 对齐；`mc_matrix` 3.10 把 `--no-interactive` 当子命令 / 4.C1 绝对路径「≤3」魔数 / 4.X1 全文黑名单误伤合法用法 / 4.X2·4.B2 `or` 双分支单点失效；全部以反向测试验证「修正后判据仍具检出力」。

### Changed（v2.4.0，前序条目）
- **dir/Workbuddy专属：memory-consolidate 按 skill-forge 11 维度规范全量重构（v2.3.0→v2.4.0，PR #145，`81656d5`）**：替换自创章节体系为标准模块；description 补五要素；正文 379→234 行；要求 1 写后维护手册条款、要求 2 统一简体+LF、要求 3 清理冗余（内联复述改指针）；验证 11 维 60/59/1 WARN、反向测试全翻、CI pass；部署态逐字节同步一致。
- **meta（AGENTS.md §7.2）：更正 memory-consolidate 副本映射实测值**：原「v2.4.0 51036 B / md5 `b5f62e02…`」有误——实为 CRLF 形态指纹，LF blob 为 50657 B / `3ec5f70a…`；实测新值 28400 B / `0c348c34…` 并保留历史更正值。

### Fixed
- **行尾判据失效（自检中发现并纠正）**：一度以 `grep -c $'\r'` 判行尾得出「无 CR」假阳性（Git Bash 参数被吞），改 Python 逐字节统计发现工作树为 CRLF；据此统一 LF 并写入门禁维度 0「编码与行尾」+ 反向测试。

---

## [2026-10-23]

### Changed
- **dir/code-review-combo：同步 `open-code-review-delegate` 至上游 `alibaba/open-code-review` v1.13.3 纯镜像（PR #139，`373b710`）**：上游 Step 3 取 diff 硬化为 `git --no-pager diff --no-ext-diff --no-textconv --no-color`、新增读上下文指引、大 diff 落盘机制；JSON Schema/命令参数未变；本地增强（HTML 镜像声明 / `disable-model-invocation: true` / version 注释 CLI 实测值）保全，与上游逐字一致仅 2 处偏离；换行符保持 CRLF 与 combo 内一致；回归 `guard.sh`/`test_merge_reports.sh`/`verify_combo.sh` 全 pass、部署态双副本 md5 一致。

### Fixed
- **meta（AGENTS.md + scripts/smoke）：修 scope 清单计数漂移与 tier6 版本锁假阳性**：① §2.2 标题「8 个」与表格 9 行自相矛盾（提交 `1642e93` 误改），改用 `sync-scope-manifest.py --update` 机器重写（不手改）；② tier6 以 `version-lock.md` 显式声明为唯一依据豁免 `references/enhancements/` 动态探测模块的首行标记要求（不硬塞伪版本锁）；③ 补两处门禁缺口——tier5 新增检查项 E「§2.1/§2.2 标题计数↔实际条目数」（漂移→FATAL，始终执行）、`sync-scope-manifest.py --check` 接入 tier5；④ 反向测试三项均如期 FATAL/恢复。本地全量 78 OK/0 FATAL/2 WARN。

---

## [2026-10-13]

### Added
- **dir/code-review-combo：guard.sh 新增 (e) Schema 双向一致性守卫**：实跑 `merge_reports` 产出键 ↔ SKILL.md Schema 块声明键双向相等（实现有文档无=漏写、文档有实现无=声称不存在），校验四字段枚举一致；比对逻辑独立 `tests/schema_parity.js`；缺依赖判 SKIP。
- **dir/github-personal-manager：新增 `references/push-diagnosis-and-cli-pitfalls.md`（167 行）**：推送通道分层判诊、Bash 管道退出码陷阱与假绿家族、gh 词法与同名镜像还原、无 `.git` 副本 hash-object 版本锁定、跨 shell 正斜杠纪律。

### Changed
- **dir/github-personal-manager：SKILL.md 沉淀 13 条 git/GitHub 纪律（+55 行）**：工作流八新增合并后清理三步序列 / 脚本拒清手工回收 / 终态七项复核；工作流五/九补多项；去重 3 条已覆盖不重复写入。
- **dir/code-review-combo：修正 3 处文档-实现不一致**：① SKILL.md 声称存在的扁平别名字段实从未有（改显式告知读 `severity_dist`，不改 `merge_reports`）；② `select-provider list` 写盘副作用未披露（补警示）；③ README §7.1 目录树漏列 4 文件（补 + 修正 `test_merge_reports.sh` 标注「11/11」失真实 16/16）。

---

## [2026-09-30]

### Fixed
- **meta/Memory-Data：记忆体系维护工具链 v5.3.2 修复（code-review-combo 三路审计收敛）**：F-1 `remove` 非交互 EOFError 守卫（`try/except` 捕获视为取消）；F-2 `index --force` 死参数修复（真正透传 + 绕过三处守卫）；子文件头索引幂等缺陷修复（`orig_content` 作基准，普通 `index` 对已收敛体系为空操作）；`test_memory_system.py` 新增 `index --force` 用例（覆盖矩阵 28→29，全 PASS）；`test_manifest.py` 的 `--list-tests` 列宽粘连修复（按最长 scope 动态）。

### Added
- **meta/AGENTS.md + scripts/smoke：建立测试资产「唯一测试源」纪律与调度**：新增 `scripts/smoke/test_manifest.py`（全仓测试资产唯一清单，四能力 `list_tests`/`run_project_tests`/`cleanup`/`scan_unregistered`）；扩展 `run_all.py`（`--list-tests`/`--project-tests [--allow-real]`/`--cleanup`，仅加性 flag）；AGENTS.md 新增第 9 章「测试资产纪律」（唯一测试源 / 四类入口 / 扫描复用优先 / 收尾打扫 / 资产管理）；决策：项目级测试不接入远端 required CI。

### Changed
- **meta/AGENTS.md 第 9 章体系化补强**：初版 §9.1–§9.6 补强为 §9.1–§9.7（层级关系 / 统一入口调度 / §9.6 分步流程 / §9.7 清单与 CI 协同）。
- **file/task-methodology-consolidation：升级至 v3.2.1**：撤回 `Workbuddy专属/Skill-task-methodology-consolidation.md` 未跟踪副本，统一以根级单文件为唯一开发态；版本 3.1.0→3.2.1（脱敏闸门/双前缀/落盘位置细化，对外契约不变）。

---

## [2026-10-01]

### Changed
- **file/task-methodology-consolidation：升级至 v3.4.0（deep-discuss 七阶段调研后 B+ 方案，`3.2.1→3.4.0`）**：第七节「经验提炼三原则」升级「三问闸门」（价值/可移植/查重）；第十节自检清单同步；description 补触发词；对外契约不变。

### Added
- **file/task-methodology-consolidation：第十七节「产物级查重与 See Also」**（三处置：并入/补指针/新建）、**第十八节「交付前部署态核验」**（开发态与部署态 md5+cmp 一致，字节不同根因通常为部署态旧副本）、**第八节「可复用产物六项强制校验」**；部署态路径事实更正（实测 `%USERPROFILE%=C:\Users\Administrator`，md5 `c1fb5928…`/26255 B 一致）。

### Fixed
- **dir/code-review-combo：开发态→部署态双态审查与 BUG 修复闭环（PR #115，6 缺陷 + 1 加固）**：F-1 `select-provider` 选路「文件存在」→「目录存在」+ 写前 `mkdirSync`，修复部署态 100% 崩溃；F-2 `verify_combo.sh` 硬假设「上两级=仓库根」→ 逐级探测 `.git` + `OCR_REPO_DIR`；F-3 `guard.sh` `py_compile` 残留 `__pycache__` → 即时清理；F-4 `test_merge_reports.sh` 误用 `select-provider` 当 node 探针（假绿）→ 改 `command -v node`；F-5 `merge_reports` 有效报告 0 份仍正常退出（假绿）→ `usableReports===0` 时 exit 1；F-6 `verify_combo.sh` comments 为 0 仍 PASS（假绿）→ 单独 WARN。部署态 5 修复文件逐字节 `cmp` 一致；无 P0/P1/P2 未关项。

### Added
- **meta/AGENTS.md 第 7 章新增 §7.2「开发态↔部署态映射表」（唯一映射登记处）**：一次坐实 7 组双态映射，每条附实测字节/行数/去 CR 后 md5 与判定；规定落地部署前须先补登记防三种漂移；§7.5 明确本表为人工维护段。

### Fixed
- **meta/AGENTS.md §7.3 新增「副本判等口径」硬规则（本轮主要纠错）**：原仅「md5 一致即一致」未定义 CRLF/LF，易误判版本分叉；实测 3 组副本字节差恰等于行数（每行多一 CR），去 CR 后 md5 相同、diff 0 行 ⇒ 实质一致；判等口径补正为「`tr -d '\r'` 后 md5 相同 且 diff 0 行」，CRLF/LF 差异不计实质差异。（**注：此口径已于 2026-11-04 先升级为字节严格一致、后再回退为 CRLF 豁免，见本文件最新条目**）
- **meta/AGENTS.md §7.4 记录 `self-improvement` 同名占用（用户 2026-10-01 裁决：保留部署态增强版 `self-improvement-system__skillhub`，移除未部署冗余仓库副本 `dir/self-improvement`）**：删除不影响运行时；§7.4 改写为「已裁决并执行」+ 门禁联动硬约束（目录型删除与摘登记拆两条 PR）。
- **meta/AGENTS.md §7 章标题修正**：由「以 chrome-devtools 为唯一定义对象」改为「chrome-devtools 为典型定义对象，映射见 §7.2」。
- **fix(.githooks/pre-commit)：§2.3 meta 特例 case glob `*/\*` 把星号转义为字面量（永不命中正常路径）→ 修正为 `*/*`，破除与 smoke Tier5 双向 dir 校验的死锁；未用 `--no-verify`**。

### Removed
- **dir/self-improvement（PR 删除）：移除从未部署的目录型 Skill 副本**（5 文件 -353 行），删除前仓外备份 `.workbuddy/backup-self-improvement-20261001175854/`，md5 对齐可取回。

---

## [2026-09-24]

### Changed
- **meta/Memory-Data：维护工具链 v5.2.1→v5.2.2→v5.2.3 双背靠背审计质证修复（豆包 + DeepSeek）**：成立项改代码、不成立项实测否决。要点——v5.2.3 原子写（落 `.tmp`+`os.replace`，中途崩溃原文件不动）、verify 第5项非 git 环境判 SKIP、`check/validate --auto-fix` 停用（禁盲修）、§10.10 引用方向改 Agent 判读、单一事源抽出 `MANUAL/MAIN/ALLOWED` 常量、循环检测收敛迭代式、YAML 行内 `#` 按规范剥离、`selftest` 27 项核心回归；手册同步至 v5.2.3。v5.2.2 修 P0-1 `index --file X` 整区重写破坏（改只刷新该文件头索引）、P0-2 `check --fix` 整行删除（停用自动修复）、P0-3 同文件锚点正则缺上下文约束、YAML 对称反转义、`route` scope 逐条切分、`add` 以磁盘子文件为准；手册同步 v5.2.2。v5.2.1 修 P0 `_collect_headings_for_anchor` 按组收集致 rewrite 错配（改单遍顺序+跳围栏+告警），新增 `route`/`next-num`/`verify` 子命令、`check` 维度13/14，手册同步 v5.2.1。§8.5 新增「删除测试 fixture 的配套改造」。

---

## [2026-09-18]

### Changed
- **dir/web-search：升级 anysearch 上游 vendored 副本至 v3.1.1（上游 commit 9b91ee21，PR #81，`ef2a19aa`）**：同步上游删除/新增文件，纯副本一致性维持。

### Fixed
- **dir/web-search：F1 孤儿文件剪枝**（`sync_anysearch.py` 新增 `_compute_orphans`/`--prune`，清理 ALLOWLIST 外孤儿，report-only 默认向后兼容）+ 回归测试；**F2 `check_anysearch` 标注遗留单文件视角**（与 `check_anysearch_subtree` 结论可能不一致，统一以 subtree 为准，不移除功能/不改契约）。

---

## [2026-09-17]

### Added
- **meta：新增 AGENTS.md 第 8 章「开发态目录型 Skill 最小化纪律」**：约束全部目录型 Skill 保持最小/可移植/通用，五类文件（可下载/可派生/编译>100MB/过程垃圾/测试衍生）禁纳入版本控制；`.gitignore` 补 `build/`、`dist/`。

### Changed
- **meta/AGENTS.md §7.1：最小化原则改为引用第 8 章**（单一事实源）。

### Removed
- **meta：删除 `Workbuddy专属/workbuddy-workspace-migration/scripts/__pycache__/purge.cpython-314.pyc`**（编译派生产物，违反第 8 章）。

### Changed
- **meta/AGENTS.md：背靠背审计报告（Deepseek H1–H12、豆包 P01–P18）质证整改，23 处修订**：根级 Skill 数量误报 9→8、消除主副本 vs worktree 冲突、收紧 pre-commit 放行清单（移除「隐藏文件」泛化、密钥拒绝生效）、根级文件归入 meta、统一 scope 标识、CI 触发改矩阵+required 集合、区分授权与 `--confirm` 闸门、厘清单一事实源层级、修正悬空引用 §5.5→§2.4/§3.2、§8.5 `.gitignore` 走 meta、细化 §8.3/§8.1/§0.3 等。

### Fixed
- **pre-commit 安全缺口修复（真实风险）**：主工作树放行清单含 `\.*`（隐藏文件通配）且排在密钥拒绝行前，致 `.env` 等密钥被隐性放行；移除 `\.*` 并补全 `@*.md`/`mimo_mcp.py`，与 §2.3/§3.2 meta 清单一致，密钥拒绝真正生效。

---

## [2026-09-15]

### Changed
- **meta/`dir/Workbuddy专属`/`dir/github-personal-manager：放宽目录名 ASCII-only 阻断至简体中文白名单**（`[\u4e00-\u9fa5A-Za-z0-9 _-]`，向后兼容；`Workbuddy专属` 纳入 `MANUAL_KEEP_DIRS` 豁免，§2.1 登记保留）。

### Fixed
- **pre-commit 分支正则 `\u4e00-\u9fa5` 转义失效**（`LANG=C.UTF-8` 下 `grep -Eq` 不识别，中文分支名被误判非 worktree 纪律分支）；改字面量 `一-龥`（与 `sop_scope_check.sh` 一致），实测 `MATCH_OK`。

---

## [2026-09-03]

### Added
- **open-medical-skills/：新增目录型 Skill（中文医学分析编排，父编排+子 vendored 副本，离线确定性部署）；AGENTS.md §2.1 登记（目录型 12→13）**。

---

## [2026-08-28]

- fix(dir/self-improvement): 完善 self-improvement SKILL.md 格式规范
- docs(Memory-Data): 更新 WorkBuddy 记忆文件说明
- feat(dir/self-improvement-system__skillhub): 新增 self-improvement 目录型 Skill
- feat(file/external-tool-onboarding): 新增外部工具引入评估根级 Skill
- refactor: 记忆体系重构，拆分 MEMORY.md 为多个子文件
- chore: 清理重复 Skill 文件

---

## [2026-08-21]

### Fixed
- **CI/ruleset 矛盾修复**：main 规则集 required_status_checks 要求 `smoke`+`smoke-scoped`，但 smoke.yml 对非 meta 跳过 `smoke`、对 meta 跳过 `smoke-scoped`，致任何 PR 都有一条 skipping 无法合并；修复：`smoke` 恒运行基础门禁、`smoke-scoped` 不列入规则集、required 仅留 `smoke`。

### Changed
- **main 分支保护机制切换（ruleset→classic）**：实证 ruleset `required_status_checks` 存在平台缺陷（#30-#34 多轮无效），切换 classic branch protection（required `smoke`、strict=false、enforce_admins=true），普通合并恢复正常无需 `--admin`。

### Added
- **github-personal-manager：新增 `workflows/wf_branch_clean.sh`**（一键回收已合入 main 本地分支）+ 补齐 `workflows/README.md` 断链。

---

## [2026-08-20]

### Docs
- **Memory-Data/**：`Deepseek++系统提示词-2.md` 重命名为 `Deepseek++系统提示词.md`（合并）；清理 `codebase-memory/.../logs/.gitkeep` 空占位。
- **AGENTS.md / README.md**：修复纪律文档断链——AGENTS.md 4.2 worktree 脚本引用补 `github-personal-manager/scripts/` 前缀、`--branch` 统一 `feat/<topic>`、`uv run`；README 移除已不存在的 `md-crossref-audit` 条目，活跃技能数更正 17（9 目录型+8 根级单文件）。

---

## [2026-08-19]

### Added
- **codebase-memory/：纳入仓库跟踪**（此前被 .gitignore 整体忽略；codebase-memory-mcp.exe 约 282MB 超 100MB 硬上限未入库，改占位+下载说明；.gitignore 同步忽略 exe 与 `code-review-combo/config/providers.json`（含真实 API key，仅本地））。

---

## [2026-08-14]

### Fixed
- **github-personal-manager/scripts/：收敛 P-GPM 系列缺陷**——P-GPM-1/2（`gh` 缺 `--repo`，5 脚本补显式传递）、P-GPM-3（`_sop_resolve_remotes` 改 `git config --get` 替代 `git remote -v` 防 insteadOf 污染）、P-GPM-4（`sop_worktree_add.sh` 补 `cygpath -m` Windows 路径归一化）；`wf_branch_clean.sh` 越层 `gh pr list` 缺 `--repo` 已补。

### Added
- **github-personal-manager/regression/：离线回归框架纳入**（三层夹具 + fake gh 对抗桩，67 用例覆盖 17 脚本；`run.sh` 自定位 + `TEST_TMP` 断言；`.gitignore` 加 `regression/tmp/`；`regression.yml` 便携 CI 参考）。
- **github-personal-manager/workflows/：补全 GUI 工作流脚本通道**（`wf_common.sh` + 7 父脚本，统一 `--confirm` + 只推 origin/绝不碰 upstream）。

### Docs
- **github-personal-manager/SKILL.md / workflows/README.md：补 Windows 环境约束注记**。

---

## [2026-08-12]

### Fixed
- **ref-material-writing：迭代收敛修复**：定义层消除 5.3 自相矛盾、清除机器/项目专属路径硬编码、模糊词改客观判据、补 description「适用于」；代码层 F1（constants.json 缺失 SAFE_DOMAINS 兜底）、F2（`_call_api` 200 非 JSON 容错）、F3（`_load_env` 仅注入白名单）、F4（默认路径可读报错）、F6（max_results 1–10）、F7（key=value 去引号）、F8（SHA 归一化）、F9（`_render_doc` 容错）、复审计 N1/N2；新增回归测试 `test_anysearch_cli.py`（33 例全过）；双层复审计 0 致命/0 严重。

### Added
- **根级单文件技能新增 3 个**：`Skill-外部工具引入评估与落地.md`、`Skill-对当前对话会话做经验沉淀和方法论固化.md`、`Skill-文档引用调用有效性检验.md`；新增调研报告 `github-personal-manager-同类项目调研_20260812.md`。
- **chrome-devtools 双端部署**：新增 `sync_and_deploy.cjs`/`mirror_to_target.cjs` 与 `localization/*.cjs` 本地化/同步部署脚本（master→WorkBuddy 安装副本）；package.json/.npmrc/README/SKILL 同步。

### Changed
- **chrome-devtools/SKILL.md**：补双端部署工作流与脚本用法。
- **Workbuddy专属/Skill-memory-consolidate.md、Skill-workflow-distill.md、mimo-code-collab/SKILL.md、Skill-元技能(Skill创建校验器).md**：文档/定义更新。

### Removed
- **Skill-文件内容整理重组.md、Skill-多代码审计报告归一收敛.md**（由 `Skill-多源代码审查整合收敛.md` 承接）、**tender-review-kit/.github/workflows/ci.yml**。

### Docs
- **README.md**：技能总览 16→18（9 目录型+9 根级），移除 file-structure-organizer、更新 code-audit-consolidation 指向、新增 3 根级。

---

## [2026-08-08]

### Changed
- **github-personal-manager/SKILL.md**：主文档重写（阶段 0 工具探测、脚本调用约定、结构化报告规范）。
- **github-personal-manager/scripts/sop_worktree_*.sh**：worktree 三件套增强（冲突/合并守卫）。
- **mimo_mcp.py**：工具逻辑更新（+392 行），完善双形态（dmcp.exe 中继/宿主直连）与可观测性。
- **Memory-Data/*.md、Skill-文件内容整理重组.md、Workbuddy专属/Skill-memory-consolidate.md**：同步更新。
- **.github/workflows/smoke.yml**：CI 微调。

### Docs
- **github-personal-manager/references/**：fork-ci-pitfalls.md/gh-capability.md 同步；smoke/README.md 与 test_worktree.sh 对齐。

---

## [2026-08-06]

### Added
- **chrome-devtools/**：新增目录型技能（Chrome DevTools MCP 驱动本地浏览器调试/自动化/性能/Lighthouse/网络，全局安装 `chrome-devtools-mcp`，禁用 `npx -y`）。
- **skill-forge（合并）**：原 `Skill-元技能，Skill创建助手.md`+`Skill-元技能，Skill校验器.md` 合并为 `Skill-元技能，Skill创建校验器.md`（v3.0.0）。
- **file-structure-organizer、code-audit-consolidation**：新增根级单文件技能。
- **Memory-Data/**：新增协作方式约定（四象限定制/通用版）、用户画像分析报告（土木工程主业版→重命名）。

### Changed
- **web-search/SKILL.md**：新增中文政策/国标检索特别规则；`web-search/firecrawl/SKILL.md` 访问形态探测说明。
- **Workbuddy专属/Skill-memory-consolidate.md**：整合「文件结构化组织规范」十二项。
- **Workbuddy专属/Skill-workflow-distill.md**：升 v1.1.0。
- **Memory-Data/长期记忆_Deepseek++.md**：补 Node/npm/npx 全局安装铁律。

### Removed
- **Skill-元技能，Skill创建助手.md、Skill-元技能，Skill校验器.md**（并入 skill-forge）；**multi-worktree-parallel-merge-sop.md**（能力内聚 `sop_worktree_*.sh`）；**Memory-Data/用户画像分析报告_土木工程主业版.md**（重命名）。

### Docs
- **README.md**：技能总览 14→16（9 目录型+7 根级），合并 skill-creator/checker 为 skill-forge，新增 chrome-devtools/file-structure-organizer/code-audit-consolidation。

---

## [2026-08-04]

### Fixed
- **github-personal-manager**：修复 5 脚本 `--help` 仅显 7 行且泄漏 `HELP-START` 标记（`-h` 改 `_sop_print_help` 标记块提取，新增 `scripts/lib/sop-common.sh`）。

### Docs
- **github-personal-manager**：全量 25 脚本/配置/冒烟文件补头部注释（功能/场景/用法/注意事项），统一 `HELP-START`/`HELP-END` 标记约定。

---

## [2026-08-03]

### Added
- **playwright-360chrome/**：新增浏览器自动化技能（Playwright+360Chromex 内核 v2.0.0）。
- **github-personal-manager 多工作树并行开发 SOP**：`sop_worktree_add/cleanup/merge.sh` 三件套 + 顶层 `multi-worktree-parallel-merge-sop.md`（后 2026-08-06 移除）+ 冒烟 `test_worktree.sh`。
- **Memory-Data/**：新增 GitHub_Deepseek++.md/长期记忆_Deepseek++.md/用户画像分析报告_土木工程主业版.md。

### Changed
- **.gitignore**：Memory-Data 忽略策略改为「仅排除非 .md」，撤销 2026-08-02 整体排除。
- **github-personal-manager**：SKILL.md/`sop-common.sh`/`sop_fetch_prune.sh`/`sop_resolve_repo.sh`/references/config 多处调整；smoke 测试修订；文档同步门禁明确「禁止本地编译」。
- **.github/workflows/smoke.yml**：升级 actions 至 v7。
- **Memory-Data/GitHub_Deepseek++.md**：扩充。
- **ref-material-writing**：自包含改造收口——AnySearch CLI 调用统一改基于技能目录相对路径 `scripts/anysearch_cli.py`（不依赖 CWD）；修正"硬编码路径"措辞，Tier0+Tier1 通过。
- **web-search**：解耦重构为「父 Skill 双轨架构」——父 web-search 持有本地化/私有化约束与五级裁决；AnySearch 轨道并入上游 `anysearch-ai/anysearch-skill`（扁平并入、非 clone、不能 `git pull`）；Firecrawl 轨道改全局官方 CLI（v1.19.27）+ `web-search/firecrawl/SKILL.md` 适配层；删冗余 references；AnySearch 调用严格 `uv run --with requests python`。

### Moved
- **workbuddy-workspace-migration/、Skill-memory-consolidate.md、Skill-workflow-distill.md** → `Workbuddy专属/`。

### Removed
- **Skill-代码审查.md**（能力并入 code-review-combo）。

### Fixed
- **web-search 解耦回归修复（code-review-combo 多轮交叉审计）**：F2 密钥加载回归（补第三级探测）、C8 密钥落盘风险（删 `firecrawl env` 写 .env 路径、禁落盘）、F3/F4/F5/F7/F9/F10/F11/B10/B11/C3/C13 调用契约与文档一致性（统一 `uv run --with requests python`、清 `D:\Tools\Assembly` 硬编码）、回归测试 `test_fixes.py`（6 用例）+ Tier3 接入；说明 `web-search/.env` 明文持 ANYSEARCH_API_KEY 为用户授权豁免（仅覆盖该密钥）。

### Docs
- **README.md**：技能总览「12 个」→「14 个」，移除 github-repo-sync/anysearch-skill、新增 code-review-combo/mimo-code-collab/playwright-360chrome/Workbuddy专属 迁移项。

---

## [2026-08-02] · 发版 v2.2.1

### Fixed
- **github-personal-manager**：修复 `_sop_resolve_remotes` UPSTREAM_REPO 漏填（M1）、`sop_branch_merged_status.sh` GH_USER 未解析干净跳过（M2/M3）、`sop_fetch_prune.sh` dry-run 与 confirm 范围一致（L1）、`sop_resolve_repo.sh`/`sop_sync_upstream.sh` 解析失败优雅降级（L2）、`sop_resolve_repo.sh` 补 `-h/--help`（L5）。

### Added
- **github-personal-manager 冒烟测试**：新增 `test_contracts_extra.sh`（M4，覆盖 open PR 反向识别/GH_USER 跳过/sync_upstream 核查），用例 +3（PASS=59 SKIP=1）。

---

## [2026-07-31]

### Added
- **github-personal-manager：新增「提交前文档同步门禁」**——`sop_docs_sync_check.sh`（Tier1/2/3 分层，dry-run 只读、未同步退出 2）+ `references/docs-sync-checklist.md`；新增 `sop_resolve_repo.sh` 提取仓库三元组。
- **仓库新增技能**：`code-review-combo/`（review-spd + open-code-review-delegate 双子技能）、`workbuddy-workspace-migration/`、根级 `Skill-memory-consolidate.md`/`Skill-workflow-distill.md`/`Skill-代码审查.md`。
- **github-personal-manager 冒烟测试**：新增 `test_contracts.sh`。

### Changed
- **github-personal-manager**：SKILL.md 重写（where.exe 探真实路径、二次显式授权第 6 条、三元组提取节）；`sop-common.sh` 新增 `_sop_resolve_remotes`；config 模板同步。
- **tender-review-kit**：SKILL.md/SKILL-zw/FOR_AI/INSTALL/QUICKSTART/README + 多个 scripts/tests 全面更新。
- **Memory-Data/GitHub_Deepseek++.md**：大幅扩充。
- **mimo_mcp.py**：小幅调整。
- **README.md/@文件读写通用模块.md/@Skill 调用子 Skill 和外部工具的范式.md/web-search/scripts/anysearch_cli.py**：配套微调。

### Removed
- **github-personal-manager/docs**：删除 gitextensions-integration.md/scripts-catalog.md/sop-plan.md 三份旧文档。
- **test_mimo_mcp_smoke.py**：离线冒烟退役（由新增冒烟体系承接）。

### Docs
- CHANGELOG 新增本条，记录本次仓库全量更新（含文档同步门禁能力落地）。

---

## [2026-07-24]

### Removed
- **github-repo-sync（Skill-GitHub仓库同步助手.md）**：删除独立技能（六步同步中 1–5 与 github-personal-manager 重复且双触发歧义，备份留存 `_skill_backup/`）。

### Added
- **github-personal-manager**：新增 `scripts/sop_sync_report.sh`（合并前本地 tip 为基准的上游更新分析报告）；**mimo_mcp.py** 新增 `mimo.metrics` 可观测性 + 形态A/B 双形态说明。
- **mimo-code-collab**：新增离线冒烟 `test_mimo_mcp_smoke.py`（校验 v2.2.0 关键契约）。

### Changed
- **github-personal-manager**：工作流一新增「第四步生成上游更新分析报告」、输出格式约束第 5 条结构化报告硬规则。
- **mimo_mcp.py**：默认超时 300s→900s、mcp.json 改绝对 venv python 路径；版本 v2.1.0→v2.2.0。
- **mimo-code-collab（v5→v6）**：能力边界明确「mimo 可在 working_dir 内生成/修改文件」；形态A 具体化 dmcp.exe 中继 + 两条跨平台部署要点；invocation/test-matrix/cases-and-pitfalls 增补。

---

## [2026-07-23]

### Added
- **mimo-code-collab**：新增「强制连接韧性约束」（★ 最高优先级，超时/失联原样重试 2 次，连续 3 次失败才降级）；github-personal-manager 补冒烟用例。

### Changed
- **mimo_mcp.py**：`openai` 包首次调用懒加载缓存，缩短 dmcp 冷启动窗口。
- **github-personal-manager**：修复 `ci_rerun` 调用错误、统一文案。

### Removed
- 清理 `anysearch-skill` 子技能目录及仓库规划草案 `仓库规划与冒烟测试方案（草案v0.1）.md`。

---

## [2026-07-22]

### Fixed
- **ref-material-writing**：全量审核 12 项修复，新增 4 份自检标准档；officecli 空白 docx 实测 G1b 通过。

---

## [2026-07-19]

### Fixed
- **ref-material-writing**：补齐状态文件「工具能力映射表/访问形态」并同步 compatibility 计数。

### Changed
- 将 `MCP-MemPalace-memory-data` 记忆宫殿产物（数据库）加入忽略，不上传远端；完善 Deepseek 记忆模块 MCP 工具执行硬约束。

---

## [2026-07-17]

### Docs
- 新增仓库 `README.md`，逐技能说明用途与外部依赖；准备 v1.0.0 发布。

### Added
- 仓库初始化与首批私有技能集合落地（github-personal-manager、mimo-code-collab、ref-material-writing、web-search 等）。

---

格式参考 [Keep a Changelog](https://keepachangelog.com/)，条目按时间倒序排列。分类约定：
**Added**（新增能力）/ **Changed**（行为或实现变更）/ **Removed**（移除）/ **Fixed**（缺陷修复）/ **Docs**（文档）。

> 本文件由 git 历史汇编，每条对应实际提交主题；最新一条即最近一次推送的提交。
