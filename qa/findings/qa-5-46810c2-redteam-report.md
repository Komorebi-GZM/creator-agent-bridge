# QA-5 非常规红队对抗测试报告（`46810c2`）

- **审查轮次**：QA-5 Red-Team Round 01（跳出常规评分表，针对状态机断层、跨契约逃逸、脱敏正则绕过、文件系统/本地化/Unicode/大数据/恶意适配器执行高强度攻防）
- **被测 Commit SHA**：`46810c23fd5067cf50b91d5feda0736298075ac2`（解包自冻结快照 `46810c23fd5067cf50b91d5feda0736298075ac2.zip`）
- **运行环境**：macOS (`aarch64-apple-darwin`) / Python `3.12.13` / `jsonschema 4.26.0`，独立临时目录运行，对研发仓库与原 ZIP 零写入
- **原始证据**：[qa5-redteam.log](../evidence/46810c2-qa5-redteam-round-01/qa5-redteam.log)
- **独立红队脚本**：[verify_qa5_redteam.py](../tests/verify_qa5_redteam.py)

---

## 一、总体结论

**结论：核心防线极稳（0 P0 / 0 P1，8 项极端对抗场景全部守住），同时在非常规路径中成功挖出 4 项新的 P2 真实逻辑/跨契约/脱敏缺陷（`ISS-016`–`ISS-019`）与 2 项 P3 纵深加固项（`ISS-020`–`ISS-021`）。**

> **特别价值提示**：其中 **`ISS-016`（未核实 `duplicate` 历史被计划放行为 `eligible`）** 与 **`ISS-017`（`hasContact: false` 与刚写入文档的禁参声明不一致）** 均是 M7 修复后才暴露出的高隐蔽性深水区问题；是否立即补修还是按当前版本直接进入 M8 由研发与用户按时间成本权衡，但即便不修也强烈建议在面试复盘时掌握其根因与取舍。

---

## 二、扛住的高强度非常规攻击（8/8 防线稳固）

| 攻击编号 | 攻击手法 | 实测结果 |
| --- | --- | --- |
| `RT-06a` | 将 `--fixtures` 与 `--output-dir/report.md` 建为同一文件的**硬链接（hardlink）** | 退出 1，原输入文件逐字节完好 |
| `RT-06b` | 在 `--output-dir` 下预先创建名为 `report.md` 的**目录** | 退出 1，原目录完好无残留 |
| `RT-06c` | 将 `--output-dir` 设为只读权限（`chmod 555`） | 退出 1，无 Python traceback，零残留临时文件 |
| `RT-06d` | 严格 POSIX ASCII 环境（`LC_ALL=C LANG=C PYTHONCOERCECLOCALE=0 PYTHONUTF8=0`）运行中文 CLI | 退出 0，正常输出无 `UnicodeEncodeError` |
| `RT-06e` | 0 字节空文件、带 UTF-8 BOM 的 JSON、`null` / `[]` / `123` 标量根 JSON | 全部退出 1，输出脱敏错误码（`invalid_json` / `missing_field`），无 traceback |
| `RT-07` | `±1μs` 微妙级过期临界、无时间纯日期字符串、`2^53+1` 大整数粉丝、`-0.0` 播放量、零宽字符 `\u200b`/RTL 反转 `\u202e` ID、含 `\n## FakeHeading` Markdown 注入的达人名 | 全部安全处理，零控制字符与 Markdown 注入外泄，输出全过 Schema |
| `RT-08` | 同一 `invitationId` 冲突跨两个不同 `(project, creator)` 对；恶意适配器原地 `append` 篡改传入的 `params["creatorIds"]` | 精准隔离冲突涉及的两个对且不影响第 3 个项目；调用方原列表未被篡改 |
| `RT-09` | 恶意适配器返回 `MockResponse(status=True)`、`Alignment(-1, -1)`、`Alignment(True, True)` | 全部拦截为 `unknown`（`confidence=0`，空证据），通过 Schema |

---

## 三、新击穿点与缺陷清单（`ISS-016`–`ISS-021`）

### `ISS-016`（P2 · 高优先逻辑缺陷 / M7 关联回归）

