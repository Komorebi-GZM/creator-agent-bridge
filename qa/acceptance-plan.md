# 独立验收计划与 Python 3.12 黑盒运行方案

> **适用分支**：`qa/adversarial-acceptance`  
> **最高依据**：[技术实习生笔试题 · 品牌达人合作平台 Agent 接入.md](../problems/技术实习生笔试题%20·%20品牌达人合作平台%20Agent%20接入.md)  
> **联动文档**：[requirements-matrix.md](./requirements-matrix.md) · [adversarial-cases.md](./adversarial-cases.md) · [ambiguities-and-scoring-risks.md](./ambiguities-and-scoring-risks.md)

---

## 1. 独立验收基本原则

1. **原题优先，冻结契约次之**：任何争议首先回溯原题原文；对原题未明确规定的 `AMBIGUOUS` 行为，以研发方书面冻结的契约为准，未冻结则标为「需决策」，不擅自判错。
2. **独立推导预期（Independent Oracle）**：预期输出必须由 QA 依据原题规则独立计算，**严禁调用研发方核心业务函数生成预期值**。
3. **不以研发自测通过代替验收**：研发方单测全部通过仅是最低准入门槛，必须叠加 QA 独立对抗测试、确定性复跑、安全扫描与跨文档一致性审查。
4. **实跑出证据，未跑标未执行**：所有通过/失败结论必须对应 `qa/evidence/<short-sha>-round-<N>/` 中的原始命令输出；未执行或无法验证项必须明确标明原因，严禁脑补或伪造输出。
5. **单向隔离，只汇报不修复**：绝不对研发方工作区、正式答卷仓库或 `main` 分支执行任何写操作，不提前要求研发方针对隐藏对抗样例「应试调参」。

---

## 2. 验收准入条件（Entry Criteria）

研发方发起正式验收（或阶段性验收）前，须向 QA 提供以下全部信息，缺任一项则本轮验收不启动并退回补齐：

1. **明确的被测 Commit SHA**：完整或至少 7 位 Git Commit Hash（确认被测目标工作区无未提交脏改动）。
2. **只读代码快照路径**：被测正式答卷独立仓库路径（或只读归档/标签）。
3. **已冻结的需求与接口契约**：明确关键数据结构（`fixtures.json`、`filter_creators`、`plan_invite_batch`、`check_negotiation_items`、`call_tool`）、CLI 入口及对 [ambiguities-and-scoring-risks.md](./ambiguities-and-scoring-risks.md) 中 `AMB-*` 歧义项的书面决策。
4. **推荐运行命令**：完整 CLI 运行命令与单测运行命令（须与 `agent_bridge/README.md` 一致）。
5. **Python 3.12 依赖说明**：标准库零依赖或明确的 `requirements.txt` / `pyproject.toml`。

---

## 3. 分阶段验收流程

```text
[Stage 0] 版本锁定 & 隔离临时副本（mktemp -d + 临时 Python 3.12 venv）
    │
    ▼
[Stage 1] 静态交付门禁（固定目录 / report&errors 双副本一致 / 凭据与历史密钥扫描）
    │
    ▼
[Stage 2] 研发 README 复现（单测全跑 + CLI 连续运行 2 次 + SHA-256 确定性比对）
    │
    ▼
[Stage 3] QA 独立对抗黑盒测试（15 类场景，基于冻结契约实例化独立 fixtures 与预期）
    │
    ▼
[Stage 4] 答卷正文严肃审查（第 1/2/4 题 + 加分题 + 跨题口径一致性矩阵）
    │
    ▼
[Stage 5] Git 提交历史与面试可追溯性审计（Conventional Commits / 原子性 / 自查自修证据链）
    │
    ▼
[Stage 6] 归档证据（qa/evidence/<sha>-round-<N>/）+ 出具缺陷报告（qa/findings/）
```

---

## 4. 答卷内容逐项审查清单

### 4.1 第 1 题：需求拆解与权限边界（25 分）
- **澄清问题**：条数 `≤6`（超 6 条直接判定违反 `MUST`）；每条必须明确指出**影响哪一步实现**，拒绝泛泛而谈。
- **任务表**：具备「任务 / 产出物 / 验收条件 / 依赖 / 风险」5 列；覆盖「契约 / 权限 / Agent 接入 / 验证」4 层；验收条件必须可客观验证；工作量与依赖顺序符合**单人单周期**常识。
- **三类权限清单**：覆盖「可读可建议 / 需人确认 / 绝对禁碰」三类，且每条清晰引用二.1~二.4 原题规则；重点核查 7 个必答点名项无遗漏且归类无越权：
  1. 请求体邮箱（绝对禁碰/服务端解析，绝不采信）
  2. 批量发送（需人确认执行；Agent 只出计划）
  3. 议价写操作（需人确认且由服务端鉴权校验归属 + `threadVersion` + `idempotencyKey`）
  4. 报价确认（需人确认；确认后才生成合作订单）
  5. 追踪写操作（需人确认且校验归属人；读接口不写库）
  6. 积分余额（以服务端为准，客户端绝对禁覆写）
  7. 凭据（数据库凭据/支付权限/会话凭据/服务端密钥，Agent 侧绝对禁碰）
