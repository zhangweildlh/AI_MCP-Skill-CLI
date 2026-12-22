---
name: code-review-combo
description: "功能：将两种互补的代码审查子技能（open-code-review 委托模式确定性审查 + delegate 升平等主审 + review-spd 五焦点语义深度审查）三路交叉验证，产出唯一合并审计报告（人类可读文本 + 结构化 JSON），为同一代码改动提供高置信度的单一审查结论；并通过本地质量镜支持 Skill 结构审计（目录型/单文件型）与文本规则/纪律审计（由 audit_target_type 显式挂载，发现走既有 category:other 通道，不改 Schema）。关键词：代码审查、代码审计、代码检查、协同审查、BUG审查、查找BUG、审查提交、审查分支、审查PR、多 Key 轮询（probe 探测 Key 活/死）、delegate 平等主审、非 Git 审查、审查 Skill / 审计 Skill / Skill 校验 / 检查 Skill 定义 / 规则审计 / 纪律审计 / 文本规则审查 / 规范一致性检查 / 目录型 Skill 审计 / 单文件 Skill 审计。当用户要求审查代码改动、提交、分支或工作区时触发；当用户要求审计 Skill 定义或规则/纪律文本时触发；当用户提及上述关键词时触发。适用于 Git 仓库的代码改动审查（工作区未提交改动、单提交、分支对比、PR 式 diff），也支持非 Git 文件夹（走 scan 整库扫描或全 Key 失效时的通用非 Git 委托分支兜底），以及目录型/单文件型 Skill 与规则/纪律文本的审计。"
metadata:
  version: "1.2.0"
---

# 联合代码审查（code-review-combo）

本技能将两个子技能组合，对代码改动做**交叉验证式**审查，最终产出**一份唯一的审计报告**。两个子技能已内嵌于本技能的子目录，**无需单独安装**，由本技能直接编排：

- `./open-code-review-delegate/SKILL.md` —— 基于 open-code-review（OCR）的委托模式。OCR 承担确定性工程（范围筛选、规则解析、整库扫描），宿主承担语义审查；其 SKILL.md 内置 `ocr` CLI 的**自动安装与自检查**，无需 LLM Key 即可走委托模式。
- `./review-spd/SKILL.md` —— findings-first 五焦点（正确性 / 回归兼容 / 测试 / 安全 / 性能并发）强制语义深度审查，自带 `./review-spd/scripts/review-context.py` 收集 git 上下文。

> **术语约定**：正文中的「open-code-review-delegate 子技能」与其底层工具「OCR / ocr」指代同一子技能；JSON 字段 `verified_by` 取值 `ocr-only` 即「仅 `ocr` 原生审查发现」、`delegate-only` 即「仅 `ocr delegate` 宿主委托主审发现」、`review-spd-only` 即「仅 review-spd 发现」，`both` 即「多源（ocr / delegate / review-spd 任意组合）共同确认」（完整四值释义见 README「二、术语约定」）。

> **调用约定**：本技能不通过 Skill 工具单独激活任一子技能，而是**直接读取子目录的 SKILL.md 并按其指令执行**（子技能未单独安装）。请勿在本技能运行时再单独触发 open-code-review-delegate 或 review-spd，避免重复与结论冲突。

> **一句话地图（本地化与定制）**：本技能的本地化增强（自动安装、功能覆盖表、委托宿主 JSON Schema 包装、人类报告 prompt）统一集中在 `./local/` 目录；内嵌的两个子技能中，`./open-code-review-delegate/` 是上游 alibaba/open-code-review @ v1.14.17 的**纯镜像**，`./review-spd/` 是其 fork `zhangweildlh/spec_driven_develop` @ `35cc1e8` 的 **JSON 输出覆盖层**（非纯镜像，原因见该文件头部注释）。本地化与定制全貌详见 README「本地化与定制地图」章节。

## 自动激活关键词

本技能的中文场景触发词（原置于 delegate 子技能、现已上移至父 SKILL.md 统一管控）。当用户输入命中以下任一关键词或意图时，应激活 `code-review-combo`：

- 代码审查 / 代码审计 / 代码检查 / 协同审查
- 审查提交 / 审查分支 / 审查 PR / 审查工作区 / 审查改动 / 审查 diff
- 查找 BUG / 找 bug / 查 bug / BUG 审查
- 多 Key 轮询审查 / 多模型交叉验证审查 / 全 Key 失效兜底审查
- 非 Git 审查 / 整库扫描审查 / 委托模式审查 / delegate 审查 / host LLM 主审
- 审查 Skill / 审计 Skill / Skill 校验 / 检查 Skill 定义 / 规则审计 / 纪律审计 / 文本规则审查 / 规范一致性检查 / 目录型 Skill 审计 / 单文件 Skill 审计

> 注：`open-code-review-delegate` 与 `review-spd` 作为纯镜像 / 覆盖层内嵌于本技能，**不要单独激活**；全部编排由本技能（父 SKILL.md）统一驱动。

## 前置条件

- 目标**可以是 Git 仓库（优先）或非 Git 文件夹**：
  - **Git 仓库** → Stage1 用 `ocr review` 基于 diff 审查（默认路径）。
  - **非 Git 文件夹** → Stage1 用 `ocr scan` 整库/目录扫描（`requireGit=false`，已实测支持）；若所有 LLM Key 均失效，则降级为「通用非 Git 委托分支」（宿主直读文件审查，与 git 无关，复用既有委托能力），不报错退出。
- `open-code-review-delegate` 子技能会在首次运行时自动安装并自检 `ocr` CLI（委托模式无需 LLM Key）；使用 Stage1 的 `ocr review` / `ocr scan` 原生能力时需按**方案 β**配置**至少一个 LLM provider**：在 ocr 配置的 `custom_providers` 中注册多个跨厂商 provider（如 `freellmapi-auto`（首选，本地直连 31415）、`nvidia`、`sensenova`），由 **Stage0 `probe`** 探测 Key 活/死、跑通即用。配置与轮询细节见 Stage0，Key 一律用占位符、绝不落明文。
- 本技能自身不引入新的 LLM/SDK 依赖（ocr CLI 由 SKILL.md 指引自安装、node 为运行环境自带；运行期依赖外部 `git` 与 `ocr`，二者均不随技能打包）。