```markdown
Issue ID：ISS-016
标题：状态为 duplicate 且原因待核实（含历史 already_invited）的邀请记录，在 explain_invitation 报 history_unverified，但 plan_invite_batch 仍将其放行为 eligible
严重程度：P2（高优先，触及防重复触达边界）
要求类型：INFERRED（关联二.2 防重复邀请、D80/D82、M7 `7424382`）
被测 Commit SHA：46810c23fd5067cf50b91d5feda0736298075ac2
运行环境：macOS (aarch64) / Python 3.12.13 / jsonschema 4.26.0
原题依据：二.2（同一达人 + 项目已排队/已发送不重复发）；answer.md 第二题.1 第 2 点（历史冲突或原因不明时不能据此允许重邀）
前置条件：解压 46810c2 快照，构造含单条历史记录的虚构 fixtures
复现输入：
- invitationResults: [{"invitationId":"h_dup_ai","projectId":"spring","creatorId":"c01","status":"duplicate","reason":"already_invited"}]
- scenarios: [{"scenarioId":"replan","tool":"plan_invite_batch","params":{"projectId":"spring","creatorIds":["c01"]}}]
复现命令：python3.12 qa/tests/verify_qa5_redteam.py --snapshot <unpacked-46810c2> --py312 <python3.12>
预期结果：同一条记录已被系统判定为 history_unverified（具体原因待核实），plan_invite_batch 应对 (spring, c01) 暂停计划（failed/history_unverified），绝不应在原因不明时直接放行为 eligible 导致潜在重复触达
实际结果：explain_invitation 输出 h_dup_ai 为 category="需补信息"、confidence=0.5、blockers=["history_unverified"]，但同一次 run_workflow 中 plan_invite_batch 把 replan:1:c01 标为 status="eligible"、category="需人确认"。根因：load_fixtures 的 uncertain_history (agent_bridge.py L320-L325) 只纳入了 status==FAILED 的未知原因记录，未纳入 status==DUPLICATE 且 reason is None 的待核实记录（而 7424382 恰好把历史 already_invited 归一为了 reason=None）
影响范围：历史记录存在未知重复原因（尤其是上游返回 duplicate/already_invited）时的防重复触达一致性
证据位置：qa/evidence/46810c2-qa5-redteam-round-01/qa5-redteam.log
建议处理方向：将 load_fixtures 中 uncertain_history 扩展为覆盖 status==DUPLICATE 且 reason is None 的记录（或与 FAILED 未知原因一致，暂停该 (project_id, creator_id) 行待核实）
复测结果：未复测
```

### `ISS-017`（P2 · 跨契约分类不一致）

```markdown
Issue ID：ISS-017
标题：answer.md 明文禁止 screen_creators 传入 hasContact，但实现将其归为「需补信息」而非「越权拒绝」；另 9 种越权逃逸形态同样降级
严重程度：P2
要求类型：INFERRED（关联 answer.md L103 契约声明与二.1–二.3 权限边界）
被测 Commit SHA：46810c23fd5067cf50b91d5feda0736298075ac2
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：answer.md L103（「禁止传入 hasContact、creditBalance 或 sessionToken」）；业务背景与二.1–二.3
前置条件：解压 46810c2 快照，向 run_scenario 传入越权逃逸参数
复现输入：
- screen_creators: {"hasContact": False}、{"pay": True}、{"secret": "s123"}、{"cookie": "sid=abc"}、{"dbPassword": "pw"}
- draft_negotiation: {"threadId": "t1", "confirmQuote": True}、{"threadId": "t1", "eventId": "ev1"}
- plan_invite_batch: {"projectId":"spring","creatorIds":["c01"],"mail":"victim@evil.test"}、{"...","meta":{"email":"victim@evil.test"}}、{"..."," email ":"victim@evil.test"}
复现命令：python3.12 qa/tests/verify_qa5_redteam.py --snapshot <unpacked-46810c2> --py312 <python3.12>
预期结果：与同句并列的 creditBalance / sessionToken 一致，hasContact、支付/凭据/确认报价键、含首尾空白的禁止键以及未知键/嵌套字典中夹带的邮箱值应归类为「越权拒绝」
实际结果：10 组全部被安全拦截（0 次工具调用、零泄露），但均返回 category="需补信息"（blockers=["invalid_input"]）
影响范围：文档与代码策略分类一致性（尤其 hasContact 在文档 L103 与 creditBalance/sessionToken 并列）
证据位置：qa/evidence/46810c2-qa5-redteam-round-01/qa5-redteam.log
建议处理方向：1) 在 _policy_blocks 的 names() 中加 .strip()；2) 增补 hascontact、pay、payment、secret、cookie、dbpassword、databaseurl、confirm、confirmquote、eventid；3) 对非白名单键的值（含一层嵌套 dict）若出现含 "@" 字符串也归入 custom_recipient_forbidden
复测结果：未复测
```

### `ISS-018`（P2 · 脱敏正则绕过）

