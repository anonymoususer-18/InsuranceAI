# Build from the repo root:  docker build -f services/advisor-service/Dockerfile .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    RAG_MODEL_CACHE=/srv/models \
    HF_HUB_DISABLE_TELEMETRY=1

WORKDIR /srv

COPY shared/python /tmp/shared
COPY services/advisor-service/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt /tmp/shared && rm -rf /tmp/shared

# Bake the embedding model into the image so the container never downloads at runtime.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/srv/models')"

COPY services/advisor-service/app ./app
COPY services/advisor-service/knowledge ./knowledge

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /srv/data && chown appuser /srv/data
USER appuser

EXPOSE 8007
HEALTHCHECK --interval=15s --timeout=3s --retries=8 --start-period=30s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8007/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8007", "--no-server-header"]
