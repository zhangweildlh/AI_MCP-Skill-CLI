# AI_MCP-Skill-CLI 仓库说明（README）

> **⚠️ 纪律强制**：本仓库所有读写/git 操作前，必须首先完整阅读根目录 `AGENTS.md` 并遵循其中全部规则（scope 声明、worktree 纪律、提交/PR/CI 约定）。缺失 `AGENTS.md` 时暂停并报告。

> 本仓库是 `zhangweildlh` 的个人 **私有** 技能(Skill)集合，存放所有 AI 技能的 Definition 文件与配套脚本。
> 本文件逐一对仓库内活跃技能进行说明：用途、外部依赖/外部工具/外部需求。技能形态、路径与开发态 / 部署态副本登记的**权威清单以 `AGENTS.md` §2.1 / §2.2 / §7.2 为准**（含未部署与外部安装体的补充登记），本文件不重复维护计数与映射。
> 仓库首个发布版本标记为 **`v1.0.0`**（git 标签，作用于整个仓库快照；各技能自身的内部版本见各自 frontmatter 的 `version` 字段）。

---

## 一、技能总览

> 形态（目录型 / 根级单文件型）与各技能在仓库内的路径以 `AGENTS.md` §2.1 / §2.2 为权威登记，此处仅列名称、内部版本与一句话用途，不重复登记信息。

| # | 技能名称(name) | 内部版本 | 一句话用途 |
|---|---|---|---|
| 1 | `github-personal-manager` | 随仓库 v2.2.1 | 个人 GitHub 全流程管理（改代码、PR、同步、CI、发版、清分支） |
| 2 | `ref-material-writing` | 5.0.0 | 基于提纲+多份参考资料的文档撰写，输出 Office(docx) 文件 |
| 3 | `tender-review-kit` | — | 招标文件审标，产出投标核对清单（废标项/评分项/▲参数/时间节点） |
| 4 | `web-search` | 1.0.0 | 深度联网搜索与下载，多来源印证，落盘素材文件 |
| 5 | `code-review-combo` | 1.2.0 | 三路交叉验证 + 本地质量镜家族，产出唯一合并审计报告（代码 / Skill 结构 / 文本规则审计） |
| 6 | `playwright-360chrome` | 2.0.0 | Playwright + 360Chromex 内核的浏览器自动化（导航/截图/抓取） |
| 7 | `workbuddy-workspace-migration` | — | 工作区迁移/恢复丢失的 WorkBuddy 会话（位于 `Workbuddy专属/`） |
| 8 | `chrome-devtools` | — | 通过 Chrome DevTools MCP 服务器驱动本地浏览器（Chrome / 360Chromex）调试、自动化、性能分析与网络检查（全局安装 `chrome-devtools-mcp`） |
| 9 | `skill-forge` | 4.0.0 | 目录型元技能双模：创建新 Skill + 校验既有 Skill 定义（14 项借鉴资产 + 方案 A 条件式双输出） |
| 10 | `multi-file-analysis` | — | 多文件解析、实体关系抽取、冲突/缺失识别，构建知识图谱 JSON |
| 11 | `find-skill-to-xml` | 1.1.0 | 扫描目录发现 Skill 文件，生成标准 XML 技能标签清单 |
| 12 | `promotion-writer` | — | 面向微信公众号/小红书的中文推广文案撰写 |
| 13 | `ticktick` | — | 解析自然语言指令，批量创建/管理滴答清单(TickTick)任务 |
| 14 | `code-audit-consolidation` | 1.0.0 | 整合多视角审计报告，去重归因、交叉分析、根因分析，产出唯一根治报告（由 `Skill-多代码审计报告归一收敛.md` 重命名而来） |
| 15 | `external-tool-onboarding` | — | 外部工具与外部资产的引入评估与接入落地通用工作流 |
| 16 | `task-methodology-consolidation` | 3.4.0 | 对当前对话会话做经验沉淀和方法论固化（踩坑/避坑/成败经验 → 开箱即用方法论） |
| 17 | `wechat-article-to-ima` | 1.4.0 | 按关键词检索微信公众号文章、抓取正文、批量入库腾讯 ima 知识库指定子目录并复验完整性（含限流退避/断点续跑/任务卡轮转） |
| 18 | `legado-source-doctor` | 1.6.0 | 阅读（Legado）书源批量体检与自动精修：预筛、五链路实测、规则自动精修（R1–R4 + S1/E1/B1/B2 变体）、故障域分层与阻断停手、宽松发现入口与页码求值、零耦合外部浏览器取证第三观测点（B2 派生可实测规则候选，真机唯一裁决）、真机复验、基线保态回写与一键七步编排；v1.6.0 新增书源 URL 可达性门控（非 2xx/挑战页/网络层失败直判 DEAD_SITE 且不再验证精修，别名/私网例外，20s×3 轮仅对 unreachable 复核）与方案 A′ 双后端能力门控（LOCAL_OK/LOCAL_JS_OK/NEEDS_APP/NEEDS_WEBVIEW 分级路由 auto|local|mcp、本地 HTTP/迷你规则引擎/Node JS 沙箱复刻、审计三件套与 0.9 一致率安全阀）、失败≡失效等价词、诊断 OK 码与修复快照周期落盘、四个高复用 ops 附属脚本；v1.5.4 补 B2 浏览器候选闭环、强挑战合规门、`/json/version` UA 端口健壮性与零副作用探测；v1.5.3 按调用规模分流双通道（轻量/探活→连接器，大结果/截断敏感→脚本通道，A 截断即切 B） |
| 19 | `legado-explore-fixer` | 1.4.1 | 阅读（Legado）发现链路专项修复：发现分类入口与规则静态校验、全量检测与未判定分桶、多入口复测与 DOM 逆向精修、保态写回、发现容器准入剔除与五层诊断、数量守恒报告与一键编排；v1.4.1 浏览器观测证据经 `merge_browser_candidates.py` 流入 `refine.py` 决策链（可选 `browser_drive → browser → browser_merge`），补强双重合规门、`/json/version` UA 端口健壮性、主键哈希产物键、JSON/JSONP 优先派生与相对 `bookList` 字段规则契约修复 |

