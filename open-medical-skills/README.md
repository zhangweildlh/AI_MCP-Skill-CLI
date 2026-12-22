# 中文医学分析助手 · 可移植安装包（open-medical-skills）

> 本文件是**唯一事源（Single Source of Truth）**：部署、更新、配置、使用、仓库纪律以本文件为准。vendored 同步纪律的非重叠硬规则见 `VENDORING.md`。

**速查索引**

| 适用场景 | 对应章节 |
|---|---|
| 了解本技能做什么、适用边界 | `## 模块一 · 项目概述` |
| 确认运行依赖 | `## 模块二 · 前置条件` |
| 理解文件结构与父子解耦 | `## 模块三 · 目录结构与解耦边界` |
| 修改配置 | `## 模块四 · 配置说明` |
| 部署到 Agent / 跟进上游同步 | `## 模块五 · 部署与同步` |
| 在 Agent 中使用 | `## 模块六 · 使用方式` |
| 排查部署 / 同步故障 | `## 模块七 · 故障排查` |
| 遵守仓库提交纪律 | `## 模块八 · 仓库纪律须知` |

---

## 模块一 · 项目概述

**定位**：把「Open-Medica/open-medical-skills 原生医学 AI 技能」封装为**中文可移植安装包**的父技能工程，以父编排 + 4 个 vendored 子技能副本实现。

**四大场景**：

- **① 症状分析**：用户描述症状 → 读取 `clinical-differential-diagnosis`，给出病因方向、可能疾病、就诊科室与初步处置方向，以默沙东诊疗手册交叉核对。
- **② 报告 / 方案分析**：用户提供检验或检查报告 → 用 `lab-result-interpreter` 解读异常，用 `clinical-treatment-plan-generator` + `drug-interaction-checker` 生成并评估方案。
- **③ 多学科会审 / 会诊意见稿**：用户要求 MDT 或医生视角结论 → 在场景①/②基础上汇总多专科视角，输出供主管医师探讨的拟诊与方案草案。
- **④ 多学科报告综合 / 时间线**：用户上传 ≥1 份多学科报告 → 「多输入 → 归集 → 交叉 → 综合 → MDT」，按器官 / 学科 / 时间轴做体系化趋势分析。

**场景④的三道门控**（上传报告后强制执行）：①结构化访谈至信息充分（信息不足先访谈，不凭空补全）；②交互推荐最优流程；③用户显式确认后才执行。推荐规则：多份报告默认「多学科综合 + 多器官综合 + 时间线」闭环；单份报告默认场景④闭环但**跳过综合与 MDT**。影像文本归纳非放射报告，须专科医师复核。

**能力来源**：父技能提供中文适配、循证分析纪律（循证检索 / 结构化访谈 / 交叉融合多维 / 地域预设）、默沙东参考源注入、循证量化标注（GRADE / 置信度 / 似然比 / 诊断试验评价 / 排除审计 / hinge 决策树）与多报告语义编排（多学科归集、跨报告交叉、CT / 彩超 / MRI 影像描述文本处理、纵向时间线）。子技能提供鉴别诊断、检验解读、方案生成、药物相互作用检查四项原生能力。

**边界**：不替代医生、不确诊、不开处方、不承诺疗效；不修改上游原生技能内容。输出均为中文并附免责声明；急症请立即就医。

**许可证**：MIT（原生技能与父技能均遵循 MIT）。

---

## 模块二 · 前置条件

| 依赖 | 版本要求 | 用途 | 缺失时 |
|------|----------|------|--------|
| `node` | ≥ 16 | 运行 `scripts/deploy.js`（部署薄包装）与仓库级唯一入口 `scripts/deploy-skill.cjs` | 部署无法进行 |
| `python` | ≥ 3.8 | 运行 `scripts/sync_openmedical.py`（同步） | 无法跟进上游 |
| `git` | ≥ 2.30 | 同步时克隆 / 拉取上游仓库 | 同步无法刷新上游缓存 |
| 网络 | 可访问 `github.com` | 同步时拉取 `Open-Medica/open-medical-skills` | 仅能离线部署已入库副本 |
| 目标路径 | 目标 Agent 的 `skills` 目录存在或可创建 | 接收安装产物 | 部署失败 |

`git` 与 `python` 默认取 PATH 中的可执行文件；需指定时分别设环境变量 `GIT_BIN`、`PYTHON_BIN`（如 `GIT_BIN="D:/Tools/Assembly/git/bin/git.exe" python scripts/sync_openmedical.py`）。

---

## 模块三 · 目录结构与解耦边界

