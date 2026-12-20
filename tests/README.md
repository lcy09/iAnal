# tests/ — P1 契约 + P2 后端/工具 + P3 Agents/Web + P4 修复 + P5 静态回放测试（共 377 项）

运行方式（项目根目录）：

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -X utf8 -m unittest discover -s tests -v   # 377 tests OK
python -X utf8 -m pytest -q                        # 377 passed（可选）
```

约定：
- P1 契约测试仅用标准库；P2/P3 流程、API、脚本测试需要 `requirements.txt` 依赖（`fastapi`、`httpx`、`jinja2` 等）。
- **全部自动化测试不使用真实 LLM、不读取真实 `.env`、不写真实 `runs/`/`output/`/`data/recorded/`**：`p2_fixtures.py` 将冻结数据复制到临时目录，使用合成数值与 `FakeClock`；P3 的 LLM 客户端测试用 `httpx.MockTransport`，Agents 测试用确定性 `MockLLMClient`，Web 测试用 FastAPI `TestClient` + 临时目录。
- 测试中若出现 `oc_sk_unit_test_dummy_not_a_real_key` 等字符串，均为临时目录内的一次性假值，不会离开测试目录。
- 真实 LLM 小样冒烟（不写入本目录自动测试）记录在 `docs/verification.md` §2.8。

| 文件 | 数量 | 覆盖 |
|---|---:|---|
| `test_data_contracts.py` | 15 | 配置锁定值（D-08/D-09/D-10）、manifest 哈希/时点/摘录、`.env.example`、`.gitignore`、无 LICENSE、必需文件 |
| `test_prompts_references.py` | 6 | 提示词/参考/文档/H1-H2 签核记录（`✅ 通过（Owner 确认）`）契约 |
| `p2_fixtures.py` | 辅助 | 合成候选（证据 3/4 条、假设、可重算 DCF 情景 + `FIG-TARGET-PRICE` 注册表、中英文草稿）、`make_review/make_finding`、`drive_to_*`、`FakeClock`、临时根目录复制 |
| `test_finance.py` | 65 | 16 类公式、舍入/显示、DCF/敏感性/comps、目标价 `rating=None`/`is_illustrative=True`、`verify_registry` 独立重算与篡改 |
| `test_evidence_pit.py` | 43 | 引文规范化匹配/摘录 sha256、来源白名单、重复合并、时点/估算标注 |
| `test_citations_wording.py` | 40 | `[EV-xxxxxx]`/`{{FIG:...}}`、100% 引用覆盖、目标价绑定与标注邻近、章节结构/披露/禁用词/否定白名单/双语一致性 |
| `test_report.py` | 18 | 中英文 HTML 渲染、转义、引用锚点、figure span、证据索引、STATIC 徽标 |
| `test_finance_cli.py` | 3 | `build_registry_from_spec` + `python -m app.tools.finance` CLI 退出码 0/2/1 |
| `test_state_budget.py` | 23 | 8 状态转换与 revision 守卫、预算边界/暂停不计时、原子写/冻结候选、store/trace |
| `test_gates.py` | 22 | G-IN/EVD/PIT/CIT/NUM/CMP/RPT/UPD 通过/失败/篡改用例 |
| `test_controller_flow.py` | 13 | READY→…→DELIVERED、缺失产物阻塞、门禁失败修复 3 轮耗尽、Reviewer findings 修复 + MINOR known limitations、Owner reject、invalid/missing/duplicate 报告隔离、工具/尝试/active 预算、并发创建/批准/取消 |
| `test_manifest.py` | 10 | 合法 manifest 全过；产物/字段/签核/评级/clean streak/checks/candidate/研究视图/sha 文件/评审篡改检测 |
| `test_updates.py` | 7 | 更新 manifest 校验、失效映射（含 risks 变化/未知事件全失效）、linked update run 新 `as_of=2026-10-29`、request_type 作用域、幂等与并发触发、初始 run 拒绝 Q3 资料 |
| `test_recovery.py` | 9 | 安全边界暂停、暂停时间不计 active、READY/AWAITING 立即暂停、取消终态、备份回退（半写 state）、半写 trace/临时文件忽略、候选篡改/断链/输入变化/状态缺失拒绝恢复 |
| `test_api.py` | 6 | 健康检查/占位页、无 key 409、`.env` 守卫、手动生命周期、延迟产物 409/路径穿越拦截、反馈只记录、同步 fake pipeline 全流程与 update 幂等、并发批准 200/409 |
| `test_llm_client.py` | 49 | P3：Opencode Go 客户端（`LLMClient.from_env`/`complete_json`）：base_url/模型/90s 超时、`x-opencode-session` 与 `User-Agent` 头、`thinking={"type":"disabled"}`、JSON 提取/代码围栏/非 JSON 报错、HTTP 错误分类与提示、`LLMParseError`、usage（含 `opencode` 字段）归一化、API key 脱敏、配置校验与占位 key 拒绝（全部 `MockTransport`，无网络） |
| `test_agents_pipeline.py` | 12 | P3：证据目录（初始 43 条 / 默认 30；更新 56 条 / 默认 40）、Orchestrator 计划/修复校验、Researcher 取证/模型/结构化草稿与图 ID 归一化（含缺失/重复 `FIG:`/`FIG-` 前缀）、显式输入/逐年 FCF/敏感性 9 格/估值下行提示 scaffold、日期/期间/ASM 代码容忍与裸数字拒绝、引用/禁用词校验、Reviewer 校验（含 initial/update 的 `run_type`/`as_of` 时点规则 payload）、mock LLM 初始+更新端到端 `DELIVERED`、重试/耗尽、暂停恢复（`checkpoint` 转 `PAUSED` 后不进入下一步、无 `error_recorded`）、候选冻结 |
| `test_scripts_p3.py` | 6 | P3：`scripts/make_recorded.py` 只读快照生成/幂等/未交付与篡改拒绝/路径穿越防护；`scripts/export_evidence.py` 审计 JSON/G-MAN-01/篡改失败 |
| `test_web_ui_templates.py` | 18 | P3：Jinja2 模板渲染契约、上下文缺失容忍、HTML 转义（XSS）、只读回放页无写控件/轮询、静态 CSS/JS 关键 token（纯 Jinja2 渲染，无 FastAPI/浏览器） |
| `test_web_p3.py` | 5 | P3：Web 页面与静态资源、无 key 提示/409、经 API 的 mock 流水线（initiation + update）、中英文预览与目标价渲染、证据/模型/最新评审只读端点、一次性反馈仅记录、Owner 批准交付、`/recorded` 只读回放页与快照产物、404/422 边界 |
| `test_pages_p5.py` | 7 | P5：`data/recorded` 快照只读完整且与 `output/` 字节一致；`scripts/build_pages.py` 生成静态站点并复制 manifest/evidence/model/review/tables 字节一致，memo 仅将可见 `[EV-000001]` 标签缩短为 `[EV-001]`（锚点/data 属性保持六位，含 legacy 六位标签输入测试）；所有页面相对链接可解析、均标注 `STATIC 回放，非实时`、无 `/api/`/表单/fetch/innerHTML/写控件/绝对根路径；快照详情/列表/关于/404 契约；空快照与不安全输出目录拒绝；Python 标准库静态 HTTP 匿名访问（无后端）；`ci.yml`/`pages.yml` 工作流契约 |

> 说明：`test_web_p3.py`、`test_pages_p5.py` 与 `test_llm_client.py` 等 P3–P5 测试仍全部使用临时目录、`MockLLMClient`、`httpx.MockTransport`、本地临时 HTTP Server 或 `TestClient`，**不发起任何真实网络/LLM 请求、不读取真实 `.env`、不写真实 `runs/`/`output/`/`data/recorded/`**。真实 LLM 小样、P4 真实 Live 交付证据与 P5 Pages 匿名验证在 `docs/verification.md` 单独记录，不与本目录的确定性测试混淆。
>
> 合计：P1 21 + P2 259 + P3 90 + P5 7 = **377**（P4 通过修复既有模块并扩充 `test_agents_pipeline.py` 断言，未新增测试条数）。
