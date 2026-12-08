# AI 客服智能体 —— 支持语义搜索的多渠道客服系统

> English version: [README.en.md](README.en.md) · 本地启停说明见 [RUNNING.md](RUNNING.md)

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

> 一个开源的 **AI 客服智能体**，可在 **Web**、**Gmail** 和 **WhatsApp** 三个渠道上自动回答客户问题。它能理解问题，按*语义*（而不仅仅是关键词）检索企业知识库，针对不同渠道用合适的语气撰写有用的回复，并在必要时将对话转交给人工。技术栈为 **OpenAI Agents SDK**、**FastAPI**、**PostgreSQL + pgvector**、**Redis** 和 **Next.js**。

> **本 README 同时也是一份面试指南。** 它用平实的语言写成，读一遍就能自信地讲清整个项目——它做什么、为什么这样设计、每个部分如何运作、做了哪些权衡、遇到了哪些难题，以及下一步计划。准备面试时，可直接跳到 [面试讲解口述稿](#面试讲解口述稿) 和 [常见面试问题与参考回答](#常见面试问题与参考回答) 两节。

如果这个项目对你有帮助，欢迎点个 **star**——这能让更多人发现它。

📖 **完整案例分析：** [alijawwad.com/projects/ai-support →](https://www.alijawwad.com/projects/ai-support)

<div align="center">

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-000000.svg?logo=next.js&logoColor=white)](https://nextjs.org/)
[![OpenAI Agents SDK](https://img.shields.io/badge/OpenAI_Agents_SDK-0.0.16+-412991.svg?logo=openai&logoColor=white)](https://github.com/openai/openai-agents-python)
[![PostgreSQL + pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1.svg?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Redis](https://img.shields.io/badge/Redis-caching-DC382D.svg?logo=redis&logoColor=white)](https://redis.io/)
[![CI](https://github.com/jawwad-ali/ai-customer-support-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/jawwad-ali/ai-customer-support-agent/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-258%20passing-brightgreen.svg)](#测试)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

<p align="center">
  <img src="support-center-screenshot.png" alt="AI 客服聊天界面 —— 基于 Next.js 的 Web 表单，支持实时状态、对话串联和无障碍访问" width="700">
</p>

---

## 30秒项目简介

> *"这是一个 7×24 小时在线的 AI 客服智能体，用来替代一线客服人员的重复性工作。客户可以通过网站、邮件或 WhatsApp 发来消息。AI 会识别客户身份、创建工单、按语义检索公司的帮助文章，并且只依据这些文章中的事实来撰写回复——所以它不会胡编乱造。如果它帮不上忙、客户情绪激动，或者问题涉及退款或法律事务，它就会升级给人工处理。所有数据都存储在 PostgreSQL 中，PostgreSQL 本身就充当 CRM，因此有完整的历史记录。后端使用 FastAPI，AI 部分基于 OpenAI Agents SDK，语义搜索跑在 pgvector 上，Redis 负责缓存和后台任务，Web 表单使用 Next.js。项目有 258 个自动化测试，并提供 Docker 和 Kubernetes 部署支持。"*

---

## 目录

- [这个项目做什么](#这个项目做什么)
- [解决的问题](#解决的问题)
- [整体架构](#整体架构)
- [请求与响应流程详解](#请求与响应流程详解)
- [技术栈及选型理由](#技术栈及选型理由)
- [AI 智能体及其工具](#ai-智能体及其工具)
- [主要功能的实现原理](#主要功能的实现原理)
- [数据库与数据模型](#数据库与数据模型)
- [关键技术决策与权衡](#关键技术决策与权衡)
- [遇到的挑战与解决方案](#遇到的挑战与解决方案)
- [未来改进](#未来改进)
- [项目结构](#项目结构)
- [快速开始](#快速开始)
- [测试](#测试)
- [API 接口](#api-接口)
- [部署](#部署)
- [面试讲解口述稿](#面试讲解口述稿)
- [常见面试问题与参考回答](#常见面试问题与参考回答)
- [许可证](#许可证)

---

## 这个项目做什么

这是一个全栈的 **AI 客服智能体**。可以把它想象成一名全天候处理一线客服工作的 AI 员工。

当客户通过 **网站表单**、**Gmail** 或 **WhatsApp** 发来消息时，智能体会依次完成以下工作：

1. **识别客户**——通过邮箱或手机号查找客户记录，找不到则新建一条。
2. **创建客服工单**——每段对话都会被跟踪、分类并设定优先级。
3. **判断情绪（情感分析）**——给消息打一个 0.0（非常不满）到 1.0（非常满意）之间的分数。
4. **按语义检索知识库**——通过语义搜索找到最相关的帮助文章，即使客户的措辞与文章完全不同也能命中。
5. **撰写有用的回复**——**只**使用这些文章中的事实，并根据渠道采用合适的语气（邮件正式，WhatsApp 随意）。
6. **在必要时升级给人工**——适用于退款、法律事务、客户情绪激动或无法回答的问题。
7. **记录一切**——保存对话、更新工单，并记录响应时间、处理结果等指标。

Web 渠道实现了**完整的往返闭环**——客户在浏览器中输入问题，并在同一页面看到 AI 的回复。Gmail 和 WhatsApp 消息通过 **webhook** 接入，同样由该智能体完整处理；把*外发*回复接入真实的 Gmail 和 Twilio API 是已记录在案的主要下一步工作（参见 [未来改进](#未来改进)）。

> **一句话总结：** 客户提问 → AI 在帮助文档中找到答案 → 安全、礼貌地回复，或升级给人工 → 一切都记录在数据库中。

---

## 解决的问题

一家成长中的软件公司会**反复收到相同的客服问题**："怎么重置密码？""发票在哪里？""怎么添加团队成员？"人工逐一回答既慢又贵。

| 痛点 | 本项目的应对方式 |
|----------|----------------------------------|
| 一名人工客服每年成本约 **7.5 万美元**，还不包括培训和管理 | 一名"数字员工"，成本只是其中极小一部分，而且 **7×24 小时无休** |
| 客户通过**不同渠道**（邮件、WhatsApp、网页）联系你，每次都被当成陌生人对待 | 所有渠道共用**一个统一的智能体和一份客户档案** |
| 简单的聊天机器人只做**关键词匹配**，换个说法就答不上来 | **语义搜索**能理解问题的*含义* |
| AI 聊天机器人经常**编造答案**（幻觉） | 智能体被**强制只依据真实的帮助文章作答**，找不到匹配时就升级 |
| 难题在机器人那里**卡住** | 对于退款、法律问题、情绪激动的客户或无匹配的问题，**自动升级**给人工 |
| 事后无据可查 | **每次交互都会生成一张工单**，附带完整的对话历史和指标 |

**一句话概括：** 它把一项成本高、重复、易出错的客服工作，变成了一项便宜、一致、始终在线且*诚实*的 AI 服务——而且它知道什么时候该请人工帮忙。

---

## 整体架构

系统分层清晰。每一层只负责一件事，这让代码易于理解和测试。

```mermaid
flowchart TD
    subgraph Channels["客户渠道"]
        W[Web 表单<br/>Next.js]
        G[Gmail<br/>Webhook]
        WA[WhatsApp<br/>Webhook]
    end

    W & G & WA --> API[FastAPI<br/>轻量 HTTP 层]
    API --> JOB[异步任务<br/>Redis 任务存储]
    JOB --> AGENT[AI 智能体<br/>OpenAI Agents SDK]
    AGENT --> TOOLS[11 个函数工具]

    TOOLS --> PG[(PostgreSQL + pgvector<br/>CRM + 知识库)]
    TOOLS --> RD[(Redis<br/>缓存 + 任务)]
    AGENT --> OAI[OpenAI API<br/>gpt-4o + embeddings]
```

**面试时如何描述每一层：**

| 层 | 目录 | 唯一职责 |
|-------|--------|-------------|
| **渠道层** | `web/` | 客户输入的地方——Next.js Web 表单，以及 Gmail 和 WhatsApp 的 webhook 处理器 |
| **HTTP 层** | `api/main.py` | 一个轻量的 FastAPI 网关。负责校验输入、把工作交给智能体并返回结果。其中*不包含任何业务逻辑* |
| **任务层** | `agent/cache.py` | 立即接收请求，在后台执行，并把结果存入 Redis，避免用户等待 |
| **智能体** | `agent/` | 大脑。遵循严格的工作流程，决定调用哪些工具以及调用顺序 |
| **工具层** | `agent/tools/` | 智能体的"双手"——小而安全的函数，负责操作数据库、知识库和缓存 |
| **数据 + 缓存 + AI** | PostgreSQL、Redis、OpenAI | 数据库（它*本身*就是 CRM）、高速缓存以及 AI 模型 |

---

## 请求与响应流程详解

这是面试中最重要的一节——对应"讲讲客户发送一条消息后发生了什么"这类问题。系统默认是**异步**的：API 会立即返回一个编号（`job_id`），前端再回来查询结果。

```mermaid
sequenceDiagram
    participant U as 客户 Web
    participant API as FastAPI /api/chat
    participant R as Redis 任务存储
    participant BG as 后台任务
    participant AG as AI 智能体 gpt-4o
    participant DB as PostgreSQL + pgvector
    participant AI as OpenAI API

    U->>API: 1. POST 消息 + 邮箱 + 渠道
    API->>R: 2. 保存任务 {status: "processing"}
    API-->>U: 3. 202 Accepted + job_id（即时返回！）
    API->>BG: 4. 把工作交给后台任务
    BG->>AG: 5. run_agent(message)
    AG->>DB: 6. 查找/创建客户，创建工单
    AG->>AI: 7. 将问题转换为 embedding
    AG->>DB: 8. 在知识库中做向量检索
    AG->>AI: 9. 仅依据知识库文章撰写回答
    AG->>DB: 10. 保存消息、解决/升级、记录指标
    AG-->>BG: 11. 最终回答文本
    BG->>R: 12. 保存任务 {status: "completed", response}
    loop 每约 5 秒一次，直到完成
        U->>API: GET /api/jobs/{job_id}
        API->>R: 读取任务状态
        API-->>U: processing / completed / failed
    end
```

**用大白话说：**

1. 客户提交消息，前端调用 `POST /api/chat`。
2. API 生成一个 **correlation ID**（它同时也是 `job_id`），在 Redis 中保存一条 `"processing"` 记录，并**立即返回 `202 Accepted`** 及该 `job_id`。客户不会对着一个卡住的页面干等。
3. 一个**后台任务**运行智能体。消息会被包装上上下文，例如 `[Customer: jane@acme.com, Channel: web] How do I reset my password?`。
4. 智能体执行其工作流程（识别 → 工单 → 情感分析 → 检索 → 回答 → 保存 → 解决/升级 → 记录）。
5. 完成后，回答以 `"completed"` 状态存回 Redis。
6. 与此同时，前端每约 5 秒**轮询**一次 `GET /api/jobs/{job_id}`，直到看到 `completed` 或 `failed`，然后显示回复。

**两种安全兜底机制（值得一提）：**

- **同步模式：** 调用 `POST /api/chat?sync=true`，API 会跳过后台步骤，直接返回完整答案（只是会阻塞约 30 秒）。适用于测试和简单集成。
- **Redis 宕机模式：** 如果 Redis 不可用，API 会察觉并*自动*回退到同步模式。产品绝不会仅仅因为缓存挂了就彻底不可用。

---

## 技术栈及选型理由

面试中，"为什么"比"是什么"更重要。下面是每项选择背后的考量。

| 技术 | 在本项目中的作用 | **选择理由** |
|-----------|-------------------|------------------------|
| **OpenAI Agents SDK** | 运行 AI 智能体及其工具调用循环 | 它提供了现成的构建模块（`Agent`、`Runner`、`@function_tool`），我不必手写"询问模型 → 模型调用工具 → 把结果回传 → 重复"这一循环。它还能把共享上下文（数据库、OpenAI 客户端、Redis）注入到每个工具中，**而不会暴露给模型** |
| **GPT-4o** | 执行工作流程并撰写回复的推理模型 | 它能可靠地遵循一长串严格的规则（工作流程 + 护栏），生成自然且语气得当的回答。模型可通过环境变量配置 |
| **text-embedding-3-small** | 把文本转换为 1536 个数字组成的向量，以表达语义 | 便宜、快速，对于检索几百篇帮助文章来说质量绰绰有余 |
| **FastAPI** | Web/API 层 | 默认异步（非常适合大量等待 AI 响应的请求），通过 Pydantic 内置输入校验，并且**内置后台任务**——这正是异步模式所需要的，无需额外的库 |
| **PostgreSQL + pgvector** | 存储所有数据，**同时**执行语义搜索 | 一个数据库同时承载普通数据（客户、工单）**和**向量检索。无需单独运维、备份或同步一套向量数据库。它支持事务且久经考验。*PostgreSQL **就是** CRM* |
| **asyncpg** | PostgreSQL 驱动 | 快速、完全异步，并支持连接池。一个小型自定义"codec"让它能把 Python 列表转换成 pgvector 的 vector 类型 |
| **Redis** | 后台任务存储**和**缓存 | 基于内存，读取耗时不到 1 毫秒。用于两件事：为异步模式保存任务结果，以及缓存昂贵的查询。它被视为**可选组件**——即使它不在，应用也能优雅降级 |
| **Next.js 16 + React 19** | 面向客户的 Web 表单 | 基于 App Router 的现代 React；表单还可以通过 `/embed` 页面**嵌入**到任意网站中 |
| **Tailwind CSS v4** | 样式 | 快速、一致、移动优先的样式方案，无需编写自定义 CSS 文件 |
| **pytest + Vitest** | 测试（共 258 个） | 前后端全面覆盖。所有测试都使用 **mock**（fakeredis、模拟的数据库和 OpenAI），因此运行快、零成本，不需要任何真实服务 |
| **uv** | Python 包管理器 | 安装和锁定依赖比 pip 快得多 |
| **Docker + Kubernetes** | 打包与部署 | 用 Docker Compose 一条命令即可本地启动；提供可用于生产的 Kubernetes 清单，包含健康探针和自动扩缩容 |

---

## AI 智能体及其工具

智能体本身很精简：一份**系统提示词**（它的规则手册）加上一组**工具**（允许它调用的函数）。OpenAI Agents SDK 负责处理让模型决定下一步调用哪个工具的循环。

智能体共有 **11 个工具**。可以把它们看作它在现实世界中能执行的全部操作：

| 工具 | 作用 | 值得注意的细节 |
|------|--------------|----------------|
| `find_or_create_customer` | 按邮箱/手机号查找客户，或新建客户 | 可以把两个标识（例如一个邮箱和一个手机号）**关联**到同一个人，实现跨渠道识别 |
| `get_customer_history` | 拉取客户的档案、历史工单和对话 | 按渠道对对话分组，提供跨渠道视图 |
| `create_ticket` | 同时创建工单**及其**对话 | 两行记录在**同一个事务**中创建，保证二者不会不一致 |
| `update_ticket` | 将工单切换到新状态 | 强制**只能向前**流转（例如不能把已解决的工单改回未解决） |
| `get_ticket` | 获取工单及其完整的消息历史 | 也被 `/api/tickets/{id}` 接口直接使用 |
| `search_knowledge_base` | 语义搜索——项目的核心 | 将问题向量化，执行余弦相似度向量检索，返回最佳文章 |
| `save_message` | 保存一条入站或出站消息 | 将情感分数限制在有效的 0.0–1.0 范围内 |
| `get_conversation_messages` | 按顺序返回某段对话的消息 | 用于多轮/追问场景的上下文 |
| `send_response` | 在对应渠道上"发送"回复 | 按各渠道的最大长度截断回复；如果工单意外缺失，会创建一张兜底工单 |
| `escalate_to_human` | 将工单标记为已升级并注明原因 | 用于退款、法律、情绪激动的客户或无匹配的问题 |
| `log_metric` | 记录响应时间、情感分数和处理结果 | **尽力而为**——即使记录失败，也绝不影响给客户的回复 |

系统提示词强制规定了严格的操作顺序和若干**硬性护栏**，包括：

- 在工单创建之前**绝不**回复。
- **绝不**编造信息——只使用知识库文章中的事实。
- 如果搜索返回了文章，**绝不**升级（应当使用这些文章作答）。
- 客户仍然不满时（情感分数低于 0.3），**绝不**将工单标记为已解决。
- 智能体的**最后一条消息就是给客户的实际回答**——而不是对自己做了什么的总结。

---

## 主要功能的实现原理

### 1. 语义知识库搜索（核心功能）

"语义"意味着按**含义**而不是字面词语来搜索。客户输入 *"I can't log in"*（我登录不了），应该能找到标题为 *"Resetting your password"*（重置密码）的文章，尽管两者没有任何相同的关键词。

`search_knowledge_base` 内部的工作方式：

1. 将问题发送给 OpenAI 的 `text-embedding-3-small` 模型，模型返回一个 **embedding**——由 1536 个数字组成、代表文本含义的列表。
2. 用**余弦相似度**（pgvector 的 `<=>` 运算符）将该 embedding 与所有帮助文章的 embedding 进行比较，衡量两种含义有多接近。
3. 只保留高于**相似度阈值（0.25）**的文章，并返回**前 3 篇**。
4. 如果没有任何文章达到阈值，工具会返回"无匹配"，智能体随之升级给人工，而不是去猜。

这里有一个真实的 bug 修复：pgvector 的 IVFFlat 索引默认只扫描**一个**向量"列表"，导致大部分文章被漏掉。修复方法是在每次搜索前执行 `SET LOCAL ivfflat.probes = 10`，让它扫描更多列表，从而真正找到正确的文章。（参见 [遇到的挑战](#遇到的挑战与解决方案)。）

### 2. 异步后台处理（让用户无需等待）

AI 回复可能需要好几秒。与其一直占着连接：

- `POST /api/chat` **立即返回 `202 Accepted` 和一个 `job_id`**。
- 实际工作在 **FastAPI 后台任务**中执行。
- 结果存入 Redis，前端**轮询**获取。
- 处于 `"processing"` 状态超过 **5 分钟**的任务，在被读取时会自动视为**失败**，因此不会有任何请求永远挂起。

### 3. 缓存（省钱又省时）

为*同样的*内容反复调用 OpenAI 和数据库是一种浪费，因此常用结果会以 **cache-aside** 模式缓存在 Redis 中（先查缓存，未命中再回源，然后把结果写入缓存）：

| 缓存内容 | 有效期 | 原因 |
|---------------|----------|-----|
| 知识库搜索结果 | 1 小时 | 避免为重复问题再次支付 embedding 和向量查询的费用 |
| 渠道配置（语气、最大长度） | 24 小时 | 这类配置很少变动 |
| 客户查找（邮箱/手机号 → ID） | 1 小时 | 避免每条消息都查询一次数据库 |
| 后台任务结果 | 1 小时 | 支撑异步轮询模式 |

所有键都位于 `crm:` 命名空间下，并且**每个缓存函数在 Redis 不可用时都会安全地什么也不做**。有一条刻意为之的规则：**智能体的回复从不缓存**，因为客户数据不断变化，过期的回答可能是错误甚至有害的。

### 4. 智能升级（知道何时请人工）

只要满足以下任一条件，智能体就会升级而不是直接回答：

- 请求涉及**退款、账单争议、法律事务或账号注销**。
- 客户的**情感分数低于 0.3**（明显不满）。
- 知识库返回了**零篇匹配文章**。
- 某个工具发生了无法恢复的失败。

正是这项功能让 AI 保持**诚实和安全**：它宁愿把问题转给人，也不会编造答案。

### 5. 跨渠道身份识别（一个客户，多个渠道）

一个人今天可能用网页表单，明天又用 WhatsApp。数据库把**客户**与其**标识**（邮箱和手机号）分开存储。当某人出现在一个新渠道时，智能体可以询问一个已知标识，并把新标识**关联**到现有客户上——这样其历史记录就能集中在一处。

### 6. 感知渠道的语气

`channel_configs` 表存储了每个渠道的风格和长度限制：

| 渠道 | 语气 | 最大长度 |
|---------|------|------------|
| Web | 半正式 | 1,500 字符 |
| Gmail | 正式、详尽 | 2,500 字符 |
| WhatsApp | 口语化、简短 | 800 字符 |

`send_response` 会读取这份配置，并**截断**超出渠道长度限制的回复。

### 7. 基于 Correlation ID 的可追踪性

每个请求都会获得一个 **correlation ID**（使用 Python 的 `contextvars`，它能在异步代码中安全地传递值）。它会附加到每一行日志上，并被复用为 `job_id`。因此，凭借一个 ID 就能在结构化 JSON 日志中，追踪单个客户请求在 API、后台任务以及每次工具调用中的完整轨迹。

---

## 数据库与数据模型

所有数据都存放在 PostgreSQL 中。它就是"CRM"——不涉及 Salesforce 或 HubSpot。

| 表 | 存储内容 |
|-------|----------------|
| `customers` | 每人一行 |
| `customer_identifiers` | 客户的邮箱和手机号（跨渠道关联正是依赖于此） |
| `tickets` | 每个客服请求一张，包含状态、类别、优先级，以及用于追问的可选字段 `parent_ticket_id` |
| `conversations` | 每张工单一个（1:1），把消息与工单关联起来 |
| `messages` | 每条入站/出站消息，附带情感分数 |
| `knowledge_base` | 帮助文章，每篇带有一个由 1536 个数字组成的 `embedding`，用于语义搜索 |
| `channel_configs` | 各渠道的语气和长度规则 |
| `agent_metrics` | 每次交互的响应时间、情感分数和处理结果 |

有两个值得一提的设计细节：

- **工单状态只能向前流转**（`open → in_progress → resolved`，且任何状态都可以转为 `escalated`）。工单永远不会被重新打开——追问会创建一张指回旧工单的新工单。这让历史记录保持清晰、可审计。
- `knowledge_base` 表使用 **IVFFlat 向量索引**来加速相似度搜索。

---

## 关键技术决策与权衡

面试官很喜欢这一部分，因为它能说明你是在做*取舍*，而不只是照着教程走。

| 决策 | 原因 | 我接受的代价 |
|----------|-----|--------------------------|
| 使用 **PostgreSQL + pgvector**，而非专用向量数据库（Pinecone、Weaviate） | 只需运维、备份一个数据库并保持一致性；它支持事务，而且 CRM 本来就需要 PostgreSQL | 专用向量数据库在百万级向量规模下扩展性更好。但对几百篇帮助文章来说那是杀鸡用牛刀——我也已把 HNSW 记录为未来的升级方向 |
| 使用 **FastAPI 后台任务 + Redis 轮询**，而非 Celery 或 Kafka | 简单得多——无需额外运行 broker 或 worker 进程，同样能让用户免于等待 | 后台任务运行在 API 进程内部，如果 pod 在任务执行中途重启，任务就会丢失。在当前规模下我接受这一点，并记录了迁移到 Kafka 的路径 |
| 使用 **`202` + 轮询**，而非 WebSocket 或 Server-Sent Events | 极其简单、无状态，能穿透任何代理或负载均衡器，而且很容易测试 | 轮询比长连接稍微"啰嗦"一些。对于客服场景可以接受，因为回复以秒计，而非毫秒 |
| **由 LLM 估算情感分数**，而非单独的情感分析模型 | 一次模型调用搞定一切，无需额外部署服务 | 专用情感模型会更精确。但对于*路由*判断（这个人是否不满？）来说，"够用"就真的够用了 |
| **Redis 为可选组件**，支持优雅降级 | 产品绝不应该仅仅因为缓存挂了就宕机 | Redis 不可用时，会失去异步模式和缓存（更慢、更贵）。在这里，韧性比极致速度更重要 |
| 用**严格的提示词 + 护栏**来杜绝幻觉 | 一个会编造答案的客服机器人还不如没有 | 智能体有时会把它*本可以*回答的问题升级出去。我选择"安全且诚实"，而不是"自信但出错" |
| **所有测试都使用 mock**（不依赖真实的数据库/Redis/OpenAI） | 测试快速、免费、结果确定，可在任何地方运行，包括 CI | mock 无法发现真实的集成问题。补充少量集成测试是合理的下一步 |

---

## 遇到的挑战与解决方案

这些是真实的"踩坑经历"——非常适合回答"讲一个你遇到的难题"这类问题。

1. **语义搜索漏掉了明显的匹配。**
   pgvector 的 IVFFlat 索引默认只扫描一个向量簇（`probes = 1`），因此大部分文章根本没有被考虑。*解决方案：* 每次搜索前执行 `SET LOCAL ivfflat.probes = 10`，让它扫描更多的簇，从而稳定地找到正确的文章。

2. **AI 回复的是总结，而不是实际答案。**
   模型有时会回复"我已经创建了工单并查看了你的问题"，而不是给出真正的帮助。*解决方案：* 在系统提示词中专门加入一段措辞强烈的说明，明确它的**最后一条消息会直接展示给客户**，必须是真正的答案。

3. **AI 试图编造答案。**
   *解决方案：* 硬性护栏——只依据知识库文章作答，用相似度阈值过滤弱匹配，并规定在无匹配时必须升级。

4. **回复对 WhatsApp 来说太长了。**
   正式的、多段落的邮件式回复不适合聊天应用。*解决方案：* 按渠道配置最大长度，并在 `send_response` 中自动截断。

5. **后台任务可能永远挂起。**
   *解决方案：* 处于"processing"状态超过 5 分钟的任务在被读取时会自动报告为失败，前端也有自己的 5 分钟超时和网络重试逻辑。

6. **Redis 是单点故障。**
   *解决方案：* 每次 Redis 调用都写成在客户端缺失时安全地空操作，并且在 Redis 宕机时 API 会自动回退到同步模式。

7. **在异步后台任务中追踪单个请求很困难。**
   *解决方案：* 用 `contextvars` 携带 correlation ID，将其附加到每一行 JSON 日志，并复用为任务 ID。

8. **同一个人在两个渠道上看起来像两个客户。**
   *解决方案：* 拆分 `customers` 和 `customer_identifiers` 两张表，并在 `find_or_create_customer` 中加入跨渠道关联步骤。

9. **Python 列表与 pgvector 的 `vector` 类型之间的转换。**
   *解决方案：* 在 `database/pool.py` 中实现一个自定义 asyncpg 类型 codec，在每个连接上完成 Python `list[float]` 与 pgvector 文本格式之间的相互转换。

---

## 未来改进

一份清晰的路线图能表明你理解"大规模生产环境"的真正含义。扩展方案记录在 [`docs/scaling-notes.md`](docs/scaling-notes.md) 中。

- **Gmail 与 WhatsApp 的真实外发投递**——入站消息已经由智能体处理；下一步是通过 Gmail API 和 Twilio 把回复发送出去（目前只有 Web 渠道实现了完整的往返闭环）。
- **用 Kafka 承载高写入负载**——将智能体处理迁移到持久化消息队列上，使任务在重启后不丢失，并让系统能应对突发的大流量（相关环境变量占位已经就绪）。
- **只读副本 + PgBouncer**——用于向大量用户提供其*各自*的数据（历史记录、工单列表），这类场景缓存帮不上忙。PgBouncer 负责连接池化，避免耗尽 PostgreSQL 的连接上限。
- **HNSW 向量索引**——随着知识库增长，用 HNSW 替换 IVFFlat，在大规模下实现更快、更准确的搜索。
- **流式回复**——将答案逐 token 流式推送到 Web 界面，而不是轮询最终结果。
- **每日情感报告**——自动汇总客户情绪和常见问题。
- **认证、限流与多租户**——让多家公司能够安全地共用一套部署。
- **反馈闭环**——从已解决的工单中学习，以改进未来的回答。

---

## 项目结构

```
ai-customer-support-agent/
├── agent/                          # AI 智能体（"大脑"）
│   ├── customer_success_agent.py   #   智能体定义 + run_agent()
│   ├── prompts.py                  #   系统提示词（规则手册 + 护栏）
│   ├── context.py                  #   共享上下文：数据库连接池 + OpenAI 客户端 + Redis
│   ├── cache.py                    #   Redis 缓存 + 后台任务存储
│   ├── __init__.py                 #   Correlation ID + 结构化 JSON 日志
│   └── tools/                      #   智能体的 11 只"手"
│       ├── customer.py             #     查找/创建/关联客户
│       ├── ticket.py               #     创建/更新/获取工单
│       ├── conversation.py         #     保存/获取消息
│       ├── knowledge.py            #     语义知识库搜索
│       ├── response.py             #     感知渠道的回复
│       ├── escalation.py           #     转交人工
│       └── metrics.py              #     记录处理结果
├── api/
│   └── main.py                     # FastAPI 接口 + 后台任务（轻量层）
├── web/                            # Next.js 16 前端
│   └── src/
│       ├── app/                    #   页面（含 /embed 可嵌入组件）
│       ├── components/             #   React 组件（表单、对话串、状态）
│       ├── hooks/                  #   轮询、冷却、健康检查、对话
│       └── lib/                    #   API 客户端 + 共享类型
├── database/
│   ├── pool.py                     # asyncpg 连接池 + pgvector codec
│   └── migrations/                 # 数据库 schema + 知识库种子数据
├── k8s/                            # Kubernetes 清单（deployment、service、HPA、探针）
├── tests/                          # 177 个后端测试（pytest）
├── docs/
│   ├── hackathon-spec.md           # 原始完整规格说明
│   └── scaling-notes.md            # 生产环境扩展指南
├── docker-compose.yml              # 一条命令启动的本地环境
└── Dockerfile                      # API 的多阶段构建
```

---

## 快速开始

### 使用 Docker 快速启动（最简单）

```bash
git clone https://github.com/jawwad-ali/ai-customer-support-agent.git
cd ai-customer-support-agent
cp .env.example .env   # 填入你的 OPENAI_API_KEY
docker compose up
```

后端 → `http://localhost:8000` | 前端 → `http://localhost:3000`

> [!NOTE]
> **本地环境说明：** 本地部署使用的是兼容 OpenAI 接口的服务端点，需在 `.env` 中配置 `OPENAI_BASE_URL`、`OPENAI_MODEL`、`EMBEDDING_MODEL` 和 `EMBEDDING_DIMENSIONS`。容器启动后，还必须执行以下命令为知识库导入种子数据：
>
> `docker compose exec api python -m database.migrations.002_seed_knowledge_base`
>
> 详细的启动、停止与配置说明请参见 [RUNNING.md](RUNNING.md)。

### 前置条件（手动安装）

- Python 3.12+
- Node.js 20+
- PostgreSQL 16+，并安装 [pgvector 扩展](https://github.com/pgvector/pgvector)
- Redis 7+
- [uv](https://docs.astral.sh/uv/)（Python 包管理器）

### 安装

```bash
# 克隆仓库
git clone https://github.com/jawwad-ali/ai-customer-support-agent.git
cd ai-customer-support-agent

# Python 环境
uv venv
source .venv/bin/activate        # Linux/Mac
# .venv\Scripts\activate         # Windows
uv pip install -e ".[dev]"

# 前端
cd web && npm install && cd ..

# 配置
cp .env.example .env
# 编辑 .env：DATABASE_URL、OPENAI_API_KEY、REDIS_URL

# 初始化数据库
psql $DATABASE_URL < database/migrations/001_initial_schema.sql
python -m database.migrations.002_seed_knowledge_base

# 启动 Redis
redis-server                     # Linux/Mac
# wsl sudo service redis-server start  # Windows

# 启动后端
uvicorn api.main:app --reload

# 启动前端（新开一个终端）
cd web && npm run dev
```

打开 `http://localhost:3000`——客服表单已就绪。

---

## 测试

**258 个自动化测试**——177 个后端测试（pytest）+ 81 个前端测试（Vitest + React Testing Library）。

```bash
# 后端（177 个测试）
pytest tests/ -v

# 前端（81 个测试）
cd web && npm test

# 后端测试并统计覆盖率
pytest tests/ --cov=agent --cov=api
```

测试理念是**模拟所有外部依赖**，让测试快速、免费且结果确定：

- **后端：** 用 `fakeredis` 模拟 Redis，用 `AsyncMock` 模拟数据库连接池和 OpenAI 客户端——不需要任何真实服务或 API 密钥。
- **前端：** 模拟 `fetch`，并使用 `vitest-axe` 自动检查无障碍访问。

---

## API 接口

| 方法 | 接口 | 说明 |
|--------|----------|-------------|
| `POST` | `/api/chat` | 提交一条客服消息（默认异步返回 `202`，加上 `?sync=true` 则返回 `200`） |
| `GET`  | `/api/jobs/{job_id}` | 轮询异步任务的结果 |
| `POST` | `/api/webhooks/gmail` | 接收 Gmail 入站消息 |
| `POST` | `/api/webhooks/whatsapp` | 接收 WhatsApp 入站消息 |
| `GET`  | `/api/tickets/{id}` | 获取工单详情 |
| `GET`  | `/api/customers/{id}/history` | 获取客户的完整历史记录 |
| `GET`  | `/health` | 基础健康检查 |
| `GET`  | `/health/live` | 存活探针（进程是否存活？） |
| `GET`  | `/health/ready` | 就绪探针（数据库和 Redis 是否已连接？） |

---

## 部署

### Docker

```bash
docker compose up       # 一次性启动 API + 前端 + PostgreSQL + Redis
```

### Kubernetes

可用于生产的清单位于 [`k8s/`](k8s/) 目录：

- Namespace、ConfigMap 和 Secret 清单（Secret 为空占位——真实的密钥需在部署时自行创建）。
- API、Web 前端、PostgreSQL 和 Redis 的 Deployment 与 Service。
- 为 API 配置的 Horizontal Pod Autoscaler（HPA）。
- 健康探针分别接入 `/health/live`（存活）和 `/health/ready`（就绪）。

生产环境扩展指南请参见 [`docs/scaling-notes.md`](docs/scaling-notes.md)。

---

## 面试讲解口述稿

当面试官说*"给我讲讲这个项目"*时，你可以用下面这段 2–3 分钟的叙述来回答：

> "这是一个 AI 客服智能体——基本上就是一名 7×24 小时在线的数字客服员工。它要解决的问题是：成长中的公司会在邮件、WhatsApp 和官网上反复收到同样的问题，人工回答又慢又贵，而普通的聊天机器人要么理解不了问题，要么胡编答案。
>
> 所以我用 OpenAI Agents SDK 构建了一个智能体。当消息从三个渠道中的任何一个进来时，由 FastAPI 接收。FastAPI 被刻意设计成一个*轻量*层——它只负责校验输入并把工作交给智能体。由于 AI 回复需要几秒钟，我会立即返回一个任务 ID，在后台执行处理，并把结果存入 Redis。前端轮询结果，这样用户永远不会对着一个卡住的界面干等。如果 Redis 宕机，系统会自动回退为直接返回答案——产品绝不会因为缓存故障而彻底不可用。
>
> 智能体遵循严格的工作流程：识别客户、创建工单、给情感打分，然后检索知识库。关键特性在于搜索是*语义*的——我把问题转换成 embedding，并在 PostgreSQL 中用 pgvector 按含义找到最接近的帮助文章。最重要的规则是，智能体只能依据这些文章中的事实作答。如果没有好的匹配，或者客户情绪激动，或者涉及退款、法律之类的问题，它就会升级给人工，而不是去猜。这正是它保持诚实的关键。
>
> 所有数据都存放在 PostgreSQL 中，它充当 CRM——客户、工单、对话、消息和帮助文章都在同一处。我选择 pgvector 而不是专用向量数据库，这样只需运维一套系统，因为文章数量不多。我刻意让异步层保持简单——用 FastAPI 后台任务加 Redis 轮询，而不是 Kafka——同时也记录了在需要扩展时迁移到 Kafka 和只读副本的路径。
>
> 项目在前后端共有 258 个测试，全部使用 mock，运行很快；并且提供 Docker 和 Kubernetes 部署支持，包括健康探针和自动扩缩容。"

然后停下来，让面试官就他们感兴趣的部分提问——上面的每一个论点，在本 README 中都有对应的章节作为支撑。

---

## 常见面试问题与参考回答

**问：什么是"语义搜索"？为什么不直接用关键词？**
答：关键词搜索只能匹配完全相同的词，所以"I can't log in"（我登录不了）找不到名为"Reset your password"（重置密码）的文章。语义搜索把文本转换成 embedding——一组能表达含义的数字——再按*含义*找到最接近的匹配。我使用的是 OpenAI 的 `text-embedding-3-small` 和 pgvector 的余弦相似度。

**问：你如何防止 AI 产生幻觉（编造内容）？**
答：分三层。第一，系统提示词禁止依据知识库文章以外的任何内容作答。第二，搜索设置了相似度阈值，弱匹配会被过滤掉。第三，如果没有任何好的匹配，智能体必须升级给人工，而不是去猜。

**问：为什么 API 是异步的？请详细讲讲。**
答：AI 回复需要好几秒，我不想一直占着 HTTP 连接。所以 `POST /api/chat` 会立即返回 `202 Accepted` 和一个任务 ID，智能体在后台任务中运行，结果写入 Redis，前端轮询 `GET /api/jobs/{id}` 直到完成。另外还有一个用于测试的同步模式，并且在 Redis 不可用时会自动回退到同步模式。

**问：为什么用 PostgreSQL + pgvector，而不是 Pinecone 这样的向量数据库？**
答：CRM 数据本来就需要 PostgreSQL，而 pgvector 让我能在同一个数据库里做向量检索——只需运维、备份一套系统并保持一致性，还能享受完整的事务支持。专用向量数据库在超大规模下更有优势，但对于几百篇帮助文章来说，那是不必要的复杂度。我也把 HNSW 索引记录为知识库增长后的升级路径。

**问：如果 Redis 宕机会怎样？**
答：不会出致命问题。每个缓存和任务函数都写成在 Redis 客户端缺失时安全地什么也不做，API 也会自动切换到同步模式。你会失去异步行为和缓存——因此会更慢、成本略高——但产品仍能继续为客户提供服务。

**问：如何处理同一个客户在不同渠道上的情况？**
答：我把 `customers` 表与存放邮箱和手机号的 `customer_identifiers` 表分开。当某人出现在新渠道上时，智能体可以把新标识关联到现有客户，这样其所有历史记录都保存在同一份档案中。

**问：最难的 bug 是什么？**
答：语义搜索悄无声息地漏掉了明显的匹配。原因是 pgvector 的 IVFFlat 索引默认只扫描一个向量簇，导致大部分文章根本没被考虑。修复方法是在每次查询时设置 `ivfflat.probes = 10`，让它扫描更多的簇。这件事让我认识到，向量索引是在用准确率换速度，必须显式地进行调优。

**问：你怎么知道它能正常工作？是如何测试的？**
答：258 个自动化测试——177 个后端、81 个前端。它们模拟了所有外部服务（Redis、数据库、OpenAI），因此运行快速、免费且结果确定，并且每次推送都会在 CI 中运行。前端测试甚至包含了自动化的无障碍检查。

**问：下一步你会做什么？还缺什么？**
答：最大的缺口是把 Gmail 和 WhatsApp 的*外发*投递接入真实的 Gmail 和 Twilio API——入站消息已经能被完整处理，但目前只有 Web 渠道实现了回复的完整往返。在那之后：用 Kafka 实现可大规模扩展的持久化后台处理，用只读副本加 PgBouncer 服务按用户划分的数据，以及在界面中支持流式回复。

---

## 贡献

欢迎贡献——环境搭建、代码风格和 PR 流程请参见 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

如果这个项目对你有帮助，欢迎点个 **star**——这也能让更多人发现它。

## 许可证

基于 MIT 许可证发布——详情请参见 [LICENSE](LICENSE)。
