import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { AnswerText } from "./components/AnswerText";
import { AuditPanel, KnowledgePanel, MonitoringPanel, SourcesPanel } from "./components/Panels";
import type { AppConfig, AuditEvent, ConversationSummary, DocumentInfo, Message, Metrics } from "./types";

type Tab = "sources" | "knowledge" | "monitoring" | "audit";

const STATUS_LABEL: Record<string, string> = {
  insufficient_information: "Insufficient information",
  error: "Model unavailable",
};

function Logo() {
  return (
    <svg className="logo" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="7" fill="currentColor" />
      <path d="M8 23V12.5L16 8l8 4.5V23" fill="none" stroke="#fff" strokeWidth="2" strokeLinejoin="round" />
      <path d="M11.5 23v-6.5M16 23v-6.5M20.5 23v-6.5" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
      <circle cx="16" cy="12.6" r="1.6" fill="#7FB2FF" />
    </svg>
  );
}

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [tab, setTab] = useState<Tab>("sources");
  const [selected, setSelected] = useState<string | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  const refreshSide = useCallback(async () => {
    const [c, d, m, a] = await Promise.allSettled([api.conversations(), api.documents(), api.metrics(), api.audit()]);
    if (c.status === "fulfilled") setConversations(c.value);
    if (d.status === "fulfilled") setDocuments(d.value);
    if (m.status === "fulfilled") setMetrics(m.value);
    if (a.status === "fulfilled") setAudit(a.value);
  }, []);

  useEffect(() => {
    api.config().then(setConfig).catch((e) => setError(e.message));
    refreshSide();
  }, [refreshSide]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  // Demo deep links: /?ask=<question>&tab=monitoring — used for guided demos and screenshots.
  const deepLinked = useRef(false);
  useEffect(() => {
    if (!config || deepLinked.current) return;
    deepLinked.current = true;
    const params = new URLSearchParams(window.location.search);
    const t = params.get("tab");
    const q = params.get("ask");
    if (q) ask(q).then(() => t && setTab(t as Tab));
    else if (t) setTab(t as Tab);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config]);

  const selectedMessage = messages.find((m) => m.id === selected) ?? null;

  async function ask(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    setBusy(true);
    setError(null);
    setInput("");
    const tempId = `tmp-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: `${tempId}-u`, role: "user", content: q },
      { id: tempId, role: "assistant", content: "", pending: true },
    ]);
    try {
      const r = await api.chat(q, conversationId);
      setConversationId(r.conversation_id);
      const msg: Message = {
        id: r.message_id,
        role: "assistant",
        content: r.answer,
        status: r.status,
        citations: r.citations,
        mode: r.mode,
        model: r.model,
        grounded: r.grounded,
        retrieval_ms: r.retrieval_ms,
        generation_ms: r.generation_ms,
        total_ms: r.total_ms,
        top_score: r.top_score,
      };
      setMessages((prev) => prev.map((m) => (m.id === tempId ? msg : m)));
      setSelected(r.message_id);
      setFocus(null);
      setTab("sources");
    } catch (e) {
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
      setInput(q);
    } finally {
      setBusy(false);
      refreshSide();
    }
  }

  async function openConversation(id: string) {
    setNavOpen(false);
    try {
      const c = await api.conversation(id);
      setConversationId(id);
      setMessages(c.messages);
      const lastAssistant = [...c.messages].reverse().find((m) => m.role === "assistant");
      setSelected(lastAssistant?.id ?? null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load conversation.");
    }
  }

  function newConversation() {
    setConversationId(null);
    setMessages([]);
    setSelected(null);
    setError(null);
    setNavOpen(false);
  }

  async function rate(m: Message, rating: 1 | -1) {
    try {
      await api.feedback(m.id, rating);
      setMessages((prev) => prev.map((x) => (x.id === m.id ? { ...x, feedback: rating } : x)));
      refreshSide();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save feedback.");
    }
  }

  async function resetDemo() {
    if (!window.confirm("Reset the demo? This removes uploaded documents and all conversations. The audit log is kept.")) return;
    try {
      await api.reset();
      newConversation();
      refreshSide();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Reset failed.");
    }
  }

  function showSource(messageId: string, label: string) {
    setSelected(messageId);
    setFocus(label);
    setTab("sources");
    setPanelOpen(true);
    setTimeout(() => document.getElementById(`source-${label}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 50);
  }

  const modeBadge =
    config?.mode === "llm" ? (
      <span className="badge badge-llm" title={`Answers generated by ${config.provider}`}>
        LLM · {config.model}
      </span>
    ) : config ? (
      <span className="badge badge-extractive" title="No LLM is configured. Answers quote the most relevant retrieved passages.">
        Extractive mode · no LLM configured
      </span>
    ) : null;

  return (
    <div className="app">
      <header className="topbar">
        <button className="icon-btn only-mobile" onClick={() => setNavOpen(!navOpen)} aria-label="Toggle navigation">
          ☰
        </button>
        <div className="brand">
          <Logo />
          <div>
            <div className="brand-name">BankAssist AI</div>
            <div className="brand-tag">Banking knowledge assistant · synthetic demo</div>
          </div>
        </div>
        <div className="topbar-right">
          {modeBadge}
          <button className="btn btn-ghost" onClick={resetDemo}>
            Reset demo
          </button>
          <button className="btn btn-ghost only-narrow" onClick={() => setPanelOpen(!panelOpen)}>
            {panelOpen ? "Close panel" : "Insights"}
          </button>
        </div>
      </header>

      <div className="layout">
        <nav className={`sidebar${navOpen ? " open" : ""}`}>
          <button className="btn btn-primary full" onClick={newConversation}>
            New conversation
          </button>
          <h3 className="nav-title">Recent conversations</h3>
          {conversations.length === 0 && <p className="small muted">No conversations yet.</p>}
          <ul className="conv-list">
            {conversations.map((c) => (
              <li key={c.id}>
                <button className={c.id === conversationId ? "active" : ""} onClick={() => openConversation(c.id)}>
                  <span className="conv-title">{c.title}</span>
                  <span className="small muted">{Math.floor(c.message_count / 2)} {Math.floor(c.message_count / 2) === 1 ? "question" : "questions"}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="sidebar-foot small muted">
            Fictional documents of “Anggerik Bank”. Not affiliated with any financial institution.
          </div>
        </nav>

        <main className="chat">
          <div className="messages">
            {messages.length === 0 && (
              <section className="empty">
                <h1>Ask the corporate banking knowledge base</h1>
                <p className="muted">
                  BankAssist retrieves passages from {documents.length || "the"} indexed procedures, FAQs and advisories,
                  answers only from those passages, and cites every source. When the knowledge base does not cover a
                  question, it says so instead of guessing.
                </p>
                <div className="steps small">
                  <span>1 · Pick a sample question or type your own</span>
                  <span>2 · Click a citation chip to inspect the source passage</span>
                  <span>3 · Rate the answer, then open Monitoring and Audit log</span>
                </div>
                <div className="samples">
                  {config?.sample_questions.map((q, i) => (
                    <button key={q} className="sample" onClick={() => ask(q)} disabled={busy}>
                      {i === config.sample_questions.length - 1 && <span className="tag tag-warn">Out of scope</span>}
                      {q}
                    </button>
                  ))}
                </div>
              </section>
            )}

            {messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="msg-user">
                  <div>{m.content}</div>
                </div>
              ) : (
                <article
                  key={m.id}
                  className={`msg-assistant${selected === m.id ? " selected" : ""}${m.status && m.status !== "answered" ? ` status-${m.status}` : ""}`}
                  onClick={() => !m.pending && setSelected(m.id)}
                >
                  {m.pending ? (
                    <div className="loading" role="status">
                      <span className="dot" />
                      <span className="dot" />
                      <span className="dot" />
                      <span className="small muted">Retrieving sources and drafting an answer…</span>
                    </div>
                  ) : (
                    <>
                      {m.status && STATUS_LABEL[m.status] && (
                        <span className={`tag ${m.status === "error" ? "tag-err" : "tag-warn"}`}>{STATUS_LABEL[m.status]}</span>
                      )}
                      {m.status === "answered" && m.grounded === false && (
                        <span className="tag tag-err" title="The answer did not cite any retrieved source">Unverified — no valid citation</span>
                      )}
                      <AnswerText text={m.content} onCite={(label) => showSource(m.id, label)} />
                      <footer className="msg-meta">
                        <span className="mono small muted">
                          {m.total_ms != null && `${Math.round(m.total_ms)} ms`}
                          {m.retrieval_ms != null && ` · retrieval ${Math.round(m.retrieval_ms)} ms`}
                          {m.top_score != null && ` · top similarity ${m.top_score.toFixed(2)}`}
                          {m.mode && ` · ${m.mode === "llm" ? m.model : "extractive"}`}
                        </span>
                        <span className="feedback">
                          <button
                            className={`fb${m.feedback === 1 ? " on" : ""}`}
                            onClick={(e) => { e.stopPropagation(); rate(m, 1); }}
                            aria-label="Helpful"
                            title="Helpful"
                          >
                            ▲ Helpful
                          </button>
                          <button
                            className={`fb${m.feedback === -1 ? " on neg" : ""}`}
                            onClick={(e) => { e.stopPropagation(); rate(m, -1); }}
                            aria-label="Not helpful"
                            title="Not helpful"
                          >
                            ▼ Not helpful
                          </button>
                        </span>
                      </footer>
                    </>
                  )}
                </article>
              ),
            )}
            <div ref={bottom} />
          </div>

          {error && (
            <div className="notice notice-err composer-error" role="alert">
              {error}
              <button className="btn-link" onClick={() => setError(null)}>Dismiss</button>
            </div>
          )}
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              ask(input);
            }}
          >
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  ask(input);
                }
              }}
              maxLength={1000}
              rows={2}
              placeholder="Ask about account opening, fraud escalation, payments, trade finance…"
              aria-label="Question"
            />
            <button className="btn btn-primary" disabled={busy || !input.trim()}>
              {busy ? "Working…" : "Ask"}
            </button>
          </form>
          <p className="disclaimer small muted">
            Answers are generated from synthetic documents for demonstration. Verify against the source before acting.
          </p>
        </main>

        <aside className={`insights${panelOpen ? " open" : ""}`}>
          <div className="tabs" role="tablist">
            {(
              [
                ["sources", "Sources"],
                ["knowledge", "Knowledge base"],
                ["monitoring", "Monitoring"],
                ["audit", "Audit log"],
              ] as [Tab, string][]
            ).map(([k, label]) => (
              <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>
                {label}
              </button>
            ))}
          </div>
          <div className="tab-body">
            {tab === "sources" && <SourcesPanel citations={selectedMessage?.citations ?? null} focus={focus} />}
            {tab === "knowledge" && (
              <KnowledgePanel documents={documents} maxMb={config?.max_upload_mb ?? 10} onChange={refreshSide} />
            )}
            {tab === "monitoring" && <MonitoringPanel metrics={metrics} />}
            {tab === "audit" && <AuditPanel events={audit} />}
          </div>
        </aside>
      </div>
    </div>
  );
}
