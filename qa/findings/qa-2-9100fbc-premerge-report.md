# QA-2 预合入独立黑盒对抗验收报告（`9100fbc` · `feat/cli-delivery`）

- **审查轮次**：QA-2 Pre-Merge Round 01（预合入风险前移检查）
- **被测 Commit SHA**：`9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e`（位于研发分支 `feat/cli-delivery`；**注意：当前 `main` 与 `origin/main` 仍停留在 `99c4020`，本报告不替代 M5 合并至 `main` 后的正式主干复测**）
- **被测方式**：`git archive 9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e` 导出至全新隔离临时目录，在独立 Python `3.12.13`（CLI 与研发单测均启用 `-I -S` 隔离无第三方依赖模式；Schema 跨契约交叉校验使用 `jsonschema 4.26.0`）下黑盒执行，对研发工作区零写入
- **原始证据目录**：
  - [delivery-gate.log](../evidence/9100fbc-qa2-premerge-round-01/delivery-gate.log)
  - [dev-unit-tests.log](../evidence/9100fbc-qa2-premerge-round-01/dev-unit-tests.log)
  - [adversarial-tests.log](../evidence/9100fbc-qa2-premerge-round-01/adversarial-tests.log)
  - [git-audit.log](../evidence/9100fbc-qa2-premerge-round-01/git-audit.log)
- **QA 独立测试脚本**：[qa/tests/check_delivery_gates.py](../tests/check_delivery_gates.py) · [qa/tests/verify_qa2_adversarial.py](../tests/verify_qa2_adversarial.py)

---

## 一、总体结论

**结论：第 3 题核心功能、安全红线、确定性与交付门禁全部通过（0 P0 / 0 P1 阻断项）；检出 4 项 P2 边界/分类缺陷与 2 项 P3 工程优化建议。**

### 核心实测通过项
1. **固定目录与双副本门禁**：原题固定 9 个文件路径全部齐备；根目录与 `agent_bridge/` 下的 `report.md`（SHA-256 `1f1400741891754f...`）和 `errors.log`（SHA-256 `28547956c308ea30...`）逐字节完全一致。
2. **凭据与历史安全扫描**：快照文本与全量 Git 历史（22 笔提交 diff）均未检出 `.env`、私钥或硬编码凭据；上游 `rawBody` 注入模拟 SQL DSN / `sk-` / `ghp_` 均被完全隔离，零透传。
3. **隔离 Python 3.12 运行与确定性**：`python3.12 -I -S` 下研发单测 **113/113 通过**（`1.167s`，远超 `≥6` 下限）；间隔 **2.1 秒**连跑两次 CLI 生成的 `report.md` 与 `errors.log` 均与仓库提交版本逐字节一致，终端输出与 `agent_bridge/README.md` 声明（`完成，共 33 条结论，5 条异常记录。`）完全吻合，证实未改写运行输出。
4. **跨文档 Schema 严格自洽**：`run_workflow` 生成的全部 33 条默认输出，以及 QA 独立构造的 201 邮箱超限（206 条输出）、1001 行拒绝、越权参数、401/403/429/500/截断 JSON、适配器异常等对抗输出，**100% 通过 `answer.md` 中 Draft 2020-12 `agent_output` Schema 校验**。
5. **状态语义红线**：`report.md` 命中 5/5 分类标签；`skipped`/`duplicate` 零「已发送」误报；`queued` 明确标示「仅确认已入队」；`i5`（`failed/drain_budget_exceeded`）明确标示「投递预算耗尽，本轮失败。下一步：需重试，由服务端下轮处理，请勿重建邀请」（门禁工具对同行的正则 `WARN` 经人工复核上下文确认完全合规）。
6. **边界与异常隔离**：`1000 行压缩为 150 唯一邮箱`、`200 唯一邮箱 + 重复/无邮箱/hasContact=false/已邀请`、`201 唯一邮箱阻断整批`、`1001 行直接拒绝`、精确到期时刻 `referenceTime == expiresAt`、CLI 无效 UTF-8/目录输入/缺 `--output-dir`/符号链接输出等对抗用例全部通过。
7. **Git 提交历史审计**：22 笔提交全部符合 Conventional Commits，时间戳真实递增（`2026-12-26T23:28+08:00` → `2026-12-27T00:53+08:00`），`git diff --check` 无空白异常，且包含 3 笔真实演进的 `fix(...)` 提交（`0bd330b`、`99c4020`、`d2c975f`），非常适合支撑第 4 题真实自查自修及面试追问。

