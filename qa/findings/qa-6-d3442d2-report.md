# QA-6 正式定向复测与最终放行报告（`d3442d2`）

- **审查轮次**：QA-6 Round 01（QA-5 六项红队问题定向闭环复测 + 核心门禁/回归终检）
- **被测 Commit SHA**：`d3442d20c2b56fa7b1b59880dea3e1dc4e5ab2cc`（本地 `main` 与 `origin/main` 一致；代码与测试最终版本 `2bcfbd8`）
- **被测快照文件**：`d3442d20c2b56fa7b1b59880dea3e1dc4e5ab2cc.zip`
  - **SHA-256 核验一致**：`429c3422ac332023dc96f67daf7d0a6f0418846686197d1fb00d7aff4190c681`
- **运行环境**：macOS (`aarch64-apple-darwin`) / Python `3.12.13`（CLI 与单测均为 `-I -S` 隔离标准库模式；Schema 校验使用独立 `jsonschema 4.26.0` Draft 2020-12），独立临时目录解压运行，未修改原 ZIP 或任何研发仓库
- **原始证据目录**：
  - [qa6-replay-and-gates.log](../evidence/d3442d2-qa6-round-01/qa6-replay-and-gates.log)
  - [dev-unit-tests.log](../evidence/d3442d2-qa6-round-01/dev-unit-tests.log)
  - [qa6-regression-and-redteam.log](../evidence/d3442d2-qa6-round-01/qa6-regression-and-redteam.log)
  - [git-audit.log](../evidence/d3442d2-qa6-round-01/git-audit.log)
- **独立复测脚本**：[verify_qa6_regression.py](../tests/verify_qa6_regression.py) · [verify_qa5_redteam.py](../tests/verify_qa5_redteam.py) · [check_delivery_gates.py](../tests/check_delivery_gates.py)

---

## 一、总体结论

**结论：完全通过（0 阻断 / 0 新增缺陷 / QA-5 六项全部闭环，QA-5 全部 14 项红队防线 14/14 守住、0 击穿，正式放行进入 M8 公开交付阶段）**。

### 核心门禁复核（全通过）
- **确定性与双副本一致性**：间隔 2 秒两独立目录、包内根目录副本、`agent_bridge/` 副本及无参覆写运行四者逐字节完全一致，且与 QA-4（`46810c2`）默认产物逐字节保持不变：
  - `report.md` SHA-256：`443409c26fa203fce8080cdf35ef2c89c5b2cfe1a5bccbc1af10b87d0bb94d65`
  - `errors.log` SHA-256：`28547956c308ea302308a9f210ec1d549f44d5823c8afc755181f4a1dc62b972`
- **隔离标准库单测**：`python3.12 -I -S -m unittest discover -s agent_bridge -p 'test_*.py' -v` 实跑 **141/141 通过**（`1.638s`）。
- **README 替换示例与文档同步**：解压根目录实跑两参数 `call_tool` 示例通过（输出 `匹配 3 位可联系达人。按播放量排序的候选标识为 c11、c12、c13。`）；`answer.md` 与 `agent_bridge/README.md` 均已同步 `2bcfbd8` / `141` 项单测及新增边界说明（Q4 `1,497` 渲染字符、加分题 `1,103` 渲染字符，与 QA-4 一致）。
- **Schema 与 44 笔 Git 历史安全扫描**：33 条默认输出全过 Draft 2020-12 `agent_output` Schema；快照与全部 **44 笔 Git 提交**历史密钥扫描零告警，`git diff --check` 零空白异常。

---

## 二、QA-5 六项原编号定向复测表（版本 `d3442d2`）

