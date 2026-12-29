"""BankAssist AI — FastAPI application."""

from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings, settings as default_settings
from .ingestion import IngestionError
from .service import BankAssistService, Forbidden, NotFound

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bankassist.api")

SAMPLE_QUESTIONS = [
    "What documents are required to open a corporate account for a Sdn Bhd?",
    "What is the initial response time for an S2 fraud case?",
    "When is a call-back verification mandatory?",
    "What is the cut-off time for RENTAS payments?",
    "What should staff do when a customer reports a business email compromise payment?",
    "How long is the cooling-off period for a new beneficiary?",
    "What is the minimum amount for a bank guarantee?",
    "What is the bank's mortgage interest rate for home loans?",
]


# -- request / response schemas ------------------------------------------------
class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=64)


class FeedbackRequest(BaseModel):
    message_id: str = Field(max_length=64)
    rating: int = Field(ge=-1, le=1)
    comment: str | None = Field(default=None, max_length=500)


class RateLimiter:
    """Small in-memory sliding-window limiter to protect a public demo's LLM budget."""

    def __init__(self, limit: int, window_s: float):
        self.limit, self.window = limit, window_s
        self._hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


def _actor(request: Request) -> str:
    raw = request.headers.get("x-demo-user", "demo-user")
    return re.sub(r"[^A-Za-z0-9_.@-]", "", raw)[:40] or "demo-user"


def create_app(service: BankAssistService | None = None, settings: Settings | None = None) -> FastAPI:
    cfg = settings or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.service is None:
            from .embeddings import FastEmbedEmbedder
            from .llm import build_provider
            from .prebuilt import restore

            if restore(cfg):
                log.info("Loaded the prebuilt knowledge-base index")
            embedder = FastEmbedEmbedder(cfg.embedding_model, cache_dir=cfg.embedding_cache_dir or None)
            app.state.service = BankAssistService(cfg, embedder, build_provider(cfg))
        svc: BankAssistService = app.state.service
        added = svc.seed_knowledge_base()
        svc.db.audit("app.started", version=__version__, mode=svc.rag.mode,
                     model=svc.rag.llm.model if svc.rag.llm else None, seeded=added)
        log.info("BankAssist ready: mode=%s chunks=%d", svc.rag.mode, svc.store.size)
        yield

    app = FastAPI(title="BankAssist AI", version=__version__, lifespan=lifespan,
                  description="Retrieval-augmented knowledge assistant for corporate banking operations (demo).")
    app.state.service = service
    limiter = RateLimiter(limit=20, window_s=60)

    def svc() -> BankAssistService:
        return app.state.service

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response

    # -- system --------------------------------------------------------------
    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": __version__, "chunks": svc().store.size}

    @app.get("/api/config")
    def config():
        s = svc()
        return {
            "mode": s.rag.mode,
            "provider": s.rag.llm.name if s.rag.llm else None,
            "model": s.rag.llm.model if s.rag.llm else None,
            "embedding_model": s.embedder.name,
            "top_k": cfg.top_k,
            "min_relevance": cfg.min_relevance,
            "hybrid_alpha": cfg.hybrid_alpha,
            "max_upload_mb": cfg.max_upload_mb,
            "sample_questions": SAMPLE_QUESTIONS,
        }

    # -- chat ------------------------------------------------------------------
    @app.post("/api/chat")
    def chat(body: ChatRequest, request: Request):
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            raise HTTPException(429, "Too many questions. Please wait a minute and try again.")
        try:
            conv_id, msg_id, result = svc().ask(body.question, body.conversation_id, _actor(request))
        except NotFound:
            raise HTTPException(404, "Conversation not found.")
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return {"conversation_id": conv_id, "message_id": msg_id, **asdict(result)}

    @app.get("/api/conversations")
    def conversations():
        return svc().list_conversations()

    @app.get("/api/conversations/{conversation_id}")
    def conversation(conversation_id: str):
        try:
            return svc().get_conversation(conversation_id)
        except NotFound:
            raise HTTPException(404, "Conversation not found.")

    @app.post("/api/feedback")
    def feedback(body: FeedbackRequest, request: Request):
        if body.rating == 0:
            raise HTTPException(422, "Rating must be 1 (helpful) or -1 (not helpful).")
        try:
            svc().record_feedback(body.message_id, body.rating, body.comment, _actor(request))
        except NotFound:
            raise HTTPException(404, "Message not found.")
        return {"status": "recorded"}

    # -- knowledge base -------------------------------------------------------
    @app.get("/api/documents")
    def documents():
        return svc().list_documents()

    @app.get("/api/documents/{doc_id}/chunks")
    def document_chunks(doc_id: str):
        try:
            return svc().get_document_chunks(doc_id)
        except NotFound:
            raise HTTPException(404, "Document not found.")

    @app.post("/api/documents", status_code=201)
    async def upload(request: Request, file: UploadFile = File(...)):
        limit = int(cfg.max_upload_mb * 1024 * 1024)
        data = await file.read(limit + 1)
        try:
            return svc().upload_document(file.filename or "upload", data, _actor(request))
        except IngestionError as exc:
            raise HTTPException(422, str(exc))

    @app.delete("/api/documents/{doc_id}")
    def delete_document(doc_id: str, request: Request):
        try:
            svc().delete_document(doc_id, _actor(request))
        except NotFound:
            raise HTTPException(404, "Document not found.")
        except Forbidden as exc:
            raise HTTPException(403, str(exc))
        return {"status": "deleted"}

    # -- governance / monitoring ---------------------------------------------------
    @app.get("/api/metrics")
    def metrics():
        return svc().metrics()

    @app.get("/api/audit")
    def audit(limit: int = 100):
        return svc().audit_log(limit)

    @app.post("/api/reset")
    def reset(request: Request):
        return svc().reset_demo(_actor(request))

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal error. The incident has been logged."})

    # -- frontend (built React app) ---------------------------------------------------
    dist = cfg.frontend_dir
    if (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(dist / "index.html")

    return app


app = create_app()
