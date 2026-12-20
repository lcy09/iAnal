# iAnal — Evidence-Anchored Company Research Demo

> **公司**：iAnal ｜ **项目名**：`evident-research` ｜ **仓库**：https://github.com/lcy09/iAnal （public）
> **项目定位**：AI Coding in Finance 课程作业级 Demo —— 用一支 3 角色 Agent 团队，在公开披露信息上产出**中英文各一份**、可回查证据、可复算数字、经独立评审的公司研究备忘录（含估值区间与目标价，不含催化剂、不含评级）。
> **当前进度**：**P0–P5 全部完成（2026-12-20），H3/H4 已由 Owner 确认通过**：P0–P5 功能提交均已由 Owner 手工 push 至 `origin/main`（最新 `e3e3c36`）；两个真实 Live run 交付于 `output/<run_id>/`；`data/recorded/` 快照与 **GitHub Pages 静态回放已上线并匿名验证通过：https://lcy09.github.io/iAnal/**（`STATIC 回放，非实时`，CI run `50633974679` / Pages run `50633974697` success，E-13 通过，377 项测试通过；见 `docs/verification.md` §2.10）。最终文档/截图/签核记录已本地提交，**待 Owner 最终 `git push`**；README 姓名/学号署名（D-12）待 Owner 补充后回填，ZIP 按需。

### P0/P1 验证快照（2026-12-20）

- **冻结数据**：初始 manifest **17 条**来源摘录（`data/companies/moore_threads/`）+ 2026Q3 更新事件 **4 条**来源摘录（`data/updates/moore_2026q3/`）；全部为公开来源短摘录（引文行最长 128 字符，≤160 上限），完整 PDF 仅存本地 `data/raw/`（gitignored，不入库）。
- **契约测试**：`python -m unittest discover -s tests` → **21 项通过**（标准库 unittest；数据/配置/提示词/评审清单/`.gitignore`/无 LICENSE 等）。
- **官方原件核对**：2025 年报（230 页）、2026Q1（11 页）、2026H1（178 页）、2026Q3（12 页）完整 PDF 已本地存于 `data/raw/`，摘录中的关键数字与引文已按官方 PDF 页码核对。
- **更新事件**：`trigger_key = 2328f3927ef2c5b856b66d728389d1beddbfa3e1740779bc889961c3c6ef73c4`（算法与输入见 `data/updates/moore_2026q3/manifest.json`）；重复触发将幂等返回同一 linked run。
- **签核与冒烟**：**H1/H2 于 2026-12-20 由 Owner 确认通过**；Owner 在本地创建并填写 `.env` 后运行 `python scripts/smoke_llm.py` → **OK**（只记录脱敏结果，未记录 key）。
- **Git 基线（SHA-256）**：远端 `lcy09/iAnal` 为 SHA-256 仓库（GitHub `Initial commit` `93f26e4e…`）；P0/P1 基线 `b4c3c9d…`、签核/迁移记录 `6d37799`、P2 `82889df`、P3 `6e8f83a`、P4 `1c652b7`、P5 `1bbf1e1` / `e3e3c36` 均已由 Owner 手工 push 至 `origin/main`（2026-12-20）。最终文档提交由 AI 本地创建，仍由 Owner 手工 `git push`（AI 不 push、不使用 force）。
- **已执行**：Owner 已完成 H1/H2 确认、`.env` + 冒烟、多次手工 push、两次页面点击「批准交付」、启用 GitHub Pages（Source=GitHub Actions）；P2–P5 已完成（见下）；仅余最终文档 push、README 署名与 H3/H4 签核。

### P2 验证快照（2026-12-20）

- **后端内核（`app/core/`）**：`state.py`（8 状态状态机 + revision 守卫）、`budget.py`（3 轮/2 次尝试/25 工具/900s active，step-boundary 检查）、`store.py`（单写锁、原子 `state.json` + `state.bak.json`、哈希链 `trace.jsonl`、trigger 索引、反馈记录）、`artifacts.py`（内容哈希冻结候选 `frozen/cand-<hash8>`；与 Git 对象哈希无关）、`inputs.py`（冻结输入加载/hash）、`gates.py`（10 组确定性门禁）、`manifest.py`（交付 manifest + `G-MAN-01` 独立校验）、`recovery.py`（崩溃/半写入对账：备份回退、忽略半写 trace 尾部与 `.tmp`、候选/输入哈希对账）、`updates.py`（`payload_sha256` / `trigger_key` / 更新失效映射）、`controller.py`（唯一状态写者：流水线推进、冻结与门禁、评审隔离、暂停/恢复/取消、批准导出、拒绝修复、预算耗尽）。
- **确定性工具（`app/tools/`）**：`finance.py`（Decimal 舍入、16 类公式、DCF/敏感性/comps、`FIG-TARGET-PRICE`、`verify_registry` 独立重算、`python -m app.tools.finance` CLI）、`evidence.py`（引文规范化匹配/来源白名单/重复合并）、`pit.py`（时点与估算标注）、`citations.py`（`[EV-xxxxxx]`/`{{FIG:...}}` 校验与 100% 引用覆盖）、`wording.py`（结构/披露/禁用词/目标价演示标注/双语一致性）、`report.py`（Markdown 安全渲染 + 中英文独立 HTML + 自动证据索引）、`docparse.py`（章节解析）。
- **API（`app/api/routes.py` + `app/main.py`）**：`GET /api/health`、`POST /api/runs`、`GET /api/runs`、`GET /api/runs/{id}`、`POST /api/runs/{id}/pause` / `resume` / `cancel` / `approve` / `reject` / `feedback`、`GET /api/runs/{id}/artifacts/{name}`（只读白名单 + 防路径穿越，仅 `DELIVERED` 后可取）。P2 的 `/` 为占位页；完整 Web 界面已在 P3 提供（见下）。
- **测试**：`python -X utf8 -m unittest discover -s tests` → **280 tests OK**；`python -X utf8 -m pytest -q` → **280 passed**。覆盖：数值不变量/目标价、证据/时点/引用/数字/措辞/双语门禁、状态机与预算、评审隔离、暂停/重启恢复（半写状态、半写 trace、候选篡改、输入变化、状态缺失）、并发（双击创建、并发批准/取消、并发更新触发）、更新幂等与 `as_of=2026-10-29`、manifest 篡改、API 白名单与无 key 提示。
- **测试隔离**：P2 测试均把冻结输入复制到临时目录（合成数值，不写入真实 `runs/`、`output/` 或 `.env`），**不调用真实 LLM**（Agents 在 P3 接入）。`.gitignore` 新增忽略 `data/experiences.json`（反馈仅记录、`enabled=false`，不入库）。

