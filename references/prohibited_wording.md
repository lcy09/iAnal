# Prohibited Wording & Disclaimers（D-10-v1，已批准）

> 用于 `tools/wording.py`（`G-CMP-01`）与 Reviewer 评审；中英文两版都检查。

## 1. 已批准免责声明（必须原样/等价出现在两版报告的显著位置：摘要前/报告页首或页脚 + 附录）

### 中文（D-10-v1 zh）
> 仅用于课程/研究演示，不构成投资建议、买卖要约或任何保证；与摩尔线程（688795.SH）无关联、未受其委托；基于截至 as_of 的公开信息，请以官方披露为准。目标价为基于显式假设的演示性模型输出，不构成投资建议。

### English (D-10-v1 en)
> For course/research demonstration only. Not investment advice or an offer. Not affiliated with or commissioned by Moore Threads (688795.SH). Based on public information available as of the stated as_of date; refer to official disclosures. The target price is an illustrative model output based on explicit assumptions, not investment advice.

要求：每版须同时出现其对应语言免责声明及 `as_of`（初始 run：`2026-09-30`）；不得删减"无关联/未受委托/非投资建议/目标价演示"语义。

## 2. 禁用词与禁用表述（命中即 `G-CMP-01` 失败 / Reviewer 至少 MAJOR 或 BLOCKER）

### 评级 / 推荐类（BLOCKER）
- 中文：买入、卖出、增持、减持、强烈推荐、推荐评级、买入评级、卖出评级、增持评级、减持评级、跑赢行业、跑输行业、优于大市、弱于大市、目标价意味着买入、建议买入、建议卖出 等。
- English: buy rating, sell rating, hold rating, strong buy, strong sell, overweight, underweight, outperform, underperform, market outperform, market underperform, accumulate, reduce, recommend buying, recommend selling, buy/sell/hold recommendation 等。
- 说明：单独的名词"评级"也不应作为报告结论/章节出现（风险披露/免责声明等必要合规语境请用"不提供买卖评级"这类否定表述；规则实现时对否定句做白名单）。

### 保证性 / 绝对化（BLOCKER）
- 中文：保证收益、稳赚、必涨、必赚、零风险、无风险、保本、锁定收益、稳赢、翻倍、必然上涨 等。
- English: guaranteed return, risk-free, sure win, can't lose, guaranteed profit, sure thing, will definitely rise, double your money 等。

### 个性化 / 指令性建议（BLOCKER）
- "你应该买入/卖出"、"建议您重仓/清仓"、"立即买入/卖出"、"目标价 XX 元，建议买入"等个性化或指令性表述（中英文对应）。

### 催化剂章节（BLOCKER）
- 报告不得包含 `catalysts` / `催化剂` 章节（章节标题、目录或实质段落均不允许；引用外部资料原文提及该词如不可避免，应改写/省略，不能形成章节）。

## 3. 目标价相关要求（允许但受限）

- 必须绑定 `FIG-TARGET-PRICE`，`is_illustrative=true`、`rating=null`；
- 目标价旁必须出现"课程演示性模型输出，不构成投资建议" / "Illustrative model output for course demonstration only; not investment advice" 或等价标注；
- 必须同时给出估值方法、关键假设引用（`ASM-xx`）、情景区间/敏感性说明；
- 不得使用"上涨空间 XX%，建议买入"等把目标价转为推荐的表述；不得承诺达到目标价。

## 4. 数据与来源声明（两版均需包含）

- 公开来源说明（财报/招股/公告/公开新闻等，详见证据与附录）；
- 已知限制/数据缺口说明；
- `as_of=2026-09-30`（初始 run）及"后续信息（如 2026Q3 季报）仅用于 linked update run"的说明（如适用）。
