# 验证与证据索引（Verification）

> 本文件持续追加 P0–P5 的验证证据；明确区分 `LIVE`（真实调用）、`RECORDED-REFERENCE`（真实 run 快照）、`fixture/契约测试` 与 `pending`。
> 最近更新：2026-12-20（P0/P1 已由 Owner 手工 push 至 `origin/main`；**P2 后端内核/工具/API 与 280 项确定性测试完成**，本地提交待 Owner push；P3–P5 待执行）。

## 1. 环境与输入确认（2026-12-20）

| 项目 | 值 | 来源 / 状态 |
|---|---|---|
| 本地项目目录 | `G:\G CodeWorkspace\iAnal\Evident Research` | Owner 确认 (E-02) |
| Python | 3.13.1 | `python --version` |
| 浏览器 | Microsoft Edge | Owner 确认 |
| Git | git 2.54.0.windows.1；分支 `main`；本地与远端均为 **SHA-256** 对象格式（`git rev-parse --show-object-format` → `sha256`） | 环境检查；迁移见 §2.5 |
| Git 身份 | `lcy09` / `61619408+lcy09@users.noreply.github.com` | `git config --global` |
| remote | `origin` → `git@github.com:lcy09/iAnal.git`（fetch/push，SSH）；远端 `main` 当前为 `6d37799`（P1 签核/迁移记录提交，64 位 SHA-256）；**P2 本地提交待 Owner push** | `git remote -v` / `git ls-remote` / `git log` |
| 提交状态 | P1 基线 `b4c3c9d`（全 64 位）及签核/迁移记录 `6d37799` 已由 Owner 手工 push 成功（2026-12-20）；P2 提交为本地 commit，待 Owner `git push` | `docs/owner-log.md` §4 |
| SSH 状态 | RSA 4096 公钥 GitHub 已接受；`known_hosts` 已配；私钥带 passphrase；`ssh-agent` 停用（Owner 手工 push 时输入 passphrase 成功） | `.ssh` 检查；Owner 回报“push成功” |
| LLM | Opencode Go 订阅；`deepseek-v4.1-flash`；`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`；key 由 Owner 写入本地 `.env`（gitignored，不入库）；Region Global 已设 | D-06/E-07；**冒烟通过（OK）** |
| Owner 签核 | **H1 通过、H2 通过（2026-12-20）**；E-07 冒烟 OK；H3/H4 待后续 | `docs/owner-log.md` §3 |
| P2 后端 | ✅ `app/core/`、`app/tools/`、`app/api/`、`app/main.py` 已实现；**280 项测试 OK**（合成 fixture，无真实 LLM 调用） | 见 §2.6–§2.7、§3 |
| GitHub Pages | 已确认启用（E-13，待首次真实 Live run 后发布） | Owner 确认 (D-07)；尚未发布 |
| 本地完整 PDF | `data/raw/`：2025 年报（230 页）、2026Q1（11 页）、2026H1（178 页）、2026Q3（12 页） | 已下载并提取文本核对；`data/raw/` 被 `.gitignore` 忽略，不入库 |

## 2. 数据、契约与后端验证

### 2.1 冻结数据

- 初始研究（`data/companies/moore_threads/`）：`brief.md`、`config.json`、`manifest.json`；**17 条来源摘录**（`sources/SRC-*.md`），来源包括 2025 年年度报告（官方全文）、2026Q1 季报（官方全文）、2026H1 半年报（官方全文）、上市公告书、招股说明书、新华网/新浪财经/证券时报网/华尔街见闻等公开报道及 2026-09-30 当日行情稿。
- 更新事件（`data/updates/moore_2026q3/`）：`manifest.json` + **4 条来源摘录**（2026Q3 季报官方全文 + 3 篇公开报道）；`published_at=2026-10-28`、`available_at=2026-10-29`，`as_of` 规则 `event.available_at`。
- 初始 manifest 中所有来源 `available_at <= 2026-09-30`；更新 manifest 中所有来源 `available_at > 2026-09-30`；两套来源互不混用。
- 摘录只保存短引文/表格与来源信息：`>` 引文行最长为 128 字符（上限 160）；完整第三方 PDF 只存本地 `data/raw/`（gitignored）。
- 摘录文件 `sha256`/`size_bytes` 由 `scripts/build_manifests.py` 从文件字节计算并写入 manifest；重新运行后 manifest 稳定。
- H1 通过后仅回填 `brief.md` 的签核状态行（数据/范围/来源未变）；`config.json`、两份 manifest 与全部摘录的哈希保持不变。