> 注：
> - 已退役/移除，不再纳入说明：`anysearch-skill`（2026-07-23 清理其独立目录，CLI 现位于 `web-search/anysearch-skill/scripts/anysearch_cli.py`）、`github-repo-sync`（2026-07-24 退役，能力并入 `github-personal-manager`）。
> - 根目录原有 3 个单文件技能：`Skill-memory-consolidate.md`、`Skill-workflow-distill.md` 已移入 `Workbuddy专属/`；`Skill-代码审查.md` 已删除，能力并入 `code-review-combo`。

---

## 二、各技能详细说明

### 1. github-personal-manager（GitHub 个人管理）

- **用途**：面向个人日常所有 GitHub 管理与操作的统一执行技能——仓库管理、代码修改/提交/推送/开 PR、向上游贡献、同步巡检、CI 排错、Release 发版、分支清理。所有动作先用"大白话"说明后果并暂停确认，严守"禁止强推/删除 main"等全局禁令。
- **外部依赖 / 外部工具 / 外部需求**：
  - **`git`**：`D:\Tools\Assembly\git\cmd\git.exe`（v2.54.0）。
  - **`gh` CLI**：`D:\Tools\Assembly\gh.exe`（v2.96.0，已登录 `zhangweildlh`，scopes 含 repo/workflow/admin:org）。
  - **GitHub 账号 + 网络**：用于远端读取/搜索/PR/CI/Release。
  - **本地仓库根目录**：默认 `D:\Documents\AI_MCP-Skill-CLI`（一级子目录即各仓库）。
  - **参考文件**：`references/gh-capability.md`、`references/fork-ci-pitfalls.md`、`references/docs-sync-checklist.md`。
  - **SOP 与 GUI 封装**：多工作树并行开发三件套 `sop_worktree_*.sh`（顶层方案文档已移除，能力内聚脚本本身）；SourceGit/Git Extensions 图形封装 `workflows/wf_*.sh`（含 `wf_branch_clean.sh` 一键回收已合并本地分支，GUI 见 `workflows/README.md`）。
  - **不依赖任何 MCP**；本机无 Docker、禁止本地编译（构建产物走远程 CI）。
- **备注**：含硬约束——禁止强推/删 main、标签重推用"删远端标签+重推"、本地 main 跟踪 origin/main。

### 2. ref-material-writing（参考资料驱动文档撰写）

- **用途**：严格依据用户提供的写作需求、提纲与多份参考资料完成高质量文档撰写（公文/报告/方案/建议书/综述），10 步流水线，最终输出 Office 文件（默认 `.docx`）。每处事实/数据可溯源、禁止编造；支持跨会话断点续跑。
- **外部依赖 / 外部工具 / 外部需求**：
  - **OfficeCLI（`officecli`）**：外部命令，用于读写 `*.docx/*.xlsx/*.pptx`；命令失败必须 `officecli --help` 取权威 schema 重试。
  - **AnySearch CLI**：联网补全双引擎之一。ref-material-writing 已**自包含内嵌** AnySearch CLI 副本（`scripts/anysearch_cli.py` + `scripts/shared/` + 技能根 `.env`，API Key 由技能根 `.env` 自动加载），内部所有引用统一为基于技能目录的相对路径 `scripts/anysearch_cli.py`，**不依赖任何外部 Skill**（原 `anysearch-skill` 已于 2026-07-23 退役；`web-search` 亦自带独立副本）。
  - **Firecrawl MCP**：双引擎之二（search/scrape/extract/agent/map/crawl/batch/interact），经 Dynamic-mcp 中继或直接直连。
  - **Dynamic-mcp MCP**：`mcp__Dynamic-mcp__list_groups / get_dynamic_tools / call_dynamic_tool`。
  - **本地检索能力**：以会话启动 `list_groups` 实测返回的分组为准；文件定位与内容检索由 WorkBuddy 内置 Glob/Grep 与代码图谱承担。
  - **UV / Python 环境**：`uv run --project D:/Tools/Assembly/python/myenv` 运行 AnySearch CLI。
  - **原生 `web_search` / `web_fetch`**：双引擎不可用时的补偿/降级通道。
  - **网络访问**。
  - **配套资源**：`_router/step-01.md ~ step-10.md`、`references/*`、`assets/*` 模板。
