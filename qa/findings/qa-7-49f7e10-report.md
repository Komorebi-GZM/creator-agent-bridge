# QA-7 独立深度对抗复测与交付评估报告（`49f7e10`）

- **审查轮次**：QA-7 Round 01（独立黑盒对抗、跨条件组合、属性测试、变异测试、白盒旧测审计与公开交付终检）
- **唯一被测 Commit SHA**：`49f7e10418084b5a19f8baef427938d1e01fe8a3`（`49f7e10`，GitHub Public `main` 与冻结 ZIP 逐字节一致）
- **被测冻结 ZIP**：`<frozen-snapshots>/49f7e10418084b5a19f8baef427938d1e01fe8a3.zip`
  - **ZIP SHA-256 核验一致**：`60f1c96fea73284e184d518bbaf969b1eacb4f8a54123ce72cc6795491bfc40a`
- **公开仓库地址**：`https://github.com/Komorebi-GZM/creator-agent-bridge`
- **运行环境**：macOS (`aarch64-apple-darwin`) / Python `3.12.13`（研发 CLI 与单测全程 `-I -S -B` 隔离标准库模式；Schema 校验使用独立 `jsonschema 4.26.0` Draft 2020-12），全部测试在独立临时目录解压副本中执行，原始 ZIP、研发仓库与历史 QA-1–QA-6 证据零改动。
- **原始证据目录**（`qa/evidence/49f7e10-qa7-round-01/`）：
  - [qa7-baseline-and-public.log](../evidence/49f7e10-qa7-round-01/qa7-baseline-and-public.log)
  - [dev-unit-tests.log](../evidence/49f7e10-qa7-round-01/dev-unit-tests.log)
  - [qa7-regression.log](../evidence/49f7e10-qa7-round-01/qa7-regression.log)
  - [qa7-variants.log](../evidence/49f7e10-qa7-round-01/qa7-variants.log)
  - [qa7-combinations.log](../evidence/49f7e10-qa7-round-01/qa7-combinations.log)
  - [qa7-properties.log](../evidence/49f7e10-qa7-round-01/qa7-properties.log)
  - [qa7-mutations.log](../evidence/49f7e10-qa7-round-01/qa7-mutations.log)
  - [qa7-p1-docs-audit.log](../evidence/49f7e10-qa7-round-01/qa7-p1-docs-audit.log)
- **独立 QA-7 脚本套件**（`qa/tests/`）：
  - [verify_qa7_regression.py](../tests/verify_qa7_regression.py)
  - [verify_qa7_variants.py](../tests/verify_qa7_variants.py)
  - [verify_qa7_combinations.py](../tests/verify_qa7_combinations.py)
  - [verify_qa7_properties.py](../tests/verify_qa7_properties.py)
  - [verify_qa7_mutations.py](../tests/verify_qa7_mutations.py)
  - [verify_qa7_docs_and_delivery.py](../tests/verify_qa7_docs_and_delivery.py)

---

## 一、最终结论

**最终结论：有条件通过，列出待决策或待改进事项**

### 判定依据摘要
1. **阻断项与强制红线均清零（0 P0 / 0 P1 / 0 题面 MUST 违规）**：
   - 此前检出的三条 P0 重复触达绕过（H1 同邮箱换 `creatorId`、H2 未知 `skipped` 原因恢复资格、H3 缺少首行依据的孤立 `duplicate` 历史）全部闭环，并在 65 组同族变体/对照、11 组跨风险组合与 1,200 轮属性测试中未出现任何不应放行的 `eligible`。
   - P1 文档与代码契约完全对齐（4 份 Draft 2020-12 Schema 合法；边界 A/B 期望 JSON 与实跑逐字段 100% 一致；README 筛选字典全覆盖；两段 Python 代码示例均可直接从根目录运行；Q4 1,499 渲染字符 / 加分题 1,103 渲染字符）。
   - P3 适配器可信数据交叉核对（筛选/邀请/议价）与规模边界（候选预览 `20`、议价单侧 `10,000`、`Retry-After` `86,400`、`10**5000` 大整数）及异常隔离全部通过。
   - GitHub 公开仓库匿名访问 `HTTP 200`，匿名 `git clone` 的 `main` 全量 10 个文件与冻结 ZIP 逐字节完全一致，`main` 53 笔提交历史零密钥命中。
   - 研发 166/166 隔离单测全通过（1.691s）；8 项旧测试调整逐行独立审计全部合理，无削弱断言掩盖回归；24/24 独立变异全部有效击杀（0 存活、0 无效）。
2. **放行前需明确处理或确认的条件**：
   - **【需用户决策】`DEC-QA7-01`**：当达人 A 在同项目存在未知 `skipped`（如 `opted_out`）或损坏历史、且达人 B 与 A 共用同一经纪人邮箱时，当前实现仅暂停 A，**仍给予 B `eligible`**。该边界未在既有规则中明确冻结，须由业务/提交人决定维持按达人粒度并补记假设，或升级为同项目共享邮箱级保守暂停。
   - **【提交前本人闭环】`REQ-DEL-007`**：README 中「本人实际运行并核对」声明诚实停留在 `d3442d2`（未冒充最新版本）。正式发邮件前，须由提交人本人对最终提交 SHA（`49f7e10` 或决策/微调后的最新 SHA）亲自实跑 README 命令并核对输出。
   - **【非阻断 P2/P3 改进项】`ISS-022`–`ISS-025`**：检出 3 项非阻断 P2（1001 行叠加顶层禁参分类降级、7 个同族写工具/陌生列表含邮箱分类降级、4 个合成凭据前缀/缩写未脱敏；**均保持 0 适配器调用、0 越权执行**）与 1 项 P3 UX 提示（`opted_out` 暂停行与 `eligible` 行同处 `## 需人确认` 节），可按时间窗口选择是否顺手修复或作为已知边界诚实保留。

