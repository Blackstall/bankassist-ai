"""Prebuilt knowledge-base index.

Embedding the seed documents takes seconds on a laptop but minutes on a small shared CPU,
so the Docker image builds the index once (``python -m app.prebuilt``) and each fresh
container starts from a copy of it. Seed documents missing from the copy are still indexed.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
import tempfile
from pathlib import Path

from .config import Settings
from .embeddings import Embedder

log = logging.getLogger("bankassist.prebuilt")

DB_NAME = "bankassist.db"
MODEL_NAME = "embedding_model.txt"


def build(settings: Settings, embedder: Embedder, out_dir: Path) -> int:
    """Index the seed documents into ``out_dir`` and return the number of documents."""
    from .service import BankAssistService

    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / DB_NAME
    target.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        settings.data_dir = Path(tmp)
        added = BankAssistService(settings, embedder, None).seed_knowledge_base()
        # VACUUM INTO writes one self-contained file, including pages still in the WAL.
        conn = sqlite3.connect(settings.db_path)
        try:
            conn.execute("VACUUM INTO ?", (str(target),))
        finally:
            conn.close()
    (out_dir / MODEL_NAME).write_text(embedder.name, encoding="utf-8")
    return added


def restore(settings: Settings) -> bool:
    """Copy the prebuilt index into place for a fresh data directory."""
    if settings.prebuilt_dir is None or settings.db_path.exists():
        return False
    source, model = settings.prebuilt_dir / DB_NAME, settings.prebuilt_dir / MODEL_NAME
    if not (source.is_file() and model.is_file()):
        return False
    if model.read_text(encoding="utf-8").strip() != settings.embedding_model:
        log.warning("prebuilt index uses a different embedding model; indexing from scratch")
        return False
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, settings.db_path)
    return True


if __name__ == "__main__":
    from .embeddings import FastEmbedEmbedder

    cfg = Settings()
    if cfg.prebuilt_dir is None:
        raise SystemExit("Set BANKASSIST_PREBUILT_DIR to the output directory.")
    count = build(cfg, FastEmbedEmbedder(cfg.embedding_model, cfg.embedding_cache_dir or None), cfg.prebuilt_dir)
    if not count:
        raise SystemExit("No seed documents were indexed.")
    print(f"Indexed {count} seed documents")
