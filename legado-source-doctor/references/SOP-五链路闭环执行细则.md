# 五链路闭环执行细则

> 本文件是 `legado-source-doctor` 的执行细则。判定口径以 `SKILL.md` 第 3 节为唯一权威定义，本文件只描述怎么做、怎么判、怎么恢复，不重新定义口径。

## 速查索引

| 场景 | 去哪里 |
|---|---|
| 开始前要确认什么 | `## 1. 执行前置` |
| 每一步命令、产出、判据 | `## 2. 六步执行细则` |
| 任务中断后如何续跑 | `## 3. 断点续跑与并发纪律` |
| 哪些字段不能动、删除如何确认 | `## 4. 保态红线与删除授权` |
| 报告怎么看、数值怎么对 | `## 5. 验收与报告解读` |
| 服务连不上怎么办 | `## 6. 常见外部故障处置` |

## 1. 执行前置

1. 优先核验 WorkBuddy 连接器 `dynamic-mcp` 的 `legado` 分组是否为 `connected`；为 `connected` 时优先经连接器通道完成**轻量查询、探活与编排前可用性确认**，不再索要地址与 Token；**大结果、截断敏感调用**（批检全量回执、逐源调试日志、逐源精确覆盖矩阵、Web 全量读写）一律直接走脚本通道（分派判据唯一实现为 `doctor_common.channel_call_mode()`）。
2. 连接器不可用、调用失败或**返回体截断/响应不稳定**（容器列表或阶段信息被截断）时，按 `channel_call_mode(kind, truncated=True)` 切换脚本通道重取并留痕；运行 `python scripts/doctor_probe.py` 确认 Web 与 MCP 两个服务均可达；不可达时按文末「常见外部故障处置」章节处理。
3. 确认手机端阅读 App 的 Web 服务与 MCP 服务均已开启，App 处于前台。
4. 脚本通道按「命令行 > 环境变量 > 本机桥接配置自动发现（`D:\Tools\MCP_Bridge\dynamic-mcp.json`，存在即消费）> 向用户索要」顺序取得 MCP 端点与 Bearer Token；`--mcp-config` / `LEGADO_MCP_CONFIG` 显式指定时优先于自动发现。通道切换与配置来源须如实留痕。
5. 确认 Web 端点（`--web-url`）；未显式给出时按 MCP 主机加 `web_port` 推导。
6. 运行 `python scripts/selftest.py`，输出 `SELFTEST: 76/76 PASS` 后方可进入批量执行。
7. 用 Web `/getBookSources` 导出批检前全量快照（`baseline.json`），在回写与报告时以 `--baseline` 传入：它既是`check_source` 写入分组标记/响应耗时的恢复来源，也是终检对照基准。

## 2. 六步执行细则

### 2.1 步一 预筛

目的：把输入归一化，剔除书源 URL 不可达/访问失败的源，挑出规则结构非法源，形成待校验集合。

```bash
python doctor_prefilter.py --in sources.json --out run/prefilter.json --lint-out run/lint.json
python doctor_prefilter.py --from-web --out run/prefilter.json --lint-out run/lint.json
# 可选：URL 门控参数（默认 20s×3 轮）
python doctor_prefilter.py --in sources.json --out run/prefilter.json --lint-out run/lint.json \
    --url-gate-timeout 20 --url-gate-retries 3
```

| 产出分类 | 含义 | 后续处置 |
|---|---|---|
| `NEED_CHECK` | 进入校验：书源 URL 可达（2xx 且非挑战页）且无阻断；或别名标签型 URL | 进入五链路校验（`--backend auto` 本地优先），命中阻断即停手 |
| `STRUCT_INVALID` | 静态校验存在 error（规则键缺失、URL 字段误写 XPath、JS 语法错误、正则无法编译、类型错配、Rhino 不支持语法等） | 直接进入自动精修候选 |
| `DEAD_SITE` | 书源 URL 不可达/访问失败：连接层失败、非 2xx、访问控制/挑战页（20s×3 轮复核仍失败） | 按口径直接判失效书源，不再验证、不再精修；不自动删除，按授权处置 |
| `SKIPPED_PRIVATE` | 私网/回环/链路本地/云元数据地址 | 合规排除，不发起抓取 |

去重策略：按 `bookSourceUrl` 去重，保留顺序为「启用 > 注释完整 > 分组多 > 更新时间新」。

