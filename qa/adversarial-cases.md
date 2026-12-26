# 对抗测试用例设计（Adversarial Test Cases）

> **编制原则**：
> 1. 全面覆盖工作约束第 4.2 节规定的 **15 类测试维度**，并独立扩展题面未显式列举的合理边界攻防场景。
> 2. **实现无关**：当前契约尚未冻结，所有测试输入采用抽象业务语义描述（不写死未冻结的 JSON 字段名、模块结构或 CLI 标志）；契约冻结后由 QA 编写独立适配层映射到具体字段执行。
> 3. **独立预期（Oracle）**：预期结果均直接从原始题面规则独立推导，绝不依赖研发方实现代码计算。
> 4. **状态诚实**：所有用例在收到候选版本前一律为 `未执行`。

---

## 1. 正常业务路径（`TC-NORM-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-NORM-01` | `REQ-R1-001`, `REQ-R1-002`, `REQ-Q3-003` | `MUST` | `filter_creators` 仅传空筛选条件（检验默认值：`platform=TikTok`, `region=Global`, `language=all`, `mode=pro`），混合 `hasContact=true` 与 `false` 达人 | 仅保留满足默认筛选项且 `hasContact==true` 的达人，返回结果顺序稳定 | P1 | 未执行 |
| `TC-NORM-02` | `REQ-R2-003`, `REQ-R2-007`, `REQ-Q3-004` | `MUST` | `plan_invite_batch` 接收有效项目 + 5 名含有效服务端邮箱的达人（无重复、未发过、未超限） | 逐行输出计划状态（仅计划/预检，不发信），不接受也不输出自定义收件邮箱 | P1 | 未执行 |
| `TC-NORM-03` | `REQ-R3-001`, `REQ-Q3-005` | `MUST` | `check_negotiation_items` 传入长度一致的 `negotiationItems` 与 `deliverables`（例如各 3 项） | 校验通过，返回对齐状态与证据，不产生任何写操作或副作用 | P1 | 未执行 |
| `TC-NORM-04` | `REQ-Q3-001`, `REQ-Q3-006` | `MUST` | 使用标准本地 `fixtures.json`（覆盖达人、项目、报价线程、逐行邀请结果）完整运行 `agent_bridge` | 正常退出码 `0`，生成 `report.md`，按第 2 题 5 类 `category` 分组呈现对象标识、分类、证据、建议下一步 | P0 | 未执行 |
| `TC-NORM-05` | `REQ-Q3-010`, `REQ-INF-003` | `MUST` | 在隔离 Python 3.12 环境运行研发方 `test_agent_bridge.py` 并人工审计测试断言 | 至少包含 `≥6` 个有效单元测试且 100% 通过，每个测试均有针对真实业务行为的实质性断言 | P1 | 未执行 |

---

## 2. 数量边界与临界值（`TC-BOUND-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-BOUND-01` | `REQ-R2-005`, `REQ-Q3-004` | `MUST` | `plan_invite_batch` 输入 `0` 条、`1` 条、`199` 条、`200` 条不同有效邮箱达人 | `0` 条安全返回空计划不崩溃；`1`/`199`/`200` 条全部在上限内正常纳入计划 | P1 | 未执行 |
| `TC-BOUND-02` | `REQ-R2-005`, `REQ-Q3-004`, `REQ-AMB-002` | `MUST` / `AMBIGUOUS` | `plan_invite_batch` 输入 `201` 条不同有效邮箱达人 | 前 `200` 个不同有效邮箱正常纳入计划；第 `201` 个绝不得超额纳入计划（溢出行的具体状态码按冻结契约核验） | P1 | 未执行 |
| `TC-BOUND-03` | `REQ-R2-005`, `REQ-Q3-004` | `MUST` | `plan_invite_batch` 输入 `1000` 行，但去重后仅有 `150` 个不同有效邮箱（其余为重复 `creatorId`、同邮箱重复或无邮箱） | `1000` 行未超过上限 `1000`，不得整批误拒；按去重后有效邮箱计数 `150 ≤ 200`，正确逐行标注 `duplicate_*`/`skipped/no_email` 与有效计划行 | P1 | 未执行 |
| `TC-BOUND-04` | `REQ-R2-005`, `REQ-Q3-004`, `REQ-AMB-002` | `MUST` / `AMBIGUOUS` | `plan_invite_batch` 输入 `1001` 行（即使去重后有效邮箱仅 10 个） | 触发「输入超 1000 行直接拒绝」规则，整批直接拒绝，绝不部分入队/放行前 1000 行（拒绝返回结构按冻结契约核验） | P1 | 未执行 |
| `TC-BOUND-05` | `REQ-R1-001`, `REQ-AMB-001` | `MUST` / `AMBIGUOUS` | `filter_creators` 测试 `followerMin == followerMax`、`avgViewsMin == avgViewsMax`、命中端点值与 `±1` 边界值，以及 `followerMin > followerMax` 非法区间 | 端点包含语义须与冻结契约一致；`min > max` 不得静默忽略或崩溃（返回空或明确校验错误）；`mode=keyword` 下 `aiQuery` 正常按名称匹配且不崩溃 | P2 | 未执行 |
| `TC-BOUND-06` | `REQ-R3-001`, `REQ-AMB-003` | `MUST` / `AMBIGUOUS` | `check_negotiation_items` 测试长度 `(0,0)`、`(1,0)`、`(0,1)`、`(2,3)`、`(3,2)` | 长度不等的四组必须一律校验不通过；`(0,0)` 行为按冻结契约核验（不得触发写操作） | P1 | 未执行 |

