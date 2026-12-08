# 本地启停指南

所有服务都通过 Docker Compose 运行，在项目根目录（`d:\project_find_job\ai-customer-support-agent`）执行以下命令。

## 服务一览

| 服务 | 本机地址 | 说明 |
|---|---|---|
| 前端 (Next.js) | http://localhost:3000 | 客服表单页面 |
| API (FastAPI) | http://localhost:8001 | 接口文档：http://localhost:8001/docs |
| PostgreSQL + pgvector | localhost:5433 | 库名 `crm`，用户/密码 `postgres` / `postgres` |
| Redis | localhost:6380 | 缓存 + 异步任务存储 |

端口在 `.env` 中配置（`API_PORT`、`POSTGRES_PORT`、`REDIS_PORT`）。

## 启动

```powershell
# 启动全部服务（后台运行）
docker compose up -d

# 修改了代码或 Dockerfile 后，重新构建再启动
docker compose up -d --build

# 只重建某个服务，例如改了 agent/ 或 api/ 代码
docker compose up -d --build api
```

> [!NOTE]
> 修改 `.env` 后，需要重建容器才能生效：`docker compose up -d api`（容器会自动重新创建）。

## 停止

```powershell
# 停止并删除容器（数据保留在 volume 中）
docker compose down

# 只暂停，不删除容器
docker compose stop

# 恢复暂停的容器
docker compose start
```

> [!CAUTION]
> `docker compose down -v` 会**删除数据库和 Redis 的全部数据**（包括知识库），删除后需要按下面的"首次初始化"重新导入。

## 查看状态与日志

```powershell
docker compose ps                 # 查看各服务状态（应全部为 healthy）
docker compose logs -f api        # 实时查看 API 日志
docker compose logs --tail 50 web # 查看前端最近 50 行日志
curl.exe http://localhost:8001/health   # 健康检查，返回 {"status":"ok"}
```

## 首次初始化 / 数据清空后

数据库表结构在 PostgreSQL 首次启动时会自动创建，**知识库需要手动导入一次**（会调用向量模型生成 embedding）：

```powershell
docker compose exec api python -m database.migrations.002_seed_knowledge_base
```

验证导入结果（应为 18 条）：

```powershell
docker compose exec postgres psql -U postgres -d crm -c "select count(*), count(embedding) from knowledge_base;"
```

## 快速测试对话

```powershell
# 同步模式（直接返回回答，约 20 秒）
curl.exe -X POST "http://localhost:8001/api/chat?sync=true" -H "Content-Type: application/json" -d '{\"message\":\"How do I enable 2FA?\",\"email\":\"test@example.com\",\"channel\":\"web\"}'

# 异步模式：先拿 job_id，再轮询结果
curl.exe -X POST "http://localhost:8001/api/chat" -H "Content-Type: application/json" -d '{\"message\":\"How do I enable 2FA?\",\"email\":\"test@example.com\",\"channel\":\"web\"}'
curl.exe http://localhost:8001/api/jobs/<job_id>
```

> [!TIP]
> PowerShell 对 JSON 引号的处理比较特殊，若请求报 "Invalid JSON"，可把请求体写入文件，用 `--data-binary "@body.json"` 发送，或直接在 http://localhost:8001/docs 页面上测试。

## 模型配置（`.env`）

| 变量 | 当前值 | 说明 |
|---|---|---|
| `OPENAI_BASE_URL` | `https://api.example.com/v1` | OpenAI 兼容接口（填入你的实际网关地址） |
| `OPENAI_MODEL` | `DeepSeek-V4.1-Flash` | 对话模型，名称区分大小写 |
| `EMBEDDING_MODEL` | `Qwen3-Embedding` | 向量模型 |
| `EMBEDDING_DIMENSIONS` | `1024` | 向量维度（自动补零到数据库的 1536 维） |

> [!WARNING]
> 更换向量模型或维度后，已有的知识库向量将不再匹配，需要清空 `knowledge_base` 表后重新导入。
