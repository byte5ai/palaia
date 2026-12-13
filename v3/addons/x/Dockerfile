FROM ghcr.io/astral-sh/uv:0.8.24 AS uv
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv uv sync --frozen --no-dev --no-cache
COPY server.py publishing.py ./
USER 65532:65532
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1
CMD ["/app/.venv/bin/python", "server.py", "--http"]
