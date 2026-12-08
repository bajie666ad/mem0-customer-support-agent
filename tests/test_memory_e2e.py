"""End-to-end verification suite for the dual-layer memory system (Mem0 + pgvector).

Runs directly inside the API container (or any environment with DB + API access):
    Get-Content tests/test_memory_e2e.py -Raw | docker exec -i ai-customer-support-agent-api-1 python -
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request

import asyncpg
from openai import AsyncOpenAI

from agent.memory import search_memories

API_BASE = os.environ.get("E2E_API_BASE", "http://localhost:8000")
DATABASE_URL = os.environ["DATABASE_URL"]
RUN_ID = str(int(time.time()))


def _http_json(method: str, path: str, body: dict | None = None, timeout: int = 120) -> tuple[int, dict]:
    url = f"{API_BASE}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


async def _wait_for_memories(
    conn: asyncpg.Connection,
    email: str,
    min_count: int,
    timeout_s: float = 20.0,
) -> list[asyncpg.Record]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rows = await conn.fetch(
            "SELECT cm.id, cm.category, cm.memory, cm.updated_at "
            "FROM customer_memories cm "
            "JOIN customer_identifiers ci ON ci.customer_id = cm.customer_id "
            "WHERE ci.identifier_value = $1 "
            "ORDER BY cm.updated_at DESC",
            email,
        )
        if len(rows) >= min_count:
            return rows
        await asyncio.sleep(1.5)
    return await conn.fetch(
        "SELECT cm.id, cm.category, cm.memory, cm.updated_at "
        "FROM customer_memories cm "
        "JOIN customer_identifiers ci ON ci.customer_id = cm.customer_id "
        "WHERE ci.identifier_value = $1 "
        "ORDER BY cm.updated_at DESC",
        email,
    )


async def test_1_chitchat_gate(conn: asyncpg.Connection) -> None:
    email = f"e2e-chitchat-{RUN_ID}@example.com"
    for msg in ("你好", "在吗", "谢谢哈"):
        status, _ = _http_json("POST", "/api/chat?sync=true", {"email": email, "message": msg, "channel": "web"})
        assert status == 200, f"Expected 200, got {status}"
    await asyncio.sleep(6)
    rows = await _wait_for_memories(conn, email, min_count=1, timeout_s=3.0)
    assert len(rows) == 0, f"Expected 0 memories for chitchat, got {len(rows)}: {[dict(r) for r in rows]}"
    print(f"[PASS] 1. 寒暄门控测试: 3 轮寒暄后 customer_memories 新增 {len(rows)} 条")


async def test_2_add_and_update(conn: asyncpg.Connection) -> str:
    email = f"e2e-update-{RUN_ID}@example.com"
    status, _ = _http_json(
        "POST",
        "/api/chat?sync=true",
        {"email": email, "message": "我平时用 Windows 电脑，比较习惯顺丰发货。", "channel": "web"},
    )
    assert status == 200
    rows_r1 = await _wait_for_memories(conn, email, min_count=2, timeout_s=20.0)
    assert len(rows_r1) >= 2, f"Expected >=2 memories after round 1, got {len(rows_r1)}"

    # Round 2: contradict Windows -> MacBook (poll until background UPDATE lands)
    status, _ = _http_json(
        "POST",
        "/api/chat?sync=true",
        {"email": email, "message": "我最近换 MacBook 了，以后别给我推 Windows 教程了。", "channel": "web"},
    )
    assert status == 200
    deadline = time.monotonic() + 20.0
    env_memories: list[str] = []
    while time.monotonic() < deadline:
        rows_r2 = await conn.fetch(
            "SELECT cm.id, cm.category, cm.memory FROM customer_memories cm "
            "JOIN customer_identifiers ci ON ci.customer_id = cm.customer_id "
            "WHERE ci.identifier_value = $1",
            email,
        )
        env_memories = [r["memory"] for r in rows_r2 if r["category"] == "environment"]
        if any("Mac" in m for m in env_memories):
            break
        await asyncio.sleep(1.5)
    assert any("Mac" in m for m in env_memories), f"Expected MacBook in environment memories, got {env_memories}"
    assert len(env_memories) == 1, f"Expected single reconciled environment memory, got {env_memories}"
    print(f"[PASS] 2. 记忆提取与冲突更新 (ADD -> UPDATE): 第1轮 {len(rows_r1)} 条 -> 第2轮 environment 收敛为 {env_memories}")
    return email


async def test_3_risk_pinning_with_pool(pool: asyncpg.Pool, openai_client: AsyncOpenAI) -> None:
    email = f"e2e-risk-{RUN_ID}@example.com"
    status, _ = _http_json(
        "POST",
        "/api/chat?sync=true",
        {"email": email, "message": "上次包装破损太严重了，我要投诉并转接人工客服！", "channel": "web"},
    )
    assert status == 200
    async with pool.acquire() as conn:
        rows = await _wait_for_memories(conn, email, min_count=1, timeout_s=20.0)
        assert any(r["category"] == "risk" for r in rows), f"Expected a risk memory, got {[dict(r) for r in rows]}"
        cust_id = await conn.fetchval(
            "SELECT customer_id FROM customer_identifiers WHERE identifier_value = $1",
            email,
        )

    recalled = await search_memories(pool, openai_client, str(cust_id), "会员价格")
    assert any(m["category"] == "risk" for m in recalled), f"Risk memory was not pinned! recalled={recalled}"

    status, resp = _http_json(
        "POST",
        "/api/chat?sync=true",
        {"email": email, "message": "你们新款会员多少钱？", "channel": "web"},
    )
    assert status == 200
    print(f"[PASS] 3. 跨工单风险置顶测试: 无关提问仍召回 risk 记忆；回复预览: {resp['response'][:80].replace(chr(10), ' ')}...")


def test_4_admin_delete_correction(email: str) -> None:
    encoded = urllib.parse.quote(email)
    status, data = _http_json("GET", f"/api/memories?email={encoded}")
    assert status == 200 and len(data["memories"]) >= 1, f"Expected memories for {email}"
    target_id = data["memories"][0]["id"]
    before_count = len(data["memories"])

    status, del_resp = _http_json("DELETE", f"/api/memories/{target_id}")
    assert status == 200 and del_resp.get("deleted") is True

    status, after_data = _http_json("GET", f"/api/memories?email={encoded}")
    assert status == 200 and len(after_data["memories"]) == before_count - 1
    assert all(m["id"] != target_id for m in after_data["memories"])
    print(f"[PASS] 4. 内部工作台纠偏闭环: 删除记忆 {target_id[:8]}... 后剩余 {len(after_data['memories'])} 条")


async def test_5_latency_baseline(pool: asyncpg.Pool, openai_client: AsyncOpenAI, email: str) -> None:
    async with pool.acquire() as conn:
        cust_id = await conn.fetchval(
            "SELECT customer_id FROM customer_identifiers WHERE identifier_value = $1",
            email,
        )
        msg_before = await conn.fetchval(
            "SELECT count(*) FROM messages m JOIN conversations c ON c.id = m.conversation_id WHERE c.customer_id = $1",
            cust_id,
        )

    # Measure vector search latency directly (10 iterations)
    vec_times_ms: list[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        await search_memories(pool, openai_client, str(cust_id), "shipping preference and OS")
        vec_times_ms.append((time.perf_counter() - t0) * 1000.0)

    # Measure end-to-end POST /api/chat?sync=true latency (10 iterations)
    e2e_times_s: list[float] = []
    for i in range(10):
        t0 = time.perf_counter()
        status, _ = _http_json(
            "POST",
            "/api/chat?sync=true",
            {"email": email, "message": f"How do I reset my password? (bench #{i + 1})", "channel": "web"},
        )
        assert status == 200
        e2e_times_s.append(time.perf_counter() - t0)

    async with pool.acquire() as conn:
        msg_after = await conn.fetchval(
            "SELECT count(*) FROM messages m JOIN conversations c ON c.id = m.conversation_id WHERE c.customer_id = $1",
            cust_id,
        )
    added_msgs = msg_after - msg_before
    assert added_msgs == 20, f"Expected exactly 20 messages (10 inbound + 10 outbound), got {added_msgs}"

    print(
        f"[PASS] 5. 性能与延迟基线 (10次): "
        f"search_memories 向量检索平均 {statistics.mean(vec_times_ms):.1f}ms "
        f"(min {min(vec_times_ms):.1f}ms / max {max(vec_times_ms):.1f}ms); "
        f"端到端 /api/chat 平均 {statistics.mean(e2e_times_s):.2f}s "
        f"(min {min(e2e_times_s):.2f}s / max {max(e2e_times_s):.2f}s); "
        f"新增消息 {added_msgs} 条 (无重复落库)"
    )


async def cleanup(pool: asyncpg.Pool) -> None:
    prefix = "e2e-%@example.com"
    async with pool.acquire() as conn:
        cust_ids = await conn.fetch(
            "SELECT DISTINCT customer_id FROM customer_identifiers WHERE identifier_value LIKE $1",
            prefix,
        )
        ids = [r["customer_id"] for r in cust_ids]
        if ids:
            await conn.execute("DELETE FROM agent_metrics WHERE customer_id = ANY($1::uuid[])", ids)
            await conn.execute("DELETE FROM customers WHERE id = ANY($1::uuid[])", ids)


async def main() -> None:
    pool = await asyncpg.create_pool(DATABASE_URL)
    openai_client = AsyncOpenAI()
    try:
        async with pool.acquire() as conn:
            await test_1_chitchat_gate(conn)
            update_email = await test_2_add_and_update(conn)
        await test_3_risk_pinning_with_pool(pool, openai_client)
        test_4_admin_delete_correction(update_email)
        await test_5_latency_baseline(pool, openai_client, update_email)
    finally:
        await cleanup(pool)
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
