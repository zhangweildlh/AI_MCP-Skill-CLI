# 发现链路执行细则

> 本文件是 `legado-explore-fixer` 的阶段细则。判定口径以 `SKILL.md` 第 4 节为唯一权威定义，容器判据以 `references/容器准入剔除与五层判据.md` 为唯一权威定义，本文件只描述怎么做、怎么判、怎么恢复。

## 速查索引

| 场景 | 章节 |
|---|---|
| 手机端操作前的离线静态体检 | `### 2.0 阶段 0- 静态校验` |
| 每阶段的命令、产出与验证信号 | `### 2.1` 至 `### 2.7` |
| 数量守恒汇总报告 | `### 2.8 阶段 6- 报告` |
| 一键编排与写操作开关 | `### 2.9 编排` |
| 既有容器的复测、诊断与修复 | `## 3. 维护段` |
| 长任务怎么跑、断点在哪 | `## 4. 长任务与断点续跑` |
| 常见失败怎么处置 | `## 5. 常见失败处置` |

## 1. 环境与前置

| 项 | 要求 |
|---|---|
| Python | 当前解释器即可，脚本只依赖标准库 |
| 端点与凭据 | 环境变量 `LEGADO_MCP_URL` 与 `LEGADO_MCP_TOKEN`（最高优先），或自动探测桥接配置（首位 `D:\Tools\MCP_Bridge\dynamic-mcp.json`，存在即读；详见 `SKILL.md` §6.2 双通道裁决） |
| Web 服务 | 基地址由 MCP 端点推导主机加端口（`LEGADO_WEB_PORT` 覆盖，默认 1122）；`--web-url` 优先级最高 |
| 手机端 | App 须在前台运行，否则前台服务可能被系统拒绝启动 |
| 工作目录 | 脚本与产物同目录；中间产物写入 `_work/`，可随时清理后重跑 |
| 离线自检 | `python selftest.py` 无需手机端在线即可锁定核心契约 |
| 离线静态校验 | `python explore_lint.py --file "<权威书源.json>" --out _work/lint.json`，先于一切手机端实测 |
| 备份 | 写回书源文件前先生成 `*.bak-<时间戳>` |

参数查证方式：执行 `python <脚本名>.py --help`。

## 2. 阶段 0- 至 6- 与编排

### 2.0 阶段 0- 静态校验（离线）

手机端实测前先离线体检发现链路，把格式缺陷、字段缺陷、JS 不可执行三类问题拦在实测之前。

```bash
python explore_lint.py --file "<权威书源.json>" --out _work/lint.json
```

校验面：分类入口三格式（JSON 数组 / 多行 `标题::URL` / 脚本）与解析漂移、分类项缺地址或重复或 `javascript:` 协议、`ruleExplore` 字段白名单（只认 10 个发现规则字段，其余字段引擎忽略）与值类型、`bookList` 必填与 `-` 前缀误用、`##` 段数（2/3/4 段）与空正则、连接符空分支、规则前缀、`{{ }}` 配平、Rhino 不支持语法（错误）、`java.*` 非白名单与浏览器 API 误用（告警）。

验证信号：`LINT:` 给出源数、错误数、告警数；`ERROR_DIST` 与 `WARNING_DIST` 给出类型分布。错误清零后才进入阶段 1；告警记录进报告，不阻塞实测。

### 2.1 阶段 0 来源确认

来源由用户显式指定；未指定时先询问，不自行假设。优先级为实时枚举高于用户指定 JSON 文件。

```bash
python collect_sources.py --source json --file "<权威书源.json>" --out _work/sources.json
python web_consistency.py --file "<权威书源.json>" --out _work/web_sources.json --json-out _work/consistency.json
```

验证信号：来源计数输出，每源含名称、主键、启用开关、分类入口与发现规则；一致性核验不一致时退出码为 2 并给出差异清单。

筛查口径：`source_classify.py` 默认 `--profile explore`（发现链路口径），仅以 `exploreUrl`/`ruleExplore` 判完整性，硬性缺陷为 `EXPLORE_DISABLED` / `EXPLORE_EMPTY` / `EXPLORE_FORMAT_FAIL` / `RULE_INVALID`；需要按全链路旧口径复核时显式传 `--profile search`。非 http(s) 主键单列 `PK_NON_HTTP`，不进删除集合。

### 2.2 阶段 1 全量检测