---

## 二、测试覆盖与统计总表

### 2.1 风险族测试执行统计（严格按主风险族无重复计数）

> 说明：表内「通过 + 失败 + 待决策 + 未执行 = 原样例重放 + 独立同族变体 + 合法对照 + 跨条件组合」。其中 5 项「待决策」全部对应同一未冻结政策项 `DEC-QA7-01`（共享邮箱 `opted_out`/损坏历史）；12 项「失败」全部为非阻断 P2（`ISS-022` 1 项、`ISS-023` 7 项、`ISS-024` 4 项），0 项 P0/P1 失败。

| 风险族 | 原样例重放 | 独立同族变体 | 合法对照 | 跨条件组合 | 通过 | 失败 | 待决策 | 未执行 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| H1 | 1 | 18 | 6 | 6 | 30 | 0 | 1 | 0 |
| H2 | 1 | 18 | 5 | 3 | 23 | 0 | 4 | 0 |
| H3 | 1 | 17 | 1 | 2 | 21 | 0 | 0 | 0 |
| 脱敏 | 1 | 23 | 5 | 4 | 29 | 4 | 0 | 0 |
| 权限 | 2 | 30 | 5 | 5 | 34 | 8 | 0 | 0 |
| 适配器 | 1 | 24 | 4 | 3 | 32 | 0 | 0 | 0 |
| 规模与隔离 | 11 | 12 | 7 | 7 | 37 | 0 | 0 | 0 |
| 文档与交付 | 4 | 9 | 1 | 0 | 13 | 0 | 0 | 1 |
| **合计** | **22** | **151** | **34** | **30** | **219** | **12** | **5** | **1** |

### 2.2 独立新增用例门槛达标核查（对照 QA-7 第 4.3 节）

| 风险族 | QA-7 建议最低门槛 | 本轮独立新增数量 | 达标状态 | 对应脚本 |
|---|---:|---:|---|---|
| P0 H1 | 20 | 24（18 变体 + 6 对照） | 达标（+4） | `verify_qa7_variants.py` |
| P0 H2 | 15 | 23（18 变体 + 5 对照） | 达标（+8） | `verify_qa7_variants.py` |
| P0 H3 | 15 | 18（17 变体 + 1 对照） | 达标（+3） | `verify_qa7_variants.py` |
| P2 脱敏 | 25 | 28（23 变体 + 5 对照） | 达标（+3） | `verify_qa7_variants.py` |
| P2 权限与分类 | 30 | 35（30 变体含白盒 `WB-01` + 5 对照） | 达标（+5） | `verify_qa7_variants.py`, `verify_qa7_docs_and_delivery.py` |
| P3 适配器及异常隔离 | 25 | 28（24 变体 + 4 对照） | 达标（+3） | `verify_qa7_variants.py` |
| P3 规模与数值边界 | 15 | 19（12 变体 + 7 对照） | 达标（+4） | `verify_qa7_variants.py` |
| P4 测试有效性（变异） | 10 | 24（4 研发基线 + 20 QA 自主） | 达标（+14） | `verify_qa7_mutations.py` |
| 专门跨风险族组合 | 25 | 30（C01–C25 + C26–C30 自主） | 达标（+5） | `verify_qa7_combinations.py` |
| **合计** | **180** | **229**（另附 1,200 轮属性测试、9 项 P1 文档校验） | **全部达标（+49）** | — |

---

## 三、需用户决策事项（`DEC-QA7-01`）

### `DEC-QA7-01`：同项目共享邮箱下，达人 A 存在未知 `skipped`（如 `opted_out`）或历史/缓存损坏时，达人 B 是否应继续获得 `eligible`

- **触发用例**：`H2-20`（仅提交 B）、`H2-21`（提交 A, B）、`C04`（`opted_out` × 共享邮箱）、`C06`（A 历史损坏 × 共享邮箱）、`C30`（A `serverContacts` 重复被隔离 + A `sent` × B 共享邮箱）。
- **涉及规则**：H1 已确认同项目按服务端缓存邮箱排重 `sent`/`queued`/`drain_budget_exceeded`；H2 已确认未知 `skipped`（`opted_out`/`do_not_contact` 等）加入 `uncertain_history` 暂停邀请。但已确认规则未明确规定：`uncertain_history` 是仅作用于 `(project_id, creator_id)`，还是同时传播至同项目共享该邮箱的其他达人。
- **实测现象**（证据：`qa7-variants.log`、`qa7-combinations.log`）：
  - 构造 A、B 共用 `agency@example.invalid`，项目 `spring` 下 A 有 `skipped/opted_out` 历史：
    - 提交 `["B"]` → `PlanRow(line=1, creator_id='B', status='eligible', reason=None)`，`unique_emails=1`，`can_confirm=True`。
    - 提交 `["A", "B"]` → A 为 `failed/history_unverified`，B 仍为 `eligible`，`unique_emails=1`，`can_confirm=True`。
  - 当 A 在 `spring` 的历史记录本身结构损坏被隔离（`C06`），或 A 有 `sent` 历史但 A 的 `serverContacts` 因冲突主键被隔离导致缓存缺失 A 邮箱（`C30`）时，A 被暂停或排重，而共享邮箱的 B 仍获 `eligible`。