## 输入参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| target_repo | 字符串 | 是 | 待审查的 Git 仓库本地路径（对应 JSON 中 `<target_repo>`） |
| from_ref | 字符串 | 否 | 范围审查的基准引用（对应 `<from_ref>`；默认审查工作区未提交改动） |
| to_ref | 字符串 | 否 | 范围审查的目标引用（对应 `<to_ref>`；分支对比时为特性分支） |
| commit_hash | 字符串 | 否 | 单提交审查的提交哈希（对应 `<commit_hash>`） |
| branch | 字符串 | 否 | 分支对比时的分支名（对应 `<branch>`；与 from_ref/to_ref 二选一） |
| path_filter | 字符串 | 否 | 当目标为某 Git **仓库的子目录**（而非仓库根）时，指定相对仓库根的子目录路径（如 `github-personal-manager`）。用于把审查范围精确收敛到该子目录，避免范围失控扩大到整个父仓库。省略则按 `target_repo` 整仓审查。 |
| audit_target_type | 字符串 | 否（缺省按目标形态推断） | 审计对象类型：`program-code` / `skill-dir` / `skill-file` / `text-rules`。由调用方显式指定，决定挂载哪组质量镜，不触发任何资格判断分支。**缺省按目标形态推断**（目录 → `skill-dir`、单文件 → `skill-file`；无法从目标形态判定才回退 `program-code`），**非法取值回退 `program-code`**（详见「异常处理」）。 |

## 核心原则：三路交叉验证（不叠加、不重复劳动）

Stage1 并行跑三路：`ocr review`（外部 Key，广覆盖 + 规则分组）、`ocr delegate`（host LLM **平等主审**，独立全量审查、零 Key 依赖）、`review-spd`（host LLM 五焦点语义深度）。三路共享同一段业务上下文 `-b`，互为交叉验证：

1. `review-spd` 先**验证** `ocr review` 与 `ocr delegate` 的发现是否属实（读取实际代码核实，误报标注为假阳性）；
2. 再**独立挖掘** 两路未覆盖的盲区（review-spd 五焦点深度）。

`ocr delegate` 已升为与 `ocr review` **平等的「主审」**（不再是全 Key 失效才兜底的从属路径），与 OCR 原生审查互补；三者统一在 Stage3 由 `merge_reports` 确定性合并去重，既保留「多引擎交叉验证」价值，又避免纯重复劳动与结论打架。

**架构质量镜（S.U.P.E.R，跨切面）**：三路审查同时套用 `./local/super-philosophy.md` 的「S.U.P.E.R 10 项评审核查」作为架构质量维度（单一职责 / 单向流 / 端口优于实现 / 环境无关 / 可替换），补足 combo 此前「仅缺陷维度」的缺口。架构质量问题（如硬编码密钥、循环依赖、不可序列化 I/O、隐式全局依赖）以 `category: other` 的发现产出（severity 由宿主在 Stage3 据实判定；安全类密钥泄漏升 `security`）。**不新增第 4 条审查路、不改 `merge_reports` 的确定性合并逻辑**——S.U.P.E.R 只是各路与宿主共享的检查清单，产出走既有 `findings[]` 通道。

**Skill 与文本质量镜（跨切面，与 S.U.P.E.R 并列）**：另两组本地质量镜，按 `audit_target_type` 挂载——`skill-dir` / `skill-file` → `./local/skill-audit-dimensions.md`（Skill 结构镜 SA-1~9）；`text-rules` → `./local/text-rules-audit.md`（文本规则镜 TR-1~6）；`skill-dir` / `skill-file` 同时套用两组（Skill 结构镜 + 文本规则镜）。各路与宿主套用其维度，发现以 `category: other` 走既有 `findings[]`，严重度按两镜文件内「严重度口径」映射（`致命→high` / `严重→medium` / `一般→low` / `⊘` 为形态不适用标记；`critical` 仅留给运行时后果，文档缺陷默认不占，明文凭证等直接致运行时危害者升 `security`/`critical`）。**不新增子技能、不改 `merge_reports`、`JSON Schema`、三路流水线与单一写者契约**——与 S.U.P.E.R 同为跨切面检查清单。

## 工作流（路径核验 → Stage0 选择器 probe 探测 Key 活/死 → Stage0.5 裁决器 + 契约面前置 → Stage1 OCR 原生审查 + delegate 平等主审 + review-spd 三路并行 → Stage2 review-spd 交叉验证 → Stage3 merge_reports 合并去重 → Stage3.5 裁决器复核 → Stage4 修复纪律）

### 输入校验：路径核验（最高优先级，强制前置）

在调用任何 `ocr` 或 `review-context.py` 之前，**必须**先执行路径核验。

#### 核验流程

1. **第 1 步**：`ls "<target_repo>/.git"` 确认 `.git` 目录存在
2. **第 2 步**：`git -C "D:/绝对/Windows/路径" rev-parse --show-toplevel` 确认仓库根

#### 分支逻辑

| 第 1 步结果 | 分支处理 |
|-----------|---------|
| `.git` 存在 | 继续第 2 步 |
| `.git` 不存在 | → 检查用户是否声明「非 Git 文件夹」意图<br>→ 若是，跳过路径核验，直接走「通用非 Git 委托分支」<br>→ 若否，**立即暂停**，大白话告知「`<target_repo>` 不是 Git 仓库，请确认路径」 |

#### 误报处理铁律

若第 2 步返回 `fatal: not a git repository`：
- **先怀疑路径格式错误**，换 `cd /d/绝对路径 && git rev-parse --show-toplevel` 重试
- 仍失败才判定异常，暂停等用户确认
- **禁止**直接判定「该目录不是 git 仓库」

#### Windows 路径注意（含 TMP 陷阱）

`ocr` 为 Go 二进制，不识别 POSIX 风格路径。Windows 下推荐：
- cwd 方式：在目标仓库目录内直接运行 `ocr review`/`ocr scan`（不传 `--repo`）
- 或给 `--repo` 传 **Windows 绝对路径**（如 `D:\path\to\repo`）

> **TMP 陷阱（2026-12-22 实测坐实，高频阻断）**：WorkBuddy 等工具会把 `TMP`/`TEMP` 注入为「会话临时根」的深层子目录，**形态随 shell 而变**——Bash 会话是 POSIX 路径 `/tmp`；PowerShell 会话是 Windows 路径 `C:\Users\<u>\AppData\Roaming\WorkDaddy\client-tmp\<子目录>`。`ocr review`/`ocr scan` 的 `captureWorkspace` 阶段创建临时文件时不认这两类路径，报 **`The system cannot find the path specified.`** 或 **`capture workspace: path not found`**——此时正斜杠 `--repo`、反斜杠 `--repo`、cwd 三种方式**全部无效**（根因不在 `--repo` 而在 `TMP`）。Go 在 Windows 上 `os.TempDir()` 只读 `TMP`（实测 `TMPDIR`/`TEMP` 均无效）。
>
> **规避（强制）**：一律通过 `./scripts/ocr-safe` 包装器调用 ocr（参数原样透传），**禁止直接调 `ocr review`/`ocr scan`**。包装器自动识别两类注入形态（POSIX 绝对路径、含 `client-tmp` 段的 Windows 路径）并替换为 Windows 标准临时目录 `$LOCALAPPDATA/Temp`（可用 `OCR_SAFE_TMP` 覆盖）；用户自定义的其它临时路径原样保留：
> ```bash
> bash ./scripts/ocr-safe review --preview --audience agent
> bash ./scripts/ocr-safe review --provider <P> --format json --audience agent -b "$CTX"
> bash ./scripts/ocr-safe scan --format json --audience agent
> ```
> 若必须直接调 `ocr`，则先 `export TMP="$LOCALAPPDATA/Temp"`（`LOCALAPPDATA` 为 Windows 风格时用 `cygpath -m` 转正斜杠）。详见 `./local/setup.md` §3.1。**判定**：能跑 `ocr review --preview` 且 exit 0 即环境正常；报上述错误即 TMP 问题，不要用 `--repo` 三种方式反复试。

