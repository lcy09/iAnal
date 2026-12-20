# 验证与证据索引（Verification）

> 本文件持续追加 P0–P5 的验证证据；明确区分 `LIVE`（真实调用）、`RECORDED-REFERENCE`（真实 run 快照）、`fixture/契约测试` 与 `pending`。
> 最近更新：2026-12-20（P0/P1 完成；H1/H2 通过；E-07 冒烟 OK；Git 已迁移为 SHA-256，本地已提交、待 Owner 首次 push；P2–P5 待启动）。

## 1. 环境与输入确认（2026-12-20）

| 项目 | 值 | 来源 / 状态 |
|---|---|---|
| 本地项目目录 | `G:\G CodeWorkspace\iAnal\Evident Research` | Owner 确认 (E-02) |
| Python | 3.13.1 | `python --version` |
| 浏览器 | Microsoft Edge | Owner 确认 |
| Git | git 2.54.0.windows.1；分支 `main`；本地与远端均为 **SHA-256** 对象格式（`git rev-parse --show-object-format` → `sha256`） | 环境检查；迁移见 §2.5 |
| Git 身份 | `lcy09` / `61619408+lcy09@users.noreply.github.com` | `git config --global` |
| remote | `origin` → `git@github.com:lcy09/iAnal.git`（fetch/push，SSH）；远端 `main` 当前为 GitHub `Initial commit` `93f26e4e…`（64 位 SHA-256） | `git remote -v` / `git ls-remote`（只读） |
| 本地基线提交 | `b4c3c9d`（SHA-256，64 位）；其后为签核/迁移记录提交；`main` 已跟踪 `origin/main`，**尚未 push** | `git log`（待 Owner 首次手工 push） |
| SSH 状态 | RSA 4096 公钥 GitHub 已接受；`known_hosts` 已配；私钥带 passphrase；`ssh-agent` 停用 | `.ssh` 检查；尚未实际 push |
| LLM | Opencode Go 订阅；`deepseek-v4.1-flash`；`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`；key 由 Owner 写入本地 `.env`（gitignored，不入库）；Region Global 已设 | D-06/E-07；**冒烟通过（OK）** |
| Owner 签核 | **H1 通过、H2 通过（2026-12-20）**；E-07 冒烟 OK；H3/H4 待后续 | `docs/owner-log.md` §3 |
| GitHub Pages | 已确认启用（E-13，待首次真实 Live run 后发布） | Owner 确认 (D-07)；尚未发布 |
| 本地完整 PDF | `data/raw/`：2025 年报（230 页）、2026Q1（11 页）、2026H1（178 页）、2026Q3（12 页） | 已下载并提取文本核对；`data/raw/` 被 `.gitignore` 忽略，不入库 |

## 2. P1 数据与契约验证

### 2.1 冻结数据

- 初始研究（`data/companies/moore_threads/`）：`brief.md`、`config.json`、`manifest.json`；**17 条来源摘录**（`sources/SRC-*.md`），来源包括 2025 年年度报告（官方全文）、2026Q1 季报（官方全文）、2026H1 半年报（官方全文）、上市公告书、招股说明书、新华网/新浪财经/证券时报网/华尔街见闻等公开报道及 2026-09-30 当日行情稿。
- 更新事件（`data/updates/moore_2026q3/`）：`manifest.json` + **4 条来源摘录**（2026Q3 季报官方全文 + 3 篇公开报道）；`published_at=2026-10-28`、`available_at=2026-10-29`，`as_of` 规则 `event.available_at`。
- 初始 manifest 中所有来源 `available_at <= 2026-09-30`；更新 manifest 中所有来源 `available_at > 2026-09-30`；两套来源互不混用。
- 摘录只保存短引文/表格与来源信息：`>` 引文行最长为 128 字符（上限 160）；完整第三方 PDF 只存本地 `data/raw/`（gitignored）。
- 摘录文件 `sha256`/`size_bytes` 由 `scripts/build_manifests.py` 从文件字节计算并写入 manifest；重新运行后 manifest 稳定。
- H1 通过后仅回填 `brief.md` 的签核状态行（数据/范围/来源未变）；`config.json`、两份 manifest 与全部摘录的哈希保持不变。

### 2.2 关键哈希与幂等输入（P1 冻结）

| 对象 | 值 |
|---|---|
| `data/companies/moore_threads/brief.md` sha256 | `f88d8bcbc059a21e6a59ca479d41821910ca8e3c7be691b9130bfb370df58d0a`（H1 签核状态回填后；原 `664a2dd9…` 为回填前） |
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

命令与结果（2026-12-20，SHA-256 迁移及签核回填后复跑）：

```text
python -X utf8 scripts/build_manifests.py
  -> initial manifest: 17 sources -> data/companies/moore_threads/manifest.json
  -> update manifest:  4 sources -> data/updates/moore_2026q3/manifest.json
python -X utf8 -m unittest discover -s tests -v
  -> Ran 21 tests ... OK
```