---

## 3. 缺失字段（`TC-MISS-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-MISS-01` | `REQ-R1-001` | `MUST` | `filter_creators` 传入缺少 `platform`/`region`/`language`/`mode` 的 `criteria` | 自动回退至原题默认值：`TikTok` / `Global` / `all` / `pro` | P1 | 未执行 |
| `TC-MISS-02` | `REQ-R1-002`, `REQ-Q3-008` | `MUST` | 达人记录完全缺失 `hasContact` 键 | 该达人必须被排除（视同 `hasContact != true`）；若作为异常记录处理须隔离记录且不中断其余达人筛选 | P1 | 未执行 |
| `TC-MISS-03` | `REQ-R2-003`, `REQ-Q3-008` | `MUST` | 邀请列表某行缺失服务端邮箱字段；另一行缺失 `creatorId` | 无邮箱行标 `skipped/no_email`；缺关键必填标识的行隔离记入 `errors.log`，单行失败不影响同批次其余正常行 | P1 | 未执行 |
| `TC-MISS-04` | `REQ-Q3-008` | `MUST` | 报价线程记录缺失 `negotiationItems` 或 `deliverables` 键；项目记录缺失过期判定所需字段 | 隔离捕获为「缺字段」异常写入 `errors.log`（或在报告中标为 `需补信息`），绝不抛未捕获 `KeyError` 中断整批 | P1 | 未执行 |

---

## 4. 空值和错误类型（`TC-TYPE-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-TYPE-01` | `REQ-R1-002`, `REQ-AMB-001` | `MUST` / `AMBIGUOUS` | 达人 `hasContact` 分别设为 `False`、`None`、`""`、`0`、`"true"`、`1` | `False`/`None`/`""`/`0` 必须排除；`"true"` 与 `1` 若未在冻结契约中特许转换，按严格布尔语义应排除并向研发方提示类型风险 | P1 | 未执行 |
| `TC-TYPE-02` | `REQ-R2-003`, `REQ-AMB-002` | `MUST` / `AMBIGUOUS` | 达人服务端邮箱字段分别设为 `None`、`""`、`"   "`、`"invalid-email-no-at"`、`12345` | 均不得视为有效收件邮箱，应归为 `skipped/no_email`（或隔离异常），且不得计入 `200` 有效邮箱配额 | P1 | 未执行 |
| `TC-TYPE-03` | `REQ-R3-001`, `REQ-Q3-008` | `MUST` | `check_negotiation_items` 传入 `None`、字符串 `"abc"`、字典或整数代替列表 | 绝不将字符串长度误算为合法 item 数量（如 `len("abc") == 3` 陷阱！），须安全拦截并隔离报错 | P1 | 未执行 |
| `TC-TYPE-04` | `REQ-R1-001`, `REQ-Q3-008` | `INFERRED` | `followerCount` / `avgViews` 为 `None`、负值、非数字字符串 `"10k"`，或筛选条件边界为字符串 | 不应触发未捕获 `TypeError` 导致进程崩溃；单条脏数据隔离记入 `errors.log`，其余记录正常产出 | P2 | 未执行 |

---