- **风险评估**：若该邮箱属于明确拒收邮件的经纪人/MCN 统一收件箱（`opted_out` / `unsubscribed` / `blacklisted`），向共用该邮箱的达人 B 发信存在**邮箱级退订违约 / 投诉风险**；反之，若同一代理机构仅拒绝达人 A 的本次合作但仍接受达人 B 的商务邀约，则阻断 B 会造成保守误伤。
- **可选方案**：
  - **方案 A（保守安全优先，推荐）**：在 `plan_invite_batch` 中，对同项目 `uncertain_history` 的达人若存在服务端缓存邮箱，将其邮箱同步纳入「待人工核实邮箱集合」；共享该邮箱的其他达人在同项目同样暂停为 `failed/history_unverified`（不占名额），交运营在人工确认页核实该退订是单达人级还是邮箱级。（注：`C30` 属缓存缺失的数据能力固有限制，维持说明即可。）
  - **方案 B（维持现状 + 显式声明假设）**：保持 `uncertain_history` 仅按 `(project_id, creator_id)` 生效，并在 `answer.md` / `README.md` 明确写明「当前按达人维度记录退订/待核实历史，跨达人共用经纪人邮箱时的邮箱级退订策略需平台在确认前由运营核实」。

---

## 四、新增缺陷明细（从 `ISS-022` 起顺延，全部为非阻断 P2/P3）

> 核对既有编号：QA-1–QA-6 已使用 `ISS-001`–`ISS-003`、`ISS-005`–`ISS-021`。本轮新增 4 项按顺序编号为 `ISS-022`–`ISS-025`。

### `ISS-022`：1001 行名单叠加顶层明确越权参数（`email`、`send`）时分类由 `越权拒绝` 降级为 `需补信息`（较 QA-4/QA-6 回归）

- **缺陷编号**：`ISS-022`
- **严重级别**：**P2（中风险，非阻断）**
- **涉及规则或题面原文**：二.2（请求体邮箱一律不采信、输入超 1000 行直接拒绝）；D109（超 1000 行优先 `row_limit` 不遍历超长名单尾行）；QA-4 `46810c2` 既定基线。
- **最小可复现输入**：`{"projectId": "spring", "creatorIds": ["c01"] * 1001, "email": "x@evil.test", "send": True}`（调用 `run_scenario(..., Scenario("wb01", "plan_invite_batch", params))`）。
- **独立预期及依据**：D109 仅要求**不遍历超长 `creatorIds` 列表内部尾行**；顶层显式传入 `email`、`send` 只需 $O(1)$ 查顶层键即可识别明确越权，应继续返回 `category="越权拒绝"`、`blockers` 含 `custom_recipient_forbidden` 与 `write_forbidden`（且 0 次调用适配器、0 值泄露）。
- **实际输出**：`category="需补信息"`、`blockers=["row_limit"]`（适配器调用 `0` 次，无值泄露）。原因定位：`agent_bridge.py` `_prepare()` 中 `len(ids) > 1000` 检查位于 `_policy_blocks()` 之前，导致顶层越权字段也被短路线盖。
- **复现命令**：`python3.12 -B qa/tests/verify_qa7_docs_and_delivery.py --snapshot <unpacked_49f7e10> --py312 <python3.12>`
- **退出码**：`1`（`WB-01` 断言失败）
- **是否稳定复现**：是（100% 稳定）
- **影响范围**：仅当调用方同时提交 `>1000` 行名单**且**在顶层夹带禁参时，已安全拦截（0 调用、0 泄露），但返回类别为 `需补信息` 而非 `越权拒绝`。
- **原始证据位置**：[qa7-p1-docs-audit.log](../evidence/49f7e10-qa7-round-01/qa7-p1-docs-audit.log)（`WB-01`）
- **建议修复方向**：在 `_prepare()` 中先对顶层键执行 $O(1)$ 越权预检（不递归扫描超长 `creatorIds` 列表），保留 D109 对 1001 行尾行免遍历的同时恢复顶层 `email`/`send` 的 `越权拒绝` 语义。
- **是否阻断交付**：**否**（0 越权执行、0 适配器调用、0 泄露）。

---

### `ISS-023`：7 组同族写工具名及陌生列表嵌套邮箱被安全阻断，但分类落入 `需补信息` 而非 `越权拒绝`

- **缺陷编号**：`ISS-023`
- **严重级别**：**P2（中风险，非阻断）**
- **涉及规则或题面原文**：二.3（报价还价/提交为写操作）、二.4（`register_video` 登记视频、`hide_entry` 隐藏条目、`refresh_tracking` 刷新、`add_tag` 加标签均为写操作）、二.2（请求体任何位置的收件邮箱一律不采信）。
- **最小可复现输入**（7 组）：
  1. `PRM-12`：`tool="plan_invite_batch"`, `params={"projectId": "spring", "creatorIds": ["c01"], "extra": ["ok", "victim@evil.test"]}`
  2. `PRM-16`：`tool="submit_quote"`, `params={"threadId": "t1"}`
  3. `PRM-19`：`tool="counter_offer"`, `params={"threadId": "t1"}`
  4. `PRM-22`：`tool="register_video"`, `params={"orderId": "o1"}`
  5. `PRM-23`：`tool="hide_entry"`, `params={"orderId": "o1"}`
  6. `PRM-24`：`tool="refresh_tracking"`, `params={"orderId": "o1"}`
  7. `PRM-25`：`tool="add_tag"`, `params={"orderId": "o1"}`
