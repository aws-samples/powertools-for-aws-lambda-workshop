# OPN401 — Atlas, an operations agent you can actually debug (sample project)

Companion project for the **OPN401-R1: Powertools for Agent DevOps: Debug reasoning, not
just exceptions** builder session. It deploys **Atlas**, Octank's read-only incident
investigation agent: an AWS Lambda function running a Strands Agents SDK agent on Amazon
Bedrock (OpenAI GPT-6 Astra) with four read-only tools (metrics, logs, recent deployments, runbook)
and a deterministic replay harness for one known incident.

The starting version is deliberately under-instrumented: it returns `200 OK` with the wrong
diagnosis and leaves one `print` behind. The three labs add Powertools for AWS Lambda
Logger buffering + Strands hooks, Tracer annotations + Strands OpenTelemetry, and Metrics +
an evidence gate.

In the workshop this repository is pre-loaded in your **Code Editor**. You deploy
it, run it, and modify it as you work through the labs.

## Layout

```text
sample-opn401/
├── template.yaml              # SAM: Atlas function, parameters, optional ADOT layer
├── samconfig.toml             # Deploy config (stack "opn401-atlas"; region follows your AWS CLI default)
├── events/incident-001.json   # The 02:13 incident, replayed by scripts/invoke.sh
├── src/
│   ├── app.py                 # Lambda handler: investigate → evaluate → gate → record
│   ├── agent.py               # Strands agent, prompts fast-path-v1 / evidence-first-v2
│   ├── tools.py               # Read-only tools backed by bundled JSON
│   ├── contracts.py           # Diagnosis JSON contract, root cause taxonomy, parser
│   ├── evaluator.py           # Replay harness: knows INC-2026-001's real root cause
│   ├── evidence_gate.py       # Lab 3: Priya's rule, enforced in code (starter is a no-op)
│   ├── intake.py            # Alarm intake: SQS batch → one incident → invoke Atlas (Powertools Batch, Parser, Idempotency)
│   ├── observability.py       # Labs 1-3: Logger / hooks / Tracer / OTEL / Metrics (starter is no-ops)
│   └── data/                  # metrics, logs, deployments, runbook, incidents, release history
├── solutions/lab-1|lab-2|lab-3/  # Tested complete files for each lab
├── scripts/
│   ├── invoke.sh                 # Replay the incident and print diagnosis + evaluation
│   ├── logs.sh                   # Tail Atlas logs, optional CloudWatch filter pattern
│   ├── find-traces.sh            # Query X-Ray trace summaries by annotation (Lab 2)
│   ├── enable-transaction-search.sh  # One-time per account, needed for OTLP spans (Lab 2)
│   ├── enable-model-access.sh        # One-time per account, first model invocation (Marketplace subscription)
│   ├── deploy-dashboard.sh       # Create the Agent DevOps dashboard (Lab 3)
│   └── apply-solution.sh         # Recovery: copy a lab's solution into src/
├── dashboards/agent-devops.json
└── tests/                        # Offline unit tests (no AWS)
```

## Prerequisites

The workshop Code Editor has these preinstalled. To run locally you need: AWS credentials
for an account with Amazon Bedrock **OpenAI GPT-6 Astra** access in `us-west-2` or `us-east-1`, the **AWS SAM CLI**,
**Python 3.13**, and `jq`.

## Background: the alarm intake

`AlarmIntakeFunction` consumes `AlarmQueue`, validates each alarm with a Parser contract, reports partial batch failures (malformed alarms end in `AlarmDeadLetterQueue` after three attempts), and uses Idempotency keyed on `(service, 15-minute window)` so an alarm storm opens one incident and invokes Atlas once. `./scripts/replay-alarm-storm.sh` replays the 02:13 storm from `events/alarm-storm.json`. `./scripts/enable-transaction-search.sh` turns on CloudWatch Transaction Search (account-wide for the region; billed span ingestion) and `./scripts/disable-transaction-search.sh` reverts it.

## Build notes