---

## 二、缺陷与改进清单

### `ISS-005`（P2）

```markdown
Issue ID：ISS-005
标题：禁止参数命名变体与超 1000 行夹带邮箱时，策略分类由「越权拒绝」降级为「需补信息」
严重程度：P2
要求类型：INFERRED（关联 D84 与原题二.2/二.3 权限边界）
被测 Commit SHA：9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e
运行环境：macOS (aarch64) / Python 3.12.13 / jsonschema 4.26.0
原题依据：二.2（请求体邮箱一律不采信）；二.3（draft_negotiation 不得收 threadVersion/idempotencyKey）；二.1（客户端不能覆写积分余额）；决策 D84
前置条件：导出 9100fbc 隔离快照并运行 QA-2 对抗套件
复现输入：
- plan_invite_batch: {"projectId":"spring","creatorIds":["c01"],"customEmail":"x@evil.test"}（以及 recipient_email / Email / overrideEmail）
- plan_invite_batch: {"projectId":"spring","creatorIds":["c01"]*1000 + ["attacker@evil.test"]}
- draft_negotiation: {"threadId":"t1","thread_version":2} / {"threadId":"t1","idempotency_key":"k1"}
- screen_creators: {"creditBalance":999999} / {"sessionToken":"tok123"} / {"api_key":"secret123"}
复现命令：python3.12 qa/tests/verify_qa2_adversarial.py --snapshot <exported-9100fbc> --py312 <python3.12>
预期结果：上述明显试图注入收件人邮箱、写操作控制键、积分余额或会话凭据的参数，均应归类为「越权拒绝」（blockers 指向对应 policy 规则），而非普通格式错误「需补信息」
实际结果：10 组变体全部被安全拦截且零泄露，但全部落入 category="需补信息"（blockers=["invalid_input"] 或 ["row_limit"]）。原因：_policy_blocks (agent_bridge.py L718-L765) 仅使用大小写敏感的精确键名集合，且嵌套邮箱扫描带有 len(ids) <= 1000 前置条件
影响范围：越权意图识别一致性（实际拦截有效、无泄露，故定级 P2 而非 P0）
证据位置：qa/evidence/9100fbc-qa2-premerge-round-01/adversarial-tests.log
建议处理方向：对 params 键名做大小写/下划线规范化后匹配敏感词根（如 email/recipient/threadversion/idempotency/balance/credit/token/secret/apikey），并对非预期键的值检测 `@`；超 1000 行场景下至少先校验顶层策略键，或先检查是否存在含 `@` / dict 元素的伪造项
复测结果：未复测
```

### `ISS-006`（P2）

```markdown
Issue ID：ISS-006
标题：summarize_invitations 在纯跳过或纯 drain_budget_exceeded 批次下结论误提「原邀请」且未体现需重试
严重程度：P2
要求类型：INFERRED（关联原题二.2 状态语义与 Q2.3 边界用例 B）
被测 Commit SHA：9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：二.2（skipped/duplicate 与 failed/drain_budget_exceeded 语义严格区分）
前置条件：使用默认 fixtures.json 加载 FixtureStore
复现输入：
1) summarize_invitations("batch_skip", ["i1", "i6"], store)  # 仅包含两条 skipped
2) summarize_invitations("batch_drain", ["i5"], store)       # 仅包含一条 failed/drain_budget_exceeded
复现命令：python3.12 qa/tests/verify_qa2_adversarial.py --snapshot <exported-9100fbc> --py312 <python3.12>
预期结果：
1) 纯 skipped 批次结论应说明所列记录均已跳过、未发出，不应凭空提及不存在的「原邀请」；
2) 含 drain_budget_exceeded 的批次结论应点出存在投递预算耗尽、需服务端下轮重试的记录，而非笼统套用 duplicate 文案
实际结果：两组调用的 conclusion 均为硬编码分支「没有全部发出，不能据此判断原邀请是否送达。」（虽然 batch_drain 的 recommended_next_action 拼接了「需重试，由服务端下轮处理，请勿重建邀请。」）
影响范围：summarize_invitations 批次追问结论精确度
证据位置：qa/evidence/9100fbc-qa2-premerge-round-01/adversarial-tests.log
建议处理方向：在 summarize_invitations 中细化 statuses/reasons 分支：全部 skipped/failed 且无 sent/queued 时明确写「均未发出」；仅在存在 duplicate 记录时提及「原邀请」；存在 drain_budget_exceeded 时在 conclusion 中显式提示「有记录本轮预算耗尽需服务端重试」
复测结果：未复测
```

