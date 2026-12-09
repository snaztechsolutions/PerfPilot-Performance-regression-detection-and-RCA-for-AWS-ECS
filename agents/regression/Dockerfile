# AgentCore Runtime ka contract:
#   - architecture MUST be linux/arm64
#   - port 8080
#   - POST /invocations  aur  GET /ping

FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    AWS_REGION=us-east-1 \
    OTEL_SERVICE_NAME=regression-worker

# Non-secret defaults. SECRETS (Datadog keys) yahan MAT daalein -
# wo runtime environment variables se aate hain (deploy.ps1 dekhein).
ENV DEFAULT_REPO_FULL_NAME=parvezfb38/ai_pipeline_project_K8 \
    DEFAULT_REF=main \
    SPEEDCURVE_METRIC_PREFIX=speedcurve \
    DATADOG_SITE=datadoghq.com \
    BASELINE_TABLE_NAME=regression-baselines

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agents_common/ ./agents_common/
COPY config/ ./config/
COPY regression_worker.py .
COPY runtime_entry.py .

EXPOSE 8080

CMD ["python", "runtime_entry.py"]
