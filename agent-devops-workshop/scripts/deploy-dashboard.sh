#!/usr/bin/env bash
# Create or update the Atlas Agent DevOps dashboard. Lab 3.
set -euo pipefail

cd "$(dirname "$0")/.."
AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"
DASHBOARD_NAME="${DASHBOARD_NAME:-opn401-atlas-agent-devops}"

aws cloudwatch put-dashboard \
  --region "$AWS_REGION" \
  --dashboard-name "$DASHBOARD_NAME" \
  --dashboard-body "$(sed "s/__REGION__/${AWS_REGION}/g" dashboards/agent-devops.json)" >/dev/null

echo "Dashboard ready: https://${AWS_REGION}.console.aws.amazon.com/cloudwatch/home?region=${AWS_REGION}#dashboards/dashboard/${DASHBOARD_NAME}"
