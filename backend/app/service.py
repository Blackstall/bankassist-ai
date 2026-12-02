"""Application service layer: wires the database, vector store and RAG pipeline
and implements the use cases exposed by the API."""

from __future__ import annotations

import json
import logging
import statistics
from dataclasses import asdict
from pathlib import Path

from .config import Settings
from .db import Database, new_id, now_iso
from .embeddings import Embedder
from .ingestion import SUPPORTED_EXTENSIONS, IngestionError, parse_document
from .llm import ChatMessage, LLMProvider
from .rag import AnswerResult, RAGPipeline
from .vectorstore import VectorStore

log = logging.getLogger("bankassist.service")


class NotFound(LookupError):
    pass


class Forbidden(PermissionError):
    pass


class BankAssistService:
    def __init__(self, settings: Settings, embedder: Embedder, llm: LLMProvider | None, db: Database | None = None):
        self.s = settings
        self.db = db or Database(settings.db_path)
        self.embedder = embedder
        self.store = VectorStore(self.db, embedder)
        self.rag = RAGPipeline(settings, self.store, embedder, llm)

    # -- knowledge base --------------------------------------------------
    def seed_knowledge_base(self) -> int:
        """Index every supported file in the seed folder that is not yet indexed."""
        added = 0
        for path in sorted(Path(self.s.kb_dir).glob("*")):
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            data = path.read_bytes()
            try:
                parsed = parse_document(path.name, data, self.s.chunk_chars, self.s.chunk_overlap)
            except IngestionError as exc:
                log.warning("skipping %s: %s", path.name, exc)
                continue
            if self.db.query_one("SELECT id FROM documents WHERE sha256 = ?", (parsed.sha256,)):
                continue
            doc_id = self.store.add_document(parsed, origin="seed", size_bytes=len(data))
            self.db.audit("document.seeded", doc_id=doc_id, filename=path.name, chunks=len(parsed.chunks))
            added += 1
        return added

    def list_documents(self) -> list[dict]:
        return self.db.query(
            "SELECT id, filename, title, doc_type, origin, pages, chunk_count, size_bytes, created_at "
            "FROM documents ORDER BY origin DESC, title"
        )

    def get_document_chunks(self, doc_id: str) -> list[dict]:
        if not self.db.query_one("SELECT id FROM documents WHERE id = ?", (doc_id,)):
            raise NotFound(doc_id)
        return self.db.query("SELECT id, seq, page, section, text FROM chunks WHERE doc_id = ? ORDER BY seq", (doc_id,))

    def upload_document(self, filename: str, data: bytes, actor: str) -> dict:
        if len(data) > self.s.max_upload_mb * 1024 * 1024:
            raise IngestionError(f"File exceeds the {self.s.max_upload_mb:g} MB limit.")
        uploads = self.db.query_one("SELECT COUNT(*) AS n FROM documents WHERE origin = 'upload'")["n"]
        if uploads >= self.s.max_uploaded_docs:
            raise IngestionError("Upload limit reached for this demo. Use Reset demo to clear uploads.")
        safe_name = Path(filename).name[:120] or "upload"
        parsed = parse_document(safe_name, data, self.s.chunk_chars, self.s.chunk_overlap)
        existing = self.db.query_one("SELECT id, title FROM documents WHERE sha256 = ?", (parsed.sha256,))
        if existing:
            raise IngestionError(f"This document is already indexed as '{existing['title']}'.")
        doc_id = self.store.add_document(parsed, origin="upload", size_bytes=len(data))
        self.db.audit("document.uploaded", actor=actor, doc_id=doc_id, filename=safe_name,
                      sha256=parsed.sha256, chunks=len(parsed.chunks), pages=parsed.pages)
        return self.db.query_one("SELECT * FROM documents WHERE id = ?", (doc_id,))

    def delete_document(self, doc_id: str, actor: str) -> None:
        doc = self.db.query_one("SELECT id, origin, filename FROM documents WHERE id = ?", (doc_id,))
        if not doc:
            raise NotFound(doc_id)
        if doc["origin"] == "seed":
            raise Forbidden("Seed documents cannot be deleted in the demo.")
        self.store.delete_document(doc_id)
        self.db.audit("document.deleted", actor=actor, doc_id=doc_id, filename=doc["filename"])

    # -- chat ----------------------------------------------------------------
    def _history(self, conversation_id: str) -> list[ChatMessage]:
        rows = self.db.query(
            "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY created_at", (conversation_id,)
        )
        return [ChatMessage(r["role"], r["content"]) for r in rows]

    def ask(self, question: str, conversation_id: str | None, actor: str) -> tuple[str, str, AnswerResult]:
        question = question.strip()
        if not question:
            raise ValueError("Question must not be empty.")
        if len(question) > self.s.max_question_chars:
            raise ValueError(f"Question must be at most {self.s.max_question_chars} characters.")

        if conversation_id:
            if not self.db.query_one("SELECT id FROM conversations WHERE id = ?", (conversation_id,)):
                raise NotFound(conversation_id)
            history = self._history(conversation_id)
        else:
            conversation_id = new_id("conv")
            ts = now_iso()
            self.db.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (conversation_id, question[:80], ts, ts),
            )
            history = []

        self.db.execute(
            "INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, 'user', ?, ?)",
            (new_id("msg"), conversation_id, question, now_iso()),
        )
        result = self.rag.answer(question, history)
        message_id = new_id("msg")
        self.db.execute(
            """INSERT INTO messages (id, conversation_id, role, content, status, citations, mode, model, grounded,
                   retrieval_ms, generation_ms, total_ms, top_score, created_at)
               VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (message_id, conversation_id, result.answer, result.status,
             json.dumps([asdict(c) for c in result.citations]), result.mode, result.model, int(result.grounded),
             result.retrieval_ms, result.generation_ms, result.total_ms, result.top_score, now_iso()),
        )
        self.db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now_iso(), conversation_id))
        self.db.audit(
            "chat.answered", actor=actor, conversation_id=conversation_id, message_id=message_id,
            question=question, search_query=result.search_query, status=result.status, mode=result.mode,
            model=result.model, top_score=result.top_score, grounded=result.grounded,
            cited_chunks=[c.chunk_id for c in result.citations if c.cited], total_ms=result.total_ms,
            error=result.error,
        )
        return conversation_id, message_id, result

    def list_conversations(self) -> list[dict]:
        return self.db.query(
            """SELECT c.id, c.title, c.created_at, c.updated_at, COUNT(m.id) AS message_count
               FROM conversations c LEFT JOIN messages m ON m.conversation_id = c.id
               GROUP BY c.id ORDER BY c.updated_at DESC LIMIT 50"""
        )

    def get_conversation(self, conversation_id: str) -> dict:
        conv = self.db.query_one("SELECT * FROM conversations WHERE id = ?", (conversation_id,))
        if not conv:
            raise NotFound(conversation_id)
        msgs = self.db.query(
            """SELECT m.*, f.rating AS feedback FROM messages m LEFT JOIN feedback f ON f.message_id = m.id
               WHERE m.conversation_id = ? ORDER BY m.created_at""",
            (conversation_id,),
        )
        for m in msgs:
            m["citations"] = json.loads(m["citations"]) if m["citations"] else []
            m["grounded"] = bool(m["grounded"]) if m["grounded"] is not None else None
        conv["messages"] = msgs
        return conv

    # -- feedback ---------------------------------------------------------------
    def record_feedback(self, message_id: str, rating: int, comment: str | None, actor: str) -> None:
        msg = self.db.query_one("SELECT id, role FROM messages WHERE id = ?", (message_id,))
        if not msg or msg["role"] != "assistant":
            raise NotFound(message_id)
        self.db.execute(
            """INSERT INTO feedback (id, message_id, rating, comment, created_at) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(message_id) DO UPDATE SET rating = excluded.rating, comment = excluded.comment,
               created_at = excluded.created_at""",
            (new_id("fb"), message_id, rating, (comment or "")[:500] or None, now_iso()),
        )
        self.db.audit("feedback.recorded", actor=actor, message_id=message_id, rating=rating)

    # -- monitoring ---------------------------------------------------------------
    def metrics(self) -> dict:
        rows = self.db.query(
            "SELECT status, mode, grounded, retrieval_ms, generation_ms, total_ms, top_score FROM messages "
            "WHERE role = 'assistant' ORDER BY created_at DESC LIMIT 500"
        )
        fb = self.db.query_one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(rating = 1), 0) AS up, COALESCE(SUM(rating = -1), 0) AS down FROM feedback"
        )

        def pct(values: list[float], p: float) -> float | None:
            if not values:
                return None
            values = sorted(values)
            k = max(0, min(len(values) - 1, round(p / 100 * (len(values) - 1))))
            return round(values[k], 1)

        totals = [r["total_ms"] for r in rows if r["total_ms"] is not None]
        retr = [r["retrieval_ms"] for r in rows if r["retrieval_ms"] is not None]
        gen = [r["generation_ms"] for r in rows if r["generation_ms"] is not None]
        n = len(rows)
        answered = [r for r in rows if r["status"] == "answered"]
        recent = [
            {"total_ms": r["total_ms"], "status": r["status"]} for r in reversed(rows[:30])
        ]
        return {
            "questions": n,
            "answered": len(answered),
            "insufficient_information": sum(r["status"] == "insufficient_information" for r in rows),
            "errors": sum(r["status"] == "error" for r in rows),
            "grounded_rate": round(sum(bool(r["grounded"]) for r in answered) / len(answered), 3) if answered else None,
            "latency_ms": {
                "total_p50": pct(totals, 50), "total_p95": pct(totals, 95),
                "retrieval_p50": pct(retr, 50), "generation_p50": pct(gen, 50),
                "total_mean": round(statistics.fmean(totals), 1) if totals else None,
            },
            "feedback": {"count": fb["n"], "positive": fb["up"], "negative": fb["down"]},
            "recent": recent,
            "documents": self.db.query_one("SELECT COUNT(*) AS n FROM documents")["n"],
            "chunks": self.store.size,
        }

    def audit_log(self, limit: int = 100) -> list[dict]:
        rows = self.db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (min(limit, 500),))
        for r in rows:
            r["details"] = json.loads(r["details"])
        return rows

    # -- demo reset -------------------------------------------------------------------
    def reset_demo(self, actor: str) -> dict:
        uploads = self.db.query("SELECT id FROM documents WHERE origin = 'upload'")
        for d in uploads:
            self.db.execute("DELETE FROM documents WHERE id = ?", (d["id"],))
        n_conv = self.db.query_one("SELECT COUNT(*) AS n FROM conversations")["n"]
        self.db.execute("DELETE FROM conversations")  # cascades to messages and feedback
        self.store.reload()
        self.db.audit("demo.reset", actor=actor, removed_uploads=len(uploads), removed_conversations=n_conv)
        return {"removed_uploads": len(uploads), "removed_conversations": n_conv}
