# 验证与证据索引（Verification）

> 本文件持续追加 P0–P5 的验证证据；明确区分 `LIVE`（真实调用）、`RECORDED-REFERENCE`（真实 run 快照）、`fixture/契约测试` 与 `pending`。
> 最近更新：2026-12-20（P0/P1 完成，P2–P5 待 H1/H2 签核后执行）。

## 1. 环境与输入确认（2026-12-20）

| 项目 | 值 | 来源 / 状态 |
|---|---|---|
| 本地项目目录 | `G:\G CodeWorkspace\iAnal\Evident Research` | Owner 确认 (E-02) |
| Python | 3.13.1 | `python --version` |
| 浏览器 | Microsoft Edge | Owner 确认 |
| Git | git 2.54.0.windows.1；分支 `main` | 环境检查 |
| Git 身份 | `lcy09` / `61619408+lcy09@users.noreply.github.com` | `git config --global` |
| remote（已配置） | `origin` → `git@github.com:lcy09/iAnal.git`（fetch/push，SSH） | `git remote -v`（P0 已配置） |
| SSH 状态 | RSA 4096 公钥 GitHub 已接受；`known_hosts` 已配；私钥带 passphrase；`ssh-agent` 停用 | `.ssh` 检查；尚未实际 push |
| LLM | Opencode Go 订阅；`deepseek-v4.1-flash`；`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`；key 已有，**`.env` 尚未创建**；Region Global 已设 | Owner 确认 (D-06/E-07)；真实冒烟待 Owner |
| GitHub Pages | 已确认启用（E-13，待首次真实 Live run 后发布） | Owner 确认 (D-07)；尚未发布 |
| 本地完整 PDF | `data/raw/`：2025 年报（230 页）、2026Q1（11 页）、2026H1（178 页）、2026Q3（12 页） | 已下载并提取文本核对；`data/raw/` 被 `.gitignore` 忽略，不入库 |

## 2. P1 数据与契约验证

### 2.1 冻结数据

- 初始研究（`data/companies/moore_threads/`）：`brief.md`、`config.json`、`manifest.json`；**17 条来源摘录**（`sources/SRC-*.md`），来源包括 2025 年年度报告（官方全文）、2026Q1 季报（官方全文）、2026H1 半年报（官方全文）、上市公告书、招股说明书、新华网/新浪财经/证券时报网/华尔街见闻等公开报道及 2026-09-30 当日行情稿。
- 更新事件（`data/updates/moore_2026q3/`）：`manifest.json` + **4 条来源摘录**（2026Q3 季报官方全文 + 3 篇公开报道）；`published_at=2026-10-28`、`available_at=2026-10-29`，`as_of` 规则 `event.available_at`。
- 初始 manifest 中所有来源 `available_at <= 2026-09-30`；更新 manifest 中所有来源 `available_at > 2026-09-30`；两套来源互不混用。
- 摘录只保存短引文/表格与来源信息：`>` 引文行共 114 行，最长 128 字符（上限 160）；完整第三方 PDF 只存本地 `data/raw/`（gitignored）。
- 摘录文件 `sha256`/`size_bytes` 由 `scripts/build_manifests.py` 从文件字节计算并写入 manifest；重新运行后 manifest 稳定。

### 2.2 关键哈希与幂等输入（P1 冻结）

| 对象 | 值 |
|---|---|
| `data/companies/moore_threads/brief.md` sha256 | `664a2dd9532e6f2bea4e1b9ee116daaf81e37a7376fa4dd0daa24db8d41954be` |
| `data/companies/moore_threads/config.json` sha256 | `34ed9ddc44d3e1b64c177496adde6ec81f99fd35a01ab03a66dda16d4f44a041` |
| `data/companies/moore_threads/manifest.json` sha256 | `734c2a448a803cbd87fb334cbd30805e5257f9e3ac4979f3ef92b2f9543eb5ba` |
| `data/updates/moore_2026q3/manifest.json` sha256 | `f3ae96b00cfb4e24f4541410e05bfb00a12d78121b66bc122beebf2829ce9327` |
| 更新事件 `payload_sha256` | `c6e2763167290862ac4e4725e1c58a8d380659c0750a37d3e6bb3680ed418653` |
| 更新事件 `trigger_key` | `2328f3927ef2c5b856b66d728389d1beddbfa3e1740779bc889961c3c6ef73c4` |

