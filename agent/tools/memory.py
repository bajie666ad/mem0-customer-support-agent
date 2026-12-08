"""Long-term customer memory tool — search_customer_memory."""

from __future__ import annotations

import json
import logging

from agents import RunContextWrapper, function_tool

from agent.context import AgentContext
from agent.memory import search_memories

logger = logging.getLogger(__name__)


@function_tool(strict_mode=False)
async def search_customer_memory(
    ctx: RunContextWrapper[AgentContext],
    customer_id: str,
    query: str,
    top_k: int = 5,
) -> str:
    """Retrieve long-term memories (preferences, environment, past complaints, risk flags) for a customer.

    Call this right after ``find_or_create_customer`` for returning customers so you can
    personalize your response without asking them to repeat background details, and
    adopt a more careful, empathetic tone if they have prior escalations or complaints.

    Args:
        customer_id: UUID of the customer returned by ``find_or_create_customer``.
        query: Short phrase describing the current topic or question.
        top_k: Maximum number of memory items to return (default 5).
    """
    pool = ctx.context.db_pool
    openai_client = ctx.context.openai_client

    if not customer_id:
        return json.dumps({"memories": []})

    try:
        memories = await search_memories(
            pool,
            openai_client,
            customer_id,
            query or "customer preferences and history",
            top_k=top_k,
        )
        return json.dumps({"memories": memories, "count": len(memories)}, default=str)
    except Exception:
        logger.exception("Failed to search customer memory for %s", customer_id)
        return json.dumps({"memories": [], "error": "customer memory unavailable"})
