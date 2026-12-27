# 达人合作工作流 · 本地运行指南

读取[虚构样例](fixtures/fixtures.json)，通过三个本地工具筛选达人、制定邀请计划、起草议价措辞，并解释已有邀请记录。程序不联网，不调用真实模型，不发信、不提交报价、不扣费。

[查看默认报告](report.md) · [查看错误日志](errors.log) · [查看权限和工具契约](../answer.md)

## 运行与复验

使用 **Python 3.12**，运行与单测均只依赖标准库。以下命令从仓库根目录执行。若解释器名称为 `python`，先核对版本再替换命令中的 `python3.12`。

```bash
python3.12 --version
python3.12 agent_bridge/agent_bridge.py
python3.12 -I -S -m unittest discover -s agent_bridge -p 'test_*.py' -v
```

无参数运行会按脚本位置找到样例，覆盖仓库根目录和 `agent_bridge/` 内各自的 `report.md` 与 `errors.log`。四份文件均由程序生成。用以下命令在两个临时目录复现结果，保留原副本。`mktemp` 和 `cmp` 只用于在 macOS 或 Linux 上复核。

```bash
a=$(mktemp -d)
b=$(mktemp -d)
python3.12 -I -S agent_bridge/agent_bridge.py --output-dir "$a"
python3.12 -I -S agent_bridge/agent_bridge.py --fixtures agent_bridge/fixtures/fixtures.json --output-dir "$b"
cmp "$a/report.md" "$b/report.md"
cmp "$a/errors.log" "$b/errors.log"
cmp "$a/report.md" report.md
cmp "$a/errors.log" errors.log
cmp report.md agent_bridge/report.md
cmp errors.log agent_bridge/errors.log
```

- `--fixtures FILE` 接受单个 UTF-8 JSON 文件，须同时指定 `--output-dir DIR`。替换第二次命令的输入路径即可测试其他数据。
- `--output-dir DIR` 仅在指定目录生成一套文件，目录不存在时创建。相对路径从当前工作目录解析。请使用专用目录，同名文件会被替换。
- `--help` 显示参数。输入与输出路径不能指向同一文件。输出目录本身及目标文件不能是符号链接。程序先备齐临时文件再逐个替换，单个文件替换具有原子性。替换过程中若发生故障，请重跑并核对整套文件。

| 退出码 | 含义 | 如何处理 |
|---|---|---|
| `0` | 运行完成，可能存在已隔离的记录或场景错误 | 同时阅读报告和日志。`--help` 也返回 0 |
| `1` | 输入整体不可用或写入失败 | 输入失败且输出可写时，用失败说明和错误日志替换旧结果。写入失败时以终端提示为准，不能依赖残留文件 |
| `2` | 参数错误 | 检查用法，未生成文件 |

## 如何读结果

报告按下一步行动分五组，组内保留处理顺序。同一计划的摘要和各行可能分布在不同组，按场景标识搜索即可汇总。证据写为 `来源[对象].字段=值`。置信度 1、0.5、0 分别表示直接证据、部分证据、无法核实。没有证据时不能给出肯定结论。

例如 `spring-list:4:c03` 表示 `spring-list` 第 4 行的达人 `c03`。有联系方式仍可能缺少有效邮箱。默认报告中这一行归入「需补信息」。

```text
无有效邮箱，已跳过。
```

`errors.log` 采用 JSON Lines，每行一条安全记录。没有错误时文件为零字节。下例中调用方须至少等 15 秒。原授权有效且可安全重放时至多补试一次。缺少有效秒数、条件不满足或再次限流时转人工。离线工具只记录建议。

```json
{"object_id": "busy", "reason": "http_429", "retry_after": 15}
```

「可推进」表示有明确下一步。已有邀请 `i5` 的投递预算耗尽属于业务记录，保留 `failed` 和 `drain_budget_exceeded`，需由服务端下轮重试。请勿再建邀请。`queued` 只证明入队，`sent` 也不能证明送达。

