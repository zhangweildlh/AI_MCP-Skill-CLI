---
name: legado-source-doctor
description: 阅读（Legado）书源批量体检与自动精修的端到端执行技能。基于 Web/MCP 双服务协同，对指定书源集合文件或手机端实时书源执行「预筛 + 五链路实测（搜索/详情/目录/正文/JS-规则-正则）+ 规则自动精修 + 真机复验 + 回写与失效源处置」自闭环，并产出数量守恒与证据链报告。触发词：书源体检、书源校验、书源精修、书源修复、验源、修源、失效书源、五链路、check_source、debug_source、书源回写、书源清理。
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
| 跑之前要准备什么 | 第 6 节 前置条件 与 SOP 执行细则第 1 节 |
| 什么必须人工确认 | 第 7 节 红线与人工确认点 |

## 2. 工作原理

阅读 App 内置两套互相独立的服务，构成本技能的唯一执行通道：

- **Web 服务**（HTTP）：全量书源读取无字符截断，批量写回与批量删除的唯一通道。
- **MCP 服务**（Streamable HTTP）：唯一能进入 App 原生规则引擎与 JS 运行环境的通道，提供 `check_source`（批量五链路校验）、`debug_source`（逐源四链路调试）、`eval_js`（真机 JS 环境复现）、Cookie 工具、发现容器工具。

两者协作逻辑：**Web 负责「读全量、取基底、保态写回」，MCP 负责「真机判定与复验」**。离线静态检查只负责提前挑出确定性规则缺陷，不作为交付事实。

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
- 该口径由 `doctor_common.judge_source_status()` 唯一实现，并有回归用例覆盖。

### 3.3 三类归因与处置

| 归因 | 处置 |
|---|---|
| 规则/JS/正则缺陷（可确定性修补） | 自动精修 → 真机复验通过后回写覆盖 |
| 站点 API 错误码、改版、反爬、登录墙、死链 | 不可自动修：精修失败后按授权从手机端删除或列入人工清单 |
| 瞬时波动（超时、网络抖动） | 记为未判定，退避重试后再定性 |

## 4. 六步闭环

| 步 | 脚本 | 输入 | 输出 |
|---|---|---|---|
| 0 预检 | `doctor_probe.py` | 配置文件或环境变量 | 双服务可达性结论与排查提示 |
| 1 预筛 | `doctor_prefilter.py` | 书源 JSON 或 `--from-web` | `prefilter.json`（DEAD_SITE / STRUCT_INVALID / NEED_CHECK） |
| 2 静态规则链 | `doctor_lint.py` | 书源 JSON | `lint.json`（error / warning 明细） |
| 3 真机五链路 | `doctor_check.py` | `prefilter.json` + `lint.json` | `check_result.json`（五链路状态 + 有效/失效判定） |
| 4 逐源诊断 | `doctor_diagnose.py` | `check_result.json` | `diagnose.json`（失败阶段、错误类别、出错源码行） |
| 5 自动精修 | `doctor_fix.py` | `diagnose.json` + 基线源 | `fix_result.json`（精修成功集合 + 每次尝试记录） |
| 6 回写与报告 | `doctor_writeback.py`、`doctor_report.py` | `fix_result.json` + `check_result.json` | `writeback.json`、`report.json`、`report.md` |

精修与回写环节的硬约束：

1. **真机硬门**：任何补丁必须经 `debug_source` 四链路全绿才保留，否则立即回滚原源；每源最多 `max_rounds` 轮。
2. **保态红线**：写回以 Web 实时源为基底，只覆盖补丁指定的技术字段；用户态 6 字段（`enabled`、`enabledExplore`、`customOrder`、`weight`、`respondTime`、`bookSourceGroup`）逐条保留，写回后读回核对差异为 0。
3. **删除需显式授权**：`doctor_writeback.py` 默认只产出删除清单；须同时给出 `--delete-failed` 与 `--apply` 才执行删除，且支持 `--delete-allowlist` 限定范围。

## 5. 脚本索引

全部脚本位于 `scripts/` 目录，纯标准库实现（不需第三方依赖），可用任意 Python 3.8+ 运行。

