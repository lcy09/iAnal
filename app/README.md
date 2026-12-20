# app/ — iAnal backend（P3：LLM Agents + 中英文 Web 界面）

P3 在 P2 后端内核/工具/门禁/API 之上新增 3 个 LLM Agent、真实 LLM 客户端、Jinja2 页面与原生 JS 前端；P5 新增静态回放模板（`templates/static_pages/`）与 `static/static_pages.css`、`static/replay.js`。全部测试（377 项）不调用真实 LLM、不读取真实 `.env`、不写真实 `runs/`/`output/`/`data/recorded/`。

- `main.py` — FastAPI `create_app(root, *, controller, pipeline, launch, require_key)` 工厂与 `app` 实例；模块级 `app = create_app(pipeline=run_pipeline)` 接入真实流水线（key 仅从本地 `.env` 读取）；统一错误处理（`IAnalError` → `{"error": {"code","message","findings","details"}}`）；挂载 `/static`。
- `api/routes.py` — 页面 + JSON API：
  - 页面：`/`（首页：预设任务、无 key 提示、历史 runs）、`/runs/{run_id}`（工作台：步骤/预算/按钮/报告预览/证据/模型/评审/清单/反馈/引用弹窗）、`/about`、`/recorded`、`/recorded/{run_id}`（RECORDED-REFERENCE 只读回放，无写操作）。
  - 只读预览/视图：`GET /api/runs/{run_id}/preview/{zh|en}`（冻结候选或已交付 HTML）、`/evidence`、`/model`、`/reviews/latest`。
  - 原有 API：`/api/health`、`/api/runs`（创建/列表/详情）、`pause|resume|cancel|approve|reject|feedback`、`artifacts/{name}`（白名单 + 防穿越）。
  - 回放只读端点：`/recorded/{run_id}/memo/{zh|en}`、`/manifest`、`/evidence`、`/model`（只读 `data/recorded/<run_id>/`）。
  - `llm_configured()` 只读取本地 `.env` 判断是否配置，不记录/返回 key；未配置时 `POST /api/runs` 返回 409 `llm_not_configured`。
- `agents/` — P3：
  - `llm_client.py`：`LLMConfig` / `load_llm_config` / `LLMClient.from_env(root, session_id=...)` / `complete_json`。Opencode Go（`https://opencode.ai/inference/go/openai/v1`、`deepseek-v4.1-flash`），90s 超时，`User-Agent: iAnal-demo/0.1`，必填 `x-opencode-session: <run_id>`；请求 `thinking={"type":"disabled"}` 让 DeepSeek V4.1 Flash 直接输出 JSON（否则隐藏推理耗尽 `max_tokens`，`content` 为空）；错误/日志全部脱敏（`sanitize_text`），usage（含 `opencode` 字段）写入 trace。异常：`LLMError`/`LLMConfigError`/`LLMTimeoutError`/`LLMHTTPError`/`LLMParseError`。
  - `orchestrator.py`：计划 `plan.json` / 修复指令 `repair.json` 的请求构造与校验。
  - `researcher.py`：三子步骤 `evidence → model → draft`。证据从冻结核对目录选择；模型步骤由 LLM 给出显式假设 + bear/base/bull 情景输入 + 权重，Python `finance.build_registry_from_spec` + `verify_registry` 计算全部数字（含情景 WACC/永续增长率/各年 FCF 路径输入、敏感性两轴与 9 格网格、`FIG-MKTCAP-PER-SHARE-*`、6 张模型表）；草稿支持完整 Markdown 或逐节句子数组（确定性拼装标题/as_of/目标价标注/情景/权重/显式输入/逐年 FCF/加权推导/敏感性轴与 9 格/风险下行提示/来源/已知限制/免责声明），仅保留带 `[EV-xxxxxx]` 且不含裸数字字面量的句子，并对占位符做 `{{FIG:X}}` → `{{FIG:FIG-X}}`（含缺失/重复前缀）归一化，通过 `wording`/`citations`/`gates.find_raw_numbers` 校验。
  - `reviewer.py`：每轮全新上下文的独立评审请求与校验（绑定 `candidate_hash`/`run_id`/`round`）。
  - `catalog.py`：冻结公开证据目录（初始 43 条 / 默认 30；更新 56 条 / 默认 40）及公开披露 figure 定义。
  - `mock_llm.py`：确定性 `MockLLMClient`（离线干跑/测试用）；`common.py`：提示词/JSON 辅助；`pipeline.py`：`ResearchPipeline` 通过 Controller 的 `begin_step / write_work_file / freeze_candidate / submit_review / checkpoint` 推进状态机，每步最多 2 次尝试（Controller 预算），失败记录 `error_recorded`，耗尽进入 `EXHAUSTED`；支持安全边界暂停/恢复与按 `TASK_MAX_TOKENS` 控制各步 `max_tokens`。
- `core/` — P2 内核 + P3 只读视图/recorded：`controller.py` 新增 `preview_html`、`get_evidence_view`、`get_model_view`、`get_latest_review`；`recorded.py` 管理 `data/recorded/` 只读快照（`RECORDED_LABEL="RECORDED-REFERENCE（只读回放，非实时）"`、路径穿越防护、生成时校验已交付 manifest）。
- `tools/` — P2 确定性工具不变：`finance.py`（含 CLI）、`evidence.py`、`pit.py`、`citations.py`、`wording.py`、`report.py`、`docparse.py`。
- `templates/` — P3 Jinja2：`base.html`、`index.html`、`run.html`、`about.html`、`recorded.html`、`recorded_detail.html`；P5 静态回放模板 `static_pages/`（`base/index/recorded_index/snapshot/about/404`，由 `scripts/build_pages.py` 预渲染为纯静态 `_site/`）。`static/`：`style.css`、`app.js`（原生 JS：1.5s 轮询、按钮、中英文切换、引用弹窗、标签页；动态内容全部 DOM/`textContent` 构建，无 `innerHTML`，不引入外部 CDN）；P5 新增 `static_pages.css`、`replay.js`（最小语言切换，仅切换本地静态 memo iframe，无 fetch/XHR）。

运行（本地，key 仅在 `.env`）：

```powershell
cd "G:\G CodeWorkspace\iAnal\Evident Research"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Edge 打开 http://127.0.0.1:8000
```

离线/测试可通过 `create_app(root, controller=..., pipeline=run_mock_pipeline, launch=..., require_key=False)` 注入 mock 流水线；P3 pipeline 不直接改状态文件。