### 2.2 关键哈希与幂等输入（P1 冻结）

| 对象 | 值 |
|---|---|
| `data/companies/moore_threads/brief.md` sha256 | `f88d8bcbc059a21e6a59ca479d41821910ca8e3c7be691b9130bfb370df58d0a`（H1 签核状态回填后；原 `664a2dd9…` 为回填前） |
| `data/companies/moore_threads/config.json` sha256 | `34ed9ddc44d3e1b64c177496adde6ec81f99fd35a01ab03a66dda16d4f44a041` |
| `data/companies/moore_threads/manifest.json` sha256 | `734c2a448a803cbd87fb334cbd30805e5257f9e3ac4979f3ef92b2f9543eb5ba` |
| `data/updates/moore_2026q3/manifest.json` sha256 | `f3ae96b00cfb4e24f4541410e05bfb00a12d78121b66bc122beebf2829ce9327` |
| 更新事件 `payload_sha256` | `c6e2763167290862ac4e4725e1c58a8d380659c0750a37d3e6bb3680ed418653` |
| 更新事件 `trigger_key` | `2328f3927ef2c5b856b66d728389d1beddbfa3e1740779bc889961c3c6ef73c4` |

**算法**（与 `task.md` §7、`references/data_policy.md`、`scripts/build_manifests.py` 一致）：
`payload` = 按 `source_id` 排序的更新来源 `[{"source_id","sha256"}...]` 紧凑 JSON 数组（UTF-8，`ensure_ascii=False`, `separators=(",", ":")`）；
`payload_sha256 = sha256(payload)`；
`trigger_key = sha256(project_id + "|" + event_type + "|" + event_natural_key + "|" + available_at + "|" + payload_sha256)`；
当前输入：`evident-research|quarterly_report|moore_threads_2026q3_report|2026-10-29|<payload_sha256>`。

### 2.3 关键财务数据（已按官方 PDF 页码核对）

| 期间 | 营业收入 | 归母净利润 | 扣非归母净利润 | 经营现金流净额 | 其他 |
|---|---:|---:|---:|---:|---|
| FY2025 | 1,505,525,060.52（+243.37%） | -1,000,786,499.60 | -1,088,029,876.39 | -2,956,389,729.92 | 毛利率 65.57%；研发费用 1,305,026,191.16（占 86.68%）；总资产 15,338,632,663.40；归母净资产 11,459,014,260.38 |
| 2026Q1 | 737,595,528.38（+155.35%） | 29,359,218.61 | -54,282,163.01 | -1,486,677,155.05 | 研发投入 369,024,194.64（占 50.03%）；非经常性损益合计 83,641,381.62（政府补助 70,063,809.57） |
| 2026H1 | 1,736,309,066.25（+147.42%） | -11,563,095.44 | -150,821,800.29 | -2,168,986,796.01 | 毛利率 56.95%；研发投入 769,148,100（占 44.30%）；总资产 16,923,889,302.98；存货 354,970.30 万元（占总资产 20.97%） |
| 2026Q3（仅更新事件） | 单季 1,552,307,664.26（+1773.92%）；1-9 月 3,288,616,730.51（+319.15%） | 单季 49,260,412.76；1-9 月 37,697,317.32 | 单季 20,072,415.99；1-9 月 -130,749,384.30 | 1-9 月 -3,309,197,894.09 | 1-9 月毛利率 53.71%；研发投入 1,340,258,673.60（占 40.75%）；总资产 17,743,486,683.92；归母权益 11,986,216,854.20 |

