---
name: legado-source-doctor
description: 阅读（Legado）书源批量体检与自动精修的端到端执行技能：基于 Web/MCP 双服务协同，对书源集合文件或手机端实时书源执行「预筛 + 五链路实测（搜索/详情/目录/正文/JS-规则-正则）+ 规则自动精修 + 真机复验 + 回写与失效源处置」自闭环，并产出数量守恒与证据链报告。关键词：书源体检、书源校验、书源精修、书源修复、验源、修源、失效书源、五链路、check_source、debug_source、书源回写、书源清理。当用户说「批量校验书源」「修一下失效书源」「验源/修源」时触发，或提交书源 JSON、书源目录要求体检时触发。适用于 Legado 书源批量治理与自动修复场景。不适用于单站从零编写新书源、订阅源或朗读引擎编写，以及任何绕过访问控制的请求。
metadata:
  version: "1.5.4"
---

# Legado 书源批量体检与自动精修（legado-source-doctor）

本技能提供一条**自闭环、可断点续跑、跨机器兼容**的书源批量治理流水线：以本地书源集合文件或手机端实时书源为输入，依次完成预筛、五链路实测、规则自动精修、真机复验与回写处置，并输出可审计的数量守恒报告。

## 1. 速查索引

| 需求 | 去哪里 |
|---|---|
| 判定什么算「失效书源」、什么算「有效书源」 | 第 3 节 判定口径 |
| 六步闭环怎么跑、每步产出什么 | 第 4 节 六步闭环 |
| 每个脚本的参数与调用顺序 | 第 5 节 脚本索引 与 SOP 执行细则 |
| 失败根因怎么判、哪些可自动修 | `references/判定矩阵与失效口径.md` |
| 生态参考与历史实证结论 | `references/方法论与生态参考.md` |
| 优先用哪条通道连手机端、连不上怎么退化 | 第 2 节 双通道连接与退化顺序 |
| 大结果与轻量调用分别走哪条通道 | 第 2.4 节 按调用规模分流 |
| 跑之前要准备什么 | 第 6 节 前置条件 与 SOP 执行细则第 1 节 |
| 什么必须人工确认 | 第 7 节 红线与人工确认点 |

## 2. 双通道连接与退化顺序

阅读 App 内置两套互相独立的服务，配合 WorkBuddy 连接器构成两条连接通道；**顺序固定为「连接器通道优先 → 失败退化为脚本通道」**，且两通道的判定口径、阻断停手、保态红线完全一致。

### 2.1 通道 A（首选）：WorkBuddy 连接器 `dynamic-mcp` → `legado` 分组

1. 执行前先通过连接器分组探测核验 `legado` 状态；`connected` 即尝试本通道，不再预先向用户索要 MCP 地址与 Bearer Token。
2. 经连接器中转调用手机端 MCP 工具（`check_source`、`debug_source`、`save_source`、`eval_js`、`list_sources` 等 29 个工具），按第 3 节唯一口径判定；需要复核纯函数判据时调用 `doctor_common.judge_source_status()`。
3. **通道 A 无效判据（触发退化）**：分组 `failed`、工具清单中无 `legado`、调用报 `group must be equal to allowed values`（连接器枚举冻结，重连刷新前工具层不可用）、真机调用失败，或**返回体截断/响应不稳定**（容器列表或阶段返回信息被截断、连续超时报错）。命中任一即按第 2.2 节退化通道 B，并如实记录退化原因。
4. 通道 A 只承担**真机 MCP 判定与复验**；Web 全量读取与批量写回仍由通道 B 的 `LegadoWeb` 承担（连接器分组不提供 Web 全量接口），其端点可按 MCP 主机 + `web_port` 推导。

### 2.2 通道 B（退化）：本地 `doctor_*.py` 脚本直连

触发条件：连接器未接入、`legado` 分组 `failed`、工具层枚举冻结（`group must be equal to allowed values`），或通道 A 真机调用失败。脚本通道的配置顺序为：

1. 命令行参数（`--mcp-url` / `--mcp-token` / `--mcp-config` / `--web-url`）与环境变量（`LEGADO_MCP_URL`、`LEGADO_MCP_TOKEN`、`LEGADO_MCP_CONFIG`、`LEGADO_WEB_URL`）优先；
2. 否则 `doctor_common.load_config()` 自动探测本机桥接配置文件（缺省候选链见 `doctor_common.BRIDGE_CONFIG_CANDIDATES`，可由 `LEGADO_MCP_CONFIG` 覆盖；存在即消费其 `mcpServers.legado.url` 与 `headers.Authorization`，并由主机推导 Web 端点；跨机不存在时静默跳过）；
3. 以上均不可用时，向用户索要 MCP 地址与 Bearer Token，不臆造、不猜测。