- **备注**：采用渐进式披露，主 SKILL.md 仅含路由与决策规则，按步骤加载细节。

### 3. tender-review-kit（招标文件审标）

- **用途**：审的是招标方发的招标文件（PDF/Word），服务要去投标的人。输入一份招标文件 → 产出"投标核对清单"（废标项+评分项+证明材料+▲标识参数+时间节点，每条带原文行号出处），帮投标人在动手写标书前吃透规则。**只产清单、不下"投/不投"结论**。
- **外部依赖 / 外部工具 / 外部需求**：
  - **Python 3**（标准库 + 以下 pip 包）：`python-docx`、`pypdf`、`openpyxl`。
  - **`pdftotext`**（系统依赖，可选）：PDF 文本提取；缺失则自动回退 `pypdf`。
  - **`gh` CLI（可选）**：仅当用户愿意把新发现的判词贡献回开源词库时，用于自动建 GitHub Issue；未装则导出文件让用户手动粘贴。
  - **无 MCP 依赖**。
  - **内置资产**：`scripts/*.py`（取数/撒网/补词/护栏/出 Excel）、`references/`（废标对照总清单、商务线、技术线）、`data/keywords.json`（120+ 判词库）。
- **备注**：首次必跑 `uv run --project D:/Tools/Assembly/python/myenv python scripts/check_env.py` 自检环境。

### 4. web-search（深度联网搜索与下载 · 父 Skill 双轨架构）

- **用途**：面向深度联网搜索与信息下载的**父 Skill**。采用「父协调 + 双子 Skill 双轨独立搜索 + 多来源印证 + 双工具相互补台 + Agent 原生 `web_search`/`web_fetch` 兜底」架构，产出结构化中文报告并落盘 Markdown 素材文件（统一 schema，含来源标签与印证标记）。父 Skill 持有全部本地化/私有化/定制化约束与裁决逻辑；两个子 Skill 各自独立演进，上游更新可低成本跟进。
- **架构与子 Skill**：
  - **轨道1 · AnySearch（`web-search/anysearch-skill/`）**：源自上游 `anysearch-ai/anysearch-skill`（v3.0.1）**扁平并入**的子 Skill（**非独立 clone、无嵌套 `.git`**，故**不能** `git pull` 升级；升级走「下载上游文件覆盖 + 保留本仓库 `_load_env` 父级 `.env` 探测补丁」，详见 `web-search/README.md`）。经 `uv run --with requests python {SKILL_ROOT}/anysearch-skill/scripts/anysearch_cli.py` 调用。
  - **轨道2 · Firecrawl（`web-search/firecrawl/SKILL.md` 适配层 + 全局 `firecrawl` CLI）**：适配层封装官方 Firecrawl CLI（npm 全局安装，落 `D:\Tools\Assembly\nodejs\node_global`，v1.19.27），覆盖 search/scrape/crawl/map/agent/interact，功能等价 MCP 但无需运行 MCP 服务。上游 API 演进由适配层经 `gh api` 追踪 `firecrawl/firecrawl` 的 `openapi.json` 跟进。
- **外部依赖 / 外部工具 / 外部需求**：
  - **AnySearch 轨道**：`uv`（`uv run --with requests python`，不依赖本机 myenv）+ 网络；API Key 由**父级** `web-search/.env` 的 `ANYSEARCH_API_KEY` 加载（脚本 `_load_env` 三级探测：脚本同目录 → `anysearch-skill/` → `web-search/`）。
  - **Firecrawl 轨道**：全局 `firecrawl` CLI（Node.js 工具，已安装）；API Key 由 `firecrawl login` 写入全局凭据，**不入库、不落盘**到 `web-search/.env`。
  - **原生 `web_search` / `web_fetch`**：双轨均不可用时的最终兜底补偿通道。
  - **配套参考（已删除）**：原 `references/anysearch.md`、`references/firecrawl.md`、`references/orchestration.md` 已移除，知识已并入父 SKILL.md 与子 Skill 文档。
  - **网络访问**。
- **备注**：父 Skill 完全自包含、不依赖/不加载其他技能定义；路径一律相对路径（基于 `{SKILL_ROOT}` 注入），可移植部署任一目录不失效；隐私门禁（手机号/身份证/密码脱敏）前置。

### 5. code-review-combo（组合式代码审查 / Skill 与文本规则审计）