> 上述为 P1 摘录/摘录数据点摘要；具体引文、页码与计算口径见各 `SRC-*.md`。任何由原始数字派生的比率/增速在 P2+ 必须由 `tools/finance.py` 重算并登记 figure ID，报告正文不得手写数字。

### 2.4 契约测试（P1，标准库 unittest）

命令与结果（2026-12-20，SHA-256 迁移及签核回填后复跑）：

```text
python -X utf8 scripts/build_manifests.py
  -> initial manifest: 17 sources -> data/companies/moore_threads/manifest.json
  -> update manifest:  4 sources -> data/updates/moore_2026q3/manifest.json
python -X utf8 -m unittest discover -s tests -v
  -> Ran 21 tests ... OK
```

覆盖内容：
- `tests/test_data_contracts.py`：项目骨架文件存在；无 LICENSE；`.gitignore` 保护 `.env`/`runs/`/`data/raw/`/`.venv/` 等；`.env.example` 使用 Opencode Go 路线且无真实 key；config 锁定值（D-08/D-09/D-10、`required_clean_reviews=1`、预算 ≤3 轮/2 次尝试/90s/≤25 工具/900s、10 组门禁、`rating=null` 目标价）；免责声明文本；brief/config 一致；初始/更新 manifest 字段完整、来源 URL、摘录存在、字节数与 sha256 一致、引文行 ≤160 字符、时点约束（初始 ≤2026-09-30；更新 >2026-09-30）；`data/raw/` 之外无 PDF；关键 token 覆盖（FY2025/Q1/H1/Q3）。
- `tests/test_prompts_references.py`：提示词包含 `catalysts` 禁止、评级禁止、`FIG-TARGET-PRICE`、`2026-09-30`；rubric/severity 定义（BLOCKER/MAJOR/MINOR/NOTE、`required_clean_reviews = 1`、`EXHAUSTED`）；禁用词与 D-10 中英文免责声明；data policy / task 契约；文档存在；`owner-log` 记录 **H1/H2 ✅ 通过（Owner 确认）** 且不再包含待签核标记，`brief.md` 包含 `Owner H1 签核：✅ 通过`。

> 说明：本次测试全部为确定性契约/fixture 测试（使用仓库内冻结摘录与配置），**不包含任何真实 LLM 调用**；`pytest` 尚未安装，测试用标准库 `unittest` 运行，安装 `pytest` 后可直接 `pytest`。真实 LLM 冒烟（`scripts/smoke_llm.py`）由 Owner 在本地执行并回报 `OK`，结果见 §3（未记录 key）。

### 2.5 Git 历史与 SHA-256 迁移（P1 已 push；P2 本地提交待 push）

- **远端**：`origin` → `git@github.com:lcy09/iAnal.git`（SSH）。远端仓库为 **SHA-256** 仓库（GitHub 自动创建 `Initial commit` `93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`）。
- **迁移原因**：首次 push 报 `fatal: the receiving end does not support this repository's hash algorithm`（本地原为 SHA-1、远端为 SHA-256；非 SSH/key 问题）。按 Owner 确认：旧 `.git` 备份至 `C:\Users\11810\AppData\Local\Temp\opencode\EvidentResearch-git-sha1-backup-20261220`（项目外，不入库）；本地以 `git init --object-format=sha256 -b main` 重建，取回远端 `main` 并接到 `Initial commit` 之上；用本项目 `README.md`/`.gitignore` 覆盖远端占位/模板；**未 force push**。
- **迁移后历史（全部 SHA-256）**：
  - `93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`：远端 `Initial commit`（保留为父提交）。
  - `b4c3c9db5a26f5a01717ea7a2720dbc1607364d4749ce1e1989549e2b1071a1c`：P0/P1 基线（55 files changed，父提交为 `Initial commit`）。
  - `6d37799…`（全 64 位 hash 见 `git log`）：签核/迁移记录（H1/H2 通过、E-07 冒烟 OK、迁移说明、签核测试更新）。
  - 旧 SHA-1 本地提交 `02258a7`、`0ac9ba0` 从未推送、已废弃（备份于上方临时目录）。
