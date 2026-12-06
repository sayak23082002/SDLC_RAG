FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

# Enable bytecode compilation and copy from uv cache
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

# Copy dependency definitions first for layer caching
COPY pyproject.toml uv.lock* ./

# Install project dependencies into the container environment
RUN uv sync --no-install-project --no-dev

# Copy the RAG package and applications folder
COPY rag/ ./rag/
COPY applications/ ./applications/

# Expose the FastAPI port
EXPOSE 8000

# Inside Linux containers, --workers 4 works natively without Windows socket errors
CMD ["uv", "run", "uvicorn", "rag.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4", "--no-access-log"]