# 架构与设计说明

> 版本：v1.0｜日期：2026-12-20｜状态：P0–P5 全部完成，H3/H4 经 Owner 确认通过；GitHub Pages 静态回放已上线并匿名验证通过（https://lcy09.github.io/iAnal/，`STATIC 回放，非实时`，E-13）；377 项测试通过；最终文档本地提交待 Owner 最终 push；证据见 `docs/verification.md` §2.8–§2.10
> 对应课程要求：Final Project Requirement §2 配套说明

## 1. 设计目标

- 3 个 LLM 角色（Orchestrator / Researcher / Reviewer）+ 1 个纯 Python Controller + 确定性工具/门禁，避免过度工程；
- 证据先行：没有登记的公开证据不能进报告；数字只能由 Python 工具计算；构建者不能自批；
- 可暂停/恢复、可隔离无效报告、可审计（trace + manifest）；
- 本地 Live（D-07=A）为主，GitHub Pages 静态回放已确认启用（E-13）。

## 2. 分层架构

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ 浏览器（Edge）：首页 / 运行工作台（中英文切换、引用弹窗、审批/暂停按钮）    │
│ 或 GitHub Pages 只读静态回放页（STATIC 回放，非实时）                     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ 同源 HTTP JSON（1.5s 轮询）+ HTML 页面
┌───────────────────────────────▼─────────────────────────────────────────┐
│ FastAPI 应用（app/main.py，本地 127.0.0.1:8000）                          │
│  API：创建 run / 状态 / 暂停 / 恢复 / 批准 / 要求修改 / 取消 / 反馈 / 产物  │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │ Python Controller（app/core/*，非 LLM，唯一状态/产物写者）           │  │
│  │ 状态机（8 状态）· 预算（3 轮/900s/90s/≤25 工具）· 单写锁/revision   │  │
│  │ 候选冻结/哈希 · 10 组门禁 · 隔离 · 检查点/恢复 · manifest · 更新幂等  │  │
│  └──────────────┬────────────────────────────────┬───────────────────┘  │
│                 │ 单层派发（无嵌套）               │ 读写                   │
│      ┌──────────▼──────────┐        ┌────────────▼─────────────┐        │
│      │ 3 个 LLM Agent       │        │ 确定性工具（app/tools/*）  │        │
│      │ Orchestrator         │        │ evidence/pit/citations    │        │
│      │ Researcher（3 子步骤）│        │ finance（比率/DCF/comps/  │        │
│      │ Reviewer（每轮新上下文）│       │ 敏感性/目标价/不变量）     │        │
│      └──────────┬──────────┘        │ report（zh/en 渲染）       │        │
│                 │ OpenCode Go API    │ wording（中英文禁用词等）   │        │
│                 ▼                    └───────────────────────────┘        │
│      外部 LLM：Opencode Go（LLM_BASE_URL/KEY/MODEL 来自本地 .env）          │
└─────────────────────────────────────────────────────────────────────────┘
  存储（本地文件系统）：data/ 冻结输入（只读） · runs/ 原始运行态（gitignored） ·
  output/<run_id>/ 已验证交付 · docs/ 文档与脱敏证据
```

## 3. 技术栈与运行模式

- Python 3.13.1（Windows PowerShell）、FastAPI、Uvicorn、Jinja2、Pydantic、httpx；前端原生 JS + CSS（无 npm）；PDF 用浏览器打印；测试 pytest/unittest。
- **LIVE**：本地 `uvicorn`；服务端 `.env` 中 Opencode Go 配置；真实调用 LLM。
- **RECORDED-REFERENCE**：读取 `data/recorded/` 的已完成真实 run 快照（只读，标注非实时）。
- **STATIC（GitHub Pages，已确认启用）**：Actions 将真实完成 run 的回放快照渲染为静态页发布；不运行后端、不含 key。

## 4. LLM 接入（D-06 / E-07）

- 提供方/订阅/模型：Opencode Go 订阅；`deepseek-v4.1-flash`（DeepSeek V4.1 Flash 1214）。
- `LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`；`LLM_API_KEY` 只放本地 `.env`；`LLM_TIMEOUT_SECONDS=90`。
- 请求头：`User-Agent: iAnal-demo/0.1`、`x-opencode-session: <run_id>`（Go 路线必填，缺失 400 `MissingSessionID`）；每次 run 的 pipeline 以 `session_id=run_id` 构造单一 `LLMClient`，调用记录耗时至预算/trace。
- 请求体固定带 `thinking: {"type":"disabled"}`：Opencode Go 上的 `deepseek-v4.1-flash` 默认输出隐藏推理（`reasoning_content`），会把 `max_tokens` 耗尽而让 `choices[0].message.content` 为空或截断 JSON；关闭 thinking 后直接输出答案 JSON，各任务用 `TASK_MAX_TOKENS`（plan/repair/evidence/model/draft/reviewer）控制上限。
- 内容解析：去除代码围栏/提取 JSON 对象；HTTP 错误、超时、非 JSON/缺 content 分别映射 `LLMHTTPError`/`LLMTimeoutError`/`LLMParseError`，由 pipeline 作为可重试失败消耗每步尝试预算（每步最多 2 次）。
- key 不进代码/前端/日志/截图/仓库；日志只记 configured/not configured；响应 `usage`（含 cost/allowance 若返回）写入 trace/manifest 摘要；错误文本经 `sanitize_text` 脱敏。

## 5. Agent 团队与决策边界（详见 `docs/roles-and-workflow.md`）

- **Agent 决策**：研究计划/修复指令（Orchestrator）；取证、建模假设、中英文撰写（Researcher）；独立评审与 findings（Reviewer）。
- **Controller 硬规则**：状态推进、预算/超时、候选冻结与哈希、门禁、隔离、manifest 校验、更新幂等、恢复对账。
- **P3 实现（`app/agents/`）**：`ResearchPipeline` 只通过 Controller 的 `begin_step / write_work_file / freeze_candidate / submit_review / checkpoint` 推进；`evidence → model → draft` 的数字全部由 `app.tools.finance` 计算登记，目标价 `FIG-TARGET-PRICE` 为 `is_illustrative=true`、`rating=null`；Reviewer findings 进入下一轮修复（最多 3 轮），无阻塞 findings 且 1 次干净评审后到达 `AWAITING_APPROVAL`，由 Owner 在页面点击「批准交付」才可 `DELIVERED`。暂停在安全边界（`checkpoint` 返回 `PAUSED` 后立即停止派发后续步骤）生效，停止/重启进程后可由 `resume` 对账并从检查点继续。
- **P5 静态回放**：`scripts/build_pages.py` 只读 `data/recorded/` 快照并预渲染纯静态站点（相对链接、单页壳 + 冻结 memo iframe + 最小 `replay.js` 语言切换；可见引用标签显示为紧凑 `EV-001`，内部六位 ID/锚点保持 `EV-000001`），不读 `.env`/`runs/`、不调用 LLM/API；`.github/workflows/pages.yml` 构建 `_site` 并部署到 GitHub Pages（已上线 https://lcy09.github.io/iAnal/ ，匿名 E-13 验证通过），CI 只跑确定性测试与静态构建。注意本仓库为 SHA-256 对象格式，workflow 使用 `actions/checkout@v7` 等支持版本。详见 `docs/verification.md` §2.10。
- **P4 真实验证与修复**：本地 `uvicorn` + 真实 Opencode Go 完成首次覆盖与 2026Q3 linked update 两个 `DELIVERED` run（`run-20261220-073111-4d80ea`、`run-20261220-074031-050f5c`），`output/<run_id>/` 与 `docs/verification-evidence/` 审计 JSON 已入库；修复暂停检查点竞态（不再记录多余 `StateTransitionError`）及 Reviewer payload 补充 `run_type`/`as_of`（update run 使用 `event.available_at=2026-10-29`，不再误套初始 `2026-09-30` cutoff）。详见 `docs/verification.md` §2.9。
- **Web 界面（`app/templates/`、`app/static/`）**：首页（预设任务/历史 runs/无 key 提示）、工作台（1.5s 轮询、步骤/预算、暂停/恢复/取消/批准/要求修改、反馈仅记录）、标签页（报告预览 + 中英文切换 + `[EV-…]` 引用弹窗、证据库、模型与目标价、评审与门禁、交付清单）、`/about`、`/recorded` 只读回放（RECORDED-REFERENCE，非实时，无写控件/轮询）。
- **Owner 保留**：政策/阈值/预算（H2）、最终交付签核（E-08/E-11/H4）、Evo/Pages/提交决定。

## 6. 状态机与主循环

`READY → GENERATING → REVIEWING → AWAITING_APPROVAL → DELIVERED`；另有 `PAUSED / EXHAUSTED / CANCELLED`（8 状态）。

1. INIT/创建 run：校验 `brief.md`/`config.json`/`data/manifest.json` 与哈希；记录 `as_of`、prompt/配置/模型版本；进入 `READY`。
2. Orchestrator 产出 `plan.json` → Controller 校验 → `GENERATING`（round=1）。
3. Researcher 3 个固定子步骤（每步检查点）：`evidence`（公开摘录证据项）→ `model`（假设 + `tools/finance.py` 计算，含 `FIG-TARGET-PRICE`）→ `draft`（中英文两版，引用 `[EV-...]`/`{{FIG:...}}`；`tools/report.py` 渲染两版 + 中英文措辞检查）。
4. Controller 冻结候选并运行硬门禁（G-EVD-01、G-PIT-01、G-CIT-01、G-NUM-01、G-NUM-02、G-CMP-01）；失败 → repair packet → 下一轮。
5. 全部通过 → 全新上下文 Reviewer（合并 rubric：引用语义/时点、数字/估值/目标价假设、中英文一致性、反方风险与遗漏）；报告校验/隔离；findings → repair 或 clean。
6. clean（0 未解决 BLOCKER/MAJOR，1 次干净评审）→ `AWAITING_APPROVAL`；Owner 页面批准 → 最终 manifest 校验通过 → `DELIVERED`，导出 `output/<run_id>/`。
7. 预算（轮次 3、每步尝试 2、单次调用 90s、每轮工具 ≤25、总 active 900s）在转换边界检查；超限 `EXHAUSTED`（不是完成）。

## 7. 门禁与契约（详见 `task.md` 与 `references/`）

- 10 组门禁：G-IN-01、G-EVD-01、G-PIT-01、G-CIT-01、G-NUM-01、G-NUM-02、G-CMP-01、G-RPT-01、G-MAN-01、G-UPD-01。
- 硬门禁防客观错误：公开来源白名单/引文匹配、时点、引用覆盖（两版分别）、数字一致性（两版+目标价）、模型不变量与目标价推导、结构/披露/免责/禁用词（含评级词）、评审覆盖、manifest 哈希绑定、更新幂等。
- 契约文件：`data/manifest.json`、`output/evidence/index.json`、`output/model/outputs.json`、`output/reviews/round-XX/review.json`、`output/delivery-manifest.json`（schema 见 `task.md` §6）。

## 8. 更新、恢复与版本

- **暂停**：请求后在当前步骤完成并提交检查点的安全边界进入 `PAUSED`；恢复先对账（状态/trace/产物/输入哈希/版本），通过则回到 `resume_state`，暂停时长不计 active。
- **崩溃恢复**：`state.json` 原子写 + `trace.jsonl` 哈希链；恢复分类 verified/pending/running/missing/inconsistent；不一致进入 `BLOCKED` 提示 Owner 取消/新建。
- **更新事件**：2026Q3 季报（`data/updates/moore_2026q3/`）通过页面按钮显式触发（无后台自唤醒）；`trigger_key` 幂等；新 run 的 `as_of` 取实际披露日；重审 `financials/valuation/summary`，`business/industry/risks` 仅证据未变并复检后复用。
- **Evo**：D-09=A 不启用经验注入，仅记录反馈；文档与 `/about` 明确"未实现完整 Evo"。

## 9. 部署与仓库

- GitHub 仓库：`https://github.com/lcy09/iAnal`（public，无 LICENSE）。
- 本地 Live（D-07=A）；GitHub Pages 静态回放（已确认启用，E-13：真实 Live run 交付后发布，`STATIC 回放，非实时`）。
- 手工 push 流程与本地`.env`/Opencode 步骤见工作区手册 `..\Manual&Guideline\Manual\`。
