# 公司/产品简报（Company & Product Brief）

> 版本：v1.0（P1 完成，H1 于 2026-12-20 通过）｜ 日期：2026-12-20
> 对应课程要求：Final Project Requirement §1（公司、客户、产品）
> 关联：`task.md`、`data/companies/moore_threads/brief.md`、`docs/owner-log.md`

## 1. 公司

- **名称**：iAnal（项目名 `evident-research`）
- **一句话定位**：面向小型资管与家办投研负责人的 AI-native 公司研究工作室 —— 只做"证据可回查、数字可复算、独立评审、人工签核"的公司研究备忘录。
- **Owner**：你本人（创始人/产品负责人，保留最终研究判断与发布签核；README 的姓名/学号待 H4 前按课程要求填写）。
- **为什么是一人公司**：研究初稿与数据整理交给 3 个受治理的 Agent 角色 + Python 控制器/门禁；Owner 只保留问题品味、关键假设判断与最终决策；引擎复用，每新增客户/标的只是新项目工作区。

## 2. 客户与问题

- **主客户（演示设定）**：小型资产管理机构、家族办公室的投研负责人（buy-side generalist）—— 覆盖多行业、人手少、没有全职研究员团队。
- **痛点**：
  1. 中小市值/高关注度公司（如国产 GPU）研究资料分散，临时覆盖耗时；
  2. 通用 LLM 写研报容易编造引用、口径与数字，不能直接进投委会材料；
  3. 财务模型与交叉核对重复劳动多；
  4. 缺少独立反方视角与一致的质量门槛。
- **产品承诺**：在明确 `as_of` 与冻结公开来源下，交付一份**结论可回查证据、数字可复算、假设被独立评审挑战、过程留痕**的公司研究包。

## 3. 产品（Demo 范围）

**研究标的**：摩尔线程（688795.SH，上海证券交易所科创板），初始 `as_of = 2026-09-30`；另含一次 2026Q3 季报更新事件（在 cutoff 之后披露，仅用于 linked update run）。

**一次成功 run（`DELIVERED`）的交付包**：

| 交付件 | 内容 |
|---|---|
| 研究备忘录（中英文各一份） | `memo.zh.html`、`memo.en.html`：摘要、商业模式、行业与竞争、财务分析、估值与目标价（区间/情景/敏感性）、风险与反方观点、附录；**不含催化剂、不含买卖评级** |
| 可重算模型输出 | 标准化财务表、比率、DCF、comps、敏感性表、目标价推导、统一 figure registry（`model/outputs.json` + CSV） |
| 证据库 | 每条证据的公开来源 URL、定位、短引文、发布/可用时点（`evidence/index.json`） |
| 评审档案 | 每轮 Reviewer 结构化报告与 findings 解决状态（`reviews/round-XX/review.json`） |
| 交付 manifest | 绑定输入/配置/候选/产物/检查/评审/签核的清单与哈希（`delivery-manifest.json` + `.sha256`） |
| 更新版（演示 1 次） | 2026Q3 季报触发的 linked run（新 run `as_of` 取实际披露日；重审 `financials/valuation/summary`；`business/industry/risks` 仅证据未变并复检后复用） |

**客户如何使用**：投前初筛、投后跟踪、投委会讨论准备；在浏览器查看中英文报告、点击引用核对证据、查看模型与评审 findings；Owner 在页面点击「批准交付」后才算正式交付。

## 4. 质量判定（验收标准）

1. 公开来源全部登记来源/定位/URL/获取与可用时点；中英文两版所有事实与数字均可追溯到 evidence ID 或 figure ID；引用覆盖率 100%；两版数字与关键结论一致；
2. 无时点违规（`available_at <= as_of`；初始 run 不使用 2026-09-30 之后的资料，如 2026Q3 季报）；
3. 10 组确定性门禁（输入/证据/时点/引用/数字/模型不变量/结构披露/评审/manifest/更新幂等）全部通过；
4. Reviewer 报告有效且 **0 未解决 BLOCKER/MAJOR**（`MINOR` 记入 `known_limitations`）；D-08 锁定 1 次干净评审；
5. Owner 在页面点击「批准交付」且最终 manifest 校验通过 → `DELIVERED`；
6. 合规：两版均含真实公司版免责声明与 `as_of`；**不出现买卖评级词**；目标价只作为绑定 `FIG-TARGET-PRICE` 的演示性模型输出并标注"不构成投资建议"；
7. 测试通过；Git 历史完整；禁止伪造 live 结果；recorded 回放与 GitHub Pages 静态回放均醒目标注非实时。

> 说明：`DELIVERED` 只表示流程与证据达标，不代表看多/看空或结论必然正确；若证据不足，报告可给出"证据不足、无法给出估值区间"的合法结论。

## 5. 研究范围与明确不做

- **In scope**：1 家真实上市公司（摩尔线程）+ 1 个 2026Q3 季报更新 preset；中英文各一份（不含催化剂、不含评级、含目标价）；本地 Live 演示、暂停/恢复、更新幂等、GitHub Pages 静态回放（已确认启用，E-13）；3 个 LLM Agent（Orchestrator / Researcher / Reviewer）+ Python Controller。
- **Out of scope**：公网 Live 托管；多公司/更多语言/全行业模板；真实私有数据/付费受限资料；实盘交易、下单、个性化投资建议、自动对外发布；完整 Evo（D-09=A：仅保留反馈记录，不启用经验注入）；精美复杂前端。

## 6. Owner 保留的决策与审批

- 范围/政策/预算/验收标准（H2）；数据来源与措辞/免责文案签核（H1/H2）；
- 最终研究包签核：页面「批准交付 / 要求修改 / 取消」（E-08/E-11/H4）；
- 是否发布/更新 GitHub Pages 静态回放（已确认启用，E-13）；
- API key 由 Owner 写入本地 `.env`，不入仓库/聊天；
- 最终提交、打包与课程 ZIP（E-14/H4）。

## 7. 免责声明（已批准，D-10）

- 中文：仅用于课程/研究演示，不构成投资建议、买卖要约或任何保证；与摩尔线程（688795.SH）无关联、未受其委托；基于截至 `as_of` 的公开信息，请以官方披露为准。目标价为基于显式假设的演示性模型输出，不构成投资建议。
- English: For course/research demonstration only. Not investment advice or an offer. Not affiliated with or commissioned by Moore Threads (688795.SH). Based on public information available as of the stated as_of date; refer to official disclosures. The target price is an illustrative model output based on explicit assumptions, not investment advice.

## 8. 签核

| 签核 | 状态 | 记录 |
|---|---|---|
| H1 立项与数据签核 | 2026-12-20 | ✅ 通过（Owner 确认），记录见 `docs/owner-log.md` §3 |
