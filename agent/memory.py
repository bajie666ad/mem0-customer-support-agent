"""Lightweight Mem0-style long-term customer memory engine (AsyncOpenAI + pgvector)."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import uuid
from datetime import datetime, timezone

import asyncpg
from openai import AsyncOpenAI

from agent.embeddings import create_embeddings
from agent.pii import mask_pii
from agent.tracing import observe, update_span_metadata

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "gpt-4o"
_MEMORY_SIMILARITY_THRESHOLD = 0.20
_RRF_K = 60
_CATEGORY_HALF_LIFE_DAYS: dict[str, float] = {
    "environment": 90.0,
    "preference": 90.0,
    "risk": 60.0,
    "history": 30.0,
    "general": 30.0,
}
_VALID_CATEGORIES = frozenset({"preference", "environment", "history", "risk", "general"})


def compute_decay_weight(
    updated_at: datetime,
    category: str = "general",
    *,
    now: datetime | None = None,
) -> float:
    """Compute exponential time-decay weight exp(-ln(2) * age_days / half_life)."""
    ref = now or datetime.now(timezone.utc)
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    age_days = max(0.0, (ref - updated_at).total_seconds() / 86400.0)
    half_life = _CATEGORY_HALF_LIFE_DAYS.get(category, 30.0)
    return math.exp(-math.log(2.0) * age_days / half_life)

_EXTRACTION_PROMPT = """\
You are a Customer Memory Extractor for a SaaS customer support system.
Given a customer message, the support agent's reply, and whether the ticket was escalated, \
extract ONLY durable, long-term facts about this customer that will help personalize future support.

Categories:
- "preference": delivery/shipping/communication/product preferences (e.g. "Prefers SF Express shipping", "Dislikes upsell pitches")
- "environment": OS, device, browser, plan tier, integrations (e.g. "Uses Mac desktop client", "On Enterprise plan")
- "history": notable past issues, complaints, or recurring problems (e.g. "Previously complained about damaged packaging")
- "risk": escalation history, strong dissatisfaction, or refund/legal sensitivity (e.g. "Previously escalated to human over billing refund")
- "general": other useful long-term context

STRICT RULES:
- IGNORE greetings, small talk, "hello", "thanks", "ok", and one-off generic how-to questions unless they reveal environment/preference/risk.
- If the conversation contains NO durable facts, return {"facts": []}.
- Keep each fact concise (one short sentence, in the same language as the customer's message or clear Chinese/English).
- Output valid JSON ONLY:
{"facts": [{"memory": "...", "category": "preference|environment|history|risk|general"}]}
"""

_RECONCILE_PROMPT = """\
You manage long-term memory records for a customer.
Compare the newly extracted facts against the existing memories and decide the operation for each fact:
- "ADD": genuinely new information not covered by existing memories (id: null)
- "UPDATE": refines, updates, or replaces a contradicting/older existing memory (must provide existing "id")
- "DELETE": new fact explicitly invalidates an existing memory without replacement (must provide existing "id")
- "NONE": already captured by an existing memory (no change needed)

Output valid JSON ONLY:
{"actions": [{"action": "ADD|UPDATE|DELETE|NONE", "id": "<existing_id or null>", "memory": "...", "category": "preference|environment|history|risk|general"}]}
"""


def _parse_json_response(raw: str) -> dict:
    """Parse JSON from LLM output, stripping optional markdown code fences."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _normalize_category(cat: str | None) -> str:
    if cat and cat in _VALID_CATEGORIES:
        return cat
    return "general"


def _vec_literal(vec: list[float]) -> str:
    return "'[" + ",".join(str(float(v)) for v in vec) + "]'"


async def _extract_facts(
    openai_client: AsyncOpenAI,
    user_message: str,
    assistant_response: str,
    escalated: bool = False,
) -> list[dict[str, str]]:
    """Use LLM to extract durable customer facts, filtering out chitchat."""
    model = os.environ.get("OPENAI_MODEL", _DEFAULT_MODEL)
    payload = (
        f"Escalated to human: {escalated}\n"
        f"Customer message: {user_message}\n"
        f"Agent reply: {assistant_response}"
    )
    resp = await openai_client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _EXTRACTION_PROMPT},
            {"role": "user", "content": payload},
        ],
        temperature=0.0,
    )
    content = resp.choices[0].message.content or '{"facts": []}'
    data = _parse_json_response(content)
    facts = data.get("facts", [])
    return [
        {"memory": f["memory"].strip(), "category": _normalize_category(f.get("category"))}
        for f in facts
        if isinstance(f, dict) and f.get("memory") and f["memory"].strip()
    ]


