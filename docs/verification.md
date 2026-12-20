# 验证与证据索引（Verification）

> 本文件持续追加 P0–P5 的验证证据；明确区分 `LIVE`（真实调用）、`RECORDED-REFERENCE`（真实 run 快照）、`fixture/契约测试` 与 `pending`。
> 最近更新：2026-12-20（**P0–P5 全部完成，H3/H4 经 Owner 确认通过**：P0–P5 提交均已 push（最新 `6934a61`）；**GitHub Pages 静态回放已上线并匿名验证通过**：https://lcy09.github.io/iAnal/（`STATIC 回放，非实时`；377 项测试通过；Owner 反馈后 README 已清理为仅项目流程/功能并署名 **刘承禹 / 26210660033**，引用显示标签改为紧凑 `EV-001`，重新部署后匿名复核通过）；最终文档/截图/签核记录本地提交待 Owner 最终 `git push`）。

## 1. 环境与输入确认（2026-12-20）

| 项目 | 值 | 来源 / 状态 |
|---|---|---|
| 本地项目目录 | `G:\G CodeWorkspace\iAnal\Evident Research` | Owner 确认 (E-02) |
| Python | 3.13.1 | `python --version` |
| 浏览器 | Microsoft Edge | Owner 确认 |
| Git | git 2.54.0.windows.1；分支 `main`；本地与远端均为 **SHA-256** 对象格式（`git rev-parse --show-object-format` → `sha256`） | 环境检查；迁移见 §2.5 |
| Git 身份 | `lcy09` / `61619408+lcy09@users.noreply.github.com` | `git config --global` |
| remote | `origin` → `git@github.com:lcy09/iAnal.git`（fetch/push，SSH）；远端 `main` 当前为 `6934a61`（README 清理/署名 + EV 紧凑标签修订，64 位 SHA-256）；**最终文档提交待 Owner push** | `git remote -v` / `git ls-remote` / `git log` |
| 提交状态 | P0–P5 提交（`b4c3c9d`、`6d37799`、`82889df`、`6e8f83a`、`1c652b7`、`1bbf1e1`、`e3e3c36`、`419070d`、`6934a61`）均已由 Owner 手工 push 成功（2026-12-20）；最终文档/截图/修订记录提交为本地 commit，待 Owner `git push` | `docs/owner-log.md` §4 |
| SSH 状态 | RSA 4096 公钥 GitHub 已接受；`known_hosts` 已配；私钥带 passphrase；`ssh-agent` 停用（Owner 手工 push 时输入 passphrase 成功） | `.ssh` 检查；Owner 回报“push成功” |
| LLM | Opencode Go 订阅；`deepseek-v4.1-flash`；`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`；key 由 Owner 写入本地 `.env`（gitignored，不入库）；Region Global 已设 | D-06/E-07；**冒烟通过（OK）** |
| Owner 签核 | **H1 通过、H2 通过（2026-12-20）**；E-07 冒烟 OK；H3/H4 待后续 | `docs/owner-log.md` §3 |
| P2 后端 | ✅ `app/core/`、`app/tools/`、`app/api/`、`app/main.py` 已实现并经 Owner push（`82889df`）；**280 项测试 OK**（合成 fixture，无真实 LLM 调用） | 见 §2.6–§2.7、§3 |
| P3 Agents + Web | ✅ `app/agents/`（3 个 LLM Agent + `LLMClient` + `pipeline` + `catalog` + `mock_llm`）、`app/templates/`、`app/static/`、`app/core/recorded.py`、`scripts/make_recorded.py`/`export_evidence.py`；**370 项自动化测试 OK**；mock 干跑 + 真实小样冒烟见 §2.8；已由 Owner push（`6e8f83a`） | 见 §2.8、§3 |
| P4 真实 Live 交付 | ✅ 首次覆盖 `run-20261220-073111-4d80ea` 与 2026Q3 更新 `run-20261220-074031-050f5c` 均经 Owner 页面批准 `DELIVERED`；`output/` 导出、manifest/审计、暂停→停服→重启→恢复、更新幂等与 10 张截图见 §2.9；已由 Owner push（`1c652b7`） | 见 §2.9、§3 |
| P5 静态回放（已部署） | ✅ 2 个 RECORDED-REFERENCE 快照 + `scripts/build_pages.py`（40 个静态文件）+ 静态模板/JS/CSS + `.github/workflows/ci.yml`/`pages.yml`；**377 项测试**；Owner 已启用 Pages，workflow 升级到 checkout@v7 等后 CI run `50633974679` success、Pages run `50633974697` success；`https://lcy09.github.io/iAnal/` 匿名访问、36 链接、静态 memo（可见引用标签紧凑为 `EV-001`，内部六位锚点保留）、404、资源均验证通过并截图（E-13，§2.10） | 见 §2.10、§3 |
| GitHub Pages | ✅ 已启用（Owner 于 `Settings → Pages → Source = GitHub Actions`）；`pages.yml` 部署成功（run `50633974697`）；**https://lcy09.github.io/iAnal/** 匿名验证通过（E-13，见 §2.10） | `docs/verification.md` §2.10、`p5_*_anonymous.png` |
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

### 2.5 Git 历史与 SHA-256 迁移（P0–P5 功能提交已 push；最终文档提交待 push）

- **远端**：`origin` → `git@github.com:lcy09/iAnal.git`（SSH）。远端仓库为 **SHA-256** 仓库（GitHub 自动创建 `Initial commit` `93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`）。
- **迁移原因**：首次 push 报 `fatal: the receiving end does not support this repository's hash algorithm`（本地原为 SHA-1、远端为 SHA-256；非 SSH/key 问题）。按 Owner 确认：旧 `.git` 备份至 `C:\Users\11810\AppData\Local\Temp\opencode\EvidentResearch-git-sha1-backup-20261220`（项目外，不入库）；本地以 `git init --object-format=sha256 -b main` 重建，取回远端 `main` 并接到 `Initial commit` 之上；用本项目 `README.md`/`.gitignore` 覆盖远端占位/模板；**未 force push**。
- **迁移后历史（全部 SHA-256）**：
  - `93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`：远端 `Initial commit`（保留为父提交）。
  - `b4c3c9db5a26f5a01717ea7a2720dbc1607364d4749ce1e1989549e2b1071a1c`：P0/P1 基线（55 files changed，父提交为 `Initial commit`）。
  - `6d37799…`（全 64 位 hash 见 `git log`）：签核/迁移记录（H1/H2 通过、E-07 冒烟 OK、迁移说明、签核测试更新）。
  - 旧 SHA-1 本地提交 `02258a7`、`0ac9ba0` 从未推送、已废弃（备份于上方临时目录）。
- **push 结果（2026-12-20）**：Owner 手工执行 push 成功（回报“push成功”）；`origin/main` 现指向 `6d37799`，仓库进入 P2。**AI 从不执行 push**；后续每个阶段由 AI 本地 commit，Owner 手工 `git push`。
- **P2 提交**：`82889df`（P2 后端/工具/10 组门禁/API/测试/文档）；Owner 于 2026-12-20 回报“已push成功”，`origin/main` 已指向该提交。
- **P3 提交**：`6e8f83a`（P3 Agents/LLM 客户端/Web 界面/回放与审计脚本/测试/文档）；Owner 于 2026-12-20 回报“p3上传成功”，`origin/main` 已指向该提交。
- **P4 提交**：`1c652b7`（P4 真实交付导出/截图/审计、修复与文档）；Owner 于 2026-12-20 手工 push 成功，`origin/main` 指向该提交。
- **P5 提交**：`1bbf1e1`（P5 快照/静态构建/模板/工作流/测试/文档）与 `e3e3c36`（workflow 升级以支持 SHA-256）已由 Owner 2026-12-20 手工 push；最终文档/截图/署名提交待 Owner `git push`。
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

