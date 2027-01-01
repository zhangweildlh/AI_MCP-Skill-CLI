#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_manifest.py —— 测试资产唯一清单（single source of truth）。

本模块是 AI_MCP-Skill-CLI 全部测试资产的唯一权威登记处。
run_all.py 通过本模块实现「单一测试源」调度：发现、列出、运行、清理。

设计纪律（见 AGENTS.md §9 测试资产纪律）：
  - 任何项目级测试必须在此登记，禁止散落 ad-hoc 调用；
  - 测试分四类：smoke / regression / real-state；
  - 风险分三档：offline（可本地直接跑）/ needs-binary（需本地工具如 uv、docx 依赖）/
    needs-api（需真实 API / 网络 / provider）；
  - real-state（needs-api）默认不运行，须显式 --allow-real 门控，绝不进 CI；
  - 与 CI 既有 SMOKE_PROBE_API 门控哲学一致：真实态一律显式开关。

变更本清单即更新「唯一事实源」，须与对应测试文件增删改同步提交（meta PR）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# scripts/smoke -> 仓库根
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PYTHON = sys.executable

# 测试资产登记：每一项描述一个测试入口
#   scope : 归属（repo / dir/<目录名> / meta）
#   name  : 测试名（可读）
#   path  : 入口相对仓库根的路径（仅用于展示与定位）
#   cmd   : 调用命令（list，在 REPO_ROOT 下执行）；shell=True 时整体作为 shell 字符串
#   shell : 是否以 shell 执行（默认 False）
#   kind  : smoke | regression | real-state
#   risk  : offline | needs-binary | needs-api
#   note  : 说明
TEST_ENTRIES = [
    # ---- 仓库级冒烟（纪律门禁，CI 唯一自动入口）----
    dict(scope="repo", name="smoke-tier0-6", path="scripts/smoke/run_all.py",
         cmd=[PYTHON, "scripts/smoke/run_all.py"], shell=False,
         kind="smoke", risk="offline",
         note="仓库级纪律门禁（密钥/忽略/结构/合规/运行/触发/scope一致性/版本锁）；"
              "CI 自动调用，本地预提交亦用此入口"),

    # ---- dir/code-review-combo ----
    dict(scope="dir/code-review-combo", name="crc-guard", path="code-review-combo/tests/guard.sh",
         cmd=["bash", "code-review-combo/tests/guard.sh"], shell=False,
         kind="smoke", risk="offline",
         note="离线卫生守卫（仓库一致性），无 provider 依赖"),
    dict(scope="dir/code-review-combo", name="crc-verify-real", path="code-review-combo/tests/verify_combo.sh",
         cmd=["bash", "code-review-combo/tests/verify_combo.sh", "<provider>"], shell=False,
         kind="real-state", risk="needs-api",
         note="验收测试，需外部 ocr 二进制 + 真实 provider API；须手动补 <provider> 后运行，默认门控"),
    dict(scope="dir/code-review-combo", name="crc-review-spd", path="code-review-combo/review-spd/tests/test_review_context.py",
         cmd=[PYTHON, "code-review-combo/review-spd/tests/test_review_context.py"], shell=False,
         kind="regression", risk="needs-api",
         note="review-spd 上下文测试；疑似需 provider/LLM，保守标 needs-api，默认门控"),
    dict(scope="dir/code-review-combo", name="crc-matrix", path="code-review-combo/tests/verify_matrix.sh",
         cmd=["bash", "code-review-combo/tests/verify_matrix.sh"], shell=False,
         kind="regression", risk="offline",
         note="v1.2.0 全场景 S1-S9 × 全边界 B1-B14 契约矩阵断言（scene/mirror/severity/morph/fallback/"
              "residual/self-contained/schema/regression/manifest 十组）；纯静态离线，不调 ocr/LLM；"
              "含 SKILL.md/local/tests 的自包含扫描（动态拼接禁用串，避免测试脚本自指命中）"),

    # ---- dir/github-personal-manager ----
    dict(scope="dir/github-personal-manager", name="gpm-smoke", path="github-personal-manager/smoke/run-smoke.sh",
         cmd=["bash", "github-personal-manager/smoke/run-smoke.sh"], shell=False,
         kind="smoke", risk="offline",
         note="SOP 脚本冒烟统一入口，桩模拟，离线安全"),
    dict(scope="dir/github-personal-manager", name="gpm-regression", path="github-personal-manager/regression/tests",
         cmd=["bash", "-c",
              'for t in github-personal-manager/regression/tests/test_*.sh; do bash "$t" || exit 1; done'],
         shell=True,
         kind="regression", risk="offline",
         note="回归套件，临时夹具仓库隔离，不改动真实仓库"),

    # ---- dir/web-search ----
    dict(scope="dir/web-search", name="ws-drift", path="web-search/tests/test_drift.py",
         cmd=[PYTHON, "-m", "unittest", "web-search.tests.test_drift", "-v"], shell=False,
         kind="regression", risk="offline",
         note="上游漂移对抗式测试，mock gh，离线"),
    dict(scope="dir/web-search", name="ws-sync", path="web-search/tests/test_sync.py",
         cmd=[PYTHON, "-m", "unittest", "web-search.tests.test_sync", "-v"], shell=False,
         kind="regression", risk="offline",
         note="孤儿剪枝回归，临时目录，离线"),
    dict(scope="dir/web-search", name="ws-matrix-deploy", path="web-search/tests/test_matrix_deploy.py",
         cmd=[PYTHON, "-m", "unittest", "web-search.tests.test_matrix_deploy", "-v"], shell=False,
         kind="real-state", risk="needs-api",
         note="矩阵部署测试，疑似需真实部署/API，默认门控"),
    dict(scope="dir/web-search", name="ws-orchestrate", path="web-search/tests/test_orchestrate.py",
         cmd=[PYTHON, "-m", "unittest", "web-search.tests.test_orchestrate", "-v"], shell=False,
         kind="real-state", risk="needs-api",
         note="编排测试，疑似需真实 API，默认门控"),
    dict(scope="dir/web-search", name="ws-cli", path="web-search/anysearch-skill/scripts/test_cli.py",
         cmd=[PYTHON, "web-search/anysearch-skill/scripts/test_cli.py"], shell=False,
         kind="regression", risk="needs-api",
         note="AnySearch CLI 测试，疑似需真实端点，默认门控"),

    # ---- dir/Workbuddy专属（wechat-article-to-ima / wechat-article-search）----
    dict(scope="dir/Workbuddy专属", name="wai-filter-rules",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_filter_rules.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_filter_rules.js"], shell=False,
         kind="regression", risk="offline",
         note="过滤规则回归：29 条历史误杀样本须全部不再拦截 + 3 条真命中仍拦截 + 11 条子串边界用例；"
              "并给出精确率/召回率指标（对照旧规则误杀率 93.1%）。样本为技能自包含 fixture"
              "（tests/fixtures/filter_false_positives.json），零外部依赖、无网络"),
    dict(scope="dir/Workbuddy专属", name="wai-state",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_state.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_state.js"], shell=False,
         kind="regression", risk="offline",
         note="state.js 全子命令回归：validate/migrate（幂等且卡级字段零改动）/mark-ingested（默认联机复核、"
              "filtered 与 failed 严禁标 ingested）/mark-filtered/mark-failed/update-card/reset-card/report，"
              "以及 dedupKey 的服务端 30 字符截断语义；临时进度文件自清理"),
    dict(scope="dir/Workbuddy专属", name="wai-pipeline-contract",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_pipeline_contract.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_pipeline_contract.js"], shell=False,
         kind="regression", risk="offline",
         note="pipeline.js 契约：响应解析层（imaApi 返回原始文本未解析曾致去重失效→重复入库不可逆）、"
              "过滤分层语义、闸门辅助判据、元数据头内联形态（禁 YAML front-matter）、"
              "文件名安全化、CLI 契约（--dry-run 不得写进度文件与落盘 .md）"),
    dict(scope="dir/Workbuddy专属", name="wai-fetch-taxonomy",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_fetch_failure_taxonomy.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_fetch_failure_taxonomy.js"], shell=False,
         kind="regression", risk="offline",
         note="抓取失败五类归因分类器离线单测（搜狗反爬/跳转占位/原文已删除/js_content 过短/正常），"
              "样本 tests/fixtures/fetch_response_samples.json（运行时确定性补白，不留大体积 fixture）；"
              "另含 url_resolved 与处置结果交叉表结构自检。--allow-real 时追加真实 URL 抽样归因与反爬占比阈值断言"),
    dict(scope="dir/Workbuddy专属", name="wai-kb-consistency",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_kb_consistency.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_kb_consistency.js"], shell=False,
         kind="regression", risk="offline",
         note="ima 库五维一致性审计的离线逻辑单测（目录内重复条目/front-matter 污染/服务端截断/非笔记媒体类型/"
              "幽灵记录/孤儿条目），样本 tests/fixtures/kb_snapshot_sample.json（合成快照）；"
              "--allow-real 时审计真实 KB 与真实进度文件并断言重复=0、污染=0、幽灵=0"),
    dict(scope="dir/Workbuddy专属", name="wai-concurrent-lock",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_concurrent_lock.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_concurrent_lock.js"], shell=False,
         kind="regression", risk="offline",
         note="并发安全回归：12 进程并发写 _progress_A/B.json，验证每卡文件锁（fs.openSync 'wx' 自管互斥、陈旧>5min自动回收）"
              "消除整文件级 lost update、无跨卡污染、原子写（tmp→renameSync）不损坏、reset-card 只清目标卡不影响他卡；10 断言全绿"),
    dict(scope="dir/Workbuddy专属", name="wai-fetch-diagnosis",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_fetch_diagnosis.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_fetch_diagnosis.js"], shell=False,
         kind="regression", risk="offline",
         note="D1 抓取失败原因保真（原生+Agent 编排兜底（2/3级）双原因分离不吞 HTTP 状态码）+ D2 微信直连 Referer 头（mp.weixin.qq.com）注入；离线单测 9 断言"),
    dict(scope="dir/Workbuddy专属", name="wai-pending-handback",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_pending_handback.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_pending_handback.js"], shell=False,
         kind="regression", risk="offline",
         note="Phase 7 handback 合同离线单测：pendingKeyOf 确定性+防碰撞、emitNeedsFetch 落盘 stub（NEEDS_FETCH 标记+url/候选/原因）、isPendingStub 对 stub/handback 判别；17 断言全绿；临时目录自清理"),
    dict(scope="dir/Workbuddy专属", name="wai-aux-markdown",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_aux_markdown.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_aux_markdown.js"], shell=False,
         kind="regression", risk="offline",
         note="D3 auxCriteria 对 markdown 源（Agent 编排 2/3 级 handback）按 markdown 语法判辅助判据（列表/标题/表格），不再恒为 0 误关优质 md；离线单测 6 断言"),
    dict(scope="dir/Workbuddy专属", name="wai-deps-and-folder",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_deps_and_folder.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_deps_and_folder.js"], shell=False,
         kind="regression", risk="offline",
         note="依赖委派 + 文件夹动态解析回归：Issue1(check-deps 拆除 firecrawl 裸 spawn、改委派 web-search 硬门禁)、"
              "Issue2(resolve_midlink 端口不读 local-config/不硬编码、缺省 9222 + SOGOU_CDP_PORT 优先 + --check 委派文案)、"
              "Issue3(state.js resolve-folder 按 ima 实际名实时解析 folder_id、分页遍历、仅匹配 media_type!=11 文件夹、dedupKey 归一化)；"
              "ima_api.cjs 由本地桩接管，零网络；30 断言全绿"),
    dict(scope="dir/Workbuddy专属", name="wai-sink-defects-cd",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_sink_defects_cd.js",
         cmd=["node", "Workbuddy专属/wechat-article-to-ima/tests/test_sink_defects_cd.js"], shell=False,
         kind="regression", risk="offline",
         note="缺陷 C/D 下沉修复回归：D(classifyFetchResult 反爬页语义否决优先于「正文为空」判定、顺序契约——反爬+空正文必判 error-page 而非 empty)"
              "+ C(computeIngestSummary 内联摘要「实入库」口径与 report 四栏对齐、KB 已存在跳过不计入新入、实入库不为负兜底)；"
              "复用 pipeline.js 纯函数导出，零网络零凭据；10 组断言"),
    dict(scope="dir/Workbuddy专属", name="was-search-tests",
         path="Workbuddy专属/wechat-article-search/tests/run_tests.js",
         cmd=["node", "Workbuddy专属/wechat-article-search/tests/run_tests.js"], shell=False,
         kind="regression", risk="offline",
         note="检索技能自带单测（vm + 桩 https，零活网络）：内容完整性 / 全场景与全边界覆盖矩阵 / "
              "Cookie 注入集成路径 / URL 实体解码回归（PASS=54）"),
    dict(scope="dir/Workbuddy专属", name="was-cli-contract",
         path="Workbuddy专属/wechat-article-search/tests/test_cli_contract.js",
         cmd=["node", "Workbuddy专属/wechat-article-search/tests/test_cli_contract.js"], shell=False,
         kind="smoke", risk="offline",
         note="命令行契约层黑盒测试（子进程调用真实脚本）：退出码家族（参数非法=2/检索失败=1/成功=0）、"
              "用法输出、-n 上限截断提示、Cookie 残缺告警不阻断、URL 实体解码静态断言；"
              "--allow-real 时追加 -o 落盘 JSON 结构与实体解码校验"),

    dict(scope="dir/Workbuddy专属", name="wai-deploy-parity",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_deploy_parity.py",
         cmd=[PYTHON, "Workbuddy专属/wechat-article-to-ima/tests/test_deploy_parity.py"], shell=False,
         kind="regression", risk="offline",
         note="部署态 ↔ main blob 三项判据校验 + AGENTS.md §7.2 复采值生成"
              "（由外部工区一次性 _recapture_72.py 参数化回流，零硬编码路径）；"
              "双模式（真实部署态 / 部署态缺失时由 blob 合成副本自检，绝不静默 SKIP）、"
              "判据自身有效性下限、独立临时目录 1 字节腐坏反例注入验证检出力后逐字节还原；"
              "--json 结构化输出；零网络零凭据，不依赖当前工作目录"),
    dict(scope="dir/Workbuddy专属", name="wai-guide-reverse",
         path="Workbuddy专属/wechat-article-to-ima/tests/test_guide_reverse.py",
         cmd=[PYTHON, "Workbuddy专属/wechat-article-to-ima/tests/test_guide_reverse.py"], shell=False,
         kind="regression", risk="offline",
         note="引导词.md 契约门禁常驻反向测试（门禁铁律②；合并外部工区两份一次性脚本并去 worktree 时间戳硬编码）；"
              "6 组缺陷注入 → 断言 test_pipeline_contract.js 如期输出 ✗ 判据名且 exit≠0 → 逐字节还原 → 基线复跑全绿；"
              "直接跑被测门禁而非统一入口，避免自身被调度时递归；--json 结构化输出；零网络零凭据"),

    # ---- dir/tender-review-kit ----
    dict(scope="dir/tender-review-kit", name="trk-smoke", path="tender-review-kit/tests/test_smoke.py",
         cmd=[PYTHON, "tender-review-kit/tests/test_smoke.py"], shell=False,
         kind="regression", risk="offline",
         note="合成样本回归基线，自包含，需 python-docx"),
    dict(scope="dir/tender-review-kit", name="trk-qa-full", path="tender-review-kit/tests/test_qa_full.py",
         cmd=[PYTHON, "tender-review-kit/tests/test_qa_full.py"], shell=False,
         kind="regression", risk="offline",
         note="全脚本回归+边界+对抗，自包含，需 python-docx"),

    # ---- dir/ref-material-writing ----
    dict(scope="dir/ref-material-writing", name="rmw-cli", path="ref-material-writing/scripts/smoke/test_anysearch_cli.py",
         cmd=[PYTHON, "-m", "unittest", "ref-material-writing.scripts.smoke.test_anysearch_cli", "-v"], shell=False,
         kind="regression", risk="offline",
         note="AnySearch CLI 全场景+边界，mock requests，离线"),
    dict(scope="dir/ref-material-writing", name="rmw-upstream", path="ref-material-writing/scripts/smoke/test_check_anysearch_upstream.py",
         cmd=[PYTHON, "-m", "unittest", "ref-material-writing.scripts.smoke.test_check_anysearch_upstream", "-v"], shell=False,
         kind="regression", risk="offline",
         note="上游一致性，mock gh，仅本地 git hash-object，离线"),
    dict(scope="dir/ref-material-writing", name="rmw-runtime", path="ref-material-writing/scripts/smoke/tier3_runtime_ref.py",
         cmd=[PYTHON, "ref-material-writing/scripts/smoke/tier3_runtime_ref.py"], shell=False,
         kind="smoke", risk="needs-binary",
         note="CLI 运行态门禁，需 uv + uv 工程；uv 工程缺失时自动跳过而非失败"),

    # ---- dir/file-structure-organizer ----
    dict(scope="dir/file-structure-organizer", name="fso-audit", path="file-structure-organizer/references/test_structure_audit.py",
         cmd=[PYTHON, "file-structure-organizer/references/test_structure_audit.py"], shell=False,
         kind="regression", risk="offline",
         note="结构审计脚本自检（未经逐行核验；若实际触网请改标 needs-api）"),

    # ---- dir/legado-source-doctor ----
    dict(scope="dir/legado-source-doctor", name="doctor-selftest",
         path="legado-source-doctor/scripts/selftest.py",
         cmd=[PYTHON, "legado-source-doctor/scripts/selftest.py"], shell=False,
         kind="regression", risk="offline",
         note="书源五链路体检与自动精修纯函数回归（44 项，不触网、不依赖设备）；"
              "覆盖失效口径/UNJUDGED、静态校验 12 类规则、R1–R3/S1 候选、复验门、"
              "断点回放、基线保态、报告守恒与编排计划"),

    # ---- meta（Memory-Data）----
    dict(scope="meta", name="mem-system", path="Memory-Data/test_memory_system.py",
         cmd=[PYTHON, "Memory-Data/test_memory_system.py"], shell=False,
         kind="regression", risk="offline",
         note="记忆体系唯一测试源，29/29 PASS（须先满足记忆维护门禁）"),
    dict(scope="meta", name="deploy-skill-regression",
         path="scripts/smoke/test_deploy_skill.py",
         cmd=[PYTHON, "scripts/smoke/test_deploy_skill.py"], shell=False,
         kind="regression", risk="offline",
         note="仓库级唯一同步器 deploy-skill.cjs 离线回归：§7.2 注册表解析 / 单文件形态转换 / "
              "预演零写盘 / §7.3 三项判据 / 注入 1 字节腐坏的反向测试 / --exclude 与拒绝未登记技能；"
              "仅写 tempfile 临时目录，不触碰真实部署态"),
    dict(scope="meta", name="gen-registry-row",
         path="scripts/smoke/test_gen_registry_row.py",
         cmd=[PYTHON, "scripts/smoke/test_gen_registry_row.py"], shell=False,
         kind="regression", risk="offline",
         note="AGENTS.md §7.2 主表「实测」列生成器 gen-registry-row.cjs 离线回归：--list 解析主表映射 / "
              "--skill 人类可读输出含聚合 md5 与文件数维度 / --json 输出 aggregate_md5 为 32 位 hex；"
              "纯只读复采 main blob，不调用 --rewrite、不写盘、不触碰真实部署态"),

    # ---- dir/skill-forge ----
    dict(scope="dir/skill-forge", name="sf-quick-gate", path="skill-forge/tests/test_quick_validate.py",
         cmd=[PYTHON, "skill-forge/tests/test_quick_validate.py"], shell=False,
         kind="smoke", risk="offline",
         note="确定性快速门禁 14 项反向注入：真 YAML 子集解析与顶层键白名单、编码与行尾、命名与长度、描述五要素与模糊词；纯标准库离线"),
    dict(scope="dir/skill-forge", name="sf-contract", path="skill-forge/tests/test_skill_forge.py",
         cmd=[PYTHON, "skill-forge/tests/test_skill_forge.py"], shell=False,
         kind="regression", risk="offline",
         note="目录契约 14 项：方案 A 条件式双输出、7 类缺陷注入自检、恒真判据反评、双跑与确定性切分、覆盖写盘守卫、相对引用与 CR/BOM 审计；纯标准库离线"),
]


