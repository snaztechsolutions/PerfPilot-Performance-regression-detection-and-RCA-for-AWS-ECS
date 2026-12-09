# AgentCore Runtime requirements:
#   - architecture must be linux/arm64
#   - the container must listen on port 8080
#   - it must serve POST /invocations and GET /ping
#
# Do not remove the --platform flag. An x86 image is rejected at runtime
# creation with an error that does not identify the architecture as the cause.

FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    AWS_REGION=us-east-1 \
    OTEL_SERVICE_NAME=ecs-cloudwatch-rca

# Optional fallback values, used only when the invocation payload omits them.
# Declared as ARG so they can be set at build time with --build-arg.
#
# Leaving DEFAULT_ECS_SERVICE empty is recommended. The agent then discovers
# every service in the cluster rather than defaulting to a single one.
ARG DEFAULT_ECS_CLUSTER=""
ARG DEFAULT_ECS_SERVICE=""
ARG DEFAULT_PERIOD_SECONDS="60"
ARG MAX_SERVICES="100"

ENV DEFAULT_ECS_CLUSTER=${DEFAULT_ECS_CLUSTER} \
    DEFAULT_ECS_SERVICE=${DEFAULT_ECS_SERVICE} \
    DEFAULT_PERIOD_SECONDS=${DEFAULT_PERIOD_SECONDS} \
    MAX_SERVICES=${MAX_SERVICES}

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agents_common/ ./agents_common/
COPY ecs_cloudwatch_rca.py .
COPY runtime_entry.py .

EXPOSE 8080

CMD ["python", "runtime_entry.py"]
