# 中文医学分析助手 · 可移植安装包（open-medical-skills）

> 本文件是**唯一事源（Single Source of Truth）**：部署、更新、配置、使用、仓库纪律全部以本文件为准。任何 Agent 阅读本文件后，应能**自动、自主**完成「部署安装」与「跟随上游演进更新」两件事务，无需人工中转。

---

## 模块一 · 项目概述

**这是什么**：一个把「Open-Medica/open-medical-skills 原生医学 AI 技能」封装为**中文可移植安装包**的父技能工程。它面向四个场景：

- **场景①**：用户描述**症状** → 分析病情 / 病因 / 可能的疾病 / 诊疗建议。
- **场景②**：用户提供**检验或检查报告** → 分析病情 / 病因 / 建议，并评估诊疗方案。
- **场景③（v1.2.0 新增）**：用户要求**多学科会审（MDT）/ 医生视角会诊意见稿** → 在场景①/②基础上模拟多专科会审，或输出供与主管医师探讨的拟诊与方案草案。
- **场景④（核心，v1.3.0 新增 / v1.3.2 交互式闭环）**：用户上传 **≥1 份多学科报告**（血清学/生化/肝肾功/甲功/肿瘤标志物、CT/彩超/MRI 影像描述文本、基因检测、激素激发试验、心理评估等）→ 按**多报告语义**执行「多输入 → 归集 → 交叉 → 综合 → MDT」，并按器官/学科/时间轴做体系化纵向趋势分析。**v1.3.2 交互式闭环（取代 v1.3.1 默认闭环）**：上传报告后走三道门控——①先结构化访谈至信息充分（信息不足先访谈，不凭空补全、不以有限分析替代）；②以交互方式推荐最优流程；③**待用户显式确认后才执行**。推荐规则：多份报告默认推荐「多学科综合 + 多器官综合 + 时间线」闭环；单份报告默认推荐「场景④」闭环但**跳过综合与 MDT**。

**能做什么**：

- 通过父技能统一做**中文适配**、**循证分析纪律（循证检索、结构化访谈、交叉/融合/多维分析、地域默认预设）**、**默沙东诊疗手册（MSD Manuals 中文版）参考源注入**，以及 **v1.2.0 循证量化标注（GRADE 确定性 / 置信度校准 / 似然比与验前验后 / 诊断试验评价 / 排除审计 / hinge 决策树）**；**v1.3.0 新增多报告语义编排**：多学科报告归集、跨报告/跨学科/跨器官交叉、CT/彩超/MRI 影像描述文本处理、纵向时间线（变化率/基线偏离/体积变化）与内嵌 MDT。
- 通过 4 个原生子技能覆盖上述两大场景：
  - `clinical-differential-diagnosis`（鉴别诊断）
  - `lab-result-interpreter`（检验结果解读）
  - `clinical-treatment-plan-generator`（诊疗方案生成与评估）
  - `drug-interaction-checker`（药物相互作用安全检查）

**不能做什么（边界）**：

- 不替代医生，不给出确诊、不开具处方、不承诺疗效。
- 不修改上游原生技能内容（父子解耦，见模块三）。
- 四个原生子技能已作为 **vendored 副本提交进本仓库**（离线可用、确定性部署）；`upstream/` 仅作同步缓存，不入库。

**许可证**：MIT（原生技能与父技能均遵循 MIT）。

**免责声明**：本助手基于公开医学资料与 AI 技能做信息整合，仅供健康理解与就医参考，**不构成诊断、治疗或用药建议**，不能替代执业医师的当面评估。急症请立即就医。

---

## 模块二 · 前置条件

| 依赖 | 版本要求 | 用途 | 缺失时 |
|------|----------|------|--------|
| `node` | ≥ 16 | 运行 `scripts/deploy.js`（部署薄包装）与仓库级唯一入口 `scripts/deploy-skill.cjs` | 部署无法进行 |
| `python` | ≥ 3.8 | 运行 `sync_openmedical.py`（同步） | 无法跟进上游 |
| `git` | ≥ 2.30 | 同步时克隆/拉取上游仓库 | 同步无法刷新上游缓存 |
| 网络 | 可访问 `github.com` | 同步时拉取 `Open-Medica/open-medical-skills` | 仅能离线部署已入库副本 |
| 目标路径 | 目标 Agent 的 `skills` 目录存在或可创建 | 接收安装产物 | 部署失败 |