对每源取分类入口，用真机调试的发现入口实测书籍总数。

```bash
python -u detect.py --in _work/sources.json --out _work/detect_result.json --timeout 40 \
    --checkpoint-every 20 --max-seconds 3600
```

检测器必须支持分类入口的三种格式：JSON 数组、多行 `标题::URL`、脚本动态生成；并做 URL 归一化（`<a,b,c>` 候选项按当前页码取第 1 项，首项可为空、页码占位符替换、相对路径转绝对、前导冒号去除）。长跑中断后加 `--resume` 可跳过 `--out` 中已完成的 URL 续跑。

判定归一：日志按 `classify_detect_log` 归为四个分桶——通过、失败、无可用入口、未判定。拿不到「书籍总数」一律记未判定（`NO_RESULT` / `TOOL_ERROR`），不得当成空列表或失败；只有拿到「书籍总数」且为 0 才算规则失效。

验证信号：`SUMMARY` / `BUCKETS` / `REASONS` / `FORMATS` 四行分别给出状态与分桶、根因分布、分类入口格式识别计数；无入口计数应接近 0，明显偏高说明解析器有缺陷，须先修解析器再继续。

### 2.3 阶段 2 多入口复测

```bash
python -u retry_focused.py --in _work/detect_result.json --sources _work/sources.json \
    --out _work/retry_focused.json --max-entries 4 --timeout 25 --checkpoint-every 10 --max-seconds 3600
```

聚焦分流：网络重置、空下载链接、错误页、缺协议与站点防护拦截（`WAF_BLOCK`）属站点侧不可修，直接跳过复测；无入口可测者不进入复测；复测命中限流（`RATE_LIMITED`）即终止该源后续入口。

入口排序：候选入口按启发式重排后截断至 `--max-entries`——标题含分类、排行、全部、列表、最新、书库、完本者优先，URL 含 list、category、sort、rank、class、booklist、top 者优先，首页、功能页噪声标题（签到/登录/收藏/充值等）与接口/静态资源类地址（`/api/`、`.json` 等）靠后；排序稳定，不改变候选集合。

验证信号：输出入口重排通过数与仍失败数，`RETRY_FOCUSED_REASONS` 给出复测根因分布；前者进入写回清单，后者按投入产出比决定是否进入阶段 3。

### 2.4 阶段 3 DOM 逆向与真机精修

```bash
python -u probe_dom.py --in _work/retry_focused.json --sources _work/sources.json \
    --out _work/candidates.json --checkpoint-every 10 --max-seconds 3600
python -u refine.py --in _work/candidates.json --sources _work/sources.json \
    --out _work/refine_result.json --timeout 35 --checkpoint-every 10 --max-seconds 3600
```

探测脚本在 App 的 JS 环境抓取分类页并做页面体检：识别 HTML / JSON / JSONP / 空响应与站点防护页，统计类名频次、链接数量、href 路径模式与重复块级容器，自动派生候选发现规则（HTML 结构候选与 `@json:` 候选双通道）；派生候选先经离线迷你引擎 `rule_sim.py` 预验（条目数、好链占比、书名像样度质量门），「确定差」候选不出探测阶段；App 抓取失败时降级为本机直探（按入口选项段发 method/body/headers 请求，移动 UA 兜底、只产候选）。只输出结构与规则，不摘录任何书名或正文。精修脚本逐候选写入实时源并实测：候选按预验结果稳定重排（确定差候选剔除），派生为空时注入 `ruleSearch` 同构候选（发现页与搜索结果页常为同一套模板）；阈值 `--min-books`（默认 1 本）达标才采用，`--best-of N` 凑齐 N 个达标候选后择优；只处理指定源用 `--only-url`，只看候选池不写手机端用 `--dry-run`。全部失败时回滚原规则并读回核验复原，回滚失败或用户态出现差异时以非零退出码终止。

允许人工补充候选：编辑 `candidates.json` 中对应源的附加候选字段后重跑精修；补充内容仍须结构驱动，不针对特定书源。

失败根因速查：网络重置或连接错误属站点侧不可修；错误页、无链接、下载链接为空属需登录或论坛页；列表有数量但书名为空说明选择器抓错元素；提示缺协议说明规则内 URL 拼接缺协议；命中人机验证、验证码或防护页记 `WAF_BLOCK`，不进入逆向与精修。