覆盖内容：
- `tests/test_data_contracts.py`：项目骨架文件存在；无 LICENSE；`.gitignore` 保护 `.env`/`runs/`/`data/raw/`/`.venv/` 等；`.env.example` 使用 Opencode Go 路线且无真实 key；config 锁定值（D-08/D-09/D-10、`required_clean_reviews=1`、预算 ≤3 轮/2 次尝试/90s/≤25 工具/900s、10 组门禁、`rating=null` 目标价）；免责声明文本；brief/config 一致；初始/更新 manifest 字段完整、来源 URL、摘录存在、字节数与 sha256 一致、引文行 ≤160 字符、时点约束（初始 ≤2026-09-30；更新 >2026-09-30）；`data/raw/` 之外无 PDF；关键 token 覆盖（FY2025/Q1/H1/Q3）。
- `tests/test_prompts_references.py`：提示词包含 `catalysts` 禁止、评级禁止、`FIG-TARGET-PRICE`、`2026-09-30`；rubric/severity 定义（BLOCKER/MAJOR/MINOR/NOTE、`required_clean_reviews = 1`、`EXHAUSTED`）；禁用词与 D-10 中英文免责声明；data policy / task 契约；文档存在；`owner-log` 记录 **H1/H2 ✅ 通过（Owner 确认）** 且不再包含待签核标记，`brief.md` 包含 `Owner H1 签核：✅ 通过`。

> 说明：本次测试全部为确定性契约/fixture 测试（使用仓库内冻结摘录与配置），**不包含任何真实 LLM 调用**；`pytest` 尚未安装，测试用标准库 `unittest` 运行，安装 `pytest` 后可直接 `pytest`。真实 LLM 冒烟（`scripts/smoke_llm.py`）由 Owner 在本地执行并回报 `OK`，结果见 §3（未记录 key）。

### 2.5 Git 状态与 SHA-256 迁移（本地已提交；待 Owner 首次 push）

- **远端**：`origin` → `git@github.com:lcy09/iAnal.git`（SSH）。远端 `main` 初始为 GitHub 自动创建的 `Initial commit` `93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`（**SHA-256** 仓库；含占位 README 54 字节与 Python 模板 `.gitignore` 4,698 字节）。
- **问题**：首次 `git push` 报 `fatal: the receiving end does not support this repository's hash algorithm`。原因是**本地原为 SHA-1、远端为 SHA-256**（并非 SSH/key/passphrase 问题）。按 Owner 确认处理：不 force push、不重建远端。
- **处理（2026-12-20）**：旧 `.git` 备份至 `C:\Users\11810\AppData\Local\Temp\opencode\EvidentResearch-git-sha1-backup-20261220`（项目外，不入库）；本地以 `git init --object-format=sha256 -b main` 重建并重新配置 `origin`；经公开 HTTPS 取回远端 `main` 到 `refs/remotes/origin/main`，将本地 `main` 接到远端 `Initial commit` 之上；以本项目 `README.md`/`.gitignore` 覆盖远端占位/模板（Owner 选择“保留本地版本”）。
- **新历史（本地，SHA-256）**：
  - 父提交（远端已有）：`93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`（Initial commit）
  - P0/P1 基线：`b4c3c9db5a26f5a01717ea7a2720dbc1607364d4749ce1e1989549e2b1071a1c`（2026-12-20 13:25:28 +0800；55 files changed；父提交为上一行）
  - 签核/迁移记录提交：紧随其后（hash 见 `git log --oneline`）
  - 旧 SHA-1 本地提交 `02258a7`、`0ac9ba0` 从未推送，已废弃（备份于上方临时目录）。
- **工作区**：`.env`、`data/raw/`、`runs/` 等仍被 `.gitignore` 忽略，未进入任何提交；`main` 已设置跟踪 `origin/main`。
- **待办**：Owner 在 `G:\G CodeWorkspace\iAnal\Evident Research` 执行 `git push -u origin main` 并输入 `id_rsa` passphrase；成功后 `git status -sb` 应显示 `## main...origin/main`。**AI 未执行任何 push**。

## 3. 验证记录（按时间追加）

