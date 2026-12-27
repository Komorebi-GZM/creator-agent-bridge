# QA-4 正式独立回归与最终验收报告（`46810c2`）

- **审查轮次**：QA-4 Round 01（M7 缺陷闭环复测 + 6 项工程加固红队核验 + 整卷终检）
- **被测 Commit SHA**：`46810c23fd5067cf50b91d5feda0736298075ac2`（已核实 `creator-agent-bridge` 本地 `main` 与远端 `origin/main` 均指向该 SHA；`46810c2` 仅改文档，最终代码与报告版本为 `f8bec6b`）
- **被测快照文件**：`46810c23fd5067cf50b91d5feda0736298075ac2.zip`
  - **SHA-256 核验一致**：`8177dc4f742322d40a90c5204bb8cfe98beb803b0ceca51929ab6075b7280f44`
- **运行环境**：macOS (`aarch64-apple-darwin`) / Python `3.12.13`（命令行与单测均在 `-I -S` 隔离标准库模式执行；Schema 校验使用独立 `jsonschema 4.26.0` Draft 2020-12），全程在独立临时目录解压运行，未修改原 ZIP 与任何研发仓库
- **原始证据目录**：
  - [qa4-replay-and-gates.log](../evidence/46810c2-qa4-round-01/qa4-replay-and-gates.log)
  - [dev-unit-tests.log](../evidence/46810c2-qa4-round-01/dev-unit-tests.log)
  - [qa4-regression-tests.log](../evidence/46810c2-qa4-round-01/qa4-regression-tests.log)
  - [git-audit.log](../evidence/46810c2-qa4-round-01/git-audit.log)
- **QA 独立验证脚本**：[check_delivery_gates.py](../tests/check_delivery_gates.py) · [verify_qa4_regression.py](../tests/verify_qa4_regression.py)

---

## 一、总体结论

**结论：通过（QA-4 独立复测通过，0 P0 / 0 P1 / 0 未关闭 P2，具备进入 M8 最终公开交付条件）**。

1. **快照、双副本与隔离单测全通过**：
   - ZIP 校验和与交接单逐字一致；9 个原题固定文件齐全。
   - `python3.12 -I -S` 间隔 2 秒连跑两次输出、包内根目录副本、`agent_bridge/` 副本与无参覆写运行四者逐字节完全一致：
     - `report.md` SHA-256：`443409c26fa203fce8080cdf35ef2c89c5b2cfe1a5bccbc1af10b87d0bb94d65`
     - `errors.log` SHA-256：`28547956c308ea302308a9f210ec1d549f44d5823c8afc755181f4a1dc62b972`
   - 隔离标准库单测 **129/129 通过**（`1.220s`）；默认 33 条结论 100% 通过更新后的 Draft 2020-12 `agent_output` Schema；`agent_bridge/README.md` 两参数替换工具示例在解压根目录实跑通过（输出 `匹配 3 位可联系达人。按播放量排序的候选标识为 c11、c12、c13。`）。
   - 全量 **37 笔 Git 提交**历史密钥扫描零告警，`git diff --check` 零空白异常，提交遵循 Conventional Commits 且真实演进脉络清晰。
2. **前序 QA-1/2/3 全部 14 项反馈均已闭环**：13 项完全复测通过关闭，1 项（`ISS-005` 第 10 组超 1000 行尾行夹带 `@`）按已确认口径差异关闭（原 9 组 + 额外 5 组变体全部转为 `越权拒绝`，第 10 组 `row_limit` 零调用零泄露）。
3. **M7 六项研发加固（`M7-01`–`M7-06`）全部通过独立红队复测**。

---

## 二、QA-1 / QA-2 / QA-3 原编号逐项复测表（版本 `46810c2`）

