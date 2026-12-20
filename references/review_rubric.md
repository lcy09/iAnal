# Review Rubric（v1.0，合并评审清单）

Reviewer 每轮在**全新上下文**中只读冻结候选（`draft.zh.md`、`draft.en.md`、evidence、model outputs/figure registry、target_price、assumptions）和证据快照，并输出结构化 `review.json`（schema 见 `prompts/reviewer.md` / `task.md` §4.3）。

## 1. 引用、时点与语义支持（category: `citation` / `pit`）

- [ ] 每个 `[EV-xxxxxx]` 都能在候选证据索引中找到，且 `quote` 可在冻结摘录中规范化匹配；`source_id` 在 manifest 中登记。
- [ ] `locator`、`published_at`、`available_at` 与来源元数据一致；无编造、无未登记来源、无过期/未匹配定位。
- [ ] **时序**：全部被引证据 `available_at <= run.as_of`（初始 run 为 `2026-09-30`）；初始 run 不得出现 2026Q3 季报或其它 cutoff 后信息。
- [ ] **语义支持**：引文确实支持所在句子的结论；未断章取义、未把上一期/其它口径数字张冠李戴、未把预测/估算写成已发生事实；预测/假设有 `ASM-xx` 或 `is_estimate=true`。
- [ ] 建议对每份报告至少抽查 15 个关键事实/数字句的“证据→断言”支持关系（抽样记录写入 `review.json.summary` 或 findings 观察）。

## 2. 数字、模型与目标价（category: `numeric` / `valuation` / `assumption` / `target_price`）

- [ ] 两版正文所有数字都为 `{{FIG:...}}` 占位/来自 figure registry，无手写数字；每个 figure 有 `figure_id`、指标、值、单位、期间、公式/输入、舍入规则。
- [ ] 中英文两版每个数字与 registry 一致、两版之间一致；单位/币种/期间/百分比小数位无误。
- [ ] 独立重算抽查：比率、DCF（PV、终值、WACC>g、现金流口径）、comps、敏感性表；会计勾稽、无 NaN/空值。
- [ ] 目标价：`FIG-TARGET-PRICE` 存在且 `is_illustrative=true`、`rating=null`、方法/假设引用（`assumption_ids`）齐全、已解释推导；正文目标价旁有演示/不构成投资建议标注。
- [ ] 关键假设合理性：增长、毛利率、费用率、资本开支/营运资本、WACC、永续增长、股本/稀释、情景（bear/base/bull）是否被说明并与证据/假设依据一致；是否遗漏明显影响估值的因素。
- [ ] 不得出现任何评级词或“目标价意味着买入/卖出/上涨空间即建议”的推荐性推断。

## 3. 结构、披露与措辞（category: `completeness` / `wording` / `bilingual`）

- [ ] 两版必需章节齐全且顺序/内容对应：`summary`、`business`、`industry`、`financials`、`valuation`、`risks`、`appendix`；**无 `catalysts`/催化剂章节**。
- [ ] 无买卖评级/推荐词（中英文清单见 `references/prohibited_wording.md`）；无保证性/绝对化措辞；无个性化买卖指令。
- [ ] 两版均含：D-10 中英文免责声明、无关联/未受委托、非投资建议、来源说明、`as_of=2026-09-30`、已知限制/缺口、合成…（不适用：公开来源说明）。
- [ ] 中英文一致性：章节、数字、日期、目标价、关键结论方向、风险清单、免责声明一一对应；无漏译/误译导致含义变化。
- [ ] `risks` 认真呈现反方观点与下行风险（非模板式一句带过）；`summary` 不夸大、不承诺。

## 4. 反方视角与遗漏（category: `risk`）

- [ ] 至少覆盖：持续亏损/盈利路径与现金流、研发投入强度、客户/供应链/先进制程依赖、市场/竞争与估值波动、股份支付/政府补助/非经常性损益、关键假设不成立的下行情形。
- [ ] 对正面论点也检查是否有反方证据被忽略；对无法验证的乐观表述标记 findings。

## 5. Verdict 与 findings 要求

- 每条 finding 必须含：`finding_id`、`severity`（BLOCKER/MAJOR/MINOR/NOTE，定义见 `severity_policy.md`）、`category`、`language`（zh/en/both）、`location`（artifact + 锚点/章节）、`observation`（可核对）、`evidence_refs`（可用时）、`required_fix`、`acceptance_check`。
- `verdict=clean` 仅当 **0 个未解决 BLOCKER/MAJOR**；否则 `findings`。`MINOR/NOTE` 可存在于 clean 验证中（MINOR 将记入 manifest `known_limitations`）。
- 必须输出 `checked_scope` 表明已检查的类别；`candidate_hash` 等身份字段原样取自派发包，不一致会被 Controller 隔离（quarantined）。
- 不修改候选、不代替 Owner 批准、不编造证据。
