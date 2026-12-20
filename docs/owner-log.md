# Owner Log（决策、执行确认与签核记录）

> 项目：iAnal / evident-research｜维护：Owner（你）与 AI（授权执行时记录）
> 说明：本文件是人工事项留痕；H1–H4 的正式签核仍需 Owner 本人确认（可直接在 §3 表填写「通过/修改」并注明时间，或回复 AI 后回填）。
> 最近更新：2026-12-20（P0/P1 完成，待 H1/H2 签核）

## 1. 已确认决策（D-01–D-12，2026-12-19 / 2026-12-20）

| ID | 日期 | 类型 | 确认记录 | 关联 |
|---|---|---|---|---|
| D-01 | 2026-12-19 | 决定 | 公司名 **iAnal**；项目名 `evident-research`；`company_id=ianal` | `方案B-详细架构与人工事项.md` §8.1；README |
| D-02 | 2026-12-19 | 决定 | GitHub 仓库 `lcy09/iAnal`（public，已建好）；**不加 LICENSE**；README 写仓库链接 | `https://github.com/lcy09/iAnal` |
| D-03 | 2026-12-19 | 决定 | 研究对象摩尔线程（688795.SH，上交所科创板），公开财报与其他公开可收集材料；**中英文各一份**；`as_of=2026-09-30` | `data/companies/moore_threads/brief.md` |
| D-04 | 2026-12-19 | 决定 | 选 A 调整版：**去掉催化剂；不出评级；给出目标价**；含 1 次 2026Q3 季报更新演示 | `data/companies/moore_threads/config.json` |
| D-05 | 2026-12-19 | 决定 | 简化架构：3 个 LLM Agent + Python Controller；1 次干净评审、最多 3 轮；无嵌套/并行/完整 Evo | `task.md` |
| D-06 | 2026-12-20 | 决定 | **Opencode Go 订阅 + DeepSeek flash 1214（模型 ID `deepseek-v4.1-flash`）**；`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`；key 已有，只放本地 `.env`；Privacy Region 已设 Global | `Manual&Guideline\Manual\Opencode接入操作手册.md` |
| D-07 | 2026-12-20 | 决定 | 选 A：本地 `uvicorn` Live 演示；源码 `lcy09/iAnal`；**GitHub Pages 静态回放已确认启用（E-13）**；不做公网 Live 托管 | `task.md`；README |
| D-08 | 2026-12-19 | 决定 | 选 A：锁定默认政策/预算（1 次干净评审、最多 3 轮、每步 2 次尝试、单次 90s、每轮工具 ≤25、总 active 900s、引用覆盖 100%、数值容差 0；季报失效 `financials/valuation/summary`；无 `catalysts`） | `data/companies/moore_threads/config.json` |
| D-09 | 2026-12-19 | 决定 | 选 A：交付必须 Owner 点「批准交付」；默认不启用经验注入（仅记录反馈）；不做完整 Evo | `task.md` §9 |
| D-10 | 2026-12-19 | 决定 | 同意默认方案：真实公司版中英文免责声明 + 默认中英文禁用词（含评级词） | `references/prohibited_wording.md` |
| D-11 | 2026-12-19 | 决定 | 默认方案 A：至少 1 次真实 Live run 导出 `output/<run_id>/` + 关键截图（不要求录屏）；含 E-13 Pages 匿名验证证据 | `docs/verification.md` |
| D-12 | 2026-12-19 | 决定 | 默认方案 A：README 署名（姓名/学号按课程要求，待 Owner 提供）+ 全历史 push 到 `main` + 如需 ZIP 按规范打包 `studentID-aic.zip` | README（身份待填）；E-14 |

## 2. 执行输入确认（2026-12-20）

