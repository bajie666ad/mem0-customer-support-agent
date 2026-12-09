"""Verification suite for Sprint 4: SSE Streaming, Proactive Greeting & Multi-Agent Routing.

Usage inside the API container:
    docker cp tests/test_sprint4_stream_multiagent.py ai-customer-support-agent-api-1:/tmp/test_sprint4.py
    docker exec -e PYTHONPATH=/app ai-customer-support-agent-api-1 python /tmp/test_sprint4.py
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import urllib.parse
import urllib.request

import asyncpg

API_BASE = os.environ.get("E2E_API_BASE", "http://localhost:8000")
DATABASE_URL = os.environ["DATABASE_URL"]
RUN_ID = str(int(time.time()))


def _get_json(path: str) -> dict:
    with urllib.request.urlopen(f"{API_BASE}{path}", timeout=15) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def _stream_chat(email: str, message: str) -> dict:
    t0 = time.perf_counter()
    first_status_s = None
    first_delta_s = None
    agents_seen: list[str] = []
    deltas: list[str] = []
    done_payload: dict = {}

    req = urllib.request.Request(
        f"{API_BASE}/api/chat/stream",
        data=json.dumps({"email": email, "message": message, "channel": "web"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        assert resp.status == 200
        event_name = "message"
        for raw_line in resp:
            line = raw_line.decode("utf-8").rstrip("\r\n")
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip())
                if event_name == "status":
                    if first_status_s is None:
                        first_status_s = time.perf_counter() - t0
                    if data.get("agent") and data["agent"] not in agents_seen:
                        agents_seen.append(data["agent"])
                elif event_name == "delta":
                    if first_delta_s is None:
                        first_delta_s = time.perf_counter() - t0
                    deltas.append(data.get("text", ""))
                elif event_name == "done":
                    done_payload = data
                elif event_name == "error":
                    raise AssertionError(f"Stream error: {data}")

    return {
        "first_status_s": round(first_status_s or 0.0, 3),
        "first_delta_s": round(first_delta_s or 0.0, 2),
        "total_s": round(time.perf_counter() - t0, 2),
        "agents_seen": agents_seen,
        "delta_count": len(deltas),
        "final_agent": done_payload.get("agent"),
        "response": done_payload.get("response", ""),
    }


def test_1_greeting() -> None:
    known = _get_json("/api/greeting?email=alex.chen%40acme.io")
    assert known["is_returning"] is True and known["has_risk"] is True and known["greeting"]
    new_user = _get_json(f"/api/greeting?email={urllib.parse.quote(f'brandnew-{RUN_ID}@example.com')}")
    assert new_user["is_returning"] is False and new_user["greeting"] is None
    print(f"[PASS] 1. 老客户主动破冰: known='{known['greeting'][:28]}...' | new_user=None")


def test_2_tech_route_stream() -> None:
    email = f"sprint4-tech-{RUN_ID}@example.com"
    res = _stream_chat(email, "How do I enable 2FA?")
    assert res["final_agent"] == "Tech Support Agent", f"Expected Tech Support Agent, got {res}"
    assert res["delta_count"] > 0 and len(res["response"]) > 20
    print(
        f"[PASS] 2. Tech Support 路由 + SSE 流式: route={res['agents_seen']} | "
        f"首状态={res['first_status_s']}s, 首字(TTFT)={res['first_delta_s']}s, "
        f"chunks={res['delta_count']}, total={res['total_s']}s"
    )


def test_3_billing_escalation_stream() -> None:
    email = f"sprint4-bill-{RUN_ID}@example.com"
    res = _stream_chat(email, "I want a refund for last month, please escalate to human!")
    assert res["final_agent"] == "Billing & Escalation Agent", f"Expected Billing & Escalation Agent, got {res}"
    assert res["delta_count"] > 0 and len(res["response"]) > 10
    print(
        f"[PASS] 3. Billing & Escalation 路由 + SSE 流式: route={res['agents_seen']} | "
        f"首字(TTFT)={res['first_delta_s']}s, chunks={res['delta_count']}, total={res['total_s']}s"
    )


async def cleanup() -> None:
    pool = await asyncpg.create_pool(DATABASE_URL)
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT DISTINCT customer_id FROM customer_identifiers WHERE identifier_value LIKE $1",
                f"sprint4-%-{RUN_ID}@example.com",
            )
            ids = [r["customer_id"] for r in rows]
            if ids:
                await conn.execute("DELETE FROM agent_metrics WHERE customer_id = ANY($1::uuid[])", ids)
                await conn.execute("DELETE FROM customers WHERE id = ANY($1::uuid[])", ids)
    finally:
        await pool.close()


if __name__ == "__main__":
    test_1_greeting()
    test_2_tech_route_stream()
    test_3_billing_escalation_stream()
    asyncio.run(cleanup())
