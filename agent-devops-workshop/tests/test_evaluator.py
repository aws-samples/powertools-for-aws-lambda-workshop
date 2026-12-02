import unittest

import _paths  # noqa: F401
from evaluator import evaluate_diagnosis

WRONG_BUT_CONFIDENT = {
    "root_cause_code": "dynamodb_write_throttling",
    "confidence": 0.92,
    "evidence": [
        {"source": "metrics", "summary": "OrdersTable latency rose from 18 ms to 26 ms"},
        {"source": "runbook", "summary": "Increase capacity when latency rises"},
    ],
}

RIGHT = {
    "root_cause_code": "checkout_payment_timeout_misconfiguration",
    "confidence": 0.95,
    "evidence": [
        {"source": "logs", "summary": "configured_timeout_ms 80"},
        {"source": "deployments", "summary": "version 42 changed PAYMENT_TIMEOUT_MS"},
    ],
}


class EvaluatorTests(unittest.TestCase):
    def test_the_incident_answer_fails_even_though_nothing_crashed(self):
        evaluation = evaluate_diagnosis(WRONG_BUT_CONFIDENT)
        self.assertFalse(evaluation["passed"])
        self.assertEqual(evaluation["missing_evidence"], ["deployments", "logs"])
        self.assertEqual(evaluation["observed_evidence"], ["metrics", "runbook"])

    def test_right_answer_with_right_evidence_passes(self):
        evaluation = evaluate_diagnosis(RIGHT)
        self.assertTrue(evaluation["passed"])
        self.assertEqual(evaluation["reasons"], [])

    def test_right_answer_without_evidence_still_fails(self):
        evaluation = evaluate_diagnosis({**RIGHT, "evidence": [{"source": "metrics", "summary": "x"}]})
        self.assertFalse(evaluation["passed"])
        self.assertIn("Missing required evidence sources: deployments, logs", evaluation["reasons"])

    def test_contract_error_fails(self):
        evaluation = evaluate_diagnosis({**RIGHT, "contract_error": "missing_fields: root_cause"})
        self.assertFalse(evaluation["passed"])


if __name__ == "__main__":
    unittest.main()