| ID | 日期 | 类型 | 记录 | 状态 |
|---|---|---|---|---|
| E-01 | 2026-12-20 | 执行确认 | 项目目录 `G:\G CodeWorkspace\iAnal\Evident Research`（已有 `.git`，分支 `main`）；Git 身份已配置：`lcy09` / `61619408+lcy09@users.noreply.github.com`；**AI 负责本地配置 remote `git@github.com:lcy09/iAnal.git` + 写文件 + 本地 commit（不 push）**；**Owner 只负责手工 `git push` 并输入 passphrase**；不启用 `ssh-agent` | remote `origin` 已配置；本地基线提交 `02258a7`（未 push）；首次手工 push 待 Owner |
| E-02 | 2026-12-20 | 执行确认 | 本地项目目录同上；Windows PowerShell；Python **3.13.1**；浏览器 **Microsoft Edge**；不需要 Docker/公网托管 | ✅ 已确认 |
| E-03 | 2026-12-20 | 执行确认 | D-01–D-12 与执行输入已确认；由 AI 起草 `docs/company-brief.md` 与公开资料摘录，待 Owner H1 审阅签核 | ✅ 草稿已产出（P1 完成） |
| E-04 | 2026-12-20 | 执行确认 | **由 AI 搜集并摘录摩尔线程公开资料**；只在仓库保存必要短摘录与来源链接/哈希；完整第三方 PDF 放 `data/raw/`（gitignored）不入库 | ✅ 已产出：初始 17 条来源 + 更新 4 条来源；4 份官方 PDF 仅存本地 `data/raw/`；待 H1 审阅 |
| E-07 | 2026-12-20 | 执行确认 | Opencode Go 订阅；Owner 已有 API key；Privacy Region 已设 Global；模型 ID `deepseek-v4.1-flash` 已确认；待项目骨架生成后由 Owner 将 key 写入 `G:\G CodeWorkspace\iAnal\Evident Research\.env` 并运行 `python scripts/smoke_llm.py` | 骨架已生成；`.env` **尚未创建**；冒烟待 Owner 执行 |

## 3. 待 Owner 签核（P1 阶段）

| 签核点 | 日期 | 签核结果 | 备注 |
|---|---|---|---|
| **H1 立项与数据签核** | （待填） | ⏳ 待签核 | 请审阅：`docs/company-brief.md`；`data/companies/moore_threads/brief.md`、`config.json`、`manifest.json`、`sources/*.md`（17 个）；`data/updates/moore_2026q3/`（更新事件 manifest + 4 个来源摘录）。重点确认：标的与 `as_of=2026-09-30`、中英文各一份、含目标价/无评级/无催化剂、公开来源清单与短摘录范围、完整 PDF 仅在本地 `data/raw/` 不入库。 |
| **H2 计划、政策与措辞签核** | （待填） | ⏳ 待签核 | 请审阅：`task.md`、`data/companies/moore_threads/config.json`、`prompts/*.md`、`references/*.md`、`tests/`。重点确认：D-08 预算/门禁锁定值、D-09 不启用经验注入且必须 Owner 点「批准交付」、D-10 中英文免责声明与禁用词（含评级词）、P2–P5 构建顺序与验收标准。 |

### 3.1 H1 审阅要点（数据速览，详情见摘录与 `docs/verification.md` §2.3）

- **冻结数据规模**：初始 17 条来源摘录 + 更新事件 4 条来源摘录；官方原文核对：2025 年报（230 页）、2026Q1（11 页）、2026H1（178 页）、2026Q3（12 页）均仅存本地 `data/raw/`（gitignored）。
- **FY2025（as_of 前）**：营业收入 15.0553 亿元（+243.37%）；归母净利润 -10.0079 亿元；扣非归母 -10.8803 亿元；毛利率 65.57%；研发投入 13.0503 亿元（占营收 86.68%）；经营现金流净额 -29.56 亿元；前五大客户占销售总额 91.36%。
- **2026Q1（as_of 前）**：营业收入 7.3760 亿元（+155.35%）；归母净利润 0.2936 亿元（扭亏，但非经常性损益 0.8364 亿元，其中政府补助 0.7006 亿元）；扣非归母 -0.5428 亿元；经营现金流净额 -14.87 亿元。
- **2026H1（as_of 前）**：营业收入 17.3631 亿元（+147.42%）；归母净利润 -0.1156 亿元（减亏 95.73%）；扣非归母 -1.5082 亿元；毛利率 56.95%；研发投入 7.6915 亿元（占营收 44.30%）；经营现金流净额 -21.69 亿元；存货 35.50 亿元（占总资产 20.97%）。
- **2026Q3 更新事件（仅 linked update run）**：披露日 2026-10-28 晚/公告页 2026-10-29；前三季度营收 32.89 亿元（+319.15%）；归母净利润 0.3770 亿元；扣非归母 -1.3075 亿元；Q3 单季营收 15.52 亿元（+1773.92%）；Q3 单季扣非归母 0.2007 亿元（首次单季扣非转正）。初始 run 严禁使用该事件资料。
- **免责声明**：D-10-v1 中英文文本已写入 `config.json` 与 `references/prohibited_wording.md`（含“无关联/未受委托/非投资建议/目标价演示性模型输出”）。

