"""Multi-Agent Customer Success system — OpenAI Agents SDK definitions and runners."""

from __future__ import annotations

import os

from agents import Agent, Runner, handoff

from agent.context import AgentContext
from agent.prompts import (
    BILLING_ESCALATION_PROMPT,
    TECH_SUPPORT_PROMPT,
    TRIAGE_PROMPT,
)
from agent.tools import (
    create_ticket,
    escalate_to_human,
    find_or_create_customer,
    log_metric,
    save_message,
    search_customer_memory,
    search_knowledge_base,
    send_response,
    update_ticket,
)

_DEFAULT_MODEL = "gpt-4o"
_MODEL = os.environ.get("OPENAI_MODEL", _DEFAULT_MODEL)

tech_support_agent = Agent[AgentContext](
    name="Tech Support Agent",
    instructions=TECH_SUPPORT_PROMPT,
    tools=[
        search_knowledge_base,
        escalate_to_human,
        send_response,
        update_ticket,
        log_metric,
    ],
    model=_MODEL,
)

billing_escalation_agent = Agent[AgentContext](
    name="Billing & Escalation Agent",
    instructions=BILLING_ESCALATION_PROMPT,
    tools=[
        search_knowledge_base,
        escalate_to_human,
        send_response,
        update_ticket,
        log_metric,
    ],
    model=_MODEL,
)


def _non_strict_handoff(target: Agent[AgentContext]):
    """Create a handoff with strict_json_schema=False for DeepSeek V4.1 compatibility."""
    h = handoff(target)
    h.strict_json_schema = False
    return h


customer_success_agent = Agent[AgentContext](
    name="Triage Agent",
    instructions=TRIAGE_PROMPT,
    tools=[
        find_or_create_customer,
        search_customer_memory,
        create_ticket,
        save_message,
    ],
    handoffs=[
        _non_strict_handoff(tech_support_agent),
        _non_strict_handoff(billing_escalation_agent),
    ],
    model=_MODEL,
)


async def run_agent(
    context: AgentContext,
    message: str,
) -> str:
    """Run the Multi-Agent Customer Success pipeline on a single message."""
    result = await Runner.run(
        starting_agent=customer_success_agent,
        input=message,
        context=context,
        max_turns=20,
    )
    return result.final_output


def run_agent_streamed(
    context: AgentContext,
    message: str,
):
    """Return a RunResultStreaming object for SSE token-by-token streaming."""
    return Runner.run_streamed(
        starting_agent=customer_success_agent,
        input=message,
        context=context,
        max_turns=20,
    )