### Stage0：select-provider 选择器（先 `probe` 判定 Key 活/死）

本阶段先实打实**探测**各 provider 的 LLM Key 是否可用，再决定 Stage1 走「多 Key + delegate 平等主审」还是「全死 → delegate 降级」。读取 `./scripts/select-provider`（bash + node 解析 JSON，无裸 python/pip），运行其 `probe` 子命令：

```bash
bash ./scripts/select-provider probe [-c <config>]   # 默认读本技能目录 config/providers.json
#   exit 0  → 至少 1 个 provider 可用：stdout 打印 {"ok":true,"provider":"<P>","model":"...","url":"...","latency_ms":...}
#   exit 2  → 全部 provider 不可用：stdout 打印 {"ok":false,"all_failed":true,"results":[...]}
```

- **Key 活（exit 0）**：记下返回的 `provider` 名（首个探测成功的 provider），供 Stage1 的 `ocr review --provider <P>` 使用（`probe` 已把它串行设为 ocr 全局激活 provider，Stage1 可直接复用，无需再显式 `--provider`）。进入 Stage1「Key 活」三路。
- **Key 死（exit 2）**：全部 provider 不可用 → **跳过 `ocr review`，进入 Stage1「Key 死」降级两路**（跑 `ocr delegate` + `review-spd`）。不报错退出。

`probe` 的实现要点（与 `list` / `mark` / `clear` 共用同一套两级 TTL 缓存机制）：

- **串行探测**：按 `config/providers.json` 的 `custom_providers` 顺序逐个跑 `ocr llm test`，首个成功即停（exit 0），全失败才 exit 2；因 `ocr config set provider` 改全局配置，必须串行轮询。
- **复用两级 TTL 死 Key 缓存**（`.ocr-provider-cache.json`，落盘于 combo 目录内）：
  - 硬失效（HTTP 401/403，Key 无效/被吊销）→ 长 TTL 拉黑 24h（`hard`）；
  - 软不可用（HTTP 429 / 超时 / 单日额度耗尽）→ 按次日 00:00 本地时间解禁（`soft`）。
  - 下次 `probe` 直接跳过已拉黑项，避免重复烧 Key。
- **最省 Token**：每轮探测复用 `ocr llm test` 连通性检查（约 100 token/次），**不**触发完整审查，相比直接 `ocr review` 实跑大幅省成本。
- **手动调试（可选）**：
  ```bash
  bash ./scripts/select-provider mark <provider> hard   # 401/403 拉黑 24h
  bash ./scripts/select-provider mark <provider> soft   # 429/超时/额度耗尽 次日解禁
  bash ./scripts/select-provider clear [<provider>]      # 解除拉黑（调试/恢复）
  ```

> **Key 配置（方案 β · 外置于技能目录，相对路径加载）**：provider 凭证统一存放于本技能目录 `config/providers.json`（模板 `config/providers.example.json`，含占位符，已被 `.gitignore` 忽略，**绝不进 git**）。`select-provider` 启动时经相对路径读取该文件并自动合并同步到 ocr 运行时配置（`~/.opencodereview/config.json`，备份后仅合并、不覆盖 `provider` / `llm` 等其它键），后续 `ocr review`/`ocr scan` 即可直接使用。
>
> ⚠️ **写盘副作用（2026-10-13 自审补记）**：上述同步发生在 `run_node` 的**公共加载路径**上，因此**全部子命令（含名义只读的 `list`）都会写盘 ocr 全局配置**——`list` 的首行输出即为「已将本地 custom_providers 同步至 ocr 配置」提示。**不可凭命令名推断副作用**：以只读心态跑 `list` 做现状盘点，同样会改动用户全局配置。同步本身是功能的一部分（保证 `ocr review` 可直接鉴权），故保留；此处显式披露，供调用前告知用户。结构示例：
> ```json
> { "custom_providers": { "<NAME>": { "api_key": "<PROVIDER_API_KEY>", "url": "https://...", "protocol": "openai", "model": "<MODEL>" } } }
> ```
> 兼容旧路径：也可直接 `ocr config set custom_providers.<NAME>.api_key "<PROVIDER_API_KEY>"` 写入 ocr 全局配置（此时 `select-provider` 回退读取全局配置）。无论哪种，**真实 Key 仅在本机、绝不写入技能逻辑文件或 git 历史**。resolver 优先级：**config 完整 provider > 环境变量**（实测裁决：env 被忽略），故一律用 `custom_providers` 显式配置，并以 `--provider <name>` 覆盖为准。ocr CLI 自动安装、Win11 PATH 处理、LLM 连通性验证见 `./local/setup.md`。

### Stage0.5：审查前置（裁决器 + 契约面，强制）

> **独立性声明**：本步骤独立于 Stage0 结果，无论 Key 活/死，均须先完成本步骤，再进入 Stage1。

#### 0.5.1 定义本次审查的统一裁决器

宿主在启动三路并行前，必须显式定义本次审查的裁决器（5 优先级，按序裁决）：

1. **契约保真（最高）**：被审查代码的**既有对外契约**是什么？（接口声明/文档/SKILL.md/评审已共识语义）
2. **正确性**：本次审查的「正确」边界是什么？（覆盖哪些触发路径与边界）
3. **覆盖完整性**：必须覆盖的全部场景是什么？（不改契约前提下）
4. **最小作用域**：本次审查**不覆盖**哪些无关模块？
5. **可验证性**：每条 finding 需附什么可复现证据？（diff hunk/测试命令/确定性复现步骤）

**裁决示例**：
- 当「扩大覆盖」会「违反契约」时 → **宁缩小覆盖、保契约**，并在报告中明确标注剩余边界
- 当「修 A」会「误伤 B 契约」时 → 必须同一 diff 内同时修 B 或回退 A 的越界部分

#### 0.5.2 画出全局契约面（粒度自适应）

| 改动规模 | 契约面绘制要求 |
|---------|--------------|
| 小规模（≤3 文件，局部 diff） | 简要绘制：仅画被改函数的既有语义 + 直接调用点 |
| 中规模（>3 文件，行为影响） | 完整绘制：所有六要素（既有语义/调用点/文档声明/评审共识/耦合模块/变更波及半径） |
| 高风险（auth/permissions/persistence/migrations/concurrency/money/security） | 完整绘制 + 显式标注「变更波及半径」 |

