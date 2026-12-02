# Build from the repo root:  docker build -f services/catalog-service/Dockerfile .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

COPY shared/python /tmp/shared
COPY services/catalog-service/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt /tmp/shared && rm -rf /tmp/shared

COPY services/catalog-service/app ./app

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /srv/data && chown appuser /srv/data
USER appuser

EXPOSE 8002
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8002/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002", "--no-server-header"]
