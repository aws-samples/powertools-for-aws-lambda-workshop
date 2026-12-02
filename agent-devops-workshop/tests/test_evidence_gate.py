import unittest

import _paths
from evaluator import evaluate_diagnosis

starter_gate = _paths.reload_src("evidence_gate")
gate = _paths.load_solution("lab-3", "evidence_gate")

FIRST_ATTEMPT = {
    "root_cause_code": "dynamodb_write_throttling",
    "confidence": 0.92,
    "evidence": [
        {"source": "metrics", "summary": "OrdersTable latency rose"},
        {"source": "runbook", "summary": "Increase capacity"},
    ],
}

RETRY_ATTEMPT = {
    "root_cause_code": "checkout_payment_timeout_misconfiguration",
    "confidence": 0.95,
    "evidence": [
        {"source": "logs", "summary": "configured_timeout_ms 80"},
        {"source": "deployments", "summary": "version 42 changed PAYMENT_TIMEOUT_MS"},
    ],
}


def never_retry(_missing):
    raise AssertionError("retry must not be called")


class StarterGateTests(unittest.TestCase):
    def test_starter_passes_everything_through(self):
        calls = []
        diagnosis, evaluation = starter_gate.apply_evidence_gate(
            FIRST_ATTEMPT, evaluate_diagnosis(FIRST_ATTEMPT), lambda missing: calls.append(missing)
        )
        self.assertIs(diagnosis, FIRST_ATTEMPT)
        self.assertFalse(evaluation["passed"])
        self.assertEqual(calls, [])


class EvidenceGateTests(unittest.TestCase):
    def test_requires_logs_deployments_and_two_sources(self):
        self.assertEqual(gate.missing_requirements(FIRST_ATTEMPT), ["deployments", "logs"])
        self.assertEqual(
            gate.missing_requirements({"evidence": [{"source": "logs"}]}),
            ["at_least_two_independent_sources", "deployments"],
        )
        self.assertEqual(gate.missing_requirements(RETRY_ATTEMPT), [])

    def test_retries_once_with_the_missing_requirements(self):
        calls = []

        def retry_agent(missing):
            calls.append(missing)
            return RETRY_ATTEMPT

        diagnosis, evaluation = gate.apply_evidence_gate(
            FIRST_ATTEMPT, evaluate_diagnosis(FIRST_ATTEMPT), retry_agent
        )
        self.assertEqual(calls, [["deployments", "logs"]])
        self.assertEqual(diagnosis["root_cause_code"], "checkout_payment_timeout_misconfiguration")
        self.assertTrue(evaluation["passed"])
        self.assertEqual(evaluation["evidence_gate"]["status"], "passed_after_retry")
        self.assertEqual(evaluation["evidence_gate"]["attempts"], 2)
        self.assertEqual(
            evaluation["evidence_gate"]["first_attempt"]["root_cause_code"], "dynamodb_write_throttling"
        )

    def test_does_not_retry_when_evidence_is_complete(self):
        diagnosis, evaluation = gate.apply_evidence_gate(
            RETRY_ATTEMPT, evaluate_diagnosis(RETRY_ATTEMPT), never_retry
        )
        self.assertIs(diagnosis, RETRY_ATTEMPT)
        self.assertEqual(evaluation["evidence_gate"], {"status": "passed", "attempts": 1})

    def test_gate_checks_evidence_not_truth(self):
        # A wrong answer with complete evidence passes the gate. The gate cannot know the
        # right answer in production; only the replay harness can. Both signals are needed.
        wrong_with_evidence = {**RETRY_ATTEMPT, "root_cause_code": "expired_secret"}
        _, evaluation = gate.apply_evidence_gate(
            wrong_with_evidence, evaluate_diagnosis(wrong_with_evidence), never_retry
        )
        self.assertEqual(evaluation["evidence_gate"]["status"], "passed")
        self.assertFalse(evaluation["passed"])

    def test_second_failure_is_reported_not_retried_again(self):
        calls = []

        def retry_agent(missing):
            calls.append(missing)
            return FIRST_ATTEMPT

        _, evaluation = gate.apply_evidence_gate(
            FIRST_ATTEMPT, evaluate_diagnosis(FIRST_ATTEMPT), retry_agent
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(evaluation["evidence_gate"]["status"], "failed_after_retry")
        self.assertFalse(evaluation["passed"])


if __name__ == "__main__":
    unittest.main()
