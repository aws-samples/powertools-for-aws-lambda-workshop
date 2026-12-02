"""Evidence gate: Priya's rule, enforced in code rather than in the prompt. Lab 3.

Starting version: every diagnosis passes through unchanged.
"""

from __future__ import annotations

from typing import Any, Callable

#####
# Gate - evidence_gate.py
#####
RetryAgent = Callable[[list[str]], dict[str, Any]]


def apply_evidence_gate(
    diagnosis: dict[str, Any],
    evaluation: dict[str, Any],
    retry_agent: RetryAgent,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the first diagnosis unchanged.

    Lab 3 replaces this with a deterministic contract: logs and deployments must be
    cited, at least two independent sources are required, and the agent gets exactly
    one retry that lists what was missing.
    """

    del retry_agent
    return diagnosis, evaluation
