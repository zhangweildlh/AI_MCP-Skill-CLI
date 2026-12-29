# 发现链路执行细则

> 本文件是 `legado-explore-fixer` 的阶段细则。判定口径以 `SKILL.md` 第 4 节为唯一权威定义，容器判据以 `references/容器准入剔除与五层判据.md` 为唯一权威定义，本文件只描述怎么做、怎么判、怎么恢复。

## 速查索引

| 场景 | 章节 |
|---|---|
| 每阶段的命令、产出与验证信号 | `## 2. 阶段 0 至 6` |
| 既有容器的复测、诊断与修复 | `## 3. 维护段` |
| 长任务怎么跑、断点在哪 | `## 4. 长任务与断点续跑` |
| 常见失败怎么处置 | `## 5. 常见失败处置` |

## 1. 环境与前置

| 项 | 要求 |
|---|---|
| Python | 当前解释器即可，脚本只依赖标准库 |
| 端点与凭据 | 环境变量 `LEGADO_MCP_URL` 与 `LEGADO_MCP_TOKEN`，或 `LEGADO_MCP_CONFIG` 指向含 `mcpServers.legado` 的配置文件 |
| Web 服务 | 基地址由 MCP 端点推导主机加端口（`LEGADO_WEB_PORT` 覆盖，默认 1122）；`--web-url` 优先级最高 |
| 手机端 | App 须在前台运行，否则前台服务可能被系统拒绝启动 |
| 工作目录 | 脚本与产物同目录；中间产物写入 `_work/`，可随时清理后重跑 |
| 离线自检 | `python selftest.py` 无需手机端在线即可锁定核心契约 |
| 备份 | 写回书源文件前先生成 `*.bak-<时间戳>` |

参数查证方式：执行 `python <脚本名>.py --help`。

## 2. 阶段 0 至 6

### 2.1 阶段 0 来源确认

来源由用户显式指定；未指定时先询问，不自行假设。优先级为实时枚举高于用户指定 JSON 文件。

```bash
python collect_sources.py --source json --file "<权威书源.json>" --out _work/sources.json
python web_consistency.py --file "<权威书源.json>" --out _work/web_sources.json --json-out _work/consistency.json
```

验证信号：来源计数输出，每源含名称、主键、启用开关、分类入口与发现规则；一致性核验不一致时退出码为 2 并给出差异清单。

### 2.2 阶段 1 全量检测

对每源取分类入口，用真机调试的发现入口实测书籍总数。

```bash
python -u detect.py --in _work/sources.json --out _work/detect_result.json --timeout 40 \
    --checkpoint-every 20 --max-seconds 3600
```

检测器必须支持分类入口的三种格式：JSON 数组、多行 `标题::URL`、脚本动态生成；并做 URL 归一化（候选项取首个非空、页码占位符替换、相对路径转绝对、前导冒号去除）。

验证信号：输出状态分布与三种格式的识别计数；无入口计数应接近 0，明显偏高说明解析器有缺陷，须先修解析器再继续。

### 2.3 阶段 2 多入口复测

```bash
python -u retry_focused.py --in _work/detect_result.json --sources _work/sources.json \
    --out _work/retry_focused.json --max-entries 4 --timeout 25 --checkpoint-every 10 --max-seconds 3600
```

聚焦分流：网络重置、空下载链接、错误页、缺协议属站点侧不可修，直接跳过复测；无入口可测者不进入复测；复测命中站点拒绝即终止该源后续入口。

验证信号：输出入口重排通过数与仍失败数；前者进入写回清单，后者按投入产出比决定是否进入阶段 3。

### 2.4 阶段 3 DOM 逆向与真机精修

```bash
python -u probe_dom.py --in _work/retry_focused.json --sources _work/sources.json \
    --out _work/candidates.json --checkpoint-every 10 --max-seconds 3600
python -u refine.py --in _work/candidates.json --sources _work/sources.json \
    --out _work/refine_result.json --timeout 35 --checkpoint-every 10 --max-seconds 3600
```

探测脚本在 App 的 JS 环境抓分类页 HTML，统计类名频次、链接数量、href 路径模式与重复块级容器，自动派生候选发现规则；只输出结构，不摘录文本节点。精修脚本逐候选写入并实测，首个通过者采用，全部失败则回滚原规则。

允许人工补充候选：编辑 `candidates.json` 中对应源的附加候选字段后重跑精修；补充内容仍须结构驱动，不针对特定书源。

失败根因速查：网络重置或连接错误属站点侧不可修；错误页、无链接、下载链接为空属需登录或论坛页；列表有数量但书名为空说明选择器抓错元素；提示缺协议说明规则内 URL 拼接缺协议。

### 2.5 阶段 4 写回权威文件

```bash
python apply_to_file.py --file "<权威书源.json>" --retry _work/retry_focused.json \
    --refine _work/refine_result.json --backup --out "<权威书源.json>"
```

只改技术字段：分类入口顺序、发现规则、确有需要的 URL 边界；不动分组、启用开关、排序与权重等用户态字段；主键是容器引用依据，带锚点或缺协议不影响发现实测时不擅自改主键，只记录结论。

验证信号：输出变更条数；文件完整性四项核验通过（源数、发现开关为假的数量、分组分布、URL 含空格数）。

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

### 2.7 阶段 6 三层终检

```bash
python -u verify_dual.py --file "<权威书源.json>" --detect _work/detect_result.json \
    --retry _work/retry_focused.json --append-result _work/append_verified.json \
    --container-group "<目标容器分组名>" --content-check --out _work/verify_dual_result.json
```

内容层抽检参数不可省略，否则只做文件与容器结构核验。书源分组与容器分组是两个不同维度，多分组场景分别传参。容器计数一律取列表首行总数，不解析被截断的 JSON。

交付形态：输出单一权威结论（通过率、修复数、站点侧不可修清单），不并列多版本。

## 3. 维护段

### 3.1 既有容器复测与失效剔除

```bash
python -u prune_dead_containers.py --file "<权威书源.json>" --detect _work/detect_result.json \
    --retry _work/retry_focused.json --connectivity _work/connectivity_result.json \
    --container-group "<目标容器分组名>" --recheck-live --dry-run --out _work/prune_preview.json
```

保护集优先；非 http(s) 主键排除在查询范围外；执行后核对容器总数增量与预期一致，并重跑阶段 6 终检确认通过源覆盖率不下降。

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
| 手机端服务不可达 | App 未开启服务或不在同一局域网 | 确认 App 前台、服务开关、局域网地址与端口后重跑 |