- **用途**：以父 `SKILL.md` 自编排，三路交叉验证（`ocr review` 原生审查 / `ocr delegate` 宿主委托主审 / `review-spd` 五焦点语义审查）经 `scripts/merge_reports` 确定性去重合并，产出**唯一合并审计报告**（人类可读 `.md` + 结构化 `.json`）。在既有程序代码审计基础上，经本地质量镜家族扩展支持**目录型 / 单文件型 Skill 结构审计**与**文本（规则、纪律）审计**；架构、五顶层键 Schema（`tool/mode/sources/findings/summary`）与单一写者契约不变，不新增第五路子技能，不引用 / 内联 / 调用任何外部 Skill。
- **外部依赖 / 外部工具 / 外部需求**：
  - **子技能（内嵌、自包含）**：`open-code-review-delegate`（委托模式确定性审查）、`review-spd`（五焦点语义深度审查）。二者均为纯提示词流程，无 shell / MCP 依赖。
  - **本地质量镜（按参数追加挂载）**：`local/skill-audit-dimensions.md`（SA-1~9，单文件型 SA-2 标 `⊘`）、`local/text-rules-audit.md`（TR-1~6）；`local/super-philosophy.md`（S.U.P.E.R）为全类型恒挂基线镜。严重度映射唯一权威在 `SKILL.md`，两镜只保留指针不重复定义。
  - **输入参数 `audit_target_type`**：`program-code` / `skill-dir` / `skill-file` / `text-rules` 四值，显式指定挂载镜组，无资格判定决策树、不反问用户。**缺省按目标形态推断**（目录 → `skill-dir`、单文件 → `skill-file`，无法判定才回退 `program-code`）；**非法取值回退 `program-code`** 并在报告注明。
  - **适用场景**：Git 工作区 / 单提交 / 分支区间审查；**非 Git 文件夹**（Stage1 `ocr scan` 整库 / 目录扫描，全 Key 失效走通用非 Git 委托分支）；目录型 / 单文件型 Skill 审计；文本规则 / 纪律审计；项目级自定义规则；结构化 JSON 接入下游。
  - **不适用**：非审查类任务（文档润色、需求分析、方案撰写）；形态不适用项按镜标 `⊘`，不进 `findings[]`。
  - **审查与执行严格分离**：审查阶段显式 `do-not-modify`；矛盾时输出单一权威报告，不并列多版。
- **备注**：本技能承接原根级单文件技能 `Skill-代码审查.md` 的能力（该文件已于 2026-08-03 删除）。当前内部版本 **1.2.0**；JSON 字段 `verified_by` 取四值 `ocr-only` / `delegate-only` / `review-spd-only` / `both`；`summary.severity_dist` 为严重度分布唯一权威字段，无顶层扁平 severity 别名。

### 6. playwright-360chrome（浏览器自动化 · 本地自建）

- **用途**：通过 Playwright（含 MCP 浏览器工具）实现浏览器自动化——导航网页、点击元素、填写表单、截图、提取数据、调试真实浏览器工作流。适用于需要真实浏览器而非静态抓取、涉及 Playwright MCP/浏览器工具/JS 渲染页面的场景。
- **外部依赖 / 外部工具 / 外部需求**：
  - **Playwright（Node.js 运行时）**：`node` + `playwright` 包；示例 `pw_launch.mjs` / `test_pw_userdata.mjs` 演示启动与用户态(userDataDir)复用登录态。
  - **360Chromex 内核**：本机指定 `D:\Tools\360Chrome\360chromex.exe` 作为 executablePath（禁止下载自带 Chromium）；复用登录态按 userDataDir 隔离。
  - **Playwright MCP**（可选）：经 Dynamic-mcp 或直连暴露 `browser_*` 工具。
  - **参考文档**：`scraping.md` / `selectors.md` / `testing.md` / `debugging.md` / `ci-cd.md`。
- **备注**：2026-08-03 新增技能（v2.0.0）；与环境硬约束一致——本机无 Docker，浏览器自动化走本地已装内核。

### 7. workbuddy-workspace-migration（工作区迁移 · 位于 `Workbuddy专属/`）

- **用途**：WorkBuddy 的本地数据存储架构与工作区迁移工作流。当重命名/移动工作区目录后会话消失、需要恢复丢失的对话，或诊断某些会话为何不可见时使用。
- **外部依赖 / 外部工具 / 外部需求**：
  - **Python 3**（标准库）：`scripts/migrate.py`（迁移）、`scripts/organize.py`（归档整理）、`scripts/purge.py`（清理）。
  - **无 MCP 依赖**；纯本地文件操作。
  - **`_user_meta.json`**：用户/工作区元数据。
- **备注**：本技能原位于仓库根 `workbuddy-workspace-migration/`，2026-08-03 整体迁入 `Workbuddy专属/` 子目录（与 `Skill-memory-consolidate.md`、`Skill-workflow-distill.md` 一并归置）。

### 8. chrome-devtools（Chrome DevTools 浏览器调试 · 目录型）

