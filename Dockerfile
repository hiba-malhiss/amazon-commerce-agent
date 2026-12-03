# One image for the deployed app: the built frontend, served by the FastAPI backend from the same
# address (the frontend calls /threads, /ws, ... relatively). Built from the repo root.

# 1. The frontend
FROM node:20-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2. The backend, with the frontend's files
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    PATH="/app/.venv/bin:$PATH" \
    FASTEMBED_CACHE_PATH=/app/.fastembed \
    FRONTEND_DIST=/app/frontend

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# The policy reranker's model, fetched now so the first policy question isn't slow
RUN python -c "from fastembed.rerank.cross_encoder import TextCrossEncoder; \
TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2', cache_dir='/app/.fastembed')"

COPY backend/ ./
COPY --from=frontend /frontend/dist ./frontend

EXPOSE 8000
# Migrations first (a no-op when the database is up to date), then the API
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
