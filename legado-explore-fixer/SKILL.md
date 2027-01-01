---
name: legado-explore-fixer
description: 阅读（Legado）书源「发现分类规则 + URL 边界 + 发现容器」专项检测修复技能：对一批书源执行发现链路静态校验、全量实测、多入口复测、DOM/JSON 逆向与真机精修、书源文件与手机端保态写回、发现容器准入剔除与分层诊断修复闭环，并给出三层终检与数量守恒报告。关键词：发现页、发现分类、发现容器、exploreUrl、ruleExplore、发现规则失效、分类入口、URL 边界、发现页无书、容器追加、容器剔除、发现规则修复。触发词：发现页、发现分类、发现容器、exploreUrl、ruleExplore、发现规则失效、分类入口、URL 边界、发现页无书、容器追加、容器剔除、发现规则修复。当用户说「修发现页」「发现页没书」「发现规则失效」「治理发现容器」时触发，或提交书源 JSON 要求体检发现链路时触发。适用于 Legado 发现链路与发现容器治理场景。不适用于搜索/详情/目录/正文链路修复、单站从零编写新书源、订阅源与朗读引擎编写，以及任何绕过访问控制的请求。
metadata:
  version: "1.4.1"
---

# Legado 发现链路专项体检与容器治理（legado-explore-fixer）

本技能只处理一条链路：**发现页**。从书源来源确认、全量检测、多入口复测、DOM 逆向与真机精修，到书源文件与手机端保态写回、发现容器治理、三层终检，形成可断点续跑的闭环。

## 速查索引

| 场景 | 章节 |
|---|---|
| 本技能管什么、不管什么 | `## 2. 适用范围与边界` |
| 发现链路的名词与数据流 | `## 3. 术语与数据流` |
| 判定口径：什么算通过、什么算失效 | `## 4. 判定口径` |
| 七个阶段各自做什么 | `## 5. 阶段流程` |
| 每个脚本的职责与参数 | `## 6. 脚本索引` |
| 浏览器取证通道如何启用与编排 | `## 6.1 浏览器取证通道（外部技能编排，非内置依赖）` |
| 端点、凭据、路径如何配置 | `## 7. 配置与跨机兼容` |
| 哪些动作必须人工确认 | `## 8. 红线与人工确认点` |

配套 references 位于技能根目录的 references 目录，共三篇：发现链路阶段细则、容器准入剔除与五层判据、方法论与生态参考。

## 2. 适用范围与边界

**适用**：批量体检并修复一批书源的发现分类入口 `exploreUrl`、发现列表规则 `ruleExplore` 与 URL 边界；把经验证的源追加进手机端发现页容器；对既有容器做复测剔除与分层诊断。

**不适用**：搜索、正文、详情、目录四条链路的规则修复；站点需登录或纯接口加密导致 JS 环境取不到 HTML 的场景（标注站点侧不可修，不强修）。

**自包含性**：配置模板、客户端、判据与回归脚本全部内置于本技能目录。

## 3. 术语与数据流

- **发现分类入口 `exploreUrl`**：发现页顶部分类标签从哪来。三种格式：JSON 数组、多行 `标题::URL`、脚本动态生成。它不是列表解析规则。
- **发现列表规则 `ruleExplore`**：点开分类后如何从页面取出书（列表容器 `bookList`、书名 `name`、详情链接 `bookUrl`）。
- **发现容器**：手机端发现页的卡片配置，按源主键挂载，受目标分组名约束。容器接口只在 MCP 侧，Web 服务不提供。
- **精确覆盖矩阵**：逐源按主键查询容器并解析分组名精确匹配，突破列表响应的长度截断；截断时禁止清空重建，只能追加。
- **三层验证**：文件完整性 → 容器结构层 → 内容层抽检。

数据流：

