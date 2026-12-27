# QA-2 正式独立黑盒验收报告 · 第三题命令行与工作流（`9100fbc`）

- **审查轮次**：QA-2 Round 01（正式主干交接验收）
- **被测 Commit SHA**：`9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e`（已核实 `creator-agent-bridge` 本地 `main` 与远端 `origin/main` 均指向该 SHA）
- **被测快照文件**：`9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e.zip`
  - **SHA-256 核验一致**：`9178d0c0718d6f42c4649c8c117be33ec2f76b00f48d379f1c3583316f0eb987`
- **验收范围**：第三题 `agent_bridge` 命令行工具、三项核心规则函数、可替换工具调用层、五类报告、JSON Lines 错误日志、异常隔离、确定性、双副本一致性、安全脱敏与 README 实测可复现性（第一、二题契约沿用 QA-1 `6bd2242`；第四题、加分题及最终 Public 公开性不在本轮范围）
- **运行环境**：macOS (`aarch64-apple-darwin`) / Python `3.12.13`（命令行与单测均在 `-I -S` 隔离标准库模式执行；跨契约 Schema 校验使用独立 `jsonschema 4.26.0`），从原 ZIP 解压至独立临时目录运行，对原始 ZIP 与研发仓库零写入
- **原始证据目录**：
  - [qa2-official-replay.log](../evidence/9100fbc-qa2-round-01/qa2-official-replay.log)
  - [dev-unit-tests.log](../evidence/9100fbc-qa2-round-01/dev-unit-tests.log)
  - [adversarial-tests.log](../evidence/9100fbc-qa2-round-01/adversarial-tests.log)
  - [git-audit.log](../evidence/9100fbc-qa2-round-01/git-audit.log)
- **QA 独立验证脚本**：[check_delivery_gates.py](../tests/check_delivery_gates.py) · [verify_qa2_adversarial.py](../tests/verify_qa2_adversarial.py)

---

## 一、总体结论

**结论：有条件通过（0 P0 / 0 P1 阻断项，满足进入 M6 条件；建议在 M7 评估并收口 4 项 P2 边界缺陷）**。

### 1. 官方交接核验与交付门禁（全通过）
- **ZIP 摘要与主干同步**：快照 ZIP SHA-256 与交接单 `QA-2.md` 逐字一致；`creator-agent-bridge` 本地 `main` 与 GitHub Private `origin/main` 均指向 `9100fbca6300cb7a60cb8f1030f60e3a3cc6e79e`。
- **固定目录与双副本一致**：原题 9 个固定路径文件全部存在；独立两临时目录（间隔 ≥2 秒）运行结果、包内根目录副本、`agent_bridge/` 副本以及无参数覆写运行结果，四者逐字节完全一致：
  - `report.md` SHA-256：`1f1400741891754f0e857978f57152e345654058e086d07744b27a1ed3275298`
  - `errors.log` SHA-256：`28547956c308ea302308a9f210ec1d549f44d5823c8afc755181f4a1dc62b972`
- **隔离标准库单测**：`python3.12 -I -S -m unittest discover -s agent_bridge -p 'test_*.py' -v` 在解压快照中实跑 **113/113 通过**（`1.156s`，远超原题 `≥6` 下限）。
- **安全与历史扫描**：快照文本与 22 笔完整 Git 历史 diff 未检出 `.env`、私钥或硬编码凭据；上游 `rawBody` 注入模拟 SQL DSN / `sk-` / `ghp_` 全部被隔离，零泄露。
- **跨文档 Schema 一致性**：默认 33 条结论及 QA 对抗构造的 201 邮箱超限（206 条）、1001 行拒绝、401/403/429/500/截断 JSON、适配器异常、批次摘要等全部结构化输出，**100% 通过 `answer.md` 的 Draft 2020-12 `agent_output` Schema**。