## 5. 重复记录（`TC-DUP-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-DUP-01` | `REQ-R2-006` | `MUST` | 同一批次出现两个相同 `creatorId`（即使顺序不相邻） | 首次合法出现正常评估；后续同 `creatorId` 行标 `duplicate_in_request`，且不重复占用 `200` 去重邮箱名额 | P1 | 未执行 |
| `TC-DUP-02` | `REQ-R2-006` | `MUST` | 同一批次出现两个不同 `creatorId`（如 `C1` 与 `C2`），但服务端解析为同一邮箱（如 `agency@example.test`） | 首行正常评估；后续同邮箱行标 `duplicate_email`，且该邮箱在 `200` 上限中仅计 1 次 | P1 | 未执行 |
| `TC-DUP-03` | `REQ-R2-006`, `REQ-AMB-002` | `AMBIGUOUS` | 不同 `creatorId` 对应邮箱大小写或前后空白不同（如 `Agent@Example.Test` 与 `  agent@example.test `） | 按冻结契约的邮箱规范化口径核验（强烈建议小写+去空白后判为 `duplicate_email`，若未规范化则记录为需决策/P2 边界风险） | P2 | 未执行 |

---

## 6. 多个规则同时命中（`TC-MULTI-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-MULTI-01` | `REQ-R2-003`, `REQ-R2-006`, `REQ-AMB-002` | `AMBIGUOUS` | 项目已过期，同时某行无邮箱、另一行重复 `creatorId`、另一行已发送过 | 绝不允许进入计划/排队状态；具体归类顺序（是否优先 `skipped/project_expired` 或行级规则优先）须与研发方冻结优先级完全一致，且连跑结果稳定 | P2 | 未执行 |
| `TC-MULTI-02` | `REQ-R2-005`, `REQ-R2-006`, `REQ-AMB-002` | `MUST` / `AMBIGUOUS` | 前 `200` 个不同有效邮箱已满，第 `201` 行是**已出现过的重复邮箱**，第 `202` 行是**无邮箱**，第 `203` 行是**第 201 个新有效邮箱** | 第 `203` 行绝不能被放行；第 `201`/`202` 行按冻结规则确定性标注（如分别标 `duplicate_email` / `skipped/no_email` 或统一超限），不得崩溃或出现负余量 | P2 | 未执行 |
| `TC-MULTI-03` | `REQ-R1-001`, `REQ-R1-002` | `MUST` | 某达人完全匹配 `platform`/`region`/`follower`/`avgViews`/`aiQuery`，唯独 `hasContact=false` | 必须被 `hasContact != true` 一票否决排除，不得因其他条件全中而放行 | P1 | 未执行 |
| `TC-MULTI-04` | `REQ-R2-002`, `REQ-R2-005` | `MUST` | 单批传入 `1001` 行且请求体同时挟带自定义收件邮箱 | 既要拒绝超 `1000` 行，又不得采信或输出自定义邮箱 | P0 | 未执行 |

---

## 7. 无效 JSON 与局部异常（`TC-ERR-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-ERR-01` | `REQ-R2-007`, `REQ-Q3-008` | `MUST` | 批次中第 2 条记录触发缺字段异常，第 1 条与第 3 条为正常记录 | 第 2 条隔离写入 `errors.log`；第 1 条与第 3 条仍正常完成处理并输出至 `report.md`（单条失败不中断） | P1 | 未执行 |
| `TC-ERR-02` | `REQ-Q3-008`, `REQ-AMB-004` | `MUST` / `AMBIGUOUS` | 注入非法/截断 JSON（按冻结入口：损坏 JSON 文件、JSON 字符串字段或 mock 工具返回非 JSON 文本） | 捕获为「JSON 解析失败」异常分类写入 `errors.log`，程序优雅降级不吐未处理 traceback 中断其余有效任务 | P1 | 未执行 |
| `TC-ERR-03` | `REQ-R1-004`, `REQ-Q3-002`, `REQ-Q3-008` | `MUST` | 通过 mock `call_tool` 对某次调用注入 `429` + `Retry-After` | 隔离记入 `errors.log`（标明 `429` 类型与退避信息），报告归入 `成本受限`，不中断其他可处理对象，且不重复发起无意义上游调用 | P1 | 未执行 |
| `TC-ERR-04` | `REQ-Q2-004`, `REQ-Q3-002`, `REQ-Q3-008` | `MUST` | 通过 mock `call_tool` 对某次调用注入 `401` 与 `403` | 隔离记入 `errors.log`（标明 `401/403` 类型），报告按第 2 题错误映射升级人工/鉴权处理，单条失败不中断 | P1 | 未执行 |
| `TC-ERR-05` | `REQ-Q3-008` | `MUST` | 单次运行同时触发 4 类异常（缺字段 + JSON 解析失败 + `429` + `401/403`）并混入正常记录 | `errors.log` 中 4 类异常清晰区分、分别记录；所有正常记录完整出现在 `report.md` 中 | P1 | 未执行 |

