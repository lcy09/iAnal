# task.md — iAnal / evident-research 实施计划与契约（P1，H2 审阅稿）

> 版本：v1.0｜日期：2026-12-20｜阶段：P0–P5 全部完成；P0–P5 与修订提交均已 push（最新 `6934a61`）；**GitHub Pages 静态回放已上线并匿名验证通过：https://lcy09.github.io/iAnal/（E-13，`STATIC 回放，非实时`）**；377 项测试通过；H3/H4 已由 Owner 确认通过；README 已清理为仅项目流程与功能并署名 **刘承禹 / 学号 26210660033**；引用可见标签紧凑为 `EV-001`（内部六位 ID 不变）；最终文档/截图/签核提交已本地 commit，待 Owner 最终 `git push`
> 配套：`docs/company-brief.md`、`docs/architecture.md`、`docs/roles-and-workflow.md`、`docs/owner-log.md`
> 适用范围：课程作业级 Demo（3 个 LLM Agent + Python Controller + 确定性门禁；本地 Live + GitHub Pages 静态回放；不做公网 Live 托管）

---

## 1. 已锁定前提（不得在 P2–P5 擅自改动）

| 项 | 确认值 |
|---|---|
| 公司/项目 | 公司 **iAnal**（`company_id=ianal`）；项目名 `evident-research` |
| 仓库 / 本地目录 | `https://github.com/lcy09/iAnal`（public，无 LICENSE）；`G:\G CodeWorkspace\iAnal\Evident Research`（已存在 `.git`，分支 `main`） |
| 运行环境 | Windows PowerShell、Python **3.13.1**、Microsoft Edge；不使用 Docker / 公网 Live 托管 |
| 推送分工 | AI 本地配置 remote `git@github.com:lcy09/iAnal.git`、写文件、commit（**不 push**）；Owner 手工 `git push` 并输入 passphrase（不启用 ssh-agent）；Git 身份 `lcy09` / `61619408+lcy09@users.noreply.github.com` |
| 研究对象 | 摩尔线程（688795.SH，上交所科创板）；公开财报及其他公开可收集材料；`as_of=2026-09-30`；2026Q3 季报作为更新事件（仅 linked update run 使用，新 run 取实际披露日为 `as_of`） |
| 报告 | **中英文各一份**：`memo.zh.html`、`memo.en.html`；章节：摘要、商业模式、行业与竞争、财务分析、估值与目标价（区间/情景/敏感性）、风险与反方观点、附录；**无催化剂、无评级**；**含目标价**（`FIG-TARGET-PRICE`，演示性模型输出） |
| LLM | **Opencode Go 订阅**；`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`；`LLM_MODEL=deepseek-v4.1-flash`；key 已有，由 Owner 写入本地 `.env`（不入库/不入聊天）；Privacy Region 已设 Global |
| 团队 | 3 个 LLM Agent：Orchestrator、Researcher（取证→建模→中英文撰写 3 子步骤）、Reviewer（每轮全新上下文）；纯 Python Controller + 门禁；Owner 保留签核 |
| 政策/预算（D-08=A） | `required_clean_reviews=1`；`blocking_severities=[BLOCKER,MAJOR]`；`max_rounds=3`；`max_attempts_per_step=2`；`llm_timeout_seconds=90`；`max_tool_calls_per_round=25`；`max_total_active_seconds=900`；`limit_check=step_boundary`；引用覆盖 100%；数值容差 0；`allow_rating=false`；`allow_target_price=true` |
| 审批/经验（D-09=A） | 必须 Owner 在页面点击「批准交付」；`POST /feedback` 仅记录（`data/experiences.json`，`enabled=false`），不自动注入；不做完整 Evo；README/docs/about 写明「未实现完整 Evo」 |
| 证据与公开（D-07/D-11/D-12） | 本地 Live；GitHub Pages 静态回放已启用并上线（E-13）；D-11 标准证据包（1 次 live 导出 + 关键截图，不要求录屏）；D-12 README 署名：**刘承禹 / 学号 26210660033**（Owner 已提供） |

---

## 2. 目标目录结构（P1 现状 + P2–P5 待实现）