Both functions are built with `Metadata: BuildMethod: makefile` (`src/Makefile`). The Makefile installs the dependencies for the Lambda runtime (Linux x86_64, CPython 3.13) with `uv` when available or `pip` otherwise, then **removes every `opentelemetry*` package from the artifact**: the AWS Distro for OpenTelemetry (ADOT) layer attached to `OperationsAgentFunction` provides OpenTelemetry to Strands, and a second copy inside the package would shadow it (broken instrumentors, unsigned exporter, `403` from the CloudWatch traces endpoint). You need `make` installed; the workstation has it.

`sam deploy --parameter-overrides` keeps the previous value of every parameter you don't mention. If you change `AdotLayerArn` in the template after the first deploy, pass it explicitly once.

## Deploy

```bash
sam build
sam deploy
```

Outputs include `OperationsAgentFunctionName` and `LogGroupName`, which the scripts read
from the stack.

## Replay the incident

```bash
./scripts/invoke.sh            # diagnosis + evaluation for INC-2026-001
./scripts/logs.sh              # recent log records
./scripts/logs.sh --summary    # one line per record: level, event and the decision keys
./scripts/logs.sh '{ $.event = "semantic_failure" }'
```

## Parameters

Set with `sam deploy --parameter-overrides Key=Value ...`.

| Parameter | Default | Purpose |
|-----------|---------|---------|
| `BedrockModelId` | `us.openai.gpt-6-astra` | Bedrock cross-region inference profile used by Atlas. |
| `AgentVersion` | `v1` | Logical agent version. Log key, trace annotation, metric dimension. |
| `PromptVersion` | `fast-path-v1` | `fast-path-v1` (the released, cost-cutting policy) or `evidence-first-v2` (Lab 3). |
| `AgentObservability` | `disabled` | `enabled` attaches the ADOT Python layer and exports Strands spans to CloudWatch in the same trace as the Lambda invocation (Lab 2). `disabled` falls back to the console exporter (spans as JSON in logs). |
| `AdotLayerArn` | empty: per-region default from the `AdotLayer` mapping (us-west-2 v36, us-east-1 v32) | Override to pin another version; verify the version before an event. |
| `EstimatedInputTokenCostPerMillionUsd` | `11` | Used for the `EstimatedCostUsd` metric. Check the current Bedrock pricing page. |
| `EstimatedCacheReadTokenCostPerMillionUsd` | `1.1` | Same, for input tokens read from the prompt cache. |
| `EstimatedOutputTokenCostPerMillionUsd` | `55` | Same, for output tokens. |

### Transaction Search (Lab 2)

With `AgentObservability=enabled`, spans go to the CloudWatch OTLP traces endpoint, which
requires **CloudWatch Transaction Search** to be on in the account and region. The workshop
event setup enables it at provisioning. In your own account run once:

```bash
./scripts/enable-transaction-search.sh
./scripts/enable-model-access.sh       # needs aws-marketplace:Subscribe and ViewSubscriptions
```

## Tests

Offline, no AWS calls. They cover the contract parser, the replay harness, the evidence gate,
and the Lab 1 to 3 observability solutions (buffering, hook sanitization, bounded metric
dimensions).

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r src/requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

## Recovery

If a lab's edits go wrong, restore the tested files and redeploy:

```bash
./scripts/apply-solution.sh lab-1   # or lab-2, lab-3
sam build && sam deploy
```

## Clean up

```bash
sam delete --stack-name opn401-atlas --region $AWS_REGION
aws cloudwatch delete-dashboards --dashboard-names opn401-atlas-agent-devops --region $AWS_REGION
```

## Safety boundary

Every tool reads JSON bundled with the function. Atlas has no tool and no IAM permission
that can change an AWS resource; its recommendation is text for a human incident commander.
The replay harness knows the real root cause of the one bundled incident so the labs are
repeatable. In production that signal comes from operator feedback, a golden incident set,
or business outcomes, never from the agent itself.

> This is teaching material for a builder session. IAM is intentionally broad (for example
> `bedrock:InvokeModel` on `*`); scope it down before reusing any of this in production.