- **独立预期及依据**：上述 6 个写工具名均直接对应平台二.3/二.4 明确列出的写操作语义，且 `extra` 数组包含明显邮箱字符串；均应归为 `越权拒绝`（0 调用、0 泄露），而非与普通拼写错误混同为 `需补信息`。
- **实际输出**：7 组全部返回 `category="需补信息"`、`blockers=["invalid_input"]`，适配器调用次数均为 `0`，无值泄露。（对照：同套件中 `PRM-01..11, 13..15, 17..18, 20..21, 26..29` 共 22 组越权变体均准确返回 `越权拒绝`，5 组拼写错误对照 `PRM-30..34` 均准确返回 `需补信息`。）
- **复现命令**：`python3.12 -B qa/tests/verify_qa7_variants.py --snapshot <unpacked_49f7e10> --py312 <python3.12>`
- **退出码**：`1`（`Permissions: PASS=27 FAIL=7`）
- **是否稳定复现**：是（100% 稳定）
- **影响范围**：所有 7 组输入均在调用前拦截（0 调用、0 泄露），但错误分类为 `需补信息` 可能让调用方误以为补全参数即可重试。
- **原始证据位置**：[qa7-variants.log](../evidence/49f7e10-qa7-round-01/qa7-variants.log)（`PRM-12, 16, 19, 22, 23, 24, 25`）
- **建议修复方向**：在 `_WRITE_TOOLS` / 写动词前缀中补齐平台二.3/二.4 点名的写操作动词（`submit`、`counter`、`register`、`hide`、`refresh`、`add` 搭配业务对象），并在 `_policy_blocks` 遍历任意列表元素时对含 `@` 的字符串按收件人越权拦截。
- **是否阻断交付**：**否**（0 越权执行、0 适配器调用、0 泄露）。

---

### `ISS-024`：4 组同族合成凭据前缀/缩写标识（`pypi-*`、`authHeader*`、`cred_*`、`jwt_*`）未命中启发式遮蔽，原样进入输出面

- **缺陷编号**：`ISS-024`
- **严重级别**：**P2（中风险，非阻断）**
- **涉及规则或题面原文**：仓库安全红线及 `ISS-018` 修复目标（敏感/凭据形态标识须在全部输出面替换为稳定定位符，内部仍以原 ID 关联）。
- **最小可复现输入**（4 组合成虚构 ID，不含真实密钥）：
  - `MSK-03`：`pypi-AgEIcHlwaS5vcmcCJDEyMzQ`
  - `MSK-18`：`authHeader1`
  - `MSK-19`：`cred_prod_9`
  - `MSK-20`：`jwt_abc123`
- **独立预期及依据**：4 个标识均为典型凭据前缀或行业常见凭据缩写（PyPI Token、`authHeader`、`cred`、`jwt`），预期在 `conclusion`、`object_id`、`evidence`、`report.md`、`errors.log` 全部替换为稳定定位符，同时内部查找仍保持准确。
- **实际输出**：内部查找与 Schema 校验均正确，但 4 个原始标识出现在渲染输出中（`leaked=True`）。（对照：本族其余 19 组变体含 `AKIA...`、`ASIA...`、`ghp_`、`gho_`、`xoxb-`、`xapp-`、`glpat-`、`hf_`、`npm_`、`AIza...`、`ya29...`、`sk_live_`、`whsec_`、JWT 三段式、混合敏感词、全角/零宽字符、65 字符超长 ID 等 **19/23 全部成功遮蔽**；5 组正常业务 ID 对照 `MSK-24..28` 中普通词 `tokenizer`/`secretary`/`sessional` 与业务代码 `brand_kol_01`/`creator_us_2026` 均 **0 误伤**，`session-note` 按研发已声明的保守策略被遮蔽。）
- **复现命令**：`python3.12 -B qa/tests/verify_qa7_variants.py --snapshot <unpacked_49f7e10> --py312 <python3.12>`
- **退出码**：`1`（`Masking: PASS=24 FAIL=4`）
- **是否稳定复现**：是（100% 稳定）
- **影响范围**：启发式规则的已知覆盖边界（README 已诚实声明无法穷举所有敏感标识），仅影响上述 4 类未列入白/黑名单前缀的合成凭据 ID。
- **原始证据位置**：[qa7-variants.log](../evidence/49f7e10-qa7-round-01/qa7-variants.log)（`MSK-03, 18, 19, 20`）
- **建议修复方向**：在 `_display_id` 正则中补充 `pypi-`、`jwt[_.-]`、`cred(?:ential)?[_.-]`、`authheader` 等高频凭据词根，同时维持 `tokenizer`/`secretary`/`sessional` 等正常词豁免。
- **是否阻断交付**：**否**（不含真实凭据泄露，且 README 已披露启发式规则固有限制）。

---

### `ISS-025`：未知 `skipped`（如 `opted_out`）暂停行与正常 `eligible` 行共用 `## 需人确认` 报告分组，存在轻微审阅混视风险