## 输入与替换边界

- 文件内的 `metadata.referenceTime` 必须带时区。七个数组分别为 `creators`、`serverContacts`、`projects`、`negotiationThreads`、`invitationResults`、`scenarios`、`mockResponses`，均须存在，可以是空数组。缺失任一集合（例如删除 `creators`）或类型不是数组时，整份输入按 `invalid_collection` 失败，退出 1，输出目录可写时生成失败报告和错误日志。数组内单条记录缺字段则单独隔离。关联字段和示例见 [fixtures.json](fixtures/fixtures.json)。
- 样例模拟已按单一品牌隔离的免费缓存。邮箱只供模拟服务端内部解析。模型不能传收件人、授权、余额或写入指令。计划只检查名单，发信前由平台复核正文，空内容不发送。
- 名单超过 1000 行直接拒绝，日志记 `row_limit`，不扫描尾行。201 个不同有效邮箱属于业务超限，报告标 `email_limit` 并保留逐行分析，整批暂停，超限本身不记异常。邮箱值为非字符串时，日志按联系方式行号记 `invalid_input`，无其他阻断时计划行按 `no_email` 跳过。
- `run_workflow` 可注入 `call_tool(tool_name, params)`。默认使用 `LocalTools.call_tool`，由场景的 `mockResponseId` 绑定可选故障。未来 HTTPS 适配器须在受信环境鉴权、校验归属及返回数据，并转换为相同的结果类型。离线样例只说明重试责任，不实际等待。
- 文件场景和 Python 调用共用工具预检。对明确写工具名和禁参做 NFKC 规范化，忽略零宽格式字符、空白、大小写、下划线及连字符。嵌套对象和数组内的禁参同样归「越权拒绝」。普通未知工具或参数归「需补信息」。合法工具和参数仍须精确拼写。
- 输入文件不接受 `NaN` 或正负 `Infinity` 等非标准 JSON 数值。任一对象出现重复键，即使值相同，也按 `invalid_json` 拒绝整份文件，退出 1。可写时刷新失败报告和日志。不同记录共用字段名、名单内重复 ID 不属于重复键。模拟 2xx 正文解析失败只影响当前场景。401、403、429 优先按状态处理，忽略不可信的错误正文和无效退避值。
- 模拟服务端只接收常见的单个 ASCII 邮箱，去首尾空白后总长最多 254，本地部分最多 64，域名每段最多 63。拒绝空点段、多地址、引号和国际化地址。仅域名转小写，保留加号。格式通过不保证可投递。
- 受信的授权标志须为布尔值。替换适配器须与服务端使用同一份品牌数据。候选人须存在，返回的公开字段、筛选条件和排序须与缓存一致。报告保留总匹配数，按播放量最多展示前 20 个标识。邀请计划按服务端数据逐行复核，议价数量与原线程比对。校验失败仅隔离本场景。
- 本地保护上限为每个线程的交付物和议价条目各 10000 项，超出即停止起草。429 仅采信 0 至 86400 的整数秒数，超限保留限流事实，停止重试并转人工。
- 同项目内，已入队、已发送或等待服务端重试的记录按达人 ID 和服务端缓存邮箱排重，即使原达人现已停用联系方式。模拟缓存无法还原换绑前的地址。缺少独立排重依据的重复记录、重试状态不明的失败记录均暂停相关行。跳过原因缺失或无法识别时同样不占名额，须人工核实联系许可。
- 离线样例将含 `@` 的达人名称视为潜在邮箱并隔离，真实社媒账号需另设字段。普通标识保留原值。特殊、过长或疑似凭据的标识在展示时改用序号或行号。定位符只在相同输入顺序下稳定。凭据前缀和敏感词子串会触发遮蔽，`secret-garden-creator`、`cookie-studio` 等普通 ID 也会被替换。仅完整的 `tokenizer`、`secretary`、`sessional` 等已核对词形保留。这种规则无法识别任意秘密。测试数据请使用虚构标识，不要放入任何真实凭据。

