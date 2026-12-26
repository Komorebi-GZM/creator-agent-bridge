# 独立 QA / 对抗验收工作区（`qa/`）

本目录隶属于独立质量审查分支 `qa/adversarial-acceptance`，用于存放「品牌达人合作平台 Agent 接入」笔试项目的**独立需求追踪、验收计划、对抗测试用例、歧义与扣分风险分析、实现无关验证脚本、缺陷记录与验收证据**。

## 1. 定位与边界

- **独立性**：以原始笔试题面 [技术实习生笔试题 · 品牌达人合作平台 Agent 接入.md](../problems/技术实习生笔试题%20·%20品牌达人合作平台%20Agent%20接入.md) 为最高依据，不默认研发方设计与实现正确，不复用研发方核心业务函数推导预期结果。
- **只汇报、不修复**：本分支仅负责严肃审查、独立对抗测试与证据留存；不对 `main` 分支、原始试题、研发方工作区或正式答卷仓库执行任何写操作。
- **阶段纪律**：在研发方冻结契约并交付明确候选版本（Commit SHA + 只读快照 + 运行说明）之前，本目录仅维护**实现无关**的验收规范、用例设计、歧义清单与通用交付门禁检查工具，不将未冻结字段名或 CLI 参数预设为强制验收条件。

## 2. 目录结构

```text
qa/
├── README.md                         # 本说明文件
├── requirements-matrix.md            # 原题独立需求追踪矩阵（区分 MUST / INFERRED / AMBIGUOUS / OPTIONAL）
├── acceptance-plan.md                # 独立验收计划、答卷评审清单与 Python 3.12 黑盒运行方案
├── adversarial-cases.md              # 15 类对抗测试用例设计（实现无关抽象输入与独立预期）
├── ambiguities-and-scoring-risks.md  # 题面歧义（需决策）与高风险潜在扣分点清单
├── fixtures/                         # 契约冻结后实例化对抗数据的蓝图与生成策略
│   └── README.md
├── tests/                            # 实现无关的交付门禁、安全扫描与确定性校验工具及自测
│   ├── README.md
│   ├── check_delivery_gates.py
│   └── test_check_delivery_gates.py
├── findings/                         # 缺陷报告模板与按轮次归档的审查发现
│   ├── README.md
│   └── defect-template.md
└── evidence/                         # 按被测 Commit SHA 隔离保存的实跑证据
    └── README.md
```

## 3. 当前状态

- **项目阶段**：只读需求审查与设计决策阶段（正式答卷尚未冻结与交付）。
- **测试执行状态**：所有针对研发产出的验收项当前均标记为 `未执行`；仅 `qa/tests/check_delivery_gates.py` 自身工具单测在本地通过验证。
- **后续触发条件**：待研发方提供明确的被测 Commit SHA、只读代码快照、冻结契约与运行命令后，在隔离临时目录内以 Python 3.12 启动首轮正式黑盒验收。