附加字段（不改变分类，供精修与人工参考）：`probe_bucket`（`compliance`/`alias`/`blocked`/`dead`/`transient`/`ok`，证据桶）、`url_gate`（`URL_REACHABLE`/`URL_UNREACHABLE_SKIPPED`/`ALIAS_LABEL_SKIPPED`/`PRIVATE_SKIPPED`，门控结论）、`probe_attempts`（URL 门控实际复核轮数）；`waf_suspected`/`waf_marker` 命中挑战页标记（优先查反爬而非改规则）；`charset_hint` 为 GBK/BIG5 等编码提示（S1 的 charset 变体依据）。连通性按 host 归并探测，同域只发一次请求，`host_probe_count` 记录去重后的探测数；URL 门控按 `url_gate_timeout`（默认 20s）最多 `url_gate_retries`（默认 3）轮复核，命中访问控制/挑战页不重试、不绕过。

### 2.2 步二 静态规则链（第五链路）

目的：在触网前把 JS 语法、正则、选择器、JSONPath 与规则结构的确定性缺陷挑出来。

```bash
python doctor_lint.py --in sources.json --out run/lint.json
```

| 检查项 | 级别 | 说明 |
|---|---|---|
| JS 括号/花括号不配平（剥离字符串与注释后判定） | error | 直接导致脚本异常 |
| Rhino 不支持语法（`async`/`await`/`class`/`.then(`/调用处 `...` 展开） | error | 引擎内必报错 |
| 正则字面量被当作除数（`Math.floor(/1000)` 等） | error | Rhino 报「正则表达式文字没有限制」，标记可修 R3 |
| 正则无法编译 | warning | 规则内联正则在 Python 方言下非法（Java 方言可能可用，需人工确认） |
| 规则键缺失（`ruleSearch.bookList`/`name`/`bookUrl`） | error | 搜索链路必然失效 |
| 顶层缺 `bookSourceUrl`/`bookSourceName`/`searchUrl` | error | 无法导入或无法搜索 |
| 类型错配（`header` 写成对象、`concurrentRate` 写成数字） | error | 导入后行为异常 |
| URL 字段误写 XPath（`searchUrl`/`exploreUrl`/`tocUrl`/`nextTocUrl`/`nextContentUrl`） | error | 引擎按地址解析，真机触发 `SelectorParseException`；协议相对地址不误报 |
| `bookUrlPattern`/`sourceRegex` 正则非法 | error | 运行时报错 |
| `replaceRegex` 结构非法（段数不是 2–3、正则为空） | error | 清洗规则不生效 |
| 未判空下标 `X.match(R)[n]` | warning | 标记可修 R1 |
| `JSON.parse` 无容错 | warning | 标记可修 R2 |
| 未知顶层/规则字段、`@attr` 写法可疑、浏览器 API 误用、未知 `java.*`、`.*` 跨行提示 | warning | 人工核对；不阻断真机校验 |
| 缺 `ruleToc` / `ruleContent` | warning | 文件源（`bookSourceType=3`）豁免，改为提示配置 `downloadUrls` |

`lint.json` 的每条 issue 带 `fix_rule`（可选 `R1`/`R2`/`R3`）与汇总 `error_dist`/`warning_dist`；error 决定该源在预筛进入 `STRUCT_INVALID`。

### 2.3 步三 五链路校验

目的：判定搜索、详情、目录、正文，并合并静态规则链结果。默认 `--backend auto`：能力满足的源走本地复刻（不占用 MCP 单通道），能力不足的源自动回退手机端 MCP。

```bash
python doctor_check.py --in run/prefilter.json --lint-in run/lint.json --out run/check_result.json
# 方案 A′：本地优先 + 审计四件套（需 --sources 提供源规则；--audit-dir 缺省与 --out 同目录）
python doctor_check.py --in run/prefilter.json --lint-in run/lint.json \
    --sources sources.json --out run/check_result.json --backend auto --audit-dir run/audit
python doctor_check.py --in run/prefilter.json --lint-in run/lint.json \
    --sources sources.json --out run/check_result.json --backend local --workers 8
```

本地能力分级与回退（`doctor_backend.local_capability()`）：`LOCAL_OK`（纯声明式规则）→ `LOCAL_JS_OK`（含 JS，Node 沙箱可执行）→ `NEEDS_WEBVIEW`（webView 渲染）→ `NEEDS_APP`（登录态/`java.ajax` 等网络 API/`@xpath:`/多级规则列表/无 Node）。`auto` 下前三者以外有 MCP 通道即回退，无通道记 `unavailable`（UNJUDGED，不冒充有效）。审计产物：`local_capabilities.json`、`fallback_plan.json`、`local_gaps.json`、`consistency_report.json`。

