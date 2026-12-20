# tests/ — P1 契约 + P2 后端/工具测试（共 280 项）

运行方式（项目根目录）：

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -X utf8 -m unittest discover -s tests -v   # 280 tests OK
python -X utf8 -m pytest -q                        # 280 passed（可选）
```

约定：
- P1 契约测试仅用标准库；P2 流程/API 测试需要 `requirements.txt` 依赖（`fastapi`、`httpx` 等）。
- **全部测试不使用真实 LLM、不读取真实 `.env`、不写真实 `runs/`/`output/`**：`p2_fixtures.py` 将冻结数据复制到临时目录，使用合成数值与 `FakeClock`。
- 测试中若出现 `oc_sk_unit_test_dummy_not_a_real_key` 等字符串，均为临时目录内的一次性假值，不会离开测试目录。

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

> P4 真实 Live 证据、暂停/恢复演练与更新幂等截图在 `docs/verification.md` 单独记录，不与本目录的确定性 fixture 测试混淆。
