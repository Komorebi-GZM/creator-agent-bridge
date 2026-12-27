# 独立 QA / 对抗验收工作区（`qa/`）

本分支 `qa/adversarial-acceptance` 是独立于默认交付分支 `main` 的**孤儿（orphan）质量保障分支**，用于归档「品牌达人合作平台 Agent 接入」项目的 **7 轮独立对抗验收（QA-1 至 QA-7）** 计划、需求追踪矩阵、对抗测试脚本、属性测试、变异测试、缺陷闭环报告与脱敏运行证据。

> **分支隔离说明**：正式答卷与可运行代码严格位于默认分支 `main`（仅保留题定 10 个受控文件，最终交付提交 `8d535e5`）。本分支仅作独立测试工程与质量追溯归档，与 `main` 无共同提交历史，不影响默认分支的目录结构与交付校验。

## 1. 验收原则与边界

- **独立预期（Independent Oracle）**：所有预期结果依据业务规则独立推导，不复用研发方核心业务函数推导预期，也不以研发自测通过直接代替放行。
- **只汇报、不越界**：QA 仅在独立临时目录中基于只读快照（`git archive` / 冻结 ZIP）与隔离 Python 3.12 环境（`-I -S -B`）执行黑盒复测与变异实验，不改动研发源码或原始快照。
- **可复现证据链**：每轮验收按被测 Commit SHA 独立归档脚本与脱敏日志，不覆盖历史轮次证据。

## 2. 7 轮对抗验收总览

| 轮次 | 被测版本 | 测试重点与规模 | 验收结论 | 报告 |
|---|---|---|---|---|
| QA-1 | `6bd2242` | 契约 Schema（Draft 2020-12）合法性、权限边界与目录门禁 | 发现契约/门禁缺口 | [qa-1-6bd2242-report.md](findings/qa-1-6bd2242-report.md) |
| QA-2 | `9100fbc` | CLI 黑盒安全、工具调用计数、凭据脱敏与异常隔离（预合入 + 正式主干） | 识别越权/脱敏边界并追踪闭环 | [qa-2-9100fbc-report.md](findings/qa-2-9100fbc-report.md) |
| QA-3 | `f17bc13` | 整卷 4 题 + 加分题一致性质检、Git 历史与自查自修实证复现 | 验证自修闭环与跨文件口径 | [qa-3-f17bc13-report.md](findings/qa-3-f17bc13-report.md) |
| QA-4 | `46810c2` | 全面回归与 M7 工程加固红队验证 | 既有缺口闭环 | [qa-4-46810c2-report.md](findings/qa-4-46810c2-report.md) |
| QA-5 | `46810c2` | 非常规红队对抗（重复 JSON 键、Unicode 同形/全角绕过、敏感标识绕过） | 检出深层边界并推动加固 | [qa-5-46810c2-redteam-report.md](findings/qa-5-46810c2-redteam-report.md) |
| QA-6 | `d3442d2` | 6 项红队定向复测 + 确定性双副本门禁 | 定向闭环通过 | [qa-6-d3442d2-report.md](findings/qa-6-d3442d2-report.md) |
| **QA-7** | **`49f7e10`** | **独立新增 229 项用例（H1/H2/H3 防重复触达、同族变体、30 组跨条件组合）+ 1,200 轮属性测试（4,000 次不变量检查，0 失败）+ 24 项变异测试（24/24 击杀，0 存活）+ 8 项旧测调整 AST 逐行审计 + 公开仓库匿名一致性校验** | **0 P0 / 0 P1 / 0 MUST 违规；测试冻结，建议放行**（后续 `8d535e5` 仅更新 `agent_bridge/README.md` 本人实跑声明，其余 9 文件与 `49f7e10` 逐字节一致） | [qa-7-49f7e10-report.md](findings/qa-7-49f7e10-report.md) |

## 3. 目录结构

```text
qa/
├── README.md                         # 本说明文件（QA-1 至 QA-7 验收总览）
├── requirements-matrix.md            # 原题独立需求追踪矩阵（MUST / INFERRED / AMBIGUOUS / OPTIONAL）
├── acceptance-plan.md                # 独立验收计划、答卷评审清单与 Python 3.12 隔离运行方案
├── adversarial-cases.md              # 15 类对抗测试用例蓝图
├── ambiguities-and-scoring-risks.md  # 题面歧义与潜在扣分点风险分析
├── fixtures/                         # 动态对抗测试集分组与独立 Oracle 原则说明
│   └── README.md
├── tests/                            # 独立门禁检查与 QA-1 至 QA-7 自动化验证套件
│   ├── README.md
│   ├── check_delivery_gates.py       # 交付目录、双副本一致性与 Git 历史密钥扫描工具
│   ├── test_check_delivery_gates.py  # 门禁工具自身单元测试
│   ├── verify_qa1_contracts.py       # QA-1 契约与 Schema 核验
│   ├── verify_qa2_adversarial.py     # QA-2 黑盒安全与异常隔离对抗
│   ├── verify_qa3_full_exam.py       # QA-3 整卷跨产物一致性核验
│   ├── verify_qa4_regression.py      # QA-4 全面回归与工程加固验证
│   ├── verify_qa5_redteam.py         # QA-5 非常规红队对抗
│   ├── verify_qa6_regression.py      # QA-6 六项定向复测
│   ├── verify_qa7_regression.py      # QA-7 回归与 H1/H2/H3 原样例重放
│   ├── verify_qa7_variants.py        # QA-7 同族变体与合法对照扩展套件
│   ├── verify_qa7_combinations.py    # QA-7 30 组跨风险族组合对抗
│   ├── verify_qa7_properties.py      # QA-7 1,200 轮固定种子属性测试（10 项核心不变量）
│   ├── verify_qa7_mutations.py       # QA-7 24 项独立变异测试（研发基线 + QA 自主设计）
│   └── verify_qa7_docs_and_delivery.py # QA-7 P1 文档/示例/Schema 与白盒旧测审计
├── findings/                         # 缺陷模板与 QA-1 至 QA-7 分轮次完整报告
│   ├── README.md
│   ├── defect-template.md
│   └── qa-1-*.md ~ qa-7-*.md
└── evidence/                         # 按被测 Commit SHA 隔离归档的脱敏原始证据
    ├── README.md
    └── <short-sha>-qa<N>-round-01/
```

## 4. 最终状态（已冻结）

- **交付基线**：`main` 分支 `8d535e5`（核心代码、166 项单测、fixtures、`answer.md`、双副本 `report.md` 与 `errors.log` 均与 QA-7 冻结版本 `49f7e10` 完全一致；`8d535e5` 仅补充提交人本人实跑 `49f7e10` 的核对记录）。
- **质量门禁**：P0 缺陷 `0`、P1 缺陷 `0`、题面 `MUST` 违规 `0`；研发隔离单测 `166/166` 通过；QA-7 独立属性测试 `1,200` 轮 `0` 失败；独立变异测试 `24/24` 有效击杀（`0` 存活）。
- **已披露非阻断尾项**：`DEC-QA7-01` 与 `ISS-022`–`ISS-025`（非阻断 P2/P3，均为 0 越权执行、0 适配器调用）已完整记录于 [qa-7-49f7e10-report.md](findings/qa-7-49f7e10-report.md)。