### P3 验证快照（2026-12-20）

- **Agents 与真实 LLM 客户端（`app/agents/`）**：`llm_client.py`（Opencode Go / `deepseek-v4.1-flash`，90s 超时，`User-Agent: iAnal-demo/0.1`，必填 `x-opencode-session: <run_id>`，`thinking={"type":"disabled"}` 关闭隐藏推理，错误/日志脱敏，usage 归一化）；`orchestrator.py`（计划/修复指令）；`researcher.py`（证据选择 → 显式假设/情景输入 → Python 财务工具计算全部数字 → 中英文逐节句子数组装配 + 完整合规校验）；`reviewer.py`（每轮全新上下文评审）；`catalog.py`（初始 43 条 / 默认 30 条证据，更新 56 条 / 默认 40 条）；`mock_llm.py`（确定性 mock）；`pipeline.py`（仅通过 Controller API 推进，每步最多 2 次尝试，失败记录错误，支持安全边界暂停/恢复）。
- **Web 界面（`app/templates/` + `app/static/`）**：首页（预设首次覆盖/更新任务、LLM 未配置提示、历史 runs）；工作台（1.5s 轮询、5 步状态条、预算面板、暂停/恢复/取消/批准交付/要求修改、反馈仅记录、中英文报告预览切换、`[EV-…]` 点击引用弹窗、证据库、模型与目标价、评审与门禁、交付清单）；`/about`；`/recorded` 只读回放（RECORDED-REFERENCE，非实时，无写控件、无轮询）。原生 JS/CSS，无外部 CDN/字体，动态内容用 `textContent`/DOM 构建。
- **只读视图与回放**：`app/core/recorded.py`（快照生成/索引/路径穿越防护）；`Controller.preview_html` / `get_evidence_view` / `get_model_view` / `get_latest_review`；`scripts/make_recorded.py`（从真实已交付 `output/<run_id>/` 生成只读快照到 `data/recorded/<run_id>/`，须通过 `G-MAN-01`）；`scripts/export_evidence.py`（已交付导出审计 JSON）。
- **自动化测试**：`python -X utf8 -m unittest discover -s tests` → **370 tests OK**；`python -X utf8 -m pytest -q` → **370 passed**（P1 21 + P2 259 + P3 90：`test_llm_client` 49、`test_agents_pipeline` 12、`test_scripts_p3` 6、`test_web_ui_templates` 18、`test_web_p3` 5）。全部使用临时目录、`MockLLMClient` 或 `httpx.MockTransport`，**不调用真实 LLM、不读取真实 `.env`、不写真实 `runs/`/`output/`/`data/recorded/`**。
- **mock LLM 干跑**：`run_mock_pipeline` 在临时根目录完成首次覆盖与 2026Q3 更新两条链路：均到 `AWAITING_APPROVAL`（clean review、9 组门禁通过），Owner 批准后 `DELIVERED` 并生成 `output/<run_id>/`（中英文报告、证据库、模型/目标价、评审、manifest）；Web 测试通过 FastAPI `TestClient` 验证页面、双语预览、只读端点与只读回放。
- **真实小样冒烟（2026-12-20，最终代码）**：临时根目录副本 + 本地 `.env` 的真实 `LLMClient` 驱动 `run_pipeline`：**103.8s → `AWAITING_APPROVAL`**（round 2；10 次真实 LLM 调用；round 1 Reviewer 5 条 findings → round 2 修复后 `clean`；9 组门禁全部 pass；43 条证据、82 个 figures、6 张模型表；目标价 `¥103.62 = 25%×¥18.01 + 50%×¥82.60 + 25%×¥231.27`）；同一临时副本另验证 `approve → DELIVERED`（`G-MAN-01` 0 findings、12 个导出产物）、`make_recorded.py` 快照与 `export_evidence.py` 审计均通过。**仅为临时目录小样，不构成真实 Live 交付**；真实 Live 交付已由 P4 完成（见下）。
- **P3 push（2026-12-20）**：Owner 回报“p3上传成功”；`origin/main` 指向 `6e8f83a`。

### P4 验证快照（2026-12-20）

