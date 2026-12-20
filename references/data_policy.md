# Data Policy（v1.0，公开来源与研究证据规则）

> 适用于本仓库 `data/`、`docs/` 与生成产物；D-03/D-10 已确认。

## 1. 允许与禁止的来源

- **允许**：公开披露/公开可收集资料 —— 上市公司定期报告（年报/季报/半年报）、招股说明书/上市公告、临时公告、交易所/公司公开信息、公开新闻与行业资料。
- **禁止**：付费受限资料、私有/客户数据、未公开内幕信息、来源不明或无法核验的内容、任何上传文件（原型不接受文件上传）。
- 初始 run（`as_of=2026-09-30`）只可使用 `available_at <= 2026-09-30` 的资料；2026Q3 季报等 cutoff 后信息仅在 `data/updates/moore_2026q3/` 作为 linked update run 事件使用（新 run 取实际披露日为 `as_of`）。

## 2. 公开仓库的摘录边界（版权与合规）

- `data/companies/moore_threads/sources/` 与 `data/updates/.../sources/` 只保存**必要短摘录/表格**（每段引文 ≤ `config.data_policy.max_quote_chars`=160 字符）+ 来源 URL/发布日/获取日/许可备注；**不整段转载原文**。
- 完整第三方 PDF/原始文件放本地 `data/raw/`（被 `.gitignore` 忽略，**不入库、不提交**）；`data/raw/` 由 Owner 本地保管。
- 每条来源在 manifest 中登记：`source_id`、`title`、`doc_type`、`entity`、`fiscal_period`、`published_at`、`available_at`、`retrieved_at`、`origin="public"`、`source_url`、`publisher`、`license_note`、`locator_scheme`、`excerpt_file`、`sha256`、`size_bytes`、`language`。
- 来源摘录文件的首部写明：source_id、标题、发布方、发布日期、URL、获取日期、类型、许可备注（版权归原权利人，教育/研究引用）；正文只放必要短引文/数据点。

## 3. 证据与 Quote 规则

- 每条证据必须绑定 `source_id`、`locator`、`quote`（来自冻结摘录的原文短子串，规范化空白/全半角后可匹配）、`source_url`、`published_at`/`available_at`、`origin="public"`、`is_estimate`。
- 推导/估算内容不得写成证据原文：估算放 `assumptions`（`is_estimate=true`，附依据），派生数字由 `tools/finance.py` 产出并写入 figure registry（含公式/输入/舍入/假设引用）。
- 来源日期可信度：优先采用公开披露日期/权威媒体报道日期；无法确认精确日期的来源宁可不收（在缺口说明中列出），不得编造 URL、日期或引文。
- 时间戳语义：`published_at` = 公开披露/发布日；`available_at` = 合理可得日（同日发布用当日；晚间披露可顺延次日，保守即可得）；`retrieved_at` = 收集摘录日期（如 2026-12-20）。禁止 `available_at > run.as_of` 的证据进入初始 run 报告。

## 4. 更新事件数据

- `data/updates/moore_2026q3/manifest.json` 单独登记 2026Q3 季报摘录（P1 冻结：4 条来源 = 官方三季报 + 3 篇公开报道；`published_at=2026-10-28`、`available_at=2026-10-29`，均晚于 2026-09-30）：附加 `event_type="quarterly_report"`、`event_natural_key="moore_threads_2026q3_report"`、`trigger_key`。
- `payload` 定义为：按 `source_id` 排序的更新来源 `[{"source_id","sha256"}...]` 的紧凑 JSON 数组（`ensure_ascii=False`、`separators=(",",":")`、UTF-8 编码）；`payload_sha256 = sha256(payload)`；`trigger_key = sha256(project_id + "|" + event_type + "|" + event_natural_key + "|" + available_at + "|" + payload_sha256)`（与 `scripts/build_manifests.py` 一致；P1 当前值见 manifest）。
- 本地完整 PDF（官方年报/Q1/H1/Q3，4 份）存 `data/raw/` 并被 `.gitignore` 忽略；`data/raw/_text/` 为核对用提取文本，同样不入库。
- linked update run 的 `as_of = event.available_at`；`data/manifest.json`（初始）不变，不得把 2026Q3 摘录混入初始 manifest。`trigger_key` 已存在时幂等返回既有 run，不新建、不重复消耗预算。

## 5. 引用与披露

- 两版报告必须包含免责声明（见 `prohibited_wording.md`）、来源说明、`as_of` 与已知限制；证据索引/附录可由模板根据 `output/evidence/index.json` 自动生成。
- 不提供投资建议/买卖评级；目标价仅作演示性模型输出（`FIG-TARGET-PRICE`、`rating=null`）；不得把公开信息写成确定事实或保证。

## 6. 违规处理

- 发现未登记来源、编造引文/日期、引用 cutoff 后资料进入初始 run、整份 PDF 入库等情况：对应门禁（`G-EVD-01`/`G-PIT-01`/`G-CMP-01`）直接失败并给出定位；若已提交，应在 `docs/verification.md` 记录并按需要撤回/重做。