def _filter(scope: str | None, allow_real: bool):
    out = []
    for e in TEST_ENTRIES:
        if scope and e["scope"] != scope:
            continue
        if e["risk"] == "needs-api" and not allow_real:
            continue
        out.append(e)
    return out


def list_tests() -> int:
    """打印测试资产清单（唯一事实源视图）。"""
    # SCOPE 列宽按最长 scope 动态取值（+2 留间隔），避免长 scope 与 KIND 列粘连
    scope_w = max((len(e["scope"]) for e in TEST_ENTRIES), default=0) + 2
    kind_w, risk_w, name_w = 12, 14, 20
    sep_w = scope_w + kind_w + risk_w + name_w + 4
    print("=== 测试资产清单（唯一事实源：scripts/smoke/test_manifest.py）===")
    print(f"{'SCOPE':<{scope_w}}{'KIND':<{kind_w}}{'RISK':<{risk_w}}{'NAME':<{name_w}}PATH")
    print("-" * sep_w)
    for e in TEST_ENTRIES:
        print(f"{e['scope']:<{scope_w}}{e['kind']:<{kind_w}}{e['risk']:<{risk_w}}{e['name']:<{name_w}}{e['path']}")
    print("-" * 100)
    print("说明：")
    print("  - 仓库级冒烟(smoke-tier0-6) 是 CI 唯一自动入口；其余为本地/人工门禁。")
    print("  - risk=needs-api 为真实态测试，默认不运行，须 --allow-real 显式门控。")
    print("  - 运行：python scripts/smoke/run_all.py --list-tests / --scope <scope> --project-tests")
    return 0


