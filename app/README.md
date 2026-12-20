# app/ — iAnal backend (P2 implemented; P3 adds LLM agents + web UI)

P2 已实现（本目录代码均已由 280 项测试覆盖，测试不调用真实 LLM）：

- `main.py` — FastAPI `create_app(root, *, controller, pipeline, launch, require_key)` 工厂与 `app` 实例；统一错误处理（`IAnalError` → `{"error": {"code","message","findings","details"}}`）。
- `api/routes.py` — JSON API：`/api/health`、`/api/runs`（创建/列表/详情）、`pause|resume|cancel|approve|reject|feedback`、`artifacts/{name}`（白名单 + 防穿越）、`/` P2 占位页；`llm_configured()` 只读取本地 `.env` 判断是否配置，不记录/返回 key。
- `core/` — 纯 Python Controller 与门禁（状态机、预算、单写锁存储、内容哈希冻结候选、10 组门禁、manifest、恢复对账、更新幂等、导出）。`controller.py` 是唯一状态/产物写者。
- `tools/` — 确定性工具（无数值手算/无 LLM）：`finance.py`（含 `python -m app.tools.finance` CLI）、`evidence.py`、`pit.py`、`citations.py`、`wording.py`、`report.py`、`docparse.py`。

**P3 待实现**（目录尚未创建）：`app/agents/`（`llm_client.py`、orchestrator/researcher/reviewer、runner/task loop）、`app/templates/`（Jinja2 首页/工作台/about/回放）、`app/static/`（原生 JS/CSS 轮询、中英文切换、引用弹窗、按钮）。P3 pipeline 通过 `create_app(pipeline=...)` 注入，调用 `Controller` 的 `begin_step / write_work_file / freeze_candidate / submit_review / checkpoint` 等接口，不直接改状态文件。

运行（P2 骨架，真实 LLM pipeline 待 P3 注入）：

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# http://127.0.0.1:8000/docs
```