- **push 结果（2026-12-20）**：Owner 手工执行 push 成功（回报“push成功”）；`origin/main` 现指向 `6d37799`，仓库进入 P2。**AI 从不执行 push**；后续每个阶段由 AI 本地 commit，Owner 手工 `git push`。
- **P2 提交**：P2 后端/工具/测试/文档变更已在本地 commit（hash 见 `git log --oneline`，待 Owner `git push`）。
- **工作区**：`.env`、`data/raw/`、`runs/`、`data/experiences.json` 等均被 `.gitignore` 忽略，未进入任何提交。

### 2.6 P2 后端内核、确定性工具与 API 实现（2026-12-20）

| 模块 | 内容 |
|---|---|
| `app/core/state.py` | 8 状态：`READY/GENERATING/REVIEWING/AWAITING_APPROVAL/DELIVERED` + `PAUSED/EXHAUSTED/CANCELLED`；`ALLOWED_TRANSITIONS`；`state_revision`/`expected_revision` 守卫；`PAUSED` 只可回到 `resume_state` 或取消/耗尽；终态无出边 |
| `app/core/budget.py` | D-08 锁定预算：`max_rounds=3`、`max_attempts_per_step=2`、`llm_timeout_seconds=90`（客户端超时由 P3 强制）、`max_tool_calls_per_round=25`、`max_total_active_seconds=900`、`limit_check="step_boundary"`；暂停时间不计 active；超限在边界触发 `EXHAUSTED` |
| `app/core/store.py` | 单写锁（RLock）；原子写 `state.json` + 上一份 `state.bak.json`；哈希链 `trace.jsonl`（`seq/ts/event/data/prev_hash/hash`，追加 + fsync）；`runs/_trigger_index.json`；反馈写 `data/experiences.json`（`enabled=false`, `injection=false`，gitignored） |
| `app/core/artifacts.py` | `canonical_json`/`sha256`；原子写（临时文件 + fsync + `os.replace`）；`REQUIRED_CANDIDATE_FILES`（5 个）；`freeze_candidate` 复制到 `frozen/cand-<hash8>/` 并写 `candidate.json`；`verify_frozen_candidate` 重算文件与候选哈希 |
| `app/core/inputs.py` | 读取 `brief.md`/`config.json`/`manifest.json`（+ 更新 manifest）；从 brief 元数据表解析 `as_of`；更新 run 的 `as_of = event.available_at = 2026-10-29` |
| `app/core/gates.py` | 10 组门禁：`G-IN-01`（输入/配置/manifest/摘录哈希/时点）、`G-EVD-01`（引文/来源/重复）、`G-PIT-01`（时点/白名单/估算标注）、`G-CIT-01`（EV/FIG 绑定与引用覆盖）、`G-NUM-01`（占位符解析 + 禁止未登记数字）、`G-NUM-02`（`finance.verify_registry` 独立重算）、`G-CMP-01`（结构/披露/禁用词/目标价标注/双语）、`G-RPT-01`（评审 schema/身份/覆盖/矛盾）、`G-MAN-01`（manifest 校验）、`G-UPD-01`（更新事件校验） |
| `app/core/manifest.py` | 交付 manifest 字段（company/project/run/versions/inputs/candidate/evidence/model/artifacts/checks/reviews/clean_review_streak/open_findings/known_limitations/owner_signoff/workflow_outcome/research_view_ref）；`delivery-manifest.sha256`；独立校验产物哈希、证据/模型/评审/候选/signoff 与全部 10 组 gate 状态 |
| `app/core/recovery.py` | 对账：`state.json` 半写时回退 `state.bak.json` 并隔离损坏文件；忽略/修复半写 trace 尾行与 `.tmp` 文件；校验候选冻结文件与输入哈希；不一致则拒绝恢复并保持 `PAUSED`；对账报告写入 `recovery/` |
| `app/core/updates.py` | `payload_sha256`（按 `source_id` 排序的紧凑 JSON `[{source_id,sha256}]`，不排序键）与 `trigger_key`（`project` ｜ `event_type` ｜ `natural_key` ｜ `available_at` ｜ `payload_sha256` 的 sha256）；更新 manifest 校验；失效映射（`financials/valuation/summary` 必须重生成；`business/industry/risks` 仅在证据未变且复检后可复用；未知事件全量失效；无 `catalysts`） |
| `app/core/controller.py` | 唯一状态/导出写者：创建（initiation/update、request_id 防双击、trigger 幂等）、`start_round/begin_step/checkpoint`、`write_work_file`、`freeze_candidate`（门禁失败 → 下一轮修复或 `EXHAUSTED`；通过 → 冻结 + `REVIEWING`）、`submit_review`（无效/缺失/重复隔离；findings 修复；clean → `AWAITING_APPROVAL`；MINOR/NOTE 记入 `known_limitations`）、`approve`（G-MAN-01 + 导出 `output/<run_id>/` → `DELIVERED`）、`reject`（带意见 → 下一轮或耗尽）、`request_pause/resume/cancel`、`record_tool_call/record_llm_call`、`add_feedback`、`resolve_artifact` |
| `app/tools/finance.py` | Decimal half-up 舍入/显示；16 类公式；`dcf_value`/`sensitivity_grid`/`comps_stats`；`make_figure`；`verify_registry`（tolerance 0 独立重算、目标价必须 `is_illustrative=True`、`rating is None`、`method`/`assumption_ids` 非空、假设须 `is_estimate=true`、表格禁止裸数值）；`build_registry_from_spec` + CLI `python -m app.tools.finance --input assumptions.json --out outputs.json [--policy config.json]` |
| `app/tools/evidence.py` / `pit.py` | 规范化空白后引文匹配冻结摘录；来源白名单/manifest URL/日期/`source_sha256`/文件完整性；重复合并（`dedupe_evidence`）；`evidence_set_hash`；`check_pit` 时点/初始 cutoff/更新 run 白名单/假设 `is_estimate` |
| `app/tools/citations.py` / `wording.py` | `[EV-xxxxxx]`、`{{FIG:...}}` 解析；100% 引用覆盖（批准免责声明/目标价标签句豁免）；脚本残余未知/畸形占位符；目标价 `FIG-TARGET-PRICE` 必须在 `valuation` 且 ±200 字符内有演示性标签；章节顺序/缺失/重复/空/未知/`catalysts`；中英文 D-10 免责声明、`as_of`、来源说明、已知限制；中英文禁用词（评级/保证/个性化，带否定白名单）；双语章节/目标价一致性 |
| `app/tools/report.py` / `docparse.py` | 安全转义、引用锚点、figure span、表格/列表/引用块、独立 HTML（`lang=zh-CN`/`en`、打印 CSS、LIVE/RECORDED-REFERENCE/STATIC 徽标、免责声明）；自动证据索引（`id="ev-000001"` 锚点）；`parse_sections` 统一 H2 锚点解析 |
| `app/api/routes.py` / `app/main.py` | FastAPI `create_app(root, controller, pipeline, launch, require_key)`；`GET /api/health`、`POST/GET /api/runs`、`pause`/`resume`/`cancel`/`approve`/`reject`/`feedback`、`GET artifacts/{name}`（白名单 + 防穿越，仅 `DELIVERED`）；无有效本地 `.env` 配置时 `POST /api/runs` 返回 409 `llm_not_configured`；错误统一 `{"error":{"code","message","findings","details"}}`；P2 `/` 为占位 HTML（P3 替换） |

