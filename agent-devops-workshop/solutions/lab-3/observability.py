"""Observability for Atlas. Complete file after Lab 3.

- Lab 1: Logger with buffering, Strands hooks, flush on semantic failure
- Lab 2: Tracer subsegment and annotations, Strands OpenTelemetry
- Lab 3: Metrics from AgentResult
"""

from __future__ import annotations

#####
# imports - observability.py
#####
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from aws_lambda_powertools import Logger, Metrics, Tracer
from aws_lambda_powertools.logging.buffer import LoggerBufferConfig
from aws_lambda_powertools.metrics import MetricUnit
from strands.hooks import (
    AfterInvocationEvent,
    AfterModelCallEvent,
    AfterToolCallEvent,
    BeforeToolCallEvent,
    HookProvider,
    HookRegistry,
)

from contracts import confidence_band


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
logger = Logger(
    buffer_config=LoggerBufferConfig(
        max_bytes=64 * 1024,
        buffer_at_verbosity="DEBUG",
        flush_on_error_log=True,
    )
)


#####
# Decision context hooks - observability.py
#####
class DecisionContextHooks(HookProvider):
    """Record the choices Atlas makes inside the Strands agent loop, at DEBUG."""

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        registry.add_callback(BeforeToolCallEvent, self.on_tool_selected)
        registry.add_callback(AfterToolCallEvent, self.on_tool_completed)
        registry.add_callback(AfterModelCallEvent, self.on_model_completed)
        registry.add_callback(AfterInvocationEvent, self.on_loop_completed)

    def on_tool_selected(self, event: BeforeToolCallEvent) -> None:
        tool_name = event.tool_use.get("name", "unknown")
        run_state.tool_sequence.append(tool_name)
        logger.debug(
            "Atlas selected a tool",
            event="tool_selected",
            cycle=run_state.model_calls,
            tool_name=tool_name,
            tool_input=_sanitize_tool_input(event.tool_use.get("input", {})),
        )

    def on_tool_completed(self, event: AfterToolCallEvent) -> None:
        logger.debug(
            "Atlas received a tool result",
            event="tool_completed",
            cycle=run_state.model_calls,
            tool_name=event.tool_use.get("name", "unknown"),
            duration_ms=round((event.duration or 0) * 1000),
            **_summarize_tool_result(event.result),
        )

    def on_model_completed(self, event: AfterModelCallEvent) -> None:
        run_state.model_calls += 1
        stop_reason = event.stop_response.stop_reason if event.stop_response else "exception"
        run_state.stop_reasons.append(str(stop_reason))
        logger.debug(
            "Model call completed",
            event="model_completed",
            cycle=run_state.model_calls,
            stop_reason=stop_reason,
        )

    def on_loop_completed(self, event: AfterInvocationEvent) -> None:
        if event.result is None:
            return
        loop_metrics = event.result.metrics
        logger.debug(
            "Agent loop completed",
            event="agent_loop_completed",
            cycles=loop_metrics.cycle_count,
            tool_calls=sum(tool.call_count for tool in loop_metrics.tool_metrics.values()),
            input_tokens=loop_metrics.accumulated_usage.get("inputTokens", 0),
            output_tokens=loop_metrics.accumulated_usage.get("outputTokens", 0),
            stop_reason=str(event.result.stop_reason),
        )


def configure_agent_observability(agent: Any, *, incident_id: str, agent_run_id: str) -> None:
    """Attach the decision context hooks to the agent."""

    del incident_id, agent_run_id  # already on every log record via append_keys
    agent.hooks.add_hook(DecisionContextHooks())


#####
# Tracer - observability.py
#####
tracer = Tracer()


#####
# Investigation boundary - observability.py
#####
@contextmanager
def trace_agent_run(
    *, incident_id: str, agent_run_id: str, agent_version: str, prompt_version: str
) -> Iterator[None]:
    """One investigation: reset state, correlate every signal, open the trace boundary."""

    run_state.reset()
    logger.append_keys(
        incident_id=incident_id,
        agent_run_id=agent_run_id,
        agent_version=agent_version,
        prompt_version=prompt_version,
    )

    with tracer.provider.in_subsegment("## atlas.investigation"):
        # Indexed and searchable: bounded values only.
        tracer.put_annotation("agent_version", agent_version)
        tracer.put_annotation("prompt_version", prompt_version)
        # Not indexed: fine for unbounded identifiers.
        tracer.put_metadata(
            "investigation",
            {"incident_id": incident_id, "agent_run_id": agent_run_id},
            namespace="atlas",
        )
        yield


