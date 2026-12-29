# ---------- stage 1: build the React frontend ----------
FROM node:20-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- stage 2: Python API + static frontend ----------
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EMBEDDING_CACHE_DIR=/opt/models \
    BANKASSIST_DATA_DIR=/tmp/bankassist-data \
    BANKASSIST_PREBUILT_DIR=/opt/index \
    PORT=7860

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Bake the embedding model into the image so cold starts need no download.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/models')"

COPY backend/ backend/
COPY knowledge_base/ knowledge_base/

# Index the seed documents at build time: on a small shared CPU this takes minutes per cold start.
RUN cd backend && python -m app.prebuilt

COPY --from=frontend /build/dist frontend/dist

# Run as an unprivileged user (UID 1000).
RUN useradd -m -u 1000 appuser && mkdir -p /tmp/bankassist-data && chown -R appuser /tmp/bankassist-data /opt/models
USER appuser

EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"7860\")}/api/health')" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT}"]