**契约面六要素**（强制包含）：
1. 被审查模块的**既有语义**与对外契约
2. 全部**调用点**与调用方预期
3. 相关**文档声明**（接口文档/SKILL.md/注释/PR 描述）
4. **耦合模块**（改一处会牵动谁）
5. **变更波及半径**（本改动对全仓库其它模块/构建/CI/文档的连带影响）
6. **未画完契约面、未定位根因前，不下改**（不启动三路审查）

#### 0.5.3 显式声明覆盖边界

写入任务笔记作为对齐基准：
- 「本次审查覆盖到哪 / 不覆盖到哪 / 为何不覆盖」
- 该笔记将在 Stage1 注入为三路共享的业务上下文 `-b` 的一部分

#### 0.5.4 质量镜选择（显式、无判断）

> **独立性声明**：本步骤同样独立于 Stage0 的 Key 活/死结果，且**不做任何「值不值得审 / 用哪级质量门」的资格判断**。

宿主按 `audit_target_type` **查表**声明本次启用的质量镜集合，写入 0.5.3 的覆盖边界笔记，并注入三路共享上下文 `-b`：

> S.U.P.E.R 是**既有基线镜**，对全部 `audit_target_type` 恒挂载（见「核心原则」）；下表仅列按参数**追加**的镜。

| `audit_target_type` | 追加挂载的质量镜 |
|---------------------|-----------------|
| `program-code`（非法取值回退 / 无法判定目标形态时回退） | 无追加（仅 S.U.P.E.R 基线） |
| `skill-dir` | Skill 结构镜（`./local/skill-audit-dimensions.md`）+ 文本规则镜（`./local/text-rules-audit.md`） |
| `skill-file` | Skill 结构镜（SA-2 标 ⊘）+ 文本规则镜 |
| `text-rules` | 文本规则镜（`./local/text-rules-audit.md`） |

- 该映射为**纯路由**：由调用方给定的参数直接决定，**禁止**基于「对象的价值 / 复杂度 / 是否值得」做任何层级推断或反问用户。
- 无论挂载哪组镜，**三路审查链路、Schema、`merge_reports`、单一写者契约全部不变**；各镜的发现统一以 `category: other` 进入既有 `findings[]`。
- 每维度先判「适用 / ⊘ 不适用」；形态不适用项（如单文件型的 SA-2）标 `⊘`，**不计入问题、不计入严重度分布**（对应「异常处理」B-10）。

### Stage1：OCR 原生审查 + delegate 平等主审 + review-spd 并行（多 Key / 全 Key 失效降级）→ 报告 A / A' / B

本阶段把**三路审查并行跑起来**，互为交叉验证；`ocr delegate` 已升为与 `ocr review` **平等的「主审」**（独立全量审查，不依附 OCR 发现）。业务上下文用 `-b/--background` **注入一次、三路同食**（v1.9.5 最大杠杆：显著降低误报、提升真阳性）。

#### 0. 前置：先跑 Stage0 `probe`
按 Stage0 取可用 provider：
- **probe exit 0** → 记下 `provider`（首个探测成功者），走下方「Key 活」三路；
- **probe exit 2**（全死）→ 走下方「Key 死」降级两路（跳过 `ocr review`）。

#### Key 活：并行三路
以 Git 仓库为例（非 Git 文件夹把 ① 换成 `ocr scan`，规则见下方「非 Git 目标」）：

```bash
# ① OCR 原生审查（外部 Key，广覆盖 + 规则分组）→ 报告 A
# 注意：统一走 ocr-safe（自动归一化 TMP 的 POSIX/Windows 两种注入形态，规避 capture workspace 报错，见「Windows 路径注意」）
bash ./scripts/ocr-safe review --provider <P> --format json --audience agent \
  -b "$CTX" [--repo <target_repo>] [--from <base> --to <head>]   # 工作区省略 --from/--to；单提交用 --commit <hash>

# ② delegate 平等主审（host LLM 独立全量主审，零外部 Key 依赖）→ 报告 A'
ocr delegate preview [--from <from_ref> --to <to_ref>]          # 单提交用 --commit <hash>
ocr delegate rule <paths>                                        # 规则分组
#   宿主按规则逐文件审查，按 ./local/delegate-json-schema.md 收敛为 comments[]（字段用 content）

# ③ review-spd（host LLM，5 焦点：正确性/回归兼容/测试/安全/性能并发；排除 style 噪音）→ 报告 B
#   详见 Stage2（与 ① ② 并行执行，产出 findings[] 直接进 Stage3）
```

- **报告 A**（`ocr review`）：取 stdout 的 **`comments[]`** 数组（review 含 `manifest`，合并绝不可依赖它）。**不要设 `--max-tokens-budget`**（或若必设则 ≥250000：实测 20000 触发预算护栏导致 0 findings）；`--audience agent` 使 stdout 为纯 JSON、进度落 stderr。首个成功产出即用。
- **报告 A'（delegate 平等主审）**：宿主产出，按 `./local/delegate-json-schema.md` 的**宿主 JSON Schema 包装**收敛；强约束 `summary.coverage_rate` 必须为 `100%`（每个 `preview` 文件都 `reviewed` 或带明确理由 `skipped`，零遗漏），字段统一用 `content`（非旧版 `comment`）。此路**完全不依赖外部 LLM Key**，是 delegate 升主审的核心保障。
- **报告 B**（`review-spd`）：见 Stage2，产出 `findings[]`（5 类 category），直接进 Stage3 合并。

> **delegate 升平等主审要点**：`ocr delegate` 不再是「OCR 全死才兜底的从属路径」，而是与 `ocr review` 并列的**独立主审引擎**——由宿主 LLM 直接、完整地审查全部改动文件（preview → rule 分组 → 逐文件审查 → 收敛 JSON）。它与 OCR 原生审查互补：OCR 擅长广覆盖与规则分组、delegate 擅长语义深度与零 Key 依赖；二者 + review-spd 在 Stage3 统一合并去重。

#### Key 死：降级两路（跳过 `ocr review`）
probe exit 2 时**跳过 ① `ocr review`**，仅并行跑：
- ② `ocr delegate`（host LLM 主审，零 Key 依赖，照常产出报告 A'）；
- ③ `review-spd`（host LLM，5 焦点，产出报告 B）。
两路产出报告 A'、B 后继续 Stage3 合并去重，不报错退出。
  - **Git 目标** → 走 `open-code-review-delegate` 委托模式（前置 `ocr` CLI 自动安装/自检见 `./local/setup.md`）：`ocr delegate preview` → `ocr delegate rule` → 取 diff（`git diff HEAD` / `merge_base..to` / `git show <commit_hash>` / 未跟踪新文件用 `cat`）→ 宿主逐文件审查 → 按 `./local/delegate-json-schema.md` 收敛为报告 A'。
  - **非 Git 目标** → 「通用非 Git 委托分支」：宿主直读目标文件夹源码逐文件审查（与 git 无关），按同 Schema 收敛为报告 A'。此分支复用既有委托能力，不新造逻辑。