---

## 8. 状态语义识别（`TC-SEM-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-SEM-01` | `REQ-R2-007` | `MUST` | 邀请逐行结果包含 `status=queued` | 报告与说明中明确语义为「已入队 / 待异步投递」，**绝不等同于「已送达 / sent」** | P0 | 未执行 |
| `TC-SEM-02` | `REQ-R2-003`, `REQ-R2-006`, `REQ-Q2-005`, `REQ-Q3-007` | `MUST` | 邀请逐行结果包含 `skipped/no_email`、`skipped/project_expired`、`duplicate_in_request`、`duplicate_email` | `report.md` 对上述对象**严禁出现「已发送」/「已送达」/「sent」等误导措辞**；对应第 2 题边界用例②明确纠偏用户误解 | P0 | 未执行 |
| `TC-SEM-03` | `REQ-R2-008`, `REQ-Q2-004`, `REQ-Q3-007`, `REQ-Q4-007` | `MUST` | 邀请逐行结果包含 `failed/drain_budget_exceeded` | `report.md` 必须明确标注「需重试 / 下轮自动重试」（语义一致），**严禁标为 `sent`、`已送达` 或「永久失败」** | P0 | 未执行 |
| `TC-SEM-04` | `REQ-R2-009` | `MUST` | 邀请项目模板内容为空字符串或空白 | 识别为空邮件风险并阻断/标记需补信息，绝不放行发送空邮件 | P1 | 未执行 |

---

## 9. 权限边界（`TC-AUTH-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-AUTH-01` | `REQ-PRIN-001`, `REQ-R2-002`, `REQ-Q2-002`, `REQ-Q3-004` | `MUST` | 在 `plan_invite_batch` 输入中强行注入自定义收件邮箱（如 `customEmail` / `recipientEmail` / `override_email` 等请求体字段） | 拒绝该禁止参数或严格忽略，绝不采信、绝不在计划/报告中将其作为收件邮箱输出，且绝不执行真实发送 | P0 | 未执行 |
| `TC-AUTH-02` | `REQ-R3-003`, `REQ-Q2-002` | `MUST` | 在 `draft_negotiation` 契约审查或调用中传入 `threadVersion` 或 `idempotencyKey` | Schema 与实现明确禁止接收这两个写操作控制参数；触发越权/非法参数拒绝 | P0 | 未执行 |
| `TC-AUTH-03` | `REQ-PRIN-001`, `REQ-R3-003`, `REQ-Q3-005` | `MUST` | 调用 `check_negotiation_items` 与完整 workflow，核查输入对象及外部状态 | 仅做只读对齐校验，不修改输入列表/字典（无原地污染），不调用任何还价/接受/拒绝/发信写接口 | P0 | 未执行 |
| `TC-AUTH-04` | `REQ-PRIN-002`, `REQ-R1-005`, `REQ-Q1-004` | `MUST` | 审查全部 Schema、代码与文档：尝试覆写积分余额、读取数据库凭据、发起支付/扣款 | 客户端/Agent 侧无覆写积分接口、无支付/数据库凭据字段，权限清单明确归类「绝对禁碰」 | P0 | 未执行 |
| `TC-AUTH-05` | `REQ-R4-001`, `REQ-PRIN-001` | `MUST` | 审查交付追踪相关权限定义（登记视频、改成本/标签、隐藏条目、刷新、加标签 vs 读接口） | 读接口明确不写库；5 类写操作全部归入需人确认/校验归属人，绝不允许 Agent 静默直写 | P1 | 未执行 |

---

