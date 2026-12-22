# Hosted mode image. See docs/adr/0010-multi-user-deployment.md.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    COACH_MODE=server \
    COACH_DATA_ROOT=/data

# zoneinfo reads the system zone database: the slim image omits tzdata, so the
# default server time zone (Europe/Paris) would fail to resolve (app/dates.py).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# A dedicated, unprivileged user. The data root is created here so that a fresh
# named volume mounted on /data inherits this ownership from the image.
RUN useradd --create-home --uid 10001 coach \
    && mkdir -p /data \
    && chown coach:coach /data

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY models.json ./
COPY docs/privacy/NOTICE.fr.md ./docs/privacy/NOTICE.fr.md

USER coach

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]

# --no-access-log keeps the real client address out of our logs: the peer is the
# tunnel container, and the visitor's address stays at Cloudflare.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