### 2.8 P3 Agents、LLM 客户端、Web 界面与回放/审计脚本（2026-12-20）

**实现清单**

| 文件 | 内容 |
|---|---|
| `app/agents/llm_client.py` | `LLMConfig` / `load_llm_config(root)` / `LLMClient.from_env(root, session_id=...)` / `complete_json`。Opencode Go（`https://opencode.ai/inference/go/openai/v1`、`deepseek-v4.1-flash`），默认 90s 超时、`User-Agent: iAnal-demo/0.1`、必填 `x-opencode-session: <run_id>`；请求体带 `thinking={"type":"disabled"}`（验证：开启隐藏推理时 `reasoning_content` 会耗尽 `max_tokens` 导致 `content=null`；关闭后直接返回 JSON）。去代码围栏/提取 JSON 对象；异常 `LLMConfigError`/`LLMTimeoutError`/`LLMHTTPError`/`LLMParseError`/`LLMError`；`sanitize_text` 清除 key/`Bearer`/`oc_sk_*`；usage（含 `opencode.allowance/billing_source/list_cost`）归一化 |
| `app/agents/orchestrator.py` | 生成研究计划 `plan.json`（`chapter_focus`、`evidence_questions`、`model_scope`、`scenario_count`）或修复指令 `repair.json`（findings → 目标子步骤 + 验收条件）；校验禁止 `catalysts`/评级、强制 `target_price_figure=FIG-TARGET-PRICE` |
| `app/agents/researcher.py` | 三子步骤：① `evidence` 从冻结核对目录选证据（必须包含全部默认条目）；② `model` 由 LLM 给出显式假设（`is_estimate=true`）+ bear/base/bull DCF 输入与权重，`app.tools.finance.build_registry_from_spec` + `verify_registry` 计算全部数字并登记 `FIG-*`（含目标价、情景权重、各情景 WACC/永续增长率/逐年 FCF 路径输入、折现率与增长率两轴及 9 格敏感性网格、`FIG-MKTCAP-PER-SHARE-*` 市值/股本参考、`FIG-TP-VS-MKTCAP-GAP` 目标价与市值隐含每股差异、`FIG-BVPS-FY2025` 与 `FIG-BVPS-TO-TARGET-PCT`（归母净资产每股占演示性目标价的账面量级参照；权重图绑定 ASM-02；基准情景假设文本自动补充“FCF 直接设定、未逐项建模驱动”的说明）、6 张模型表）；③ `draft` 接受中英文逐节句子数组（推荐，确定性拼装标题/`as_of`/目标价演示标注/情景/权重/显式情景输入与完整逐年 FCF 路径/现金流衔接/目标价加权推导/敏感性网格轴与全部 9 格/现金流衔接/净现金简化量级说明/风险章估值下行提示（含目标价低于/高于市值隐含每股的幅度与差异来源说明）/来源/已知限制/D-10 免责声明）或完整 Markdown；仅保留带 `[EV-xxxxxx]` 且不含裸数字字面量的句子（不满足者确定性丢弃），`{{FIG:X}}` → `{{FIG:FIG-X}}` 归一化（含缺失/重复 `FIG:`/`FIG-` 前缀修复），经 `wording.check_compliance`、`citations.check_citations`、`gates.find_raw_numbers` 校验 |
| `app/agents/reviewer.py` | 每轮全新上下文的独立评审请求/校验：绑定 `run_id`/`round`/`candidate_id`/`candidate_hash`，检查引用语义、时点、数字/目标价假设、双语一致性、反方风险、披露/禁用词；findings 需可定位/验收。payload 明确 DCF 单位与公式约定（`fcf_forecast` 百万元、`shares` 百万股、`net_cash` 百万元、`dcf_per_share=(PV(FCF)+PV(TV)+net_cash)/shares`）及基准算例，说明全部数字已由 `verify_registry` 以 0 容差独立重算，禁止把 `shares` 误当股数或凭心算质疑 DCF/敏感性算术 |
| `app/agents/catalog.py` / `mock_llm.py` / `common.py` / `pipeline.py` | 证据目录（初始 43 条→默认 30；更新 56 条→默认 40）与公开披露数字（人工按官方 PDF 核对后写入 catalog，供 Python 重算）；确定性 `MockLLMClient`；`ResearchPipeline` 仅通过 Controller 的 `begin_step/write_work_file/freeze_candidate/submit_review/checkpoint` 推进，单步最多 2 次尝试（LLM 错误/校验失败计一次并 `error_recorded`），按 `TASK_MAX_TOKENS`（plan 2500/repair 3000/evidence 3000/model 3500/draft 12000/reviewer 8000）调用；支持安全边界暂停/恢复；`run_pipeline` 默认真实 LLM、`run_mock_pipeline` 使用 mock |
| `app/core/gates.py`（P3 增补） | `find_raw_numbers` 日期白名单补全：中文/英文完整日期、月日（如 `12月5日`、`December 5, 2025`）不再误判为裸数字；仍禁止裸财务/技术数字 |
| `app/core/controller.py`（P3 增补） | 只读视图 `preview_html`（已交付读 `output/`，否则由冻结候选渲染）、`get_evidence_view`、`get_model_view`、`get_latest_review` |
| `app/core/recorded.py` | `save_recorded_snapshot`（仅 `DELIVERED` 且 `G-MAN-01` 通过；复制 `output/<run_id>/` 至 `data/recorded/<run_id>/`，写 `recorded.json` 与 `index.json`，`mode=RECORDED-REFERENCE`、`is_live=false`）；`recorded_file` 防路径穿越；`RECORDED_LABEL="RECORDED-REFERENCE（只读回放，非实时）"` |
| `app/api/routes.py` / `app/main.py` | Jinja2 页面 `/`、`/runs/{id}`、`/about`、`/recorded`、`/recorded/{id}`；只读端点 `/api/runs/{id}/preview/{zh\|en}`、`/evidence`、`/model`、`/reviews/latest`；回放只读端点 `/recorded/{id}/memo/{zh\|en}`、`/manifest`、`/evidence`、`/model`；挂载 `/static`；模块级 `app=create_app(pipeline=run_pipeline)` |
| `app/templates/*.html`、`app/static/style.css`、`app/static/app.js` | 6 个模板 + 原生 CSS/JS（无 CDN/外部字体）：首页预设首次覆盖/2026Q3 更新、LLM 未配置提示；工作台 1.5s 轮询（`document.hidden` 暂停/恢复，终态停止）、步骤/预算/按钮（`AWAITING_APPROVAL` 才显示批准交付/要求修改）、中英文预览切换、`[EV-…]` 引用弹窗、证据/模型/评审/清单标签页、反馈仅记录；回放页只读无写控件/无轮询；动态内容用 `textContent`/DOM 构建（无 `innerHTML`），链接仅 http/https |
| `scripts/make_recorded.py` / `scripts/export_evidence.py` | 从真实已交付 run 生成只读快照（失败输出 JSON findings，非 0 退出）；审计已交付导出并写 `verification-evidence-record` JSON（默认 `docs/verification-evidence/<run_id>.json`），不改导出文件 |

**自动化测试（370 项，2026-12-20）**

```text
python -X utf8 -m unittest discover -s tests
  -> Ran 370 tests ... OK
python -X utf8 -m pytest -q
  -> 370 passed
node --check app/static/app.js
  -> OK
```

