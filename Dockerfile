# StrataMark AI — Production REST API Dockerfile (Stage 5.11)
# Runs Starlette + Uvicorn API backend cleanly on Render / Railway / Fly / Docker ($0 free tiers).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# Install Python dependencies first for clean Docker layer caching
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copy only application code (secrets/backups/venv excluded by .dockerignore)
COPY api ./api
COPY agents ./agents
COPY database ./database
COPY integrations ./integrations
COPY safety ./safety
COPY utils ./utils

# Run as non-root user for container security best practices
RUN useradd --create-home --shell /bin/sh appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn api.server:app --host 0.0.0.0 --port ${PORT:-8000}"]