### 2.7 P2 测试矩阵与结果（合成 fixture；无真实 LLM 调用）

命令与结果（2026-12-20，项目根目录）：

```text
python -X utf8 -m unittest discover -s tests -v
  -> Ran 280 tests ... OK
python -X utf8 -m pytest -q
  -> 280 passed
```

| 模块 | 测试数 | 覆盖要点 |
|---|---:|---|
| P1 契约（`test_data_contracts.py` 15 + `test_prompts_references.py` 6） | 21 | 配置锁定值、冻结摘录/manifest 哈希/时点、提示词/参考/签核记录、`.gitignore`/无 LICENSE |
| `test_finance.py` + `test_finance_cli.py` | 68 | 16 类公式、舍入/显示、DCF/敏感性/comps、目标价、`verify_registry` 值与显示篡改、NaN/权重/WACC≤g/缺失假设、`build_registry_from_spec` 与 CLI 退出码 0/2/1 |
| `test_evidence_pit.py` | 43 | 引文匹配/长度/重复/来源白名单/摘录 sha256 篡改、时点 cutoff、更新 run 通过、假设 `is_estimate` |
| `test_citations_wording.py` | 40 | 引用覆盖 100%、未知 EV/FIG、残余占位符、目标价绑定/标签邻近、缺章节/`catalysts`、D-10 免责、`as_of`、禁用词与否定白名单、个性化建议、双语一致性 |
| `test_report.py` | 18 | 中英文 HTML、转义、引用/图表锚点、证据索引、静态徽标、未知图报错 |
| `test_state_budget.py` | 23 | 8 状态合法/非法转换、终态无出边、revision 守卫、PAUSED resume 规则；预算四项限制、暂停不计时、attempts 每轮重置；原子写、冻结候选一致性/内容变化/篡改；store 备份与 trace 链 |
| `test_gates.py` | 22 | G-IN 配置/摘录/as_of 篡改；G-EVD/G-PIT/G-CIT/G-NUM/G-CMP 失败与修复件通过；G-RPT 缺报告/身份错配/clean 矛盾/重复 finding；G-UPD 篡改 |
| `test_controller_flow.py` | 13 | 完整链路到 `DELIVERED` + 导出/白名单；缺产物阻塞；门禁失败 3 轮耗尽；Reviewer MAJOR 修复 + MINOR 进入 known_limitations；Owner reject；quarantine/missing/duplicate 报告；工具/尝试/active 预算耗尽；并发双击创建/批准/取消 |
| `test_manifest.py` | 10 | 合法 manifest 通过；产物篡改/删除/越界路径、出局状态、签核缺失、阻塞 open findings、评级/目标价、clean streak/checks、候选绑定、视图引用、sha 文件、评审篡改 |
| `test_updates.py` | 7 | 更新 manifest 校验/篡改、失效映射（含 risks 变化与未知事件）、parent 必须为已交付 initiation、trigger/event 错配、`as_of=2026-10-29`、初始 run 拒绝 Q3 资料、request_id 作用域、并发触发仅 1 个 linked run |
| `test_recovery.py` | 9 | GENERATING 安全边界暂停、暂停时间不计 active、READY/AWAITING 立即暂停、暂停中取消终态；半写 state 回退 backup + 隔离、半写 trace 尾与 `.tmp` 忽略、候选篡改/断链/输入变更/状态文件缺失拒绝恢复且保持 PAUSED |
| `test_api.py` | 6 | 健康检查/占位页、无 key 409 与占位 `.env`、手动创建/暂停/恢复/取消/反馈只记录、路径穿越/未知产物、同步 fake pipeline 全流程 + 更新幂等、并发批准 200/409 |
| 合计 | **280** | 全部通过；fixtures 用临时目录副本，不写真实 `runs/`/`output/`、不读真实 `.env`、不发真实 LLM 请求 |