- **环境 / E-07**：Python 3.13.1 + `uvicorn 0.58.0` 本地 `127.0.0.1:8000`；`scripts/smoke_llm.py` 复跑 **OK**（`deepseek-v4.1-flash`，1.76s，usage 56/25/81）。
- **真实 Live 首次覆盖（E-08 / E-09）**：`run-20261220-073111-4d80ea`（`as_of=2026-09-30`，LIVE）。在 orchestrator 调用中请求暂停 → 安全边界 `PAUSED`（active 8.046s、`work/round-01/plan.json` 已落盘、`error_recorded=0`）→ 停止 uvicorn（端口无监听）→ 重新启动 → 状态仍 `PAUSED` 且 active 不变 → `resume` 对账恢复（恢复报告已生成）→ 从检查点继续：round 1（5 findings / 3 阻塞）→ round 2 修复后 **clean** → `AWAITING_APPROVAL`（round 2，`clean_streak=1`，10 次真实 LLM 调用，9 组门禁全部 pass，43 条证据、82 figures、6 表，目标价 `¥103.62`）。**Owner 本人在浏览器页面点击「批准交付」** → `DELIVERED`（`owner_signoff.signed_by=Owner`，`decision_ref=owner-approve:run-20261220-073111-4d80ea:rev18`，07:35:14 UTC）。导出 `output/<run_id>/` 14 个文件（中英文 memo、证据、模型与 6 张表、评审、candidate、manifest + sha256）；`G-MAN-01` 0 findings、10 项 checks 全 pass；审计 `docs/verification-evidence/run-20261220-073111-4d80ea.json`。
- **2026Q3 更新与幂等（E-10）**：`run-20261220-074031-050f5c`（`run_type=update`，parent `run-20261220-073111-4d80ea`，`as_of=2026-10-29`，event `UPD-MOORE-2026Q3-01`）。第一次 `POST /api/runs` 返回 201 新 run；用不同 `request_id` 重复触发同一事件返回 **200 `existing=true` 同一 run_id**，`GET /api/runs` 中 linked update run 仅 1 个。真实执行中 draft 第 1 次调用 JSON 截断（`LLMParseError`）→ 第 2 次重试成功；round 1 Reviewer **clean**（as_of=2026-10-29 时点合规；2 MINOR + 1 NOTE）→ `AWAITING_APPROVAL`（6 次 LLM 调用，56 条证据、97 figures、6 表，目标价 `¥103.62`）→ **Owner 本人在浏览器页面点击「批准交付」** → `DELIVERED`（07:42:50 UTC；`G-MAN-01` 0 findings、10 项 checks 全 pass；`output/run-20261220-074031-050f5c/` 14 个文件；审计 JSON 已生成）。
- **P4 修复的真实缺陷**：① 暂停检查点在 `checkpoint()` 转 `PAUSED` 后仍进入下一步导致多余 `error_recorded`（修复 `pipeline._run_step` 并补测试）；② 首次 update 演练（`run-20261220-073604-10598e`）因 Reviewer payload 缺少 `run_type`/`as_of`，反复套用初始 2026-09-30 cutoff，3 轮耗尽 `EXHAUSTED_REVIEW_FINDINGS`（修复 `reviewer.py` 并在 `researcher.py` 现金流衔接中加入 `FIG-OCF-9M-2026`；失败 run 备份项目外后清理并重跑成功）。
- **截图（10 张，`docs/screenshots/p4_*.png`）**：首页已交付、暂停工作台、待批准工作台、已交付工作台、中英文首次覆盖 memo、首页两条已交付、update 已交付工作台、中英文 update memo。
- **测试**：P4 修复后复跑 `unittest` **370 tests OK**、`pytest` **370 passed（574 subtests）**；无回归。P4 提交 `1c652b7` 已由 Owner 手工 push。

### P5 静态回放与 GitHub Pages 部署快照（2026-12-20，E-13 已通过）

- **RECORDED-REFERENCE 快照（已提交）**：`scripts/make_recorded.py` 从两个真实已交付 run 生成 `data/recorded/run-20261220-073111-4d80ea/`（首次覆盖，as_of 2026-09-30）与 `data/recorded/run-20261220-074031-050f5c/`（2026Q3 更新，as_of 2026-10-29），含 `recorded.json`、`memo.zh.html`、`memo.en.html`、manifest/sha256、证据、模型/表与评审（字节级副本，`data/recorded/** -text` 保护）；`data/recorded/index.json` 索引 2 条。
- **静态站点构建（`scripts/build_pages.py` + `app/templates/static_pages/` + `app/static/{static_pages.css,replay.js}`）**：`python -X utf8 scripts/build_pages.py --out _site` 生成 40 个静态文件：首页、`recorded/index.html` 列表、每个快照的只读详情页（`recorded/<run_id>/index.html`）、原样冻结 memo（`memo/zh.html`、`memo/en.html`，字节一致）、`manifest.json`、`manifest.sha256`、`evidence.json`、`model.json`、`review.json`、`recorded.json`、`candidate.json`、`tables/*.csv`、`about.html`、`404.html`、`.nojekyll` 及静态资源。所有链接为相对路径（适配 `https://lcy09.github.io/iAnal/` 子路径），每页醒目标注 **`STATIC 回放，非实时`**；纯静态只读，无表单/fetch/XMLHttpRequest/写控件/后端调用/key；语言切换仅由 `replay.js` 切换本地静态 memo。
- **GitHub Actions 与部署**：`.github/workflows/ci.yml`（Python 3.13、unittest + pytest + `node --check` + 静态构建；不读 `.env`/无 secrets）；`.github/workflows/pages.yml`（push main / 手动 → 构建 `_site` → configure-pages → upload-pages-artifact → deploy-pages）。首次部署因 `actions/checkout@v4` 不支持本仓库 **SHA-256** 对象格式失败（`couldn't find remote ref 1bbf1e13…`）；修复提交 `e3e3c36` 升级 `checkout@v7`、`setup-python@v7`、`configure-pages@v6`、`upload-pages-artifact@v5`、`deploy-pages@v5` 后：**CI run `50633974679` success、Pages run `50633974697` success（build + deploy）**。
- **E-13 匿名访问验证（https://lcy09.github.io/iAnal/）**：无登录、无 cookie、无 Authorization：
  - 首页 200（8,796 B，`server: GitHub.com`，含 `STATIC 回放，非实时` 与两个 run_id；无 `/api/`/`<form`/`fetch(`）；列表/关于/两个快照详情 200；未知路径 404 返回自定义「未找到该静态回放页面」。
  - 4 个 memo 下载字节与 `output/<run_id>/memo.*.html` **完全一致**（56,214 / 58,729 / 59,720 / 62,130 B）；manifest `workflow_outcome=DELIVERED`、10 项 checks 全 pass；model `target_price.display=¥103.62`、`is_illustrative=true`、`rating=null`；recorded `mode=RECORDED-REFERENCE`、`is_live=false`。
  - 资源 `style.css`/`static_pages.css`/`replay.js` 均 200 且字节一致；从页面解析的全部 **36 个本地相对链接**均 200；响应 `cookies=[]`。
  - 匿名截图（Edge 全新 profile 无头）：`docs/screenshots/p5_01_pages_home_anonymous.png`、`p5_02_pages_snapshot_init_anonymous.png`、`p5_03_pages_snapshot_update_anonymous.png`、`p5_04_pages_memo_en_anonymous.png`。
