"""
AgentCore Runtime entrypoint.

BedrockAgentCoreApp provides the HTTP server the runtime requires:
    POST /invocations  ->  invoke(payload)
    GET  /ping         ->  health check

Both are served on port 8080.
"""

import json
import logging

from bedrock_agentcore import BedrockAgentCoreApp

from ecs_cloudwatch_rca import lambda_handler

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload):
    """
    Service selection, in order of precedence:

      1. Explicit list with per-service ARNs:
         {"ecs_cluster_name": "prod",
          "services": [{"ecs_service_name": "a",
                        "target_group_arn": "...",
                        "load_balancer_arn": "..."}]}

      2. Names only, ARNs resolved from the ECS API:
         {"ecs_cluster_name": "prod",
          "ecs_service_names": ["svc-a", "svc-b"]}

      3. Single name, backward compatible:
         {"ecs_cluster_name": "prod", "ecs_service_name": "svc-a"}

      4. Discover every service in the cluster:
         {"ecs_cluster_name": "prod"}

    Optional in every form:
      service_filter  substring or list of substrings to narrow discovery
      start_time      ISO-8601, defaults to 15 minutes ago
      end_time        ISO-8601, defaults to now
      period          seconds, minimum and default 60
    """
    logger.info("Incoming payload: %s", json.dumps(payload or {}, default=str))

    try:
        return lambda_handler(payload or {}, None)
    except Exception as exc:
        logger.exception("Agent failed")
        return {"passed": False, "error": str(exc), "services": {}}


if __name__ == "__main__":
    app.run()