| 日期 | 类型 | 验证内容 | 结果 | 证据/备注 |
|---|---|---|---|---|
| 2026-12-20 | 契约/数据 | 下载 4 份官方 PDF 至本地 `data/raw/` 并提取文本；核对 FY2025/Q1/H1/Q3 关键数字与引文 | 通过（官方 PDF 页码与摘录一致） | `data/raw/*.pdf`（gitignored）；摘录 `SRC-*.md` |
| 2026-12-20 | 契约/数据 | `python -X utf8 scripts/build_manifests.py` | 通过：初始 17 条、更新 4 条；两套 manifest 哈希与迁移前一致 | 见 §2.2 |
| 2026-12-20 | 契约/测试 | `python -X utf8 -m unittest discover -s tests -v` | **21 项通过（OK）**（迁移/签核回填后复跑仍通过） | 见 §2.4 |
| 2026-12-20 | 静态检查 | 摘录引文行长度、manifest 哈希/字节数、PDF 位置、`.env`/`data/raw` 忽略检查 | 通过：引文最长 128 字符；`data/raw/` 外无 PDF；提交前确认 `.env`/`data/raw/` 未被暂存 | 由 unittest、脚本与 `git status` 复核 |
| 2026-12-20 | Git | 诊断首次 push 失败；SHA-1→SHA-256 迁移并在远端 `Initial commit` 上重建 P0/P1 基线（不 push、不 force） | 通过：对象格式 `sha256`；父提交 `93f26e4e…`；基线 `b4c3c9d…`；签核/迁移记录提交紧随其后；`main...origin/main [ahead 2]` | `git log`；`docs/owner-log.md` §4 |
| 2026-12-20 | Live 冒烟（E-07） | Owner 本地填写 `.env` 后运行 `python scripts/smoke_llm.py` | ✅ **OK**（Owner 回报“冒烟ok”；仅记录脱敏结果，未记录 key） | `docs/owner-log.md` §2/§4 |
| 2026-12-20 | 签核 | H1 立项与数据签核；H2 计划、政策与措辞签核 | ✅ **通过**（Owner 于 2026-12-20 确认） | `docs/owner-log.md` §3 |
| — | 首次手工 push（E-01） | `git push -u origin main`（SHA-256 仓库） | ⏳ 待 Owner 执行 | 成功后在此追加结果 |
| — | Live 交付（P4） | 真实 Live run 至 `DELIVERED` + 截图 + 签核 | ⏳ 待 P2–P5 实现 | `output/<run_id>/` |
| — | 恢复演练 | 暂停/重启/恢复（E-09） | ⏳ 待 P4 | `docs/verification.md` 追加 |
| — | 更新幂等 | 2026Q3 季报 linked update run + 重复触发（E-10） | ⏳ 待 P4 | 仅 1 个 linked run |
| — | 静态回放 | GitHub Pages 发布 + 匿名验证（E-13） | ⏳ 待 P5 | `STATIC 回放，非实时` |

### 3.1 提交记录（Git 历史）

| 顺序 | 提交（短 hash） | 说明 | 状态 |
|---|---|---|---|
| 0 | `93f26e4`（SHA-256，远端已有） | GitHub 自动创建 `Initial commit`：占位 README + Python 模板 `.gitignore` | 已在 `origin/main`；保留为父提交 |
| 1 | `b4c3c9d`（SHA-256） | P0/P1 基线（在远端 `Initial commit` 之上）：骨架、17+4 来源摘录、manifest、契约、提示词、测试、文档；`README.md`/`.gitignore` 以本项目版本覆盖远端占位/模板 | 本地已提交；未 push |
| 2 | 签核/迁移记录提交（`git log -1 --oneline`） | 回填 H1/H2 通过、E-07 冒烟 OK、SHA-256 迁移记录、更新签核测试 | 本地已提交；未 push |

> 全量 hash：`93f26e4ebd600a834e6fff79a57360639aea64729bea2cbcc9299e7fe04c251c`（Initial）、`b4c3c9db5a26f5a01717ea7a2720dbc1607364d4749ce1e1989549e2b1071a1c`（P0/P1 基线）。旧 SHA-1 提交 `02258a7`/`0ac9ba0` 未推送、已废弃。

## 4. 待补证据清单（P2–P5）

- [x] H1/H2 签核通过（2026-12-20，Owner 确认；记录见 `docs/owner-log.md` §3）
- [x] E-07 冒烟：Owner 本地 `.env` + `python scripts/smoke_llm.py` → `OK`（仅脱敏记录）
- [ ] 首次手工 push 成功（`main` → `origin/main`，SHA-256；待 Owner）
- [ ] 单元测试（P2+）：数值不变量、证据/引用/时点、结构/披露/措辞、中英文一致性、状态机、预算/超时、评审隔离、并发、恢复、更新幂等、manifest 校验
- [ ] 菜单/接口测试（FastAPI TestClient）
- [ ] 1 次真实 LIVE run：`output/<run_id>/`（中英文报告、证据、模型/目标价、评审、manifest）+ 截图
- [ ] 暂停/恢复（含重启后端）演练记录（E-09）
- [ ] 2026Q3 季报 linked update run + 重复触发幂等记录（E-10）
- [ ] `RECORDED-REFERENCE` 快照（来自真实完成 run，标注 `run_id`）
- [ ] GitHub Pages 静态回放部署（`STATIC 回放，非实时`）与匿名验证截图（E-13）
- [ ] H3/H4 签核、README 姓名/学号、最终 ZIP（E-14）