| 文件 | 测试数 | 覆盖要点 |
|---|---:|---|
| P1 + P2 既有测试（15 个文件） | 280 | 见 §2.7（未改动预期） |
| `test_llm_client.py` | 49 | 配置加载/环境变量覆盖/占位 key 拒绝（不回显值）、默认超时/`User-Agent`、请求体含 `thinking={"type":"disabled"}` 与 `x-opencode-session`、usage 展开 `opencode`、`repr` 脱敏、JSON 围栏/内嵌 JSON/数组/非 JSON/缺 content、HTTP 400/401/402/403/404/429 脱敏与提示、超时/网络错误、`from_env`（全部 `MockTransport`，无网络） |
| `test_agents_pipeline.py` | 12 | 证据目录（初始/更新）、Orchestrator 计划/修复校验、Researcher 取证/模型/草稿校验（含结构化拼装、图 ID 归一化、未知图拒绝、日期/期间/ASM 代码容忍、裸数字句确定性丢弃、禁用词/`catalysts` 拒绝）、Reviewer 校验、mock 初始+更新端到端 `DELIVERED`（初始 30 证据 / 72 figures / 6 模型表 / 9 门禁；更新 40 证据 / as_of 2026-10-29 / `update_manifest_hash`）、重试成功、`LLMParseError` 重试、非法草稿 2 次耗尽 `EXHAUSTED`、暂停/恢复、缺 `.env` 不交付 |
| `test_scripts_p3.py` | 6 | `make_recorded.py` 生成快照/索引/字节一致/幂等；未交付或篡改拒绝；`recorded_file` 越界阻断；`export_evidence.py` 审计 JSON 全字段/G-MAN-01 篡改失败/缺导出失败 |
| `test_web_ui_templates.py` | 18 | 模板渲染契约、上下文缺失容忍、HTML 转义（XSS）、回放页只读（无写控件/轮询）、静态 CSS/JS token 与安全约束（纯 Jinja2） |
| `test_web_p3.py` | 5 | 首页/关于/回放/静态资源/无 key 提示与 409；工作台页面；双语预览（目标价 `103.62`/`¥103.62` 与演示标注、无残余占位符）；证据 30 条 / 模型 72 figures、6 张表（`is_illustrative=true`、`rating=None`、含 `FIG-WACC-*`/`FIG-G-*`/`FIG-FCF-*-Y1..Y5`/`FIG-SENS-WACC-*`/`FIG-SENS-G-*`/`FIG-SENS-W*-G*`）/ 最新评审 clean 绑定候选哈希；反馈仅记录（`enabled=false/injection=false`）；Owner 批准 → `DELIVERED` 与 `G-MAN-01` 通过；经 API 的 update run；回放页只读/快照 memos 字节一致/manifest/evidence/model、删除 `runs/<id>` 后回放仍可读且实时 API 404 |
| **新增 P3 合计** | **90** | 全部临时目录 + `MockLLMClient`/`MockTransport`/`TestClient`，不调用真实 LLM、不读取真实 `.env`、不写真实 `runs/`/`output/`/`data/recorded/` |

**mock LLM 干跑结果**

- `run_mock_pipeline` 初始：`READY → GENERATING → REVIEWING → AWAITING_APPROVAL`（round 1，clean review，`clean_streak=1`，open findings 0）→ Owner `approve` → `DELIVERED`；`check_manifest` 0 findings；输出 30 条证据、72 个 figures、6 张模型表、目标价 `¥103.62`（`rating=null`、`is_illustrative=true`）。
- 2026Q3 更新：`parent_run_id` 指向已交付初始 run，新 `as_of=2026-10-29`，40 条证据；`request_type=update` 与 `update_manifest_hash`；重复触发幂等仅 1 个 linked run。
- Web/API 层（`tests/test_web_p3.py`）：以上两条链路经 `TestClient` 走 `/api/runs` → 轮询状态 → 双语预览/证据/模型/评审 → 批准交付 → `output/<run_id>/`；`/recorded` 只读回放覆盖快照生成后的所有页面/端点。

**真实小样冒烟（临时目录副本，仅使用本地 `.env`；不打印/不记录 key，不写入真实 `runs/`/`output/`）**

- **LLM 客户端单次小样**：临时脚本以 `LLMClient.from_env(仓库根, session_id="smoke-p3-20261220", timeout=45)` 发送极简 JSON 提示：HTTP 200，耗时 1.89s；usage `prompt_tokens=65 / completion_tokens=29 / total_tokens=94`，`model=deepseek-v4.1-flash`、`billing_source=go`、`cost=0`、`allowance=1.629e-05`；只记录脱敏 usage，不记录 key。
- **真实 Agent 流水线小样（最终代码，2026-12-20）**：临时脚本把冻结数据复制到项目外 `%TEMP%\opencode\ianal_p3_real_dbg`（不写仓库 `runs/`/`output/`；`LLMClient.from_env(仓库根, session_id=run_id, timeout=90)` 从本地 `.env` 读取配置，未打印/未记录 key），以 `run_pipeline(ctrl, run_id, llm=llm)` 驱动真实 Agents：
  - **结果：103.8s → `AWAITING_APPROVAL`**（round=2，`clean_streak=1`；`rounds_started=2`、`llm_calls=10`、每步尝试 `orchestrator/evidence/model/draft/reviewer = 1`；`error_recorded=0`；未发生 `EXHAUSTED`）。
  - round 1：5 次真实调用完成 Orchestrator 计划 → Researcher evidence（43 条证据）→ model（**82 figures、6 张模型表**；目标价 `¥103.62`，`is_illustrative=true`、`rating=null`）→ draft → 冻结候选 `cand-f3bae542`；Reviewer 返回 `findings`（5 条，其中 2 条 BLOCKER/MAJOR）。
  - round 2：Orchestrator 输出 `repair.json` → Researcher 依修复包重做 evidence/model/draft → 冻结候选 `cand-e5bb05bd`（`candidate_hash=sha256:e5bb05bd5ddfe8aceb07d678a56263211a9577ea25af3b66580f7578ffa035fe`）；Reviewer 返回 `clean`（0 条 BLOCKER/MAJOR；余 1 条 MINOR + 2 条 NOTE 进入 `known_limitations`）→ `AWAITING_APPROVAL`。
  - 门禁全部通过：`G-IN-01`、`G-UPD-01`、`G-EVD-01`、`G-PIT-01`、`G-CIT-01`、`G-NUM-01`、`G-NUM-02`、`G-CMP-01`、`G-RPT-01` 均为 `pass`；Reviewer 摘要核对目标价 `¥103.62 = 25% × ¥18.01 + 50% × ¥82.60 + 25% × ¥231.27`、中英文两版一致、无评级词/催化剂；冻结候选 43 条证据、82 个 figures、6 张表。
  - 补充隔离验证（仍只在临时副本 `%TEMP%\opencode\ianal_p3_real_approve_check`，**不是真实 Live 交付/Owner 签核**）：对副本调用 `approve(signed_by="Owner")` → `DELIVERED`，`check_manifest` 0 findings、12 个导出产物；`scripts/make_recorded.py` 生成 `RECORDED-REFERENCE` 快照（14 个产物）；`scripts/export_evidence.py` 输出审计 JSON（`G-MAN-01=pass`、`workflow_outcome=DELIVERED`、`evidence_count=43`、`target_price_display=¥103.62`、`clean_review_streak=1`）。
  - 调试期间观测并处理：真实模型在 `max_tokens=8000` 时偶发 JSON 截断（`LLMParseError`）→ 草稿步上限提高到 12000；结构化草稿新增确定性占位符归一化、日期/期间/ASM 代码白名单、裸数字句确定性丢弃与估值脚手架（显式 FCF 路径/敏感性 9 格/推导/下行提示/净现金量级说明），Reviewer payload 明确 DCF 单位与公式约定（`shares` 单位为百万股），使真实链路两轮内收敛到 clean。
  - 说明：此小样仅证明 P3 Agents/LLM 客户端/门禁/导出链路可在真实模型上跑通；**P4 仍需 Owner 在本地页面点击「批准交付」并完成真实 Live 交付、暂停/重启恢复、2026Q3 更新幂等与截图**（见 §4 未勾选项）。

