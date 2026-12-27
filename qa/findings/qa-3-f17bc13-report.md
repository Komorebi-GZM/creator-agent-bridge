# QA-3 正式整卷独立验收报告（`f17bc13`）

- **审查轮次**：QA-3 Round 01（整卷验收：第 1–4 题 + 加分题 + 跨产物一致性 + 真实自查自修溯源）
- **被测 Commit SHA**：`f17bc13099fa8eaa126edfad4a17ff2eab18b1f3`（已核实 `creator-agent-bridge` 本地 `main` 与远端 `origin/main` 均指向该 SHA）
- **被测快照文件**：`f17bc13099fa8eaa126edfad4a17ff2eab18b1f3.zip`
  - **SHA-256 核验一致**：`a0ddb49a8f758369de1f4c09e2af25968f074965f7981f5a405eea5ddc66a5c4`
- **相对 QA-2（`9100fbc`）变更范围**：只读 `git diff --stat 9100fbc..f17bc13` 确认仅 `answer.md` 变更（+63/-2 行：增补第二题邀请历史/重试排重说明，新增第四题与加分题）；四份 JSON Schema、两组边界用例、第三题代码/测试/fixtures/README/report.md/errors.log 零改动
- **运行环境**：macOS (`aarch64-apple-darwin`) / Python `3.12.13`（CLI 与单测均为 `-I -S` 隔离标准库模式；Schema 回归校验使用 `jsonschema 4.26.0`），全程在独立临时目录解压执行，对原 ZIP 与研发仓库零写入
- **原始证据目录**：
  - [qa3-replay-and-gates.log](../evidence/f17bc13-qa3-round-01/qa3-replay-and-gates.log)
  - [dev-unit-tests.log](../evidence/f17bc13-qa3-round-01/dev-unit-tests.log)
  - [qa3-full-exam-audit.log](../evidence/f17bc13-qa3-round-01/qa3-full-exam-audit.log)
  - [qa3-selffix-git-verify.log](../evidence/f17bc13-qa3-round-01/qa3-selffix-git-verify.log)
- **QA 独立验证脚本**：[check_delivery_gates.py](../tests/check_delivery_gates.py) · [verify_qa1_contracts.py](../tests/verify_qa1_contracts.py) · [verify_qa3_full_exam.py](../tests/verify_qa3_full_exam.py)

---

## 一、总体结论

**结论：有条件通过（0 P0 / 0 P1 阻断项，所有原题必答内容齐备且自查自修历史真实可证；建议进入 M7 统一收口 QA-1/QA-2/QA-3 的 P2 项后再执行 M8 公开交付）**。

### 核心实测通过项
1. **快照、门禁与回归全通过**：ZIP 校验和一致；固定 9 文件齐备；两独立目录（间隔 2s）与包内两套副本逐字节一致；`-I -S` 隔离单测 **113/113 通过**（`1.245s`）；25 笔完整 Git 历史密钥扫描零告警，`git diff --check` 零空白异常；第 1、2 题 66 组 Schema 对抗用例回归全通过；`answer.md` 与 `agent_bridge/README.md` 全部相对链接可正确解析。
2. **第 2 题新增口径与代码一致**：`25de30c` 新增的「损坏历史按可定位范围暂停（行/达人跨项目/项目/全局）」与「`failed/drain_budget_exceeded` 等待服务端重试纳入计划排重」均与 `agent_bridge.py` 实测行为一致。
3. **第 4 题必答要素完整且全部自查实测复现**：
   - 覆盖输入/输出契约与配置项、失败重试与人工升级、Claude Code（Skill/MCP）与 n8n（HTTP Request + Switch + Wait + 错误/兜底输出）设计要点（零凭据）、Agent 禁存凭据/密钥理由、`429`（调用方按 `Retry-After`）与 `drain_budget_exceeded`（服务端每 15s/5 条/30s 预算下轮重试）触发归属、四类人审动作清单、5 项自查记录、自查自修与上线演练同步消息。
   - QA 独立重做了全部 5 项自查（113 单测、33 结论/5 异常、`cmp` 双目录+双副本、5 行 `errors.log` + `quote-ready`、`spring-list` 9 行/3 邮箱/第 4 行 `no_email`、`i5` 保留失败并提示服务端重试）以及「截断输入 → 退出 1 刷新失败报告 → 恢复原输入逐字节还原」流程，全部吻合。