约束与处置：

1. 单批不超过 `batch_size`（App 硬上限 50），批次之间串行；本地后端按 `--workers` 并发（同 host 限速 0.2s，单请求 20s×3 轮）。
2. `check_source` 对 `urls` 中不存在的源会整批原子报错「未找到源:」，脚本自动剔除该源后重试本批。
3. 校验期 `debug_source` 与 `eval_js` 报忙，不得并发调用（本地后端不受此限）。
4. 整批超时按 `check_timeout` 控制；超时的批次记为未判定，进入退避重试队列。
5. 批检未返回（被丢弃或未轮到）的 `NEED_CHECK` 源一律记 `UNJUDGED`，**不得默认判有效**；`UNJUDGED` 在报告中独立成桶，既不自动删除也不计入通过。
6. 预筛 `DEAD_SITE`（书源 URL 不可达/访问失败）直接判失效书源，不进入校验与诊断，不生成精修候选。

### 2.4 步四 逐源诊断

目的：定位失败阶段、错误类别与出错源码行，为自动精修提供定点目标。

```bash
python doctor_diagnose.py --in run/check_result.json --out run/diagnose.json
# 方案 A′：本地优先诊断（需 --sources；--golden 触发一致率安全阀）
python doctor_diagnose.py --in run/check_result.json --sources sources.json \
    --out run/diagnose.json --backend auto --golden golden_sources.json
# 可选：把「仅发现失效但四链路正常」的有效源也按发现阶段诊断（默认不改 VALID 口径）
python doctor_diagnose.py --in run/check_result.json --sources sources.json \
    --include-discover-failed --out run/diagnose_discover.json
```

一致率安全阀：`--golden` 给出黄金样本（书源数组或 `[{url, source}]`）时，对每个样本同时跑本地与 MCP 诊断，比较四链路结论；一致率低于 90% 置 `safe_mode`，后续源全部降级回 MCP 并写入 `consistency_report.json`。

### 2.4.1 可选第三观测点（浏览器取证）

外部浏览器技能独立存在，本技能以零耦合方式编排、只消费其产物；首次调用先探测一次，
技能未安装或无有头浏览器时打印 `BROWSER_PROBE_UNAVAILABLE` 并优雅降级（退出码 0）：

```bash
python browser_probe.py --mode detect
python browser_probe.py --mode drive --sources sources.json --diagnose run/diagnose.json \
    --keyword 测试 --out run/browser_probe
python browser_probe.py --mode consume --out run/browser_probe
```

- `detect`：探测外部技能安装位置（约定位置，可由环境变量 `CHROME_DEVTOOLS_SKILL_DIR` 覆盖）、
  CLI 入口与有头浏览器调试端口（排除 Electron/WorkBuddy 实例；端口探不到时以全局 CLI bin +
  `start.cjs` 实测裁决，不调用会自动安装全局包的 `cli_run.cjs`，不回退硬编码 `9223`）。
- `drive`：跳过 `blocked` 源；搜索阶段源实测搜索地址，其余源实测首个发现入口；
  产物 `<out>/<slug>.json`（名称短前缀 + 主键短哈希防同名覆盖）与 `manifest.json`
  （渲染 DOM 链接数、DOM 容器、原始响应锚点数、原始响应样本 2000 与 HTML 截取 90000）。
- `consume`：纯本地执行（不探测、不启动常驻服务与浏览器），归一为 `<out>/browser_evidence.json`
  （`items` + `by_url`），经内置 `browser_candidates.py` 派生 `candidates` / `preflight`，
  只作证据与候选来源，**不判定有效/失效**；用于 `doctor_fix.py --browser-evidence` 的
  B1 CSR→`webView`、B2 规则候选与报告展示。

### 2.5 步五 自动精修

目的：对失效源按诊断分派确定性补丁，逐个真机复验，零退化保留。

```bash
python doctor_fix.py --in run/diagnose.json --sources sources.json --out run/fix_result.json
python doctor_fix.py --in run/diagnose.json --from-web --out run/fix_result.json --max-rounds 3
python doctor_fix.py --in run/diagnose.json --sources sources.json --out run/fix_preview.json --dry-run
```

