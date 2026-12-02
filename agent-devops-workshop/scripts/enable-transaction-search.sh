#!/usr/bin/env bash
# Enable CloudWatch Transaction Search once per account and region. Lab 2.
#
# The OTLP traces endpoint used by the ADOT layer (https://xray.<region>.amazonaws.com/v1/traces)
# stores spans in CloudWatch Logs under aws/spans. That requires Transaction Search to be on.
# Idempotent: safe to run more than once.
set -euo pipefail

AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"

echo "Allowing X-Ray to write spans to CloudWatch Logs in ${ACCOUNT_ID}/${AWS_REGION}..."
aws logs put-resource-policy \
  --region "$AWS_REGION" \
  --policy-name TransactionSearchXRayAccess \
  --policy-document "{
    \"Version\": \"2012-10-17\",
    \"Statement\": [{
      \"Sid\": \"TransactionSearchXRayAccess\",
      \"Effect\": \"Allow\",
      \"Principal\": {\"Service\": \"xray.amazonaws.com\"},
      \"Action\": \"logs:PutLogEvents\",
      \"Resource\": [
        \"arn:aws:logs:${AWS_REGION}:${ACCOUNT_ID}:log-group:aws/spans:*\",
        \"arn:aws:logs:${AWS_REGION}:${ACCOUNT_ID}:log-group:/aws/application-signals/data:*\"
      ],
      \"Condition\": {
        \"ArnLike\": {\"aws:SourceArn\": \"arn:aws:xray:${AWS_REGION}:${ACCOUNT_ID}:*\"},
        \"StringEquals\": {\"aws:SourceAccount\": \"${ACCOUNT_ID}\"}
      }
    }]
  }" >/dev/null

# UpdateTraceSegmentDestination rejects a destination that is already set, so check first.
DESTINATION="$(aws xray get-trace-segment-destination --region "$AWS_REGION" --query Destination --output text)"
if [[ "$DESTINATION" == "CloudWatchLogs" ]]; then
  echo "Trace segments already go to CloudWatch Logs."
else
  echo "Sending trace segments to CloudWatch Logs..."
  aws xray update-trace-segment-destination --region "$AWS_REGION" --destination CloudWatchLogs >/dev/null
fi

echo "Indexing 100% of spans (workshop setting; lower this in production)..."
aws xray update-indexing-rule \
  --region "$AWS_REGION" \
  --name Default \
  --rule '{"Probabilistic": {"DesiredSamplingPercentage": 100}}' >/dev/null

aws xray get-trace-segment-destination --region "$AWS_REGION"