```text
[来源确认] → [全量检测] → [多入口复测] → [DOM 逆向 + 真机精修]
   → [写回权威文件] → [Web 保态同步] → [覆盖分析 + 准入追加]
   → [三层终检] → [容器复测剔除 / 分层诊断 / 修复闭环]
```

## 4. 判定口径

本节是本技能的唯一权威口径定义，后续章节与 references 只引用不重述。

### 4.1 发现链路通过判据

| 判定 | 条件 | 处置 |
|---|---|---|
| 通过 | 真机调试输出的书籍总数大于 0 | 进入写回与容器准入候选 |
| 失败 | 书籍总数为 0，且多入口复测后仍无入口可用 | 进入 DOM 逆向与精修 |
| 无入口 | 解析不出可用分类地址 | 先修解析器，不进入精修 |
| 未判定 | 拿不到书籍总数（工具报错、日志无计数行、批次超时） | 进 UNJUDGED 分桶，复测或重跑，不写成有效也不写成失效 |
| 站点侧不可修 | 网络重置、错误页、需登录、人机校验、空下载链接、缺协议 | 标注不可修，停止重试 |
| 瞬时或证据不足 | 单轮失败、多轮结论冲突、无法判定 | 保留待复测，不写成源已死 |

静态校验（`explore_lint.py`）结论只作前置体检与修复线索，不直接替代真机实测：出现 error 时先按提示修配置再进入实测，warning 记录在案不影响实测推进。

### 4.2 入口与规则的分流

单入口失败不等于规则失效。复测所有分类入口后：

- 任一入口通过 → 判为**入口错配**，把该有效入口提到首位即可，不改规则。
- 所有入口都失败 → 才进入**规则失效**处理流程。

### 4.3 容器准入与剔除的非对称口径

- 导入侧（新增容器）：从严。只接纳实测通过或入口重排通过的源，任何失效、未验证、非 http(s) 主键一律拒绝并输出拒绝台账。
- 删除侧（剔除既有容器）：从宽。已验证通过的源一律保护；证据不足一律保留；只有多轮稳定死链或明确失效码才允许剔除。

完整判据与五层失效码见 `references/容器准入剔除与五层判据.md`。

## 5. 阶段流程

| 阶段 | 脚本 | 关键产出 |
|---|---|---|
| 0 来源确认 | `collect_sources.py`、`web_consistency.py` | 来源清单、实时源快照、一致性结论 |
| 0- 静态校验 | `explore_lint.py` | 配置层问题清单（exploreUrl 三格式、ruleExplore 字段、规则值与 JS 兼容性） |
| 1 全量检测 | `detect.py` | 检测结果（含 PASS / FAIL / NO_ENTRY / UNJUDGED 四桶） |
| 2 多入口复测 | `retry_focused.py` | 复测结果与入口重排清单 |
| 3 DOM 逆向与精修 | `probe_dom.py`、`refine.py` | 候选发现规则（HTML/JSON 双路）与精修结果 |
| 4 写回权威文件 | `apply_to_file.py` | 更新后的权威文件、备份与变更台账 |
| 5 同步与容器维护 | `sync_via_web.py`、`analyze_coverage.py`、`append_verified.py` | 同步结果、覆盖矩阵、追加结果 |
| 6 三层终检 | `verify_dual.py` | 单一权威结论与不通过原因 |
| 6- 报告 | `explore_report.py` | 数量守恒报告（JSON + Markdown） |
| 6+ 至 6+++ 维护段 | `prune_dead_containers.py`、`diagnose_containers.py`、`repair_containers.py`、`align_file_from_web.py` | 预览清单与执行结果 |
| 编排 | `explore_pipeline.py` | 14 步一键计划与逐步执行（写操作默认预览）；可选插入 `browser_drive → browser → browser_merge` 三步骤实现证据→决策链闭环 |
| 取证 | `browser_probe.py` | 浏览器取证通道（外部技能编排）：探测宿主浏览器技能与有头浏览器（排除 Electron、零安装副作用）→ 经其 CLI 编排逐源取证（合规门停手、主键哈希产物键、`--limit` 控量）→ 纯本地消费为候选规则；能力不成立时优雅降级 |
| 证据并入 | `merge_browser_candidates.py` | 把 `candidates_from_browser.json` 按 `url` 并入 `candidates.json` 的 `extra_candidates`，交 `refine.py` 真机裁决；证据缺失原样透传 |

