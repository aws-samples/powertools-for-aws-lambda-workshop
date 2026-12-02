"""Offline checks for the alarm intake function (background Powertools utilities)."""

import json
import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

import _paths  # noqa: F401

os.environ.setdefault("ATLAS_FUNCTION_NAME", "atlas-test")
os.environ.setdefault("IDEMPOTENCY_TABLE", "idempotency-test")
# No DynamoDB in unit tests: idempotency is exercised at the dry-run, not here.
os.environ["POWERTOOLS_IDEMPOTENCY_DISABLED"] = "1"

import intake  # noqa: E402

STORM = json.loads((_paths.ROOT / "events" / "alarm-storm.json").read_text())["alarms"]


def sqs_event(bodies):
    return {
        "Records": [
            {
                "messageId": f"m-{index}",
                "receiptHandle": "rh",
                "body": json.dumps(body),
                "attributes": {
                    "ApproximateReceiveCount": "1",
                    "SentTimestamp": "1760320384000",
                    "SenderId": "AIDA",
                    "ApproximateFirstReceiveTimestamp": "1760320384000",
                },
                "messageAttributes": {},
                "md5OfBody": "0" * 32,
                "eventSource": "aws:sqs",
                "eventSourceARN": "arn:aws:sqs:us-west-2:123456789012:alarms",
                "awsRegion": "us-west-2",
            }
            for index, body in enumerate(bodies)
        ]
    }


class FakeContext(SimpleNamespace):
    function_name = "intake-test"
    memory_limit_in_mb = 512
    invoked_function_arn = "arn:aws:lambda:us-west-2:123456789012:function:intake-test"
    aws_request_id = "req-1"

    def get_remaining_time_in_millis(self):
        return 30_000


class CorrelationTests(unittest.TestCase):
    def test_alarms_in_the_same_quarter_hour_share_a_window(self):
        first = datetime(2026, 10, 13, 2, 13, 4, tzinfo=timezone.utc)
        last = datetime(2026, 10, 13, 2, 13, 44, tzinfo=timezone.utc)
        self.assertEqual(intake.incident_window(first), "2026-10-13T02:00Z")
        self.assertEqual(intake.incident_window(first), intake.incident_window(last))
        self.assertNotEqual(intake.incident_window(first), intake.incident_window(datetime(2026, 10, 13, 2, 31, tzinfo=timezone.utc)))

    def test_the_storm_resolves_to_the_catalogued_incident(self):
        self.assertEqual(intake.resolve_incident_id("checkout-api", "2026-10-13T02:00Z"), "INC-2026-001")

    def test_an_unknown_service_opens_a_new_incident(self):
        new_id = intake.resolve_incident_id("search-api", "2026-10-13T02:00Z")
        self.assertTrue(new_id.startswith("INC-2026-"))
        self.assertNotEqual(new_id, "INC-2026-001")


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.invocations = []
        self._original = intake._invoke_atlas
        intake._invoke_atlas = lambda incident_id: self.invocations.append(incident_id)
        intake.metrics.clear_metrics()

    def tearDown(self):
        intake._invoke_atlas = self._original

    def test_the_malformed_alarm_fails_alone_and_the_rest_reach_atlas(self):
        response = intake.lambda_handler(sqs_event(STORM), FakeContext())
        failures = response["batchItemFailures"]
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["itemIdentifier"], f"m-{len(STORM) - 1}")
        # Idempotency is disabled in unit tests, so every valid alarm invokes Atlas here.
        # With idempotency on, the ten valid alarms produce exactly one invocation.
        self.assertEqual(len(self.invocations), len(STORM) - 1)
        self.assertEqual(set(self.invocations), {"INC-2026-001"})

    def test_a_clean_batch_reports_no_failures(self):
        response = intake.lambda_handler(sqs_event(STORM[:3]), FakeContext())
        self.assertEqual(response["batchItemFailures"], [])
        self.assertEqual(len(self.invocations), 3)

    def test_wrong_state_is_rejected_by_the_contract_without_crashing_the_batch(self):
        ok_alarm = {**STORM[0], "state": "OK"}
        response = intake.lambda_handler(sqs_event([ok_alarm]), FakeContext())
        self.assertEqual(len(response["batchItemFailures"]), 1)
        self.assertEqual(self.invocations, [])


if __name__ == "__main__":
    unittest.main()
