# BankAssist AI

**Intelligent banking knowledge assistant — answers from policy and procedure documents, with a citation for every fact.**

![BankAssist AI answering a corporate account opening question with cited sources](docs/screenshots/02-answer-with-citations.png)

| | |
|---|---|
| **Category** | Generative AI · Large Language Models · Retrieval-Augmented Generation |
| **Stack** | Python · FastAPI · FastEmbed (BGE-small) · SQLite · React · TypeScript · Docker |
| **CI** | [![CI](https://github.com/Blackstall/bankassist-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Blackstall/bankassist-ai/actions/workflows/ci.yml) |
| **Live demo** | https://bankassist-ai-1ohn.onrender.com (Render free tier: first visit after idle takes ~1 minute to wake; extractive mode) |
| **Data** | 100% synthetic documents for a fictional bank ("Anggerik Bank") |

> An independent AI engineering proof of concept developed for professional portfolio and educational
> purposes using synthetic or publicly available data. This application is not affiliated with or
> endorsed by any financial institution.

---

## 1. Project overview

BankAssist AI is a retrieval-augmented generation (RAG) assistant for corporate banking operations
staff. An officer asks a question in plain English — *"When is a call-back verification
mandatory?"* — and BankAssist:

1. searches an indexed knowledge base of procedures, FAQs and advisories,
2. decides whether the retrieved passages are relevant enough to answer at all,
3. produces an answer that uses only those passages and cites each one, and
4. records the question, answer, sources, latency and user feedback in an audit trail.

## 2. Application screenshots

| Cited answer from a PDF source | Out-of-scope question refused |
|---|---|
| ![Answer from a PDF with page citation](docs/screenshots/03-pdf-source.png) | ![Insufficient information response](docs/screenshots/04-insufficient-information.png) |
| **Live monitoring** | **Knowledge base management** |
| ![Monitoring dashboard](docs/screenshots/05-monitoring.png) | ![Knowledge base tab](docs/screenshots/06-knowledge-base.png) |
| **Append-only audit log** | **Mobile layout** |
| ![Audit log](docs/screenshots/07-audit-log.png) | ![Mobile layout](docs/screenshots/08-mobile.png) |

## 3. Live demo

Live at **https://bankassist-ai-1ohn.onrender.com** on Render's free Docker tier ([render.yaml](render.yaml)). The free service sleeps when
idle, so the first request can take about a minute. It runs in extractive mode (no LLM key is configured). To run
the same demo locally see [Installation](#10-installation). The primary demo takes about 90 seconds:

1. Click the sample question **"What documents are required to open a corporate account for a Sdn Bhd?"**
2. Click a citation chip (`S1`) to open the exact source passage and its similarity score.
3. Click the **Out of scope** sample (mortgage rate) and observe the *Insufficient information* response.
4. Mark an answer as helpful, then open **Monitoring** and **Audit log**.
5. Upload a document of your own in **Knowledge base** and ask about it; use **Reset demo** to clean up.

## 4. Business problem

Corporate banking operations depend on a large body of internal guidance: onboarding checklists,
fraud escalation procedures, payment cut-offs, product FAQs and regulatory summaries. Officers
often need one precise fact (a threshold, a time limit, a form number, who must approve) while a
customer or a case is waiting. Searching long documents by hand is slow, and answers given from
memory can be inconsistent.

Generative AI can help, but a general-purpose chatbot is not acceptable in a bank: it can invent
plausible but wrong procedures, and it gives no way to check where an answer came from.

## 5. Proposed solution

BankAssist constrains the language model to the bank's own documents and makes every answer
verifiable.

```mermaid
flowchart LR
    Q[Officer question] --> R[Hybrid retrieval<br/>semantic + keyword]
    R --> G{Relevant enough?}
    G -- no --> N[“Insufficient information”<br/>no model call]
    G -- yes --> L[LLM answers only from<br/>numbered sources]
    L --> C[Citation check]
    C --> A[Answer + clickable sources]
    A --> H[Officer verifies and decides]
```

| Automated | Requires human judgement |
|---|---|
| Finding relevant passages across documents | Deciding what action to take on a case |
| Drafting a concise answer with citations | Checking the cited passage before acting |
| Refusing questions the documents do not cover | Updating the source documents when they are wrong |
| Logging every interaction for review | Reviewing negative feedback and audit events |

The assistant is decision *support*. Its system prompt forbids it from approving, rejecting,
blocking or authorising anything.

## 6. Key features

| Feature | Implementation | Business value |
|---|---|---|
| Conversational interface | React chat with conversation history stored in SQLite; follow-up questions are rewritten into standalone queries | Natural interaction; context carries across questions |
| Document upload | `POST /api/documents`; PDF, Markdown, TXT; size, type, encoding and duplicate (SHA-256) checks | Teams can add new procedures without a developer |
| PDF processing | pypdf text extraction per page; repeated running headers removed; numbered headings detected; lines reflowed | Citations point to the exact page |
| Structure-aware chunking | Split by heading/page, then ~900-char packing with 150-char overlap; tables flattened into `Header: value` rows | Chunks keep their meaning and context |
| Embeddings | FastEmbed `BAAI/bge-small-en-v1.5` (384-dim, ONNX on CPU) with query instruction prefix | Free, private, no external API |
| Vector search | Exact cosine search over an in-memory matrix, fused with BM25 (α = 0.75) | Handles both paraphrases and exact terms like `AB-F-221` |
| Retrieval-augmented generation | Numbered source blocks `[S1]…[S4]` and strict grounding rules in the system prompt | Answers reflect bank documents, not model memory |
| Source citations | Clickable `S#` chips; side panel shows document, page/section, passage and similarity | Every fact can be verified in seconds |
| Insufficient-information handling | Pre-generation relevance gate + `INSUFFICIENT_INFORMATION` sentinel from the model | Fewer confident wrong answers |
| Citation validation | Labels that do not match a retrieved source are stripped; uncited answers flagged *Unverified* | Detects a common hallucination pattern |
| Response feedback | Helpful / Not helpful per answer, stored and aggregated | Signals which answers or documents need attention |
| Audit logs | Append-only `audit_log` table protected by SQLite triggers | Traceability for governance review |
| Latency monitoring | Retrieval, generation and total time per answer; p50/p95 and a latency chart | Performance visibility |
| Demo reset | Removes uploads and conversations; audit history is kept | Repeatable demonstrations |

## 7. Technology stack

| Layer | Technology | Why |
|---|---|---|
| Frontend | React 18, TypeScript, Vite, hand-written CSS | Typed, fast build, no UI framework lock-in |
| Backend | Python 3.12, FastAPI, Pydantic | Typed request validation and automatic OpenAPI docs |
| Database | SQLite (WAL mode) | Zero-configuration persistence for documents, vectors, chats and audit |
| AI / ML | FastEmbed + ONNX Runtime, BGE-small-en-v1.5; Azure OpenAI, any OpenAI-compatible API, or Ollama | Local embeddings; choice of cloud or local LLM |
| Retrieval | NumPy cosine search + custom BM25 | Simple, exact and reproducible at this scale |
| Data engineering | pypdf, custom chunker, fpdf2 for synthetic PDFs | Transparent ingestion pipeline |
| DevOps | Docker multi-stage build, Docker Compose, GitHub Actions | One-container deployment, automated tests and evaluation |
| Cloud | Render (Docker, free tier), Azure OpenAI (optional) | Free hosting; enterprise LLM option |
| Monitoring | Built-in metrics endpoint and dashboard, append-only audit log | Observability without extra services |

## 8. Architecture

See **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** for system, data-flow, sequence, database and
deployment diagrams.

```
bankassist-ai/
├── backend/app/
│   ├── main.py          FastAPI routes, rate limiting, static frontend
│   ├── service.py       use cases: ask, upload, feedback, metrics, audit, reset
│   ├── rag.py           query rewrite, relevance gate, generation, citation validation
│   ├── vectorstore.py   SQLite-backed vectors, hybrid dense + BM25 search
│   ├── ingestion.py     PDF/Markdown/TXT parsing and chunking
│   ├── embeddings.py    FastEmbed wrapper (+ hashing embedder for tests)
│   ├── llm.py           Azure OpenAI / OpenAI-compatible / Ollama providers
│   ├── prompts.py       system prompt and source formatting
│   ├── db.py            schema, append-only audit triggers
│   └── config.py        environment configuration
├── backend/tests/       27 pytest tests (ingestion, RAG logic, API)
├── frontend/src/        React + TypeScript UI
├── knowledge_base/source/  7 Markdown + 2 PDF synthetic documents
├── eval/                golden set (47 questions) and evaluation harness
├── scripts/generate_pdfs.py  reproducible synthetic PDF generator
└── Dockerfile, docker-compose.yml, .github/workflows/ci.yml
```

## 9. AI implementation

**Embeddings.** Each chunk is embedded as `"<document title> > <section>\n<chunk text>"`. Adding the
title and heading lets a short FAQ answer such as *"The minimum bank guarantee amount is RM 5,000"*
still match questions phrased around "bank guarantee". Queries use BGE's retrieval instruction
(FastEmbed `query_embed`), passages use `passage_embed`; vectors are L2-normalised so a dot product
is cosine similarity.

**Hybrid retrieval.** Ranking score = `0.75 × cosine + 0.25 × BM25/max(BM25)`. Dense similarity
handles paraphrases ("how long before money to a new payee is released" → cooling-off period);
BM25 rewards exact identifiers that embeddings blur (form numbers, `RENTAS`, `S2`).

**Relevance gate.** Before any generation, the pipeline answers only if the best chunk's cosine
similarity is ≥ 0.72, *or* it is ≥ 0.55 **and** at least 60% of the question's content words appear
in the retrieved chunks. The second signal rejects banking-sounding questions whose nearest
passages are about something else (e.g. "mortgage interest rate" retrieves a bank-guarantee chunk
at 0.65 similarity, but none of "mortgage", "interest" or "home loans" appear in it). The thresholds were chosen by grid search on a *tune* split and reported on a
held-out *test* split (`python eval/run_eval.py --sweep`).

**Prompting.** The system prompt (`backend/app/prompts.py`) requires the model to use only the
numbered sources, cite each fact as `[S#]`, return the exact token `INSUFFICIENT_INFORMATION` when
the sources are not enough, treat source text as data rather than instructions (prompt-injection
mitigation), and never approve or block anything. Temperature defaults to 0.1.

**Post-processing.** `validate_citations` removes any `[S#]` label that is not one of the
retrieved sources and marks the answer *grounded* only if at least one valid citation remains.

**Extractive mode.** With no LLM configured, the answer is assembled from the highest-scoring
sentences, table rows or list blocks in the retrieved chunks (70% semantic, 30% keyword overlap),
each with its citation. This mode is clearly labelled in the interface.

## 10. Installation

Prerequisites: Python 3.12, Node.js 20+.

```bash
git clone https://github.com/Blackstall/bankassist-ai.git
cd bankassist-ai
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
uvicorn app.main:app --app-dir backend --port 8000
```

Open http://localhost:8000. On first start the embedding model (~130 MB) is downloaded once and
the 9 seed documents are indexed.

**Free local LLM (recommended):** install [Ollama](https://ollama.com), run
`ollama pull llama3.2:3b`, and restart the app. With `LLM_PROVIDER=auto` (the default) it detects
the model, and the header badge changes to `LLM · llama3.2:3b`. No API key is needed.

Frontend development with hot reload: run the API as above, then `cd frontend && npm run dev`
and open http://localhost:5173 (API calls are proxied).

## 11. Configuration

Copy `.env.example` to `.env`. Choose **one** generation provider:

| Provider | Variables |
|---|---|
| Azure OpenAI | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT` |
| OpenAI-compatible (OpenAI, Groq, Gemini, OpenRouter, LM Studio) | `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL` |
| Ollama (local) | `OLLAMA_BASE_URL`, `OLLAMA_MODEL` (e.g. `llama3.2:3b`) |
| None | Extractive mode |

`LLM_PROVIDER=auto` uses the first configured option in the order Azure → OpenAI-compatible →
Ollama (if reachable) → extractive. Retrieval and guardrail settings are listed in `.env.example`.

## 12. Usage

* **Ask** — type a question or click a sample; press Enter to send, Shift+Enter for a new line.
* **Verify** — click any `S#` chip; the Sources tab highlights the passage, file, page and similarity.
* **Follow up** — ask "and for high-risk customers?" in the same conversation.
* **Add knowledge** — Knowledge base tab → Choose file (PDF with a text layer, Markdown or TXT).
* **Review** — Monitoring shows counts, latency percentiles and feedback; Audit log lists events.
* **Deep links** — `/?ask=<question>&tab=monitoring` runs a question on load (useful for demos).

## 13. API documentation

Interactive OpenAPI docs: `http://localhost:8000/docs`. Example:

```bash
curl -s -X POST localhost:8000/api/chat -H "Content-Type: application/json" \
  -d '{"question": "What is the cut-off time for RENTAS payments?"}'
```

```json
{
  "conversation_id": "conv_…",
  "message_id": "msg_…",
  "answer": "…3:00 pm. [S1]",
  "status": "answered",
  "mode": "llm",
  "citations": [{"label": "S1", "filename": "payment-operations-procedure.md",
                 "section": "1. Payment channels", "dense_score": 0.65, "cited": true}],
  "grounded": true,
  "retrieval_ms": 8.1, "generation_ms": 59.0, "total_ms": 67.4
}
```

(Response abbreviated.) The full endpoint list is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#5-api).

## 14. Evaluation results

Measured on 2 December 2026 with `python eval/run_eval.py` on a CPU laptop (16 GB RAM, no GPU):
embedding model BAAI/bge-small-en-v1.5, 9 documents, 73 chunks. Two generation modes were
evaluated: **LLM mode** with `llama3.2:3b` running locally in Ollama 0.40.19, and **extractive
mode** (no LLM). Golden set: 35 answerable questions, each with an expected source document and
expected facts, plus 12 questions the knowledge base cannot answer. Gate thresholds were tuned on
the *tune* split (14 answerable + 5 unanswerable) and are reported on the held-out *test* split
(21 answerable + 7 unanswerable).

**Retrieval and relevance gate** (the same in both modes):

| Metric | All (47) | Held-out test (28) |
|---|---|---|
| Retrieval hit@1 (expected document ranked first) | 0.971 | 0.952 |
| Retrieval hit@4 | 1.000 | 1.000 |
| Mean reciprocal rank | 0.986 | 0.976 |
| Answerable questions answered | 1.000 | 1.000 |

**Answer quality by generation mode:**

| Metric | LLM · llama3.2:3b — all | LLM — test | Extractive — all | Extractive — test |
|---|---|---|---|---|
| Unanswerable questions correctly refused | **1.000** (12/12) | **1.000** (7/7) | 0.917 (11/12) | 0.857 (6/7) |
| Answer correctness (all expected facts present) | **1.000** | **1.000** | 0.829 | 0.810 |
| Citation precision (cited sources from expected document) | **1.000** | **1.000** | 0.767 | 0.714 |
| Groundedness (answers with ≥ 1 valid citation) | 0.971 | 0.952 | 1.000 | 1.000 |
| End-to-end latency p50 / p95 | 2.44 s / 2.86 s | 2.43 s / 2.86 s | 39 ms / 76 ms | 41 ms / 85 ms |

**How to read these numbers.**

* *Answer correctness* is an automatic check that every expected fact string (for example
  "10 business days" or "AB-F-221") appears in the answer. It does not catch an answer that
  contains the right fact plus an incorrect extra claim. I read the LLM answers manually as a spot
  check and found no incorrect claims, but that check was informal.
* *Refusals:* in LLM mode the model's own `INSUFFICIENT_INFORMATION` reply refuses the one
  question that gets past the relevance gate ("How do I apply for a personal loan?"). That is why
  LLM mode reaches 12/12 while extractive mode answers it.
* *Groundedness below 1.0:* in each LLM run, one correct answer came back with no citation. It was
  a different question in different runs, which is ordinary model variance. The interface marks
  such answers as **Unverified — no valid citation** instead of hiding the problem.
* *Run-to-run variation:* with temperature 0.1, repeated LLM runs differed slightly. Groundedness
  ranged from 0.971 to 1.000 and citation precision from 0.986 to 1.000 across the runs.
* *Latency* is dominated by CPU generation in the 3B model; retrieval p50 is about 5–8 ms. A
  hosted LLM API or a GPU would be much faster.

**Bugs found by evaluating with a real LLM**, both fixed and covered by tests:

1. The model sometimes wrote `INSUFFICIENT INFORMATION` with a space, which an exact-match check
   missed, so a refusal was counted as an answer. Detection now accepts common variants
   (`is_insufficient`).
2. The model sometimes wrote `[Source: S1]` instead of `[S1]`. Citation variants are now
   normalised before validation (`normalise_citations`).

**Limitations of the evaluation.** The golden set is small and was written by the same author as
the documents. The results show that the pipeline works as designed on this data. They do not show
how it would perform on a real bank's document collection. Raw per-question results are in
`eval/results/`.

Automated tests: `cd backend && python -m pytest` → **27 passed** (ingestion, citation validation
and normalisation, abstention detection, relevance gate, LLM failure recovery, follow-up rewriting,
upload/delete/reset, input validation, rate limiting, audit-log immutability).

## 15. Security considerations

| Control | Implementation |
|---|---|
| Synthetic data only | All documents describe a fictional bank and carry a "FICTIONAL DOCUMENT" banner |
| Secrets | API keys only from environment variables; `.env` is git-ignored; keys never logged |
| Input validation | Pydantic schemas; question ≤ 1,000 characters; upload type, size (10 MB), UTF-8 and duplicate checks; filename sanitised |
| Prompt injection | Retrieved text is labelled as reference material and the model is told to ignore instructions inside it |
| Hallucination controls | Relevance gate, model abstention sentinel, citation validation, *Unverified* flag |
| Human oversight | Answers are advisory; prompt forbids approving, blocking or authorising |
| Audit logging | Append-only table enforced by database triggers; actor, question, sources, status, latency |
| Abuse protection | 20 questions per minute per client IP; upload count limit |
| HTTP hardening | `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`; generic 500 responses |
| Container | Non-root user, slim base image, model baked in at build time |

**Additional controls needed for a real deployment:** single sign-on with role-based access and
per-document permissions (filtering retrieval by the user's entitlements), encryption at rest,
data-loss-prevention scanning of uploads, PII redaction in logs, a managed database with backups,
centralised log shipping (SIEM), model risk management sign-off, red-team testing for prompt
injection, and a document owner workflow to keep sources current.

## 16. Deployment

**Docker (any host):**

```bash
docker build -t bankassist-ai .
docker run -p 7860:7860 --env-file .env bankassist-ai
```

**Docker Compose with a local Ollama model:**

```bash
docker compose up --build
docker compose exec ollama ollama pull llama3.2:3b
```

**Render (free):** [render.yaml](render.yaml) is a Render Blueprint. In Render choose
*New → Blueprint*, select this repository and apply; Render builds the Dockerfile and checks
`/api/health`. Optionally add an LLM key (for example a free Groq key with `OPENAI_BASE_URL`) as a
secret environment variable so visitors never need their own key. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

Status: the Docker image is **built and smoke-tested in GitHub Actions on every push**; the CI
`docker` job starts the container and checks that `/api/chat` returns a cited answer. The first run
passed on 2 December 2026. Docker Compose with Ollama has not been run yet. The public Render
deployment was verified on 2 December 2026: `/api/health` returned 73 chunks, a sample question
returned a cited answer, and the mortgage question returned *Insufficient information*.

## 17. Limitations

* Synthetic, small knowledge base (9 documents, 73 chunks); results will differ on real collections.
* No OCR: scanned PDFs without a text layer are rejected with an explanatory message.
* No authentication or document-level permissions; the actor name is a demo header.
* LLM-mode evaluation used a small local model (llama3.2:3b) and an automatic fact-match check; no LLM-as-judge or formal human review yet.
* CPU generation with a 3B model takes about 2.5 s per answer.
* Exact in-memory search is appropriate up to tens of thousands of chunks, not millions.
* SQLite and the in-memory rate limiter assume a single instance.
* English only.

## 18. Future improvements

* **Evaluation:** LLM-as-judge for claim-level faithfulness, formal human review, larger golden set, comparison across models.
* **Retrieval:** cross-encoder re-ranking; metadata filters (document type, owner, effective date).
* **Scalability:** PostgreSQL + pgvector or Azure AI Search; background ingestion queue.
* **Security:** Entra ID / OIDC sign-in, role-based document access, PII redaction.
* **Monitoring:** Prometheus metrics and OpenTelemetry traces; alerting on error rate and latency.
* **Governance:** document versioning and expiry, feedback review workflow, model cards.
* **UX:** streaming responses, OCR for scanned documents, Bahasa Malaysia support.

## 19. Licence

Released under the [MIT License](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
for dependency licences and the acknowledgement of the reference architecture.
