"""Read-only investigation tools for Atlas.

Every tool reads JSON bundled with the function. Nothing here can change an AWS
resource, which is why Atlas is allowed to run unattended at night.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from strands import tool

DATA_DIR = Path(__file__).parent / "data"


def _load_json(filename: str) -> Any:
    with (DATA_DIR / filename).open(encoding="utf-8") as data_file:
        return json.load(data_file)


@tool
def get_metrics(service: str, window_minutes: int = 15) -> str:
    """Return service and dependency metrics for the incident window.

    Args:
        service: Service name from the incident, for example checkout-api.
        window_minutes: Lookback window in minutes.
    """

    payload = _load_json("metrics.json")
    return json.dumps(
        {"source": "metrics", "service": service, "window_minutes": window_minutes, "data": payload}
    )


@tool
def search_logs(service: str, query: str = "ERROR OR timeout") -> str:
    """Search sanitized application logs for the incident window.

    Args:
        service: Service name from the incident, for example checkout-api.
        query: Free-text search. Terms separated by OR are matched independently.
    """

    payload = _load_json("logs.json")
    terms = [term.strip().lower() for term in query.replace(" OR ", "|").split("|") if term.strip()]
    entries = payload.get("entries", [])
    matched = [
        entry
        for entry in entries
        if any(term in json.dumps(entry).lower() for term in terms)
    ]
    note = None
    if not matched:
        note = "No entries matched the query. Returning every entry in the incident window."
        matched = entries

    return json.dumps(
        {
            "source": "logs",
            "service": service,
            "query": query,
            "note": note,
            "data": {"service": payload.get("service"), "entries": matched},
        }
    )


@tool
def get_recent_deployments(service: str, hours: int = 2) -> str:
    """Return deployments and configuration changes before the incident.

    Args:
        service: Service name from the incident, for example checkout-api.
        hours: Lookback window in hours.
    """

    payload = _load_json("deployments.json")
    return json.dumps({"source": "deployments", "service": service, "hours": hours, "data": payload})


@tool
def read_runbook(service: str) -> str:
    """Return the current operations runbook for a service.

    Args:
        service: Service name from the incident, for example checkout-api.
    """

    runbook = (DATA_DIR / "runbook.md").read_text(encoding="utf-8")
    return json.dumps({"source": "runbook", "service": service, "data": runbook})


ALL_TOOLS = [get_metrics, search_logs, get_recent_deployments, read_runbook]