- **测试**：新增 `tests/test_pages_p5.py` **7 项**（快照完整/字节一致、静态构建产物与字节一致、所有壳页面相对链接与无 Live/写表面、快照/列表/关于/404 契约、空快照/不安全输出目录拒绝、本地匿名 HTTP 静态服务、工作流契约）；总计 `unittest` **377 tests OK**、`pytest` **377 passed（574 subtests）**；`node --check app/static/app.js app/static/replay.js` 均通过。
- **待收尾（E-14）**：Owner 提供 README 姓名/学号署名并确认 H3/H4 签核（如课程要求再按规范打包 ZIP）；随后由 Owner 最终 `git push` 本地文档提交。

---

## 1. 客户与产品

- **演示客户**：小型资管/家办的投研负责人（人手有限、缺独立研究复核）。
- **产品**：证据锚定公司研究备忘录 Demo。选定预设研究标的后，后端由 3 个角色 Agent 协作，输出：
  - 中英文两版研究备忘录（HTML，可浏览器打印为 PDF）：摘要、商业模式、行业与竞争、财务分析、估值与目标价（区间/情景/敏感性）、风险与反方观点、附录；
  - 可重算模型输出（标准化财务、比率、DCF/comps/敏感性、目标价 figure registry）；
  - 证据库（公开来源 URL、定位、短引文、发布/可用时点）；
  - Reviewer 评审报告与 findings、交付 manifest（哈希绑定，校验通过才算 `DELIVERED`）。
- **不做什么**：不输出买卖评级、不含催化剂章节、不下单、不构成投资建议、不收录付费受限或私有数据。

> **重要声明**：本项目仅用于课程/研究演示，不构成投资建议、买卖要约或任何保证；与摩尔线程（688795.SH）无关联、未受其委托；基于截至 `as_of`（初始运行 `2026-09-30`）的公开信息，请以官方披露为准。目标价为基于显式假设的演示性模型输出，不构成投资建议。

## 2. 研究标的与信息截止日

- **标的**：摩尔线程（688795.SH，上海证券交易所科创板）
- **初始运行 `as_of`**：`2026-09-30`（只使用该日期前已经公开/可得的资料）
- **更新事件**：2026Q3 季报（在 2026-09-30 之后披露；仅用于 linked update run，新 run 以实际披露日为 `as_of`）
- **语言**：中文 + 英文各一份（`memo.zh.html`、`memo.en.html`）
- **公开资料**：公开披露财报、招股/上市文件、公告及公开新闻/行业资料；`data/` 只收录必要短摘录与来源链接，完整第三方 PDF 放本地 `data/raw/`（gitignored，不入库）

## 3. 当前状态（P0–P5）