| 原编号及等级 | 修复 SHA | 独立复测输入、期望与实测结果 | 证据 | 复测状态 |
| --- | --- | --- | --- | --- |
| `ISS-016` (P2) | `8f5b249` | 分别注入缺失、`   `、陌生原因、`already_invited` 四类未核实 `duplicate` 历史：无独立确证时仅暂停对应 `(project, creator)` 为 `failed/history_unverified` 且不占同邮箱其他达人名额、不波及其他项目；当同项目同达人另有 `queued`/`sent`/`failed+drain_budget_exceeded` 时，调换先后顺序均明确判 `duplicate/already_invited`；已知 `duplicate_email`/`duplicate_in_request`/`skipped+no_email` 不扩大阻断 | `qa6-regression-and-redteam.log` | **复测通过** |
| `ISS-017` (P2) | `cab050a` | 重放原 10 组逃逸（`hasContact: false`、`pay`、`secret`、`cookie`、`dbPassword`、`confirmQuote`、`eventId`、`mail`、`meta.email`、`" email "`）全部返 `越权拒绝`（0 调用、零泄露）；空白包围的合法键 `{" platform ": "TikTok"}`、拼写错误 `platfrom` 与深层陌生结构仍返 `需补信息`（0 调用）；1001 行尾行夹 `@` 仍按 D109 返 `row_limit`（0 调用、零泄露） | `qa6-regression-and-redteam.log` | **复测通过** |
| `ISS-018` (P2) | `baf3be1` | 注入原 9 种凭据形态（数字后缀 `token123456`/`secret123`/`password123`/`session12345`/`apiKey123`、驼峰 `myToken`/`userSecret`、`github_pat_...`、JWT `eyJ...`）覆盖候选、计划、场景错误、证据、报告与日志：9/9 全部替换为稳定定位符，连跑两次确定性一致，内部计划关联仍精准命中 3 个有效邮箱；普通词如 `skincare01`/`task01` 及全部默认样例 ID 保持可读 | `qa6-regression-and-redteam.log` | **复测通过** |
| `ISS-019` (P2) | `6b3f9fc` | 实测 `["i4","i4"]`（仅提示重复、不报缺失/不完整、证据去重为 1 条、`confidence=0.5`）、`["i4","ghost"]`（仅提示缺失、`confidence=0.5`）、`["i4","i4","ghost"]`（同时提示重复与缺失、证据 1 条、`confidence=0.5`）、`["ghost1","ghost2"]`（无证据、`confidence=0`），均归 `需补信息` + `invalid_batch` 且全过 Schema；`plan_invite_batch` 重复 `creatorId` 逐行保留未受影响 | `qa6-regression-and-redteam.log` | **复测通过** |
| `ISS-020` (P3) | `f7dda11` | `send`、`send_invite` 在 `fixtures.json` 与直接 `run_scenario` 均统一返 `越权拒绝`；`screen_creator`、`mystery_tool` 在双入口均统一返 `需补信息`；均 0 次进入适配器，文件内后续合法场景 `ok_after` 正常产出 | `qa6-regression-and-redteam.log` | **复测通过** |
| `ISS-021` (P3) | `2bcfbd8` | 构造同值顶层重复键、Unicode 转义等价键（`hasContact` vs `has\u0043ontact`）、倒序布尔、嵌套 `status` 重复 4 组文件：均退出 1 并覆盖旧成功报告为失败说明与 `invalid_json`；模拟 2xx 正文普通重复键与转义等价键均仅隔离本场景（`invalid_json`），后续场景继续；401/403/429 携重复键正文仍状态优先；不同记录复用相同字段名合法 | `qa6-regression-and-redteam.log` | **复测通过** |

### QA-5 红队套件全量重放结果
- 重跑 [verify_qa5_redteam.py](../tests/verify_qa5_redteam.py) 对 `d3442d2` 执行全部 14 项非常规红队攻防：**`HELD=14 / BREACHES=0`**（含硬链接、目录占位、只读目录、POSIX ASCII Locale、0 字节/BOM/标量根、`±1μs` 过期、`2^53+1` 大整数、零宽/RTL/Markdown 注入、冲突主键、防原地篡改及全部 6 项原击穿点）。

---

## 三、剩余风险与 M8 交付前最后检查项

1. **已明确登记的固有限制（非缺陷）**：
   - 启发式敏感标识遮蔽无法穷举识别任意无规律随机密钥，且可能误遮蔽极少量含敏感词根的业务 ID（已在 `agent_bridge/README.md` 诚实声明）；
   - `ISS-005` 第 10 组（超 1000 行名单尾行夹 `@`）按原题二.2 与 D109 保留 `row_limit` 优先（零调用、零泄露）。
2. **M8 最终交付门禁（待用户本人执行后由 QA 复验公开性）**：
   - 将 GitHub 仓库 `https://github.com/Komorebi-GZM/creator-agent-bridge` 从 **Private**（当前匿名实测仍返回 `404`）切换为 **Public**，并确认匿名访问 `200 OK`；
   - 核实提交人作者邮箱与投递邮箱要求及公开可见性；
   - 由提交人本人实跑 `agent_bridge/README.md` 命令并核对输出后，更新 README 末尾「本人核对」措辞（如有需要），再按原题邮件模板同一话题回复投递。