> 说明：`git` 默认取 PATH 中的 `git`；若需指定，可设环境变量 `GIT_BIN`（如 `GIT_BIN="D:/Tools/Assembly/git/bin/git.exe" python scripts/sync_openmedical.py`）。`python` 同理可用 `PYTHON_BIN` 指定。

---

## 模块三 · 目录结构与父子框架（解耦边界）

```
open-medical-skills/                ← 父技能包根目录（本仓维护，可移植）
├── SKILL.md                        ← 父技能主定义文件（Agent 阅读、执行；本地化改造层）
├── README.md                       ← 本文件（唯一事源）
├── VENDORING.md                    ← vendored 同步纪律（硬规则）
├── config.json                     ← 部署配置（上游地址、目标、技能清单；单一事实源）
├── .gitignore                      ← 排除 upstream/（同步缓存，不入库）
├── deploy-manifest.json            ← 部署形态差异（upstream/ 排除、联网刷新下沉说明）
├── scripts/
│   ├── deploy.js                   ← 开发态 → 部署态同步薄包装（转发仓库级唯一入口）
│   ├── sync_openmedical.py         ← 主同步脚本：刷 upstream 缓存 → 刷新 vendored 副本
│   ├── ebm_calculator.py           ← 【v1.2.0 新增】循证统计计算（诊断四格表/NNT/验前验后，纯标准库）
│   └── timeline_calc.py            ← 【v1.3.0 新增】时间线趋势计算（变化率/基线偏离/影像体积变化，纯标准库）
├── references/
│   ├── evidence-methods.md         ← 【v1.2.0 新增】循证方法速查（GRADE/置信度/似然比/诊断试验/排除审计）
│   ├── multi-report-synthesis.md   ← 【v1.3.0 新增】多学科报告综合（多输入→归集→交叉→综合→MDT）
│   ├── timeline-analysis.md        ← 【v1.3.0 新增】体系化时间线（检验趋势/影像动态/增量更新）
│   └── imaging-text-analysis.md    ← 【v1.3.0 新增】CT/彩超/MRI 影像描述文本处理
├── THIRD_PARTY_NOTICES.md          ← 【v1.2.0/v1.3.0 新增】第三方来源致谢与许可（CC BY 4.0 / MIT）
├── clinical-differential-diagnosis/   ← 【子·vendored 副本，进库】
│   ├── SKILL.md
│   └── .upstream_version
├── lab-result-interpreter/            ← 【子·vendored 副本，进库】
├── clinical-treatment-plan-generator/ ← 【子·vendored 副本，进库】
├── drug-interaction-checker/          ← 【子·vendored 副本，进库】
└── upstream/                       ← 【缓存】原生 Open-Medica/open-medical-skills 克隆
                                      （gitignored，不入版；仅 sync 脚本使用）
```

**解耦原则（硬规则）**：

1. **父侧可改**：`SKILL.md`、`README.md`、`VENDORING.md`、`config.json`、`scripts/`（含 `ebm_calculator.py`、`timeline_calc.py`）、`references/`（含四个方法文件）、`THIRD_PARTY_NOTICES.md`、`.gitignore`、`deploy-manifest.json` —— 由本仓（AI_MCP-Skill-CLI）定制维护；v1.2.0/v1.3.0 增强全部落在父侧，四个子技能仍为零补丁（v1.3.0 的多报告语义编排、影像文本处理、时间线方法均父侧实现）。
2. **子侧只读**：四个子技能目录内的 `SKILL.md` 是 Open-Medica 上游的**逐字副本、零本地补丁**；仅由 `sync_openmedical.py` 产生与刷新，父侧任何脚本、文档、人工都不得改写其中内容。
3. **部署产物形态**：四个 vendored 子技能**内嵌于父技能目录 `open-medical-skills/` 之内**（与上方目录树、以及 `SKILL.md` 的 `{SKILL_ROOT}/<子技能>/SKILL.md` 相对路径一致），随父技能包整体部署到目标 Agent 的 `skills/open-medical-skills/`；父通过「读取子目录 SKILL.md 执行」使用子。父子解耦**不靠目录并列实现**，而是靠第 2 条的硬规则：子技能是 Open-Medica 上游的逐字副本、零本地补丁，父侧任何脚本/文档/人工都不得改写子技能内容；子技能也不单独作为顶层技能被 Agent 激活。