各阶段目标：阶段 0 确认来源与目标分组并取实时快照；阶段 0- 先做离线静态体检，把配置层错误挡在实测之前；阶段 1 逐源实测发现页书籍总数并给出未判定分桶；阶段 2 区分入口错配与规则失效；阶段 3 抓分类页结构（HTML 或 JSON/JSONP）自动派生候选并真机实测择优；阶段 4 写回入口顺序与发现规则并自动备份、留台账；阶段 5 保态同步并按准入判据追加容器；阶段 6 逐层核验并输出单一权威结论；报告与维护段负责数量守恒、既有容器复测剔除、分层诊断修复与外部实时态对齐。

各阶段命令、参数、验证信号见 `references/SOP-发现链路执行细则.md`。

## 6. 脚本索引

全部脚本位于 `scripts/`，只依赖 Python 标准库，可用任意 Python 3.8+ 运行，参数一律用 `--help` 查证。

| 分组 | 脚本 | 职责 |
|---|---|---|
| 底座 | `mcp_client.py` | MCP 客户端：端点与凭据多来源解析、通道占用退避重试 |
| 底座 | `web_client.py` | Web 客户端：全量与单源读取、批量写回、保态载荷构造与用户态核验 |
| 底座 | `common.py` | 公共函数：分类入口解析与降级（宽松 JSON / JS 静态 URL 提取 / URL 前缀拼接剥离）、URL 归一化（页码表达式按 page=1 求值）、URL 尾部选项解析（GSON 宽松对齐：method/body/charset/headers，从末尾配平切分）、检测日志归一（含 UNJUDGED 分桶）、根因判定、容器列表截断安全计数、逐源精确覆盖矩阵、URL 边界统计、长任务进度与超时 |
| 底座 | `rule_sim.py` | 离线迷你规则引擎（纯标准库）：Legado 链式语法/CSS 子集/JsonPath 子集求值，候选规则本机预验（条目数/好链占比/书名像样度质量门）；只滤「确定差」候选，不产结论 |
| 底座 | `container_rules.py` | 容器失效判据唯一事实源：五层失效码、HTTP 细分码、容器字段层缺陷、多轮稳定性、准入与剔除判据、可修性映射 |
| 底座 | `selftest.py` | 离线契约回归自检（无需手机端在线，58 项） |
| 阶段 0 | `collect_sources.py` | 书源收集：实时枚举或指定 JSON 文件，可按分组过滤 |
| 阶段 0 | `source_classify.py` | 离线准入分类筛查：explore（默认，发现链路口径）或 search（搜索链路旧口径）两种画像 |
| 阶段 0 | `web_consistency.py` | Web 全量一致性核验、实时源快照与 URL 边界报告 |
| 阶段 0- | `explore_lint.py` | 发现链路静态校验：exploreUrl 三格式逐项检查、ruleExplore 字段白名单与类型、`##` 正则段数、连接符空分支、前缀合法性、`{{}}` 配平、Rhino 不支持语法、`java.*` 白名单、浏览器 API 误用 |
| 阶段 1 至 3 | `detect.py` | 全量发现解析检测：四桶状态（PASS / FAIL / NO_KIND_URL→NO_ENTRY / NO_RESULT·TOOL_ERROR→UNJUDGED）、根因归一、`--resume` 续跑 |
| 阶段 2 | `retry_focused.py` | 聚焦多入口复测：通用启发式排序、按站点侧不可修根因跳过、限流即止、记录试探入口数 |
| 阶段 3 | `probe_dom.py` | 逆向探测与候选派生：页面体检（拦截/字符集/错误页/正文类型）、HTML 结构候选（含 href 模式与 `@css:` 变体）、JSON/JSONP 的 `@json:` 候选；候选经 `rule_sim` 本机预验（质量门过滤）；App 抓取失败时本机直探降级（按入口选项段发 method/body/headers 请求，只产候选） |
| 阶段 3 | `refine.py` | 逐候选真机实测择优：预验排序（确定差候选剔除）、派生为空时注入 `ruleSearch` 同构候选、`--min-books` 采用门、`--best-of` 择优、写入前后用户态核对、回滚读回核验、`--dry-run` 预览 |
| 阶段 4 至 5 | `apply_to_file.py` | 规则与入口写回权威文件：规则字段白名单、原子写、备份、变更与跳过台账、`--dry-run` |
| 阶段 5 | `sync_via_web.py` | Web 保态批量同步，仅技术字段，写回后读回核验用户态不变 |
| 阶段 5 | `analyze_coverage.py` | 逐源精确覆盖矩阵与待追加清单 |
| 阶段 5 | `append_verified.py` | 经验证源追加容器，不清空、幂等、严格模式 |
| 阶段 6 | `verify_dual.py` | 三层终检：纯函数判定（文件差异 / 容器缺失 / 内容层未判定分别给原因码） |
| 阶段 6- | `explore_report.py` | 汇总报告：数量守恒（总数 = 四桶 + 未检测）、各段分布、证据链完整率，输出 JSON 与 Markdown |
| 阶段 6+ | `url_connectivity.py` | HTTP 连通性并发探测，产出剔除侧交叉证据 |
| 阶段 6+ | `prune_dead_containers.py` | 既有容器复测与失效剔除，保护集优先；真删除须 `--apply --allow-destructive` |
| 阶段 6++ | `diagnose_containers.py` | 容器失效五层只读诊断与多轮稳定性判定；未提供实时快照时不臆断书源缺失 |
| 阶段 6++ | `repair_containers.py` | 按诊断结论执行修复或剔除闭环 |
| 阶段 6+++ | `align_file_from_web.py` | 按手机端实时态对齐权威文件，二次抓取确认后按原范围对齐 |
| 编排 | `explore_pipeline.py` | 一键编排默认 14 步（collect→lint→consistency→detect→retry→probe→refine→apply→sync→connectivity→coverage→append→verify→report），显式启用时可选插入 `browser_drive → browser → browser_merge` 三步骤；计划纯函数生成、逐步 fail-fast、写操作默认预览 |
| 兼容路径 | `retry_entries.py`、`sync_to_app.py`、`rebuild_containers.py`、`append_containers.py`、`verify.py`、`batch_check_source.py` | Web 服务不可用或需要清空重建时的替代路径；参数以 `--help` 为准 |