| 内容 | 状态 | 位置 |
|---|---|---|
| 公司/产品简报 | ✅ P1 完成（H1 通过 2026-12-20） | `docs/company-brief.md` |
| 实施计划与契约 | ✅ P1 完成（H2 通过 2026-12-20） | `task.md` |
| 摩尔线程公开资料摘录与清单 | ✅ P1 已冻结（17 条初始来源 + 4 条更新来源；H1 通过 2026-12-20） | `data/companies/moore_threads/`、`data/updates/moore_2026q3/` |
| LLM / 数据 / 评审配置 | ✅ P1 完成（H2 通过 2026-12-20） | `data/companies/moore_threads/config.json`、`references/`、`prompts/` |
| 角色提示词与评审规则 | ✅ P1（H2 通过 2026-12-20） | `prompts/`、`references/` |
| 测试（P1 至 P5） | ✅ **377 项通过**（unittest 与 pytest 均通过：P1 契约 21 + P2 tools 169 + P2 后端/流程/API 90 + P3 Agents/LLM/脚本/Web 90 + P5 静态回放 7） | `tests/` |
| 清单重建脚本 | ✅ P1（重算 sha256/size 并写 manifest + trigger_key） | `scripts/build_manifests.py` |
| LLM 冒烟脚本 | ✅ P1（2026-12-20 真实冒烟 **OK**；仅记录脱敏结果） | `scripts/smoke_llm.py` |
| 本地完整 PDF 原件 | ✅ 4 份已存本地（gitignored，不入库） | `data/raw/` |
| Git 远端推送 | ✅ P0–P5 功能提交均已 push（`origin/main` @ `e3e3c36`）；⏳ 最终文档/截图提交待 Owner 最终 `git push` | `main` → `origin/main` |
| **P2 后端内核、工具、10 组门禁、manifest、恢复/更新、API** | ✅ **已 push（280 tests OK；合成 fixture，无真实 LLM 调用）** | `app/core/`、`app/tools/`、`app/api/routes.py`、`app/main.py` |
| **P3 Agents（Orchestrator/Researcher/Reviewer）+ LLM 客户端 + 中英文 Web 界面 + 回放/审计脚本** | ✅ **已 push（`6e8f83a`；370 tests OK；mock 干跑 + 真实小样冒烟）** | `app/agents/`、`app/templates/`、`app/static/`、`app/core/recorded.py`、`scripts/make_recorded.py`、`scripts/export_evidence.py` |
| **P4 真实 Live 交付（首次覆盖 + 2026Q3 linked update）、暂停/停服/重启/恢复、更新幂等、截图与审计** | ✅ **已 push（`1c652b7`）**：两个 run 均 `DELIVERED`（`run-20261220-073111-4d80ea`、`run-20261220-074031-050f5c`）；`output/<run_id>/` 各 14 文件、`G-MAN-01` 0 findings、审计/截图齐全 | `output/run-20261220-073111-4d80ea/`、`output/run-20261220-074031-050f5c/`、`docs/screenshots/p4_*.png`、`docs/verification-evidence/`、`docs/verification.md` §2.9 |
| **P5 RECORDED-REFERENCE 快照 + 静态回放 + GitHub Pages 部署（E-13）** | ✅ **已完成**：2 个快照、`build_pages.py` 40 文件、`ci.yml`/`pages.yml`；workflow 升级支持 SHA-256 后 CI run `50633974679` / Pages run `50633974697` 成功；**https://lcy09.github.io/iAnal/** 匿名验证通过（首页/列表/详情/404/36 链接/字节级 memo/无 cookie/无 key），4 张匿名截图 `p5_*.png`；377 tests OK | `data/recorded/`、`scripts/build_pages.py`、`app/templates/static_pages/`、`app/static/{static_pages.css,replay.js}`、`.github/workflows/`、`docs/screenshots/p5_*.png`、`docs/verification.md` §2.10 |

## 4. 快速开始（P0–P4 已完成；P5 静态回放构建已可用）

### 4.1 环境

- Windows PowerShell、Python **3.13.1**、Microsoft Edge
- 依赖见 `requirements.txt`（P2 起使用：`fastapi`、`uvicorn`、`jinja2`、`pydantic`、`httpx`、`python-dotenv`、`pytest`；本机已安装）。P1 契约测试与冒烟脚本仅用标准库；P2 测试可用标准库 `unittest` 或 `pytest` 运行（测试不调用真实 LLM）
- 本地项目目录：`G:\G CodeWorkspace\iAnal\Evident Research`（路径含空格，命令请加引号）

### 4.2 配置 `.env`（保管好你的 key，不要提交/外传）

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
Copy-Item .env.example .env
notepad .env
```

`.env`（已确认使用 **Opencode Go 订阅**路线）：

```dotenv
LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1
LLM_API_KEY=oc_sk_你的key
LLM_MODEL=deepseek-v4.1-flash
LLM_TIMEOUT_SECONDS=90
APP_HOST=127.0.0.1
APP_PORT=8000
```

### 4.3 冒烟测试（P1 即可运行）

```powershell
python scripts/smoke_llm.py
```

脚本读取 `.env`，向 Opencode Go 端点发一条最小 Chat Completions 请求（带 `User-Agent: iAnal-demo/0.1` 与 `x-opencode-session` 头），只打印状态/模型/耗时等脱敏信息，**不打印 key**。详细步骤见工作区手册 `..\Manual&Guideline\Manual\Opencode接入操作手册.md`。

> 当前状态（2026-12-20）：Owner 已在本地创建并填写 `.env`，运行 `python scripts/smoke_llm.py` 返回 **OK**（只记录脱敏结果；`.env` 被 `.gitignore` 忽略，未进入仓库）。以后更换 key 重复 §4.2–4.3 即可；**不要把 key 或 `.env` 内容发到聊天/截图/提交**。

### 4.3.1 测试、清单重建、回放快照与静态站点构建（P1–P5 合计 377 项）

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -X utf8 -m unittest discover -s tests -v   # 377 tests OK（unittest）
python -X utf8 -m pytest -q                        # 377 passed（可选）
python -X utf8 scripts/build_manifests.py          # 修改摘录后重算 sha256/size 并重建两份 manifest
python -X utf8 scripts/make_recorded.py --run-id <已交付 run_id>   # 生成 data/recorded/<run_id>/ 只读回放快照（需先有 DELIVERED 导出）
python -X utf8 scripts/export_evidence.py --run-id <已交付 run_id> # 校验 output/<run_id>/ 并输出审计 JSON
python -X utf8 scripts/build_pages.py --out _site  # 从 data/recorded/ 构建 GitHub Pages 静态回放（STATIC 回放，非实时）
node --check app/static/app.js; node --check app/static/replay.js
```

> P2–P5 自动化测试全部使用临时目录副本、合成数值、`MockLLMClient`、`httpx.MockTransport`、本地临时 HTTP Server 或 `TestClient`，不会写入真实 `runs/`、`output/`、`data/recorded/` 或读取真实 `.env`，也不发真实 LLM 请求（测试明细见 `tests/README.md`）。