#####
# Outcome - observability.py
#####
def record_outcome(*, diagnosis: dict[str, Any], evaluation: dict[str, Any]) -> None:
    """One INFO record per run, plus the annotations that make the trace searchable."""

    outcome = "passed" if evaluation.get("passed") else "failed"
    band = confidence_band(diagnosis.get("confidence"))

    logger.info(
        "Atlas produced a diagnosis",
        event="agent_outcome",
        outcome=outcome,
        root_cause_code=diagnosis.get("root_cause_code"),
        confidence=diagnosis.get("confidence"),
        confidence_band=band,
        tool_sequence=run_state.tool_sequence,
        observed_evidence=evaluation.get("observed_evidence", []),
        missing_evidence=evaluation.get("missing_evidence", []),
        evidence_gate=evaluation.get("evidence_gate"),
    )

    tracer.put_annotation("outcome", outcome)
    tracer.put_annotation("confidence_band", band)
    tracer.put_annotation("primary_tool", run_state.primary_tool)
    tracer.put_annotation("root_cause_code", str(diagnosis.get("root_cause_code", "unknown")))
    tracer.put_metadata(
        "decision",
        {
            "tool_sequence": run_state.tool_sequence,
            "stop_reasons": run_state.stop_reasons,
            "observed_evidence": evaluation.get("observed_evidence", []),
            "missing_evidence": evaluation.get("missing_evidence", []),
            "evidence_gate": evaluation.get("evidence_gate"),
        },
        namespace="atlas",
    )


#####
# Semantic failure - observability.py
#####
def flush_on_semantic_failure(evaluation: dict[str, Any]) -> None:
    """A wrong answer is an ERROR. The ERROR record releases the buffered decision path."""

    if evaluation.get("passed"):
        return

    logger.error(
        "Atlas diagnosis failed the replay harness",
        event="semantic_failure",
        expected_root_cause_code=evaluation.get("expected_root_cause_code"),
        actual_root_cause_code=evaluation.get("actual_root_cause_code"),
        missing_evidence=evaluation.get("missing_evidence", []),
        reasons=evaluation.get("reasons", []),
    )


#####
# Metrics - observability.py
#####
metrics = Metrics()


def publish_result_metrics(
    *, agent_results: list[Any], diagnosis: dict[str, Any], evaluation: dict[str, Any]
) -> None:
    """Publish quality next to effort and cost, with bounded dimensions only."""

    loop_metrics = [result.metrics for result in agent_results]
    cycles = sum(item.cycle_count for item in loop_metrics)
    tool_calls = sum(
        tool.call_count for item in loop_metrics for tool in item.tool_metrics.values()
    )
    input_tokens = sum(item.accumulated_usage.get("inputTokens", 0) for item in loop_metrics)
    output_tokens = sum(item.accumulated_usage.get("outputTokens", 0) for item in loop_metrics)
    # inputTokens leaves out the tokens Amazon Bedrock read from its prompt cache. They are
    # billed at their own rate, so they get their own metric and their own term in the cost.
    cache_read_tokens = sum(
        item.accumulated_usage.get("cacheReadInputTokens", 0) for item in loop_metrics
    )
    latency_ms = sum(sum(item.cycle_durations) for item in loop_metrics) * 1000

    input_rate = float(os.getenv("ESTIMATED_INPUT_TOKEN_COST_PER_MILLION_USD", "0"))
    output_rate = float(os.getenv("ESTIMATED_OUTPUT_TOKEN_COST_PER_MILLION_USD", "0"))
    cache_read_rate = float(os.getenv("ESTIMATED_CACHE_READ_TOKEN_COST_PER_MILLION_USD", "0"))
    estimated_cost = (
        input_tokens * input_rate + cache_read_tokens * cache_read_rate + output_tokens * output_rate
    ) / 1_000_000

    passed = bool(evaluation.get("passed"))
    high_confidence_failure = (not passed) and confidence_band(diagnosis.get("confidence")) == "high"

    metrics.set_default_dimensions(
        AgentVersion=os.getenv("AGENT_VERSION", "v1"),
        PromptVersion=os.getenv("PROMPT_VERSION", "fast-path-v1"),
    )
    metrics.add_dimension(name="Outcome", value="passed" if passed else "failed")

    metrics.add_metric(name="SemanticFailure", unit=MetricUnit.Count, value=0 if passed else 1)
    metrics.add_metric(
        name="HighConfidenceFailure", unit=MetricUnit.Count, value=1 if high_confidence_failure else 0
    )
    metrics.add_metric(name="AgentAttempts", unit=MetricUnit.Count, value=len(agent_results))
    metrics.add_metric(name="AgentCycles", unit=MetricUnit.Count, value=cycles)
    metrics.add_metric(name="ToolCalls", unit=MetricUnit.Count, value=tool_calls)
    metrics.add_metric(name="InputTokens", unit=MetricUnit.Count, value=input_tokens)
    metrics.add_metric(name="CacheReadInputTokens", unit=MetricUnit.Count, value=cache_read_tokens)
    metrics.add_metric(name="OutputTokens", unit=MetricUnit.Count, value=output_tokens)
    metrics.add_metric(name="DiagnosisLatency", unit=MetricUnit.Milliseconds, value=latency_ms)
    metrics.add_metric(name="EstimatedCostUsd", unit=MetricUnit.NoUnit, value=estimated_cost)

    # High-cardinality context travels as EMF metadata: queryable in Logs Insights,
    # never a dimension.
    metrics.add_metadata(key="root_cause_code", value=diagnosis.get("root_cause_code"))
    metrics.add_metadata(key="tool_sequence", value=run_state.tool_sequence)