## 4. P0/P1 执行记录（2026-12-20，AI 按授权执行；未 push）

| 事项 | 状态 | 记录 |
|---|---|---|
| remote 配置（E-01） | ✅ 已配置 | `origin git@github.com:lcy09/iAnal.git`（fetch/push，SSH） |
| P0/P1 文件与数据（E-03/E-04） | ✅ 已完成 | 骨架、`README.md`、`task.md`、`docs/`、`prompts/`、`references/`、`data/`（初始 17 + 更新 4 来源摘录；manifest 由 `scripts/build_manifests.py` 生成）、`scripts/smoke_llm.py`、`tests/` |
| 契约测试 | ✅ 通过 | `python -X utf8 -m unittest discover -s tests -v` → 21 tests OK（仅标准库；无真实 LLM 调用） |
| 本地完整 PDF | ✅ 仅本地 | `data/raw/` 4 份官方 PDF（gitignored，不进入 Git） |
| 本地基线提交 | ✅ 已提交（未 push） | `02258a7`（2026-12-20 12:45:11 +0800；55 files / 3620 insertions）；文档回填提交紧随其后，hash 见 `git log --oneline` |
| 填写 `.env` + 运行 `scripts/smoke_llm.py`（E-07） | ⏳ 待 Owner | `.env` 尚未创建；填写后只回报脱敏结果（`OK` 或错误码/状态），**不要发送 key** |
| 首次手工 push（E-01） | ⏳ 待 Owner | 在项目目录执行 `git push -u origin main`，提示 `Enter passphrase for key '.../id_rsa':` 时输入 passphrase；AI 不 push |
| H1 / H2 签核 | ⏳ 待 Owner | 见 §3；回复「H1 通过；H2 通过」或修改意见 |
| P2–P5 实现、真实 Live run、Pages 发布（E-13）、H3/H4 | ⏳ 待 H1/H2 后启动 | 详见下方 §5 |

## 5. 下一步操作顺序（Owner）

1. **审阅 H1/H2**：按 §3 的清单检查关键文件，确认或提修改；通过后回复 AI（会回填 §3 日期与结果）。
2. **填写本地 `.env` 并冒烟**（不涉密回报）：在 `G:\G CodeWorkspace\iAnal\Evident Research` 执行 `Copy-Item .env.example .env` → `notepad .env`，填入你的 Opencode key（仅存本地 `.env`，已被 gitignore）；然后 `python scripts/smoke_llm.py`，把输出（`OK ...` 或错误码）发给 AI；**不要把 key 或 `.env` 内容发给 AI/截图/提交**。
3. **首次手工 push**：`cd "G:\G CodeWorkspace\iAnal\Evident Research"` → `git push -u origin main`，按提示输入 `id_rsa` passphrase（见 `Manual&Guideline\Manual\Git手工Push操作指南.md`）。
4. **授权进入 P2–P5**：H1/H2 通过后，AI 按 `task.md` §11 构建顺序实现后端内核与工具、Agents 与 Web 界面、本地 Live run 与恢复/更新演练、GitHub Pages 静态回放（E-13）与最终交付；每一步 AI 仅本地 commit，你手工 push。
5. **H3/H4 与课程收尾**：提供 README 所需姓名/学号（D-12），完成最终签核、ZIP（如需）与演示录屏/截图（D-11）。