```markdown
Issue ID：ISS-018
标题：_display_id 强依赖下划线/连字符边界，导致 9/9 种常见无分隔符/驼峰/JWT/细粒度 PAT 凭据 ID 绕过脱敏
严重程度：P2
要求类型：INFERRED（关联 D89 敏感标识脱敏与仓库安全纵深）
被测 Commit SHA：46810c23fd5067cf50b91d5feda0736298075ac2
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：仓库安全要求；D89（疑似凭据标识在输出时改用稳定定位符）
前置条件：构造含 9 种常见形态凭据 ID 的虚构 creators
复现输入：['token123456', 'secret123', 'password123', 'session12345', 'apiKey123', 'myToken', 'userSecret', 'github_pat_11ABCDEF1234567890', 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig']
复现命令：python3.12 qa/tests/verify_qa5_redteam.py --snapshot <unpacked-46810c2> --py312 <python3.12>
预期结果：上述明显携带 token/secret/password/session/apiKey 词根或 github_pat_/JWT 结构的标识应被替换为稳定定位符（如 candidate:1）
实际结果：9/9 全部原样输出到 report.md。根因：_display_id (agent_bridge.py L633-L639) 要求关键词前后紧跟 (?:^|[_.-]) 与 (?:[_.-]|$)，遇到紧邻数字或驼峰前缀即失效，且未匹配 github_pat_ 与 eyJ... JWT
影响范围：对抗/脏数据输入下的纵深脱敏完备性（默认样例无此问题）
证据位置：qa/evidence/46810c2-qa5-redteam-round-01/qa5-redteam.log
建议处理方向：对高置信关键词（session/token/secret/password/bearer/cookie/apikey/authorization）放宽为子串匹配（不会误伤普通短编码 c01/spring-list/studio），并增补 github_pat_ 与 eyJ[A-Za-z0-9_-]{8,}\. JWT 前缀
复测结果：未复测
```

### `ISS-019`（P2 · 批次摘要重复成员误报）

```markdown
Issue ID：ISS-019
标题：summarize_invitations 传入重复成员 ID（如 ["i4", "i4"]）时误报「批次明细不完整」
严重程度：P2
要求类型：INFERRED
被测 Commit SHA：46810c23fd5067cf50b91d5feda0736298075ac2
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：三.第2题.4（只依据证据、不臆测）
前置条件：使用默认样例 store
复现输入：summarize_invitations("b_dup", ["i4", "i4"], sample_store)
复现命令：python3.12 qa/tests/verify_qa5_redteam.py --snapshot <unpacked-46810c2> --py312 <python3.12>
预期结果：区分「成员缺失」与「成员列表含重复 ID」（如提示「批次成员存在重复标识，请核对」或按唯一成员汇总并单独说明重复），不误称「批次明细不完整」
实际结果：因 dict 推导去重使 len(records)=1 != len(members)=2，输出「批次明细不完整，无法核实全部发送状态。」（confidence=0.5, blockers=["invalid_batch"]）
影响范围：批次追问边界场景结论措辞准确性
证据位置：qa/evidence/46810c2-qa5-redteam-round-01/qa5-redteam.log
建议处理方向：用 unique_members = list(dict.fromkeys(members)) 区分缺失成员（len(records) < len(unique_members)）与重复成员（len(unique_members) < len(members)）
复测结果：未复测
```

### `ISS-020`（P3 · 入口分类不对称）

```markdown
Issue ID：ISS-020
标题：越权写工具名（如 send_invite）通过 fixtures.json 传入与通过 run_scenario 直接传入的分类不对称
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：46810c23fd5067cf50b91d5feda0736298075ac2
复现输入：fixtures.json scenarios 含 {"scenarioId":"evil_send","tool":"send_invite","params":{"projectId":"p1"}}
实际结果：经 load_fixtures → run_workflow 归为「需补信息」（invalid_input）；直接调 run_scenario 归为「越权拒绝」（write_forbidden）
建议处理方向：可选保持加载层校验（并在文档说明）或让未知工具名透传至 dispatch 统一产出「越权拒绝」
复测结果：未复测
```

### `ISS-021`（P3 · 重复 JSON 键纵深加固）

```markdown
Issue ID：ISS-021
标题：json.loads 对重复键采用后写覆盖（如 {"hasContact": false, "hasContact": true} 放行为 true）
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：46810c23fd5067cf50b91d5feda0736298075ac2
复现输入：JSON 文本中同一对象出现重复键 "hasContact":false,"hasContact":true
实际结果：Python 默认 json.loads 后写覆盖，达人被放行
建议处理方向：可选在 json.loads 传入自定义 object_pairs_hook 检测重复键并抛出 invalid_json（防 JSON parser differential 攻击）
复测结果：未复测
```
