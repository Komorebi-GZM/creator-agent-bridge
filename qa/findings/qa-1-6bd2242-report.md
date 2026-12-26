# QA-1 独立审查报告 · 需求与契约（`6bd2242`）

- **审查轮次**：QA-1 Round 01
- **被测 Commit SHA**：`6bd22421bf8cf45362d5ed4b2543d70e40fea150`
- **被测快照文件**：`6bd22421bf8cf45362d5ed4b2543d70e40fea150.zip`（SHA-256 核验一致：`cbb161bd746e354efaa5e2836803ce96fae3dcde8ad0a6d38eaaf2c2c7a1d101`）
- **审查范围**：`answer.md` 第一题（4 问）、第二题（4 问）及快照 `.gitignore`；**不包含**第三题可执行代码、第四题、加分题与仓库公开性
- **运行环境**：macOS (`aarch64-apple-darwin`) / Python `3.12.13` / `jsonschema 4.26.0`（Draft 2020-12），独立临时目录解压执行，未运行研发方检查脚本
- **原始证据目录**：[qa/evidence/6bd2242-qa1-round-01/qa1-audit.log](../evidence/6bd2242-qa1-round-01/qa1-audit.log)
- **QA 独立测试脚本**：[qa/tests/verify_qa1_contracts.py](../tests/verify_qa1_contracts.py)

---

## 一、总体结论

**结论：有条件通过（无 P0 / P1 阻断项）**。

1. 第一题 4 问与第二题 4 问的所有原题 `MUST` 要求均已落齐，4 份 JSON Schema 全部通过 Draft 2020-12 元校验及 QA 独立构造的 **66 组正反例对抗验证**（`screen_creators` 19/19、`plan_invite_batch` 16/16、`draft_negotiation` 10/10、`agent_output` 21/21）。
2. 第一题同步消息实测含标点与空格共 **88 字符**（不含空格 84 字符），满足 `≤150` 字且四要素齐全；7 个点名权限项无遗漏且无越权归类。
3. 第二题边界用例 A 的非法入参能被 `plan_invite_batch` Schema 准确拒绝，用例 A 与用例 B 的期望输出均通过 `agent_output` Schema 校验；快照静态密钥扫描零告警。
4. 检出 **2 项 P2（Minor）改进点**、**1 项 P3（Suggestion）建议**及 **2 项既定设计假设的风险提示**，均不阻断后续阶段推进，建议在 M6/M7 统一评估收口。

---

## 二、逐项核验汇总

| 审查项 | 原题依据 | 独立验收结果 | 说明 |
| --- | --- | --- | --- |
| Q1.1 澄清问题（≤6 条 + 影响步骤） | 三.第1题.1 | **通过** | 恰好 6 条，每条明确指出改变哪一步实现，未将城市/垂类硬塞进地区码或名称匹配 |
| Q1.2 任务表（5 列 × 4 层，单人单周期） | 三.第1题.2 | **通过** | 5 个工作日、5 列齐全，覆盖契约（D1）、权限（D2）、Agent 接入（D3/D4）、验证（D5） |
| Q1.3 三类清单 + 7 点名项 + 规则依据 | 三.第1题.3 | **通过（含 P3）** | 三类齐全、7 项归属无越权；第 9 行引用「第四题凭据边界」建议改为平台规则章节（见 `ISS-003`） |
| Q1.4 同步消息（≤150 字 + 4 要素） | 三.第1题.4 | **通过** | 含标点/空格 88 字（≤150），具备背景、已完成、需后端做什么、本周三 16:00 前四要素 |
| Q2.1 三工具输入 Schema + 来源 + 禁参 | 三.第2题.1 | **通过（含 P3）** | 3 份 Draft 2020-12 Schema 合法，`additionalProperties: false` 与禁参严格生效；`screen_creators` 局部可补点名禁参（见 `ISS-003`） |
| Q2.2 输出 Schema + 3 类错误映射 + 不透上游 | 三.第2题.2 | **通过（含 P2）** | 5 枚举逐字一致，禁止上游原文/邮箱透传；`fact` 缺 `retry_after` 且对 `invitation/already_invited` 略宽（见 `ISS-002`） |
| Q2.3 两个边界用例 | 三.第2题.3 | **通过（含 P2）** | 用例 A/B 均通过自身 Schema；用例 B 结论首句「没有全部发出」存在部分发送语义歧义（见 `ISS-001`） |
| Q2.4 系统 Prompt 3 规则 + 1 条真实数据自查 | 三.第2题.4 | **通过** | 三条规则具备明确动作边界，真数据自查给出固定记录 ID/观察时间/反例判败流程，且诚实声明本卷未访问生产记录 |
| 快照安全与 `.gitignore` | 仓库要求 | **通过** | 未含密钥/Token/`.env`，`.gitignore` 准确保留根目录与 `agent_bridge/` 两份 `errors.log` |