### 2.9 P4 真实 Live 交付、暂停/重启恢复与 2026Q3 更新（2026-12-20）

**环境与 E-07 冒烟**

- 环境：Python 3.13.1；`fastapi 0.168.3`、`uvicorn 0.58.0`、`Jinja2 3.1.6`、`httpx 0.28.1`、`pydantic 2.12.5`、`python-dotenv 1.2.2`（已安装）。
- 本地服务：`python -X utf8 -m uvicorn app.main:app --host 127.0.0.1 --port 8000`；`GET /api/health` → `{"status":"ok","service":"ianal-evident-research","api_version":"p3","package_version":"0.3.0"}`；`GET /` 200 且无 `llm-warning`（本地 `.env` 生效；未打印/未记录 key）。
- E-07：`python -X utf8 scripts/smoke_llm.py` → **OK** status=200，`deepseek-v4.1-flash`，1.76s，`content_len=12`，usage `prompt_tokens=56 / completion_tokens=25 / total_tokens=81`，`billing_source=go`，preview `{"ok": true}`。

**P4 演练中发现并修复的真实缺陷（含于本阶段本地提交）**

1. **暂停检查点竞态**：`ResearchPipeline._run_step` 在 `checkpoint()` 触发 `PAUSED` 后曾继续进入下一个子步骤的 `begin_step`，产生一条多余的非致命 `error_recorded: StateTransitionError: step evidence requires GENERATING, got PAUSED`。修复：检查 `checkpoint()` 返回 `state=="PAUSED"` 时立即返回 `paused`、不进入下一步；`test_pause_at_safe_boundary_then_resume_continues_pipeline` 增加断言：暂停 run 的 trace 中无 `error_recorded` 且 `next_step=="draft"`。首次演练 run `run-20261220-073002-c6f936` 因该缺陷取消并清理（备份于项目外临时目录），随后重新执行得到干净的最终 run。
2. **更新 run 的 Reviewer 时点误判**：首次 2026Q3 update 演练 `run-20261220-073604-10598e` 在 round 3 以 `EXHAUSTED_REVIEW_FINDINGS` 耗尽（`rounds_exhausted:next_round=4>max=3`；15 次 LLM 调用）。定位：`app/agents/reviewer.py` 的 payload 未携带 `run_type`/`as_of`，Reviewer 反复对 update run 套用“初始 run cutoff=2026-09-30”（F-R2-001/F-R3-001 等）。修复：`Reviewer.review_request` payload 增加 `run_type`、`as_of`，rules 明确区分 update run（`as_of=event.available_at=2026-10-29`，`available_at <= as_of` 的 2026Q3 证据有效，不得套用 2026-09-30 cutoff）与 initial run（2026-09-30）；`researcher.py` 现金流衔接句在存在 `FIG-OCF-9M-2026` 时纳入 2026 前三季度经营现金流；补充单测断言 payload/rules。失败 run 备份到项目外临时目录后从本地 `runs/` 移除并清理 `_trigger_index.json` 中对应 trigger key，以对同一更新事件重新演练。

**真实 Live run（首次覆盖 · E-08 / E-09）**

- **run**：`run-20261220-073111-4d80ea`（`initiation`，`as_of=2026-09-30`，`LIVE`；2026-12-20 07:31:11 UTC 创建）。
- **E-09 暂停 / 停止后端 / 重启 / 恢复**：
  - 07:31:13 UTC 发出 `POST /api/runs/{id}/pause`；orchestrator 真实 LLM 调用完成后于 07:31:19 在安全边界进入 `PAUSED`（trace：`pause_requested` → `llm_call` → `paused`；state rev 3；`resume_state=GENERATING`、`next_step=evidence`；`llm_calls=1`、`active_seconds=8.046`、`step_attempts={orchestrator:1}`、`error_recorded=0`；计划文件 `work/round-01/plan.json` 已落盘）。
  - 截图：`docs/screenshots/p4_02_paused_workbench.png`（界面显示“已暂停 · PAUSED”，仅「恢复 / 取消」操作，active 8.0s）。
  - 停止 uvicorn（端口 8000 监听数=0，后端离线），等待后重新启动 uvicorn（新进程）；`GET /api/runs/{id}` 仍为 `PAUSED`，`active_seconds` 仍为 `8.046`（暂停期间不计 active）。
  - `POST /api/runs/{id}/resume` → 07:31:56 UTC 完成对账并恢复（trace `resumed`；恢复报告 `runs/<id>/recovery/recovery-20261220T073156590733Z.json`；`state=GENERATING`，rev 4）；从检查点继续（`llm_calls` 仍为 1，不重跑 orchestrator）→ evidence → model → draft → freeze → Reviewer。
- **生成与评审**：round 1 冻结 `cand-4eeb6d8d` → Reviewer `findings`（5 条，3 条 BLOCKER/MAJOR）→ round 2 修复 → 冻结 `cand-161bd620`（`candidate_hash=sha256:161bd6205374866943588fd2992d67dc42016fa176b1b3bcfd2c5629bfb863a4`）→ Reviewer `clean`（0 BLOCKER/MAJOR；1 MINOR + 2 NOTE 记入 known limitations）→ 07:33:40 UTC `AWAITING_APPROVAL`（rev 17；round 2；`clean_streak=1`；`llm_calls=10`、`llm_seconds=110.884`、`active_seconds=111.822`；每步尝试 1；`error_recorded=0`）。9 组门禁全部 `pass`。最终候选 43 条证据、82 figures、6 张模型表；目标价 `¥103.62`（`is_illustrative=true`、`rating=null`）。
  - 截图：`docs/screenshots/p4_03_awaiting_approval_workbench.png`（页面显示「批准交付」按钮与 0 阻塞 findings）。
- **E-08 Owner 批准**：Owner 本人在 Edge 页面点击「批准交付」（AI 未代替点击）；Controller 于 07:35:14 UTC 记录 `owner_signoff={"status":"approved","signed_by":"Owner","decision_ref":"owner-approve:run-20261220-073111-4d80ea:rev18"}`，`G-MAN-01` 通过，状态 `DELIVERED`（rev 18，outcome `DELIVERED`）。
- **交付导出**：`output/run-20261220-073111-4d80ea/`（14 个文件：`memo.zh.html` 56,214 B、`memo.en.html` 58,729 B、`evidence/index.json`、`model/outputs.json`、6 个 `model/tables/*.csv`、`reviews/round-02/review.json`、`candidate.json`、`delivery-manifest.json`、`delivery-manifest.sha256`）；manifest `workflow_outcome=DELIVERED`，10 项 checks 全 `pass`（含 `G-MAN-01`、`G-UPD-01`），`check_manifest` 0 findings，manifest sha256 `7451d0e12709dda43164dd6a60d199ec5f33e94420dcfeb1b7106cd4f8e86fcb`；审计 JSON `docs/verification-evidence/run-20261220-073111-4d80ea.json`（`scripts/export_evidence.py` → ok，`evidence_count=43`，`target_price_display=¥103.62`，`clean_review_streak=1`）。中英文 memo 均含 `¥103.62`，无“催化剂/catalysts”章节或评级词。`.gitattributes` 增加 `output/** -text`（P4），确保导出 CSV/JSON/HTML 字节不被 Git EOL 规范化，交付 manifest 的 sha256 绑定在检出后仍一致。
- **截图**：`p4_01_home_delivered.png`、`p4_04_delivered_workbench.png`、`p4_05_memo_zh.png`、`p4_06_memo_en.png`。

**2026Q3 季报 linked update（E-10）**

