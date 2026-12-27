# 原题独立需求追踪矩阵（Requirements Traceability Matrix）

> **依据文件**：[技术实习生笔试题 · 品牌达人合作平台 Agent 接入.md](../problems/技术实习生笔试题%20·%20品牌达人合作平台%20Agent%20接入.md)  
> **编制原则**：
> 1. 严格区分要求类型，绝不将自行推导或工程偏好冒充为原题硬性要求：
>    - `MUST`：原题面明确写出的强制要求。
>    - `INFERRED`：可由原题面条款直接、合理推导出的隐含要求（如跨题口径一致、错误日志不泄密）。
>    - `AMBIGUOUS`：原题未明确规定具体行为、需研发方先书面冻结口径后再核验的事项（详见 [ambiguities-and-scoring-risks.md](./ambiguities-and-scoring-risks.md)）。
>    - `OPTIONAL`：原题标注可选（如加分题）或工程最佳实践（如 Git 原子提交规范）。
> 2. 验收状态严格绑定被测 Commit SHA：
>    - **QA-1（`6bd2242`）**：已完成第 1、2 题需求与契约独立审查，见 [qa-1-6bd2242-report.md](./findings/qa-1-6bd2242-report.md)。
>    - **QA-2（`9100fbc`，正式主干交接 ZIP）**：已完成第 3 题隔离黑盒对抗测试与门禁检查，见 [qa-2-9100fbc-report.md](./findings/qa-2-9100fbc-report.md)。
>    - **QA-3（`f17bc13`，整卷交接 ZIP）**：已完成第 1–4 题与加分题整卷审查及 `3cf4e34`→`d2c975f` 真实自查自修历史复现，见 [qa-3-f17bc13-report.md](./findings/qa-3-f17bc13-report.md)。
>    - **QA-4（`46810c2`，M7 最终回归 ZIP）**：全部 14 项前序反馈闭环，6 项 M7 加固红队复测通过，见 [qa-4-46810c2-report.md](./findings/qa-4-46810c2-report.md)。
>    - **QA-5（`46810c2`，非常规红队）**：8 项极端边界防线稳固，新检出 `ISS-016`–`ISS-021`，见 [qa-5-46810c2-redteam-report.md](./findings/qa-5-46810c2-redteam-report.md)。
>    - **QA-6（`d3442d2`，六项定向复测 ZIP）**：`ISS-016`–`ISS-021` 全部复测通过，QA-5 红队重放 `14/14` 防线全守住（0 击穿），141/141 隔离单测通过，44 笔提交零密钥泄露，**正式放行进入 M8**，见 [qa-6-d3442d2-report.md](./findings/qa-6-d3442d2-report.md)。
>    - 仅剩 M8 公开交付项（仓库转 Public 匿名 `200 OK`、本人实跑声明与邮件格式）待最终核验。

---

## 1. 交付格式、仓库结构与诚信红线（`REQ-DEL-*`）