4. **第 4 题「自查自修」经独立 Git 历史实证 100% 真实（`REQ-Q4-006` 诚信红线通过）**：
   - 虽快照 ZIP 不含 `.git`，QA 通过只读读取答卷仓库分别导出 `3cf4e34` 与 `d2c975f` 至独立临时目录，并将 `d2c975f` 的回归测试 `test_fatal_input_errors_replace_stale_results_without_exposing_input` 注入 `3cf4e34` 实跑：
   - 在 `3cf4e34` 上 **7/7 个子例全部失败**（`FAILED (failures=7)`，证实旧成功报告 `OLD_SUCCESS` 残留且 `input_unreadable` 暴露 traceback）；
   - 在 `d2c975f` 上 **全部通过**（`OK`）。
   - 该自修闭环与 Q4 正文陈述「同一回归的 7 个子例由失败转为通过」完全一致，无任何伪造或夸大，面试可稳健溯源。
5. **加分题四维度扎实、篇幅克制**：1,057 渲染字符、18 非空行（稳妥控制在 1 页以内），清晰覆盖品牌运营/商务痛点与移动办公场景、三档优先级与明确不做边界、可证伪的 6 人两周交叉盲审试点方案（中位用时 + 状态误报率）以及误信/越权两大信任风险与停机止损条件。

---

## 二、QA-3 新增问题与建议清单（`f17bc13`）

### `ISS-011`（P2）

```markdown
Issue ID：ISS-011
标题：第 1 题权限清单第 8 行与第 2 题新增「等待服务端重试排重」口径轻微失步
严重程度：P2
要求类型：INFERRED（跨题口径一致性 `REQ-INF-001`）
被测 Commit SHA：f17bc13099fa8eaa126edfad4a17ff2eab18b1f3
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：二.2 合作邀请；跨题口径一致性要求
前置条件：解压 f17bc13 快照，对比 answer.md 第 1 题.3 第 8 行与第 2 题.1 plan_invite_batch 第 4 点
复现输入：
- 第 1 题.3 第 8 行：「不绕过批量限制或重复创建已排队、已发送的邀请。」
- 第 2 题.1 第 4 点（25de30c 新增）：「已有邀请包括已入队、已发送，以及本轮 failed/drain_budget_exceeded、正等待服务端重试的记录。」
复现命令：python3.12 qa/tests/verify_qa3_full_exam.py --snapshot <unpacked-f17bc13> --py312 <python3.12>
预期结果：第 1 题与第 2 题对「不可重复创建邀请」的覆盖范围口径完全一致
实际结果：第 1 题未同步提及等待服务端重试的 drain_budget_exceeded 记录（qa3-full-exam-audit.log 检出 OBS-CROSS-Q1-Q2-RETRY-DEDUP）
影响范围：跨题文档一致性
证据位置：qa/evidence/f17bc13-qa3-round-01/qa3-full-exam-audit.log
建议处理方向：在第 1 题.3 第 8 行补入「或正等待服务端重试的」半句即可与第 2 题及第 3 题代码完全对齐
复测结果：未复测
```

### `ISS-012`（P2）

