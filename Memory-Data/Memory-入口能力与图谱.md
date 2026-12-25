---
title: "入口能力与图谱"
topic: "入口能力与图谱"
tags: [dynamic-mcp, mcp, skill, DeusData, knowledge-graph, markitdown]
related:
  - "Memory-GitHub全流程操作.md"
  - "Memory-全局禁令与环境约束.md"
  - "Memory-代码纪律与Git操作.md"
scope: "永久记忆"
created: "2026-08-27T20:00:00+08:00"
updated: "2026-12-22T16:26:00+08:00"
parent: "MEMORY.md"
positioning: "本机各单工具 / 单技能的使用与调用说明集（有什么、在哪、怎么调、何时用/不用）"
role: "能力台账层"
theme: "dynamic-mcp 统一入口 / codebase-memory-mcp 代码图谱 / memory-mgr.py 的单工具调用说明 / 本机常驻后台进程 / markitdown 文档转 Markdown 调用"
scope_in: "要调用 dynamic-mcp 或查可用工具分组时（调用三步 + 分组清单）；要理解代码 / 查调用链 / 影响面 / 死代码时（codebase-memory-mcp 本地代码知识图谱的接入与单工具用法）；要维护记忆文件时（memory-mgr.py 的位置 / 用途 / 常用命令 / 注意事项）；要启动或排查本机常驻后台进程时（启动器双形态的触发约束与 DMCP 端口占用、UI 自动化抓取代理的监听端口与输出编码约束）；要把 Office / PDF / HTML 等文件转为 Markdown 供分析或引用时（markitdown 本机部署的调用入口、已装依赖、格式边界与复用优先纪律）"
scope_out: "多个工具/多技能协同的作业流程（如搜索 SOP）→ 子文件6；能力使用中的踩坑 → 子文件4；环境禁令 → 子文件1；GitHub 流程 → 子文件3"
summary: "Dynamic-mcp统一能力入口、codebase-memory-mcp 本地代码知识图谱（mimo-mcp 当前已停用）"
keywords: ["dynamic-mcp", "技能", "DeusData", "图谱"]
priority: "high"
status: "active"
file_number: 5
---
> **本文件速查索引**（按章节顺序排列）
> 精确定位到 ### 级别，避免全文加载。

| 适用场景 | 章节位置 | 备注 |
|---------|---------|------|
| 5-1 Dynamic-mcp统一能力入口 | `## 5-1 Dynamic-mcp统一能力入口` |  |
| 5-1-1 调用三步 | `### 5-1-1 调用三步` |  |
| 5-1-2 分组清单示例 | `### 5-1-2 分组清单示例` |  |
| 5-2 codebase-memory-mcp 本地代码知识... | `## 5-2 codebase-memory-mcp 本地代码知识图谱（经 dynamic-mcp 接入）` |  |
| 5-3 memory-mgr.py 维护工具（日常维护入口） | `## 5-3 memory-mgr.py 维护工具（日常维护入口）` |  |
| 5-3-1 工具位置 | `### 5-3-1 工具位置` |  |
| 5-3-2 核心用途 | `### 5-3-2 核心用途` |  |
| 5-3-3 常用命令 | `### 5-3-3 常用命令` |  |
| 5-3-4 注意事项 | `### 5-3-4 注意事项` |  |
| 5-4 本机常驻后台进程（启动器与抓取代理） | `## 5-4 本机常驻后台进程（启动器与抓取代理）` |  |
| 5-4-1 本地启动器双形态（WorkBuddy 启动器 /... | `### 5-4-1 本地启动器双形态（WorkBuddy 启动器 / WorkDaddy 启动器）` |  |
| 5-4-2 UI 自动化抓取代理（FreeLLMAPI + ... | `### 5-4-2 UI 自动化抓取代理（FreeLLMAPI + capture_proxy）` |  |
| 5-5 markitdown 文档转 Markdown 工具... | `## 5-5 markitdown 文档转 Markdown 工具（本机部署调用台账）` |  |
| 5-5-1 定位、版本与技术依据 | `### 5-5-1 定位、版本与技术依据` |  |
| 5-5-2 调用入口与使用方法（与桌面批处理解耦） | `### 5-5-2 调用入口与使用方法（与桌面批处理解耦）` |  |
| 5-5-3 功能边界与本机实测能力矩阵（0.1.10，202... | `### 5-5-3 功能边界与本机实测能力矩阵（0.1.10，2026-12-22 全格式实测）` |  |
| 5-5-4 任务触发与决策规则 | `### 5-5-4 任务触发与决策规则` |  |
<!-- INDEX_END -->
## 5-1 Dynamic-mcp统一能力入口

