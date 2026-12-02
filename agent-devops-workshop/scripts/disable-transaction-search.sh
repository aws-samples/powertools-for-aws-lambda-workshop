#!/usr/bin/env bash
# Revert what enable-transaction-search.sh changed, for an account you own.
#
# Transaction Search is an account-and-region-wide setting: it makes X-Ray store every trace
# span in CloudWatch Logs (log group aws/spans), where ingestion is billed, and it indexes a
# percentage of spans for search. This script sets the destination back to X-Ray, the indexing
# rule back to the 1 percent default, and removes the CloudWatch Logs resource policy.
# Spans already stored in aws/spans stay until that log group's retention deletes them.
set -euo pipefail

AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"

echo "Setting the trace destination back to X-Ray in ${AWS_REGION}..."
aws xray update-trace-segment-destination --region "$AWS_REGION" --destination XRay >/dev/null

echo "Restoring the default indexing rule (1 percent)..."
aws xray update-indexing-rule --region "$AWS_REGION" --name Default \
  --rule '{"Probabilistic": {"DesiredSamplingPercentage": 1}}' >/dev/null

echo "Removing the CloudWatch Logs resource policy..."
aws logs delete-resource-policy --region "$AWS_REGION" --policy-name TransactionSearchXRayAccess 2>/dev/null || true

aws xray get-trace-segment-destination --region "$AWS_REGION"