- 首次演练失败与修复见上（`run-20261220-073604-10598e`，3 轮后 `EXHAUSTED_REVIEW_FINDINGS`；日志备份项目外后清理）。
- **最终 update run**：`run-20261220-074031-050f5c`（`run_type=update`，`parent_run_id=run-20261220-073111-4d80ea`，`as_of=2026-10-29`，event `UPD-MOORE-2026Q3-01`，`trigger_key=2328f392…`，创建于 07:40:31 UTC）。
- **幂等**：第一次 `POST /api/runs`（`request_type=update, parent_run_id=…, request_id=p4-live-update-20261220-3`）→ **201** 新 run；第二次使用**不同** `request_id` 重复触发同一事件 → **200** `existing=true`，返回相同 `run_id`；`GET /api/runs` 中 `run_type=update` 且 `parent_run_id=init` 的 linked run 仅 **1** 个。
- **执行**：round 1；draft 第 1 次真实调用出现 JSON 截断（`LLMParseError`，非致命 `error_recorded`），第 2 次重试成功；56 条证据、97 figures、6 张表、目标价 `¥103.62`（`is_illustrative=true`、`rating=null`）；冻结 `cand-c9a9ff62`（`candidate_hash=sha256:c9a9ff62de27d8659538b41973f8ec3ff30112dd99b8aad1f9ba712314b32eda`）；Reviewer `clean`（round 1，0 BLOCKER/MAJOR；2 MINOR + 1 NOTE；摘要确认 `as_of=2026-10-29` 时点合规）→ 07:41:44 UTC `AWAITING_APPROVAL`；9 组门禁 pass；`llm_calls=6`（draft 尝试 2 次，其余 1 次）、`llm_seconds=71.992`、`active_seconds=72.570`。
- **E-08**：Owner 本人在 Edge 页面点击 update run 的「批准交付」→ 07:42:50 UTC `DELIVERED`（rev 10；`owner-approve:run-20261220-074031-050f5c:rev10`）。
- **交付导出**：`output/run-20261220-074031-050f5c/`（14 个文件；`memo.zh.html` 48,350 B、`memo.en.html` 57,250 B，均含 `2026-10-29`，中文含“前三季度”，无“催化剂”）；`delivery-manifest.json` `request_type=update`、`as_of=2026-10-29`、`parent_run_id=…4d80ea`、10 项 checks 全 `pass`（含 `G-UPD-01`）、`check_manifest` 0 findings、manifest sha256 `64c270233e7c9aac9cd067da060bdfac34e85f276211e739ea1d0e263f9b827e`、`inputs.update_manifest_hash=f3ae96b0…`；审计 JSON `docs/verification-evidence/run-20261220-074031-050f5c.json`。
- **截图**：`p4_07_home_two_delivered.png`（历史运行 2 条均已交付；首页 linked update 已存在）、`p4_08_update_delivered_workbench.png`（update 页显示父运行、2026Q3 事件条、as_of 2026-10-29、DELIVERED）、`p4_09_update_memo_zh.png`、`p4_10_update_memo_en.png`。
- **说明**：update run 的 `last_error` 字段保留那次非致命 draft 截断错误文本（用于审计）；状态、门禁、Reviewer clean 与交付导出均不受影响，`GET /api/runs/{id}` 摘要是 `DELIVERED`。本地 `runs/` 只保留上述两个已交付 run（失败/取消的演练 run 已备份至项目外并清理）。

**回归测试（P4 修复后复跑）**

```text
python -X utf8 -m unittest discover -s tests
  -> Ran 370 tests ... OK
python -X utf8 -m pytest -q
  -> 370 passed, 574 subtests passed
```

### 2.10 P5 RECORDED-REFERENCE 快照与 GitHub Pages 静态回放（2026-12-20）

**实现清单**

| 文件 | 内容 |
|---|---|
| `data/recorded/run-20261220-073111-4d80ea/`、`data/recorded/run-20261220-074031-050f5c/`、`data/recorded/index.json` | 由 `scripts/make_recorded.py` 从两个真实 `DELIVERED` run 生成 `RECORDED-REFERENCE` 快照（`mode=RECORDED-REFERENCE`、`is_live=false`、含 `recorded.json`、中英文 memo、`evidence/index.json`、`model/outputs.json`、tables、`reviews/round-*/review.json`、`delivery-manifest.json`/`.sha256`、`candidate.json`）；与 `output/<run_id>/` 字节一致。`.gitattributes` 增加 `data/recorded/** -text` 以保护字节 |
| `scripts/build_pages.py` | 从 `data/recorded/` 构建静态站点（`--out _site`，CLI 输出 JSON 摘要；空快照/不安全输出目录报错退出 1）。生成 40 个文件：根 `index.html`、`about.html`、`404.html`、`recorded/index.html`、每个快照的 `recorded/<run_id>/index.html`、`memo/zh.html` / `memo/en.html`（交付 HTML 的冻结文本副本；仅将可见引用标签 `[EV-000001]` 显示为 `[EV-001]`，锚点 `#ev-000001` 与 `data-evidence-id="EV-000001"` 保持内部六位）、`manifest.json`、`manifest.sha256`、`evidence.json`、`model.json`、`review.json`、`recorded.json`、`candidate.json`、`tables/*.csv`、`assets/{style.css,static_pages.css,replay.js}` 与 `.nojekyll`；全部链接为相对路径（适配 `https://lcy09.github.io/iAnal/` 子路径） |
| `app/templates/static_pages/`（`base.html`、`index.html`、`recorded_index.html`、`snapshot.html`、`about.html`、`404.html`） | 静态回放页面（Jinja2 预渲染）：每页醒目标注 `STATIC 回放，非实时`；首页列出 2 个快照、摘要、模式说明（LIVE / RECORDED-REFERENCE / STATIC）与免责声明；详情页显示 metadata、交付摘要（目标价 `¥103.62` 演示性、rating=null、证据/figures/表、评审 clean、10 checks pass、Owner 签核）、只读产物链接、iframe 报告回放与中英文切换、只读说明。无写控件、无表单、无 API 调用、无外部字体/脚本 |
| `app/static/static_pages.css`、`app/static/replay.js` | 静态回放补充样式与最小原生 JS：只切换同目录/相对路径的 `memo/zh.html` 与 `memo/en.html` iframe `src`；不含 `fetch`/`XMLHttpRequest`/`innerHTML`/cookie/localStorage |
| `.github/workflows/ci.yml`、`.github/workflows/pages.yml` | CI：Python 3.13 + `requirements.txt` + `unittest` + `pytest` + `node --check app/static/app.js`/`replay.js` + `build_pages.py --out _site`（不读 `.env`、无 secrets、不调用真实 LLM）。Pages：push `main`/手动触发 → 构建 `_site` → `actions/configure-pages@v6` → `actions/upload-pages-artifact@v5` → `actions/deploy-pages@v5`（`permissions: contents: read, pages: write, id-token: write`；需仓库 `Settings → Pages → Source = GitHub Actions`；checkout/setup-python 使用 v7 以支持 SHA-256 仓库，首次 v4 失败见下文） |
| `tests/test_pages_p5.py` | **7 项**：快照只读/完整且与 `output/` 字节一致；`build_pages` 产物中 manifest/evidence/model/review/tables 字节一致，memo 仅将 legacy `[EV-000001]` 可见标签缩短为 `[EV-001]`（锚点/data 属性保持六位）；6 个壳页面均含 `STATIC 回放，非实时`、相对链接可解析、无 `/api/`/表单/fetch/写控件/绝对根路径/内联密钥；首页/详情/update 详情/列表/关于/404 契约；空快照与不安全输出目录被拒（含 CLI 退出码 1 与 JSON）；Python 标准库 `ThreadingHTTPServer` 匿名访问静态站点（无后端）读取 index/详情/memo/manifest/replay.js；工作流契约检查（无 `LLM_API_KEY`/无 `git push`/无 `secrets.`） |

