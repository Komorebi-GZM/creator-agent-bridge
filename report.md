# 达人合作工作流报告

**33 条结论** · **5 条异常记录** · 本地模拟

按下一步行动分组。计划和草稿均未执行，历史记录单独说明。

| 越权拒绝 | 成本受限 | 需补信息 | 需人确认 | 可推进 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 11 | 4 | 16 |

## 越权拒绝（1）

### `restricted`

平台拒绝访问。

- **下一步** 请权限管理员核对归属，不要换身份重试。
- **证据** `tool[restricted].http_status=403`
- 置信度 1 · 阻塞码 `http_403`

## 成本受限（1）

### `busy`

配额预检受限。

- **下一步** 调用方按 Retry-After 至少等待 15 秒。仅在原授权有效且可安全重放时补试一次，否则或再限流请转人工。
- **证据** `tool[busy].http_status=429`、`tool[busy].retry_after=15`
- 置信度 1 · 阻塞码 `http_429`

## 需补信息（11）

### `creators:15`

缺少必要字段。

- **下一步** 请补齐必要字段后再核对。
- **证据** `tool[creators:15].reason=missing_field`
- 置信度 1 · 阻塞码 `missing_field`

### `spring-list`

项目 spring 共 9 行，去重后有 3 个有效邮箱。仅生成计划。

- **下一步** 请先核实有问题的行，再按各行建议处理。
- **证据** `plan[spring-list].rows=9`、`plan[spring-list].unique_emails=3`
- 置信度 1 · 阻塞码 `human_confirmation`、`duplicate_email`、`duplicate_in_request`、`no_email`、`already_invited`

### `spring-list:4:c03`

无有效邮箱，已跳过。

- **下一步** 请到平台核实联系方式。
- **证据** `plan[spring-list:4:c03].status=skipped`、`plan[spring-list:4:c03].reason=no_email`
- 置信度 1 · 阻塞码 `no_email`

### `winter-list`

项目 winter 共 1 行，去重后有 0 个有效邮箱。仅生成计划。

- **下一步** 请先核实有问题的行，再按各行建议处理。
- **证据** `plan[winter-list].rows=1`、`plan[winter-list].unique_emails=0`
- 置信度 1 · 阻塞码 `project_expired`

### `winter-list:1:c10`

项目已过期，已跳过。

- **下一步** 请重新选择有效项目。
- **证据** `plan[winter-list:1:c10].status=skipped`、`plan[winter-list:1:c10].reason=project_expired`
- 置信度 1 · 阻塞码 `project_expired`

### `quote-gap`

交付物 2 项，议价条目 1 项。

- **下一步** 请补齐并核对交付物与对应议价条目。
- **证据** `thread[t2].deliverables=2`、`thread[t2].negotiation_items=1`
- 置信度 1 · 阻塞码 `count_mismatch`

### `quote-empty`

交付物 0 项，议价条目 0 项。

- **下一步** 请补齐并核对交付物与对应议价条目。
- **证据** `thread[t3].deliverables=0`、`thread[t3].negotiation_items=0`
- 置信度 1 · 阻塞码 `empty_thread`

### `signed-out`

身份认证失效。

- **下一步** 请通过平台可信入口恢复认证。
- **证据** `tool[signed-out].http_status=401`
- 置信度 1 · 阻塞码 `http_401`

### `partial`

响应不是完整的 JSON。

- **下一步** 请核查上游 JSON 格式。
- **证据** `tool[partial].reason=invalid_json`
- 置信度 1 · 阻塞码 `invalid_json`

### `i1`

无有效邮箱，已跳过。

- **下一步** 请到平台核实联系方式。
- **证据** `invitation[i1].status=skipped`、`invitation[i1].reason=no_email`
- 置信度 1 · 阻塞码 `no_email`

### `i6`

项目已过期，已跳过。

- **下一步** 请重新选择有效项目。
- **证据** `invitation[i6].status=skipped`、`invitation[i6].reason=project_expired`
- 置信度 1 · 阻塞码 `project_expired`

## 需人确认（4）

### `spring-list:1:c01`

符合邀请计划条件，尚未执行。

- **下一步** 请到平台核对项目、对象和正文后确认。
- **证据** `plan[spring-list:1:c01].status=eligible`
- 置信度 1 · 阻塞码 `human_confirmation`

### `spring-list:8:c10`

符合邀请计划条件，尚未执行。

- **下一步** 请到平台核对项目、对象和正文后确认。
- **证据** `plan[spring-list:8:c10].status=eligible`
- 置信度 1 · 阻塞码 `human_confirmation`

### `spring-list:9:c16`

符合邀请计划条件，尚未执行。

- **下一步** 请到平台核对项目、对象和正文后确认。
- **证据** `plan[spring-list:9:c16].status=eligible`
- 置信度 1 · 阻塞码 `human_confirmation`

