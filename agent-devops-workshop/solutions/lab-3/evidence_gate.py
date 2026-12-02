"""Evidence gate: Priya's rule, enforced in code rather than in the prompt. Lab 3.

"A recommendation that changes production must cite logs, recent deployments, and
at least two independent sources." The gate never looks at the replay harness or at
the confidence score. It only checks evidence, which is the only thing it can check
in production where nobody knows the right answer yet.
"""

from __future__ import annotations

from typing import Any, Callable

from contracts import evidence_sources
from evaluator import evaluate_diagnosis

#####
# Evidence contract - evidence_gate.py
#####
REQUIRED_EVIDENCE = {"logs", "deployments"}
MINIMUM_INDEPENDENT_SOURCES = 2

RetryAgent = Callable[[list[str]], dict[str, Any]]


def missing_requirements(diagnosis: dict[str, Any]) -> list[str]:
    """Return what the diagnosis still has to cite before it can be acted on."""

    sources = evidence_sources(diagnosis)
    missing = set(REQUIRED_EVIDENCE.difference(sources))
    if len(sources) < MINIMUM_INDEPENDENT_SOURCES:
        missing.add("at_least_two_independent_sources")
    return sorted(missing)


#####
# Gate - evidence_gate.py
#####
def apply_evidence_gate(
    diagnosis: dict[str, Any],
    evaluation: dict[str, Any],
    retry_agent: RetryAgent,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Enforce the evidence contract with exactly one bounded retry."""

    requirements = missing_requirements(diagnosis)
    if not requirements:
        evaluation["evidence_gate"] = {"status": "passed", "attempts": 1}
        return diagnosis, evaluation

    retry_diagnosis = retry_agent(requirements)
    retry_evaluation = evaluate_diagnosis(retry_diagnosis)
    retry_evaluation["evidence_gate"] = {
        "status": "passed_after_retry" if not missing_requirements(retry_diagnosis) else "failed_after_retry",
        "attempts": 2,
        "first_attempt": {
            "root_cause_code": diagnosis.get("root_cause_code"),
            "confidence": diagnosis.get("confidence"),
            "missing_requirements": requirements,
        },
    }
    return retry_diagnosis, retry_evaluation