- **用途**：通过 Chrome DevTools MCP 服务器驱动本地浏览器（Chrome / 360Chromex 等）进行网页调试、浏览器自动化、性能分析（Lighthouse / Performance Insight）与网络检查的中文本地化技能；可任选 MCP 服务模式或 CLI 模式使用。
- **外部依赖 / 外部工具 / 外部需求**：
  - **Chrome DevTools MCP 服务器**：以**全局方式**安装（`npm install -g`，位于 `$(npm root -g)/chrome-devtools-mcp`），**禁用 `npx -y`**；首次工具调用时基于持久化 Chrome 配置自动启动浏览器。
  - **本地浏览器**：本机 Chrome / 360Chromex 内核；可复用已登录浏览器会话（连接已登录浏览器复用登录态）。
  - **无 Python / 无额外 shell 依赖**；CLI 模式与 MCP 服务模式功能等价。
- **备注**：承接浏览器调试/自动化场景，与 `playwright-360chrome`（Playwright 路线）互为补充；激活关键词含 Chrome DevTools、页面快照、元素交互、LCP/内存/可访问性分析、网络请求检查、控制台日志、网页截图。开发态 → 部署态副本同步统一走仓库级唯一入口 `scripts/deploy-skill.cjs`（`AGENTS.md` §7.7）；`localization/install.cjs`（原 `deploy.cjs`）是**部署态内部的全局安装 / 构建 / MCP 配置编排器**，不承担副本同步。早期布局的 `sync_and_deploy.cjs` / `mirror_to_target.cjs` 已在方案 A 下移除，本处旧引用一并更正（详见技能内 README 第 78 行）。

### 9. skill-forge（Skill 创建校验器 · 元技能双模）

- **用途**：目录型元技能（v4.0.0），兼具「创建新 Skill」与「校验既有 Skill 定义」双模能力——将模糊业务需求经"需求访谈 → 骨架选择 → 需求解析 → Skill 编写 → 确定性门禁与 11 维度校验"转化为合规 Skill 定义，或对既有 Skill 做全维度合规校验并默认输出结构化报告与差异修改清单。由原 `skill-creator` 与 `skill-checker` 合并而来（v3.0.0），v4.0.0 升级为目录型并落地 14 项借鉴资产与方案 A。
- **外部依赖 / 外部工具 / 外部需求**：
  - **无第三方外部依赖**：`scripts/` 下三个纯标准库脚本（确定性快速门禁、差异清单生成器、动态质量镜与判据反评）；网页端按同等判据人工核对，不因缺少脚本执行环境而跳过门禁。
  - 分层知识库：`references/` 五篇唯一权威（编写标准、11 维度 72 项校验标准、条件式报告模板、对照示例、渐进式加载与骨架决策树），`assets/skeletons/` 四种骨架模板。
- **备注**：校验模式采用方案 A 条件式双输出——默认仅输出报告 + 差异修改清单，完全合规时仅输出「✅ 无需修改 Skill」，仅按显式要求展开完整修正版且默认不写盘；`max_content_length` 默认 15000 字符（可配 1000–50000），`strict_mode` 与 `output_full_revision` 可选。

### 10. multi-file-analysis（多文件分析 + 知识图谱构建）

- **用途**：处理上传的多文件（PDF/DOCX/MD/TXT），做内容解析清洗、实体关系抽取、缺失与冲突识别（逻辑矛盾优先），构建标准化 JSON 知识图谱（节点-边列表），专为网页版 AI 对话分析设计。支持五类文档：市场分析/公文/商业合作/技术方案/融资方案，置信度按文档类型分别采用五套公式。
- **外部依赖 / 外部工具 / 外部需求**：
  - **无外部工具 / 无外部依赖**：纯提示词技能；由 AI 在对话中完成解析与抽取。
  - 输入支持 PDF、DOCX、MD、TXT（无图片/扫描件/Excel；表格仅 DOCX）。
  - 输出为标准化 JSON（UTF-8、2 空格缩进），可直接导入知识图谱工具或网页 AI。
- **备注**：合规提示——该技能 frontmatter 使用 `description: >` 多行写法且以 `instructions:` 承载指令（非标准 `---` 围栏 + 正文结构），在仓库的 Tier1 结构校验中会被标记 WARN，建议后续补标准 `---` 围栏。

### 11. find-skill-to-xml（扫描 Skill 生成 XML 标签）

- **用途**：扫描指定工作目录及其一级子目录，发现所有合规 Skill 定义文件（`SKILL.md` 或以 `Skill-` 开头的 `.md`），校验其 YAML 前置元数据完整性，提取 `name`/`description`，生成标准 XML 技能片段（`<available_skills>`）展示在对话中，用于 Skill 目录索引、批量发现、向外部系统提供清单。
- **外部依赖 / 外部工具 / 外部需求**：
  - **工具（Windows PowerShell 环境）**：`shell_status`、`shell_exec`、`local_folder_pick`（图形选目录；取消则回退默认 `D:\Documents\AI_MCP-Skill-CLI`）。
  - 命令语法须为 Windows PowerShell（仅 `;` 与 `|` 连接）。
  - 可选：当文件较多时，提示用 `uv run python script.py` 批量处理。
- **备注**：仅扫描一级子目录、不递归；不读取/修改/删除任何文件；不校验字段值合法性（仅查 name/description 非空）；重复 name 按修改时间保留最新。

### 12. promotion-writer（推广文章撰写）