硬门：补丁必须经 `debug_source` 四链路全绿才保留，否则立即回滚原源；`verify_strict` 开启（默认）时，日志
若给出 `◇书籍总数` 与 `◇目录总数`，还须满足书籍总数 > 0、章节数 > 1；每源最多 `max_fix_rounds` 个候选。

候选生成按诊断结果分派：`R1`（NULL_ACCESS 且源码行含 `.match(`）、`R2`（JSON_SYNTAX 且涉及 `JSON.parse`）、
`R3`（REGEX_DIV_TYPO）、`R4`（`EXPLORE_URL_JSON_SYNTAX`：宽松 JSON `exploreUrl` 归一为严格 JSON，按 `标题::入口` 复验）、
`S1`（搜索阶段 EMPTY_RESULT，按「相对地址补全 → charset 变体 → 常见搜索路径」给出多变体）、
`B1`（浏览器取证 `render_kind=csr` 且目标为搜索页时，为 `searchUrl` 合并 `{"webView":true}`）、
`B2`（`browser_candidates.py` 从渲染 JSON/JSONP 或 HTML 派生结构规则，按证据 `target_kind` 写入
`ruleSearch` 或 `ruleExplore`；预验仅剔确定差，最多 3 个候选，全部经真机四链路裁决）。
常用开关：`--only-rules R1,R2` 限定规则；`--select <url子串>` 聚焦少量源；`--limit N`；`--dry-run` 只落候选不推真机；
`--resume` 跳过输出中已成功的源；`--browser-evidence <browser_evidence.json>` 消费第三观测点证据；
配置 `search_probe=true` 时先 HTTP 探测候选搜索地址再推送。

发现规则缺失不进入本步（按 `SKILL.md` 第 3 节口径仍属有效书源）；加 `--fix-explore` 时才尝试结构补全，且补全结果同样要过四链路硬门。

测试过程纪律（非代码可修项，前轮实测暴露）：夹具只破坏目标阶段，前置链路须使用宿主原生可用规则；
回收测试源只按基线主键白名单删除（写回会改分组标签，禁止按标签清理）；对账须以晚于并行写入的
最新权威快照为准，并忽略 `respondTime` 等运行期自动指标（`baseline_diff`）。

### 2.6 步六 回写与报告

```bash
python doctor_writeback.py --fix run/fix_result.json --check run/check_result.json \
    --baseline run/baseline.json --out run/writeback.json
python doctor_report.py --prefilter run/prefilter.json --check run/check_result.json \
    --diagnose run/diagnose.json --fix run/fix_result.json --out run/report.json --md run/report.md
```

回写动作（`build_writeback_payload`）：以 Web 实时源为基底，先按 `--baseline` 把 6 个用户态字段与 `bookSourceComment` 整库恢复为批检前快照值（撤销 `check_source` 写入的分组标记、响应耗时与 `// Error:` 错误注释），再只覆盖补丁指定的技术字段，最后 `POST /saveBookSources` 批量写回；写回后重新读取全量源对照基线核对用户态差异数（应为 0）与真实变更源数。删除失效源走 `POST /deleteBookSources`，请求体是 **BookSource 对象数组**（`[{"bookSourceUrl": "..."}]`，字符串数组会被 Gson 拒绝）。

### 2.7 一键编排（可选）

以上六步可用 `doctor_pipeline.py` 串起，等价于按序调用各脚本，产物同落一个 run 目录：

```bash
python doctor_pipeline.py --run-dir run/20261231 --from-web --baseline run/baseline.json --max-rounds 3
python doctor_pipeline.py --run-dir run/x --sources sources.json --steps prefilter,check,diagnose,fix,report
python doctor_pipeline.py --run-dir run/x --from-web --dry-run     # 只打印计划
```

`--steps` 取 `all`（默认七步）或逗号子集；`--delete-failed` 与 `--apply` 同时给出才会在回写步真正删除；任一步非零退出即停，计划会写入 `plan.json`。方案 A′ 开关（`--backend auto|local|mcp`、`--audit-dir`、`--workers`、`--golden`）按步骤白名单透传：`--backend/--audit-dir/--sources/--workers` 只进 `check`，`--backend/--audit-dir/--golden/--sources` 只进 `diagnose`，不广播到 prefilter/fix/writeback。

## 3. 断点续跑与并发纪律

| 阶段 | 检查点 | 续跑方式 |
|---|---|---|
| 五链路校验 | `check_result.json.jsonl` | 加 `--resume`，已完成的批次不再重复 |
| 逐源诊断 | `diagnose.json` | 加 `--resume` |
| 自动精修 | 无内置检查点 | 加 `--resume` 跳过 `fix_result.json` 中已成功/已尝试的源 |