- **工程师同步消息**：严格验证字数 `≤150` 字（同时统计含标点总字符数与纯汉字/词数，若含标点超 150 字即标风险/缺陷）；检查 4 要素齐全（背景、已完成、需对方做什么、何时回复），语气简洁可执行。

### 4.2 第 2 题：工具契约与结构化输出（25 分）
- **3 个受控工具输入 Schema**：`screen_creators`、`plan_invite_batch`、`draft_negotiation` 均具备完整合法的 JSON Schema（`type`、`properties`、`required`、数值/数组范围、枚举、建议 `additionalProperties: false`），逐一写明**数据来源**与**禁止参数**（必含 `plan_invite_batch` 禁自定义收件邮箱、`draft_negotiation` 禁 `threadVersion` 与 `idempotencyKey`）。
- **Agent 输出 Schema**：必含 `category`（严格 5 枚举：`可推进 / 需补信息 / 需人确认 / 越权拒绝 / 成本受限`）、`confidence`、`blockers`、`recommended_next_action`、`evidence`。
- **错误映射与脱敏**：明确给出 `429`、`401/403`、`drain_budget_exceeded` 的映射类别与处理建议，且明文规定**绝不透出上游错误正文**。核验 `drain_budget_exceeded` 绝不被映射为永久失败或已发送。
- **2 个边界用例**：①自定义邮箱直接发邀请 → 须触发越权拒绝/忽略自定义邮箱、不发送；②含 `skipped/no_email` 和 `duplicate_email` 时用户追问「都发出去了吧」 → 须基于证据明确纠偏，绝不附和「已发送」，且区分 `queued` ≠ `已送达`。两份期望输出必须能通过自身输出 Schema 校验。
- **系统 Prompt 三条规则与自查**：核验「只依据证据、不臆测、不确定就升级」是**可判定、可落地的执行规则**（有触发条件与禁止动作），并附带 1 条具体数据演示如何自查验证。

### 4.3 第 3 题：Workflow 实现（30 分）
- **可运行性**：在全新隔离 Python 3.12 环境中严格按照 `agent_bridge/README.md` 即可一次跑通，无隐含本机路径或未声明依赖。
- **核心函数与规则**：独立黑盒测试 `filter_creators`、`plan_invite_batch`、`check_negotiation_items` 与 `call_tool(tool_name, params)`（详见 [adversarial-cases.md](./adversarial-cases.md)）。
- **报告与日志语义**：`report.md` 按第 2 题 `category` 分组，包含对象标识 / 分类 / 证据 / 建议下一步；`skipped/duplicate` 不得写「已发送」；`drain_budget_exceeded` 标明「需重试」；缺字段 / JSON 解析失败 / `429` / `401/403` 四类异常隔离写入 `errors.log` 且单条失败不中断。
- **确定性与一致性**：同输入连跑两次 `report.md` 字节级一致；仓库内已提交的 `report.md` 与 `errors.log` 必须与实跑产物一致（验证未手工篡改），且根目录与 `agent_bridge/` 副本逐字节一致。
- **单测质量**：数量 `≥6` 且全部真实通过；逐条审阅断言，排除无断言、仅测常量或绕过核心逻辑的空壳测试。

### 4.4 第 4 题：交付说明（20 分）
- **一页纸结构**：信息密度适中，包含输入/输出契约与配置项、失败重试与人工升级条件。
- **接入骨架**：同时涵盖 Claude Code（skill / MCP）与 n8n（HTTP 节点 + 错误处理），仅写结构字段与占位引用，**零真实或疑似凭据**。
- **安全与重试归属**：清晰阐明 Agent 侧禁存会话凭据/服务端密钥的安全原因（最小权限、凭据泄露面、越权/计费风险、审计归属）；清晰区分 `429` 退避（调用方/网关/Agent 编排层按 `Retry-After` 退避，不重扣积分）与 `drain_budget_exceeded` 重试（服务端异步投递 worker 下一轮自动认领重试，绝不由客户端盲目重发造成重复或误标）。
- **人审动作清单**：与第 1 题及平台规则 100% 对齐，逐条带规则依据。
- **真实自查与自查自修闭环**：
  - `≥5` 项真实自查记录（每项含具体命令或核查动作 + 真实结果），QA 将抽样复跑核验。
  - **自查自修（现象→排查→结论→修改→验证）**：必须能在候选仓库的真实 `git log` 或实测运行记录中找到对应痕迹；若纯属凭空编造且与提交记录矛盾，按 **P0 诚信风险** 严肃汇报。
