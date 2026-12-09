"""FastAPI backend — thin HTTP layer over the Customer Success Agent."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from agents import RunContextWrapper

# Agent objects read model/provider settings when their modules are imported.
# Load .env before importing those modules so local runs honor the configuration.
load_dotenv()

from agent import get_correlation_id, set_correlation_id
from agent.cache import get_job, set_job
from agent.context import build_context
from agent.customer_success_agent import run_agent, run_agent_streamed
from agent.memory import (
    delete_memory_by_id,
    extract_and_store_memory_by_identifier,
    format_recent_context,
    get_admin_customer_detail,
    get_proactive_greeting,
    list_admin_customers,
    list_memories_by_identifier,
)
from agent.tracing import observe, trace_context
from agent.tools.customer import get_customer_history
from agent.tools.ticket import get_ticket

logger = logging.getLogger(__name__)
_security = HTTPBearer(auto_error=False)


def verify_admin_token(
    credentials: HTTPAuthorizationCredentials | None = Security(_security),
) -> None:
    """Verify Bearer token for internal admin/memory endpoints."""
    expected = os.getenv("ADMIN_API_TOKEN", "")
    if not expected:
        return
    if not credentials or credentials.credentials != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing admin token")

# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    message: str
    email: str
    channel: str = "web"
    name: str | None = None


class ChatResponse(BaseModel):
    response: str
    correlation_id: str


class JobAccepted(BaseModel):
    job_id: str
    status: str = "processing"
    retry_after: int = 5


class JobStatus(BaseModel):
    job_id: str
    status: str
    response: str | None = None
    error: str | None = None
    retry_after: int | None = None


class WebhookPayload(BaseModel):
    from_address: str
    body: str


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv()
    app.state.agent_ctx = await build_context()
    logger.info("Agent context created — DB pool, OpenAI client, and Redis ready")
    yield
    if app.state.agent_ctx.redis_client is not None:
        await app.state.agent_ctx.redis_client.aclose()
        logger.info("Redis connection closed")
    await app.state.agent_ctx.db_pool.close()
    logger.info("DB pool closed")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="CRM Digital FTE API",
    description="HTTP layer for the Customer Success Agent",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "detail": str(exc)},
    )


# ---------------------------------------------------------------------------
# Background task helpers
# ---------------------------------------------------------------------------


async def _build_agent_input(ctx, identifier: str, channel: str, body: str) -> str:
    """Prepend recent conversation history (if any) to the inbound message."""
    recent = await format_recent_context(ctx.db_pool, identifier, limit=6)
    base = f"[Customer: {identifier}, Channel: {channel}] {body}"
    return f"{recent}\n\n{base}" if recent else base


@observe(name="chat.pipeline")
async def _process_chat(
    job_id: str,
    identifier: str,
    channel: str,
    raw_message: str,
    ctx,
) -> None:
    """Run the agent in the background and store the result as a job."""
    set_correlation_id(job_id)
    logger.info("Job %s started — background processing", job_id)
    try:
        with trace_context(user_id=identifier, session_id=job_id, tags=["customer-support", "mem0", channel]):
            formatted_message = await _build_agent_input(ctx, identifier, channel, raw_message)
            response = await run_agent(ctx, formatted_message)
            await set_job(ctx.redis_client, job_id, {"status": "completed", "response": response})
            logger.info("Job %s completed — response stored", job_id)
            await extract_and_store_memory_by_identifier(
                ctx.db_pool,
                ctx.openai_client,
                identifier,
                raw_message,
                response,
                channel=channel,
            )
    except Exception as exc:
        logger.exception("Job %s failed — %s", job_id, exc)
        await set_job(ctx.redis_client, job_id, {
            "status": "failed",
            "response": None,
            "error": "An error occurred while processing your request. Please try again.",
        })


async def _process_webhook(job_id: str, channel: str, from_address: str, body: str, ctx) -> None:
    """Run the agent in the background for a webhook request."""
    set_correlation_id(job_id)
    logger.info("Job %s started — %s webhook processing", job_id, channel)
    try:
        message = await _build_agent_input(ctx, from_address, channel, body)
        response = await run_agent(ctx, message)
        await set_job(ctx.redis_client, job_id, {"status": "completed", "response": response})
        logger.info("Job %s completed — %s response stored", job_id, channel)
        await extract_and_store_memory_by_identifier(
            ctx.db_pool,
            ctx.openai_client,
            from_address,
            body,
            response,
            channel=channel,
        )
    except Exception as exc:
        logger.exception("Job %s failed — %s — %s", job_id, channel, exc)
        await set_job(ctx.redis_client, job_id, {
            "status": "failed",
            "response": None,
            "error": "An error occurred while processing your request. Please try again.",
        })


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/health/live")
async def health_live():
    """Liveness probe — is the process alive? No dependency checks."""
    return {"status": "alive"}


@app.get("/health/ready")
async def health_ready(request: Request):
    """Readiness probe — can this instance serve traffic?

    Checks asyncpg pool and Redis connectivity.
    Returns 200 if all dependencies are connected, 503 otherwise.
    """
    db_status = "disconnected"
    redis_status = "disconnected"

    ctx = request.app.state.agent_ctx

    # Check database (asyncpg pool)
    try:
        await ctx.db_pool.fetchval("SELECT 1")
        db_status = "connected"
    except Exception:
        pass

    # Check Redis
    try:
        if ctx.redis_client is not None:
            await ctx.redis_client.ping()
            redis_status = "connected"
    except Exception:
        pass

    is_ready = db_status == "connected" and redis_status == "connected"
    status_code = 200 if is_ready else 503

    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if is_ready else "not_ready",
            "database": db_status,
            "redis": redis_status,
        },
    )


@app.post("/api/chat")
async def chat(
    req: ChatRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(False),
):
    cid = set_correlation_id()
    logger.info("Chat request — email=%s channel=%s", req.email, req.channel)

    ctx = request.app.state.agent_ctx

    # Sync mode: explicit ?sync=true OR graceful fallback when Redis is unavailable
    if sync or ctx.redis_client is None:
        if ctx.redis_client is None and not sync:
            logger.warning("Redis unavailable — falling back to sync mode")
        message = await _build_agent_input(ctx, req.email, req.channel, req.message)
        response = await run_agent(ctx, message)
        background_tasks.add_task(
            extract_and_store_memory_by_identifier,
            ctx.db_pool,
            ctx.openai_client,
            req.email,
            req.message,
            response,
            channel=req.channel,
        )
        return ChatResponse(response=response, correlation_id=cid)

    # Async mode (default)
    await set_job(ctx.redis_client, cid, {"status": "processing"})
    background_tasks.add_task(_process_chat, cid, req.email, req.channel, req.message, ctx)
    return JSONResponse(status_code=202, content=JobAccepted(job_id=cid).model_dump())


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest, request: Request):
    """Stream Multi-Agent progress and token deltas over Server-Sent Events (SSE)."""
    cid = set_correlation_id()
    ctx = request.app.state.agent_ctx
    logger.info("Stream chat request — email=%s channel=%s", req.email, req.channel)

    async def event_generator():
        current_agent = "Triage Agent"
        yield _sse_event("status", {"stage": "agent", "agent": current_agent, "correlation_id": cid})
        try:
            with trace_context(user_id=req.email, session_id=cid, tags=["customer-support", "mem0", "stream", req.channel]):
                message = await _build_agent_input(ctx, req.email, req.channel, req.message)
                streamed = run_agent_streamed(ctx, message)
                async for ev in streamed.stream_events():
                    if ev.type == "agent_updated_stream_event":
                        current_agent = ev.new_agent.name
                        yield _sse_event("status", {"stage": "agent", "agent": current_agent})
                    elif ev.type == "run_item_stream_event" and getattr(ev, "name", "") == "tool_called":
                        tool_name = getattr(getattr(ev.item, "raw_item", None), "name", None)
                        if tool_name:
                            yield _sse_event("status", {"stage": "tool", "tool": tool_name, "agent": current_agent})
                    elif ev.type == "raw_response_event":
                        data = getattr(ev, "data", None)
                        if getattr(data, "type", None) == "response.output_text.delta" and current_agent != "Triage Agent":
                            delta = getattr(data, "delta", "")
                            if delta:
                                yield _sse_event("delta", {"text": delta})

                final_text = streamed.final_output or ""
                yield _sse_event("done", {"response": final_text, "agent": current_agent, "correlation_id": cid})

                asyncio.create_task(
                    extract_and_store_memory_by_identifier(
                        ctx.db_pool,
                        ctx.openai_client,
                        req.email,
                        req.message,
                        final_text,
                        channel=req.channel,
                    )
                )
        except Exception as exc:
            logger.exception("Stream chat failed — %s", exc)
            yield _sse_event("error", {"error": "An error occurred while processing your request."})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/greeting")
async def proactive_greeting(email: str = Query(..., min_length=3), request: Request = None):
    """Return a warm proactive greeting when a returning customer enters their email."""
    set_correlation_id()
    ctx = request.app.state.agent_ctx
    return await get_proactive_greeting(ctx.db_pool, email)


@app.get("/api/jobs/{job_id}", response_model=JobStatus)
async def job_status(job_id: str, request: Request):
    ctx = request.app.state.agent_ctx
    data = await get_job(ctx.redis_client, job_id)
    if data is None:
        return JSONResponse(status_code=404, content={"error": "Job not found"})

    retry = 5 if data.get("status") == "processing" else None
    return JobStatus(
        job_id=job_id,
        status=data["status"],
        response=data.get("response"),
        error=data.get("error"),
        retry_after=retry,
    )


@app.get("/api/tickets/{ticket_id}")
async def ticket_detail(ticket_id: str, request: Request):
    set_correlation_id()
    wrapper = RunContextWrapper(context=request.app.state.agent_ctx)
    result = await get_ticket.on_invoke_tool(wrapper, json.dumps({"ticket_id": ticket_id}))
    data = json.loads(result)

    if "error" in data and data["error"] == "ticket not found":
        return JSONResponse(status_code=404, content={"error": "ticket not found"})

    return data


@app.get("/api/customers/{customer_id}/history")
async def customer_history(customer_id: str, request: Request):
    set_correlation_id()
    wrapper = RunContextWrapper(context=request.app.state.agent_ctx)
    result = await get_customer_history.on_invoke_tool(
        wrapper, json.dumps({"customer_id": customer_id})
    )
    data = json.loads(result)

    if "error" in data and data["error"] == "customer not found":
        return JSONResponse(status_code=404, content={"error": "customer not found"})

    return data


@app.get("/api/memories", dependencies=[Depends(verify_admin_token)])
async def get_memories(email: str = Query(..., min_length=1), request: Request = None):
    """List long-term memories stored for a customer email/identifier."""
    set_correlation_id()
    ctx = request.app.state.agent_ctx
    return await list_memories_by_identifier(ctx.db_pool, email.strip())


@app.delete("/api/memories/{memory_id}", dependencies=[Depends(verify_admin_token)])
async def remove_memory(memory_id: str, request: Request):
    """Delete a single long-term customer memory (human correction)."""
    set_correlation_id()
    ctx = request.app.state.agent_ctx
    deleted = await delete_memory_by_id(ctx.db_pool, memory_id)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "memory not found"})
    return {"deleted": True, "id": memory_id}


@app.get("/api/admin/customers", dependencies=[Depends(verify_admin_token)])
async def admin_list_customers(request: Request):
    """List customers with memory and ticket summaries for the admin workbench."""
    set_correlation_id()
    ctx = request.app.state.agent_ctx
    return {"customers": await list_admin_customers(ctx.db_pool)}


@app.get("/api/admin/customers/{customer_id}", dependencies=[Depends(verify_admin_token)])
async def admin_customer_detail(customer_id: str, request: Request):
    """Get full memories, tickets, and recent messages for a customer."""
    set_correlation_id()
    ctx = request.app.state.agent_ctx
    detail = await get_admin_customer_detail(ctx.db_pool, customer_id)
    if detail is None:
        return JSONResponse(status_code=404, content={"error": "customer not found"})
    return detail


@app.post("/api/webhooks/gmail")
async def webhook_gmail(payload: WebhookPayload, request: Request, background_tasks: BackgroundTasks):
    cid = set_correlation_id()
    logger.info("Gmail webhook — from=%s", payload.from_address)

    ctx = request.app.state.agent_ctx

    if ctx.redis_client is None:
        logger.warning("Redis unavailable — falling back to sync mode (gmail)")
        message = await _build_agent_input(ctx, payload.from_address, "gmail", payload.body)
        response = await run_agent(ctx, message)
        background_tasks.add_task(
            extract_and_store_memory_by_identifier,
            ctx.db_pool,
            ctx.openai_client,
            payload.from_address,
            payload.body,
            response,
            channel="gmail",
        )
        return ChatResponse(response=response, correlation_id=cid)

    await set_job(ctx.redis_client, cid, {"status": "processing"})
    background_tasks.add_task(_process_webhook, cid, "gmail", payload.from_address, payload.body, ctx)
    return JSONResponse(status_code=202, content=JobAccepted(job_id=cid).model_dump())


@app.post("/api/webhooks/whatsapp")
async def webhook_whatsapp(payload: WebhookPayload, request: Request, background_tasks: BackgroundTasks):
    cid = set_correlation_id()
    logger.info("WhatsApp webhook — from=%s", payload.from_address)

    ctx = request.app.state.agent_ctx

    if ctx.redis_client is None:
        logger.warning("Redis unavailable — falling back to sync mode (whatsapp)")
        message = await _build_agent_input(ctx, payload.from_address, "whatsapp", payload.body)
        response = await run_agent(ctx, message)
        background_tasks.add_task(
            extract_and_store_memory_by_identifier,
            ctx.db_pool,
            ctx.openai_client,
            payload.from_address,
            payload.body,
            response,
            channel="whatsapp",
        )
        return ChatResponse(response=response, correlation_id=cid)

    await set_job(ctx.redis_client, cid, {"status": "processing"})
    background_tasks.add_task(_process_webhook, cid, "whatsapp", payload.from_address, payload.body, ctx)
    return JSONResponse(status_code=202, content=JobAccepted(job_id=cid).model_dump())
