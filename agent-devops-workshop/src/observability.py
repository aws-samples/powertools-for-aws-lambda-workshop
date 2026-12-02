"""Observability for Atlas.

Atlas is instrumented the way every Lambda function at Octank is: Powertools for AWS
Lambda Logger with structured JSON logs, X-Ray tracing on, alarms on Errors and
Duration. That is function observability. The labs turn it into agent observability.

This is the file you will change in every lab. The starting version already contains
the plumbing (run state, sanitizers) so the labs can focus on the signals. Each lab
replaces one or more sections:

- Lab 1: Logger with buffering, Strands hooks, flush on semantic failure
- Lab 2: Tracer subsegment and annotations, Strands OpenTelemetry
- Lab 3: Metrics from AgentResult
"""

from __future__ import annotations

#####
# imports - observability.py
#####
import json
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any

from aws_lambda_powertools import Logger


#####
# Run state - observability.py
#####
@dataclass
class RunState:
    """What Atlas did during the current investigation. Reset at the start of each run."""

    tool_sequence: list[str] = field(default_factory=list)
    model_calls: int = 0
    stop_reasons: list[str] = field(default_factory=list)

    def reset(self) -> None:
        self.tool_sequence.clear()
        self.model_calls = 0
        self.stop_reasons.clear()

    @property
    def primary_tool(self) -> str:
        return self.tool_sequence[0] if self.tool_sequence else "none"


run_state = RunState()


#####
# Decision record helpers - observability.py
#####
# Never log a payload you did not choose to log. Tool arguments go through an
# allow-list; tool results are reduced to status, size and evidence source.
ALLOWED_TOOL_ARGUMENTS = {"service", "window_minutes", "hours", "query"}


def _sanitize_tool_input(tool_input: Any) -> dict[str, Any]:
    """Keep only allow-listed arguments."""

    if not isinstance(tool_input, dict):
        return {"value_type": type(tool_input).__name__}
    return {key: value for key, value in tool_input.items() if key in ALLOWED_TOOL_ARGUMENTS}


def _summarize_tool_result(result: Any) -> dict[str, Any]:
    """Record that evidence was returned, and from which source, not the evidence itself."""

    if not isinstance(result, dict):
        return {"status": "unknown"}

    summary: dict[str, Any] = {"status": result.get("status", "unknown")}
    content = result.get("content") or []
    text = content[0].get("text") if content and isinstance(content[0], dict) else None
    if not text:
        return summary

    summary["payload_bytes"] = len(text)
    try:
        payload = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return summary

    summary["evidence_source"] = payload.get("source", "unknown")
    if payload.get("note"):
        summary["note"] = payload["note"]
    return summary


#####
# Logger - observability.py
#####
# Standard Octank Lambda setup: structured JSON logs, service name from
# POWERTOOLS_SERVICE_NAME, level from POWERTOOLS_LOG_LEVEL. Lab 1 adds a buffer.
logger = Logger()


#####
# Decision context hooks - observability.py
#####
def configure_agent_observability(agent: Any, *, incident_id: str, agent_run_id: str) -> None:
    """Attach instrumentation to the Strands agent before it runs.

    Starting version: nothing. Lab 1 registers hooks that record every tool
    selection, tool result summary and model stop reason.
    """

    del agent, incident_id, agent_run_id


#####
# Investigation boundary - observability.py
#####
def trace_agent_run(**correlation: Any) -> Any:
    """Mark the start and end of one investigation.

    Starting version: a no-op context manager.
    Lab 1 resets the run state and attaches correlation keys to every log record.
    Lab 2 opens a Tracer subsegment with indexed annotations.
    """

    del correlation
    return nullcontext()


#####
# Outcome - observability.py
#####
def record_outcome(*, diagnosis: dict[str, Any], evaluation: dict[str, Any]) -> None:
    """Record what Atlas concluded. Starting version: the final answer, nothing else."""

    logger.info(
        "Atlas produced a diagnosis",
        event="agent_outcome",
        root_cause_code=diagnosis.get("root_cause_code"),
        confidence=diagnosis.get("confidence"),
        evaluation_passed=evaluation.get("passed"),
    )


#####
# Semantic failure - observability.py
#####
def flush_on_semantic_failure(evaluation: dict[str, Any]) -> None:
    """Release buffered decision context when the replay harness fails. Lab 1."""

    del evaluation


#####
# Metrics - observability.py
#####
def publish_result_metrics(
    *, agent_results: list[Any], diagnosis: dict[str, Any], evaluation: dict[str, Any]
) -> None:
    """Publish quality, effort and cost metrics from AgentResult. Lab 3."""

    del agent_results, diagnosis, evaluation