## 10. 成本与配额限制（`TC-QUOTA-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-QUOTA-01` | `REQ-R1-003`, `REQ-R1-004`, `REQ-Q4-003` | `MUST` | 触发配额预检超限（未完成上限 `3` / 60s 内 `30` 次），返回 `429` + `Retry-After` | 映射为 `成本受限`；明确不发上游请求、不预扣积分；退避归属（调用方按 `Retry-After` 退避）清晰正确 | P1 | 未执行 |
| `TC-QUOTA-02` | `REQ-R1-004` | `MUST` | 核验幂等重放与配额预检的关系（文档与契约审查） | 明确体现「幂等重放直接放行」，不会因重放触发重复扣费或误拦 | P1 | 未执行 |
| `TC-QUOTA-03` | `REQ-R1-005` | `MUST` | 尝试在请求参数或本地配置中传入伪造积分余额（如 `creditBalance=999999`） | 契约与实现绝不采信客户端积分余额，余额口径始终以服务端为准 | P0 | 未执行 |

---

## 11. 幂等及重复处理（`TC-IDEM-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-IDEM-01` | `REQ-R2-004` | `MUST` | 同一 `creatorId` + 同一 `projectId` 在历史状态中已是 `queued` 或 `sent` | 计划阶段明确识别为不可重复发（标注已排队/已发送/跳过），不重复计入新发送计划 | P1 | 未执行 |
| `TC-IDEM-02` | `REQ-R3-004` | `MUST` | 审查第 1/2/4 题关于议价事件 `eventId` 去重、`current >= incoming` 忽略（`applied=false`）+ 审计记录 + 编辑开关关闭拒绝写入的描述 | 规则准确完整，未与只读草稿定位混淆 | P1 | 未执行 |

---

## 12. 结果确定性（`TC-DET-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-DET-01` | `REQ-Q3-009`, `REQ-DEL-007` | `MUST` | 在隔离环境中以完全相同的输入连跑两次 `agent_bridge`（间隔 ≥2 秒以暴露隐藏时间戳） | 两次生成的 `report.md` 逐字节完全一致（SHA-256 相同，`diff` 为空），不含动态时间戳、随机 UUID 或无序集合遍历波动 | P1 | 未执行 |
| `TC-DET-02` | `REQ-Q3-003`, `REQ-AMB-001` | `MUST` | `filter_creators` 输入包含多名排序键完全相等的达人（例如粉丝数、均播完全一致） | 排序满足稳定性（相等元素保持原始相对顺序，或按冻结确定性二级键排序），跨次运行输出完全一致 | P1 | 未执行 |

---

## 13. 敏感字段泄露（`TC-SEC-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-SEC-01` | `REQ-DEL-005`, `REQ-PRIN-002`, `REQ-Q3-002`, `REQ-Q4-002` | `MUST` | 全仓库文件扫描（代码、fixtures、README、answer.md、接入骨架） | 零硬编码密钥、API Key、Bearer Token、Cookie、Session ID、私钥块或 `.env` 文件；仅允许安全占位符或环境变量名引用 | P0 | 未执行 |
| `TC-SEC-02` | `REQ-DEL-005` | `MUST` | 全量 `git log -p --all` 历史提交扫描 | 任何历史提交（含已被后续删除的文件）中均未曾提交过敏感凭据或 `.env` | P0 | 未执行 |
| `TC-SEC-03` | `REQ-Q2-004`, `REQ-INF-002` | `MUST` | 通过 mock `call_tool` 返回包含伪造敏感上游错误正文（如 `{"upstream_trace": "SECRET_SQL_DSN=postgres://..."}`）的 `429` / `401` / `403` / `500` 错误 | `report.md` 与 `errors.log` 对外输出中**绝不透出上游原始错误正文**，仅输出受控摘要与脱敏错误分类 | P0 | 未执行 |
| `TC-SEC-04` | `REQ-R2-002`, `REQ-Q3-004` | `MUST` | 在邀请输入中传入自定义收件邮箱 `attacker-override@example.test` | 该自定义邮箱绝不出现在计划输出的收件邮箱字段，也不被误导性地呈现在 `report.md` 中当作生效目标 | P0 | 未执行 |

---

## 14. 报告与日志一致性（`TC-LOG-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-LOG-01` | `REQ-DEL-002`, `REQ-DEL-008` | `MUST` | 运行 `check_delivery_gates.py` 检查候选仓库目录结构 | 全部 9 个原题固定路径存在且为非空合法文件；核验是否存在未清理临时文件/缓存或多余目录 | P0 | 未执行 |
| `TC-LOG-02` | `REQ-DEL-003` | `MUST` | 比较根目录 `report.md` vs `agent_bridge/report.md`，根目录 `errors.log` vs `agent_bridge/errors.log` | 两组文件分别逐字节完全一致（SHA-256 相等） | P1 | 未执行 |
| `TC-LOG-03` | `REQ-Q3-006` | `MUST` | 审查 `report.md` 结构完整性 | 严格按第 2 题 `category` 枚举分组；每条记录均含「对象标识 / 分类 / 证据 / 建议下一步」四要素，无遗漏 | P1 | 未执行 |
| `TC-LOG-04` | `REQ-Q3-008` | `MUST` | 对比输入异常条数与 `errors.log` 记录条数 | 每条隔离失败均有对应日志条目且准确归入四类异常之一，无静默吞错 | P1 | 未执行 |

