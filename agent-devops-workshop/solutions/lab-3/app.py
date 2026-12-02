"""AWS Lambda entry point for Atlas, Octank's operations agent. Complete file after Lab 3."""

from __future__ import annotations

#####
# imports - app.py
#####
import json
import os
from typing import Any
from uuid import uuid4

from agent import diagnose_incident
from aws_lambda_powertools.utilities.parser import parse
from contracts import IncidentEvent
from evaluator import evaluate_diagnosis
from evidence_gate import apply_evidence_gate
from observability import (
    flush_on_semantic_failure,
    logger,
    metrics,
    publish_result_metrics,
    record_outcome,
    trace_agent_run,
    tracer,
)


#####
# Lambda handler - app.py
#####
@logger.inject_lambda_context(clear_state=True, flush_buffer_on_uncaught_error=True)
@tracer.capture_lambda_handler(capture_response=False)
@metrics.log_metrics(capture_cold_start_metric=True)
def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Investigate one incident and return the diagnosis plus the replay evaluation."""

    # The event is untrusted input too: a direct replay or the alarm intake function.
    request = parse(event=event, model=IncidentEvent)
    logger.append_keys(source=request.source)  # direct replay, or the alarm intake
    incident_id = request.incident_id
    agent_run_id = request.agent_run_id or str(uuid4())
    agent_version = os.getenv("AGENT_VERSION", "v1")
    prompt_version = os.getenv("PROMPT_VERSION", "fast-path-v1")

    with trace_agent_run(
        incident_id=incident_id,
        agent_run_id=agent_run_id,
        agent_version=agent_version,
        prompt_version=prompt_version,
    ):
        diagnosis, result = diagnose_incident(incident_id=incident_id, agent_run_id=agent_run_id)
        evaluation = evaluate_diagnosis(diagnosis)
        attempts = [result]

        def retry_agent(missing_evidence: list[str]) -> dict[str, Any]:
            retry_diagnosis, retry_result = diagnose_incident(
                incident_id=incident_id,
                agent_run_id=agent_run_id,
                missing_evidence=missing_evidence,
            )
            attempts.append(retry_result)
            return retry_diagnosis

        diagnosis, evaluation = apply_evidence_gate(diagnosis, evaluation, retry_agent)

        record_outcome(diagnosis=diagnosis, evaluation=evaluation)
        flush_on_semantic_failure(evaluation)
        publish_result_metrics(agent_results=attempts, diagnosis=diagnosis, evaluation=evaluation)

    return {
        "statusCode": 200,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(
            {
                "incident_id": incident_id,
                "agent_run_id": agent_run_id,
                "source": request.source,
                "agent_version": agent_version,
                "prompt_version": prompt_version,
                "diagnosis": diagnosis,
                "evaluation": evaluation,
            }
        ),
    }
