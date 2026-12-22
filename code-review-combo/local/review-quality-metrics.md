# 本地增强：审查质量自证镜（coverage / closure / calibration）

> 本文件属于 `code-review-combo` 本地化增强，判据为 combo 自有定义。
> **借鉴来源（理念改写，非逐字复制）**：
> - SkillHub `tri-review` v1.7.0（MIT License）的 `references/review-checklists.md` §3 严重度校准、§4 反证据关闭门、§5 覆盖度账本；tri-review 自身标注这些理念提炼自某 Apache-2.0 开源项目的 `analysis/severity_calibration.md` / `analysis/counterevidence.md` / `report/coverage.py`。
> - GitHub `csy-csy123/pr-review-agent-council` 的「以关键风险覆盖而非 finding 数量为主要指标」「FindingLifecycle 状态机」「AI Judge 六维评估」理念。
> combo 仅复用方法论思想，用自有措辞与 combo 术语（severity 四档、category、verified_by、cross_check）重写；**未引入任何第三方代码 / 运行时依赖 / 审批门 / 治理闸 / 动态裁决循环**。
>
> 本镜是**跨切面 advisory 自检镜**，不是第 4 条审查路：它检查「审查过程是否可自证」，不重判任何 finding 的 severity / 误报 / 去重（这些仍由 `merge_reports` 确定性决定、宿主按 Stage3.5 复核）。发现以 `category: other` 进入既有 `findings[]`；无法定位到具体行的过程性缺口写入 `Residual Risks`。**不改 JSON Schema、不改 `merge_reports`、不改三路流水线、不改单一写者契约。**

## 为什么需要这面镜（解决的问题）

`merge_reports` 产出的 `summary` 只统计「发现了什么」（total_findings / severity_dist / verified_by 等），不统计「审查过程查了什么」。于是出现两类不可信报告：

1. **零问题报告无法自证**：`No findings` 无法区分「查全了确实没问题」与「根本没查/工具没报/被预算截断」；
2. **单源/disputed 项定级无据**：`critical/high` 若只凭「想象中的最坏情况」定级，复核时站不住。

这面镜用三项机制补齐：**覆盖度账本（查了什么）→ 反证据关闭门（凭什么说没问题）→ 严重度校准（凭什么定这个级）**。

## 维度一：覆盖度账本（Coverage Ledger）

### 1.1 双源分离（铁律）

| 源 | 含义 | 由谁产生 |
|---|---|---|
| `self_reported` | 审查者自述的检查项与结论（主观、信息丰富） | 三路审查过程中逐维记录 |
| `machine_observed` | 客观留痕：实际执行的命令与退出码、实际读取/审查的文件清单、实际跑过的测试、是否跑完（vs 被上下文/预算截断） | 执行过程记录，非事后回忆 |

**铁律**：两者分列且各带 source 标记。**把「幻觉的已检查且无问题」混进客观记录，比没有覆盖度记录更不诚实。** 矛盾项（自报已查但无客观留痕）必须进 `gaps`，不得静默调和。

### 1.2 账本最小结构（写入报告「覆盖度账本」章节）

```
覆盖度账本
- 文件口径：total_files / reviewed_files / skipped_files / coverage_rate
- 项口径：  checked_items / closed_items / gap_items / ledger_closure_rate
- self_reported：[(检查项, 结论, source)] ...
- machine_observed：[(命令, 退出码, 读取文件, 是否跑完)] ...
- gaps：[(未决项, 卡在哪一步)] ...
- complete：是否全部跑完（被截断则必须为 false）
```

> **双口径并列**：文件口径（`coverage_rate`，来自 delegate 报告 A' 的 `summary.coverage_rate`）与项口径（`ledger_closure_rate` = closed_items / checked_items）必须同时报出；两者倍差 ≥ 2 时判 `CONFLICT`，进 `gaps` 并标注口径分歧，不静默取其一。

### 1.3 与 combo 既有契约的衔接

- `coverage_rate` 字段**仅存在于宿主委托报告 A'**（见 `delegate-json-schema.md`），**合并产物 `.json` 不含此字段**（`merge_reports` 的 summary 无 coverage_rate）。因此账本的文件口径从 A' 报告取，项口径由宿主在执行时记录。
- 本账本是**报告章节**，不进 `findings[]` 的 category，不改 `summary`。`scripts/audit_quality_gate` 只做 advisory 校验并输出告警清单。

## 维度二：反证据关闭门（Counterevidence Closure Gate）

### 2.1 三态关闭（每个被打开的审查候选必须落入且仅落入其一）

