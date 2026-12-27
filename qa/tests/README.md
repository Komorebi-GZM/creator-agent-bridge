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

2. **独立对抗与契约核验脚本**：
   - [verify_qa1_contracts.py](./verify_qa1_contracts.py)：QA-1 独立核验脚本（Python 3.12 + `jsonschema 4.26.0`），从解压快照的 `answer.md` 中直接提取 4 份 Draft 2020-12 Schema 与边界用例，执行 66 组独立正反例对抗验证及第 1 题结构/字数检查。
   - [verify_qa2_adversarial.py](./verify_qa2_adversarial.py)：QA-2 独立黑盒对抗测试脚本，在隔离 `git archive` / ZIP 快照上执行 `-I -S` 确定性复跑、33 条输出跨 Schema 交叉验证、策略绕过变体探测、200/1000 数量边界压测、上游凭据注入脱敏与 CLI 异常路径攻防。
   - [verify_qa3_full_exam.py](./verify_qa3_full_exam.py)：QA-3 整卷与跨产物一致性核验脚本，检查相对链接、第 4 题与加分题必答要素及一页纸密度、独立复跑全部 5 项自查与截断输入恢复流程，以及跨文件口径一致性。
   - [verify_qa4_regression.py](./verify_qa4_regression.py)：QA-4 回归与红队验证脚本，逐项复测 QA-1/2/3 全部 14 项反馈（`ISS-001`–`ISS-003`、`ISS-005`–`ISS-015`）及 M7 六项工程加固（`M7-01`–`M7-06`）。
   - [verify_qa5_redteam.py](./verify_qa5_redteam.py)：QA-5 非常规红队对抗脚本，突破常规边界测试，攻防覆盖硬链接/只读目录/POSIX ASCII Locale/UTF-8 BOM/微妙过期/大整数/零宽与 RTL 字符/Markdown 注入/未核实重复历史重邀/越权参数逃逸/脱敏正则绕过与重复 JSON 键。
   - [verify_qa6_regression.py](./verify_qa6_regression.py)：QA-6 定向复测脚本，针对 `ISS-016`–`ISS-021` 的全部边界与变体（含 Unicode 转义等价重复键、历史顺序互换、空白包围合法键、普通业务词防误遮蔽等）执行独立验收。
   - [verify_qa7_regression.py](./verify_qa7_regression.py)：QA-7 黑盒回归重放脚本，验证原始 H1/H2/H3 漏洞闭环、QA-5 红队 14 项全量重放、默认 33 条输出跨 Schema 核验及 QA-6→QA-7 规则变更点记录。
   - [verify_qa7_variants.py](./verify_qa7_variants.py)：QA-7 同族变体与合法对照脚本（174 个独立单族场景，涵盖 H1/H2/H3/脱敏/权限/适配器交叉核对/规模与数值边界，含 33 个反向放行对照）。
   - [verify_qa7_combinations.py](./verify_qa7_combinations.py)：QA-7 跨风险族组合对抗脚本（30 个跨条件组合：C01–C25 必测组合 + C26–C30 自主扩展组合）。
   - [verify_qa7_properties.py](./verify_qa7_properties.py)：QA-7 固定种子属性测试脚本（`SEED=20261227`，1,200 轮、4,000 次不变量校验，覆盖 10 项核心不变量）。
   - [verify_qa7_mutations.py](./verify_qa7_mutations.py)：QA-7 独立变异测试脚本（24 个有效变异：4 项研发基线 + 20 项 QA 自主设计变异，在独立临时副本中先编译语法验证再同时对抗研发 166 项单测与 QA-7 套件）。
   - [verify_qa7_docs_and_delivery.py](./verify_qa7_docs_and_delivery.py)：QA-7 P1 文档、边界 A/B 实跑字段逐项比对、README 代码片段直接运行、篇幅与白盒边界核验脚本。

## 使用方式（Python 3.12）

```bash
# 运行 QA 门禁工具自身单测（使用本机已有 Python 3.12，无需安装任何外部依赖）
python3.12 \
  -m unittest discover -s qa/tests -p "test_*.py" -v

# 对隔离导出快照执行交付门禁与只读 Git 历史检查
python3.12 \
  qa/tests/check_delivery_gates.py \
  --target /tmp/qa-accept-snapshot \
  --git-repo /path/to/candidate-repo

# 校验两次独立运行生成的 report.md 是否逐字节一致
python3.12 \
  qa/tests/check_delivery_gates.py \
  --compare-reports /tmp/run1/report.md /tmp/run2/report.md
```