async def _reconcile_facts(
    openai_client: AsyncOpenAI,
    existing: list[dict],
    new_facts: list[dict[str, str]],
) -> list[dict]:
    """Compare new facts against existing memories to produce ADD/UPDATE/DELETE actions."""
    if not existing:
        return [
            {"action": "ADD", "id": None, "memory": f["memory"], "category": f["category"]}
            for f in new_facts
        ]

    model = os.environ.get("OPENAI_MODEL", _DEFAULT_MODEL)
    existing_str = json.dumps(
        [{"id": str(r["id"]), "memory": r["memory"], "category": r["category"]} for r in existing],
        ensure_ascii=False,
    )
    new_str = json.dumps(new_facts, ensure_ascii=False)
    resp = await openai_client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _RECONCILE_PROMPT},
            {
                "role": "user",
                "content": f"Existing memories:\n{existing_str}\n\nNew facts:\n{new_str}",
            },
        ],
        temperature=0.0,
    )
    content = resp.choices[0].message.content or '{"actions": []}'
    data = _parse_json_response(content)
    return data.get("actions", [])


async def add_memories(
    pool: asyncpg.Pool,
    openai_client: AsyncOpenAI,
    customer_id: str,
    user_message: str,
    assistant_response: str,
    *,
    channel: str | None = None,
    escalated: bool = False,
) -> int:
    """Extract, reconcile, and persist durable memories for a customer.

    Returns the number of memories added or updated.
    """
    masked_user = mask_pii(user_message)
    masked_assistant = mask_pii(assistant_response)
    facts = await _extract_facts(openai_client, masked_user, masked_assistant, escalated=escalated)
    if not facts:
        logger.debug("No durable facts extracted for customer %s", customer_id)
        return 0

    async with pool.acquire() as conn:
        existing_rows = await conn.fetch(
            "SELECT id, memory, category FROM customer_memories "
            "WHERE customer_id = $1 ORDER BY updated_at DESC LIMIT 20",
            customer_id,
        )
        existing = [dict(r) for r in existing_rows]

    actions = await _reconcile_facts(openai_client, existing, facts)
    valid_existing_ids = {str(r["id"]) for r in existing}

    to_embed_texts: list[str] = []
    embed_targets: list[dict] = []
    deletes: list[str] = []

    for act in actions:
        op = str(act.get("action", "")).upper()
        mem_text = (act.get("memory") or "").strip()
        cat = _normalize_category(act.get("category"))
        target_id = act.get("id")

        if op == "ADD" and mem_text:
            mem_text = mask_pii(mem_text)
            to_embed_texts.append(mem_text)
            embed_targets.append({"op": "ADD", "memory": mem_text, "category": cat})
        elif op == "UPDATE" and mem_text and target_id and str(target_id) in valid_existing_ids:
            mem_text = mask_pii(mem_text)
            to_embed_texts.append(mem_text)
            embed_targets.append({"op": "UPDATE", "id": str(target_id), "memory": mem_text, "category": cat})
        elif op == "DELETE" and target_id and str(target_id) in valid_existing_ids:
            deletes.append(str(target_id))

    embeddings: list[list[float]] = []
    if to_embed_texts:
        embeddings = await create_embeddings(openai_client, to_embed_texts)

    applied = 0
    async with pool.acquire() as conn:
        for del_id in deletes:
            await conn.execute(
                "DELETE FROM customer_memories WHERE id = $1 AND customer_id = $2",
                del_id,
                customer_id,
            )
            logger.info("Deleted outdated memory %s for customer %s", del_id, customer_id)

        for target, vec in zip(embed_targets, embeddings):
            vec_lit = _vec_literal(vec)
            if target["op"] == "ADD":
                await conn.execute(
                    f"INSERT INTO customer_memories (customer_id, memory, category, embedding, source_channel) "
                    f"VALUES ($1, $2, $3, {vec_lit}::vector, $4)",
                    customer_id,
                    target["memory"],
                    target["category"],
                    channel,
                )
                applied += 1
            elif target["op"] == "UPDATE":
                await conn.execute(
                    f"UPDATE customer_memories "
                    f"SET memory = $1, category = $2, embedding = {vec_lit}::vector, "
                    f"    source_channel = COALESCE($3, source_channel), updated_at = now() "
                    f"WHERE id = $4 AND customer_id = $5",
                    target["memory"],
                    target["category"],
                    channel,
                    target["id"],
                    customer_id,
                )
                applied += 1

    logger.info("Memory extraction for customer %s: %d applied, %d deleted", customer_id, applied, len(deletes))
    return applied