### 2.4.1 浏览器取证通道（第三观测点，外部技能编排）

App 抓取失败/空壳/CSR 疑似时，可启用本地有头浏览器作第三观测点（先死因归类后修复，避免在错误通道空转）：

```bash
python browser_probe.py --mode detect
python browser_probe.py --mode drive --sources _work/sources.json --detect _work/detect_result.json --out _work/browser_probe --limit 20
python browser_probe.py --mode consume --out _work/browser_probe
python merge_browser_candidates.py --in _work/candidates.json \
    --browser _work/browser_probe/candidates_from_browser.json --out _work/candidates_merged.json
# 精修消费合并后的候选池：
python refine.py --in _work/candidates_merged.json --sources _work/sources.json --out _work/refine_result.json
```

一键编排闭环：`explore_pipeline.py --browser-drive --browser-limit 20`（或已有证据时用
`--browser-evidence _work/browser_probe/candidates_from_browser.json`）；可选步骤
`browser_drive → browser → browser_merge` 默认关闭，只在显式启用时插入 `probe` 与 `refine` 之间。

- 探测不成立（宿主环境未装 chrome-devtools 技能或无可连接的有头浏览器）时输出 `BROWSER_PROBE_UNAVAILABLE` 并以退出码 0 结束——优雅降级，其余链路不受影响；成立时输出 `BROWSER_PROBE_READY`。端口判定排除 WorkBuddy 自身 Electron；真值探测不调用自动全局安装的 `cli_run.cjs`，daemon 不回退硬编码 `9223`。
- 取证目标排除 PASS 源及命中 `WAF_BLOCK` / `LOGIN_REQUIRED` / 付费墙 / 错误页的源；渲染页二次命中拦截/鉴权标记记 `compliance_blocked=true` 且不派生候选。产物键为「名称短前缀 + 主键短哈希」防同名覆盖，`--limit` 控制批量规模。
- 取证产物（渲染 DOM 统计、原始响应特征、`render_kind`）用于**死因归类**：登录重定向=鉴权类归档、502/域名停放=站点侧不可修、原始 HTML 无结构而渲染 DOM 有结构=CSR（入口追加 `webView` 选项修复通道）。
- `consume` 纯本地执行（不启动常驻服务与浏览器），每源最多 3 个候选；`candidates_from_browser.json` 经 `merge_browser_candidates.py` 按 `url` 并入 `extra_candidates` 后交 `refine.py` 实测。浏览器侧结论属候选，App 真机 `debug_source` 仍是唯一裁决。
- 合规红线：登录墙/验证码不绕过。

### 2.5 阶段 4 写回权威文件

```bash
python apply_to_file.py --file "<权威书源.json>" --retry _work/retry_focused.json \
    --refine _work/refine_result.json --backup --out "<权威书源.json>"
```

只改技术字段：分类入口顺序、发现规则、确有需要的 URL 边界；不动分组、启用开关、排序与权重等用户态字段；主键是容器引用依据，带锚点或缺协议不影响发现实测时不擅自改主键，只记录结论。发现规则落盘前过白名单清洗（`sanitize_rule`），只保留 10 个发现规则字段；分类入口重排只在可安全改写 `exploreUrl` 时进行，脚本型入口保持不动并记入台账。

写盘契约：先写临时文件再原子替换，写后回读核验与内存结果一致；`--dry-run` 只出变更台账不落盘；`--ledger` 落结构化变更台账（含类型、源、书籍数、丢弃字段、入口变更与跳过原因）。

验证信号：输出变更条数；`RELOAD_MATCH` 为真；文件完整性核验通过（源数、发现开关为假的数量、URL 含空格数、非 http(s) 主键数、重复主键数）与写前一致或差异可解释。

### 2.6 阶段 5 同步与容器维护

```bash
python -u sync_via_web.py --file "<权威书源.json>" --dry-run \
    --refine _work/refine_result.json --retry _work/retry_focused.json --out _work/sync_preview.json
# 确认后追加 --only-changed 执行；--all 才做全量覆盖
python -u url_connectivity.py --in _work/sources.json --out _work/connectivity_result.json --workers 16 --timeout 10
python -u analyze_coverage.py --file "<权威书源.json>" --detect _work/detect_result.json \
    --retry _work/retry_focused.json --group "<目标容器分组名>" --out _work/container_coverage.json
python -u append_verified.py --detect _work/detect_result.json --retry _work/retry_focused.json \
    --connectivity _work/connectivity_result.json --group "<目标容器分组名>" \
    --batch-size 50 --dry-run --out _work/append_preview.json
```