---

## 模块四 · 配置说明（config.json）

| 字段 | 含义 | 是否常改 |
|------|------|----------|
| `upstream.repo` | 原生仓库地址 | 否 |
| `upstream.branch` | 跟踪分支（默认 `main`） | 否 |
| `upstream.skills_subdir` | 原生技能在仓库内的子目录（默认 `skills`） | 否 |
| `native_skills` | 要 vendored 的原生技能名数组（对应模块一四个技能） | 偶尔（增减能力时） |
| `parent_skill_name` | 父技能在目标端安装的目录名（默认 `open-medical-skills`） | 否 |
| `targets` | 部署目标列表，每项含 `agent`（标识）与 `skills_dir`（目标 Agent 的 skills 目录，`~` 表示用户主目录） | 是（按本机实际环境） |
| `merck_manual` | 默沙东诊疗手册中文参考源链接 | 否 |

修改 `targets` 以适配你本机的 Agent 安装位置；例如 WorkBuddy 用户技能目录通常为 `~/.workbuddy/skills`。

---

## 模块五 · 一键部署（薄包装 → 仓库级唯一入口）

`scripts/deploy.js` 是**薄包装**，自身不含同步实现：它按 `config.json` 的 `parent_skill_name` + `native_skills` 组装技能名，逐个调用仓库级唯一入口 `scripts/deploy-skill.cjs`（`AGENTS.md §7.7`）。映射关系由该入口运行时解析 `AGENTS.md §7.2` 取得，不在本包另存一份。

**与旧 `deploy.mjs` 的差别（重要）**：旧版用 `fs.cpSync` 拷工作树并 `fs.rmSync` 删目标，既违反 §7.3「部署态以 main 的 git blob 为唯一权威」，也会误删部署态专有物。现版从 **main 的 git blob 逐字节重建**，写后校验三项判据（逐字节 == blob / `hash-object --no-filters` == blob sha / CR = 0），**默认只写不删、不执行任何外部命令**，`prune` 恒关闭。

部署**默认离线**（直接用已入库的 vendored 副本），**幂等**，须在仓库或其 worktree 内运行。

```bash
cd open-medical-skills
node scripts/deploy.js                       # 覆盖部署到 config.json 全部 targets
node scripts/deploy.js --target workbuddy   # 仅某个 Agent
node scripts/deploy.js --to <skills 根>     # 显式指定 skills 根（忽略 targets）
node scripts/deploy.js --dry-run            # 预演，不写盘
node scripts/deploy.js --verify             # 只校验三项判据，不写盘
node scripts/deploy.js --ref <引用>         # 内容来源（默认 main）
node scripts/deploy.js --sync               # 先联网刷新 vendored 副本，再部署
```

`--sync` 是**唯一联网入口**：显式触发 `scripts/sync_openmedical.py`（Python 解释器可用 `PYTHON_BIN` 指定），会改动开发态 vendored 副本，须另行走开发态 PR 提交；覆盖部署本身恒离线。该「联网下载 / 展开」需求按 §7.7 下沉到项目级实现，`deploy-manifest.json` 的 `expand` 刻意留空。

同步范围为 `AGENTS.md §7.2` 登记的 5 行，部署完成后目标 `skills/` 下同时存在两种形态：