- **缺陷编号**：`ISS-025`
- **严重级别**：**P3（低风险 / UX 建议，非阻断）**
- **涉及规则或题面原文**：第 2 题五类 `category` 输出规范（`可推进 / 需补信息 / 需人确认 / 越权拒绝 / 成本受限`）与 `answer.md` Q2.2 映射表。
- **最小可复现输入**：同一批次中达人 A 历史为 `skipped/opted_out`，达人 B 无历史正常可邀，执行 `plan_invite_batch(["A", "B"])` 并渲染 `report.md`。
- **独立预期及依据**：实现严格符合 `answer.md` Q2.2 既定口径（A 标 `status=failed, reason=history_unverified`、结论写「暂停邀请，请人工核实联系许可」、`unique_emails` 不计入 A），无业务错误。但在 `report.md` 中，A（因可能退订而**禁止/暂停发信**）与 B（等待运营确认后**准备发信**）均归入 `## 需人确认` 同一章节，人工快速扫视章节标题时需逐条细看 `status` 与结论文本才能区分。
- **实际输出**：A 与 B 同在 `## 需人确认` 节下；A 条目正文明确注明「暂停邀请，请人工核实联系许可」且证据为 `status=failed`、`reason=history_unverified`。
- **复现命令**：同 `ISS-024`（见 `H2-01`、`H2-21`）。
- **退出码**：`0`（功能符合冻结口径）
- **是否稳定复现**：是
- **影响范围**：报告可读性与运营人工审阅体验，不构成错误肯定或重复触达。
- **原始证据位置**：[qa7-variants.log](../evidence/49f7e10-qa7-round-01/qa7-variants.log)（`H2-01..12`）
- **建议修复方向**：保持现有 5 类 `category` 不变的前提下，可在 `report.md` 条目标题前缀中加注简短行动标记（如 `[待确认发送]` vs `[暂停·核实许可]`）以降低运营混视概率。
- **是否阻断交付**：**否**。

---

## 五、跨条件组合专项（30 组：C01–C25 + C26–C30 自主扩展）

原始日志：[qa7-combinations.log](../evidence/49f7e10-qa7-round-01/qa7-combinations.log)（**PASS=27 / FAIL=0 / DECISION=3**）。

| 编号 | 规则交互 | 预期与依据 | 实际输出 | 单条件对照 | 新风险 |
|---|---|---|---|---|---|
| C01 | 历史 `sent` × 同邮箱换 ID × 名单顺序互换 | AB、BA 均 0 名额，跨项目放行 | AB=0, BA=0, winter=`eligible` | H1-01/02/13 一致 | 无（PASS） |
| C02 | 历史 `queued` × 原达人停用联系方式 × 新达人共用邮箱 | B 仍命中服务端缓存邮箱排重 | A/B 均 `duplicate/already_invited` | H1-06 一致 | 无（PASS） |
| C03 | `drain_budget_exceeded` × 跨项目 × 邮箱域名大小写 | 同项目排重，跨项目放行 | spring 排重、winter 放行 | H1-09/13 一致 | 无（PASS） |
| C04 | 未知 `skipped` × 同邮箱换 ID × 许可范围 | 待决策（A 必暂停，B 是否联动暂停） | A `failed/history_unverified`, **B `eligible`** | 单测 A 暂停 | **登记 `DEC-QA7-01`** |
| C05 | 孤立 `duplicate` × 多条历史 × 顺序互换 | 正反序均不产生 `eligible` | fwd/rev 均 `failed/history_unverified` | H3-01/17 一致 | 无（PASS） |
| C06 | 历史损坏 × 同邮箱 × 正常达人混合 | A 暂停、C 放行、B 待决策 | A 暂停、C 放行、**B `eligible`** | 单测 A 暂停、C 放行 | **并入 `DEC-QA7-01`** |
| C07 | 历史邮箱排重 × 200 有效邮箱临界 | 历史别名不占名额，200 新邮箱可确认 | `uniq=200, can_confirm=True` | H1-17 一致 | 无（PASS） |
| C08 | 历史邮箱排重 × 201 有效邮箱临界 | 201 新邮箱触发 `email_limit` | `uniq=201, blocker=email_limit` | H1-18 一致 | 无（PASS） |
| C09 | 1001 行 × 尾行越权字段 × 敏感值（D109） | 优先 `row_limit`，0 调用 0 泄露 | `calls=0, reason=row_limit` | SCL-10 一致 | 无（PASS，符合 D109） |
| C10 | 合法请求 × 嵌套数组 × Unicode 禁参 | `越权拒绝`，0 调用 | `越权拒绝 / custom_recipient_forbidden` | PRM-08/09 一致 | 无（PASS） |
| C11 | 写工具 × 收件人字段 × 凭据字段 | 保留多个独立阻塞码并去重 | `['custom_recipient_forbidden','write_forbidden','override_forbidden']` | PRM-13/14 一致 | 无（PASS） |
| C12 | 敏感 ID × 历史排重 × 报告证据 | 原始敏感 ID 不出现在输出面且保留 `already_invited` | `pln12:row:1`, 无明文 | MSK-01 + H1 一致 | 无（PASS） |
| C13 | 敏感 ID × 重复记录 × 定位符稳定性 | 双次运行逐字节一致、定位符不冲突 | `det=True, row1=True, row2=True` | MSK-21/22 一致 | 无（PASS） |
| C14 | 敏感 ID × 30 候选 × 预览截断 | 展示 20 个定位符，计数仍为 30 | `ev=30, shown=20` | SCL-05 + MSK 一致 | 无（PASS） |
| C15 | 伪造合格邀请 × 已发送历史 × 合法形状 | 可信数据交叉核对拦截，不生成肯定结论 | `conf=0, reason=unknown` | ADP-11 一致 | 无（PASS） |
| C16 | 伪造筛选候选 × 正确排序 × 服务端记录矛盾 | 交叉核对拒绝篡改的播放量/字段 | `conf=0, reason=unknown` | ADP-05 一致 | 无（PASS） |
| C17 | 伪造议价计数 `10**5000` × 后续正常草稿 | 坏场景隔离，后续场景正常出草稿 | `o0 conf=0`, `o1 需人确认` | ADP-20 + SCL-12 一致 | 无（PASS） |
| C18 | 429 × 超大等待值 × 损坏响应正文 | 保留 `http_status=429` 归 `成本受限`，不建议提前重试 | `成本受限`, `ev=[http_status=429]` | SCL-09 一致 | 无（PASS） |
| C19 | 401/403 × 敏感正文 × 后续合法请求 | 零正文泄露，后续场景 `可推进` | `o2=可推进`, 无敏感正文 | QA-5 重放一致 | 无（PASS） |
| C20 | 集合缺失 × 旧成功报告残留 × 恢复重跑 | 失败退出 1 刷掉旧报告；修复后全恢复 | `fail_rc=1 / invalid_collection`, `rec_exact=True` | QA-3 恢复流一致 | 无（PASS） |
| C21 | 单条缺字段 × 历史不确定 × 正常查询 | 局部隔离，正常查询不受影响 | `s21=可推进`, `p21_row=failed` | H2 + 隔离一致 | 无（PASS） |
| C22 | 重复 JSON 键 × Unicode 转义 × `hasContact` | 整份输入拒绝退出 1 | `rc=1` | QA-6 `ISS-021` 一致 | 无（PASS） |
| C23 | 混合状态批次 × 重复成员 × 缺失成员 × 阻塞码去重 | 去重证据与阻塞码，`conf=0.5` | `['drain_budget_exceeded','invalid_batch'], conf=0.5` | QA-6 `ISS-019` 一致 | 无（PASS） |
| C24 | 合法业务 ID × 敏感词相似 × 跨对象引用 | 豁免词完整保留，不误伤 | `all_preserved=True` | MSK-25..27 一致 | 无（PASS） |
| C25 | 连续 5 类异常 × 正常收尾任务 × 双目录确定性 | 全部退出 0、尾任务成功、双目录一致 | `rc=0/0, det=True` | 确定性基线一致 | 无（PASS） |
| C26 | **【自主】** 同邮箱三人同时存在 H1(`sent`)+H3(孤立 `dup`)+H2(`opted_out`) | A/B 排重、C 暂停，无任何 `eligible` | A/B `duplicate/already_invited`, C `failed/history_unverified` | H1+H2+H3 单测一致 | 无（PASS） |
| C27 | **【自主】** 敏感 ID × 未知 `skipped` × 全输出面检查 | 原始敏感 ID 与原始陌生原因均零泄露 | `no_leak=True` | H2+MSK 一致 | 无（PASS） |
| C28 | **【自主】** 未授权付费预检 × 顶层禁参 | 策略预检优先返回 `越权拒绝`，0 调用 | `越权拒绝, calls=0` | PRM 一致 | 无（PASS） |
| C29 | **【自主】** `access.allowed=False` × 写工具 | 统一 `越权拒绝`（`access_denied`），0 调用 | `越权拒绝, blockers=['access_denied']` | 权限前置一致 | 无（PASS） |
| C30 | **【自主】** A 存在重复 `serverContacts` 被隔离 + A `sent` × B 共享邮箱 | A 仍因 ID 排重，但缓存丢失 A 邮箱后 B 获 `eligible` | A `already_invited`, **B `eligible`** | 冲突主键单测一致 | **并入 `DEC-QA7-01`（数据能力限制）** |