```
open-medical-skills/                ← 父技能包根目录（本仓维护，可移植）
├── SKILL.md                        ← 父技能主定义文件（Agent 阅读、执行）
├── README.md                       ← 本文件（唯一事源）
├── VENDORING.md                    ← vendored 同步纪律（非重叠硬规则）
├── config.json                     ← 部署配置（单一事实源）
├── .gitignore                      ← 排除 upstream/（同步缓存，不入库）
├── deploy-manifest.json            ← 部署形态差异
├── scripts/
│   ├── deploy.js                   ← 开发态 → 部署态同步薄包装
│   ├── sync_openmedical.py         ← 同步脚本：刷 upstream 缓存 → 刷新 vendored 副本
│   ├── ebm_calculator.py           ← 循证统计计算（诊断四格表 / NNT / 验前验后，纯标准库）
│   └── timeline_calc.py            ← 时间线趋势计算（变化率 / 基线偏离 / 影像体积变化，纯标准库）
├── references/
│   ├── evidence-methods.md         ← 循证方法速查（GRADE / 置信度 / 似然比 / 排除审计）
│   ├── multi-report-synthesis.md   ← 多学科报告综合（多输入 → 归集 → 交叉 → 综合 → MDT）
│   ├── timeline-analysis.md        ← 体系化时间线（检验趋势 / 影像动态 / 增量更新）
│   └── imaging-text-analysis.md    ← CT / 彩超 / MRI 影像描述文本处理
├── THIRD_PARTY_NOTICES.md          ← 第三方来源致谢与许可
├── clinical-differential-diagnosis/   ← 【子·vendored 副本，进库】
│   ├── SKILL.md
│   └── .upstream_version
├── lab-result-interpreter/            ← 【子·vendored 副本，进库】
├── clinical-treatment-plan-generator/ ← 【子·vendored 副本，进库】
├── drug-interaction-checker/          ← 【子·vendored 副本，进库】
└── upstream/                       ← 【缓存】原生仓库克隆（gitignored，不入版）
```

**解耦边界**：

1. **父侧可改**：`SKILL.md`、`README.md`、`VENDORING.md`、`config.json`、`scripts/`、`references/`、`THIRD_PARTY_NOTICES.md`、`.gitignore`、`deploy-manifest.json` 由本仓定制维护。
2. **子侧只读**：四个子技能目录内的 `SKILL.md` 是 Open-Medica 上游的逐字副本、零本地补丁，仅由 `sync_openmedical.py` 产生与刷新，父侧任何脚本 / 文档 / 人工不得改写。
3. **部署形态**：四个 vendored 子技能既内嵌于父技能目录（供父技能按 `{SKILL_ROOT}/<子技能>/SKILL.md` 相对路径读取），也作为 `skills/` 下的独立顶层目录存在（`AGENTS.md §7.2` 已逐行登记，可被 Agent 单独激活）。

---

## 模块四 · 配置说明

| 字段 | 含义 | 是否常改 |
|------|------|----------|
| `upstream.repo` | 原生仓库地址 | 否 |
| `upstream.branch` | 跟踪分支（默认 `main`） | 否 |
| `upstream.skills_subdir` | 原生技能在仓库内的子目录（默认 `skills`） | 否 |
| `native_skills` | 要 vendored 的原生技能名数组 | 偶尔（增减能力时） |
| `parent_skill_name` | 父技能在目标端安装的目录名（默认 `open-medical-skills`） | 否 |
| `targets` | 部署目标列表，每项含 `agent` 与 `skills_dir`（`~` 表示用户主目录） | 是（按本机实际环境） |
| `merck_manual` | 默沙东诊疗手册中文参考源链接 | 否 |

修改 `targets` 以适配本机 Agent 安装位置；例如 WorkBuddy 用户技能目录为 `~/.workbuddy/skills`。

---

## 模块五 · 部署与同步

### 5.1 部署

`scripts/deploy.js` 是薄包装：按 `config.json` 的 `parent_skill_name` + `native_skills` 组装技能名，逐个调用仓库级唯一入口 `scripts/deploy-skill.cjs`（`AGENTS.md §7.7`）。映射关系由该入口运行时解析 `AGENTS.md §7.2` 取得。

部署**默认离线**（直接用已入库的 vendored 副本）、**幂等**，须在仓库或其 worktree 内运行；从 main 的 git blob 逐字节重建，写后校验三项判据（逐字节 == blob / `hash-object --no-filters` == blob sha / CR = 0），默认只写不删、不执行任何外部命令，`prune` 恒关闭。