```text
Evident Research/
  README.md  task.md  requirements.txt  .env.example  .gitignore
  app/                          # P2–P3：main.py, api/routes.py, core/*, tools/*, agents/*, templates/*, static/*
  prompts/                      # orchestrator.md, researcher.md, reviewer.md, writing_rubric.md
  references/                   # review_rubric.md, severity_policy.md, prohibited_wording.md, data_policy.md
  data/
    companies/moore_threads/    # brief.md, config.json, manifest.json, sources/*.md
    updates/moore_2026q3/       # manifest.json, sources/*.md
    recorded/                   # P5：RECORDED-REFERENCE 只读快照（2 个真实已交付 run + index.json；scripts/make_recorded.py 生成）
    raw/                        # 本地完整 PDF（gitignored，不入库）
  output/                       # P4：真实 Live 交付导出（run-20261220-073111-4d80ea 首次覆盖 / run-20261220-074031-050f5c 2026Q3 更新，均 DELIVERED）
  docs/                         # company-brief / architecture / roles-and-workflow / verification / owner-log / screenshots/
  scripts/                      # smoke_llm.py、build_manifests.py（P1）；make_recorded.py、export_evidence.py（P3）
  tests/                        # P1 契约测试 + P2/P3 测试
  .github/workflows/            # P5：ci.yml、pages.yml
```

**禁止提交**：`.env`、`runs/`、`data/raw/`、`.venv/`、缓存/日志、私钥/token。**不得创建 LICENSE**。

---

## 3. 数据契约与输入（已冻结候选，H1 审阅）

### 3.1 项目 brief：`data/companies/moore_threads/brief.md`
字段：`project_id=evident-research`、`company_id=ianal`、标的（摩尔线程/688795.SH）、`report_type=initiation`、`as_of=2026-09-30`、`report_languages=["zh-CN","en"]`、必需章节（summary/business/industry/financials/valuation/risks/appendix）、排除项（催化剂、评级）、关键问题 5–8 条、范围外、已知限制、免责声明版本、Owner 签核引用。

### 3.2 运行配置：`data/companies/moore_threads/config.json`（Owner 批准、冻结）
关键字段：
- `config_version`、`template_version`、`report_languages`
- `sections.required=[summary,business,industry,financials,valuation,risks,appendix]`；`sections.removed=[catalysts]`；`sections.rating.allowed=false`；`sections.valuation.target_price.allowed=true`（figure id `FIG-TARGET-PRICE`；必须标演示用途、`rating=null`）
- `policy`：`required_clean_reviews=1`、`blocking_severities=["BLOCKER","MAJOR"]`、`minor_findings="listed_as_known_limitations"`、`citation_coverage_required=1.0`、`numeric_tolerance_abs=0.0`、`owner_signoff_required=true`、`allow_rating=false`、`allow_target_price=true`、`clean_requires_zero_open=["BLOCKER","MAJOR"]`
- `budgets`：`max_rounds=3`、`max_attempts_per_step=2`、`llm_timeout_seconds=90`、`max_tool_calls_per_round=25`、`max_total_active_seconds=900`、`limit_check="step_boundary"`
- `checks.required`：10 组门禁 ID（见 §5）
- `disclaimers`：D-10 已批准中英文文本（`references/prohibited_wording.md` 同源）
- `updates`：见 §7
- `paths`：`runs_dir="runs"`、`output_dir="output"`、`data_dir="data/companies/moore_threads"`
- `model_policy`：`provider="opencode"`、`subscription="go"`、`model_id="deepseek-v4.1-flash"`、`session_header="x-opencode-session"`、`user_agent="iAnal-demo/0.1"`

### 3.3 冻结输入清单：`data/companies/moore_threads/manifest.json`
每来源一条：`source_id`、`title`、`publisher`、`doc_type`、`fiscal_period`、`entity`、`published_at`、`available_at`、`retrieved_at`、`origin="public"`、`source_url`、`language`、`locator_scheme`、`license_note`、`excerpt_file`、`sha256`、`size_bytes`。规则：
- 初始 manifest 中所有 `available_at <= 2026-09-30`；
- `excerpt_file` 指向 `data/companies/moore_threads/sources/<source_id>.md`，其 `sha256` 必须与文件一致；
- 只收必要短摘录/表格与来源信息；完整 PDF 放 `data/raw/`（不入库、不提交）；
- 2026Q3 季报在 `data/updates/moore_2026q3/manifest.json`（`published_at`/`available_at` 晚于 `as_of=2026-09-30`；`event_type="quarterly_report"`、`event_natural_key`、`trigger_key` 输入、`parent` 由 run 记录）。
- **P1 冻结现状**：初始 manifest **17 条**来源（`data/companies/moore_threads/sources/`），更新 manifest **4 条**来源（`data/updates/moore_2026q3/sources/`）；各摘录文件头部元数据表由 `scripts/build_manifests.py` 解析并重算 `sha256`/`size_bytes` 写入 manifest；官方 PDF 4 份仅存本地 `data/raw/`（gitignored），摘录引文/页码已按官方 PDF 核对。

