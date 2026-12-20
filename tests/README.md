# tests/ — P1 契约测试与 P2+ 测试骨架

P1 阶段提供**不依赖第三方库**的契约测试（标准库 `unittest`；将来安装 pytest 后也可直接运行；2026-12-20 实测 **21 项通过**）：

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -X utf8 -m unittest discover -s tests -v
```

| 文件 | 阶段 | 内容 |
|---|---|---|
| `test_data_contracts.py` | P1 | 配置锁定值（D-08/D-09/D-10）、manifest 哈希与时点、摘录存在性/引文长度、更新事件幂等字段要求、.env.example、.gitignore、无 LICENSE、必需文档/提示词/参考文件 |
| `test_prompts_references.py` | P1 | 角色提示词与 rubric 关键约束（无催化剂/无评级/目标价演示标注/时点/双语一致/10 组门禁等）存在性检查 |

P2 起按 `task.md` §10 增补以下测试（命名仅为计划，尚未实现）：

- `test_tools_finance.py` — 数值不变量、目标价推导/`rating=null`（确定性 fixture）
- `test_gates.py` — 证据/引用/时点/结构/披露/措辞/manifest 门禁
- `test_state_machine.py` — 8 状态转换、守卫、非法转换
- `test_budget.py` — 轮次/超时/工具次数/active 时长 → `EXHAUSTED`
- `test_quarantine_review.py` — 过期/重复/错 candidate_hash 报告隔离
- `test_recovery.py` — 检查点恢复、半写入忽略、重启后恢复、对账失败
- `test_updates.py` — linked update run、`trigger_key` 幂等、失效映射
- `test_api.py` — FastAPI TestClient：创建/状态/批准/暂停/取消/产物白名单
- `test_bilingual.py` — 中英文一致性（与门禁/Reviewer fixture）
- `test_manifest.py` — manifest 哈希/绑定/签核校验

> 所有 P2+ 测试使用确定性 fixture（虚构数值，仅单测），与真实 Live 证据分开报告。