```
skills/
├── open-medical-skills/              ← 父技能包（本包定制，含内嵌 vendored 子技能）
│   ├── SKILL.md / README.md / VENDORING.md / config.json / .gitignore
│   ├── scripts/  deploy-manifest.json
│   └── clinical-differential-diagnosis/ 等 4 个子目录（父按 {SKILL_ROOT}/<子技能>/SKILL.md 读取）
├── clinical-differential-diagnosis/  ← 独立顶层技能（§7.2 已登记，可被 Agent 单独激活）
├── clinical-treatment-plan-generator/
├── drug-interaction-checker/
└── lab-result-interpreter/
```

> **部署形态（更正旧表述）**：四个 vendored 子技能**既**内嵌于父包目录（供父技能按相对路径读取），**也**作为 `skills/` 下的独立顶层目录存在（`AGENTS.md §7.2` 已逐行登记，实测部署态存在且 `SKILL.md` 的 YAML `name` 与目录名一致）。旧版 README 称「子技能不作为独立兄弟目录、不单独被 Agent 激活」与实测不符，已更正。薄包装两种形态都同步。

> 备选原生安装方式（无需本包也可，但缺少中文适配与默沙东注入）：
> `npx skills add Open-Medica/open-medical-skills --skill <技能名> -a <agent>`
> 或先 `npm i -g @openmedica/cli` 再 `oms install <技能名> --agent <agent>`。

---

## 模块六 · 跟随上游演进（Agent 自主更新）

上游 `Open-Medica/open-medical-skills` 会持续更新。本包通过 `scripts/sync_openmedical.py` 把四个原生子技能作为 vendored 副本同步到最新（同时刷新 `upstream/` 缓存并写回 `.upstream_version`）。

### 触发词（用户显式指令）

当用户明确说出以下任一意图时，即触发「跟进上游」动作：

- 「更新上游」/「同步上游」/「同步子技能」
- 「跟进 Open-Medica 演进」/「拉取最新医学技能」
- 「把原生技能更新到最新」

### Agent 执行步骤（读本章节即可自主完成）

1. 确认当前工作目录为本包根（`open-medical-skills/`）。
2. 运行主同步脚本（联网，best-effort）：
   ```bash
   python scripts/sync_openmedical.py
   ```
   该脚本会：确保 `upstream/` 缓存最新 → 文件级复制四子技能到顶层 vendored 目录 → 写回 `.upstream_version`。
3. 验证一致性（可选）：
   ```bash
   python scripts/sync_openmedical.py --check-drift
   ```
4. 预览改动（谨慎）：
   ```bash
   python scripts/sync_openmedical.py --dry-run
   ```
5. 将变动提交进本仓库（遵循 `AGENTS.md` 纪律，详见模块九）；合并回 main 后重新部署：`node scripts/deploy.js`（默认从 fresh main 的 blob 取内容，无需再加 `--sync`）。

---

## 模块七 · 使用方式（两大场景触发）

部署后，在目标 Agent 中调用父技能 `open-medical-skills` 即可。父技能会按场景路由到原生子技能：

- **场景①（症状分析）**：告诉 Agent 你的症状，它会读取 `clinical-differential-diagnosis` 给出病因方向、可能疾病、就诊与初步建议，并以默沙东诊疗手册交叉核对。
- **场景②（报告/方案分析）**：提供检验/检查报告，它会用 `lab-result-interpreter` 解读异常、用 `clinical-treatment-plan-generator` + `drug-interaction-checker` 生成并评估诊疗方案，再交叉核对默沙东资料。
- **场景③（MDT 会审 / 医生视角会诊意见稿，v1.2.0 新增）**：要求多学科会审或医生视角结论时，父技能在场景①/②基础上模拟多专科视角并汇总共识/分歧，或输出**供与主管医师探讨的拟诊与方案草案**——非确诊、非处方，具体剂量标「需医师核定」。
- **场景④（多学科报告综合 / 体系化时间线，v1.3.0 新增 / v1.3.2 交互式闭环）**：上传 ≥1 份多学科报告（血清学/生化/肝肾功/甲功/肿瘤标志物、CT/彩超/MRI 影像描述文本、基因检测、激素激发试验、心理评估等），按**多报告语义**执行「多输入 → 归集 → 交叉 → 综合 → MDT」：生成报告清单（含 PHI 检查）、归集矩阵（器官/学科/时间轴）、交叉分析（跨报告/跨学科/跨器官/矛盾检测）、体系化时间线（检验变化率与个人基线偏离、影像结节大小/密度/新发变化）、MDT 会审四栏与待办清单。**三道门控（v1.3.2）**：①结构化访谈至信息充分（信息不足先访谈）；②交互推荐最优流程；③用户显式确认后才执行。多份默认推荐「多学科综合+多器官综合+时间线」闭环，单份默认推荐场景④闭环但跳过综合与 MDT。影像文本归纳非放射报告，须专科医师复核；非确诊非处方。

