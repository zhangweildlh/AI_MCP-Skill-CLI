# 第三方来源致谢与许可（open-medical-skills v1.2.0 增强）

v1.2.0 的循证方法增强**采纳理念与结构，非逐字复制**。以下列出方法论来源与许可，以符合各来源的署名要求。

## 1. makidav/clinical-assistant（CC BY 4.0）

- 来源：<https://github.com/makidav/clinical-assistant>（v7.0，CC BY 4.0）。
- 本技能采纳的理念（经中文重写与本地化）：GRADE 证据分级、置信度校准（band + 依据 + 可改变条件）、LOOK UP/COMPUTE 纪律、排除审计（"已排除"是主张非事实）、命名实体而非类别、决策关键变量（hinge）与条件决策树、OPEN REQUESTS 待办清单、反方证据复核、高利害谨慎机制、频率用范围、13 视角临床会诊框架（本技能简化为 MDT 场景③的专科视角）、新颖度阶梯精神。
- 未复制其 SKILL.md 正文、脚本或 eval 文件；未使用其商标。
- 许可全文：<https://creativecommons.org/licenses/by/4.0/>

## 2. clinical-decision-making（SkillHub 社区技能）

- 来源：SkillHub `clinical-decision-making`（作者 user_054f2eea，中文技能）。
- 本技能采纳的理念（经重写）：循证决策五步法（PICO）、GRADE 推荐强度、NNT/NNH/LHH 决策思维、不确定性管理、[H/M/L] 结论置信度标注、L5 高利害谨慎、G-9 反方复核。
- 未复制其正文或 `evolution/` 文件。

## 3. AIPOCH / ebm-calculator（MIT）

- 来源：SkillHub `ebm-calculator`（AIPOCH，frontmatter `license: MIT`）。
- 移植内容：`scripts/ebm_calculator.py` 的核心计算逻辑（诊断四格表 PPV/NPV Bayes 校正、NNT、验前验后换算）。
- 本地化增强：全中文输出、输入范围校验、修正 LR− 在特异度=0 的边界处理、新增 NNH 与解释字段。
- MIT 许可：允许修改与再分发，保留本致谢即满足署名要求。

## 4. 其他参考技能（仅方法论启发，未移植内容）

- SkillHub `pubmed-lit-search`（MIT，严育忠）：PICO→MeSH→检索式的循证检索流程启发。
- SkillHub `deepevidence`（DeepEvidence Team）：可追溯引用与结构化报告启发。
- SkillHub `unisound-med-clinical-diagnosis`：多任务路由（`--task` 切换）启发。
- 上游 `Open-Medica/open-medical-skills`（MIT）：四个 vendored 子技能来源，见各子目录 `.upstream_version`。

## 5. 评价工具与报告标准

GRADE、AGREE II、QUADAS-2、RoB 2、ROBINS-I、AMSTAR-2 及 CONSORT/STARD/TRIPOD/PRISMA/CARE 属各自机构所有；本技能仅描述"何时、如何应用"，不复制其量表或评分表，使用时请从其官方来源获取。

---

> 本技能整体许可为 MIT；上述第三方内容仅在其各自许可范围内使用，本文件不构成对第三方许可的变更。
