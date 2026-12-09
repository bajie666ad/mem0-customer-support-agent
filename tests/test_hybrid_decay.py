"""Verification suite for Sprint 3: RRF Hybrid Search + Exponential Time Decay.

Usage inside the API container:
    docker cp tests/test_hybrid_decay.py ai-customer-support-agent-api-1:/tmp/test_hybrid_decay.py
    docker exec -e PYTHONPATH=/app ai-customer-support-agent-api-1 python /tmp/test_hybrid_decay.py
"""

from __future__ import annotations

import asyncio
import math
import os
import statistics
import time
from datetime import datetime, timedelta, timezone

import asyncpg
from openai import AsyncOpenAI

from agent.embeddings import create_embeddings
from agent.memory import _vec_literal, compute_decay_weight, search_memories

DATABASE_URL = os.environ["DATABASE_URL"]
RUN_ID = str(int(time.time()))


async def _create_temp_customer(pool: asyncpg.Pool, email: str) -> str:
    async with pool.acquire() as conn:
        cid = await conn.fetchval("INSERT INTO customers (name) VALUES ($1) RETURNING id", "Sprint3 Test")
        await conn.execute(
            "INSERT INTO customer_identifiers (customer_id, identifier_type, identifier_value, channel) "
            "VALUES ($1, 'email', $2, 'web')",
            cid,
            email,
        )
    return str(cid)


def test_1_decay_math() -> None:
    now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    w_fresh = compute_decay_weight(now, "history", now=now)
    w_30d = compute_decay_weight(now - timedelta(days=30), "history", now=now)
    w_90d_hist = compute_decay_weight(now - timedelta(days=90), "history", now=now)
    w_90d_env = compute_decay_weight(now - timedelta(days=90), "environment", now=now)

    assert math.isclose(w_fresh, 1.0, rel_tol=1e-4)
    assert math.isclose(w_30d, 0.5, rel_tol=1e-4)
    assert math.isclose(w_90d_hist, 0.125, rel_tol=1e-4)
    assert math.isclose(w_90d_env, 0.5, rel_tol=1e-4)
    print(
        f"[PASS] 1. 时间衰减数学验证: fresh={w_fresh:.3f}, 30d_history={w_30d:.3f}, "
        f"90d_history={w_90d_hist:.3f}, 90d_env={w_90d_env:.3f}"
    )


async def test_2_rrf_exact_code_recall(pool: asyncpg.Pool, client: AsyncOpenAI) -> str:
    email = f"sprint3-rrf-{RUN_ID}@example.com"
    cust_id = await _create_temp_customer(pool, email)

    memories = [
        ("使用 MacBook Pro 客户端", "environment"),
        ("偏好顺丰快递寄送发票", "preference"),
        ("企业版 50 人团队", "environment"),
        ("曾遇到登录回调报错 ERR_SSO_4091（Kanbix-Cli-v2.4）", "history"),
        ("偏好中文邮件沟通", "preference"),
    ]
    vecs = await create_embeddings(client, [m[0] for m in memories])
    async with pool.acquire() as conn:
        for (text, cat), vec in zip(memories, vecs):
            await conn.execute(
                f"INSERT INTO customer_memories (customer_id, memory, category, embedding, source_channel) "
                f"VALUES ($1, $2, $3, {_vec_literal(vec)}::vector, 'web')",
                cust_id,
                text,
                cat,
            )

    results = await search_memories(pool, client, cust_id, "ERR_SSO_4091", top_k=5)
    assert len(results) >= 1, "Expected RRF results for ERR_SSO_4091"
    assert "ERR_SSO_4091" in results[0]["memory"], f"Expected ERR_SSO_4091 ranked #1, got {results[0]}"
    print(
        f"[PASS] 2. RRF 专有名词/错误码召回: #1='{results[0]['memory']}' "
        f"(rrf={results[0]['rrf_score']}, final={results[0]['final_score']})"
    )
    return cust_id


async def test_3_decay_ranking(pool: asyncpg.Pool, client: AsyncOpenAI) -> None:
    email = f"sprint3-decay-{RUN_ID}@example.com"
    cust_id = await _create_temp_customer(pool, email)

    old_text = "早期曾反馈过报表导出偶尔超时"
    fresh_text = "本周刚刚反馈过报表导出严重超时"
    vecs = await create_embeddings(client, [old_text, fresh_text])
    now = datetime.now(timezone.utc)

    async with pool.acquire() as conn:
        await conn.execute(
            f"INSERT INTO customer_memories (customer_id, memory, category, embedding, source_channel, updated_at) "
            f"VALUES ($1, $2, 'history', {_vec_literal(vecs[0])}::vector, 'web', $3)",
            cust_id,
            old_text,
            now - timedelta(days=90),
        )
        await conn.execute(
            f"INSERT INTO customer_memories (customer_id, memory, category, embedding, source_channel, updated_at) "
            f"VALUES ($1, $2, 'history', {_vec_literal(vecs[1])}::vector, 'web', $3)",
            cust_id,
            fresh_text,
            now,
        )

    results = await search_memories(pool, client, cust_id, "报表导出超时", top_k=2)
    assert len(results) == 2
    assert results[0]["memory"] == fresh_text, f"Expected fresh memory #1, got {results}"
    assert results[0]["decay_weight"] > 0.99 and results[1]["decay_weight"] < 0.15
    print(
        f"[PASS] 3. 时间衰减排序验证: #1='{results[0]['memory']}' (decay={results[0]['decay_weight']}) > "
        f"#2='{results[1]['memory']}' (decay={results[1]['decay_weight']})"
    )


async def test_4_hybrid_latency(pool: asyncpg.Pool, client: AsyncOpenAI, cust_id: str) -> None:
    times_ms: list[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        await search_memories(pool, client, cust_id, "ERR_SSO_4091 MacBook", top_k=5)
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    times_ms.sort()
    p50 = times_ms[len(times_ms) // 2]
    p95 = times_ms[min(len(times_ms) - 1, int(round(0.95 * (len(times_ms) - 1))))]
    print(
        f"[PASS] 4. 混合检索+衰减延迟 (10次): avg={statistics.mean(times_ms):.1f}ms, "
        f"p50={p50:.1f}ms, p95={p95:.1f}ms"
    )


async def cleanup(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT customer_id FROM customer_identifiers WHERE identifier_value LIKE $1",
            f"sprint3-%-{RUN_ID}@example.com",
        )
        ids = [r["customer_id"] for r in rows]
        if ids:
            await conn.execute("DELETE FROM customers WHERE id = ANY($1::uuid[])", ids)


async def main() -> None:
    test_1_decay_math()
    pool = await asyncpg.create_pool(DATABASE_URL)
    client = AsyncOpenAI()
    try:
        cust_id = await test_2_rrf_exact_code_recall(pool, client)
        await test_3_decay_ranking(pool, client)
        await test_4_hybrid_latency(pool, client, cust_id)
    finally:
        await cleanup(pool)
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
