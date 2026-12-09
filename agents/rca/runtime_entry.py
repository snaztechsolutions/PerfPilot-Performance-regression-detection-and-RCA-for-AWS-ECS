"""
AgentCore Runtime entrypoint for the RCA agent.

BedrockAgentCoreApp provides the HTTP server the runtime requires:
    POST /invocations  -> invoke(payload)
    GET  /ping         -> health check
"""

import json
import logging

from bedrock_agentcore import BedrockAgentCoreApp

from rca_worker import lambda_handler

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload):
    """
    payload:
    {
      "repo_full_name": "owner/repo",
      "base_sha": "...",
      "head_sha": "...",
      "files": [...],
      "regression_context": {...}
    }
    """
    logger.info("Incoming payload: %s", json.dumps(payload or {}, default=str))

    try:
        return lambda_handler(payload or {}, None)
    except Exception as exc:
        logger.exception("RCA agent failed")
        return {"passed": False, "error": str(exc), "rca": {}}


if __name__ == "__main__":
    app.run()