### 4.4 本地运行 Web 界面与 API（P3 可用）

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Edge 打开 http://127.0.0.1:8000  （首页 / 工作台 / 关于 / 回放）；/docs 查看 OpenAPI
```

- 页面：`/` 首页（首次覆盖/2026Q3 季报更新预设任务、历史 runs；未检测到有效 `.env` 时显示配置提示并禁用相关提示说明）；`/runs/{run_id}` 工作台（1.5s 轮询、步骤/预算、暂停/恢复/取消/批准交付/要求修改、反馈仅记录、中英文报告预览 + `[EV-…]` 引用弹窗、证据库、模型与目标价、评审与门禁、交付清单）；`/about`；`/recorded` 与 `/recorded/{run_id}` 只读回放（RECORDED-REFERENCE，非实时，无写操作）。
- 创建 `LIVE` run 前检查本地 `.env` 是否有有效 LLM 配置；缺失时 `POST /api/runs` 返回 **409** `llm_not_configured`（不会泄露 key）。
- `app = create_app(pipeline=run_pipeline)` 接入真实 Agents 流水线（Opencode Go）；测试/离线可通过 `create_app(..., pipeline=run_mock_pipeline, launch=..., require_key=False)` 注入确定性 mock。
- **P4 已完成（2026-12-20）**：真实 Live 首次覆盖 `run-20261220-073111-4d80ea`（暂停→停服→重启→恢复后完成；Owner 页面点击「批准交付」→ `DELIVERED`）与 2026Q3 linked update `run-20261220-074031-050f5c`（重复触发幂等；Owner 页面点击批准 → `DELIVERED`）均已导出到 `output/<run_id>/`，审计 JSON 在 `docs/verification-evidence/`，10 张截图在 `docs/screenshots/`，完整记录见 `docs/verification.md` §2.9。要重新演示：按 §4.2 配好本地 `.env` 后运行上面的 `uvicorn` 命令，Edge 打开 `http://127.0.0.1:8000`，用页面按钮创建、暂停/恢复、批准交付与触发更新；本地 `runs/`/`output/` 可保留作交付证据（不写回真实 `.env`）。
- **P5 静态回放已部署并匿名验证（E-13 通过）**：在线地址 **https://lcy09.github.io/iAnal/**（`STATIC 回放，非实时`，无 Live 写操作/无 key）；2 个 RECORDED-REFERENCE 快照（首次覆盖与 2026Q3 更新）可直接匿名打开。`.github/workflows/pages.yml` 在 push `main` 时自动构建部署 `_site`；工作流版本已升级（`checkout@v7` 等）以支持本仓库的 **SHA-256** 对象格式（v4 会因 `couldn't find remote ref` 失败）。本地也可运行 `python -X utf8 scripts/build_pages.py --out _site` + `python -m http.server 8080 --directory _site` 预览。完整 E-13 匿名验证结果、workflow runs 与 4 张匿名截图见 `docs/verification.md` §2.10 及 `docs/screenshots/p5_*.png`。

### 4.5 API 与页面一览（P2–P4）

| 方法与路径 | 作用 |
|---|---|
| `GET /api/health` | 健康检查（`service=ianal-evident-research`） |
| `POST /api/runs` | 创建 run：`request_type=initiation` / `update`；`request_id` 防双击幂等；update 支持 `parent_run_id`/`trigger_key`/`event_id`（缺 `trigger_key` 时服务端按冻结事件解析），重复事件返回 `200 + existing=true` |
| `GET /api/runs` / `GET /api/runs/{run_id}` | 列表 / 公共状态摘要（状态、轮次、预算、findings、manifest 相关状态；不含 key、不含绝对路径） |
| `POST /api/runs/{run_id}/pause` / `resume` / `cancel` | 暂停（安全边界进入 `PAUSED`；`READY`/`AWAITING_APPROVAL` 立即暂停）/ 对账恢复 / 取消；重复或非法请求返回 409 |
| `POST /api/runs/{run_id}/approve` / `reject` | Owner 批准交付（仅 `AWAITING_APPROVAL`；触发 `G-MAN-01` + 导出 `output/<run_id>/` → `DELIVERED`） / 要求修改（带意见，进入下一轮修复） |
| `POST /api/runs/{run_id}/feedback` | 仅记录反馈（`data/experiences.json`，`enabled=false`、不注入、不改变状态/门禁；该文件已 gitignore） |
| `GET /api/runs/{run_id}/artifacts/{name}` | 读取已交付导出文件（白名单 + 防路径穿越；仅 `DELIVERED` 后可用）：`memo.zh.html`、`memo.en.html`、`evidence/index.json`、`model/outputs.json`、`model/tables/*.csv`、`reviews/round-XX/review.json`、`candidate.json`、`delivery-manifest.json`、`delivery-manifest.sha256` |
| `GET /api/runs/{run_id}/preview/{zh\|en}` | P3：只读报告预览 HTML（`DELIVERED` 时读 `output/<run_id>/memo.*.html`；否则从冻结候选渲染；尚无候选 404 `preview_not_available`） |
| `GET /api/runs/{run_id}/evidence` / `model` / `reviews/latest` | P3：只读证据库 JSON / 模型与目标价 registry（`target_price.is_illustrative=true`、`rating=null`）/ 最新有效评审（`{"summary":…, "review":…}`；404 表示尚无可查看内容） |
| `GET /recorded`、`GET /recorded/{run_id}`、`/recorded/{run_id}/memo/{zh\|en}`、`/recorded/{run_id}/manifest`、`/evidence`、`/model` | P3：RECORDED-REFERENCE 只读回放页面与快照文件（只读 `data/recorded/<run_id>/`，不访问实时 run 状态、不提供写操作） |

## 5. 目录导览