## 6.1 浏览器取证通道（外部技能编排，非内置依赖）

App 引擎与本机直探双通道失败时（CSR 空壳页、登录重定向、接口拦截），可启用**第三观测点**：本地有头浏览器。该通道经**外部技能编排**实现，契约如下：

- **探测前置（首次调用前执行一次）**：`python browser_probe.py --mode detect`——依次探测 ① 宿主环境中是否安装 chrome-devtools 技能（约定位置 `~/.workbuddy/skills/chrome-devtools`，可用环境变量 `CHROME_DEVTOOLS_SKILL_DIR` 显式指定，不硬编码路径）；② 其 CLI 编排入口 `localization/cli_run.cjs` 就绪；③ 本地有头浏览器调试端口可连接（指针消费宿主技能 `local-config.json` 的端口，扫描 9223-9240 后 9222 兜底，按 `/json/version` 的 `Browser` UA 判据排除 WorkBuddy 自身 Electron 实例）。端口探不到时以「全局 CLI bin 存在性 + `start.cjs` 实测端口」裁决，**不调用会自动 `npm install -g` 的 `cli_run.cjs`、不回退硬编码 `9223`**。任一不成立 → 输出 `BROWSER_PROBE_UNAVAILABLE` 并以退出码 0 结束（优雅降级，不报错、不阻塞链路）；成立 → `BROWSER_PROBE_READY` 后方可调用。
- **编排（取证）**：`python browser_probe.py --mode drive --sources _work/sources.json --detect _work/detect_result.json --out _work/browser_probe [--limit N]`——自动选取非 PASS 且未命中 WAF/登录/鉴权/付费墙/错误页/限流的分类入口，经宿主技能 CLI 以子进程方式驱动有头浏览器逐源取证（渲染 DOM 统计、原始响应特征 CSR 判定）；产物落 `<out>/<名称前缀>_<主键短哈希>.json` 与 `manifest.json`（防同名书源覆盖），`--limit` 借鉴批量控量。命中访问控制的源停手不探测；取证渲染页二次命中强挑战标记（或空壳页叠加弱拦截标记）时不派生候选，`--detect` 文件缺失时忽略该排除表。成功取证写 `_drive_complete`，能力降级写 `_drive_unavailable` 哨兵，供下游显式提示而非静默通过。只产取证产物，不产结论。
- **消费（候选）**：`python browser_probe.py --mode consume --out _work/browser_probe`——**纯本地执行**（不探测、不启动常驻服务与浏览器），读取证产物优先从原始响应 JSON/JSONP 派生 `@json:` 候选，否则从渲染 DOM 派生结构候选，并过 `rule_sim` 预验（每源最多 3 个候选），输出与探测候选同构的 `candidates_from_browser.json`，可并入精修链路实测。
- **编排闭环（证据流入决策链）**：`python merge_browser_candidates.py --in _work/candidates.json --browser _work/browser_probe/candidates_from_browser.json --out _work/candidates_merged.json`，随后 `refine.py --in _work/candidates_merged.json`；一键流水线可用 `explore_pipeline.py --browser-drive [--browser-limit N]` 或 `--browser-evidence <已有产物>` 自动完成并入，浏览器步骤默认关闭、不污染纯本地链路；证据文件缺失时原样透传探测候选。
- **独立性红线**：chrome-devtools 与本技能是两个相互独立的技能——本技能不内嵌、不复制其任何代码或文件，仅通过「约定位置探测 + 环境变量覆盖 + 子进程 CLI 编排 + 产物文件消费」四类指针协作；宿主技能未安装或浏览器不可用时本通道自动停用，其余链路不受影响。
- **产物契约**：单源取证 JSON 含 `name/url/kind_url/render_kind（CSR 空壳与拦截页判定）/compliance_blocked/probe.html（渲染后 HTML）/probe.raw（原始响应特征）`；消费端按 `compliance_blocked`、`render_kind` 与预验结果过滤。