v1.2.0 起，常规输出在原有基础上增加 GRADE 证据等级、置信度 `[H/M/L]` 与待办清单；涉及诊断试验时可用 `python scripts/ebm_calculator.py` 计算似然比与验前验后概率（纯标准库、离线）。v1.3.0 起，`python scripts/timeline_calc.py --mode values --points "日期=值,..."` 计算检验趋势，`--mode imaging --points "日期=直径:密度,..."` 比对影像变化；方法细则见 `references/multi-report-synthesis.md`、`timeline-analysis.md`、`imaging-text-analysis.md`。

所有输出均为**中文**，并附**免责声明**。详见 `SKILL.md`。

---

## 模块八 · 故障排查

| 现象 | 可能原因 | 处理 |
|------|----------|------|
| `config.json 解析失败` | 文件被手改损坏 | 用 JSON 校验工具检查括号/引号 |
| 部署时 `vendored 子技能缺失` | 尚未同步或上游更名 | 运行 `python scripts/sync_openmedical.py` 刷新 |
| `git clone 失败` | 网络/代理无法访问 github.com | 检查网络，或手动 `git clone` 到 `upstream/` |
| 同步脚本找不到 git | PATH 无 git 或沙箱限制 | 用 `GIT_BIN` 指定绝对路径 |
| 目标目录写入失败 | 路径不存在或无权限 | 确认 `config.targets[].skills_dir` 正确且有写权限 |
| 技能未出现在 Agent 中 | 目标路径不对或未重启 Agent | 核对 `skills_dir`，重启 Agent 让其扫描新技能 |
| 中文适配不生效 | 调用的不是父技能而是原生技能 | 确认调用入口为 `open-medical-skills`（父） |

---

## 模块九 · 仓库纪律须知（本包位于 AI_MCP-Skill-CLI 内）

本安装包存放于 `D:\Documents\AI_MCP-Skill-CLI\open-medical-skills`，该目录是 GitHub 仓库 `AI_MCP-Skill-CLI`（你的远端仓库(origin) 为 `zhangweildlh/AI_MCP-Skill-CLI`）的子目录，须遵循其纪律（详见仓库根 `AGENTS.md`）。

1. **scope 登记前置**：`open-medical-skills` 属「目录型 Skill」，其 scope 标识为 `dir/open-medical-skills`，**必须先在 `AGENTS.md` 第 2.1 章登记**，否则 worktree 提交会被 pre-commit 拦截（无法从分支名解析 scope）。
2. **两步走（硬顺序）**：
   - 第一步（meta 变更）：在独立分支修改 `AGENTS.md` 登记 `dir/open-medical-skills`，提交、推送(push)到 origin、开 PR、合并(main)。
   - 第二步（dir 变更）：上述合并后，用 worktree 流程（`feat/open-medical-skills-<topic>-<14位时间戳>`）提交本包全部文件，提交、推送、开 PR、合并。
   - 顺序不可颠倒：未登记 scope 前，第二步的 worktree 提交必被 pre-commit 拒绝。
3. **只推自有 fork(origin)**，不推上游；破坏性操作需显式授权。
4. 本包内 `upstream/` 由 `.gitignore` 排除，不会进入版本库；四个子技能目录（vendored 副本）**会**进入版本库。

> 实际操作命令序列（在已登录 `gh` 的终端执行）见随本包一同交付的「部署 Playbook」（由交付方提供），其中已规避已知的 `git branch <分支> main` 显式起点缺陷，统一改用「从 HEAD 建分支 → 再挂工作树」的两步法。