同步要点：Web 批量写回不保留用户态字段，必须以实时源为基底只覆盖技术字段，写回后逐源读回核对用户态 6 字段不变；若技术字段与手机端实时态本就一致（精修阶段已写入），输出「无字段差异」属正常成功信号。

容器追加要点：目标分组名必须显式传入，否则分组丢失；单批不超过 50；严格模式下无效源整批零写入并二分拆批定位；列表被截断时禁止清空重建，追加是唯一安全路径。

编排等价：上述命令在 `explore_pipeline.py` 中对应 `sync` / `connectivity` / `coverage` / `append` 步骤，默认仍只出预览，须 `--apply-sync` / `--apply-append` 才写手机端。

### 2.7 阶段 6 三层终检

```bash
python -u verify_dual.py --file "<权威书源.json>" --detect _work/detect_result.json \
    --retry _work/retry_focused.json --append-result _work/append_verified.json \
    --container-group "<目标容器分组名>" --content-check --out _work/verify_dual_result.json
```

内容层抽检参数不可省略，否则只做文件与容器结构核验。书源分组与容器分组是两个不同维度，多分组场景分别传参。容器计数一律取列表首行总数，不解析被截断的 JSON。

三层判定为合取：文件层（字段一致）、容器层（目标分组存在且源在册）、内容层（抽检样本有书）。底层样本拿不到书籍总数时记「未判定」，既不记失败也不记通过，原因写入 `verdict_reasons` 并随 `FINAL_VERDICT` 一并输出；不通过时退出码为 4。

交付形态：输出单一权威结论（通过率、修复数、站点侧不可修清单），不并列多版本。

### 2.8 阶段 6- 报告（数量守恒）

```bash
python explore_report.py --sources _work/sources.json --detect _work/detect_result.json \
    --retry _work/retry_focused.json --refine _work/refine_result.json \
    --append _work/append_result.json --verify _work/verify_dual_result.json \
    --diagnosis _work/container_diagnosis.json --out _work/report.json --md _work/report.md
```

报告汇总数量守恒式、检测分桶与根因、复测通过数、精修与回滚、容器追加准入、三层终检与容器诊断，并给出证据链完整率；`--md` 产出 8 节交付稿。

验证信号：`CONSERVATION` 的 `balanced` 为真，即 书源总数 = 通过 + 规则失效 + 无可用入口 + 未判定 + 未检测；不守恒说明上游中间产物不是同一批源或有缺失，先补齐再交付，不得手工凑数。

### 2.9 编排（一键串行，fail-fast）

```bash
# 先看 14 步计划，不触发任何手机端写操作
python explore_pipeline.py --file "<权威书源.json>" --group "<目标容器分组名>" --run-dir _work --dry-run
# 只跑前段：采集 → 校验 → 检测 → 复测 → 探测 → 精修 → 写回文件
python explore_pipeline.py --file "<权威书源.json>" --group "<目标容器分组名>" \
    --run-dir _work --steps collect,lint,consistency,detect,retry,probe,refine,apply
# 确认预览后再放开写开关
python explore_pipeline.py --file "<权威书源.json>" --group "<目标容器分组名>" \
    --run-dir _work --apply-sync --apply-append
```

步骤固定顺序：collect → lint → consistency → detect → retry → probe → refine → apply → sync → connectivity → coverage → append → verify → report。每步直接调用本技能既有权威脚本，不改脚本内部逻辑；计划落 `plan.json` 可复核。写开关：`apply` 写本地文件（带备份），`sync` 与 `append` 默认预览、须 `--apply-sync` / `--apply-append` 才写手机端。非零退出即停并报 `PIPELINE_STOP: <step> exit=<code>`，已完成产物保留，可用 `--steps` 从该步骤继续。

## 3. 维护段

### 3.1 既有容器复测与失效剔除

```bash
python -u prune_dead_containers.py --file "<权威书源.json>" --detect _work/detect_result.json \
    --retry _work/retry_focused.json --connectivity _work/connectivity_result.json \
    --container-group "<目标容器分组名>" --recheck-live --rounds 2 --dry-run --out _work/prune_preview.json
```