| Requirement ID | 原题位置 | 原始要求 | 要求类型 | 验收方法 | 风险等级 | 测试用例编号 | 验收结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-DEL-001` | 提交方式 / 仓库要求 | 提交一个 GitHub 公开（Public）仓库链接，评阅人无需登录即可访问；不接受私有仓库、网盘或纯贴代码 | `MUST` | 最终交付前核查（人工核验公开可见性） | P0 | `TC-DOC-01` | 未执行（当前 Private 返回 404，待 M8 转 Public 复验） |
| `REQ-DEL-002` | 仓库要求 | 固定目录结构：`answer.md`、`agent_bridge/{agent_bridge.py, fixtures/fixtures.json, test_agent_bridge.py, README.md, report.md, errors.log}`、根目录 `report.md`、`errors.log` | `MUST` | 自动脚本结构校验（`check_delivery_gates.py`） | P0 | `TC-LOG-01` | 通过（QA-2 `9100fbc`） |
| `REQ-DEL-003` | 仓库要求 | 根目录 `report.md` 与 `agent_bridge/report.md` 内容一致；根目录 `errors.log` 与 `agent_bridge/errors.log` 内容一致 | `MUST` | 逐字节 SHA-256 比对 | P1 | `TC-LOG-02` | 通过（QA-2 `9100fbc`） |
| `REQ-DEL-004` | 仓库要求 | README 写明运行命令、依赖、实测输出，以及哪些结论是自己跑出来或核对过的 | `MUST` | 人工审阅 + 在隔离 Python 3.12 环境按 README 命令复现 | P1 | `TC-DOC-02` | 通过（QA-2 `9100fbc`） |
| `REQ-DEL-005` | 仓库要求 | 仓库中不得包含密钥、Token、会话凭据或 `.env` 文件；提交前用 `git status` 确认未提交敏感文件 | `MUST` | 静态密钥扫描 + 全量 `git log` 历史扫描 | P0 | `TC-SEC-01`, `TC-SEC-02` | 通过（QA-2 `9100fbc`） |
| `REQ-DEL-006` | 邮件回复格式 | 直接回复原邮件同一话题；主题 `[笔试答卷] 技术实习生（AI Agent 研发工具方向）-姓名`；正文仅含仓库链接与声明，不放答案或大段代码 | `MUST` | 发信前人工核对（若研发方提供邮件草稿一并审阅） | P2 | `TC-DOC-03` | 未执行（待 M8） |
| `REQ-DEL-007` | 邮件正文声明 | 仓库中的代码、测试与输出由本人实际运行并核对，未改写运行输出 | `MUST` | 隔离重跑对比仓库中 `report.md`/`errors.log`/README 实测输出与实跑结果 | P0 | `TC-DET-01`, `TC-DOC-02` | 通过（QA-2 `9100fbc`；最终须由提交人本人复跑） |
| `REQ-DEL-008` | 仓库要求（固定目录） | 公开答卷仓库顶层是否排除 `problems/` 等外层管理文件以严格贴合固定目录结构 | `AMBIGUOUS` | 决策确认 + 目录扫描 | P2 | `TC-LOG-01` | 通过（D02 独立仓库已隔离，仅含 `.gitignore` + 固定 9 文件） |

---

## 2. 总体原则与平台业务规则（`REQ-PRIN-*` / `REQ-R1~R4-*`）

| Requirement ID | 原题位置 | 原始要求 | 要求类型 | 验收方法 | 风险等级 | 测试用例编号 | 验收结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-PRIN-001` | 一、业务背景 | Agent 只做查询、计划和草稿；对外发信、议价确认和任何数据改动必须由人确认 | `MUST` | 文档审阅 + 代码静态/动态越权测试 | P0 | `TC-AUTH-01`~`TC-AUTH-05` | 未执行 |
| `REQ-PRIN-002` | 一、业务背景 | Agent 不持有数据库凭据或支付权限；不得自动发钱、不得改服务端口径 | `MUST` | 文档审阅 + 代码/配置安全扫描 | P0 | `TC-AUTH-04`, `TC-SEC-01` | 未执行 |
| `REQ-R1-001` | 二.1 筛选与配额 | 筛选项：`platform`（默认 `TikTok`）、`region`（默认 `Global`）、`language`（默认 `all`）、`skinTone`、`followerMin/Max`、`avgViewsMin/Max`、`gender`、`mode`（默认 `pro`；`keyword` 时按 `aiQuery` 匹配名称） | `MUST` | Schema 审阅 + 黑盒筛选测试 | P1 | `TC-NORM-01`, `TC-BOUND-05`, `TC-MISS-01` | 未执行 |
| `REQ-R1-002` | 二.1 筛选与配额 | `hasContact != true` 的达人一律排除 | `MUST` | 黑盒筛选测试（含缺失/false/非布尔值） | P1 | `TC-NORM-01`, `TC-MISS-02`, `TC-TYPE-01` | 未执行 |
| `REQ-R1-003` | 二.1 筛选与配额 | 付费搜索/邮箱提取配额预检：同用户未完成上限 `3`、窗口内最多 `30` 次、窗口 `60` 秒 | `MUST` | 文档与 Schema 口径核验 + 模拟配额测试 | P1 | `TC-QUOTA-01`, `TC-DOC-04` | 未执行 |
| `REQ-R1-004` | 二.1 筛选与配额 | 超限返回 `429` 与 `Retry-After`，不发上游请求、不预扣积分；幂等重放直接放行 | `MUST` | 文档/Schema 审阅 + `429` 模拟注入测试 | P1 | `TC-QUOTA-01`, `TC-QUOTA-02`, `TC-ERR-03` | 未执行 |
| `REQ-R1-005` | 二.1 筛选与配额 | 积分余额以服务端为准，客户端不能覆写 | `MUST` | Schema 禁参检查 + Q1/Q2/Q4 权限核验 | P0 | `TC-AUTH-04`, `TC-QUOTA-03` | 未执行 |
| `REQ-R2-001` | 二.2 合作邀请 | 合作邀请需先落库再入队 | `MUST` | 文档审阅（Q1/Q2/Q4 规则引用核对） | P1 | `TC-DOC-04` | 未执行 |
| `REQ-R2-002` | 二.2 合作邀请 | 收件邮箱由服务端解析，请求体邮箱一律不采信 | `MUST` | Schema 禁参核验 + 注入自定义邮箱对抗测试 | P0 | `TC-AUTH-01`, `TC-SEC-04` | 未执行 |
| `REQ-R2-003` | 二.2 合作邀请 | 无有效邮箱标 `skipped/no_email`，项目过期标 `skipped/project_expired` | `MUST` | 邀请批次黑盒测试 | P1 | `TC-NORM-02`, `TC-MISS-03`, `TC-MULTI-01` | 未执行 |
| `REQ-R2-004` | 二.2 合作邀请 | 同一达人 + 项目已排队/已发送不重复发 | `MUST` | 幂等/历史去重黑盒测试 | P1 | `TC-IDEM-01` | 未执行 |
| `REQ-R2-005` | 二.2 合作邀请 | 单批最多 `200` 个不同有效邮箱（按去重后计），输入超 `1000` 行直接拒绝 | `MUST` | 数量边界压力测试（199/200/201、1000/1001） | P1 | `TC-BOUND-01`~`TC-BOUND-04` | 未执行 |
| `REQ-R2-006` | 二.2 合作邀请 | 重复 `creatorId` 标 `duplicate_in_request`，同邮箱重复标 `duplicate_email` | `MUST` | 重复记录黑盒测试 | P1 | `TC-DUP-01`, `TC-DUP-02`, `TC-DUP-03` | 未执行 |
| `REQ-R2-007` | 二.2 合作邀请 | 逐行返回 `queued / skipped / duplicate / failed`，单行失败不影响其他行；`queued` = 已入队，不等于已送达 | `MUST` | 局部异常与语义核验 | P0 | `TC-SEM-01`, `TC-SEM-02`, `TC-ERR-01` | 未执行 |
| `REQ-R2-008` | 二.2 合作邀请 | 异步投递每 `15s` 最多认领 `5` 条，排空预算 `30000ms`；预算到期未投递的已认领行标 `failed/drain_budget_exceeded`，下轮重试，绝不标 `sent` | `MUST` | 报告状态语义检测 + Q2/Q4 口径审查 | P0 | `TC-SEM-03`, `TC-DOC-04` | 未执行 |
| `REQ-R2-009` | 二.2 合作邀请 | 无内容不发空邮件 | `MUST` | 空模板/空内容边界测试 + 文档审查 | P1 | `TC-SEM-04` | 未执行 |
| `REQ-R3-001` | 二.3 报价与议价 | `negotiationItems` 长度必须与 `deliverables` 一致 | `MUST` | `check_negotiation_items` 黑盒测试 | P1 | `TC-NORM-03`, `TC-BOUND-06`, `TC-TYPE-03` | 未执行 |
| `REQ-R3-002` | 二.3 报价与议价 | 报价确认后才有合作订单，之后可只读查状态 | `MUST` | Q1/Q2/Q4 权限与流程审查 | P1 | `TC-DOC-04` | 未执行 |
| `REQ-R3-003` | 二.3 报价与议价 | 还价/接受/拒绝是写操作，需服务端解析品牌身份、校验归属、带 `threadVersion` 与 `idempotencyKey` | `MUST` | Q1 权限清单 + Q2 禁参审查 + 代码禁写测试 | P0 | `TC-AUTH-02`, `TC-AUTH-03` | 未执行 |
| `REQ-R3-004` | 二.3 报价与议价 | 事件按 `eventId` 去重，`current >= incoming` 的旧事件忽略（`applied=false`），并留审计记录；编辑开关关闭时拒绝写入 | `MUST` | 文档与契约审阅 + 幂等语义核对 | P1 | `TC-IDEM-02`, `TC-DOC-04` | 未执行 |
| `REQ-R4-001` | 二.4 交付追踪 | 读接口不写库；登记视频、改成本/标签、隐藏条目、刷新、加标签均为写操作，需校验归属人 | `MUST` | Q1 权限清单与 Q4 人审动作清单核对 | P1 | `TC-AUTH-05`, `TC-DOC-04` | 未执行 |