**算法**（与 `task.md` §7、`references/data_policy.md`、`scripts/build_manifests.py` 一致）：
`payload` = 按 `source_id` 排序的更新来源 `[{"source_id","sha256"}...]` 紧凑 JSON 数组（UTF-8，`ensure_ascii=False`, `separators=(",", ":")`）；
`payload_sha256 = sha256(payload)`；
`trigger_key = sha256(project_id + "|" + event_type + "|" + event_natural_key + "|" + available_at + "|" + payload_sha256)`；
当前输入：`evident-research|quarterly_report|moore_threads_2026q3_report|2026-10-29|<payload_sha256>`。

### 2.3 关键财务数据（已按官方 PDF 页码核对）

| 期间 | 营业收入 | 归母净利润 | 扣非归母净利润 | 经营现金流净额 | 其他 |
|---|---:|---:|---:|---:|---|
| FY2025 | 1,505,525,060.52（+243.37%） | -1,000,786,499.60 | -1,088,029,876.39 | -2,956,389,729.92 | 毛利率 65.57%；研发费用 1,305,026,191.16（占 86.68%）；总资产 15,338,632,663.40；归母净资产 11,459,014,260.38 |
| 2026Q1 | 737,595,528.38（+155.35%） | 29,359,218.61 | -54,282,163.01 | -1,486,677,155.05 | 研发投入 369,024,194.64（占 50.03%）；非经常性损益合计 83,641,381.62（政府补助 70,063,809.57） |
| 2026H1 | 1,736,309,066.25（+147.42%） | -11,563,095.44 | -150,821,800.29 | -2,168,986,796.01 | 毛利率 56.95%；研发投入 769,148,100（占 44.30%）；总资产 16,923,889,302.98；存货 354,970.30 万元（占总资产 20.97%） |
| 2026Q3（仅更新事件） | 单季 1,552,307,664.26（+1773.92%）；1-9 月 3,288,616,730.51（+319.15%） | 单季 49,260,412.76；1-9 月 37,697,317.32 | 单季 20,072,415.99；1-9 月 -130,749,384.30 | 1-9 月 -3,309,197,894.09 | 1-9 月毛利率 53.71%；研发投入 1,340,258,673.60（占 40.75%）；总资产 17,743,486,683.92；归母权益 11,986,216,854.20 |

> 上述为 P1 摘录/摘录数据点摘要；具体引文、页码与计算口径见各 `SRC-*.md`。任何由原始数字派生的比率/增速在 P2+ 必须由 `tools/finance.py` 重算并登记 figure ID，报告正文不得手写数字。

### 2.4 契约测试（P1，标准库 unittest）

命令与结果（2026-12-20）：

```text
python -X utf8 scripts/build_manifests.py
  -> initial manifest: 17 sources; update manifest: 4 sources
python -X utf8 -m unittest discover -s tests -v
  -> Ran 21 tests ... OK
```

覆盖内容：
- `tests/test_data_contracts.py`：项目骨架文件存在；无 LICENSE；`.gitignore` 保护 `.env`/`runs/`/`data/raw/`/`.venv/` 等；`.env.example` 使用 Opencode Go 路线且无真实 key；config 锁定值（D-08/D-09/D-10、`required_clean_reviews=1`、预算 ≤3 轮/2 次尝试/90s/≤25 工具/900s、10 组门禁、`rating=null` 目标价）；免责声明文本；brief/config 一致；初始/更新 manifest 字段完整、来源 URL、摘录存在、字节数与 sha256 一致、引文行 ≤160 字符、时点约束（初始 ≤2026-09-30；更新 >2026-09-30）；`data/raw/` 之外无 PDF；关键 token 覆盖（FY2025/Q1/H1/Q3）。
- `tests/test_prompts_references.py`：提示词包含 `catalysts` 禁止、评级禁止、`FIG-TARGET-PRICE`、`2026-09-30`；rubric/severity 定义（BLOCKER/MAJOR/MINOR/NOTE、`required_clean_reviews = 1`、`EXHAUSTED`）；禁用词与 D-10 中英文免责声明；data policy / task 契约；文档存在；owner-log 中 H1/H2 仍为待签核（因 Owner 尚未签核）。

> 说明：本次测试全部为确定性契约/fixture 测试（使用仓库内冻结摘录与配置），**不包含任何真实 LLM 调用**；`pytest` 尚未安装，测试用标准库 `unittest` 运行，安装 `pytest` 后可直接 `pytest`。真实 LLM 冒烟（`scripts/smoke_llm.py`）待 Owner 创建 `.env` 后执行，结果另记（§3）。

### 2.5 Git 状态与基线（本地，未 push）

