"""Runtime configuration, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so local runs need no extra dependency.

    Existing environment variables always win over the file.
    """
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(REPO_ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("BANKASSIST_DATA_DIR", str(REPO_ROOT / "data"))))
    kb_dir: Path = field(default_factory=lambda: Path(_env("BANKASSIST_KB_DIR", str(REPO_ROOT / "knowledge_base" / "source"))))
    # Index built into the Docker image; copied into data_dir on a fresh start.
    prebuilt_dir: Path | None = field(
        default_factory=lambda: Path(p) if (p := _env("BANKASSIST_PREBUILT_DIR")) else None
    )
    frontend_dir: Path = field(default_factory=lambda: REPO_ROOT / "frontend" / "dist")

    # Retrieval
    embedding_model: str = field(default_factory=lambda: _env("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"))
    embedding_cache_dir: str = field(default_factory=lambda: _env("EMBEDDING_CACHE_DIR"))
    top_k: int = field(default_factory=lambda: int(_env("RAG_TOP_K", "4")))
    # Minimum cosine similarity of the best chunk before we attempt an answer.
    min_relevance: float = field(default_factory=lambda: float(_env("RAG_MIN_RELEVANCE", "0.55")))
    # A match at least this strong is accepted without lexical evidence.
    high_relevance: float = field(default_factory=lambda: float(_env("RAG_HIGH_RELEVANCE", "0.72")))
    # Share of query content words that must appear in retrieved chunks for moderate matches.
    min_coverage: float = field(default_factory=lambda: float(_env("RAG_MIN_COVERAGE", "0.6")))
    hybrid_alpha: float = field(default_factory=lambda: float(_env("RAG_HYBRID_ALPHA", "0.75")))
    chunk_chars: int = field(default_factory=lambda: int(_env("CHUNK_CHARS", "900")))
    chunk_overlap: int = field(default_factory=lambda: int(_env("CHUNK_OVERLAP", "150")))

    # Generation. LLM_PROVIDER: auto | openai | azure | ollama | extractive
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "auto").lower())
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4o-mini"))
    azure_endpoint: str = field(default_factory=lambda: _env("AZURE_OPENAI_ENDPOINT"))
    azure_api_key: str = field(default_factory=lambda: _env("AZURE_OPENAI_API_KEY"))
    azure_deployment: str = field(default_factory=lambda: _env("AZURE_OPENAI_DEPLOYMENT"))
    azure_api_version: str = field(default_factory=lambda: _env("AZURE_OPENAI_API_VERSION", "2024-10-21"))
    ollama_base_url: str = field(default_factory=lambda: _env("OLLAMA_BASE_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: _env("OLLAMA_MODEL", "llama3.2:3b"))
    llm_timeout_s: float = field(default_factory=lambda: float(_env("LLM_TIMEOUT_S", "60")))
    llm_temperature: float = field(default_factory=lambda: float(_env("LLM_TEMPERATURE", "0.1")))

    # Guardrails
    max_question_chars: int = field(default_factory=lambda: int(_env("MAX_QUESTION_CHARS", "1000")))
    max_upload_mb: float = field(default_factory=lambda: float(_env("MAX_UPLOAD_MB", "10")))
    max_uploaded_docs: int = field(default_factory=lambda: int(_env("MAX_UPLOADED_DOCS", "20")))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bankassist.db"


settings = Settings()