| 状态 | 定义 | 落盘要求 |
|---|---|---|
| `confirmed` | 有可复现证据（失败用例/执行轨迹/日志），或白盒下完整的「入口 → 控制点 → 汇点 → 影响」链路 | 写入 findings，附证据 `file:line`（与既有 `verified_by`/`cross_check` 并存，不替代） |
| `ruled_out` | **能点名具体防护机制**（在哪、做什么、为何在受影响路径上生效） | 写入账本 `ruled_out` 列，附防护位置 |
| `open_proof_gap` | 既不能证实，也不能点名防护排除——**这是合法且预期的结局** | 写入账本 `gaps` 列，说明卡在哪一步 |

### 2.2 关闭句强制

判定 `ruled_out` 前必须能完整补全这句话，否则不得关闭：

> 「这里是安全的，因为 `<防护机制>` 位于 `<file:line 或观测行为>`，它在 `<汇点/受影响操作>` 之前 `<做了什么>`，且在所有可达路径上都生效。」

### 2.3 不算反证据的四类（显式排除）

1. 没时间 / 没跑 —— 未执行不等于安全；
2. 工具没报 —— 工具静默 ≠ 无问题（覆盖不到的路径要显式记 gap）；
3. 以前一直这样 —— 历史存续不等于正确；
4. 看起来没问题 —— 没有 `file:line` 的直觉不构成证据。

### 2.4 触发点

Stage3.5 裁决复核时：对每个 `ocr-only` / `delegate-only` / `review-spd-only` 单源项与 `disputed` 项，除既有「实读代码核实」外，补记其三态关闭状态；「No findings」结论必须能说明「查了什么 + 为何算没问题」，否则写入 `gaps`（不伪造 ruled_out）。

## 维度三：严重度校准（Severity Calibration）

### 3.1 定级前的两个前置

1. **先证成可达性**：证明问题在真实执行路径上会触发（给出 `file:line` 触发路径），而非「理论上可能」；
2. **先跑完反证据**：未做反证据的定级视为**未定级**，不得写入报告结论列。

### 3.2 校准总问句

> 如果这份审查报告要接受严肃的第三方复核，这个问题会被接受为 `critical` / `high` 吗？

若诚实答案是「只有接受一长串假设才行」，则它不是 `critical`/`high`——**定你证明了的问题，不是推演到的最坏情况**。

### 3.3 combo 四档判据（须有证据，非推测）

| 级别 | 判据 |
|---|---|
| `critical` | ① 数据丢失/损坏且无防护；② 安全漏洞且路径可达（注入/越权/明文凭证泄漏在生产路径）；③ 核心功能不可用；④ 破坏既有契约且跨模块影响 |
| `high` | ① 影响可维护性/性能/安全但不阻塞核心；② 错误处理缺失导致问题被吞；③ 明确违反仓库成文规范且影响面较大；④ 测试缺口使回归无法发现 |
| `medium` | 边界路径缺陷、兼容性破坏、缺少校验、可能有测试缺口 |
| `low` | 次要缺陷风险、令人困惑的行为、窄边界情形 |

> 升级因子：无防护、公网/生产路径可达、跨模块/跨租户影响、可自传播。降级因子：有既有缓解措施（重试/告警/兜底）且已验证有效。
> **注意**：本表是校准参考，不替代 `review-spd/SKILL.md` 的 Severity guide 与 `merge_reports` 的 `SEV_ORDER`；冲突时以 combo 既有权威为准，本镜只提供「定级可追溯」的追问框架。

### 3.4 校准自检（定级后逐条过）

- 该级别对应的判据条目能具体指出是哪一条，而非「感觉严重」；
- 结论中不含「如果……那么……」的假设链；若有，降级到假设链最短的结论；
- 已记录一条反向证据（为什么它可能没那么严重），并在定级说明中回应；
- 定级与同批次同类问题一致；不同级别须有显式差异说明。

## 与 `audit_quality_gate` 脚本的分工

本镜是**方法论**（人/Agent 可读可执行的检查项）；`scripts/audit_quality_gate` 是**确定性 advisory 校验器**（只读合并产物 `.json` 与报告 `.md`，机械检查四数收尾、disputed 关闭证据、定级可追溯的字段留痕，输出 PASS/WARN 清单）。脚本**不重判、不阻断、不写回报告**——它只提醒「哪几项过程性证据缺失」，裁决权始终在 `merge_reports` 与宿主 Stage3.5。

## 输出纪律

- 本镜的覆盖度账本、关闭状态、校准自检写入报告的**独立章节**（如「覆盖度账本」「定级校准说明」），不进 `findings[]` 的 category 枚举；
- 无法定位到具体行的过程性缺口写入 `Residual Risks`，不为凑数强行赋 `path`/`start_line`；
- 严重度映射的唯一权威仍在 `SKILL.md` 核心原则段，本镜不重复映射表。