## 6.2 MCP 调用通道裁决（双通道）

本技能访问手机端 legado MCP 服务按双通道裁决（宿主 2027-01-01 裁决）：

- **通道 A（优先）**：由宿主（Agent 会话）经 dynamic-mcp 连接器中转调用。**分组显示已连接 ≠ 工具可调用**；通道 A 无效判据包含但不限于：分组 `failed`、工具缺失、枚举冻结（`group must be equal to allowed values`）、真机调用失败——任一命中必须**留痕**（记录判据与原始报错）后退化通道 B，不得静默混用。
- **通道 B（退化）**：技能脚本层直连手机端 App MCP 端点。凭据执行顺序（由高到低）：命令行/环境变量 → 自动探测并消费本机桥接聚合器配置文件（候选链单一事实源见 `mcp_client.CANDIDATE_CFG`，可由 `LEGADO_MCP_CONFIG` 覆盖；存在即读其 `mcpServers.legado` 的 URL 与 Bearer Token，Web 端点由该主机推导）→ 向用户索要地址与 Bearer Token。
- **红线**：禁止脚本层直连桥接聚合器 HTTP 服务——桥接配置文件仅作凭据来源读取，脚本直连目标恒为手机端 App 端点；通道 A 的中转只发生在宿主层。
- 通道归属：长任务批量实测、断点续跑与产物落盘由脚本层（通道 B）自治完成；宿主的轻量查询与编排探活可走通道 A，探活失败按上述判据留痕并退化为指示用户/脚本走通道 B。
- **调用分流表（宿主裁决 2027-01-01，按调用形态分流）**：

  | 调用形态 | 通道 | 依据 |
  |---|---|---|
  | 探活、编排前可用性确认、分组/工具枚举 | 通道 A | 轻量、无截断风险 |
  | 单源读取、按名称/主键子串过滤的摘要查询 | 通道 A（结果过大时按截断判据切通道 B） | 结果可控 |
  | **容器计数（`container_count`）、逐源精确覆盖矩阵（`container_coverage`）、全量容器列表** | **强制通道 B（脚本层）** | 大结果、截断敏感：计数只取首行「共 N 条」，截断下禁止清空重建，脚本可确定性处理 |
  | `debug_source` / `check_source` / `eval_js` 等长任务与批量实测 | 通道 B（脚本层） | 需断点续跑、检查点与产物落盘 |
  | 写类调用（追加/更新/删除容器、保态写回） | 通道 B（脚本层，经破坏性门） | 宿主层不代执行写操作，须人工确认流程 |

