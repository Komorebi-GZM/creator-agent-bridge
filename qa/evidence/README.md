# 验收证据归档规范（`qa/evidence/`）

本目录用于按被测版本隔离保存正式验收阶段产生的原始命令输出、哈希校验值与日志快照，确保每一条验收结论都**真实、可复现、可追溯**，且绝不混淆不同 Commit 的测试结果。

## 1. 目录命名规则

```text
qa/evidence/
└── <short-sha>-round-<N>/
    ├── metadata.md              # 被测 Commit SHA、快照来源、执行时间、Python/OS 版本、冻结契约版本
    ├── delivery-gate.log        # check_delivery_gates.py 原始输出与退出码
    ├── dev-unit-tests.log       # 研发方自带单测在隔离 Python 3.12 环境中的原始运行输出
    ├── cli-run-1.log            # 首次运行推荐命令的 stdout/stderr 与退出码
    ├── cli-run-2.log            # 同输入二次运行的 stdout/stderr 与退出码
    ├── determinism.sha256       # 两次运行产物（report.md、errors.log）的 SHA-256 校验与 diff 结果
    ├── adversarial-tests.log    # QA 独立对抗测试套件运行原始输出
    └── git-audit.log            # 候选仓库 git log、历史敏感扫描与自查自修追溯证据
```

## 2. 证据留存铁律

1. **禁止改写输出**：所有 `.log` 文件必须为命令真实重定向结果，不得手工润色或截断失败信息。
2. **禁止污染被测源**：验收命令必须指向隔离临时副本（如 `mktemp -d` 创建的运行目录），禁止在研发方工作区直接产生运行产物。
3. **版本强绑定**：若研发方提交了修复 Commit，必须新建 `<new-short-sha>-round-<N+1>/`，禁止覆盖历史轮次目录。
4. **敏感信息脱敏**：虽然本项目仅使用虚构业务数据，归档前仍需确认证据中未意外混入本机环境变量、Token 或个人凭据。
