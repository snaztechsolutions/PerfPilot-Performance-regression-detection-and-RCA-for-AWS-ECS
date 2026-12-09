"""
AgentCore Runtime entrypoint for the regression agent.

BedrockAgentCoreApp provides the HTTP server the runtime requires:
    POST /invocations  -> invoke(payload)
    GET  /ping         -> health check
"""

import json
import logging

from bedrock_agentcore import BedrockAgentCoreApp

from regression_worker import lambda_handler

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload):
    """
    payload:
    {
      "repo_full_name": "owner/repo",
      "ref": "main",
      "head_sha": "...",
      "cloudwatch_context": {...},
      "skip_rca": true,
      "action": "promote_baseline"   # optional
    }
    """
    logger.info("Incoming payload: %s", json.dumps(payload or {}, default=str))

    try:
        return lambda_handler(payload or {}, None)
    except Exception as exc:
        logger.exception("Regression agent failed")
        return {"passed": False, "regression": False, "error": str(exc)}


if __name__ == "__main__":
    app.run()