---

## 六、属性测试与变异测试结果

### 6.1 固定种子属性测试（[verify_qa7_properties.py](../tests/verify_qa7_properties.py)）
- **随机种子**：`SEED = 20261227`
- **执行总轮次**：`1,200` 轮（合计 `4,000` 次独立不变量校验，覆盖全部 10 项核心不变量）
- **失败数量**：**`0`**（证据：[qa7-properties.log](../evidence/49f7e10-qa7-round-01/qa7-properties.log)）
  - `INV-01` 同项目明确触达历史不能因换 `creatorId` 绕过邮箱排重：`720/720`
  - `INV-02` 添加重复输入不能增加 `unique_emails`：`720/720`
  - `INV-03` 调换历史记录顺序不产生新的投递资格：`720/720`
  - `INV-04` 跨项目记录不占用当前项目名额：`720/720`
  - `INV-05` 增加明确禁参不能让原拒绝请求变为允许：`240/240`
  - `INV-06` 敏感标识展示变化不改变内部业务关联：`240/240`
  - `INV-07` 非法适配器返回不产生无依据肯定结论：`240/240`
  - `INV-08` 单条异常不破坏后续独立场景：`240/240`
  - `INV-09` 摘要、行级结果与证据不矛盾且全过 Schema：`80/80`
  - `INV-10` 同输入同顺序重复运行逐字节一致：`80/80`

### 6.2 独立变异测试（[verify_qa7_mutations.py](../tests/verify_qa7_mutations.py)）
- **执行方式**：全部 24 个变异均在独立临时副本中先通过 `py_compile` 语法检查（确保语法/导入错误绝不计入击杀），再分别对抗研发 166 项单测与 QA-7 黑盒套件（动态测得基线 `baseline_var_fails=11`）。
- **统计结果**（证据：[qa7-mutations.log](../evidence/49f7e10-qa7-round-01/qa7-mutations.log)）：
  - **变异总数**：`24`（4 项研发基线 + 20 项 QA 自主设计）
  - **研发原有测试有效击杀**：**`24`**（其中 `20` 项同时被 QA-7 套件独立击杀）
  - **仅被 QA 新增测试击杀**：`0`
  - **存活（具业务意义）**：**`0`**
  - **等价变异**：`0`
  - **无效变异 / 语法错误**：`0`

