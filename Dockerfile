# Dockerfile for ModelBridge
# Multi-stage build: build in one stage, run in a lean runtime image
# Supports linux/amd64 and linux/arm64

# syntax=docker/dockerfile:1

FROM python:3.12-slim AS builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies into a virtualenv for isolation
ENV VIRTUAL_ENV=/opt/venv
RUN python -m venv $VIRTUAL_ENV
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

# Copy dependency definition and install
COPY pyproject.toml README.md ./
RUN pip install --upgrade pip setuptools wheel && \
    pip install -e ".[dev]"

# Runtime stage
FROM python:3.12-slim AS runner

WORKDIR /app

# Create a non-root user for running ModelBridge
RUN groupadd -r modelbridge && \
    useradd -r -g modelbridge -d /app -s /sbin/nologin modelbridge && \
    mkdir -p /app /home/modelbridge && \
    chown -R modelbridge:modelbridge /app /home/modelbridge

# Copy virtualenv from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy application code
COPY --chown=modelbridge:modelbridge src/ ./src/
COPY --chown=modelbridge:modelbridge pyproject.toml README.md ./

# Create data/cache directories
RUN mkdir -p /app/data /app/cache /app/config && \
    chown -R modelbridge:modelbridge /app/data /app/cache /app/config

# Environment variables with sensible defaults
ENV MODELBRIDGE_HOME=/app
ENV MODELBRIDGE_CONFIG_DIR=/app/config
ENV MODELBRIDGE_DATA_DIR=/app/data
ENV MODELBRIDGE_CACHE_DIR=/app/cache
ENV MODELBRIDGE_HOST=0.0.0.0
ENV MODELBRIDGE_PORT=8765
ENV MODELBRIDGE_DASHBOARD_PORT=8766
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Expose CLI API port and dashboard port
EXPOSE 8765 8766

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import httpx; r=httpx.get('http://127.0.0.1:8765/api/status', timeout=5); exit(0 if r.status_code==200 else 1)" || exit 1

USER modelbridge

ENTRYPOINT ["python", "-m", "modelbridge.cli"]
CMD ["status"]
