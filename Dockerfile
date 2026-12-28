# Production container image for Solia API (Render / OCI compatible)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Create a dedicated non-root user
RUN addgroup --system solia && adduser --system --ingroup solia solia

# Copy package metadata, source code, migrations, and startup entrypoint
COPY pyproject.toml README.md alembic.ini ./
COPY migrations ./migrations
COPY src ./src
COPY scripts/start_prod.sh ./scripts/start_prod.sh

# Install runtime dependencies only (no dev/test tools) and normalize POSIX script endings
RUN pip install --no-cache-dir . \
    && sed -i 's/\r$//' /app/scripts/start_prod.sh \
    && chmod +x /app/scripts/start_prod.sh \
    && chown -R solia:solia /app

USER solia

EXPOSE 8000

CMD ["/app/scripts/start_prod.sh"]
