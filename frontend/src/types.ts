export interface Citation {
  label: string;
  chunk_id: string;
  doc_id: string;
  filename: string;
  title: string;
  page: number | null;
  section: string;
  snippet: string;
  score: number;
  dense_score: number;
  cited: boolean;
}

export type AnswerStatus = "answered" | "insufficient_information" | "error";

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  answer: string;
  status: AnswerStatus;
  mode: "llm" | "extractive";
  provider: string;
  model: string;
  search_query: string;
  citations: Citation[];
  grounded: boolean;
  top_score: number;
  coverage: number;
  retrieval_ms: number;
  generation_ms: number;
  total_ms: number;
  error: string | null;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  status?: AnswerStatus | null;
  citations?: Citation[];
  mode?: string | null;
  model?: string | null;
  grounded?: boolean | null;
  retrieval_ms?: number | null;
  generation_ms?: number | null;
  total_ms?: number | null;
  top_score?: number | null;
  feedback?: number | null;
  pending?: boolean;
}

export interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
  message_count: number;
}

export interface DocumentInfo {
  id: string;
  filename: string;
  title: string;
  doc_type: string;
  origin: "seed" | "upload";
  pages: number;
  chunk_count: number;
  size_bytes: number;
  created_at: string;
}

export interface AppConfig {
  mode: "llm" | "extractive";
  provider: string | null;
  model: string | null;
  embedding_model: string;
  top_k: number;
  min_relevance: number;
  max_upload_mb: number;
  sample_questions: string[];
}

export interface Metrics {
  questions: number;
  answered: number;
  insufficient_information: number;
  errors: number;
  grounded_rate: number | null;
  latency_ms: {
    total_p50: number | null;
    total_p95: number | null;
    retrieval_p50: number | null;
    generation_p50: number | null;
    total_mean: number | null;
  };
  feedback: { count: number; positive: number; negative: number };
  recent: { total_ms: number; status: AnswerStatus }[];
  documents: number;
  chunks: number;
}

export interface AuditEvent {
  id: number;
  ts: string;
  actor: string;
  event: string;
  details: Record<string, unknown>;
}