### 3.4 更新事件：`data/updates/moore_2026q3/`
- 事件：摩尔线程 2026Q3 季报（公开披露摘录）；`published_at=2026-10-28`、`available_at=2026-10-29`（交易所公告页日期）；
- `payload_sha256 = sha256(JSON array（按 source_id 排序）of {"source_id","sha256"} for all update sources，紧凑 JSON/UTF-8)`；
- `trigger_key = sha256(project_id + "|" + event_type + "|" + event_natural_key + "|" + available_at + "|" + payload_sha256)`；当前值 `2328f3927ef2c5b856b66d728389d1beddbfa3e1740779bc889961c3c6ef73c4`（见 manifest；e2e 时由 `updates` 模块按同一算法复算校验）；
- linked update run 的 `as_of = available_at`（实际披露日）；重复触发返回同一 run；
- 页面按钮/CLI 显式调用 runner（不做后台 watcher 自唤醒）。

---

## 4. Agent 与 LLM 客户端契约

### 4.1 Orchestrator（LLM）
- 输入：brief、配置摘要、历史 findings、预算；输出 JSON：`plan.json`（`chapter_focus`、`evidence_questions`、`model_scope`、`scenario_count`）或 `repair.json`（finding 列表 → 目标子步骤 + 验收条件）。schema 校验失败可重试（受 `max_attempts_per_step=2` 约束）。

### 4.2 Researcher（LLM，3 个固定子步骤，每步落检查点）
- `evidence`：从 `data/` 冻结摘录抽取证据项（`evidence_id=EV-xxxxxx`、`source_id`、`doc_type`、`fiscal_period`、`origin=public`、`source_url`、`locator`、`quote`（短引文）、`published_at`、`available_at`、`is_estimate`、`basis` 等）；quote 必须能在冻结摘录中匹配。
- `model`：输出 `assumptions.json`（每条 `assumption_id`、`text`、`basis`、`is_estimate=true`），调用 `app/tools/finance.py` 计算标准化表、比率、DCF、comps、敏感性、**目标价**并生成 figure registry（`figure_id`、`metric`、`value`、`display`、`unit`、`period`、`formula`、`inputs`、`computed_by`、`rounding`；目标价 `FIG-TARGET-PRICE` 含 `is_illustrative=true`、`rating=null`、`assumption_ids`、`method`）。**数字只能由工具产生**。
- `draft`：分别生成 `draft.zh.md`、`draft.en.md`（同一 evidence 与 figure registry），事实句挂 `[EV-xxxxxx]`、数字用 `{{FIG:xxxx}}` 占位；禁止评级词、禁止催化剂章节；描述性内容不得超出登记证据。

### 4.3 Reviewer（LLM，每轮全新上下文）
- 只读冻结候选（`cand-<hash8>`）+ 证据快照 + `references/review_rubric.md`；不读 Researcher 草稿目录。
- 输出 `review.json`：`report_id`、`reviewer_role`、`run_id`、`round`、`candidate_id`、`candidate_hash`、`evidence_set_hash`、`input_version{data_manifest_hash,config_hash,brief_hash}`、`verdict`（`clean|findings`）、`findings[]`（`finding_id`、`severity` ∈ BLOCKER/MAJOR/MINOR/NOTE、`category`、`language` ∈ zh/en/both、`location`、`observation`、`evidence_refs`、`required_fix`、`acceptance_check`）。
- 评审范围：引用是否真的支持结论、时点、数字/估值/目标价假设、中英文两版数字与关键结论一致、反方风险与遗漏、披露/免责/禁用词；每条 finding 必须可定位、可验收。

