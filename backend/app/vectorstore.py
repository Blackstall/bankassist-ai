"""Local vector store with hybrid (dense + BM25) retrieval.

Embeddings are persisted in SQLite as float32 blobs and mirrored in an
in-memory matrix. For a knowledge base of a few thousand chunks an exact
matrix-vector product is faster and simpler than an ANN index, and it is
exact, which makes evaluation reproducible.

Ranking score  = alpha * cosine + (1 - alpha) * normalised BM25
Gating score   = cosine of the best chunk (used for insufficient-information
                 detection, because cosine is comparable across queries while
                 BM25 is not).
"""

from __future__ import annotations

import math
import re
import threading
from collections import Counter
from dataclasses import dataclass

import numpy as np

from .db import Database, new_id, now_iso
from .embeddings import Embedder
from .ingestion import ParsedDocument

_STOP = set(
    "a an and are as at be by can do does for from has have how i if in is it its of on or "
    "our should that the their them there this to was we what when where which who why will "
    "with you your".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP]


@dataclass
class RetrievedChunk:
    chunk_id: str
    doc_id: str
    filename: str
    title: str
    page: int | None
    section: str
    text: str
    score: float        # hybrid ranking score
    dense_score: float  # cosine similarity
    lexical_score: float


class VectorStore:
    def __init__(self, db: Database, embedder: Embedder, k1: float = 1.5, b: float = 0.75):
        self.db = db
        self.embedder = embedder
        self.k1, self.b = k1, b
        self._lock = threading.RLock()
        self.reload()

    # -- index maintenance ------------------------------------------------
    def reload(self) -> None:
        rows = self.db.query(
            """SELECT c.id, c.doc_id, c.page, c.section, c.text, c.embedding, d.filename, d.title
               FROM chunks c JOIN documents d ON d.id = c.doc_id ORDER BY d.created_at, c.seq"""
        )
        with self._lock:
            self._meta = [{k: r[k] for k in r if k != "embedding"} for r in rows]
            if rows:
                self._matrix = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
            else:
                self._matrix = np.zeros((0, self.embedder.dim), dtype=np.float32)
            self._tokens = [tokenize(f"{m['title']} {m['section']} {m['text']}") for m in self._meta]
            self._tf = [Counter(t) for t in self._tokens]
            n = len(self._tokens)
            self._avgdl = (sum(len(t) for t in self._tokens) / n) if n else 0.0
            df: Counter[str] = Counter()
            for toks in self._tokens:
                df.update(set(toks))
            self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    @property
    def size(self) -> int:
        return len(self._meta)

    def add_document(self, parsed: ParsedDocument, origin: str, size_bytes: int) -> str:
        doc_id = new_id("doc")
        texts = [c.embedding_text(parsed.title) for c in parsed.chunks]
        vectors = self.embedder.embed_documents(texts)
        self.db.execute(
            """INSERT INTO documents (id, filename, title, doc_type, origin, sha256, pages, chunk_count, size_bytes, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (doc_id, parsed.filename, parsed.title, parsed.doc_type, origin, parsed.sha256,
             parsed.pages, len(parsed.chunks), size_bytes, now_iso()),
        )
        self.db.executemany(
            "INSERT INTO chunks (id, doc_id, seq, page, section, text, embedding) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (new_id("chk"), doc_id, c.seq, c.page, c.section, c.text, vectors[i].astype(np.float32).tobytes())
                for i, c in enumerate(parsed.chunks)
            ],
        )
        self.reload()
        return doc_id

    def delete_document(self, doc_id: str) -> None:
        self.db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        self.reload()

    # -- search -------------------------------------------------------------
    def _bm25(self, query_tokens: list[str]) -> np.ndarray:
        scores = np.zeros(len(self._meta), dtype=np.float32)
        if not query_tokens or not self._meta:
            return scores
        for i, tf in enumerate(self._tf):
            dl = len(self._tokens[i]) or 1
            s = 0.0
            for q in query_tokens:
                f = tf.get(q)
                if f:
                    idf = self._idf.get(q, 0.0)
                    s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self._avgdl))
            scores[i] = s
        return scores

    def search(self, query: str, top_k: int = 4, alpha: float = 0.75) -> list[RetrievedChunk]:
        with self._lock:
            if not self._meta:
                return []
            q = self.embedder.embed_query(query)
            dense = self._matrix @ q
            lexical = self._bm25(tokenize(query))
            lex_norm = lexical / lexical.max() if lexical.max() > 0 else lexical
            hybrid = alpha * dense + (1 - alpha) * lex_norm
            order = np.argsort(-hybrid)[:top_k]
            out = []
            for i in order:
                m = self._meta[i]
                out.append(
                    RetrievedChunk(
                        chunk_id=m["id"], doc_id=m["doc_id"], filename=m["filename"], title=m["title"],
                        page=m["page"], section=m["section"], text=m["text"],
                        score=float(hybrid[i]), dense_score=float(dense[i]), lexical_score=float(lex_norm[i]),
                    )
                )
            return out
