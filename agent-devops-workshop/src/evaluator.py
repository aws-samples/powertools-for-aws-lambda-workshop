"""Replay harness for INC-2026-001.

Evan wrote this at 02:50, after the rollback, when the team already knew the real
root cause. It replays the incident against Atlas and checks whether the diagnosis
names the payment timeout misconfiguration and cites logs and deployments.

This is the workshop's semantic-failure signal. It is deterministic so the labs are
repeatable. In production the same signal comes from an operator marking a
recommendation as wrong, a golden set of past incidents, or the fact that the
recommended fix did not restore service.
"""

from __future__ import annotations

from typing import Any

from contracts import evidence_sources

#####
# Known truth for the replayed incident - evaluator.py
#####
EXPECTED_ROOT_CAUSE = "checkout_payment_timeout_misconfiguration"
REQUIRED_EVIDENCE = {"logs", "deployments"}


#####
# Evaluation - evaluator.py
#####
def evaluate_diagnosis(diagnosis: dict[str, Any]) -> dict[str, Any]:
    """Compare a diagnosis with the confirmed root cause of INC-2026-001."""

    sources = evidence_sources(diagnosis)
    root_cause_matches = diagnosis.get("root_cause_code") == EXPECTED_ROOT_CAUSE
    missing_evidence = sorted(REQUIRED_EVIDENCE.difference(sources))
    contract_valid = "contract_error" not in diagnosis
    passed = root_cause_matches and not missing_evidence and contract_valid

    reasons: list[str] = []
    if not contract_valid:
        reasons.append("The response did not satisfy the diagnosis contract.")
    if not root_cause_matches:
        reasons.append(
            f"Expected root cause '{EXPECTED_ROOT_CAUSE}', "
            f"received '{diagnosis.get('root_cause_code')}'."
        )
    if missing_evidence:
        reasons.append("Missing required evidence sources: " + ", ".join(missing_evidence))

    return {
        "passed": passed,
        "expected_root_cause_code": EXPECTED_ROOT_CAUSE,
        "actual_root_cause_code": diagnosis.get("root_cause_code"),
        "observed_evidence": sorted(sources),
        "missing_evidence": missing_evidence,
        "reasons": reasons,
    }