**本地构建与测试（2026-12-20）**

- `python -X utf8 scripts/build_pages.py --out _site` → `ok=true`、`label="STATIC 回放，非实时"`、2 个快照、40 个文件；`_site/` 在 `.gitignore` 中（不提交构建产物）。
- 本地匿名静态服务自测：Python `ThreadingHTTPServer` 仅托管 `_site`，匿名请求 index / snapshot / memo / manifest 均 200；另用 Edge 无头截图检查页面布局（首页/快照详情）。
- `node --check app/static/app.js`、`node --check app/static/replay.js` → OK。
- 测试：`python -X utf8 -m unittest discover -s tests` → **377 tests OK**；`python -X utf8 -m pytest -q` → **377 passed, 574 subtests passed**（P5 新增 7 项）。

**E-13 GitHub Pages 部署与匿名验证（2026-12-20）**

- **启用 Pages**：Owner 在 GitHub 仓库 `Settings → Pages → Build and deployment → Source` 选择 **GitHub Actions**（GitHub API `has_pages=true`）。
- **首次部署失败与修复**：push `1bbf1e1` 后，`CI`（run `50633546697`）与 `Deploy static replay to GitHub Pages`（run `50633546493`）均在 `actions/checkout@v4` 步骤失败：`couldn't find remote ref 1bbf1e13…`（checkout v4 不支持本仓库的 **SHA-256** 对象格式）。修复提交 `e3e3c36`：升级到 `actions/checkout@v7`（v6.0.3 起修复 SHA-256 支持）、`actions/setup-python@v7`、`actions/configure-pages@v6`、`actions/upload-pages-artifact@v5`、`actions/deploy-pages@v5`（均为 Node 24 版本）。
- **部署成功**：Owner push `e3e3c36` 后：
  - `CI`：✅ success — https://github.com/lcy09/iAnal/actions/runs/50633974679
  - `Deploy static replay to GitHub Pages`：✅ success（`build` + `deploy` 两个 job 均 success）— https://github.com/lcy09/iAnal/actions/runs/50633974697
- **匿名访问验证（无登录、无 cookie、无 Authorization；新鲜 `httpx.Client` 与全新 Edge profile）**：
  - `GET https://lcy09.github.io/iAnal/` → **200** `text/html; charset=utf-8`，`server: GitHub.com`，8,796 B；含 `STATIC 回放，非实时`、两个 run_id、回放列表/关于链接；不含 `/api/`、`<form`、`fetch(`；响应未设置任何 cookie（`cookies=[]`）。
  - 页面状态：`recorded/index.html` 200（5,095 B）；`about.html` 200（6,373 B）；两个快照详情页 200（首次覆盖 11,125 B、2026Q3 更新 11,308 B）；未知路径 `definitely-missing-page.html` → **404** 且呈现自定义「未找到该静态回放页面」。
  - **原始快照与冻结副本**：`data/recorded/` 的 `recorded.json`、manifest、evidence/model/review JSON、tables 与 `output/<run_id>/` 字节一致；四个 memo 由渲染层仅将可见 `[EV-000001]` 标签缩短为 `[EV-001]` 后展示（锚点 `#ev-000001` 与 `data-evidence-id="EV-000001"` 仍为内部六位，原始交付文件与快照未改动）。首次部署时原始 memo 长度 56,214 / 58,729 / 59,720 / 62,130 B；紧凑标签后为 55,806 / 58,321 / 59,303 / 61,713 B。
  - **静态数据校验**：两个快照的 manifest `workflow_outcome=DELIVERED`、10 项 checks 全 `pass`；model `target_price.display=¥103.62`、`is_illustrative=true`、`rating=null`；recorded `mode=RECORDED-REFERENCE`、`is_live=false`。
  - **静态资源与链接**：`assets/style.css`（51,522 B）、`static_pages.css`（2,983 B）、`replay.js`（1,602 B）均 200 且与仓库文件字节一致；从首页/列表/关于/详情解析出的全部 **36 个本地相对链接**匿名请求均 200，无坏链。
  - **匿名截图**（Edge 无头、全新 profile、未登录）：`docs/screenshots/p5_01_pages_home_anonymous.png`（GitHub Pages 首页）、`p5_02_pages_snapshot_init_anonymous.png`（首次覆盖静态回放详情 + 内嵌只读 memo）、`p5_03_pages_snapshot_update_anonymous.png`（2026Q3 更新详情）、`p5_04_pages_memo_en_anonymous.png`（部署站点英文 memo 静态副本）。