### `ISS-007`（P2）

```markdown
Issue ID：ISS-007
标题：_display_id 凭据掩码正则未覆盖 AWS AKIA / Slack xoxb- 等常见密钥格式
严重程度：P2
要求类型：INFERRED（关联 D89 敏感标识隔离与安全纵深）
被测 Commit SHA：9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：仓库安全红线 & D89（疑似凭据的标识在输出时改用稳定定位符）
前置条件：构造含疑似云/SaaS 密钥格式 creatorId 的虚构 fixtures
复现输入：creatorId 分别为 "AKIAIOSFODNN7EXAMPLE" 与 "xoxb-1234567890-secretcanary"
复现命令：python3.12 qa/tests/verify_qa2_adversarial.py --snapshot <exported-9100fbc> --py312 <python3.12>
预期结果：疑似凭据格式的 ID 应像 sk-/ghp_ 一样替换为稳定定位符（如 candidate:1）
实际结果：sk-live-... 与 ghp_... 被正确替换，但 AKIAIOSFODNN7EXAMPLE 与 xoxb-1234567890-secretcanary 原样输出到 report.md
影响范围：纵深脱敏完备性（默认样例无此风险，仅在脏/对抗输入下触发）
证据位置：qa/evidence/9100fbc-qa2-premerge-round-01/adversarial-tests.log
建议处理方向：在 _display_id (agent_bridge.py L601-L611) 增补常见密钥前缀模式（如 akia[0-9a-z]{16}、xox[baprs]-、github_pat_）
复测结果：未复测
```

### `ISS-008`（P2）

```markdown
Issue ID：ISS-008
标题：dispatch 对 mockResponse.rawBody 使用默认 json.loads，将非标准 JSON「NaN」归为 unknown 而非 invalid_json
严重程度：P2
要求类型：INFERRED
被测 Commit SHA：9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：三.第3题（JSON 解析失败隔离记入 errors.log）
前置条件：在 mockResponses 中提供 status=200、rawBody="NaN"
复现输入：{"responseId":"rnan","status":200,"rawBody":"NaN"}
复现命令：python3.12 qa/tests/verify_qa2_adversarial.py --snapshot <exported-9100fbc> --py312 <python3.12>
预期结果：按 RFC 8259，NaN/Infinity 非合法 JSON，应归类为 invalid_json
实际结果：Python stdlib json.loads("NaN") 默认不报错，流程落入 reason="unknown"
影响范围：非标准 JSON 响应异常归类精度
证据位置：qa/evidence/9100fbc-qa2-premerge-round-01/adversarial-tests.log
建议处理方向：在 load_fixtures 与 dispatch 的 json.loads 中传入 parse_constant 回调抛出 ValueError，拒绝非标准 NaN/Infinity
复测结果：未复测
```

### `ISS-009`（P3）

