import { useRef, useState } from "react";
import { api, ApiError } from "../api";
import type { AuditEvent, Citation, DocumentInfo, Metrics } from "../types";

/* ---------------------------------------------------------------- Sources */
export function SourcesPanel({ citations, focus }: { citations: Citation[] | null; focus: string | null }) {
  if (!citations) {
    return <p className="muted pad">Select an answer to see the passages it was based on.</p>;
  }
  if (citations.length === 0) {
    return <p className="muted pad">No passages were retrieved for this question.</p>;
  }
  const ordered = [...citations].sort((a, b) => Number(b.cited) - Number(a.cited));
  return (
    <div className="source-list">
      <p className="panel-note">
        Retrieved passages ranked by hybrid relevance. <strong>Cited</strong> passages were referenced in the answer.
      </p>
      {ordered.map((c) => (
        <article
          key={c.label}
          id={`source-${c.label}`}
          className={`source-card${c.cited ? " cited" : ""}${focus === c.label ? " focused" : ""}`}
        >
          <header>
            <span className="source-label">{c.label}</span>
            <div className="source-title">
              <strong>{c.title}</strong>
              <span className="mono small muted">
                {c.filename}
                {c.page ? ` · page ${c.page}` : ""}
              </span>
            </div>
            {c.cited && <span className="tag tag-ok">Cited</span>}
          </header>
          {c.section && <div className="source-section">{c.section}</div>}
          <p className="source-snippet">{c.snippet}</p>
          <div className="score-row" title="Cosine similarity between the question and this passage">
            <span className="small muted">Semantic similarity</span>
            <div className="bar"><div style={{ width: `${Math.max(0, Math.min(1, c.dense_score)) * 100}%` }} /></div>
            <span className="mono small">{c.dense_score.toFixed(3)}</span>
          </div>
        </article>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------- Knowledge base */
export function KnowledgePanel({
  documents,
  maxMb,
  onChange,
}: {
  documents: DocumentInfo[];
  maxMb: number;
  onChange: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  async function upload(file: File) {
    setBusy(true);
    setMessage(null);
    try {
      const doc = await api.upload(file);
      setMessage({ kind: "ok", text: `Indexed “${doc.title}” into ${doc.chunk_count} chunks.` });
      onChange();
    } catch (e) {
      setMessage({ kind: "err", text: e instanceof ApiError ? e.message : "Upload failed." });
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  async function remove(doc: DocumentInfo) {
    try {
      await api.deleteDocument(doc.id);
      onChange();
    } catch (e) {
      setMessage({ kind: "err", text: e instanceof ApiError ? e.message : "Delete failed." });
    }
  }

  const totalChunks = documents.reduce((n, d) => n + d.chunk_count, 0);
  return (
    <div className="pad">
      <div
        className={`dropzone${busy ? " busy" : ""}`}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          const f = e.dataTransfer.files?.[0];
          if (f) upload(f);
        }}
      >
        <p>
          <strong>Add a document</strong>
          <br />
          <span className="small muted">PDF (text layer), Markdown or TXT · max {maxMb} MB · synthetic data only</span>
        </p>
        <button className="btn btn-secondary" disabled={busy} onClick={() => input.current?.click()}>
          {busy ? "Processing…" : "Choose file"}
        </button>
        <input
          ref={input}
          type="file"
          accept=".pdf,.md,.markdown,.txt"
          hidden
          onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
        />
      </div>
      {busy && <p className="small muted">Parsing, chunking and embedding locally…</p>}
      {message && <p className={`notice ${message.kind === "ok" ? "notice-ok" : "notice-err"}`}>{message.text}</p>}

      <div className="kb-summary small muted">
        {documents.length} documents · {totalChunks} indexed chunks
      </div>
      <ul className="doc-list">
        {documents.map((d) => (
          <li key={d.id}>
            <span className={`doc-type ${d.doc_type}`}>{d.doc_type === "pdf" ? "PDF" : d.doc_type === "markdown" ? "MD" : "TXT"}</span>
            <div className="doc-meta">
              <strong>{d.title}</strong>
              <span className="small muted">
                {d.chunk_count} chunks{d.doc_type === "pdf" ? ` · ${d.pages} pages` : ""} · {d.origin === "seed" ? "Seed" : "Uploaded"}
              </span>
            </div>
            {d.origin === "upload" && (
              <button className="btn-link danger" onClick={() => remove(d)} aria-label={`Remove ${d.title}`}>
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

/* --------------------------------------------------------------- Monitoring */
function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="kpi" title={hint}>
      <span className="kpi-label">{label}</span>
      <span className="kpi-value">{value}</span>
    </div>
  );
}

const ms = (v: number | null) => (v == null ? "—" : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`);
const rate = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

export function MonitoringPanel({ metrics }: { metrics: Metrics | null }) {
  if (!metrics) return <p className="muted pad">Loading metrics…</p>;
  const max = Math.max(1, ...metrics.recent.map((r) => r.total_ms));
  return (
    <div className="pad">
      <div className="kpi-grid">
        <Kpi label="Questions" value={String(metrics.questions)} />
        <Kpi label="Answered" value={String(metrics.answered)} />
        <Kpi label="Insufficient info" value={String(metrics.insufficient_information)} hint="Questions the assistant declined to answer" />
        <Kpi label="Errors" value={String(metrics.errors)} />
        <Kpi label="Latency p50" value={ms(metrics.latency_ms.total_p50)} />
        <Kpi label="Latency p95" value={ms(metrics.latency_ms.total_p95)} />
        <Kpi label="Retrieval p50" value={ms(metrics.latency_ms.retrieval_p50)} />
        <Kpi label="Generation p50" value={ms(metrics.latency_ms.generation_p50)} />
        <Kpi label="Grounded answers" value={rate(metrics.grounded_rate)} hint="Answers with at least one valid citation" />
        <Kpi
          label="Feedback"
          value={metrics.feedback.count ? `${metrics.feedback.positive} up / ${metrics.feedback.negative} down` : "—"}
        />
      </div>
      <h4 className="section-title">Response latency — last {metrics.recent.length} answers</h4>
      {metrics.recent.length === 0 ? (
        <p className="small muted">Ask a question to start collecting latency data.</p>
      ) : (
        <div className="latency-chart" role="img" aria-label="Bar chart of recent response latencies">
          {metrics.recent.map((r, i) => (
            <div
              key={i}
              className={`lat-bar ${r.status}`}
              style={{ height: `${Math.max(4, (r.total_ms / max) * 100)}%` }}
              title={`${ms(r.total_ms)} · ${r.status.replace(/_/g, " ")}`}
            />
          ))}
        </div>
      )}
      <div className="legend small muted">
        <span><i className="sw answered" /> answered</span>
        <span><i className="sw insufficient_information" /> insufficient info</span>
        <span><i className="sw error" /> error</span>
      </div>
      <p className="small muted">Index: {metrics.documents} documents, {metrics.chunks} chunks.</p>
    </div>
  );
}

/* ---------------------------------------------------------------- Audit log */
export function AuditPanel({ events }: { events: AuditEvent[] }) {
  return (
    <div className="pad">
      <p className="panel-note">Append-only log. Every question, upload, deletion, feedback and reset is recorded.</p>
      <table className="audit-table">
        <thead>
          <tr>
            <th>Time (UTC)</th>
            <th>Event</th>
            <th>Detail</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id}>
              <td className="mono small">{e.ts.slice(11, 19)}</td>
              <td>
                <span className="event-name">{e.event}</span>
                <span className="small muted block">{e.actor}</span>
              </td>
              <td className="small">{summarise(e)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function summarise(e: AuditEvent): string {
  const d = e.details as Record<string, unknown>;
  switch (e.event) {
    case "chat.answered":
      return `“${String(d.question).slice(0, 70)}” → ${String(d.status).replace(/_/g, " ")} (${d.total_ms} ms)`;
    case "document.uploaded":
    case "document.seeded":
      return `${d.filename} · ${d.chunks} chunks`;
    case "document.deleted":
      return String(d.filename);
    case "feedback.recorded":
      return d.rating === 1 ? "Helpful" : "Not helpful";
    case "demo.reset":
      return `${d.removed_uploads} uploads, ${d.removed_conversations} conversations removed`;
    case "app.started":
      return `mode ${d.mode}${d.model ? ` · ${d.model}` : ""}`;
    default:
      return JSON.stringify(d).slice(0, 80);
  }
}