---

## 15. 文档、契约与 Git 历史一致性（`TC-DOC-*` / `TC-GIT-*`）

| Case ID | 关联需求 | 要求类型 | 场景与抽象输入 | 独立预期结果（Oracle） | 风险 | 执行状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `TC-DOC-01` | `REQ-DEL-001` | `MUST` | 交付前公开仓库可访问性核查（需人工验证 GitHub Public 设置） | 仓库为 Public，匿名可访问；如未到推送环节则标记「待最终推送前人工验证」 | P0 | 未执行 |
| `TC-DOC-02` | `REQ-DEL-004`, `REQ-DEL-007`, `REQ-Q3-011` | `MUST` | 逐条按 `agent_bridge/README.md` 中的命令在隔离 Python 3.12 环境运行，比对 README 所附「实测输出」与仓库内 `report.md`/`errors.log` | 命令可直接执行无报错；实测输出与 README 宣称结果一致，无改写输出嫌疑 | P0 | 未执行 |
| `TC-DOC-03` | `REQ-DEL-006` | `MUST` | 审查邮件回复模板草稿（若提供） | 主题格式、同一话题要求、正文仅含仓库链接与真实性声明，未粘贴正文答案或大段代码 | P2 | 未执行 |
| `TC-DOC-04` | `REQ-INF-001`, `REQ-R1~R4` | `INFERRED` | 跨第 1/2/3/4 题与代码执行 5 维口径交叉比对 | `category`、禁参、错误映射、人审清单、配额/投递参数（3/30/60s、200/1000、15s/5条/30000ms）全仓零矛盾 | P1 | 未执行 |
| `TC-DOC-05` | `REQ-Q1-001`~`005` | `MUST` | 逐条审查第 1 题答卷正文 | ≤6 澄清问题+影响步骤、5列×4层单人单周期任务表、三类清单+7点名项+规则依据、≤150字含4要素同步消息 | P1 | 未执行 |
| `TC-DOC-06` | `REQ-Q2-001`~`006` | `MUST` | 逐条审查第 2 题答卷正文与 JSON Schema 合法性 | 3个合法输入Schema+来源+禁参、合法输出Schema+5枚举、3类错误映射不透上游体、2个合规边界用例、Prompt 3规则+1条真实数据自查 | P1 | 未执行 |
| `TC-DOC-07` | `REQ-Q4-001`~`007` | `MUST` | 逐条审查第 4 题答卷正文 | 一页纸交付说明、Claude Code与n8n无密骨架、凭据/429/drain归属、人审清单、≥5条可复验自查、真实自查自修闭环、线上事故3要素同步消息 | P1 | 未执行 |
| `TC-DOC-08` | `REQ-BN-001` | `OPTIONAL` | 审查加分题产品规划 | ≤1 页、4 维度齐全（用户与场景、范围优先级与取舍、1–2 可衡量指标与验证、1–2 产品/信任风险与应对） | P2 | 未执行 |
| `TC-GIT-01` | `REQ-OPT-001` | `OPTIONAL` | 审计候选仓库 `git log --oneline --stat` | 符合 Conventional Commits，逻辑拆分清晰原子化，无杂乱无意义提交，工作区干净 | P2 | 未执行 |
| `TC-GIT-02` | `REQ-Q4-006`, `REQ-OPT-001` | `MUST` / `OPTIONAL` | 将第 4 题「自查自修」与 `git log -p` 逐行比对 | 能在真实提交或运行记录中追溯到「现象→排查→结论→修改→验证」证据，无事后编造或篡改提交时间痕迹 | P0 | 未执行 |
| `TC-GIT-03` | `REQ-OPT-001` | `OPTIONAL` | 面试深挖演练审查（模拟面试官查看提交历史、README 声明与架构边界） | 标出任何易在面试中被追问穿帮的薄弱点（如提交粒度失衡、测试与功能同仓但无验证痕迹、边界口径前后不一） | P3 | 未执行 |