> 说明：P2 测试只验证确定性内核/门禁/API 与合成 fixture；真实 LLM 冒烟此前已由 Owner 完成（`OK`），真实 Agent 流水线与 Live 交付证据在 P3–P4 追加，不与本节的 fixture 测试混淆。

## 3. 验证记录（按时间追加）

| 日期 | 类型 | 验证内容 | 结果 | 证据/备注 |
|---|---|---|---|---|
| 2026-12-20 | 契约/数据 | 下载 4 份官方 PDF 至本地 `data/raw/` 并提取文本；核对 FY2025/Q1/H1/Q3 关键数字与引文 | 通过（官方 PDF 页码与摘录一致） | `data/raw/*.pdf`（gitignored）；摘录 `SRC-*.md` |
| 2026-12-20 | 契约/数据 | `python -X utf8 scripts/build_manifests.py` | 通过：初始 17 条、更新 4 条；两套 manifest 哈希与迁移前一致 | 见 §2.2 |
| 2026-12-20 | 契约/测试 | `python -X utf8 -m unittest discover -s tests -v` | **21 项通过（OK）**（迁移/签核回填后复跑仍通过） | 见 §2.4 |
| 2026-12-20 | 静态检查 | 摘录引文行长度、manifest 哈希/字节数、PDF 位置、`.env`/`data/raw` 忽略检查 | 通过：引文最长 128 字符；`data/raw/` 外无 PDF；提交前确认 `.env`/`data/raw/` 未被暂存 | 由 unittest、脚本与 `git status` 复核 |
| 2026-12-20 | Git | 诊断首次 push 失败；SHA-1→SHA-256 迁移并在远端 `Initial commit` 上重建 P0/P1 基线（不 push、不 force） | 通过：对象格式 `sha256`；父提交 `93f26e4e…`；基线 `b4c3c9d…`；签核/迁移记录提交紧随其后；`main...origin/main [ahead 2]` | `git log`；`docs/owner-log.md` §4 |
| 2026-12-20 | Live 冒烟（E-07） | Owner 本地填写 `.env` 后运行 `python scripts/smoke_llm.py` | ✅ **OK**（Owner 回报“冒烟ok”；仅记录脱敏结果，未记录 key） | `docs/owner-log.md` §2/§4 |
| 2026-12-20 | 签核 | H1 立项与数据签核；H2 计划、政策与措辞签核 | ✅ **通过**（Owner 于 2026-12-20 确认） | `docs/owner-log.md` §3 |
| 2026-12-20 | Git push（E-01） | Owner 手工执行 `git push`（SHA-256 仓库；输入 `id_rsa` passphrase） | ✅ **成功**（Owner 回报“push成功”）；`origin/main` @ `6d37799`；P1 提交 `b4c3c9d`、`6d37799` 已到达远端 | `docs/owner-log.md` §4 |
| 2026-12-20 | P2 内核/工具/API 测试 | `python -X utf8 -m unittest discover -s tests -v`；`python -X utf8 -m pytest -q` | ✅ **280 tests OK** / **280 passed**（合成 fixture，无真实 LLM 调用；不写真实 `runs/`/`output/`） | 见 §2.6–§2.7 |
| 2026-12-20 | P2 本地提交 | AI 本地 commit P2 后端/工具/测试/文档（不 push） | ✅ 已提交（hash 见 `git log --oneline`） | 待 Owner `git push` |
| — | P2 手工 push | Owner 执行 `git push`（常规快进；passphrase） | ⏳ 待 Owner | 成功后在此追加 |
| — | Live 交付（P4） | 真实 Live run 至 `DELIVERED` + 截图 + 签核 | ⏳ 待 P3–P5 实现 | `output/<run_id>/` |
| — | 恢复演练 | 暂停/重启/恢复（E-09） | ⏳ 待 P4 | `docs/verification.md` 追加 |
| — | 更新幂等 | 2026Q3 季报 linked update run + 重复触发（E-10） | ⏳ 待 P4 | 仅 1 个 linked run |
| — | 静态回放 | GitHub Pages 发布 + 匿名验证（E-13） | ⏳ 待 P5 | `STATIC 回放，非实时` |