@observe(name="mem0.search_memories")
async def search_memories(
    pool: asyncpg.Pool,
    openai_client: AsyncOpenAI,
    customer_id: str,
    query: str,
    *,
    top_k: int = 5,
    threshold: float = _MEMORY_SIMILARITY_THRESHOLD,
) -> list[dict]:
    """Hybrid RRF search (pgvector + tsvector/pg_trgm) with exponential time decay."""
    update_span_metadata({"customer_id": customer_id, "top_k": top_k, "mode": "hybrid_rrf_decay"})
    query_vec = (await create_embeddings(openai_client, query))[0]
    vec_lit = _vec_literal(query_vec)
    candidate_limit = max(top_k * 4, 20)
    clean_query = (query or "").strip()

    async with pool.acquire() as conn:
        vec_rows = await conn.fetch(
            f"SELECT id, memory, category, source_channel, updated_at, "
            f"  1 - (embedding <=> {vec_lit}::vector) AS similarity "
            f"FROM customer_memories "
            f"WHERE customer_id = $1 "
            f"  AND embedding IS NOT NULL "
            f"  AND 1 - (embedding <=> {vec_lit}::vector) >= $2 "
            f"ORDER BY embedding <=> {vec_lit}::vector "
            f"LIMIT $3",
            customer_id,
            threshold,
            candidate_limit,
        )
        lex_rows = []
        if clean_query:
            lex_rows = await conn.fetch(
                "SELECT id, memory, category, source_channel, updated_at, "
                "  (ts_rank_cd(search_tsv, plainto_tsquery('simple', $2)) + "
                "   COALESCE(similarity(memory, $2), 0.0) + "
                "   CASE WHEN memory ILIKE '%' || $2 || '%' THEN 1.0 ELSE 0.0 END) AS lex_score "
                "FROM customer_memories "
                "WHERE customer_id = $1 "
                "  AND (search_tsv @@ plainto_tsquery('simple', $2) "
                "       OR memory ILIKE '%' || $2 || '%' "
                "       OR similarity(memory, $2) > 0.12) "
                "ORDER BY lex_score DESC, updated_at DESC "
                "LIMIT $3",
                customer_id,
                clean_query,
                candidate_limit,
            )
        # Always surface recent high-risk memories even if semantic/lexical query differs
        risk_rows = await conn.fetch(
            "SELECT id, memory, category, source_channel, updated_at "
            "FROM customer_memories "
            "WHERE customer_id = $1 AND category = 'risk' "
            "ORDER BY updated_at DESC LIMIT 2",
            customer_id,
        )

    candidates: dict[str, dict] = {}
    for rank, r in enumerate(vec_rows, start=1):
        rid = str(r["id"])
        candidates[rid] = {
            "row": r,
            "similarity": float(r["similarity"]),
            "vec_rank": rank,
            "lex_rank": None,
        }
    for rank, r in enumerate(lex_rows, start=1):
        rid = str(r["id"])
        if rid in candidates:
            candidates[rid]["lex_rank"] = rank
        else:
            candidates[rid] = {
                "row": r,
                "similarity": 0.0,
                "vec_rank": None,
                "lex_rank": rank,
            }

    now = datetime.now(timezone.utc)
    scored: list[dict] = []
    for rid, item in candidates.items():
        r = item["row"]
        rrf = (
            (1.0 / (_RRF_K + item["vec_rank"]) if item["vec_rank"] is not None else 0.0)
            + (1.0 / (_RRF_K + item["lex_rank"]) if item["lex_rank"] is not None else 0.0)
        )
        decay = compute_decay_weight(r["updated_at"], r["category"], now=now)
        final_score = rrf * decay
        scored.append(
            {
                "id": rid,
                "memory": r["memory"],
                "category": r["category"],
                "source_channel": r["source_channel"],
                "similarity": round(item["similarity"], 4),
                "rrf_score": round(rrf, 6),
                "decay_weight": round(decay, 4),
                "final_score": round(final_score, 6),
                "updated_at": str(r["updated_at"]),
            }
        )

    scored.sort(key=lambda x: x["final_score"], reverse=True)

    # Pin risk memories at the front if not already present
    results: list[dict] = []
    seen_ids: set[str] = set()
    scored_by_id = {item["id"]: item for item in scored}
    for r in risk_rows:
        rid = str(r["id"])
        if rid in scored_by_id:
            results.append(scored_by_id[rid])
        else:
            decay = compute_decay_weight(r["updated_at"], r["category"], now=now)
            results.append(
                {
                    "id": rid,
                    "memory": r["memory"],
                    "category": r["category"],
                    "source_channel": r["source_channel"],
                    "similarity": 1.0,
                    "rrf_score": 0.0,
                    "decay_weight": round(decay, 4),
                    "final_score": round(decay, 6),
                    "updated_at": str(r["updated_at"]),
                }
            )
        seen_ids.add(rid)

    for item in scored:
        if item["id"] not in seen_ids:
            results.append(item)
            seen_ids.add(item["id"])
    return results[:top_k]


