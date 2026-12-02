#!/usr/bin/env bash
# Make sure this account can invoke the model Atlas uses. Run once per account, before the labs.
# Usage: ./scripts/enable-model-access.sh [model-id]
#
# Third-party models on Amazon Bedrock are AWS Marketplace products. The first invocation in an
# account starts the subscription, and only succeeds for a caller that is allowed to run
# aws-marketplace:Subscribe and aws-marketplace:ViewSubscriptions. Atlas's Lambda role is not,
# on purpose. So a role that is (the workshop pre-deploy, or you) makes that first call here and
# waits until the model answers. After that, bedrock:InvokeModel is all Atlas needs.
set -euo pipefail

AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"
MODEL_ID="${1:-${BEDROCK_MODEL_ID:-us.openai.gpt-6-astra}}"
ATTEMPTS="${ATTEMPTS:-40}"   # 40 x 30 s = 20 minutes; a subscription can take up to 15
WAIT_SECONDS="${WAIT_SECONDS:-30}"

for attempt in $(seq 1 "$ATTEMPTS"); do
  if OUTPUT="$(aws bedrock-runtime converse \
      --region "$AWS_REGION" \
      --model-id "$MODEL_ID" \
      --messages '[{"role":"user","content":[{"text":"Reply with the single word OK."}]}]' \
      --query 'stopReason' --output text 2>&1)"; then
    echo "Model $MODEL_ID answered in $AWS_REGION (attempt $attempt)."
    exit 0
  fi
  echo "Attempt $attempt of $ATTEMPTS: $MODEL_ID is not available yet."
  echo "  ${OUTPUT##*$'\n'}"
  sleep "$WAIT_SECONDS"
done

echo "Model $MODEL_ID did not become available in $AWS_REGION." >&2
exit 1