**退化留痕（硬约束）**：每次发生通道切换或自动消费桥接配置，须在报告/日志中如实标注实际通道与配置来源，不得静默降级；两通道均不得绕过访问控制、`UNJUDGED` 独立成桶、真机四链路硬门不变。

### 2.3 服务分工与第三观测点

- **Web 服务**（HTTP）：全量书源读取无字符截断，批量写回与批量删除的唯一通道。
- **MCP 服务**（Streamable HTTP）：唯一能进入 App 原生规则引擎与 JS 运行环境的通道，提供 `check_source`（批量五链路校验）、`debug_source`（逐源四链路调试）、`eval_js`（真机 JS 环境复现）、Cookie 工具、发现容器工具。

两者协作逻辑：**Web 负责「读全量、取基底、保态写回」，MCP 负责「真机判定与复验」**。离线静态检查只负责提前挑出确定性规则缺陷，不作为交付事实。

**第三观测点（可选，证据不裁决）**：`browser_probe.py` 以**零耦合编排**方式调用外部浏览器技能 `chrome-devtools` 与本地有头浏览器（只通过「约定位置/环境变量探测 + 子进程调用其 CLI + 产物消费」四类指针，不内嵌、不复制其代码，不硬编码绝对路径）。首次调用先探测一次：技能未安装或无有头浏览器时打印 `BROWSER_PROBE_UNAVAILABLE` 并优雅降级（退出码 0），不调用、不阻塞。`--mode consume` 为纯本地消费，不探测、不启动常驻服务与浏览器。其产物仅作证据与候选来源（渲染类型、原始响应锚点数、DOM 结构、经本技能 `browser_candidates` 派生的结构规则），用于诊断归因、B1 `webView` 选项与 B2 规则候选；**书源有效/失效与写回权仍唯一归 Web/MCP 真机四链路**。

### 2.4 按调用规模分流（通道 A/B 选择矩阵）

在「连接器优先 → 失败退化」总顺序之上，调用类别按**结果体量与截断敏感性**二次分流，判据唯一实现为 `doctor_common.channel_call_mode(kind, truncated)`：

| 调用类别（kind） | 典型调用 | 通道 | 理由 |
|---|---|---|---|
| `probe`（探活） | `doctor_probe` 前的连接器分组/工具可用性确认 | A | 结果极小、需快速判活 |
| `availability_check`（编排前可用性确认） | 编排器启动前经连接器确认分组与工具可调用 | A | 同上 |
| `light_query`（轻量查询） | 按 `search` 过滤的 `list_sources` 摘要、`get_source` 单源、小结果容器列表 | A | 结果体量小、截断风险低 |
| `bulk_check`（批检全量回执） | `check_source` 整批回执与全量解析 | B | 回执大，须全量进判定口径 |
| `debug_trace`（逐源调试日志） | `debug_source` 逐步日志全量解析 | B | 阶段信息截断即失真 |
| `bulk_matrix`（逐源精确覆盖矩阵） | 全量逐源判定矩阵与报告聚合 | B | 行级精确性要求 |
| `web_bulk_read` / `state_writeback`（全量读取与保态写回） | Web `/getBookSources`、`/saveBookSources` | B | 连接器无 Web 全量接口；脚本无会话载荷上限 |
| 未知/未声明类别 | — | B | 保守默认脚本通道，不冒进 |

**截断/不稳定切换（硬约束）**：通道 A 调用出现返回体截断（如容器列表/阶段信息超会话单次展示上限被落盘截断）、连续超时或报错时，立即按 `channel_call_mode(kind, truncated=True)` 切换通道 B 重取该调用，并在报告/日志留痕「A 截断 → B 重取」；不得把被截断的通道 A 结果当作完整判定输入。

## 3. 判定口径

本节是本技能的唯一权威口径定义，后续章节只引用不重述。

### 3.1 五链路定义

| 链路 | 含义 | 判定通道 |
|---|---|---|
| 搜索 search | 关键词搜索能返回真实书单条目 | MCP `check_source` / `debug_source` |
| 详情 detail | 详情页字段（书名、作者、分类等）可提取 | 同上 |
| 目录 toc | 章节列表可提取且章节数大于 1 | 同上 |
| 正文 content | 章节正文可提取且非空、非登录/验证页 | 同上 |
| 规则 rules | JS 语法、正则、选择器、JSONPath 与规则结构无确定性错误 | 静态检查（`doctor_lint.py`） |

### 3.2 有效与失效的判定

