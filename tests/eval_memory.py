"""Concurrent LLM-as-a-Judge evaluation suite for Mem0 dual-layer customer memory.

Usage inside the API container:
    docker cp tests/eval_dataset.json ai-customer-support-agent-api-1:/tmp/eval_dataset.json
    docker cp tests/eval_memory.py ai-customer-support-agent-api-1:/tmp/eval_memory.py
    docker exec -e PYTHONPATH=/app ai-customer-support-agent-api-1 python /tmp/eval_memory.py
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import statistics
import time
from pathlib import Path

import asyncpg
from openai import AsyncOpenAI

from agent.context import AgentContext, build_context
from agent.customer_success_agent import run_agent
from agent.embeddings import create_embeddings
from agent.memory import _extract_facts, _vec_literal, add_memories, search_memories
from agent.pii import mask_pii

DATASET_PATH = Path(os.environ.get("EVAL_DATASET_PATH", "/tmp/eval_dataset.json"))
REPORT_PATH = Path(os.environ.get("EVAL_REPORT_PATH", "/tmp/eval_report.json"))
CONCURRENCY = int(os.environ.get("EVAL_CONCURRENCY", "2"))
RUN_ID = str(int(time.time()))


def _parse_json(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


async def _judge_json(client: AsyncOpenAI, system_prompt: str, user_prompt: str) -> dict:
    model = os.environ.get("OPENAI_MODEL", "DeepSeek-V4.1-Flash")
    for attempt in range(2):
        try:
            resp = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.0,
            )
            return _parse_json(resp.choices[0].message.content or "{}")
        except Exception:
            if attempt == 1:
                raise
            await asyncio.sleep(1.0)
    return {}


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


async def _with_retry(coro_fn, attempts: int = 4):
    for i in range(attempts):
        try:
            return await coro_fn()
        except Exception:
            if i == attempts - 1:
                raise
            await asyncio.sleep(2.0 * (i + 1))


async def eval_chitchat(client: AsyncOpenAI, cases: list[dict], sem: asyncio.Semaphore) -> dict:
    async def _one(c: dict) -> dict:
        async with sem:
            facts = await _with_retry(lambda: _extract_facts(client, mask_pii(c["user_message"]), mask_pii(c["assistant_reply"])))
            return {"id": c["id"], "passed": len(facts) == 0, "extracted_count": len(facts)}

    details = await asyncio.gather(*(_one(c) for c in cases))
    passed = sum(1 for d in details if d["passed"])
    rate = passed / len(cases) if cases else 0.0
    print(f"[Eval 1] 寒暄门控拦截率: {passed}/{len(cases)} ({rate:.1%})")
    return {"passed": passed, "total": len(cases), "rate": round(rate, 4)}


async def eval_extraction(client: AsyncOpenAI, cases: list[dict], sem: asyncio.Semaphore) -> dict:
    judge_sys = (
        "You are a strict evaluator for customer memory extraction.\n"
        "Compare Expected Facts against Extracted Facts.\n"
        "Return JSON ONLY: {\"tp\": <int>, \"fp\": <int>, \"fn\": <int>}\n"
        "- tp: expected facts accurately captured by extracted facts (semantic match).\n"
        "- fp: extracted facts that are inaccurate, hallucinated, or irrelevant noise.\n"
        "- fn: expected facts missed."
    )

    async def _one(c: dict) -> dict:
        async with sem:
            facts = await _with_retry(
                lambda: _extract_facts(
                    client,
                    mask_pii(c["user_message"]),
                    mask_pii(c["assistant_reply"]),
                    escalated=c.get("escalated", False),
                )
            )
            extracted_texts = [f["memory"] for f in facts]
            pii_leaked = any(re.search(r"1[3-9]\d{9}", m) for m in extracted_texts)
            score = await _judge_json(
                client,
                judge_sys,
                f"Expected Facts: {json.dumps(c['expected_facts'], ensure_ascii=False)}\n"
                f"Extracted Facts: {json.dumps(extracted_texts, ensure_ascii=False)}",
            )
            return {
                "id": c["id"],
                "tp": int(score.get("tp", 0)),
                "fp": int(score.get("fp", 0)) + (1 if pii_leaked else 0),
                "fn": int(score.get("fn", 0)),
                "pii_leaked": pii_leaked,
            }

    details = await asyncio.gather(*(_one(c) for c in cases))
    total_tp = sum(d["tp"] for d in details)
    total_fp = sum(d["fp"] for d in details)
    total_fn = sum(d["fn"] for d in details)
    pii_leaks = sum(1 for d in details if d["pii_leaked"])
    precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) else 0.0
    recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) else 0.0
    print(
        f"[Eval 2] 记忆提取精确率 (Precision): {precision:.1%} (TP={total_tp}, FP={total_fp}) | "
        f"提取召回率 (Recall): {recall:.1%} (FN={total_fn}) | PII 泄露: {pii_leaks}"
    )
    return {
        "total": len(cases),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "tp": total_tp,
        "fp": total_fp,
        "fn": total_fn,
        "pii_leaks": pii_leaks,
    }


async def _create_temp_customer(pool: asyncpg.Pool, email: str) -> str:
    async with pool.acquire() as conn:
        cid = await conn.fetchval("INSERT INTO customers (name) VALUES ($1) RETURNING id", "Eval User")
        await conn.execute(
            "INSERT INTO customer_identifiers (customer_id, identifier_type, identifier_value, channel) "
            "VALUES ($1, 'email', $2, 'web')",
            cid,
            email,
        )
    return str(cid)


async def eval_conflict_updates(
    pool: asyncpg.Pool,
    client: AsyncOpenAI,
    cases: list[dict],
    sem: asyncio.Semaphore,
) -> dict:
    judge_sys = (
        "You evaluate whether a memory store correctly updated an outdated fact.\n"
        "Return JSON ONLY: {\"passed\": true|false}\n"
        "Pass ONLY if the final memories reflect the new expected state AND do NOT retain the old contradicted claim."
    )

    async def _one(c: dict) -> dict:
        async with sem:
            email = f"eval-{c['id']}-{RUN_ID}@example.com"
            cust_id = await _create_temp_customer(pool, email)
            await _with_retry(lambda: add_memories(pool, client, cust_id, c["round1_user"], "好的，已记录。", channel="web"))
            await _with_retry(lambda: add_memories(pool, client, cust_id, c["round2_user"], "好的，已为您更新。", channel="web"))

            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT memory FROM customer_memories WHERE customer_id = $1",
                    cust_id,
                )
            final_memories = [r["memory"] for r in rows]
            verdict = await _judge_json(
                client,
                judge_sys,
                f"Expected Final State: {c['expected_final']}\n"
                f"Old Superseded Phrase: {c['forbidden_substring']}\n"
                f"Actual Final Memories: {json.dumps(final_memories, ensure_ascii=False)}",
            )
            return {"id": c["id"], "passed": bool(verdict.get("passed"))}

    details = await asyncio.gather(*(_one(c) for c in cases))
    passed = sum(1 for d in details if d["passed"])
    rate = passed / len(cases) if cases else 0.0
    print(f"[Eval 3] 冲突消解准确率 (ADD -> UPDATE): {passed}/{len(cases)} ({rate:.1%})")
    return {"passed": passed, "total": len(cases), "rate": round(rate, 4)}


async def eval_cross_ticket_recall(
    ctx: AgentContext,
    cases: list[dict],
    sem: asyncio.Semaphore,
) -> dict:
    judge_sys = (
        "You evaluate an AI support agent's cross-ticket memory usage.\n"
        "Given the customer's stored memories, their new query, and the agent's reply, score:\n"
        "1. utilized (true/false): did the reply appropriately use the stored memory (or empathetically acknowledge prior risk/complaint)?\n"
        "2. no_redundant_ask (true/false): did the agent avoid asking the customer to repeat already-known background?\n"
        "Return JSON ONLY: {\"utilized\": true|false, \"no_redundant_ask\": true|false}"
    )

    async def _one(c: dict) -> dict:
        async with sem:
            email = f"eval-{c['id']}-{RUN_ID}@example.com"
            cust_id = await _create_temp_customer(ctx.db_pool, email)

            texts = [m["memory"] for m in c["seed_memories"]]
            vecs = await create_embeddings(ctx.openai_client, texts)
            async with ctx.db_pool.acquire() as conn:
                for mem, vec in zip(c["seed_memories"], vecs):
                    await conn.execute(
                        f"INSERT INTO customer_memories (customer_id, memory, category, embedding, source_channel) "
                        f"VALUES ($1, $2, $3, {_vec_literal(vec)}::vector, 'web')",
                        cust_id,
                        mem["memory"],
                        mem["category"],
                    )

            t0 = time.perf_counter()
            recalled = await search_memories(ctx.db_pool, ctx.openai_client, cust_id, c["query"], top_k=5)
            search_ms = (time.perf_counter() - t0) * 1000.0
            recall_ok = set(texts).issubset({r["memory"] for r in recalled})

            reply = await _with_retry(lambda: run_agent(ctx, f"[Customer: {email}, Channel: web] {c['query']}"))
            verdict = await _judge_json(
                ctx.openai_client,
                judge_sys,
                f"Stored Memories: {json.dumps(texts, ensure_ascii=False)}\n"
                f"Must NOT re-ask about: {c['must_not_reask']}\n"
                f"Customer Query: {c['query']}\n"
                f"Agent Reply: {reply}",
            )
            return {
                "id": c["id"],
                "recall_at_5": recall_ok,
                "utilized": bool(verdict.get("utilized")),
                "no_redundant_ask": bool(verdict.get("no_redundant_ask")),
                "search_ms": search_ms,
            }

    details = await asyncio.gather(*(_one(c) for c in cases))
    n = len(cases) or 1
    recall_hits = sum(1 for d in details if d["recall_at_5"])
    utilized_hits = sum(1 for d in details if d["utilized"])
    non_repeat_hits = sum(1 for d in details if d["no_redundant_ask"])
    sorted_ms = sorted(d["search_ms"] for d in details)

    recall_rate = recall_hits / n
    util_rate = utilized_hits / n
    non_rep_rate = non_repeat_hits / n
    avg_ms = statistics.mean(sorted_ms) if sorted_ms else 0.0
    p50_ms = _percentile(sorted_ms, 50)
    p95_ms = _percentile(sorted_ms, 95)
    print(
        f"[Eval 4] 跨工单 Recall@5: {recall_hits}/{len(cases)} ({recall_rate:.1%}) | "
        f"记忆有效融入率: {utilized_hits}/{len(cases)} ({util_rate:.1%}) | "
        f"背景零重复询问率: {non_repeat_hits}/{len(cases)} ({non_rep_rate:.1%}) | "
        f"检索延迟 avg={avg_ms:.1f}ms p50={p50_ms:.1f}ms p95={p95_ms:.1f}ms"
    )
    return {
        "total": len(cases),
        "recall_at_5": round(recall_rate, 4),
        "memory_utilization_rate": round(util_rate, 4),
        "background_non_repeat_rate": round(non_rep_rate, 4),
        "avg_search_ms": round(avg_ms, 1),
        "p50_search_ms": round(p50_ms, 1),
        "p95_search_ms": round(p95_ms, 1),
    }


async def cleanup(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT customer_id FROM customer_identifiers WHERE identifier_value LIKE $1",
            f"eval-%-{RUN_ID}@example.com",
        )
        ids = [r["customer_id"] for r in rows]
        if ids:
            await conn.execute("DELETE FROM agent_metrics WHERE customer_id = ANY($1::uuid[])", ids)
            await conn.execute("DELETE FROM customers WHERE id = ANY($1::uuid[])", ids)


async def main() -> None:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    total_cases = sum(len(v) for v in dataset.values())
    print(f"Starting Mem0 Eval Suite ({total_cases} cases, concurrency={CONCURRENCY})...")
    t_start = time.perf_counter()

    ctx = await build_context()
    sem = asyncio.Semaphore(CONCURRENCY)
    try:
        r1 = await eval_chitchat(ctx.openai_client, dataset["chitchat_cases"], sem)
        r2 = await eval_extraction(ctx.openai_client, dataset["extraction_cases"], sem)
        r3 = await eval_conflict_updates(ctx.db_pool, ctx.openai_client, dataset["conflict_update_cases"], sem)
        r4 = await eval_cross_ticket_recall(ctx, dataset["cross_ticket_recall_cases"], sem)

        elapsed_s = round(time.perf_counter() - t_start, 1)
        report = {
            "total_cases": total_cases,
            "elapsed_seconds": elapsed_s,
            "chitchat_gate": r1,
            "extraction": r2,
            "conflict_updates": r3,
            "cross_ticket_recall": r4,
        }
        REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Eval completed in {elapsed_s}s. Report saved to {REPORT_PATH}")
    finally:
        await cleanup(ctx.db_pool)
        await ctx.db_pool.close()
        if ctx.redis_client is not None:
            await ctx.redis_client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
