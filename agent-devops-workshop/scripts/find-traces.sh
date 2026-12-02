#!/usr/bin/env bash
# Find Atlas traces by annotation. Lab 2.
# Usage: ./scripts/find-traces.sh ['<x-ray filter expression>']
# Default: every failed high-confidence investigation from the last hour.
#
# Prints only the annotations Atlas sets with Powertools Tracer, as plain values. The trace
# summaries also carry about twenty annotations the ADOT layer and Lambda add on their own
# (aws.local.*, aws.remote.*, span.kind, ColdStart, ...); they are left out here.
set -euo pipefail

AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"
FILTER="${1:-annotation.outcome = \"failed\" AND annotation.confidence_band = \"high\"}"

START="$(date -u -v-1H +%s 2>/dev/null || date -u -d '1 hour ago' +%s)"
END="$(date -u +%s)"

QUERY="TraceSummaries[].{Id:Id,Duration:Duration,Annotations:{"
for key in agent_version prompt_version outcome confidence_band primary_tool root_cause_code; do
  QUERY+="${key}:Annotations.${key}[0].AnnotationValue.StringValue,"
done
QUERY="${QUERY%,}}}"

aws xray get-trace-summaries \
  --region "$AWS_REGION" \
  --start-time "$START" \
  --end-time "$END" \
  --filter-expression "$FILTER" \
  --query "$QUERY" \
  --output json
