# Readmission risk API - runs locally and on Amazon ECS Fargate.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src:/app \
    MODEL_PATH=/app/model/model.joblib PORT=8080

# Apply Debian security updates (the CI image scan fails on fixable HIGH/CRITICAL CVEs)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-serving.txt .
RUN pip install --no-cache-dir -r requirements-serving.txt

COPY src/ src/
COPY serving/ serving/
# No model is baked in. On ECS the task sets MODEL_S3_URI to the approved model in S3; locally, mount one:
#   docker run -p 8080:8080 -v "$PWD/artifacts/model:/app/model:ro" readmission-api:local

RUN useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
CMD ["sh", "-c", "uvicorn serving.app:app --host 0.0.0.0 --port ${PORT}"]