def _entry_cmd_str(e: dict) -> str:
    if e.get("shell"):
        # cmd 第二项起拼接为 shell 串
        return " ".join(str(c) for c in e["cmd"])
    return " ".join(str(c) for c in e["cmd"])


def run_project_tests(scope: str | None, allow_real: bool) -> int:
    """按 scope 运行项目级测试（离线 + needs-binary；needs-api 除非 allow_real）。"""
    entries = _filter(scope, allow_real)
    if not entries:
        print(f"无匹配测试（scope={scope or 'all'}, allow_real={allow_real}）")
        return 0
    print(f"=== 运行项目级测试（scope={scope or 'all'}, allow_real={allow_real}）===")
    passed = failed = skipped = 0
    for e in entries:
        print(f"\n--- [{e['scope']}] {e['name']} ({e['kind']}/{e['risk']}) ---")
        print(f"  cmd: {_entry_cmd_str(e)}")
        try:
            if e.get("shell"):
                rc = subprocess.run(_entry_cmd_str(e), shell=True, cwd=str(REPO_ROOT),
                                    capture_output=False).returncode
            else:
                rc = subprocess.run(e["cmd"], cwd=str(REPO_ROOT),
                                    capture_output=False).returncode
        except FileNotFoundError as ex:
            print(f"  [SKIP] 命令不可用：{ex}")
            skipped += 1
            continue
        if rc == 0:
            print(f"  [PASS] {e['name']}")
            passed += 1
        else:
            print(f"  [FAIL] {e['name']} (exit={rc})")
            failed += 1
    print("\n=== 项目级测试结果 ===")
    print(f"PASS={passed}  FAIL={failed}  SKIP={skipped}")
    return 1 if failed else 0


