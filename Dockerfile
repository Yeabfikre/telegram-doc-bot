FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmagic1 pandoc ghostscript ocrmypdf tesseract-ocr-eng \
    libreoffice-calc libreoffice-writer fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev \
    && groupadd --non-unique --gid 101 bot \
    && useradd --system --non-unique --uid 101 --gid bot --create-home bot \
    && mkdir -p /tmp/bot_jobs && chown bot:bot /tmp/bot_jobs
ENV PATH="/app/.venv/bin:$PATH" HOME="/home/bot"
USER bot
CMD ["python", "-m", "docbot.bot"]