- **通道 A 截断/不稳定判据与切换协议（强制留痕）**：通道 A 返回的容器列表先过脚本层纯函数 `common.truncation_report(text)`（返回 `total / visible / truncated / empty_signal`，截断口径单一事实源）——① `truncated=true`（首行计数高于可见条目数）判「截断」；② 同一调用两轮 `total` 不一致或调用失败/超时判「不稳定」。任一命中：留痕（记录判据、两轮证据摘要与原始报错）后**切换通道 B** 重放该调用，并在结果中标注「通道 A 不可用原因 + 已退化通道 B」；禁止在截断/不稳定的通道 A 结果上做任何计数或裁决。

## 7. 配置与跨机兼容

1. 端点与凭据来源优先级（由高到低）：**命令行参数 → 环境变量 → 配置文件 → 内置默认值**。
2. 环境变量：`LEGADO_MCP_URL`、`LEGADO_MCP_TOKEN`（直供端点与凭据，最高优先）、`LEGADO_MCP_CONFIG`（桥接配置文件路径）、`LEGADO_WEB_URL`、`LEGADO_WEB_PORT`。
3. 配置文件：复制 `config.example.json` 为 `config.json` 后按本机填写；留空项走环境变量或自动探测；未显式指定时按 `mcp_client.CANDIDATE_CFG` 候选链自动探测本机桥接配置（可由 `LEGADO_MCP_CONFIG` 覆盖；详见 `## 6.2` 通道 B 凭据顺序）。
4. 脚本只依赖标准库，解释器由本机自行管理；文档中的命令统一写作 `python <脚本名>.py`。
5. 中间产物统一写入工作目录下的 `_work/`，可随时清理后重跑；长任务带检查点与超时上限。

## 8. 红线与人工确认点

