import type {
  AppConfig,
  AuditEvent,
  ChatResponse,
  ConversationSummary,
  DocumentInfo,
  Message,
  Metrics,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError(0, "Cannot reach the BankAssist server. Check that the backend is running.");
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  config: () => request<AppConfig>("/api/config"),
  chat: (question: string, conversation_id: string | null) =>
    request<ChatResponse>("/api/chat", json({ question, conversation_id })),
  conversations: () => request<ConversationSummary[]>("/api/conversations"),
  conversation: (id: string) =>
    request<{ id: string; title: string; messages: Message[] }>(`/api/conversations/${id}`),
  feedback: (message_id: string, rating: 1 | -1) => request("/api/feedback", json({ message_id, rating })),
  documents: () => request<DocumentInfo[]>("/api/documents"),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<DocumentInfo>("/api/documents", { method: "POST", body: form });
  },
  deleteDocument: (id: string) => request(`/api/documents/${id}`, { method: "DELETE" }),
  metrics: () => request<Metrics>("/api/metrics"),
  audit: (limit = 60) => request<AuditEvent[]>(`/api/audit?limit=${limit}`),
  reset: () => request<{ removed_uploads: number; removed_conversations: number }>("/api/reset", { method: "POST" }),
};
