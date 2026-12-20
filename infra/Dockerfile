# Build from the repository root: docker build -f infra/Dockerfile .
FROM node:24-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY contracts /src/contracts
COPY web ./
# An empty base URL makes the web app call the API on its own origin.
ENV VITE_API_BASE_URL=""
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
# The cache keeps finished downloads when a slow connection breaks the build.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_HTTP_TIMEOUT=300 PATH="/app/backend/.venv/bin:$PATH"
# Reads scanned pages and photos (backend/opsdesk/documents/files.py).
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY backend ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev
COPY --from=web /src/web/dist /app/web/dist
RUN useradd --system --create-home opsdesk && mkdir -p var && chown opsdesk var
USER opsdesk
EXPOSE 8000
CMD ["uvicorn", "opsdesk.main:app", "--host", "0.0.0.0", "--port", "8000"]
