# 团队与工作流（P1 草稿）

> 版本：v1.0-draft｜日期：2026-12-20
> 对应课程要求：Final Project Requirement §2（带注释的团队与工作流图、角色、权限、交接、决策边界）

## 1. 团队与工作流图

```text
                         ┌──────────────────────────────────────────────┐
                         │ Owner（你）                                    │
                         │ 政策/预算/数据/措辞签核（H1/H2）；最终研究判断；   │
                         │ 页面「批准交付/要求修改/取消」；Pages 与提交决定    │
                         └───────────────────────┬──────────────────────┘
                                                 │ 请求 + 边界 + 签核
┌────────────────────────────────────────────────▼───────────────────────────────────┐
│ Orchestrator（LLM）──► Controller（Python，权威状态/预算/门禁/哈希/manifest/恢复）       │
│  计划 plan.json / 修复 repair.json   │ 授权派发；校验返回；隔离无效报告；冻结候选；导出     │
└──────────────────────────────────────┬─────────────────────────────────────────────┘
                                       │ 单层派发（无嵌套）
             ┌─────────────────────────┴──────────────────────────┐
             ▼                                                    ▼
  Generator：Researcher（LLM，每轮独立上下文）             Critic：Reviewer（LLM，每轮全新上下文）
   ① evidence：从公开摘录抽取证据项                        只读冻结候选 + 证据快照 + 合并 rubric：
   ② model：假设 → tools/finance.py 计算（含目标价）          · 引用是否支持文本、时点
   ③ draft：中英文两版草稿（[EV-...]/{{FIG:...}}）           · 数字、估值与目标价假设
   → Controller 冻结候选并跑 6 组硬门禁                       · 中英文两版一致性
   → 失败/有 findings → repair packet → 下一轮               · 反方风险与遗漏/合规措辞
   → 干净（0 BLOCKER/MAJOR）→ AWAITING_APPROVAL             → 结构化 review.json（findings）
                                       │
                                       ▼
                     Owner 页面批准 → 最终 manifest 校验（G-MAN-01）→ DELIVERED
                     → 导出 output/<run_id>/ → 记录 run evidence（docs/verification.md）
```

## 2. 角色契约（输入 / 输出 / 工具或技能 / 知识源 / 权限）

| 角色 | 输入 | 输出 | 工具 / 技能 | 知识源 | 权限与约束 |
|---|---|---|---|---|---|
| **Owner（你）** | 报告、证据、findings、manifest、恢复报告 | 批准/要求修改/取消；H1–H4 签核；`.env` key | 页面按钮、本地 `.env`、PowerShell 手工 push | 全部产物与文档 | 最终交付签核；不得绕过硬门禁放行未过门禁候选 |
| **Orchestrator** | `brief.md`、配置摘要、历史 findings、预算状态 | `plan.json`（章节重点、取证问题、建模范围、情景数）；`repair.json` | LLM；结构化 JSON schema | `brief.md`、`prompts/orchestrator.md` | 不写正文/数字；不能改政策/预算/状态；仅输出计划/修复指令 |
| **Researcher** | 当前轮派发包（brief 切片、冻结公开摘录、findings/repair、工具清单、权限） | `runs/<run_id>/work/round-XX/`：`evidence.json`、`assumptions.json`、`draft.zh.md`、`draft.en.md`、自检备注 | LLM；`tools/evidence.py`、`finance.py`、`report.py`、`wording.py` | `data/companies/moore_threads/` 冻结摘录、`prompts/researcher.md`、`writing_rubric.md` | 只写 `runs/<run_id>/work/round-XX/`；只读 `data/`；不写 `output/`；数字必须来自工具；不生成评级/催化剂 |
| **Reviewer** | 冻结候选 `cand-<hash8>`（两版草稿、证据索引、模型输出、图表、目标价）+ 证据快照 + 合并 rubric | `review.json`：`verdict`（clean/findings）+ findings（定位、严重度、`language`、观察、证据引用、required_fix、acceptance_check） | LLM；只读调用 `tools/finance.py`、`tools/evidence.py` 独立重算 | `prompts/reviewer.md`、`references/review_rubric.md`、`severity_policy.md`、`prohibited_wording.md` | 只读；每轮全新上下文；不能编辑候选；不能引用未登记来源；过期/错配报告被 quarantine |
| **Controller** | 状态、Agent 返回、报告、输入哈希、配置、release 身份 | 状态推进/拒绝、预算账本、门禁结果、隔离记录、manifest、导出 | `app/core/*`（Python） | `config.json`、状态机与门禁契约（`task.md`） | 状态与 `output/` 的唯一写者；不做主观研究判断；不接受角色自报状态 |
| **确定性工具** | 冻结摘录、候选文件、registry | 证据校验、时点、引用覆盖、数值/目标价计算与不变量、双语渲染、措辞 lint | Python（标准库 + 必要依赖） | `data/`、`config.json` | 不写叙事；结果可复算；wording 中英文禁用词（含评级词）命中即失败 |
| **Gate Suite** | 候选快照、报告、manifest、状态 | 10 组门禁 pass/fail + digest | `app/tools/*` + `app/core/gates.py` | `task.md` 门禁表 | 通过与否不可被文字绕过；失败给可定位修复信息 |