# 测试过程/临时文件清理目标（相对仓库根）；与 AGENTS.md §8.3⑤ 衔接
# 注：github-personal-manager 的两处运行期产物（skill 内 .gitignore 明列
# 「冒烟测试运行期产物」/「回归测试运行期产物」）须成对收录，漏收其一即残留。
CLEANUP_DIRS = [
    "code-review-combo/.verify_tmp",
    "github-personal-manager/smoke/tmp",
    "github-personal-manager/regression/tmp",
    "tender-review-kit/tests/workspace",
]


def cleanup() -> int:
    """清理测试衍生/临时/过程文件（不删可复用测试脚本）。"""
    import shutil
    removed = 0
    for rel in CLEANUP_DIRS:
        p = REPO_ROOT / rel
        if p.exists() and p.is_dir():
            shutil.rmtree(p)
            removed += 1
            print(f"[CLEAN] 已删除目录：{rel}")
    # 清理测试目录下的 __pycache__
    for pat in ("**/tests/__pycache__", "**/smoke/__pycache__", "scripts/smoke/__pycache__"):
        for d in REPO_ROOT.glob(pat):
            if d.is_dir():
                shutil.rmtree(d)
                removed += 1
                print(f"[CLEAN] 已删除缓存：{d.relative_to(REPO_ROOT)}")
    if removed == 0:
        print("[CLEAN] 无可清理项（已干净）")
    else:
        print(f"[CLEAN] 共清理 {removed} 项")
    return 0