```bash
cd open-medical-skills
node scripts/deploy.js                       # 部署到 config.json 全部 targets
node scripts/deploy.js --target workbuddy   # 仅某个 Agent
node scripts/deploy.js --to <skills 根>     # 显式指定 skills 根
node scripts/deploy.js --dry-run            # 预演，不写盘
node scripts/deploy.js --verify             # 只校验三项判据，不写盘
node scripts/deploy.js --ref <引用>         # 内容来源（默认 main）
node scripts/deploy.js --sync               # 先联网刷新 vendored 副本，再部署
```

`--sync` 是唯一联网入口，显式触发 `scripts/sync_openmedical.py`，会改动开发态 vendored 副本，须另行走开发态 PR 提交。该联网下载需求按 `AGENTS.md §7.7` 下沉到项目级实现，`deploy-manifest.json` 的 `expand` 刻意留空。

### 5.2 跟进上游同步

用户说出「更新上游 / 同步上游 / 同步子技能 / 跟进 Open-Medica 演进 / 拉取最新医学技能 / 把原生技能更新到最新」任一意图时，执行本节。

1. 确认当前工作目录为本包根（`open-medical-skills/`）。
2. 运行主同步脚本：`python scripts/sync_openmedical.py`（联网，best-effort）。脚本确保 `upstream/` 缓存最新 → 文件级复制四子技能到顶层 vendored 目录 → 写回 `.upstream_version`。
3. 验证一致性：`python scripts/sync_openmedical.py --check-drift`（逐文件 sha256 比对，无网络 / 上游缺失时视为「未知」，不误判）。
4. 预览改动：`python scripts/sync_openmedical.py --dry-run`。
5. 提交进本仓库（遵循仓库根 `AGENTS.md` 纪律）；合并回 main 后重新部署：`node scripts/deploy.js`（默认从 fresh main 的 blob 取内容）。

vendored 副本的定义、硬规则与漂移检测细节见 `VENDORING.md`。

---

## 模块六 · 使用方式

在目标 Agent 中调用父技能 `open-medical-skills`，父技能按 `## 模块一 · 项目概述` 的四场景路由。场景①/②由子技能承担解读，场景③/④由父侧编排；涉及诊断试验可用 `python scripts/ebm_calculator.py` 计算似然比与验前验后，涉及纵向数据可用 `python scripts/timeline_calc.py --mode values --points "日期=值,..."` 计算检验趋势、`--mode imaging --points "日期=直径:密度,..."` 比对影像变化。

方法细则见 `references/multi-report-synthesis.md`、`references/timeline-analysis.md`、`references/imaging-text-analysis.md`、`references/evidence-methods.md`。

---

## 模块七 · 故障排查

| 现象 | 可能原因 | 处理 |
|------|----------|------|
| `config.json 解析失败` | 文件被手改损坏 | 用 JSON 校验工具检查括号 / 引号 |
| 部署时 `vendored 子技能缺失` | 尚未同步或上游更名 | 运行 `python scripts/sync_openmedical.py` 刷新 |
| `git clone 失败` | 网络 / 代理无法访问 github.com | 检查网络，或手动 `git clone` 到 `upstream/` |
| 同步脚本找不到 git | PATH 无 git 或沙箱限制 | 用 `GIT_BIN` 指定绝对路径 |
| 目标目录写入失败 | 路径不存在或无权限 | 确认 `config.targets[].skills_dir` 正确且有写权限 |
| 技能未出现在 Agent 中 | 目标路径不对或未重启 Agent | 核对 `skills_dir`，重启 Agent 让其扫描新技能 |
| 中文适配不生效 | 调用的不是父技能而是原生技能 | 确认调用入口为 `open-medical-skills`（父） |

---

## 模块八 · 仓库纪律须知

本安装包位于 `D:\Documents\AI_MCP-Skill-CLI\open-medical-skills`，是 GitHub 仓库 `AI_MCP-Skill-CLI`（远端仓库(origin) 为 `zhangweildlh/AI_MCP-Skill-CLI`）的子目录，须遵循仓库根 `AGENTS.md`。

1. **scope 登记前置**：`open-medical-skills` 属目录型 Skill，scope 标识 `dir/open-medical-skills`，必须先在 `AGENTS.md` 第 2.1 章登记，否则 worktree 提交会被 pre-commit 拦截。
2. **两步走**：先在独立分支修改 `AGENTS.md` 登记 scope 并合并；再以 worktree 流程（`feat/open-medical-skills-<topic>-<14位时间戳>`）提交本包文件。顺序不可颠倒。
3. **只推自有 fork(origin)**，不推上游；破坏性操作需显式授权。
4. `upstream/` 由 `.gitignore` 排除，不进入版本库；四个子技能目录（vendored 副本）进入版本库。
