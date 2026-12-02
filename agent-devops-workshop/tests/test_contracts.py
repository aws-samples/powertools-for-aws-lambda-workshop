import json
import unittest

import _paths  # noqa: F401  (sets up sys.path and offline env)
from contracts import confidence_band, evidence_sources, parse_diagnosis

DIAGNOSIS = {
    "root_cause": "Version 42 cut the payment timeout to 80 ms.",
    "root_cause_code": "checkout_payment_timeout_misconfiguration",
    "confidence": 0.93,
    "evidence": [
        {"source": "logs", "summary": "Payment requests time out at 80 ms"},
        {"source": "deployments", "summary": "PAYMENT_TIMEOUT_MS 800 -> 80 in version 42"},
    ],
    "recommended_action": "Roll back version 42",
}


class ParseDiagnosisTests(unittest.TestCase):
    def test_parses_bare_json(self):
        parsed = parse_diagnosis(json.dumps(DIAGNOSIS))
        self.assertNotIn("contract_error", parsed)
        self.assertEqual(parsed["root_cause_code"], "checkout_payment_timeout_misconfiguration")

    def test_strips_thinking_and_finds_the_outer_object(self):
        raw = "<thinking>The runbook confirms it.</thinking>\n\nHere is my answer:\n" + json.dumps(DIAGNOSIS) + "\nLet me know."
        parsed = parse_diagnosis(raw)
        self.assertNotIn("contract_error", parsed)
        self.assertEqual(parsed["root_cause_code"], "checkout_payment_timeout_misconfiguration")

    def test_evidence_source_keeps_only_the_first_word(self):
        parsed = parse_diagnosis(json.dumps({**DIAGNOSIS, "evidence": [
            {"source": "metrics | OrdersTable", "summary": "x"},
            {"source": "Deployments (version 42)", "summary": "y"},
        ]}))
        self.assertNotIn("contract_error", parsed)
        self.assertEqual([e["source"] for e in parsed["evidence"]], ["metrics", "deployments"])

    def test_parses_fenced_json(self):
        parsed = parse_diagnosis("Here you go:\n```json\n" + json.dumps(DIAGNOSIS) + "\n```")
        self.assertNotIn("contract_error", parsed)

    def test_invalid_json_is_a_semantic_failure_not_an_exception(self):
        parsed = parse_diagnosis("I think it is DynamoDB.")
        self.assertEqual(parsed["root_cause_code"], "unknown")
        self.assertTrue(parsed["contract_error"].startswith("invalid_json"))

    def test_unknown_code_normalizes_to_unknown(self):
        parsed = parse_diagnosis(json.dumps({**DIAGNOSIS, "root_cause_code": "Payment-Timeout"}))
        self.assertEqual(parsed["root_cause_code"], "unknown")

    def test_missing_fields_are_reported_and_the_answer_is_kept(self):
        parsed = parse_diagnosis(json.dumps({"root_cause_code": "dynamodb_write_throttling", "confidence": 0.92}))
        self.assertIn("missing_fields: recommended_action, root_cause", parsed["contract_error"])
        self.assertEqual(parsed["root_cause_code"], "dynamodb_write_throttling")
        self.assertEqual(parsed["confidence"], 0.92)

    def test_confidence_outside_zero_one_is_a_contract_error(self):
        parsed = parse_diagnosis(json.dumps({**DIAGNOSIS, "confidence": 92}))
        self.assertIn("invalid_fields: confidence", parsed["contract_error"])

    def test_unknown_evidence_source_is_a_contract_error(self):
        parsed = parse_diagnosis(json.dumps({**DIAGNOSIS, "evidence": [{"source": "vibes", "summary": "x"}]}))
        self.assertIn("invalid_fields: evidence.0.source", parsed["contract_error"])

    def test_incident_event_defaults(self):
        from aws_lambda_powertools.utilities.parser import parse
        from contracts import IncidentEvent
        request = parse(event={}, model=IncidentEvent)
        self.assertEqual((request.incident_id, request.source, request.agent_run_id), ("INC-2026-001", "direct", None))
        request = parse(event={"incident_id": "INC-2026-001", "source": "alarm-intake"}, model=IncidentEvent)
        self.assertEqual(request.source, "alarm-intake")


class HelperTests(unittest.TestCase):
    def test_evidence_sources_are_normalized_and_filtered(self):
        sources = evidence_sources(
            {"evidence": [{"source": "Logs"}, {"source": "deployments"}, {"source": "vibes"}, "text"]}
        )
        self.assertEqual(sources, {"logs", "deployments"})

    def test_confidence_bands(self):
        self.assertEqual(confidence_band(0.92), "high")
        self.assertEqual(confidence_band(0.7), "medium")
        self.assertEqual(confidence_band(0.2), "low")
        self.assertEqual(confidence_band("n/a"), "unknown")


if __name__ == "__main__":
    unittest.main()
