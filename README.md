# iAnal — Evidence-Anchored Company Research Demo

> **公司**：iAnal ｜ **项目名**：`evident-research` ｜ **仓库**：https://github.com/lcy09/iAnal （public）
> **项目定位**：AI Coding in Finance 课程作业级 Demo —— 用一支 3 角色 Agent 团队，在公开披露信息上产出**中英文各一份**、可回查证据、可复算数字、经独立评审的公司研究备忘录（含估值区间与目标价，不含催化剂、不含评级）。
> **当前进度**：**P0/P1 已完成；H1/H2 于 2026-12-20 通过；E-07 LLM 冒烟 OK**；Git 已迁移为 SHA-256 并完成本地提交，**等待 Owner 首次手工 push**；**P2–P5 待 push 成功后启动**。本 README 中标注“计划/待实现”的功能尚未可运行。

### P0/P1 验证快照（2026-12-20）

- **冻结数据**：初始 manifest **17 条**来源摘录（`data/companies/moore_threads/`）+ 2026Q3 更新事件 **4 条**来源摘录（`data/updates/moore_2026q3/`）；全部为公开来源短摘录（引文行最长 128 字符，≤160 上限），完整 PDF 仅存本地 `data/raw/`（gitignored，不入库）。
- **契约测试**：`python -m unittest discover -s tests` → **21 项通过**（标准库 unittest；数据/配置/提示词/评审清单/`.gitignore`/无 LICENSE 等）。
- **官方原件核对**：2025 年报（230 页）、2026Q1（11 页）、2026H1（178 页）、2026Q3（12 页）完整 PDF 已本地存于 `data/raw/`，摘录中的关键数字与引文已按官方 PDF 页码核对。
- **更新事件**：`trigger_key = 2328f3927ef2c5b856b66d728389d1beddbfa3e1740779bc889961c3c6ef73c4`（算法与输入见 `data/updates/moore_2026q3/manifest.json`）；重复触发将幂等返回同一 linked run。
- **签核与冒烟**：**H1/H2 于 2026-12-20 由 Owner 确认通过**；Owner 在本地创建并填写 `.env` 后运行 `python scripts/smoke_llm.py` → **OK**（只记录脱敏结果，未记录 key）。
- **Git 基线（SHA-256）**：远端 `lcy09/iAnal` 为 SHA-256 仓库（GitHub `Initial commit` `93f26e4e…`，64 位）；因首次 push 报 hash algorithm 不兼容，本地已备份旧 `.git` 后重建为 SHA-256，并在远端 `Initial commit` 之上建立 P0/P1 基线 `b4c3c9d…`（55 files；本地 `README.md`/`.gitignore` 覆盖远端占位/模板）及签核/迁移记录提交；`main` 跟踪 `origin/main`，**领先 2 个提交、尚未 push**（不使用 force）。
- **尚未执行**：由 Owner 执行首次手工 `git push -u origin main`；P2–P5 实现、真实 Live run、GitHub Pages 发布。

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

## 3. 当前状态（P0/P1）

| 内容 | 状态 | 位置 |
|---|---|---|
| 公司/产品简报 | ✅ P1 完成（H1 通过 2026-12-20） | `docs/company-brief.md` |
| 实施计划与契约 | ✅ P1 完成（H2 通过 2026-12-20） | `task.md` |
| 摩尔线程公开资料摘录与清单 | ✅ P1 已冻结（17 条初始来源 + 4 条更新来源；H1 通过 2026-12-20） | `data/companies/moore_threads/`、`data/updates/moore_2026q3/` |
| LLM / 数据 / 评审配置 | ✅ P1 完成（H2 通过 2026-12-20） | `data/companies/moore_threads/config.json`、`references/`、`prompts/` |
| 角色提示词与评审规则 | ✅ P1（H2 通过 2026-12-20） | `prompts/`、`references/` |
| 契约测试 | ✅ P1（21 项通过；标准库 unittest；签核回填后复跑通过） | `tests/` |
| 清单重建脚本 | ✅ P1（重算 sha256/size 并写 manifest + trigger_key） | `scripts/build_manifests.py` |
| LLM 冒烟脚本 | ✅ P1（2026-12-20 真实冒烟 **OK**；仅记录脱敏结果） | `scripts/smoke_llm.py` |
| 本地完整 PDF 原件 | ✅ 4 份已存本地（gitignored，不入库） | `data/raw/` |
| Git 远端推送 | ⏳ 待 Owner 首次手工 `git push -u origin main`（本地 SHA-256 已就绪，领先 2 个提交） | `main` → `origin/main` |
| FastAPI 后端、Agents、Web 页面、交付流水线 | ⏳ P2–P5 待实现（push 成功后启动） | `app/`（骨架） |
| 真实 Live run、GitHub Pages 静态回放 | ⏳ P4–P5 待执行 | `output/`、`data/recorded/` |

## 4. 快速开始（P1 数据契约/冒烟已可运行；Web 应用 P2 后可用）

### 4.1 环境

- Windows PowerShell、Python **3.13.1**、Microsoft Edge
- 依赖见 `requirements.txt`（P2 实现后使用；当前 P1 契约测试/冒烟脚本仅用标准库）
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