- **失效书源**：搜索、详情、目录、正文中任意一项失效；或规则链存在确定性错误导致上述链路不可用；或网络不可达。
- **有效书源**：搜索、详情、目录、正文全部正常。**发现规则为空或发现失效但四链路正常的书源仍属有效书源**，不计入失效、不删除、不纳入精修集合。
- **未判定（UNJUDGED）**：批量校验整批超时、批次未返回该源、或链路状态缺失，**不得当作有效也不得当作失效**，须重试或转人工复核。
- 该口径由 `doctor_common.judge_source_status()` 唯一实现，并有回归用例覆盖。

### 3.3 三类归因与处置

| 归因 | 处置 |
|---|---|
| 规则/JS/正则缺陷（可确定性修补） | 自动精修 → 真机复验通过后回写覆盖 |
| 访问控制/挑战页/限流/登录墙（`blocked=true`） | 立即停手：不生成候选、不探测入口变体、不绕过，只归档证据 |
| 站点 API 错误码、改版、死链 | 不可自动修：精修失败后按授权从手机端删除或列入人工清单 |
| 瞬时波动（超时、网络抖动、单次连通失败、别名 URL） | 不离线判死：交真机四链路裁决；批次超时或未返回记为 UNJUDGED |

故障域分层归因（`fault_domain`）：`network` / `site` / `auth` / `limit` / `engine` / `rule` / `channel` / `unknown`，由 `doctor_diagnose.fault_domain()` 唯一实现并写入诊断与报告。

## 4. 六步闭环

| 步 | 脚本 | 输入 | 输出 |
|---|---|---|---|
| 0 预检 | `doctor_probe.py` | 配置文件或环境变量 | 双服务可达性结论与排查提示 |
| 1 预筛 | `doctor_prefilter.py` | 书源 JSON 或 `--from-web` | `prefilter.json`（DEAD_SITE / STRUCT_INVALID / NEED_CHECK / SKIPPED_PRIVATE + 每源 probe_bucket、waf_suspected、charset_hint） |
| 2 静态规则链 | `doctor_lint.py` | 书源 JSON | `lint.json`（error / warning 明细 + 可修规则标记 + URL 字段 XPath 检查） |
| 3 真机五链路 | `doctor_check.py` | `prefilter.json` + `lint.json` | `check_result.json`（五链路状态 + VALID / INVALID / UNJUDGED / SKIPPED 判定） |
| 4 逐源诊断 | `doctor_diagnose.py` | `check_result.json`（+ 可选 `--sources --include-discover-failed`） | `diagnose.json`（失败阶段、错误类别、亚型、故障域、阻断停手标记、出错源码行） |
| 4.5 浏览器取证（可选） | `browser_probe.py`、`browser_candidates.py` | `--mode detect` 探测；`--mode drive --sources --diagnose` 取证；`--mode consume` 本地归一并派生规则候选 | `browser_evidence.json`（渲染类型/DOM 统计/原始响应特征 + `candidates` / `preflight`；仅证据与候选，不裁决） |
| 5 自动精修 | `doctor_fix.py` | `diagnose.json` + 基线源（+ 可选 `--browser-evidence`，+ `--fix-explore`） | `fix_result.json`（精修成功集合 + 每次尝试记录 + 失败分类） |
| 6 回写与报告 | `doctor_writeback.py`、`doctor_report.py` | `fix_result.json` + `check_result.json`（+ 批检前基线快照） | `writeback.json`、`report.json`、`report.md` |

**一键编排（推荐入口）**：`doctor_pipeline.py --run-dir <目录> --from-web`（或 `--sources 书源.json`）按序串起核心七步（0 至 6），并在启用 `--browser-evidence` 时消费可选 4.5 步浏览器取证产物；产物统一落 run 目录；`--steps` 可只跑子集，`--dry-run` 只打印计划，任一步非零退出即停止。手动分步执行见第 8 节。

精修与回写环节的硬约束：

1. **真机硬门**：任何补丁必须经 `debug_source` 四链路全绿才保留，否则立即回滚原源；`verify_strict` 开启（默认）时日志给出统计还必须满足书籍总数大于 0、章节数大于 1；每源最多 `max_fix_rounds` 个候选。
2. **保态红线**：写回以 Web 实时源为基底，只覆盖补丁指定的技术字段；用户态 6 字段（`enabled`、`enabledExplore`、`customOrder`、`weight`、`respondTime`、`bookSourceGroup`）逐条保留；提供 `--baseline` 批检前快照时先整库恢复这 6 个字段**外加 `bookSourceComment`**（撤销 `check_source` 写入的分组标记、响应耗时与 `// Error:` 注释污染），写回后读回对照基线差异为 0。
3. **删除需显式授权**：`doctor_writeback.py` 默认只产出删除清单；须同时给出 `--delete-failed` 与 `--apply` 才执行删除，且支持 `--delete-allowlist` 限定范围。
4. **未判定不冒充有效**：批次超时或未返回的源记 `UNJUDGED`，不计入通过、不自动删除。