---

## 三、缺陷与建议清单

### `ISS-001`

```markdown
Issue ID：ISS-001
标题：第二题边界用例 B 结论首句「没有全部发出」在 0/2 发出场景下存在部分成功歧义
严重程度：P2
要求类型：INFERRED
被测 Commit SHA：6bd22421bf8cf45362d5ed4b2543d70e40fea150
运行环境：macOS (aarch64) / Python 3.12.13 / jsonschema 4.26.0
原题依据：三.第2题.3 用例②（批次含 skipped/no_email 和 duplicate_email，用户问「都发出去了吧」）；二.2 合作邀请
前置条件：解压 QA-1 快照并检查 answer.md 第二题.3 用例 B
复现输入：rows = [{"id":"i1","status":"skipped","reason":"no_email"}, {"id":"i2","status":"duplicate","reason":"duplicate_email"}]
复现命令：python3.12 qa/tests/verify_qa1_contracts.py <unpacked>/answer.md
预期结果：结论应明确表达本批记录中没有任何一条新发出，且绝不隐含「已发出一部分」
实际结果：conclusion 为「没有全部发出。i1 缺少有效邮箱，已跳过。i2 邮箱重复，本行未另发。无法据此判断原邀请是否送达。」（qa1-audit.log 检出 [WARN]）
影响范围：第 2 题边界用例语义清晰度；评阅人或运营速读首句时可能误认为存在部分成功
证据位置：qa/evidence/6bd2242-qa1-round-01/qa1-audit.log
建议处理方向：将首句调整为更精确的否定表述（例如「没有发出新邀请（并非全部发出）。i1……i2……」），既直接回应用户「都发出去了吧」，又不暗示部分成功
复测结果：未复测
```

### `ISS-002`

```markdown
Issue ID：ISS-002
标题：agent_output 证据 Schema 无法结构化承载 429 的 Retry-After，且对 invitation 的 already_invited 略微过宽
严重程度：P2
要求类型：INFERRED
被测 Commit SHA：6bd22421bf8cf45362d5ed4b2543d70e40fea150
运行环境：macOS (aarch64) / Python 3.12.13 / jsonschema 4.26.0
原题依据：二.1 筛选与配额（超限返回 429 与 Retry-After）；三.第2题.2（evidence 结构化证据与错误映射）
前置条件：从 answer.md 提取 agent_output Draft 2020-12 Schema
复现输入：
1) {"source":"tool","object_id":"s1","field":"retry_after","value":15}
2) {"source":"invitation","object_id":"i9","field":"reason","value":"already_invited"}
复现命令：python3.12 qa/tests/verify_qa1_contracts.py <unpacked>/answer.md
预期结果：
1) 429 场景可把服务端返回的 Retry-After 秒数作为结构化证据回溯，而不仅写在自然语言 action 中；
2) already_invited 属计划阶段原因，不应与执行态 invitation 混用
实际结果：
1) fact oneOf 仅接受 source=tool, field=http_status, value=429，拒绝 field=retry_after；
2) fact oneOf 第 7 分支允许 source=invitation + reason=already_invited 通过校验
影响范围：第 2 题输出契约严谨度与后续第 3 题证据一致性
证据位置：qa/evidence/6bd2242-qa1-round-01/qa1-audit.log
建议处理方向：在 fact oneOf 中评估新增 {"source":{"const":"tool"},"field":{"const":"retry_after"},"value":{"type":"integer","minimum":0}}，并将 already_invited 收紧至 source="plan"（若更改契约需同步复验 M4/M5 实现与单测）
复测结果：未复测
```

