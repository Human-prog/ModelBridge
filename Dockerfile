# Dockerfile for ModelBridge
# Multi-stage build: dependencies are built once, the runtime image stays lean.
# Supports linux/amd64 and linux/arm64.

# syntax=docker/dockerfile:1

FROM python:3.12-slim AS builder

WORKDIR /build

# Build tools for any dependency that has no wheel for this platform.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

ENV VIRTUAL_ENV=/opt/venv
RUN python -m venv "$VIRTUAL_ENV"
ENV PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --upgrade pip setuptools wheel && \
    pip install --no-cache-dir .

# Runtime stage
FROM python:3.12-slim AS runner

WORKDIR /app

# Create a non-root user for running ModelBridge.
RUN groupadd -r modelbridge && \
    useradd -r -g modelbridge -d /app -s /sbin/nologin modelbridge

COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

RUN mkdir -p /app/config /app/data /app/cache && \
    chown -R modelbridge:modelbridge /app

# Application paths and network posture.  The API and dashboard have no
# authentication, so binding 0.0.0.0 is an explicit opt-in.  Publish the ports
# only to a trusted network or bind them to loopback in compose.
ENV MODELBRIDGE_CONFIG_DIR=/app/config
ENV MODELBRIDGE_DATA_DIR=/app/data
ENV MODELBRIDGE_CACHE_DIR=/app/cache
ENV MODELBRIDGE_HOST=127.0.0.1
ENV MODELBRIDGE_PORT=8765
ENV MODELBRIDGE_DASHBOARD_PORT=8766
ENV MODELBRIDGE_ALLOW_REMOTE=0
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

EXPOSE 8765 8766

USER modelbridge

# stdlib-only health check: the runtime image does not install pytest/httpx
# extras beyond what the package itself needs.
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8765/api/status', timeout=5); raise SystemExit(0 if r.status == 200 else 1)"

ENTRYPOINT ["python", "-m", "modelbridge.cli"]
CMD ["serve"]