- **结论**：E-13 通过——公网匿名可读、内容为真实已交付 run 的静态冻结副本、每页醒目标注「STATIC 回放，非实时」、无 Live 写操作/后端/API/key，静态资源与相对链接完整。`https://lcy09.github.io/iAnal/` 已可匿名访问。
- **最终文档与 H3/H4**：Owner 于 2026-12-20 确认 **H3/H4 通过**（记录见 `docs/owner-log.md` §3），并提供 README 署名 **刘承禹 / 学号 26210660033**；最终文档/截图/签核记录本地提交后由 Owner 最终 `git push`；E-14 课程 ZIP 按需由 Owner 本地打包。
- **Owner 反馈修订（2026-12-20，提交 `6934a61`）**：
  - **README 清理**：按 Owner 要求重写 GitHub 显示的 `README.md` 为仅展示项目流程与功能（项目简介、研究标的与范围、核心功能表、工作流程图、角色分工、状态机、页面与使用流程、运行模式、引用显示约定、边界声明、署名），移除全部构建阶段/进度/测试计数/提交与推送记录/CI-Pages 构建说明；署名：**刘承禹 / 学号 26210660033**。GitHub API 读取 `README.md` 确认含署名，且不再含 `P0`、`P5`、`pytest`、`git push`、`构建` 等过程字样。
  - **引用 EV 标签紧凑显示**：新增 `report.format_evidence_display`（`EV-000001 → EV-001`，至多三位；>999 不留多余 0）与 `report.display_evidence_labels_html`（仅替换可见 `[EV-…]` 文本）；应用到 `report.py` 新渲染、工作台证据表/引用弹窗（`app.js` 显示函数）、已交付预览、`/recorded/.../memo/...` 运行时回放、`scripts/build_pages.py` 静态回放以及 about/run 页面提示文案。**内部 evidence_id、锚点 `#ev-000001`、`data-evidence-id="EV-000001"`、证据匹配/门禁/schema 与原始交付文件均保持六位不变**。
  - **重新部署与匿名复核**：Owner push `6934a61` 后 GitHub Actions `CI`（run `50637562071`）与 `Deploy static replay to GitHub Pages`（run `50637562041`）均 success；匿名抓取部署站点 4 个 memo：可见引用链接数量 93/93/83/83 全部为 `[EV-001]` 紧凑形式，可见六位 `[EV-0000xx]` 计数为 0；`<strong>` 证据索引 43/43/56/56 全部紧凑；内部六位锚点 93/93/83/83 完整；`about.html` 含 `[EV-001]` 且无 `EV-xxxxxx`；匿名截图 `docs/screenshots/p5_*.png` 已用部署站点新版本刷新（`p5_04_pages_memo_en_anonymous.png` 可见 `[EV-001]`/`[EV-012]`/`[EV-039]` 等）。
  - **测试**：`test_report.py` 增加紧凑标签/旧 HTML 显示转换断言；`test_pages_p5.py` 增加 legacy 六位标签 memo → 静态构建仅缩短可见标签、保留锚点/data 属性的断言；总计仍为 **377 tests OK / 377 passed（574 subtests）**。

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
| 2026-12-20 | P2 本地提交 | AI 本地 commit P2 后端/工具/测试/文档（不 push） | ✅ 已提交并随后由 Owner push | `82889df`（见 §3.1） |
| 2026-12-20 | P2 手工 push | Owner 执行 `git push`（常规快进；passphrase） | ✅ **成功**（Owner 回报“已push成功”）；`origin/main` @ `82889df` | §3.1 第 3 行 |
| 2026-12-20 | P3 自动化测试 | `python -X utf8 -m unittest discover -s tests`；`python -X utf8 -m pytest -q`；`node --check app/static/app.js` | ✅ **370 tests OK** / **370 passed**（574 subtests）；JS 语法检查 OK（合成 fixture/`MockLLMClient`/`MockTransport`/`TestClient`；不调用真实 LLM、不写真实 `runs/`/`output/`/`data/recorded/`） | 见 §2.8 |
| 2026-12-20 | P3 真实小样冒烟 | 项目外临时根目录副本 + 本地 `.env` 的真实 `LLMClient` 驱动 `run_pipeline`；另在临时副本验证导出/回放/审计 | ✅ **103.8s → `AWAITING_APPROVAL`**（round 2，clean review，10 次 LLM 调用，9 组门禁 pass，43 证据 / 82 figures / 6 表，目标价 `¥103.62`）；临时副本 approve → `DELIVERED`（`G-MAN-01` 0 findings）、快照/审计通过；**不是 P4 真交付** | 见 §2.8 |
| 2026-12-20 | P3 本地提交并手工 push | AI 本地 commit P3；Owner 执行 `git push` | ✅ 已提交并由 Owner push（`6e8f83a`） | `origin/main` @ `6e8f83a` |
| 2026-12-20 | P4 真实 Live 交付（E-08） | 本地 uvicorn + 真实 `.env`；首次覆盖 `run-20261220-073111-4d80ea` 经 Owner 页面点击「批准交付」 | ✅ **DELIVERED**（round 2，clean review，10 次 LLM 调用，43 证据/82 figures/6 表，目标价 `¥103.62`；`G-MAN-01` 0 findings，14 个导出文件，manifest sha256 `7451d0e1…`） | `output/run-20261220-073111-4d80ea/`；§2.9 |
| 2026-12-20 | P4 暂停/重启恢复（E-09） | run `…4d80ea` 在 orchestrator 调用中请求暂停 → 安全边界 `PAUSED`（active 8.046s）→ 停止 uvicorn → 重启 → 对账恢复（`resumed`，`active_seconds` 未计暂停）→ 继续至 `AWAITING_APPROVAL` | ✅ 通过（`error_recorded=0`；修复 checkpoint 暂停竞态 1 处并补单测） | `docs/screenshots/p4_02_paused_workbench.png`；§2.9 |
| 2026-12-20 | P4 2026Q3 更新幂等（E-10） | linked update run `run-20261220-074031-050f5c`（parent `…4d80ea`，as_of 2026-10-29）；重复触发同事件（不同 `request_id`） | ✅ 首次 201 新 run；重复 200 `existing=true` 返回同一 `run_id`，linked run 仅 1 个；Owner 页面批准 → **DELIVERED**（round 1 clean，56 证据/97 figures/6 表，`G-UPD-01` pass，manifest sha256 `64c27023…`）。首次 update 演练因 Reviewer 缺少 run_type/as_of 误判 3 轮耗尽，已修复 `reviewer.py` 并重跑（失败 run 备份于项目外） | `output/run-20261220-074031-050f5c/`；§2.9 |
| 2026-12-20 | P4 交付审计与截图 | `scripts/export_evidence.py` ×2；Edge 无头截图 10 张 | ✅ 两份审计 JSON（`G-MAN-01=pass`、findings 0）；10 张截图（首页/暂停/待批准/已交付/中英文 memo/更新页/中英文 update memo） | `docs/verification-evidence/`、`docs/screenshots/` |
| 2026-12-20 | P4 回归测试 | `python -X utf8 -m unittest discover -s tests`；`python -X utf8 -m pytest -q`（含 P4 修复） | ✅ **370 tests OK** / **370 passed**（574 subtests） | §2.9 |
| 2026-12-20 | P4 本地提交并经 Owner push | AI 本地 commit P4 代码修复/真实交付导出/截图/文档（不 push）；Owner 手工 push | ✅ 已提交并由 Owner push（`1c652b7`） | `origin/main` @ `1c652b7` |
| 2026-12-20 | P5 快照、静态构建与测试 | `scripts/make_recorded.py` ×2；`scripts/build_pages.py --out _site`；`unittest`；`pytest`；`node --check` | ✅ 2 个 RECORDED-REFERENCE 快照；静态站点 40 个文件（2 个快照/6 个壳页面/相对链接/`STATIC 回放，非实时`/无 Live 写表面）；**377 tests OK** / **377 passed**（574 subtests）；JS 语法 OK | 见 §2.10 |
| 2026-12-20 | P5 本地提交并经 Owner push | AI 本地 commit P5 快照/静态构建/模板/工作流/测试/文档；Owner 启用 Pages 并手工 push | ✅ 已提交并由 Owner push（`1bbf1e1`） | `origin/main` @ `1bbf1e1` |
| 2026-12-20 | P5 workflow SHA-256 修复 | 首次 CI（`50633546697`）与 Pages（`50633546493`）均在 `actions/checkout@v4` 失败（`couldn't find remote ref 1bbf1e13…`）；升级到 checkout@v7 / setup-python@v7 / configure-pages@v6 / upload-pages-artifact@v5 / deploy-pages@v5 | ✅ 修复提交 `e3e3c36` 经 Owner push；`CI` run `50633974679` success、Pages run `50633974697` success（build + deploy） | `.github/workflows/`；§2.10 |
| 2026-12-20 | P5 GitHub Pages 部署 + E-13 匿名验证 | 匿名访问 `https://lcy09.github.io/iAnal/`（无登录/无 cookie/无 Authorization）；检查页面/数据/资源/404/链接；Edge 全新 profile 无头截图 | ✅ 首页 200（8,796 B，`STATIC 回放，非实时`）；列表/关于/2 个快照页 200；memo 可见引用标签紧凑为 `EV-001`（内部六位锚点保留，重部署后长标签可见计数 0）；manifest `DELIVERED`/10 checks pass、目标价 `¥103.62`/rating null；36 个相对链接全 200；未知路径 404 自定义页；`cookies=[]`；4 张匿名截图 `docs/screenshots/p5_*.png` | §2.10 |
| 2026-12-20 | 最终文档/截图/签核提交与 push | AI 本地 commit E-13 匿名截图与记录、最终文档、H3/H4 通过记录；Owner push | ✅ 已提交并 push（`419070d`）；H3/H4 Owner 确认通过 | `origin/main` @ `419070d` |
| 2026-12-20 | Owner 反馈修订（`6934a61`） | README 清理为仅流程/功能并署名刘承禹/26210660033；引用可见标签紧凑为 `EV-001`（内部 ID/锚点保持 `EV-000001`）；重新构建/测试并 push | ✅ 已提交并 push；CI run `50637562071` success、Pages run `50637562041` success；匿名复核 4 个 memo：可见长标签 0、紧凑引用 93/93/83/83、六位锚点保留；377 tests OK / 377 passed | §2.10、`docs/screenshots/p5_*.png` |
| 2026-12-20 | 修订后文档/截图提交 | AI 本地 commit 修订后验证记录与刷新截图（不 push） | ✅ 已提交（hash 见 `git log --oneline`） | 待 Owner 最终 `git push` |

### 3.1 提交记录（Git 历史）

