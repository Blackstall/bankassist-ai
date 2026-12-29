# BankAssist AI — Architecture

This document describes the components that are actually implemented in this repository.

## 1. System architecture

```mermaid
flowchart LR
    U[Banking officer<br/>browser] -->|HTTPS| FE[React + TypeScript SPA<br/>Vite build]
    FE -->|REST /api/*| API[FastAPI application<br/>backend/app/main.py]
    API --> SVC[BankAssistService<br/>service.py]
    SVC --> RAG[RAGPipeline<br/>rag.py]
    SVC --> ING[Ingestion<br/>ingestion.py]
    RAG --> VS[VectorStore<br/>dense + BM25<br/>vectorstore.py]
    ING --> EMB[FastEmbed<br/>bge-small-en-v1.5<br/>ONNX, CPU]
    VS --> EMB
    VS --> DB[(SQLite<br/>documents, chunks,<br/>conversations, messages,<br/>feedback, audit_log)]
    SVC --> DB
    RAG -->|optional| LLM{{LLM provider<br/>Azure OpenAI / OpenAI-compatible / Ollama}}
```

* One process serves both the API and the built frontend, so the whole application deploys as a
  single container.
* The embedding model runs locally on CPU. No API key is needed for retrieval.
* Text generation is pluggable. With no provider configured, the app runs in a clearly labelled
  **extractive mode** that answers by quoting the best retrieved passages.

## 2. Ingestion data flow

```mermaid
flowchart LR
    A[PDF / Markdown / TXT] --> B{Validate<br/>type, size, UTF-8,<br/>duplicate SHA-256}
    B -->|reject| X[HTTP 422 with reason]
    B --> C[Parse<br/>pypdf text layer per page<br/>Markdown headings]
    C --> D[Normalise<br/>remove running headers,<br/>reflow PDF lines,<br/>flatten tables to rows]
    D --> E[Structure-aware chunking<br/>~900 chars, 150 overlap<br/>section + page kept]
    E --> F[Embed 'title > section + text'<br/>FastEmbed passage_embed]
    F --> G[(SQLite chunks<br/>float32 BLOB)]
    G --> H[In-memory matrix<br/>+ BM25 statistics]
```

## 3. Question-answering workflow

```mermaid
sequenceDiagram
    participant UI as React UI
    participant API as FastAPI
    participant R as RAGPipeline
    participant V as VectorStore
    participant L as LLM (optional)
    participant DB as SQLite

    UI->>API: POST /api/chat {question, conversation_id}
    API->>API: rate limit + input validation
    API->>DB: store user message
    API->>R: answer(question, history)
    alt follow-up question and LLM configured
        R->>L: rewrite into standalone search query
    end
    R->>V: hybrid search (0.75 cosine + 0.25 BM25), top-4
    V-->>R: chunks + cosine scores
    R->>R: relevance gate (top cosine, query-term coverage)
    alt not answerable
        R-->>API: insufficient_information (no LLM call)
    else answerable
        R->>L: system rules + [S1..S4] sources + question
        L-->>R: answer with [S#] markers or INSUFFICIENT_INFORMATION
        R->>R: drop citation labels that do not exist; mark grounded
    end
    API->>DB: store answer, citations, latency, audit event
    API-->>UI: answer, status, citations, timings
```

## 4. Database schema

```mermaid
erDiagram
    documents ||--o{ chunks : contains
    conversations ||--o{ messages : contains
    messages ||--o| feedback : receives

    documents {
        text id PK
        text filename
        text title
        text doc_type
        text origin "seed | upload"
        text sha256 UK
        int pages
        int chunk_count
    }
    chunks {
        text id PK
        text doc_id FK
        int seq
        int page
        text section
        text text
        blob embedding "float32[384]"
    }
    conversations {
        text id PK
        text title
        text updated_at
    }
    messages {
        text id PK
        text conversation_id FK
        text role
        text content
        text status
        text citations "JSON"
        int grounded
        real retrieval_ms
        real generation_ms
        real total_ms
        real top_score
    }
    feedback {
        text id PK
        text message_id FK
        int rating "-1 | 1"
        text comment
    }
    audit_log {
        int id PK
        text ts
        text actor
        text event
        text details "JSON"
    }
```

`audit_log` has `BEFORE UPDATE` and `BEFORE DELETE` triggers that abort, so the application
cannot rewrite or delete audit history (verified by `test_audit_log_records_events_and_is_append_only`).

## 5. API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Liveness and index size (used by Docker `HEALTHCHECK`) |
| GET | `/api/config` | Generation mode, model names, retrieval parameters, sample questions |
| POST | `/api/chat` | Ask a question (optionally inside a conversation) |
| GET | `/api/conversations` | Recent conversations |
| GET | `/api/conversations/{id}` | Full conversation with citations and feedback |
| POST | `/api/feedback` | Rate an answer (+1 / -1, optional comment) |
| GET | `/api/documents` | Indexed documents |
| GET | `/api/documents/{id}/chunks` | Chunks of one document |
| POST | `/api/documents` | Upload and index a PDF/Markdown/TXT file |
| DELETE | `/api/documents/{id}` | Remove an uploaded document (seed documents are protected) |
| GET | `/api/metrics` | Latency percentiles, answer/abstention counts, groundedness, feedback |
| GET | `/api/audit` | Recent audit events |
| POST | `/api/reset` | Remove uploads and conversations (audit log is kept) |

Interactive OpenAPI documentation is served at `/docs`.

## 6. Deployment architecture

```mermaid
flowchart LR
    subgraph Build[Docker multi-stage build]
        N[node:20-alpine<br/>npm ci + vite build] --> P
        P[python:3.12-slim<br/>pip install<br/>bake embedding model<br/>non-root user]
    end
    P --> HF[Render free web service<br/>Docker, PORT from env]
    P --> DC[docker compose<br/>+ Ollama container]
    GH[GitHub Actions CI] -->|pytest, vite build,<br/>RAG eval, docker smoke test| P
    HF -. secret .-> K[(LLM API key<br/>Space secret)]
```

The image contains the embedding model, so a cold start does not download anything. The
SQLite database lives in `BANKASSIST_DATA_DIR`; on free hosting it is ephemeral. The
Docker image therefore includes a prebuilt index, and each fresh container starts from a copy of it.

## 7. Key design decisions

| Decision | Reason |
|---|---|
| Local FastEmbed model instead of a hosted embedding API | Free, no key for recruiters, deterministic evaluation |
| Exact NumPy search instead of an ANN index | A few thousand chunks fit in memory; exact search makes evaluation reproducible |
| Hybrid dense + BM25 ranking | Exact terms such as form numbers (AB-F-221) and "RENTAS" are better matched lexically |
| Two-signal relevance gate before generation | Stops the LLM from being asked questions the knowledge base cannot answer, and saves tokens |
| Citation label validation after generation | A label that does not exist among the sources is removed and the answer is flagged |
| SQLite | Zero-configuration persistence that is adequate for a single-instance demo |
| Pluggable providers (Azure OpenAI / OpenAI-compatible / Ollama) | Same code runs on a cloud LLM or a fully local model |