- **用途**：面向微信公众号、小红书等中文社交平台的推广文案创作。要求高亲和力、强共鸣，轻快有节奏的行文 + 适量 emoji + 合理留白，多角度拆解产品亮点、锚定用户痛点、层层递进实现情感共情，最终以 Markdown 输出。
- **外部依赖 / 外部工具 / 外部需求**：
  - **无外部工具 / 无外部依赖**：纯提示词技能。
  - 不适用公文、学术报告、创意小说等严肃/虚构写作。
- **备注**：输出强调"有观点有结论 + 证据锚点 + 多维拆解 + 场景呼应痛点"。

### 13. ticktick（滴答清单智能任务解析创建器）

- **用途**：基于滴答清单 MCP 工具，将用户自然语言指令（单条/多条复合）智能解析、拆分、归类、设时间/优先级/标签，并**直接调用 MCP 工具真实创建/查询/修改任务**。含多任务拆分规则、开始时间推算、项目分配、标签分配、四象限优先级计算等完整推理链。
- **外部依赖 / 外部工具 / 外部需求**：
  - **滴答清单（TickTick）MCP 服务/工具**：必须已配置并连接；本技能不直接执行 shell，仅调用 MCP 工具（如 `create_task`、`batch_add_tasks`、`list_projects`、`list_tags`、`search_task` 等）。
  - 首次调用某工具前需向 MCP 服务询问验证工具名/参数可用性。
  - **无 shell 依赖**。
- **备注（隐私）**：该技能含硬编码家庭成员真实姓名与项目名（何晓勤/唐淼/小芝麻/张梵净、成都北站总包项目、中铁九天总包项目等），属用户明示保留的隐私内容；如对外分享仓库需注意。

### 14. code-audit-consolidation（多源代码审查整合收敛）

- **用途**：整合多视角、多切片的审计报告/代码分析报告/BUG 分析报告，通过提取、归一、去重、交叉分析、关联分析、冲突核查裁决（基于实际代码复查）、根因分析，产出唯一事源、直指底层根因、可落地执行的根治报告。
- **外部依赖 / 外部工具 / 外部需求**：
  - **无外部工具 / 无外部依赖**：纯提示词技能。
- **备注**：由 `Skill-多代码审计报告归一收敛.md` 重命名为 `Skill-多源代码审查整合收敛.md`（能力不变）；关键词：多源审查整合、缺陷去重归因、代码审计收敛、根因分析、BUG 根治。

### 15. external-tool-onboarding（外部工具引入评估与落地）

- **用途**：外部工具与外部资产的引入评估与接入落地通用工作流——当需要把一个第三方开源项目、命令行工具(CLI)、模型上下文协议服务器(MCP)或外部资产接入工作流时使用，覆盖评估、落地、验证闭环。
- **外部依赖 / 外部工具 / 外部需求**：
  - **无外部工具 / 无外部依赖**：纯提示词技能（评估对象为外部工具，本身不调用 shell/MCP）。
- **备注**：与 `github-personal-manager` 的「外部工具引入」环节衔接。

### 16. task-methodology-consolidation（任务方法论沉淀）

- **用途**：对当前对话会话做经验沉淀和方法论固化——将踩坑/避坑/失败/成功经验沉淀为开箱即用的结构化方法论文档，供后续任务复用。
- **外部依赖 / 外部工具 / 外部需求**：
  - **无外部工具 / 无外部依赖**：纯提示词技能。
- **备注**：典型触发词"方法论沉淀""任务复盘""经验总结"。

### 17. wechat-article-to-ima（微信公众号文章抓取入 ima 库）

- **用途**：按关键词检索微信公众号文章 → 抓取正文（一文章一 Markdown 文件）→ 批量存入腾讯 ima 知识库指定子目录 → 入库后复验内容完整性。含参数配置区（全部带默认值、零输入可执行）、任务卡 A/B/C 轮转（主词簇/变体词簇跨轮覆盖）、前置依赖检查（wechat-article-search / ima-skills / chrome-devtools）、完整性闸门（≥800 字且 ≥5 句号）、判重（带 `.md` 后缀）、四类过滤词族（中标/开工/招商/广告）、统一第 3 级有头采集（0 级仅解析中转直链，正文一律经有头 360Chromex CDP 取回）、限流退避与断点续跑。本技能只执行、不负责调度。
- **外部依赖 / 外部工具 / 外部需求**：
  - **技能 `wechat-article-search`**：微信公众号文章检索（用户提供检索脚本 `search_wechat.js`，本技能不内置）。
  - **技能 `ima-skills`（复数，非 `ima-skill`）**：目标 ima 知识库入库（创建媒体 / 对象存储上传 / 写入知识）。
  - **技能 `chrome-devtools`**：第 3 级正文采集唯一下游（真实可见的 360Chromex 有头实例 + CDP 端口）。
  - **0 级中转链解析**（`resolve_midlink.js` 经 CDP HTTP 端点）：只产出候选 mp 直链，不抓正文。
  - **`web-search` / `firecrawl`（已移除）**：统一第 3 级后不再需要 2 级无头兜底，依赖探测已删除。
  - **网络访问 + ima 知识库接口凭据**：必备，凭据不入进度文件/日志/产物。
  - **结构化进度文件**：`[workspace]/_progress.json`（任务卡状态、轮转序号、断点续跑依据）。
