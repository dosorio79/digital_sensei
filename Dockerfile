FROM node:20-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim AS runtime
ARG TARGETARCH
RUN set -eux; \
    case "$TARGETARCH" in \
        amd64) arch=x86_64; digest=7035608168e106375b36d0c818d537a889c51a8625fe7f8f7cad5e62b947c368 ;; \
        arm64) arch=aarch64; digest=83b13ab184a45b7d9a3b0e4b10eaebd50ad41e66cb16dcce8e60aa7be13ae399 ;; \
        *) echo "Unsupported architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    python -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], "/tmp/uv.tar.gz")' "https://github.com/astral-sh/uv/releases/download/0.11.19/uv-${arch}-unknown-linux-gnu.tar.gz"; \
    printf '%s  %s\n' "$digest" /tmp/uv.tar.gz | sha256sum --check --strict -; \
    tar -xzf /tmp/uv.tar.gz -C /usr/local/bin --strip-components=1 "uv-${arch}-unknown-linux-gnu/uv"; \
    rm /tmp/uv.tar.gz
ENV UV_PYTHON_DOWNLOADS=never
WORKDIR /app
ENV PYTHONUNBUFFERED=1
ENV DIGITAL_SENSEI_DB=/app/data/digital_sensei.sqlite3

COPY pyproject.toml uv.lock README.md main.py ./
COPY backend ./backend
COPY content ./content
COPY manuals ./manuals
COPY --from=frontend-build /app/frontend/dist ./frontend/dist

RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH"
RUN mkdir -p /app/data

EXPOSE 8000
CMD ["uvicorn", "backend.digital_sensei.app:app", "--host", "0.0.0.0", "--port", "8000"]