### 4.3.1 契约测试与清单重建（P1 已可运行）

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -X utf8 -m unittest discover -s tests -v   # P1：21 项通过
python -X utf8 scripts/build_manifests.py          # 修改摘录后重算 sha256/size 并重建两份 manifest
```

### 4.4 运行 Web 应用（P2 实现后才可用；当前为计划命令）

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
# Edge 打开 http://127.0.0.1:8000
```

## 5. 目录导览

```text
Evident Research/
  README.md                  # 本文件（项目/运行/文件导览）
  task.md                    # P1 实施计划：契约、状态机、门禁、测试矩阵、构建顺序（H2 审阅）
  requirements.txt           # Python 依赖
  .env.example               # 环境变量模板（不含真实 key）
  .gitignore                 # 忽略 .env、runs/、data/raw/、.venv/ 等
  .gitattributes             # 统一 LF、PDF/图片按二进制；冻结摘录与 manifest 不转换（保证 sha256 跨 checkout 稳定）
  app/                       # P2+：FastAPI 后端、Controller、Agents、工具（当前为骨架说明）
  prompts/                   # Orchestrator / Researcher / Reviewer 提示词 + 写作规范
  references/                # 评审 rubric、严重度策略、禁用词/免责声明、数据政策
  data/
    companies/moore_threads/ # 初始研究：brief.md、config.json、manifest.json（17 个来源）
      sources/               # 17 个来源短摘录（SRC-*.md，含元数据表、原文短引文≤160 字符、关键数据点）
    updates/moore_2026q3/    # 2026Q3 季报更新事件（仅 linked update run；新 run as_of=2026-10-29）
      manifest.json          # 事件元数据、payload_sha256、trigger_key
      sources/               # 4 个更新来源摘录（Q3 季报 + 3 篇媒体）
    recorded/                # P4+：RECORDED-REFERENCE 回放快照（当前为空）
    raw/                     # 本地完整 PDF 原件（gitignored，不入库；检查时可按需保留/删除）
  output/                    # P4+：已验证 Live run 导出（当前为空）
  docs/
    company-brief.md         # 公司/产品简报（Final §1）
    architecture.md          # 架构与设计说明（Final §2 配套）
    roles-and-workflow.md    # 团队与工作流图/角色契约（Final §2）
    verification.md          # 契约/P1 验证记录；P2+ 持续追加
    owner-log.md             # D/E/H 决策、执行确认与签核记录
    screenshots/             # P4+：演示截图
  scripts/
    build_manifests.py       # P1：从摘录元数据表重建 manifest（sha256/size/payload/trigger_key）
    smoke_llm.py             # P1：仅用标准库的 Opencode Go 连通性冒烟脚本
  tests/
    test_data_contracts.py   # P1 数据/配置/清单/摘录/<.gitignore>/无 LICENSE 契约
    test_prompts_references.py # P1 提示词/复盘清单/文档/owner-log 契约
    README.md                # 测试说明与 P2+ 测试计划
```

> 配套手册（工作区 `Manual&Guideline\Manual\`）：`Git手工Push操作指南.md`、`Opencode接入操作手册.md`。
> 当前目录的 Git 身份按 D-12：README 中的姓名/学号待 Owner 在 H4 前提供（见 `docs/owner-log.md`）。

## 6. 架构与团队（摘要；详见 `docs/architecture.md`、`docs/roles-and-workflow.md`、`task.md`）

- **3 个 LLM Agent**：Orchestrator（计划/修复指令）、Researcher（取证→建模→中英文撰写三个固定子步骤）、Reviewer（每轮全新上下文，检查引用/时点、数字/目标价假设、中英文一致性、反方风险）。
- **纯 Python Controller + 确定性门禁**：8 状态状态机、预算/时限、冻结候选哈希、10 组硬门禁、评审隔离、检查点/恢复、manifest 校验。
- **状态**：`READY → GENERATING → REVIEWING → AWAITING_APPROVAL → DELIVERED`；另有 `PAUSED / EXHAUSTED / CANCELLED`。
- **预算（D-08=A 锁定）**：最多 3 轮；每步最多 2 次尝试；单次 LLM 调用 90s；每轮工具 ≤25；总 active 时长 900s；1 次干净评审。
- **交付**：Owner 在页面点击「批准交付」+ 最终 manifest 校验通过 → `DELIVERED`；随后可导出 `output/<run_id>/` 并发布 GitHub Pages 静态回放（E-13）。

## 7. 文档

- `docs/company-brief.md` — 公司/产品/客户/质量判定（Final §1）
- `docs/architecture.md` — 系统架构、组件、状态机/门禁/恢复/Evo 说明（P1 草稿）
- `docs/roles-and-workflow.md` — 团队图与角色契约（P1 草稿）
- `docs/verification.md` — P1 验证记录与后续证据索引
- `docs/owner-log.md` — Owner 决策与签核记录
- `task.md` — P2–P5 实施计划、精确契约、构建顺序
- 工作区手册：`..\Manual&Guideline\Manual\Git手工Push操作指南.md`、`..\Manual&Guideline\Manual\Opencode接入操作手册.md`

## 8. 免责声明与许可

- 本仓库**不加 LICENSE**（按 D-02 决定，默认版权保留）。
- 所有研究输出仅用于课程/研究演示，不构成投资建议、买卖要约或任何保证；与摩尔线程（688795.SH）无关联、未受其委托；公开来源版权归原权利人，仓库仅保存必要短摘录与来源链接，完整第三方文档不入库。
- 本项目尚未实现完整 Evo（D-09=A：仅保留反馈记录）。
