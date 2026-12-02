"""Offline checks for the Lab 1 to Lab 3 observability solutions.

These tests never call AWS. They prove that:
- the buffer holds DEBUG records and releases them only on an ERROR record
- the Strands hooks record the decision path with sanitized inputs
- the metrics payload has bounded dimensions only
"""

from __future__ import annotations

import io
import json
import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace

import _paths

obs = _paths.load_solution("lab-3", "observability")


def capture(logger):
    """Redirect the Powertools logger to an in-memory stream and return it."""

    stream = io.StringIO()
    logger.registered_handler.setStream(stream)
    return stream


def records(stream) -> list[dict]:
    return [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]


@dataclass
class FakeToolMetrics:
    call_count: int = 1


@dataclass
class FakeLoopMetrics:
    cycle_count: int = 3
    tool_metrics: dict = field(
        default_factory=lambda: {"get_metrics": FakeToolMetrics(), "read_runbook": FakeToolMetrics()}
    )
    cycle_durations: list = field(default_factory=lambda: [1.2, 0.9, 1.1])
    accumulated_usage: dict = field(default_factory=lambda: {"inputTokens": 600, "outputTokens": 120})


def tool_result(payload: dict, status: str = "success") -> dict:
    return {"status": status, "toolUseId": "t-1", "content": [{"text": json.dumps(payload)}]}


def model_event(stop_reason):
    return SimpleNamespace(stop_response=SimpleNamespace(stop_reason=stop_reason), exception=None)


class BufferingTests(unittest.TestCase):
    def setUp(self):
        obs.run_state.reset()
        obs.logger.clear_buffer()
        self.stream = capture(obs.logger)

    def test_debug_records_stay_in_memory_until_an_error_releases_them(self):
        hooks = obs.DecisionContextHooks()
        hooks.on_tool_selected(
            SimpleNamespace(tool_use={"name": "get_metrics", "input": {"service": "checkout-api", "secret": "x"}})
        )
        hooks.on_tool_completed(
            SimpleNamespace(
                tool_use={"name": "get_metrics"},
                duration=0.21,
                result=tool_result({"source": "metrics", "data": {"orders_table": {}}}),
            )
        )
        hooks.on_model_completed(model_event("end_turn"))

        self.assertEqual(records(self.stream), [], "DEBUG records must not be emitted on their own")

        obs.flush_on_semantic_failure({"passed": True})
        self.assertEqual(records(self.stream), [], "a passing run emits nothing from the buffer")

        obs.flush_on_semantic_failure({"passed": False, "missing_evidence": ["deployments", "logs"]})
        emitted = records(self.stream)
        events = [record["event"] for record in emitted]
        self.assertEqual(events, ["tool_selected", "tool_completed", "model_completed", "semantic_failure"])
        self.assertEqual(emitted[-1]["level"], "ERROR")

    def test_tool_input_is_allow_listed_and_results_are_summarized(self):
        hooks = obs.DecisionContextHooks()
        hooks.on_tool_selected(
            SimpleNamespace(
                tool_use={
                    "name": "search_logs",
                    "input": {"service": "checkout-api", "query": "timeout", "api_key": "leak"},
                }
            )
        )
        hooks.on_tool_completed(
            SimpleNamespace(
                tool_use={"name": "search_logs"},
                duration=0.05,
                result=tool_result(
                    {
                        "source": "logs",
                        "note": "No entries matched the query. Returning every entry in the incident window.",
                        "data": {"entries": [{"message": "secret payload"}]},
                    }
                ),
            )
        )
        obs.logger.flush_buffer()
        emitted = records(self.stream)
        self.assertEqual(emitted[0]["tool_input"], {"service": "checkout-api", "query": "timeout"})
        self.assertEqual(emitted[1]["evidence_source"], "logs")
        self.assertIn("note", emitted[1])
        self.assertNotIn("secret payload", self.stream.getvalue())
        self.assertNotIn("leak", self.stream.getvalue())

    def test_outcome_is_always_emitted_at_info(self):
        obs.run_state.tool_sequence.extend(["get_metrics", "read_runbook"])
        obs.record_outcome(
            diagnosis={"root_cause_code": "dynamodb_write_throttling", "confidence": 0.92},
            evaluation={
                "passed": False,
                "observed_evidence": ["metrics", "runbook"],
                "missing_evidence": ["deployments", "logs"],
            },
        )
        emitted = records(self.stream)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["level"], "INFO")
        self.assertEqual(emitted[0]["outcome"], "failed")
        self.assertEqual(emitted[0]["confidence_band"], "high")
        self.assertEqual(emitted[0]["tool_sequence"], ["get_metrics", "read_runbook"])


