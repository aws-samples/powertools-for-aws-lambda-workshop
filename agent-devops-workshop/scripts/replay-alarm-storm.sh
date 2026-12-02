#!/usr/bin/env bash
# Replay the 02:13 alarm storm through the alarm intake function.
# Sends the eleven alarm notifications from events/alarm-storm.json to the queue, then
# shows what the intake did with them. Optional challenge 1.
set -euo pipefail

STACK_NAME="${STACK_NAME:-opn401-atlas}"
AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"

cd "$(dirname "$0")/.."

QUEUE_URL="$(
  aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$AWS_REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='AlarmQueueUrl'].OutputValue" --output text
)"
DLQ_URL="$(
  aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$AWS_REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='AlarmDeadLetterQueueUrl'].OutputValue" --output text
)"

ENTRIES="$(jq -c '[.alarms | to_entries[] | {Id: ("a\(.key)"), MessageBody: (.value | tojson)}]' events/alarm-storm.json)"
COUNT="$(jq '.alarms | length' events/alarm-storm.json)"

echo "Sending ${COUNT} alarm notifications to the alarm queue..."
# send-message-batch takes at most 10 entries per call.
echo "$ENTRIES" | jq -c '.[0:10]' > /tmp/opn401-batch-1.json
echo "$ENTRIES" | jq -c '.[10:]' > /tmp/opn401-batch-2.json
aws sqs send-message-batch --region "$AWS_REGION" --queue-url "$QUEUE_URL" --entries file:///tmp/opn401-batch-1.json >/dev/null
if [[ "$(jq 'length' /tmp/opn401-batch-2.json)" -gt 0 ]]; then
  aws sqs send-message-batch --region "$AWS_REGION" --queue-url "$QUEUE_URL" --entries file:///tmp/opn401-batch-2.json >/dev/null
fi

echo "Sent. The malformed alarm is retried 3 times, 90 seconds apart, then dead-lettered: allow about 7 minutes for the DLQ."
echo
echo "Intake log group:  /aws/lambda/$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$AWS_REGION" --query "Stacks[0].Outputs[?OutputKey=='AlarmIntakeFunctionName'].OutputValue" --output text)"
echo "Dead-letter queue: $DLQ_URL"
echo
echo "Watch it happen:"
echo "  aws logs tail /aws/lambda/<intake function> --region $AWS_REGION --since 5m --follow"
echo "  aws sqs get-queue-attributes --region $AWS_REGION --queue-url $DLQ_URL --attribute-names ApproximateNumberOfMessages"
echo "  ./scripts/logs.sh   # Atlas was invoked once, by the intake, with source=alarm-intake"