- remote：`origin git@github.com:lcy09/iAnal.git`（fetch/push）。
- 本地基线提交：**`02258a7`**（全 hash `02258a745ed2cd38961a6e38c101bd617ac228e1`，2026-12-20 12:45:11 +0800，55 files / 3620 insertions）；其后仅追加记录 P1 验证结果的文档回填提交（hash 见 `git log --oneline`）。**AI 未执行任何 push**，`main` 尚无上游；首次 `git push -u origin main` 由 Owner 手工执行。
- 待 Owner 执行：首次 `git push -u origin main`（输入 `id_rsa` passphrase）。

## 3. 验证记录（按时间追加）

| 日期 | 类型 | 验证内容 | 结果 | 证据/备注 |
|---|---|---|---|---|
| 2026-12-20 | 契约/数据 | 下载 4 份官方 PDF 至本地 `data/raw/` 并提取文本；核对 FY2025/Q1/H1/Q3 关键数字与引文 | 通过（官方 PDF 页码与摘录一致） | `data/raw/*.pdf`（gitignored）；摘录 `SRC-*.md` |
| 2026-12-20 | 契约/数据 | `python -X utf8 scripts/build_manifests.py` | 通过：初始 17 条、更新 4 条；`trigger_key` 生成 | 见 §2.2 |
| 2026-12-20 | 契约/测试 | `python -X utf8 -m unittest discover -s tests -v` | **21 项通过（OK）** | 见 §2.4；测试仅用标准库 |
| 2026-12-20 | 静态检查 | 摘录引文行长度检查、manifest 哈希/字节数、PDF 位置检查 | 通过：114 行引文，最长 128 字符；`data/raw/` 外无 PDF | 由 unittest 与脚本复核 |
| 2026-12-20 | Git | 配置 remote、本地基线提交（不 push） | 通过：本地提交 `02258a7`（55 文件 / 3620 行）；未 push | `git log`；`docs/owner-log.md` §4 |
| — | Live 冒烟（E-07） | `python scripts/smoke_llm.py` | ⏳ 待 Owner 填 `.env` 后执行 | 只记录脱敏结果，不记录 key |
| — | Live 交付（P4） | 真实 Live run 至 `DELIVERED` + 截图 + 签核 | ⏳ 待 P2–P5 实现 | `output/<run_id>/` |
| — | 恢复演练 | 暂停/重启/恢复（E-09） | ⏳ 待 P4 | `docs/verification.md` 追加 |
| — | 更新幂等 | 2026Q3 季报 linked update run + 重复触发（E-10） | ⏳ 待 P4 | 仅 1 个 linked run |
| — | 静态回放 | GitHub Pages 发布 + 匿名验证（E-13） | ⏳ 待 P5 | `STATIC 回放，非实时` |

### 3.1 本地提交记录

| 顺序 | 提交（短 hash） | 说明 | 状态 |
|---|---|---|---|
| 1 | `02258a7` | P1 基线：骨架、17+4 来源摘录、manifest、契约、提示词、测试、文档（55 files, +3620） | 本地已提交；未 push |
| 2 | 回填提交（`git log -1 --oneline`） | 追加记录 P1 验证结果与基线提交 hash（本文件/owner-log/README） | 本地已提交；未 push |

> 全量 hash 与时间可用 `git log --format="%H %ad %s" --date=iso` 查得；第一次提交的全 hash 为 `02258a745ed2cd38961a6e38c101bd617ac228e1`。

## 4. P2–P5 待补证据（清单）

- [ ] 单元测试：数值不变量、证据/引用/时点、结构/披露/措辞、中英文一致性、状态机、预算/超时、评审隔离、并发、恢复、更新幂等、manifest 校验（`pytest`/unittest）
- [ ] 菜单/接口测试（FastAPI TestClient）
- [ ] 1 次真实 LIVE run：`output/<run_id>/`（中英文报告、证据、模型/目标价、评审、manifest）+ 截图
- [ ] 暂停/恢复（含重启后端）演练记录（E-09）
- [ ] 2026Q3 季报 linked update run + 重复触发幂等记录（E-10）
- [ ] `RECORDED-REFERENCE` 快照（来自真实完成 run，标注 `run_id`）
- [ ] GitHub Pages 静态回放部署（`STATIC 回放，非实时`）与匿名验证截图（E-13）
- [ ] `docs/owner-log.md` 中 H1–H4 签核记录（Owner 本人）
- [ ] 课程要求：README 姓名/学号、演示、最终 ZIP（E-14）