| 脚本 | 作用 | 关键参数 |
|---|---|---|
| `doctor_common.py` | 配置加载、MCP/Web 客户端、服务预检、保态写回、失效口径判定 | 库模块 |
| `doctor_probe.py` | 双服务可达性预检（第 0 步） | `--config` |
| `doctor_lint.py` | 第五链路静态校验 | `--in --out [--blocking-only]` |
| `doctor_prefilter.py` | 归一化 + 静态校验 + 连通性预筛 | `--in \| --from-web --out --lint-out` |
| `doctor_check.py` | 真机五链路批量校验 | `--in --out --lint-in [--batch-size --check-timeout --resume]` |
| `doctor_diagnose.py` | 逐源真机诊断 | `--in --out [--limit --resume]` |
| `doctor_fix.py` | 规则自动精修引擎 | `--in --sources \| --from-web --out [--fix-explore]` |
| `doctor_writeback.py` | 回写覆盖 + 失效源处置 + 保态核验 | `--fix --check --out [--delete-failed --apply --delete-allowlist]` |
| `doctor_report.py` | 数量守恒与证据链报告 | `--prefilter --check [--diagnose --fix] --out [--md]` |
| `selftest.py` | 正式回归自检（纯函数、不触网） | `[--json]` |

配置优先级：**命令行参数 > 环境变量 > 配置文件 > 默认值**。环境变量：`LEGADO_MCP_URL`、`LEGADO_MCP_TOKEN`、`LEGADO_MCP_CONFIG`、`LEGADO_WEB_URL`、`LEGADO_WEB_PORT`、`LEGADO_KEYWORD`、`LEGADO_CONFIG`。

## 6. 前置条件

1. 手机端阅读 App 已开启 Web 服务与 MCP 服务，二者端点可达。
2. MCP 端点需 Bearer Token；可由 App 设置查看，或使用 dynamic-mcp 桥接配置文件（`--mcp-config` / `LEGADO_MCP_CONFIG`，其 `mcpServers.legado.url` 与 `headers.Authorization` 会被自动读取）。
3. Web 端点可显式给出（`--web-url`），未给出时按 MCP 主机 + `web_port` 推导。
4. 运行 `python scripts/selftest.py` 应输出 `SELFTEST: N/N PASS`；不通过时不得进入批量执行。

## 7. 红线与人工确认点

1. **不绕过访问控制**：验证码、登录限制、付费墙、会员权限、DRM、Cloudflare 与浏览器标识校验一律不绕过；命中即归为不可自动修。
2. **不处理正文内容**：本技能只处理书源规则与校验元数据，不抓取、不缓存、不分发小说正文。
3. **不泄露凭据**：Token、Cookie 只从配置或环境变量读取，不打印、不落盘、不写入报告。
4. **删除手机端书源属不可逆动作**：必须先跑 `--dry-run` 产出清单并经人工确认，再加 `--apply` 执行。
5. **不做静默降级**：脚本失败、通道不可达、超时未判定都要如实记录并停止，不得以「看起来通过」替代真机证据。

## 8. 最小可运行示例

```bash
cd <skill目录>/scripts
python selftest.py

python doctor_prefilter.py --in /path/to/sources.json --out ../run/prefilter.json --lint-out ../run/lint.json
python doctor_check.py --in ../run/prefilter.json --lint-in ../run/lint.json --out ../run/check_result.json
python doctor_diagnose.py --in ../run/check_result.json --out ../run/diagnose.json
python doctor_fix.py --in ../run/diagnose.json --sources /path/to/sources.json --out ../run/fix_result.json
python doctor_writeback.py --fix ../run/fix_result.json --check ../run/check_result.json --out ../run/writeback.json
python doctor_report.py --prefilter ../run/prefilter.json --check ../run/check_result.json \
    --diagnose ../run/diagnose.json --fix ../run/fix_result.json --out ../run/report.json --md ../run/report.md
```

完整参数说明、断点续跑方式与常见故障处置见 references 目录下的 SOP 执行细则文件。
