# Build context is the repo root: docker build -f services/loyalty_agent/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /repo
COPY . .
RUN uv sync --frozen --no-dev --package dsd-loyalty-agent
WORKDIR /repo/services/loyalty_agent
EXPOSE 8203
CMD ["/repo/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8203"]