```markdown
Issue ID：ISS-012
标题：第 4 题 Claude Code 与 n8n 接入骨架仅以两句中文列表呈现，缺少结构化字段骨架块
严重程度：P2
要求类型：INFERRED（原题三.第4题「接入骨架（只写结构字段，不写凭据）」）
被测 Commit SHA：f17bc13099fa8eaa126edfad4a17ff2eab18b1f3
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：三.第4题（Claude Code（skill / MCP）与 n8n（HTTP 节点 + 错误处理）接入骨架（只写结构字段，不写凭据））
前置条件：审阅 answer.md 第 4 题「运行入口与接入设计」
复现输入：answer.md L318-L319（全文 Q4 含 0 个代码块）
复现命令：python3.12 qa/tests/verify_qa3_full_exam.py --snapshot <unpacked-f17bc13> --py312 <python3.12>
预期结果：除文字说明外，以极简结构化字段骨架清晰标出关键配置字段（如 SKILL.md frontmatter + MCP server/tool 字段；n8n HTTP Request / Switch / Wait / onError 节点字段），且零凭据
实际结果：当前仅用两行高密度中文段落描述了节点与选项名，零代码块，评阅人快速扫读时不如结构化骨架直观；且缺少 MCP 服务接入字段（如 transport/url）与 n8n 错误路由字段名（qa3-full-exam-audit.log 检出 OBS-Q4-SKELETON-FORMAT）
影响范围：第 4 题评分点直观呈现度（同时注意当前 Q4 已达 1,398 渲染字符，接近 A4 单页上限）
证据位置：qa/evidence/f17bc13-qa3-round-01/qa3-full-exam-audit.log
建议处理方向：评估将两段接入说明转为极精简的 8–10 行双列/紧凑 YAML/JSON 字段骨架（只写结构字段名，严禁凭据），并微调上文冗余句以保证 A4 一页纸不溢出
复测结果：未复测
```

### `ISS-013`（P3）

```markdown
Issue ID：ISS-013
标题：第 4 题上线演练同步消息未显式写明 drain_budget_exceeded 属「待服务端下轮重试、非永久失败且未送达」
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：f17bc13099fa8eaa126edfad4a17ff2eab18b1f3
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：三.第4题（若上线当天大量把 drain_budget_exceeded 误报成「永久失败」，写一条给负责人的同步消息（含时间点、判断和方案））
前置条件：审阅 answer.md L337
复现输入：「10:05 大量预算耗尽记录显示「永久失败」，初判状态映射有误。请暂停相关提示并通知运营勿补发。我会核对投递队列，回滚错误映射，抽查下一轮重试，10:30 回报影响范围和复验结果。」
复现命令：python3.12 qa/tests/verify_qa3_full_exam.py --snapshot <unpacked-f17bc13> --py312 <python3.12>
预期结果：时间点、判断、方案三要素均明确；判断中最好直接点出业务真实状态（非永久失败、未送达、等待服务端下轮重试）
实际结果：三要素已具备（通过 MUST），但真实状态仅通过「抽查下一轮重试」间接暗示，未显式写出「非永久失败、未送达」
影响范围：负责人快速理解与对外同步精准度
证据位置：qa/evidence/f17bc13-qa3-round-01/qa3-full-exam-audit.log
建议处理方向：在「初判状态映射有误」后补半句「（该状态为本轮投递预算耗尽、待服务端下轮重试，非永久失败也未送达）」
复测结果：未复测
```

### `ISS-014`（P3）

```markdown
Issue ID：ISS-014
标题：第 4 题「平台授权人」把付费搜索成本授权直接归于（二.1），未沿用第 1 题的「保守假设」标注
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：f17bc13099fa8eaa126edfad4a17ff2eab18b1f3
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：二.1 筛选与配额；决策 D60（区分原题规则与产品假设）
前置条件：对比 answer.md 第 1 题.3 第 4 行与第 4 题「平台授权人」
复现输入：「成本授权后才查付费数据或提取邮箱（二.1）。」
复现命令：python3.12 qa/tests/verify_qa3_full_exam.py --snapshot <unpacked-f17bc13> --py312 <python3.12>
预期结果：延续 D60 严谨口径，将付费前人工成本授权标注为基于二.1 的保守假设
实际结果：省略了「保守假设」限定词
影响范围：平台原生规则与产品保守假设的边界清晰度
证据位置：qa/evidence/f17bc13-qa3-round-01/qa3-full-exam-audit.log
建议处理方向：改为「成本授权后才查付费数据或提取邮箱（基于二.1 的保守假设）」
复测结果：未复测
```