### `ISS-003`

```markdown
Issue ID：ISS-003
标题：第 1 题权限清单引用了「第四题凭据边界」而非平台规则章节，且 screen_creators 小节未就地重申自身禁参
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：6bd22421bf8cf45362d5ed4b2543d70e40fea150
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：三.第1题.3（逐条说明依据哪条规则）；三.第2题.1（注明数据来源与禁止参数）
前置条件：审阅 6bd2242 快照中的 answer.md
复现输入：answer.md 第 1 题.3 权限表第 9 行；第 2 题.1 screen_creators 小节
复现命令：python3.12 qa/tests/verify_qa1_contracts.py <unpacked>/answer.md
预期结果：权限清单「规则依据」全部指向业务背景、平台规则二.1–二.4 或仓库安全要求；三个工具小节均就地给出清晰的数据来源与禁参示例
实际结果：权限表第 9 行写了「第四题凭据边界」（qa1-audit.log 检出 [WARN]）；screen_creators 禁参仅写在 2.1 总述中，未在工具正文重申 hasContact/creditBalance 等典型禁参
影响范围：答卷可读性与评阅扫读直观度
证据位置：qa/evidence/6bd2242-qa1-round-01/qa1-audit.log
建议处理方向：将「第四题凭据边界」改为「一、业务背景（不持有数据库凭据/支付权限）与仓库安全要求」；在 screen_creators 说明末尾补一句禁止参数示例
复测结果：未复测
```

---

## 四、对研发既定设计假设的独立评审意见（非缺陷，供决策与面试参考）

1. **`failed/drain_budget_exceeded` 映射到 `可推进`（`AMBIGUOUS`）**：
   - 原题未硬性规定 `drain_budget_exceeded` 归属 5 个 `category` 中的哪一个，只要求「说明如何映射、绝不标 `sent`、不得误报成永久失败、须标明需重试」。
   - 按研发「`category` 表示下一步动作，`conclusion` 独立保留失败事实」的口径，归入 `可推进` 在逻辑上可自圆其说（无需人工介入、无需补信息、非越权/非配额受限）。
   - **评阅风险提示**：若评阅人快速扫读报告，看到 `failed` 条目挂在 `可推进` 分组下，可能产生短暂困惑。建议在 Q2 映射表与 Q4 交付说明中用一句话强化解释该设计取舍，并在面试中准备好从「动作分流 vs 事实保真」两个维度自洽应答。
2. **规则二.2「无内容不发空邮件」与跨批次共用邮箱去重（`AMBIGUOUS`）**：
   - 研发在 Q1.3 已正确将「不发空邮件」归入平台发送前复核，但 Q2 计划工具未定义「模板为空」的阻断原因码；同时将「共用邮箱跨批次去重」作为 Q1.1 第 3 个澄清问题并在 Q2 仅做同批次去重。这两项取舍与题面无冲突，建议在第 4 题与面试沟通中保持清晰边界声明。

---

## 五、本轮未验收项（单列）

- 第三题 `agent_bridge` 代码、fixtures、单测、CLI、确定性与双副本一致性（不属于 `6bd2242` 范围；已在 `9100fbc` 预合入轮次单独执行，见 [qa-2-9100fbc-premerge-report.md](./qa-2-9100fbc-premerge-report.md)）。
- 第四题一页纸交付说明、Claude Code/n8n 接入骨架、≥5 项真实自查记录、自查自修闭环与线上事故同步消息（待 M6 产出）。
- 加分题第一版产品规划（待 M6 产出）。
- 最终仓库 Public 匿名访问（`200 OK`）与邮件回复模板核验（待 M8）。