### 2. 对 `QA-2.md` 四项核心假设的独立黑盒实测结果
1. **单品牌缓存与禁止越权**：已验证 `plan_invite_batch` 不接受/不输出自定义邮箱、`filter_creators` 与 `check_negotiation_items` 保持输入不可变且无写副作用；但针对禁止参数命名变体与超 1000 行夹带邮箱检出分类降级问题（见 `ISS-005`）。
2. **有序重复行、两级上限与历史隔离**：已验证 `1000 行压缩为 150 唯一邮箱`、`200 唯一邮箱 + 重复/无邮箱/hasContact=false/已邀请`、`201 唯一邮箱全批暂停`、`1001 行整批拒绝`、精确到期 `referenceTime == expiresAt`、D26 邮箱规范化（域名小写、本地部分保留大小写）以及 D80/D81/D82 损坏历史按达人/项目精确隔离；`summarize_invitations` 局部文案存在偏差（见 `ISS-006`）。
3. **调用次数纪律、故障隔离与日志语义**：已验证预检拒绝时适配器调用 **0 次**、`429` 故障时恰好调用 **1 次**（不静默重试或回退）、四类故障隔离后 `quote-ready` 仍正常生成草稿、零错误输入生成 **0 字节 `errors.log`** 且报告保留全部 5 个分类标题；`i5`（`failed/drain_budget_exceeded`）明确提示「需重试，由服务端下轮处理，请勿重建邀请」，`skipped`/`duplicate` 零「已发送」误报。
4. **退出码（0/1/2）与文件/流安全**：已验证 `--help`（退出 0、不写文件）、含敏感金丝雀的未知参数（退出 2、不写文件、不回显参数）、`--fixtures` 缺 `--output-dir`（退出 2）、输入与输出同文件（退出 1、原输入完好）、输出目录或目标文件为符号链接（退出 1、目标完好）、普通文件占据 `--output-dir`（退出 1、原文件完好）、无效 UTF-8 / 目录输入 / 循环符号链接（退出 1、输出可写时用「本次运行失败」替换旧报告且不污染默认目录、不泄露原始损坏 JSON）。

---

## 二、问题与改进清单（区分题面违反 / 推导缺陷 / 可选改进）

> 注：与预合入轮次（[qa-2-9100fbc-premerge-report.md](./qa-2-9100fbc-premerge-report.md)）一致，本正式轮次基于官方交接 ZIP 全部复现确认，编号保持连续（`ISS-005`–`ISS-010`）。

| Issue ID | 严重程度 | 要求类型 | 摘要 | 影响 |
| --- | --- | --- | --- | --- |
| `ISS-005` | **P2** | `INFERRED`（关联 D84 / 二.1–二.3） | 禁止参数命名变体（如 `customEmail`、`recipient_email`、`Email`、`thread_version`、`idempotency_key`、`creditBalance`、`sessionToken`、`api_key`）及 1001 行夹带邮箱虽已安全拦截且零泄露，但分类由「越权拒绝」降级为「需补信息」 | 越权意图分类一致性下降 |
| `ISS-006` | **P2** | `INFERRED`（关联二.2 状态语义） | `summarize_invitations` 对纯跳过批次（`["i1","i6"]`）或纯 `drain_budget_exceeded` 批次（`["i5"]`）硬编码输出「没有全部发出，不能据此判断原邀请是否送达。」——前者误提不存在的「原邀请」，后者结论未体现预算耗尽/需重试（仅 `recommended_next_action` 体现） | 批次追问结论语义精度不足 |
| `ISS-007` | **P2** | `INFERRED`（关联 D89 脱敏边界） | `_display_id` 未屏蔽 AWS `AKIA...` 与 Slack `xoxb-...` 形态凭据 ID（已正确屏蔽 `sk-` / `ghp_`） | 纵深脱敏覆盖不完整 |
| `ISS-008` | **P2** | `INFERRED`（关联三.第3题 JSON 隔离） | `dispatch` 对 `mockResponse.rawBody` 使用默认 `json.loads`，导致非 RFC 8259 JSON `"NaN"` 被归类为 `unknown` 而非 `invalid_json` | 非标准 JSON 响应异常分类偏差 |
| `ISS-009` | **P3** | `OPTIONAL` | 代码中「预留真实 HTTPS 替换位」仅有一行注释，无显式 `HttpsTools` 占位类或模块级 `call_tool` 入口 | 评阅人静态读码直观度一般 |
| `ISS-010` | **P3** | `OPTIONAL` | 两处轻微记录不对称：201 邮箱超限不入 `errors.log`（1001 行入 `row_limit`）；`serverContacts` 非字符串邮箱（如 `12345`）静默转空而不记 `FixtureIssue` | 文档口径解释与脏数据可观测性 |

### 详细复现记录（节选关键证据索引，完整模板同 `qa-2-9100fbc-premerge-report.md`）