## 本地筛选字典与邀请函数

编码区分大小写。省略平台、地区和语言时分别使用 TikTok、Global 和 all。Global 和 all 表示不限。

| 字段 | 支持的编码 |
|---|---|
| `platform` | TikTok、Douyin |
| `region` | Global、CN、US、GB、FR、CA |
| `language` | all、zh、en、fr |
| `gender` | female、male |
| `skinTone` | T1、T2、T3、T4、T5、T6 |

`plan_invite_batch(creators, project)` 的第一个参数是有序的 `list[str]`，传入达人字典列表会得到 `invalid_input`。第二个参数是由服务端构造的 `InviteContext`。外部工具只收 `creatorIds` 和 `projectId`。从仓库根目录运行下例可看到首行合格、次行邮箱重复、末行缺邮箱。

```python
from pathlib import Path
from agent_bridge import agent_bridge as bridge

store = bridge.load_fixtures(Path("agent_bridge/fixtures/fixtures.json"))
project = bridge.InviteContext(store, "spring")
plan = bridge.plan_invite_batch(["c01", "c02", "c03"], project)
for row in plan.rows:
    print(row.line, row.status, row.reason)
```

## 替换工具调用

在仓库根目录用 Python 3.12 运行以下示例。这里只验证一个免费查询，使用本地工具演示两参数注入。接入 HTTPS 时替换函数体，地址、超时和认证由可信端配置，不能让模型传入。

```python
from pathlib import Path
from agent_bridge import agent_bridge as bridge

store = bridge.load_fixtures(Path("agent_bridge/fixtures/fixtures.json"))
local = bridge.LocalTools(store)


def call_tool(tool_name, params):
    return local.call_tool(tool_name, params)


result = bridge.run_scenario(
    "default", store.scenarios["default"], store, call_tool=call_tool
)
print(result.outputs[0]["conclusion"])
```

## 默认样例实测

Python 3.12.13 下，普通运行和 `-I -S` 隔离运行均返回 0。终端输出为

```text
完成，共 33 条结论，5 条异常记录。
```

| 越权拒绝 | 成本受限 | 需补信息 | 需人确认 | 可推进 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 11 | 4 | 16 |

12 个工具场景中，`china` 命中 8 位达人，`spring-list` 的 9 行计划有 3 个不同有效邮箱。5 条异常分别为缺字段、429、401、403 和 JSON 解析失败。后续 `quote-ready` 仍生成待确认草稿。

以上为开发环境实际运行结果。自动化复验通过 166 项单测，两个独立目录和两处默认副本的报告、日志分别逐字节相同。数据均为虚构，未验证生产接口、真实投递或计费。

## 本人运行与核对范围

我用 Python 3.12.13 在独立临时目录运行了 `49f7e10` 版本的程序与隔离单测（`python3.12 -I -S -m unittest discover -s agent_bridge -p 'test_*.py' -v`），166 项单测全部通过（1.665s）。默认参数与 `--fixtures` 两次独立目录运行均生成 33 条结论和 5 条异常记录，`cmp` 逐字节比对两处临时目录及仓库内两套默认副本，报告与日志均完全一致。我未改写运行输出。本提交仅更新本节本人实跑核对说明，未修改代码、测试、样例、报告或错误日志。

我逐条核对了以下四条报告结论，均符合预期。

| 对象 | 报告原文 |
|---|---|
| `spring-list:4:c03` | 无有效邮箱，已跳过。 |
| `busy` | 配额预检受限。 |
| `i5` | 投递预算耗尽，本轮失败。 |
| `quote-ready` | 交付物 2 项，议价条目 2 项。草稿「感谢报价。请确认本次交付范围，并说明不同交付组合是否有价格调整空间。」 |