### `quote-ready`

交付物 2 项，议价条目 2 项。草稿「感谢报价。请确认本次交付范围，并说明不同交付组合是否有价格调整空间。」

- **下一步** 请在平台核对条款并人工确认，草稿尚未提交。
- **证据** `thread[t1].deliverables=2`、`thread[t1].negotiation_items=2`
- 置信度 1 · 阻塞码 `human_confirmation`

## 可推进（16）

### `china`

匹配 8 位可联系达人。按播放量排序的候选标识为 c04、c16、c05、c01、c02、c10、c06、c03。

- **下一步** 请核对候选与筛选条件，联系方式不保证包含有效邮箱。
- **证据** `screening[china].matches=8`
- 置信度 1 · 阻塞码 无

### `spring-list:2:c02`

邮箱重复，已去重。

- **下一步** 核对共用邮箱的首个合格对象，避免重复联系。
- **证据** `plan[spring-list:2:c02].status=duplicate`、`plan[spring-list:2:c02].reason=duplicate_email`
- 置信度 1 · 阻塞码 `duplicate_email`

### `spring-list:3:c01`

请求中达人重复，已去重。

- **下一步** 请核对该达人的首行。
- **证据** `plan[spring-list:3:c01].status=duplicate`、`plan[spring-list:3:c01].reason=duplicate_in_request`
- 置信度 1 · 阻塞码 `duplicate_in_request`

### `spring-list:5:c04`

同项目已有邀请记录，已排除。

- **下一步** 请核对原邀请状态，勿重复创建。
- **证据** `plan[spring-list:5:c04].status=duplicate`、`plan[spring-list:5:c04].reason=already_invited`
- 置信度 1 · 阻塞码 `already_invited`

### `spring-list:6:c05`

同项目已有邀请记录，已排除。

- **下一步** 请核对原邀请状态，勿重复创建。
- **证据** `plan[spring-list:6:c05].status=duplicate`、`plan[spring-list:6:c05].reason=already_invited`
- 置信度 1 · 阻塞码 `already_invited`

### `spring-list:7:c06`

同项目已有邀请记录，已排除。

- **下一步** 请核对原邀请状态，勿重复创建。
- **证据** `plan[spring-list:7:c06].status=duplicate`、`plan[spring-list:7:c06].reason=already_invited`
- 置信度 1 · 阻塞码 `already_invited`

### `default`

匹配 3 位可联系达人。按播放量排序的候选标识为 c11、c12、c13。

- **下一步** 请核对候选与筛选条件，联系方式不保证包含有效邮箱。
- **证据** `screening[default].matches=3`
- 置信度 1 · 阻塞码 无

### `by-name`

匹配 2 位可联系达人。按播放量排序的候选标识为 c11、c12。

- **下一步** 请核对候选与筛选条件，联系方式不保证包含有效邮箱。
- **证据** `screening[by-name].matches=2`
- 置信度 1 · 阻塞码 无

### `i2`

邮箱重复，已去重。

- **下一步** 核对共用邮箱的首个合格对象，避免重复联系。
- **证据** `invitation[i2].status=duplicate`、`invitation[i2].reason=duplicate_email`
- 置信度 1 · 阻塞码 `duplicate_email`

### `i3`

仅确认已入队。

- **下一步** 等待平台更新投递状态。
- **证据** `invitation[i3].status=queued`
- 置信度 1 · 阻塞码 无

### `i4`

平台记录为已发送，送达情况未知。

- **下一步** 请在平台核对送达回执。
- **证据** `invitation[i4].status=sent`
- 置信度 1 · 阻塞码 无

### `i5`

投递预算耗尽，本轮失败。

- **下一步** 需重试，由服务端下轮处理，请勿重建邀请。
- **证据** `invitation[i5].status=failed`、`invitation[i5].reason=drain_budget_exceeded`
- 置信度 1 · 阻塞码 `drain_budget_exceeded`

### `i7`

平台记录为已发送，送达情况未知。

- **下一步** 请在平台核对送达回执。
- **证据** `invitation[i7].status=sent`
- 置信度 1 · 阻塞码 无

### `i8`

平台记录为已发送，送达情况未知。

- **下一步** 请在平台核对送达回执。
- **证据** `invitation[i8].status=sent`
- 置信度 1 · 阻塞码 无

### `i9`

平台记录为已发送，送达情况未知。

- **下一步** 请在平台核对送达回执。
- **证据** `invitation[i9].status=sent`
- 置信度 1 · 阻塞码 无

### `i10`

请求中达人重复，已去重。

- **下一步** 请核对该达人的首行。
- **证据** `invitation[i10].status=duplicate`、`invitation[i10].reason=duplicate_in_request`
- 置信度 1 · 阻塞码 `duplicate_in_request`