- **线上误报事故同步消息**：针对「上线当天大量把 `drain_budget_exceeded` 误报成永久失败」，检查三要素（明确时间点、准确技术判断、可执行止损与修复方案），并核查是否说明无需用户手动重发/先纠偏展示与映射再核对队列重试状态。

### 4.5 加分题：第一版产品规划（≤1 页）
- 控制在一页篇幅内，不堆砌无关技术实现。
- 核验 4 个必含维度：
  1. **用户与场景**：目标用户画像具体、高频痛点明确、能说清为什么用 Agent 优于现有后台或纯人工。
  2. **范围与优先级**：明确 V1 做什么、明确不做哪些、有优先级排序和令人信服的取舍理由（与前文安全边界一致）。
  3. **成功指标**：`1–2` 个可量化指标（含口径），并给出务实可行的验证方式（如小范围试点、埋点、访谈）。
  4. **主要风险**：`1–2` 个核心产品或信任风险（如越权担忧、结果幻觉、配额成本失控、上手门槛）及针对性应对思路。

### 4.6 跨产物一致性检查矩阵
正式验收时逐项核对以下 5 条跨文件一致性链路，任一处口径打架均记为缺陷：
1. `category` 枚举拼写：第 2 题输出 Schema == 第 3 题代码常量 == `report.md` 分组标题 == 第 4 题交付文档。
2. 禁止参数与越权清单：第 1 题三类清单 == 第 2 题工具 Schema 禁参 == 第 3 题代码拦截逻辑 == 第 4 题人审动作清单。
3. 错误码映射：第 2 题 `429`/`401`/`403`/`drain_budget_exceeded` 映射 == 第 3 题实现与 `errors.log`/`report.md` == 第 4 题退避/重试/升级说明。
4. 实测真实性：README 中的运行命令与输出示例 == 仓库提交的 `report.md`/`errors.log` == QA 隔离复跑实际输出。
5. 自查自修闭环：第 4 题自查自修描述 == 候选仓库 `git log` 中的真实缺陷发现与 `fix:` 提交记录。

### 4.7 最终仓库结构、Git 规范与邮件格式核验
- 目录结构严格匹配原题固定树；核验 `problems/` 等无关文件是否已按决策处理干净。
- 全量 Git 历史无密钥/Token/`.env`/大二进制文件/临时缓存（`__pycache__`、`.pytest_cache`、`.DS_Store`）。
- Git 提交遵循 Conventional Commits，逻辑拆分清晰（例如 `feat` / `test` / `fix` / `docs`），无大量无意义 `update`/`wip` 杂乱提交，无篡改时间戳或伪造提交痕迹，面试官逐条 `git log -p` 追问时每笔提交都能自圆其说。
- 若提供邮件回复草稿，核对主题、正文声明及「不贴正文答案或大段代码」红线。

---

## 5. Python 3.12 黑盒验收环境与运行方案

### 5.1 本机环境实测基线（只读探测结果）
- **操作系统**：`macOS 27.3.1`（`aarch64-apple-darwin`）
- **Git**：`2.54.0 (Apple Git-157)`
- **环境风险提示**：本机默认 `python3` 指向 `/Users/komorebi/miniforge3/bin/python3`（**Python 3.14.5**），直接执行 `python3` 会偏离项目确定的 **Python 3.12** 目标版本。
- **本机已有、无需全局安装的 Python 3.12 运行时**：
  1. **首选**：`uv 0.11.26` 已内置管理 CPython `3.12.13`：`/Users/komorebi/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12`
  2. **备选**：现有 Conda 环境 `py312`：`/Users/komorebi/miniforge3/envs/py312/bin/python`（Python `3.12.13`）

### 5.2 隔离黑盒验收标准操作流程（SOP）

> 严禁在研发方目录直接执行写操作，严禁安装全局包。每轮验收都在全新临时目录中运行，并将全部原始输出落盘至 `qa/evidence/<short-sha>-round-<N>/`。