- **备注**：开发态为仓库内 `Workbuddy专属/wechat-article-to-ima/`（目录型，v1.4.0），部署态为 `wechat-article-to-ima/`（用户级 skills 目录，目录型），二者经 main 的 git blob 同步（AGENTS.md §7.2 已登记映射）；参数 `rotate_index`（0=主词簇 / 1=变体词簇，留空则两簇全搜）在「任务卡轮转规则」中引用，调度侧（WorkBuddy 定时任务）按 `card_id` 直接派卡；任务卡 A=总包 / B=城更 / C=全域土地，各对应固定 `folder_id` 与关键词簇。

---

## 三、外部依赖归类速查

| 依赖类别 | 涉及技能 |
|---|---|
| **联网搜索/抓取服务** | ref-material-writing、web-search（父 Skill + anysearch-skill 子目录 + Firecrawl CLI 双轨）、wechat-article-to-ima（检索依赖 wechat-article-search + 入库依赖 ima-skills + 正文采集依赖 chrome-devtools 有头实例） |
| **Firecrawl MCP** | ref-material-writing |
| **Firecrawl CLI（全局）** | web-search（轨道2 适配层，无需 MCP/Dynamic-mcp） |
| **Dynamic-mcp MCP** | ref-material-writing、web-search |
| **OfficeCLI（officecli）** | ref-material-writing |
| **滴答清单(TickTick) MCP** | ticktick |
| **git + gh CLI** | github-personal-manager、（tender-review-kit 可选用于贡献） |
| **Playwright + 360Chromex** | playwright-360chrome |
| **Chrome DevTools MCP（全局）** | chrome-devtools |
| **Python + pip 包（python-docx/pypdf/openpyxl/requests）** | tender-review-kit、web-search、ref-material-writing（经 uv 环境） |
| **系统命令（pdftotext / PowerShell / bash / node）** | tender-review-kit、find-skill-to-xml、playwright-360chrome |
| **无任何外部依赖（纯提示词）** | multi-file-analysis、promotion-writer、file-structure-organizer、code-audit-consolidation、code-review-combo（子技能） |
| **仅 Python 标准库（零第三方包）** | skill-forge（目录型，`scripts/` 三脚本） |

---

## 四、版本与发布说明

- 本仓库统一以 **git 标签 `v1.0.0`** 标记首个发布快照（作用于整个仓库，包含所有技能 Definition 与脚本）。
- 各技能自身的演进版本记录在其 frontmatter 的 `version` 字段（如 `ref-material-writing` 5.0.0、`web-search` 1.0.0、`code-review-combo` 1.2.0、`playwright-360chrome` 2.0.0、`find-skill-to-xml` 1.1.0 等），与仓库 git 标签相互独立。
- 当前仓库最新标签为 **`v2.2.1`**（2026-08-02 发版）；`github-personal-manager` 随仓库版本演进，无独立 frontmatter 版本号。
- 日常修改遵循仓库节奏：编辑技能 → 建 `feat/xxx` 分支 → 提交（自动跑 Tier0+1 门禁）→ 推送 → 开 PR → 合并 main；推送/PR 由云端 CI（Tier5）兜底。

---

## 五、仓库内辅助体系（非技能）

- `scripts/smoke/`：五层冒烟测试框架（Tier0 密钥扫描 / Tier1 结构 / Tier2 合规 / Tier3 运行时 / Tier4 触发）+ `run_all.py` 编排器，用于对技能 Definition 做质量门禁；2026-08-03 新增 `test_worktree.sh`（多工作树并行开发 SOP 契约测试）。
- `.githooks/pre-commit`：提交时自动跑 Tier0+1。
- `.github/workflows/smoke.yml`：云端 CI（Tier5），push 到 main 与开 PR 时触发；2026-08-03 升级 actions 至 v7（消除 Node.js 20 弃用警告）。CI 门禁：`smoke` 为**恒运行基础门禁**（meta/无可判定 scope 变更升级全量 tier0-3+5，其余跑 tier0 密钥/忽略门禁），`smoke-scoped` 按 scope 附加深化（tier1/2+5，不列入 main 分支保护）；main 分支保护（classic protected branch，2026-08-21 由 ruleset 切换）required checks 仅含 `smoke`。
- `multi-worktree-parallel-merge-sop.md`：原 2026-08-03 新增的总体方案文档已于 2026-08-06 移除，能力内聚至 `github-personal-manager` 的 `sop_worktree_add.sh` / `sop_worktree_cleanup.sh` / `sop_worktree_merge.sh` 三件套。
- `Memory-Data/`：用户记忆/知识库（仅 `.md` 入库；非 `.md` 文件经 `.gitignore` 排除，本地保留）。本批新增 `协作方式约定_四象限_定制版.md` / `协作方式约定_四象限_通用版.md`，并将 `用户画像分析报告_土木工程主业版.md` 重命名为 `用户画像分析报告.md`；新增 `MEMORY.md` 索引文件（逐日工作日志与跨会话记忆，仅 `.md` 入库）。
- `Workbuddy专属/`：归置与 WorkBuddy 紧密耦合的专属技能/文件（`workbuddy-workspace-migration`、`Skill-memory-consolidate.md`、`Skill-workflow-distill.md`）。
- `codebase-memory/`：codebase-memory-mcp 运行时工具的目录骨架、文档与脚本（已被仓库跟踪）；真实的 `codebase-memory-mcp.exe`（约 282MB，超 GitHub 单文件 100MB 上限）不入库，以占位文件 + 下载说明提示自行获取；该目录被 .gitignore 部分忽略（仅 exe 与含密钥的 provider 配置不入库）——注意它不属于「活跃技能」，是工具运行时资源。
- `scripts/deploy-skill.cjs`：**仓库级唯一「开发态 → 部署态」同步器**（零第三方依赖）；运行时解析 `AGENTS.md` §7.2 全量注册表取映射，支持 `sync` / `verify` / `--dry-run` / `expand` / `prune` 能力组合、`--json` 输出与跨平台路径探查。`scripts/deploy-manifest.json` 只存部署形态差异（不含映射），`scripts/smoke/test_deploy_skill.py` 为其离线回归（含注入缺陷反向测试），登记于 `scripts/smoke/test_manifest.py`。

