# AgentCore Runtime ka contract:
#   - architecture MUST be linux/arm64
#   - port 8080
#   - POST /invocations  aur  GET /ping

FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    AWS_REGION=us-east-1 \
    OTEL_SERVICE_NAME=rca-worker

# Lambda ke Configuration > Environment variables ka badal.
# NOTE: GITHUB_TOKEN yahan MAT daalein - wo secret hai aur image me
# bake ho kar ECR me sab ko nazar aayega. Wo runtime config se aata hai.
ENV RCA_MODEL_ID=amazon.nova-micro-v1:0 \
    GITHUB_API_URL=https://api.github.com \
    DEFAULT_REPO_FULL_NAME=parvezfb38/ai_pipeline_project_K8

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agents_common/ ./agents_common/
COPY rca_worker.py .
COPY runtime_entry.py .

EXPOSE 8080

CMD ["python", "runtime_entry.py"]