class RunStateTests(unittest.TestCase):
    def test_sequence_cycles_and_stop_reasons_are_tracked(self):
        obs.run_state.reset()
        hooks = obs.DecisionContextHooks()
        hooks.on_model_completed(model_event("tool_use"))
        hooks.on_tool_selected(SimpleNamespace(tool_use={"name": "get_metrics", "input": {}}))
        hooks.on_model_completed(model_event("tool_use"))
        hooks.on_tool_selected(SimpleNamespace(tool_use={"name": "read_runbook", "input": {}}))
        hooks.on_model_completed(model_event("end_turn"))

        self.assertEqual(obs.run_state.tool_sequence, ["get_metrics", "read_runbook"])
        self.assertEqual(obs.run_state.primary_tool, "get_metrics")
        self.assertEqual(obs.run_state.model_calls, 3)
        self.assertEqual(obs.run_state.stop_reasons, ["tool_use", "tool_use", "end_turn"])

    def test_model_exception_is_recorded_as_a_stop_reason(self):
        obs.run_state.reset()
        obs.DecisionContextHooks().on_model_completed(
            SimpleNamespace(stop_response=None, exception=RuntimeError("boom"))
        )
        self.assertEqual(obs.run_state.stop_reasons, ["exception"])


class MetricsTests(unittest.TestCase):
    def test_metrics_have_bounded_dimensions_and_aggregate_attempts(self):
        obs.run_state.reset()
        obs.run_state.tool_sequence.extend(
            ["get_metrics", "read_runbook", "search_logs", "get_recent_deployments"]
        )
        obs.metrics.clear_metrics()
        obs.publish_result_metrics(
            agent_results=[
                SimpleNamespace(metrics=FakeLoopMetrics()),
                SimpleNamespace(metrics=FakeLoopMetrics()),
            ],
            diagnosis={"root_cause_code": "checkout_payment_timeout_misconfiguration", "confidence": 0.95},
            evaluation={"passed": True},
        )
        payload = obs.metrics.serialize_metric_set()
        dimensions = payload["_aws"]["CloudWatchMetrics"][0]["Dimensions"][0]
        # Powertools adds "service" from POWERTOOLS_SERVICE_NAME. Everything else is ours and bounded.
        self.assertEqual(sorted(dimensions), ["AgentVersion", "Outcome", "PromptVersion", "service"])
        self.assertEqual(payload["Outcome"], "passed")
        self.assertEqual(payload["AgentAttempts"], [2])
        self.assertEqual(payload["AgentCycles"], [6])
        self.assertEqual(payload["ToolCalls"], [4])
        self.assertEqual(payload["InputTokens"], [1200])
        self.assertEqual(payload["SemanticFailure"], [0])
        self.assertEqual(payload["HighConfidenceFailure"], [0])
        # High-cardinality context is metadata, not a dimension.
        self.assertEqual(
            payload["tool_sequence"], ["get_metrics", "read_runbook", "search_logs", "get_recent_deployments"]
        )
        self.assertNotIn("incident_id", dimensions)

    def test_high_confidence_failure_is_counted(self):
        obs.metrics.clear_metrics()
        obs.publish_result_metrics(
            agent_results=[SimpleNamespace(metrics=FakeLoopMetrics())],
            diagnosis={"root_cause_code": "dynamodb_write_throttling", "confidence": 0.92},
            evaluation={"passed": False},
        )
        payload = obs.metrics.serialize_metric_set()
        self.assertEqual(payload["Outcome"], "failed")
        self.assertEqual(payload["SemanticFailure"], [1])
        self.assertEqual(payload["HighConfidenceFailure"], [1])


class SolutionProgressionTests(unittest.TestCase):
    def test_each_lab_solution_imports_and_exposes_the_same_interface(self):
        interface = {
            "trace_agent_run",
            "configure_agent_observability",
            "record_outcome",
            "flush_on_semantic_failure",
            "publish_result_metrics",
        }
        starter = _paths.reload_src("observability")
        self.assertTrue(interface.issubset(dir(starter)))
        lab1 = _paths.load_solution("lab-1", "observability")
        lab2 = _paths.load_solution("lab-2", "observability")
        lab3 = _paths.load_solution("lab-3", "observability")
        for lab, module in (("lab-1", lab1), ("lab-2", lab2), ("lab-3", lab3)):
            self.assertTrue(interface.issubset(dir(module)), lab)
        self.assertFalse(hasattr(lab1, "tracer"))
        self.assertTrue(hasattr(lab2, "tracer"))
        self.assertFalse(hasattr(lab2, "metrics"))
        self.assertTrue(hasattr(lab3, "metrics"))


if __name__ == "__main__":
    unittest.main()