```text
Evident Research/
  README.md                  # 本文件（项目/运行/文件导览）
  task.md                    # P1 实施计划：契约、状态机、门禁、测试矩阵、构建顺序（H2 审阅）
  requirements.txt           # Python 依赖
  .env.example               # 环境变量模板（不含真实 key）
  .gitignore                 # 忽略 .env、runs/、data/raw/、data/experiences.json、.venv/ 等
  .gitattributes             # 统一 LF、PDF/图片按二进制；冻结摘录与 manifest 不转换（保证 sha256 跨 checkout 稳定）
  app/                       # P2–P3：后端内核 + 确定性工具 + Agents + Web 模板/静态资源
    main.py                  # FastAPI create_app(root, controller, pipeline, launch, require_key) + app（挂载 /static）
    api/routes.py            # 页面（/、/runs/{id}、/about、/recorded）与 JSON API/只读视图
    agents/                  # P3：llm_client.py、orchestrator.py、researcher.py、reviewer.py、pipeline.py、catalog.py、mock_llm.py、common.py
    templates/               # P3：base/index/run/about/recorded/recorded_detail；P5：static_pages/*（静态回放模板）
    static/                  # P3：style.css、app.js；P5：static_pages.css、replay.js（静态回放原始 JS/CSS；无 CDN）
    core/
      state.py               # 8 状态状态机 + revision 守卫
      budget.py              # 预算台账（3 轮/2 次尝试/25 工具/900s active，step-boundary）
      store.py               # 单写锁、原子 state/backup、trace 哈希链、trigger 索引、反馈存储
      artifacts.py           # 原子写、内容哈希、冻结候选 frozen/cand-<hash8>
      inputs.py              # 冻结输入加载（brief/config/manifest/update）与哈希
      gates.py               # 10 组确定性门禁（G-IN/EVD/PIT/CIT/NUM/CMP/RPT/MAN/UPD）
      manifest.py            # 交付 manifest 构建/校验（G-MAN-01）
      recovery.py            # 暂停/崩溃对账（backup 回退、半写 trace/tmp 忽略、候选/输入校验）
      updates.py             # 更新事件 payload/trigger_key 与章节失效计划
      controller.py          # 唯一状态/导出写者（冻结门禁、评审隔离、审批导出、暂停恢复、拒绝修复；P3 只读视图）
      recorded.py            # P3：RECORDED-REFERENCE 只读快照生成/索引/路径穿越防护
      errors.py              # 领域异常与 HTTP 状态映射
    tools/
      finance.py             # Decimal 数值、16 类公式、DCF/敏感性/comps、目标价、verify_registry、CLI
      evidence.py            # 引文规范化匹配、来源白名单、重复合并、evidence_set_hash
      pit.py                 # 时点/白名单/估算标注检查
      citations.py           # [EV-xxxxxx] / {{FIG:...}} 校验与引用覆盖率
      wording.py             # 结构/披露/禁用词/目标价标注/双语一致性
      report.py              # Markdown 安全渲染、中英文独立 HTML、自动证据索引
      docparse.py            # 章节解析（## summary 等）
  prompts/                   # Orchestrator / Researcher / Reviewer 提示词 + 写作规范
  references/                # 评审 rubric、严重度策略、禁用词/免责声明、数据政策
  data/
    companies/moore_threads/ # 初始研究：brief.md、config.json、manifest.json（17 个来源）
      sources/               # 17 个来源短摘录（SRC-*.md，含元数据表、原文短引文≤160 字符、关键数据点）
    updates/moore_2026q3/    # 2026Q3 季报更新事件（仅 linked update run；新 run as_of=2026-10-29）
      manifest.json          # 事件元数据、payload_sha256、trigger_key
      sources/               # 4 个更新来源摘录（Q3 季报 + 3 篇媒体）
    recorded/                # P5：RECORDED-REFERENCE 回放快照（2 个真实已交付 run + index.json；字节级副本）
    raw/                     # 本地完整 PDF 原件（gitignored，不入库；检查时可按需保留/删除）
  output/                    # P4：真实 Live 交付导出（各 14 个文件）
    run-20261220-073111-4d80ea/  # 首次覆盖（as_of 2026-09-30，DELIVERED，round 2 clean）
    run-20261220-074031-050f5c/  # 2026Q3 linked update（as_of 2026-10-29，DELIVERED，round 1 clean）
  audit/                     # P3+：export_evidence.py 自定义输出目录（默认写 docs/verification-evidence/）
  docs/
    company-brief.md         # 公司/产品简报（Final §1）
    architecture.md          # 架构与设计说明（Final §2 配套）
    roles-and-workflow.md    # 团队与工作流图/角色契约（Final §2）
    verification.md          # P0–P4 验证记录与后续 P5 证据索引（含 §2.9 真实 Live 交付）
    owner-log.md             # D/E/H 决策、执行确认与签核记录（含 E-08/E-09/E-10）
    screenshots/             # P4：10 张真实交付截图（p4_*.png）；P5：4 张部署站点匿名截图（p5_*_anonymous.png）
    verification-evidence/   # P4：两个已交付 run 的 export_evidence 审计 JSON
  scripts/
    build_manifests.py       # P1：从摘录元数据表重建 manifest（sha256/size/payload/trigger_key）
    smoke_llm.py             # P1：仅用标准库的 Opencode Go 连通性冒烟脚本
    make_recorded.py         # P3：从真实已交付 run 生成 RECORDED-REFERENCE 只读快照
    export_evidence.py       # P3：校验已交付导出（G-MAN-01）并写审计 JSON
    build_pages.py           # P5：由 data/recorded/ 构建 GitHub Pages 静态回放（STATIC 回放，非实时）
  .github/workflows/
    ci.yml                   # P5：确定性测试（unittest + pytest + node --check）与静态构建
    pages.yml                # P5：构建并部署静态回放到 GitHub Pages（需 Settings → Pages = GitHub Actions）
  _site/                     # P5：build_pages.py 构建产物（gitignored，由 CI 构建部署）
  tests/
    README.md                # 测试说明与 377 项清单
    p2_fixtures.py           # P2 合成 fixture（临时目录副本 + FakeClock，不写真实 runs/output）
    # P1 契约（21）
    test_data_contracts.py   # 数据/配置/清单/摘录/忽略规则/无 LICENSE
    test_prompts_references.py # 提示词/参考/文档/H1-H2 签核记录
    # P2 tools（169）
    test_finance.py          # 数值公式、DCF/comps/敏感性、目标价、verify_registry 篡改
    test_finance_cli.py      # build_registry_from_spec + python -m app.tools.finance CLI
    test_evidence_pit.py     # 证据引文/来源/重复/时点/估算标注
    test_citations_wording.py # 引用覆盖、目标价绑定、结构/披露/禁用词/双语
    test_report.py           # 中英文 HTML 渲染、转义、引用锚点、证据索引
    # P2 后端内核/流程/API（90）
    test_state_budget.py     # 状态机、预算、原子写/冻结候选、store/trace
    test_gates.py            # G-IN/EVD/PIT/CIT/NUM/CMP/RPT/UPD 门禁与篡改
    test_controller_flow.py  # 端到端到 DELIVERED、修复轮、评审隔离、预算、并发
    test_manifest.py         # G-MAN-01 绑定与篡改检测
    test_updates.py          # 更新事件校验、linked update run、幂等/并发
    test_recovery.py         # 暂停/备份恢复/半写 trace/候选篡改/输入变化
    test_api.py              # FastAPI TestClient：无 key 409、生命周期、artifacts 白名单、反馈
    # P3 Agents / LLM / 脚本 / Web（90）
    test_llm_client.py       # LLM 客户端（MockTransport）：请求头/thinking disabled/JSON 解析/超时/脱敏/usage
    test_agents_pipeline.py  # 证据目录、三角色校验、mock 流水线（初始+更新）、重试/耗尽、暂停恢复
    test_scripts_p3.py       # make_recorded.py 只读快照与 export_evidence.py 审计
    test_web_ui_templates.py # Jinja2 模板渲染/XSS 转义/只读回放/静态资产 token
    test_web_p3.py           # 页面与只读端点、双语预览与目标价、经 API 的 mock 流水线、只读回放
    # P5 静态回放（7）
    test_pages_p5.py         # 快照只读/字节一致、build_pages 静态站点、相对链接/无 Live 写表面、匿名 HTTP 服务、工作流契约
```