@observe(name="mem0.extract_and_reconcile")
async def extract_and_store_memory_by_identifier(
    pool: asyncpg.Pool,
    openai_client: AsyncOpenAI,
    identifier_value: str,
    user_message: str,
    assistant_response: str,
    *,
    channel: str | None = None,
) -> None:
    """Background-safe helper: resolve customer_id from email/phone and extract memories."""
    update_span_metadata({"channel": channel, "pii_masked": True})
    try:
        async with pool.acquire() as conn:
            customer_id = await conn.fetchval(
                "SELECT customer_id FROM customer_identifiers WHERE identifier_value = $1 LIMIT 1",
                identifier_value,
            )
            if not customer_id:
                logger.debug("No customer_id found for identifier %s; skipping memory extraction", identifier_value)
                return

            latest_status = await conn.fetchval(
                "SELECT status FROM tickets WHERE customer_id = $1 ORDER BY created_at DESC LIMIT 1",
                customer_id,
            )

        await add_memories(
            pool,
            openai_client,
            str(customer_id),
            user_message,
            assistant_response,
            channel=channel,
            escalated=(latest_status == "escalated"),
        )
    except Exception:
        logger.exception("Background memory extraction failed for %s", identifier_value)


async def list_memories_by_identifier(
    pool: asyncpg.Pool,
    identifier_value: str,
) -> dict:
    """List all stored long-term memories for a customer identified by email/phone."""
    async with pool.acquire() as conn:
        customer_id = await conn.fetchval(
            "SELECT customer_id FROM customer_identifiers WHERE identifier_value = $1 LIMIT 1",
            identifier_value,
        )
        if not customer_id:
            return {"customer_id": None, "memories": []}

        rows = await conn.fetch(
            "SELECT id, memory, category, source_channel, created_at, updated_at "
            "FROM customer_memories "
            "WHERE customer_id = $1 "
            "ORDER BY updated_at DESC",
            customer_id,
        )

    return {
        "customer_id": str(customer_id),
        "memories": [
            {
                "id": str(r["id"]),
                "memory": r["memory"],
                "category": r["category"],
                "source_channel": r["source_channel"],
                "created_at": str(r["created_at"]),
                "updated_at": str(r["updated_at"]),
            }
            for r in rows
        ],
    }


async def delete_memory_by_id(pool: asyncpg.Pool, memory_id: str) -> bool:
    """Delete a single customer memory by UUID. Returns True if deleted."""
    try:
        parsed = uuid.UUID(memory_id)
    except ValueError:
        return False

    async with pool.acquire() as conn:
        deleted = await conn.fetchval(
            "DELETE FROM customer_memories WHERE id = $1 RETURNING id",
            parsed,
        )
    return deleted is not None


async def list_admin_customers(pool: asyncpg.Pool) -> list[dict]:
    """List all customers with identifiers, memory counts, and latest ticket status."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
                c.id,
                c.name,
                c.created_at,
                COALESCE(
                    (SELECT array_agg(ci.identifier_value ORDER BY ci.created_at)
                     FROM customer_identifiers ci WHERE ci.customer_id = c.id),
                    ARRAY[]::text[]
                ) AS identifiers,
                (SELECT count(*) FROM customer_memories cm WHERE cm.customer_id = c.id) AS memory_count,
                (SELECT count(*) FROM tickets t WHERE t.customer_id = c.id) AS ticket_count,
                (SELECT t.status FROM tickets t WHERE t.customer_id = c.id ORDER BY t.created_at DESC LIMIT 1) AS latest_status,
                (SELECT max(t.created_at) FROM tickets t WHERE t.customer_id = c.id) AS last_active_at
            FROM customers c
            ORDER BY last_active_at DESC NULLS LAST, c.created_at DESC
            LIMIT 100
            """
        )
    return [
        {
            "id": str(r["id"]),
            "name": r["name"],
            "identifiers": list(r["identifiers"]),
            "memory_count": r["memory_count"],
            "ticket_count": r["ticket_count"],
            "latest_status": r["latest_status"],
            "last_active_at": str(r["last_active_at"]) if r["last_active_at"] else None,
        }
        for r in rows
    ]