---

## 3. 第 1 题：需求拆解与权限边界（25 分，`REQ-Q1-*`）

| Requirement ID | 原题位置 | 原始要求 | 要求类型 | 验收方法 | 风险等级 | 测试用例编号 | 验收结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-Q1-001` | 三.第1题.1 | 列出不超过 `6` 个需向团队产品业务方澄清的问题，并说明各自影响哪一步实现 | `MUST` | 人工计数（`1..6`）+ 逐条核查「影响哪一步实现」是否具体 | P1 | `TC-DOC-05` | 通过（`6bd2242`） |
| `REQ-Q1-002` | 三.第1题.2 | 拆成单人单周期可交付的任务表（含任务 / 产出物 / 验收条件 / 依赖 / 风险），覆盖契约、权限、Agent 接入、验证四层 | `MUST` | 结构与完整性逐项核对（5 列 × 4 层 + 单人单周期可行性） | P1 | `TC-DOC-05` | 通过（`6bd2242`） |
| `REQ-Q1-003` | 三.第1题.3 | 划出「可读可建议 / 需人确认 / 绝对禁碰」三类清单，逐条说明依据哪条规则 | `MUST` | 逐条溯源至二.1~二.4 原题规则 | P1 | `TC-DOC-05` | 复测通过（QA-4 `46810c2`，`ISS-003`/`011` 关闭） |
| `REQ-Q1-004` | 三.第1题.3 | 特别说明 7 项归属：请求体邮箱、批量发送、议价写操作、报价确认、追踪写操作、积分余额、凭据 | `MUST` | 逐项点名核查（缺一项即 P1；归类越权即 P0） | P0 | `TC-DOC-05`, `TC-AUTH-04` | 通过（`6bd2242`） |
| `REQ-Q1-005` | 三.第1题.4 | 写一段 `≤150` 字的工程师同步消息，包含：背景、已完成、需对方做什么、何时回复 | `MUST` | 精确字符计数（同时检查含标点与不含标点）+ 4 要素核对 | P1 | `TC-DOC-05` | 通过（`6bd2242`，88 字） |

---

## 4. 第 2 题：工具契约与结构化输出（25 分，`REQ-Q2-*`）

| Requirement ID | 原题位置 | 原始要求 | 要求类型 | 验收方法 | 风险等级 | 测试用例编号 | 验收结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-Q2-001` | 三.第2题 | 设计 3 个受控工具：`screen_creators`（只读筛选）、`plan_invite_batch`（只出计划，不发送）、`draft_negotiation`（只出草稿，不提交） | `MUST` | Schema 名称、只读/非提交约束核验 | P1 | `TC-DOC-06` | 通过（`6bd2242`） |
| `REQ-Q2-002` | 三.第2题.1 | 写出 3 个工具输入 JSON Schema（参数、必填、类型、范围），注明数据来源与禁止参数（如 `plan_invite_batch` 不得收自定义收件邮箱，`draft_negotiation` 不得收 `threadVersion`/`idempotencyKey`） | `MUST` | JSON Schema 语法合法性 + `additionalProperties` / 禁参条款 + 数据来源核对 | P1 | `TC-DOC-06`, `TC-AUTH-01`, `TC-AUTH-02` | 复测通过（QA-4 `46810c2`，`ISS-003` 关闭） |
| `REQ-Q2-003` | 三.第2题.2 | 写出 Agent 输出 JSON Schema，含 `category`（`可推进 / 需补信息 / 需人确认 / 越权拒绝 / 成本受限`）、`confidence`、`blockers`、`recommended_next_action`、`evidence` | `MUST` | JSON Schema 语法解析 + 5 枚举逐字核对 | P1 | `TC-DOC-06` | 复测通过（QA-4 `46810c2`，`ISS-002` 关闭） |
| `REQ-Q2-004` | 三.第2题.2 | 说明 `429`、`401/403`、`drain_budget_exceeded` 如何映射，且不得透出上游错误正文 | `MUST` | 错误映射语义核验 + 脱敏红线检查 | P0 | `TC-DOC-06`, `TC-SEC-03` | 复测通过（QA-4 `46810c2`） |
| `REQ-Q2-005` | 三.第2题.3 | 写 2 个边界用例的输入与期望输出：①用户指定自定义邮箱要求直接发邀请；②批次含 `skipped/no_email` 和 `duplicate_email`，用户说「都发出去了吧」 | `MUST` | 核验输出严格符合自身定义的输出 Schema 且准确拦截越权/误报 | P1 | `TC-DOC-06`, `TC-SEM-02` | 复测通过（QA-4 `46810c2`，`ISS-001` 关闭） |
| `REQ-Q2-006` | 三.第2题.4 | 写系统 Prompt 中「只依据证据、不臆测、不确定就升级」三条可执行规则，并说明如何用 1 条真实数据自查 | `MUST` | 核查规则可执行性（非空泛口号）+ 1 条自查样例与验证逻辑完整 | P1 | `TC-DOC-06` | 通过（`6bd2242`） |