保护集优先；非 http(s) 主键排除在查询范围外；执行后核对容器总数增量与预期一致，并重跑阶段 6 终检确认通过源覆盖率不下降。稳定性门：仅 HTTP 404/410 或连续 `--rounds` 轮 `STABLE_DEAD` 才进入删除清单，超时与证据不足一律保留。

破坏性门：不加 `--dry-run` 时脚本只落预览并报 `NEEDS_ALLOW_DESTRUCTIVE`，必须同时显式给 `--apply --allow-destructive` 才真正删除；`--dry-run` 与 `--apply` 互斥。本脚本不查询书源状态，不下 `SOURCE_NOT_FOUND` 判据（书源状态三态仅由 `diagnose_containers.py --web-sources` 承担）。

### 3.2 容器失效分层诊断与修复闭环

```bash
python -u diagnose_containers.py --file "<权威书源.json>" --detect _work/detect_result.json \
    --retry _work/retry_focused.json --connectivity _work/connectivity_result.json \
    --web-sources _work/web_sources.json --check _work/check_result.json \
    --container-group "<目标容器分组名>" --recheck-live --rounds 2 --out _work/container_diagnosis.json
python -u repair_containers.py --diagnosis _work/container_diagnosis.json \
    --container-group "<目标容器分组名>" --emit-focus-retry _work/retry_focus_target.json \
    --dry-run --out _work/repair_preview.json
```

诊断只读；修复默认预览，写操作须显式开启，剔除与重建类动作另须破坏性开关；修复后重跑阶段 6 终检。

书源状态三态：Web 实时快照未提供或取不到某源时记「未知」（`SOURCE_STATE_UNKNOWN`），不得当作源不存在；已知存在才逐项查字段，已知缺失才报 `SOURCE_NOT_FOUND`。容器 `groupName` 为空归 `CONTAINER_NO_GROUP`（L0，可修类为容器元数据更新）。

### 3.3 外部实时态偏移对齐

```bash
python -u align_file_from_web.py --file "<权威书源.json>" --dry-run --out _work/align_preview.json
```

仅在阶段 6 文件层出现大面积用户态偏移时启用；先二次抓取确认持久性，再由用户裁决方向；禁止未经裁决把离线文件整份推回手机端，也禁止把手机端全库灌入离线文件。

## 4. 长任务与断点续跑

1. 数百源实测一律加 `-u`（即时输出）、`--checkpoint-every`（定期落检查点）、`--max-seconds`（单次运行上限）。
2. 日志出现空白不等于死循环：先看进度文件与进程状态，再判断是否需要中止。
3. 中断后重跑同一命令即可从检查点继续；`_work/` 下的中间产物可随时清理后重跑。

## 5. 常见失败处置

| 现象 | 归因 | 处置 |
|---|---|---|
| 无入口计数偏高 | 分类入口解析器缺陷 | 先修解析器再继续检测 |
| 连接重置或错误页 | 站点侧拒绝 | 标注不可修，跳过复测与逆向 |
| 列表有数量但书名空 | 选择器抓错元素 | 改用含文本的父容器 |
| 缺协议提示 | 规则内 URL 拼接缺协议 | 换用 CSS 选择器或补协议 |
| 容器追加整批零写入 | 批量中存在无效源 | 逐源预检剔除库中不存在的源后重提 |
| 容器计数与可见条目不一致 | 列表响应被截断 | 禁止清空，改追加或按主键分片处理 |
| 写回后用户态被改 | 未以实时源为基底 | 立即回滚并按保态流程重写 |
| 检测结果出现「未判定」 | 工具未返回「书籍总数」 | 不当失败也不当通过；补跑或用 `--resume` 续跑该源后再归类 |
| 检测命中站点防护 | 站点要求人机验证或验证码 | 记 `WAF_BLOCK` 不可修，跳过复测与逆向，转人工保留 |
| 剔除预览出现大量「源不存在」 | 未提供实时书源快照 | 补 `--web-sources` 重跑诊断；未知态不下缺失判据 |
| 报告 `balanced` 为假 | 中间产物不同批或有缺失 | 用同一批产物重跑报告；禁止手工凑数交付 |
| 手机端服务不可达 | App 未开启服务或不在同一局域网 | 确认 App 前台、服务开关、局域网地址与端口后重跑 |