1. **`ISS-005`（P2 / `INFERRED`）**
   - **原题依据**：二.2 请求体邮箱一律不采信；二.3 `draft_negotiation` 禁收写操作参数；二.1 禁客户端覆写余额；D84。
   - **复现命令**：`python3.12 qa/tests/verify_qa2_adversarial.py --snapshot <unpacked-9100fbc> --py312 <python3.12>`
   - **实际结果**：10 组变体全部返回 `category="需补信息"`（`blockers=["invalid_input"]` 或 `["row_limit"]`），未泄露邮箱/凭据。
   - **根因线索**：`agent_bridge.py` `_policy_blocks`（L718–L765）使用大小写敏感的精确键名集合，且嵌套邮箱检测前置 `len(ids) <= 1000`。
   - **证据**：[adversarial-tests.log](../evidence/9100fbc-qa2-round-01/adversarial-tests.log)。
2. **`ISS-006`（P2 / `INFERRED`）**
   - **原题依据**：二.2 合作邀请状态语义区分（`skipped` / `duplicate` / `failed/drain_budget_exceeded`）。
   - **复现输入**：`summarize_invitations("batch_skip", ["i1", "i6"], store)` 与 `summarize_invitations("batch_drain", ["i5"], store)`。
   - **实际结果**：两者 `conclusion` 均为 `"没有全部发出，不能据此判断原邀请是否送达。"`。
   - **证据**：[adversarial-tests.log](../evidence/9100fbc-qa2-round-01/adversarial-tests.log)。
3. **`ISS-007`（P2 / `INFERRED`）**
   - **复现输入**：`creatorId="AKIAIOSFODNN7EXAMPLE"` 与 `"xoxb-1234567890-secretcanary"`。
   - **实际结果**：未触发 `_display_id` 替换，原样出现在 `report.md`。
   - **证据**：[adversarial-tests.log](../evidence/9100fbc-qa2-round-01/adversarial-tests.log)。
4. **`ISS-008`（P2 / `INFERRED`）**
   - **复现输入**：`mockResponses` 中 `{"responseId":"rnan","status":200,"rawBody":"NaN"}`。
   - **实际结果**：`errors.log` 记为 `reason="unknown"` 而非 `invalid_json`（建议在 `json.loads` 中传入 `parse_constant` 拒绝非标准常量）。
   - **证据**：[adversarial-tests.log](../evidence/9100fbc-qa2-round-01/adversarial-tests.log)。
5. **`ISS-009` / `ISS-010`（P3 / `OPTIONAL`）**
   - 属工程清晰度与文档说明建议，均不构成题面违反，详见 [adversarial-tests.log](../evidence/9100fbc-qa2-round-01/adversarial-tests.log)。

---

## 三、题面歧义与工程权衡观察（非缺陷）

1. **达人名称含 `@` 被整行隔离（`AMBIGUOUS`）**：`_creator` 拒绝任何包含 `@` 的 `name`（例如真实 TikTok handle `@studio_juniper` 会触发 `invalid_input` 被隔离）。该策略与 `answer.md` 严禁输出 `@` 的脱敏设计一致，但在面向真实社媒数据时属于强假设，建议在第 4 题说明或面试备答。
2. **`failed/drain_budget_exceeded` 挂在 `可推进` 分组（沿用 QA-1 提示）**：`report.md` 实测已明确写出「投递预算耗尽，本轮失败」与「需重试，由服务端下轮处理，请勿重建邀请」，不违反原题红线；第 4 题建议补充一句解释「分类表达下一步动作、结论保真业务事实」。

---

## 四、本轮未验收项（单列）

1. **第 4 题交付说明**（一页纸交付说明、Claude Code / n8n 接入骨架、凭据与退避/重试归属、人审动作清单、≥5 项真实自查记录、基于真实提交的自查自修闭环、线上误报事故同步消息）——待 M6 产出后在 QA-3 验收。
2. **加分题**（≤1 页第一版产品规划，4 维度）——待 M6 产出后在 QA-3 验收。
3. **最终公开性与邮件交付**（`REQ-DEL-001` / `REQ-DEL-006` / `REQ-DEL-007`）：目前 `https://github.com/Komorebi-GZM/creator-agent-bridge` 匿名访问实测返回 **`404`（Private）**，符合 M8 前保持私有的约定；最终发邮件前须转 Public 并复验匿名 `200 OK`，且由提交人本人完成实跑核对与作者邮箱确认。