| 顺序 | 提交（短 hash） | 说明 | 状态 |
|---|---|---|---|
| 0 | `93f26e4`（SHA-256，远端已有） | GitHub 自动创建 `Initial commit`：占位 README + Python 模板 `.gitignore` | 已在 `origin/main`；保留为父提交 |
| 1 | `b4c3c9d`（SHA-256） | P0/P1 基线（在远端 `Initial commit` 之上）：骨架、17+4 来源摘录、manifest、契约、提示词、测试、文档；`README.md`/`.gitignore` 以本项目版本覆盖远端占位/模板 | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 2 | `6d37799`（SHA-256） | 签核/迁移记录：回填 H1/H2 通过、E-07 冒烟 OK、SHA-256 迁移记录、更新签核测试 | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 3 | `82889df`（SHA-256） | P2 后端内核/工具/10 组门禁/API/测试/文档（280 tests OK；合成 fixture，无真实 LLM 调用）；`.gitignore` 增补 `data/experiences.json` | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 4 | `6e8f83a`（SHA-256） | P3 Agents + LLM 客户端 + 中英文 Web 界面 + 回放/审计脚本 + 文档（370 tests OK；mock 干跑 + 真实小样，见 §2.8） | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 5 | `1c652b7`（SHA-256） | P4 真实 Live 交付导出（首次覆盖 + 2026Q3 更新）、暂停/重启恢复与更新幂等记录、截图与审计；暂停 checkpoint 竞态修复、Reviewer update 时点规则修复与测试（370 tests OK） | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 6 | `1bbf1e1`（SHA-256） | P5 RECORDED-REFERENCE 快照（2 个）、`scripts/build_pages.py`、静态模板/JS/CSS、`ci.yml`/`pages.yml`、`tests/test_pages_p5.py` 与文档（377 tests OK） | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 7 | `e3e3c36`（SHA-256） | P5 workflow 修复：升级 GitHub Actions（checkout@v7 等）以支持 SHA-256 仓库；CI 与 Pages 部署成功 | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 8 | `419070d`（SHA-256） | E-13 匿名验证记录、4 张部署站点匿名截图、最终文档与 H3/H4 通过记录 | 已由 Owner push 至 `origin/main`（2026-12-20） |
| 9 | `6934a61`（SHA-256） | README 清理为仅项目流程/功能并署名刘承禹/26210660033；引用可见标签紧凑 `EV-001`（内部 ID/锚点保持六位）+ 测试更新 | 已由 Owner push 至 `origin/main`（2026-12-20）；CI/Pages 重部署成功，匿名复核通过 |
| 10 | 修订后文档/截图提交（`git log -1 --oneline`） | 更新验证记录、4 张匿名截图（紧凑 EV 标签生效） | 本地已提交；**待 Owner 最终 `git push`** |

> P3 已 push 记录：Owner 于 2026-12-20 回报“p3上传成功”，`origin/main` 指向 `6e8f83a`。全量 hash：`93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`（Initial）、`b4c3c9db5a26f5a01717ea7a2720dbc1607364d4749ce1e1989549e2b1071a1c`（P0/P1 基线）；其余短 hash 的全 64 位值可用 `git log --format=%H` 查得。旧 SHA-1 提交 `02258a7`/`0ac9ba0` 未推送、已废弃。

## 4. 证据清单（P0–P5）

- [x] H1/H2 签核通过（2026-12-20，Owner 确认；记录见 `docs/owner-log.md` §3）
- [x] E-07 冒烟：Owner 本地 `.env` + `python scripts/smoke_llm.py` → `OK`（仅脱敏记录）
- [x] 首次手工 push 成功：`origin/main` @ `6d37799`（SHA-256；Owner 于 2026-12-20 完成）
- [x] **P2 确定性单测**（合成 fixture）：数值不变量/目标价、证据/引用/时点、结构/披露/措辞、中英文一致性、状态机、预算、评审隔离、并发、恢复、更新幂等、manifest（280 项；见 §2.7）
- [x] **P2 API/接口测试**（FastAPI TestClient）：健康检查、无 key 409、生命周期、artifacts 白名单/路径穿越、反馈只记录、并发批准（见 `tests/test_api.py`）
- [x] **P2 本地提交并经 Owner 手工 push**（`82889df`，2026-12-20）
- [x] **P3：Agents（Orchestrator/Researcher/Reviewer + LLM 客户端）+ 中英文 Web 页面 + mock LLM 干跑 + 真实小样冒烟**（370 tests OK / 370 passed；mock 初始+更新 `DELIVERED`；真实小样 103.8s → `AWAITING_APPROVAL`（round 2 clean），临时副本导出/回放/审计通过；见 §2.8）
- [x] **P3 本地提交并经 Owner 手工 push**（`6e8f83a`，2026-12-20）
- [x] **1 次真实 LIVE 首次覆盖 run 至 `DELIVERED`**：`run-20261220-073111-4d80ea`，Owner 页面点击「批准交付」；`output/<run_id>/` 14 个文件 + `delivery-manifest.json`（`G-MAN-01` 0 findings）+ 审计 JSON + 截图（E-08；§2.9）
- [x] **暂停/恢复（含重启后端）真实演练记录**（E-09）：`PAUSED`（active 8.046s）→ 停止 uvicorn → 重启 → 对账恢复 → 完成至 `AWAITING_APPROVAL`；截图与 trace 见 §2.9
- [x] **2026Q3 季报 linked update run + 重复触发幂等真实演练**（E-10）：`run-20261220-074031-050f5c`（parent `…4d80ea`，as_of 2026-10-29）→ 重复触发返回同一 run（linked run 仅 1 个）→ Owner 页面批准 → `DELIVERED`；`output/<run_id>/` + 审计 JSON + 截图（§2.9）
- [x] **P4 本地提交并经 Owner 手工 push**（`1c652b7`，2026-12-20）
- [x] **P5 本地实现与测试**：`data/recorded/` 两个 RECORDED-REFERENCE 快照 + `scripts/build_pages.py` 静态站点（40 文件、相对链接、`STATIC 回放，非实时`、无 Live/写表面）+ `app/templates/static_pages/` + `app/static/{static_pages.css,replay.js}` + `.github/workflows/{ci,pages}.yml` + `tests/test_pages_p5.py`（377 tests OK / 377 passed）
- [x] **P5 本地提交并经 Owner push**（`1bbf1e1` + workflow 修复 `e3e3c36`，2026-12-20）
- [x] **P5 GitHub Pages 部署与匿名验证（E-13）**：Owner 启用 Pages（Source=GitHub Actions）；首次因 `checkout@v4` 不支持 SHA-256 失败 → 升级 workflow 后 `CI`/`Pages` runs 均 success；匿名访问 `https://lcy09.github.io/iAnal/` 通过（`STATIC 回放，非实时`、memo 可见标签紧凑 `EV-001` 且内部六位锚点保留、36 链接全 200、无 cookie/无 key、404 自定义页），4 张匿名截图已存并刷新（§2.10）
- [x] **H3/H4 签核**：Owner 于 2026-12-20 确认「H3/H4 通过」（见 `docs/owner-log.md` §3）
- [x] **README 清理与署名（D-12）**：README 仅展示项目流程与功能；署名 **刘承禹 / 学号 26210660033**；已 push（`6934a61`）
- [x] **引用 EV 标签紧凑显示**：可见 `[EV-001]`（内部六位 ID/锚点/`data-evidence-id` 不变）；工作台、预览、运行时回放与 GitHub Pages 静态回放均已生效；重部署后匿名复核通过（`[EV-000xxx]` 可见计数为 0，锚点完整）
- [x] **E-13 重部署复核**：CI run `50637562071` / Pages run `50637562041` success；4 张匿名截图已刷新
- [x] **最终文档/截图/签核提交**（本地已提交，待 Owner 最终 `git push`）
- [ ] **如课程需要的 ZIP（E-14）**：由 Owner 按需本地打包（如 `studentID-aic.zip`）
