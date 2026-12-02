#!/usr/bin/env bash
# Replay INC-2026-001 against Atlas and print the diagnosis plus the replay evaluation.
set -euo pipefail

STACK_NAME="${STACK_NAME:-opn401-atlas}"
AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"
EVENT_FILE="${1:-events/incident-001.json}"
OUTPUT_FILE="${OUTPUT_FILE:-/tmp/opn401-response.json}"

cd "$(dirname "$0")/.."

FUNCTION_NAME="$(
  aws cloudformation describe-stacks \
    --stack-name "$STACK_NAME" \
    --region "$AWS_REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='OperationsAgentFunctionName'].OutputValue" \
    --output text
)"

aws lambda invoke \
  --function-name "$FUNCTION_NAME" \
  --region "$AWS_REGION" \
  --cli-binary-format raw-in-base64-out \
  --payload "fileb://${EVENT_FILE}" \
  "$OUTPUT_FILE" >/dev/null

jq 'if .body then (.body | fromjson) else . end' "$OUTPUT_FILE"