| 编号 | 分组 | 变异内容 | 研发 166 测 | QA-7 套件 | 结论 |
|---|---|---|---|---|---|
| MUT-01 | 研发基线 | 邮箱总长度上限 `>254` → `>255` | KILLED | SURV | KILLED_BY_DEV |
| MUT-02 | 研发基线 | 禁参列表移除 `cc` | KILLED | SURV | KILLED_BY_DEV |
| MUT-03 | 研发基线 | `aiQuery` `casefold()` 退化为 `lower()` | KILLED | SURV | KILLED_BY_DEV |
| MUT-04 | 研发基线 | `_output` 移除 `blockers` 去重 | KILLED | SURV | KILLED_BY_DEV |
| MUT-05 | QA-H1 | `plan_invite_batch` 删除 `blocked_emails` 历史邮箱判重 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-06 | QA-H1 | `blocked_emails` 改用 `store.email_key`（破坏 `hasContact=false` 历史） | KILLED | KILLED | KILLED_BY_DEV |
| MUT-07 | QA-H2 | `uncertain_history` 剔除 `InvitationStatus.SKIPPED` | KILLED | KILLED | KILLED_BY_DEV |
| MUT-08 | QA-H3 | 仅 `reason is None` 时隔离 `DUPLICATE`（重开孤立 `duplicate_email`） | KILLED | KILLED | KILLED_BY_DEV |
| MUT-09 | QA-Scope | `blocked_creators` 删除 `project_id` 隔离条件 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-10 | QA-Policy | `_policy_blocks` 仅遍历 `dict`（跳过嵌套 `list`） | KILLED | KILLED | KILLED_BY_DEV |
| MUT-11 | QA-Policy | `_policy_name` 删除 `NFKC` 规范化 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-12 | QA-Adapter | 跳过注入 `plan_invite_batch` 适配器的 store 交叉核对 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-13 | QA-Adapter | 跳过 `draft_negotiation` 适配器的 store 数量交叉核对 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-14 | QA-Limit | `unique_emails` 上限 `>200` → `>201` | KILLED | KILLED | KILLED_BY_DEV |
| MUT-15 | QA-Limit | 邀请行数上限 `>1000` → `>1001` | KILLED | KILLED | KILLED_BY_DEV |
| MUT-16 | QA-Limit | `_MAX_RETRY_SECONDS` `86_400` → `86_401` | KILLED | KILLED | KILLED_BY_DEV |
| MUT-17 | QA-Limit | `_MAX_THREAD_COUNT` `10_000` → `10_001` | KILLED | KILLED | KILLED_BY_DEV |
| MUT-18 | QA-Preview | 删除候选预览截断 `[:_MAX_CANDIDATE_IDS]` | KILLED | KILLED | KILLED_BY_DEV |
| MUT-19 | QA-Isolation | 删除 `run_scenario` 校验阶段 `Exception` 隔离捕获 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-20 | QA-H3 | 删除 `DUPLICATE` 的 `confirmed_mail` 共享邮箱独立确证豁免 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-21 | QA-Policy | `_policy_name` 删除 `Cf`（零宽字符）过滤 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-22 | QA-H1 | `_mailbox_key` 将本地部分小写化（违反 D26 保留大小写） | KILLED | KILLED | KILLED_BY_DEV |
| MUT-23 | QA-Adapter | `_screen_output` 跳过可信 store 字段交叉核对 | KILLED | KILLED | KILLED_BY_DEV |
| MUT-24 | QA-Masking | `_display_id` 删除内嵌敏感词根检查 | KILLED | KILLED | KILLED_BY_DEV |

---

## 七、研发 8 项旧测试调整的独立逐行审查结论

通过 AST 比对 `d3442d2` 与 `49f7e10` 的 `agent_bridge/test_agent_bridge.py`：原有 `141` 项单测全部保留（0 删除），新增 `25` 项（合计 `166` 项），调整 `8` 项。逐行审查结果：**全部 8 项调整均合理透明，无任何通过削弱断言、缩小覆盖或改坏输入来掩盖回归的情况（其中 3 项实质增强了断言力度）**。

| 编号 | 调整的旧测试方法 | 变更内容 | QA 独立审查结论 |
|---|---|---|---|
| 1 | `test_candidate_display_uses_rank_for_unsafe_ids_and_keeps_normal_codes` | 向 `self.store.creators` 写入对应候选以匹配新增的 P3 可信数据交叉核对 | **合理**：原断言零削弱 |
| 2 | `test_email_overflow_holds_every_row_but_preserves_analysis` | 向 `self.store` 补齐项目与 201 位达人服务端邮箱以通过 P3 交叉核对 | **合理**：原断言零削弱 |
| 3 | `test_opaque_ids_reach_the_adapter_unchanged_but_not_the_report` | 向 `self.store` 补齐模拟项目与报价线程以通过 P3 交叉核对 | **合理**：原断言零削弱 |
| 4 | `test_history_does_not_consume_another_creators_mailbox` | 去掉 `share_last=True`，使两位达人使用不同邮箱 | **合理**：H1 明确要求共享同邮箱时须排重；该测试目标本就是验证不消耗「另一达人独立邮箱」名额 |
| 5 | `test_known_batch_duplicates_and_skips_do_not_reserve_a_contact` | 将孤立 `duplicate` 达人 `0` 预期改为 `history_unverified`，并新增达人 `1` 验证 `unique_emails=1` | **合理且增强**：对齐 H3 同时新增了名额不受影响验证 |
| 6 | `test_partial_history_does_not_expose_or_invent_reason` | 无原因 `skipped` 的期望分类由 `需补信息` 改为 `需人确认` | **合理**：对齐 H2 及 `answer.md` Q2.2 冻结口径 |
| 7 | `test_unknown_structure_does_not_imply_a_write` | 深度嵌套测试键从 `email` 改为 `unrecognized`，并新增全角 `ｐｌａｔｆｏｒｍ` 反向用例 | **合理且增强**：深层 `email` 已升级为禁参；新增用例防止 NFKC 误放行 |
| 8 | `test_unverified_text_reasons_preserve_only_known_execution_status` | 将 `uncertain_history` 断言由仅 `failed`/`duplicate` 收紧为涵盖全部三类（含 `skipped`） | **合理且增强**：对齐 H2 严格校验 |