并发纪律：同一台手机同一时刻只允许一个 MCP 通道任务；`check_source`、`debug_source`、`eval_js` 三者互斥。

## 4. 保态红线与删除授权

1. 用户态 6 字段（`enabled`、`enabledExplore`、`customOrder`、`weight`、`respondTime`、`bookSourceGroup`）在回写中逐条保留；终检差异数必须为 0。
2. 校验服务会为失效源写入分组标记、`respondTime` 与 `// Error:` 开头的 `bookSourceComment`，属预期副作用；`--baseline` 快照统一恢复时一并还原这 6 个字段与 `bookSourceComment`，避免污染用户分组与注释。
3. 删除手机端书源不可逆，须分两步：先 `--delete-failed` 不加 `--apply` 产出清单，人工核对后加 `--apply` 执行；`--delete-allowlist` 可把删除范围收敛到已确认清单。
4. 报告与产物不写入明文 Token、Cookie 与正文内容。

## 5. 验收与报告解读

`report.json` 的数量守恒等式：

```text
输入总数 = 有效书源 + 合规排除 + 未判定 + 站点不可达 + 精修成功 + 精修失败
```

| 字段 | 判据 |
|---|---|
| `valid_total` | 搜索、详情、目录、正文全正常（含仅发现失效者） |
| `valid_discover_only` | 其中仅发现规则失效者，不计失效 |
| `unjudged_total` | 整批超时或批次未返回，须重试或转人工 |
| `fixed_verified` | 真机四链路复验通过（严格门另要求书籍数>0、章节数>1）并已回写 |
| `unfixed_invalid` | 精修失败，须按授权处置或转人工 |
| `unfixed_by_code` | 未修复项按「阶段/错误码」聚合，用于判断是规则问题还是站点问题 |
| `evidence_complete_ratio` | 证据链完整率（阶段+错误码+判定三项齐全的占比，应为 1.0） |
| `conservation.balanced` | 等式成立为 `true` |

证据链要求：每个失效或修复项具备「失败阶段、错误类别、原始规则、修复后规则、真机复验结果」五项记录，缺项即视为未完成。

## 6. 常见外部故障处置

| 现象 | 归因 | 处置 |
|---|---|---|
| 连接器 `legado` 分组 `failed`，或调用报 `group must be equal to allowed values`（枚举冻结） | 连接器未接入/远端初始化失败，或动态工具层枚举未刷新（分组已连接但工具层不可达） | 优先重连刷新连接器枚举；否则按退化链走脚本通道，确认 `D:\Tools\MCP_Bridge\dynamic-mcp.json` 是否存在（存在即自动消费），并如实记录实际通道与退化原因 |
| 通道 A 返回体截断/响应不稳定（容器列表、阶段信息被截断，或连续超时报错） | 结果体量超过会话单次展示上限，或连接器通道瞬时不稳 | 按 `channel_call_mode(kind, truncated=True)` 立即切换脚本通道重取该调用，留痕「A 截断 → B 重取」；不得把截断结果当完整判定输入 |
| 脚本报「未配置 MCP 端点」 | 脚本通道未设置端点与 Token，且本机桥接配置不存在 | 向用户索要地址与 Bearer Token，不臆造、不猜测 |
| 预检报 Web/MCP 均不可达（连接被拒绝） | App 服务未开启、App 被系统回收、设备不在同一局域网、地址或端口变更 | 打开 App 与两个服务，核对局域网 IP 与端口，重跑 `doctor_probe.py` |
| 全量读取时连接被远端关闭 | 大集合下 App 端瞬时断连 | 客户端已内置三次退避重试；仍失败则分批读取或降低频率重试 |
| `check_source` 报「未找到源:xxx」 | 该源不在 App 库中（主键带锚点或已删除） | 脚本自动剔除该源并重试本批；如需批量同步先经 Web 导入 |
| `check_source` 报「调试通道占用中」 | 与 `debug_source`/`eval_js` 并发 | 串行执行，避免同机多任务 |
| 批检整批超时 | 单源慢导致整批超预算 | 调小 `batch_size` 或调大 `check_timeout`；超时批次记为未判定并退避重试 |
| 精修后四链路仍不通过 | 站点侧改版或接口变更，非规则问题 | 归入未修复清单，转逐站逆向或按授权处置 |