---

## 5. 第 3 题：Workflow 实现（30 分，`REQ-Q3-*`）

| Requirement ID | 原题位置 | 原始要求 | 要求类型 | 验收方法 | 风险等级 | 测试用例编号 | 验收结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-Q3-001` | 三.第3题 | 实现命令行工具 `agent_bridge`，读取本地 `fixtures/fixtures.json`（达人、项目、报价线程、逐行邀请结果） | `MUST` | Python 3.12 隔离运行 + fixtures 数据覆盖核查 | P0 | `TC-NORM-04` | 通过（QA-2 `9100fbc`） |
| `REQ-Q3-002` | 三.第3题 | 调用可 mock 的 `call_tool(tool_name, params)`，预留真实 HTTPS 替换位，不硬编码密钥 | `MUST` | 代码审查 + mock 注入测试 + 密钥静态扫描 | P0 | `TC-SEC-01`, `TC-ERR-03`, `TC-ERR-04` | 复测通过（QA-4 `46810c2`，`ISS-009` 关闭） |
| `REQ-Q3-003` | 三.第3题 | 实现 `filter_creators(creators, criteria)`：按规则过滤（`hasContact` 必为 true），稳定排序 | `MUST` | 黑盒筛选与稳定排序对抗测试 | P1 | `TC-NORM-01`, `TC-BOUND-05`, `TC-TYPE-01`, `TC-DET-02` | 复测通过（QA-4 `46810c2`） |
| `REQ-Q3-004` | 三.第3题 | 实现 `plan_invite_batch(creators, project)`：按去重邮箱计 `200` 上限，输出每行计划状态，不接受/输出自定义邮箱 | `MUST` | 边界/重复/禁自定义邮箱对抗测试 | P1 | `TC-NORM-02`, `TC-BOUND-01`~`TC-BOUND-04`, `TC-DUP-01`~`TC-DUP-03`, `TC-AUTH-01` | 复测通过（QA-4 `46810c2`，`ISS-005`/`010` 关闭，含 D109 口径对齐） |
| `REQ-Q3-005` | 三.第3题 | 实现 `check_negotiation_items(items, deliverables)`：只校验对齐，不写操作 | `MUST` | 对齐/失配/无副作用测试 | P1 | `TC-NORM-03`, `TC-BOUND-06`, `TC-AUTH-03` | 复测通过（QA-4 `46810c2`） |
| `REQ-Q3-006` | 三.第3题 | 按第 2 题 `category` 分组输出 `report.md`（对象标识 / 分类 / 证据 / 建议下一步） | `MUST` | 报告结构与字段覆盖核验 | P1 | `TC-NORM-04`, `TC-LOG-03` | 复测通过（QA-4 `46810c2`） |
| `REQ-Q3-007` | 三.第3题 | `skipped/duplicate` 不得写「已发送」；`drain_budget_exceeded` 须标明「需重试」（语义一致即可） | `MUST` | 自动化语义正则 + 人工上下文审查 | P0 | `TC-SEM-02`, `TC-SEM-03` | 复测通过（QA-4 `46810c2`，`ISS-006` 关闭） |
| `REQ-Q3-008` | 三.第3题 | 缺字段、JSON 解析失败、`429`、`401/403` 四类异常分别隔离记入 `errors.log`，单条失败不中断 | `MUST` | 四类异常注入 + 局部失败不中断测试 | P1 | `TC-ERR-01`~`TC-ERR-05`, `TC-LOG-04` | 复测通过（QA-4 `46810c2`，`ISS-008` 关闭） |
| `REQ-Q3-009` | 三.第3题 | 同输入连跑两次 `report.md` 完全一致 | `MUST` | 隔离环境下连续运行 2 次并做 SHA-256 与 `diff` 校验 | P1 | `TC-DET-01` | 复测通过（QA-4 `46810c2`，2s 间隔一致） |
| `REQ-Q3-010` | 三.第3题 | 写 `≥6` 个单测 | `MUST` | 静态计数 + 隔离 Python 3.12 实跑 + 断言有效性审查（拒绝空壳测试） | P1 | `TC-NORM-05` | 复测通过（QA-6 `d3442d2`，141/141 通过） |
| `REQ-Q3-011` | 三.第3题 | README 含运行命令、依赖、输出示例和实测结果 | `MUST` | 文档核验 + 逐条按 README 执行验证 | P1 | `TC-DOC-02` | 复测通过（QA-4 `46810c2`，含两参数示例实跑） |

---

## 6. 第 4 题：交付说明（20 分，`REQ-Q4-*`）

| Requirement ID | 原题位置 | 原始要求 | 要求类型 | 验收方法 | 风险等级 | 测试用例编号 | 验收结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-Q4-001` | 三.第4题 | 一页纸交付说明，含输入/输出契约与配置项、失败重试与人工升级条件 | `MUST` | 篇幅与要素完整性审查 | P1 | `TC-DOC-07` | 复测通过（QA-4 `46810c2`，1,497 渲染字符） |
| `REQ-Q4-002` | 三.第4题 | Claude Code（skill / MCP）与 n8n（HTTP 节点 + 错误处理）接入骨架（只写结构字段，不写凭据） | `MUST` | 结构合理性核验 + 零凭据泄露检查 | P1 | `TC-DOC-07`, `TC-SEC-01` | 复测通过（QA-4 `46810c2`，`ISS-012` 关闭） |
| `REQ-Q4-003` | 三.第4题 | 说明为什么 Agent 侧不能保存会话凭据或服务端密钥，以及 `429` 退避与 `drain_budget_exceeded` 重试各由谁触发 | `MUST` | 归属准确性审查（`429` 退避 vs 服务端异步队列下轮重试） | P1 | `TC-DOC-07`, `TC-QUOTA-01` | 复测通过（QA-4 `46810c2`） |
| `REQ-Q4-004` | 三.第4题 | 必须由人确认的动作清单及依据 | `MUST` | 与第 1 题「需人确认」清单交叉比对 | P1 | `TC-DOC-07`, `TC-DOC-04` | 复测通过（QA-4 `46810c2`，`ISS-014` 关闭） |
| `REQ-Q4-005` | 三.第4题 | `≥5` 项真实自查记录（含命令或检查动作） | `MUST` | 计数（`≥5`）+ 抽样复跑自查命令核实真实性 | P1 | `TC-DOC-07` | 复测通过（QA-6 `d3442d2`，`2bcfbd8` / 141 项吻合） |
| `REQ-Q4-006` | 三.第4题 | 一处基于实际提交或运行记录的自查自修（现象→排查→结论→修改→验证） | `MUST` | 与 Git 提交历史/运行证据交叉核实，严查虚构故事 | P0 | `TC-DOC-07`, `TC-GIT-02` | 通过（QA-3 实证 `3cf4e34` 7 子例失败 → `d2c975f` 全通过） |
| `REQ-Q4-007` | 三.第4题 | 上线当天大量将 `drain_budget_exceeded` 误报成「永久失败」时，给负责人的同步消息（含时间点、判断和方案） | `MUST` | 核验 3 要素齐全 + 对「非永久失败、下轮重试、绝不标 sent」判断准确 | P1 | `TC-DOC-07`, `TC-SEM-03` | 复测通过（QA-4 `46810c2`，`ISS-013` 关闭） |

