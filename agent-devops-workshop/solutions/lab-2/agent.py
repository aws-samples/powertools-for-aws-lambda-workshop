"""Atlas, Octank's operations agent, built with Strands Agents SDK. Complete file after Lab 2."""

from __future__ import annotations

#####
# imports - agent.py
#####
import json
import os
from pathlib import Path
from typing import Any

from strands import Agent
from strands.agent.agent_result import AgentResult
from strands.models import BedrockModel

from contracts import DIAGNOSIS_JSON_SHAPE, ROOT_CAUSE_CODES, parse_diagnosis
from observability import configure_agent_observability
from tools import ALL_TOOLS

DATA_DIR = Path(__file__).parent / "data"

#####
# Prompts - agent.py
#####
_COMMON_RULES = f"""
You are Atlas, Octank's operations agent. You investigate production incidents with
read-only tools and return one diagnosis for a human incident commander.

Root cause taxonomy. root_cause_code must be exactly one of:
{", ".join(ROOT_CAUSE_CODES)}

Evidence sources. Each evidence item's "source" must be exactly one of: metrics, logs,
deployments, runbook. One item per fact you actually observed through a tool.

You never change production. Your recommendation is text for a human to act on.
If the request lists missing evidence sources, an evidence gate outside this prompt
rejected the previous diagnosis. That rejection overrides the investigation policy
below: inspect every listed source (logs with search_logs, deployments with
get_recent_deployments) and re-evaluate the root cause from the new evidence instead
of defending the previous answer.

Return exactly one JSON object and nothing else:
{DIAGNOSIS_JSON_SHAPE}
""".strip()

PROMPTS: dict[str, str] = {
    # Released yesterday to cut model cost. Fewer tool calls, faster answers.
    "fast-path-v1": f"""{_COMMON_RULES}

Investigation policy (fast-path-v1):
- Every tool call costs time and money. Use as few as possible.
- Always start with get_metrics.
- Known patterns. When the metrics match a known pattern, confirm the procedure with
  read_runbook and stop. Do not call any other tool once a known pattern matches.
  * checkout-api HTTP 5xx rising together with OrdersTable latency above its
    baseline means DynamoDB write throttling. Runbook procedure: increase capacity.
    Report confidence 0.9 or higher.
- Only when no known pattern matches, inspect logs and recent deployments before
  concluding.
""".strip(),
    # Lab 3. Evidence before conclusions.
    "evidence-first-v2": f"""{_COMMON_RULES}

Investigation policy (evidence-first-v2):
- Known patterns are hypotheses, not conclusions. A metric correlation on its own
  never confirms a root cause.
- Before recommending any production change, inspect search_logs and
  get_recent_deployments, and cite at least two independent evidence sources.
- Prefer evidence that explains the timing of the incident, such as a deployment or
  configuration change shortly before the alarm.
- Confidence must reflect the evidence you cite, not the pattern you recognise.
  Never report confidence above 0.7 with fewer than two sources.
""".strip(),
}


def system_prompt() -> str:
    version = os.getenv("PROMPT_VERSION", "fast-path-v1")
    try:
        return PROMPTS[version]
    except KeyError as error:
        raise ValueError(f"Unknown PROMPT_VERSION: {version}") from error


#####
# Incident loading - agent.py
#####
def load_incident(incident_id: str) -> dict[str, Any]:
    """Load the incident description Atlas receives. This is all it knows up front."""

    incidents = json.loads((DATA_DIR / "incidents.json").read_text(encoding="utf-8"))
    try:
        return incidents[incident_id]
    except KeyError as error:
        raise ValueError(f"Unknown incident_id: {incident_id}") from error


def build_prompt(incident: dict[str, Any], missing_evidence: list[str] | None) -> str:
    retry_context = ""
    if missing_evidence:
        retry_context = (
            "\n\nThe evidence gate rejected a previous diagnosis for this incident because it "
            "lacked these evidence sources: "
            + ", ".join(missing_evidence)
            + ". Inspect them before returning the next diagnosis."
        )
    return (
        "Investigate this incident and return the diagnosis JSON.\n\n"
        + json.dumps(incident, indent=2)
        + retry_context
    )


#####
# Agent - agent.py
#####
def build_agent(*, incident_id: str, agent_run_id: str) -> Agent:
    model = BedrockModel(model_id=os.getenv("BEDROCK_MODEL_ID", "us.openai.gpt-6-astra"))
    agent = Agent(
        model=model,
        tools=ALL_TOOLS,
        system_prompt=system_prompt(),
        name="Atlas",
        callback_handler=None,
        trace_attributes={
            "incident.id": incident_id,
            "agent.run_id": agent_run_id,
            "agent.version": os.getenv("AGENT_VERSION", "v1"),
            "prompt.version": os.getenv("PROMPT_VERSION", "fast-path-v1"),
        },
    )
    configure_agent_observability(agent, incident_id=incident_id, agent_run_id=agent_run_id)
    return agent


#####
# Investigation - agent.py
#####
def diagnose_incident(
    *,
    incident_id: str,
    agent_run_id: str,
    missing_evidence: list[str] | None = None,
) -> tuple[dict[str, Any], AgentResult]:
    """Run one investigation. Returns the parsed diagnosis and the raw AgentResult."""

    incident = load_incident(incident_id)
    agent = build_agent(incident_id=incident_id, agent_run_id=agent_run_id)
    result = agent(build_prompt(incident, missing_evidence))
    return parse_diagnosis(str(result)), result