### 4.4 LLM 客户端（`app/agents/llm_client.py`）
- OpenAI 兼容 POST `{LLM_BASE_URL}/chat/completions`；从 `.env` 读 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`、`LLM_TIMEOUT_SECONDS`（默认 90s）；绝不打印/记录 key。
- 请求头：`Authorization: Bearer <key>`、`Content-Type: application/json`、`User-Agent: iAnal-demo/0.1`、`x-opencode-session: <run_id>`（**Go 路线必填**，缺失 400 `MissingSessionID`；每个 run 内稳定）。
- 超时/网络失败/JSON schema 不合法 → 在当前步骤 attempt 内重试（最多 2 次尝试）；仍失败按 Controller 策略处理；错误信息脱敏（不含 key/Authorization）。
- 解析响应 `choices[0].message.content`（JSON 解析 + Pydantic 校验），并记录 `usage`（`prompt_tokens`、`completion_tokens`、`cost`、`opencode.allowance` 若存在）到 trace/预算摘要。
- 费用与额度约束：每 run 预算（§6）内；不绕过 Go 限额；不调用 `-free` 模型（外部客户端 403）。

---

## 5. 确定性门禁（10 组；由 Controller 在转换点调用）

| 门禁 ID | 核心检查 | 失败处理 |
|---|---|---|
| G-IN-01 | `brief.md`/`config.json`/`data/manifest.json`（及 update manifest）存在、schema 合法；`report_languages` 含中英文；必需章节含估值/目标价、不含催化剂；`as_of` 合法；来源文件 `sha256` 与 manifest 一致；`origin=public`/`source_url`/`license_note` 齐全 | 不创建 run / 返回明确字段错误 |
| G-EVD-01 | 每条证据含 source_id/locator/quote/日期/source_sha256/source_url；quote 规范化后在冻结摘录中匹配；来源白名单；重复合并；摘录长度受控 | 指出 evidence_id 与原因；repair |
| G-PIT-01 | 每条被引证据 `available_at <= as_of`；初始 run 不得用 2026-09-30 后资料（2026Q3 仅 update run）；估算/假设显式标注 | 列违规证据与日期；repair |
| G-CIT-01 | 中英文两版各自所有事实/数字绑定有效 `EV-*`/`FIG-*`；未知 ID 0；必需段落覆盖率 100%；无悬挂引用 | 按语言列出未覆盖位置；repair |
| G-NUM-01 | 两版每个数字（含目标价）都能在 figure registry 找到；值/单位/币种/期间/舍入一致；两版一致；无未登记数字 | 列语言/位置差异；repair |
| G-NUM-02 | 独立重算：会计勾稽、比率、DCF（PV/终值/WACC>g/现金流）、comps 统计、敏感性、目标价公式/假设/舍入/`rating=null`、NaN/空值 | 标出公式/表；repair |
| G-CMP-01 | 两版必需章节齐全（无催化剂/无评级章节）；免责/来源/无关联未受委托/非投资建议/`as_of`/已知限制存在；评级词（中英文）与个性化买卖指令 0 命中；目标价旁有演示性标注 | 按语言列缺失/命中；repair |
| G-RPT-01 | Reviewer 报告 schema 合法；身份字段匹配当前 run/round/candidate_hash/input_version；报告覆盖中英文两版与目标价；有效报告才计入 clean；缺报告阻塞重试；无效/重复/迟到报告隔离 | 未 clean → repair/重试；耗尽 → `EXHAUSTED` |
| G-MAN-01 | manifest 字段完整（company.id=ianal、project=evident-research、languages）；两版 artifact 哈希与磁盘一致；候选/输入/证据/模型/目标价/报告/签核绑定一致；`rating=null`；`open_findings` 无 BLOCKER/MAJOR；`workflow_outcome` 与状态一致 | 不进入 `DELIVERED`；列不一致项 |
| G-UPD-01 | `trigger_key` 幂等（已有则返回既有 run，不消耗预算）；新事件带 event_type/event_natural_key/published_at/available_at 与摘录 manifest；新 run `as_of=available_at`；未知事件全量失效 | 重复直接返回既有 run；字段缺失拒绝 |

**失败处理原则**：门禁 findings 与 Reviewer findings 合并为 repair packet（带 `finding_id`、定位、`required_fix`、`acceptance_check`）→ 下一轮 `GENERATING`；每轮新候选 `candidate_hash` 变化 → `clean_streak` 清零；`MAJOR/BLOCKER` 未清不得交付；`MINOR` 记入 manifest `known_limitations`。

---

## 6. 状态机、预算与停止规则

### 6.1 状态（8）
`READY`（run 创建、输入冻结）→ `GENERATING`（Researcher 子步骤，记录 round/substep/attempt）→ `REVIEWING`（候选冻结，门禁 gates + 评审 reviewer）→ `AWAITING_APPROVAL`（1 次干净评审，待 Owner 页面签核）→ `DELIVERED`（批准 + G-MAN-01 通过，导出 `output/<run_id>/`，终态）；`PAUSED`（安全边界，可恢复）；`EXHAUSTED`（预算耗尽，非完成）；`CANCELLED`（Owner 取消）。
- 转换：每次 `state_revision += 1`；单写锁 + `expected_revision`；不允许未知事件/非法状态跳转。
- `AWAITING_APPROVAL`：Owner `approve` → `DELIVERED`；`reject`（带意见）→ repair packet，预算内 `GENERATING`；`cancel` → `CANCELLED`。
- 终态不自动恢复；新信息只通过新 linked update run 处理。

### 6.2 预算（D-08=A 锁定）
- `max_rounds=3`（1 次生成 + 最多 2 轮修复；同一候选额外干净复评若启用也计轮）；`max_attempts_per_step=2`；`llm_timeout_seconds=90`；`max_tool_calls_per_round=25`；`max_total_active_seconds=900`（不含 `PAUSED`）；`limit_check=step_boundary`（派发前与推进前检查，不抢占进行中调用；超限 `EXHAUSTED`）。
- 轮次/尝试/调用/工具/时长预算计数写入 state、trace、manifest 摘要。

### 6.3 暂停 / 恢复 / 取消 / 崩溃恢复
- 暂停：`POST /pause` 设置 `pause_requested=true`；在当前步骤完成并提交检查点后的安全边界进入 `PAUSED`（记录 `resume_state`、`next_step`、revision、预算快照；不打断在途调用）。
- 恢复：`POST /resume` 或启动检测到中断后（页面显示「可恢复」）→ 对账：校验 `state.json`/`state.bak.json`、`trace.jsonl` 完整性、已登记产物哈希、pending/running 任务、输入哈希；分类 verified/pending/running/missing/inconsistent；通过则回到 `resume_state` 继续（paused 时长不计 active）；不一致 → 保持 `PAUSED` 并显示原因由 Owner 取消/新建（不做迁移机制）。
- 取消：`POST /cancel` 任意非终态 → `CANCELLED`；与暂停区分。
- 原子写：临时文件 + fsync + `os.replace`；`trace.jsonl` 追加 seq/prev_hash 链；不完整写入恢复时忽略/隔离。

---

## 7. 更新事件（2026Q3 季报）与幂等

- 触发：页面「模拟 2026Q3 季报更新」按钮 / CLI 显式调用 `POST /api/runs`（`request_type=update`、`parent_run_id`、`event_id`/`trigger_key`）；不做后台 watcher 自唤醒。
- `trigger_key` 算法：`sha256(project_id + "|" + event_type + "|" + event_natural_key + "|" + available_at + "|" + payload_sha256)`，其中 `payload_sha256 = sha256(按 source_id 排序的更新来源 [{"source_id","sha256"}...] 的紧凑 JSON/UTF-8)`（与 `scripts/build_manifests.py`、`data/updates/moore_2026q3/manifest.json` 一致）；已存在 → 直接返回既有 run（HTTP 200 + existing），不新建、不重复消耗。
- 新 run：`as_of = event.available_at`（实际披露日）；`parent_run_id` 关联；完整重跑流程并产出自己的 manifest；中英文两版。
- 受影响章节：`financials`、`valuation`（含目标价/估值区间）、`summary` 必须重生成并重审；`business`、`industry`、`risks` 仅当相关证据哈希未变且经 Controller 复检后可复用；未知事件全量失效；**无 `catalysts`**。
- 演示要求：同一事件连续触发两次 → 仅 1 个 linked run。

---

## 8. Web 页面与 API 契约

### 8.1 页面（Jinja2 + 原生 JS/CSS，无 npm；Edge 可读）
- `GET /`：首页（预设任务：摩尔线程首次覆盖 / 2026Q3 季报更新；模式徽标 LIVE / RECORDED-REFERENCE；`开始研究`；历史 run；README 链接）。
- `GET /runs/{run_id}`：工作台（状态步骤条、预算：轮次/LLM 调用/工具/active 秒、时间线、标签页：报告预览 + **中文/英文切换** + 引用弹窗、证据表、模型与图表/目标价、findings、manifest；按钮：暂停/恢复/取消；`AWAITING_APPROVAL` 时：批准交付 / 要求修改并填意见 / 取消；反馈框）。
- `GET /about`：架构、角色、诚实标注、裁剪说明、`未实现完整 Evo`。
- `GET /recorded`（或 `/runs/recorded-...`）：只读回放 `RECORDED-REFERENCE`。
- P4+：静态回放页（GitHub Pages 构建）：`STATIC 回放，非实时`。

### 8.2 API（同源 JSON）
| 方法&路径 | 作用 | 约束 |
|---|---|---|
| `POST /api/runs` | 创建 run（`company_id`、`request_type` initiation/update、可选 `parent_run_id`/`event_id`/`trigger_key`） | 校验输入/哈希；无 key 且请求 LIVE 返回 409 提示；重复触发幂等 |
| `GET /api/runs` / `GET /api/runs/{id}` | 列表 / 状态摘要（status、round、budgets、current_step、findings 摘要、mode、updated_at） | 不返回 key、绝对路径或未导出内容 |
| `POST /api/runs/{id}/pause` / `resume` / `cancel` | 暂停/恢复/取消 | 状态守卫；重复请求 409/无副作用 |
| `POST /api/runs/{id}/approve` / `reject` | Owner 批准交付 / 要求修改（意见） | 仅 `AWAITING_APPROVAL`；approve 触发 G-MAN-01 |
| `POST /api/runs/{id}/feedback` | 记录反馈（D-09=A 不注入） | 只写记录；不改变门禁/提示词 |
| `GET /api/runs/{id}/artifacts/{name}` | 返回报告 HTML（zh/en）、证据 JSON、模型 CSV、评审、manifest | 路径白名单防穿越 |

> 前端每 1.5s 轮询 `GET /api/runs/{id}` 更新界面；所有操作按钮调用 API 并按返回刷新。

---

## 9. 配置摘要与产物文件

### 9.1 `.env`（本地，不入库；模板 `.env.example`）
`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`、`LLM_API_KEY=oc_sk_...`、`LLM_MODEL=deepseek-v4.1-flash`、`LLM_TIMEOUT_SECONDS=90`、`APP_HOST=127.0.0.1`、`APP_PORT=8000`。

### 9.2 运行态（`runs/<run_id>/`，gitignored）
`state.json`（+`state.bak.json`）、`trace.jsonl`、`work/round-XX/...`（Researcher 草稿/Reviewer 报告）、`frozen/cand-<hash8>/`、`quarantine/`、`recovery/`。
state 字段：`schema_version`、`project_id`、`run_id`、`request_id`、`parent_run_id`、`run_type`、`state`、`state_revision`、`round`、`attempts`、`budgets`、`current_step`、`substep`、`pause_requested`、`resume_state`、`brief_hash`、`config_hash`、`data_manifest_hash`、`update_manifest_hash?`、`as_of`、`package_version`、`candidate{candidate_id,candidate_hash}`、`clean_streak`、`findings[]`、`pending_work[]`、`owner_signoff?`、`outcome?`。

### 9.3 交付导出（`output/<run_id>/`，提交）
`memo.zh.html`、`memo.en.html`、`evidence/index.json`、`model/outputs.json`、`model/tables/*.csv`、`reviews/round-XX/review.json`、`delivery-manifest.json`、`delivery-manifest.sha256`。
- 证据项：`evidence_id`、`source_id`、`doc_type`、`fiscal_period`、`origin="public"`、`source_url`、`locator`、`quote`、`quote_hash`、`published_at`、`available_at`、`source_sha256`、`is_estimate`、`derived_from`。
- figure registry：`as_of`、`currency=CNY`、`units`、`figures[]`（`figure_id`、`metric`、`value`、`display`、`unit`、`period`、`formula`、`inputs`、`computed_by`、`rounding`）、`target_price{...}`、`assumptions[]`、`tables[]`。
- manifest：`manifest_version`、`company{id:ianal,name:iAnal}`、`project:"evident-research"`、`run{run_id,request_type,parent_run_id,outcome,mode,as_of,created_at}`、`versions{prompt_version,config_hash,template_version,report_languages}`、`inputs{data_manifest_hash,brief_hash}`、`candidate{candidate_id,candidate_hash}`、`evidence{evidence_set_hash,count,origin:"public"}`、`model{outputs_hash,tables,target_price_figure:"FIG-TARGET-PRICE",rating:null}`、`artifacts[]`（`memo.zh.html`/`memo.en.html`/evidence/model 等路径+role+sha256）、`checks[]`、`reviews[]`、`clean_review_streak`、`open_findings`、`known_limitations`、`owner_signoff{required,status,signed_by,signed_at,decision_ref}`、`workflow_outcome`、`research_view_ref[]`。
- 交付前必须通过 `G-MAN-01`；`workflow_outcome` 与报告结论分开记录；`research_view_ref` 指向两版报告摘要锚点。

---

## 10. 测试计划（P2 起落地；确定性 fixture 与真实 live 分开报告）

| 类别 | 测试点 | 方式 / 通过标准 |
|---|---|---|
| 数值不变量 | 会计勾稽、比率、DCF（PV/终值/WACC>g/现金流）、comps、敏感性、目标价推导、单位/舍入 | 确定性测试 fixture（虚构数值，非演示数据）+ `tools/finance.py`；已知错误全拦截，正确 fixture 通过，目标价可复算且 `rating=null` |
| 证据/引用门禁 | 引文不存在、定位缺失、未登记来源/URL、摘录超长、未知 EV/FIG、任一中英文版覆盖不足 | fixture 证据库 + 双语草稿；门禁按语言/位置报错；修复后通过 |
| 时点门禁 | `available_at > as_of`、初始 run 使用 2026Q3 季报、修订数据；update run 用新 as_of | 带日期 fixture（含摩尔线程 2026Q3 事件）；初始 run 拦截；update run 通过 |
| 结构/披露/措辞 | 任一版缺必需章节、误加催化剂/评级、缺免责/来源/无关联/未受委托/as_of、评级词、目标价缺演示标注 | 模板/草稿 fixture；`G-CMP-01` 失败并按语言列命中 |
| 中英文一致性 | 仅一版缺章节；同一 figure 两版数字不同；目标价/免责/关键结论不一致 | 双语 fixture + 门禁 + Reviewer 报告；定位到语言；修复后通过 |
| 状态机与守卫 | 非法转换、越权跳过审批、重复批准 | `test_state_machine` + API；非法请求被拒且状态不变 |
| 预算/超时 | 轮次耗尽、单次调用超时重试、工具次数上限、active 时长超限 | 可注入时钟/假 LLM；边界到 `EXHAUSTED`，不导出成功 manifest |
| 评审隔离 | 候选变化清零 `clean_streak`；旧 round/candidate/重复报告 | fixture 报告；移入 quarantine；不计 clean；不扣无关额度 |
| 并发/重复操作 | 同时两次 `/approve`、两次 `/cancel`、双击「开始研究」 | API 并发测试；仅一个生效，其余 409/无副作用 |
| 暂停/重启恢复 | 子步骤中途暂停、写一半临时文件、重启后恢复、对账失败 | fixture + live 演练；从最后检查点继续；半写入忽略；不一致显示原因；暂停不计时 |
| 嵌套/单层调用与缺返回 | 缺必需子步骤产物、返回身份不符 | 阻塞推进、不进入评审/交付 |
| 更新幂等 | 2026Q3 季报 linked run（新 as_of 取实际披露日）；重复 event 不新建；失效 `financials/valuation/summary`；`business/industry/risks` 需校验复用；未知事件全量失效且无 `catalysts` | `test_updates` + 页面演示；仅 1 个 linked run；父子关联 |
| manifest 校验 | 缺字段、哈希篡改、未解决 BLOCKER 却标 DELIVERED、缺签核 | fixture manifest；`G-MAN-01` 失败不进入 `DELIVERED` |
| API/页面冒烟 | 首页、工作台、artifact 白名单（防路径穿越）、无 key 提示、回放只读 | FastAPI TestClient；通过，不泄露 key/绝对路径 |
| Live 证据（单独记录） | 真实 live run（摩尔线程、中英文两版、目标价、无评级/催化剂）、暂停/恢复、2026Q3 更新、Owner 签核、GitHub Pages 静态回放匿名访问 | 浏览器实测 + 截图 + `output/` + Pages URL；live/recorded 标注清楚，失败如实记录 |

---

## 11. 构建顺序（H1/H2 已通过；P2–P4 已完成并 push；P5 本地实现完成、待 Pages 部署）

- **P2 后端内核与工具** — ✅ **已完成（2026-12-20）**：`app/core/*`（state/budget/store/artifacts/inputs/gates/manifest/recovery/updates/controller/errors）、`app/tools/*`（finance 含 CLI、evidence、pit、citations、wording、report、docparse）、`app/api/routes.py`、`app/main.py`；测试 fixture（`tests/p2_fixtures.py`）与单测；退出条件：**280 tests OK（unittest + pytest；合成 fixture，无真实 LLM 调用）**。新增文件清单与结果见 `docs/verification.md` §2.6–§2.7；`.gitignore` 增补忽略 `data/experiences.json`。已由 Owner 手工 `git push`（`82889df`）。
- **P3 Agents 与中英文 Web 界面** — ✅ **已完成（2026-12-20）**：`app/agents/*`（`llm_client`/`orchestrator`/`researcher`/`reviewer`/`pipeline`/`catalog`/`mock_llm`/`common`）、Jinja2 页面（首页/工作台/about/回放）与原生 JS/CSS（轮询、按钮、中英文切换、引用弹窗）、`app/core/recorded.py` 与只读回放端点、`scripts/make_recorded.py`/`export_evidence.py`；**370 项自动化测试通过（P1 21 + P2 259 + P3 90）**；mock LLM 初始/更新干跑与真实 LLM 小样冒烟结果见 `docs/verification.md` §2.8。退出：页面/接口对接完整链路（mock 级）、双语/目标价渲染正确、回放只读、无 key 提示正确。已由 Owner 手工 `git push`（`6e8f83a`）；P4 真实 Live 交付与演练已完成。
- **P4 真实 Live run、恢复与更新** — ✅ **已完成（2026-12-20）**：本地 `uvicorn` + 真实 `.env`；E-07 复跑 OK；首次覆盖 `run-20261220-073111-4d80ea` 经“暂停→停止服务→重启→对账恢复→从检查点继续”后到 `AWAITING_APPROVAL`（round 2 clean，10 次真实 LLM 调用，9 组门禁 pass），由 **Owner 本人在页面点击「批准交付」** → `DELIVERED`；2026Q3 linked update `run-20261220-074031-050f5c`（parent=上述 run，as_of=2026-10-29）重复触发返回同一 run（仅 1 个 linked run），round 1 clean 后由 Owner 页面批准 → `DELIVERED`；`output/<run_id>/` 各 14 个文件、`G-MAN-01` 0 findings、审计 JSON 与 10 张截图齐全；修复暂停 checkpoint 竞态与 Reviewer update 时点规则（详见 `docs/verification.md` §2.9）。已由 Owner 手工 `git push`（`1c652b7`）；P5 见下。
- **P5 文档、GitHub Pages 静态回放与提交** — ✅ **已完成（2026-12-20，E-13 通过；H3/H4 经 Owner 确认通过）**：`data/recorded/` 两个真实已交付 run 的 RECORDED-REFERENCE 快照；`scripts/build_pages.py` + `app/templates/static_pages/` + `app/static/{static_pages.css,replay.js}` 生成 40 文件纯静态只读站点（相对链接、每页 `STATIC 回放，非实时`、无 Live/写表面/key）；`.github/workflows/ci.yml` 与 `pages.yml`（升级 checkout@v7 等支持 SHA-256）；Owner 启用 Pages 并 push，CI run `50633974679` 与 Pages run `50633974697` success；`tests/test_pages_p5.py` 7 项（总 **377 tests OK / 377 passed**）。匿名访问 https://lcy09.github.io/iAnal/ 验证通过（首页/列表/关于/2 详情/4 个静态 memo/36 链接全 200/未知路径 404 自定义页/无 cookie/无 key），4 张匿名截图与完整记录见 `docs/verification.md` §2.10。Owner 反馈修订（`6934a61`）：README 清理为仅项目流程与功能并署名刘承禹/26210660033；引用可见标签改为紧凑 `EV-001`（内部六位 ID/锚点不变），CI/Pages 重部署与匿名复核通过。最终文档提交已本地 commit，待 Owner 最终 `git push`；ZIP 按需。
- 每阶段 AI 完成本地 commit（不 push），Owner 按 `Manual&Guideline\Manual\Git手工Push操作指南.md` 手工 `git push`（首次 `git push -u origin main`，输入 passphrase）。

---

## 12. 完成定义（与 `方案B-详细架构与人工事项.md` §7.3 一致）

- 浏览器可完成：摩尔线程预设 → Live 运行 → 3 子步骤/门禁/Reviewer → 待审批 → Owner 批准 → `DELIVERED`，页面与 `output/<run_id>/`、manifest 一致；
- 中英文两版、含估值区间与目标价、无催化剂/无评级、公开来源与 `as_of`/免责齐全；
- 测试全绿（含双语一致性、目标价、恢复、并发、隔离、更新幂等、manifest）；
- 1 次真实 Live 交付 + 暂停/恢复（含重启）+ 2026Q3 更新幂等 + 截图/记录；
- GitHub Pages 静态回放已发布并匿名验证（E-13）；
- 无 secrets/私有数据入库；`.env`/`runs/`/`data/raw/` 被忽略；Git 历史完整（非浅克隆）；AI 不 push，Owner 手工 push 成功。

---

## 13. H1/H2 审阅提示与签核结果

- **H1**：`docs/company-brief.md`；`data/companies/moore_threads/brief.md`、`config.json`、`manifest.json`、`sources/*.md`；`data/updates/moore_2026q3/`。重点：标的与范围、`as_of=2026-09-30`、公开来源与短摘录（无整份 PDF 入库）、中英文双版、含目标价/无评级/无催化剂、免责声明。
- **H2**：`task.md`（布局、状态机、门禁、测试、构建顺序）、`prompts/*.md`、`references/*.md`、`tests/` 骨架。重点：D-08=A 锁定值、D-09=A 不启用经验注入、D-10 已批准免责/禁用词、实现范围与验收。
- 回复示例：`H1 通过；H2 通过` 或指出修改点（写入 `docs/owner-log.md` §3）。
- **签核结果（2026-12-20）**：Owner 确认 **H1 通过、H2 通过**，并确认 E-07 冒烟结果 `OK`；记录见 `docs/owner-log.md` §2–§3。
