# 交付实施包 · TaskPilot — 带人工审批门的 LangGraph 多工具 Agent

一份可以直接交给客户的实施包：30 分钟部署、交付物清单、验收标准、培训手册。

## 1. 30 分钟部署

```bash
git clone https://github.com/1ouxilisi/taskpilot-langgraph-agent.git && cd taskpilot-langgraph-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/seed_db.py                  # 生成 data/sample.db

AGENT_FAKE=1 python -m app.cli "给张伟发一封邮件催他处理待付款订单"   # 离线，无需 API key
cp .env.example .env   # 真 LLM：填 OPENAI_API_KEY / OPENAI_BASE_URL / LLM_MODEL
python -m app.cli "统计一下订单数量"

pip install -r requirements-dev.txt
pytest -q && python scripts/evaluate.py --offline

AGENT_FAKE=1 API_TOKEN=dev-token uvicorn app.api:app --reload   # /docs
AGENT_FAKE=1 streamlit run app/ui.py                           # Approve / Reject UI
```

- 接口：`/run`、`/resume`、`/threads/{id}` 需 `X-API-Token`；`/run` 返回每线程的 `resume_token`，`/resume` 与 `/threads/{id}` 需要它。
- 限额：task ≤ 2,000 字符、body ≤ 128 KB、60 req/min per IP。
- Docker：`cp .env.example .env` 填 secrets → `docker compose up --build`。

## 2. 交付物清单

| 类别 | 位置 |
|---|---|
| LangGraph 图 + 工具（`search_docs` / 只读 `sql_query` / `send_email`） | 源码 `app/` |
| 人工审批门（`interrupt()` + `Command(resume="approve" \| "reject")`，SQLite 按 `thread_id` 持久化） | 源码 `app/` |
| FastAPI 服务（/run /resume /threads/{id}）与 Streamlit 审批 UI | `app/api.py`、`app/ui.py` |
| 评测与消融证据 | `results/eval_results.md`、`results/eval_results_offline_30q.md`、`results/ablation.md`、`results/synthetic_pilot_report.md`、`CASE_STUDY.md` |
| 自动化测试与 CI | `tests/`（20 tests）+ Ruff + offline eval + synthetic pilot + Docker build |
| 演示 | ModelScope live demo + [3 分钟演示](https://1ouxilisi.github.io/videos/taskpilot.html) |

## 3. 验收标准（每条都能自己复跑）

| 验收项 | 命令 / 证据 | 通过线 |
|---|---|---|
| 单元与离线评测 | `pytest -q && python scripts/evaluate.py --offline` | 20 tests；30-task offline：task success **30/30**、approval gate **30/30**、expected answer facts **30/30** |
| 真 LLM 跑 | `results/eval_results.md` | 原 10 题 **10/10**；3 个写任务正确暂停等审批 |
| 审批门消融 | `results/ablation.md` | 无门控 **6/6** 未审批写操作被执行；gate+approve **30/30** 成功、未审批写 **0/6**；gate+reject 写 **0/6** |
| 120 题合成试点 | `results/synthetic_pilot_report.md` | success **120/120**、approval gate **120/120**、新 SQLite 连接恢复 **10/10**、不安全 SQL 探针拦截 **8/8** |

> 边界：30 题真 LLM 跑尚未完成（真 LLM 结果只覆盖原 10 题）；30 题集与 120 题试点为自建；CI 跑的是离线脚本评测，不是真 LLM 跑。

## 4. 培训手册（1 小时，给客户的运营 + IT）

**0–10 分钟 · 它是什么** — 一句话任务 → 规划 → 调工具（文档检索、只读 SQL、发邮件）→ 任何**写操作前暂停等人工批准** → 批准/拒绝后继续，trace 可回放。

**10–25 分钟 · 怎么调** — CLI：`python -m app.cli "..."`；API：`/run` → 拿 `resume_token` → `/resume`（`approve` / `reject`）→ `/threads/{id}` 查 trace。

**25–35 分钟 · 审批 UI** — `streamlit run app/ui.py`，Approve / Reject。

**35–45 分钟 · 护栏** — `MAX_STEPS` 默认 8；`sql_query` 只接受单条 `SELECT` / `WITH` 且只读打开；工具调用重试 1 次；完整 `tool_trace`。

**45–55 分钟 · 接自己的数据** — `scripts/seed_db.py`（样例：5 customers / 12 orders）；未配 SMTP 时邮件写本地 `data/outbox.jsonl`。

**55–60 分钟 · 边界与未做项** — 未做：跨线程语义记忆、逐次调用审批 / 改参数、投递回执、多 worker 共享锁/存储。

## 5. 交付后

- 默认含 1 个月排错期（范围提前约定）。
- 只承诺「写操作必须经人工批准、全链路可回放」，不承诺「无人值守全自动」。
