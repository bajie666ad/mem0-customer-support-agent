# AI 客服智能体 —— 支持双层记忆与语义检索的智能客服系统

> English version: [README.en.md](README.en.md) · 本地启停说明见 [RUNNING.md](RUNNING.md)

基于 **FastAPI**、**OpenAI Agents SDK**、**PostgreSQL + pgvector**、**Redis** 和 **Next.js** 构建的智能客服系统。除了基于企业知识库的语义检索问答、工单流转与自动转人工外，还自研了**短期原文 + 长期 Mem0 向量画像**双层记忆引擎，并配备独立的内部客服工作台（`/admin`）支持客户画像查看与人工纠偏。

<div align="center">

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-000000.svg?logo=next.js&logoColor=white)](https://nextjs.org/)
[![OpenAI Agents SDK](https://img.shields.io/badge/OpenAI_Agents_SDK-0.0.16+-412991.svg?logo=openai&logoColor=white)](https://github.com/openai/openai-agents-python)
[![PostgreSQL + pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1.svg?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Redis](https://img.shields.io/badge/Redis-caching-DC382D.svg?logo=redis&logoColor=white)](https://redis.io/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

## ✨ 核心特性与架构升级

- **双层跨会话记忆系统**：**短期原文上下文**（自动带入最近 6 条历史对话，刷新重连不断片）+ **自研轻量 Mem0 长期画像**（基于 `AsyncOpenAI + pgvector` 实现寒暄过滤、冲突去重 `ADD/UPDATE/DELETE` 写入）。
- **风险记忆置顶召回**：新增第 12 个工具 `search_customer_memory`，在语义检索基础上强制置顶历史 `risk`（投诉/转人工）记忆，自动触发安抚话术。
- **零延迟后台异步提取**：记忆提取在响应返回之后由 FastAPI `BackgroundTasks` 静默执行，不增加用户等待耗时。
- **Human-in-the-Loop 内部工作台**：客户对话端（`/`）与内部管理台（`/admin`）分离，人工客服可查看客户长期画像、工单与对话记录并一键删除纠偏。
- **多模型与向量维度解耦**：通过 `OPENAI_BASE_URL`、`EMBEDDING_MODEL`、`EMBEDDING_DIMENSIONS` 灵活适配 `DeepSeek-V4.1-Flash`、`Qwen3-Embedding` 等 OpenAI 兼容接口。

### 界面预览

| 客户对话端（`/`） | 内部客服工作台（`/admin`） |
|---|---|
| ![客户对话端](docs/demo-chat.png) | ![内部客服工作台](docs/demo-admin.jpg) |

---

## 快速开始

### 1. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 OPENAI_API_KEY、OPENAI_BASE_URL、OPENAI_MODEL、EMBEDDING_MODEL 等配置
```

### 2. 启动服务并初始化知识库

```bash
# 一键构建并启动 PostgreSQL (pgvector) + Redis + FastAPI + Next.js
docker compose up -d --build

# 首次启动需要导入知识库文章及向量
docker compose exec api python -m database.migrations.002_seed_knowledge_base
```

启动后访问：
- **客户对话端**：http://localhost:3000
- **内部客服工作台**：http://localhost:3000/admin
- **API 文档**：http://localhost:8001/docs

更多日常启停、日志查看与数据库命令见 [RUNNING.md](RUNNING.md)。

---

## 测试

### 记忆系统端到端与性能实测（`tests/test_memory_e2e.py`）

在本地 Docker 环境（PostgreSQL 16 + pgvector HNSW + Redis + `DeepSeek-V4.1-Flash` + `Qwen3-Embedding`）上执行 5 项端到端测试与 10 次性能压测：

| 测试项 | 实测结果 |
|---|---|
| **1. 寒暄门控测试** | 连续发送 `"你好"`、`"在吗"`、`"谢谢哈"`，`customer_memories` 新增 **0 条**（噪音完全过滤） |
| **2. 冲突去重更新（`ADD` → `UPDATE`）** | 第 1 轮写入 Windows + 顺丰 2 条记忆；第 2 轮告知换 MacBook 后，`environment` 记忆收敛为单一记录，无矛盾冗余 |
| **3. 跨工单风险置顶** | 投诉转人工生成 `risk` 记忆后，新工单提问无关的会员价格，仍置顶召回 `risk` 记忆并在开头主动致歉安抚 |
| **4. 内部工作台纠偏闭环** | 调用 `DELETE /api/memories/{id}` 删除指定记忆后，剩余条数准确减 1，后续对话不再提及 |
| **5. 性能与延迟基线（连续 10 次）** | `search_memories` 向量检索平均 **`47.1ms`**（min `41.8ms` / max `59.6ms`）；端到端 `/api/chat?sync=true` 平均 **`24.21s`**；10 轮新增消息恰好 **`20` 条**（无重复落库） |

### 单元测试

```bash
# 后端单元测试（177 个用例，使用 fakeredis / AsyncMock）
pytest tests/ -v

# 前端单元测试（81 个用例，Vitest + React Testing Library）
cd web && npm test
```

---

## API 接口

| 方法 | 接口 | 说明 |
|---|---|---|
| `POST` | `/api/chat` | 提交客服消息（默认异步返回 `202 + job_id`，加上 `?sync=true` 同步返回 `200`） |
| `GET`  | `/api/jobs/{job_id}` | 轮询异步任务处理状态与结果 |
| `GET`  | `/api/memories?email=...` | 按客户邮箱查询 AI 沉淀的长期记忆列表 |
| `DELETE` | `/api/memories/{memory_id}` | 删除单条长期记忆（用于 `/admin` 人工纠偏） |
| `GET`  | `/api/admin/customers` | 获取客户列表及记忆数、工单数、最新工单状态摘要 |
| `GET`  | `/api/admin/customers/{customer_id}` | 获取单个客户的完整记忆画像、历史工单与最近对话记录 |
| `GET`  | `/api/tickets/{ticket_id}` | 获取工单详情 |
| `GET`  | `/api/customers/{customer_id}/history` | 获取客户历史记录 |
| `GET`  | `/health` | 基础健康检查（`/health/live`、`/health/ready` 为 K8s 探针） |

---

## 项目结构

```
ai-customer-support-agent/
├── agent/
│   ├── customer_success_agent.py   # Agent 定义与运行入口（max_turns=20）
│   ├── memory.py                   # 自研轻量 Mem0 引擎（提取/去重更新/检索/短期上下文）
│   ├── embeddings.py               # 通用向量生成（支持自定义模型与维度补零）
│   ├── cache.py                    # Redis 缓存与异步任务状态存储
│   ├── prompts.py                  # System Prompt（记忆召回与护栏规则）
│   └── tools/                      # 12 个 @function_tool（含 search_customer_memory）
├── api/
│   └── main.py                     # FastAPI 接口、后台任务与内存提取挂载
├── database/
│   └── migrations/
│       ├── 001_initial_schema.sql  # CRM 核心表与 pgvector 知识库表
│       ├── 002_seed_knowledge_base.py
│       └── 003_customer_memories.sql # 客户长期记忆表与 HNSW 索引
├── web/
│   └── src/app/
│       ├── page.tsx                # 客户对话端（/）
│       └── admin/page.tsx          # 内部客服工作台（/admin）
├── tests/
│   └── test_memory_e2e.py          # 双层记忆 5 项端到端与性能测试
├── docker-compose.yml              # 本地四服务一键编排
└── RUNNING.md                      # 本地启停与数据库查看手册
```

---

## 许可证

[MIT](LICENSE)
