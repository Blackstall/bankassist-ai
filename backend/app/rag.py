"""Retrieval-Augmented Generation pipeline.

    question ─► (follow-up rewrite) ─► hybrid retrieval ─► relevance gate
             ─► grounded generation (LLM) or extractive answer
             ─► citation validation ─► AnswerResult

Insufficient-information handling happens at two points:
* before generation, when the best chunk's cosine similarity is below
  ``min_relevance`` (no LLM call is made at all), and
* after generation, when the LLM returns the INSUFFICIENT_INFORMATION sentinel.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field

import numpy as np

from .config import Settings
from .embeddings import Embedder
from .llm import ChatMessage, LLMError, LLMProvider
from .prompts import INSUFFICIENT_SENTINEL, REWRITE_PROMPT, SYSTEM_PROMPT, format_sources, user_prompt
from .vectorstore import RetrievedChunk, VectorStore, tokenize

log = logging.getLogger("bankassist.rag")

INSUFFICIENT_MESSAGE = (
    "I could not find enough information in the knowledge base to answer this reliably. "
    "Try rephrasing the question, upload the relevant procedure, or check with the document owner."
)

_CITATION = re.compile(r"\[S(\d+)\]")
_SENT_SPLIT = re.compile(r"(?<=\w\w[.!?])\s+")
_LIST_ITEM = re.compile(r"^(?:[-*•]|\d+[.)])\s+")


@dataclass
class Citation:
    label: str
    chunk_id: str
    doc_id: str
    filename: str
    title: str
    page: int | None
    section: str
    snippet: str
    score: float
    dense_score: float
    cited: bool


@dataclass
class AnswerResult:
    answer: str
    status: str  # answered | insufficient_information | error
    mode: str  # llm | extractive
    provider: str
    model: str
    search_query: str
    citations: list[Citation] = field(default_factory=list)
    grounded: bool = False
    top_score: float = 0.0
    coverage: float = 0.0
    retrieval_ms: float = 0.0
    generation_ms: float = 0.0
    total_ms: float = 0.0
    error: str | None = None


def _to_citations(chunks: list[RetrievedChunk], cited_labels: set[str]) -> list[Citation]:
    out = []
    for i, c in enumerate(chunks, start=1):
        label = f"S{i}"
        out.append(
            Citation(
                label=label, chunk_id=c.chunk_id, doc_id=c.doc_id, filename=c.filename, title=c.title,
                page=c.page, section=c.section, snippet=c.text, score=round(c.score, 4),
                dense_score=round(c.dense_score, 4), cited=label in cited_labels,
            )
        )
    return out


# "[Source: S1]", "[Sources: S1, S2]", "[S1, S3]", "(S2)", "【S1】" -> "[S1]" / "[S1][S3]"
_CITATION_VARIANT = re.compile(r"[\[(【]\s*(?:sources?\s*:?\s*)?(S\d+(?:\s*[,;&]\s*(?:and\s+)?S\d+)*)\s*[\])】]", re.I)


def normalise_citations(answer: str) -> str:
    def repl(m: re.Match) -> str:
        return "".join(f"[{lab.upper()}]" for lab in re.findall(r"S\d+", m.group(1), flags=re.I))

    return _CITATION_VARIANT.sub(repl, answer)


_SENTINEL_LOOSE = re.compile(r"insufficient[\s_-]*information", re.I)


def is_insufficient(raw: str) -> bool:
    """Detect the abstention sentinel, tolerating the variations small models
    produce ("INSUFFICIENT INFORMATION.", "Insufficient_information"), while not
    discarding a real answer that merely mentions the phrase in passing."""
    text = raw.strip()
    if not text or INSUFFICIENT_SENTINEL in text:
        return True
    stripped = _CITATION.sub("", text).strip(" .!*`\"'\n")
    return bool(_SENTINEL_LOOSE.fullmatch(stripped)) or (
        bool(_SENTINEL_LOOSE.match(stripped)) and len(stripped) < 60
    )


def validate_citations(answer: str, n_sources: int) -> tuple[str, set[str]]:
    """Drop citation labels that do not exist in the source list (a hallucination
    signal) and return the cleaned answer plus the set of valid labels used."""
    valid: set[str] = set()
    answer = normalise_citations(answer)

    def repl(m: re.Match) -> str:
        idx = int(m.group(1))
        if 1 <= idx <= n_sources:
            valid.add(f"S{idx}")
            return m.group(0)
        return ""

    cleaned = _CITATION.sub(repl, answer)
    return cleaned.strip(), valid


class RAGPipeline:
    def __init__(self, settings: Settings, store: VectorStore, embedder: Embedder, llm: LLMProvider | None):
        self.s = settings
        self.store = store
        self.embedder = embedder
        self.llm = llm

    @property
    def mode(self) -> str:
        return "llm" if self.llm else "extractive"

    # -- query preparation -----------------------------------------------
    def build_search_query(self, question: str, history: list[ChatMessage]) -> str:
        prior_user = [m.content for m in history if m.role == "user"]
        if not prior_user:
            return question
        if self.llm:
            convo = "\n".join(f"{m.role}: {m.content[:400]}" for m in history[-4:])
            try:
                q = self.llm.generate([
                    ChatMessage("system", REWRITE_PROMPT),
                    ChatMessage("user", f"Conversation:\n{convo}\n\nLatest question: {question}"),
                ]).strip().strip('"')
                if q and len(q) < 400:
                    return q
            except LLMError as exc:
                log.warning("query rewrite failed, using heuristic: %s", exc)
        # Heuristic for short follow-ups ("and for high-risk ones?")
        if len(tokenize(question)) < 6:
            return f"{prior_user[-1]} {question}"
        return question

    # -- extractive fallback ----------------------------------------------
    @staticmethod
    def _answer_units(text: str) -> list[str]:
        """Split a chunk into answer units: sentences, table rows, or a list
        introduction ("... the following:") together with its list items."""
        units: list[str] = []
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        i = 0
        while i < len(lines):
            line = lines[i]
            if line.endswith(":"):
                items = []
                j = i + 1
                while j < len(lines) and _LIST_ITEM.match(lines[j]):
                    items.append(_LIST_ITEM.sub("", lines[j]).strip())
                    j += 1
                if items:
                    units.append(line + "\n" + "\n".join(f"  - {it}" for it in items[:8]))
                    i = j
                    continue
            units.extend(s.strip() for s in _SENT_SPLIT.split(_LIST_ITEM.sub("", line)) if s.strip())
            i += 1
        return [
            u for u in units
            if not u.startswith(">") and not u.endswith(":")
            and (len(u.split()) >= 6 or any(ch.isdigit() for ch in u))
        ]

    def extractive_answer(self, query: str, chunks: list[RetrievedChunk]) -> tuple[str, set[str]]:
        candidates: list[tuple[str, int]] = []
        for i, c in enumerate(chunks, start=1):
            for unit in self._answer_units(c.text):
                candidates.append((unit, i))
        if not candidates:
            return "", set()
        q_vec = self.embedder.embed_query(query)
        s_vecs = self.embedder.embed_documents([s for s, _ in candidates])
        dense = s_vecs @ q_vec
        q_toks = set(tokenize(query))
        lex = np.array([len(q_toks & set(tokenize(s))) / (len(q_toks) or 1) for s, _ in candidates])
        score = 0.7 * dense + 0.3 * lex
        picked: list[tuple[str, int]] = []
        seen: set[str] = set()
        for idx in np.argsort(-score):
            sent, src = candidates[idx]
            key = sent.lower()[:80]
            if key in seen or score[idx] < 0.45:
                continue
            seen.add(key)
            picked.append((sent, src))
            if len(picked) == 3:
                break
        if not picked:
            return "", set()
        lines = []
        for s, src in picked:
            head, *rest = s.split("\n")
            lines.append(f"- {head} [S{src}]" + ("\n" + "\n".join(rest) if rest else ""))
        return "Most relevant passages from the knowledge base:\n" + "\n".join(lines), {f"S{src}" for _, src in picked}

    # -- relevance gate -----------------------------------------------------
    @staticmethod
    def query_coverage(query: str, chunks: list[RetrievedChunk]) -> float:
        """Share of the query's content words that occur in the retrieved chunks."""
        q = set(tokenize(query))
        if not q:
            return 0.0
        vocab: set[str] = set()
        for c in chunks:
            vocab.update(tokenize(f"{c.title} {c.section} {c.text}"))
        return len(q & vocab) / len(q)

    def is_answerable(self, top_dense: float, coverage: float) -> bool:
        """Two-signal gate: a very strong semantic match is enough on its own;
        a moderate one must also be backed by lexical evidence. This rejects
        in-domain-sounding questions (e.g. "mortgage rate") whose nearest chunks
        are about a different banking topic."""
        if top_dense >= self.s.high_relevance:
            return True
        return top_dense >= self.s.min_relevance and coverage >= self.s.min_coverage

    # -- main entry point ---------------------------------------------------
    def answer(self, question: str, history: list[ChatMessage] | None = None) -> AnswerResult:
        history = history or []
        t0 = time.perf_counter()
        provider = self.llm.name if self.llm else "none"
        model = self.llm.model if self.llm else self.embedder.name

        search_query = self.build_search_query(question, history)
        chunks = self.store.search(search_query, top_k=self.s.top_k, alpha=self.s.hybrid_alpha)
        t1 = time.perf_counter()
        top = max((c.dense_score for c in chunks), default=0.0)
        result = AnswerResult(
            answer="", status="answered", mode=self.mode, provider=provider, model=model,
            search_query=search_query, top_score=round(top, 4), retrieval_ms=round((t1 - t0) * 1000, 1),
        )

        coverage = self.query_coverage(search_query, chunks)
        result.coverage = round(coverage, 3)
        if not self.is_answerable(top, coverage):
            result.status = "insufficient_information"
            result.answer = INSUFFICIENT_MESSAGE
            result.citations = _to_citations(chunks, set())
            result.total_ms = round((time.perf_counter() - t0) * 1000, 1)
            return result

        try:
            if self.llm:
                messages = [ChatMessage("system", SYSTEM_PROMPT)]
                messages += [m for m in history[-4:]]
                messages.append(ChatMessage("user", user_prompt(question, format_sources(chunks))))
                raw = self.llm.generate(messages)
            else:
                raw, _ = self.extractive_answer(search_query, chunks)
        except LLMError as exc:
            log.error("generation failed: %s", exc)
            result.status = "error"
            result.error = str(exc)
            result.answer = "The language model is currently unavailable. The retrieved sources are shown for reference."
            result.citations = _to_citations(chunks, set())
            t2 = time.perf_counter()
            result.generation_ms = round((t2 - t1) * 1000, 1)
            result.total_ms = round((t2 - t0) * 1000, 1)
            return result

        t2 = time.perf_counter()
        result.generation_ms = round((t2 - t1) * 1000, 1)

        if is_insufficient(raw):
            result.status = "insufficient_information"
            result.answer = INSUFFICIENT_MESSAGE
            result.citations = _to_citations(chunks, set())
        else:
            cleaned, used = validate_citations(raw, len(chunks))
            result.answer = cleaned
            result.citations = _to_citations(chunks, used)
            result.grounded = bool(used)
        result.total_ms = round((time.perf_counter() - t0) * 1000, 1)
        return result