async def get_admin_customer_detail(pool: asyncpg.Pool, customer_id: str) -> dict | None:
    """Fetch memories, tickets, and recent messages for a single customer."""
    try:
        parsed = uuid.UUID(customer_id)
    except ValueError:
        return None

    async with pool.acquire() as conn:
        cust = await conn.fetchrow("SELECT id, name, created_at FROM customers WHERE id = $1", parsed)
        if not cust:
            return None

        idents = await conn.fetch(
            "SELECT identifier_type, identifier_value, channel FROM customer_identifiers WHERE customer_id = $1",
            parsed,
        )
        memories = await conn.fetch(
            "SELECT id, memory, category, source_channel, created_at, updated_at "
            "FROM customer_memories WHERE customer_id = $1 ORDER BY updated_at DESC",
            parsed,
        )
        tickets = await conn.fetch(
            "SELECT id, status, category, channel, priority, escalation_reason, created_at "
            "FROM tickets WHERE customer_id = $1 ORDER BY created_at DESC LIMIT 20",
            parsed,
        )
        messages = await conn.fetch(
            "SELECT m.id, m.direction, m.channel, m.content, m.sentiment, m.created_at "
            "FROM messages m "
            "JOIN conversations cv ON cv.id = m.conversation_id "
            "WHERE cv.customer_id = $1 "
            "ORDER BY m.created_at DESC LIMIT 20",
            parsed,
        )

    return {
        "customer": {"id": str(cust["id"]), "name": cust["name"], "created_at": str(cust["created_at"])},
        "identifiers": [dict(r) for r in idents],
        "memories": [
            {
                "id": str(r["id"]),
                "memory": r["memory"],
                "category": r["category"],
                "source_channel": r["source_channel"],
                "created_at": str(r["created_at"]),
                "updated_at": str(r["updated_at"]),
            }
            for r in memories
        ],
        "tickets": [{**dict(r), "id": str(r["id"]), "created_at": str(r["created_at"])} for r in tickets],
        "messages": [{**dict(r), "id": str(r["id"]), "created_at": str(r["created_at"])} for r in messages],
    }


async def format_recent_context(
    pool: asyncpg.Pool,
    identifier_value: str,
    *,
    limit: int = 6,
) -> str:
    """Fetch recent raw messages for a returning customer to provide short-term continuity."""
    try:
        async with pool.acquire() as conn:
            customer_id = await conn.fetchval(
                "SELECT customer_id FROM customer_identifiers WHERE identifier_value = $1 LIMIT 1",
                identifier_value,
            )
            if not customer_id:
                return ""

            rows = await conn.fetch(
                "SELECT m.direction, m.channel, m.content "
                "FROM messages m "
                "JOIN conversations cv ON cv.id = m.conversation_id "
                "WHERE cv.customer_id = $1 "
                "ORDER BY m.created_at DESC "
                "LIMIT $2",
                customer_id,
                limit,
            )
        if not rows:
            return ""

        lines = ["[Recent Conversation History]"]
        for r in reversed(rows):
            speaker = "Customer" if r["direction"] == "inbound" else "Agent"
            text = (r["content"] or "").strip().replace("\n", " ")
            if len(text) > 400:
                text = text[:400] + "..."
            lines.append(f"- {speaker} ({r['channel']}): {text}")
        return "\n".join(lines)
    except Exception:
        logger.exception("Failed to load recent conversation context for %s", identifier_value)
        return ""


async def get_proactive_greeting(pool: asyncpg.Pool, identifier_value: str) -> dict:
    """Return a warm, non-leaking proactive greeting for returning customers."""
    try:
        async with pool.acquire() as conn:
            customer_id = await conn.fetchval(
                "SELECT customer_id FROM customer_identifiers WHERE identifier_value = $1 LIMIT 1",
                identifier_value.strip(),
            )
            if not customer_id:
                return {"is_returning": False, "has_risk": False, "greeting": None}

            has_risk = bool(
                await conn.fetchval(
                    "SELECT 1 FROM customer_memories "
                    "WHERE customer_id = $1 AND category IN ('risk', 'history') LIMIT 1",
                    customer_id,
                )
            )
        if has_risk:
            return {
                "is_returning": True,
                "has_risk": True,
                "greeting": "欢迎回来！我们非常重视您此前的反馈与体验，今天有什么可以优先为您效劳的？",
            }
        return {
            "is_returning": True,
            "has_risk": False,
            "greeting": "欢迎回来！很高兴再次为您服务，请问今天有什么可以帮您？",
        }
    except Exception:
        logger.exception("Failed to build proactive greeting for %s", identifier_value)
        return {"is_returning": False, "has_risk": False, "greeting": None}