> 动态 MCP 聚合代理 `dynamic-mcp`，将多个上游 MCP server 组织为「分组 group」，按需向 LLM 暴露工具描述，避免上下文膨胀。作为本地文件、记忆、网络搜索等能力的统一入口。

### 5-1-1 调用三步

1. `list_groups()`（无参）：列出分组名称、描述与连接状态。
2. `get_dynamic_tools(group="分组名")`：取工具清单与 schema。按需指定分组，勿一次性全取（`firecrawl-mcp` 含 26 工具、约 92K 字符）。
3. `call_dynamic_tool(group="分组名", name="工具名", args={...})`：执行并转发至对应上游。

### 5-1-2 分组清单示例

- **用时先 `list_groups` 核实，以 `list_groups` 返回信息为准。**

| 分组 | 功能 | 用途 |
| ------ | ------ | ------ |
| codebase-memory-mcp | 本地代码知识图谱/影响面分析（15 工具，纯本地） | 代码理解、调用链、影响面、死代码、本地 git 变动 impact |
| filesystem | 本地文件读写、目录列表、文件树、移动/删除 | 本地文档与代码文件 CRUD |
| firecrawl-mcp | 多引擎网页搜索与抓取（scrape/map/search/crawl/extract… 26 工具） | 实时网络信息、抓取、结构化提取；作为 gh 优先原则的网页回退通道 |
| sequential-thinking | 顺序思考链 | 多步推理拆解 |
| TickTick | 待办事项 | 任务管理 |
| Everything-search（安装路径见主文件规则二本地工具表） | 本地文件名/路径全文检索 | 快速定位本地文件 |

> 注：`mimo-mcp`（mimo.code 协同）与 `playwright-360chrome`（浏览器自动化）当前在 `dynamic-mcp.json` 中标为 `"enabled": false`，未出现在连接分组中；如需启用须先修改配置并重启代理。

---

## 5-2 codebase-memory-mcp 本地代码知识图谱（经 dynamic-mcp 接入）

**功能与用途**：`codebase-memory-mcp` 是纯本地、只读的代码知识图谱引擎（上游 DeusData 开发，引擎二进制 `codebase-memory-mcp.exe`），将本地已索引工作树构建为调用图/使用图/继承图，提供符号搜索、调用链追踪、影响面评估、死代码定位、本地 git 变动爆炸半径映射等 15 个 MCP 工具；纯本地、离线、无 API key、不连远程。

**使用场景（按任务语义激活，而非术语关键词）**：凡涉及本地代码的研发认知活动——分析/阅读/理解本地代码或项目、修改代码/加功能/重构、定位/修复/查找 BUG、审计/审查代码/代码评审、基于 PR 审查意见核查或定位问题、接手/上手本地项目、本地未提交 git 改动 impact 自检——且目标位于本地已索引工作树（如 `D:/Documents/AI_MCP-Skill-CLI`、`D:/Documents/AI_Work_Temp`）时，优先调图工具替代全仓 grep 与逐文件 Read。

**激活动作**：命中上述场景时，默认激活 Skill `codebase-memory`，把图能力（理解结构、评估影响面、追踪调用链、定位死代码、改动 impact 自检）作为认知第一手段；覆盖不足时先 `check_index_coverage` 确认 gap，再退化 Grep/Read 核实精确实现。

**不适用**：纯新增代码、Write/Edit 与 git 写动作本体、未克隆到本地的远程 GitHub 仓库浏览（走 `gh` + `github-personal-manager`）、运行时调试。

---

## 5-3 memory-mgr.py 维护工具（日常维护入口）