> 配套手册（工作区 `Manual&Guideline\Manual\`）：`Git手工Push操作指南.md`、`Opencode接入操作手册.md`。
> 当前目录的 Git 身份按 D-12：README 中的姓名/学号待 Owner 提供后回填（H3/H4 已于 2026-12-20 确认通过；见 `docs/owner-log.md`）。

## 6. 架构与团队（摘要；详见 `docs/architecture.md`、`docs/roles-and-workflow.md`、`task.md`）

- **3 个 LLM Agent**：Orchestrator（计划/修复指令）、Researcher（取证→建模→中英文撰写三个固定子步骤）、Reviewer（每轮全新上下文，检查引用/时点、数字/目标价假设、中英文一致性、反方风险）。
- **纯 Python Controller + 确定性门禁**：8 状态状态机、预算/时限、冻结候选哈希、10 组硬门禁、评审隔离、检查点/恢复、manifest 校验。
- **状态**：`READY → GENERATING → REVIEWING → AWAITING_APPROVAL → DELIVERED`；另有 `PAUSED / EXHAUSTED / CANCELLED`。
- **预算（D-08=A 锁定）**：最多 3 轮；每步最多 2 次尝试；单次 LLM 调用 90s；每轮工具 ≤25；总 active 时长 900s；1 次干净评审。
- **交付**：Owner 在页面点击「批准交付」+ 最终 manifest 校验通过 → `DELIVERED`；随后可导出 `output/<run_id>/` 并发布 GitHub Pages 静态回放（E-13）。

## 7. 文档

- `docs/company-brief.md` — 公司/产品/客户/质量判定（Final §1）
- `docs/architecture.md` — 系统架构、组件、状态机/门禁/恢复/Evo 说明（已更新 P3/P4）
- `docs/roles-and-workflow.md` — 团队图与角色契约（P1 草稿）
- `docs/verification.md` — P0–P5 验证记录与证据索引（§2.9 P4 真实 Live 交付、§2.10 P5 静态回放/E-13 匿名验证）
- `docs/owner-log.md` — Owner 决策、签核与执行记录（§2 E-08/E-09/E-10/E-13、§4 P4/P5）
- `task.md` — 实施计划、精确契约、构建顺序（P0–P5 完成；H3/H4 与最终收尾待 Owner 确认）
- 工作区手册：`..\Manual&Guideline\Manual\Git手工Push操作指南.md`、`..\Manual&Guideline\Manual\Opencode接入操作手册.md`

## 8. 免责声明与许可

- 本仓库**不加 LICENSE**（按 D-02 决定，默认版权保留）。
- 所有研究输出仅用于课程/研究演示，不构成投资建议、买卖要约或任何保证；与摩尔线程（688795.SH）无关联、未受其委托；公开来源版权归原权利人，仓库仅保存必要短摘录与来源链接，完整第三方文档不入库。
- 本项目尚未实现完整 Evo（D-09=A：仅保留反馈记录）。