### 3.1 提交记录（Git 历史）

| 顺序 | 提交（短 hash） | 说明 | 状态 |
|---|---|---|---|
| 0 | `93f26e4`（SHA-256，远端已有） | GitHub 自动创建 `Initial commit`：占位 README + Python 模板 `.gitignore` | 已在 `origin/main`；保留为父提交 |
| 1 | `b4c3c9d`（SHA-256） | P0/P1 基线（在远端 `Initial commit` 之上）：骨架、17+4 来源摘录、manifest、契约、提示词、测试、文档；`README.md`/`.gitignore` 以本项目版本覆盖远端占位/模板 | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 2 | `6d37799`（SHA-256） | 签核/迁移记录：回填 H1/H2 通过、E-07 冒烟 OK、SHA-256 迁移记录、更新签核测试 | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 3 | P2 本地提交（`git log -1 --oneline`） | P2 后端内核/工具/10 组门禁/API/测试/文档（280 tests OK；合成 fixture，无真实 LLM 调用）；`.gitignore` 增补 `data/experiences.json` | 本地已提交；**待 Owner `git push`** |

> 全量 hash：`93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`（Initial）、`b4c3c9db5a26f5a01717ea7a2720dbc1607364d4749ce1e1989549e2b1071a1c`（P0/P1 基线）；`6d37799` 的全 64 位 hash 可用 `git log --format=%H` 查得。旧 SHA-1 提交 `02258a7`/`0ac9ba0` 未推送、已废弃。