> 本章节是 `memory-mgr.py` 工具的快速入口，详细说明见本仓库维护手册 [WorkBuddy记忆文件说明.md](file:///D:/Documents/AI_MCP-Skill-CLI/Memory-Data/WorkBuddy记忆文件说明.md)（即本说明文件，原 README.md 快照路径已失效，统一指向此文件）。

### 5-3-1 工具位置

主工具 `memory-mgr.py` 的绝对路径以主文件 `规则二：本地工具链` 本地工具表为唯一权威台账（详见 [MEMORY.md 规则二：本地工具链](file:///C:/Users/15794/.workbuddy/MEMORY.md#规则二本地工具链)），本节不再重复定义。

辅助文档：`D:\Documents\AI_MCP-Skill-CLI\Memory-Data\WorkBuddy记忆文件说明.md`

### 5-3-2 核心用途

- 维护 `C:\Users\15794\.workbuddy\MEMORY.md` 及其子文件（`D:\Documents\AI_MCP-Skill-CLI\Memory-Data\`，子文件数量随主题增减，不假设固定个数）
- 自动生成和维护主索引表（`<!-- MAIN_INDEX_START -->` 区域）
- 确保章节编号连续、链接完整、YAML 字段有效

### 5-3-3 常用命令

```bash
# 进入工具目录
cd "D:/Documents/AI_MCP-Skill-CLI/Memory-Data"

# 完整性检查（日常首选）
uv run --project D:/Tools/Assembly/python/myenv python memory-mgr.py --main-file "C:/Users/15794/.workbuddy/MEMORY.md" --sub-files-dir "D:/Documents/AI_MCP-Skill-CLI/Memory-Data" --no-interactive check

# 综合校验（12条纪律验证）
uv run --project D:/Tools/Assembly/python/myenv python memory-mgr.py --main-file "C:/Users/15794/.workbuddy/MEMORY.md" --sub-files-dir "D:/Documents/AI_MCP-Skill-CLI/Memory-Data" --no-interactive validate

# 定位章节位置
uv run --project D:/Tools/Assembly/python/myenv python memory-mgr.py get-offset --file "Memory-xxx.md" --section "## N-M 完整章节标题"

# 新增子文件（dry-run预览）
uv run --project D:/Tools/Assembly/python/myenv python memory-mgr.py add --topic "主题" --content "内容" --dry-run

# 删除子文件（先跑唯一测试编排入口全绿，再 dry-run 预览，最后 --force 执行）
uv run --project D:/Tools/Assembly/python/myenv python memory-mgr.py remove --file "Memory-xxx.md" --force --dry-run
uv run --project D:/Tools/Assembly/python/myenv python memory-mgr.py remove --file "Memory-xxx.md" --force
```

> **venv 路径为本机约定（G3）**：上述 `D:/Tools/Assembly/python/myenv` 是**本机（uv 管理的 Python 项目）约定路径**（`uv` 管 Python，**禁裸 python**）。**换机 / 换环境时须改为对应的 uv 项目路径**，或改用 `uv run --project <你的uv项目路径> python ...`；`--main-file` / `--sub-files-dir` 为示例绝对路径，须按实际位置替换。

### 5-3-4 注意事项

- `get-offset` 命令的 `--section` 参数必须使用**完整章节标题**，而非简短编号
- 维护操作前应先运行 `check` 确认当前状态
- 破坏性操作（remove/restore）需显式指定 `--force`

---

## 5-4 本机常驻后台进程（启动器与抓取代理）

> 本节登记本机以常驻 / 后台形态运行的自有脚本与代理进程——有什么、监听哪个端口、怎么启动、什么情况下不能启动。环境级禁令见 [Memory-全局禁令与环境约束.md](file:///D:/Documents/AI_MCP-Skill-CLI/Memory-Data/Memory-全局禁令与环境约束.md)，本节不重复定义。

### 5-4-1 本地启动器双形态（WorkBuddy 启动器 / WorkDaddy 启动器）

- 本机存在两套「WorkBuddy + DMCP」启动器脚本：原版 `启动WorkBuddy+Dmcp.ps1` 与新版 `启动WorkDaddy+Dmcp.ps1`（含 watchdog / daemon 守护进程）。
- **启动约束**：会话内运行启动器会终止宿主进程。启动器**只能**从桌面快捷方式双击触发，**禁止**在自动化会话内直接调用。
- **端口占用**：DMCP 常驻实例占用 `127.0.0.1:8082`；排查端口冲突时以此为基准。

### 5-4-2 UI 自动化抓取代理（FreeLLMAPI + capture_proxy）

> FreeLLMAPI 兼具双重角色：① 本地「免费大模型密钥 / 模型 / 端点」统一聚合管理工具（安装位置 `D:\Tools\Assembly\FreeLLMAPI`，库规模随接入动态增减，当前约 480+ 模型 / 16+ 端点）；② UI 自动化抓取代理（`capture_proxy.py` 监听 `31415` / `31416`）。两种角色共用同一进程。

- 本机存在 UI 自动化抓取代理工具：进程名 `FreeLLMAPI`，配套启动器 `capture_proxy.py`，监听 `31415` / `31416` 两个端口。
- **编码约束**：该 exe 的标准输出含第三方内部编码乱行（超出启动器可修复范围）；启动器**必须**显式执行 `SetConsoleOutputCP(65001)`，否则中文与特殊字符输出不可读。
- **新增外部 LLM 端点 / 密钥的标准作业（去敏）**：① 扫描候选清单 → ② 对候选做端点健康探针测试（连续失败者直接淘汰，不纳入）→ ③ 产出「优先注册表」→ ④ 需平台账号注册（OAuth / 手机验证等）的步骤交回用户用带界面浏览器手动完成 → ⑤ 用 `/v1/models` 等做端到端探针 → ⑥ 验证通过后方纳入正式库。
- **与全局纪律一致**：密钥与平台注册动作不代用户执行（见主文件规则一「隐私闸门」与「对外动作授权」）；端点未通过健康探针不信任、不 onboard，落实「信任但必须验证」。

---

## 5-5 markitdown 文档转 Markdown 工具（本机部署调用台账）

> **复用优先与解耦铁律（硬规则）**：① 遇到把 Office / PDF / HTML / 文本类文件转成 Markdown 供阅读、分析、引用或输入大模型的任务，**先调用本机已部署的 markitdown**，禁止另写转换脚本、重复造轮子或下载新转换工具；② **WorkBuddy 调用 markitdown 与桌面 `OfficeToMarkitdown.bat` 完全解耦**——WorkBuddy 只走 5-5-2 的独立命令行入口，不读取、不依赖、不调用该批处理脚本，也不受其扩展名白名单与输出路径规则约束。与 `officecli` 的分工：`officecli` 负责创建与编辑 Office 文件（见主文件规则二本地工具表），markitdown 负责把已有文档读取并转为 Markdown。

### 5-5-1 定位、版本与技术依据

- 上游仓库：`https://github.com/microsoft/markitdown`（MIT 许可）；定位为面向 LLM 与文本分析流水线的轻量文件转 Markdown 工具，保留标题、列表、表格、链接等结构，输出以结构保真与 token 效率为目标，**不是**面向人工阅读的高保真排版转换器。
- 本机实装版本：`markitdown 0.1.10`，以 `[all]` 全可选依赖安装并锁定于 `D:\Tools\Assembly\python\myenv\pyproject.toml`（2026-12-22 由 0.1.7 升级并实测）。该版本与上游主线 `__about__.py` 及最新发布标签 `v0.1.10` 对齐；上游 main 相对 `v0.1.10` 仅多 1 个安全提交（omath 改用 defusedxml），版本号相同。
- 技术核验方式：经 `gh` 读取上游 `README.md`、`packages/markitdown/pyproject.toml`、`__main__.py`、`_markitdown.py`、`converters/__init__.py`、`_archive.py`、`_pdf_limits.py` 及各转换器源码；本机版本差异以 `v0.1.10` 标签源码为准。

### 5-5-2 调用入口与使用方法（与桌面批处理解耦）

- **WorkBuddy 唯一权威调用入口（非交互，脱离批处理脚本）**：

  ```bash
  uv run --project D:/Tools/Assembly/python/myenv markitdown "<输入文件绝对路径>" -o "<输出文件绝对路径>.md"
  ```

  - 由 `--project` 直接定位 uv 项目与虚拟环境 `D:\Tools\Assembly\python\myenv\.venv`，**无需**设置 `VIRTUAL_ENV`、**无需**切换工作目录、**不调用** `OfficeToMarkitdown.bat`。
  - 省略 `-o` 时输出到标准输出；输出文件可指定任意可写目录，不受「同目录同名 `.md`」限制。
  - 本机常用参数（以 `markitdown --help` 为准）：`-o/--output` 输出文件、`-x/--extension` 扩展名提示、`-m/--mime-type` 类型提示、`-c/--charset` 字符集提示、`-p/--use-plugins` 启用第三方插件、`--list-plugins` 列出插件、`--keep-data-uris` 保留 base64 图片数据；`-d/--use-docintel` 与 `--use-cu/--use-content-understanding` 及配套端点是 Azure 云端通道（本机未配置端点，不启用）。
  - Windows 下优先传文件路径参数；Git Bash 经标准输入管道喂二进制文件时实测报错，改用 `-o` 输出文件方式。
- **Python API（需在脚本内集成时）**：`uv run --project D:/Tools/Assembly/python/myenv python -c "from markitdown import MarkItDown; print(MarkItDown().convert('文件').markdown)"`；`convert()` 按输入类型分派至 `convert_local()` / `convert_uri()` / `convert_response()` / `convert_stream()`，安全敏感场景改用最窄的对应方法。
- **桌面批处理（用户手动工具，与 WorkBuddy 调用无关）**：`D:\System\Desktop\OfficeToMarkitdown.bat` 仅供用户在桌面双击、拖拽文件或文件夹交互式批量转换；脚本内部依次设置 `VIRTUAL_ENV` 并调用 `uv run markitdown "<文件>" -o "<同名>.md"`，只处理 8 种扩展名白名单并输出到源文件同目录。WorkBuddy 执行自动化任务时不得经过该脚本，也不得把其白名单当作 markitdown 的能力边界。

### 5-5-3 功能边界与本机实测能力矩阵（0.1.10，2026-12-22 全格式实测）

| 类别 | 上游支持范围 | 本机 0.1.10 实测状态 |
|---|---|---|
| DOCX / XLS / XLSX / PPTX / PDF / HTML / HTM | 内置转换器 + 可选依赖 | **全部通过**（`[all]` 依赖齐备，10 类样本独立调用实测 `exit=0` 且输出非空） |
| MHTML | HTML 转换器仅认 `.html` / `.htm`，非显式支持 | `exit=0` 但走内容识别或纯文本兜底，不保证结构保真 |
| CSV / JSON / XML / 纯文本 / RSS / EPub / IPYNB / ZIP | 内置转换器 | 已注册 18 个转换器；CSV、EPub、ZIP 实测通过；ZIP 会递归遍历内容并受资源限额约束 |
| Outlook MSG / 图片元数据 / 音频元数据 / 音频转写 / YouTube 转写 | 内置转换器 + 可选依赖 | `[all]` 依赖已装齐，离线元数据与解析可用；音频转写依赖外部服务或模型能力，YouTube 转写需联网 |
| 插件与云服务 | 第三方插件（默认关闭）、Azure Document Intelligence、Azure Content Understanding、LLM 图片描述、markitdown-ocr | 本机未安装第三方插件（`--list-plugins` 返回空）、未配置 Azure 端点、未安装 `openai` 与 OCR 插件；云端通道不启用 |

**功能边界与约束（实测与源码依据）**：

- 转换器按优先级依次尝试（专用格式优先级 0.0，通用文本 / HTML / ZIP 优先级 10.0），结合扩展名、MIME 与 magika 内容识别做多重猜测；全部失败时抛 `UnsupportedFormatException` 或 `FileConversionException`。
- 资源限额（`_archive.py` / `_pdf_limits.py`）：归档单成员 32 MB、总量 128 MB、最多 10000 条目、最大深度 16、压缩比 100；PDF 输入 128 MB、单页 100000 字符、总计 2000000 字符、输出 10000000 字符；超限抛 `ResourceLimitExceeded`。
- 安全边界：MarkItDown 以当前进程权限执行文件与网络 I/O；URI 仅支持 `file:` / `data:` / `http:` / `https:`；禁止传入不可信输入，调用方须自行限制路径与网络目标；插件默认关闭。云端 OCR、图片描述与语音转写依赖联网服务，产生费用与隐私外发风险。
- 能力升级维护：后续上游发布新版本时，经 `uv add --project D:\Tools\Assembly\python\myenv "markitdown[all]==<新版本>"` 升级并复测本矩阵，不另编转换程序。

### 5-5-4 任务触发与决策规则

- **命中即调用**：凡「把 docx / xlsx / xls / pptx / pdf / html 等文件转 Markdown」「抽取文档正文与表格供分析」「为知识库、报告或代码审查准备可读文本」类任务，直接走 5-5-2 的独立命令行入口；不经过桌面批处理脚本，结果落盘或读取后继续业务处理。
- **不匹配场景**：需要生成或编辑 Office 文件 → 走 officecli（见主文件规则二）；需要高保真人工排版还原、扫描件 OCR、视频转写、第三方插件或云端结构化字段抽取 → 本机离线 markitdown 能力不足，须显式说明并另议方案，不把近似输出当作精确结果。

---

[→主文件](file:///C:/Users/15794/.workbuddy/MEMORY.md)
