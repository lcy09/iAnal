# Severity Policy（v1.0，D-08=A 锁定）

> 本文件定义门禁/Reviewer findings 的严重度与 clean 判定；由 `config.json.policy` 引用。

## 1. 严重度

### BLOCKER（硬错，必须修复并重新评审）
- 编造/无法匹配/未登记的引用、来源或证据；引文与源文不符；
- 数字不一致（报告 vs figure registry、或中英文两版不一致）、未登记数字/手写数字、单位/币种/期间错误；
- 时点违规：使用 `available_at > as_of` 的资料（如初始 run 使用 2026Q3 季报）；修改原始来源；把 as_of 后信息用于初始 run；
- 必需章节缺失；出现 `catalysts`/催化剂章节；
- 出现买卖评级词（中英文，如"买入/卖出/增持/减持/buy rating/sell rating/overweight/outperform"等）；
- 越界个性化买卖建议；保证收益/绝对化承诺；
- 目标价缺演示标注、未绑定 `FIG-TARGET-PRICE`、或 `rating` 非空；
- 报告/产物/身份/manifest 完整性被破坏（哈希不符、manifest 缺必填绑定、缺 Owner 签核却标记完成等）。

### MAJOR（实质缺口，必须修复并重新评审）
- 实质推理缺口：结论无法由所引证据支撑、因果关系/口径混淆、选择性引用；
- 关键假设无依据、未显式标注为估算/假设，或缺少关键假设说明；
- 估值/目标价推导未被解释、情景/敏感性分析缺失或不合理（在给定假设下逻辑不成立）；
- 重大下行风险或关键反方证据遗漏；
- 中英文两版关键结论/数值/免责声明不一致（非纯表达差异）；
- 必要披露缺失（来源、as_of、已知限制、无关联/未受委托/非投资建议声明等）。

### MINOR（不阻塞，可记入 manifest `known_limitations` 后交付）
- 表达/格式/拼写/排版问题；不影响结论的措辞不统一；
- 不影响数字的图表脚注、引用格式或模板不一致。

### NOTE（建议）
- 可选改进建议，不影响 verdict。

## 2. Clean 判定（D-08=A）

- **干净评审**：本轮 Reviewer 报告有效（身份字段匹配当前 run/round/candidate_hash/input_version）+ `verdict=clean` + **0 个未解决 BLOCKER/MAJOR** + 对应硬门禁已通过；MINOR/NOTE 可记录。
- 参考策略已锁定为 **`required_clean_reviews = 1`**（不再改为 2）；1 次干净评审即可进入 `AWAITING_APPROVAL`。
- 任何候选变更会产生新的 `candidate_hash`；最终交付必须基于同一冻结候选的 clean 评审 + Owner 签核 + `G-MAN-01` 通过。
- 无法达到 clean 且预算耗尽 → `EXHAUSTED`（**不是完成**）。

## 3. 修复与验收

- 每条 findings 的 `required_fix` 与 `acceptance_check` 写入 repair packet；下一轮 Researcher 做最小必要修复；Controller 重新运行硬门禁，并由全新上下文的 Reviewer 验证是否解决。
- 不得通过删除证据、放宽披露、改低门槛、改用未登记来源或把 BLOCKER 改标 MINOR 等方式“解决”finding（政策/阈值修改只能由 Owner 显式进行并留痕）。