## 4. 证据清单（P0–P5）

- [x] H1/H2 签核通过（2026-12-20，Owner 确认；记录见 `docs/owner-log.md` §3）
- [x] E-07 冒烟：Owner 本地 `.env` + `python scripts/smoke_llm.py` → `OK`（仅脱敏记录）
- [x] 首次手工 push 成功：`origin/main` @ `6d37799`（SHA-256；Owner 于 2026-12-20 完成）
- [x] **P2 确定性单测**（合成 fixture）：数值不变量/目标价、证据/引用/时点、结构/披露/措辞、中英文一致性、状态机、预算、评审隔离、并发、恢复、更新幂等、manifest（280 项；见 §2.7）
- [x] **P2 API/接口测试**（FastAPI TestClient）：健康检查、无 key 409、生命周期、artifacts 白名单/路径穿越、反馈只记录、并发批准（见 `tests/test_api.py`）
- [x] **P2 本地提交**（待 Owner push）
- [ ] P3：Agents（Orchestrator/Researcher/Reviewer + LLM client）+ 中英文 Web 页面 + mock LLM 干跑 + 真实小样冒烟（LLM 响应/usage/`x-opencode-session`/超时重试）
- [ ] 1 次真实 LIVE run：`output/<run_id>/`（中英文报告、证据、模型/目标价、评审、manifest）+ 截图
- [ ] 暂停/恢复（含重启后端）真实演练记录（E-09）
- [ ] 2026Q3 季报 linked update run + 重复触发幂等真实演练（E-10）
- [ ] `RECORDED-REFERENCE` 快照（来自真实完成 run，标注 `run_id`）
- [ ] GitHub Pages 静态回放部署（`STATIC 回放，非实时`）与匿名验证截图（E-13）
- [ ] H3/H4 签核、README 姓名/学号、最终 ZIP（E-14）
