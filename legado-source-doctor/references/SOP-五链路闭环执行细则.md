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

1. 运行 `python scripts/doctor_probe.py`，确认 Web 与 MCP 两个服务均可达；不可达时按文末「常见外部故障处置」章节处理。
2. 确认手机端阅读 App 的 Web 服务与 MCP 服务均已开启，App 处于前台。
3. 确认 MCP 端点与 Token（`--mcp-url` / `--mcp-token`，或 `--mcp-config` 指向 dynamic-mcp 桥接配置）。
4. 确认 Web 端点（`--web-url`）；未显式给出时按 MCP 主机加 `web_port` 推导。
5. 运行 `python scripts/selftest.py`，输出 `SELFTEST: N/N PASS` 后方可进入批量执行。
6. 备份：执行前用 Web `/getBookSources` 导出一次全量书源快照，作为保态恢复基线。

## 2. 六步执行细则

### 2.1 步一 预筛

目的：把输入归一化，剔除网络不可达源，挑出规则结构非法源，形成待真机校验集合。

```bash
python doctor_prefilter.py --in sources.json --out run/prefilter.json --lint-out run/lint.json
python doctor_prefilter.py --from-web --out run/prefilter.json --lint-out run/lint.json
```

| 产出分类 | 含义 | 后续处置 |
|---|---|---|
| `NEED_CHECK` | 结构合法且站点可达 | 进入真机五链路校验 |
| `STRUCT_INVALID` | 静态校验存在 error（规则键缺失、JS 语法错误、正则无法编译等） | 直接进入自动精修候选 |
| `DEAD_SITE` | HTTP 404/410 或连接层失败 | 站点侧不可修，按授权处置 |

去重策略：按 `bookSourceUrl` 去重，保留顺序为「启用 > 注释完整 > 分组多 > 更新时间新」。

### 2.2 步二 静态规则链（第五链路）

目的：在触网前把 JS 语法、正则、选择器、JSONPath 与规则结构的确定性缺陷挑出来。

```bash
python doctor_lint.py --in sources.json --out run/lint.json
```

| 检查项 | 级别 | 说明 |
|---|---|---|
| JS 括号/花括号不配平 | error | 直接导致脚本异常 |
| 正则字面量被当作除数 | error | Rhino 报「正则表达式文字没有限制」 |
| 正则无法编译 | error | 规则内联正则在语法上非法 |
| 规则键缺失（`bookList`/`name`/`bookUrl` 等） | error | 搜索链路必然失效 |
| 未判空下标 `X.match(R)[n]` | warning | R1 精修目标 |
| `JSON.parse` 无容错 | warning | R2 精修目标 |
| 选择器 `@attr` 写法可疑 | warning | 需人工核对 |
| 缺 `ruleToc` / `ruleContent` | warning | 部分站点确实不需要 |

### 2.3 步三 真机五链路校验

目的：用 App 原生规则引擎判定搜索、详情、目录、正文，并合并静态规则链结果。

```bash
python doctor_check.py --in run/prefilter.json --lint-in run/lint.json --out run/check_result.json
```

约束与处置：

1. 单批不超过 `batch_size`（App 硬上限 50），批次之间串行。
2. `check_source` 对 `urls` 中不存在的源会整批原子报错「未找到源:」，脚本自动剔除该源后重试本批。
3. 校验期 `debug_source` 与 `eval_js` 报忙，不得并发调用。
4. 整批超时按 `check_timeout` 控制；超时的批次记为未判定，进入退避重试队列。

### 2.4 步四 逐源诊断

目的：定位失败阶段、错误类别与出错源码行，为自动精修提供定点目标。

```bash
python doctor_diagnose.py --in run/check_result.json --out run/diagnose.json
```

### 2.5 步五 自动精修

目的：对失效源按诊断分派确定性补丁，逐个真机复验，零退化保留。

```bash
python doctor_fix.py --in run/diagnose.json --sources sources.json --out run/fix_result.json
```

