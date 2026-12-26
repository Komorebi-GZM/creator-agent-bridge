# 实现无关验收检查工具与独立测试目录（`qa/tests/`）

本目录存放两类测试资产：

1. **当前阶段（契约冻结前）——实现无关的通用交付门禁工具**：
   - [check_delivery_gates.py](./check_delivery_gates.py)：纯 Python 3.12 标准库编写的只读检查工具，仅校验原题面已明确写死的硬性要求：
     - 固定目录结构完整性（9 个必交路径 + 禁止提交文件探测）；
     - 根目录与 `agent_bridge/` 下 `report.md`、`errors.log` 的逐字节一致性（SHA-256）；
     - `agent_bridge/fixtures/fixtures.json` 基础 JSON 语法合法性（不预设内部键名）；
     - `agent_bridge/test_agent_bridge.py` 基于 Python `ast` 的单测数量静态校验（`≥6`，仅作静态基线，正式验收必须配合实跑）；
     - 工作树与只读 Git 全历史的高置信凭据/私钥/`.env` 扫描；
     - `report.md` 状态语义红线初筛（`skipped`/`duplicate` 误标已发送、`drain_budget_exceeded` 误标永久失败或缺失重试语义）；
     - 同输入连跑两次 `report.md` 的逐字节确定性比对（`--compare-reports`）。
   - [test_check_delivery_gates.py](./test_check_delivery_gates.py)：针对 `check_delivery_gates.py` 本身的单元测试，确保 QA 工具自身无误报/漏报。

2. **后续阶段（契约冻结后）——独立对抗黑盒测试套件**：
   - 待研发方冻结契约并提供候选 Commit SHA 后，将在本目录新增按冻结接口适配的对抗测试脚本（覆盖 [adversarial-cases.md](../adversarial-cases.md) 中的 15 类用例），在隔离临时副本中运行，绝不改动研发方源码。

## 使用方式（Python 3.12）

```bash
# 运行 QA 门禁工具自身单测（使用本机已有 Python 3.12，无需安装任何外部依赖）
/Users/komorebi/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12 \
  -m unittest discover -s qa/tests -p "test_*.py" -v

# 对隔离导出快照执行交付门禁与只读 Git 历史检查
/Users/komorebi/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12 \
  qa/tests/check_delivery_gates.py \
  --target /tmp/qa-accept-snapshot \
  --git-repo /path/to/candidate-repo

# 校验两次独立运行生成的 report.md 是否逐字节一致
/Users/komorebi/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12 \
  qa/tests/check_delivery_gates.py \
  --compare-reports /tmp/run1/report.md /tmp/run2/report.md
```
