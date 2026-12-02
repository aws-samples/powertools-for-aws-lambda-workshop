#!/usr/bin/env bash
# Print Atlas log records from the last few minutes, newest last.
# Usage: ./scripts/logs.sh [--summary] [filter-pattern]
#   ./scripts/logs.sh                                  every line, full JSON records
#   ./scripts/logs.sh '{ $.event = "tool_selected" }'  only records matching a filter pattern
#   ./scripts/logs.sh --summary                        one line per record: level, event and
#                                                      the decision keys (Lab 1 onwards)
set -euo pipefail

SUMMARY=false
if [[ "${1:-}" == "--summary" ]]; then
  SUMMARY=true
  shift
fi

# --summary drops the keys every record repeats (Powertools Logger standard keys and the
# correlation keys) and the Lambda platform lines, so the decision path fits on a screen.
summarize() {
  sed -E 's/^[^ ]+ //' | jq -R -r '
    fromjson? | select(type == "object" and .level != null)
    | ([.level, "event=" + (.event // "-")]) as $head
    | del(.level, .event, .location, .message, .timestamp, .service, .cold_start, .xray_trace_id,
          .function_name, .function_memory_size, .function_arn, .function_request_id,
          .source, .incident_id, .agent_run_id, .agent_version, .prompt_version)
    | to_entries
    | map(.key + "=" + (.value | if type == "string" then . else tojson end))
    | ($head[0] + (" " * (6 - ($head[0] | length))) + " "
       + $head[1] + (" " * ([27 - ($head[1] | length), 1] | max)) + join(" "))'
}

STACK_NAME="${STACK_NAME:-opn401-atlas}"
AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-west-2)}"
SINCE="${SINCE:-10m}"
FILTER="${1:-}"

LOG_GROUP="$(
  aws cloudformation describe-stacks \
    --stack-name "$STACK_NAME" \
    --region "$AWS_REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='LogGroupName'].OutputValue" \
    --output text
)"

tail_logs() {
  if [[ -n "$FILTER" ]]; then
    aws logs tail "$LOG_GROUP" --region "$AWS_REGION" --since "$SINCE" --format short --filter-pattern "$FILTER"
  else
    aws logs tail "$LOG_GROUP" --region "$AWS_REGION" --since "$SINCE" --format short
  fi
}

if [[ "$SUMMARY" == true ]]; then
  tail_logs | summarize
else
  tail_logs
fi