## 5. 脚本索引

全部脚本位于 `scripts/` 目录，纯标准库实现（不需第三方依赖），可用任意 Python 3.8+ 运行；`browser_probe.py` 只在运行时以子进程调用外部浏览器技能 CLI，自身同样纯标准库。

| 脚本 | 作用 | 关键参数 |
|---|---|---|
| `doctor_common.py` | 配置加载、MCP/Web 客户端、服务预检、保态写回、失效口径判定、证据分层、发现入口解析、基线对账与 URL 选项合并 | 库模块 |
| `doctor_probe.py` | 双服务可达性预检（第 0 步） | `--config` |
| `doctor_lint.py` | 第五链路静态校验（字段白名单、类型约束、URL 字段 XPath、replaceRegex 结构、Rhino 边界、浏览器 API、java.* 白名单） | `--in --out [--blocking-only]` |
| `doctor_prefilter.py` | 归一化 + 静态校验 + host 级连通性预筛 + 单次失败不判死 | `--in \| --from-web --out --lint-out` |
| `doctor_check.py` | 真机五链路批量校验 + UNJUDGED 判定 | `--in --out --lint-in [--batch-size --check-timeout --resume]` |
| `doctor_diagnose.py` | 逐源真机诊断（阶段/错误码/亚型/故障域/阻断标记/源码行） | `--in --out [--limit --resume --sources --include-discover-failed]` |
| `browser_probe.py` | 第三观测点：零耦合编排外部 `chrome-devtools` 技能与有头浏览器，探测→取证→消费（仅证据不裁决；`consume` 纯本地） | `--mode detect\|drive\|consume [--sources --diagnose --keyword --out --limit --timeout]` |
| `browser_candidates.py` | 渲染 HTML/JSON 结构驱动候选派生与保守预验（纯标准库，独立无外部技能依赖） | 由 `browser_probe --mode consume` 内部调用 |
| `doctor_fix.py` | 规则自动精修引擎（R1/R2/R3/R4/S1/E1/B1/B2，阻断停手 + 严格复验门） | `--in --sources \| --from-web --out [--fix-explore --only-rules --select --limit --dry-run --resume --max-rounds --browser-evidence]` |
| `doctor_writeback.py` | 回写覆盖 + 基线保态恢复 + 失效源处置 + 终检 | `--fix --check --out [--baseline --delete-failed --apply --delete-allowlist --save-patched]` |
| `doctor_report.py` | 数量守恒与证据链报告（含故障域分布、阻断计数、证据完整率、浏览器取证分布） | `--prefilter --check [--diagnose --fix --browser-evidence] --out [--md]` |
| `doctor_pipeline.py` | 一键编排七步（纯编排，不复制业务逻辑） | `--run-dir (--sources\|--from-web) [--steps all\|… --dry-run --baseline --delete-failed --apply --include-discover-failed --browser-evidence …]` |
| `selftest.py` | 正式回归自检（82 项纯函数用例、不触网） | `[--json]` |

配置优先级（由高到低）：**命令行参数 → 环境变量 → 配置文件 → 本机桥接配置自动发现（候选链见 `doctor_common.BRIDGE_CONFIG_CANDIDATES`）→ 默认值**。环境变量：`LEGADO_MCP_URL`、`LEGADO_MCP_TOKEN`、`LEGADO_MCP_CONFIG`、`LEGADO_WEB_URL`、`LEGADO_WEB_PORT`、`LEGADO_KEYWORD`、`LEGADO_CONFIG`。

可写补丁规则（R1 未判空下标 / R2 JSON 尾逗号 / R3 正则误用 / R4 宽松 exploreUrl 归一 / S1 搜索入口变体 / E1 发现规则复用 / B1 浏览器取证 CSR→webView / B2 浏览器渲染 DOM 派生规则候选）与不可自动修清单见 `references/判定矩阵与失效口径.md`；吸收来源与实现映射见 `references/方法论与生态参考.md`。

## 6. 前置条件