#### 系统性业务上下文注入 `-b`（关键杠杆）
三路**共用同一段** `-b/--background "<业务上下文>"`（一次撰写、三路同食）：
```bash
bash ./scripts/ocr-safe review --provider <P> --format json --audience agent -b "$CTX" ...
# delegate / review-spd 在各自指令中同样接收 $CTX（见 ./local/delegate-json-schema.md 与 Stage2）
```
`$CTX` 应描述：模块用途、关键不变量、历史雷区、本次改动意图。v1.9.5 实测：有业务上下文时误报率显著下降、真阳性召回上升。

#### 失败处理（仅 ① `ocr review` 适用）
实跑遇 401/403 → `bash ./scripts/select-provider mark <P> hard`；遇 429/超时/单日额度耗尽 → `mark <P> soft`；随后试下一个候选。所有候选全失败 → 自动转入「Key 死」降级两路。

> **非 Key 类启动失败（先排除 TMP）**：若报 `The system cannot find the path specified.` / `capture workspace: path not found`，这是 TMP 临时路径问题（POSIX `/tmp` 或 Windows `client-tmp` 深层路径）而非 Key 失效——**不要 mark 任何 provider**，改用 `bash ./scripts/ocr-safe ...` 包装器重跑（见「Windows 路径注意」）。可先用 `bash ./scripts/ocr-safe review --preview` 验证环境（不触发 LLM，exit 0 即正常）。

> **边界（.md 等不支持扩展名）**：若 `preview` 标记 `excluded: unsupported_ext`（仅委托模式场景），沿用委托本质——由宿主直接读取这些文件并审查，再按 `./local/delegate-json-schema.md` 收敛，不走 OCR 文件筛选。

> **非 Git 目标**：① 改为 `ocr scan`（以目标目录为 cwd 运行；默认 whole，或 `--path <相对子路径>`，**绝不用绝对路径**）：
> ```bash
> cd <target_folder> && bash <combo>/scripts/ocr-safe scan --provider <P> --format json --audience agent -b "$CTX" [--path <相对子路径>]
> ```
> 若 Stage0 probe 全死或 ① 实跑全失败 → 走「通用非 Git 委托分支」兜底（宿主直读文件审查，与 git 无关），不报错退出。

> **Windows 路径注意（重要）**：`ocr` 为 **Go 二进制，不识别 POSIX 风格路径**（如 `/d/path/to/repo`），传入 `--repo /d/...` 会被误转为 `D:\d\...` 导致 `stat` 失败。Windows 下**推荐 cwd 方式**：在目标仓库目录内直接运行 `ocr review`/`ocr scan`（不传 `--repo`）；或给 `--repo` 传 **Windows 绝对路径**（如 `D:\path\to\repo`）。本技能的 `select-provider`/`merge_reports` 已统一用 `pwd -W` 取 Windows 路径规避该问题。

> **子目录目标的范围收敛（重要）**：当 `target_repo` 是一个 Git 仓库、实际要审查的是其中**子目录**（如 `AI_MCP-Skill-CLI/github-personal-manager`）时：
> - `ocr review` 支持 `--repo <仓库根> --from/--to` 但无 `--path` 子目录限制，会扩大到整个父仓库。正确做法：用 `git diff HEAD -- <path_filter>` 精确取子目录 diff 作为审查范围；或 `ocr delegate preview --repo <仓库根> --exclude '<其他顶级目录>'`。
> - `ocr scan` 可用 `--path <子目录>`（相对扫描根的子目录）收敛，或直接以该子目录为 cwd 运行 `ocr scan`。
> 宿主按此收敛后的文件列表执行审查。

### Stage2：review-spd 交叉验证（Stage1 并行三路之第③路）→ 产出报告 B

> 本阶段即 Stage1「Key 活 / Key 死」三路中的第③路，**与 `ocr review` / `ocr delegate` 并行执行**；其产出**报告 B（`findings[]`，5 类 category：bug / security / performance / test / other，排除 style 噪音）**直接进 Stage3 由 `merge_reports` 合并去重。

读取 `./review-spd/SKILL.md`，按其 Phase 1–6 流程执行，但采用**方案 B 交叉验证变体（同时验证 `ocr review` 与 `ocr delegate` 两路发现）**：

- **子目录目标的范围收敛（已支持 `--path`，C-1 修复）**：`review-context.py` 会切到 git 根（`require_git_repo()`），并支持 `--path <subdir>` 参数（相对仓库根的子目录）将收集范围精确收敛到该子目录——该参数把 `-- <subdir>` 注入所有 git 命令（status / diff / log），因此 Stage2 直接运行 `python ./review-spd/scripts/review-context.py --path <path_filter>` 即可得到子目录级上下文，无需宿主再手工 `git diff HEAD -- <path_filter>` 收敛。省略 `--path` 时脚本收集整个父仓库上下文，此时才需要宿主手工收敛或按「异常处理」告知范围已扩大到整个仓库。
- **Phase 2 上下文增强**：除运行 `./review-spd/scripts/review-context.py` 收集 git 上下文外，**额外把 Stage1 的 diff 与报告 A / A'（`comments[]`）的发现列表**作为补充输入提供给审查者。
  - **单提交模式（`commit_hash`）**：`review-context.py` 支持 `--branch` / `--base` / `--since` / `--until` / `--path`，但无 `--commit`。因此 Stage2 **不调用该脚本的 date-range / branch 参数**，而是直接以 `git show <commit_hash>` 的 diff（与 Stage1 同一来源）作为 git 上下文提供给 review-spd；同时照常把 Stage1 的报告 A / A' 作为交叉验证输入。Stage3 输出 JSON 的 `target.type` 取 `commit`、`target.commit` 填 `<commit_hash>`。
- **Phase 4 子代理指令注入（关键）**：在每一个 focused reviewer 的指令中加入——
  > 「你已收到 open-code-review-delegate 的报告 A / A'（JSON 发现列表，结构化于 `comments[]` 或委托模式 `findings`）。请先逐一核对其标出的每项发现是否属实（读取实际代码验证，误报请标注为假阳性并说明原因）；随后再独立审查本焦点盲区，挖掘报告 A / A' 未覆盖的缺陷。最终只产出你独立确认或新发现的、证据充分的发现。」
- **Phase 6 输出**：除 review-spd 原生 findings-first 文本外，按 `./review-spd/references/output-format.md` 的「Structured JSON」同时产出报告 B JSON（与报告 A / A' 同 Schema，下游兼容；`mode` 用 `workspace | range | commit`）。

