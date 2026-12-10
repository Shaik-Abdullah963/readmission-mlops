# Image for batch pipeline steps (prepare / train / evaluate / register), shared by Kubeflow Pipelines on
# Kubernetes and by SageMaker Processing + Training jobs (pushed to ECR as readmission-pipeline).
# Runs as root on purpose: the KFP launcher and SageMaker mount /minio and /opt/ml volumes the job must write to.
# The internet-facing API image (serving/Dockerfile) runs as a non-root user.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
# Apply Debian security updates (the CI image scan fails on fixable HIGH/CRITICAL CVEs)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-serving.txt .
RUN pip install --no-cache-dir -r requirements-serving.txt
COPY src/ src/
# SageMaker Training entry point (`docker run <image> train`)
COPY pipelines/sagemaker/train /usr/local/bin/train