| 原编号 | 原等级 | 修复 SHA | 独立复测动作与关键实测结果 | 证据位置 | 复测状态 |
| --- | --- | --- | --- | --- | --- |
| `ISS-001` | P2 | `f8bec6b` / `46810c2` | 校验用例 B 期望输出通过 `agent_output` Schema，`conclusion` 已改为「本批未发出新邀请……」，消除部分发送歧义 | `qa4-regression-tests.log` | **复测通过** |
| `ISS-002` | P2 | `7424382` | 校验 Schema 与运行时：429 + `retry_after=0/15` 在 `http_status` 后追加 `tool/retry_after`；`None`/`-1`/`True` 及 401/403 不追加；`invitation/already_invited` 被 Schema 拒绝，历史出现该值保留 `duplicate`（`confidence=0.5`, `history_unverified`）；`plan/already_invited` 仍正常生效；`report.md` `busy` 已含 `tool[busy].retry_after=15` | `qa4-regression-tests.log` | **复测通过** |
| `ISS-003` | P3 | `46810c2` | 第 1 题.3 第 9 行改为「业务背景、二.1 服务端账本及仓库安全要求」；`screen_creators` 正文补注禁参 `hasContact`/`creditBalance`/`sessionToken` | `qa4-regression-tests.log` | **复测通过** |
| `ISS-005` | P2 | `dfbffce` / `f755dd6` | 原 9 组禁参变体 + 新增连字符/顶层混合共 **14 组**均拦截为 `越权拒绝`（0 次调用、零泄露）；**第 10 组（1001 行尾行夹带 `@`）**按原题二.2 与 D109 保留 `row_limit` 优先（不扫描尾行、0 次调用、零泄露） | `qa4-regression-tests.log` | **通过（含 1 项已确认口径差异）** |
| `ISS-006` | P2 | `f8bec6b` | 实测 `summarize_invitations` 5 组场景：`i1+i2`（未发新邀请+原邀请）、`i1+i6`（纯跳过不提原邀请）、`i5`（结论含预算耗尽与重试且不提原邀请）、`i3+i4+i5`（混合状态提重试与送达未知）、`i1+缺失成员`（`confidence=0.5`, `invalid_batch`），全部通过 Schema | `qa4-regression-tests.log` | **复测通过** |
| `ISS-007` | P2 | `f755dd6` | 注入 `AKIA...`、`ASIA...`、`xoxb-...`、`xoxp-...`、`sk-...`、`ghp_...` 均在报告、结构化输出与日志中替换为稳定定位符（另注：新探测的 `github_pat_...` 未屏蔽，记入可选观察，非阻断） | `qa4-regression-tests.log` | **复测通过** |
| `ISS-008` | P2 | `34b62af` | `mockResponse.rawBody` 含 `NaN`/`Infinity`/`-Infinity` 均隔离记为 `invalid_json` 且后续场景继续；顶层文件含 `NaN` 退出 1 并记 `invalid_json`；含 `"NaN"` 的字符串达人名不受误伤 | `qa4-regression-tests.log` | **复测通过** |
| `ISS-009` | P3 | `46810c2` | `agent_bridge/README.md` 已补充可独立运行的 Python 3.12 两参数 `call_tool(tool_name, params)` 替换示例，QA 在解压快照根目录实跑通过，无空类无联网 | `qa4-replay-and-gates.log` | **复测通过** |
| `ISS-010` | P3 | `a3df36c` / `46810c2` | `serverContacts` 非字符串邮箱（`12345`、含敏感词 `dict`）记脱敏 `invalid_input`（零原始值泄露）且计划行标 `no_email`；201 邮箱超限保留逐行分析不入日志，1001 行记 `row_limit`；三者已在 README 明示 | `qa4-regression-tests.log` | **复测通过** |
| `ISS-011` | P2 | `46810c2` | 第 1 题.3 第 8 行已同步「或正等待服务端重试的邀请」，与第 2 题和第 3 题完全一致 | `qa4-regression-tests.log` | **复测通过** |
| `ISS-012` | P2 | `46810c2` | 第 4 题已替换为精简结构字段示意块（Claude Code `SKILL.md` / MCP `mcpServers.brand` & `tools[]` / n8n `HTTP Request` + `fullResponse`/`neverError`/`retryOnFail`/`onError`），零凭据，明确客户端许可不能代替平台授权 | `qa4-regression-tests.log` | **复测通过** |
| `ISS-013` | P3 | `46810c2` | 上线演练同步消息已显式写出「本轮投递预算耗尽，待服务端下轮重试，不能认定已送达」，时间点/判断/方案齐备 | `qa4-regression-tests.log` | **复测通过** |
| `ISS-014` | P3 | `46810c2` | 第 4 题已标注「（二.1，保守假设）」，与第 1 题.3 保持 D60 规则/假设严格区分 | `qa4-regression-tests.log` | **复测通过** |
| `ISS-015` | P3 | `46810c2` | 加分题已补充试点前量化推广门槛（中位用时至少缩短 25%、整体误报率与未完成任务数不增、误报已发/建议重复触达等严重错误为零）并明示「尚无实测结果」 | `qa4-regression-tests.log` | **复测通过** |

