import type {
  AdminCustomerDetail,
  AdminCustomerSummary,
  ChatRequest,
  CustomerMemoriesResponse,
  JobAccepted,
  JobStatus,
} from "./types";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const ADMIN_TOKEN = process.env.NEXT_PUBLIC_ADMIN_TOKEN ?? "";

function adminHeaders(): HeadersInit {
  return ADMIN_TOKEN ? { Authorization: `Bearer ${ADMIN_TOKEN}` } : {};
}

export async function submitChat(request: ChatRequest): Promise<JobAccepted> {
  const res = await fetch(`${API_URL}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `Request failed with status ${res.status}`);
  }

  return res.json();
}

export async function getJobStatus(jobId: string): Promise<JobStatus> {
  const res = await fetch(`${API_URL}/api/jobs/${encodeURIComponent(jobId)}`);

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `Request failed with status ${res.status}`);
  }

  return res.json();
}

export async function checkHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${API_URL}/health`);
    if (!res.ok) return false;
    const body = await res.json();
    return body.status === "ok";
  } catch {
    return false;
  }
}

export async function getCustomerMemories(
  email: string,
): Promise<CustomerMemoriesResponse> {
  const res = await fetch(
    `${API_URL}/api/memories?email=${encodeURIComponent(email)}`,
    { headers: adminHeaders() },
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `Failed to load memories (${res.status})`);
  }
  return res.json();
}

export async function deleteCustomerMemory(memoryId: string): Promise<void> {
  const res = await fetch(
    `${API_URL}/api/memories/${encodeURIComponent(memoryId)}`,
    { method: "DELETE", headers: adminHeaders() },
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `Failed to delete memory (${res.status})`);
  }
}

export async function getAdminCustomers(): Promise<AdminCustomerSummary[]> {
  const res = await fetch(`${API_URL}/api/admin/customers`, {
    headers: adminHeaders(),
  });
  if (!res.ok) {
    throw new Error(`Failed to load customers (${res.status})`);
  }
  const data = await res.json();
  return data.customers ?? [];
}

export async function getAdminCustomerDetail(
  customerId: string,
): Promise<AdminCustomerDetail> {
  const res = await fetch(
    `${API_URL}/api/admin/customers/${encodeURIComponent(customerId)}`,
    { headers: adminHeaders() },
  );
  if (!res.ok) {
    throw new Error(`Failed to load customer detail (${res.status})`);
  }
  return res.json();
}

export async function getProactiveGreeting(
  email: string,
): Promise<{ is_returning: boolean; has_risk: boolean; greeting: string | null }> {
  try {
    const res = await fetch(
      `${API_URL}/api/greeting?email=${encodeURIComponent(email)}`,
    );
    if (!res.ok) return { is_returning: false, has_risk: false, greeting: null };
    return res.json();
  } catch {
    return { is_returning: false, has_risk: false, greeting: null };
  }
}

export interface StreamCallbacks {
  onStatus?: (info: { stage: string; agent?: string; tool?: string }) => void;
  onDelta?: (text: string) => void;
  onDone?: (result: { response: string; agent?: string; correlation_id?: string }) => void;
  onError?: (error: string) => void;
}

export async function streamChat(
  request: ChatRequest,
  callbacks: StreamCallbacks,
): Promise<void> {
  const res = await fetch(`${API_URL}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });

  if (!res.ok || !res.body) {
    throw new Error(`Stream request failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";

    for (const block of blocks) {
      let eventName = "message";
      let dataLine = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
      }
      if (!dataLine) continue;
      const payload = JSON.parse(dataLine);
      if (eventName === "status") callbacks.onStatus?.(payload);
      else if (eventName === "delta") callbacks.onDelta?.(payload.text ?? "");
      else if (eventName === "done") callbacks.onDone?.(payload);
      else if (eventName === "error") callbacks.onError?.(payload.error ?? "Stream error");
    }
  }
}