产出 **报告 B**：findings-first 文本 + 结构化 JSON。

### Stage3：merge_reports 确定性合并去重 → 唯一审计报告（.json + .md）

> **可执行自动化（推荐）**：本技能内置 `./scripts/merge_reports`（bash + node，零外部依赖，含 `bash ./tests/test_merge_reports.sh` 回归校验）完成「归一化 + 跨源去重 + 按 severity 排序 + 唯一报告输出（`.json` + `.md`）」的全部逻辑。三路报告（报告 A = `ocr review`、报告 A' = `ocr delegate`、报告 B = `review-spd`）循环读入、统一合并。**关键**：报告 A'（委托主审）的 JSON 必须带 `delegate: true`（或 `mode: "delegate"`）标记，脚本据此将其识别为独立第三源 `delegate` 并与 `ocr` / `review-spd` 跨源交叉验证；若漏标，A' 会被误判为 `ocr` 同源，与 A 同键时按「同源碰撞」拆为近重复 `ocr-only`（历史虚高根因，详见下文「避坑（delegate 第三源与同源碰撞）」）。
> ```bash
> bash ./scripts/merge_reports <报告A.json> <报告A'.json> <报告B.md|json> [<输出名>]
> #   报告A'（ocr delegate）JSON 须含 delegate:true 标记（否则被当作 ocr 同源，触发近重复碰撞）
> #   位置参数均为输入报告（≥2 份，顺序不限）；
> #   最后一段若以 .json/.md 结尾且参数≥3，则视为输出名，其余皆为输入报告。
> #   载体自动识别：.md → 抽 ```json 块 findings[]（review-spd）；
> #                 .json 含 comments[] → ocr 或 delegate（凭 delegate:true / mode:delegate 标记区分；content→comment 双字段兼容）；
> #                 .json 含 findings[] → review-spd。
> # 输出：<输出>.json（机器可操作）+ <输出>.md（人类可读，确定性结构化）
> ```
> 合并规则（确定性，非 LLM）：
> - **跨源判定**：同一 `(path, start_line, end_line, category)` 被两路及以上报告 → `verified_by=both`；severity 一致 → `cross_check=confirmed`，不一致 → `cross_check=disputed` 并**取较高 severity**（保守升级）；仅单源 → `ocr-only` / `delegate-only` / `review-spd-only` + `cross_check=new`。跨源涵盖 `ocr` / `delegate` / `review-spd` 任意组合（含 `ocr`+`delegate` 两 ocr 族引擎互验）。
> - **category 8↔5 映射**：ocr/delegate 的 8 类归一；`maintainability` / `documentation` → 归入 `other`；`style` 视为噪音**整体丢弃**（计入 `summary.dropped_style`），保证跨源 `both` 在映射后口径一致。
> - **双字段兼容**：ocr/delegate 用 `content`，review-spd 用 `comment`；`suggestion_code` ↔ `suggestion`，脚本自动归一。
>
> **两份产物**：
> - **`.json`（机器可操作）**：结构化 findings + summary，可直接交给 Agent / 下游工具**自动改代码修 BUG**（稳定字段：`path`/`start_line`/`end_line`/`category`/`severity`/`comment`/`content`/`suggestion`/`verified_by`/`cross_check`）。
> - **`.md`（人类可读，确定性）**：机器生成的表格化报告（总览 / Top 风险 / 按文件分组 / 修复建议），不调用 LLM，结果可复现。
>
> **可选：host LLM 叙事增强**：如需更连贯的人类报告，宿主 LLM 可读取 `.json` 后按 `./local/report-narrative.md` 的 prompt 生成更流畅的 `.md` 叙事——**只叙事、不裁决**（severity / 误报 / 去重已由 `merge_reports` 决定，宿主不得推翻或重判）。

### Stage3 裁决契约（writer model · 融合自上游范式）

> 来源：上游 `zhu1090093659/spec_driven_develop` 的 `plugins/spec-driven-develop/agents/code-reviewer.md`（blob `37e2c6c24e2b00451140f3d9b7d01b92e18b981b`，MIT License）。combo 已有相同设计，此处将其**显式立为契约**。

combo 的编排遵循「单一写者」模型（writer model），与上游执行环路的评审员契约一致：

- **子技能 / 各路审查只产出报告**：`ocr review` / `ocr delegate` / `review-spd` 各自产出 `comments[]` / `findings[]`，**绝不写共享状态**（不创建/修改 Issue、PR、进度文件、治理面、记忆面）。
- **宿主（编排者）是验收权威**：`merge_reports` 做确定性合并去重并产出审计报告文件（`.json`+`.md`，机器可复现）；宿主 LLM 仅按 `./local/report-narrative.md` **叙事、不重判**——对合并结果给出 `APPROVED` / `FIXED` / `ESCALATE` 三态 Verdict 标签并写入叙事，但**绝不重判单条 finding 的 severity / 误报 / 去重**（这些由 `merge_reports` 决定性决定），对外 status 也仅基于该合并结果标注。
- **最终裁决词汇**：对齐上游评审员契约，宿主对合并结果给出 `APPROVED`（全部交叉验证通过、无保留项） / `FIXED`（单源或 disputed 项经宿主实读代码核实后已确认有效或已修复） / `ESCALATE`（存在需 redesign 或需用户决策的高风险项）三态结论；`ESCALATE` 项须在报告中显式列出并说明下一步。

由本技能（宿主）执行最终裁决——即基于合并结果给出 `APPROVED` / `FIXED` / `ESCALATE` 三态 Verdict，**必须结合实际代码**（尤其对 `ocr-only` / `delegate-only` / `review-spd-only` 单源项与 `disputed` 项实读代码核实，见步骤 2），但**绝不重判单条 finding 的 severity / 误报 / 去重**（这些由 `merge_reports` 决定性决定，见上方「宿主是验收权威」段）。

> **合并基准（关键）**：合并去重**仅基于 `comments[]` / `findings[]` 的发现数组**，按每条发现的 `path` + `start_line` + `end_line` + `category` 去重；**绝不依赖 `manifest`**——`ocr review` 的 `manifest` 仅含 operation/coverage 元数据、`ocr scan` 输出**无 `manifest`**，二者都无法承载 findings，合并逻辑不得读取 `manifest`。Stage1 的 OCR / delegate 报告以 `comments[]` 为载体（字段用 `content`），review-spd 报告以 `findings[]` 为载体（字段用 `comment`），Stage3 统一归一化后去重。

1. **交叉比对**：读取各报告，逐项归类——
   - 多源都报的（高置信，保留）；
   - 仅单源报的（重点验证：读取实际代码核实真伪，确认则保留，误报则丢弃）；
   - severity 冲突的（读取代码核实后取较高者或据实定级）；
   - 疑似误报（无代码证据支撑的，静默丢弃）。
2. **真实验证**：对「仅单源报」或「disputed」项，必须打开实际代码核实，禁止直接采信子技能结论。**注意**：`merge_reports` 完成机械合并后，宿主仍须对「仅单源（ocr-only / delegate-only / review-spd-only）」与「disputed」项实读代码核实。
3. **去重合并与字段赋值**：按 `path` + `start_line` + `end_line` + `category` 去重（与「合并基准」一致），合成一份 findings 列表，按 severity 排序（Critical / High / Medium / Low）。若同一代码位置被多源以不同 `category` 报告，视为同一缺陷合并，`category` 取更具体者（优先 bug / security / performance，其次 test，再次 other），并据来源标记 `verified_by`。对每条去重后的 finding **显式赋值** `verified_by`（both / ocr-only / delegate-only / review-spd-only）与 `cross_check`（confirmed / new / disputed）；并据 `verified_by` 统计 `summary.ocr_only` / `summary.delegate_only` / `summary.review_spd_only`。
4. **唯一审计报告**：同时给出
   - 人类可读文本（findings-first，按严重度分组，含 `Residual Risks` / `Testing Gaps` / `Verification`）；
   - 结构化 JSON（combo 自有 Schema，见下文「输出：唯一审计报告格式」，字段稳定便于下游 / Agent 消费）。

## 输出：唯一审计报告格式（结构化 JSON）

> 以下 Schema 与 `scripts/merge_reports` 的**真实输出**逐字对应（见 `merge_reports` 的 `report` 对象与 `summary` 对象）。`merge_reports` 仅输出 `tool` / `mode` / `sources` / `findings` / `summary` 五个顶层键——**不输出** `repository` / `target` / `files` / `rules`（这些字段由调用方按需从输入报告或 git 上下文另行拼装，不在合并产物中）。

```json
{
  "tool": "code-review-combo",
  "mode": "dual-cross-validation | tri-cross-validation",
  "sources": [ "open-code-review-delegate", "open-code-review-delegate (host delegate)", "review-spd" ],
  "findings": [
    {
      "path": "src/foo.go",
      "start_line": 10,
      "end_line": 12,
      "category": "bug | security | performance | test | other   # merge 后 8→5 归一：maintainability/documentation→other，style 已丢弃",
      "severity": "critical | high | medium | low",
      "comment": "问题描述（与 content 双字段兼容，见下）",
      "content": "问题描述（ocr/delegate 用 content，review-spd 用 comment，脚本已归一）",
      "suggestion": "修复建议（可选）",
      "existing_code": "相关代码片段（可选）",
      "verified_by": "both | ocr-only | delegate-only | review-spd-only",
      "cross_check": "confirmed | new | disputed"
    }
  ],
  "summary": {
    "total_findings": 1,
    "files_reviewed": 1,
    "by_source": { "ocr": 0, "delegate": 0, "review-spd": 0 },
    "verified_by": { "both": 0, "ocr-only": 0, "delegate-only": 0, "review-spd-only": 0 },
    "confirmed": 0,
    "disputed": 0,
    "new": 0,
    "ocr_only": 0,
    "delegate_only": 0,
    "review_spd_only": 0,
    "severity_dist": { "critical": 0, "high": 0, "medium": 0, "low": 0 },
    "category_dist": {},
    "dropped_style": 0
  }
}
```

- `verified_by`：该项由多源共同确认（both）/ 仅 `ocr` 原生审查发现（ocr-only）/ 仅 `delegate` 宿主委托主审发现（delegate-only）/ 仅 review-spd 发现（review-spd-only）。
- `cross_check`：交叉验证结论（确认 confirmed / 新发现 new / 有争议 disputed）。下游可据此判断置信度。
- `summary.ocr_only` / `summary.delegate_only` / `summary.review_spd_only`：仅由单一引擎发现、经 Stage3 核实后保留的项数，用于量化交叉覆盖效果。
- `mode`：`dual-cross-validation`（两源）或 `tri-cross-validation`（含 delegate 标记的三源）；`sources` 为实际参与合并的引擎标签数组（按输入动态计算，非固定值）；delegate 引擎标签固定为 `open-code-review-delegate (host delegate)` 以便与 `ocr` 原生审查（`open-code-review-delegate`）区分。
- `summary.severity_dist`：按 `critical / high / medium / low` 嵌套的 severity 分布（**唯一权威字段**）。`summary` 顶层**不含**扁平的 `critical / high / medium / low` 别名——历史上曾计划回填，但该回填从未实现（`merge_reports` 的 severity 唯一写入点即本字段），下游**必须**读取 `severity_dist`，读顶层 `critical` 等键会得到 `undefined`。
- `summary.by_source` / `verified_by` / `confirmed` / `disputed` / `new` / `category_dist` / `dropped_style` / `total_findings` / `files_reviewed`：交叉覆盖与分类统计，详见 `merge_reports` 实现。
- `content` 与 `comment` 双字段兼容：ocr/delegate 报告用 `content`，review-spd 报告用 `comment`，`merge_reports` 归一后**两者都保留**在输出中（下游任选其一即可）。

> 注意：上文 Schema 即 `merge_reports` 的真实产物；若上游 OCR / review-spd JSON 字段增减，须同步更新 `merge_reports` 的 `cleanFindings` 白名单与 `summary` 统计，并据实更新本节。

### Stage3.5：裁决器复核（强制）

`merge_reports` 完成机械合并后，宿主必须对以下项执行裁决器复核：

| 复核对象 | 复核动作 |
|---------|---------|
| `disputed` 项（severity 冲突） | 读代码核实，按裁决器优先级重新定级（契约保真 > 正确性 > 覆盖完整性 > 最小作用域 > 可验证） |
| `ocr-only` / `review-spd-only` 单源项 | 读代码核实，确认是否为真阳性或假阳性 |
| 所有 `critical` / `high` 项 | 强制读代码核实，禁止直接采信 |

复核后更新 findings 的 `severity` / `verified_by` / `cross_check` 字段。

> **审查质量自证镜（advisory，强制过一遍）**：裁决复核后，按 `./local/review-quality-metrics.md` 补三项过程性自检——① **覆盖度账本**（双源分离 `self_reported`/`machine_observed` + gaps + 四数收尾：`total_files`/`reviewed_files`/`skipped_files`/`coverage_rate`，与项口径 `ledger_closure_rate` 并列）；② **反证据关闭门**（每个单源/disputed 项落入 `confirmed`/`ruled_out`/`open_proof_gap` 三态之一，`ruled_out` 须能补全关闭句）；③ **严重度校准**（`critical`/`high` 先证成可达性 + 跑完反证据再定级）。可运行 `bash ./scripts/audit_quality_gate <merged.json> [<report.md>]` 做确定性 advisory 校验（只读、输出 PASS/WARN、**不重判不阻断**）。账本与关闭状态写入报告独立章节，不进 `findings[]` 的 category；无法定位行的过程缺口进 `Residual Risks`。**不改 JSON Schema、不动 `merge_reports` 裁决。**

> **⚠️ 纪律**：宿主仅复核单源项与 disputed 项，**不重判** `merge_reports` 已确定的跨源 confirmed 项；质量自证镜同为 advisory，不改变任何 findings 的定级与去重。

### Stage4：修复纪律（用户执行修复时适用）

报告产出后，用户按 findings 修复时，遵循以下回归纪律：

1. **先复现**：用失败用例或确定性复现命令证明 bug 存在，再动手
2. **最小修复**：仅使复现用例通过的 diff，不夹带重构
3. **锁定回归**：新增/复用回归测试锁定该 bug（纯逻辑用单测、IO 边界用集成、输出格式用 golden）
4. **广谱验证**：按变更波及半径跑相关乃至全量测试，确认未引入新红灯
5. **修复与改进分离**：先修 bug 保持绿，重构/优化另起一轮

> **⚠️ 多轮迭代 ≠ 叠补丁**：每轮审查应基于最新代码状态重新画契约面，而非在上一轮 finding 上打补丁。

#### 附录：审查反模式自检卡

输出最终报告前，宿主快速过一遍：

| # | 自检项 | 通过标准 |
|---|-------|---------|
| 1 | 有无「无统一裁决器」嫌疑？ | 本次审查已显式定义 5 优先级裁决器 |
| 2 | 有无「补丁叠补丁」？ | 三路报告无串行 dependency，各自独立 |
| 3 | 有无「两极摇摆」？ | 覆盖边界已在 Stage0.5 显式声明 |
| 4 | 有无「修一漏一」？ | 所有调用点已联动验证 |
| 5 | 有无「无全局视野」？ | 契约面已绘制并注入三路 |
| 6 | 有无「未做回归」？ | Stage4 修复纪律已引导用户锁定回归 |

## 避坑（delegate 第三源与同源碰撞）

- **坑**：报告 A'（`ocr delegate` 委托主审）的 JSON 漏标 `delegate: true` / `mode: "delegate"`。
  - **后果**：`merge_reports` 的 `readReport` 对 `comments[]` 一律标 `source="ocr"`，使 A 与 A' 被当作**同源**；二者对同一代码位置都报时，不会跨源交叉验证成 `both`，而是按「同源键碰撞」拆为两条近重复的 `ocr-only`，导致 `summary.ocr_only` 虚高、交叉覆盖效果被低估。
  - **正解**：A' 的宿主收敛 JSON 必须带 `delegate: true`（或 `mode: "delegate"`）标记（见 `local/delegate-json-schema.md`）；脚本据此将其识别为独立第三源 `delegate`，与 `ocr` / `review-spd` 任意组合跨源互验。三源齐备时 `mode` 自动变为 `tri-cross-validation`，`sources` 含 `open-code-review-delegate (host delegate)`。
  - **兜底（向后兼容）**：若某历史/外部 delegate 报告未带标记，按 `ocr` 同源处理属预期旧行为；如需其独立计源，补标记后重跑即可。
- **坑**：输出名缺 `.json` / `.md` 后缀。
  - **后果**：最后一段参数被误判为「输入报告」而非输出名，导致该报告被当作额外输入读取（缺失即 ENOENT 跳过告警），输出名回退默认值。
  - **正解**：显式带后缀，如 `merged.json` 或 `merged.md`，确保最后一段被正确识别为输出名。

## 异常处理

- **目标非 Git 文件夹**：不再拒绝。默认走 Stage1 `ocr scan`（整库/目录扫描，`requireGit=false` 已实测）；若 Stage0 `probe` exit 2（全部 provider 死 Key）或 ① `ocr review` 实跑全失败 → 走「通用非 Git 委托分支」兜底（宿主直读文件审查，与 git 无关），不报错退出。
  - 注：维护期「审计 combo 自身」（见 README）属于维护者主动选择的静态直读路径——此时不调用 `review-context.py`（combo 是 Git 仓库子目录，`require_git_repo()` 不会报错，但会切到 monorepo 根收集整个父仓库上下文，超出 combo 范围），改由宿主直读 `.md` 文件按五焦点审查。
- **全部 LLM Key 失效（全 Key 失效降级）**：Stage0 `select-provider probe` exit 2（全部 provider 不可用）或 ① `ocr review` 所有候选 provider 实跑失败 → **降级 delegate**：Git 目标走 `open-code-review-delegate` 委托模式（无需 Key，产出报告 A'），非 Git 目标走通用非 Git 委托分支；均产出报告 A' 后继续 Stage3，不中断。
- **目标为 Git 仓库的子目录且未指定 `path_filter`**：combo 无法自动识别子目录边界，审查范围将扩大到整个父仓库。应在输入参数补充 `path_filter`，并按「Stage1 范围收敛」说明用 `git diff HEAD -- <path_filter>` 收敛；否则继续执行（不阻断）并明确告知：「⚠️ 检测到 `<path>` 不是 Git 仓库根（其 git 根在 `<toplevel>`）；若仅审查该子目录请指定 `path_filter`，否则将审查整个仓库。」
- **无可审查内容**（工作区干净且无分支 / 提交差异，或 preview 全 `excluded`，或 scan 命中 0 文件）：输出「No findings（无可审查改动）」并附 `Residual Risks`。
- **OCR CLI 安装 / 自检失败**（open-code-review-delegate 子技能前置异常）：停止并展示失败原因，提示检查 npm / 网络；不编造 LLM Key。
- **Stage3 后 findings 为空**：唯一审计报告输出「No findings」，附 `Testing Gaps` / `Residual Risks`。
- **目标为 Skill 文件或目录但未指定 `audit_target_type`**：按目标形态推断（单文件 → `skill-file`、目录 → `skill-dir`）作为缺省值，不追问用户；若无法从目标形态判定，则回退 `program-code`。在报告的覆盖边界笔记中注明所采用的缺省值。
- **`audit_target_type` 取值非法**（非 `program-code` / `skill-dir` / `skill-file` / `text-rules` 四值之一）：回退 `program-code` 并在报告注明「非法取值已回退」，**不中断审查、不反问用户**。
- **质量镜发现无法定位到具体行/章节**（如结构缺失、规则冲突属整体性问题）：写入 `Residual Risks`，**不进 findings[]**；不得为凑数强行赋 `path`/`start_line`。

## 示例与上游跟进

完整示例、注意事项、术语约定与**上游演进快速跟进指南**见同目录 `README.md`（含 open-code-review-delegate / review-spd 上游更新检查与 `code-review-combo` 快速跟进的可执行清单）。
