"""Contracts shared by the agent, the replay harness, the evidence gate and the handler.

The model's output is untrusted input. Powertools Parser (Pydantic) validates it
against a fixed contract: a closed root cause taxonomy, a confidence between 0 and 1,
evidence with a known source. A response that breaks the contract is not an
exception; it is a diagnosis with ``contract_error`` set, which the replay harness
treats as a semantic failure.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from aws_lambda_powertools.utilities.parser import BaseModel, Field, ValidationError, field_validator, parse

#####
# Root cause taxonomy - contracts.py
#####
# Octank classifies checkout incidents with a fixed taxonomy. The agent must pick
# one of these codes, which keeps diagnoses comparable across runs and versions and
# keeps root_cause_code bounded enough to be a trace annotation.
ROOT_CAUSE_CODES = (
    "dynamodb_write_throttling",
    "checkout_payment_timeout_misconfiguration",
    "upstream_payment_provider_outage",
    "lambda_concurrency_throttling",
    "expired_secret",
    "unknown",
)

EVIDENCE_SOURCES = ("metrics", "logs", "deployments", "runbook")
EvidenceSource = Literal["metrics", "logs", "deployments", "runbook"]

DIAGNOSIS_JSON_SHAPE = """{
  "root_cause": "one sentence explaining what happened",
  "root_cause_code": "one value from the root cause taxonomy",
  "confidence": 0.0,
  "evidence": [
    {"source": "metrics", "summary": "one sanitized fact from that source"},
    {"source": "runbook", "summary": "one sanitized fact from that source"}
  ],
  "recommended_action": "a read-only recommendation for the human operator"
}"""


def normalize_root_cause_code(value: Any) -> str:
    code = str(value or "unknown").strip().lower().replace("-", "_").replace(" ", "_")
    return code if code in ROOT_CAUSE_CODES else "unknown"


#####
# Models - contracts.py
#####
class Evidence(BaseModel):
    source: EvidenceSource
    summary: str = ""

    @field_validator("source", mode="before")
    @classmethod
    def _normalize_source(cls, value: Any) -> Any:
        # Models sometimes echo the format hint ("metrics | logs") or add detail
        # ("metrics (OrdersTable)"). Keep the first word; the Literal does the rest.
        if value is None:
            return value
        return re.split(r"[\s|(:/,-]+", str(value).strip().lower(), maxsplit=1)[0]


class Diagnosis(BaseModel):
    """What Atlas returns. Validated, never trusted."""

    root_cause: str
    root_cause_code: str
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[Evidence] = Field(default_factory=list)
    recommended_action: str

    @field_validator("root_cause_code", mode="before")
    @classmethod
    def _normalize_code(cls, value: Any) -> str:
        return normalize_root_cause_code(value)


class IncidentEvent(BaseModel):
    """What invokes Atlas: a direct replay, or the alarm intake function."""

    incident_id: str = "INC-2026-001"
    agent_run_id: str | None = None
    source: str = "direct"
    alarm_count: int = 1


#####
# Parsing - contracts.py
#####
_FALLBACK = {
    "root_cause": "The model did not return the required diagnosis contract.",
    "root_cause_code": "unknown",
    "confidence": 0.0,
    "evidence": [],
    "recommended_action": "Do not change production. Inspect the agent response.",
}


def parse_diagnosis(raw_text: str) -> dict[str, Any]:
    """Parse and validate the JSON object returned by the model.

    Accepts a bare object or one wrapped in a Markdown fence. Never raises: a
    malformed answer is a semantic failure, not an execution failure.
    """

    # Models think out loud and wrap things in fences. Keep only the outermost JSON object.
    candidate = re.sub(r"<thinking>.*?</thinking>", "", raw_text, flags=re.DOTALL).strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", candidate, re.DOTALL)
    if fenced:
        candidate = fenced.group(1)
    else:
        outer = re.search(r"\{.*\}", candidate, re.DOTALL)
        if outer:
            candidate = outer.group(0)

    try:
        raw = json.loads(candidate)
    except json.JSONDecodeError as error:
        return {**_FALLBACK, "contract_error": f"invalid_json: {error}", "raw_response": raw_text[:2000]}
    if not isinstance(raw, dict):
        return {**_FALLBACK, "contract_error": "not_an_object", "raw_response": raw_text[:2000]}

    try:
        return parse(event=raw, model=Diagnosis).model_dump()
    except ValidationError as error:
        missing = sorted({str(err["loc"][0]) for err in error.errors() if err["type"] == "missing"})
        invalid = sorted({".".join(str(part) for part in err["loc"]) for err in error.errors() if err["type"] != "missing"})
        problems = []
        if missing:
            problems.append("missing_fields: " + ", ".join(missing))
        if invalid:
            problems.append("invalid_fields: " + ", ".join(invalid))
        # Keep what the model did say, so the record shows the wrong answer it gave.
        lenient = {**_FALLBACK, **{key: raw[key] for key in _FALLBACK if key in raw}}
        lenient["root_cause_code"] = normalize_root_cause_code(raw.get("root_cause_code"))
        lenient["evidence"] = [item for item in raw.get("evidence", []) if isinstance(item, dict)]
        lenient["contract_error"] = "; ".join(problems)
        return lenient


def evidence_sources(diagnosis: dict[str, Any]) -> set[str]:
    """Return the distinct, known evidence sources cited by a diagnosis."""

    sources: set[str] = set()
    for item in diagnosis.get("evidence", []):
        if isinstance(item, dict) and item.get("source"):
            source = str(item["source"]).strip().lower()
            if source in EVIDENCE_SOURCES:
                sources.add(source)
    return sources


def confidence_band(confidence: Any) -> str:
    """Bucket a confidence score so it can be an annotation or a log key."""

    try:
        value = float(confidence)
    except (TypeError, ValueError):
        return "unknown"
    if value >= 0.85:
        return "high"
    if value >= 0.6:
        return "medium"
    return "low"