def scan_unregistered() -> int:
    """扫描含 tests/ 或 smoke/ 的目录，核对是否已全部登记（支持「扫描优先」纪律）。

    扫描范围含**嵌套技能目录**：目录型 Skill 可位于合集目录内（如 `Workbuddy专属/<子技能>/`），
    原实现只遍历仓库根下一层，会漏掉嵌套技能的测试目录 —— 导致「新增测试未登记」无法被发现。
    现按「含 SKILL.md 的目录即技能根」逐层发现技能根，并检查其 tests/ 与 smoke/ 子目录。
    """
    registered_dirs = set()
    for e in TEST_ENTRIES:
        p = (REPO_ROOT / e["path"]).parent
        registered_dirs.add(p)
    gaps = []
    skip_names = {".git", "worktrees", "_gsdata_", "reports", "node_modules",
                  ".workbuddy", "Memory-Data", "__pycache__", "dist", "build"}
    for d in sorted(REPO_ROOT.iterdir()):
        if not d.is_dir() or d.name in skip_names:
            continue
        for sub in ("tests", "smoke", "scripts/smoke"):
            cand = d / sub
            if cand.is_dir() and cand not in registered_dirs:
                gaps.append(str(cand.relative_to(REPO_ROOT)))
    # 嵌套技能目录：含 SKILL.md 的目录即技能根（合集目录内的子技能）
    for skill_md in sorted(REPO_ROOT.rglob("SKILL.md")):
        root = skill_md.parent
        if any(part in skip_names for part in root.relative_to(REPO_ROOT).parts):
            continue
        for sub in ("tests", "smoke"):
            cand = root / sub
            if cand.is_dir() and cand not in registered_dirs:
                gaps.append(str(cand.relative_to(REPO_ROOT)))
    if gaps:
        print("[SCAN] 以下测试目录尚未在清单登记，建议补登：")
        for g in sorted(set(gaps)):
            print(f"  - {g}")
        return 1
    print("[SCAN] 全部测试目录均已登记，无遗漏。")
    return 0


if __name__ == "__main__":
    sys.exit(list_tests())