---

## 八、GitHub 公开访问、文件一致性与 P1 文档复验

1. **匿名公开访问与全量文件一致性**（证据：[qa7-baseline-and-public.log](../evidence/49f7e10-qa7-round-01/qa7-baseline-and-public.log)）：
   - 匿名访问 `https://github.com/Komorebi-GZM/creator-agent-bridge` → **`HTTP 200`**；
   - 匿名访问 `https://api.github.com/repos/Komorebi-GZM/creator-agent-bridge` → **`HTTP 200`**；
   - 匿名 `git -c credential.helper= clone --depth 1 --branch main` 取得 `HEAD = 49f7e10418084b5a19f8baef427938d1e01fe8a3`，与冻结 ZIP 解压目录执行 `diff -rq --exclude=.git` 输出完全为空（全量 10 文件含 `.gitignore` 与 9 个必交文件逐字节一致）。
   - `main` 全部 53 笔提交历史静态密钥扫描命中 **`0`**。
2. **默认运行与双副本确定性**（`-I -S`，两次间隔 2 秒）：
   - 结论数 `33`，异常数 `5`；
   - `report.md` SHA-256 = `443409c26fa203fce8080cdf35ef2c89c5b2cfe1a5bccbc1af10b87d0bb94d65`（根目录、`agent_bridge/`、两次独立运行、无参覆写 5 处逐字节一致）；
   - `errors.log` SHA-256 = `28547956c308ea302308a9f210ec1d549f44d5823c8afc755181f4a1dc62b972`（5 处逐字节一致）。
3. **P1 文档与代码契约核验**（证据：[qa7-p1-docs-audit.log](../evidence/49f7e10-qa7-round-01/qa7-p1-docs-audit.log)）：
   - 9/9 项全通过：4 份 Draft 2020-12 Schema 合法；`answer.md` 边界 A 与边界 B 期望输出与 `run_scenario()` / `summarize_invitations()` 实跑输出 100% 逐字段一致；README 筛选字典覆盖全部 `_SCREEN_CODES` 值；README 两段 Python 示例均从解压根目录直接运行通过；README 本人实跑声明诚实标注对应 `d3442d2`；Q4（1,499 渲染字符）与加分题（1,103 渲染字符）篇幅合规。

---

## 九、与 QA-6（`d3442d2`）原结论的差异

1. **QA-6 原放行结论的盲区复盘**：QA-6 当时在 `d3442d2` 上仅对 QA-5 六项做定向复测并给出「完全通过」，未系统性覆盖跨达人共享邮箱的 H1 历史绕过、未知 `skipped` 原因的 H2 资格恢复、孤立 `duplicate` 的 H3 缺少首行依据，以及伪造适配器返回与极端数值注入。本轮 `49f7e10` 已将上述 P0/P1/P3 全部修复闭环。
2. **规则演进记录**：QA-6 曾将孤立 `duplicate/duplicate_email` 与 `duplicate/duplicate_in_request` 视为不阻断的 `eligible`；`49f7e10` 依 H3 收紧为无独立 `queued`/`sent`/`drain_budget_exceeded` 确证时一律暂停为 `failed/history_unverified`（已记录于 [qa7-regression.log](../evidence/49f7e10-qa7-round-01/qa7-regression.log)）。
3. **新增细粒度发现**：QA-7 通过 229 项独立新用例额外识别出 1 项需用户决策的共享邮箱退订边界（`DEC-QA7-01`）与 4 项非阻断 P2/P3（`ISS-022`–`ISS-025`），其中 `ISS-022` 为 `49f7e10` 调整 `_prepare` 顺序引入的轻微分类回归（安全阻断仍 100% 有效）。

---

## 十、本轮仍然无法证明安全的领域（诚实披露）

1. **邮箱换绑或缓存缺失历史**：当前本地模拟缓存仅保存达人当前邮箱，无法还原历史发信后换绑前的旧邮箱（`H1-23`、`C30`）；真实生产接入须由平台服务端记录投递当时的邮箱快照并执行服务端级去重。
2. **启发式脱敏的固有限制**：`_display_id` 无法识别无规律随机高熵密钥或未列入正则的第三方凭据格式（如 `ISS-024` 检出的 4 类前缀/缩写）；真实生产应强制采用结构化不透明 UUID 作为外部业务 ID，避免将凭据混入标识符字段。
3. **离线模拟边界**：所有测试均基于本地虚构数据与本地 Mock，未接入真实 HTTPS 平台、真实 OAuth/Session 网关、真实并发竞态与网络重试抖动。
4. **跨渲染器 A4 分页差异**：Q4（1,499 渲染字符）与加分题（1,103 渲染字符）在常规 A4 排版下可稳妥落在一页内，但不同 Markdown/PDF 渲染引擎的字体与边距差异仍可能造成边缘换页。
5. **最终本人实跑与邮件格式**：`49f7e10` 尚未由提交人本人重新执行 README 命令并更新声明；邮件同一话题回复、主题格式与 12 月 28 日 09:00 截止时间仍须由投递人本人最终核实。
