"""Alarm intake: turns an alarm storm into one incident and hands it to Atlas.

At 02:13 eleven alarms fired in forty seconds. This function reads them from an SQS
queue in batches, validates each one, collapses every alarm for the same service in
the same 15-minute window into a single incident, and invokes Atlas once.

It is not part of the labs. It is here because this is how Atlas is invoked in
production, and because the pieces it uses are the Powertools utilities you would
reach for in any Lambda that consumes a queue:

- BatchProcessor: process the SQS batch record by record, report partial failures
  so only the bad record goes back to the queue (and eventually to the DLQ)
- Parser: a Pydantic contract for the alarm payload; malformed alarms fail validation
  and never reach the business logic
- Idempotency: one incident per (service, window), no matter how many alarms arrive
- Logger, Tracer, Metrics: the same observability baseline every Octank Lambda has
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import boto3
from aws_lambda_powertools import Logger, Metrics, Tracer
from aws_lambda_powertools.metrics import MetricUnit
from aws_lambda_powertools.utilities.batch import BatchProcessor, EventType, process_partial_response
from aws_lambda_powertools.utilities.idempotency import (
    DynamoDBPersistenceLayer,
    IdempotencyConfig,
    idempotent_function,
)
from aws_lambda_powertools.utilities.parser import BaseModel, Field
from aws_lambda_powertools.utilities.parser.models import SqsRecordModel
from aws_lambda_powertools.utilities.parser.types import Json
from aws_lambda_powertools.utilities.typing import LambdaContext

logger = Logger()
tracer = Tracer()
metrics = Metrics()

DATA_DIR = Path(__file__).parent / "data"
INCIDENT_WINDOW = timedelta(minutes=15)


#####
# Alarm contract - intake.py
#####
class AlarmNotification(BaseModel):
    """What a CloudWatch alarm action puts on the queue. Anything else is rejected."""

    alarm_name: str = Field(min_length=1)
    service: str = Field(min_length=1)
    state: Literal["ALARM"]
    fired_at: datetime
    summary: str = ""


class AlarmRecord(SqsRecordModel):
    body: Json[AlarmNotification]


# raise_on_entire_batch_failure=False: a batch made only of malformed alarms is reported
# record by record (and dead-lettered after three attempts) instead of crashing the function.
processor = BatchProcessor(event_type=EventType.SQS, model=AlarmRecord, raise_on_entire_batch_failure=False)


#####
# Incident correlation - intake.py
#####
def incident_window(fired_at: datetime) -> str:
    """Floor an alarm time to its 15-minute window, in UTC."""

    utc = fired_at.astimezone(timezone.utc)
    floored = utc - timedelta(
        minutes=utc.minute % int(INCIDENT_WINDOW.total_seconds() // 60),
        seconds=utc.second,
        microseconds=utc.microsecond,
    )
    return floored.strftime("%Y-%m-%dT%H:%MZ")


def resolve_incident_id(service: str, window: str) -> str:
    """Match the alarm to an open incident in the catalog, or open a new one.

    The workshop catalog is data/incidents.json. In production this is a table.
    """

    catalog = json.loads((DATA_DIR / "incidents.json").read_text(encoding="utf-8"))
    for incident_id, incident in catalog.items():
        started = datetime.fromisoformat(incident["started_at"].replace("Z", "+00:00"))
        if incident["service"] == service and incident_window(started) == window:
            return incident_id
    return f"INC-{window[:4]}-{abs(hash((service, window))) % 1000:03d}"


persistence = DynamoDBPersistenceLayer(table_name=os.getenv("IDEMPOTENCY_TABLE", "opn401-idempotency"))
idempotency_config = IdempotencyConfig(expires_after_seconds=int(INCIDENT_WINDOW.total_seconds()))


@idempotent_function(
    data_keyword_argument="incident_key",
    persistence_store=persistence,
    config=idempotency_config,
)
def open_incident(incident_key: dict[str, str]) -> dict[str, Any]:
    """Open one incident per (service, window) and invoke Atlas exactly once for it.

    Every other alarm in the same window gets this cached result back and Atlas is
    not invoked again. That is what turns eleven alarms into one investigation.
    """

    incident_id = resolve_incident_id(incident_key["service"], incident_key["window"])
    _invoke_atlas(incident_id)
    metrics.add_metric(name="IncidentsOpened", unit=MetricUnit.Count, value=1)
    logger.info("Opened incident and invoked Atlas", event="incident_opened", incident_id=incident_id, **incident_key)
    return {"incident_id": incident_id, "atlas_invoked": True}


def _invoke_atlas(incident_id: str) -> None:
    boto3.client("lambda").invoke(
        FunctionName=os.environ["ATLAS_FUNCTION_NAME"],
        InvocationType="Event",
        Payload=json.dumps({"incident_id": incident_id, "source": "alarm-intake"}).encode(),
    )


#####
# Batch handling - intake.py
#####
@tracer.capture_method
def record_handler(record: AlarmRecord) -> None:
    alarm = record.body
    metrics.add_metric(name="AlarmsReceived", unit=MetricUnit.Count, value=1)
    incident_key = {"service": alarm.service, "window": incident_window(alarm.fired_at)}
    result = open_incident(incident_key=incident_key)
    logger.info(
        "Alarm correlated to incident",
        event="alarm_correlated",
        alarm_name=alarm.alarm_name,
        incident_id=result["incident_id"],
        **incident_key,
    )


@logger.inject_lambda_context(clear_state=True)
@tracer.capture_lambda_handler
@metrics.log_metrics(capture_cold_start_metric=True)
def lambda_handler(event: dict[str, Any], context: LambdaContext) -> dict[str, Any]:
    idempotency_config.register_lambda_context(context)
    response = process_partial_response(
        event=event, record_handler=record_handler, processor=processor, context=context
    )
    rejected = len(response.get("batchItemFailures", []))
    if rejected:
        metrics.add_metric(name="AlarmsRejected", unit=MetricUnit.Count, value=rejected)
        logger.warning("Some alarms were rejected and will be retried, then dead-lettered", rejected=rejected)
    return response