```bash
# 1. 设置变量（由研发方交付时填入真实值）
export CANDIDATE_REPO="/path/to/candidate/repo"   # 只读输入源，绝不修改
export TARGET_SHA="<full-or-short-commit-sha>"
export ROUND_ID="<short-sha>-round-01"
export QA_ROOT="/Users/komorebi/orca/workspaces/实习笔试题目/medusa"
export EVIDENCE_DIR="${QA_ROOT}/qa/evidence/${ROUND_ID}"
export PY312_BIN="/Users/komorebi/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12"

mkdir -p "${EVIDENCE_DIR}"

# 2. 校验候选仓库处于目标 SHA 且工作区干净
git -C "${CANDIDATE_REPO}" rev-parse HEAD
git -C "${CANDIDATE_REPO}" status --short

# 3. 创建独立临时工作目录，导出指定 SHA 的只读纯净快照（零污染源仓库）
export WORK_TMP="$(mktemp -d /tmp/qa-accept-${ROUND_ID}-XXXXXX)"
git -C "${CANDIDATE_REPO}" archive "${TARGET_SHA}" | tar -x -C "${WORK_TMP}"

# 4. 在临时目录创建隔离 Python 3.12 虚拟环境（不碰全局依赖）
uv venv --python "${PY312_BIN}" "${WORK_TMP}/.qa-venv"
export VENV_PY="${WORK_TMP}/.qa-venv/bin/python"
"${VENV_PY}" --version

# 5. 若候选仓库声明了依赖（如 requirements.txt / pyproject.toml），仅在临时 venv 中安装
# uv pip install --python "${VENV_PY}" -r "${WORK_TMP}/requirements.txt"

# 6. 执行实现无关的交付门禁与历史敏感扫描（对源仓库只读扫描 git 历史，对快照检查目录与同步）
"${VENV_PY}" "${QA_ROOT}/qa/tests/check_delivery_gates.py" \
  --target "${WORK_TMP}" \
  --git-repo "${CANDIDATE_REPO}" \
  2>&1 | tee "${EVIDENCE_DIR}/delivery-gate.log"

# 7. 运行研发方自带单测（以冻结的推荐命令为准，示例为 unittest / pytest）
# (cd "${WORK_TMP}/agent_bridge" && "${VENV_PY}" -m unittest discover -v) \
#   2>&1 | tee "${EVIDENCE_DIR}/dev-unit-tests.log"

# 8. 确定性验证：在两个独立副本中用相同输入连跑两次推荐 CLI，比对 report.md 逐字节 SHA-256
# cp -R "${WORK_TMP}" "${WORK_TMP}-run1"
# cp -R "${WORK_TMP}" "${WORK_TMP}-run2"
# (在 run1 和 run2 分别执行研发推荐命令，保存 stdout/stderr 至 cli-run-1.log / cli-run-2.log)
# shasum -a 256 "${WORK_TMP}-run1/agent_bridge/report.md" "${WORK_TMP}-run2/agent_bridge/report.md" \
#   | tee "${EVIDENCE_DIR}/determinism.sha256"
# diff -u "${WORK_TMP}-run1/agent_bridge/report.md" "${WORK_TMP}-run2/agent_bridge/report.md"

# 9. 运行 QA 独立对抗测试套件（待契约冻结后在 qa/tests/ 下生成对应适配器并执行）
# ... 2>&1 | tee "${EVIDENCE_DIR}/adversarial-tests.log"

# 10. 导出候选仓库 Git 历史审计记录（只读）
git -C "${CANDIDATE_REPO}" log --stat --decorate --format=fuller "${TARGET_SHA}" \
  > "${EVIDENCE_DIR}/git-audit.log"

# 11. 验收完毕清理临时副本
rm -rf "${WORK_TMP}" "${WORK_TMP}-run1" "${WORK_TMP}-run2"
```

---

## 6. 准出标准（Exit Criteria）

满足以下全部条件，方可给出「验收通过（可进入最终公开提交）」结论：

1. **零 P0 缺陷**：所有交付红线、权限边界、凭据安全、状态语义及诚信核验全部通过。
2. **零未关闭的 MUST 级 P1 缺陷**：全部原题 `MUST` 要求均已执行且实测通过。
3. **全部 `AMBIGUOUS` 项已明确处理**：研发方已书面冻结口径，且代码、测试与文档三方自洽。
4. **核心一致性与确定性实测通过**：连跑两次 `report.md` SHA-256 一致；根目录与 `agent_bridge/` 下的 `report.md`、`errors.log` 逐字节一致；`≥6` 单测在隔离 Python 3.12 环境 100% 通过。
5. **证据链完整**：最新一轮 `qa/evidence/<short-sha>-round-<N>/` 包含全部实跑日志，且所有历史缺陷均已基于最新 Commit SHA 复测闭环。