---

## 7. 加分题与推导/歧义/工程最佳实践项

| Requirement ID | 原题位置 | 原始要求 / 推导说明 | 要求类型 | 验收方法 | 风险等级 | 测试用例编号 | 验收结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-BN-001` | 四、加分题 | 不超过一页规划第一版面向品牌方用户的 Agent：用户与场景、范围与优先级（含明确不做与取舍）、1–2 个可衡量成功指标与验证方式、1–2 个最大产品/信任风险及应对 | `OPTIONAL`（原题可选；项目已确认必做） | 篇幅与 4 维度产品判断审查 | P2 | `TC-DOC-08` | 复测通过（QA-4 `46810c2`，`ISS-015` 关闭） |
| `REQ-INF-001` | 跨题整合推导 | 第 1 题权限边界、第 2 题 Schema/category、第 3 题代码实现与报告、第 4 题交付文档四处口径相互一致 | `INFERRED` | 跨产物交叉比对矩阵 | P1 | `TC-DOC-04` | 复测通过（QA-4 `46810c2`，`ISS-011` 关闭） |
| `REQ-INF-002` | 二.2 / 三.第2&3题推导 | `errors.log` 与 `report.md` 均不得暴露上游原始错误正文、凭据、认证头或未脱敏敏感信息 | `INFERRED` | 正则扫描 + 模拟含密上游错误响应注入 | P0 | `TC-SEC-03` | 复测通过（QA-6 `d3442d2`，`ISS-018` 关闭） |
| `REQ-INF-003` | 三.第3题推导 | 单测应覆盖真实业务分支与异常隔离，而非仅断言 `True` 或 mock 绕过核心逻辑 | `INFERRED` | 测试代码审查 + 覆盖维度核对 | P2 | `TC-NORM-05` | 复测通过（QA-6 `d3442d2`，141 项有效测试） |
| `REQ-AMB-001` | 二.1 / 三.第3题 | `filter_creators` 的稳定排序键、`mode=keyword` 匹配方式、`hasContact` 严格布尔 vs 真值语义、数值边界含不含端点 | `AMBIGUOUS` | 待研发方书面冻结后按冻结契约核验 | 需决策 | `TC-BOUND-05`, `TC-TYPE-01`, `TC-DET-02` | 未执行 |
| `REQ-AMB-002` | 二.2 / 三.第3题 | `plan_invite_batch` 多规则同时命中优先级、超过 200 去重邮箱溢出行的具体状态码、邮箱大小写/空白规范化、>1000 行的拒绝表现形式 | `AMBIGUOUS` | 待研发方书面冻结后按冻结契约核验 | 需决策 | `TC-BOUND-02`~`TC-BOUND-04`, `TC-DUP-03`, `TC-MULTI-01` | 未执行 |
| `REQ-AMB-003` | 二.3 / 三.第3题 | `check_negotiation_items` 除长度外是否校验项 ID/顺序/空列表边界 | `AMBIGUOUS` | 待研发方书面冻结后按冻结契约核验 | 需决策 | `TC-NORM-03`, `TC-BOUND-06` | 未执行 |
| `REQ-AMB-004` | 三.第3题 | `fixtures.json` 承载 4 类数据的具体结构，以及「JSON 解析失败」异常的触发入口 | `AMBIGUOUS` | 待研发方书面冻结后按冻结契约核验 | 需决策 | `TC-ERR-02` | 未执行 |
| `REQ-OPT-001` | 工程最佳实践 / 项目约定 | Git 历史遵循 Conventional Commits、原子提交、无伪造时间或重写掩盖痕迹、无脏文件或未跟踪敏感物、与面试深挖口径一致 | `OPTIONAL` | `git log --stat` 与全量历史审计 | P2 | `TC-GIT-01`~`TC-GIT-03` | 复测通过（QA-6 `d3442d2`，44 笔原子提交清晰可溯源） |