1. 优先确认 WorkBuddy 连接器 `dynamic-mcp` 的 `legado` 分组为 `connected`（通道 A，无需输入凭据）；不可用时退化脚本通道，并按第 2.2 节自动消费本机桥接配置或向用户索要地址与 Bearer Token。
2. 手机端阅读 App 已开启 Web 服务与 MCP 服务，二者端点可达；MCP 端点需 Bearer Token，可由 App 设置查看。
3. Web 端点可显式给出（`--web-url`），未给出时按 MCP 主机 + `web_port` 推导。
4. 运行 `python scripts/selftest.py` 应输出 `SELFTEST: 82/82 PASS`；不通过时不得进入批量执行。
5. 批检前用 Web `/getBookSources` 导出一份全量快照作为 `--baseline`；`check_source` 会给失效源写分组标记与响应耗时，回写阶段用它整库恢复用户态并做终检对照。
6. 第三观测点（可选，非必需）：已安装独立技能 `chrome-devtools` 且本机有可连接的有头浏览器；通过 `browser_probe.py --mode detect` 首次探测，条件不成立自动降级为双通道，不影响本技能任何其他功能。

## 7. 红线与人工确认点

1. **不绕过访问控制**：验证码、登录限制、付费墙、会员权限、DRM、Cloudflare 与浏览器标识校验一律不绕过；命中 `blocked` 立即停手，不生成补丁、不探测入口变体、只归档证据。
2. **不处理正文内容**：本技能只处理书源规则与校验元数据，不抓取、不缓存、不分发小说正文。
3. **不泄露凭据**：Token、Cookie 只从连接器、本机桥接配置、其它配置或环境变量读取，不打印、不落盘、不写入报告。
4. **删除手机端书源属不可逆动作**：必须先跑 `--dry-run` 产出清单并经人工确认，再加 `--apply` 执行。
5. **保态恢复优先**：有 `--baseline` 时先恢复用户态再判差异；无基线时不得声称用户态零差异。
6. **不做静默降级**：通道 A→B 退化、桥接配置自动消费、脚本失败、通道不可达、超时未判定都要如实记录并停止，不得以「看起来通过」替代真机证据；`UNJUDGED` 独立成桶，不得并入有效或失效。
7. **第三观测点不裁决**：`browser_probe.py` 的产物只作证据/候选来源，不得据此判有效或失效、不得跳过真机 `debug_source` 复验；命中 `blocked` 的源不送浏览器探测；浏览器侧同样不绕过登录/验证码/付费墙。
8. **第三观测点零环境副作用**：真值探测不调用会触发 `npm install -g` 的外部 `cli_run.cjs`，改用全局 CLI bin 存在性 + `start.cjs` 实测端口；调试端口须排除 WorkBuddy 自身 Electron 实例，且不回退硬编码 `9223`；纯本地 `consume` 不探测、不启动常驻服务与浏览器。

## 8. 最小可运行示例

一键七步（推荐；`--dry-run` 可先看计划）：

```bash
cd <skill目录>/scripts
python selftest.py

# 校验前快照（回写保态与终检对照）
curl -s "http://<手机IP>:1122/getBookSources" -o run/baseline.json

python doctor_pipeline.py --run-dir run/20261231 --from-web \
    --baseline run/baseline.json --max-rounds 3
```

手动分步（等价）：

```bash
python doctor_prefilter.py --in /path/to/sources.json --out ../run/prefilter.json --lint-out ../run/lint.json
python doctor_check.py --in ../run/prefilter.json --lint-in ../run/lint.json --out ../run/check_result.json
python doctor_diagnose.py --in ../run/check_result.json --out ../run/diagnose.json
# 可选：第三观测点（首次调用先探测；不可用自动优雅降级）
python browser_probe.py --mode detect
python browser_probe.py --mode drive --sources /path/to/sources.json --diagnose ../run/diagnose.json --out ../run/browser_probe
python browser_probe.py --mode consume --out ../run/browser_probe
python doctor_fix.py --in ../run/diagnose.json --sources /path/to/sources.json --out ../run/fix_result.json \
    --browser-evidence ../run/browser_probe/browser_evidence.json
python doctor_writeback.py --fix ../run/fix_result.json --check ../run/check_result.json \
    --baseline ../run/baseline.json --out ../run/writeback.json
python doctor_report.py --prefilter ../run/prefilter.json --check ../run/check_result.json \
    --diagnose ../run/diagnose.json --fix ../run/fix_result.json \
    --browser-evidence ../run/browser_probe/browser_evidence.json --out ../run/report.json --md ../run/report.md
```

只排查不改动：`doctor_fix.py … --dry-run`（只产出候选补丁清单）；只测某几类补丁：`--only-rules R1,R2`。
完整参数说明、断点续跑方式与常见故障处置见 references 目录下的 SOP 执行细则文件。