### 18. policy-audit（投保人视角保险合同审计 · 目录型）

- **用途**：以投保人 / 被保险人 / 受益人立场审计用户上传的任一商业保险合同（养老 / 年金 / 分红 / 重疾 / 医疗 / 保障 / 寿险 / 万能型），产出大白话、结构化、结论先行的 HTML 报告并可转 PDF。全矩阵审计（A—J 十组 + K 组专项速查 + L 组销售承诺比对）、文件绝对路径核验与全量阅读、初析后交互补问与裁决、所有数字脚本重算、原文引用定位、必述风险清单；面向不具保险 / 法律 / 金融专业知识的投保人。
- **外部依赖 / 外部工具 / 外部需求**：Python 环境（PyMuPDF 用于 PDF 提取与验证，经 uv 调用）；360Chromex（可选，仅转 PDF 时，headless 隔离 profile）；联网核实利率 / CPI / 医院等级 / 法规（标注来源与日期）。无密钥、无外部 API 依赖。
- **备注**：开发态为仓库内 `policy-audit/`（目录型，v1.4.0），部署态为 `policy-audit/`（用户级 skills 目录，目录型），二者经 main 的 git blob 同步（AGENTS.md §7.2 已登记映射）。10 文件自包含（含需求4的销售承诺比对 reference），无个性化信息硬编码，通用适配任一商业保险合同。


---

## 六、开发态 / 部署态副本管理

- **权威登记**：`AGENTS.md` §7.2 主表（已部署）+ §7.2.1 补充表（未部署 / 外部安装体 / 已移除）构成全量注册表；本文件不另存一份映射。
- **判据**：技能是否有部署态副本，只以用户级 `C:/Users/<username>/.workbuddy/skills/` 下是否存在对应目录为据，与目录型 / 单文件型形态无关；部署态目录名 = 主定义文件 `SKILL.md` 的 YAML `name`（外部安装体除外）。
- **生命周期**：写操作落开发态、部署态写须大白话告知并授权、审计测试优先开发态、闭环后回流与打扫、PR 全绿合并后以 main blob 覆盖部署并同步维护登记——全部细则见 `AGENTS.md` §7.6，本处只作指针、不重述。
- **同步入口**：所有覆盖部署一律经 `scripts/deploy-skill.cjs`（§7.7）；项目级 `deploy.js` 仅作薄包装，非同步功能的脚本按实际功能命名。
- **本轮落地（2026-11-12，PR #234 / #235 / #236）**：`Workbuddy专属` 两份 `deploy.js` 改为薄包装（共享 `Workbuddy专属/deploy-skill-wrapper.cjs`）；`open-medical-skills/scripts/deploy.mjs` 统一为 `deploy.js`；`chrome-devtools/localization/deploy.cjs` 按实际功能改名 `install.cjs`。三处均新增 / 更新项目级 `deploy-manifest.json` 登记 `preserve` / `exclude` / 联网刷新下沉。裁决表与实测值见 `AGENTS.md §7.2 / §7.7`，历史流水见 `CHANGELOG.md [2026-11-12]`。
- **部署态回流闭环（2026-11-12，PR #237）**：`deep-discuss` 部署态副本中未回流的「持久化感知探活协议」增强已按其 `dir` scope 走 worktree + PR 回流开发态，合并后以 fresh main 的 git blob 覆盖部署，双态漂移消除；同步器兜底 manifest 同步补登 `ref-material-writing/LICENSE` 排除。细则见 `AGENTS.md §7.2 / §7.6.3 / §7.7`，历史流水见 `CHANGELOG.md [2026-11-12]`。
