FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmagic1 ghostscript ocrmypdf tesseract-ocr-eng redis-server supervisor \
    libreoffice-calc libreoffice-writer libreoffice-impress fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY deploy/render/supervisord.conf /app/supervisord.conf
RUN uv sync --frozen --no-dev \
    && groupadd --non-unique --gid 101 bot \
    && useradd --system --non-unique --uid 101 --gid bot --create-home bot \
    && mkdir -p /tmp/bot_jobs && chown bot:bot /tmp/bot_jobs
ENV PATH="/app/.venv/bin:$PATH" HOME="/home/bot"
USER bot
EXPOSE 10000
CMD ["supervisord", "-c", "/app/supervisord.conf"]