硬门：补丁必须经 `debug_source` 四链路全绿才保留，否则立即回滚原源；每源最多 `max_rounds` 轮。

发现规则缺失不进入本步（按 `SKILL.md` 第 3 节口径仍属有效书源）；加 `--fix-explore` 时才尝试结构补全，且补全结果同样要过四链路硬门。

### 2.6 步六 回写与报告

```bash
python doctor_writeback.py --fix run/fix_result.json --check run/check_result.json --out run/writeback.json
python doctor_report.py --prefilter run/prefilter.json --check run/check_result.json \
    --diagnose run/diagnose.json --fix run/fix_result.json --out run/report.json --md run/report.md
```

回写动作：以 Web 实时源为基底，仅覆盖补丁指定的技术字段后调用 `POST /saveBookSources` 批量写回；写回后重新读取全量源核对用户态差异数。

## 3. 断点续跑与并发纪律

| 阶段 | 检查点 | 续跑方式 |
|---|---|---|
| 五链路校验 | `check_result.json.jsonl` | 加 `--resume`，已完成的批次不再重复 |
| 逐源诊断 | `diagnose.json` | 加 `--resume` |
| 自动精修 | 无内置检查点 | 以 `fix_result.json` 的 `fixed` 为准，只对未出现其中的源重跑 |

并发纪律：同一台手机同一时刻只允许一个 MCP 通道任务；`check_source`、`debug_source`、`eval_js` 三者互斥。

## 4. 保态红线与删除授权

1. 用户态 6 字段（`enabled`、`enabledExplore`、`customOrder`、`weight`、`respondTime`、`bookSourceGroup`）在回写中逐条保留；终检差异数必须为 0。
2. 校验服务会为失效源写入分组标记与 `respondTime`，属预期副作用；批量执行结束后用基线快照统一恢复，避免污染用户分组。
3. 删除手机端书源不可逆，须分两步：先 `--delete-failed` 不加 `--apply` 产出清单，人工核对后加 `--apply` 执行；`--delete-allowlist` 可把删除范围收敛到已确认清单。
4. 报告与产物不写入明文 Token、Cookie 与正文内容。

## 5. 验收与报告解读

`report.json` 的数量守恒等式：

```text
输入总数 = 有效书源 + 站点不可达 + 精修成功 + 精修失败
```

| 字段 | 判据 |
|---|---|
| `valid_total` | 搜索、详情、目录、正文全正常（含仅发现失效者） |
| `valid_discover_only` | 其中仅发现规则失效者，不计失效 |
| `fixed_verified` | 真机四链路复验通过并已回写 |
| `unfixed_invalid` | 精修失败，须按授权处置或转人工 |
| `conservation.balanced` | 等式成立为 `true` |

证据链要求：每个失效或修复项具备「失败阶段、错误类别、原始规则、修复后规则、真机复验结果」五项记录，缺项即视为未完成。

## 6. 常见外部故障处置

| 现象 | 归因 | 处置 |
|---|---|---|
| 预检报 Web/MCP 均不可达（连接被拒绝） | App 服务未开启、App 被系统回收、设备不在同一局域网、地址或端口变更 | 打开 App 与两个服务，核对局域网 IP 与端口，重跑 `doctor_probe.py` |
| 全量读取时连接被远端关闭 | 大集合下 App 端瞬时断连 | 客户端已内置三次退避重试；仍失败则分批读取或降低频率重试 |
| `check_source` 报「未找到源:xxx」 | 该源不在 App 库中（主键带锚点或已删除） | 脚本自动剔除该源并重试本批；如需批量同步先经 Web 导入 |
| `check_source` 报「调试通道占用中」 | 与 `debug_source`/`eval_js` 并发 | 串行执行，避免同机多任务 |
| 批检整批超时 | 单源慢导致整批超预算 | 调小 `batch_size` 或调大 `check_timeout`；超时批次记为未判定并退避重试 |
| 精修后四链路仍不通过 | 站点侧改版或接口变更，非规则问题 | 归入未修复清单，转逐站逆向或按授权处置 |