---

## 三、M7 六项工程加固独立红队复测表（版本 `46810c2`）

| 项目 | 修复 SHA | 独立对抗用例与结果 | 复测状态 |
| --- | --- | --- | --- |
| `M7-01` | `f63b32d` | 构造 401/403/429 携带畸形 `retryAfter`（`99`/`-5`/`"abc"`）与非字符串 `rawBody`（`dict`/`list`），验证不被误隔离，401/403 不发 `retry_after`，429 无效秒数转人工且仅调用 1 次、零正文泄露 | **通过** |
| `M7-02` | `dfbffce` | 向 `Access` 传入非布尔真值（`allowed="yes"`、`paid=1`、`authorized="true"`、`sufficient_balance=1`），均在调用前拒绝（0 次调用、`confidence=0`、通过 Schema） | **通过** |
| `M7-03` | `9342602` | 注入恶意外置适配器返回重复 `creatorId`、错平台、错排序、低于阈值候选，以及重复标记同一达人为 `eligible` 的 `InvitePlan`，全部被捕获为 `unknown`（`confidence=0`），不污染结果 | **通过** |
| `M7-04` | `34b62af` | 顶层文件与 `mockResponse` 分别注入 `NaN`/`Infinity`/`-Infinity`，前者整批退出 1 记 `invalid_json`，后者仅隔离当前场景；达人名称含 `"NaN Infinity Studio"` 正常通过关键词检索 | **通过** |
| `M7-05` | `0776958` | 历史未知原因（`mystery_timeout`）保留 `failed` 事实与 `confidence=0.5`；整项目损坏历史暂停返回 `confidence=0` 与空证据，不捏造 `tool/invalid_input` | **通过** |
| `M7-06` | `f890901` | 200 个有效邮箱旁叠加 8 种畸形/非字符串地址（空点段、前导点、多地址、引号、非 ASCII、超 64 位本地部分、整数、字典）仍保持 200；叠加 `+tag` 与域名大小写变体精确计为 201 并触发 `email_limit`，全输出零邮箱泄露 | **通过** |

---

## 四、口径差异、新增可选观察与未验项（单列）

### 1. 已对齐的口径差异（非缺陷）
- **`ISS-005` 第 10 组（1001 行尾行夹带 `@`）**：按原题二.2「输入超 1000 行直接拒绝」与 D109，系统直接返回 `row_limit`（不遍历尾行、0 次调用、零泄露）；同时顶层同时携带非法键（如 `email` + 1001 行）仍返回 `越权拒绝`。QA 认可该取舍，分类与安全拦截均已分别记录并验证。

### 2. 新增微弱可选观察（不阻断交付）
- **`_display_id` 细粒度 PAT 探测（P3 / 仅记录）**：新注入的 AWS `AKIA`/`ASIA`、Slack `xoxb`/`xoxp`、`sk-`、`ghp_` 均已屏蔽；若输入细粒度 GitHub PAT 形态 `github_pat_11ABCDEF...` 尚未被正则匹配（默认样例无此数据，非必需改动，仅作安全纵深记录）。

### 3. 本轮未验收项（留待 M8 交付前最终门禁）
1. **跨排版引擎 A4 分页实测**：离线 QA 仅核算渲染字符密度（第 4 题含 7 行结构示意块共 `1,497` 非空白字符，加分题 `1,103` 非空白字符）；研发侧已按 A4 11pt 18mm 试排确认各一页，不同 Markdown 渲染器分页未由 QA 逐一实测。
2. **外部文档链接在线可达性**：第 4 题 7 条外部 URL 离线 QA 未联网验证（研发提交说明已核对）。
3. **M8 公开交付三项红线**：
   - `https://github.com/Komorebi-GZM/creator-agent-bridge` 当前匿名访问实测仍为 **`404`（Private）**，交付发信前必须切换为 **Public** 并由 QA 复验匿名 `200 OK`；
   - 作者邮箱（与投递邮箱一致性、公开后可见性）由本人最终确认；
   - 提交人本人独立运行命令核对结果并按原题邮件格式（同一话题回复、主题与两行声明正文）投递。