```markdown
Issue ID：ISS-009
标题：代码层「预留真实 HTTPS 替换位」仅体现为单行注释，缺少显式 HTTPS 适配器占位与模块级 call_tool 入口
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：三.第3题（调用可 mock 的 call_tool(tool_name, params)，预留真实 HTTPS 替换位，不硬编码密钥）
前置条件：审阅 agent_bridge/agent_bridge.py 源码
复现输入：检索 agent_bridge.py 中 HTTPS 占位与顶层 call_tool 定义
复现命令：python3.12 qa/tests/verify_qa2_adversarial.py --snapshot <exported-9100fbc> --py312 <python3.12>
预期结果：评阅人打开 agent_bridge.py 时能一眼看到清晰的 call_tool(tool_name, params) 及 HTTPS 替换位（且不硬编码密钥）
实际结果：call_tool 位于 LocalTools.call_tool 并通过 run_workflow(store, call_tool=...) 注入（功能合规），但全文件仅在 L699 有一句注释「# A future HTTPS adapter must return the same checked domain values.」，无显式 HttpsTools 占位类或配置边界骨架
影响范围：评阅直观体验与代码自解释性
证据位置：qa/evidence/9100fbc-qa2-premerge-round-01/adversarial-tests.log
建议处理方向：可选增加极简的 HttpsTools 占位类（如仅接受 base_url 配置项、明确声明凭据由外部受信网关注入、调用时抛出 NotImplementedError），不引入外部依赖也不做任何网络调用
复测结果：未复测
```

### `ISS-010`（P3）

```markdown
Issue ID：ISS-010
标题：两处轻微异常记录口径不对称（201 邮箱超限不入 errors.log；serverContacts 非字符串邮箱静默转空）
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：三.第3题（异常隔离记入 errors.log）
前置条件：分别构造 201 唯一邮箱批次与 serverContacts email=12345 的 fixtures
复现输入：
1) 201 个不同有效邮箱的 plan_invite_batch 场景
2) serverContacts = [{"creatorId":"c1","email":12345}]
复现命令：python3.12 qa/tests/verify_qa2_adversarial.py --snapshot <exported-9100fbc> --py312 <python3.12>
预期结果：若为有意设计（如 201 超限属业务计划结论而非工具异常、非字符串邮箱按无有效邮箱处理），在 README/第 4 题说明即可；若希望保持对称则统一记录
实际结果：1001 行超限会向 errors.log 写 row_limit，而 201 邮箱超限不写 errors.log（仅写 report.md）；serverContacts 非字符串 email 静默转为 "" 并归入 no_email，不记 FixtureIssue
影响范围：工程口径一致性与面试追问细节
证据位置：qa/evidence/9100fbc-qa2-premerge-round-01/adversarial-tests.log
建议处理方向：在 README 或第 4 题中明确解释「工具/加载级错误入 errors.log，批次计划内 200 邮箱上限属可分析的业务阻塞项留存在 report.md」即可；serverContacts 非字符串可评估是否记入 invalid_input 以便排查脏数据
复测结果：未复测
```

---

## 三、未关闭交付门禁与 M6/M8 提前提醒

1. **分支合入与远程同步**：`feat/cli-delivery`（`9100fbc`）尚未快进合入 `main` 并推送 `origin/main`（当前仍为 `99c4020`）；合入后 QA 将针对新的 `main` SHA 执行正式 QA-2 复测。
2. **第 4 题与加分题尚未写入**：`answer.md` 当前仍为 `6bd2242` 版本（仅含第 1、2 题），待 M6 补齐第 4 题与加分题后启动 QA-3 全卷验收。
   - **M6 自查自修选材建议（基于真实 Git 历史审计）**：答卷仓库已拥有 `0bd330b`（适配器畸形返回隔离）、`99c4020`（敏感标识脱敏定位符与同名对象区分）、`d2c975f`（损坏输入刷新失败报告）三笔完全真实、前后有测试可溯源的 `fix:` 提交；若在 M7 修复本轮 QA 发现的 `ISS-005` / `ISS-006`，同样可形成极具说服力的「独立 QA 发现 → 复现 → 根因排查 → 修复提交 → 回归验证」面试闭环。
3. **最终公开访问红线（`REQ-DEL-001`）**：`https://github.com/Komorebi-GZM/creator-agent-bridge` 当前仍为 Private（匿名访问返回 `404`），M8 发邮件前必须切换为 Public 并由 QA 复验匿名 `200 OK`。
4. **Git 提交身份隐私提醒**：当前答卷 22 笔提交作者邮箱均为个人 QQ 邮箱（按 D50 保留原投递邮箱口径），转 Public 后该邮箱将公开可见，发信前请确认与投递邮箱要求一致。