### `ISS-015`（P3）

```markdown
Issue ID：ISS-015
标题：加分题试点推广门槛仅给方向性判断，未预设具体量化 Stop/Go 阈值
严重程度：P3
要求类型：OPTIONAL
被测 Commit SHA：f17bc13099fa8eaa126edfad4a17ff2eab18b1f3
运行环境：macOS (aarch64) / Python 3.12.13
原题依据：四、加分题.3（给出 1–2 个可衡量的成功指标，以及你会如何验证）
前置条件：审阅 answer.md 加分题「怎么判断值得推广」「哪些情况要停」
复现输入：「只有用时缩短、误报率不升且未增加超时任务才考虑推广。」
复现命令：python3.12 qa/tests/verify_qa3_full_exam.py --snapshot <unpacked-f17bc13> --py312 <python3.12>
预期结果：既有清晰指标定义与盲审对照实验，又可进一步给出预置量化放量线（如中位用时缩短 ≥25% 且严重误报率为 0）
实际结果：指标与试点设计已满足可证伪要求，但推广线仅作方向性表述（qa3-full-exam-audit.log 检出 OBS-BONUS-METRIC-THRESHOLD）
影响范围：加分题产品决策锐度
证据位置：qa/evidence/f17bc13-qa3-round-01/qa3-full-exam-audit.log
建议处理方向：在推广条件中补充具体试点预期阈值（例如「中位用时缩短 ≥25%、状态误报率不高于后台且严重误报为 0」）
复测结果：未复测
```

---

## 三、前序轮次遗留未关闭项汇总（M7 统筹参考）

因 `f17bc13` 尚未进入 M7 缺陷修复阶段，QA-1（`6bd2242`）与 QA-2（`9100fbc`）检出的以下问题在 `f17bc13` 中保持未关闭状态（均无 P0/P1）：

- **来自 QA-1（`6bd2242`）**：`ISS-001`（P2，用例 B 首句「没有全部发出」部分发送歧义）、`ISS-002`（P2，`fact` 缺 `retry_after` 且允许 `invitation/already_invited`）、`ISS-003`（P3，第 1 题引用「第四题凭据边界」）。
- **来自 QA-2（`9100fbc`）**：`ISS-005`（P2，10 组禁止参数变体/超 1000 行夹带邮箱分类降级为「需补信息」）、`ISS-006`（P2，`summarize_invitations` 纯跳过/纯 `drain` 批次误提「原邀请」且结论未提重试）、`ISS-007`（P2，`_display_id` 未掩码 AWS `AKIA`/Slack `xoxb-`）、`ISS-008`（P2，`mockResponse.rawBody="NaN"` 归为 `unknown` 而非 `invalid_json`）、`ISS-009`（P3，缺少显式 HTTPS 占位类/模块级 `call_tool`）、`ISS-010`（P3，201 邮箱超限与 `serverContacts` 非字符串记录口径说明）。

---

## 四、本轮未验收项（单列）

1. **第 4 题 7 条外部文档链接可达性**：`code.claude.com`、`docs.n8n.io`、`github.com/n8n-io/n8n/...` 属外部 URL，离线 QA 不联网，标记为未验。
2. **A4 实际渲染分页验证**：仅通过渲染字符密度核算（第 4 题 `1,398` 字符 / 18 行，处于 A4 11pt 18mm 边距单页上限附近；加分题 `1,057` 字符 / 18 行，宽裕控制在单页内）。若 M7 调整第 4 题内容，建议重新试排确认不溢至第 2 页。
3. **M8 最终交付门禁**：GitHub 仓库由 Private 转 Public 匿名访问 `200 OK`、作者邮箱与投递地址核对、提交人本人实跑确认（`agent_bridge/README.md` 末尾已诚实标明待确认）及邮件回复正文模板核验。