## 3. 分工、依赖与交接

1. **Owner → Orchestrator/Controller**：Owner 确认 brief/config；Controller 校验输入与哈希，记录 `as_of`、预算、配置版本；Orchestrator 产出计划，Controller 校验后进入 `GENERATING`。
2. **Researcher 内部依赖**：`evidence`（先）→ `model`（依赖证据与假设）→ `draft`（依赖证据、figure registry 与模板）；每步结束提交检查点；步骤失败按 attempt 重试（最多 2 次），超预算进入 `EXHAUSTED`。
3. **Researcher → Controller**：返回候选包；Controller 校验身份/版本/产物齐全，冻结只读快照并算 `candidate_hash`，运行硬门禁。
4. **Controller → Reviewer**：硬门禁通过后，派发全新上下文 Reviewer（仅冻结候选 + 证据快照 + rubric）；Reviewer 返回带身份字段的 `review.json`。
5. **Reviewer → Controller →（下一轮或 Owner）**：Controller 校验报告身份（run/round/candidate_hash/input_version）；陈旧/重复/错配进入 quarantine；findings 未清 → repair packet → 下一轮 `GENERATING`；clean（0 未解决 BLOCKER/MAJOR）→ `AWAITING_APPROVAL` → Owner 页面批准 → 最终 manifest 校验 → `DELIVERED`。

## 4. Agent 决策 vs Controller 硬规则 vs Owner 保留

| 事项 | Agent 可决定 | Controller/门禁强制 | Owner 保留 |
|---|---|---|---|
| 研究计划/取证重点 | Orchestrator 在 brief 范围内定计划；Researcher 选择登记来源 | 计划 schema；来源白名单；时点 | 批准 brief 与质量门槛（H1/H2） |
| 假设与数字 | Researcher 提出显式假设 | 所有数字（含目标价）由 Python 计算；独立重算；两版一致 | 最终研究结论与发布签核 |
| 评审 | Reviewer 在 rubric 内判 findings/严重度 | 身份校验、clean 判定、隔离、覆盖检查 | 审阅报告并页面上批准/要求修改/取消 |
| 修复 | Orchestrator 整理修复指令；Researcher 修复 | 预算/轮次限制；修复后重新门禁+全新评审 | 追加政策变更留痕或取消（不绕过硬门禁） |
| 交付 | 不可决定 | manifest 最终校验后才 `DELIVERED` | 最终交付签核（E-08/E-11/H4） |
| 经验/Evo | 不可改门槛/验收标准 | D-09=A 经验注入关闭；仅记录反馈 | 是否保留反馈记录；未来若做 Evo 另行决定 |

## 5. 权限边界摘要

- Agents 只写各自 `runs/<run_id>/work/...` 目录；`data/` 只读；`output/`、`runs/<run_id>/state.json`、`trace.jsonl` 仅 Controller 写入。
- API key 只存在本地 `.env`，不注入到 Agent prompt/输出；日志脱敏。
- 独立性限制：独立上下文不等同于独立错误或文件系统隔离；补偿措施为冻结快照+哈希、只读证据、独立工作目录、结构化 findings（定位+验收条件）与 Owner 抽查。