1. **来源门**：书源来源未由用户指定时必须先询问，不自行假设；优先级为实时枚举高于用户 JSON 文件。
2. **主键红线**：不擅自改 `bookSourceUrl` 主键；规则字段用覆盖写入即可，避免破坏容器引用。
3. **保态红线**：Web 批量写回不保留用户态字段，必须以实时源对象为基底只覆盖技术字段，写回后读回核验用户态 6 字段不变。
4. **截断红线**：容器列表响应被截断时，计数只取首行总数；可见条目数与总数不一致时禁止清空重建，禁止把解析失败当成空列表。
5. **破坏性门**：清空重建、容器剔除、删除源类动作一律先出预览清单，经人工确认后再执行，并须显式开启破坏性开关（`prune_dead_containers.py` 与 `repair_containers.py` 均为 `--apply --allow-destructive`）；`explore_pipeline.py` 的 sync 与 append 步骤默认只出预览，须 `--apply-sync` / `--apply-append` 才写。
6. **剔除保守门**：实测通过与证据不足者一律保留；不把测不了写成源已死；剔除后须核对容器总数增量并重跑三层终检。
7. **候选存在门**：规则精修必须先产出实测通过的候选，无候选时停止写回并标注站点侧不可修，禁止套用旧结果。
8. **缓存时效门**：发生写回或外部变更后必须刷新实时快照，禁止用过期快照判定当前状态。
9. **凭证红线**：凭据只从配置或环境变量读取，任何脚本、产物与报告不得出现明文凭据。
10. **技术字段红线**：全程只处理 DOM 结构、URL 与规则字段，不摘录书名与正文。
11. **静态体检门**：`explore_lint.py` 的 error 项须先修或明确记录不改理由，再进入真机实测；warning 记录在案不阻断，但不得据此宣称源可用。
12. **报告守恒门**：交付以 `explore_report.py` 的数量守恒为账（书源总数 = 通过 + 规则失效 + 无可用入口 + 未判定 + 未检测），守恒等式不成立时不得宣称完成。

## 9. 最小可运行示例

```bash
cd scripts
python selftest.py

# 一键编排（默认写操作仅预览；确认后分别加 --apply-sync / --apply-append）
python explore_pipeline.py --file "<权威书源.json>" --group "<目标容器分组名>" \
    --run-dir _work --dry-run
python explore_pipeline.py --file "<权威书源.json>" --group "<目标容器分组名>" \
    --run-dir _work --steps collect,lint,detect,retry,probe,refine,apply

# 等价的手动分步
python collect_sources.py --source json --file "<权威书源.json>" --out ../_work/sources.json
python explore_lint.py --file "<权威书源.json>" --out ../_work/lint.json
python web_consistency.py --file "<权威书源.json>" --out ../_work/web_sources.json --json-out ../_work/consistency.json
python -u detect.py --in ../_work/sources.json --out ../_work/detect_result.json --timeout 40 --checkpoint-every 20 --max-seconds 3600
python -u retry_focused.py --in ../_work/detect_result.json --sources ../_work/sources.json \
    --out ../_work/retry_focused.json --max-entries 4 --timeout 25 --checkpoint-every 10 --max-seconds 3600
python -u probe_dom.py --in ../_work/retry_focused.json --sources ../_work/sources.json \
    --out ../_work/candidates.json --checkpoint-every 10 --max-seconds 3600
python -u refine.py --in ../_work/candidates.json --sources ../_work/sources.json \
    --out ../_work/refine_result.json --timeout 35 --min-books 1 --checkpoint-every 10 --max-seconds 3600
python apply_to_file.py --file "<权威书源.json>" --retry ../_work/retry_focused.json \
    --refine ../_work/refine_result.json --backup --out "<权威书源.json>" --ledger ../_work/apply_ledger.json
python -u sync_via_web.py --file "<权威书源.json>" --dry-run \
    --refine ../_work/refine_result.json --retry ../_work/retry_focused.json --out ../_work/sync_preview.json
python -u verify_dual.py --file "<权威书源.json>" --detect ../_work/detect_result.json \
    --retry ../_work/retry_focused.json --container-group "<目标容器分组名>" --content-check \
    --out ../_work/verify_dual_result.json
python explore_report.py --sources ../_work/sources.json --detect ../_work/detect_result.json \
    --retry ../_work/retry_focused.json --refine ../_work/refine_result.json \
    --verify ../_work/verify_dual_result.json --out ../_work/report.json --md ../_work/report.md
```
